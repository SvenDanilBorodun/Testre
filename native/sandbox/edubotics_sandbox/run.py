# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One program of a student's in the container (spec C, C6-03).

**What a run does is today's supervisor's** (``runner/supervisor.py``: the frames, the order of a run, the output pumps, the
connection that is its life). Here is only what Windows does differently: a program is started by ``win_spawn``, watched by
``_watch``, and leaves a folder that ``run_folder`` puts away.
"""

from __future__ import annotations

import errno
import logging
import os
import re
import secrets
import subprocess
import threading
import time
from typing import NamedTuple, Optional

from edubotics_sandbox import run_folder, texts_de, win_limits, win_spawn
from edubotics_sandbox.todays import L, supervisor


WATCH_EVERY_S = 0.25                         # the folder is measured this often; a fast disk takes 500 MB in it
MEMORY_GRACE_S = 1.0                         # a program that met its MemoryError has this long to end by itself
FULL = 31 / 32                               # of its memory: as good as refused, whether anybody said so or not
STAGE_TRIES = 5                              # for a new folder: the robot tier waits two seconds for „started"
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

    def __init__(self, conn, envelope: dict, broker) -> None:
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
        """The end of a program that met a limit names it, and so does one that was never started; what javac wrote as it died
        is no compile error."""
        if event["ev"] in ("exited", "compile_error") and self._ended_as is not None:
            if self._ended_line is not None:
                super().send({"ev": "stdout", "lines": [self._ended_line]})
            event = {"ev": "exited", "code": supervisor.KILLED_CODE, "kind": self._ended_as}
        elif event["ev"] == "exited" and self._killed.is_set():
            event["code"] = supervisor.KILLED_CODE
        elif event["ev"] == "exited" and self._refusal is not None:
            event["kind"] = "refused"        # nothing was started, so nothing „ended with an error" either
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
            if run_folder.free_bytes(self._container.folder) < win_limits.FREE_FLOOR_BYTES:
                self._refusal = self._refusal or texts_de.DRIVE_FULL_DE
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
            self.send({"ev": "stdout", "lines": [self._refusal]})
            raise OSError(self._refusal)
        program = win_spawn.spawn(argv, container=self._container, job=self._job, cwd=cwd,
                                  env={**self._windows_names(), **env}, inherit=inherit,
                                  stderr_to_stdout=stderr == subprocess.STDOUT)
        if self._killed.is_set() or self._ended_as is not None:     # an end came while there was nothing to end
            self._job.terminate()
        return program

    def _windows_names(self) -> dict:
        """What every program of Windows needs: without SYSTEMROOT it finds no library, and without LOCALAPPDATA no contained
        process starts (error 203); Windows puts the container's own folders into it and the temp folder's two names. The
        rest is what a lesson finds in today's container: a Python it starts itself writes its umlauts, ``os.system`` finds
        its shell, and there is a home and a user, neither of them the student's own."""
        local = os.path.dirname(os.path.dirname(os.path.dirname(self._container.folder)))
        root = os.environ["SYSTEMROOT"]
        return {"SYSTEMROOT": root, "LOCALAPPDATA": local, "TEMP": self.run_dir, "TMP": self.run_dir, "PYTHONUTF8": "1",
                "COMSPEC": root + "\\System32\\cmd.exe", "USERPROFILE": self.run_dir, "USERNAME": "runner"}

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
        flags = (*L.JAVA_FLAGS, *win_limits.java_flags(self.run_dir))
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
        with self._kill_lock:                # a „Stopp" that comes this late finds no job
            job, self._job = self._job, None
        if job is not None:
            job.close()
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
                left = run_folder.free_bytes(self._container.folder)
                hidden = min(standing.written, free - left)
                if left < win_limits.FREE_FLOOR_BYTES:
                    self._end("killed", texts_de.DRIVE_FULL_DE)
                elif (hidden > win_limits.HIDDEN_BYTES
                        or run_folder.bytes_below(self._container.folder, self._allowed) > self._allowed):
                    self._end("killed", texts_de.FOLDER_DE.format(megabytes=win_limits.FOLDER_BYTES // win_limits.MIB))

    def _end(self, kind: str, line: Optional[str]) -> None:
        with self._state_lock:
            if self._killed.is_set() or self._ended_as is not None:
                return
            self._ended_line, self._ended_as = line, kind
        self._job.terminate()
        _log.info("%s was ended at a limit: %s", self.run_id, line or kind)
