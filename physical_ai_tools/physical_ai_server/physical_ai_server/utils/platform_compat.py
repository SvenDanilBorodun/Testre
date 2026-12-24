#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""What this PC cannot do just now says nothing about a dataset, and when a file is on
the disk (2026-12-24). ``main`` has a whole module of this name, for Windows; these are
the parts of it that the robot images need. Stdlib only."""

from __future__ import annotations

import errno
import os
from pathlib import Path


def _chain(error):
    """``error`` and what lies behind it: LeRobot reads through libraries that raise their own."""
    for _ in range(10):
        if error is None:
            return
        yield error
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)


def _os_error(error):
    return next((e for e in _chain(error) if isinstance(e, OSError)), None)


# What this PC cannot do just now, whatever the file holds: no handle or memory left, a disk
# that answers with an error, is full or read-only, an account without the right, a path it
# has no room for.
_THE_PCS = frozenset(getattr(errno, name) for name in (
    'EMFILE', 'ENFILE', 'ENOMEM', 'EIO', 'EACCES', 'EPERM', 'ENOSPC', 'EDQUOT', 'EROFS', 'ENAMETOOLONG')
    if hasattr(errno, name))


def unreadable(error) -> bool:
    """A file that is THERE could not be read, and not for what it holds. That says nothing
    about its content, so nobody may conclude anything from it: not that it is missing, not
    that it is damaged, not that it says „no“."""
    if any(isinstance(e, MemoryError) for e in _chain(error)):
        return True
    error = _os_error(error)
    if type(error).__module__ == 'av.error' and error.errno == errno.EPERM:
        return False                    # FFmpeg's plain -1: there is no such place in the video. A forbidden file is EACCES
    return getattr(error, 'errno', None) in _THE_PCS


def read_small(path):
    """The text of one of a dataset's small files, None when there is none. One that is
    there and cannot be read RAISES (``unreadable``): that is not missing."""
    try:
        return Path(path).read_text('utf-8')
    except OSError as e:
        if unreadable(e):
            raise
        return None


def files_below(path) -> list:
    """Every file below ``path``; none when it is not there. A folder that IS there and
    cannot be listed raises: ``Path.rglob`` passes over it in silence, and a file nobody saw
    is one the upload deletes on the hub."""
    def refused(error):
        if unreadable(error):
            raise error
    return [file for folder, _, names in os.walk(path, onerror=refused)
            for file in (Path(folder, name) for name in names) if file.is_file()]


def fsync_tree(path, progress=None):
    """Everything below ``path`` on the disk: the content of every file, and the names of all of them.
    ``progress(done, total)`` after every file: a slow disk needs minutes for a big dataset."""
    files = files_below(path)
    for done, file in enumerate(files, 1):
        fsync_file(file)
        if progress is not None:
            progress(done, len(files))
    for folder, _, _ in os.walk(path):
        fsync_folder(folder)


def fsync_file(path):
    with open(path, 'r+b') as f:
        os.fsync(f.fileno())


def fsync_folder(path):
    """The names in the folder on the disk: a file's own flush does not promise them
    (fsync(2))."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
