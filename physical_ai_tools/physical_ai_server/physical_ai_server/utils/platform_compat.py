#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""What the server package does differently on Windows (spec C, C5-05): the ONE
place that names a platform primitive. On POSIX every function is exactly the
call its caller made before, so the images' behaviour is unchanged.

``DATASET_GENERATIONS`` selects how a dataset is stored: a plain folder that an
edit swaps by two renames (POSIX), or generation folders behind a pointer file
(Windows, which refuses to rename a folder while any file in it is open;
``data_processing/dataset_paths.py``). It is a module attribute so that a test
can run the generation layout on Linux; nothing in the environment sets it.

Stdlib only; ``edubotics_proc`` (the native engine's Job Objects) is imported
inside the Windows branches, which only ever run in the native app.
"""

from __future__ import annotations

import os
from pathlib import Path
import signal
import sys
import time
import weakref

WINDOWS = os.name == 'nt'
DATASET_GENERATIONS = WINDOWS

# Another program (a virus scanner, the search indexer, Explorer) holds the file
# for a moment: ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION.
BUSY_WINERRORS = (5, 32, 33)
REPLACE_RETRY_S = 5.0
_RETRY_POLL_S = 0.05

# A dataset's files stay below MAX_PATH (260), which only an administrator can lift.
MAX_PATH_CHARS = 240 if WINDOWS else None

IDLE_PRIORITY_CLASS = 0x00000040
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

DATA_ROOT_ENV = 'EDUBOTICS_DATA_ROOT'


# ── files ──────────────────────────────────────────────────────────────────────

def is_busy(error) -> bool:
    """Another program holds the file: Windows' own error code, never set on POSIX."""
    return getattr(error, 'winerror', None) in BUSY_WINERRORS


def retry_busy(operation, *args):
    """``operation(*args)``, tried again while another program holds the file, for at
    most ``REPLACE_RETRY_S``; then its own error. Never call it where a frame is
    recorded."""
    deadline = time.monotonic() + REPLACE_RETRY_S
    while True:
        try:
            return operation(*args)
        except OSError as e:
            if not is_busy(e) or time.monotonic() >= deadline:
                raise
        time.sleep(_RETRY_POLL_S)


def replace_with_retry(src, dst):
    """``os.replace``: ``dst`` is the old file or the new one, never missing. (Windows'
    ``ReplaceFile`` is not that: its failure 1176 leaves no file at ``dst``.)"""
    retry_busy(os.replace, src, dst)


def unlink_with_retry(path):
    """``os.unlink``; a missing file is fine."""
    try:
        retry_busy(os.unlink, path)
    except FileNotFoundError:
        pass


def fsync_tree(path):
    """The content of every file below ``path`` on the disk."""
    for folder, _, names in os.walk(path):
        for name in names:
            retry_busy(_fsync_file, os.path.join(folder, name))


def _fsync_file(path):
    with open(path, 'r+b') as f:                # Windows flushes only a writable handle
        os.fsync(f.fileno())


def lock_file(fd):
    """Windows' ``flock(LOCK_EX | LOCK_NB)``: the exclusive lock on an open file, or
    ``BlockingIOError`` at once. Windows releases it when the descriptor closes, a dead
    process's included."""
    import msvcrt
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError as e:
        raise BlockingIOError(e.errno, 'the file is locked') from e


# ── folders ────────────────────────────────────────────────────────────────────

def data_root():
    """The folder of the recorded datasets in the native app (``<user root>/datasets``,
    which the station hands over), or None: the image's own folder. On Windows never a
    folder below the user's profile that roams."""
    value = os.environ.get(DATA_ROOT_ENV, '').strip()
    if value:
        return Path(value)
    if WINDOWS:
        local = os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local'
        return Path(local) / 'EduBoticsStation' / 'datasets'
    return None


def runtime_dir(name, image_dir):
    """The folder ``name`` for files that live as long as the program: ``image_dir``
    (``/run/…``, ``/tmp/…``) in the image, ``<user root>/run/<name>`` in the native app,
    which has no ``/run`` and whose ``C:\\tmp`` every account of the PC may write."""
    root = data_root()
    return Path(image_dir) if root is None else root.parent / 'run' / name


# ── worker processes ───────────────────────────────────────────────────────────

# An isolated interpreter (-I, the native app's) reads no PYTHONPATH, so a worker of
# this package gets the package's folder in its own code.
_ISOLATED_RUN = ('import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); '
                 "runpy.run_module(sys.argv.pop(1), run_name='__main__', alter_sys=True)")


def worker_argv(module, nice_level, python=None):
    """The command line of a low-priority worker ``python -m <module>`` of this package."""
    argv = [] if WINDOWS else ['nice', '-n', str(nice_level)]
    argv.append(python or sys.executable)
    if not sys.flags.isolated:
        return argv + ['-m', module]
    return argv + ['-X', 'utf8', '-I', '-c', _ISOLATED_RUN, str(Path(__file__).resolve().parents[2]), module]


def start_worker(popen, argv, nice_level, **options):
    """``popen(argv, …)`` as a process tree of its own that :func:`kill_tree` ends: a
    session on POSIX; on Windows a Job Object, which also ends it when this process
    does, and the priority class of ``nice_level``. (Not Windows' „background mode“: it
    holds a process to 32 MB of memory.)"""
    if not WINDOWS:
        return popen(argv, start_new_session=True, **options)
    from edubotics_proc import jobs, spawn
    priority = IDLE_PRIORITY_CLASS if nice_level >= 19 else BELOW_NORMAL_PRIORITY_CLASS
    process = popen(argv, creationflags=spawn.CREATE_NO_WINDOW | spawn.CREATE_SUSPENDED | priority, **options)
    try:
        process.edubotics_job = job = jobs.new_job()
        weakref.finalize(process, jobs.close, job)
        jobs.adopt_suspended(process._handle, process.pid, job)
    except BaseException:
        spawn.abandon(process)
        raise
    return process


def end_with_this_process(process):
    """A started ``multiprocessing`` child ends when this process does, however that
    ends (Windows; on POSIX nothing changes)."""
    if WINDOWS:
        from edubotics_proc import jobs
        jobs.adopt_running(process.sentinel)    # on Windows the child's process handle


def kill_tree(process):
    """End a :func:`start_worker` process and everything it started."""
    if WINDOWS:
        from edubotics_proc import jobs
        jobs.terminate(process.edubotics_job)
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            process.kill()
        except Exception:  # noqa: BLE001
            pass
