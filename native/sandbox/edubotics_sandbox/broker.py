# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The process beside the sandbox (spec C, C6-03): it takes a program from the robot tier, runs it in the container, passes
on what it writes, ends it, and cleans up after it.

    python -X utf8 -I -m edubotics_sandbox.broker --control <n> --runtime <the sandbox's folder>

The station is its parent and starts it with the robot tier. It hands down ``CODE_CONTROL_PIPE``, the name it made up for
this start and gave the robot tier too, and hears ONE event on the control channel (``edubotics_proc.channel``):

    ready                          programs can run
    unavailable {reason, detail}   they can not on this PC, and the broker ends with ``EXIT_UNAVAILABLE``: it is not
                                   started again before the next „Umgebung starten"

``shutdown``, or the end of the channel, ends the running program and the broker. When the broker ends in any other way,
Windows ends the program with it: the one handle of its Job Object is the broker's.

**What it does is today's supervisor** (``runner/supervisor.py``: one run at a time, its kill, its breakpoints). Here is only
what Windows does differently: a run is ``run.Run``, and the control socket is a named pipe (``code_transport``) that admits
the user alone.

**Before it serves anybody it runs one Python and one Java program through all of it** (``self_test``), and serves nobody
when one of them fails. There is no lesser sandbox to fall back to: without a container a program could reach the network
and the student's files, and nothing that needs no administrator would stop it.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import secrets
import socket
import sys
import threading
from typing import Optional

from edubotics_proc import channel
from edubotics_sandbox import EXIT_UNAVAILABLE, win_acl, win_spawn
from edubotics_sandbox.run import L, Run, Runtime, code_transport, supervisor

CONTROL_CONNECTIONS = 8                      # at a time: a run's own, its kill, its breakpoints, and room
RETRY_S = 0.1                                # a control pipe that has no free place
SELF_TEST_S = 60.0                           # for each of the two programs
CLEAN_UP_S = 10.0                            # the last run's folder, when the broker ends
_DATA_PIPE = re.compile(re.escape(code_transport.LOCAL_PREFIX) + r"edubotics-rpc-[0-9a-f]{32}")
_log = logging.getLogger("edubotics_sandbox")


class Broker(supervisor.Supervisor):
    """The control pipe and the one run; see ``supervisor.Supervisor``."""

    def __init__(self, container: win_spawn.Container, runtime: Runtime, address: str) -> None:
        super().__init__("")
        self.container, self.runtime, self.address = container, runtime, address

    @property
    def stopping(self) -> bool:
        return self._stopping.is_set()

    def bind(self) -> None:
        """Take the control pipe's name, which the station made up for this start alone: ``OSError`` when somebody has it."""
        descriptor = code_transport.CONTROL_PIPE_SDDL.format(user=code_transport.current_user_sid())
        self._listener = code_transport.PipeListener(self.address, descriptor, CONTROL_CONNECTIONS)
        self._listener.settimeout(supervisor._ACCEPT_POLL_S)

    def serve_forever(self) -> None:
        """Take the next connection and nothing else: a pipe keeps no queue of clients, so a broker that is busy here is one
        no „Stopp" reaches."""
        while not self.stopping:
            try:
                conn, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:                  # every place is taken
                self._stopping.wait(RETRY_S)
                continue
            threading.Thread(target=self._serve_connection, args=(conn,), daemon=True, name="control-conn").start()

    def shutdown(self) -> None:
        """End the run and stop serving; the caller of ``serve_forever`` then waits for ``cleaned_up``."""
        self._stopping.set()
        with self._run_lock:
            run = self._run
        if run is not None:
            run.kill()
        if self._listener is not None:
            self._listener.close()

    def cleaned_up(self) -> None:
        with self._run_lock:
            run = self._run
        if run is not None:
            run.finished.wait(CLEAN_UP_S)

    def _handle_start(self, conn, frame: dict) -> None:
        envelope, reason = supervisor.validate_start(frame)
        pipe = frame.get("rpc_pipe")
        if envelope is not None and not (isinstance(pipe, str) and _DATA_PIPE.fullmatch(pipe)):
            envelope, reason = None, "rpc_pipe"
        if envelope is None:
            _log.error("refused start: %s", reason)
            self._reply(conn, {"ev": "refused", "reason": reason})
            return
        self._serve_run(conn, Run(conn, {**envelope, "rpc_pipe": pipe}, self))

    # ── the self-test ───────────────────────────────────────────────────────

    def self_test(self) -> Optional[str]:
        """Run ``TRIALS``; ``None`` when each called the robot over its pipe, wrote its umlaut and ended well, else what did
        not, in English."""
        for language, files in TRIALS.items():
            if self.stopping:
                return None
            try:
                trial = _Trial(language, files, self)
                with self._run_lock:         # „shutdown" ends it like a student's
                    self._run = trial
                failure = trial.failure()
            except OSError as error:
                failure = f"{type(error).__name__}: {error}"
            if failure is not None:
                return f"{language}: {failure}"
        return None

    def make_ready(self) -> Optional[str]:
        """``self_test``, and once more after the container was let into its folder: at the first start of a per-user install
        nobody did that yet. Under Program Files the installer did, and only an administrator can."""
        failure = self.self_test()
        if failure is None:
            return None
        _log.warning("the self-test failed (%s); the container is let into its folder again", failure)
        try:
            win_acl.grant_runtime(self.container.sid, self.runtime.root)
        except OSError as error:
            return f"{failure}; {error}"
        return self.self_test()


TRIAL_SAYS = "Größe"
TRIALS = {
    "python": {"main.py": f"import robot\nrobot.log('bereit')\nprint('{TRIAL_SAYS}')\n"},
    "java": {"Main.java": "import edubotics.Robot;\n\npublic class Main {\n    public static void main(String[] args) {\n"
                          f"        Robot.log(\"bereit\");\n        System.out.println(\"{TRIAL_SAYS}\");\n    }}\n}}\n"},
}


class _Trial(Run):
    """A program of ours through all a student's goes through; the robot at the other end of its pipe says yes to everything
    and writes down what it was asked."""

    def __init__(self, language: str, files: dict, broker: Broker) -> None:
        self._robot, name = code_transport.listen_for_run(broker.container.sid, 2)
        self._robot.settimeout(supervisor.RECV_TIMEOUT_S)
        self.calls: list = []
        self.heard: list = []
        super().__init__(None, {"run_id": f"self-test-{language}", "token": secrets.token_hex(16), "language": language,
                                "files": files, "breakpoints": {}, "rpc_pipe": name}, broker)

    def send(self, event: dict) -> None:
        self.heard.append(event)

    def failure(self) -> Optional[str]:
        answers = threading.Thread(target=self._answer, daemon=True, name="self-test-robot")
        answers.start()
        ending = threading.Timer(SELF_TEST_S, self.kill)
        ending.daemon = True
        ending.start()
        try:
            self.execute()
        finally:
            ending.cancel()
            self._robot.close()
            answers.join()
        said = [line for event in self.heard if event["ev"] == "stdout" for line in event["lines"]]
        ended = [event for event in self.heard if event["ev"] not in ("started", "stdout", "stderr")]
        if said == [TRIAL_SAYS] and ended == [{"ev": "exited", "code": 0}] and "log" in self.calls:
            return None
        errors = [line for event in self.heard if event["ev"] == "stderr" for line in event["lines"]]
        return f"ended {ended}, wrote {said}, called {self.calls}, errors {errors[-3:]}"

    def _answer(self) -> None:
        while not self.process_done.is_set():
            try:
                conn, _ = self._robot.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                while (frame := supervisor.read_frame(conn, L.CONTROL_MAX_FRAME_BYTES,
                                                      should_continue=lambda: not self.process_done.is_set())) is not None:
                    self.calls.append(frame.get("m"))
                    supervisor.write_frame(conn, {"id": frame.get("id"), "ok": True, "r": None}, L.CONTROL_MAX_FRAME_BYTES)
            except (OSError, supervisor.FrameError):
                pass
            finally:
                conn.close()


def _until_told(control: channel.Channel, broker: Broker) -> None:
    """``shutdown`` is the one thing a station says, and the end of the channel says it too."""
    for line in control.lines():
        try:
            said = json.loads(line)["event"]
        except (ValueError, TypeError, KeyError):
            said = None
        if said == "shutdown":
            break
        _log.warning("the station said something this broker does not know: %.200r", line)
    broker.shutdown()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="edubotics_sandbox.broker")
    parser.add_argument("--control", type=int, required=True)
    parser.add_argument("--runtime", required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    control = channel.Channel.from_handle(args.control)

    def unavailable(reason: str, detail) -> int:
        _log.error("no program can run on this PC (%s): %s", reason, detail)
        try:
            control.send("unavailable", reason=reason, detail=str(detail)[:2000])
        except OSError:                      # the station is gone
            pass
        return EXIT_UNAVAILABLE

    if sys.platform != "win32":
        return unavailable("platform", "the sandbox is Windows' own")
    import msvcrt

    # A program that cannot start is this process's to report, not a dialog of Windows on the desktop; children inherit it.
    msvcrt.SetErrorMode(msvcrt.SEM_FAILCRITICALERRORS | msvcrt.SEM_NOGPFAULTERRORBOX | msvcrt.SEM_NOOPENFILEERRORBOX)
    try:
        win_spawn.step_back()
        broker = Broker(win_spawn.open_container(), Runtime(os.path.abspath(args.runtime)),
                        os.environ[code_transport.CONTROL_PIPE_ENV])
    except OSError as error:
        return unavailable("container", error)
    threading.Thread(target=_until_told, args=(control, broker), daemon=True, name="control").start()
    failure = broker.make_ready()
    if not broker.stopping:
        if failure is not None:
            return unavailable("self_test", failure)
        try:
            broker.bind()
        except OSError as error:
            return unavailable("control_pipe", error)
        control.send("ready")
        broker.serve_forever()
    broker.cleaned_up()
    return 0


if __name__ == "__main__":
    sys.exit(main())
