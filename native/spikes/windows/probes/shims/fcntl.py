# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""SPIKE-LOCAL stand-in for POSIX ``fcntl`` on Windows (spike S10, spec B B04): exactly what the
server's Daten code calls — ``flock(fd, LOCK_EX | LOCK_NB)`` in ``hub_sync.stage_lock`` and the
download worker — mapped onto ``msvcrt.locking`` of the file's first byte.

Put on ``PYTHONPATH`` on Windows ONLY: on POSIX a ``fcntl.py`` there would shadow the real module.
Semantics that differ from ``flock`` and are recorded, not hidden: a Windows byte-range lock belongs
to the handle (like an open file description) and is mandatory (another handle's read of that byte
fails while it is held); the kernel releases it when the process dies, as with ``flock``. This is a
spike's question, not the product's answer (spec C's portability layer decides that).
"""

from __future__ import annotations

import os

LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8


def flock(fd, operation):
    import msvcrt

    fd = fd if isinstance(fd, int) else fd.fileno()
    here = os.lseek(fd, 0, os.SEEK_CUR)
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        if operation & LOCK_UN:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            return None
        mode = msvcrt.LK_NBLCK if operation & LOCK_NB else msvcrt.LK_LOCK
        try:
            msvcrt.locking(fd, mode, 1)
        except OSError as exc:
            if operation & LOCK_NB:
                raise BlockingIOError(exc.errno, "the lock is held by another handle") from exc
            raise
        return None
    finally:
        os.lseek(fd, here, os.SEEK_SET)


def lockf(fd, operation, length=0, start=0, whence=0):
    return flock(fd, operation)
