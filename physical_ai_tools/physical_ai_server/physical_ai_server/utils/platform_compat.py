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
can run the generation layout, with Windows' refusals, on Linux; nothing in the
environment sets it.

Stdlib only; ``edubotics_proc`` (the native engine's Job Objects) is imported
inside the Windows branches, which only ever run in the native app.
"""

from __future__ import annotations

import contextlib
import errno
import os
from pathlib import Path
import shutil
import signal
import sys
import threading
import time
import weakref

WINDOWS = os.name == 'nt'
DATASET_GENERATIONS = WINDOWS

# Another program (a virus scanner, the search indexer, Explorer) holds the file
# for a moment: ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION.
BUSY_WINERRORS = (5, 32, 33)
REPLACE_RETRY_S = 5.0                 # a small file: a pointer, a record, a mark
# A file written a moment ago: the longest an administrator can let Microsoft
# Defender hold one (10 s for the cloud's verdict, up to 50 s more).
SCAN_WAIT_S = 60.0
ACTION_WAIT_S = 90.0                  # every wait of one action together (``patience``)
_RETRY_POLL_S = 0.05
_waiting = threading.local()

# A dataset's files stay below MAX_PATH (260), which only an administrator can lift.
MAX_PATH_CHARS = 240 if WINDOWS else None

IDLE_PRIORITY_CLASS = 0x00000040
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

DATA_ROOT_ENV = 'EDUBOTICS_DATA_ROOT'


# ── files ──────────────────────────────────────────────────────────────────────

def is_busy(error) -> bool:
    """Another program holds the file; never true on POSIX. A rename or a removal
    says so with Windows' own code, an ``open`` only as EACCES: CPython opens through
    ``_wopen``, which keeps no Windows code."""
    code = getattr(error, 'winerror', None)
    if code is None:
        return DATASET_GENERATIONS and getattr(error, 'errno', None) == errno.EACCES
    return code in BUSY_WINERRORS


def retry_busy(operation, *args, wait_s=None):
    """``operation(*args)``, tried again while another program holds the file, for at
    most ``wait_s`` (default ``REPLACE_RETRY_S``) and what ``patience`` has left; then
    its own error. Never call it where a frame is recorded."""
    wait = REPLACE_RETRY_S if wait_s is None else wait_s
    left = getattr(_waiting, 'left', None)
    began = None
    try:
        while True:
            try:
                return operation(*args)
            except OSError as e:
                now = time.monotonic()
                began = now if began is None else began
                if not is_busy(e) or now - began >= (wait if left is None else min(wait, left)) \
                        or (getattr(e, 'winerror', None) is None and os.path.isdir(e.filename or '')):
                    raise                                         # (a folder can never be opened)
            time.sleep(_RETRY_POLL_S)
    finally:
        if left is not None and began is not None:
            _waiting.left = max(0.0, left - (time.monotonic() - began))


@contextlib.contextmanager
def patience(seconds):
    """Every wait of this thread inside the block together takes at most ``seconds``:
    a program that holds many files, or a file the account may never read, stops an
    action once and not for each of them. An inner block only shortens the outer one."""
    outer = getattr(_waiting, 'left', None)
    _waiting.left = began = seconds if outer is None else min(outer, seconds)
    try:
        yield
    finally:
        _waiting.left = None if outer is None else outer - (began - _waiting.left)


def read_small(path):
    """The text of one of a dataset's small files, None when there is none. With
    generations one that is there and cannot be read RAISES, whatever the reason (held
    past the wait, no file handle left, its content not on this PC): unreadable is not
    missing."""
    try:
        return retry_busy(Path(path).read_text, 'utf-8')
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        if DATASET_GENERATIONS:
            raise
        return None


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


def remove_tree(path):
    """The folder with everything in it, as far as no other program holds it. On
    Windows by its extended path: the hub client's own files lie deeper than MAX_PATH."""
    path = os.path.abspath(path)
    shutil.rmtree('\\\\?\\' + path if WINDOWS else path, ignore_errors=True)


def fsync_tree(path):
    """The content of every file below ``path`` on the disk. They were written a moment
    ago, so a scanner may be reading them."""
    for folder, _, names in os.walk(path):
        for name in names:
            retry_busy(_fsync_file, os.path.join(folder, name), wait_s=SCAN_WAIT_S)


def _fsync_file(path):
    with open(path, 'r+b') as f:                # Windows flushes only a writable handle
        os.fsync(f.fileno())


def lock_file(fd):
    """Windows' ``flock(LOCK_EX | LOCK_NB)``: the exclusive lock on an open file, or
    ``BlockingIOError`` at once."""
    import msvcrt
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError as e:
        raise BlockingIOError(e.errno, 'the file is locked') from e


def unlock_file(fd):
    """Before the descriptor closes: Windows releases a closed file's lock too, but
    names no time for it."""
    import msvcrt
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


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
    if options.get('text'):                     # the worker writes UTF-8, whatever the PC's code page is
        options.update(encoding='utf-8', errors='replace')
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
