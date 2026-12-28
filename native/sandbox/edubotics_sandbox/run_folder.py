# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one folder a program may write (spec C, C6-03 item 5; owner R1): a new one for every program.

It is the container's own (``%LOCALAPPDATA%\\Packages\\<name>\\AC``), with the run's folder and the temp folder Windows forces
on every contained process in it. Nothing is tidied up in place: the whole package folder, on which no program has a right,
gets a name nobody can guess, and Windows makes a new one. So whatever a program left, hid or locked reaches no later one,
and what of it does not go stays on the disk out of every program's reach.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import sys
import time

from edubotics_sandbox import win_spawn

RENEW_TRIES, RENEW_PAUSE_S = 20, 0.1         # a scanner holds a new file for a moment


def free_bytes(folder: str) -> int:
    """What the drive has left."""
    return shutil.disk_usage(folder).free


def renew(folder: str, tries: int = RENEW_TRIES) -> bool:
    """Give the next program a folder no earlier one ever saw. ``False`` when somebody holds something in the old one open:
    Windows moves no folder with an open file in it, and a program beside it could read that file."""
    for attempt in range(tries):
        if attempt:
            time.sleep(RENEW_PAUSE_S)
        try:
            _move_away(os.path.dirname(folder))
        except FileNotFoundError:            # somebody cleaned up, or a broker died in between
            pass
        except PermissionError:
            continue
        win_spawn.open_container()
        return True
    return False


def _move_away(package: str) -> None:
    os.rename(package, f"{package}-{secrets.token_hex(16)}")


def throw_away(folder: str) -> None:
    """Delete what ``renew`` moved away, a dead broker's as well, as far as it goes. ``rmtree`` follows no junction."""
    parent, name = os.path.split(os.path.dirname(folder))
    for entry in os.listdir(parent):
        if re.fullmatch(re.escape(name) + "-[0-9a-f]{32}", entry):
            path = os.path.join(parent, entry)
            shutil.rmtree("\\\\?\\" + path if sys.platform == "win32" else path, ignore_errors=True)     # also a path beyond 260 characters
