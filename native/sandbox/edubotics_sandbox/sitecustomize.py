# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What every Python in the container does at its start, those a program starts itself included (spec C, C6-03; staged into
the student's ``Lib``, ``native/packaging/stage_sandbox.py``).

Python's library makes its pipes, ``multiprocessing``'s and those of ``asyncio``'s processes, under ``\\\\.\\pipe\\``, where a
container may make none (run 51416650373: „Access is denied"). It has a place of its own, ``LOCAL\\``. The robot's pipe is
made outside, by the robot side, and keeps its name.
"""

import _winapi

_PIPES, _OURS = "\\\\.\\pipe\\", "\\\\.\\pipe\\LOCAL\\"
_THE_ROBOTS = _PIPES + "edubotics-rpc-"


def _in_its_own_place(call):
    def named(name, *rest):
        if name.startswith(_PIPES) and not name.startswith((_OURS, _THE_ROBOTS)):
            name = _OURS + name[len(_PIPES):]
        return call(name, *rest)
    return named


_winapi.CreateNamedPipe = _in_its_own_place(_winapi.CreateNamedPipe)
_winapi.CreateFile = _in_its_own_place(_winapi.CreateFile)
_winapi.WaitNamedPipe = _in_its_own_place(_winapi.WaitNamedPipe)
