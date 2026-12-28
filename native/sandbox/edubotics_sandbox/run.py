# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One program of a student's in the container (spec C, C6-03).

**What a run does is today's supervisor's** (``runner/supervisor.py``: the frames, the order of a run, the output pumps, the
breakpoints, the connection that is its life). Here is only what Windows does differently: the folder, and how a program is
started, ended and held to the disk.

**Nothing starts without the whole room**: whatever of it is not there is told in ``_why``, and ``_spawn`` starts nothing then.
"""

from __future__ import annotations

import errno
import logging
import os
import secrets
import subprocess
import threading
import time
from typing import NamedTuple, Optional

from edubotics_sandbox import run_folder, texts_de, win_limits, win_spawn
from edubotics_sandbox.todays import L, supervisor


WATCH_EVERY_S = 0.25                         # the disk is looked at this often; a fast one takes 500 MB in it
STAGE_TRIES = 5                              # for a folder somebody holds, while the student waits
START_TRIES, START_PAUSE_S = 20, 0.1
# Windows' loader ends a program with one of these before its first line: what it needs cannot be read, is not there, or is none.
NEVER_BEGAN = {status - 2 ** 32 for status in (0xC0000022, 0xC000007B, 0xC0000135, 0xC0000142)}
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


class Run(supervisor.Run):
    """One program in the container; see ``supervisor.Run`` for its life."""

    def __init__(self, conn, envelope: dict, broker) -> None:
        super().__init__(conn, envelope, "")
        self._broker, self._runtime = broker, broker.runtime
        self._data_socket = envelope["rpc_pipe"]
        self._job: Optional[win_spawn.Job] = None
        self._program: Optional[win_spawn.Contained] = None         # the last one started: javac's or his own
        self._watcher: Optional[threading.Thread] = None
        self._why: Optional[tuple] = None    # „refused" or „killed", and what the student reads: we did not start it, or ended it

    def execute(self) -> None:
        super().execute()                    # from here on the next one may start
        if self._broker.container is not None:
            run_folder.throw_away(self._broker.container.folder)

    # ── what the robot tier hears ───────────────────────────────────────────

    def send(self, event: dict) -> None:
        """An end that is ours is told as such; what javac wrote as it died is no compile error."""
        if event["ev"] in ("exited", "compile_error"):
            if self._why is None and self._program is not None and self._program.returncode in NEVER_BEGAN:
                _log.error("%s: Windows ended %s with %#x before its first line", self.run_id, self._program.args[0],
                           self._program.returncode + 2 ** 32)
                self._why = "refused", self._not_here()
            if self._why is not None:
                kind, line = self._why
                super().send({"ev": "stdout", "lines": [line]})
                event = {"ev": "exited", "code": 1 if kind == "refused" else supervisor.KILLED_CODE, "kind": kind}
        super().send(event)

    def _not_here(self) -> str:
        return texts_de.NOT_HERE_DE.format(language=self.language.capitalize())

    # ── the platform ────────────────────────────────────────────────────────

    def _stage(self) -> tuple[int, str]:
        """Always answers that it went well: what did not is told by the start that does not take place (``_why``)."""
        try:
            if not self._broker.make_room(STAGE_TRIES):
                self._why = "refused", texts_de.NOT_CLEAN_DE
                return 0, ""
            self._broker.clean = False
            self.run_dir = os.path.join(self._broker.container.folder, secrets.token_hex(4))        # short: paths end at 260
            for name, text in self.files.items():
                path = os.path.join(self.run_dir, *name.split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "x", encoding="utf-8", newline="\n") as file:
                    file.write(text)
            self._job = win_spawn.Job(win_limits.limits(self.language, os.cpu_count() or 1))
        except FileExistsError as error:
            self._why = "refused", texts_de.SAME_NAME_DE.format(name=os.path.relpath(error.filename, self.run_dir))
            return 0, ""
        except OSError as error:
            _log.error("%s could not be laid down (%s: %s)", self.run_id, type(error).__name__, error)
            full = error.errno == errno.ENOSPC or getattr(error, "winerror", None) in (39, 112)      # …_DISK_FULL
            self._why = "refused", texts_de.DRIVE_FULL_DE if full else self._not_here()
            return 0, ""
        self._watcher = threading.Thread(target=self._watch, daemon=True, name="run-watch")
        self._watcher.start()
        return 0, ""

    def _spawn(self, argv: list[str], *, env: dict, cwd: str, stdout, stderr, inherit=()) -> win_spawn.Contained:
        if self._why is not None:
            raise OSError(self._why[1])
        # The folders Windows keeps in its kernel for a container go with its last program, in Windows' own time, and a program
        # may have shut them against everybody: until they are gone the next start is refused.
        for attempt in range(START_TRIES):
            try:
                self._program = win_spawn.spawn(argv, container=self._broker.container, job=self._job, cwd=cwd,
                                                env={**self._windows_names(), **env}, inherit=inherit,
                                                stderr_to_stdout=stderr == subprocess.STDOUT)
                break
            except OSError as error:
                if not isinstance(error, PermissionError) or attempt + 1 == START_TRIES or self._killed.is_set():
                    self._why = "refused", self._not_here()
                    raise
                time.sleep(START_PAUSE_S)
        if self._killed.is_set() or self._why is not None:          # an end came while there was nothing to end
            self._job.terminate()
        return self._program

    def _windows_names(self) -> dict:
        """What every program of Windows needs: without SYSTEMROOT it finds no library, and without LOCALAPPDATA no contained
        process starts (error 203); Windows puts the container's own folders into it and the temp folder's two names. The
        rest is what a lesson finds in today's container: a Python it starts itself writes its umlauts, ``os.system`` finds
        its shell, and there is a home and a user, neither of them the student's own."""
        root = os.environ["SYSTEMROOT"]
        return {"SYSTEMROOT": root, "LOCALAPPDATA": self._broker.container.local, "TEMP": self.run_dir, "TMP": self.run_dir,
                "PYTHONUTF8": "1", "COMSPEC": root + "\\System32\\cmd.exe", "USERPROFILE": self.run_dir, "USERNAME": "runner"}

    def _spawn_python(self) -> win_spawn.Contained:
        theirs, ours = win_spawn.pipe_to_child()
        try:
            program = self._spawn([self._runtime.python, "-I", "-X", "utf8", "-u", self._runtime.student_start, self.run_dir,
                                   str(theirs)], env=self._student_env(), cwd=self.run_dir, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, inherit=(theirs,))
        except OSError:
            os.close(ours)
            raise
        finally:
            win_spawn.close_handle(theirs)
        with self._state_lock:
            self._bp_write_fd = ours
        if self.breakpoints:
            self.set_breakpoints(self.breakpoints)
        return program

    def set_breakpoints(self, lines) -> bool:
        if isinstance(lines, dict):
            self.breakpoints = lines         # one set before the program is there comes with its start
        return super().set_breakpoints(lines)

    def _compile_java(self) -> bool:
        flags = (*L.JAVA_FLAGS, *win_limits.java_flags(self.run_dir), *L.JAVAC_GERMAN_FLAGS)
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

    def _kill(self, program: Optional[win_spawn.Contained]) -> None:
        if self._job is not None:
            self._job.terminate()
        if program is not None:
            try:
                program.wait(supervisor._WAIT_AFTER_KILL_S)
            except subprocess.TimeoutExpired:
                _log.error("the program %d did not end with its job", program.pid)

    def _remove(self) -> tuple[int, str]:
        """The room for the next one is made while nobody waits for it."""
        if self._watcher is not None:
            self._watcher.join()
        with self._kill_lock:                # a „Stopp" that comes this late finds no job
            job, self._job = self._job, None
        self._proc = self._program = None    # with its handle the program's token goes, and with that the container's folders
        if job is not None:
            job.close()
        try:
            return (0, "") if self._broker.make_room() else (1, "somebody holds a file of it open")
        except OSError as error:
            return 1, f"{type(error).__name__}: {error}"

    # ── the disk ────────────────────────────────────────────────────────────

    def _watch(self) -> None:
        """Windows itself holds a program to its memory, its processes and its share of the processors, and nobody holds it to the
        disk. What it wrote is no proof, it prints as well, and what the drive lost may be somebody else's: together they are."""
        folder = self._broker.container.folder
        free = run_folder.free_bytes(folder)
        while not self.process_done.wait(WATCH_EVERY_S) and self._why is None:
            left = run_folder.free_bytes(folder)
            if left < win_limits.FREE_FLOOR_BYTES:
                self._end(texts_de.DRIVE_FULL_DE)
            elif min(self._job.written(), free - left) > win_limits.WRITTEN_BYTES:
                self._end(texts_de.WRITTEN_DE.format(megabytes=win_limits.WRITTEN_BYTES // win_limits.MIB))

    def _end(self, line: str) -> None:
        with self._state_lock:
            if self._killed.is_set():
                return
            self._why = "killed", line
        self._job.terminate()
        _log.info("%s was ended: %s", self.run_id, line)
