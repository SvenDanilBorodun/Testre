# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How every native process starts another (spec C, C4-05; Appendix 4 B1.3, F-14). The standard library only.

``spawn_child`` is the ONE start site of the host, the station, the robot tier and the sandbox broker
(``test_spawn_child.py``'s AST fence finds no other process start in ``native/engine``, ``native/capture``,
``native/host`` or ``native/sandbox``, but for a student's program, whose container needs more than ``subprocess`` can
carry: ``edubotics_sandbox/win_spawn.py``; the server package starts its own three workers through its
``utils/platform_compat.py``, in Job Objects of ``jobs.py`` too).
Every child gets:

* no console window: ``CREATE_NO_WINDOW`` on Windows, so the child of a ``pythonw`` host opens none;
* defined standard handles, never the parent's: stdin a pipe that carries ``stdin_lines`` - the secrets (the
  internal secret, a one-time key, the capture preamble), never in ``argv`` or the environment - and is closed
  after them (``keep_stdin``: stays open for the caller's later lines), or NUL without them; stdout and stderr pipes,
  which the PARENT must read (C4-08a pumps them into the rotating log and the Protokoll). So a child of a ``pythonw`` parent, whose own ``sys.stdout`` is ``None``, still
  has its streams. The secrets are written before ``spawn_child`` returns, while nobody reads the child's output
  yet, so together they take at most ``STDIN_MAX_BYTES``: 512, POSIX's least ``PIPE_BUF``, which an empty pipe
  takes in one write on every platform (Linux and macOS hold 64 KiB; ``subprocess`` creates the Windows pipe
  with ``CreatePipe(None, 0)``, the system's default buffer). They are a few tokens of 43-64 characters; more
  is refused before anything starts, since a child that writes its stderr first would deadlock both;
* the handles in ``inherit_handles`` and no other beyond the three standard ones (``close_fds``; on Windows the explicit
  handle list ``STARTUPINFO.lpAttributeList['handle_list']``, each made inheritable for the start only; on POSIX
  ``pass_fds``, which keeps each number);
* with ``kill_on_close`` (the default) a place in the parent's kill-on-close Job Object from its first instruction
  (``jobs.py``: started suspended, assigned, resumed). The host passes ``False`` for the station (C4-12). On POSIX
  the flag changes nothing: there the end of its control channel tells a child that its parent is gone.

``python_argv`` is the command line of a Python child: the running interpreter with ``-X utf8 -I`` (UTF-8 mode;
isolated: no PYTHON* variable, no user site, no script directory or current directory on ``sys.path``). Under
``pythonw.exe`` (the host) it is ``python.exe`` beside it, as Appendix 4 B1 starts every child: a console program,
whose console has no window. The staged Windows interpreter's ``._pth`` ignores PYTHONUTF8 and PYTHONPATH anyway, so
a child gets its import path from that file or in its own code, never from the environment.
"""

from __future__ import annotations

import os
import subprocess
import sys

from edubotics_proc import jobs

CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000
# Windows' priority classes. ``REALTIME`` (0x100) is not here and never will be: it takes the mouse, the keyboard and the disk their turn.
NORMAL, BELOW_NORMAL, ABOVE_NORMAL, HIGH = 0x00000020, 0x00004000, 0x00008000, 0x00000080
# The one order on a PC that has more to do than it can: what holds the arm, then what the student sees and presses, then every other program.
# Whoever moves one of ours moves it in this order, or „Stoppen“ waits behind an update, or the arm behind the page.
HOLDS_THE_ARM, STUDENT_SEES = HIGH, ABOVE_NORMAL
STDIN_MAX_BYTES = 512
ABANDON_WAIT_S = 10.0      # a killed child that never ran: unmeasured until the Windows leg runs this path


def this_process_goes(priority: int) -> None:
    """On Windows, for a process nobody of ours starts (the window's). What it starts does not get it: Windows hands only a lowered class down."""
    if sys.platform != "win32":
        return
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    if not kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), priority):
        raise ctypes.WinError(ctypes.get_last_error(), "SetPriorityClass failed")


def python_argv(*args: str) -> list[str]:
    """``python -X utf8 -I <args>`` with the running interpreter (its ``python.exe`` under ``pythonw.exe``)."""
    interpreter = sys.executable
    if os.path.basename(interpreter).lower() == "pythonw.exe":
        interpreter = os.path.join(os.path.dirname(interpreter), "python.exe")
    return [interpreter, "-X", "utf8", "-I", *args]


def spawn_child(argv, *, inherit_handles=(), stdin_lines=(), env=None, kill_on_close: bool = True,
                priority: int = 0, keep_stdin: bool = False) -> subprocess.Popen:
    """Start ``argv`` as described in the module docstring; answer its ``Popen`` (``stdout`` and ``stderr`` are
    pipes the caller must read). ``env`` is the child's whole environment (``None``: this process's).
    ``priority``: Windows' class of the child, every thread of it in it from its first instruction; 0: normal, or its
    parent's if that is below normal, the one class a child inherits. On POSIX the caller's ``argv`` starts with ``nice``
    instead. ``keep_stdin``: ``child.stdin`` stays open after
    ``stdin_lines``; the caller writes to it and closes it, and the child waits on it through a stream of its own
    (``platform_compat.own_stdin``), or Windows stops its libraries while they load."""
    lines = [line.encode("utf-8") + b"\n" for line in stdin_lines]
    if any(line.count(b"\n") != 1 for line in lines):
        raise ValueError("a stdin line must not contain a newline")
    if sum(map(len, lines)) > STDIN_MAX_BYTES:
        raise ValueError(f"the stdin lines take {sum(map(len, lines))} bytes, more than STDIN_MAX_BYTES "
                         f"({STDIN_MAX_BYTES})")
    options = {"stdin": subprocess.PIPE if lines else subprocess.DEVNULL, "stdout": subprocess.PIPE,
               "stderr": subprocess.PIPE, "close_fds": True, "env": env}
    inherit = [int(number) for number in inherit_handles]
    if sys.platform == "win32":
        options["creationflags"] = CREATE_NO_WINDOW | (CREATE_SUSPENDED if kill_on_close else 0) | priority
        if inherit:
            options["startupinfo"] = subprocess.STARTUPINFO(lpAttributeList={"handle_list": list(inherit)})
        for handle in inherit:
            os.set_handle_inheritable(handle, True)
        try:
            child = subprocess.Popen(list(argv), **options)
        finally:
            for handle in inherit:
                os.set_handle_inheritable(handle, False)
        if kill_on_close:
            try:
                jobs.adopt_suspended(child._handle, child.pid)
            except BaseException:
                abandon(child)
                raise
    else:
        child = subprocess.Popen(list(argv), pass_fds=tuple(inherit), **options)
    if lines:                    # a child that ended before it read them: its exit code says why
        try:
            child.stdin.write(b"".join(lines))
            if keep_stdin:
                child.stdin.flush()
        except OSError:
            pass
        if keep_stdin:
            return child
        try:
            child.stdin.close()
        except OSError:
            pass
        child.stdin = None       # nothing more goes to the child (Python 3.12's communicate() flushed it and raised)
    return child


def abandon(child: subprocess.Popen) -> None:
    """End a child the job did not take, which never ran (it is suspended): kill it through its own handle
    (``TerminateProcess`` ends a suspended process too), wait for it, bounded, and close its three pipes."""
    try:
        child.kill()
    except OSError:
        pass
    try:
        child.wait(ABANDON_WAIT_S)
    except subprocess.TimeoutExpired:
        pass
    for stream in (child.stdin, child.stdout, child.stderr):
        if stream is not None:
            stream.close()
