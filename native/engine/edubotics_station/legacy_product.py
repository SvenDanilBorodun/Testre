# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether the earlier product, the one with WSL, is on this PC, and what its school is told (spec C, C7-05). The standard
library only.

Nothing is taken over from it (owner Q-C3): what was recorded there has to be uploaded by the earlier version itself, before
somebody uninstalls it. So this looks and says, and touches nothing: two keys of the registry are read and one file is asked
for. No process is started, least of all ``wsl.exe``, which starts a virtual machine, or offers to install WSL on a PC that
has none.

Three signals, each yes, no or ``None`` for „Windows does not say“, which is never taken for a no:

* the program is installed, for every account of the PC;
* this account has its disk with the recordings, a WSL distribution of its own;
* this account has used it, whether or not it is still there: an uninstall leaves the settings file behind.
"""

from __future__ import annotations

import os
from pathlib import Path

from edubotics_station import policy

PRESENT, ABSENT, UNKNOWN = "present", "absent", "unknown"
# What there is to say, by its name in ``texts_de.LEGACY_PRODUCT_DE``; "" where there is nothing.
FOUND, MAYBE, DATA_ONLY, GONE = "found", "maybe", "data only", "gone"
UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{B7E3F2A1-8C4D-4E5F-9A6B-1D2E3F4A5B6C}_is1"
LXSS = r"Software\Microsoft\Windows\CurrentVersion\Lxss"             # one key below it for each distribution of the account
DISTRO = "EduBotics"
SETTINGS = ".env"


def now() -> tuple:
    """``detect`` on this PC, at this moment."""
    try:
        import winreg
    except ImportError:                      # development
        return ABSENT, ""
    return detect(winreg, os.stat, Path(os.environ["LOCALAPPDATA"]))


def detect(registry, stat, local) -> tuple:
    """``(state, what there is to say)``. ``registry`` is ``winreg``, ``stat`` ``os.stat`` and ``local`` the account's
    ``%LOCALAPPDATA%``."""
    views = (registry.KEY_WOW64_32KEY, registry.KEY_WOW64_64KEY)     # its installer writes into the first
    installed = _any(_asked(lambda view=view: _is_installed(registry, view)) for view in views)
    has_disk = _asked(lambda: _has_a_disk(registry))
    was_used = _asked(lambda: _is_there(stat, local / policy.OTHER_PRODUCT / SETTINGS))
    signals = (installed, has_disk, was_used)
    state = {True: PRESENT, None: UNKNOWN, False: ABSENT}[_any(signals)]
    if installed:
        return state, FOUND
    if None in signals:                      # „it is there“ and „it is gone“ would both be guesses
        return state, MAYBE
    if has_disk:
        return state, DATA_ONLY
    return state, GONE if was_used else ""


def _is_installed(registry, view: int) -> bool:
    with registry.OpenKey(registry.HKEY_LOCAL_MACHINE, UNINSTALL, 0, registry.KEY_READ | view):
        return True


def _is_there(stat, path) -> bool:
    stat(path)
    return True


def _has_a_disk(registry):
    with registry.OpenKey(registry.HKEY_CURRENT_USER, LXSS, 0, registry.KEY_READ) as distributions:
        names = [registry.EnumKey(distributions, number) for number in range(registry.QueryInfoKey(distributions)[0])]
        return _any(_asked(lambda name=name: _name_of(registry, distributions, name) == DISTRO) for name in names)


def _name_of(registry, distributions, name: str) -> str:
    with registry.OpenKey(distributions, name, 0, registry.KEY_READ) as distribution:
        return registry.QueryValueEx(distribution, "DistributionName")[0]


def _asked(question):
    """The answer of ``question()``: what is not there is a no, and any other refusal of Windows' is no answer."""
    try:
        return question()
    except FileNotFoundError:
        return False
    except OSError:
        return None


def _any(answers):
    """Whether one of them is a yes; ``None`` when none is and one is no answer."""
    answers = list(answers)
    return True if True in answers else None if None in answers else False
