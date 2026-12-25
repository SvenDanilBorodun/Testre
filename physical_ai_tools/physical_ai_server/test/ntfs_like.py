#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""NTFS's refusals on any platform (spec C, C5-05). Not a test module.

``NtfsLike(held)`` makes ``os`` refuse what NTFS refuses while another program has the files
``held`` open and shares only reading them (CPython's own ``open()``, PyAV, pyarrow): the rename of
a folder with an open file anywhere below it and a replace onto an open file (error 5, by
``os.replace`` and by the product's second way alike), the removal of an open file (32), opening it
for writing. (Who shares the removal too, a scanner, refuses only ``os.replace``: that is the
operating system's to show, ``test_dataset_generations.py::test_what_another_process_holds``.) The files ``shut`` it shares with nobody: they cannot
be read either. After ``for_s`` seconds from the first refusal it lets go of everything.
``OwnFiles(folder)`` holds what this very process has open at that moment, by whatever library.

A refused rename or removal carries ``winerror`` as on Windows. A refused ``open`` does not: CPython
opens a file through ``_wopen`` and reports the C runtime's EACCES alone (``Modules/_io/fileio.c``,
``PyErr_SetFromErrnoWithFilenameObject``). A folder opened as a file fails the same way. Folders are
removed by path, as Windows' ``shutil.rmtree`` does. The rules are Windows' documented ones (MS-FSA
„FileRenameInformation", ``CreateFileW``'s share modes) and spike S10's measurement (200 of 200
folder renames refused with error 5); Windows itself is proven on Windows.
"""

import builtins
import contextlib
import errno
import io
import os
import shutil
import stat
import sys
import time

from physical_ai_server.utils import platform_compat


def refusal(winerror, path):
    error = PermissionError(errno.EACCES, 'refused like NTFS', str(path))
    error.winerror = winerror
    return error


class WindowsOpen:
    """``os.open`` as on Windows: a folder is refused (CPython's own message is a PermissionError), and a file
    opened without O_BINARY is a text file, whose line ends CPython's C runtime rewrites."""

    def __init__(self, monkeypatch):
        self.real, self.text = os.open, []
        monkeypatch.setattr(os, 'O_BINARY', 1 << 30, raising=False)
        monkeypatch.setattr(os, 'open', self)

    def __call__(self, path, flags, *a, **k):
        if os.path.isdir(path):
            raise PermissionError(13, 'Permission denied', str(path))
        if not flags & os.O_BINARY:
            self.text.append(str(path))
        return self.real(path, flags & ~os.O_BINARY, *a, **k)


def open_refusal(path):
    """What CPython raises for an ``open`` that Windows refused: errno, and no ``winerror``."""
    error = PermissionError(errno.EACCES, 'Permission denied', str(path))
    error.winerror = None
    return error


def _plain(path):
    """The name without Windows' extended prefix (``platform_compat.remove_tree``): the same file."""
    text = os.fspath(path) if isinstance(path, os.PathLike) else path
    return text.removeprefix('\\\\?\\') if isinstance(text, str) else path


class NtfsLike:

    def __init__(self, held=(), shut=(), for_s=None):
        self.shut = {os.path.realpath(p) for p in shut}
        self.held = {os.path.realpath(p) for p in held} | self.shut
        self.for_s = for_s
        self.refused = []
        self._real = {}
        self._began = None

    def _gone(self):
        return self.for_s is not None and self._began is not None and \
            time.monotonic() - self._began >= self.for_s

    def _refuse(self, error, path):
        self._began = time.monotonic() if self._began is None else self._began
        self.refused.append((error.winerror, str(path)))
        raise error

    def _is_held(self, path, held=None):
        return not self._gone() and os.path.realpath(path) in (self.held if held is None else held)

    def _holds_below(self, path):
        top = os.path.realpath(path)
        return not self._gone() and any(p == top or p.startswith(top + os.sep) for p in self.held)

    def _rename(self, name, src, dst, **k):
        src, dst = _plain(src), _plain(dst)
        if self._holds_below(src) or self._is_held(dst):
            self._refuse(refusal(5, src), src)
        if name == 'rename' and os.path.lexists(dst):
            error = FileExistsError(errno.EEXIST, 'refused like NTFS', str(dst))
            error.winerror = 183
            raise error
        return self._real[name](src, dst, **k)

    def _under_its_readers(self, src, dst):
        """``platform_compat``'s second way asks the kernel, which knows nothing of these holders."""
        return not (self._holds_below(src) or self._is_held(dst)) and self._real_second_way(src, dst)

    def _unlink(self, name, path, **k):
        path = _plain(path)
        if self._is_held(path):
            self._refuse(refusal(32, path), path)
        return self._real[name](path, **k)

    def _may_open(self, path, writes):
        if isinstance(path, (str, bytes, os.PathLike)) and (
                os.path.isdir(path) or self._is_held(path, self.held if writes else self.shut)):
            self._refuse(open_refusal(path), path)

    def _open(self, path, flags, *a, **k):
        path = _plain(path)
        if k.get('dir_fd') is None:
            self._may_open(path, flags & (os.O_WRONLY | os.O_RDWR))
        return self._real['open'](path, flags, *a, **k)

    def _open_file(self, file, mode='r', *a, **k):
        file = _plain(file)
        self._may_open(file, any(c in mode for c in 'wax+'))
        return self._real_open(file, mode, *a, **k)

    def __enter__(self):
        self._real_open = io.open
        io.open = builtins.open = self._open_file
        for name in ('rename', 'replace', 'unlink', 'remove', 'open'):
            self._real[name] = getattr(os, name)
        os.rename = lambda s, d, **k: self._rename('rename', s, d, **k)
        os.replace = lambda s, d, **k: self._rename('replace', s, d, **k)
        os.unlink = lambda p, **k: self._unlink('unlink', p, **k)
        os.remove = lambda p, **k: self._unlink('remove', p, **k)
        os.open = self._open
        self._real_rmtree = shutil.rmtree
        shutil.rmtree = self._rmtree
        self._real_second_way = platform_compat._replaced_under_its_readers
        platform_compat._replaced_under_its_readers = self._under_its_readers
        self._real_fsync_folder = platform_compat.fsync_folder
        platform_compat.fsync_folder = lambda path: None                # as on Windows, where no folder opens
        return self

    def __exit__(self, *exc):
        io.open = builtins.open = self._real_open
        for name, real in self._real.items():
            setattr(os, name, real)
        shutil.rmtree = self._real_rmtree
        platform_compat._replaced_under_its_readers = self._real_second_way
        platform_compat.fsync_folder = self._real_fsync_folder

    def _rmtree(self, path, ignore_errors=False, **_):
        """Every file that can go goes; the first refusal is raised at the end."""
        path, first = _plain(path), None
        if not os.path.lexists(path) or stat.S_ISLNK(os.lstat(path).st_mode):
            first = FileNotFoundError(errno.ENOENT, 'no folder', str(path))
        for folder, dirs, files in os.walk(path, topdown=False) if first is None else ():
            for remove, names in ((os.unlink, files), (os.rmdir, dirs)):
                for name in names:
                    try:
                        remove(os.path.join(folder, name))
                    except OSError as e:
                        first = first or e
        if first is None:
            try:
                os.rmdir(path)
            except OSError as e:
                first = e
        if first is not None and not ignore_errors:
            raise first


class OwnFiles(NtfsLike):
    """What THIS process has open below ``folder`` is held like any other program's: the C runtime, pyarrow and FFmpeg
    share a file for reading and writing, never for removal."""

    def __init__(self, folder):
        super().__init__()
        self.folder = os.path.realpath(folder) + os.sep

    def _open_here(self):
        for fd in os.listdir('/dev/fd'):
            with contextlib.suppress(OSError):          # the descriptor of this listing, a socket
                if sys.platform == 'darwin':
                    import fcntl
                    name = fcntl.fcntl(int(fd), fcntl.F_GETPATH, bytes(1024)).split(b'\0')[0].decode()
                else:
                    name = os.readlink(f'/dev/fd/{fd}')
                if name.startswith(self.folder):
                    yield name

    def _is_held(self, path, held=None):
        return held is None and os.path.realpath(path) in self._open_here()

    def _holds_below(self, path):
        top = os.path.realpath(path)
        return any(p == top or p.startswith(top + os.sep) for p in self._open_here())
