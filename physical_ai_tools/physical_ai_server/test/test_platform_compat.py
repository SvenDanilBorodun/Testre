#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The portability layer ``utils/platform_compat.py`` and what the package may use of it (spec C, C5-05).

Its Windows branches run here simulated: the retry sees Windows' error codes on a fake file system, the Job Object
calls are recorded, ``msvcrt`` is a stand-in. The real ones run on the native proof's Windows leg, where this module
runs too; ``test_kill_tree_ends_a_worker_and_what_it_started`` is real on every platform.
"""

from __future__ import annotations

import ast
import contextlib
import errno
import gc
import hashlib
import io
import json
import os
from pathlib import Path
import queue
import re
import shutil
import stat
import subprocess
import sys
import textwrap
import threading
import time
import types
import weakref

import pytest

from child_path import with_path
from ntfs_like import NtfsLike, refusal
from physical_ai_server.data_processing import dataset_sync as DS
from physical_ai_server.daten import texts_de as T
from physical_ai_server.utils import platform_compat as PC

PARENT = Path(__file__).resolve().parents[1]
PKG = PARENT / 'physical_ai_server'


# ── the imports ───────────────────────────────────────────────────────────────

def test_hub_sync_imports_without_fcntl():
    """Windows has no ``fcntl``: the sidecar, the library and the node's Daten half could not be imported."""
    pytest.importorskip('av')
    pytest.importorskip('pyarrow')
    pytest.importorskip('huggingface_hub')
    code = textwrap.dedent('''
        import importlib.abc, sys

        class NoFcntl(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if name == 'fcntl':
                    raise ModuleNotFoundError("No module named 'fcntl'", name=name)
        sys.modules.pop('fcntl', None)
        sys.meta_path.insert(0, NoFcntl())
        from physical_ai_server.data_processing import hub_sync
        from physical_ai_server.daten import download_worker, hub_reads, library, node_service
        assert hub_sync.fcntl is None and 'fcntl' not in sys.modules
        print('imported')
    ''')
    out = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', with_path(code, PARENT)], capture_output=True,
                         text=True, timeout=120)
    assert out.stdout.strip() == 'imported', out.stderr[-2000:]


def test_the_seam_follows_the_platform_and_no_variable():
    source = (PKG / 'utils' / 'platform_compat.py').read_text(encoding='utf-8')
    assert re.search(r"^WINDOWS = os\.name == 'nt'\nDATASET_GENERATIONS = WINDOWS$", source, re.M)
    assert set(re.findall(r"environ\.get\(([^,)]+)", source)) == {'DATA_ROOT_ENV', "'LOCALAPPDATA'"}
    for path in PKG.rglob('*.py'):
        assert path.name == 'platform_compat.py' or not re.search(r'DATASET_GENERATIONS\s*=(?!=)',
                                                                    path.read_text(encoding='utf-8')), path


# ── the retry ─────────────────────────────────────────────────────────────────

class Clock:
    def __init__(self, monkeypatch):
        self.now, self.slept = 100.0, 0
        monkeypatch.setattr(PC, 'time', types.SimpleNamespace(monotonic=lambda: self.now, sleep=self.sleep))

    def sleep(self, seconds):
        self.slept += 1
        self.now += seconds


def test_an_error_that_is_passed_on_keeps_no_caller_in_memory():
    """On Windows the look for a pointer file that is not there ends here, and kept the dataset of a session that was over
    in memory: LeRobot's object wrote and closed in the next test (run 51438598490)."""
    class Caller:
        def start(self):
            PC.retry_busy(Path(__file__, 'nothing').read_text)
    caller = Caller()
    still_there = weakref.ref(caller)
    gc.disable()
    try:
        try:
            caller.start()
        except OSError:
            pass
        del caller
        assert still_there() is None
    finally:
        gc.enable()


@pytest.mark.parametrize('code', [5, 32, 33])
def test_a_file_another_program_holds_is_tried_again(monkeypatch, given_time, tmp_path, code):
    clock, left = Clock(monkeypatch), [None] * 7

    def replace(src, dst):
        if left:
            left.pop()
            raise refusal(code, dst)
        done.append((src, dst))
    done = []
    monkeypatch.setattr(os, 'replace', replace)
    PC.replace_with_retry('a', 'b')
    assert done == [('a', 'b')] and clock.slept == 7


@pytest.mark.parametrize('error', [
    refusal(2, 'x'), refusal(3, 'x'), refusal(17, 'x'), refusal(112, 'x'), refusal(145, 'x'), refusal(183, 'x'),
    PermissionError(errno.EACCES, 'POSIX: no winerror'), OSError(errno.ENOSPC, 'full'), OSError(errno.EBUSY, 'busy')],
    ids=lambda e: str(getattr(e, 'winerror', None) or e.args[0]))
def test_nothing_else_is(monkeypatch, error):
    clock = Clock(monkeypatch)
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', False)               # on Windows a bare 13 is a refused open
    monkeypatch.setattr(os, 'replace', lambda *a: (_ for _ in ()).throw(error))
    with pytest.raises(OSError) as raised:
        PC.replace_with_retry('a', 'b')
    assert raised.value is error and clock.slept == 0 and not PC.is_busy(error)


def test_nobody_waits_who_was_not_given_the_time(monkeypatch, windows_like):
    """The rule that keeps /task/command free: outside ``patience`` a held file is one try. A forgotten place then
    refuses at once; it never holds the callback of a stop."""
    clock = Clock(monkeypatch)
    for error in (refusal(32, 'x'), PermissionError(errno.EACCES, 'a refused open', 'x')):
        tries = []

        def refused(*a):
            tries.append(a)
            raise error
        for wait_s in (None, 60.0):
            with pytest.raises(PermissionError):
                PC.retry_busy(refused, wait_s=wait_s)
        assert len(tries) == 2 and clock.slept == 0
    with PC.patience(3.0):
        with pytest.raises(PermissionError):
            PC.retry_busy(refused, wait_s=60.0)
    assert 3.0 <= clock.now - 100.0 <= 3.1
    with pytest.raises(PermissionError):
        PC.retry_busy(refused)
    assert clock.now - 100.0 <= 3.1, 'and nothing of it is left behind'


def test_a_held_file_is_known_behind_the_error_that_wraps_it(windows_like):
    """LeRobot reads its episode files through ``datasets``, which raises an error of its own from the refused open."""
    def loads(error):
        try:
            try:
                raise error
            except OSError as e:
                raise RuntimeError('An error occurred while generating the dataset') from e
        except RuntimeError as e:
            return e
    assert PC.is_busy(loads(PermissionError(errno.EACCES, 'x'))) and PC.unreadable(loads(OSError(errno.EMFILE, 'x')))
    for verdict in (FileNotFoundError(errno.ENOENT, 'x'), OSError("Couldn't deserialize thrift: No more data")):
        assert not PC.is_busy(loads(verdict)) and not PC.unreadable(loads(verdict)), verdict
    assert not PC.unreadable(ValueError('no parquet')) and PC.unreadable(MemoryError())


def test_the_retry_ends_after_its_bound_with_the_programs_error(monkeypatch, given_time):
    clock = Clock(monkeypatch)
    monkeypatch.setattr(os, 'replace', lambda *a: (_ for _ in ()).throw(refusal(32, 'x')))
    with pytest.raises(PermissionError) as raised:
        PC.replace_with_retry('a', 'b')
    assert PC.is_busy(raised.value) and PC.REPLACE_RETRY_S == 5.0
    assert 5.0 <= clock.now - 100.0 <= 5.06


@pytest.fixture()
def windows_like(monkeypatch):
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)


@pytest.fixture()
def given_time():
    """What every process that changes a dataset has: time to wait for held files."""
    with PC.patience(3600.0):
        yield


def test_the_stand_in_knows_a_held_file_by_its_extended_path(tmp_path):
    """``remove_tree`` names a folder ``\\\\?\\C:\\…`` on Windows. The stand-in did not know the file by that name,
    so every „held“ file was removed there, and four tests of it proved nothing until they ran on Windows."""
    folder = tmp_path / 'gen-1'
    folder.mkdir()
    (folder / 'held').write_text('x', encoding='utf-8')
    (folder / 'free').write_text('x', encoding='utf-8')
    with NtfsLike([folder / 'held']) as disk:
        shutil.rmtree('\\\\?\\' + str(folder), ignore_errors=True)
        with pytest.raises(PermissionError):
            os.unlink('\\\\?\\' + str(folder / 'held'))
        with pytest.raises(PermissionError):
            os.rename('\\\\?\\' + str(folder), tmp_path / 'other')
    assert [p.name for p in folder.iterdir()] == ['held'] and len(disk.refused) >= 3


@pytest.mark.parametrize('number, generations', [
    (errno.EMFILE, True), (errno.EIO, True), (errno.EINVAL, True), (errno.EMFILE, False), (errno.ENFILE, False),
    (errno.ENOMEM, False), (errno.EIO, False), (errno.EACCES, False)])
def test_only_a_file_that_is_not_there_is_missing(monkeypatch, tmp_path, number, generations):
    """No file handle left, a damaged sector, a placeholder whose content is in the cloud (EINVAL, Windows): the file is
    there and says something. „Missing“ would let the recovery choose another content, and an info.json that could not
    be read for once made its dataset „Unvollständig“, the state that offers the deletion."""
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', generations)
    path = tmp_path / 'current'
    path.write_text('text', encoding='utf-8')

    def refused(self, *a, **k):
        raise OSError(number, os.strerror(number), str(self))
    monkeypatch.setattr(Path, 'read_text', refused)
    with pytest.raises(OSError) as unreadable:
        PC.read_small(path)
    assert unreadable.value.errno == number


@pytest.mark.parametrize('number', [5, 13, 24])
def test_a_folder_that_cannot_be_listed_is_not_empty(monkeypatch, tmp_path, number):
    """``Path.rglob`` passes over it: the videos in it would be missing, and an upload deletes on the hub what is missing."""
    (tmp_path / 'videos' / 'scene').mkdir(parents=True)
    (tmp_path / 'videos' / 'scene' / 'file-000.mp4').touch()
    real = os.scandir

    def scandir(path):
        if str(path).endswith('scene'):
            raise OSError(number, os.strerror(number), str(path))
        return real(path)
    monkeypatch.setattr(os, 'scandir', scandir)
    with pytest.raises(OSError):
        PC.files_below(tmp_path)
    assert PC.files_below(tmp_path / 'not there') == []


def test_a_refused_open_carries_no_windows_code_and_is_tried_again(monkeypatch, windows_like, given_time, tmp_path):
    """CPython reports a refused ``open`` as errno 13 alone, so for the pointer, a record or a fresh mp4 the wait
    never happened: an edit failed after one try, and an unreadable pointer read as a missing one."""
    (tmp_path / 'current').write_text('text', encoding='utf-8')
    with NtfsLike(shut=[tmp_path / 'current'], for_s=0.12) as program:
        assert PC.read_small(tmp_path / 'current') == 'text'
    assert program.refused and all(code is None for code, _ in program.refused)
    with NtfsLike([tmp_path / 'current'], for_s=0.12):                  # shared for reading: only the flush is refused
        assert PC.read_small(tmp_path / 'current') == 'text'
        PC.fsync_tree(tmp_path)
    assert PC.read_small(tmp_path / 'missing') is None
    monkeypatch.setattr(PC, 'REPLACE_RETRY_S', 0.1)
    with NtfsLike(shut=[tmp_path / 'current']), pytest.raises(PermissionError):
        PC.read_small(tmp_path / 'current')


def test_a_fresh_file_waits_as_long_as_a_scan_may_take(monkeypatch, windows_like, given_time, tmp_path):
    """Defender holds a file 10 s for its cloud, and an administrator may add 50."""
    (tmp_path / 'new.mp4').write_bytes(b'x')
    clock = Clock(monkeypatch)
    monkeypatch.setattr(PC, 'fsync_file', lambda p: (_ for _ in ()).throw(PermissionError(errno.EACCES, 'x', p)))
    with pytest.raises(PermissionError):
        PC.fsync_tree(tmp_path)
    assert PC.SCAN_WAIT_S == 60.0 and 60.0 <= clock.now - 100.0 <= 60.06


def test_a_folder_is_not_waited_for(monkeypatch, windows_like, given_time, tmp_path):
    clock = Clock(monkeypatch)
    with NtfsLike(), pytest.raises(PermissionError):
        PC.retry_busy(open, tmp_path)
    assert clock.slept == 0


def test_all_waits_of_an_action_together_have_a_bound(monkeypatch, windows_like):
    """A file the account may never read answers like a held one: 30 datasets of them would stop a start for 150 s."""
    clock = Clock(monkeypatch)

    def refused():
        raise refusal(32, 'x')

    def tries(n):
        began = clock.now
        for _ in range(n):
            with pytest.raises(PermissionError):
                PC.retry_busy(refused)
        return clock.now - began
    with PC.patience(12.0):
        assert 12.0 <= tries(30) <= 12.2
        with PC.patience(5.0):                                          # an inner action never gets more
            assert tries(1) == 0
    assert tries(1) == 0, 'and nobody waits after it'
    with PC.patience(12.0):
        with PC.patience(3.0):
            assert 3.0 <= tries(2) <= 3.1
        assert 8.9 <= tries(9) <= 9.2, 'what the inner one used is gone'
    assert PC.ACTION_WAIT_S == 90.0
    assert PC.ACTION_WAIT_S > PC.SCAN_WAIT_S


def test_the_student_reads_which_program_to_think_of():
    from physical_ai_server.data_processing import data_editor_v3 as E
    assert E._swap_failure_de(refusal(5, 'x')) == T.DATASET_FILE_BUSY_DE == (
        'Eine Datei des Datensatzes wird gerade von einem anderen Programm benutzt, zum Beispiel vom Virenscanner. '
        'Bitte in ein paar Sekunden erneut versuchen.')
    assert 'Beim Ersetzen' in E._swap_failure_de(OSError(errno.ENOSPC, 'full'))


def test_an_open_file_is_replaced_under_its_readers(monkeypatch, tmp_path):
    """Windows' ``MoveFileExW`` refuses it (error 5) even while somebody has it open for its attributes alone."""
    import ctypes
    import struct
    new, old = tmp_path / 'jörg.new', tmp_path / 'jörg.json'
    asked, answers = [], {'open': 7, 'renamed': 1}

    class Function:
        def __init__(self, does):
            self.does = does

        def __call__(self, *a):
            assert len(a) == len(self.argtypes)
            return self.does(*a)

    def renamed(handle, kind, info, size):
        flags, folder, length = struct.unpack_from('@IPI', info)
        name = info[20:20 + length].decode('utf-16-le')
        asked.append((handle, kind, flags, folder, name, info[20 + length:], size == len(info)))
        return answers['renamed']
    dll = types.SimpleNamespace(CreateFileW=Function(lambda *a: asked.append(a) or answers['open']),
                                SetFileInformationByHandle=Function(renamed), CloseHandle=Function(lambda h: asked.append(h)))

    def refused(src, dst, winerror=5):
        error = PermissionError(errno.EACCES, 'refused')
        error.winerror = winerror
        raise error
    monkeypatch.setattr(ctypes, 'WinDLL', lambda name: dll, raising=False)
    monkeypatch.setattr(PC, 'WINDOWS', True)
    assert PC.ACCESS_DELETE == 65536 and PC.FILE_SHARE_ALL == 7 and PC.OPEN_EXISTING == 3
    assert PC.FILE_RENAME_INFO_EX == 22 and PC.FILE_RENAME_REPLACE_IF_EXISTS == 1 and PC.FILE_RENAME_POSIX_SEMANTICS == 2
    monkeypatch.setattr(os, 'replace', refused)
    PC.replace_with_retry(new, old)
    assert asked == [(str(new), 0x10000, 7, None, 3, 0, None), (7, 22, 3, 0, str(old), bytes(2), True), 7]
    for answers['open'], answers['renamed'] in ((-1 & (1 << struct.calcsize('P') * 8) - 1, 1), (7, 0)):
        with pytest.raises(PermissionError):                # its reader shares no deletion: today's error
            PC.replace_with_retry(new, old)
    assert asked[-1] == 7 and len(asked) == 3 + 1 + 3, 'every handle is closed'
    monkeypatch.setattr(os, 'replace', lambda *a: refused(*a, winerror=32))
    with pytest.raises(PermissionError):
        PC.replace_with_retry(new, old)
    assert len(asked) == 7, 'somebody has the new file: that is another refusal'


def test_our_reader_shares_everything_on_windows(monkeypatch, tmp_path):
    """Who reads a file and does not share its removal keeps it from being replaced, and is refused himself in the instant in
    which the new one is still open for its rename. Python's own ``open`` is such a reader."""
    file, asked = tmp_path / 'jörg.json', []
    file.write_bytes('{"ä": 1}\r\n'.encode())

    def create(*a):
        asked.append(a)
        if a[0] != str(file):
            error = OSError(errno.EACCES, 'no', a[0])
            error.winerror = 5 if tmp_path.joinpath('folder') == Path(a[0]) else 2
            error.errno = errno.EACCES if error.winerror == 5 else errno.ENOENT
            raise error
        return 77
    monkeypatch.setitem(sys.modules, '_winapi', types.SimpleNamespace(CreateFile=create))
    monkeypatch.setitem(sys.modules, 'msvcrt', types.SimpleNamespace(
        open_osfhandle=lambda handle, flags: asked.append((handle, flags)) or os.open(file, flags)))
    monkeypatch.setattr(PC, 'WINDOWS', True)
    monkeypatch.setattr(PC, 'DATASET_GENERATIONS', True)
    assert PC.GENERIC_READ == 2147483648 and json.loads(PC.read_small(file)) == {'ä': 1}
    assert asked[0] == (str(file), PC.GENERIC_READ, 7, 0, 3, 0, 0) and asked[1][0] == 77
    assert DS.sha256_file(file) == hashlib.sha256(file.read_bytes()).hexdigest() and len(asked) == 4
    assert PC.read_small(tmp_path / 'missing') is None
    (tmp_path / 'folder').mkdir()
    begun = time.monotonic()
    with PC.patience(60.0), pytest.raises(PermissionError) as folder:
        PC.read_small(tmp_path / 'folder')                          # never free, so nobody waits for it
    assert time.monotonic() - begun < 1 and getattr(folder.value, 'winerror', None) is None
    assert folder.value.filename == str(tmp_path / 'folder')


@pytest.mark.parametrize('kind', ['held', 'shut'])
def test_the_emulated_holder_refuses_both_ways(tmp_path, monkeypatch, kind):
    """On Windows the second way asked the real file, which nobody held: nine tests of a refusal saw none (2026-12-24)."""
    old, new, real = tmp_path / 'old', tmp_path / 'new', os.replace
    old.write_bytes(b'old')
    new.write_bytes(b'new')
    monkeypatch.setattr(PC, 'WINDOWS', True)
    monkeypatch.setattr(PC, '_replaced_under_its_readers', lambda src, dst: (real(src, dst), True)[1])
    with NtfsLike(**{kind: [old]}), pytest.raises(PermissionError):
        PC.replace(new, old)
    assert old.read_bytes() == b'old'
    with NtfsLike(**{kind: [tmp_path / 'another']}):
        PC.replace(new, old)
    assert old.read_bytes() == b'new'


REAL_WINDOWS = pytest.mark.skipif(not PC.WINDOWS, reason='what Windows itself refuses and allows')


@contextlib.contextmanager
def held_with(path, access, sharing):
    import _winapi
    handle = _winapi.CreateFile(str(path), access, sharing, _winapi.NULL, _winapi.OPEN_EXISTING, 0, _winapi.NULL)
    try:
        yield
    finally:
        _winapi.CloseHandle(handle)


@REAL_WINDOWS
def test_windows_replaces_a_file_that_somebody_reads(tmp_path, record_property):
    """Read with every sharing, as a scanner does, and asked for its attributes, as ``exists`` does: ``os.replace`` alone is
    refused both times, or this would show nothing. Read as Python's ``open`` does, it is refused, and waited for."""
    old, new = tmp_path / 'a b.json', tmp_path / 'ä.new'
    for what, access, sharing, goes in (('read', 0x80000000, 7, True), ('asked', 0x80, 7, True), ('ours', 0x80000000, 3, False)):
        old.write_bytes(b'old')
        new.write_bytes(what.encode())
        with held_with(old, access, sharing):
            with pytest.raises(PermissionError) as alone:
                os.replace(new, old)
            record_property(what, alone.value.winerror)
            if goes:
                PC.replace_with_retry(new, old)
            else:
                with pytest.raises(PermissionError):
                    PC.replace_with_retry(new, old)
        assert (old.read_bytes(), new.exists()) == ((what.encode(), False) if goes else (b'old', True))
    with open(old, 'rb'), pytest.raises(PermissionError):
        os.unlink(old)
    with held_with(old, 0x80000000, 7):
        os.unlink(old)
        assert not old.exists()


@REAL_WINDOWS
def test_our_readers_and_our_replacements_never_meet(tmp_path, record_property):
    """A file replaced 3 000 times under a reader in another process that has one try each time. Ours is never refused and
    never refuses. Python's own ``open`` is what it is measured against: how often it is refused, and for how long."""
    source = str(PKG.parent)
    reader = textwrap.dedent('''
        import json, sys, time
        sys.path.insert(0, sys.argv[2])
        from physical_ai_server.utils import platform_compat as PC
        PC.DATASET_GENERATIONS = True
        read = (lambda p: PC.read_small(p)) if sys.argv[3] == 'ours' else (lambda p: open(p, encoding='utf-8').read())
        n = refused = 0
        longest = since = 0.0
        print(flush=True)
        while True:
            try:
                text = read(sys.argv[1])
            except PermissionError:
                refused += not since
                since = since or time.perf_counter()
                continue
            longest, since = max(longest, time.perf_counter() - since if since else 0.0), 0.0
            n += 1
            assert text.startswith('{') and text.endswith('}'), text
            if text == '{"last": true}':
                break
        print(json.dumps([n, refused, round(longest * 1e6)]))
    ''')
    for whose in ('ours', 'pythons'):
        old, new = tmp_path / f'{whose}.json', tmp_path / f'{whose}.new'
        old.write_bytes(b'{}')
        with subprocess.Popen([sys.executable, '-X', 'utf8', '-I', '-c', reader, str(old), source, whose],
                              stdout=subprocess.PIPE, text=True) as child:
            assert child.stdout.readline(), 'the reader did not begin'
            waited = 0
            for n in range(3000):
                new.write_bytes(b'{"last": true}' if n == 2999 else b'{"n": %d}' % n)
                try:
                    PC.replace(new, old)
                except PermissionError:
                    waited += 1
                    with PC.patience(60.0):
                        PC.replace_with_retry(new, old)
            reads, refused, longest = json.loads(child.stdout.read())
        record_property(whose, f'{reads} reads, {refused} refused, the longest for {longest} us; {waited} of 3000 '
                               'replacements refused')
        if whose == 'ours':
            assert (refused, waited) == (0, 0) and reads > 100


@REAL_WINDOWS
def test_a_file_we_are_reading_can_go(tmp_path):
    file, new = tmp_path / 'record.json', tmp_path / 'new'
    for how in ('replaced', 'removed'):
        file.write_bytes(b'old')
        new.write_bytes(b'new')
        with PC.open_to_read(file) as reading:
            PC.replace(new, file) if how == 'replaced' else os.unlink(file)
            assert reading.read() == b'old' and file.exists() is (how == 'replaced')


@REAL_WINDOWS
def test_nobody_who_only_looks_stops_a_replace(tmp_path, record_property):
    """The page's list asks for these files in another process, whenever it likes."""
    old, new = tmp_path / 'record.json', tmp_path / 'new'
    old.write_bytes(b'0')
    look = subprocess.Popen([sys.executable, '-I', '-c', textwrap.dedent('''
        import contextlib, os, pathlib, sys
        old = pathlib.Path(sys.argv[1])
        print(flush=True)
        while True:
            with contextlib.suppress(OSError):
                old.exists(), old.stat(), os.path.getmtime(old)
    '''), str(old)], stdout=subprocess.PIPE)
    try:
        look.stdout.readline()
        refused = 0
        for n in range(2000):
            new.write_bytes(b'%d' % n)
            try:
                os.replace(new, old)
            except PermissionError:
                refused += 1
                PC.replace_with_retry(new, old)
    finally:
        look.kill()
        look.wait()
    record_property('refused_without', refused)
    assert old.read_bytes() == b'1999'


def test_an_unlink_waits_too_and_takes_a_missing_file(monkeypatch, given_time, tmp_path):
    PC.unlink_with_retry(tmp_path / 'never there')
    (tmp_path / 'f').touch()
    monkeypatch.setattr(PC, 'REPLACE_RETRY_S', 0.1)
    with NtfsLike([tmp_path / 'f']), pytest.raises(PermissionError):
        PC.unlink_with_retry(tmp_path / 'f')
    PC.unlink_with_retry(tmp_path / 'f')
    assert not (tmp_path / 'f').exists()


def _name_of(node):
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None


def _callers(names):
    """``{file: {function}}`` that name one of ``names``, the innermost function of each use."""
    out = {}
    for path in sorted(PKG.rglob('*.py')):
        def walk(node, inside):
            for child in ast.iter_child_nodes(node):
                here = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else inside
                used = child.attr if isinstance(child, ast.Attribute) else child.id if isinstance(child, ast.Name) \
                    else None
                if used in names:
                    out.setdefault(path.relative_to(PKG).as_posix(), set()).add(here)
                walk(child, here)
        walk(ast.parse(path.read_text(encoding='utf-8')), '<module>')
    return out


def test_a_file_is_flushed_through_a_handle_that_may_write(tmp_path, monkeypatch):
    """Windows' FlushFileBuffers refuses a handle opened for reading; ``os.fsync`` then raises EBADF. On POSIX the names in
    every folder are flushed too."""
    flushed = []

    def fsync(fd):
        folder = stat.S_ISDIR(os.fstat(fd).st_mode)
        if not folder:
            os.write(fd, b'')                                           # EBADF on a descriptor opened for reading
        flushed.append(folder)
    monkeypatch.setattr(os, 'fsync', fsync)
    for name in ('a', 'sub/b'):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_bytes(b'content')
    PC.fsync_tree(tmp_path)
    assert flushed == [False, False] + [True, True] * (not PC.WINDOWS)
    assert (tmp_path / 'a').read_bytes() == b'content'


def test_no_retry_can_hold_up_a_frame():
    """The recorder names a retry only where it opens a dataset, and on the tick that finds none open yet; what it
    calls of the others while a take runs (its crash marker, ``replace`` and one try) names none. A file held at a
    checkpoint or before a save is tried again by the next tick (``test_data_manager_generations.py``)."""
    callers = _callers({'retry_busy', 'replace_with_retry', 'unlink_with_retry', 'fsync_tree', 'read_small'})
    assert callers.pop('data_processing/data_manager.py') == {
        '_open_or_create_dataset', '_settle_interrupted_session',       # a START, before the first frame
        '_create_dataset_card'}                                         # an upload, in its own process
    assert set(callers) == {'utils/platform_compat.py', 'data_processing/dataset_paths.py',
                            'data_processing/dataset_sync.py', 'data_processing/hub_sync.py',
                            'data_processing/data_editor_v3.py', 'data_processing/v3_surgery.py',
                            'data_processing/save_journal.py', 'daten/library.py',
                            'data_processing/hf_token_crypto.py',      # the robot's public key: on a thread of its own
                            'workflow/autocal/store.py'}, callers       # the tower's calibration: it gives itself no time
    calibration = ast.parse((PKG / 'workflow' / 'autocal' / 'store.py').read_text(encoding='utf-8'))
    assert not {'patience', 'sleep'} & {_name_of(node) for node in ast.walk(calibration)}
    assert callers['data_processing/save_journal.py'] == {'settle'} == _callers({'settle'})['data_processing/data_manager.py'] \
        - {'_settle_interrupted_session'} | {'settle'}, 'a dead session\'s note: at a START, never on a tick'
    recorder = ast.parse((PKG / 'data_processing' / 'data_manager.py').read_text(encoding='utf-8'))
    # These read the pointer, or hold the dataset's lock: at a START, and where an upload answers in its own process.
    asking = _callers({'live_dir', '_with_stage_lock'})['data_processing/data_manager.py']
    assert asking == {'_folder_at_start', '_check_dataset_exists', '_settle_edit', '_settle_interrupted_session', '_ask',
                      '_open_or_create_dataset', '_why_it_does_not_open_de', '_create_dataset', '_write_create_record',
                      '_upload_info_json', '_stay_private', '_note_who_may_see'}
    opening = next(n for n in ast.walk(recorder) if isinstance(n, ast.FunctionDef) and n.name == '_open_or_create_dataset')
    once = next(n for n in ast.walk(opening) if isinstance(n, ast.If) and ast.unparse(n.test) == 'dataset is None')
    inside = set(ast.walk(once))
    assert not [n.lineno for n in ast.walk(opening) if isinstance(n, ast.Attribute)
                and n.attr in ('live_dir', 'retry_busy') and n not in inside], \
        'every tick calls it: only the first one, which opens the dataset, may wait'
    marker = next(n for n in ast.walk(recorder) if isinstance(n, ast.FunctionDef) and n.name == '_put_session_marker')
    assert 'platform_compat.replace(' in ast.unparse(marker) and 'write_json_atomic' not in ast.unparse(marker)


def _without_an_encoding(path):
    """Text read or written in the platform's own encoding: cp1252 on a German Windows PC."""
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Call) and not any(k.arg in ('encoding', None) for k in node.keywords):
            name = ast.unparse(node.func).split('.')[-1]
            if name in ('read_text', 'write_text') and len(node.args) < (1 if name == 'read_text' else 2):
                yield node.lineno
            elif isinstance(node.func, ast.Name) and name == 'open':
                mode = next((k.value for k in node.keywords if k.arg == 'mode'), (node.args[1:2] or [None])[0])
                if mode is None or (isinstance(mode, ast.Constant) and 'b' not in mode.value):
                    yield node.lineno


def test_every_text_file_of_a_dataset_and_of_its_tests_names_its_encoding():
    """29 tests of the workers never ran on Windows: the fake hub's text was written without one. (The v2.1 editor is
    ROBOTIS' own file; Daten refuses such a dataset, and the native app runs in UTF-8 mode.)"""
    files = [p for folder in ('daten', 'data_processing', 'utils') for p in (PKG / folder).rglob('*.py')]
    files += [PKG / 'scene_provenance.py', PKG / 'record_rule.py']
    files += [p for pattern in ('test_da*.py', 'test_v3_*.py', 'test_platform_compat.py', 'swap_steps.py', 'ntfs_like.py')
              for p in Path(__file__).parent.glob(pattern)]
    # the fake hub every worker test runs against, and the recorder's tests
    root_tests = Path(__file__).resolve().parents[3] / 'robotis_ai_setup' / 'tests'
    files += [root_tests / 'test_hub_sync_upload.py', root_tests / 'test_data_manager_generations.py']
    assert len(files) > 40
    assert {p.name: lines for p in files if (lines := list(_without_an_encoding(p)))} == {
        'data_editor.py': list(_without_an_encoding(PKG / 'data_processing' / 'data_editor.py'))}


# Who replaces a file by himself, and why nobody's open file can stop him or cost a student anything.
REPLACES_BY_HIMSELF = {
    'utils/platform_compat.py': 'the one place',
    'scene_provenance.py': 'a new name in a dataset nobody else knows yet; its callers wait for the temp file (stdlib only)',
    'record_rule.py': 'the same',
    'data_processing/hub_sync.py': 'a new name (``_sign``): the next file is tried when one is held',
    'data_processing/hf_token_store.py': "the image's slot; the native app keeps the token in memory",
    'data_processing/hf_token_crypto.py': 'one try and an error, until C4-11a comes: there a thread of its own goes on trying',
    'workflow/autocal/store.py': 'one try and an error, until C4-11a comes: there its readers and its writer take turns',
}


def test_a_file_is_replaced_in_one_place():
    """Windows refuses it while anybody has the old one open, however he shares it (``platform_compat.replace``)."""
    by_himself = {}
    for path in sorted(PKG.rglob('*.py')):
        calls = [node for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))) if isinstance(node, ast.Attribute)
                 and node.attr == 'replace' and ast.unparse(node.value) == 'os']
        if calls:
            by_himself[path.relative_to(PKG).as_posix()] = len(calls)
    assert set(by_himself) == set(REPLACES_BY_HIMSELF), 'use platform_compat.replace, or say here why not'


def test_no_process_is_probed_with_a_signal():
    """``os.kill(pid, 0)`` asks on POSIX; on Windows signal 0 is CTRL_C_EVENT and is SENT. The one probe of the
    package is in the cleaner's text, and Windows starts no cleaner."""
    uses = [(path.name, node.lineno) for path in PKG.rglob('*.py')
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
            if isinstance(node, ast.Attribute) and node.attr == 'kill' and ast.unparse(node) == 'os.kill']
    assert uses == []
    from physical_ai_server.daten import download_worker as W
    assert W._CLEANER.count('os.kill(pid, 0)') == 1


def test_windows_starts_no_cleaner(monkeypatch, tmp_path):
    from physical_ai_server.daten import download_worker as W
    monkeypatch.setitem(W._held, 'tmp', None)
    monkeypatch.setattr(W.subprocess, 'Popen', lambda *a, **k: pytest.fail('a cleaner was started'))
    with monkeypatch.context() as windows:
        windows.setattr(PC, 'DATASET_GENERATIONS', True)
        windows.delattr(os, 'O_DIRECTORY', raising=False)
        W._claim_tmp(str(tmp_path))
    W._remove_after_exit(tmp_path)
    assert W._held['tmp'] is None and tmp_path.is_dir()


# ── folders ───────────────────────────────────────────────────────────────────

def test_the_images_folders_stay_and_the_native_apps_are_the_users(monkeypatch, tmp_path):
    from physical_ai_server.data_processing import dataset_paths as P
    monkeypatch.setattr(PC, 'WINDOWS', False)
    monkeypatch.delenv('EDUBOTICS_DATA_ROOT', raising=False)
    assert PC.data_root() is None
    assert PC.runtime_dir('daten', '/run/edubotics-daten') == Path('/run/edubotics-daten')
    assert P.dataset_root() == Path.home() / '.cache/huggingface/lerobot'
    assert P.model_root() == Path.home() / 'ros2_ws/outputs/train'
    monkeypatch.setenv('EDUBOTICS_DATA_ROOT', str(tmp_path / 'Jürgen' / 'datasets'))
    assert P.dataset_root() == tmp_path / 'Jürgen' / 'datasets'
    assert P.model_root() == tmp_path / 'Jürgen' / 'models'
    assert PC.runtime_dir('daten', '/run/edubotics-daten') == tmp_path / 'Jürgen' / 'run' / 'daten'
    assert not (tmp_path / 'Jürgen').exists(), 'nothing is made by asking'


def test_without_a_station_windows_takes_the_folder_that_never_roams(monkeypatch, tmp_path):
    monkeypatch.setattr(PC, 'WINDOWS', True)
    monkeypatch.delenv('EDUBOTICS_DATA_ROOT', raising=False)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'AppData' / 'Local'))
    assert PC.data_root() == tmp_path / 'AppData' / 'Local' / 'EduBoticsStation' / 'datasets'


def test_the_sidecars_files_are_under_the_users_folder(monkeypatch, tmp_path):
    """On a Mac the sidecar started by hand failed on /run every 30 s; its clips lay in the shared /tmp."""
    pytest.importorskip('av')
    from physical_ai_server.daten import library as L
    from physical_ai_server.daten import link_tokens as LT
    monkeypatch.setenv('EDUBOTICS_DATA_ROOT', str(tmp_path / 'datasets'))
    monkeypatch.setattr(LT, '_process_secret', None)
    secret = LT.load_or_create_secret()
    assert (tmp_path / 'run' / 'daten' / 'secret').read_bytes() == secret == LT.load_or_create_secret()
    assert L.Library(root=tmp_path).clip_tmp_dir == tmp_path / 'run' / 'daten-clips'
    monkeypatch.delenv('EDUBOTICS_DATA_ROOT')
    monkeypatch.setattr(PC, 'WINDOWS', False)
    assert L.Library(root=tmp_path).clip_tmp_dir == Path('/tmp/edubotics-daten')


def test_the_secret_is_written_as_bytes(monkeypatch, tmp_path):
    """Windows' text mode turns a 0x0A in the 32 random bytes into two: a file of the wrong length, every 9th time."""
    from physical_ai_server.daten import link_tokens as LT
    flags, real = [], os.open
    monkeypatch.setattr(os, 'O_BINARY', 1 << 30, raising=False)
    monkeypatch.setattr(os, 'open', lambda p, f, *a: (flags.append(f), real(p, f & ~(1 << 30), *a))[1])
    monkeypatch.setattr(LT, '_process_secret', None)
    LT.load_or_create_secret(str(tmp_path))
    assert [f for f in flags if f & os.O_WRONLY] and all(f & (1 << 30) for f in flags if f & os.O_WRONLY)


# ── the lock ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def msvcrt(monkeypatch):
    """``msvcrt.locking`` of one byte, exclusive per open file; closing alone frees nothing here."""
    held = {}

    def locking(fd, mode, count):
        st = os.fstat(fd)
        assert mode in (0, 2) and count == 1
        if held.get((st.st_dev, st.st_ino), fd) != fd:
            raise PermissionError(errno.EACCES, 'Permission denied')
        if mode == 0:
            del held[(st.st_dev, st.st_ino)]
        else:
            held[(st.st_dev, st.st_ino)] = fd
    module = types.SimpleNamespace(locking=locking, LK_NBLCK=2, LK_UNLCK=0)
    monkeypatch.setitem(sys.modules, 'msvcrt', module)
    return held


def test_the_stage_lock_without_flock(monkeypatch, msvcrt, tmp_path):
    from physical_ai_server.data_processing import hub_sync as H
    monkeypatch.setattr(H, 'fcntl', None)
    monkeypatch.setattr(PC, 'WINDOWS', True)
    fd = H.stage_lock(tmp_path / 'ns' / 'ds')
    with pytest.raises(BlockingIOError):
        H.stage_lock(tmp_path / 'ns' / 'ds', wait_s=0)
    H.release_lock(fd)
    assert msvcrt == {}, 'unlocked before it is closed: Windows names no time for what a close releases'
    H.release_lock(H.stage_lock(tmp_path / 'ns' / 'ds', wait_s=0))


# ── worker processes ──────────────────────────────────────────────────────────

class _Popen:
    pid, _handle = 4711, 0xABC

    def __init__(self, argv, **options):
        self.argv, self.options = argv, options


def test_on_posix_a_worker_starts_as_before(monkeypatch):
    monkeypatch.setattr(PC, 'WINDOWS', False)
    monkeypatch.setattr(PC, 'sys', types.SimpleNamespace(executable='/py', flags=types.SimpleNamespace(isolated=0)))
    argv = PC.worker_argv('a.b', 10)
    assert argv == ['nice', '-n', '10', '/py', '-m', 'a.b']
    p = PC.start_worker(_Popen, argv, 10, text=True)
    assert (p.argv, p.options) == (argv, {'start_new_session': True, 'text': True})


@pytest.fixture()
def jobs(monkeypatch):
    """``edubotics_proc`` with its Job Object calls recorded; ``fail`` makes the adoption fail."""
    calls = types.SimpleNamespace(log=[], fail=False)

    def adopt(handle, pid, into=None):
        calls.log.append(('adopt', handle, pid, into))
        if calls.fail:
            raise OSError('no job')
    made = types.SimpleNamespace(
        new_job=lambda: calls.log.append(('new',)) or 0x50, adopt_suspended=adopt,
        adopt_running=lambda handle: calls.log.append(('running', handle)),
        terminate=lambda job: calls.log.append(('terminate', job)), close=lambda job: calls.log.append(('close', job)))
    spawn = types.SimpleNamespace(CREATE_NO_WINDOW=0x08000000, CREATE_SUSPENDED=4,
                                  abandon=lambda p: calls.log.append(('abandon', p.pid)))
    monkeypatch.setitem(sys.modules, 'edubotics_proc', types.SimpleNamespace(jobs=made, spawn=spawn))
    monkeypatch.setattr(PC, 'WINDOWS', True)
    monkeypatch.setattr(PC, 'sys', types.SimpleNamespace(executable='py.exe', flags=types.SimpleNamespace(isolated=1)))
    return calls


@pytest.mark.parametrize('nice,priority', [(10, 0x4000), (19, 0x40)])
def test_on_windows_a_worker_starts_low_in_a_job_of_its_own(jobs, nice, priority):
    argv = PC.worker_argv('a.b', nice)
    assert argv[:5] == ['py.exe', '-X', 'utf8', '-I', '-c'] and argv[-2:] == [str(PARENT), 'a.b']
    p = PC.start_worker(_Popen, argv, nice, text=True)
    assert p.options == {'creationflags': 0x08000000 | 4 | priority, 'text': True, 'encoding': 'utf-8',
                         'errors': 'replace'}
    assert jobs.log == [('new',), ('adopt', 0xABC, 4711, 0x50)]
    PC.kill_tree(p)
    del p
    assert jobs.log[2:] == [('terminate', 0x50), ('close', 0x50)]


def test_a_workers_output_is_read_as_utf8_whatever_the_pcs_code_page_is(jobs, monkeypatch):
    """The hub client's progress bar holds a byte (0x8F) the German code page has no letter for: the reader stopped
    there, and a result right behind it was lost. And a letter cut in two by a crash stops nobody either."""
    monkeypatch.setattr(PC, 'sys', sys)

    def windows_popen(argv, creationflags, **options):
        process = subprocess.Popen(argv, **{'encoding': 'cp1252', **options})
        if not hasattr(process, '_handle'):                             # on Windows it has its own, and needs it
            process._handle = 0xABC
        return process
    child = ("import sys; sys.stdout.buffer.write('\\r22%|\u2588\u2588\u258f'.encode() + b'RESULT ' "
             "+ 'Würfel'.encode() + b'\\n' + b'cut \\xe2\\x96')")
    process = PC.start_worker(windows_popen, [sys.executable, '-c', child], 10, stdout=subprocess.PIPE, text=True)
    lines = process.communicate(timeout=60)[0].splitlines()
    assert any(line.endswith('RESULT Würfel') for line in lines) and lines[-1].startswith('cut '), lines


def test_a_worker_the_job_cannot_take_never_runs(jobs):
    jobs.fail = True
    with pytest.raises(OSError, match='no job'):
        PC.start_worker(_Popen, ['py.exe'], 10)
    assert ('abandon', 4711) in jobs.log


def test_the_hugging_face_worker_ends_with_the_node_on_windows(jobs, monkeypatch):
    process = types.SimpleNamespace(sentinel=0xDEF)
    PC.end_with_this_process(process)
    assert jobs.log == [('running', 0xDEF)]
    monkeypatch.setattr(PC, 'WINDOWS', False)
    PC.end_with_this_process(process)
    assert len(jobs.log) == 1
    start = next(n for n in ast.walk(ast.parse((PKG / 'data_processing' / 'hf_api_worker.py').read_text('utf-8')))
                 if isinstance(n, ast.FunctionDef) and n.name == 'start')
    text = ast.unparse(start)
    assert text.index('self.process.start()') < text.index('end_with_this_process(self.process)')


def test_kill_tree_ends_a_worker_and_what_it_started():
    """Real on every platform. Both processes hold the pipe, so its end proves both are gone."""
    grandchild = 'import time; time.sleep(120)'
    worker = ('import subprocess, sys, time\n'
              f'subprocess.Popen([sys.executable, "-c", {grandchild!r}])\n'
              'print("started", flush=True)\ntime.sleep(120)\n')
    process = PC.start_worker(subprocess.Popen, [sys.executable, '-c', worker], 10, stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == 'started'
    finally:
        PC.kill_tree(process)
    assert process.communicate(timeout=60)[0] == ''


# ── a process that waits for its parent's next line ───────────────────────────

LOADED_S = 120.0                      # a cold runner loads these libraries within a few seconds
STILL_S = 20.0

WAITS = """
import faulthandler, importlib.util, os, subprocess, sys, threading
from physical_ai_server.utils import platform_compat
own = platform_compat.own_stdin() if OWN else sys.stdin
assert own.readline() == 'first\\n'
later = threading.Thread(target=lambda: print('LATER', own.readline().strip(), repr(own.readline()), flush=True))
later.start()
faulthandler.dump_traceback_later(STILL_S / 2)            # says in stderr where it stands still
for name in ('numpy', 'scipy.linalg', 'pyarrow', 'av', 'huggingface_hub', 'cv2'):
    if importlib.util.find_spec(name.split('.')[0]):
        importlib.import_module(name)
if OWN:
    assert (sys.stdin.read(), os.read(0, 1)) == ('', b'')
    subprocess.run([sys.executable, '-c', 'import sys; assert sys.stdin.read() == str()'], check=True)
    if sys.platform == 'win32':
        import ctypes
        kernel32 = ctypes.WinDLL('kernel32')
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        assert kernel32.GetFileType(ctypes.c_void_p(kernel32.GetStdHandle(-10))) == 2         # NUL, not the pipe
faulthandler.cancel_dump_traceback_later()
print('LOADED', flush=True)
later.join()
"""


def _waits(tmp_path, own):
    """A child that waits for its second line on a thread and loads libraries; its lines arrive in a queue."""
    code = with_path(f'OWN, STILL_S = {own}, {STILL_S}\n{WAITS}', PARENT)
    told = open(tmp_path / 'stderr.txt', 'w', encoding='utf-8')
    child = subprocess.Popen([sys.executable, '-X', 'utf8', '-I', '-c', code], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=told, text=True, encoding='utf-8')
    told.close()
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line.strip()) for line in child.stdout], daemon=True).start()
    child.stdin.write('first\n')
    child.stdin.flush()
    return child, lines


def _ended(child):
    child.kill()
    with contextlib.suppress(OSError):
        child.stdin.close()
    child.wait(LOADED_S)


def test_who_waits_for_a_line_on_its_own_stdin_can_load_and_start_what_it_likes(tmp_path):
    child, lines = _waits(tmp_path, own=True)
    try:
        try:
            assert lines.get(timeout=LOADED_S) == 'LOADED'
        except queue.Empty:
            raise AssertionError((tmp_path / 'stderr.txt').read_text(encoding='utf-8')) from None
        child.stdin.write('second ä\n')
        child.stdin.close()
        assert lines.get(timeout=LOADED_S) == "LATER second ä ''"
        assert child.wait(LOADED_S) == 0
    finally:
        _ended(child)


def test_without_it_windows_holds_the_process_until_the_line_comes(tmp_path):
    """The control: elsewhere nothing waits. Should it fail on Windows one day, no library asks what stdin is any more,
    and ``own_stdin`` may go."""
    child, lines = _waits(tmp_path, own=False)
    try:
        if sys.platform == 'win32':
            with pytest.raises(queue.Empty):
                lines.get(timeout=STILL_S)
            folder = os.environ.get('EDUBOTICS_PROOF_DIAGNOSTICS')
            if folder and os.path.isdir(folder):
                shutil.copy(tmp_path / 'stderr.txt', Path(folder) / 'who-asks-about-stdin.txt')
            child.stdin.write('second\n')
            child.stdin.close()                           # else the next read may wait before the library is let on
        assert lines.get(timeout=LOADED_S) in ('LOADED', "LATER second ''"), 'the line set it free'
    finally:
        _ended(child)


def test_a_process_without_a_stdin_is_answered_that(monkeypatch):
    for nothing in (None, io.StringIO('a line')):
        monkeypatch.setattr(sys, 'stdin', nothing)
        assert PC.own_stdin() is nothing
