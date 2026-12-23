# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The account's ``settings.json`` (spec C, C4-07, C4-08a; Appendix 4 B6). The standard library only.

One JSON object: the page's port and the settings of others, such as ``arm_trim``. What it holds is lost to nobody: a
writer takes ``locked``, reads, and stores everything it read with its own keys changed. Only a missing file is an empty
one. One that cannot be read, because a scanner or a backup has it open, is waited for and is then ``Unreadable``: the
station does not start and the file stays as it is. A damaged one (no JSON object; a power cut leaves zeros) is kept as
``settings.json.damaged-<n>``, said in German, and the account begins anew.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import sys
import time

from edubotics_runtime.logger import Logger

PATIENCE_S = 5.0         # for what another program holds open; also the longest wait for another station's write
POLL_S = 0.1
MOST_BYTES = 1_000_000   # a hundred times what the station writes; what is longer is damaged (every account may write kit.json)
UNREADABLE_DE = ("EduBotics kann nicht starten: Die Einstellungen dieses Windows-Kontos lassen sich gerade nicht lesen "
                 "({path}). Bitte EduBotics gleich noch einmal starten. Wenn das nicht hilft, bitte die IT ansprechen.")
DAMAGED_DE = ("Die Einstellungen von EduBotics waren beschädigt und wurden zurückgesetzt. Die alte Datei liegt daneben "
              "und heißt „{name}“.")
_LOGGER = Logger("edubotics_station")


class Unreadable(Exception):
    """The file is there and does not give up what it holds; the text is for the user."""

    def __init__(self, path: Path) -> None:
        super().__init__(UNREADABLE_DE.format(path=path))


@contextlib.contextmanager
def locked(path: Path):
    """No other writer reads, changes or moves the file meanwhile. Where the lock's file is not there and cannot be made,
    nobody can store anything either: there is nothing to protect, and no lock. One that is there and cannot be opened may
    be another writer's, so it is waited for like everything else here."""
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        lock = _patiently(lambda: _lock_file(path.with_name(path.name + ".lock")))
    except OSError as error:
        raise Unreadable(path) from error
    with lock or contextlib.nullcontext():              # closing it, or the end of the process, releases it
        if lock is not None:
            try:
                _patiently(lambda: _lock(lock.fileno()))
            except OSError as error:
                raise Unreadable(path) from error
        yield


def read(path: Path) -> dict:
    """What the file holds, ``{}`` without one."""
    try:
        raw = _patiently(lambda: path.read_bytes() if path.stat().st_size <= MOST_BYTES else b"")
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise Unreadable(path) from error
    with contextlib.suppress(ValueError, RecursionError):
        content = json.loads(raw)
        if isinstance(content, dict):
            return content
    number = 1
    while (kept := path.with_name(f"{path.name}.damaged-{number}")).exists():
        number += 1
    try:
        _patiently(lambda: os.rename(path, kept))
    except OSError as error:
        raise Unreadable(path) from error
    _LOGGER.warning("[WARNUNG] " + DAMAGED_DE.format(name=kept.name))
    return {}


def store(path: Path, content: dict) -> None:
    """Replace the file with ``content``, whole or not at all, also when the power goes; ``OSError`` when not."""
    new = path.with_name(path.name + ".new")
    try:
        with open(new, "w", encoding="ascii") as file:
            json.dump({"schema": 1, **content}, file, indent=1)
            file.flush()
            os.fsync(file.fileno())
        _patiently(lambda: os.replace(new, path))
    except OSError:
        with contextlib.suppress(OSError):
            new.unlink(missing_ok=True)
        raise


def _patiently(action):
    """``action()``, tried again for ``PATIENCE_S`` while the system refuses it."""
    end = time.monotonic() + PATIENCE_S
    while True:
        try:
            return action()
        except FileNotFoundError:
            raise
        except OSError:
            if time.monotonic() >= end:
                raise
        time.sleep(POLL_S)


def _lock_file(path: Path):
    """The open file, ``None`` when it is not there and cannot be made."""
    try:
        return open(path, "ab")
    except OSError:
        try:
            os.stat(path)
        except FileNotFoundError:
            return None
        raise


def _lock(number: int) -> None:
    """Take the exclusive lock of an open file, or ``OSError`` at once."""
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(number, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(number, fcntl.LOCK_EX | fcntl.LOCK_NB)
