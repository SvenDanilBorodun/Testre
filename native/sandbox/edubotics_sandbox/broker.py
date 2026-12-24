# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The process beside the sandbox (spec C, C6-03): it takes a program from the robot tier, runs it in the container, passes
on what it writes, ends it, and cleans up after it.

    python -X utf8 -I -m edubotics_sandbox.broker --control <n> --runtime <the sandbox's folder>

The station is its parent and starts it with the robot tier. It hands down ``CODE_CONTROL_PIPE``, the name it made up for
this start and gave the robot tier too, and hears on the control channel (``edubotics_proc.channel``):

    ready {message}                programs can run; ``message`` is empty, or says in German which language does not
    unavailable {reason, message, detail}
                                   none can on this PC; ``message`` is the German sentence. The broker stays and answers every
                                   start with it, because the robot tier's own word for a missing broker, „bitte die Umgebung
                                   neu starten", helps against none of the reasons. Of a folder somebody holds it asks again,
                                   and ``ready`` can still come

Only a broker nobody could reach ends by itself, with ``EXIT_UNAVAILABLE``: without a pipe, or not on Windows.

``shutdown``, or the end of the channel, ends the running program and the broker. When the broker ends in any other way,
Windows ends the program with it: the one handle of its Job Object is the broker's.

**What it does is today's supervisor** (``runner/supervisor.py``: one run at a time, its kill, its breakpoints). Here is only
what Windows does differently: a run is ``run.Run``, and the control socket is a named pipe (``code_transport``) that admits
the user alone.

**Before it serves anybody it tries the wall and both languages** (``self_test``); whoever comes meanwhile is told to wait.
There is no lesser sandbox to fall back to: without a container a program could reach the network and the student's files,
and nothing that needs no administrator would stop it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import re
import socket
import sys
import threading
import time
from typing import Optional

from edubotics_proc import channel
from edubotics_proc.sandbox import EXIT_UNAVAILABLE
from edubotics_sandbox import self_test, texts_de, win_acl, win_spawn
from edubotics_sandbox.run import Run, Runtime
from edubotics_sandbox.todays import L, code_transport, supervisor

CONTROL_CONNECTIONS = 8                      # at a time: a run's own, its kill, its breakpoints, and room
RETRY_S = 0.1                                # a control pipe that has no free place
CLEAN_UP_S = 10.0                            # the last run's folder, when the broker ends or the next start waits for it
CLAIM_EVERY_S = 0.05                         # a start that waits for its turn looks this often
HELD_AGAIN_S = 10.0                          # after a folder somebody held; the sentence says „in einer Minute"
_DATA_PIPE = re.compile(re.escape(code_transport.PIPE_PREFIX) + r"edubotics-rpc-[0-9a-f]{32}")
_log = logging.getLogger("edubotics_sandbox")


class Broker(supervisor.Supervisor):
    """The control pipe and the one run; see ``supervisor.Supervisor``."""

    def __init__(self, container: Optional[win_spawn.Container], runtime: Runtime, address: str) -> None:
        super().__init__("")
        self.container, self.runtime, self.address = container, runtime, address
        self._newest: Optional[Run] = None   # the program a student sees: it runs, or waits for its turn
        self.judging = False                 # nobody is served yet, and whoever comes is told to wait
        self.off: dict = {}                  # the languages that do not run here, with the sentence that says so

    @property
    def stopping(self) -> bool:
        return self._stopping.is_set()

    def wait(self, seconds: float) -> None:
        """No longer than the broker lives."""
        self._stopping.wait(seconds)

    def bind(self) -> None:
        """Take the control pipe's name, which the station made up for this start alone: ``OSError`` when somebody has it."""
        descriptor = code_transport.CONTROL_PIPE_SDDL.format(user=code_transport.current_user_sid())
        self._listener = code_transport.PipeListener(self.address, descriptor, CONTROL_CONNECTIONS)
        self._listener.settimeout(supervisor._ACCEPT_POLL_S)

    def serve_forever(self) -> None:
        """Take the next connection and nothing else: a pipe keeps no queue of clients, so a broker that is busy here is one
        no „Stopp" reaches."""
        told = False
        while not self.stopping:
            try:
                conn, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError as error:         # every place is taken, or the pipe is broken
                if not told and not self.stopping:
                    _log.warning("nobody can connect for now: %s", error)
                told = True
                self._stopping.wait(RETRY_S)
                continue
            told = False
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
        if self.judging:
            self._reply(conn, {"ev": "busy", "run_id": envelope["run_id"]})
            return
        if (sentence := self.off.get(envelope["language"])) is not None:
            for event in ({"ev": "started"}, {"ev": "stdout", "lines": [sentence]},
                          {"ev": "exited", "code": 1, "kind": "refused"}):
                self._reply(conn, {**event, "run_id": envelope["run_id"]})
            return
        self._serve_run(conn, Run(conn, {**envelope, "rpc_pipe": pipe}, self))

    def _claim_slot(self, run: Run) -> bool:
        """The robot side calls a program over at its „exited" or „killed", and a student presses „Start" again. Here it is
        over when what it left is cleared away as well, which takes as long as the disk does. A start that comes in between
        waits for that. It is told „started" at once: the robot side waits two seconds for the word, and listens for a
        „Stopp" from then on."""
        end, told = time.monotonic() + L.BUSY_WAIT_S, False
        while True:
            with self._run_lock:
                if self.stopping:            # ``shutdown`` says so before it looks for whom to end, under this lock
                    return False
                last = self._run
                if last is None or last.finished.is_set():
                    self._run = self._newest = run
                    return True
            if not told and last.process_done.is_set():
                self._newest = run
                run.send({"ev": "started"})
                end, told = time.monotonic() + CLEAN_UP_S, True
            if not self._still_there(run):
                return False
            if time.monotonic() >= end:
                break
        if told:
            run.send({"ev": "stdout", "lines": [texts_de.STILL_CLEARING_DE]})
            run.send({"ev": "exited", "code": 1, "kind": "refused"})
        return False

    def _still_there(self, run: Run) -> bool:
        """Whether anybody waits for ``run`` any more, looked at for ``CLAIM_EVERY_S``. The robot side sends nothing on this
        connection after „start" and closes it after a „Stopp"; the „Stopp" itself and new breakpoints come on others."""
        try:
            return supervisor.read_frame(run.conn, L.CONTROL_MAX_FRAME_BYTES, timeout_s=CLAIM_EVERY_S) is not None
        except socket.timeout:
            return True
        except (supervisor.FrameError, OSError):
            return False

    def _handle_request(self, conn, frame: dict) -> None:
        if self.judging and frame.get("ev") == "kill":       # a „Stopp" of before: what runs now is a trial of ours
            self._reply(conn, {"ev": "killed", "run_id": frame.get("run_id")})
            return
        if frame.get("ev") == "breakpoints" and self._newest is not None:
            self._reply(conn, {"ev": "breakpoints_set", "run_id": frame.get("run_id"),
                               "applied": self._newest.set_breakpoints(frame.get("lines"))})
            return
        if frame.get("ev") == "kill" and self._newest is not None:
            self._newest.kill()              # it may wait for its turn, and the robot side takes „killed" for its end
        super()._handle_request(conn, frame)

    # ── before anybody is served ────────────────────────────────────────────

    def hold(self, run: Run) -> None:
        """``run`` is the one that „shutdown" ends."""
        with self._run_lock:
            self._run = run

    def make_ready(self) -> dict:
        """Judge both languages; those that do not run are refused from then on, each start with the true sentence. The
        failures are answered."""
        self.judging = True
        in_the_way = self._share_the_runtime()
        failures = {language: failure._replace(detail=f"{failure.detail}{in_the_way}")
                    for language, failure in self_test.judge(self, self_test.LANGUAGES).items()}
        self.off = dict.fromkeys(failures, self_test.outage(failures))
        self.judging = False
        return failures

    def _share_the_runtime(self) -> str:
        """Every file of the runtime has to name the container, or a program meets the one that does not in the middle of a
        lesson. At the first start of a per-user install none does yet; under Program Files the installer did it, and only an
        administrator can. Answers what is in the way."""
        try:
            shut = win_acl.first_unshared(self.container.sid, self.runtime.root)
            if shut is not None:
                _log.warning("the container cannot read %s: it is let into its folder again", shut)
                win_acl.grant_runtime(self.container.sid, self.runtime.root)
        except OSError as error:
            _log.error("a file of the sandbox's folder stays shut: %s", error)
            return f"; {error}"
        return ""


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

    def tell(event: str, **fields) -> None:
        _log.info("%s %s", event, fields)
        with contextlib.suppress(OSError):   # the station may be gone: ``_until_told`` hears that too
            control.send(event, **{name: value[:2000] for name, value in fields.items()})

    if sys.platform != "win32":
        tell("unavailable", reason="platform", message=texts_de.NOT_SAFE_DE, detail="the sandbox is Windows' own")
        return EXIT_UNAVAILABLE
    import msvcrt

    # A program that cannot start is this process's to report, not a dialog of Windows on the desktop; children inherit it.
    msvcrt.SetErrorMode(msvcrt.SEM_FAILCRITICALERRORS | msvcrt.SEM_NOGPFAULTERRORBOX | msvcrt.SEM_NOOPENFILEERRORBOX)
    address = os.environ.get(code_transport.CONTROL_PIPE_ENV)
    if not address:
        tell("unavailable", reason="control_pipe", message=texts_de.NO_PIPE_DE, detail=f"no {code_transport.CONTROL_PIPE_ENV}")
        return EXIT_UNAVAILABLE
    container, refused = None, None
    try:
        win_spawn.step_back()
        container = win_spawn.open_container()
    except OSError as error:
        refused = error
    broker = Broker(container, Runtime(os.path.abspath(args.runtime)), address)
    broker.judging = True
    try:
        broker.bind()
    except OSError as error:
        tell("unavailable", reason="control_pipe", message=texts_de.NO_PIPE_DE, detail=str(error))
        return EXIT_UNAVAILABLE
    threading.Thread(target=_until_told, args=(control, broker), daemon=True, name="control").start()
    serving = threading.Thread(target=broker.serve_forever, daemon=True, name="serving")
    serving.start()
    if container is None:
        broker.off, broker.judging = dict.fromkeys(self_test.LANGUAGES, texts_de.NOT_SAFE_DE), False
        tell("unavailable", reason="container", message=texts_de.NOT_SAFE_DE, detail=str(refused))
    told = None
    while container is not None and not broker.stopping:
        failures = broker.make_ready()
        if broker.stopping:
            break
        message, detail = self_test.outage(failures), "; ".join(f"{one}: {why.detail}" for one, why in failures.items())
        kinds = {failure.kind for failure in failures.values()}
        if message != told and set(self_test.LANGUAGES) <= set(failures):
            tell("unavailable", reason=next(kind for kind in ("wall", "held", "broken", "slow") if kind in kinds),
                 message=message, detail=detail)
        elif message != told:
            tell("ready", message=message)
            if detail:
                _log.error("not every language runs on this PC: %s", detail)
        told = message
        if "held" not in kinds:
            break
        broker.wait(HELD_AGAIN_S)
    serving.join()
    broker.cleaned_up()
    return 0


if __name__ == "__main__":
    sys.exit(main())
