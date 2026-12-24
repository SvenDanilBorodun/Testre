# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``edubotics_sandbox.win_spawn`` for a host that is not Windows (spec C, C6-03): the same names and arguments
(``test_sandbox_broker.py`` holds the two equal), a plain process where Windows has a contained one.

So the broker, today's supervisor under it, the student's side and the robot's library are the real ones, in real processes,
and only the wall is missing. What Windows would say about a job is put into ``Job.messages`` by the test. The pipe of a run
is a unix socket behind the name the container would open, and it is lost where Windows loses one (``ContainersFolder``); the
control pipe is the driver's model of C6-02 (``fake_win_pipes.Kernel``), in this process.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import queue
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import weakref

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "native" / "engine"))
sys.path.insert(0, str(REPO / "native" / "sandbox"))
import edubotics_sources  # noqa: E402
from edubotics_sandbox import self_test, win_spawn  # noqa: E402
from edubotics_sandbox.todays import code_transport  # noqa: E402

RUNNER = Path(edubotics_sources.abspath(edubotics_sources.CODE_RUNNER))
SERVER_TESTS = Path(edubotics_sources.abspath(edubotics_sources.SERVER_PACKAGE_PARENT)) / "test"
LOCAL = "\\\\.\\pipe\\LOCAL\\"
_todays_listener = code_transport.listen_for_run

# What the student's interpreter lacks here: Windows' C runtime, for as long as student_start.py needs it (its presence tells
# subprocess that it is on Windows). The breakpoint pipe's „handle" is its descriptor.
_CHILD = """
import runpy, sys, types
sys.modules["msvcrt"] = types.SimpleNamespace(open_osfhandle=lambda handle, flags: (sys.modules.pop("msvcrt"), handle)[1])
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


NOTHING_YET = win_spawn.Standing(turned_away=0, written=0)


class Job:
    """A process group per program instead of a Job Object."""

    made: list = []

    def __init__(self, limits) -> None:
        self.limits, self.messages, self.programs, self.closed = limits, queue.Queue(), [], False
        self.standing_now = NOTHING_YET      # what ``standing`` answers
        Job.made.append(self)

    def next_message(self, timeout_s: float):
        assert not self.closed, "a closed job was asked"
        with contextlib.suppress(queue.Empty):
            return self.messages.get(timeout=timeout_s)
        return None

    def standing(self):
        assert not self.closed, "a closed job was asked"
        return self.standing_now

    def terminate(self) -> None:
        assert not self.closed, "a closed job was ended"
        for program in self.programs:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(program.pid, signal.SIGKILL)

    def close(self) -> None:
        self.terminate()                     # KILL_ON_JOB_CLOSE
        self.closed = True
        self.programs.clear()                # a job holds no program: the last handle to one is the run's


class _Program(subprocess.Popen):
    """Ended with its job, a program has the code its job was given (``jobs.terminate``), not a signal's number."""

    def wait(self, timeout=None) -> int:
        if super().wait(timeout) == -signal.SIGKILL:
            self.returncode = 1
        return self.returncode

    def shared(self) -> int:
        return 0


class ContainersFolder:
    """What Windows keeps in its kernel for a container as long as a token of it lives, a program's until it has ended and
    the last handle to it is closed (run 51470047706). Pipes below ``LOCAL\\`` lie in it: one that is made while the folder
    is there is lost with it, for everybody and for good; one that is made while there is none is found by every later
    program. And a program may shut the folder against everybody (run 51482940508): then Windows starts none in the
    container until the folder is another one."""

    def __init__(self) -> None:
        self._now, self._tokens, self._lies_in, self.shut = None, set(), {}, False

    def token(self, owner) -> None:
        """One that lives as long as ``owner``."""
        mine = object()
        self._tokens.add(mine)
        self._now = self._now or object()
        weakref.finalize(owner, self._gone, mine)

    def _gone(self, token) -> None:
        self._tokens.discard(token)
        if not self._tokens:
            self._now, self.shut = None, False

    def made(self, pipe: str) -> None:
        if pipe.startswith(LOCAL):
            self._lies_in[pipe] = self._now

    def finds(self, pipe) -> bool:
        return self._lies_in.get(pipe) in (None, self._now)


containers_folder = ContainersFolder()


sockets: dict = {}                           # the pipe's name inside the container -> the unix socket
_folder = tempfile.TemporaryDirectory(prefix="eb-")          # where the sockets are; a unix socket's path is short


def spawn(argv: list, *, container, job: Job, cwd: str, env: dict, inherit=(), stderr_to_stdout: bool = False):
    if containers_folder.shut:
        raise PermissionError(5, "CreateProcessW failed")
    pipe = env.get("CODE_RPC_SOCKET")
    env = dict(env, CODE_RPC_SOCKET=sockets.get(pipe, "/nowhere") if containers_folder.finds(pipe) else "/nowhere")
    if os.path.basename(argv[0]) == "python.exe":
        argv = [sys.executable, "-I", "-X", "utf8", "-u", "-c", _CHILD, *argv[5:]]
    program = _Program(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT if stderr_to_stdout else subprocess.PIPE, pass_fds=tuple(inherit),
                       start_new_session=True)
    job.programs.append(program)
    containers_folder.token(program)
    return program


def open_container(folder: str):
    """Windows makes the container's folder with a temp folder in it, whether there is one already or not."""
    os.makedirs(os.path.join(folder, "Temp"), exist_ok=True)
    return win_spawn.Container(win_spawn.package_sid(), folder)


def pipe_to_child():
    theirs, ours = os.pipe()
    return theirs, open(ours, "wb", buffering=0)


def close_handle(handle: int) -> None:
    os.close(handle)


def listen_for_run(package_sid: str, max_instances: int):
    """The product's own, asked for the name it gives a run's pipe, and behind that name a unix socket the student's process,
    a real one, can reach."""
    made, name = _todays_listener(package_sid, max_instances)
    made.close()
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sockets[name] = os.path.join(_folder.name, str(len(sockets)))
    listener.bind(sockets[name])
    listener.listen(max_instances)
    containers_folder.made(name)
    return listener, name


def runtime(folder: Path, java_home=None) -> Path:
    """The sandbox's folder with this interpreter and, with ``java_home``, its JDK and the runner's library."""
    runner = folder / "runner"
    shutil.copytree(RUNNER / "lib", runner / "lib", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(RUNNER / "student_main.py", runner / "student_main.py")
    shutil.copyfile(REPO / "native" / "sandbox" / "edubotics_sandbox" / "student_start.py", runner / "student_start.py")
    # The limits of this process are the container's business, and on Windows the job's.
    (runner / "runner_limits.py").write_text((RUNNER / "runner_limits.py").read_text(encoding="utf-8")
                                             + "\n\ndef apply_rlimits(language):\n    pass\n", encoding="utf-8")
    if java_home:
        programs = folder / "jdk" / "bin"
        programs.mkdir(parents=True)
        for name in ("java", "javac"):
            script = programs / f"{name}.exe"
            script.write_text(f'#!/bin/sh\nexec "{java_home}/bin/{name}" "$@"\n', encoding="utf-8")
            script.chmod(0o755)
        subprocess.run([f"{java_home}/bin/javac", "-encoding", "UTF-8", "-d", str(folder / "classes"),
                        *map(str, sorted((RUNNER / "java").rglob("*.java")))], check=True, timeout=120)
        subprocess.run([f"{java_home}/bin/jar", "--create", "--file", str(runner / "edubotics.jar"), "-C",
                        str(folder / "classes"), "."], check=True, timeout=120)
    return folder


class Outside(self_test.Outside):
    """There is no wall here. So what the self-test must not reach is a port nobody listens on, near and far, and a file nobody
    made; a test that wants a hole in the wall puts the real thing back."""

    def __init__(self, folder: str) -> None:
        with socket.create_server(("127.0.0.1", 0)) as gone:
            self.port = gone.getsockname()[1]
        self.far = ("127.0.0.1", self.port)
        self.path = os.path.join(folder, "nirgends.txt")

    def __exit__(self, *_exc) -> None:
        pass

    def control(self) -> None:
        pass

    def touched(self, seconds: float = 0.0) -> bool:
        return False


def install(monkeypatch, broker, folder: str):
    """Put all of it where ``broker`` finds Windows, the container's folder at ``folder``, and answer the model of the pipe
    driver."""
    sys.path.insert(0, str(SERVER_TESTS))
    try:
        import fake_win_pipes
    finally:
        sys.path.remove(str(SERVER_TESTS))
    import ctypes

    kernel = fake_win_pipes.Kernel()
    Job.made.clear()
    monkeypatch.setenv("SYSTEMROOT", "C:\\Windows")
    for name in ("Job", "spawn", "pipe_to_child", "close_handle"):
        monkeypatch.setattr(broker.win_spawn, name, globals()[name])
    monkeypatch.setattr(self_test, "Outside", Outside)
    monkeypatch.setattr(broker.win_acl, "_lets_in", lambda sid, path: bool(os.stat(path).st_mode & stat.S_IRUSR))
    monkeypatch.setattr(broker.win_spawn, "open_container", lambda: open_container(folder))
    monkeypatch.setattr(broker.code_transport, "_winapi", kernel.winapi)
    monkeypatch.setattr(broker.code_transport, "listen_for_run", listen_for_run)
    monkeypatch.setattr(ctypes, "WinDLL", kernel.dll, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: kernel.last_error, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code=None, text="": fake_win_pipes.win_error(code, text), raising=False)
    broker.code_transport._api.cache_clear()
    return kernel
