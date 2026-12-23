# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one folder a program may write (spec C, C6-03 item 5; owner R1): counted while it runs, emptied before and after.

It is the container's own (``%LOCALAPPDATA%\\Packages\\<name>\\AC``), with the run's folder and the temp folder Windows forces
on every contained process in it. A program can write anywhere below, so all of it is counted and all of it is emptied, or
a file would pass from one student of a shared Windows account to the next.

The broker does this with the user's own rights, over a tree a hostile program laid out. So nothing here ever follows a
link: a junction to the student's Documents is one entry, removed as one entry.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import stat
import sys
import time

from edubotics_sandbox import win_acl, win_api

SMALLEST_BYTES = 16 * 1024                   # what an entry counts at least: a million empty files are too much as well
TEMP = "Temp"                                # Windows points TEMP here; a contained process fails without it
REMOVE_TRIES, REMOVE_PAUSE_S = 20, 0.1       # a scanner holds a new file for a moment


def is_link(path: str) -> bool:
    """A symbolic link, a junction or any other place that leads somewhere else."""
    return _leads_away(os.lstat(path))


def _leads_away(found: os.stat_result) -> bool:
    return stat.S_ISLNK(found.st_mode) or bool(getattr(found, "st_file_attributes", 0) & 0x400)     # REPARSE_POINT


def require_own(folder: str) -> None:
    """Refuse a container folder that leads elsewhere: a program that managed that would have the broker empty it there."""
    for path in (folder, os.path.dirname(folder)):
        if is_link(path):
            raise OSError(f"{path} is a link")


def free_bytes(folder: str) -> int:
    """What the drive has left."""
    return shutil.disk_usage(folder).free


def bytes_below(folder: str, enough: int) -> int:
    """What all entries below ``folder`` take, counted until it is more than ``enough``."""
    total, folders = 0, [folder]
    while folders and total <= enough:
        try:
            entries = os.scandir(folders.pop())
        except OSError:                      # gone meanwhile
            continue
        with entries:
            for entry in entries:
                try:
                    total += max(SMALLEST_BYTES, _bytes_of(entry.path))
                    if entry.is_dir(follow_symlinks=False) and not _leads_away(entry.stat(follow_symlinks=False)):
                        folders.append(entry.path)
                except OSError:
                    total += SMALLEST_BYTES
                if total > enough:
                    break
    return total


def _bytes_of(path: str) -> int:
    """Asked of the file itself: what a folder says of a file it holds is brought up to date when the file is closed, and a
    program that fills the disk need not close it."""
    return (_stream_bytes(path) if sys.platform == "win32" else 0) or os.lstat(path).st_size


def _stream_bytes(path: str) -> int:
    """A file's content and its hidden streams, which no other size of it counts."""
    calls, found, total = win_api.api(), win_api.StreamData(), 0
    search = calls.FindFirstStreamW(path, 0, ctypes.byref(found), 0)
    if search == win_api.NO_SEARCH:          # a folder without any, or a file nobody may look into
        return 0
    try:
        more = True
        while more:
            total += found.StreamSize
            more = calls.FindNextStreamW(search, ctypes.byref(found))
    finally:
        calls.FindClose(search)
    return total


def empty(folder: str, tries: int = REMOVE_TRIES) -> list[str]:
    """Remove everything below ``folder`` but the temp folder itself; what could not be removed is answered."""
    require_own(folder)
    left: list[str] = []
    for _ in range(tries):
        left = [name for name in os.listdir(folder) if not _removed(os.path.join(folder, name), name == TEMP)]
        if not left:
            break
        time.sleep(REMOVE_PAUSE_S)
    os.makedirs(os.path.join(folder, TEMP), exist_ok=True)
    return left


def _removed(path: str, keep_folder: bool) -> bool:
    try:
        if is_link(path) or not os.path.isdir(path):
            _unlink(path)
        elif keep_folder:
            return all([_removed(os.path.join(path, name), False) for name in os.listdir(path)])
        else:
            shutil.rmtree(path, onexc=_open_up)
    except OSError:
        return not os.path.lexists(path)
    return not os.path.lexists(path)


def _unlink(path: str) -> None:
    try:
        os.unlink(path)
    except PermissionError:
        _open_up(os.unlink, path, None)


def _open_up(function, path: str, _error) -> None:
    """A program can make what it owns read-only or shut everybody out of it. The broker is the same user and can take both
    back. A folder that let nobody look into it is walked by the next try."""
    try:
        if not is_link(path):
            os.chmod(path, stat.S_IRWXU)
            if sys.platform == "win32":
                win_acl.let_everybody_in(path)
        if function in (os.unlink, os.rmdir):
            function(path)
    except OSError:
        pass                                 # it stays, and is named
