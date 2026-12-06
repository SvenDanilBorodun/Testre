#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The hand-held lens calibration with the Kamera-Tafel (release 2.41.4; spec 40 S4, decision D9's fallback):
the board and the plate fallback, the hand-friendly automatic photo and its own check, the guided set (corners
in every area, near and far, four tilts) and its hints, the ragged solve with the board's bow and print
anisotropy (a uniform print scale is unobservable), the result file, the service step with its live picture,
and the arm check and the skip that consume the lens.

The looks are synthetic and corner-level (``handheld_sim``): the board's 96 corners seen by a known
Kannala–Brandt camera, each tag's four corners rolled by one place (A14), the production detector's per-corner
error (0.2 px rms, measured on rendered boards in ``test_autocal_handheld_board.py``). The rendered images and the
real detector are that file's.
"""

from __future__ import annotations

import ast
import json
import math
import os
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import numpy as np
import pytest

import autocal_sim as S
import handheld_sim as HS
from physical_ai_server.workflow import scene_fixture as SF
from physical_ai_server.workflow.autocal import arm_check as AC
from physical_ai_server.workflow.autocal import handheld as HH
from physical_ai_server.workflow.autocal import service as SV
from physical_ai_server.workflow.autocal import tags as TG
from physical_ai_server.workflow.autocal import texts_de as T
from physical_ai_server.workflow.autocal.camera_model import KB
from test_autocal_service import _NODE_SRC, CAMERA_STATE, KINDS, _Camera, _Env, _stored, _StubNode

W, H = 1920, 1080
CAM_ID = CAMERA_STATE['profile_id']       # the streaming camera's id, the one _result_file's lens was made under
LENS = HS.Lens(1100.0, 1.0, 975.0, 528.0, 0.06, -0.08)        # f 6 % above nominal, k well away from 0
NOISE = HS.DETECTOR_PX
BOARD_IDS = SF.handheld_board_ids()
LOOK_S = 0.2                              # a capture rate of 5 Hz


def _board_points(board=None):
    return (board or HS.Board()).points()


def look(pose, rng, *, lens=LENS, board=None, noise=NOISE, hide=(), shift=(0.0, 0.0)):
    """One look of the board at ``pose`` (``{id: (4, 2)}``, each tag rolled by one place): every tag fully in the
    image and not in ``hide``."""
    R, t = pose
    uv = lens.project(np.einsum('ij,nj->ni', R, _board_points(board)) + t) + rng.normal(0.0, noise, (96, 2))
    uv = uv + np.asarray(shift, dtype=np.float64)
    out = {}
    for k, tid in enumerate(BOARD_IDS):
        c = uv[4 * k:4 * k + 4]
        if tid in hide or c[:, 0].min() < 0 or c[:, 1].min() < 0 or c[:, 0].max() > W - 1 or c[:, 1].max() > H - 1:
            continue
        out[tid] = np.roll(c, 1, axis=0)
    return out


def plate_look(pose, rng, kind, *, lens=LENS, noise=NOISE, ids=None):
    R, t = pose
    uv = lens.project(np.einsum('ij,nj->ni', R, AC.target_model(kind)[1]) + t) + rng.normal(0.0, noise, (36, 2))
    ids = SF.ARMS[kind]['target_tag_ids'] if ids is None else ids
    return {tid: np.roll(uv[4 * k:4 * k + 4], 1, axis=0) for k, tid in enumerate(ids) if tid is not None}


def hold(capture, pose, rng, looks=4, t0=0.0, **kw):
    """The board held perfectly still for ``looks`` looks ``LOOK_S`` apart; the last answer of ``offer``."""
    got = None
    for k in range(looks):
        got = capture.offer(look(pose, rng, **kw), t0 + k * LOOK_S)
    return got


def answer(need, rng, lens=LENS):
    """A pose that answers the robot's need the way the scripted student of handheld_sim does."""
    d = rng.uniform(0.33, 0.45)
    u, v = W / 2 + rng.normal(0, 150), H / 2 + rng.normal(0, 90)
    if need is not None and need['kind'] == 'area':
        c, r = need['area']
        return HS.facing(lens, (c + rng.uniform(0.35, 0.65)) * W / 4, (r + rng.uniform(0.35, 0.65)) * H / 3, d,
                         spin_deg=rng.normal(0, 8))
    if need is not None and need['kind'] == 'tilt':
        return HS.facing(lens, u, v, d, edge=need['edge'], tilt_deg=rng.uniform(30, 40), spin_deg=rng.normal(0, 8))
    if need is not None and need['kind'] == 'near':
        return HS.facing(lens, u, v, rng.uniform(0.26, 0.31))
    if need is not None and need['kind'] == 'far':
        return HS.facing(lens, u, v, rng.uniform(0.50, 0.56))
    return HS.facing(lens, u, v, d, edge=str(rng.choice(HH.TILT_EDGES)), tilt_deg=rng.uniform(15, 30))


def guided(capture, rng, *, lens=LENS, board=None, limit=60):
    """A student who answers every need with a still board until the set is complete (at most ``limit`` poses)."""
    t = 0.0
    for _ in range(limit):
        if capture.finished:
            return capture
        hold(capture, answer(capture.next_need(), rng, lens), rng, t0=t, lens=lens, board=board)
        t += 10.0
    raise AssertionError(f'the guided set did not complete: {capture.needs()}')


def guided_photos(seed=1, **kw):
    return guided(HH.Capture('v1'), np.random.default_rng(seed), **kw).photos


# ══════════════════════════════════════════════════════════════════════════
# the board and what a look shows
# ══════════════════════════════════════════════════════════════════════════

def test_the_board_is_six_by_four_tags_540_to_563_row_major():
    assert SF.HANDHELD_BOARD == {'first_id': 540, 'cols': 6, 'rows': 4, 'tag_size_m': 0.030, 'pitch_m': 0.040,
                                 'page_mm': (297.0, 210.0)}
    assert BOARD_IDS == tuple(range(540, 564))
    pairs = SF.handheld_board_tag_corners()
    assert [tid for tid, _c in pairs] == list(range(540, 564))
    centres = {tid: np.mean(np.asarray(c), axis=0) for tid, c in pairs}
    assert np.allclose(centres[540], (0.060, 0.100)) and np.allclose(centres[563], (-0.060, -0.100))
    assert np.allclose(centres[545], (0.060, -0.100)) and np.allclose(centres[558], (-0.060, 0.100))
    edge = np.linalg.norm(np.asarray(pairs[0][1][1]) - np.asarray(pairs[0][1][0]))
    assert math.isclose(edge, 0.030)
    assert HH._BOARD_HALF == pytest.approx((0.075, 0.115))


def test_the_board_ids_are_reserved_and_belong_to_no_calibration_group():
    """A board in view never refuses a mat check or reads as an object: its ids lie in the reserved range, in no
    mat, fixture or target group, and ``tags.classify`` leaves them out for both arms."""
    used = set(SF.FIXTURE_TAGS_F)
    for spec in SF.ARMS.values():
        used |= set(spec['mat_tags_f']) | set(spec['target_tag_ids'])
    assert not used & set(BOARD_IDS)
    assert all(SF.is_reserved_tag_id(t) for t in BOARD_IDS)
    for kind in KINDS:
        groups = TG.classify(BOARD_IDS, kind)
        assert all(v == [] for v in groups.values()), groups


@pytest.mark.parametrize('kind', KINDS)
def test_a_board_in_view_changes_no_mat_check_and_is_no_object(kind):
    """The board lying on the table beside the mat (or held up) during a mat check, at a program's start or in a
    real program: the mat check answers exactly as without it, and no object catalog knows its ids."""
    from physical_ai_server.workflow.autocal import mat_check as MC
    from physical_ai_server.workflow.object_catalog import fixed_catalog
    kit = S.clean_kit(kind)
    cal = S.ideal_calibration(kit)
    rng = np.random.default_rng(39)
    board = {tid: np.array([[20.0 + 30 * k, 20.0], [40.0 + 30 * k, 20.0], [40.0 + 30 * k, 40.0],
                            [20.0 + 30 * k, 40.0]]) for k, tid in enumerate(BOARD_IDS)}
    for extra in ({}, board):
        frames = S.mat_check_frames(kit, kit.cam, kit.mat, np.random.default_rng(40), S.Options(),
                                    hidden=np.zeros(14, dtype=bool), extra_tags=extra)
        got = MC.run(frames, S.FakeStore(cal), SF.ARMS[kind], profile_id=S.PROFILE[kind], profile='tower_v1',
                     camera_streaming=True)
        assert got.ok and not got.target_seen, (bool(extra), got.code)
        if not extra:
            plain = got
    assert np.allclose(got.T_cam_to_w, plain.T_cam_to_w)
    for pid in (None, 'omx_full', 'omx_follower', 'v1_studio'):
        catalog = fixed_catalog(pid)
        assert not set(BOARD_IDS) & catalog.all_tag_ids()
        assert all(catalog.recipe_for_tag(t) is None for t in BOARD_IDS)
    del rng


def test_the_contract_hash_does_not_know_the_board():
    """The board lives below the contract block: not a contract name, so a reprint or a board change never
    invalidates a stored arm check."""
    assert 'HANDHELD_BOARD' not in SF.CONTRACT_NAMES
    assert 'HANDHELD_BOARD' not in SF.contract_values()


def test_order_corners_puts_rolled_corners_into_the_model_s_order():
    rng = np.random.default_rng(1)
    pose = HS.facing(LENS, 900, 500, 0.4, edge='top', tilt_deg=35, spin_deg=170)
    seen = look(pose, rng, noise=0.0)
    ids, points, pixels = HH.order_corners(HH.board_target(), seen)
    assert ids == BOARD_IDS
    R, t = pose
    truth = LENS.project(np.einsum('ij,nj->ni', R, points) + t)
    assert np.abs(pixels - truth).max() < 1e-9


def test_a_look_shows_the_board_from_eight_tags_and_the_plate_from_six():
    rng = np.random.default_rng(2)
    capture = HH.Capture('v1')
    pose = HS.facing(LENS, 960, 540, 0.4)
    assert hold(capture, pose, rng, hide=BOARD_IDS[8:]) == 'photo'                   # 8 board tags
    capture = HH.Capture('v1')
    assert hold(capture, pose, rng, hide=BOARD_IDS[7:]) is None                     # 7: none
    assert capture.hint(100.0) == ('partial', {})
    plate_pose = HS.facing(LENS, 900, 500, 0.3)
    for kind in KINDS:
        capture = HH.Capture(kind)
        got = [capture.offer(plate_look(plate_pose, rng, kind), k * LOOK_S) for k in range(4)]
        assert got[-1] == 'photo' and capture.photos[0].target == 'plate', kind
        other = 'omx' if kind == 'v1' else 'v1'
        capture = HH.Capture(kind)
        got = [capture.offer(plate_look(plate_pose, rng, kind, ids=SF.ARMS[other]['target_tag_ids']), k * LOOK_S)
               for k in range(4)]
        assert got == [None] * 4 and capture.photos == [], kind                     # another arm's plate: never
        capture = HH.Capture(kind)
        five = list(SF.ARMS[kind]['target_tag_ids'][:5]) + [None] * 4
        assert [capture.offer(plate_look(plate_pose, rng, kind, ids=five), k * LOOK_S) for k in range(4)] == [None] * 4


def test_with_the_board_and_the_plate_in_view_the_view_is_the_board():
    rng = np.random.default_rng(3)
    capture = HH.Capture('omx')
    pose = HS.facing(LENS, 900, 500, 0.4)
    plate = plate_look(HS.facing(LENS, 300, 300, 0.3), rng, 'omx')
    for k in range(4):
        capture.offer({**look(pose, rng), **plate}, k * LOOK_S)
    assert [p.target for p in capture.photos] == ['board']


def test_a_tag_at_the_image_border_is_left_out():
    """A tag whose corner lies within EDGE_MARGIN_PX of the border decodes with a wrong corner: it is not used."""
    rng = np.random.default_rng(4)
    pose = HS.facing(LENS, 960, 540, 0.4)
    seen = look(pose, rng, noise=0.0)
    left = min(seen, key=lambda t: seen[t][:, 0].min())
    shift = 7.0 - float(seen[left][:, 0].min())                   # its leftmost corner 7 px from the border
    capture = HH.Capture('v1')
    hold(capture, pose, rng, noise=0.0, shift=(shift, 0.0))
    assert len(capture.photos) == 1 and left not in capture.photos[0].ids
    assert left not in capture.last_tags


# ══════════════════════════════════════════════════════════════════════════
# the table plan: the spots, their poses, what the camera sees there, the match
# ══════════════════════════════════════════════════════════════════════════

_PROFILE_OF = {'v1': 'v1_studio', 'omx': 'omx_full'}
# Table 5.2 of the spec, in the student's order: (name, kind, x_m, y_m, turn_deg, lean_deg) in F.
_PINNED_SPOTS = (
    ('P1', 'flat', 0.10, -0.25, 0.0, 90.0),
    ('P2', 'stand', 0.05, -0.25, 0.0, 30.0),
    ('P3', 'stand', 0.05, -0.30, 40.0, 30.0),
    ('P4', 'stand', 0.15, -0.30, -40.0, 50.0),
    ('P5', 'flat', 0.10, 0.35, 0.0, 90.0),
    ('P6', 'stand', 0.05, 0.25, -40.0, 30.0),
    ('P7', 'stand', 0.05, 0.20, 40.0, 30.0),
    ('P8', 'stand', 0.20, 0.25, 0.0, 50.0),
)
_PINNED_RESERVES = (
    ('R1', 'stand', 0.10, -0.20, 0.0, 50.0),
    ('R2', 'stand', 0.05, 0.25, 0.0, 30.0),
    ('R3', 'stand', 0.05, 0.30, 40.0, 50.0),
    ('R4', 'stand', 0.20, 0.25, -40.0, 50.0),
)
def _all_spots():
    return tuple(HH.SPOTS) + tuple(HH.RESERVE_SPOTS)


def _home(kind):
    from physical_ai_server import robot_profiles as RP
    return tuple(RP.ROBOT_PROFILES[_PROFILE_OF[kind]].home_joints_rad)


def _observe(kind):
    return tuple(SF.ARMS[kind]['observe_joints_rad'])


def _sheet_samples_f(spot, n=(7, 9)):
    """The 7 × 9 sample points of the whole sheet in F."""
    R, c = HH.spot_pose(spot, 0.0)
    hx, hy = HH.SHEET_HALF_M
    return np.array([c + R[:, 0] * a + R[:, 1] * b for a in np.linspace(-hx, hx, n[0])
                     for b in np.linspace(-hy, hy, n[1])])


def _wrap_deg(a):
    return (a + 180.0) % 360.0 - 180.0


def test_the_spots_are_pinned():
    assert [tuple(s) for s in HH.SPOTS] == list(_PINNED_SPOTS)
    assert [tuple(s) for s in HH.RESERVE_SPOTS] == list(_PINNED_RESERVES)
    names = [s.name for s in _all_spots()]
    assert len(names) == len(set(names)) == 12
    assert HH.SPOTS_BY_NAME == {s.name: s for s in _all_spots()}
    width_mm, height_mm = SF.HANDHELD_BOARD['page_mm']
    assert HH.SHEET_HALF_M == (height_mm / 2000.0, width_mm / 2000.0)
    assert HH.Spot('X', 'flat', 0.1, 0.2) == ('X', 'flat', 0.1, 0.2, 0.0, 90.0)


@pytest.mark.parametrize('kind', KINDS)
def test_the_spot_poses(kind):
    """A flat board: printed side up, its top toward −x (readable for a student in front), its centre at the spot.
    A standing board: the foot's middle on the table at the spot, the whole bottom edge on the table, the printed
    side's normal ``lean_deg`` above the table, facing the camera's foot turned by ``turn_deg``, leaning back AWAY
    from the camera; R orthonormal and right-handed. In W (the arm's base axis offset) for both arms."""
    from physical_ai_server.workflow.autocal import chain as CH
    ax = CH.BASE_AXIS_X[kind]
    hx, hy = HH.SHEET_HALF_M
    for s in _all_spots():
        R, c = HH.spot_pose(s, ax)
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-12) and np.linalg.det(R) == pytest.approx(1.0, abs=1e-12)
        corners = {name: c + R[:, 0] * a + R[:, 1] * b for name, (a, b) in
                   (('tl', (hx, hy)), ('tr', (hx, -hy)), ('br', (-hx, -hy)), ('bl', (-hx, hy)))}
        if s.kind == 'flat':
            assert np.allclose(R[:, 2], (0.0, 0.0, 1.0)) and np.allclose(R[:, 0], (-1.0, 0.0, 0.0)), s.name
            assert np.allclose(c, (s.x_m + ax, s.y_m, 0.0), atol=1e-12)
            assert HH.spot_facing_deg(s) is None
            order = ('tl', 'tr', 'br', 'bl')
        else:
            mid = c - R[:, 0] * hx
            assert np.allclose(mid, (s.x_m + ax, s.y_m, 0.0), atol=1e-12), s.name
            assert abs(corners['bl'][2]) < 1e-12 and abs(corners['br'][2]) < 1e-12        # the foot on the table
            assert math.degrees(math.asin(R[2, 2])) == pytest.approx(s.lean_deg, abs=1e-9)
            facing = math.degrees(math.atan2(R[1, 2], R[0, 2]))
            foot_az = math.degrees(math.atan2(SF.LENS_F[1] - s.y_m, SF.LENS_F[0] - s.x_m))
            assert _wrap_deg(facing - foot_az - s.turn_deg) == pytest.approx(0.0, abs=1e-9), s.name
            assert HH.spot_facing_deg(s) == pytest.approx(facing, abs=1e-9)
            assert R[2, 0] > 0.0 and R[0, 0] * R[0, 2] + R[1, 0] * R[1, 2] < 0.0          # top up, leaning back
            order = ('bl', 'br', 'tr', 'tl')
        fp = HH.spot_footprint_f(s)
        assert fp.shape == (4, 2)
        want = np.array([corners[k][:2] - (ax, 0.0) for k in order])
        assert np.allclose(fp, want, atol=1e-12), s.name


@pytest.mark.parametrize('kind', KINDS)
def test_every_spot_shows_all_24_tags_at_home_for_both_arms(kind):
    for s in _all_spots():
        assert HH.spot_seen_tags(s, kind, _home(kind), margin_px=30.0) == 24, s.name


# The measured table (spec 5.3, the probes' exact rule, 30 px margin): 24 everywhere but P2 on the V1.
_OBSERVE_SEEN = {('v1', 'P2'): 20}


@pytest.mark.parametrize('kind', KINDS)
def test_every_spot_shows_twenty_tags_at_the_observation_pose(kind):
    seen = {s.name: HH.spot_seen_tags(s, kind, _observe(kind), margin_px=30.0) for s in _all_spots()}
    assert seen == {s.name: _OBSERVE_SEEN.get((kind, s.name), 24) for s in _all_spots()}
    assert min(seen.values()) >= HH.SPOT_MIN_TAGS
    # P2 sits on SPOT_MIN_TAGS at 30 px: with the production margin it must stay usable, no reserve taken
    assert HH.spot_seen_tags(HH.SPOTS_BY_NAME['P2'], kind, _observe(kind)) >= HH.SPOT_MIN_TAGS
    assert HH.active_plan(kind, _observe(kind)) == HH.SPOTS
    assert HH.active_plan(kind, _home(kind)) == HH.SPOTS


@pytest.mark.parametrize('kind', KINDS)
def test_every_spot_keeps_clear_of_the_tower_the_base_and_the_arm(kind):
    for s in _all_spots():
        samples = _sheet_samples_f(s)
        for name, centre, rows, half in SF.TOWER_OBB_F:
            local = (samples - np.asarray(centre)) @ np.asarray(rows)     # the box's columns are its axes in F
            inside = np.all(np.abs(local) <= np.asarray(half) + 0.02, axis=1)
            assert not inside.any(), (s.name, name)
        r = np.hypot(samples[:, 0], samples[:, 1])
        assert not np.any((samples[:, 2] < 0.12) & (r < 0.10)), s.name                # the base: no margin
        for q in (_home(kind), _observe(kind)):
            assert HH.spot_arm_clearance_m(s, kind, q) >= HH.SPOT_ARM_CLEAR_M, (s.name, q)
    assert HH.spot_arm_clearance_m(HH.SPOTS[0], kind, None) == math.inf


def test_every_sheet_stays_within_50_cm_beside_the_robot():
    """D6: every sheet corner within 50 cm beside the robot's centre line, 30 cm behind it, 50 cm in front."""
    for s in _all_spots():
        fp = HH.spot_footprint_f(s)
        assert fp[:, 0].min() >= -0.30 and fp[:, 0].max() <= 0.50 and np.abs(fp[:, 1]).max() <= 0.50, s.name


# f.x − d.x of every turned spot (spec 5.2, measured): its sign says „nach hinten" (< 0) or „zum Roboter" (> 0).
_TURN_FX_MINUS_DX = {'P3': -0.52, 'P4': 0.67, 'P6': -0.29, 'P7': 0.55, 'R3': 0.65, 'R4': -0.08}


def test_the_labels_say_what_the_spot_is():
    labels = T.HANDHELD_SPOT_LABELS_DE
    assert set(labels) == {s.name for s in _all_spots()}
    for s in _all_spots():
        if s.kind == 'flat':
            want = 'Flach, neben dem Roboter ' + ('auf der Seite ohne Turm' if s.y_m < 0 else 'auf der Turm-Seite')
        else:
            side = 'Seite ohne Turm' if s.y_m < 0 else 'Turm-Seite'
            if s.turn_deg == 0.0:
                turn = 'Marker zur Kamera'
            else:
                d = np.array([SF.LENS_F[0] - s.x_m, SF.LENS_F[1] - s.y_m])
                d /= np.linalg.norm(d)
                f = math.radians(HH.spot_facing_deg(s))
                fx_dx = math.cos(f) - d[0]
                assert fx_dx == pytest.approx(_TURN_FX_MINUS_DX[s.name], abs=0.01), s.name
                turn = 'etwas nach hinten gedreht' if fx_dx < 0 else 'etwas zum Roboter gedreht'
            lean = 'steil' if s.lean_deg < 45 else 'weit zurückgelehnt'
            want = f'Stehend, {side}: {turn}, {lean}'
        assert labels[s.name] == want, s.name


def _rot(axis, deg):
    from physical_ai_server.workflow.autocal import chain as CH
    a = np.asarray(axis, dtype=np.float64)
    return CH.rodrigues(a / np.linalg.norm(a) * math.radians(deg))


def _contract_look(spot, kind, R_c, t_c, *, scale=1.0):
    """The board's tags as the contract camera with the nominal lens sees them at the camera-frame pose
    ``(R_c, t_c)``, printed at ``scale``: noise-free, every tag fully in the image."""
    P = HS.Board(sx=scale, sy=scale).points()
    uv = KB(*HH._LENS0).project(np.einsum('ij,nj->ni', R_c, P) + t_c)
    out = {}
    for k, tid in enumerate(BOARD_IDS):
        c = uv[4 * k:4 * k + 4]
        if np.all(np.isfinite(c)) and c[:, 0].min() > 0 and c[:, 1].min() > 0 and c[:, 0].max() < W - 1 \
                and c[:, 1].max() < H - 1:
            out[tid] = np.roll(c, 1, axis=0)
    return out


def _detected_match(spot, kind, R_c, t_c, **kw):
    seen = _contract_look(spot, kind, R_c, t_c, **kw)
    assert len(seen) >= HH.BOARD_MIN_TAGS, (spot.name, len(seen))
    target = HH.board_target()
    _ids, points, pixels = HH.order_corners(target, seen)
    R_det, t_det = HH._homography_pose(points, pixels, HH._LENS0, target.pitch_m)
    return HH.spot_match(spot, kind, R_det, t_det)


@pytest.mark.parametrize('kind', KINDS)
def test_a_board_within_the_tolerances_matches_and_outside_does_not(kind):
    """Synthetic detections from the contract camera (the nominal lens): the board's centre ray turned off the
    spot's by 4.9° matches, by 5.1° not; its normal turned by 14.9° matches, by 15.1° not; up to twice the
    tolerances is ``close``; a flat board at any spin matches (only its normal is judged)."""
    for s in (HH.SPOTS_BY_NAME['P1'], HH.SPOTS_BY_NAME['P3'], HH.SPOTS_BY_NAME['P8']):
        R_p, t_p = HH.spot_in_camera(s, kind)
        side = np.cross(t_p, R_p[:, 2])                       # ⟂ the ray and the normal
        assert _detected_match(s, kind, R_p, t_p) == pytest.approx((0.0, 0.0), abs=1e-6)
        for deg, want in ((4.9, 'in_place'), (5.1, 'close'), (9.9, 'close'), (10.1, 'off')):
            ray, normal = _detected_match(s, kind, R_p, _rot(side, deg) @ t_p)
            assert ray == pytest.approx(deg, abs=1e-4) and normal == pytest.approx(0.0, abs=1e-4)
            assert HH.match_state(ray, normal) == want, (s.name, deg)
        for deg, want in ((14.9, 'in_place'), (15.1, 'close'), (29.9, 'close'), (30.1, 'off')):
            ray, normal = _detected_match(s, kind, _rot(side, deg) @ R_p, t_p)
            assert normal == pytest.approx(deg, abs=1e-4) and ray == pytest.approx(0.0, abs=1e-4)
            assert HH.match_state(ray, normal) == want, (s.name, deg)
    flat = HH.SPOTS_BY_NAME['P5']
    R_p, t_p = HH.spot_in_camera(flat, kind)
    for spin in (37.0, 90.0, 180.0, -123.0):
        got = _detected_match(flat, kind, R_p @ _rot((0.0, 0.0, 1.0), spin), t_p)
        assert HH.match_state(*got) == 'in_place' and max(got) < 1e-4, (spin, got)
    assert HH.match_state(5.0, 15.0) == 'in_place' and HH.match_state(10.0, 30.0) == 'close'
    assert HH.match_state(float('nan'), 0.0) == 'off'


@pytest.mark.parametrize('scale', [0.85, 1.15])
def test_the_match_does_not_see_the_print_size(scale):
    """A board printed smaller or larger, lying exactly at the spot: the homography pose under the nominal model
    is the sheet's centre further or nearer along the SAME ray, the normal the same — ``in_place``."""
    for kind in KINDS:
        for s in _all_spots():
            R_p, t_p = HH.spot_in_camera(s, kind)
            ray, normal = _detected_match(s, kind, R_p, t_p, scale=scale)
            assert HH.match_state(ray, normal) == 'in_place' and max(ray, normal) < 1e-4, (kind, s.name)


def _limits(kind):
    from physical_ai_server.workflow import ik_solver, v1_ik
    return (v1_ik.V1IKSolver() if kind == "v1" else ik_solver.IKSolver()).joint_limits


def _one_hidden_spot(kind, side):
    """A joint vector inside the joint limits for which exactly one primary spot is unusable, on ``side`` (the
    sign of its y), with that spot (a deterministic grid)."""
    lim = _limits(kind)
    grid = [np.linspace(lo, hi, n) for (lo, hi), n in zip(lim[:4], (13, 7, 7, 5))]
    for q1 in grid[0]:
        for q2 in grid[1]:
            for q3 in grid[2]:
                for q4 in grid[3]:
                    q = (float(q1), float(q2), float(q3), float(q4), 0.0)
                    bad = [s for s in HH.SPOTS
                           if HH.spot_seen_tags(s, kind, q) < HH.SPOT_MIN_TAGS
                           or HH.spot_arm_clearance_m(s, kind, q) < HH.SPOT_ARM_CLEAR_M]
                    if len(bad) == 1 and np.sign(bad[0].y_m) == side:
                        return q, bad[0]
    raise AssertionError('no joint vector hides exactly one spot')


@pytest.mark.parametrize('side', [-1, 1])
@pytest.mark.parametrize('kind', KINDS)
def test_the_plan_takes_a_reserve_for_a_spot_the_arm_hides(kind, side):
    """The arm swung over one spot: the first usable reserve on that spot's side takes its place (on the tower
    side that is not the first reserve of the list, so the side is what decides)."""
    assert HH.active_plan(kind, None) == HH.SPOTS
    q, hidden = _one_hidden_spot(kind, side)

    def usable(s):
        return (HH.spot_seen_tags(s, kind, q) >= HH.SPOT_MIN_TAGS
                and HH.spot_arm_clearance_m(s, kind, q) >= HH.SPOT_ARM_CLEAR_M)
    same = [r for r in HH.RESERVE_SPOTS if (r.y_m < 0) == (hidden.y_m < 0) and usable(r)]
    either = [r for r in HH.RESERVE_SPOTS if usable(r)]
    want = (same or either)[0] if (same or either) else None
    plan = HH.active_plan(kind, q)
    expected = tuple((want if s == hidden else s) for s in HH.SPOTS if s != hidden or want is not None)
    assert plan == expected, (q, hidden.name, [s.name for s in plan])
    assert hidden not in plan and want in plan and np.sign(want.y_m) == side
    assert HH.plan_with_reserves(kind, q) == (plan, tuple(r for r in either if r not in plan))


def _named_photo(spot):
    return HH.Photo('board', (), np.zeros((0, 3)), np.zeros((0, 2)), 0.1, np.eye(3), np.zeros(3), 0.0, None, 0.5,
                    (0.0, 0.0), {}, (), spot=spot)


def test_enough_needs_six_photos_four_of_them_standing():
    stand = ['P2', 'P3', 'P4', 'P6', 'P7', 'P8']
    assert HH.enough([_named_photo(n) for n in ['P1', 'P5'] + stand[:4]])
    assert not HH.enough([_named_photo(n) for n in ['P1', 'P5', 'P1'] + stand[:3]])
    assert not HH.enough([_named_photo(n) for n in stand[:5]])
    assert HH.enough([_named_photo(n) for n in stand])
    assert HH.enough([_named_photo('') for _ in range(6)])              # a spot-less photo counts as standing
    assert not HH.enough([])
    assert (HH.MIN_PHOTOS, HH.MIN_STAND_PHOTOS) == (6, 4)


# ══════════════════════════════════════════════════════════════════════════
# the photo: steady, checked on its own, new
# ══════════════════════════════════════════════════════════════════════════

# Every number the step chooses, pinned against a LITERAL (test_constant_pins reads this table's shape).
_SHIPPED_NUMBERS = (
    ('STEADY_S', 0.5), ('STEADY_LOOKS', 3), ('STEADY_PX_S', 50.0),
    ('BOARD_MIN_TAGS', 8), ('PLATE_MIN_TAGS', 6), ('EDGE_MARGIN_PX', 8.0),
    ('TAG_DROP_PX', 1.0), ('MAX_TAG_DROPS', 3), ('PHOTO_RMS_MAX_PX', 0.5),
    ('NEW_MOVE_PX', 120.0), ('NEW_TILT_DEG', 10.0), ('NEW_DISTANCE_FRAC', 0.2),
    ('PHOTOS_REQUIRED', 15), ('PHOTOS_MAX', 40),
    ('GRID_COLS', 4), ('GRID_ROWS', 3), ('AREA_MIN_CORNERS', 16),
    ('TILT_MIN_DEG', 20.0), ('TILT_PHOTOS', 1),
    ('NEAR_MAX_M', 0.35), ('FAR_MIN_M', 0.45), ('DISTANCE_PHOTOS', 2), ('HINT_EVENT_S', 1.5),
    ('RMS_MAX_PX', 0.5), ('VIEW_DROP_FACTOR', 2.0), ('VIEW_DROP_MIN_PX', 0.35), ('MAX_VIEW_DROPS', 3),
    ('MAX_RESUMES', 2),
    ('BOW_MAX_M', 0.008), ('QUALITY_VERY_GOOD_PX', 0.25), ('QUALITY_GOOD_PX', 0.35),
    ('FORMAT_VERSION', 1),
    # the table plan
    ('SPOT_RAY_TOL_DEG', 5.0), ('SPOT_NORMAL_TOL_DEG', 15.0), ('SPOT_CLOSE_FACTOR', 2.0), ('SPOT_MIN_TAGS', 20),
    ('SPOT_ARM_CLEAR_M', 0.03), ('ARM_LINK_RADIUS_M', 0.035), ('SHEET_HALF_M', (0.105, 0.1485)),
    ('REST_PX_S', 8.0), ('REST_LOOKS', 3), ('REST_S', 0.4), ('PHOTO_TRIES', 3), ('MIN_PHOTOS', 6),
    ('MIN_STAND_PHOTOS', 4), ('VIEW_ROTATION_DEG', 180),
)


@pytest.mark.parametrize('name,value', _SHIPPED_NUMBERS)
def test_the_numbers(name, value):
    assert getattr(HH, name) == value


def test_the_names():
    assert HH.TILT_EDGES == ('left', 'right', 'top', 'bottom')
    assert HH.FILE_NAME == 'intrinsics_handheld.json'


def test_a_photo_needs_half_a_second_over_three_looks():
    rng = np.random.default_rng(5)
    pose = HS.facing(LENS, 960, 540, 0.4)
    capture = HH.Capture('v1')
    assert [capture.offer(look(pose, rng), t) for t in (0.0, 0.2, 0.4)] == [None, None, None]   # 0.4 s
    assert capture.offer(look(pose, rng), 0.5) == 'photo'
    capture = HH.Capture('v1')
    assert [capture.offer(look(pose, rng), t) for t in (0.0, 0.6)] == [None, None]             # 2 looks only
    assert capture.offer(look(pose, rng), 0.7) == 'photo'


@pytest.mark.parametrize('px_s,photo', [(30.0, True), (48.0, True), (55.0, False), (120.0, False)])
def test_a_hand_drifting_at_most_50_px_per_second_gets_its_photo(px_s, photo):
    """The arm check's stillness (0.4 px between three looks) is a resting arm's; a hand drifts. The tag centres
    may move STEADY_PX_S between looks (median over the tags), never more."""
    rng = np.random.default_rng(6)
    pose = HS.facing(LENS, 960, 540, 0.4)
    capture = HH.Capture('v1')
    got = [capture.offer(look(pose, rng, noise=0.05, shift=(px_s * t, 0.0)), t) for t in (0.0, 0.2, 0.4, 0.6, 0.8)]
    assert ('photo' in got) is photo, got


def test_the_photo_is_the_last_look_alone():
    """A median over drifting looks mixes poses: the photo's pixels are the last look's."""
    rng = np.random.default_rng(7)
    pose = HS.facing(LENS, 960, 540, 0.4)
    capture = HH.Capture('v1')
    looks = [look(pose, rng, noise=0.0, shift=(40.0 * t, 0.0)) for t in (0.0, 0.2, 0.4, 0.6)]
    for k, seen in enumerate(looks):
        capture.offer(seen, k * LOOK_S)
    photo = capture.photos[0]
    target = HH.board_target()
    last = HH.order_corners(target, {t: np.asarray(c) for t, c in looks[-1].items()})
    assert np.abs(photo.pixels - last[2]).max() < 1e-9


def test_both_captures_keep_their_own_stillness():
    """The arm check's capture still judges with ``arm_check.still_between`` (its constants unchanged); the
    handheld capture judges a hand's drift and calls none of it."""
    with open(SV.__file__, encoding='utf-8') as f:
        tree = ast.parse(f.read())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_target_look')
    assert '_ac.still_between' in {ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call)}
    assert (SV.CAPTURE_LOOKS, SV.LOOK_STABLE_PX) == (3, 0.4)
    with open(HH.__file__, encoding='utf-8') as f:
        names = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(ast.parse(f.read()))
                 if isinstance(n, (ast.Attribute, ast.Name))}
    assert not {'still_between', 'LOOK_STABLE_PX', 'CAPTURE_LOOKS'} & names


def test_a_smeared_photo_is_refused_and_says_so():
    """A photo whose own fit leaves more than PHOTO_RMS_MAX_PX is smeared: no photo, the hint „Verwackelt“."""
    rng = np.random.default_rng(8)
    pose = HS.facing(LENS, 960, 540, 0.4)
    capture = HH.Capture('v1')
    for k in range(3):
        capture.offer(look(pose, rng), k * LOOK_S)
    smeared = look(pose, rng, noise=0.8)
    assert capture.offer(smeared, 3 * LOOK_S) == 'blurred'
    assert capture.photos == [] and capture.rejected['blurred'] == 1
    assert capture.hint(3 * LOOK_S + 0.1) == ('blurred', {})
    assert T.handheld_hint_de('blurred') == 'Verwackelt – bitte noch einmal ruhig halten.'


def test_a_tag_far_off_the_photo_s_own_fit_is_dropped():
    """One tag with a wrong corner (a finger on its edge): dropped by the own check, the photo kept."""
    rng = np.random.default_rng(9)
    pose = HS.facing(LENS, 960, 540, 0.4)
    capture = HH.Capture('v1')
    for k in range(4):
        seen = look(pose, rng)
        seen[548] = seen[548] + np.array([[6.0, 0.0], [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]])
        capture.offer(seen, k * LOOK_S)
    assert len(capture.photos) == 1
    photo = capture.photos[0]
    assert photo.dropped == (548,) and 548 not in photo.ids and photo.rms_px <= HH.PHOTO_RMS_MAX_PX


def test_a_photo_must_be_new_and_after_fifteen_must_fill_a_need():
    rng = np.random.default_rng(10)
    capture = HH.Capture('v1')
    pose = HS.facing(LENS, 960, 540, 0.4)
    assert hold(capture, pose, rng) == 'photo'
    assert hold(capture, pose, rng, t0=5.0) == 'same'
    assert capture.hint(5.0 + 3 * LOOK_S + 0.1)[0] == 'same'
    moved = HS.facing(LENS, 960 + 130, 540, 0.4)                     # its centre 130 px away: new
    assert hold(capture, moved, rng, t0=10.0) == 'photo'
    turned = HS.facing(LENS, 960, 540, 0.4, edge='left', tilt_deg=25)  # turned by 25 deg: new
    assert hold(capture, turned, rng, t0=15.0) == 'photo'
    # complete everything but … : beyond PHOTOS_REQUIRED a photo that fills no need is refused
    full = guided(HH.Capture('v1'), np.random.default_rng(11))
    assert full.finished and len(full.photos) >= HH.PHOTOS_REQUIRED
    new = None
    for u, v, edge in ((300, 300, 'left'), (1600, 300, 'right'), (300, 800, 'top'), (1600, 800, 'bottom'),
                       (960, 300, 'top'), (960, 800, 'left')):
        R, tv = HS.facing(LENS, u, v, 0.42, edge=edge, tilt_deg=48)
        fit = HH.fit_view(HH.board_target(), *HH.order_corners(HH.board_target(), look((R, tv), rng)))
        if fit.ok and HH.is_new(HH.make_photo(HH.board_target(), fit, W, H), full.photos):
            new = (R, tv)
            break
    assert new is not None
    full._streak = []
    assert hold(full, new, rng, t0=900.0) == 'unneeded'


def test_the_same_photo_held_on_after_a_photo_keeps_the_photo_s_hint():
    rng = np.random.default_rng(12)
    capture = HH.Capture('v1')
    pose = HS.facing(LENS, 960, 540, 0.4)
    assert hold(capture, pose, rng) == 'photo'
    assert [capture.offer(look(pose, rng), t) for t in (0.8, 1.0, 1.2)] == [None, None, None]
    assert capture.offer(look(pose, rng), 1.3) == 'same'                  # 0.5 s steady again, at 1.3 s
    assert capture.hint(1.35)[0] == 'photo'                                # the photo's hint until 0.6 + 1.5 s
    assert capture.hint(2.2)[0] != 'photo'


# ══════════════════════════════════════════════════════════════════════════
# the guided set and the hints
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize('edge', HH.TILT_EDGES)
def test_the_tilt_names_the_edge_that_lies_farther_from_the_camera(edge):
    R, t = HS.facing(LENS, 960, 540, 0.4, edge=edge, tilt_deg=30)
    tilt, got = HH.tilt_of(R)
    assert got == edge and tilt == pytest.approx(30.0, abs=0.5)
    # the named edge's corners lie farther from the camera than the opposite edge's
    P = np.einsum('ij,nj->ni', R, _board_points()) + t
    uv = LENS.project(P)
    axis, sign = {'left': (0, 1), 'right': (0, -1), 'top': (1, 1), 'bottom': (1, -1)}[edge]
    far = sign * uv[:, axis] < np.median(sign * uv[:, axis])     # the half of the corners toward that edge
    assert P[far, 2].mean() > P[~far, 2].mean() + 0.02
    assert HH.tilt_of(HS.facing(LENS, 960, 540, 0.4, edge=edge, tilt_deg=15)[0])[1] is None


def test_the_set_needs_corners_in_every_area_near_far_and_four_tilts():
    rng = np.random.default_rng(13)
    capture = HH.Capture('v1')
    n = capture.needs()
    assert n == {'areas': [(c, r) for r in range(3) for c in range(4)], 'tilts': list(HH.TILT_EDGES),
                 'near': 2, 'far': 2, 'photos': 15}
    # fifteen photos facing the camera in the middle three areas: tilts, the outer areas and near/far still missing
    t = 0.0
    for k in range(15):
        pose = HS.facing(LENS, 700 + 40 * (k % 6), 480 + 30 * (k // 6), 0.40, spin_deg=10 * k)
        capture._streak = []
        hold(capture, pose, rng, t0=t)
        t += 10.0
    n = capture.needs()
    assert n['areas'] and n['tilts'] and n['near'] and n['far'] and not capture.finished


def test_a_fronto_parallel_set_never_completes():
    """Fronto-parallel views cannot separate the focal length from the distance: without tilted photos the set
    stays incomplete, whatever the areas say."""
    rng = np.random.default_rng(14)
    capture = HH.Capture('v1')
    z = np.array([0.0, 0.0, -1.0])                     # the printed side toward the camera, parallel to the image
    x = np.array([0.0, -1.0, 0.0])                     # the sheet's top toward the image's top
    R = np.stack([x, np.cross(z, x), z], axis=1)
    t = 0.0
    for r in range(3):
        for c in range(4):
            for d in (0.30, 0.50):
                ray = LENS.ray(np.array([(c + 0.5) * W / 4, (r + 0.5) * H / 3]))
                capture._streak = []
                hold(capture, (R, d * ray / ray[2]), rng, t0=t)
                t += 10.0
    assert len(capture.photos) >= 15 and all(p.tilt_edge is None for p in capture.photos)
    assert capture.needs()['tilts'] == list(HH.TILT_EDGES) and not capture.finished


def _fronto_parallel_capture(rng):
    """Twenty-four fronto-parallel photos, every area at 0.30 and 0.50 m: more than PHOTOS_REQUIRED, no tilt."""
    capture = HH.Capture('v1')
    z = np.array([0.0, 0.0, -1.0])
    x = np.array([0.0, -1.0, 0.0])
    R = np.stack([x, np.cross(z, x), z], axis=1)
    t = 0.0
    for r in range(3):
        for c in range(4):
            for d in (0.30, 0.50):
                ray = LENS.ray(np.array([(c + 0.5) * W / 4, (r + 0.5) * H / 3]))
                capture._streak = []
                hold(capture, (R, d * ray / ray[2]), rng, t0=t)
                t += 10.0
    return capture, t


def test_beyond_the_required_photos_the_count_is_no_longer_the_goal():
    """2.41.4 on a real kit: 21 photos taken, one area, two tilts and both near photos still missing, and the step
    read „Foto 21 von 21“ / „Fotos: 21 von 15“ as if it were finished. From the PHOTOS_REQUIRED-th photo on, the
    photo's hint and the running sentence name no count to reach; what is missing stays in the hint and the
    ticks."""
    rng = np.random.default_rng(14)
    capture, t = _fronto_parallel_capture(rng)
    k = len(capture.photos)
    assert k > HH.PHOTOS_REQUIRED and not capture.finished
    capture._streak = []
    assert hold(capture, HS.facing(LENS, 960, 540, 0.4, edge='left', tilt_deg=30), rng, t0=t) == 'photo'
    code, fields = capture.hint(t + 1.0)
    assert code == 'photo' and fields['k'] == k + 1 and fields['n'] == HH.PHOTOS_REQUIRED
    assert fields['next'] == ('need_tilt', {'edge': 'right'})
    assert T.handheld_hint_de(code, **fields) == (
        f'Foto {k + 1} – gut! Halte die Tafel schräg: die im Bild rechte Kante deutlich tiefer.')
    assert T.handheld_running_de(k + 1, HH.PHOTOS_REQUIRED) == (
        f'Kamera von Hand vermessen: {k + 1} Fotos – das sind genug. Was noch fehlt, zeigen die Felder und Punkte '
        'ohne Haken. Halte die Kamera-Tafel bitte ruhig – die Fotos macht der Roboter selbst.')
    assert T.handheld_running_de(HH.PHOTOS_REQUIRED - 1, HH.PHOTOS_REQUIRED) == (
        'Kamera von Hand vermessen: Foto 14 von 15. Halte die Kamera-Tafel bitte ruhig – die Fotos macht der '
        'Roboter selbst.')
    assert capture.progress()['photos_needed'] == HH.PHOTOS_REQUIRED


def test_the_guided_student_completes_the_set():
    capture = guided(HH.Capture('v1'), np.random.default_rng(15))
    assert capture.finished and HH.PHOTOS_REQUIRED <= len(capture.photos) <= 30
    assert capture.next_need() is None and capture.hint(1e6) == ('complete', {})


def test_the_next_need_is_the_missing_area_nearest_the_board_then_tilt_near_far_more(monkeypatch):
    capture = HH.Capture('v1')
    assert capture.next_need() == {'kind': 'area', 'area': (0, 0)}         # nothing seen yet: the first, row-major
    rng = np.random.default_rng(16)
    capture.offer(look(HS.facing(LENS, 1700, 900, 0.4), rng), 0.0)        # the board seen at the bottom right
    assert capture.next_need() == {'kind': 'area', 'area': (3, 2)}
    photos = guided_photos(17)
    assert HH.complete(photos)
    capture = HH.Capture('v1')
    capture.photos = [p._replace(tilt_edge=None) if p.tilt_edge in ('top', 'right') else p for p in photos]
    assert capture.next_need() == {'kind': 'tilt', 'edge': 'right'}       # in TILT_EDGES' order
    capture.photos = [p._replace(distance_m=0.40) if p.distance_m <= HH.NEAR_MAX_M else p for p in photos]
    assert capture.next_need() == {'kind': 'near'}
    capture.photos = [p._replace(distance_m=0.40) if p.distance_m >= HH.FAR_MIN_M else p for p in photos]
    assert capture.next_need() == {'kind': 'far'}
    capture.photos = list(photos)
    monkeypatch.setattr(HH, 'PHOTOS_REQUIRED', len(photos) + 2)
    assert capture.next_need() == {'kind': 'more', 'k': 2}


def test_the_hints_follow_what_the_robot_sees():
    rng = np.random.default_rng(18)
    capture = HH.Capture('v1')
    assert capture.hint(0.0) == ('show_board', {})
    capture.offer({}, 0.0)
    assert capture.hint(0.1) == ('show_board', {})
    capture.offer(look(HS.facing(LENS, 960, 540, 0.4), rng, hide=BOARD_IDS[5:]), 0.2)
    assert capture.hint(0.3) == ('partial', {})
    pose = HS.facing(LENS, 960, 540, 0.4)
    capture.offer(look(pose, rng), 0.4)
    assert capture.hint(0.5)[0] == 'need_area'                             # one look: moving as far as it knows
    capture.offer(look(pose, rng), 0.6)
    assert capture.hint(0.7) == ('hold_still', {})
    capture.offer(look(pose, rng), 0.8)
    assert capture.offer(look(pose, rng), 1.0) == 'photo'
    code, fields = capture.hint(1.1)
    assert code == 'photo' and fields['k'] == 1 and fields['n'] == 15 and fields['next'][0] == 'need_area'
    assert T.handheld_hint_de(code, **fields).startswith('Foto 1 von 15 – gut! Schiebe die Tafel ins markierte Feld (')


def test_every_hint_and_need_has_its_sentence():
    assert T.handheld_hint_de('need_area', area=(0, 0)) == (
        'Schiebe die Tafel ins markierte Feld (oben, ganz links), bis ihre Marker es berühren.')
    assert T.handheld_hint_de('need_area', area=(2, 1)) == (
        'Schiebe die Tafel ins markierte Feld (Mitte, rechts), bis ihre Marker es berühren.')
    assert T.handheld_hint_de('need_tilt', edge='left') == 'Halte die Tafel schräg: die im Bild linke Kante deutlich tiefer.'
    assert T.handheld_hint_de('need_tilt', edge='bottom') == (
        'Halte die Tafel schräg: die im Bild untere Kante deutlich tiefer.')
    assert T.handheld_hint_de('need_near') == 'Näher ran: Halte die Tafel höher, näher an die Kamera.'
    assert T.handheld_hint_de('need_far') == 'Weiter weg: Halte die Tafel tiefer, näher zum Tisch.'
    assert T.handheld_hint_de('need_more', k=3) == 'Noch 3 Fotos: Halte die Tafel an andere Stellen, auch schräg.'
    assert T.handheld_hint_de('photo', k=6, n=15, next=('need_far', {})) == (
        'Foto 6 von 15 – gut! Weiter weg: Halte die Tafel tiefer, näher zum Tisch.')
    assert T.handheld_hint_de('photo', k=14, n=15, next=('need_far', {})) == (
        'Foto 14 von 15 – gut! Weiter weg: Halte die Tafel tiefer, näher zum Tisch.')
    # from the PHOTOS_REQUIRED-th photo on no count to reach (it read as finished while needs were missing)
    assert T.handheld_hint_de('photo', k=15, n=15, next=None) == (
        'Foto 15 – gut! Fertig fotografiert – die Kamera wird jetzt vermessen, bitte kurz warten …')
    assert T.handheld_hint_de('photo', k=21, n=15, next=('need_near', {})) == (
        'Foto 21 – gut! Näher ran: Halte die Tafel höher, näher an die Kamera.')
    assert T.handheld_hint_de('no_picture') == T.CAMERA_MISSING_DE
    assert T.handheld_hint_de('image_size') == T.IMAGE_SIZE_DE
    for code in T.HANDHELD_HINTS_DE:
        fields = {'area': (1, 2), 'edge': 'top', 'k': 2, 'n': 15, 'next': ('need_near', {})}
        text = T.handheld_hint_de(code, **fields)
        assert text and '{' not in text, code


def test_progress_carries_the_areas_the_tilts_the_distances_and_the_next_area():
    capture = guided(HH.Capture('v1'), np.random.default_rng(19))
    p = capture.progress(1e6)
    assert p['photos'] == len(capture.photos) and p['photos_needed'] == 15 and p['grid'] == [4, 3]
    assert len(p['areas']) == 12 and all(len(a) == 3 for a in p['areas'])
    assert p['areas_done'] == [[c, r] for r in range(3) for c in range(4)]
    assert set(p['tilts']) == set(HH.TILT_EDGES) and all(v >= 1 for v in p['tilts'].values())
    assert p['near'] >= 2 and p['far'] >= 2 and p['next'] is None
    # a page from before 2.41.4 still draws its grid of filled cells
    assert (p['views'], p['views_needed'], p['cells'], p['cells_needed']) == (len(capture.photos), 15, 12, 12)
    assert p['filled'] == [[c, r, 1] for r in range(3) for c in range(4)]
    assert p['hint']['message_de'] == T.handheld_hint_de(p['hint']['code'])
    json.dumps(p)                                                       # the state is JSON


# ══════════════════════════════════════════════════════════════════════════
# the solve
# ══════════════════════════════════════════════════════════════════════════

def _lens_ok(result, lens=LENS, f_tol=0.005, p95_px=1.5):
    err = HS.lens_error(result.kb, lens)
    assert abs(result.kb['f'] - lens.f) / lens.f <= f_tol, (result.kb, err)
    assert err[1] <= p95_px, err
    return err


def test_a_guided_set_recovers_the_lens_and_passes_every_gate():
    """FAILS FIRST: f 6 % above nominal, k = (0.06, −0.08), the principal point 15 px off: f within 0.5 %, the
    whole image within 1.5 px (p95), every gate."""
    result = HH.solve(guided_photos(20))
    assert result.ok and result.code == 'ok', (result.code, result.kb, result.rms_px)
    assert result.message_de == T.handheld_done_de(result.quality)
    assert result.quality == 'very_good' and result.rms_px <= HH.QUALITY_VERY_GOOD_PX
    assert all(result.gates.values()) and result.dropped == ()
    assert math.hypot(result.kb['cx'] - LENS.cx, result.kb['cy'] - LENS.cy) <= 3.0
    _lens_ok(result)


def _poses(seed=21):
    """A fixed set of board poses that completes the set (the guided student's)."""
    capture = guided(HH.Capture('v1'), np.random.default_rng(seed))
    return [(p.R, p.t) for p in capture.photos]


def _photos_of(poses, board, rng, lens=LENS):
    capture = HH.Capture('v1')
    for k, pose in enumerate(poses):
        # the student holds the SAME physical pose (the board's grid centre where it was) whatever its print
        capture._streak = []
        hold(capture, pose, rng, t0=10.0 * k, board=board, lens=lens)
    return capture.photos


def _true_poses(seed=21):
    rng = np.random.default_rng(seed)
    out = []
    capture = HH.Capture('v1')
    t = 0.0
    for _ in range(60):
        if capture.finished:
            break
        pose = answer(capture.next_need(), rng)
        if hold(capture, pose, rng, t0=t) == 'photo':
            out.append(pose)
        t += 10.0
    return out


@pytest.mark.parametrize('scale', [0.85, 0.92, 1.08, 1.15])
def test_the_solve_cannot_see_a_uniform_print_scale(scale):
    """FAILS FIRST without per-photo poses: a board printed at ``scale`` and held at ``scale`` × each distance
    images EXACTLY like the 100 % board (a pinhole and a radial lens see directions only), so the solve with the
    nominal geometry answers the same lens — whatever the print — to the solver's tolerance."""
    poses = _true_poses()
    base = HH.solve(_photos_of(poses, HS.Board(), np.random.default_rng(22)))
    scaled = [(R, scale * t) for R, t in poses]
    got = HH.solve(_photos_of(scaled, HS.Board(sx=scale, sy=scale), np.random.default_rng(22)))
    assert base.ok and got.ok, (base.code, got.code)
    for k in ('f', 'aspect', 'cx', 'cy', 'k1', 'k2'):
        assert got.kb[k] == pytest.approx(base.kb[k], rel=1e-6, abs=1e-6), k


@pytest.mark.parametrize('scale', [0.85, 1.15])
def test_a_board_printed_at_85_or_115_percent_measures_the_lens_as_well(scale):
    """At the same physical poses the scaled print shows other pixels; the lens is as good as the 100 % print's
    (f within 0.5 %, the whole image within 1.5 px)."""
    poses = _true_poses()
    got = HH.solve(_photos_of(poses, HS.Board(sx=scale, sy=scale), np.random.default_rng(22)))
    assert got.ok, got.code
    _lens_ok(got)


@pytest.mark.parametrize('aniso', [0.003, 0.005])
def test_a_print_stretched_in_one_direction_is_a_parameter_of_the_solve(aniso):
    """A print 0.3 or 0.5 % longer along the board's x than its y: the solve finds the anisotropy and the lens
    stays within the tolerance; held at zero, the same photos put the focal length off by several pixels."""
    poses = _true_poses()
    photos = _photos_of(poses, HS.Board(sx=1.0 + aniso, sy=1.0), np.random.default_rng(23))
    got = HH.solve(photos)
    assert got.ok and got.anisotropy == pytest.approx(aniso, abs=0.0015)
    _lens_ok(got)
    f_free = got.kb['f']
    pinned = _solve_without(photos, aniso=True)
    assert abs(pinned['f'] - LENS.f) > abs(f_free - LENS.f) + 0.8, (pinned['f'], f_free)


def _solve_without(photos, aniso=False, bow=False):
    """The solve with the anisotropy or the bow held at zero (what the parameters buy)."""
    real = HH.lm.solve

    def pinned(fun, p0, steps, free=None, **kw):
        free = np.ones(p0.size, dtype=bool) if free is None else np.array(free)
        if aniso:
            free[9] = False
        if bow:
            free[6:9] = False
        return real(fun, p0, steps, free=free, **kw)
    HH.lm.solve = pinned
    try:
        return HH.solve(photos).kb
    finally:
        HH.lm.solve = real


@pytest.mark.parametrize('bow_mm', [2.0, 4.0])
def test_a_bent_board_is_a_parameter_of_the_solve(bow_mm):
    """A board bent by 2 or 4 mm at its grid's ends: the solve measures the bow and keeps the lens; held flat, the
    same photos put the focal length off by more than 1 %."""
    poses = _true_poses()
    photos = _photos_of(poses, HS.Board(b_yy=bow_mm / 1000.0), np.random.default_rng(24))
    got = HH.solve(photos)
    assert got.ok, (got.code, got.rms_px, got.bow_m)
    assert got.bow_m * 1000.0 == pytest.approx(bow_mm, abs=0.5)
    _lens_ok(got)
    flat = _solve_without(photos, bow=True)
    assert abs(flat['f'] - LENS.f) / LENS.f > 0.01, flat


def test_a_board_bent_beyond_eight_millimetres_is_refused_as_not_flat():
    poses = _true_poses()
    photos = _photos_of(poses, HS.Board(b_yy=0.012), np.random.default_rng(25))
    got = HH.solve(photos)
    assert not got.ok and got.code == 'not_flat' and got.bow_m > HH.BOW_MAX_M
    assert got.message_de == T.HANDHELD_FAILED_BY_REASON_DE['not_flat']


def test_a_board_that_bends_differently_in_every_photo_is_refused_as_not_flat():
    """Each photo passes its own check (its own bow), but no one bow fits them all: the photos out of line are
    dropped and the set is incomplete again. While resumes are left the student is sent back for more photos;
    on the last try the answer is „nicht flach genug“, never „unscharf“."""
    poses = _true_poses()
    rng = np.random.default_rng(26)
    capture = HH.Capture('v1')
    for k, pose in enumerate(poses):
        capture._streak = []
        hold(capture, pose, rng, t0=10.0 * k, board=HS.Board(b_yy=float(rng.choice([-0.004, 0.004]))))
    assert all(p.rms_px <= HH.PHOTO_RMS_MAX_PX for p in capture.photos)
    more = HH.solve(capture.photos)
    last = HH.solve(capture.photos, allow_more=False)
    assert more.code in ('needs_more', 'not_flat') and not more.ok, more.code
    assert not last.ok and last.code == 'not_flat', (last.code, last.rms_px, last.per_photo_rms)
    assert last.message_de == T.HANDHELD_FAILED_BY_REASON_DE['not_flat']


def test_plate_photos_that_do_not_fit_together_never_blame_the_board():
    """The rigid clip-on plate alone: photos that each passed their own check but do not fit one lens (here every
    second photo seen through a lens whose distortion changed — what a camera whose focus moved between photos
    would show) read „unscharf“, never „Kamera-Tafel nicht flach“: there is no board in the set. The same photos
    on the Kamera-Tafel read „nicht flach“ (the board is the likelier cause there)."""
    rng = np.random.default_rng(30)
    capture = HH.Capture('omx')
    t = 0.0
    for _ in range(80):
        if capture.finished:
            break
        pose = answer(capture.next_need(), rng)
        for k in range(4):
            capture.offer(plate_look(pose, rng, 'omx'), t + k * LOOK_S)
        t += 10.0
    assert capture.finished and {p.target for p in capture.photos} == {'plate'}
    centre = np.array([959.5, 539.5])

    def warped(photo):
        d = photo.pixels - centre
        return photo._replace(pixels=centre + d * (1.0 + 0.04 * np.sum((d / 1000.0) ** 2, axis=1))[:, None])
    photos = [warped(p) if k % 2 else p for k, p in enumerate(capture.photos)]
    assert all(p.rms_px <= HH.PHOTO_RMS_MAX_PX for p in photos)
    last = HH.solve(photos, allow_more=False)
    assert not last.ok and last.code == 'rms', (last.code, last.rms_px)
    assert last.message_de == T.HANDHELD_FAILED_BY_REASON_DE['rms']
    board = [warped(p) if k % 2 else p for k, p in enumerate(guided_photos(32))]
    got = HH.solve(board, allow_more=False)
    assert not got.ok and got.code == 'not_flat', (got.code, got.rms_px)


def test_a_photo_out_of_line_is_dropped_and_the_rest_solves():
    photos = guided_photos(27)
    bad = photos[3]
    photos[3] = bad._replace(pixels=bad.pixels + np.random.default_rng(1).normal(0.0, 1.5, bad.pixels.shape))
    got = HH.solve(photos)
    assert 3 in got.dropped
    assert got.code in ('ok', 'needs_more'), got.code
    if got.code == 'ok':
        _lens_ok(got)


def test_dropping_photos_that_leave_the_set_incomplete_asks_for_more():
    """Every photo tilted toward the edge with the fewest photos is out of line: the solve drops them (at most
    MAX_VIEW_DROPS), the set lacks that tilt again, and the answer sends the student back for more."""
    photos = guided_photos(28)
    edge = min(HH.TILT_EDGES, key=lambda e: sum(1 for p in photos if p.tilt_edge == e))
    lone = [k for k, p in enumerate(photos) if p.tilt_edge == edge]
    assert 1 <= len(lone) <= HH.MAX_VIEW_DROPS
    noise = np.random.default_rng(2)
    for k in lone:
        photos[k] = photos[k]._replace(pixels=photos[k].pixels + noise.normal(0.0, 2.0, photos[k].pixels.shape))
    got = HH.solve(photos)
    assert not got.ok and got.code == 'needs_more' and set(lone) <= set(got.dropped)
    assert got.message_de == T.HANDHELD_NEEDS_MORE_DE


@pytest.mark.parametrize('lens', [HS.Lens(1180.0, 1.0, 959.5, 539.5, 0.03, -0.05),     # f outside LENS_BAND
                                  HS.Lens(1040.0, 1.0, 1040.0, 539.5, 0.03, -0.05)])   # principal point 80 px off
def test_a_lens_outside_the_lens_gates_is_refused(lens):
    capture = guided(HH.Capture('v1'), np.random.default_rng(29), lens=lens)
    result = HH.solve(capture.photos)
    assert result.rms_px <= HH.RMS_MAX_PX
    assert not result.ok and result.code == 'lens' and result.message_de == T.HANDHELD_FAILED_BY_REASON_DE['lens']


def test_the_plate_alone_still_measures_the_lens():
    """No printer: the student holds this arm's clip-on plate, guided the same way; slower, the same gates."""
    rng = np.random.default_rng(30)
    capture = HH.Capture('omx')
    t = 0.0
    for _ in range(80):
        if capture.finished:
            break
        pose = answer(capture.next_need(), rng)
        for k in range(4):
            capture.offer(plate_look(pose, rng, 'omx'), t + k * LOOK_S)
        t += 10.0
    assert capture.finished and {p.target for p in capture.photos} == {'plate'}
    result = HH.solve(capture.photos)
    assert result.ok, (result.code, result.kb)
    _lens_ok(result, f_tol=0.01, p95_px=2.5)


# The solves run in a fresh interpreter with the machine's own BLAS threads (no thread variable set). Between two
# solves the child waits until no thread but its own uses CPU: a BLAS pool that a call woke keeps its workers
# spinning for a while, so a solve that wakes it is seen as CPU of other threads while it runs.
_BLAS_THREAD_VARS = ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS',
                     'NUMEXPR_NUM_THREADS', 'GOTO_NUM_THREADS')
_SOLVE_CPU_CHILD = textwrap.dedent('''
    import json
    import time

    import numpy as np

    import autocal_sim as S
    import test_autocal_handheld as TH
    from physical_ai_server.workflow.autocal import arm_check as AC
    from physical_ai_server.workflow.autocal import handheld as HH

    photos = TH.guided_photos(31)
    jobs = {'handheld capture': lambda: TH.guided_photos(32), 'handheld': lambda: HH.solve(photos)}
    for kind in ('v1', 'omx'):
        rng = np.random.default_rng([0, 0])
        inp = S.arm_check_inputs(S.sample_kit(kind, rng, S.Options()), rng, S.Options())
        jobs['arm check ' + kind] = lambda inp=inp, kind=kind: AC.run(
            inp.records, inp.looks, profile_id=S.PROFILE[kind], image_size=(S.WIDTH, S.HEIGHT),
            camera_profile_id='3efca10f3a05', lens_prior=None)

    def quiet():
        """Until no other thread used CPU for 0.25 s (at most 10 s)."""
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            p0, t0 = time.process_time(), time.thread_time()
            time.sleep(0.25)
            if (time.process_time() - p0) - (time.thread_time() - t0) < 0.005:
                return

    out = {}
    for name, job in jobs.items():
        quiet()
        p0, t0, w0 = time.process_time(), time.thread_time(), time.perf_counter()
        job()
        out[name] = [time.process_time() - p0, time.thread_time() - t0, time.perf_counter() - w0]
    print(json.dumps(out))
''')


def test_the_autocal_solves_keep_to_their_own_thread():
    """FIX-K-r1 (K-3): the handheld capture, the handheld solve and the arm check's solve use the CPU of the
    thread they run on and wake no BLAS thread pool. The handheld solve's normal matrix is about 100 × 100 (15
    photos); LAPACK's Cholesky of that size woke OpenBLAS's pool, whose workers then spun on every core. The
    capture's homographies (2.41.4) took LAPACK's SVD of a tall matrix at first: 50 ms a pose of mostly other
    threads' CPU, about 20 × the capture's own (now ``_null_vector``)."""
    env = {k: v for k, v in os.environ.items() if k not in _BLAS_THREAD_VARS}
    here = Path(__file__).resolve().parent
    env['PYTHONPATH'] = os.pathsep.join([str(here), str(here.parent)] + sys.path)
    child = subprocess.run([sys.executable, '-c', _SOLVE_CPU_CHILD], env=env, capture_output=True, text=True,
                           timeout=300, cwd=str(here.parent))
    assert child.returncode == 0, child.stderr
    measured = json.loads(child.stdout.strip().splitlines()[-1])
    assert list(measured) == ['handheld capture', 'handheld', 'arm check v1', 'arm check omx']
    for name, (process_s, thread_s, wall_s) in measured.items():
        other_s = process_s - thread_s
        print(f'{name}: {thread_s:.3f} s on its thread, {other_s:.3f} s on others, {wall_s:.3f} s wall')
        assert other_s <= 0.25 * thread_s + 0.02, (name, process_s, thread_s, wall_s)


# ══════════════════════════════════════════════════════════════════════════
# the result file
# ══════════════════════════════════════════════════════════════════════════

def _result_file(lens=LENS, image_size=(W, H)):
    kb = {'f': lens.f, 'aspect': getattr(lens, 'aspect', getattr(lens, 'a', 1.0)), 'cx': lens.cx, 'cy': lens.cy,
          'k1': lens.k1, 'k2': lens.k2}
    return {'v': 1, 'image_size': list(image_size), 'camera_profile_id': '0123456789ab',
            'created_utc': '2026-11-20T09:00:00Z', 'kb': kb, 'quality': {'views': 18, 'cells': 10, 'rms_px': 0.1}}


def test_the_result_is_written_beside_the_arm_check_read_back_and_used_up(tmp_path):
    data = _result_file()
    HH.write(str(tmp_path), data)
    assert (tmp_path / 'calibration' / 'intrinsics_handheld.json').is_file()
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) == data
    assert HH.read(str(tmp_path), (640, 480), camera_profile_id=CAM_ID) is None   # another image size: no lens of it
    assert HH.read(str(tmp_path), (W, H), camera_profile_id='ffffffffffff') is None   # made under another camera id
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=None) is None             # the camera's id unknown
    HH.discard(str(tmp_path))
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    HH.discard(str(tmp_path))                                      # nothing there: nothing happens


def _drop_k2(data):
    del data['kb']['k2']


_BROKEN = {
    'version': lambda d: d.update(v=2),
    'kb_incomplete': _drop_k2,
    'kb_not_finite': lambda d: d['kb'].update(f=float('nan')),
    'kb_not_a_dict': lambda d: d.update(kb=[1100.0]),
    'no_image_size': lambda d: d.update(image_size=None),
    'no_camera_profile_id': lambda d: d.update(camera_profile_id=None),
    'camera_profile_id_not_a_text': lambda d: d.update(camera_profile_id=123456789012),
}


@pytest.mark.parametrize('name', sorted(_BROKEN))
def test_a_malformed_result_reads_as_none(tmp_path, name):
    data = _result_file()
    _BROKEN[name](data)
    path = tmp_path / 'calibration' / HH.FILE_NAME
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data), encoding='utf-8')
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None


def test_result_dict_keeps_the_plate_era_keys_and_adds_the_board_s():
    """FORMAT_VERSION stays 1 and every key a reader of 2.41.3 reads is there: ``v``, ``image_size``,
    ``camera_profile_id``, ``kb`` (its six keys); ``quality`` keeps ``views``, ``cells``, ``rms_px`` and gains the
    board's facts."""
    photos = guided_photos(32)
    result = HH.solve(photos)
    data = HH.result_dict(result, photos, camera_profile_id='0123456789ab', image_size=(W, H),
                          created_utc='2026-11-20T09:00:00Z')
    assert set(data) == {'v', 'image_size', 'camera_profile_id', 'created_utc', 'kb', 'quality'}
    assert data['v'] == 1 and data['image_size'] == [W, H] and data['kb'] == result.kb
    assert set(data['kb']) == {'f', 'aspect', 'cx', 'cy', 'k1', 'k2'}
    q = data['quality']
    assert q['views'] == len(photos) and q['cells'] == 12 and q['rms_px'] == result.rms_px
    assert q['board_views'] == len(photos) and q['plate_views'] == 0 and q['dropped'] == 0
    assert q['grade'] == result.quality and 'bow_mm' in q and 'anisotropy' in q
    json.dumps(data, allow_nan=False)


def test_a_2_41_3_reader_reads_the_new_file(tmp_path):
    """The reader of release 2.41.3 (origin/main's ``handheld.read``, copied verbatim) accepts the new file."""
    photos = guided_photos(33)
    result = HH.solve(photos)
    HH.write(str(tmp_path), HH.result_dict(result, photos, camera_profile_id=CAM_ID, image_size=(W, H),
                                           created_utc='2026-11-29T09:00:00Z'))
    data = json.loads((tmp_path / 'calibration' / HH.FILE_NAME).read_text(encoding='utf-8'))
    # 2.41.3's read(): v == 1, image_size == [1920, 1080], camera_profile_id a str equal, kb's six keys real.
    assert data.get('v') == 1 and data.get('image_size') == [1920, 1080] and data['camera_profile_id'] == CAM_ID
    assert all(isinstance(data['kb'][k], float) and math.isfinite(data['kb'][k])
               for k in ('f', 'aspect', 'cx', 'cy', 'k1', 'k2'))


# ══════════════════════════════════════════════════════════════════════════
# the service step
# ══════════════════════════════════════════════════════════════════════════

class _Mode:
    """The node's calibration-mode claim, recorded."""

    def __init__(self, answer=(True, '')):
        self.answer, self.calls = answer, []

    def claim(self):
        self.calls.append('claim')
        return self.answer

    def release(self):
        self.calls.append('release')


def _kit_lens(env):
    c = env.kit.cam                       # QUIET: no decentering, so this is the kit's whole lens
    return HS.Lens(c.f, c.a, c.cx, c.cy, c.k1, c.k2)


def _handheld_env(kind, tmp_path, mode=None, preview=True, **kw):
    """The service on a simulated kit whose detector sees the board wherever ``env.hand`` holds it."""
    env = _Env(kind, calib_dir=tmp_path, **kw)
    env.mode = mode or _Mode()
    env.svc._claim_mode, env.svc._release_mode = env.mode.claim, env.mode.release
    env.lens = _kit_lens(env)
    env.hand = None
    env.hand_board = HS.Board()
    env.hand_rng = np.random.default_rng(21)
    env.previews = []
    env.size = (W, H)
    if preview:
        env.svc._preview = lambda frame, tags: env.previews.append((frame, dict(tags)))

    def detect(_frame, roi=None):
        env.detects.append(roi)
        seen = {} if env.hand is None else look(env.hand, env.hand_rng, lens=env.lens, board=env.hand_board)
        return TG.Frame(env.size[0], env.size[1], 120.0, {tid: TG.TagObs(c, 80.0) for tid, c in seen.items()})
    env.svc._detect = detect
    return env


def _hold(env, pose, ticks=4):
    env.hand = pose
    for _ in range(ticks):
        env.clock.advance(LOOK_S)
        env.svc.handheld_tick()


def _complete(env, rng):
    for _ in range(60):
        run = env.svc._handheld
        if run is None or run.solving:
            return
        _hold(env, answer(run.capture.next_need(), rng, env.lens))
    raise AssertionError('the guided set did not complete')


@pytest.mark.parametrize('kind', KINDS)
def test_the_handheld_step_claims_the_mode_holds_the_camera_and_shows_the_live_picture(kind, tmp_path):
    """FAILS FIRST: /calibration/start step handheld claims the node's calibration mode, holds the studio camera,
    starts the capture thread and states handheld_running; the state names the live picture's topic, and every
    look sends that frame and ITS tags to the node, at most 5 a second."""
    env = _handheld_env(kind, tmp_path)
    assert 'handheld' in SV.STEPS
    assert env.svc.start('handheld') == (True, T.handheld_running_de(0, 15))
    assert env.mode.calls == ['claim'] and env.camera.holds == 1
    assert SV.CAPTURE_THREAD in env.threads
    state = env.svc.state()
    assert (state['state'], state['code'], state['message_de']) == (
        'handheld_running', 'handheld_running', T.handheld_running_de(0, 15))
    hand = state['handheld']
    assert hand['photos'] == 0 and hand['grid'] == [4, 3]
    assert hand['preview'] == {'topic': '/edubotics/calibration_preview', 'width': 960, 'height': 540}
    assert hand['hint'] == {'code': 'show_board', 'message_de': 'Halte die Kamera-Tafel ins Bild – bitte nur am weißen Rand.'}
    pose = HS.facing(env.lens, 960, 540, 0.4)
    _hold(env, pose)
    state = env.svc.state()
    assert state['message_de'] == T.handheld_running_de(1, 15) and state['handheld']['photos'] == 1
    assert state['handheld']['hint']['code'] == 'photo'
    assert set(env.detects) == {None}                               # full-frame looks: the hand is anywhere
    assert len(env.previews) == 4
    frame, tags = env.previews[-1]
    assert isinstance(frame, type(env.camera.latest_frame(1.0)[0])) and set(tags) == set(BOARD_IDS)
    # at most PREVIEW_MAX_HZ: looks 0.1 s apart send every second one
    n = len(env.previews)
    for _ in range(4):
        env.clock.advance(0.1)
        env.svc.handheld_tick()
    assert len(env.previews) - n == 2


def test_the_live_picture_pairs_every_frame_with_the_tags_of_that_same_frame(tmp_path):
    """FAILS FIRST (mutation check: the outlines of the PREVIOUS look sent with this frame survived the test
    above, whose board stood still): the board moves between looks, and every picture the node gets carries
    exactly the corners detected in THAT frame — never a look's tags with another look's frame."""
    env = _handheld_env('v1', tmp_path)
    per_frame = {}
    detect = env.svc._detect

    def remembering(frame, roi=None):
        seen = detect(frame, roi)
        per_frame[id(frame)] = {tid: np.asarray(o.corners, dtype=float) for tid, o in seen.tags.items()}
        return seen
    env.svc._detect = remembering
    assert env.svc.start('handheld')[0]
    for i, u in enumerate((500, 820, 1140, 1460)):
        env.hand = HS.facing(env.lens, u, 400 + 60 * i, 0.4)
        env.clock.advance(0.25)                    # > 1 / PREVIEW_MAX_HZ: every look sends its picture
        env.svc.handheld_tick()
    assert len(env.previews) == 4
    for frame, tags in env.previews:
        mine = per_frame[id(frame)]
        assert set(tags) == set(mine) and len(tags) >= HH.BOARD_MIN_TAGS
        assert all(np.array_equal(np.asarray(tags[t]), mine[t]) for t in tags)
    centres = [np.mean(np.concatenate(list(t.values())), axis=0)[0] for _f, t in env.previews]
    assert centres == sorted(centres) and centres[-1] - centres[0] > 600     # it really moved


def test_without_a_preview_sink_the_state_names_no_picture(tmp_path):
    env = _handheld_env('v1', tmp_path, preview=False)
    assert env.svc.start('handheld')[0]
    assert 'preview' not in env.svc.state()['handheld']


@pytest.mark.parametrize('kind', KINDS)
def test_a_full_handheld_run_writes_the_lens_and_asks_for_the_arm_check(kind, tmp_path):
    """FAILS FIRST: the guided set -> the solve on a worker thread -> intrinsics_handheld.json with the camera's
    lens; the state says „Kamera vermessen (Qualität: …)“; camera and mode released."""
    env = _handheld_env(kind, tmp_path)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(23))
    assert env.threads.count(SV.WORK_THREAD) == 1
    got = HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID)
    assert got is not None and got['quality']['views'] >= 15 and got['quality']['cells'] == 12
    assert abs(got['kb']['f'] - env.lens.f) / env.lens.f <= 0.005
    assert got['camera_profile_id'] == CAMERA_STATE['profile_id']
    state = env.svc.state()
    assert (state['state'], state['code']) == ('needs_arm_check', 'handheld_done')
    assert state['message_de'] == T.handheld_done_de(state['handheld']['quality'])
    assert state['handheld']['rms_px'] <= HH.RMS_MAX_PX and 'preview' not in state['handheld']
    assert env.camera.holds == 0 and env.mode.calls == ['claim', 'release']
    assert env.svc.cancel() is None


@pytest.mark.parametrize('kind', KINDS)
def test_a_handheld_run_that_fails_its_gates_writes_nothing_and_says_why(kind, tmp_path):
    """A lens whose focal length lies outside the contract's band: the set completes, the solve refuses it,
    nothing is written, the state and the Protokoll say why."""
    env = _handheld_env(kind, tmp_path)
    env.lens = HS.Lens(1180.0, 1.0, 959.5, 539.5, 0.03, -0.05)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(24))
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    state = env.svc.state()
    assert (state['state'], state['code'], state['message_de']) == (
        'needs_arm_check', 'handheld_failed', T.HANDHELD_FAILED_BY_REASON_DE['lens'])
    assert state['handheld']['failure'] == 'lens'
    assert env.logs == [T.HANDHELD_FAILED_BY_REASON_DE['lens']]
    assert env.camera.holds == 0 and env.mode.calls == ['claim', 'release']


def test_a_solve_that_drops_photos_resumes_the_capture(tmp_path, monkeypatch):
    """``needs_more``: the dropped photos go, the capture goes on with its hint, the solve after it runs again;
    after MAX_RESUMES the solve is asked for a final answer (``allow_more`` False)."""
    env = _handheld_env('v1', tmp_path)
    real = HH.solve
    calls = []

    def scripted(photos, **kw):
        calls.append((len(photos), kw.get('allow_more')))
        if len(calls) <= HH.MAX_RESUMES:
            return HH.Result(False, 'needs_more', T.HANDHELD_NEEDS_MORE_DE, {}, 0.9, {}, dropped=(0, 1))
        return real(photos, **kw)
    monkeypatch.setattr(HH, 'solve', scripted)
    assert env.svc.start('handheld')[0]
    rng = np.random.default_rng(34)
    for resume in range(1, HH.MAX_RESUMES + 1):
        while len(calls) < resume:
            _hold(env, answer(env.svc._handheld.capture.next_need(), rng, env.lens))
        run = env.svc._handheld
        assert run is not None and not run.solving and not run.closed and run.resumes == resume
        assert env.threads.count(SV.CAPTURE_THREAD) == 1 + resume
        state = env.svc.state()
        assert state['state'] == 'handheld_running' and state['handheld']['hint']['code'] == 'needs_more'
        assert state['handheld']['photos'] == calls[-1][0] - 2
    _complete(env, rng)
    assert [a for _n, a in calls] == [True] * HH.MAX_RESUMES + [False]
    assert env.svc.state()['code'] == 'handheld_done'
    assert env.camera.holds == 0 and env.mode.calls == ['claim', 'release']


def test_no_new_frame_for_two_seconds_and_a_wrong_size_say_so(tmp_path):
    env = _handheld_env('v1', tmp_path)
    assert env.svc.start('handheld')[0]
    env.camera.latest_frame = lambda max_age_s, wait_s=2.0: None
    env.clock.advance(1.0)
    env.svc.handheld_tick()
    assert env.svc.state()['handheld']['hint']['code'] != 'no_picture'
    env.clock.advance(1.5)
    env.svc.handheld_tick()
    hint = env.svc.state()['handheld']['hint']
    assert hint == {'code': 'no_picture', 'message_de': T.CAMERA_MISSING_DE}
    env.camera.latest_frame = _Camera().latest_frame
    env.size = (1280, 720)
    env.hand = HS.facing(env.lens, 960, 540, 0.4)
    env.clock.advance(0.2)
    env.svc.handheld_tick()
    assert env.svc.state()['handheld']['hint'] == {'code': 'image_size', 'message_de': T.IMAGE_SIZE_DE}
    assert env.svc._handheld.capture.looks == 0                      # a look of the wrong size is no look
    env.size = (W, H)
    _hold(env, env.hand)
    assert env.svc.state()['handheld']['photos'] == 1


@pytest.mark.parametrize('kind', KINDS)
def test_cancel_stops_the_handheld_step_writes_nothing_and_releases_everything(kind, tmp_path):
    env = _handheld_env(kind, tmp_path)
    before = env.svc.state()
    assert env.svc.start('handheld')[0]
    _hold(env, HS.facing(env.lens, 600, 800, 0.5))
    assert env.svc.cancel() == (True, SV.HANDHELD_STOPPED_DE)
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    assert env.camera.holds == 0 and env.mode.calls == ['claim', 'release']
    assert {k: v for k, v in env.svc.state().items() if k != 'camera'} == {
        k: v for k, v in before.items() if k != 'camera'}
    assert env.svc.cancel() is None
    n = len(env.detects)
    env.hand = HS.facing(env.lens, 900, 800, 0.5)
    env.svc.handheld_tick()                                         # a late tick of the stopped thread does nothing
    assert env.svc.state()['state'] == before['state'] and len(env.detects) == n


def test_after_a_failure_or_a_cancel_the_step_starts_again_from_nothing(tmp_path):
    """„noch einmal starten“: a failed run and a cancelled one leave nothing behind — the next start is a fresh
    capture (no photo, no area, the claim and the camera taken again) and completes to a written lens."""
    env = _handheld_env('v1', tmp_path)
    good = env.lens
    env.lens = HS.Lens(1180.0, 1.0, 959.5, 539.5, 0.03, -0.05)        # outside the band: the first run fails
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(24))
    assert env.svc.state()['code'] == 'handheld_failed'
    env.lens = good
    assert env.svc.start('handheld') == (True, T.handheld_running_de(0, 15))
    hand = env.svc.state()['handheld']
    assert hand['photos'] == 0 and hand['areas_done'] == [] and env.camera.holds == 1
    _hold(env, HS.facing(env.lens, 600, 800, 0.5))
    assert env.svc.state()['handheld']['photos'] == 1
    assert env.svc.cancel() == (True, SV.HANDHELD_STOPPED_DE)
    assert env.svc.start('handheld') == (True, T.handheld_running_de(0, 15))
    assert env.svc.state()['handheld']['photos'] == 0
    _complete(env, np.random.default_rng(37))
    assert env.svc.state()['code'] == 'handheld_done'
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is not None
    assert env.mode.calls == ['claim', 'release'] * 3 and env.camera.holds == 0


def test_cancel_during_the_solve_writes_nothing(tmp_path, monkeypatch):
    env = _handheld_env('v1', tmp_path)
    real = HH.solve

    def cancelled_meanwhile(photos, **kw):
        out = real(photos, **kw)
        assert env.svc.cancel() == (True, SV.HANDHELD_STOPPED_DE)
        return out
    monkeypatch.setattr(HH, 'solve', cancelled_meanwhile)
    before = env.svc.state()
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(36))
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    assert env.svc.state()['state'] == before['state'] and env.svc._handheld is None
    assert env.camera.holds == 0 and env.mode.calls == ['claim', 'release']


@pytest.mark.parametrize('kind', KINDS)
def test_the_handheld_step_is_refused_like_the_arm_check(kind, tmp_path):
    """No statement, legacy, no streaming camera: S4's sentences, nothing claimed or held. A refused claim (a
    program, a recording, …) answers its own sentence. A running arm check refuses it, and a running handheld
    step refuses the arm check, the mat check, the target confirmation, the skip and a second handheld step."""
    for camera, sentence in ((_Camera(profile=None), T.PROFILE_UNKNOWN_DE),
                             (_Camera(profile='legacy'), T.CAMERA_NOT_TOWER_DE),
                             (_Camera(state=dict(CAMERA_STATE, state='fault')), T.CAMERA_MISSING_DE)):
        env = _handheld_env(kind, tmp_path, camera=camera)
        assert env.svc.start('handheld') == (False, sentence)
        assert env.mode.calls == [] and env.camera.holds == 0
    refusal = 'Ein Workflow läuft gerade — bitte zuerst stoppen.'
    env = _handheld_env(kind, tmp_path, mode=_Mode((False, refusal)))
    assert env.svc.start('handheld') == (False, refusal)
    assert env.camera.holds == 0 and env.svc.state()['state'] == 'unknown'
    assert env.svc.start('handheld') == (False, refusal)            # never "already running"
    env = _handheld_env(kind, tmp_path)
    assert env.svc.start('arm_check')[0]
    assert env.svc.start('handheld') == (False, SV.ARM_CHECK_BUSY_DE)
    assert env.mode.calls == []
    env = _handheld_env(kind, tmp_path / 'b')
    assert env.svc.start('handheld')[0]
    for step in ('arm_check', 'mat_check', 'target_removed', 'handheld', 'skip_arm_check'):
        assert env.svc.start(step) == (False, SV.HANDHELD_BUSY_DE), step
    assert env.programs == [] and env.mode.calls == ['claim']


def test_the_handheld_step_moves_nothing(tmp_path):
    """Rule §2: the step starts no program and stops none; the arm is never asked to move."""
    env = _handheld_env('v1', tmp_path)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(37))
    assert env.programs == [] and env.stops == []
    with open(SV.__file__, encoding='utf-8') as f:
        tree = ast.parse(f.read())
    for name in ('start_handheld', 'handheld_tick', '_handheld_solve', '_handheld_loop', '_send_preview'):
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
        calls = {ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call)}
        assert not {'self._start_program', 'self._stop_program', 'self._start_internal'} & calls, (name, calls)


# ══════════════════════════════════════════════════════════════════════════
# the arm check and the skip that follow
# ══════════════════════════════════════════════════════════════════════════

def _spy_lens_prior(monkeypatch):
    seen = []
    real = AC.run

    def spy(*args, **kwargs):
        seen.append(kwargs.get('lens_prior'))
        return real(*args, **kwargs)
    monkeypatch.setattr(AC, 'run', spy)
    return seen


def _kb_lens(env):
    c = env.kit.cam
    return KB(c.f, c.a, c.cx, c.cy, c.k1, c.k2)


@pytest.mark.parametrize('kind', KINDS)
def test_the_next_arm_check_holds_the_handheld_lens_and_a_written_one_uses_it_up(kind, tmp_path, monkeypatch):
    """The arm check after a handheld step solves with that lens as its lens prior; once that arm check is
    written the handheld result is used up and the arm check after it solves the lens itself."""
    env = _Env(kind, calib_dir=tmp_path)
    data = _result_file(_kb_lens(env))
    HH.write(str(tmp_path), data)
    seen = _spy_lens_prior(monkeypatch)
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert _stored(env).status == 'ok', env.svc.state()
    assert seen == [data]
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert seen == [data, None]


@pytest.mark.parametrize('seed', range(6))
@pytest.mark.parametrize('kind', KINDS)
def test_a_following_arm_check_stores_the_handheld_lens_unchanged(kind, seed, tmp_path):
    """Through the service, the handheld step with the Kamera-Tafel and then the arm check on the same kit — the
    stored arm check's six lens parameters ARE the handheld lens (D89-1), and the arm check passes."""
    env = _handheld_env(kind, tmp_path, seed=seed)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng([seed, 23]))
    handheld = HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID)
    assert handheld is not None, env.svc.state()
    env.svc._detect = env.detect
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    got = _stored(env)
    assert got.status == 'ok', env.svc.state()
    assert got.data['kb'] == handheld['kb']


@pytest.mark.parametrize('kind', KINDS)
def test_a_refused_arm_check_keeps_the_handheld_lens_for_the_next_one(kind, tmp_path, monkeypatch):
    env = _Env(kind, calib_dir=tmp_path)
    data = _result_file(_kb_lens(env))
    HH.write(str(tmp_path), data)
    seen = _spy_lens_prior(monkeypatch)
    env.target_hidden_at = set(range(13, 20))
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert env.svc.state()['code'] == 'too_few_poses'
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) == data
    env.target_hidden_at = set()
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert _stored(env).status == 'ok', env.svc.state()
    assert seen == [data, data] and HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None


# ── the arm check never loops on a held lens that does not fit (owner decision 2026-11-30) ───────────────────

def _spy_solves(monkeypatch, refuse_free=None):
    """Every ``arm_check.run`` call as ``(lens held?, records, looks, code)``; ``refuse_free`` = a code the free
    solve is made to answer instead of its own result (the 'both fail' case)."""
    calls = []
    real = AC.run

    def spy(records, looks, **kwargs):
        held = kwargs.get('lens_prior') is not None
        r = real(records, looks, **kwargs)
        if not held and refuse_free is not None:
            r = AC._refusal(refuse_free, r.warnings_de, r.notes, r.droop_warning)
        calls.append((held, records, looks, r.code))
        return r
    monkeypatch.setattr(AC, 'run', spy)
    return calls


def _off_lens(env, f_factor):
    lens = _kb_lens(env)
    return _result_file(KB(lens.f * f_factor, lens.aspect, lens.cx, lens.cy, lens.k1, lens.k2))


@pytest.mark.parametrize('kind', KINDS)
def test_an_arm_check_refused_with_the_held_lens_is_solved_again_with_the_lens_free(kind, tmp_path, monkeypatch):
    """A handheld lens 8 % off the camera's fails the arm check's post-solve gates when held fixed; the SAME
    captured data (one program, no second motion) is solved once more with the lens free, passes, is written
    with the arm check's own lens, uses the handheld lens up and says so in the Protokoll — so the camera never
    loops between the arm check and „Kamera von Hand vermessen"."""
    env = _Env(kind, calib_dir=tmp_path)
    HH.write(str(tmp_path), _off_lens(env, 1.08))
    calls = _spy_solves(monkeypatch)
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert [held for held, *_ in calls] == [True, False]
    held_code, free_code = calls[0][3], calls[1][3]
    assert held_code != 'ok' and held_code not in SV.PRE_SOLVE_CODES, held_code
    assert free_code == 'ok'
    assert calls[0][1] is calls[1][1] and calls[0][2] is calls[1][2]       # the same photos, solved twice
    assert len(env.programs) == 1                                          # the arm moved once
    got = _stored(env)
    assert got.status == 'ok', env.svc.state()
    assert abs(got.data['kb']['f'] / _kb_lens(env).f - 1.0) <= 0.01
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    assert T.ARM_CHECK_LENS_FREED_DE in env.logs
    assert env.svc.state()['state'] == 'confirm_target_removed'


@pytest.mark.parametrize('kind', KINDS)
def test_when_the_free_solve_fails_too_the_held_refusal_stands_and_the_lens_is_kept(kind, tmp_path, monkeypatch):
    env = _Env(kind, calib_dir=tmp_path)
    data = _off_lens(env, 1.08)
    HH.write(str(tmp_path), data)
    calls = _spy_solves(monkeypatch, refuse_free='lens')
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert [(held, code) for held, _r, _l, code in calls] == [(True, calls[0][3]), (False, 'lens')]
    state = env.svc.state()
    assert state['state'] == 'needs_arm_check' and state['code'] == calls[0][3]
    assert _stored(env).status != 'ok'
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) == data
    assert T.ARM_CHECK_LENS_FREED_DE not in env.logs


@pytest.mark.parametrize('kind', KINDS)
def test_a_guard_margin_refusal_with_the_held_lens_is_solved_again_with_the_lens_free(kind, tmp_path, monkeypatch):
    """guard_margin judges the solved arm model, which a wrong held lens distorts too: its refusal is retried
    like a gate's."""
    env = _Env(kind, calib_dir=tmp_path)
    data = _result_file(_kb_lens(env))
    HH.write(str(tmp_path), data)
    held_f = data['kb']['f']
    real = SV.guard_margin

    def guard(calibration, profile, parts):
        if calibration['kb']['f'] == held_f:
            return False, 'held lens (test)'
        return real(calibration, profile, parts)
    monkeypatch.setattr(SV, 'guard_margin', guard)
    calls = _spy_solves(monkeypatch)
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert [(held, code) for held, _r, _l, code in calls] == [(True, 'ok'), (False, 'ok')]
    assert _stored(env).status == 'ok', env.svc.state()
    assert _stored(env).data['kb']['f'] != held_f
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None


@pytest.mark.parametrize('kind', KINDS)
def test_a_pre_solve_refusal_with_the_held_lens_is_not_solved_again(kind, tmp_path, monkeypatch):
    env = _Env(kind, calib_dir=tmp_path)
    data = _result_file(_kb_lens(env))
    HH.write(str(tmp_path), data)
    calls = _spy_solves(monkeypatch)
    env.target_hidden_at = set(range(13, 20))
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    assert [(held, code) for held, _r, _l, code in calls] == [(True, 'too_few_poses')]
    assert SV.PRE_SOLVE_CODES == ('too_few_poses', 'tags_hidden', 'fixture_hidden')


@pytest.mark.parametrize('kind', KINDS)
def test_a_handheld_lens_of_the_kamera_tafel_lets_the_arm_check_be_skipped(kind, tmp_path):
    """The skip consumes the new file unchanged: after the handheld step the skip finds the lens, measures the
    camera at the mat and uses the lens up."""
    env = _handheld_env(kind, tmp_path)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(38))
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is not None
    assert env.svc.state()['skip']['lens_ready'] is True
    env.svc._detect = env.detect
    env.target_attached = False
    ok, message = env.svc.start('skip_arm_check')
    assert ok, message
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None


# A handheld lens is held only under the camera_profile_id it was made under (the camera state's profile_id: the
# tower camera's derivation and platform), so the stored id and the streaming camera's must be the same text.
# (stored id, the camera state's id)
_OTHER_CAMERA = {'another_camera': ('ffffffffffff', CAMERA_STATE['profile_id']),
                 'stored_without_id': (None, CAMERA_STATE['profile_id']),
                 'camera_without_id': (CAMERA_STATE['profile_id'], None)}


@pytest.mark.parametrize('case', sorted(_OTHER_CAMERA))
@pytest.mark.parametrize('kind', KINDS)
def test_a_handheld_lens_of_another_camera_is_not_held(kind, case, tmp_path, monkeypatch):
    """(verifier finding B-2): a pending handheld lens 3 % off the camera's, made under ANOTHER camera profile id
    (or with the id unknown on either side), is not held in the next arm check — it solves its own lens and
    stores that under the streaming camera's id; the handheld file is left as it was."""
    stored_id, camera_id = _OTHER_CAMERA[case]
    env = _Env(kind, calib_dir=tmp_path, camera=_Camera(state=dict(CAMERA_STATE, profile_id=camera_id)))
    lens = _kb_lens(env)
    data = _result_file(KB(lens.f * 1.03, lens.aspect, lens.cx, lens.cy, lens.k1, lens.k2))
    data['camera_profile_id'] = stored_id
    HH.write(str(tmp_path), data)
    before = (tmp_path / 'calibration' / HH.FILE_NAME).read_bytes()
    seen = _spy_lens_prior(monkeypatch)
    assert env.svc.start('arm_check')[0]
    assert env.play() == 'finished'
    got = _stored(env)
    assert got.status == 'ok', env.svc.state()
    assert seen == [None]
    assert got.data['camera_profile_id'] == camera_id
    assert abs(got.data['kb']['f'] - lens.f) / lens.f <= 0.005
    assert (tmp_path / 'calibration' / HH.FILE_NAME).read_bytes() == before


# ══════════════════════════════════════════════════════════════════════════
# the node: the handheld step claims the calibration mode, the picture
# ══════════════════════════════════════════════════════════════════════════

def _mode_node():
    node = _StubNode('_claim_calibration_mode', '_assert_no_other_active', '_set_calibration_active')
    node._mode_lock = threading.Lock()
    for flag in ('on_recording', 'on_inference', 'is_training', 'on_calibration', 'on_workflow', 'on_manual',
                 'on_leader_teach', '_collision_active'):
        setattr(node, flag, False)
    return node


def test_the_node_claims_the_calibration_mode_for_the_handheld_step_alone():
    """The handheld step owns the robot like a calibration step: claimed under _mode_lock, refused by every
    other owner (a program, Handbetrieb, another calibration step) with that owner's sentence."""
    node = _mode_node()
    assert node._claim_calibration_mode() == (True, '')
    assert node.on_calibration is True
    assert node._claim_calibration_mode() == (False, 'Kalibrierung läuft gerade — bitte zuerst beenden.')
    node._set_calibration_active(False)
    node.on_workflow = True
    assert node._claim_calibration_mode() == (False, 'Ein Workflow läuft gerade — bitte zuerst stoppen.')
    assert node.on_calibration is False
    node.on_workflow, node.on_manual = False, True
    assert node._claim_calibration_mode()[0] is False and node.on_calibration is False


def test_the_node_hands_the_service_its_claim_its_release_and_its_picture():
    tree = ast.parse(_NODE_SRC)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_build_scene_calibration')
    kwargs = {k.arg: ast.unparse(k.value) for n in ast.walk(fn) if isinstance(n, ast.Call)
              and ast.unparse(n.func) == 'calibration_service.SceneCalibration' for k in n.keywords}
    assert kwargs['claim_mode'] == 'self._claim_calibration_mode'
    assert 'self._set_calibration_active(False)' in kwargs['release_mode']
    assert kwargs['preview'] == 'self._publish_calibration_preview'
    init = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_init_calibration_state')
    text = ast.unparse(init)
    assert "calibration_service.PREVIEW_TOPIC + '/compressed'" in text and 'CompressedImage' in text
    pub = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_publish_calibration_preview')
    text = ast.unparse(pub)
    assert 'calibration_preview.render(frame, tags, calibration_service.PREVIEW_SIZE)' in text
    assert "msg.format = 'jpeg'" in text
