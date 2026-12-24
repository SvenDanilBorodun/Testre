# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one folder a program may write (spec C, C6-03 item 5; owner R1): counted while it runs, made anew for every run.

It is the container's own (``%LOCALAPPDATA%\\Packages\\<name>\\AC``), with the run's folder and the temp folder Windows forces
on every contained process in it. A program can write anywhere below, into streams of the two folders themselves too, and
it may lock what it owns. So nothing is tidied up between two programs, or a file would pass from one student of a shared
Windows account to the next: ``renew`` moves the whole package folder away, which no program has a right on, under a name
nobody can guess, and Windows makes a new one. What was moved away is then deleted (``throw_away``), as far as it can be.

The broker does this with the user's own rights, over a tree a hostile program laid out. So nothing here ever follows a
link: a junction to the student's Documents is one entry, removed as one entry. And every path is spelled for Windows'
kernel (``spelled``), because the program need not go through Win32 either.
"""

from __future__ import annotations

import ctypes
import os
import re
import secrets
import shutil
import stat
import sys
import time

from edubotics_sandbox import win_acl, win_api

SMALLEST_BYTES = 16 * 1024                   # what an entry counts at least: a million empty files are too much as well
RENEW_TRIES, RENEW_PAUSE_S = 20, 0.1         # a scanner holds a new file for a moment
LOCKED_LEVELS = 8                            # of folders locked inside each other; what lies deeper goes the next time


def spelled(folder: str) -> str:
    """``folder`` letter by letter for the kernel. Win32 cuts a dot or a blank off the end of a name, takes ``NUL`` for a
    device wherever it stands and ends a path at 260 characters: a file it cannot name is one nobody counts or removes."""
    return folder if sys.platform != "win32" or folder.startswith("\\\\?\\") else "\\\\?\\" + os.path.abspath(folder)


def is_link(path: str) -> bool:
    """A symbolic link, a junction or any other place that leads somewhere else."""
    return _leads_away(os.lstat(path))


def _leads_away(found: os.stat_result) -> bool:
    return stat.S_ISLNK(found.st_mode) or bool(getattr(found, "st_file_attributes", 0) & 0x400)     # REPARSE_POINT


def free_bytes(folder: str) -> int:
    """What the drive has left."""
    return shutil.disk_usage(folder).free


# ── while a program runs ───────────────────────────────────────────────────

def bytes_below(folder: str, enough: int) -> int:
    """What ``folder`` holds, counted until it is more than ``enough``."""
    folder = spelled(folder)
    total, folders = _stream_bytes(folder), [folder]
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
    return _stream_bytes(path) or os.lstat(path).st_size


def _stream_bytes(path: str) -> int:
    """A file's content and its hidden streams, which no other size of it counts. Windows alone has them."""
    if sys.platform != "win32":
        return 0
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


# ── between two programs ───────────────────────────────────────────────────

def renew(folder: str, make, tries: int = RENEW_TRIES) -> bool:
    """Give the next program a folder no earlier one ever saw, made by ``make``. ``False`` when somebody holds something in
    the old one open: Windows moves no folder with an open file in it, and a program beside it could read that file."""
    package = os.path.dirname(folder)
    for attempt in range(tries):
        if attempt:
            time.sleep(RENEW_PAUSE_S)
        try:
            _move_away(package)
        except FileNotFoundError:            # somebody cleaned up, or a broker died in between
            pass
        except OSError:
            _empty(folder)                   # what is held open often may be deleted all the same
            continue
        make()
        return True
    return False


def _move_away(package: str) -> None:
    os.rename(spelled(package), f"{spelled(package)}-{secrets.token_hex(16)}")


def throw_away(folder: str) -> list[str]:
    """Delete every folder ``renew`` moved away, a dead broker's as well. What a program locked against its own owner stays
    until an administrator removes it, and is answered; nobody finds it without its name."""
    parent, name = os.path.split(os.path.dirname(folder))
    parent = spelled(parent)
    ours = re.compile(re.escape(name) + "-[0-9a-f]{32}")
    return [entry for entry in os.listdir(parent) if ours.fullmatch(entry) and not _removed(os.path.join(parent, entry))]


def _empty(folder: str) -> None:
    try:
        if not is_link(spelled(folder)):
            for name in os.listdir(spelled(folder)):
                _removed(os.path.join(spelled(folder), name))
    except OSError:                          # locked: the move takes it along
        pass


def _removed(path: str) -> bool:
    try:
        if is_link(path) or not os.path.isdir(path):
            _unlink(path)
        else:
            for _ in range(LOCKED_LEVELS):   # each opens what was shut, and the next one can walk it
                shutil.rmtree(path, onexc=_open_up)
                if not os.path.lexists(path):
                    break
    except OSError:
        pass
    return not os.path.lexists(path)


def _unlink(path: str) -> None:
    try:
        os.unlink(path)
    except PermissionError:
        _open_up(os.unlink, path, None)


def _open_up(function, path: str, _error) -> None:
    """A program can make what it owns read-only or shut everybody out of it. The broker is the same user and can take both
    back, unless the owner's own right was taken as well. The list first: the mark cannot be changed on what is shut."""
    try:
        if not is_link(path):
            if sys.platform == "win32":
                win_acl.let_everybody_in(path)
            os.chmod(path, stat.S_IRWXU)
        if function in (os.unlink, os.rmdir):
            function(path)
    except OSError:
        pass
