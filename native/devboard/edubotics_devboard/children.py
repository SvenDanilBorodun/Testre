# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A module of ``native/`` as a real child process that holds ends of its parent's pipes (spec B, B14; dev/CI only,
never shipped).

The child starts as the station starts its own (``edubotics_proc.spawn``): isolated, with exactly the handles named, on
Windows in a job that ends with this process. So what a test sees of the inherited end is what the product's arm link
gets, on both systems. It finds its modules through its own command line: the interpreter the app ships on Windows
ignores PYTHONPATH.
"""

from __future__ import annotations

import os
import sys
import threading

_NATIVE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
PATHS = [os.path.join(_NATIVE, *parts) for parts in (("devboard",), ("armlink",), ("protocol",), ("firmware", "host"))]
KILLED_WITHIN_S = 30.0
_ENGINE = os.path.join(_NATIVE, "engine")
if _ENGINE not in sys.path:
    sys.path.append(_ENGINE)

from edubotics_proc import spawn  # noqa: E402


class Child:
    """A started child; ``said`` is every line it wrote, to stdout or stderr; one that crashes says where."""

    def __init__(self, argv, ends=(), env=None):
        self.process = spawn.spawn_child(argv, inherit_handles=[end.fileno() for end in ends], env=env)
        self.said = []
        for stream in (self.process.stdout, self.process.stderr):
            threading.Thread(target=self._pump, args=(stream,), daemon=True).start()

    def _pump(self, stream):
        with stream:
            for line in stream:
                self.said.append(line.decode("utf-8", "replace").rstrip())

    def poll(self):
        return self.process.poll()

    def wait(self, timeout):
        return self.process.wait(timeout)

    def kill(self):
        """Ended at once, as by the task manager or a crash; gone when this returns."""
        self.process.kill()
        self.process.wait(KILLED_WITHIN_S)


def start_code(code, *args, ends=(), env=None) -> Child:
    """``code`` with ``args`` in ``sys.argv[1:]``; ``ends``: connections or sockets the child inherits by their number."""
    return Child(spawn.python_argv("-c", f"import faulthandler, sys; faulthandler.enable(); sys.path[:0] = {PATHS!r}\n{code}", *map(str, args)), ends, env)


def start_module(name, *args, ends=(), env=None) -> Child:
    """``python -m name args``."""
    return start_code(f"import runpy; runpy.run_module({name!r}, run_name='__main__', alter_sys=True)", *args, ends=ends, env=env)


def start_arm_link(end, *args, env=None) -> Child:
    """The arm link with the soft board in it (``armlink_child``) at ``end`` of a pipe; the caller closes its own copy."""
    return start_module("edubotics_devboard.armlink_child", "--ipc-handle", end.fileno(), *args, ends=[end], env=env)
