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

**What it does is today's supervisor** (``runner/supervisor.py``: the frames, the one run at a time, the order of a run, the
output pumps, the connection that is the run's life). Here is only what Windows does differently: a run is started by
``win_spawn``, watched by ``_watch`` and cleaned up by ``run_folder``; the control socket is a named pipe
(``code_transport``) that admits the user alone.

**Before it serves anybody it runs one Python and one Java program through all of it** (``self_test``), and serves nobody
when one of them fails. There is no lesser sandbox to fall back to: without a container a program could reach the network
and the student's files, and nothing that needs no administrator would stop it.
"""

from __future__ import annotations

import argparse
import errno
import importlib.util
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from typing import NamedTuple, Optional

from edubotics_proc import channel
from edubotics_sandbox import EXIT_UNAVAILABLE, run_folder, texts_de, win_acl, win_limits, win_spawn
import edubotics_sources


def _load(name: str, path: str):
    """One module of today's code by its file, under the name the others import it by."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_RUNNER = edubotics_sources.abspath(edubotics_sources.CODE_RUNNER)
L = _load("runner_limits", os.path.join(_RUNNER, "runner_limits.py"))
supervisor = _load("supervisor", os.path.join(_RUNNER, "supervisor.py"))
code_transport = _load("code_transport", edubotics_sources.abspath(edubotics_sources.CODE_TRANSPORT))

CONTROL_CONNECTIONS = 8                      # at a time: a run's own, its kill, its breakpoints, and room
RETRY_S = 0.1                                # a control pipe that has no free place
WATCH_EVERY_S = 0.25                         # the folder is measured this often; a fast disk takes 500 MB in it
MEMORY_GRACE_S = 1.0                         # a program that met its MemoryError has this long to end by itself
FULL = 31 / 32                               # of its memory: as good as refused, whether anybody said so or not
STAGE_TRIES = 5                              # for a new folder: the robot tier waits two seconds for „started"
SELF_TEST_S = 60.0                           # for each of the two programs
CLEAN_UP_S = 10.0                            # the last run's folder, when the broker ends
_DATA_PIPE = re.compile(re.escape(code_transport.LOCAL_PREFIX) + r"edubotics-rpc-[0-9a-f]{32}")
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", re.IGNORECASE)
_log = logging.getLogger("edubotics_sandbox")


class Runtime(NamedTuple):
    """The sandbox's folder (``native/packaging/stage_sandbox.py``): all of the app a program may read."""

    root: str

    @property
    def python(self) -> str:
        return os.path.join(self.root, "python", "python.exe")

    @property
    def student_start(self) -> str:
        return os.path.join(self.root, "runner", "student_start.py")

    @property
    def java_library(self) -> str:
        return os.path.join(self.root, "runner", "edubotics.jar")

    def java_program(self, program: str) -> str:
        return os.path.join(self.root, "jdk", "bin", program + ".exe")


def name_refusal(paths) -> Optional[str]:
    """Why Windows cannot hold these files beside each other, in German, or ``None``. The project comes from an editor that
    knows neither rule, and Windows would write one file over the other, or into a device, without a word."""
    seen: dict = {}
    for path in sorted(paths):
        parts = path.split("/")
        for depth, part in enumerate(parts, 1):
            if _RESERVED.fullmatch(part):
                return texts_de.RESERVED_NAME_DE.format(name=part)
            spelled = "/".join(parts[:depth])
            other = seen.setdefault(spelled.lower(), spelled)
            if other != spelled:
                return texts_de.SAME_NAME_DE.format(one=other, other=spelled)
    return None


class _BreakpointWriter(threading.Thread):
    """Hands the program its breakpoints, the newest set only and each as one whole line. The pipe can be full because the
    program does not read; then this thread waits, and nobody else."""

    def __init__(self, stream) -> None:
        super().__init__(daemon=True, name="breakpoints")
        self._stream = stream
        self._changed = threading.Condition()
        self._line: Optional[bytes] = None
        self._over = False
        self.start()

    def give(self, line: bytes) -> bool:
        with self._changed:
            if self._over:
                return False
            self._line = line
            self._changed.notify()
        return True

    def close(self) -> None:
        """After the program's end, which wakes a write that waits."""
        with self._changed:
            self._over = True
            self._changed.notify()

    def run(self) -> None:
        try:
            while True:
                with self._changed:
                    self._changed.wait_for(lambda: self._over or self._line is not None)
                    if self._over:
                        return
                    line, self._line = self._line, None
                while line:
                    line = line[self._stream.write(line):]
        except OSError:                      # the program is gone
            self.close()
        finally:
            self._stream.close()


class Run(supervisor.Run):
    """One program in the container; see ``supervisor.Run`` for its life."""

    def __init__(self, conn, envelope: dict, broker: "Broker") -> None:
        super().__init__(conn, envelope, "")
        self._container, self._runtime = broker.container, broker.runtime
        self._data_socket = envelope["rpc_pipe"]
        self.run_dir = os.path.join(self._container.folder, secrets.token_hex(4))      # short: paths end at 260
        self._refusal = name_refusal(self.files)
        self._job: Optional[win_spawn.Job] = None
        self._watcher: Optional[threading.Thread] = None
        self._breakpoints: Optional[_BreakpointWriter] = None
        self._allowed = win_limits.FOLDER_BYTES     # what the container's folder may hold
        self._ended_as: Optional[str] = None        # the limit that ended it: "memory" or "killed"
        self._ended_line: Optional[str] = None      # and what the student reads about it
        self._refused = False                       # it was refused memory a moment ago

    # ── what the robot tier hears ───────────────────────────────────────────

    def send(self, event: dict) -> None:
        """The end of a program that met a limit names it; what javac wrote as it died is no compile error."""
        if event["ev"] in ("exited", "compile_error") and self._ended_as is not None:
            if self._ended_line is not None:
                super().send({"ev": "stdout", "lines": [self._ended_line]})
            event = {"ev": "exited", "code": supervisor.KILLED_CODE, "kind": self._ended_as}
        elif event["ev"] == "exited" and self._killed.is_set():
            event["code"] = supervisor.KILLED_CODE
        elif event["ev"] == "exited" and event["code"] and self._was_out_of_memory():
            event["kind"] = "memory"         # it may have had none left to say so itself
        super().send(event)

    def _was_out_of_memory(self) -> bool:
        try:
            return self._refused or (self._job is not None and self._job.standing().fullest >= FULL)
        except OSError:
            return False

    # ── the platform ────────────────────────────────────────────────────────

    def _stage(self) -> tuple[int, str]:
        """Always answers that it went well: whatever did not is said to the student in its own words (``_refusal``)."""
        try:
            if not run_folder.renew(self._container.folder, win_spawn.open_container, STAGE_TRIES):
                _log.error("%s does not start: somebody holds a file of the last program open", self.run_id)
                self._refusal = self._refusal or texts_de.NOT_CLEAN_DE
            if self._refusal is None:
                for name, text in self.files.items():
                    path = os.path.join(self.run_dir, *name.split("/"))
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "x", encoding="utf-8", newline="\n") as file:
                        file.write(text)
            self._allowed += run_folder.bytes_below(self._container.folder, win_limits.FOLDER_BYTES)
            self._job = win_spawn.Job(win_limits.limits(self.language, os.cpu_count() or 1))
        except OSError as error:
            _log.error("%s could not be laid down (%s: %s)", self.run_id, type(error).__name__, error)
            full = error.errno == errno.ENOSPC or getattr(error, "winerror", None) in (39, 112)      # …_DISK_FULL
            self._refusal = texts_de.DRIVE_FULL_DE if full else texts_de.NOT_PREPARED_DE
            return 0, ""
        self._watcher = threading.Thread(target=self._watch, daemon=True, name="run-watch")
        self._watcher.start()
        return 0, ""

    def _spawn(self, argv: list[str], *, env: dict, cwd: str, stdout, stderr, inherit=()) -> win_spawn.Contained:
        if self._refusal is not None:
            super().send({"ev": "stdout", "lines": [self._refusal]})
            raise OSError(self._refusal)
        program = win_spawn.spawn(argv, container=self._container, job=self._job, cwd=cwd,
                                  env={**self._windows_names(), **env}, inherit=inherit,
                                  stderr_to_stdout=stderr == subprocess.STDOUT)
        if self._killed.is_set() or self._ended_as is not None:     # an end came while there was nothing to end
            self._job.terminate()
        return program

    def _windows_names(self) -> dict:
        """What every program of Windows needs: without SYSTEMROOT it finds no library, and without LOCALAPPDATA no contained
        process starts (error 203). Windows puts the container's own folders into the last three."""
        local = os.path.dirname(os.path.dirname(os.path.dirname(self._container.folder)))
        return {"SYSTEMROOT": os.environ["SYSTEMROOT"], "LOCALAPPDATA": local, "TEMP": self.run_dir, "TMP": self.run_dir}

    def _spawn_python(self) -> win_spawn.Contained:
        theirs, ours = win_spawn.pipe_to_child()
        try:
            program = self._spawn([self._runtime.python, "-I", "-X", "utf8", "-u", self._runtime.student_start, self.run_dir,
                                   str(theirs)], env=self._student_env(), cwd=self.run_dir, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, inherit=(theirs,))
        except BaseException:
            ours.close()
            raise
        finally:
            win_spawn.close_handle(theirs)
        self._breakpoints = _BreakpointWriter(ours)
        if self.breakpoints:
            self.set_breakpoints(self.breakpoints)
        return program

    def _compile_java(self) -> bool:
        flags = (*L.JAVA_FLAGS, *win_limits.java_flags(self.run_dir), *win_limits.JAVAC_LANGUAGE)
        # Never a bare -Xlint: one of its checks needs the drive's root, which the container may not list.
        return self._compile([self._runtime.java_program("javac"), *(f"-J{flag}" for flag in flags), "-g", "-encoding",
                              "UTF-8", "-d", self._classes(), "-cp", self._runtime.java_library, *self._java_sources()],
                             env={})

    def _spawn_java(self) -> win_spawn.Contained:
        return self._spawn([self._runtime.java_program("java"), *L.JAVA_FLAGS, *win_limits.java_flags(self.run_dir), "-cp",
                            os.pathsep.join((self._classes(), self._runtime.java_library)), "edubotics.Launcher", "Main",
                            *self._java_sources()],
                           env=self._student_env(), cwd=self.run_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def _classes(self) -> str:
        return os.path.join(self.run_dir, "out")

    def set_breakpoints(self, lines) -> bool:
        if self._breakpoints is None or not isinstance(lines, dict):
            return False
        line = supervisor.encode_frame_body({"lines": lines}) + b"\n"
        if len(line) > L.BREAKPOINT_LINE_MAX_BYTES:
            _log.warning("the breakpoints of %s take %d bytes, more than the program reads", self.run_id, len(line))
            return False
        return self._breakpoints.give(line)

    def _close_breakpoint_channel(self) -> None:
        if self._breakpoints is not None:
            self._breakpoints.close()

    def _kill(self, program: Optional[win_spawn.Contained]) -> None:
        if self._job is not None:
            self._job.terminate()
        if program is not None:
            try:
                program.wait(supervisor._WAIT_AFTER_KILL_S)
            except subprocess.TimeoutExpired:
                _log.error("the program %d did not end with its job", program.pid)

    def _remove(self) -> tuple[int, str]:
        if self._watcher is not None:
            self._watcher.join()             # it looks at process_done every WATCH_EVERY_S
        if self._job is not None:
            self._job.close()
        try:
            if not run_folder.renew(self._container.folder, win_spawn.open_container):
                return 1, "somebody holds a file of it open"
            left = run_folder.throw_away(self._container.folder)
        except OSError as error:
            return 1, f"{type(error).__name__}: {error}"
        return (1, f"out of reach, but still on the disk: {left}") if left else (0, "")

    # ── the limits a Job only reports, and the ones it does not have ────────

    def _watch(self) -> None:
        try:
            self._look_until_the_end()
        except Exception as error:   # noqa: BLE001 - whatever it is: a program nobody watches does not run on
            _log.error("%s is watched no more (%s: %s)", self.run_id, type(error).__name__, error)
            self._end("killed", texts_de.UNWATCHED_DE)

    def _look_until_the_end(self) -> None:
        """Ask the job itself how it stands, every ``WATCH_EVERY_S``. Its messages only make this quicker: Microsoft promises
        the delivery of none, and of a refused allocation Windows sends one for the whole life of a program."""
        refused_at = None
        measure_at, free = time.monotonic(), run_folder.free_bytes(self._container.folder)
        while not self.process_done.is_set() and self._ended_as is None:
            message = self._job.next_message(WATCH_EVERY_S)
            now, standing = time.monotonic(), self._job.standing()
            if message == win_spawn.ACTIVE_PROCESS_LIMIT or standing.turned_away:
                self._end("killed", texts_de.PROCESSES_DE.format(count=win_limits.MAX_PROCESSES))
            if refused_at is None and (message == win_spawn.JOB_MEMORY_LIMIT or standing.fullest >= FULL):
                refused_at = now
            self._refused = refused_at is not None
            if refused_at is not None and now - refused_at >= MEMORY_GRACE_S:
                # It got a MemoryError, caught it and runs on. Whoever was refused before half was taken asked for more than
                # the other half at one go, and may do without; anybody else had filled it, whatever the size of the pieces.
                refused_at = None
                if standing.fullest > 0.5:
                    self._end("memory", None)
            if now >= measure_at:
                measure_at = now + WATCH_EVERY_S
                # A file that was deleted while it is open has no name to find it by. What the program wrote is no proof, it
                # prints as well, and what the drive lost may be somebody else's: together they are.
                hidden = min(standing.written, free - run_folder.free_bytes(self._container.folder))
                if (hidden > win_limits.HIDDEN_BYTES
                        or run_folder.bytes_below(self._container.folder, self._allowed) > self._allowed):
                    self._end("killed", texts_de.FOLDER_DE.format(megabytes=win_limits.FOLDER_BYTES // win_limits.MIB))

    def _end(self, kind: str, line: Optional[str]) -> None:
        with self._state_lock:
            if self._killed.is_set() or self._ended_as is not None:
                return
            self._ended_line, self._ended_as = line, kind
        self._job.terminate()
        _log.info("%s was ended at a limit: %s", self.run_id, line or kind)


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
