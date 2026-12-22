#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""NTFS's refusals on any platform (spec C, C5-05). Not a test module.

``NtfsLike(held)`` makes ``os`` refuse what NTFS refuses while another program has the files
``held`` open without delete sharing (CPython's own ``open()``, PyAV, pyarrow): the rename of a
folder with an open file anywhere below it and a replace onto an open file (error 5), the removal
of an open file (32), a folder opened as a file (5). ``winerror`` is set as on Windows, so the
product's retry sees it. Folders are removed by path, as Windows' ``shutil.rmtree`` does. The rules
are Windows' documented ones (MS-FSA „FileRenameInformation", ``CreateFileW``'s share modes) and
spike S10's measurement (200 of 200 folder renames refused with error 5); Windows itself is proven
on Windows.
"""

import errno
import os
import shutil
import stat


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


class NtfsLike:

    def __init__(self, held=()):
        self.held = {os.path.realpath(p) for p in held}
        self.refused = []
        self._real = {}

    def _refuse(self, winerror, path):
        self.refused.append((winerror, str(path)))
        raise refusal(winerror, path)

    def _holds_below(self, path):
        top = os.path.realpath(path)
        return any(p == top or p.startswith(top + os.sep) for p in self.held)

    def _rename(self, name, src, dst, **k):
        if self._holds_below(src) or os.path.realpath(dst) in self.held:
            self._refuse(5, src)
        if name == 'rename' and os.path.lexists(dst):
            error = FileExistsError(errno.EEXIST, 'refused like NTFS', str(dst))
            error.winerror = 183
            raise error
        return self._real[name](src, dst, **k)

    def _unlink(self, name, path, **k):
        if os.path.realpath(path) in self.held:
            self._refuse(32, path)
        return self._real[name](path, **k)

    def _open(self, path, flags, *a, **k):
        if k.get('dir_fd') is None and os.path.isdir(path):
            self._refuse(5, path)
        return self._real['open'](path, flags, *a, **k)

    def __enter__(self):
        for name in ('rename', 'replace', 'unlink', 'remove', 'open'):
            self._real[name] = getattr(os, name)
        os.rename = lambda s, d, **k: self._rename('rename', s, d, **k)
        os.replace = lambda s, d, **k: self._rename('replace', s, d, **k)
        os.unlink = lambda p, **k: self._unlink('unlink', p, **k)
        os.remove = lambda p, **k: self._unlink('remove', p, **k)
        os.open = self._open
        self._real_rmtree = shutil.rmtree
        shutil.rmtree = self._rmtree
        return self

    def __exit__(self, *exc):
        for name, real in self._real.items():
            setattr(os, name, real)
        shutil.rmtree = self._real_rmtree

    def _rmtree(self, path, ignore_errors=False, **_):
        """Every file that can go goes; the first refusal is raised at the end."""
        first = None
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
