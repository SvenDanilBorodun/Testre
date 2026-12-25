#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``autocal.store`` (spec 40 S4): the stored arm check — round trip, the
version counter, and a file made under another contract reads as absent."""

from __future__ import annotations

import contextlib
import errno
import json
import os
import threading
import time

import pytest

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


# ── a file that is there and gives no answer (2.41.16) ───────────────────────

# The last two are Linux' ext4 on a damaged card: „structure needs cleaning“, a wrong checksum.
NO_ANSWER = {'no file handle is left': errno.EMFILE, 'a bad block': errno.EIO, 'no memory for it': errno.ENOMEM,
             'a damaged inode': getattr(errno, 'EUCLEAN', 117), 'a wrong checksum': getattr(errno, 'EBADMSG', 74)}


@contextlib.contextmanager
def _no_answer(monkeypatch, why, only=None):
    """The store's reads fail with ``why``: all of them, or those of one file. (Its writes go through ``os.fdopen``.)"""
    real = open

    def refuse(path, *how, **more):
        if only is None or str(path) == only:
            raise OSError(why, os.strerror(why), str(path))
        return real(path, *how, **more)
    with monkeypatch.context() as patch:
        patch.setattr(store, 'open', refuse, raising=False)
        yield


def _camera_only():
    return {**{k: v for k, v in _cal().items() if k in store.CAMERA_ONLY_REQUIRED_KEYS},
            'kind': store.CAMERA_ONLY_KIND, 'lens_source': 'handheld'}


@pytest.mark.parametrize('why', NO_ANSWER.values(), ids=NO_ANSWER)
def test_a_file_that_gives_no_answer_is_answered_from_what_is_known(tmp_path, monkeypatch, why):
    """FAILS FIRST: „none“ set the arm back to the nominal one until the next write."""
    s = store.Store(str(tmp_path))
    s.write(_cal())
    with _no_answer(monkeypatch, why, s.path):
        got = s.read('v1_studio')
        assert got.status == 'ok' and got.data == _cal()
        got.data['kb']['f'] = 0.0
        assert s.read('v1_studio').data == _cal(), 'each reader has its own'
        assert store.Store(str(tmp_path)).read('v1_studio').status == 'ok', 'whoever asks: the model and the guard each have a store'
        assert s.retire_arm_check() and s.read('v1_studio').status == 'none'
    s.write(_cal(print_scale=1.0))
    s.write_camera_only(_camera_only())
    with _no_answer(monkeypatch, why):
        assert s.read('v1_studio').data['print_scale'] == 1.0 and s.read_camera_only('v1_studio').data == _camera_only()
        assert s.discard_camera_only() and s.read_camera_only('v1_studio').status == 'none'
    os.unlink(s.path)
    assert s.read('v1_studio').status == 'none', 'a file that is not there is an answer'
    with _no_answer(monkeypatch, why):
        assert s.read('v1_studio').status == 'none', 'and the last one'


@pytest.mark.parametrize('why', NO_ANSWER.values(), ids=NO_ANSWER)
def test_a_first_read_without_an_answer_is_asked_again_by_everybody(tmp_path, monkeypatch, why):
    """FAILS FIRST: a node that has read nothing yet knows nothing. Whoever took „none“ for an answer, the arm model for one,
    hears of the first real one."""
    s = store.Store(str(tmp_path))
    os.makedirs(os.path.dirname(s.path))
    with open(s.path, 'w', encoding='utf-8') as fh:
        json.dump(_cal(), fh)
    version = store.version()
    with _no_answer(monkeypatch, why):
        assert s.read('v1_studio').status == 'none' and store.version() == version
    assert s.read('v1_studio').status == 'ok' and store.version() == version + 1
    assert s.read('v1_studio').status == 'ok' and store.version() == version + 1, 'once'


def test_nobody_changes_what_is_known(tmp_path, monkeypatch):
    """Neither who wrote it, with the dict he still has, nor who read it."""
    s, mine = store.Store(str(tmp_path)), _cal()
    s.write(mine)
    mine['kb']['f'] = 0.0
    with _no_answer(monkeypatch, errno.EMFILE):
        assert s.read('v1_studio').data == _cal()
    s.read('v1_studio').data['kb']['f'] = 0.0
    with _no_answer(monkeypatch, errno.EMFILE):
        assert s.read('v1_studio').data == _cal()


def test_a_read_that_failed_where_the_answer_is_known_makes_nobody_ask_again(tmp_path, monkeypatch):
    s = store.Store(str(tmp_path))
    s.write(_cal())
    version = store.version()
    with _no_answer(monkeypatch, errno.EMFILE):
        s.read('v1_studio')
    assert s.read('v1_studio').status == 'ok' and store.version() == version


@pytest.mark.parametrize('damaged', ['{not json', '[1, 2]', ''])
def test_what_the_file_holds_is_an_answer_whatever_it_is(tmp_path, monkeypatch, damaged):
    """A damaged file reads as none, as before, and what it held before it was damaged does not come back."""
    s = store.Store(str(tmp_path))
    s.write(_cal())
    s.write_mat_check_last({'ok': True})
    for path in (s.path, s.mat_check_path):
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(damaged)
    assert s.read('v1_studio').status == 'none' and s.read_mat_check_last() is None
    with _no_answer(monkeypatch, errno.EMFILE):
        assert s.read('v1_studio').status == 'none'


@pytest.mark.parametrize('what', ['a folder in its place', 'a file where the folder was'])
def test_where_no_file_can_lie_none_lies(tmp_path, monkeypatch, what):
    s = store.Store(str(tmp_path))
    s.write(_cal())
    os.unlink(s.path)
    if what == 'a folder in its place':
        os.mkdir(s.path)
    else:
        os.rmdir(os.path.dirname(s.path))
        with open(os.path.dirname(s.path), 'w', encoding='utf-8') as fh:
            fh.write('')
    version = store.version()
    assert s.read('v1_studio').status == 'none' and store.version() == version
    with _no_answer(monkeypatch, errno.EMFILE):
        assert s.read('v1_studio').status == 'none', 'that was an answer'


def test_a_read_that_began_before_a_write_does_not_bring_the_old_one_back(tmp_path, monkeypatch):
    """One thread has the old file open while another one writes: what is known afterwards is what was written."""
    s, real, writer = store.Store(str(tmp_path)), open, []
    s.write(_cal(print_scale=1.0))

    def slow(path, *how, **more):
        fh = real(path, *how, **more)
        if not writer:
            writer.append(threading.Thread(target=s.write, args=(_cal(print_scale=1.001),)))
            writer[0].start()
            time.sleep(0.3)
        return fh
    with monkeypatch.context() as patch:
        patch.setattr(store, 'open', slow, raising=False)
        assert s.read('v1_studio').data['print_scale'] == 1.0
    writer[0].join(30)
    with _no_answer(monkeypatch, errno.EMFILE):
        assert s.read('v1_studio').data['print_scale'] == 1.001


@pytest.mark.parametrize('why', [errno.EIO, errno.EROFS, errno.EACCES])
def test_no_reason_at_all_makes_the_written_arm_check_a_lost_one(tmp_path, monkeypatch, why):
    """FAILS FIRST: the arm check is written and comes first in every read; a skip's record beside it that cannot be removed
    made the service say that the check had been stopped."""
    s = store.Store(str(tmp_path))
    s.write_camera_only(_camera_only())
    s.write(_cal())

    def refuse(path, *_more):
        raise OSError(why, os.strerror(why), str(path))
    with monkeypatch.context() as patch:
        patch.setattr(store.os, 'unlink', refuse)
        assert s.discard_camera_only() is False
    assert s.read_baseline('v1_studio').data == _cal() and s.read_camera_only('v1_studio').status == 'ok'
    assert s.discard_camera_only() is True and s.discard_camera_only() is False
