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
    threading.Timer(0.2, lambda: windows.subtract([s.path])).start()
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


def test_an_error_that_is_no_other_program_s_hold_is_raised(tmp_path, monkeypatch):
    s = store.Store(str(tmp_path))
    s.write_camera_only(_camera_only())

    def broken(path, *_):
        raise OSError(errno.EIO, 'broken', path)
    monkeypatch.setattr(os, 'unlink', broken)
    with pytest.raises(OSError, match='broken'):
        s.discard_camera_only()
