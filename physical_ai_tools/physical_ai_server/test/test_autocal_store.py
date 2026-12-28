#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``autocal.store`` (spec 40 S4): the stored arm check — round trip, the
version counter, and a file made under another contract reads as absent."""

from __future__ import annotations

import collections
import contextlib
import errno
import json
import os
import threading
import time

import pytest

from physical_ai_server.utils import platform_compat
from physical_ai_server.workflow import scene_fixture as sf
from physical_ai_server.workflow.autocal import store


def _cal(**over):
    data = {
        'v': 1, 'fixture_id': sf.FIXTURE_ID, 'contract_hash': sf.contract_hash(), 'profile_id': 'v1_studio',
        'camera_profile_id': 'tower_v1', 'image_size': [1920, 1080], 'created_utc': '2026-11-20T08:00:00Z',
        'kb': {'f': 1031.2, 'aspect': 1.001, 'cx': 961.0, 'cy': 538.2, 'k1': 0.05, 'k2': -0.04},
        'print_scale': 1.0012, 'joint_offsets_rad': [0.0, 0.004, -0.002, 0.001, 0.0],
        'axis_tilts_rad': [0.001, 0.0, -0.002, 0.0005, 0.003, -0.001], 'tilt': [0.002, -0.001],
        'mat_pose': [0.0011, -0.0004, 0.003], 'camera_pose_mat': {'rvec': [2.1, 0.3, -0.2], 't': [0.01, 0.2, 0.55]},
        'lens_w': [-0.1012, 0.0991, 0.5761], 'fixture_xy_mat': [[0.0, 0.0]] * 8, 'fixture_px': [[900.0, 400.0]] * 8,
        'mount': {'rvec': [0.0, 0.1, 0.0], 't': [0.0, -0.095, -0.11]}, 'droop_envelope_rad': [0.001, 0.02, 0.01, 0.004, 0.001],
        'tower_pose': [0.004, 0.0005, -0.0003], 'tower_fit_rms_m': 0.0002, 'target_removed': False,
        'droop_warning': None, 'notes': [],
        'quality': {'poses_used': 20, 'rms_px': 0.21, 'holdout_rms_px': 0.4, 'holdout_p95_mm': 0.4,
                    'field_tags': 14, 'sharpness': 80.0},
    }
    data.update(over)
    return data


def test_round_trip(tmp_path):
    s = store.Store(str(tmp_path))
    assert s.read('v1_studio').status == 'none'
    s.write(_cal())
    r = s.read('v1_studio', (1920, 1080))
    assert r.status == 'ok' and r.data == _cal()
    assert s.path == os.path.join(str(tmp_path), 'calibration', 'arm_check.json')
    assert [p for p in os.listdir(os.path.dirname(s.path)) if p.endswith('.tmp')] == []


def test_every_write_bumps_the_version(tmp_path):
    s = store.Store(str(tmp_path))
    v0 = store.version()
    s.write(_cal())
    assert store.version() == v0 + 1
    assert s.set_target_removed('v1_studio', True)
    assert store.version() == v0 + 2
    assert s.read('v1_studio').data['target_removed'] is True
    # another instance on the same directory shares the counter
    store.Store(str(tmp_path)).write(_cal())
    assert store.version() == v0 + 3


@pytest.mark.parametrize('field,value', [
    ('contract_hash', '0' * 64),
    ('fixture_id', 'tower_v0'),
    ('profile_id', 'omx_full'),
    ('image_size', [640, 480]),
])
def test_another_contract_profile_or_image_size_reads_as_absent(tmp_path, field, value):
    s = store.Store(str(tmp_path))
    s.write(_cal(**{field: value}))
    assert s.read('v1_studio', (1920, 1080)).status == 'contract_changed'
    assert s.read('v1_studio', (1920, 1080)).data is None


def test_a_broken_or_incomplete_file_reads_as_none(tmp_path):
    s = store.Store(str(tmp_path))
    os.makedirs(os.path.dirname(s.path))
    with open(s.path, 'w', encoding='utf-8') as fh:
        fh.write('{not json')
    assert s.read('v1_studio').status == 'none'
    data = _cal()
    del data['tower_pose']
    with open(s.path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh)
    assert s.read('v1_studio').status == 'none'


def test_an_incomplete_or_non_finite_calibration_is_never_written(tmp_path):
    s = store.Store(str(tmp_path))
    v0 = store.version()
    data = _cal()
    del data['lens_w']
    with pytest.raises(ValueError):
        s.write(data)
    with pytest.raises(ValueError):
        s.write(_cal(print_scale=float('nan')))
    assert not os.path.exists(s.path)
    assert store.version() == v0


def test_set_target_removed_needs_a_valid_arm_check(tmp_path):
    s = store.Store(str(tmp_path))
    assert s.set_target_removed('v1_studio', True) is False
    s.write(_cal(contract_hash='1' * 64))
    assert s.set_target_removed('v1_studio', True) is False


def test_the_last_mat_check_is_kept_beside_it(tmp_path):
    s = store.Store(str(tmp_path))
    assert s.read_mat_check_last() is None
    s.write_mat_check_last({'ok': True, 'code': 'ok', 'notes': ['mat_moved']})
    assert s.read_mat_check_last() == {'ok': True, 'code': 'ok', 'notes': ['mat_moved']}


# ── Windows: a file somebody has open is not replaced, moved or deleted ──────────

@pytest.fixture
def windows(monkeypatch):
    """``readers[path]``: how many have it open; while there is one, the three operations are refused with error 5, as
    measured on the real Windows (``native/tests/test_kit_admit_windows.py``)."""
    readers, refused = collections.Counter(), []

    class File:
        def __init__(self, path, *how, **more):
            self.path, self.file = str(path), open(path, *how, **more)

        def __enter__(self):
            readers[self.path] += 1
            time.sleep(0.0005)                            # a reader that is caught in the middle
            return self.file

        def __exit__(self, *_):
            self.file.close()
            readers[self.path] -= 1

    def unless_open(operation):
        def do(path, *to):
            for name in (path, *to):
                if readers[str(name)]:
                    refused.append(str(name))
                    error = PermissionError(errno.EACCES, 'Zugriff verweigert', str(name))
                    error.winerror = 5
                    raise error
            return operation(path, *to)
        return do
    monkeypatch.setattr(store, 'open', File, raising=False)
    monkeypatch.setattr(os, 'replace', unless_open(os.replace))
    monkeypatch.setattr(os, 'unlink', unless_open(os.unlink))
    assert platform_compat._RETRY_POLL_S == 0.05
    monkeypatch.setattr(platform_compat, '_RETRY_POLL_S', 0.005)
    readers.refused = refused
    return readers


def test_the_node_s_own_readers_are_never_in_the_way_of_a_write(tmp_path, windows):
    """FAILS FIRST (native C4-11a): the state's 1 Hz reader, and whoever else of the node reads, against every write."""
    s, over, reads = store.Store(str(tmp_path)), threading.Event(), collections.Counter()

    def read():
        while not over.is_set():
            reads[s.read_baseline('v1_studio').status] += 1
            s.read_mat_check_last()
    threads = [threading.Thread(target=read) for _ in range(4)]
    for thread in threads:
        thread.start()
    try:
        for number in range(60):
            s.write(_cal(print_scale=1.0 + number * 1e-5))
            s.write_mat_check_last({'ok': True, 'number': number})
            s.write_camera_only(_camera_only())
            assert s.retire_arm_check() and s.discard_camera_only()
    finally:
        over.set()
        for thread in threads:
            thread.join(30)
    assert windows.refused == [] and reads['ok'] > 20 and reads['none'] > 0


def _camera_only():
    data = {k: v for k, v in _cal(kind='camera_only', lens_source='handheld', camera_profile_id=None).items()
            if k in store.CAMERA_ONLY_REQUIRED_KEYS}
    assert set(data) == set(store.CAMERA_ONLY_REQUIRED_KEYS)
    return data


def test_a_file_another_program_has_is_waited_for_where_there_is_time(tmp_path, windows):
    s = store.Store(str(tmp_path))
    s.write(_cal())
    windows[s.path] += 1

    def lets_go():
        """Once it was in the way: on a slow disk the new file alone took longer than any time set here."""
        end = time.monotonic() + 30
        while not windows.refused and time.monotonic() < end:
            time.sleep(0.005)
        windows[s.path] -= 1
    threading.Thread(target=lets_go, daemon=True).start()
    with platform_compat.patience(30):
        s.write(_cal(print_scale=1.0))
    assert windows.refused and s.read('v1_studio').data['print_scale'] == 1.0


@pytest.mark.parametrize('operation', ['write', 'retire_arm_check', 'discard_camera_only'])
def test_who_waits_for_another_program_holds_up_no_reader(tmp_path, windows, operation):
    """The arm check's thread waits up to a minute; the state's reader, a program's start and Stopp must not wait with it.
    The other program holds the file for two seconds, and every read meanwhile is timed."""
    s = store.Store(str(tmp_path))
    s.write(_cal())
    s.write_camera_only(_camera_only())
    held = s.camera_only_path if operation == 'discard_camera_only' else s.path
    windows[held] += 1
    done = []

    def wait():
        with platform_compat.patience(30):
            done.append(getattr(s, operation)(*([_cal(print_scale=1.0)] if operation == 'write' else [])))
    thread = threading.Thread(target=wait)
    thread.start()
    longest, reads, end = 0.0, 0, time.monotonic() + 2.0
    while time.monotonic() < end:
        began = time.monotonic()
        assert s.read_baseline('v1_studio').status == 'ok'
        longest, reads = max(longest, time.monotonic() - began), reads + 1
    assert not done and len(windows.refused) > 20, 'it did wait, trying again and again'
    windows[held] -= 1
    thread.join(30)
    assert done and longest < 0.5 and reads > 50, (longest, reads)


def test_a_file_that_could_not_be_written_is_an_error_and_the_old_one_stands(tmp_path, windows):
    """Whoever wrote is told, so nobody says that it is saved; and no thread waits that was not given the time."""
    s = store.Store(str(tmp_path))
    s.write(_cal())
    before, version = s.read('v1_studio').data, store.version()
    windows[s.path] += 1
    began = time.monotonic()
    with pytest.raises(PermissionError):
        s.write(_cal(print_scale=1.0))
    with pytest.raises(PermissionError):
        s.set_target_removed('v1_studio', True)
    assert time.monotonic() - began < 5 and len(windows.refused) == 2, 'one try each'
    with platform_compat.patience(0.05), pytest.raises(PermissionError):
        s.write(_cal(print_scale=1.0))
    windows[s.path] -= 1
    assert s.read('v1_studio').data == before and store.version() == version
    assert os.listdir(os.path.dirname(s.path)) == ['arm_check.json'], 'nothing is left behind'


def test_an_arm_check_that_cannot_be_moved_aside_is_the_one_in_force(tmp_path, windows):
    """A skip's second step fails: the caller is told, and the arm model and the mat check go by the same record."""
    s = store.Store(str(tmp_path))
    s.write(_cal())
    s.write_camera_only(_camera_only())
    windows[s.path] += 1
    with pytest.raises(PermissionError):
        s.retire_arm_check()
    windows[s.path] -= 1
    assert s.read('v1_studio').data == s.read_baseline('v1_studio').data == _cal()


def test_a_camera_only_record_that_cannot_be_deleted_takes_no_arm_check_back(tmp_path, windows):
    """The arm check is written by then: an error here would tell the student that nothing was saved."""
    s = store.Store(str(tmp_path))
    s.write_camera_only(_camera_only())
    s.write(_cal())
    windows[s.camera_only_path] += 1
    assert s.discard_camera_only() is False
    windows[s.camera_only_path] -= 1
    assert s.read_baseline('v1_studio').data == _cal()
    assert s.discard_camera_only() is True and s.discard_camera_only() is False


def test_no_reason_at_all_makes_the_written_arm_check_a_lost_one(tmp_path, monkeypatch):
    s = store.Store(str(tmp_path))
    s.write_camera_only(_camera_only())
    s.write(_cal())
    monkeypatch.setattr(os, 'unlink', lambda path, *_: (_ for _ in ()).throw(OSError(errno.EIO, 'broken', path)))
    assert s.discard_camera_only() is False and s.read_baseline('v1_studio').data == _cal()


def _held(path='x', code=32):
    error = PermissionError(errno.EACCES, 'Zugriff verweigert', str(path))
    error.winerror = code
    return error


@pytest.mark.parametrize('what', ['write', 'write_camera_only', 'write_mat_check_last'])
def test_what_a_failed_step_wrote_never_counts_whoever_has_it(tmp_path, monkeypatch, what):
    """FAILS FIRST (checker's M3): a scanner has the new file, so it can be neither renamed nor deleted. The student is told
    that the step failed; the native app's next start counts what was written whole, unless a note says that it is void."""
    s = store.Store(str(tmp_path))
    replace, unlink = os.replace, os.unlink

    def refuse(operation):
        def do(path, *more):
            if str(path).endswith('.tmp'):
                raise _held(path)
            return operation(path, *more)
        return do
    data = {'write': _cal(), 'write_camera_only': _camera_only(), 'write_mat_check_last': {'ok': True}}[what]
    with monkeypatch.context() as patch:
        patch.setattr(os, 'replace', refuse(replace))
        patch.setattr(os, 'unlink', refuse(unlink))
        with pytest.raises(PermissionError):
            getattr(s, what)(data)
    left = sorted(os.listdir(tmp_path / 'calibration'))
    (tmp,) = [name for name in left if name.endswith('.tmp')]
    path = str(tmp_path / 'calibration' / tmp)
    with open(path, 'rb') as fh:
        raw = fh.read()
    assert left == sorted([tmp, os.path.basename(store.void_name(path, raw))])
    unix = raw.replace(b'\r\n', b'\n')                  # as this system wrote it, or a copy from the other one
    assert unix.count(b'\n') > 0 and store.void_name(path, unix) == store.void_name(path, raw) == store.void_name(
        path, unix.replace(b'\n', b'\r\n'))
    assert store.void_name(path, raw) != store.void_name(path, raw + b' ')
    assert s.read_baseline('v1_studio').status == 'none' and s.read_mat_check_last() is None


@pytest.mark.parametrize('held', [False, True])
def test_a_skip_s_record_is_taken_back(tmp_path, monkeypatch, held):
    s = store.Store(str(tmp_path))
    s.write_camera_only(_camera_only())
    version = store.version()
    with monkeypatch.context() as patch:
        if held:
            patch.setattr(os, 'unlink', lambda path, *_: (_ for _ in ()).throw(_held(path)))
        s.take_back_camera_only()
    assert s.read_camera_only('v1_studio').status == 'none' and store.version() > version
    assert os.path.exists(s.camera_only_path) is held
    with open(s.camera_only_path, 'rb') if held else open(os.devnull, 'rb') as fh:
        raw = fh.read()
    assert os.path.exists(store.void_name(s.camera_only_path, raw)) is held
    s.write_camera_only(_camera_only())
    assert s.read_camera_only('v1_studio').status == 'ok', 'the next skip counts'


NO_ANSWER = {'another program has it': lambda path: PermissionError(errno.EACCES, 'denied', str(path)),
             'no file handle is left': lambda path: OSError(errno.EMFILE, 'too many open files', str(path)),
             'a bad block': lambda path: OSError(errno.EIO, 'input/output error', str(path))}


@contextlib.contextmanager
def _no_answer(monkeypatch, why, only=None):
    """As Windows: a file that is there cannot be opened."""
    real = open

    def refuse(path, *how, **more):
        if only is None or str(path) == only:
            raise why(path)
        return real(path, *how, **more)
    with monkeypatch.context() as patch:
        patch.setattr(store._pc, 'DATASET_GENERATIONS', True)
        patch.setattr(store, 'open', refuse, raising=False)
        yield


@pytest.mark.parametrize('why', NO_ANSWER.values(), ids=NO_ANSWER)
def test_a_file_that_gives_no_answer_is_answered_from_what_is_known(tmp_path, monkeypatch, why):
    """FAILS FIRST (checker's M1, its class, and R1): „none“ set the arm model back to the nominal arm until the next write."""
    s = store.Store(str(tmp_path))
    s.write(_cal())
    with _no_answer(monkeypatch, why, s.path):
        got = s.read('v1_studio')
        assert got.status == 'ok' and got.data == _cal()
        got.data['kb']['f'] = 0.0
        assert s.read('v1_studio').data == _cal(), 'each reader has its own'
        assert s.retire_arm_check() and s.read('v1_studio').status == 'none'
    s.write(_cal(print_scale=1.0))
    with _no_answer(monkeypatch, why, s.path):
        assert s.read('v1_studio').data['print_scale'] == 1.0
    os.unlink(s.path)
    assert s.read('v1_studio').status == 'none', 'a file that is not there is an answer'


@pytest.mark.parametrize('why', NO_ANSWER.values(), ids=NO_ANSWER)
def test_a_first_read_without_an_answer_is_asked_again_by_everybody(tmp_path, monkeypatch, why):
    """A process that has read nothing yet knows nothing. Who kept „none“ for an answer hears of the first real one."""
    s = store.Store(str(tmp_path))
    os.makedirs(os.path.dirname(s.path))
    with open(s.path, 'w', encoding='utf-8') as fh:
        json.dump(_cal(), fh)
    version = store.version()
    with _no_answer(monkeypatch, why):
        assert s.read('v1_studio').status == 'none' and store.version() == version
    assert s.read('v1_studio').status == 'ok' and store.version() == version + 1
    assert s.read('v1_studio').status == 'ok' and store.version() == version + 1, 'once'


def test_what_counts_is_said_by_whoever_chose_it(tmp_path, monkeypatch):
    """The native app's start: an old arm check that cannot be moved away does not count, and one that gave no answer counts
    from the moment it can be judged; what is written meanwhile counts as it is."""
    s, version = store.Store(str(tmp_path)), store.version
    s.write(_cal())
    before = version()
    store.remember(s.path, None)
    assert s.read('v1_studio').status == 'none' and os.path.exists(s.path) and version() > before
    judged = []

    def judge(raw):
        judged.append(raw)
        return json.loads(raw) if len(judged) > 1 else None
    with _no_answer(monkeypatch, NO_ANSWER['a bad block']):
        assert store.settle(s.path, judge) is False and judged == []
    assert store.settle(s.path, judge) is True and s.read('v1_studio').status == 'none', 'nothing for this one'
    before = version()
    assert store.settle(s.path, judge) is True and s.read('v1_studio').data == _cal() and version() > before
    assert store.settle(s.path, judge) is True and len(judged) == 2, 'it counts, and is asked no more'
    store.remember(s.path, None)
    s.write(_cal(print_scale=1.0))
    assert store.settle(s.path, judge) is True and len(judged) == 2 and s.read('v1_studio').data['print_scale'] == 1.0
    store.remember(s.camera_only_path, None)
    assert store.settle(s.camera_only_path, judge) is True and len(judged) == 2, 'it is not there'


def test_why_there_is_none_is_said_by_whoever_chose(tmp_path, plug):
    """The native app's start knows it (C4-11b), the mat check says it. Nobody else sees a difference: it is none."""
    s = store.Store(str(tmp_path))
    plug(ONE)
    store.none_because('new_arm')
    assert s.read_baseline('v1_studio').status == s.baseline().read('v1_studio').status == 'new_arm'
    assert s.read('v1_studio').status == s.read_camera_only('v1_studio').status == 'none'
    plug(TWO)
    assert s.read_baseline('v1_studio').status == 'other_arm', 'it was said of the arm that was there'
    plug(ONE)
    s.write_camera_only(_of(_camera_only(), ONE))
    assert s.read_baseline('v1_studio').status == 'ok'
    s.write(_of(_cal(contract_hash='other'), ONE))
    assert s.discard_camera_only() and s.read_baseline('v1_studio').status == 'contract_changed', 'only while there is none'
    os.unlink(s.path)
    assert s.read_baseline('v1_studio').status == 'new_arm'
    store.none_because('none')
    assert s.read_baseline('v1_studio').status == 'none'


@pytest.mark.parametrize('why', NO_ANSWER.values(), ids=NO_ANSWER)
def test_the_arm_model_keeps_the_calibrated_arm_while_the_file_gives_no_answer(tmp_path, monkeypatch, why):
    """What it is for: the arm check was just written, and the one read the model makes after that fails. It drove 5 mm beside
    the arm, and the tower guard, whose own read had succeeded, kept 14.5 mm where 29 are signed for such an arm."""
    pytest.importorskip('numpy')
    from physical_ai_server.workflow import arm_model
    from physical_ai_server.workflow.v1_ik import V1IKSolver

    s = store.Store(str(tmp_path))
    s.write(_cal())
    want = arm_model.for_robot(V1IKSolver(), 'v1_studio', str(tmp_path)).fk([0.1] * 5 + [0.0])[1]
    model = arm_model.for_robot(V1IKSolver(), 'v1_studio', str(tmp_path))
    s.write(_cal())
    with _no_answer(monkeypatch, why):
        got = model.fk([0.1] * 5 + [0.0])[1]
    assert [round(float(v), 9) for v in got] == [round(float(v), 9) for v in want]
    nominal = arm_model.for_robot(V1IKSolver(), 'v1_studio', None).fk([0.1] * 5 + [0.0])[1]
    assert max(abs(float(a) - float(b)) for a, b in zip(got, nominal)) > 1e-4, 'and that is not the nominal one'


# ── a calibration belongs to one arm (the native app; D-20261224-notice-another-arm) ─────────────────────────

ONE, TWO = '02000000000a', '02000000000b'


@pytest.fixture
def plug():
    yield store.connected
    store.connected(None)
    store.none_because('none')


def _of(data, number):
    return store.measured_with(data, number)


def test_the_robots_in_schools_know_no_number_and_compare_nothing(tmp_path):
    """No key in the record, no word about it: byte for byte what the store wrote before."""
    s = store.Store(str(tmp_path))
    assert store.board() is None and store.measured_with(_cal(), store.board()) == _cal()
    s.write(_cal())
    assert store.BOARD_KEY not in json.loads(open(s.path, encoding='utf-8').read())
    s.write(_cal(created_utc='2026-11-21T08:00:00Z'))
    assert sorted(os.listdir(os.path.dirname(s.path))) == ['arm_check.json'] and s.read('v1_studio').status == 'ok'
    s.write_camera_only(_camera_only())
    assert s.retire_arm_check() is True and s.discard_camera_only() is True
    assert os.listdir(os.path.dirname(s.path)) == [store.RETIRED_ARM_CHECK_FILE]


def test_another_arm_s_is_no_calibration_for_anybody_until_that_arm_is_back(tmp_path, plug):
    s = store.Store(str(tmp_path))
    plug(ONE)
    s.write(_of(_cal(), ONE))
    s.write_camera_only(_of(_camera_only(), ONE))
    before = store.version()
    plug(TWO)
    assert store.version() == before + 1, 'whoever keeps a copy asks again'
    assert s.read('v1_studio').status == s.read_camera_only('v1_studio').status == s.read_baseline('v1_studio').status == 'other_arm'
    assert s.set_target_removed('v1_studio', True) is False
    plug(TWO)
    assert store.version() == before + 1
    plug(ONE)
    assert s.read('v1_studio').data == _of(_cal(), ONE) and s.read_baseline('v1_studio').status == 'ok'
    plug(None)
    assert s.read('v1_studio').status == 'ok', 'a board without a number compares nothing'


def test_one_that_says_no_arm_is_no_calibration_once_the_board_has_a_number(tmp_path, plug):
    s = store.Store(str(tmp_path))
    s.write(_cal())
    plug(ONE)
    assert s.read('v1_studio').status == 'other_arm'


def test_a_file_of_another_version_says_so_whichever_arm_it_is_of(tmp_path, plug):
    s = store.Store(str(tmp_path))
    s.write(_of(_cal(contract_hash='other'), ONE))
    plug(TWO)
    assert s.read('v1_studio').status == s.read_baseline('v1_studio').status == 'contract_changed'


def _kept(s) -> list:
    folder = os.path.dirname(s.path)
    return sorted((name.partition('.')[0], json.loads(open(os.path.join(folder, name), encoding='utf-8').read())['board'])
                  for name in os.listdir(folder) if '.arm-' in name)


def test_nothing_of_another_arm_is_written_over_or_taken_away(tmp_path, plug):
    """An arm check and a skip of the second arm, each over what the first one had left in the two places."""
    s = store.Store(str(tmp_path))
    s.write(_of(_cal(), ONE))
    s.write_camera_only(_of(_camera_only(), ONE))
    plug(TWO)
    s.write(_of(_cal(), TWO))
    assert _kept(s) == [('arm_check', ONE)]
    assert s.discard_camera_only() is False
    assert _kept(s) == [('arm_check', ONE), ('camera_only', ONE)] and s.read_camera_only('v1_studio').status == 'none'
    plug(ONE)
    s.write_camera_only(_of(_camera_only(), ONE))
    assert s.retire_arm_check() is False
    assert _kept(s) == [('arm_check', ONE), ('arm_check', TWO), ('camera_only', ONE)] and s.read('v1_studio').status == 'none'
    assert s.read_baseline('v1_studio').status == 'ok' and not os.path.exists(
        os.path.join(os.path.dirname(s.path), store.RETIRED_ARM_CHECK_FILE))


def test_one_that_says_no_arm_is_kept_for_none(tmp_path, plug):
    """Measured before the board had said its number: it can be no arm's again, so it goes like any older one."""
    s = store.Store(str(tmp_path))
    s.write(_cal())
    plug(ONE)
    s.write(_of(_cal(), ONE))
    assert _kept(s) == [] and s.read('v1_studio').data == _of(_cal(), ONE)


def test_an_arm_check_that_cannot_keep_the_other_arm_s_is_not_saved(tmp_path, plug, monkeypatch):
    s = store.Store(str(tmp_path))
    s.write(_of(_cal(), ONE))
    plug(TWO)
    monkeypatch.setattr(store.os, 'replace', lambda *_: (_ for _ in ()).throw(_held()))
    with pytest.raises(PermissionError):
        s.write(_of(_cal(), TWO))
    monkeypatch.undo()
    plug(ONE)
    assert s.read('v1_studio').data == _of(_cal(), ONE)
