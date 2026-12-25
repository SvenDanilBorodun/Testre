#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Skipping the arm check (owner request 2026-11-29): the calibration service's step ``skip_arm_check``.

On ``test_autocal_service``'s simulated kit and seams: without a measured lens the skip is refused and nothing is
written; with one, nothing moves, the camera-only record is written, a stored arm check is moved aside and the
store's version moves (so the arm model and the tower guard drop it), a handheld lens is used up, real starts pass
with the warning every time, and the state says so (``skip``); a stored lens of the same camera serves the next
skip, one of another camera does not; the skip waits for the arm check, the handheld step and a real run; a real
arm check written later removes the record. The arm model and the tower guard read nothing of the record.
"""

from __future__ import annotations

import json
import math
import os

import numpy as np
import pytest

from physical_ai_server.workflow import arm_model
from physical_ai_server.workflow import scene_fixture as SF
from physical_ai_server.workflow.autocal import handheld as HH
from physical_ai_server.workflow.autocal import service as SV
from physical_ai_server.workflow.autocal import store as ST
from physical_ai_server.workflow.autocal import texts_de as T
from test_autocal_service import CAMERA_STATE, KINDS, PROFILE, _Camera, _calibrated, _Env, _stored

CAM_ID = CAMERA_STATE['profile_id']


def _handheld(env, camera_profile_id=CAM_ID):
    """A pending handheld lens of the kit's camera (what a passed handheld step writes)."""
    cam = env.kit.cam
    HH.write(env.svc.calib_dir, {
        'v': HH.FORMAT_VERSION, 'image_size': [1920, 1080], 'camera_profile_id': camera_profile_id,
        'created_utc': '2026-11-29T08:00:00Z',
        'kb': {'f': cam.f, 'aspect': cam.a, 'cx': cam.cx, 'cy': cam.cy, 'k1': cam.k1, 'k2': cam.k2},
        'quality': {'views': 18, 'cells': 10, 'rms_px': 0.2}})


def _ready(kind, tmp_path):
    env = _Env(kind, calib_dir=tmp_path)
    env.home()
    env.target_attached = False
    return env


def _refused_arm_check(kind, tmp_path):
    """A stored arm check the mat check no longer accepts: its fixture layout moved by 3 mm against today's tags
    (``needs_arm_check/fixture_changed``), while the tags themselves sit at their contract place."""
    env = _calibrated(kind, tmp_path)
    store = ST.Store(str(tmp_path))
    cal = store.read(PROFILE[kind]).data
    layout = np.asarray(cal['fixture_xy_mat'], dtype=np.float64)
    layout[4:, 0] += 0.003
    store.write(dict(cal, fixture_xy_mat=layout.tolist()))
    assert env.svc.start('mat_check') == (False, T.NEEDS_ARM_CHECK_FIXTURE_CHANGED_DE)
    return env


def _camera_only(env):
    return ST.Store(env.svc.calib_dir).read_camera_only(PROFILE[env.kind], (1920, 1080))


@pytest.mark.parametrize('kind', KINDS)
def test_without_a_measured_lens_the_skip_is_refused_and_nothing_is_written(kind, tmp_path):
    """FAILS FIRST: no handheld lens, no stored lens -> the German refusal that names the handheld step; no file;
    the state still asks for the arm check and says no lens is ready; nothing was started."""
    env = _ready(kind, tmp_path)
    env.svc.start('mat_check')
    assert env.svc.state()['skip'] == {'lens_ready': False, 'active': False}
    assert env.svc.start('skip_arm_check') == (False, T.SKIP_NEEDS_LENS_DE)
    assert _camera_only(env).status == 'none'
    assert env.programs == [] and env.svc.state()['state'] == 'needs_arm_check'


@pytest.mark.parametrize('kind', KINDS)
def test_the_skip_writes_the_record_and_real_starts_pass_with_the_warning(kind, tmp_path):
    """FAILS FIRST: with the handheld lens: nothing moves (no program), the record is written with the handheld lens
    and used it up, the state is ok and says the robot runs without an arm check, Store.read still answers no arm
    check, and every real start passes with the warning in the Protokoll and the record's lens."""
    env = _ready(kind, tmp_path)
    _handheld(env)
    assert env.svc.state()['skip'] == {'lens_ready': True, 'active': False}
    env.logs.clear()
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert env.programs == [] and env.stops == []
    got = _camera_only(env)
    assert got.status == 'ok' and got.data['lens_source'] == 'handheld'
    assert HH.read(env.svc.calib_dir, (1920, 1080), camera_profile_id=CAM_ID) is None   # used up
    assert _stored(env).status == 'none'
    assert env.logs == ['[WARNUNG] ' + T.ARM_CHECK_SKIPPED_DE]
    state = env.svc.state()
    assert (state['state'], state['code']) == ('ok', 'ok')
    assert state['skip'] == {'lens_ready': True, 'active': True}      # the record's lens serves the next skip
    assert state['droop_warning'] is None and state['quality']['lens_source'] == 'handheld'
    env.logs.clear()
    assert env.svc.program_start_gate('{}', 'student-1') is None
    assert env.logs == ['[WARNUNG] ' + T.ARM_CHECK_SKIPPED_DE]
    cal = env.svc.run_calibration()
    assert cal['intrinsics']['K'][0][0] == pytest.approx(env.kit.cam.f)
    env.svc.on_program_end('student-1', 'finished')
    assert env.camera.holds == 0


def test_a_skip_belongs_to_the_arm_that_was_there_when_it_was_asked_for(tmp_path, monkeypatch):
    """The native app (D-20261224-notice-another-arm): the cable is moved while the camera is measured."""
    env = _ready('v1', tmp_path)
    _handheld(env)
    frames = env.svc._frames
    try:
        ST.connected('02000000000a')
        monkeypatch.setattr(env.svc, '_frames', lambda *given, **more: (ST.connected('02000000000b'), frames(*given, **more))[1])
        env.svc.start('skip_arm_check')
        assert _camera_only(env).status == 'other_arm'
        ST.connected('02000000000a')
        assert _camera_only(env).data['board'] == '02000000000a'
    finally:
        ST.connected(None)


@pytest.mark.parametrize('kind', KINDS)
def test_a_skip_whose_zone_leaves_the_recorded_window_notes_it_once(kind, tmp_path, monkeypatch):
    """2.41.14 (WP-R3): a passed skip whose camera leaves part of the zone (at a cube's top) out of the recorded
    window: the state after the skip carries the note zone_outside_window and the Protokoll ONE [WARNUNG] beside the
    skip's own; still a pass (data quality, never a refusal). The camera-only record keeps no notes, so the next mat
    check's state carries none. Without that the skip is unchanged (the test above)."""
    from physical_ai_server.workflow.autocal import service as SV
    seen = []

    def margin(R, t, kb, kind_):
        seen.append(kind_)
        return -3.0
    monkeypatch.setattr(SV._ac, 'zone_in_window', margin)
    env = _ready(kind, tmp_path)
    _handheld(env)
    env.svc.start('mat_check')
    env.logs.clear()
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert seen == [kind]
    assert env.logs == ['[WARNUNG] ' + T.ZONE_OUTSIDE_WINDOW_DE, '[WARNUNG] ' + T.ARM_CHECK_SKIPPED_DE]
    state = env.svc.state()
    assert (state['state'], state['code']) == ('ok', 'ok') and 'zone_outside_window' in state['notes']
    assert 'notes' not in _camera_only(env).data
    env.svc.start('mat_check')
    assert 'zone_outside_window' not in env.svc.state()['notes']


@pytest.mark.parametrize('kind', KINDS)
def test_a_skip_retires_a_stored_arm_check_and_moves_the_version(kind, tmp_path):
    """A stored arm check the mat check no longer accepts: the skip moves it aside, never deletes it, and bumps the
    store's version, so the arm model re-reads and finds nothing calibrated."""
    env = _refused_arm_check(kind, tmp_path)
    store = ST.Store(str(tmp_path))
    stored = store.read(PROFILE[kind]).data
    _handheld(env)
    model = arm_model.for_robot(env.profile.build_ik(), PROFILE[kind], str(tmp_path))
    before = ST.version()
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert ST.version() > before
    assert store.read(PROFILE[kind]).status == 'none'
    retired = json.loads((tmp_path / ST.SUBDIR / ST.RETIRED_ARM_CHECK_FILE).read_text(encoding='utf-8'))
    assert retired == stored
    nominal = arm_model.for_robot(env.profile.build_ik(), PROFILE[kind], None)
    q = [float(v) for v in env.profile.home_joints_rad] + [float(env.profile.gripper_closed_rad)]
    assert np.allclose(model.fk(q)[1], nominal.fk(q)[1], atol=1e-12)


@pytest.mark.parametrize('kind', KINDS)
def test_a_skip_that_could_not_move_the_arm_check_aside_is_not_done_and_can_be_pressed_again(kind, tmp_path, monkeypatch):
    """Windows, another program has ``arm_check.json``: the answer is no success, the arm model and the mat check stay with
    one and the same record, and the lens is not used up, so the second press completes it."""
    env = _refused_arm_check(kind, tmp_path)
    store = ST.Store(str(tmp_path))
    stored = store.read(PROFILE[kind]).data
    _handheld(env)
    replace = os.replace

    def held(path, new):
        if str(path) == store.path:
            error = PermissionError(13, 'Zugriff verweigert', str(path))
            error.winerror = 5
            raise error
        return replace(path, new)
    with monkeypatch.context() as patch:
        patch.setattr(os, 'replace', held)
        assert env.svc.start('skip_arm_check') == (False, T.CHECK_FAILED_DE)
    assert _camera_only(env).status == 'none', 'the first of the two steps was taken back'
    assert store.read(PROFILE[kind]).data == stored == store.read_baseline(PROFILE[kind]).data
    assert env.svc.start('mat_check') == (False, T.NEEDS_ARM_CHECK_FIXTURE_CHANGED_DE)
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert store.read(PROFILE[kind]).status == 'none'


@pytest.mark.parametrize('kind', KINDS)
def test_a_stored_lens_of_the_same_camera_serves_the_next_skip_and_another_camera_s_does_not(kind, tmp_path):
    env = _ready(kind, tmp_path)
    _handheld(env)
    assert env.svc.start('skip_arm_check')[0]
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert _camera_only(env).data['lens_source'] == 'camera_only'
    other = _Env(kind, calib_dir=tmp_path, camera=_Camera(state=dict(CAMERA_STATE, profile_id='ffffffffffff')))
    other.home()
    other.target_attached = False
    assert other.svc.state()['skip']['lens_ready'] is False
    assert other.svc.start('skip_arm_check') == (False, T.SKIP_NEEDS_LENS_DE)
    unknown = _Env(kind, calib_dir=tmp_path, camera=_Camera(state=dict(CAMERA_STATE, profile_id=None)))
    unknown.home()
    unknown.target_attached = False
    assert unknown.svc.start('skip_arm_check') == (False, T.SKIP_NEEDS_LENS_DE)


@pytest.mark.parametrize('kind', KINDS)
def test_an_arm_check_s_lens_serves_a_skip(kind, tmp_path):
    """A stored arm check (made under this camera) whose camera the student cannot re-measure by the arm: its lens
    serves the skip, and the arm check is moved aside."""
    env = _refused_arm_check(kind, tmp_path)
    store = ST.Store(str(tmp_path))
    cal = store.read(PROFILE[kind]).data
    store.write(dict(cal, camera_profile_id=CAM_ID))
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert _camera_only(env).data['lens_source'] == 'arm_check'
    assert store.read(PROFILE[kind]).status == 'none'


@pytest.mark.parametrize('kind', KINDS)
def test_the_skip_waits_for_the_arm_check_the_handheld_step_and_a_real_run(kind, tmp_path):
    env = _ready(kind, tmp_path)
    _handheld(env)
    assert env.svc.start('arm_check')[0]
    assert env.svc.start('skip_arm_check') == (False, SV.ARM_CHECK_BUSY_DE)
    env.svc.cancel()
    assert _camera_only(env).status == 'none'
    assert env.svc.start('handheld')[0]
    assert env.svc.start('skip_arm_check') == (False, SV.HANDHELD_BUSY_DE)
    env.svc.cancel()
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert env.svc.program_start_gate('{}', 'student-1') is None
    assert env.svc.start('skip_arm_check') == (False, T.PROGRAM_RUNNING_DE)
    env.svc.on_program_end('student-1', 'finished')
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)


@pytest.mark.parametrize('kind', KINDS)
def test_the_skip_waits_for_the_panel_s_own_way_home(kind, tmp_path):
    """FAILS FIRST (verification 2026-11-29, finding 1): the step home starts this service's own program, which no
    start gate holds; a skip meanwhile would retire an arm check under the glide's feet. Refused until the program's
    end is reported; a start that fails holds nothing."""
    env = _refused_arm_check(kind, tmp_path)
    _handheld(env)
    env.rest([float(v) + 0.3 for v in env.profile.home_joints_rad])
    assert env.svc.start('home') == (True, T.ARM_GOING_HOME_DE)
    home_id = env.wid
    assert env.svc.start('skip_arm_check') == (False, T.PROGRAM_RUNNING_DE)
    assert _stored(env).status == 'ok'
    env.svc.on_program_end(home_id, 'finished')
    env.home()
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    refusing = _ready(kind, tmp_path / 'b')
    refusing.start_program = lambda _text, _wid: (False, 'nein')
    refusing.svc._start_program = refusing.start_program
    refusing.rest([float(v) + 0.3 for v in refusing.profile.home_joints_rad])
    assert refusing.svc.start('home') == (False, 'nein')
    _handheld(refusing)
    refusing.home()
    assert refusing.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)


@pytest.mark.parametrize('kind', KINDS)
def test_an_arm_check_still_in_force_is_never_skipped(kind, tmp_path):
    """FAILS FIRST (verification 2026-11-29, finding 2): over a stored arm check the mat check accepts the skip is
    refused (nothing to skip), and over one that waits for the target's removal it reads that sentence; the arm
    check stays. A stale arm check of another contract is given up without asking the mat."""
    env = _calibrated(kind, tmp_path)
    _handheld(env)
    assert env.svc.start('skip_arm_check') == (False, T.SKIP_NOT_NEEDED_DE)
    store = ST.Store(str(tmp_path))
    assert store.read(PROFILE[kind]).status == 'ok' and _camera_only(env).status == 'none'
    store.set_target_removed(PROFILE[kind], False)
    assert env.svc.start('skip_arm_check') == (False, T.TARGET_NOT_CONFIRMED_DE)
    assert store.read(PROFILE[kind]).status == 'ok'
    store.write(dict(store.read(PROFILE[kind]).data, target_removed=True))
    path = tmp_path / ST.SUBDIR / ST.ARM_CHECK_FILE
    stale = json.loads(path.read_text(encoding='utf-8'))
    path.write_text(json.dumps(dict(stale, contract_hash='0' * 64)), encoding='utf-8')
    env.detects.clear()
    assert env.svc.start('skip_arm_check') == (True, T.SKIP_DONE_DE)
    assert env.detects == [None] * (5 + SV.MAT_CHECK_FRAMES)       # no mat check before the skip


@pytest.mark.parametrize('kind', KINDS)
def test_the_skip_refuses_without_the_tower_camera(kind, tmp_path):
    for camera, want in ((_Camera(profile=None), T.PROFILE_UNKNOWN_DE), (_Camera(profile='legacy'),
                                                                         T.CAMERA_NOT_TOWER_DE),
                         (_Camera(state=dict(CAMERA_STATE, state='fault')), T.CAMERA_MISSING_DE)):
        env = _Env(kind, calib_dir=tmp_path, camera=camera)
        env.home()
        assert env.svc.start('skip_arm_check') == (False, want)
    assert ST.Store(str(tmp_path)).read_camera_only(PROFILE[kind]).status == 'none'


@pytest.mark.parametrize('kind', KINDS)
def test_a_refused_skip_writes_nothing_and_keeps_the_arm_check(kind, tmp_path):
    """A gate refuses (the mat hidden): nothing written, a stored arm check stays, the handheld lens stays."""
    env = _calibrated(kind, tmp_path)
    _handheld(env)
    env.mat_visible = False
    ok, msg = env.svc.start('skip_arm_check')
    assert (ok, msg) == (False, T.FIXTURE_HIDDEN_DE)
    assert _stored(env).status == 'ok' and _camera_only(env).status == 'none'
    assert HH.read(env.svc.calib_dir, (1920, 1080), camera_profile_id=CAM_ID) is not None


@pytest.mark.parametrize('kind', KINDS)
def test_a_real_arm_check_written_later_removes_the_record(kind, tmp_path):
    env = _ready(kind, tmp_path)
    _handheld(env)
    assert env.svc.start('skip_arm_check')[0]
    env.target_attached = True
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert _stored(env).status == 'ok'
    assert _camera_only(env).status == 'none'
    assert env.svc.state()['skip']['active'] is False


@pytest.mark.parametrize('kind', KINDS)
def test_a_later_mat_check_holds_to_the_record(kind, tmp_path):
    """The camera turned 4 deg after the skip: the mat check against the record asks for the arm check again (its
    own sentence), the state still says the robot has no arm check, and a second skip measures the camera anew."""
    env = _ready(kind, tmp_path)
    _handheld(env)
    assert env.svc.start('skip_arm_check')[0]
    kit = env.kit
    axis = np.cross(np.asarray(SF.AIM_F) - np.asarray(SF.LENS_F), (0.0, 0.0, 1.0))
    from physical_ai_server.workflow.autocal import chain as CH
    kit.cam = kit.cam.moved(dR=CH.rodrigues(math.radians(4.0) * axis / np.linalg.norm(axis)))
    ok, msg = env.svc.start('mat_check')
    assert not ok and env.svc.state()['skip']['active'] is True
    assert env.svc.state()['code'] in ('needs_arm_check/camera_moved', 'tower_displaced')
    ok, msg = env.svc.start('skip_arm_check')
    assert (ok, msg) == (False, T.SKIP_TOWER_DE)        # the camera now looks away from its place: refused


def test_the_state_carries_the_skip_key(tmp_path):
    env = _Env('v1', calib_dir=tmp_path)
    state = env.svc.state()
    assert state['skip'] == {'lens_ready': False, 'active': False}
    assert list(state)[-1] == 'skip'
    assert json.loads(env.svc.state_json()) == state


def test_the_handheld_file_format_this_file_writes_is_version_1():
    assert HH.FORMAT_VERSION == 1


def test_the_seven_steps():
    """skip_arm_check is the sixth step; „Diesen Platz überspringen“ of „Kamera mit der Tafel vermessen“ the
    seventh."""
    assert SV.STEPS == ('mat_check', 'arm_check', 'target_removed', 'handheld', 'home', 'skip_arm_check',
                        'handheld_skip_spot')


def test_the_arm_model_the_guard_and_the_trim_read_only_a_real_arm_check():
    """The record is never an arm check for the arm model, the node's tower guard and the arrival trim: each reads
    ``Store.read`` (never ``read_baseline``); only the service's mat check and start gate read the baseline."""
    import ast
    from pathlib import Path
    pkg = Path(SV.__file__).resolve().parents[2]
    node = (pkg / 'physical_ai_server.py').read_text(encoding='utf-8')
    tree = ast.parse(node)
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
               and n.name in ('_fixture_guard', '_load_workflow_calibration')):
        text = ast.get_source_segment(node, fn)
        assert 'read_baseline' not in text and 'camera_only' not in text, fn.name
        assert '.read(profile_id)' in text, fn.name
    for module in ('arm_model.py', 'fixture_guard.py'):
        src = (pkg / 'workflow' / module).read_text(encoding='utf-8')
        assert 'read_baseline' not in src and 'camera_only' not in src, module
    svc = Path(SV.__file__).read_text(encoding='utf-8')
    assert 'self._store.baseline()' in svc and svc.count('self._read_baseline()') >= 3


def test_the_skip_frames_reach_the_detector(tmp_path):
    env = _ready('v1', tmp_path)
    _handheld(env)
    env.detects.clear()
    assert env.svc.start('skip_arm_check')[0]
    # five looks of the skip, then the mat check's three
    assert env.detects == [None] * (5 + SV.MAT_CHECK_FRAMES)
