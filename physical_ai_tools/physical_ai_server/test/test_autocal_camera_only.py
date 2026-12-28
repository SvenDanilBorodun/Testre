#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The camera-only calibration a skipped arm check leaves (owner request 2026-11-29; ``autocal/camera_only.py``).

Driven on ``autocal_sim``'s simulated kits with the camera's own lens standing in for a handheld one (the
handheld solve recovers it to 0.5 % in ``test_autocal_handheld.py``): every gate passes on ordinary kits and the
later mat checks hold to the record; each gate refuses its own fault with the skip's sentence; the world is
anchored on the fixture tags, not on the loose mat; the record is stored apart from an arm check, so
``Store.read`` never answers it while ``Store.read_baseline`` does; and the grasp error the skip leaves stays
within what the panel's warning says (the 2026-11-29 probe's numbers, on fewer kits).
"""

from __future__ import annotations

from dataclasses import replace
import math

import numpy as np
import pytest

import autocal_sim as S
from physical_ai_server.workflow import scene_fixture as SF
from physical_ai_server.workflow.autocal import camera_only as CO
from physical_ai_server.workflow.autocal import chain as CH
from physical_ai_server.workflow.autocal import mat_check as MC
from physical_ai_server.workflow.autocal import store as ST
from physical_ai_server.workflow.autocal import texts_de as T

KINDS = ('v1', 'omx')
UTC = '2026-11-29T08:00:00Z'
CAM_ID = '0123456789ab'


def _lens(cam):
    return {'f': cam.f, 'aspect': cam.a, 'cx': cam.cx, 'cy': cam.cy, 'k1': cam.k1, 'k2': cam.k2}


def _kit(kind, trial, opt=None, seed=11):
    opt = opt or S.Options()
    return S.sample_kit(kind, np.random.default_rng([seed, trial]), opt), opt


def _skip(kind, kit, opt, trial, *, cam=None, mat=None, lens=None, hidden=None, lift=None, seed=11, **kw):
    cam = kit.cam if cam is None else cam
    frames = S.mat_check_frames(kit, cam, kit.mat if mat is None else mat, np.random.default_rng([seed, trial, 3]),
                                opt, n=CO.SKIP_FRAMES, hidden=hidden, lift=lift, **kw)
    return CO.run(frames, _lens(kit.cam) if lens is None else lens, profile_id=S.PROFILE[kind], profile='tower_v1',
                  camera_streaming=True, camera_profile_id=CAM_ID, lens_source='handheld', created_utc=UTC)


class _Baseline:
    def __init__(self, record):
        self.record = record

    def read(self, profile_id, image_size=None):
        return ST.Read('ok', self.record)


# ══════════════════════════════════════════════════════════════════════════
# ordinary kits
# ══════════════════════════════════════════════════════════════════════════

# 2.41.14 (BUILD-SPEC §6, decided by P-5 / WP-R4 / P9, never by re-seeding): the V1's trial 2 is not an ordinary kit
# under the real lens. Its draw hides 8 of the 14 field tags (each hidden with p 0.25: about 1 kit in 97 hides 8 or
# more), and the camera sits high, so 404 and 405 lie at the picture's top even after P9 moved them nearer (margins
# 6.5 and 5.0 px): 4 field tags are left, below MIN_FIELD_TAGS (6), at either border rule (6 or 8 px). P-5
# (test/proofs_2_41_13/out/p5_field_tags_p9.json) measures such kits at 0.245 % of V1 kits (0.214 % before 2.41.14,
# the Wilson intervals overlap); the spec accepts <= 0.25 %.
_NOT_ORDINARY = {('v1', 2): 'tags_hidden'}


@pytest.mark.parametrize('kind', KINDS)
def test_a_measured_lens_passes_every_gate_and_the_later_mat_checks_hold(kind, tmp_path):
    """FAILS FIRST: 12 ordinary kits per arm (the WP-10 truth: the camera off its place by 1.5 mm and 0.7 deg per
    axis, the mat by 1.5 mm and 0.3 deg, the tower on its plate within its tolerance), the camera's own lens held
    fixed: every gate passes, the record is complete and round-trips through the store, and a mat check after the
    mat and the camera moved (2 mm / 0.3 deg) answers ok against it."""
    store = ST.Store(tmp_path)
    for trial in range(12):
        kit, opt = _kit(kind, trial)
        result = _skip(kind, kit, opt, trial)
        if (kind, trial) in _NOT_ORDINARY:
            # the measured rare kit (P-5's 0.245 %), refused as the mat check refuses it; never re-seeded away
            assert not result.ok and result.code == _NOT_ORDINARY[(kind, trial)], (trial, result.code)
            continue
        assert result.ok, (trial, result.code, result.readings)
        assert result.message_de == T.SKIP_DONE_DE
        rec = result.record
        assert set(ST.CAMERA_ONLY_REQUIRED_KEYS) <= set(rec)
        assert ST.is_camera_only(rec) and rec['target_removed'] is True and rec['lens_source'] == 'handheld'
        store.write_camera_only(rec)
        assert store.read_camera_only(S.PROFILE[kind], (1920, 1080)).data == rec
        mat1, cam1 = S.moved(kit, np.random.default_rng([11, trial, 1]), opt)
        frames = S.mat_check_frames(kit, cam1, mat1, np.random.default_rng([11, trial, 1]), opt)
        later = MC.run(frames, store.baseline(), SF.ARMS[kind], profile_id=S.PROFILE[kind], profile='tower_v1',
                       camera_streaming=True)
        assert later.ok, (trial, later.code)


@pytest.mark.parametrize('kind', KINDS)
def test_the_world_is_anchored_on_the_fixture_tags_not_on_the_mat(kind):
    """The mat 6 mm off and 1.5 deg turned against the tower (which is screwed to the arm's plate): the mat check
    against the record maps the fixture tags' pixels back onto their CONTRACT place within 1 mm, while the mat's
    own tags land where the mat really lies, about 6 mm away from theirs."""
    opt = replace(S.Options(), tower_place=False, decenter=0.0)
    kit, _ = _kit(kind, 0, opt)
    kit.mat['dxy'] = np.array([0.004, -0.0045])
    kit.mat['dpsi'] = math.radians(1.5)
    result = _skip(kind, kit, opt, 0)
    assert result.ok, (result.code, result.readings)
    frames = S.mat_check_frames(kit, kit.cam, kit.mat, np.random.default_rng([11, 0, 9]), opt,
                                hidden=np.zeros(len(kit.spec['mat_tags_f']), bool))
    check = MC.run(frames, _Baseline(result.record), SF.ARMS[kind], profile_id=S.PROFILE[kind], profile='tower_v1',
                   camera_streaming=True)
    assert check.ok, check.code
    T_cw = np.asarray(check.T_cam_to_w)
    R_cw, t_cw = T_cw[:3, :3].T, -T_cw[:3, :3].T @ T_cw[:3, 3]
    kb = MC.kb_tuple(result.record['kb'])
    fixture = MC.backproject_to_z(kit.cam.project(kit.fixture_w), R_cw, t_cw, kb, SF.FIXTURE_TAG_Z_M)[:, :2]
    contract = np.asarray(SF.fixture_corners_w(CH.BASE_AXIS_X[kind]))
    assert float(np.max(np.linalg.norm(fixture - contract, axis=1))) < 0.001
    tid = sorted(kit.spec['mat_tags_f'])[0]
    true_corners = S.mat_points(kit, kit.mat)[tid]
    seen = MC.backproject_to_z(kit.cam.project(true_corners), R_cw, t_cw, kb, SF.MAT_THICKNESS_M)[:, :2]
    assert float(np.max(np.linalg.norm(seen - true_corners[:, :2], axis=1))) < 0.002
    printed = np.asarray(SF.tag_corners_xy(*kit.spec['mat_tags_f'][tid], SF.MAT_TAG_SIZE_M)) + (CH.BASE_AXIS_X[kind], 0)
    assert float(np.min(np.linalg.norm(seen - printed, axis=1))) > 0.004


@pytest.mark.parametrize('kind', KINDS)
def test_the_contract_kit_measures_to_the_contract(kind):
    """A kit exactly at the contract (camera, mat, tower, a flat unscaled mat, no decentering): the record's mat and
    tower poses are zero to 0.3 mm / 0.05 deg and its lens is the contract's to 1 mm."""
    opt = replace(S.Options(), tower_place=False, decenter=0.0, cam_lens_m=0.0, cam_rot_deg=0.0, noise=0.2)
    kit = S.clean_kit(kind, seed=4, cam_lens_m=0.0, cam_rot_deg=0.0, noise=0.2)
    kit.mat['s'] = (1.0, 1.0)
    kit.mat['dxy'] = np.zeros(2)
    kit.mat['dpsi'] = 0.0
    kit.mat['curl'] = 0.0
    kit.mat['h'] = SF.MAT_THICKNESS_M
    result = _skip(kind, kit, opt, 0, hidden=np.zeros(len(kit.spec['mat_tags_f']), bool))
    assert result.ok, (result.code, result.readings)
    rec = result.record
    dx, dy, dpsi = rec['mat_pose']
    assert math.hypot(dx, dy) < 0.0003 and abs(math.degrees(dpsi)) < 0.05
    psi, tx, ty = rec['tower_pose']
    assert math.hypot(tx, ty) < 0.0003 and abs(math.degrees(psi)) < 0.05
    R0, t0 = MC.contract_camera(CH.BASE_AXIS_X[kind])
    assert float(np.linalg.norm(np.asarray(rec['lens_w']) - MC.camera_centre(R0, t0))) < 0.001


# ══════════════════════════════════════════════════════════════════════════
# the gates, each refusing its own fault
# ══════════════════════════════════════════════════════════════════════════

def _quiet(kind):
    opt = replace(S.Options(), tower_place=False, decenter=0.0, cam_lens_m=0.0, cam_rot_deg=0.0)
    kit, _ = _kit(kind, 1, opt)
    return kit, opt


def _across(kind):
    """A unit vector at right angles to the contract camera's optical axis, horizontal."""
    a = MC.contract_axis()
    v = np.cross(a, (0.0, 0.0, 1.0))
    return v / np.linalg.norm(v)


@pytest.mark.parametrize('kind', KINDS)
def test_a_camera_off_its_place_across_the_axis_is_the_tower_refusal(kind):
    kit, opt = _quiet(kind)
    assert _skip(kind, kit, opt, 1).ok
    moved = kit.cam.moved(dL=0.015 * _across(kind))
    result = _skip(kind, kit, opt, 1, cam=moved, lens=_lens(kit.cam))
    assert not result.ok and result.code == 'tower', result.readings
    assert result.message_de == T.SKIP_TOWER_DE and 'Arm-Check' not in result.message_de
    assert result.readings['lens_offset_mm'] > 10.0


@pytest.mark.parametrize('kind', KINDS)
def test_a_camera_turned_away_is_the_tower_refusal(kind):
    kit, opt = _quiet(kind)
    turned = kit.cam.moved(dR=CH.rodrigues(math.radians(4.0) * _across(kind)))
    result = _skip(kind, kit, opt, 1, cam=turned, lens=_lens(kit.cam))
    assert not result.ok and result.code == 'tower', result.readings
    assert result.readings['axis_deg'] > 3.0


@pytest.mark.parametrize('kind', KINDS)
def test_a_camera_far_off_along_the_axis_is_the_lens_refusal(kind):
    kit, opt = _quiet(kind)
    away = kit.cam.moved(dL=-0.030 * MC.contract_axis())
    result = _skip(kind, kit, opt, 1, cam=away, lens=_lens(kit.cam))
    assert not result.ok and result.code == 'lens', result.readings
    assert result.message_de == T.GATE_LENS_DE
    assert result.readings['lens_along_mm'] > 25.0


@pytest.mark.parametrize('kind', KINDS)
def test_a_marker_out_of_its_pocket_is_the_fixture_layout_refusal(kind):
    """Tag 481's label 5 mm out of place along the line between the two markers (R33: such a shift is seen)."""
    kit, opt = _quiet(kind)
    line = np.asarray(SF.FIXTURE_TAGS_F[481]) - np.asarray(SF.FIXTURE_TAGS_F[480])
    kit.fixture_w[4:, :2] += 0.005 * line / np.linalg.norm(line)
    result = _skip(kind, kit, opt, 1)
    assert not result.ok and result.code == 'fixture_layout', result.readings
    assert result.message_de == T.SKIP_FIXTURE_LAYOUT_DE and 'Arm-Check' not in result.message_de


@pytest.mark.parametrize('kind', KINDS)
def test_a_mat_far_from_the_plate_is_the_mat_misplaced_refusal(kind):
    kit, opt = _quiet(kind)
    kit.mat['dxy'] = np.array([0.020, 0.0])
    result = _skip(kind, kit, opt, 1)
    assert not result.ok and result.code == 'mat_misplaced', result.readings
    assert result.message_de == T.MAT_MISPLACED_DE


@pytest.mark.parametrize('kind', KINDS)
def test_raised_cards_are_left_out_and_too_many_are_the_mat_not_flat_refusal(kind):
    kit, opt = _quiet(kind)
    ids = sorted(kit.spec['mat_tags_f'])
    result = _skip(kind, kit, opt, 1, hidden=np.zeros(len(ids), bool), lift={ids[2]: 0.006, ids[9]: 0.006})
    assert result.ok and result.readings['tags_used'] == len(ids) - 2, result.readings
    lift = {t: 0.006 + 0.004 * (i % 3) for i, t in enumerate(ids[1::2])}
    result = _skip(kind, kit, opt, 1, hidden=np.arange(len(ids)) >= 10, lift=lift)
    assert not result.ok and result.code == 'mat_not_flat', result.readings
    assert result.message_de == T.SKIP_MAT_NOT_FLAT_DE and 'Arm-Check' not in result.message_de


@pytest.mark.parametrize('kind', KINDS)
def test_a_wrong_lens_is_refused(kind):
    """The lens of another camera (focal length 9 % off): the camera lands far off along its axis — refused."""
    kit, opt = _quiet(kind)
    wrong = dict(_lens(kit.cam), f=kit.cam.f * 1.09)
    result = _skip(kind, kit, opt, 1, lens=wrong)
    assert not result.ok and result.code in ('lens', 'tower', 'inconsistent', 'mat_not_flat'), result.readings


@pytest.mark.parametrize('kind', KINDS)
def test_step_one_is_the_mat_check_s_own(kind):
    """A clip-on target in view and too few field tags refuse with the mat check's own codes and sentences."""
    kit, opt = _quiet(kind)
    target = {SF.ARMS[kind]['target_tag_ids'][0]: [[900.0, 500.0], [930.0, 500.0], [930.0, 530.0], [900.0, 530.0]]}
    result = _skip(kind, kit, opt, 1, extra_tags=target)
    assert (result.ok, result.code, result.message_de) == (False, 'target_attached', T.TARGET_ATTACHED_DE)
    ids = sorted(kit.spec['mat_tags_f'])
    hide = np.array([k >= MC.MIN_FIELD_TAGS - 1 for k in range(len(ids))])
    result = _skip(kind, kit, opt, 1, hidden=hide)
    assert (result.ok, result.code) == (False, 'tags_hidden')
    frames = S.mat_check_frames(kit, kit.cam, kit.mat, np.random.default_rng(0), opt, n=CO.SKIP_FRAMES)
    for profile, code in ((None, 'profile_unknown'), ('legacy', 'camera_not_tower')):
        r = CO.run(frames, _lens(kit.cam), profile_id=S.PROFILE[kind], profile=profile, camera_streaming=True,
                   camera_profile_id=CAM_ID, lens_source='handheld', created_utc=UTC)
        assert (r.ok, r.code) == (False, code)


def test_every_refusal_sentence_of_the_skip_is_german_and_names_no_arm_check_where_it_should_not():
    for code, text in T.SKIP_BY_CODE.items():
        assert T.skip_sentence_for(code) == text
    for code in ('tower', 'fixture_layout', 'mat_not_flat', 'inconsistent'):
        assert 'Arm-Check' not in T.skip_sentence_for(code), code
    assert T.skip_sentence_for('mat_misplaced') == T.MAT_MISPLACED_DE
    assert '„Kamera mit der Tafel vermessen“' in T.SKIP_NEEDS_LENS_DE


# ══════════════════════════════════════════════════════════════════════════
# the store keeps the record apart from an arm check
# ══════════════════════════════════════════════════════════════════════════

def test_the_store_never_answers_the_record_as_an_arm_check(tmp_path):
    kit, opt = _quiet('v1')
    rec = _skip('v1', kit, opt, 1).record
    store = ST.Store(tmp_path)
    before = ST.version()
    store.write_camera_only(rec)
    assert ST.version() == before + 1
    assert store.read('v1_studio').status == 'none'
    assert store.read_camera_only('v1_studio').status == 'ok'
    got = store.read_baseline('v1_studio', (1920, 1080))
    assert got.status == 'ok' and ST.is_camera_only(got.data)
    assert store.read_camera_only('omx_full').status == 'contract_changed'
    assert store.read_baseline('omx_full').status == 'contract_changed'
    with pytest.raises(ValueError):
        store.write_camera_only({k: v for k, v in rec.items() if k != 'kb'})
    with pytest.raises(ValueError):
        store.write_camera_only(dict(rec, kind='arm_check'))
    with pytest.raises(ValueError):
        store.write_camera_only(dict(rec, print_scale=float('nan')))
    assert store.discard_camera_only() is True and store.discard_camera_only() is False
    assert store.read_baseline('v1_studio').status == 'none'


def test_retiring_an_arm_check_moves_it_aside_and_bumps_the_version(tmp_path):
    store = ST.Store(tmp_path)
    assert store.retire_arm_check() is False
    path = tmp_path / ST.SUBDIR / ST.ARM_CHECK_FILE
    path.parent.mkdir(parents=True)
    path.write_text('{"v": 1}', encoding='utf-8')
    before = ST.version()
    assert store.retire_arm_check() is True
    assert ST.version() == before + 1
    assert not path.exists()
    assert (tmp_path / ST.SUBDIR / ST.RETIRED_ARM_CHECK_FILE).read_text(encoding='utf-8') == '{"v": 1}'


# ══════════════════════════════════════════════════════════════════════════
# what the skip costs (the 2026-11-29 probe, fewer kits)
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize('kind', KINDS)
def test_the_grasp_error_stays_within_the_panel_s_warning(kind):
    """Eight kits per arm: the camera from the record, the NOMINAL arm (no offsets, tilts or slope), no trim; 30
    grasps of the cube over the printed zone each. The warning says „meist bis 1 cm, im ungünstigen Fall bis etwa 2
    cm": every kit's p95 below 20 mm and the median kit's below 10 mm. The arm check (test_autocal_montecarlo)
    keeps the p95 near 2 mm."""
    p95 = []
    for trial in range(8):
        kit, opt = _kit(kind, trial, seed=7)
        result = _skip(kind, kit, opt, trial, seed=7)
        assert result.ok, result.code
        cal = dict(result.record, joint_offsets_rad=[0.0] * 5, axis_tilts_rad=[0.0] * 6)
        mat1, cam1 = S.moved(kit, np.random.default_rng([7, trial, 1]), opt)
        frames = S.mat_check_frames(kit, cam1, mat1, np.random.default_rng([7, trial, 1]), opt)
        meas = S._measure(frames, cal, kind)
        g = S.grasps(kit, cal, meas.T_cam_to_w, cam1, mat1, np.full(5, -1.0), 7, trial)   # -1: every trim skipped
        assert len(g.xy_mm) >= 25
        p95.append(float(np.percentile(g.xy_mm, 95)))
    assert max(p95) < 20.0, p95
    assert float(np.median(p95)) < 10.0, p95



def test_the_skip_looks_more_often_than_a_mat_check():
    """The record is the baseline every later mat check is held to: five looks, a mat check's three."""
    from physical_ai_server.workflow.autocal import service
    assert CO.SKIP_FRAMES == 5
    assert CO.SKIP_FRAMES > service.MAT_CHECK_FRAMES
