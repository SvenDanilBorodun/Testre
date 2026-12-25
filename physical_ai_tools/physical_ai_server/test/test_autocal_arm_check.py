#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``autocal.arm_check`` (spec 40 S4, WP-10): the gates, the droop warning
(decisions D33, D42: never a refusal), the identifiability of the solve, the
field the software unprojects, and the purity of the package.

A kit is simulated by ``autocal_sim`` and handed to ``arm_check.run`` exactly
as the service would hand it: the rested pose records and the full-frame
looks. A "quiet" kit (no axis misalignment, no encoder non-linearity, the
camera at the contract pose, no decentering, the tower at its place) isolates
the gate a case is about.
"""

from __future__ import annotations

import ast
from dataclasses import replace
import hashlib
import math
from pathlib import Path
import platform
import sys

import numpy as np
import pytest

import autocal_sim as S
from physical_ai_server.workflow import scene_fixture as sf
from physical_ai_server.workflow.autocal import arm_check as ac, chain, lm, mat_check as mc, store, texts_de as t
from physical_ai_server.workflow.autocal.camera_model import LENS_FIELD_MIN_RAD

QUIET = replace(S.Options(), skew_deg=0.0, inl_deg=0.0, cam_lens_m=0.0, cam_rot_deg=0.0, decenter=0.0,
                tower_place=False)
KINDS = ('v1', 'omx')


def _kit(kind, opt=QUIET, seed=3, **kw):
    rng = np.random.default_rng([seed, 0])
    return S.sample_kit(kind, rng, opt, **kw), rng


def _run(kind, kit, rng, opt=QUIET):
    inp = S.arm_check_inputs(kit, rng, opt)
    return ac.run(inp.records, inp.looks, profile_id=S.PROFILE[kind], camera_profile_id='tower_v1',
                  created_utc='2026-11-20T09:00:00Z')


def _across(kind):
    return mc.contract_camera(chain.BASE_AXIS_X[kind])[0][0]


# ── S4's numbers, written as literals ────────────────────────────────────────
_GATES = (   # (constant, S4's value, unit the literal is written in)
    ('CAPTURE_JOINT_TOL_RAD', 0.15, 'rad'), ('CAPTURE_MIN_TARGET_TAGS', 6, ''), ('MIN_POSES', 14, ''),
    ('MIN_FIELD_TAGS', 10, ''), ('MIN_TAG_FRAMES', 5, ''), ('RMS_MAX_PX', 0.6, 'px'), ('HOLDOUT_MAX_PX', 1.0, 'px'),
    ('OFFSET_MAX_RAD', 3.0, 'deg'),
    ('TILT_MAX_RAD', 1.5, 'deg'), ('MOUNT_MAX_M', 0.005, 'm'), ('MOUNT_MAX_RAD', 5.0, 'deg'),
    ('MAT_SHIFT_MAX_M', 0.020, 'm'), ('MAT_YAW_MAX_RAD', 4.0, 'deg'), ('SCALE_TOL', 0.02, ''), ('SLOPE_MAX', 0.02, ''),
    ('LENS_AXIAL_MAX_M', 0.025, 'm'), ('AXIS_MAX_RAD', 3.0, 'deg'), ('DROOP_ENVELOPE_MAX_RAD', 0.10, 'rad'),
    ('HOLDOUT_EVERY', 5, ''), ('PIXEL_SIGMA', 0.15, 'px'),
)
_LAYOUT = (('I_SCALE', 34), ('I_HEIGHT', 35), ('N_PARAMS', 36), ('I_J2B', 18), ('I_D1', 12), ('I_D5', 16),
           ('I_TA', 29), ('I_TB', 30), ('I_DX', 31), ('I_DY', 32), ('I_DPSI', 33))


@pytest.mark.parametrize('name,value,unit', _GATES)
def test_the_gates_are_s4_s_numbers(name, value, unit):
    got = getattr(ac, name)
    assert (math.degrees(got) if unit == 'deg' else got) == pytest.approx(value, abs=1e-12)


def test_the_parameter_layout():
    for name, index in _LAYOUT:
        assert getattr(ac, name) == index, name
    assert ac.PARAM_NAMES[ac.I_J2B] == 'j2b' and ac.PARAM_NAMES[ac.I_HEIGHT] == 'mat_height'


# ── a good arm check ─────────────────────────────────────────────────────────
@pytest.mark.parametrize('kind', KINDS)
def test_a_quiet_kit_is_stored_with_every_key_the_store_needs(kind, tmp_path):
    kit, rng = _kit(kind)
    r = _run(kind, kit, rng)
    assert r.ok and r.code == 'ok' and r.message_de == t.OK_DE
    cal = r.calibration
    assert set(store.REQUIRED_KEYS) <= set(cal)
    assert cal['target_removed'] is False and cal['droop_warning'] is None and cal['notes'] == []
    assert cal['joint_offsets_rad'][0] == 0.0 and cal['joint_offsets_rad'][4] == 0.0
    assert cal['axis_tilts_rad'][1] == 0.0                                   # j2b: always 0
    assert len(cal['droop_envelope_rad']) == 5 and len(cal['tower_pose']) == 3
    assert len(cal['fixture_xy_mat']) == 8 and len(cal['fixture_px']) == 8
    assert cal['quality']['poses_used'] == 20 and cal['quality']['rms_px'] <= ac.RMS_MAX_PX
    st = store.Store(str(tmp_path))
    st.write(cal)
    assert st.read(S.PROFILE[kind], (1920, 1080)).status == 'ok'
    # the stored camera, put back into W by the stored mat pose, is the solved lens
    T = mc.w_from_m(chain.BASE_AXIS_X[kind], cal['mat_pose'])
    R = chain.rodrigues(cal['camera_pose_mat']['rvec'])
    lens_m = -R.T @ np.asarray(cal['camera_pose_mat']['t'])
    assert np.linalg.norm(T[:3, :3] @ lens_m + T[:3, 3] - np.asarray(cal['lens_w'])) < 1e-6


@pytest.mark.parametrize('kind', KINDS)
def test_thirteen_captured_poses_are_too_few_and_nothing_is_stored(kind):
    kit, rng = _kit(kind)
    inp = S.arm_check_inputs(kit, rng, QUIET)
    records = [r if i < 13 else r._replace(target=None) for i, r in enumerate(inp.records)]
    r = ac.run(records, inp.looks, profile_id=S.PROFILE[kind])
    assert not r.ok and r.code == 'too_few_poses' and r.calibration is None
    assert '(13 von 20)' in r.message_de


# ── the lens gates (the amendment for D33; since 2.41.14 the contract's per-axis LENS_BAND, P4) ──────────────
@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('k1,k2,ok', ((-0.24, -0.24, False), (-0.19, -0.045, True), (-0.19, -0.10, True),
                                      (0.0, 0.26, False)))
def test_the_lens_shape_gate(kind, k1, k2, ok):
    """k1 = k2 = −0.24 is refused (its valid field), (−0.19, −0.045) passes, (−0.19, −0.10) passes since 2.41.14's
    fix round 2 (D-M3: the arm check has no k2 range, its valid field 0.904 rad covers LENS_FIELD_MIN_RAD; the strict
    band's k2 ±0.05 refused it before), k1 = 0 with k2 = 0.26 is refused (k1 beyond the guarded −0.005)."""
    kit, rng = _kit(kind)
    kit.cam.k1, kit.cam.k2 = k1, k2
    r = _run(kind, kit, rng)
    assert r.ok is ok, (r.code, r.details.get('valid_theta'))
    if not ok:
        assert r.code == 'lens' and r.message_de == t.GATE_LENS_DE and r.offers_handheld


@pytest.mark.parametrize('kind', KINDS)
def test_a_solved_lens_12_mm_along_the_axis_passes(kind):
    kit, rng = _kit(kind)
    kit.cam = kit.cam.moved(dL=-mc.contract_axis() * 0.012)
    r = _run(kind, kit, rng)
    assert r.ok, r.code
    assert 8.0 < r.details['lens_along_m'] * 1000 < 18.0 and r.details['lens_across_m'] * 1000 < 3.0


@pytest.mark.parametrize('kind', KINDS)
def test_a_solved_lens_12_mm_across_the_axis_fails_with_the_tower_sentence(kind):
    kit, rng = _kit(kind)
    kit.cam = kit.cam.moved(dL=_across(kind) * 0.012)
    r = _run(kind, kit, rng)
    assert r.code == 'tower' and r.message_de == t.GATE_TOWER_DE and not r.offers_handheld


@pytest.mark.parametrize('kind', KINDS)
def test_a_solved_lens_30_mm_along_the_axis_fails_with_the_handheld_sentence(kind):
    kit, rng = _kit(kind)
    kit.cam = kit.cam.moved(dL=-mc.contract_axis() * 0.030)
    r = _run(kind, kit, rng)
    assert r.code == 'lens' and r.message_de == t.GATE_LENS_DE and r.offers_handheld
    assert r.details['lens_along_m'] > ac.LENS_AXIAL_MAX_M


@pytest.mark.parametrize('kind', KINDS)
def test_an_optical_axis_4_degrees_off_names_the_tower(kind):
    kit, rng = _kit(kind)
    kit.cam = kit.cam.moved(dR=chain.rodrigues(_across(kind) * math.radians(4.0)))
    r = _run(kind, kit, rng)
    assert r.code == 'tower' and math.degrees(r.details['axis_rad']) > 3.0


@pytest.mark.parametrize('kind', KINDS)
def test_a_joint_axis_tilt_of_2_degrees_is_refused(kind):
    """``|tilt| ≤ 1.5°``: an axis tilt of 2° is refused with the joint sentence."""
    kit, rng = _kit(kind, tilts=np.radians([0.0, 0.0, 2.0, 0.0, 0.0, 0.0]))
    r = _run(kind, kit, rng)
    assert r.code == 'joint' and r.message_de == t.GATE_JOINT_DE
    assert abs(math.degrees(r.details['p'][ac.S_TILT][2]) - 2.0) < 0.2


@pytest.mark.parametrize('kind', KINDS)
def test_a_lens_12_mm_across_from_the_pose_carried_lens_but_6_mm_from_lens_f_names_the_tower(kind):
    """A15 (revision 4): judged against ``lens_w(base_axis_x, tower_pose)`` (revision 3
    judged against ``LENS_F`` and passed it)."""
    kit, rng = _kit(kind)
    v = _across(kind)
    kit.cam = kit.cam.moved(dL=-v * 0.006)
    kit.fixture_w[:, :2] += v[:2] / np.linalg.norm(v[:2]) * 0.006
    r = _run(kind, kit, rng)
    assert r.code == 'tower' and 11.0 < r.details['lens_across_m'] * 1000 < 13.5
    off = kit.cam.lens - (np.asarray(sf.LENS_F) + (chain.BASE_AXIS_X[kind], 0.0, 0.0))
    assert mc.split_along_across(off)[1] < sf.LENS_FOLLOW_MAX_M


@pytest.mark.parametrize('kind', KINDS)
def test_the_lens_reading_is_taken_in_the_arm_s_frame_whatever_the_mat_s_slope(kind):
    """The tower, its tags and ``LENS_F`` are rigid to the arm's base, which W
    holds turned by the mat slope (S6.1). A mat tilted by 0.01 (inside the
    0.02 gate) under a tower built exactly: read in W the lens would sit
    0.575 m × 0.01 ≈ 5.8 mm across; read in the arm's frame it sits where the
    tower carries it."""
    kit, rng = _kit(kind)
    kit.mat['slope'] = np.array([0.0, 0.01])
    r = _run(kind, kit, rng)
    assert r.ok, r.code
    assert abs(r.calibration['tilt'][1] - 0.01) < 0.001
    assert r.details['lens_across_m'] * 1000 < 1.5


# ── the droop warning (D33, D42) ─────────────────────────────────────────────
NO_DROOP = replace(QUIET, droop_scale=0.0)


def _sag_kit(kind, big, small=0.03, at=7):
    kit, rng = _kit(kind, NO_DROOP)
    kit.extra_sag = {i: np.array([0.0, -small, 0.0, 0.0, 0.0]) for i in range(20)}
    kit.extra_sag[at] = np.array([0.0, -big, 0.0, 0.0, 0.0])
    return kit, rng


@pytest.mark.parametrize('kind', KINDS)
def test_a_joint_2_error_of_0_12_rad_is_stored_with_the_droop_warning(kind):
    kit, rng = _sag_kit(kind, 0.12)
    r = _run(kind, kit, rng, NO_DROOP)
    assert r.ok and r.calibration is not None                   # the droop alone never refuses
    assert r.droop_warning == {'joint': 2, 'deg': 7}
    assert r.calibration['droop_warning'] == {'joint': 2, 'deg': 7}
    assert t.droop_warning_de(2, 7) in r.warnings_de
    assert '(Abweichung 7° an Gelenk 2)' in r.warnings_de[0]
    assert abs(r.calibration['droop_envelope_rad'][1] - 0.12) < 0.003


@pytest.mark.parametrize('kind', KINDS)
def test_a_joint_2_error_of_0_09_rad_gives_no_droop_warning(kind):
    kit, rng = _sag_kit(kind, 0.09)
    r = _run(kind, kit, rng, NO_DROOP)
    assert r.ok and r.droop_warning is None and r.calibration['droop_warning'] is None
    assert not any(w.startswith('Achtung: Der Arm erreicht') for w in r.warnings_de)


@pytest.mark.parametrize('kind', KINDS)
def test_a_pose_that_came_to_rest_without_being_captured_counts_in_the_envelope(kind):
    """0.20 rad at one pose: not captured (beyond 0.15 rad), yet its record
    carries the error; the run warns (11°) and stores — no too-few-poses."""
    kit, rng = _sag_kit(kind, 0.20)
    inp = S.arm_check_inputs(kit, rng, NO_DROOP)
    assert inp.records[7].target is None and sum(r.target is not None for r in inp.records) == 19
    r = ac.run(inp.records, inp.looks, profile_id=S.PROFILE[kind])
    assert r.ok and r.code == 'ok'
    assert r.droop_warning == {'joint': 2, 'deg': 11}


def test_the_droop_limit_is_a_warning_at_0_10_rad():
    assert ac.DROOP_ENVELOPE_MAX_RAD == 0.10
    env = ac.droop_envelope([ac.PoseRecord(0, (0, 0.5, 0, 0, 0), (0, 0.38, 0, 0, 0), None),
                             ac.PoseRecord(1, (0, 0.5, 0, 0, 0), (0, 0.47, 0.01, 0, 0), {})])
    assert np.allclose(env, (0.0, 0.12, 0.01, 0.0, 0.0))


@pytest.mark.parametrize('kind', KINDS)
def test_an_envelope_above_the_design_envelope_stores_the_note_droop_above_design(kind):
    """Revision 4: a kit whose envelope exceeds ``TOWER_DROOP_DESIGN_ENV_RAD``
    on any joint stores the note and carries its sentence — never a refusal."""
    design = sf.TOWER_DROOP_DESIGN_ENV_RAD[kind]
    kit, rng = _kit(kind, NO_DROOP)
    kit.extra_sag = {i: np.array([0.0, 0.0, -(design[1] + 0.005), 0.0, 0.0]) for i in range(20)}
    r = _run(kind, kit, rng, NO_DROOP)
    assert r.ok and r.notes == ('droop_above_design',) and r.calibration['notes'] == ['droop_above_design']
    assert t.DROOP_ABOVE_DESIGN_DE in r.warnings_de and r.droop_warning is None
    kit, rng = _kit(kind, NO_DROOP)
    r = _run(kind, kit, rng, NO_DROOP)
    assert r.ok and r.notes == () and r.warnings_de == ()


# ── identifiability (P-R7) ───────────────────────────────────────────────────
def _sigmas(model, p, free=None, prior=None):
    free = model.free if free is None else free
    s = lm.sigmas(model.jacobian(p, free, prior))
    out = np.full(ac.N_PARAMS, np.nan)
    out[np.flatnonzero(free)] = s
    return out


@pytest.fixture(scope='module', params=KINDS)
def solved(request):
    kind = request.param
    rng = np.random.default_rng([1, 0])
    kit = S.sample_kit(kind, rng, S.Options())
    inp = S.arm_check_inputs(kit, rng)
    model = ac.build_model(ac.prepare(kind, inp.records, inp.looks))
    return model, model.solve().p


def test_the_spec_s_32_parameters_are_identified(solved):
    model, p = solved
    assert len(ac.PARAM_NAMES) == ac.N_PARAMS
    assert int(model.free.sum()) == 32
    assert not model.free[[ac.I_D1, ac.I_D5, ac.I_J2B, ac.I_HEIGHT]].any()
    tilts = [17, 19, 20, 21, 22]
    no_tilt_prior = model.prior_sigma.copy()
    no_tilt_prior[ac.S_TILT] = np.inf
    for prior in (None, no_tilt_prior):      # and the same with the five tilt priors removed
        s = _sigmas(model, p, prior=prior)
        assert np.degrees(s[13:16]).max() < 0.05, np.degrees(s[13:16])           # d2 … d4
        assert np.degrees(s[tilts]).max() < 0.05, np.degrees(s[tilts])          # five tilts
        assert math.degrees(s[ac.I_DPSI]) < 0.03                                 # mat yaw
        assert s[[ac.I_DX, ac.I_DY]].max() * 1000 < 0.15                         # mat position
        assert s[ac.I_SCALE] * 100 < 0.1                                         # print scale
        assert s[ac.I_F] < 2.0                                                   # focal length


def test_the_five_tilt_priors_removed_change_nothing(solved):
    model, p = solved
    no_tilt_prior = model.prior_sigma.copy()
    no_tilt_prior[ac.S_TILT] = np.inf
    a, b = _sigmas(model, p), _sigmas(model, p, prior=no_tilt_prior)
    tilts = [17, 19, 20, 21, 22]
    assert np.degrees(b[tilts]).max() < 0.05
    assert np.allclose(a[tilts], b[tilts], rtol=0.05)


def test_j2b_freed_is_the_joint_1_zero_offset_against_the_mat_yaw(solved):
    model, p = solved
    free = model.free.copy()
    free[ac.I_J2B] = True
    prior = model.prior_sigma.copy()
    prior[ac.I_J2B] = np.inf
    s = _sigmas(model, p, free, prior)
    assert math.degrees(s[ac.I_J2B]) > 100.0 and math.degrees(s[ac.I_DPSI]) > 100.0


def test_the_mat_height_freed_is_unidentified(solved):
    model, p = solved
    free = model.free.copy()
    free[ac.I_HEIGHT] = True
    assert _sigmas(model, p, free)[ac.I_HEIGHT] > 1.0


def test_d5_freed_is_held_only_by_the_clip_s_seating_prior(solved):
    model, p = solved
    free = model.free.copy()
    free[ac.I_D5] = True
    assert math.degrees(_sigmas(model, p, free)[ac.I_D5]) > 0.1


# ── without a handheld lens the solve is the parent's; with one the lens is held (D89-1) ──
# What ArmCheckModel without a handheld lens solves on the quiet kit's fixed-seed inputs. First pinned at the parent
# 4277005e, before a handheld lens was held fixed (scratch/build-WP-15F/noprior_digest.py); RE-PINNED for 2.41.14
# (BUILD-SPEC WP-T): the contract changed under the same solve — the start lens (LENS_NOMINAL f 1251, cx 979.5,
# k1 -0.135), D2's fixture tags, and autocal_sim's lens population (the real U20CAM's, f ~ N(1251, 1.5 %)) — so the
# quiet kit is another kit and its solution other numbers; and the V1's once more for WP-R4: the simulator sees a tag
# only 8 px inside the picture (autocal_sim.VISIBLE_BORDER_PX = tags.EDGE_MARGIN_PX, the product's intake), which
# drops target tag 506 at AC08, and for P9 (the V1 mat's 404-406 nearer the arm: other field-tag pixels); the OMX's
# holds. The solve itself is unchanged (no line of ArmCheckModel or lm
# moved). The sha256 of the solution and its 1σ (float64, in order) and the values (12 significant digits), taken on
# the parent's stack (darwin arm64, NumPy 1.26.4; CI's Linux stack holds the values to rtol 1e-9). The bits
# are pinned on the stack they were taken on; float64 last bits are not portable across BLAS, SIMD and NumPy builds
# (NumPy 2.4.6 on the same Mac lands 1.4e-9 away), so on any stack the values must hold to 1e-7 (one ulp in the
# observations moves them by at most 2e-9).
_PARENT_STACK = ('darwin', 'arm64', '1.26.4')
_PARENT_NO_LENS = {
    'v1': (
        '8a0d838d97c8348f9a1a4527e28a91092ab6542a6c27beb0996fb44948606063',
        np.array([
            1263.83084177, 0.997360731419, 1031.88819044, 551.685723078, -0.149512834251, 0.0102853250676,
            1.66942768636, -2.40356315835, 0.397901843493, 0.0560931896249, 0.062843051779, 0.587014971851, 0,
            -0.000340232922134, 0.00334682118604, 0.0162294506722, 0, -0.00201169885361, 0, -0.00148677935632,
            -0.00397767296484, 0.000659011273631, -0.000808459973926, -0.00407186303682, 0.000289904622768,
            0.00415713599118, -7.96942483167e-05, 0.000223408176711, 0.000446376688318, -0.00237846282696,
            -0.0019068511063, -0.000883374606817, 0.000156660690293, 0.0161050282278, 1.00286725314, 0.00045]),
        np.array([
            0.438013413863, 6.93963642085e-05, 0.306901518874, 0.266989305773, 0.000783758678203, 0.00144257966371,
            0.000196356636149, 0.000298644295042, 0.000506395434317, 0.000150538715374, 0.000136378620553,
            0.000135749347406, 0.000165040095455, 0.000239848974372, 0.00028871980582, 0.000170757457476,
            9.38901555486e-05, 0.000197387408549, 0.000244993714212, 0.000269860223309, 0.000357050815637,
            0.000329232911392, 0.000248931492062, 2.13285247633e-05, 8.65426649875e-06, 1.8774235919e-05,
            0.000202341063306, 0.000163289302054, 3.05205971868e-05, 3.45062749387e-05, 0.000135212712403,
            0.000203951827419])),
    'omx': (
        'cf78e0007a7e293578ebf09ffdb355a12c856d7f64a3ebdb5b785b0b1593474a',
        np.array([
            1265.17865768, 0.997411716364, 1032.19743605, 550.008762758, -0.144611415008, 0.00214759067066,
            1.64455474769, -2.42338952506, 0.403495040232, 0.0526457611934, 0.0529679744714, 0.591607728016, 0,
            -0.00113439612022, -7.8727046225e-05, 0.0152011661747, 0, 0.000600637765604, 0, -0.000216056280137,
            0.00163183667359, -0.000923497292495, 0.000353826299953, -0.00776864124424, -0.00028823206906,
            -0.00606661974121, 0.00100029281889, 0.000286881035886, 0.000242310431938, -0.00108728017751,
            -0.00170181378374, -0.00138171741512, 0.00128189253262, -0.00553400523387, 1.00207230963, 0.00045]),
        np.array([
            0.633202194794, 8.12542126306e-05, 0.445817935456, 0.405074187005, 0.00147801026827,
            0.00428947647244, 0.000244571060663, 0.00040174905798, 0.000713130576026, 0.000214070260334,
            0.000200060908929, 0.000205192274172, 0.000157935354028, 0.000279911385991, 0.000286127481177,
            0.000153210845402, 7.64955928476e-05, 0.000209652250928, 0.000180187476656, 0.000237892350631,
            0.000283641883012, 0.000283278494169, 0.000214744185495, 1.95212738652e-05, 9.15561076292e-06,
            1.41322260949e-05, 0.000289109683646, 0.000245525205296, 3.24588948073e-05, 3.69566552621e-05,
            0.000151666624467, 0.000203793442925])),
}


@pytest.mark.parametrize('kind', KINDS)
def test_without_a_handheld_lens_the_arm_check_solves_exactly_as_before(kind):
    """An arm check without a pending handheld lens solves as at the parent: the same parameters and 1σ, bit for
    bit on the stack the digest was taken on."""
    kit, rng = _kit(kind)
    inp = S.arm_check_inputs(kit, rng, QUIET)
    sol = ac.build_model(ac.prepare(kind, inp.records, inp.looks)).solve()
    sig = lm.sigmas(sol.jacobian)
    digest, p, s = _PARENT_NO_LENS[kind]
    np.testing.assert_allclose(sol.p, p, rtol=1e-9, atol=1e-7)
    np.testing.assert_allclose(sig, s, rtol=1e-7, atol=0.0)
    if (sys.platform, platform.machine(), np.__version__) == _PARENT_STACK:
        assert hashlib.sha256(np.concatenate([sol.p, sig]).tobytes()).hexdigest() == digest


@pytest.mark.parametrize('kind', KINDS)
def test_a_handheld_lens_is_held_fixed_and_stored_as_it_is(kind):
    """FAILS FIRST (S4, conductor D89-1): with a pending handheld lens the six lens parameters are not free —
    here one 0.8 px off the kit's true focal length, which the arm check's own data would pull back — and the
    stored lens is that lens to the bit; everything else is solved as without one."""
    kit, rng = _kit(kind)
    c = kit.cam
    lens = {'kb': {'f': c.f + 0.8, 'aspect': c.a, 'cx': c.cx - 0.6, 'cy': c.cy + 0.4, 'k1': c.k1, 'k2': c.k2}}
    inp = S.arm_check_inputs(kit, rng, QUIET)
    r = ac.run(inp.records, inp.looks, profile_id=S.PROFILE[kind], lens_prior=lens)
    assert r.ok, r.code
    assert r.calibration['kb'] == lens['kb']
    model = ac.build_model(ac.prepare(kind, inp.records, inp.looks), lens_prior=lens)
    assert not model.free[:6].any() and int(model.free.sum()) == 32 - 6


# ── 2.41.14 (P4): LENS_BAND is the one lens gate ─────────────────────────────
_AUTOCAL = Path(ac.__file__).resolve().parent
_SERVER_PKG = _AUTOCAL.parents[1]
# The rig's ONE U20CAM, calibrated three times (BUILD-SPEC-2.41.13 §2.2 P1, the robot's own `handheld solve` lines; R5 is the stored
# camera_only.json): f, aspect, cx, cy, k1, k2.
RIG_LENSES = {
    'R1': (1231.5472, 0.9929, 1002.9425, 538.4771, -0.1293, -0.0063),
    'R4': (1267.2093, 0.9895, 1001.5356, 539.9119, -0.1468, 0.0001),
    'R5': (1270.530387, 0.9922005814903693, 1006.2357346519419, 539.6470890256925, -0.1405944191363209,
           -0.0030176035149509215),
}


def test_lens_band_is_the_only_lens_gate_source():
    """No module of the server package keeps a lens-gate literal of its own (2.41.12's PP_MAX_PX, ASPECT_TOL,
    K_MAX). The handheld step's gate calls the strict lens_band_gates; the arm check's judge calls
    arm_check_lens_gates, whose band is LENS_BAND widened by the arm check's own ARM_CHECK_LENS_GUARD (2.41.14 fix
    round 2, D-M3) — read from the contract, never a copy."""
    for path in sorted(_SERVER_PKG.rglob('*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
                {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        assert not names & {'PP_MAX_PX', 'ASPECT_TOL', 'K_MAX'}, path
    for path, func, gate in ((_AUTOCAL / 'arm_check.py', 'judge', 'arm_check_lens_gates'),
                             (_AUTOCAL / 'handheld.py', '_gates', 'lens_band_gates')):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == func)
        called = {(c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, 'id', None))
                  for c in ast.walk(fn) if isinstance(c, ast.Call)}
        assert gate in called and not ({'lens_band_gates', 'arm_check_lens_gates'} - {gate}) & called, (path.name, func)
    tree = ast.parse((_AUTOCAL / 'arm_check.py').read_text(encoding='utf-8'))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'arm_check_lens_band')
    assert 'LENS_BAND' in {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}


def test_every_lens_band_key_is_read():
    assert {key for _gate, key in ac.LENS_BAND_GATES} == set(sf.LENS_BAND)
    assert set(ac.lens_band_gates(*RIG_LENSES['R1'])) == {g for g, _ in ac.LENS_BAND_GATES}
    # the arm check: every key but k2 (no k2 range, D-M3), each widened by a positive guard of both arms
    assert {key for _gate, key in ac.ARM_CHECK_LENS_GATES} == set(sf.LENS_BAND) - {'k2'}
    assert ac.LENS_GATE_KEYS == tuple(g for g, _ in ac.ARM_CHECK_LENS_GATES) + ('lens_field',)
    for kind in KINDS:
        assert set(ac.ARM_CHECK_LENS_GUARD[kind]) == set(sf.LENS_BAND) - {'k2'}
        assert all(v > 0 for v in ac.ARM_CHECK_LENS_GUARD[kind].values())
        band = ac.arm_check_lens_band(kind)
        for key, (lo, hi) in band.items():
            g = ac.ARM_CHECK_LENS_GUARD[kind][key]
            assert (lo, hi) == (sf.LENS_BAND[key][0] - g, sf.LENS_BAND[key][1] + g)


def test_the_arm_check_guard_is_the_measured_estimation_error():
    """D-M3's sizing rule: each guard is at least the larger of 2 x p99 and the maximum of the arm check's own
    |solved - true| over default kits of both production populations (box- and rig-centred, seed 101), as measured in
    test/proofs_2_41_13/out/m3_lens_errors_before_s101.json; and the held-out seed 103 stays inside it."""
    import json
    out = Path(__file__).resolve().parent / 'proofs_2_41_13' / 'out'
    for tag in ('m3_lens_errors_before_s101', 'm3_lens_refusals_before_s103'):
        summary = json.loads((out / f'{tag}.json').read_text(encoding='utf-8'))['summary']
        for kind in KINDS:
            for pop in ('production', 'rig_centred'):
                err = summary[f'{kind}_{pop}']['estimation_error']
                for key, g in ac.ARM_CHECK_LENS_GUARD[kind].items():
                    need = max(2 * err[key]['p99'], err[key]['max']) if tag.endswith('s101') else err[key]['max']
                    assert g >= need, (tag, kind, pop, key, g, need)


@pytest.mark.parametrize('name', sorted(RIG_LENSES))
def test_the_rig_lenses_pass_the_lens_gates(name):
    assert all(ac.lens_band_gates(*RIG_LENSES[name]).values()), (name, ac.lens_band_gates(*RIG_LENSES[name]))


_EDGE_ORDER = ('f_px', 'aspect', 'cx_px', 'cy_px', 'k1', 'k2')      # lens_band_gates' argument order


@pytest.mark.parametrize('key', _EDGE_ORDER)
@pytest.mark.parametrize('side', ('lo', 'hi'))
def test_each_band_edge_refuses_just_outside(key, side):
    """The 12 edges: a lens at the nominal with ONE parameter just outside its range is refused by exactly that
    parameter's gate; the same parameter ON the edge passes."""
    nom = sf.LENS_NOMINAL
    base = dict(zip(_EDGE_ORDER, (nom['f_px'], nom['aspect'], nom['cx'], nom['cy'], nom['k1'], nom['k2'])))
    lo, hi = sf.LENS_BAND[key]
    edge = lo if side == 'lo' else hi
    step = 1e-6 * max(1.0, abs(edge))
    gate = dict((k, g) for g, k in ac.LENS_BAND_GATES)[key]
    on = ac.lens_band_gates(*(dict(base, **{key: edge})[k] for k in _EDGE_ORDER))
    assert all(on.values()), (key, side, on)
    out = ac.lens_band_gates(*(dict(base, **{key: edge - step if side == 'lo' else edge + step})[k]
                               for k in _EDGE_ORDER))
    assert [g for g, ok in out.items() if not ok] == [gate], (key, side, out)


def test_a_non_finite_lens_value_fails_its_gate():
    nom = sf.LENS_NOMINAL
    for bad in (math.nan, math.inf, -math.inf):
        g = ac.lens_band_gates(bad, nom['aspect'], nom['cx'], nom['cy'], nom['k1'], nom['k2'])
        assert g['lens_f'] is False and all(v for k, v in g.items() if k != 'lens_f')


@pytest.mark.parametrize('kind', KINDS)
def test_an_arm_check_lens_outside_the_band_is_refused_with_the_lens_sentence(kind):
    """The gate inside the arm check: a quiet kit whose TRUE lens sits 20 px beyond the arm check's guarded cx
    (LENS_BAND + ARM_CHECK_LENS_GUARD) is solved there and refused as ``lens``."""
    kit, rng = _kit(kind)
    hi = ac.arm_check_lens_band(kind)['cx_px'][1]
    kit.cam.cx = hi + 20.0
    r = _run(kind, kit, rng)
    assert not r.ok and r.code == 'lens' and r.message_de == t.GATE_LENS_DE
    assert r.details['p'][ac.I_CX] > hi


@pytest.mark.parametrize('kind', KINDS)
def test_an_arm_check_accepts_a_solve_inside_its_guard_band(kind):
    """2.41.14 fix round 2 (D-M3): the arm check accepts a solved lens outside the strict LENS_BAND but inside its
    guard band — what its own estimation error can do to an in-band camera. Here the TRUE cx sits 10 px beyond the
    strict band (a camera the production check P6 would have kept out): the arm check passes it, its solved cx beyond
    LENS_BAND, inside the guarded band."""
    kit, rng = _kit(kind)
    kit.cam.cx = sf.LENS_BAND['cx_px'][1] + 10.0
    r = _run(kind, kit, rng)
    assert r.ok, r.code
    cx = r.details['p'][ac.I_CX]
    assert sf.LENS_BAND['cx_px'][1] < cx <= ac.arm_check_lens_band(kind)['cx_px'][1]


@pytest.mark.parametrize('kind,margin', (('v1', 31.37), ('omx', 85.98)))
def test_the_zone_in_the_window_of_the_contract_camera(kind, margin):
    """2.41.14 (WP-R3): the smallest margin (outside-frame px) of the printed zone at a cube's top, seen by the
    contract camera with the nominal lens through the 1440x1080 window at (300, 0): V1 31.4 px (its far edge at the
    top of the picture), OMX 86.0 px."""
    R, t = mc.contract_camera(chain.BASE_AXIS_X[kind])
    nom = sf.LENS_NOMINAL
    kb = (nom['f_px'], nom['aspect'], nom['cx'], nom['cy'], nom['k1'], nom['k2'])
    assert ac.zone_in_window(R, t, kb, kind) == pytest.approx(margin, abs=0.01)


def test_a_camera_turned_up_at_the_band_corner_loses_the_v1_zone_edge():
    """A lens at the band's long, low corner (f 1295, cy 505, k1 -0.06) with the camera turned 1 deg up leaves the
    V1's far zone edge outside the window (-2.8 px); turned 1 deg down it keeps 11.5 px. A record's camera
    (``camera_of_record``) judges as the camera it was made from."""
    kit = S.sample_kit('v1', np.random.default_rng([3, 0]), QUIET)
    kit.cam.f, kit.cam.cy, kit.cam.k1 = 1295.0, 505.0, -0.06
    margins = {}
    for deg in (1.0, -1.0):
        cam = kit.cam.moved(dR=chain.rodrigues(np.array([1.0, 0.0, 0.0]) * math.radians(deg)))
        margins[deg] = ac.zone_in_window(cam.R, cam.t, (cam.f, cam.a, cam.cx, cam.cy, cam.k1, cam.k2), 'v1')
        rec = S.ideal_calibration(kit, cam)
        assert ac.zone_in_window(*ac.camera_of_record(rec, 'v1'), 'v1') == pytest.approx(margins[deg], abs=0.02)
    assert margins[1.0] == pytest.approx(-2.83, abs=0.05) and margins[-1.0] == pytest.approx(11.52, abs=0.05)


@pytest.mark.parametrize('population', S.LENS_POPULATIONS)
def test_the_simulator_draws_only_lenses_of_the_band(population):
    """BUILD-SPEC-2.41.13 WP-L acceptance: autocal_sim's populations never draw a lens outside LENS_BAND (10 000
    draws each), and the production one is centred on LENS_NOMINAL."""
    rl = np.random.default_rng([2026, 12, 20])
    lenses = np.array([S.draw_lens(population, rl) for _ in range(10000)])
    for i, key in enumerate(_EDGE_ORDER):
        lo, hi = sf.LENS_BAND[key]
        assert lo <= lenses[:, i].min() and lenses[:, i].max() <= hi, key
    assert all(S.in_lens_band(*row) for row in lenses[:500])
    if population == 'production':
        assert abs(np.median(lenses[:, 0]) - sf.LENS_NOMINAL['f_px']) < 5.0
        assert abs(np.median(lenses[:, 2]) - sf.LENS_NOMINAL['cx']) < 2.0


def test_the_simulators_kits_keep_their_draws_whatever_the_lens_population():
    """2.41.14: the lens comes from the kit's sub-stream, so a kit is the same kit (mount, mat, tilts, tower) in
    every population; only its lens differs."""
    a = S.sample_kit('v1', np.random.default_rng([7, 3]), replace(S.Options(), lens_population='production'))
    b = S.sample_kit('v1', np.random.default_rng([7, 3]), replace(S.Options(), lens_population='band_uniform'))
    np.testing.assert_array_equal(a.mount, b.mount)
    np.testing.assert_array_equal(a.tilts, b.tilts)
    np.testing.assert_array_equal(a.fixture_w, b.fixture_w)
    assert a.mat['dpsi'] == b.mat['dpsi'] and (a.cam.p1, a.cam.p2) == (b.cam.p1, b.cam.p2)
    assert a.cam.f != b.cam.f


# ── the field the software unprojects ────────────────────────────────────────
def _field_angle(kind, X):
    R, t = mc.contract_camera(chain.BASE_AXIS_X[kind])
    Xc = np.asarray(X, dtype=np.float64).reshape(-1, 3) @ R.T + t
    return np.arctan2(np.hypot(Xc[:, 0], Xc[:, 1]), Xc[:, 2])


@pytest.mark.parametrize('kind', KINDS)
def test_every_point_unprojected_on_purpose_lies_inside_the_lens_gate_s_field(kind):
    """Field-tag and fixture-tag corners, the zone at 0 … 0.10 m, the target's
    corners in the 20 arm-check poses: within ``LENS_FIELD_MIN_RAD / 1.1`` of
    the contract camera's axis (probe P-R19 at the revision-1 lens: largest
    0.692 rad). At placement B the V1's target at pose AC12 read 0.734 rad;
    D84 moved AC12 inward (joint 3 by −5°): now 0.695 rad, the V1's largest
    (field tags 0.620, zone 0.612, fixture 0.429); the OMX's largest is its
    target at AC20, 0.591 rad."""
    spec = sf.ARMS[kind]
    ax = chain.BASE_AXIS_X[kind]
    field = mc.field_model_corners(spec, sorted(spec['mat_tags_f'])).reshape(-1, 3) + (ax, 0.0, sf.MAT_THICKNESS_M)
    fixture = np.hstack([np.asarray(sf.fixture_corners_w(ax)), np.full((8, 1), sf.FIXTURE_TAG_Z_M)])
    zone = []
    for r in np.linspace(spec['zone_inner_m'], spec['zone_outer_m'], 12):
        for az in np.radians(np.linspace(*spec['zone_sector_deg'], 35)):
            if sf.in_zone(spec, r * math.cos(az), r * math.sin(az)):
                for z in (0.0, 0.05, 0.10):
                    zone.append((ax + r * math.cos(az), r * math.sin(az), z))
    model = ac._Nominal(kind)
    p = np.zeros(ac.N_PARAMS)
    p[ac.I_SCALE], p[ac.I_HEIGHT] = 1.0, sf.MAT_THICKNESS_M
    target = model.target_points_w(p, np.asarray(spec['arm_check_poses_rad']))
    worst = {name: float(_field_angle(kind, X).max())
             for name, X in (('field', field), ('fixture', fixture), ('zone', np.array(zone)), ('target', target))}
    assert max(worst.values()) < LENS_FIELD_MIN_RAD / 1.1, worst


# ── purity ───────────────────────────────────────────────────────────────────
_PKG = Path(__file__).resolve().parents[1] / 'physical_ai_server' / 'workflow' / 'autocal'
_ALLOWED = {
    'physical_ai_server.workflow.ik_solver', 'physical_ai_server.workflow.v1_ik',
    'physical_ai_server.workflow.scene_fixture',
    'physical_ai_server.utils.platform_compat',      # standard library alone: how Windows is asked for a file (native C4-11a)
}


def test_autocal_imports_only_numpy_the_stdlib_and_the_two_solvers_constants():
    """``scene_fixture`` (the stdlib-only contract the gates are written in) and the
    package's own modules besides; never ROS, OpenCV or the node."""
    stdlib = set(sys.stdlib_module_names)
    for path in sorted(_PKG.glob('*.py')):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ''
                names = [base + '.' + a.name if base in ('physical_ai_server.workflow', 'physical_ai_server.utils') else base
                         for a in node.names]
            for name in names:
                top = name.split('.')[0]
                ok = (top in stdlib or top == 'numpy' or name in _ALLOWED
                      or name.startswith('physical_ai_server.workflow.autocal'))
                assert ok, (path.name, name)
