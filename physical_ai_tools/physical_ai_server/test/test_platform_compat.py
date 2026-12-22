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
import errno
import os
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import types

import pytest

from child_path import with_path
from ntfs_like import NtfsLike, refusal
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


@pytest.mark.parametrize('code', [5, 32, 33])
def test_a_file_another_program_holds_is_tried_again(monkeypatch, tmp_path, code):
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
    monkeypatch.setattr(os, 'replace', lambda *a: (_ for _ in ()).throw(error))
    with pytest.raises(OSError) as raised:
        PC.replace_with_retry('a', 'b')
    assert raised.value is error and clock.slept == 0 and not PC.is_busy(error)


def test_the_retry_ends_after_its_bound_with_the_programs_error(monkeypatch):
    clock = Clock(monkeypatch)
    monkeypatch.setattr(os, 'replace', lambda *a: (_ for _ in ()).throw(refusal(32, 'x')))
    with pytest.raises(PermissionError) as raised:
        PC.replace_with_retry('a', 'b')
    assert PC.is_busy(raised.value) and PC.REPLACE_RETRY_S == 5.0
    assert 5.0 <= clock.now - 100.0 <= 5.06


def test_the_student_reads_which_program_to_think_of():
    from physical_ai_server.data_processing import data_editor_v3 as E
    assert E._swap_failure_de(refusal(5, 'x')) == T.DATASET_FILE_BUSY_DE == (
        'Eine Datei des Datensatzes wird gerade von einem anderen Programm benutzt, zum Beispiel vom Virenscanner. '
        'Bitte in ein paar Sekunden erneut versuchen.')
    assert 'wiederhergestellt' in E._swap_failure_de(OSError(errno.ENOSPC, 'full'))


def test_an_unlink_waits_too_and_takes_a_missing_file(monkeypatch, tmp_path):
    PC.unlink_with_retry(tmp_path / 'never there')
    (tmp_path / 'f').touch()
    monkeypatch.setattr(PC, 'REPLACE_RETRY_S', 0.1)
    with NtfsLike([tmp_path / 'f']), pytest.raises(PermissionError):
        PC.unlink_with_retry(tmp_path / 'f')
    PC.unlink_with_retry(tmp_path / 'f')
    assert not (tmp_path / 'f').exists()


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
    """Windows' FlushFileBuffers refuses a handle opened for reading; ``os.fsync`` then raises EBADF."""
    flushed = []

    def fsync(fd):
        os.write(fd, b'')                                               # EBADF on a descriptor opened for reading
        flushed.append(fd)
    monkeypatch.setattr(os, 'fsync', fsync)
    for name in ('a', 'sub/b'):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_bytes(b'content')
    PC.fsync_tree(tmp_path)
    assert len(flushed) == 2 and (tmp_path / 'a').read_bytes() == b'content'


def test_no_retry_can_hold_up_a_frame():
    """A retry waits up to 5 s. The recorder's own files name none, and what it calls of the others while a take runs
    (its crash marker, ``os.replace`` and one try) neither."""
    callers = _callers({'retry_busy', 'replace_with_retry', 'unlink_with_retry', 'fsync_tree'})
    assert set(callers) == {'utils/platform_compat.py', 'data_processing/dataset_paths.py',
                            'data_processing/dataset_sync.py', 'data_processing/hub_sync.py',
                            'data_processing/data_editor_v3.py'}, callers
    recorder = ast.parse((PKG / 'data_processing' / 'data_manager.py').read_text(encoding='utf-8'))
    marker = next(n for n in ast.walk(recorder) if isinstance(n, ast.FunctionDef) and n.name == '_write_session_marker')
    assert 'os.replace' in ast.unparse(marker) and 'write_json_atomic' not in ast.unparse(marker)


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
        windows.setattr(os, 'name', 'nt')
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
    """``msvcrt.locking`` of one byte, exclusive per open file."""
    held = {}

    def locking(fd, mode, count):
        st = os.fstat(fd)
        assert (mode, count) == (2, 1)
        if held.get((st.st_dev, st.st_ino), fd) != fd:
            raise PermissionError(errno.EACCES, 'Permission denied')
        held[(st.st_dev, st.st_ino)] = fd
    module = types.SimpleNamespace(locking=locking, LK_NBLCK=2)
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
    msvcrt.clear()                                                      # Windows' own, with the descriptor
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
    assert p.options == {'creationflags': 0x08000000 | 4 | priority, 'text': True}
    assert jobs.log == [('new',), ('adopt', 0xABC, 4711, 0x50)]
    PC.kill_tree(p)
    del p
    assert jobs.log[2:] == [('terminate', 0x50), ('close', 0x50)]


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
