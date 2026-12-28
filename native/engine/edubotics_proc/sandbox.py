# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station and the sandbox of the students' programs (spec C, C6-03) have to agree on: the container's name and SID
(the robot tier's ``CODE_PACKAGE_SID``), the broker's command line and the exit code that says „not on this PC". It is here
because the sandbox leans on the engine and the engine on nothing beside it (``test_import_roots.py``): the broker is a
process of its own. What the two say to each other is in ``edubotics_sandbox/broker.py``'s own words."""

from __future__ import annotations

import hashlib
import secrets
import struct

from edubotics_proc import spawn

CONTAINER_NAME = "EduBotics.Station.Sandbox"     # never another one: the installer's grant and every PC's profile hang on it
EXIT_UNAVAILABLE = 3


def package_sid() -> str:
    """The SID Windows gives the container on every PC and for every account: the first 28 bytes of the SHA-256 of its name
    in small letters."""
    digest = hashlib.sha256(CONTAINER_NAME.lower().encode("utf-16-le")).digest()
    return "-".join(map(str, ("S-1-15-2", *struct.unpack("<7I", digest[:28]))))


def named_pipe() -> dict[str, str]:
    """The name of the pipe the broker listens on, made up for one start: a variable of its environment and of the robot tier's."""
    return {"CODE_CONTROL_PIPE": rf"\\.\pipe\edubotics-code-{secrets.token_urlsafe(16)}"}


def broker_argv(control: int, runtime) -> list[str]:
    """``control``: the inherited end of the control channel; ``runtime``: the sandbox's folder (``stage_sandbox.py``)."""
    return spawn.python_argv("-m", "edubotics_sandbox.broker", "--control", str(control), "--runtime", str(runtime))
