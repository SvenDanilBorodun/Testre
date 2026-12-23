# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Windows sandbox for students' Python and Java programs (spec C, C6-03): ``broker`` stands outside it and starts,
watches and ends one program at a time; ``win_spawn`` is the wall (an AppContainer in a Job Object), ``win_limits`` what a
program may use, ``win_acl`` what it may read, ``student_start`` the first lines that run inside.

What the station needs is here: the container's SID (the robot tier's ``CODE_PACKAGE_SID``), the broker's command line and
the exit code that says „not on this PC". What it hands down and hears back is in ``broker``'s own words."""

from __future__ import annotations

import hashlib
import struct

from edubotics_proc import spawn

CONTAINER_NAME = "EduBotics.Station.Sandbox"     # never another one: the installer's grant and every PC's profile hang on it
EXIT_UNAVAILABLE = 3


def package_sid() -> str:
    """The SID Windows gives the container on every PC and for every account: the first 28 bytes of the SHA-256 of its name
    in small letters."""
    digest = hashlib.sha256(CONTAINER_NAME.lower().encode("utf-16-le")).digest()
    return "-".join(map(str, ("S-1-15-2", *struct.unpack("<7I", digest[:28]))))


def broker_argv(control: int, runtime) -> list[str]:
    """``control``: the inherited end of the control channel; ``runtime``: the sandbox's folder (``stage_sandbox.py``)."""
    return spawn.python_argv("-m", "edubotics_sandbox.broker", "--control", str(control), "--runtime", str(runtime))
