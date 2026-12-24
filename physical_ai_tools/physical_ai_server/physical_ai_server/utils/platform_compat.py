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
import struct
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
WER_FAULT_REPORTING_FLAG_NOHEAP = 1
STD_INPUT_HANDLE = 0xFFFFFFF6              # (DWORD)-10
ACCESS_DELETE = 0x00010000
GENERIC_READ = 0x80000000
FILE_SHARE_ALL = 7                         # reading, writing, deleting
OPEN_EXISTING = 3
FILE_RENAME_INFO_EX = 22                   # Windows 10 1607, on NTFS
FILE_RENAME_REPLACE_IF_EXISTS = 1
FILE_RENAME_POSIX_SEMANTICS = 2

DATA_ROOT_ENV = 'EDUBOTICS_DATA_ROOT'


# ── files ──────────────────────────────────────────────────────────────────────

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
# has no room for. (No EDQUOT on Windows.)
_THE_PCS = frozenset(getattr(errno, name) for name in (
    'EMFILE', 'ENFILE', 'ENOMEM', 'EIO', 'EACCES', 'EPERM', 'ENOSPC', 'EDQUOT', 'EROFS', 'ENAMETOOLONG')
    if hasattr(errno, name))


def unreadable(error) -> bool:
    """A file that is THERE could not be read, and not for what it holds. That says nothing
    about its content, so nobody may conclude anything from it: not that it is missing, not
    that it is damaged, not that it says „no“. With generations every reason but „not there“
    is one (held by another program, its content not on this PC)."""
    if any(isinstance(e, MemoryError) for e in _chain(error)):
        return True
    error = _os_error(error)
    if type(error).__module__ == 'av.error' and error.errno == errno.EPERM:
        return False                    # FFmpeg's plain -1: there is no such place in the video. A forbidden file is EACCES
    number = getattr(error, 'errno', None)
    if DATASET_GENERATIONS:
        return number is not None and number not in (errno.ENOENT, errno.ENOTDIR)
    return number in _THE_PCS


def is_busy(error) -> bool:
    """Another program holds the file; never true on POSIX. A rename or a removal
    says so with Windows' own code, an ``open`` only as EACCES: CPython opens through
    ``_wopen``, which keeps no Windows code."""
    error = _os_error(error)
    code = getattr(error, 'winerror', None)
    if code is None:
        return DATASET_GENERATIONS and getattr(error, 'errno', None) == errno.EACCES
    return code in BUSY_WINERRORS


def _may_be_free_soon(error) -> bool:
    """Asked here and not where the error is passed on: a frame that keeps its error is a
    ring with its traceback, which holds every caller, and each file one of them has open,
    until Python's next collection."""
    held = _os_error(error)
    return is_busy(held) and not (                                # a folder can never be opened
        getattr(held, 'winerror', None) is None and os.path.isdir(held.filename or ''))


def retry_busy(operation, *args, wait_s=None):
    """``operation(*args)``, tried again while another program holds the file, for at
    most ``wait_s`` (default ``REPLACE_RETRY_S``) and what ``patience`` has left; then
    its own error. Outside ``patience`` it is one try: a thread waits only where it was
    given the time, so no callback of the node can be held by a dataset's file."""
    left = getattr(_waiting, 'left', None) or 0.0
    wait = min(REPLACE_RETRY_S if wait_s is None else wait_s, left)
    began = None
    try:
        while True:
            try:
                return operation(*args)
            except Exception as e:  # noqa: BLE001 — only a held file is tried again
                now = time.monotonic()
                began = now if began is None else began
                if now - began >= wait or not _may_be_free_soon(e):
                    raise
            time.sleep(_RETRY_POLL_S)
    finally:
        if left and began is not None:
            _waiting.left = max(0.0, left - (time.monotonic() - began))


@contextlib.contextmanager
def patience(seconds):
    """Give this thread ``seconds`` to wait for held files, all waits inside the block
    together: a program that holds many of them, or a file the account may never read,
    stops an action once and not for each. An inner block only shortens the outer one.
    Never in a callback of the node's default group: ``/task/command`` is one of them."""
    outer = getattr(_waiting, 'left', None)
    _waiting.left = began = seconds if outer is None else min(outer, seconds)
    try:
        yield
    finally:
        _waiting.left = None if outer is None else outer - (began - _waiting.left)


def free_to_write(path):
    """Raises while another program holds the file; a missing one is free. One try, and
    nothing is changed."""
    try:
        with open(path, 'r+b'):
            pass
    except FileNotFoundError:
        pass


def open_to_read(path, mode='rb', **how):
    """A file that others may replace and remove while it is open here. On Windows a reader says so when he opens it, and
    CPython's ``open`` does not: a reader of ours held up our own pointer, and one that came in the instant of a replacement,
    while the new file is still open for its rename, was refused a file that was whole. (Rust and Git open like this.)"""
    return open(path, mode, opener=_sharing_everything if WINDOWS else None, **how)


def _sharing_everything(path, flags):
    import _winapi
    import msvcrt
    path = os.fspath(path)
    try:
        handle = _winapi.CreateFile(path, GENERIC_READ, FILE_SHARE_ALL, 0, OPEN_EXISTING, 0, 0)
    except OSError as e:                # as ``open`` says it: with the name, and for a folder without Windows' code (``retry_busy``)
        if os.path.isdir(path):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path) from None
        e.filename = path
        raise
    return msvcrt.open_osfhandle(handle, flags)


class _ReadHere(type(Path())):
    """A path whose ``read_text`` opens like that. (Still a ``Path``, so who stands in for its ``read_text`` stands in here.)"""

    def open(self, mode='r', buffering=-1, **how):
        return open_to_read(self, mode, buffering=buffering, **how)


def read_small(path):
    """The text of one of a dataset's small files, None when there is none. One that is
    there and cannot be read RAISES (``unreadable``): that is not missing."""
    try:
        return retry_busy(_ReadHere(path).read_text, 'utf-8')
    except OSError as e:
        if unreadable(e):
            raise
        return None


def replace(src, dst):
    """``os.replace``, one try: ``dst`` is the old file or the new one, never missing. (Windows'
    ``ReplaceFile`` is not that: its failure 1176 leaves no file at ``dst``.) Windows refuses it
    while anybody has ``dst`` open, however he shares it, were it only to ask whether it is
    there, as ``Path.exists`` does. Then the rename with POSIX semantics, as Rust's
    ``fs::rename`` does it: whoever has the old file open keeps it. Refused is what is left:
    he shares no deletion (Python's own ``open``)."""
    try:
        os.replace(src, dst)
    except OSError as e:
        if not (WINDOWS and e.winerror == BUSY_WINERRORS[0] and _replaced_under_its_readers(src, dst)):
            raise


def replace_with_retry(src, dst):
    retry_busy(replace, src, dst)


def _replaced_under_its_readers(src, dst) -> bool:
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL('kernel32')
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    name = os.path.abspath(dst).encode('utf-16-le')
    info = struct.pack('@IPI', FILE_RENAME_REPLACE_IF_EXISTS | FILE_RENAME_POSIX_SEMANTICS, 0, len(name)) + name + bytes(2)
    handle = kernel32.CreateFileW(os.path.abspath(src), ACCESS_DELETE, FILE_SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        return False
    try:
        return bool(kernel32.SetFileInformationByHandle(handle, FILE_RENAME_INFO_EX, info, len(info)))
    finally:
        kernel32.CloseHandle(handle)


def unlink_with_retry(path):
    """``os.unlink``; a missing file is fine."""
    try:
        retry_busy(os.unlink, path)
    except FileNotFoundError:
        pass


def files_below(path) -> list:
    """Every file below ``path``; none when it is not there. A folder that IS there and
    cannot be listed raises: ``Path.rglob`` passes over it in silence, and a file nobody saw
    is one the upload deletes on the hub."""
    def refused(error):
        if unreadable(error):
            raise error
    return [file for folder, _, names in os.walk(path, onerror=refused)
            for file in (Path(folder, name) for name in names) if file.is_file()]


def extended(path) -> str:
    """The folder by the name that Windows takes at any length. For the hub client, whose own files lie deeper than
    MAX_PATH: from 256 characters on it takes that name itself, and then puts nine more into it, so that one of 251 to 255
    could never be made (``test_download_path_length.py``). And for whoever looks for these files."""
    path = os.path.abspath(path)
    return '\\\\?\\' + path if WINDOWS and not path.startswith('\\\\?\\') else path


def remove_tree(path):
    """The folder with everything in it, as far as no other program holds it."""
    shutil.rmtree(extended(path), ignore_errors=True)


def fsync_tree(path, progress=None):
    """Everything below ``path`` on the disk: the content of every file, and the names of all of them.
    They were written a moment ago, so a scanner may be reading them. ``progress(done, total)`` after
    every file: a slow disk needs minutes for a big dataset."""
    files = files_below(path)
    for done, file in enumerate(files, 1):
        retry_busy(fsync_file, file, wait_s=SCAN_WAIT_S)
        if progress is not None:
            progress(done, len(files))
    for folder, _, _ in os.walk(path):
        fsync_folder(folder)


def fsync_file(path):
    with open(path, 'r+b') as f:                # Windows flushes only a writable handle
        os.fsync(f.fileno())


def fsync_folder(path):
    """The names in the folder on the disk: a file's own flush does not promise them on POSIX
    (fsync(2)). Windows flushes no folder."""
    if not WINDOWS:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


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


# ── memory ─────────────────────────────────────────────────────────────────────

def keep_out_of_crash_reports():
    """Should this process crash, Windows writes nothing of its memory into the error
    report, which is a file and may be sent to Microsoft."""
    if WINDOWS:
        import ctypes
        ctypes.WinDLL('kernel32').WerSetFlags(WER_FAULT_REPORTING_FLAG_NOHEAP)


def own_stdin():
    """What the parent writes to this process, as a text stream nothing else here can reach; descriptor 0 and Windows'
    standard handle are empty from now on. Call it before anything is read.

    For a process that waits for its parent's next line on one thread and works on the others. While a read waits on a
    pipe, Windows holds back every other question about that pipe, and numpy's C library asks what stdin is while it
    loads: the Daten sidecar stood still there for good (GitHub's Windows leg, 2026-12-23). A child started without a
    stdin of its own would inherit the same. ``sys.stdin`` without a descriptor (none, a test's) is answered as it is."""
    try:
        number = sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        return sys.stdin
    lines = os.fdopen(os.dup(number), 'r', encoding='utf-8', errors='replace')     # a bad byte ends no reader
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, number)
    os.close(empty)
    if WINDOWS:
        import ctypes
        import msvcrt
        ctypes.WinDLL('kernel32').SetStdHandle(ctypes.c_uint32(STD_INPUT_HANDLE),
                                               ctypes.c_void_p(msvcrt.get_osfhandle(number)))
    return lines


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
