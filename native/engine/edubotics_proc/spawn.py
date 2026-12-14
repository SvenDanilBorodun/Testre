# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How every native process starts another (spec C, C4-05; Appendix 4 B1.3, F-14). The standard library only.

``spawn_child`` is the ONE start site of the host, the station, the robot tier and the sandbox broker
(``test_spawn_child.py``'s AST fence finds no other process start in ``native/engine``, ``native/capture``,
``native/host`` or ``native/sandbox``; the server package's own three workers are wrapped where they start, C5-05).
Every child gets:

* no console window: ``CREATE_NO_WINDOW`` on Windows, so the child of a ``pythonw`` host opens none;
* defined standard handles, never the parent's: stdin a pipe that carries ``stdin_lines`` - the secrets (the
  internal secret, a one-time key, the capture preamble), never in ``argv`` or the environment - and is closed
  after them, or NUL without them; stdout and stderr pipes, which the PARENT must read (C4-08a pumps them into the
  rotating log and the Protokoll). So a child of a ``pythonw`` parent, whose own ``sys.stdout`` is ``None``, still
  has its streams;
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


def python_argv(*args: str) -> list[str]:
    """``python -X utf8 -I <args>`` with the running interpreter (its ``python.exe`` under ``pythonw.exe``)."""
    interpreter = sys.executable
    if os.path.basename(interpreter).lower() == "pythonw.exe":
        interpreter = os.path.join(os.path.dirname(interpreter), "python.exe")
    return [interpreter, "-X", "utf8", "-I", *args]


def spawn_child(argv, *, inherit_handles=(), stdin_lines=(), env=None,
                kill_on_close: bool = True) -> subprocess.Popen:
    """Start ``argv`` as described in the module docstring; answer its ``Popen`` (``stdout`` and ``stderr`` are
    pipes the caller must read). ``env`` is the child's whole environment (``None``: this process's)."""
    lines = [line.encode("utf-8") + b"\n" for line in stdin_lines]
    if any(line.count(b"\n") != 1 for line in lines):
        raise ValueError("a stdin line must not contain a newline")
    options = {"stdin": subprocess.PIPE if lines else subprocess.DEVNULL, "stdout": subprocess.PIPE,
               "stderr": subprocess.PIPE, "close_fds": True, "env": env}
    inherit = [int(number) for number in inherit_handles]
    if sys.platform == "win32":
        options["creationflags"] = CREATE_NO_WINDOW | (CREATE_SUSPENDED if kill_on_close else 0)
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
                jobs.adopt_suspended(child.pid)
            except BaseException:
                child.wait()
                raise
    else:
        child = subprocess.Popen(list(argv), pass_fds=tuple(inherit), **options)
    if lines:                    # a child that ended before it read them: its exit code says why
        try:
            child.stdin.write(b"".join(lines))
        except OSError:
            pass
        try:
            child.stdin.close()
        except OSError:
            pass
    return child
