# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Smart App Control and a build nobody has signed (spec C, C7-01; owner OQ-C2). The standard library only.

Switched on, it blocks every program it does not know, one file at a time and in the middle of a lesson; while it evaluates a PC it
can switch itself on. So a trial version starts only where it is off, and asks at every start. What cannot be read decides nothing: a
file that is blocked later has a sentence of its own."""

from __future__ import annotations

import json
from pathlib import Path
import sys

KEY = r"SYSTEM\CurrentControlSet\Control\CI\Policy"
NAME = "VerifiedAndReputablePolicyState"
OFF, ON, EVALUATION = 0, 1, 2


def state():
    """What Windows has written down, ``None`` where there is nothing."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, NAME)[0]
    except OSError:
        return None


def is_signed(home: Path) -> bool:
    """What the build wrote of itself; a checkout is no build and is never refused."""
    try:
        return json.loads((home / "build.json").read_bytes())["signed"] is not False
    except (OSError, ValueError, KeyError, TypeError):
        return True


def forbids(home: Path) -> bool:
    return not is_signed(home) and state() in (ON, EVALUATION)
