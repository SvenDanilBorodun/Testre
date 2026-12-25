#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„Kamera mit der Tafel vermessen“ (spec 40 S4, decision D9's fallback; the Kamera-Tafel since 2.41.4, the board
resting on the table since release 2.41.8): the board, the table plan (its spots, their poses, what the
contract camera sees there past the arm, the reserves), the match against the spot, the rest rule and the median
photo with its own check, the skip, the hints, the ragged solve with the board's bow and print anisotropy (a
uniform print scale is unobservable), the result file, the service step with its live picture, and the arm check
and the skip that consume the lens.

The looks are synthetic and corner-level (``handheld_sim``): the board's 96 corners seen by a known
Kannala–Brandt camera, each tag's four corners rolled by one place (A14), the production detector's per-corner
error (0.2 px rms, measured on rendered boards in ``test_autocal_handheld_board.py``). The capture's own tests see
the board through the contract camera's nominal lens (:data:`NOMINAL`), the table student and the service through
a kit's true camera. The solve's tests keep the photo poses the 2.41.4 guided student took
(``fixtures/handheld_frozen_poses.json``). The rendered images and the real detector are the board file's.
"""

from __future__ import annotations

import ast
import errno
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
from child_path import with_path
from physical_ai_server.workflow import scene_fixture as SF
from physical_ai_server.workflow.autocal import arm_check as AC
from physical_ai_server.workflow.autocal import handheld as HH
from physical_ai_server.workflow.autocal import service as SV
from physical_ai_server.workflow.autocal import store as STORE
from physical_ai_server.workflow.autocal import tags as TG
from physical_ai_server.workflow.autocal import texts_de as T
from physical_ai_server.workflow.autocal.camera_model import KB
from test_autocal_service import _NODE_SRC, CAMERA_STATE, KINDS, _Camera, _Env, _stored, _StubNode

W, H = 1920, 1080
CAM_ID = CAMERA_STATE['profile_id']       # the streaming camera's id, the one _result_file's lens was made under
LENS = HS.Lens(1215.0, 1.0, 1005.0, 528.0, -0.16, -0.02)     # in LENS_BAND and away from its nominal (f -2.9 %, cx +25.5 px, cy -11.5 px, k1 -0.16), with room for the plate solve's f error (<= 1.6 % over 100 draws) inside the band (2.41.14; 2.41.12: f 1100, k1 0.06, k2 -0.08)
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


# The contract camera's own lens (the nominal one): a board resting exactly at a spot, seen through it, matches with
# no error at all. The capture's own tests use it; the kit cameras are the table student's and the service's.
NOMINAL = HS.Lens(*HH._LENS0)
_FROZEN = json.loads((Path(__file__).resolve().parent / 'fixtures' / 'handheld_frozen_poses.json')
                     .read_text(encoding='utf-8'))


def frozen_poses(name):
    """The TRUE board poses ``[(R, t), …]`` (camera frame) of the photos the 2.41.4 guided student took for one call
    site of this file, recorded with the 2.41.4 capture before the table plan replaced it
    (``fixtures/handheld_frozen_poses.json``): the solve's, the thread's and the result file's tests keep their
    photo source."""
    return [(np.asarray(R, dtype=np.float64), np.asarray(t, dtype=np.float64)) for R, t in _FROZEN['sets'][name]]


def still_photos(poses, rng, *, lens=LENS, board=None, target='board', kind='v1', spot=''):
    """One still look per pose (``look``, or ``plate_look`` with ``target='plate'``) → ``order_corners`` →
    ``fit_view`` → ``make_photo``; a view its own check refuses is left out (as the capture did). ``board``: a
    ``HS.Board``, or a callable drawing one per photo."""
    tgt = HH.board_target() if target == 'board' else HH.plate_target(kind)
    out = []
    for pose in poses:
        if target == 'board':
            seen = look(pose, rng, lens=lens, board=board() if callable(board) else board)
        else:
            seen = plate_look(pose, rng, kind, lens=lens)
        ordered = HH.order_corners(tgt, seen)
        if ordered is None:
            continue
        fit = HH.fit_view(tgt, *ordered)
        if fit.ok:
            out.append(HH.make_photo(tgt, fit, W, H, spot=spot))
    return out


def guided_photos(seed, **kw):
    """The photo set of the 2.41.4 guided student's ``seed`` (its frozen poses, each seen once)."""
    return still_photos(frozen_poses(f'guided_{seed}'), np.random.default_rng(seed), **kw)


def at_spot(spot, kind='v1', *, ray_deg=0.0, normal_deg=0.0, spin_deg=0.0):
    """The board resting at ``spot`` in the contract camera's frame (``look``'s pose through :data:`NOMINAL`): its
    centre's ray turned off the spot's by ``ray_deg`` and its normal by ``normal_deg`` (both about the axis ⟂ the
    ray and the normal), a flat board spun by ``spin_deg`` about its normal."""
    R, t = HH.spot_in_camera(spot, kind)
    side = np.cross(t, R[:, 2])
    if spin_deg:
        R = R @ _rot((0.0, 0.0, 1.0), spin_deg)
    return _rot(side, normal_deg) @ R, _rot(side, ray_deg) @ t


def rest(capture, pose, rng, *, looks=3, t0=0.0, dt=LOOK_S, lens=NOMINAL, **kw):
    """The board resting at ``pose`` for ``looks`` looks ``dt`` apart: every answer of ``offer``."""
    return [capture.offer(look(pose, rng, lens=lens, **kw), t0 + k * dt) for k in range(looks)]


def photograph(capture, rng, upto=None, t0=0.0):
    """Every current spot in turn, the board resting exactly there until its photo (until spot ``upto``); the time
    after."""
    t = t0
    while capture.spot is not None and capture.spot.name != upto:
        assert rest(capture, at_spot(capture.spot, capture.kind), rng, t0=t)[-1] == 'photo', capture.spot
        t += 10.0
    return t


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
    """Eight board tags resting at the spot are a view of the board; seven are not (``partial``). This arm's
    clip-on plate is never photographed (decision D1): alone in view it gives the hint ``plate_seen``; another
    arm's plate is nothing at all."""
    rng = np.random.default_rng(2)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    assert rest(capture, pose, rng, hide=BOARD_IDS[8:]) == [None, None, 'photo']        # 8 board tags
    capture = HH.Capture('v1')
    assert rest(capture, pose, rng, hide=BOARD_IDS[7:]) == [None] * 3                   # 7: none
    assert capture.hint(100.0) == ('partial', {}) and capture.progress()['match'] == 'partial'
    plate_pose = HS.facing(NOMINAL, 900, 500, 0.3)
    for kind in KINDS:
        capture = HH.Capture(kind)
        got = [capture.offer(plate_look(plate_pose, rng, kind, lens=NOMINAL), k * LOOK_S) for k in range(6)]
        assert got == [None] * 6 and capture.photos == [], kind
        assert capture.hint(100.0) == ('plate_seen', {}) and capture.progress()['match'] == 'plate_seen'
        other = 'omx' if kind == 'v1' else 'v1'
        capture = HH.Capture(kind)
        got = [capture.offer(plate_look(plate_pose, rng, kind, lens=NOMINAL, ids=SF.ARMS[other]['target_tag_ids']),
                             k * LOOK_S) for k in range(4)]
        assert got == [None] * 4 and capture.progress()['match'] == 'none', kind
        assert capture.hint(100.0)[0] == 'place_flat'


def test_with_the_board_and_the_plate_in_view_the_view_is_the_board():
    rng = np.random.default_rng(3)
    capture = HH.Capture('omx')
    plate = plate_look(HS.facing(NOMINAL, 300, 300, 0.3), rng, 'omx', lens=NOMINAL)
    pose = at_spot(capture.spot, 'omx')
    got = [capture.offer({**look(pose, rng, lens=NOMINAL), **plate}, k * LOOK_S) for k in range(3)]
    assert got[-1] == 'photo' and [p.target for p in capture.photos] == ['board']


def test_a_tag_at_the_image_border_is_left_out():
    """A tag whose corner lies within EDGE_MARGIN_PX of the border decodes with a wrong corner: it is not used."""
    rng = np.random.default_rng(4)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    seen = look(pose, rng, lens=NOMINAL, noise=0.0)
    left = min(seen, key=lambda t: seen[t][:, 0].min())
    shift = np.array([7.0 - float(seen[left][:, 0].min()), 0.0])     # its leftmost corner 7 px from the border
    got = []
    for k in range(3):
        one = look(pose, rng, lens=NOMINAL, noise=0.0)
        one[left] = one[left] + shift
        got.append(capture.offer(one, k * LOOK_S))
    assert got[-1] == 'photo' and left not in capture.photos[0].ids
    assert left not in capture.last_tags


# ══════════════════════════════════════════════════════════════════════════
# the table plan: the spots, their poses, what the camera sees there, the match
# ══════════════════════════════════════════════════════════════════════════

_PROFILE_OF = {'v1': 'v1_studio', 'omx': 'omx_full'}
# Table 5.2 of the spec, in the student's order: (name, kind, x_m, y_m, turn_deg, lean_deg) in F; P4, R1 and R3 at
# their 2.41.14 places (BUILD-SPEC P-8; before: P4 (0.15, -0.30), R1 (0.10, -0.20), R3 (0.05, 0.30)).
_PINNED_SPOTS = (
    ('P1', 'flat', 0.10, -0.25, 0.0, 90.0),
    ('P2', 'stand', 0.05, -0.25, 0.0, 30.0),
    ('P3', 'stand', 0.05, -0.30, 40.0, 30.0),
    ('P4', 'stand', 0.11, -0.30, -40.0, 50.0),
    ('P5', 'flat', 0.10, 0.35, 0.0, 90.0),
    ('P6', 'stand', 0.05, 0.25, -40.0, 30.0),
    ('P7', 'stand', 0.05, 0.20, 40.0, 30.0),
    ('P8', 'stand', 0.20, 0.25, 0.0, 50.0),
)
_PINNED_RESERVES = (
    ('R1', 'stand', 0.06, -0.20, 0.0, 50.0),
    ('R2', 'stand', 0.05, 0.25, 0.0, 30.0),
    ('R3', 'stand', 0.08, 0.28, 40.0, 50.0),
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


# The measured table (spec 5.3, the probes' exact rule, 30 px margin): 24 everywhere but P2 on the V1, and since
# 2.41.14's moved spots (BUILD-SPEC P-8: P4 and R1 came 4 cm nearer the arm's side) P4 22 and R1 21 on the V1 at the
# observation pose, every one above SPOT_MIN_TAGS (20).
_OBSERVE_SEEN = {('v1', 'P2'): 20, ('v1', 'P4'): 22, ('v1', 'R1'): 21}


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


# f.x − d.x of every turned spot (spec 5.2, measured; P4 and R3 at their 2.41.14 places, P-8): its sign says
# „nach hinten" (< 0) or „zum Roboter" (> 0).
_TURN_FX_MINUS_DX = {'P3': -0.52, 'P4': 0.68, 'P6': -0.29, 'P7': 0.55, 'R3': 0.62, 'R4': -0.08}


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
# the photo: a board resting in place, the median of its looks, checked on its own
# ══════════════════════════════════════════════════════════════════════════

# Every number the step chooses, pinned against a LITERAL.
_SHIPPED_NUMBERS = (
    ('BOARD_MIN_TAGS', 8), ('PLATE_MIN_TAGS', 6), ('EDGE_MARGIN_PX', 8.0),
    ('TAG_DROP_PX', 1.0), ('MAX_TAG_DROPS', 3), ('PHOTO_RMS_MAX_PX', 0.5),
    ('GRID_COLS', 4), ('GRID_ROWS', 3), ('AREA_MIN_CORNERS', 16), ('TILT_MIN_DEG', 20.0), ('HINT_EVENT_S', 1.5),
    ('RMS_MAX_PX', 0.5), ('VIEW_DROP_FACTOR', 2.0), ('VIEW_DROP_MIN_PX', 0.35), ('MAX_VIEW_DROPS', 3),
    ('MAX_RESUMES', 2),
    ('BOW_MAX_M', 0.008), ('QUALITY_VERY_GOOD_PX', 0.25), ('QUALITY_GOOD_PX', 0.35),
    ('FORMAT_VERSION', 1),
    # the table plan
    ('SPOT_RAY_TOL_DEG', 5.0), ('SPOT_NORMAL_TOL_DEG', 15.0), ('SPOT_CLOSE_FACTOR', 2.0), ('SPOT_MIN_TAGS', 20),
    ('SPOT_ARM_CLEAR_M', 0.03), ('ARM_LINK_RADIUS_M', 0.035), ('SHEET_HALF_M', (0.105, 0.1485)),
    ('REST_PX_S', 8.0), ('REST_LOOKS', 3), ('REST_S', 0.4), ('PHOTO_TRIES', 3), ('MIN_PHOTOS', 6),
    ('MIN_STAND_PHOTOS', 4), ('VIEW_ROTATION_DEG', 180),
    # spec 5.3: a corner's line of sight ends 1 cm short of it; the arm's clearance from 7 × 9 sheet samples
    ('_SIGHT_SHORT_M', 0.01), ('_SHEET_SAMPLES', (7, 9)),
    # the solve's layout: the lens (6) and the shared anisotropy; per photo a pose (6) and its own bow (3)
    ('_N_SHARED', 7), ('_N_PER_PHOTO', 9),
)


@pytest.mark.parametrize('name,value', _SHIPPED_NUMBERS)
def test_the_numbers(name, value):
    assert getattr(HH, name) == value


# 2.41.4's guided hand-held set: gone with the board on the table.
_GONE = ('STEADY_S', 'STEADY_LOOKS', 'STEADY_PX_S', 'NEW_MOVE_PX', 'NEW_TILT_DEG', 'NEW_DISTANCE_FRAC',
         'PHOTOS_REQUIRED', 'PHOTOS_MAX', 'TILT_PHOTOS', 'TILT_EDGES', 'NEAR_MAX_M', 'FAR_MIN_M', 'DISTANCE_PHOTOS',
         'is_new', 'needs', 'complete', 'fills_a_need', '_need_json', 'need_hint')


def test_the_names():
    assert HH.FILE_NAME == 'intrinsics_handheld.json'
    assert not [name for name in _GONE if hasattr(HH, name)]
    assert not [name for name in ('HANDHELD_AREA_ROWS_DE', 'HANDHELD_AREA_COLS_DE', 'HANDHELD_EDGES_DE',
                                  'HANDHELD_PHOTO_ENOUGH_DE', 'handheld_area_de') if hasattr(T, name)]


def test_a_resting_board_gets_its_photo_after_three_looks():
    """FAILS FIRST: a board in place gets its photo at the third look 0.2 s apart (0.4 s, REST_LOOKS and REST_S);
    two looks never, three looks over less than REST_S not yet (the fourth then); the same frame again is no look.
    The photo marks its spot done and the next spot is current."""
    rng = np.random.default_rng(5)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    assert rest(capture, pose, rng) == [None, None, 'photo']
    assert capture.photos[0].spot == 'P1' and capture.status['P1'] == 'done' and capture.spot.name == 'P2'
    assert HH.match_state(*capture.last_match) == 'in_place' and capture.in_place
    capture = HH.Capture('v1')
    assert rest(capture, pose, rng, looks=2) == [None, None]
    capture = HH.Capture('v1')
    assert rest(capture, pose, rng, dt=0.15) == [None] * 3                             # 0.3 s: too short
    assert capture.offer(look(pose, rng, lens=NOMINAL), 0.45) == 'photo'
    capture = HH.Capture('v1')
    assert rest(capture, pose, rng, looks=1) == [None]
    assert capture.offer(look(pose, rng, lens=NOMINAL), 0.0) is None and len(capture._streak) == 1


@pytest.mark.parametrize('px_s,photo', [(10.0, False), (7.9, True)])
def test_a_board_still_moving_gets_no_photo(px_s, photo):
    """A board still being slid (its tags move more than REST_PX_S between looks) never gets a photo, however long it
    stays in place; at 7.9 px/s it has come to rest."""
    rng = np.random.default_rng(6)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    got = [capture.offer(look(pose, rng, lens=NOMINAL, noise=0.0, shift=(px_s * k * LOOK_S, 0.0)), k * LOOK_S)
           for k in range(10)]
    assert ('photo' in got) is photo, got
    if not photo:
        assert capture.photos == [] and capture.hint(100.0) == ('in_place', {})


def test_the_photo_is_the_median_of_the_three_looks():
    """FAILS FIRST (mutation: the last look alone): the photo's pixels are each corner's median over the last
    REST_LOOKS looks of a resting board (the board does not move; the median halves the detector's noise)."""
    rng = np.random.default_rng(7)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    looks = [look(pose, rng, lens=NOMINAL, noise=0.15) for _ in range(3)]
    assert [capture.offer(one, k * LOOK_S) for k, one in enumerate(looks)][-1] == 'photo'
    target = HH.board_target()
    median = {t: np.median(np.stack([one[t] for one in looks]), axis=0) for t in looks[0]}
    ids, _points, pixels = HH.order_corners(target, median)
    photo = capture.photos[0]
    assert photo.ids == ids and np.abs(photo.pixels - pixels).max() < 1e-12
    assert np.abs(photo.pixels - HH.order_corners(target, looks[-1])[2]).max() > 0.05      # not the last look's


@pytest.mark.parametrize('ray,normal,state', [(7.0, 0.0, 'close'), (0.0, 22.0, 'close'), (14.0, 0.0, 'off'),
                                              (0.0, 40.0, 'off')])
def test_a_photo_out_of_place_is_never_taken(ray, normal, state):
    """A board resting ``close`` to the spot or ``off`` it: no photo however long it rests; the hint says „Fast …“
    or names the spot again."""
    rng = np.random.default_rng(8)
    for kind in KINDS:
        capture = HH.Capture(kind)
        pose = at_spot(capture.spot, kind, ray_deg=ray, normal_deg=normal)
        assert rest(capture, pose, rng, looks=8) == [None] * 8
        assert capture.photos == [] and capture.progress()['match'] == state and not capture.in_place
        assert capture.hint(100.0)[0] == ('close' if state == 'close' else 'place_flat'), kind


def test_both_captures_keep_their_own_stillness():
    """The arm check's capture still judges with ``arm_check.still_between`` (its constants unchanged); the
    table capture judges a resting board with its own rest rule (REST_PX_S) and calls none of it."""
    with open(SV.__file__, encoding='utf-8') as f:
        tree = ast.parse(f.read())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_target_look')
    assert '_ac.still_between' in {ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call)}
    assert (SV.CAPTURE_LOOKS, SV.LOOK_STABLE_PX) == (3, 0.4)
    with open(HH.__file__, encoding='utf-8') as f:
        names = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(ast.parse(f.read()))
                 if isinstance(n, (ast.Attribute, ast.Name))}
    assert not {'still_between', 'LOOK_STABLE_PX', 'CAPTURE_LOOKS'} & names
    assert {'REST_PX_S', 'REST_LOOKS', 'REST_S'} <= names


def test_a_smeared_photo_is_refused_and_says_so():
    """A photo whose own fit leaves more than PHOTO_RMS_MAX_PX (glare on the print, a camera out of focus) is
    unsharp: no photo, the spot stays current, the hint says so."""
    rng = np.random.default_rng(9)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    assert rest(capture, pose, rng, noise=1.5, dt=0.3) == [None, None, 'unsharp']
    assert capture.photos == [] and capture.rejected == {'unsharp': 1} and capture.tries == {'P1': 1}
    assert capture.spot.name == 'P1' and capture.last_refused_rms > HH.PHOTO_RMS_MAX_PX
    assert capture.hint(0.7) == ('unsharp', {})
    assert T.handheld_hint_de('unsharp') == ('Das Foto war nicht scharf – gleich noch ein Versuch. Mehr Licht hilft, '
                                             'Spiegelungen auf der Tafel stören.')


def test_an_unsharp_photo_says_so_and_after_three_offers_the_skip():
    """Every refused photo at a spot counts; while fewer than PHOTO_TRIES were refused the board in place reads
    „Passt!“ again after the event, from the PHOTO_TRIES-th on the hint offers „Diesen Platz überspringen“."""
    rng = np.random.default_rng(10)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    t = 0.0
    for k in range(1, HH.PHOTO_TRIES + 1):
        assert rest(capture, pose, rng, noise=1.5, dt=0.3, t0=t)[-1] == 'unsharp'
        assert capture.tries == {'P1': k} and capture.hint(t + 0.7) == ('unsharp', {})
        later = t + 0.6 + HH.HINT_EVENT_S + 0.01
        assert capture.hint(later) == (('unsharp_skip' if k >= HH.PHOTO_TRIES else 'in_place'), {}), k
        t += 5.0
    assert T.handheld_hint_de('unsharp_skip') == 'Hier gelingt kein scharfes Foto – drücke „Diesen Platz überspringen“.'
    assert capture.skip(t).name == 'R1' and capture.skipped == ('P1',)


def test_a_tag_far_off_the_photo_s_own_fit_is_dropped():
    """One tag with a wrong corner (a finger on its edge): dropped by the own check, the photo kept."""
    rng = np.random.default_rng(11)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    got = []
    for k in range(3):
        seen = look(pose, rng, lens=NOMINAL)
        seen[548] = seen[548] + np.array([[6.0, 0.0], [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]])
        got.append(capture.offer(seen, k * LOOK_S))
    assert got[-1] == 'photo'
    photo = capture.photos[0]
    assert photo.dropped == (548,) and 548 not in photo.ids and photo.rms_px <= HH.PHOTO_RMS_MAX_PX


# ══════════════════════════════════════════════════════════════════════════
# the skip, the drop, the hints and the state
# ══════════════════════════════════════════════════════════════════════════

# Every spot's clearance from the arm (m: the sheet's 7 × 9 samples to the arm's link segments minus the 35 mm
# capsule), at HOME and at the observation pose, both arms. Computed by ``spot_arm_clearance_m`` (2026-12-06) and
# equal, at its 1 mm rounding, to the probes' independent ``check_plan.py`` (``probes/final/check.log``); P4, R1 and
# R3 at their 2.41.14 places (BUILD-SPEC P-8, ``test/proofs_2_41_13/out/p8_spots.json``).
_CLEARANCES = {
    ('v1', 'home'): {'P1': 0.0669, 'P2': 0.2151, 'P3': 0.1755, 'P4': 0.2357, 'P5': 0.1667, 'P6': 0.0818,
                     'P7': 0.1713, 'P8': 0.1834, 'R1': 0.1699, 'R2': 0.1774, 'R3': 0.2516, 'R4': 0.0750},
    ('v1', 'obs'): {'P1': 0.0669, 'P2': 0.2151, 'P3': 0.1755, 'P4': 0.2357, 'P5': 0.1667, 'P6': 0.0851,
                    'P7': 0.1713, 'P8': 0.2561, 'R1': 0.1699, 'R2': 0.1774, 'R3': 0.2516, 'R4': 0.1614},
    ('omx', 'home'): {'P1': 0.0680, 'P2': 0.2014, 'P3': 0.1676, 'P4': 0.2373, 'P5': 0.1673, 'P6': 0.0761,
                      'P7': 0.1688, 'P8': 0.1618, 'R1': 0.1597, 'R2': 0.1565, 'R3': 0.2501, 'R4': 0.0815},
    ('omx', 'obs'): {'P1': 0.0680, 'P2': 0.2104, 'P3': 0.1691, 'P4': 0.2373, 'P5': 0.1673, 'P6': 0.0796,
                     'P7': 0.1688, 'P8': 0.2459, 'R1': 0.1650, 'R2': 0.1693, 'R3': 0.2501, 'R4': 0.1521},
}


@pytest.mark.parametrize('kind,pose', list(_CLEARANCES))
def test_every_spot_keeps_its_measured_clearance_from_the_arm(kind, pose):
    """FAILS FIRST (verification 2026-12-06: a clearance without the arm's 35 mm capsule passed every test): each
    spot's clearance is pinned to 0.2 mm."""
    joints = _home(kind) if pose == 'home' else _observe(kind)
    got = {s.name: HH.spot_arm_clearance_m(s, kind, joints) for s in list(HH.SPOTS) + list(HH.RESERVE_SPOTS)}
    assert got.keys() == _CLEARANCES[(kind, pose)].keys()
    for name, want in _CLEARANCES[(kind, pose)].items():
        assert got[name] == pytest.approx(want, abs=2e-4), (name, got[name], want)


def test_a_photo_needs_eight_tags_seen_in_all_three_looks():
    """FAILS FIRST (verification 2026-12-06: a photo from fewer common tags passed every test): three resting looks
    in place, every two of them sharing 8 tags (the rest rule holds) but only 4 tags common to all three — no photo
    and no refusal; three looks of the whole board then take it."""
    rng = np.random.default_rng(31)
    capture = HH.Capture('v1')
    pose = at_spot(capture.spot)
    ids = sorted(HH.board_target().ids)
    windows = (ids[0:12], ids[4:16], ids[8:20])
    assert len(set(windows[0]) & set(windows[1])) == 8 and len(set(windows[1]) & set(windows[2])) == 8
    assert len(set(windows[0]) & set(windows[1]) & set(windows[2])) == 4
    answers = []
    for k, keep in enumerate(windows):
        seen = look(pose, rng, lens=NOMINAL)
        answers.append(capture.offer({t: c for t, c in seen.items() if t in keep}, k * LOOK_S))
        assert capture.in_place, k
    assert answers == [None, None, None] and capture.photos == [] and capture.rejected['unsharp'] == 0
    assert rest(capture, pose, rng, t0=10.0)[-1] == 'photo' and len(capture.photos) == 1


def test_skip_marks_the_spot_and_takes_a_reserve_on_the_same_side():
    """FAILS FIRST (mutation: the other side first): a skipped spot is marked and the first unused usable reserve
    on ITS side takes the place right after it — R1 for P1 (no tower side), R2 for P5 (the tower side)."""
    rng = np.random.default_rng(12)
    capture = HH.Capture('v1')
    assert capture.plan == list(HH.SPOTS) and capture.skipped == ()
    assert capture.skip(5.0).name == 'R1'
    assert [s.name for s in capture.plan][:3] == ['P1', 'R1', 'P2']
    assert capture.status['P1'] == 'skipped' and capture.status['R1'] == 'open' and capture.skipped == ('P1',)
    code, fields = capture.hint(5.1)
    label = T.HANDHELD_SPOT_LABELS_DE['R1']
    assert (code, fields) == ('skipped', {'next': ('place_stand', {'k': 1, 'n': 8, 'label': label})})
    assert T.handheld_hint_de(code, **fields).startswith(f'Platz übersprungen. Platz 1 von 8 – {label}. Stelle ')
    t = photograph(capture, rng, upto='P5', t0=10.0)                     # R1, P2, P3, P4
    assert [p.spot for p in capture.photos] == ['R1', 'P2', 'P3', 'P4']
    assert capture.skip(t).name == 'R2'
    names = [s.name for s in capture.plan]
    assert names[names.index('P5') + 1] == 'R2' and capture.skipped == ('P1', 'P5')
    assert capture.photos_needed == 8 and capture.progress()['spot'] == names.index('R2')


def test_the_place_number_counts_only_the_places_the_run_takes():
    """„Platz k von n“: k counts the places up to the current one that are not skipped, so it never exceeds n —
    with a reserve taking a skipped spot's place the last place reads 8 of 8 (not 9 of 8), without a reserve left
    7 of 7 (not 8 of 7)."""
    rng = np.random.default_rng(12)
    capture = HH.Capture('v1')
    capture.skip(0.0)                                                     # P1 → R1
    assert capture.hint(10.0)[1]['k'] == 1 and capture.spot.name == 'R1'
    t = photograph(capture, rng, upto='P5', t0=10.0)                     # R1, P2, P3, P4
    capture.skip(t)                                                       # P5 → R2
    assert capture.spot.name == 'R2' and capture.hint(t + 10.0)[1] == {
        'k': 5, 'n': 8, 'label': T.HANDHELD_SPOT_LABELS_DE['R2']}
    t = photograph(capture, rng, upto='P8', t0=t + 10.0)                 # R2, P6, P7
    code, fields = capture.hint(t + 10.0)
    assert capture.spot.name == 'P8' and (fields['k'], fields['n']) == (8, 8), fields
    assert T.handheld_hint_de(code, **fields).startswith('Platz 8 von 8 – ')
    bare = HH.Capture('v1')
    bare._spare = []                                                      # no reserve left
    bare.skip(0.0)                                                        # P1, nothing takes its place
    assert bare.photos_needed == 7 and bare.spot.name == 'P2' and bare.hint(10.0)[1]['k'] == 1
    t = photograph(bare, rng, upto='P8', t0=10.0)
    assert bare.spot.name == 'P8' and (bare.hint(t + 10.0)[1]['k'], bare.photos_needed) == (7, 7)


def test_skip_without_reserves_ends_when_nothing_is_open():
    """Every spot skipped: the reserves are used up one by one (the other side's once none is left on a spot's
    own), then the capture is finished with nothing open — not enough photos; a skip then changes nothing."""
    capture = HH.Capture('omx')
    t = 0.0
    while capture.spot is not None:
        capture.skip(t)
        t += 1.0
    assert [s.name for s in capture.plan] == ['P1', 'R1', 'R2', 'R3', 'R4', 'P2', 'P3', 'P4', 'P5', 'P6', 'P7', 'P8']
    assert capture.finished and not capture.enough and capture.photos_needed == 0
    assert set(capture.skipped) == {s.name for s in _all_spots()}
    before = (list(capture.plan), dict(capture.status))
    assert capture.skip(t) is None and (capture.plan, capture.status) == before
    assert capture.hint(t + 100.0) == ('complete', {})


def test_drop_reopens_the_spots_of_the_dropped_photos():
    rng = np.random.default_rng(13)
    capture = HH.Capture('v1')
    photograph(capture, rng)
    assert capture.finished and capture.enough and [p.spot for p in capture.photos] == [s.name for s in HH.SPOTS]
    capture.drop([1, 3])
    assert [p.spot for p in capture.photos] == ['P1', 'P3', 'P5', 'P6', 'P7', 'P8']
    assert capture.status['P2'] == capture.status['P4'] == 'open' and capture.spot.name == 'P2'
    assert not capture.finished and capture.progress()['match'] == 'none' and capture._streak == []
    capture.note('needs_more', 500.0)
    assert capture.hint(500.1) == ('needs_more', {})
    assert T.handheld_hint_de('needs_more') == 'Ein paar Fotos passten nicht zu den anderen – bitte diese Plätze noch einmal.'
    photograph(capture, rng, t0=600.0)
    assert capture.finished and [p.spot for p in capture.photos][-2:] == ['P2', 'P4']


def test_the_hints():
    """Every state of the step → its hint code and its sentence (the place hint, nothing seen, part of the board,
    the gripper's plate, close, in place, the photo with the next spot, the next spot after the event, the solve
    sending the student back, complete)."""
    rng = np.random.default_rng(14)
    capture = HH.Capture('v1')
    p1, p2 = T.HANDHELD_SPOT_LABELS_DE['P1'], T.HANDHELD_SPOT_LABELS_DE['P2']
    assert capture.hint(0.0) == ('place_flat', {'k': 1, 'n': 8, 'label': p1})
    assert T.handheld_hint_de('place_flat', k=1, n=8, label=p1) == (
        'Platz 1 von 8 – Flach, neben dem Roboter auf der Seite ohne Turm. Lege die Tafel flach in den leuchtenden '
        'Rahmen, Marker nach oben.')
    capture.offer({}, 0.0)
    assert capture.hint(0.1)[0] == 'place_flat' and capture.progress()['match'] == 'none'
    pose = at_spot(capture.spot)
    capture.offer(look(pose, rng, lens=NOMINAL, hide=BOARD_IDS[5:]), 0.2)
    assert capture.hint(0.3) == ('partial', {})
    capture.offer(plate_look(HS.facing(NOMINAL, 900, 500, 0.3), rng, 'v1', lens=NOMINAL), 0.4)
    assert capture.hint(0.5) == ('plate_seen', {})
    capture.offer(look(at_spot(capture.spot, ray_deg=7.0), rng, lens=NOMINAL), 0.6)
    assert capture.hint(0.7) == ('close', {})
    capture.offer(look(at_spot(capture.spot, ray_deg=14.0), rng, lens=NOMINAL), 0.8)
    assert capture.hint(0.9) == ('place_flat', {'k': 1, 'n': 8, 'label': p1})
    capture.offer(look(pose, rng, lens=NOMINAL), 1.0)
    assert capture.hint(1.1) == ('in_place', {})
    capture.offer(look(pose, rng, lens=NOMINAL), 1.2)
    assert capture.offer(look(pose, rng, lens=NOMINAL), 1.4) == 'photo'
    code, fields = capture.hint(1.5)
    assert (code, fields) == ('photo', {'k': 1, 'n': 8, 'next': ('place_stand', {'k': 2, 'n': 8, 'label': p2})})
    assert T.handheld_hint_de(code, **fields) == (
        'Foto 1 von 8 – gut! Platz 2 von 8 – Stehend, Seite ohne Turm: Marker zur Kamera, steil. Stelle die Tafel mit '
        'der langen Kante in den leuchtenden Rahmen, Marker zur Kamera, und stütze sie hinten ab (ein Buch, ein '
        'Mäppchen oder ein Finger oben am Rand).')
    assert capture.hint(1.4 + HH.HINT_EVENT_S + 0.01) == ('place_stand', {'k': 2, 'n': 8, 'label': p2})
    capture.offer(look(pose, rng, lens=NOMINAL), 3.0)                      # still lying at P1: off for P2
    assert capture.hint(3.1)[0] == 'place_stand' and capture.progress()['match'] == 'off'
    photograph(capture, rng, t0=10.0)
    assert capture.hint(1000.0) == ('complete', {})
    assert T.handheld_hint_de('complete') == 'Fertig fotografiert – die Kamera wird jetzt vermessen, bitte kurz warten …'
    sentences = {
        'partial': 'Die Kamera sieht nur einen Teil der Tafel – lege sie ganz in den Rahmen und verdecke keine Marker.',
        'plate_seen': 'Das ist das Kalibrier-Ziel vom Greifer – für diesen Schritt brauchst du die Kamera-Tafel.',
        'close': 'Fast – schiebe oder drehe die Tafel noch etwas, bis die Marker grün werden.',
        'in_place': 'Passt! Das Foto kommt gleich …',
        'no_picture': T.CAMERA_MISSING_DE, 'image_size': T.IMAGE_SIZE_DE,
    }
    for code, text in sentences.items():
        assert T.handheld_hint_de(code) == text, code
    assert set(T.HANDHELD_HINTS_DE) == {'place_flat', 'place_stand', 'partial', 'plate_seen', 'close', 'in_place',
                                        'photo', 'unsharp', 'unsharp_skip', 'skipped', 'needs_more', 'complete',
                                        'no_picture', 'image_size'}
    fields = {'k': 2, 'n': 8, 'label': p2, 'next': ('complete', {})}
    for code in T.HANDHELD_HINTS_DE:
        text = T.handheld_hint_de(code, **fields)
        assert text and '{' not in text, code


def test_no_hint_tells_the_student_to_hold_still():
    """The board rests on the table and the robot waits for it: no HANDHELD_* sentence and no hint says „ruhig“,
    „still halten“ or anything of „wackeln“."""
    texts = []
    for name, value in vars(T).items():
        if name.startswith('HANDHELD_') and isinstance(value, str):
            texts.append(value)
        elif name.startswith('HANDHELD_') and isinstance(value, dict):
            texts += [v for v in value.values() if isinstance(v, str)]
    fields = {'k': 2, 'n': 8, 'label': T.HANDHELD_SPOT_LABELS_DE['P2'], 'next': ('complete', {})}
    texts += [T.handheld_hint_de(code, **fields) for code in T.HANDHELD_HINTS_DE]
    texts += [T.handheld_running_de(3, 8), T.handheld_running_de(8, 8)]
    assert len(texts) > 40
    for text in texts:
        low = text.lower()
        assert not any(word in low for word in ('ruhig', 'still halten', 'wackel')), text


def test_progress_carries_the_plan_the_spot_the_ghost_the_match_and_the_rotation():
    rng = np.random.default_rng(15)
    capture = HH.Capture('v1')
    p = capture.progress(0.0)
    assert set(p) == {'photos', 'photos_needed', 'plan', 'spot', 'ghost', 'match', 'view_rotation_deg', 'hint'}
    assert set(capture.progress()) == set(p) - {'hint'}
    assert (p['photos'], p['photos_needed'], p['spot'], p['match'], p['view_rotation_deg']) == (0, 8, 0, 'none', 180)
    assert [e['name'] for e in p['plan']] == [s.name for s in HH.SPOTS]
    for e, s in zip(p['plan'], HH.SPOTS):
        assert set(e) == {'name', 'kind', 'label_de', 'status', 'footprint', 'facing_deg'}
        assert e['kind'] == s.kind and e['label_de'] == T.HANDHELD_SPOT_LABELS_DE[s.name]
        assert len(e['footprint']) == 4 and np.allclose(e['footprint'], HH.spot_footprint_f(s), atol=5e-5)
        assert (e['facing_deg'] is None) == (s.kind == 'flat')
        if s.kind == 'stand':
            assert e['facing_deg'] == pytest.approx(HH.spot_facing_deg(s), abs=0.05)
    assert [e['status'] for e in p['plan']] == ['active'] + ['open'] * 7
    assert set(p['ghost']) == {'spot', 'kind', 'sheet', 'foot', 'image'}
    assert (p['ghost']['spot'], p['ghost']['kind'], p['ghost']['foot'], p['ghost']['image']) == (
        'P1', 'flat', None, [1920, 1080])
    assert p['hint'] == {'code': 'place_flat', 'message_de': T.handheld_hint_de(
        'place_flat', k=1, n=8, label=T.HANDHELD_SPOT_LABELS_DE['P1'])}
    json.dumps(p, allow_nan=False)
    rest(capture, at_spot(capture.spot), rng)
    p = capture.progress(100.0)
    assert [e['status'] for e in p['plan']][:3] == ['done', 'active', 'open'] and (p['spot'], p['photos']) == (1, 1)
    assert p['ghost']['spot'] == 'P2' and p['ghost']['kind'] == 'stand' and len(p['ghost']['foot']) == 2
    capture.skip(100.0)
    p = capture.progress(100.0)
    assert [e['name'] for e in p['plan']][:3] == ['P1', 'P2', 'R1']
    assert [e['status'] for e in p['plan']][:4] == ['done', 'skipped', 'active', 'open'] and p['photos_needed'] == 8
    json.dumps(p, allow_nan=False)
    while capture.spot is not None:
        capture.skip(200.0)
    p = capture.progress(200.0 + HH.HINT_EVENT_S + 0.01)
    assert p['spot'] is None and p['ghost'] is None and p['hint']['code'] == 'complete'
    json.dumps(p, allow_nan=False)


@pytest.mark.parametrize('kind', KINDS)
def test_the_ghost_is_where_the_contract_camera_sees_the_spot(kind):
    """The ghost is the sheet's four corners through the contract camera and the nominal lens (top-left,
    top-right, bottom-right, bottom-left), a standing spot's foot its bottom edge; every tag of the board resting
    there lies inside it; the state carries it rounded to 0.1 px."""
    from physical_ai_server.workflow.autocal import chain as CH
    from physical_ai_server.workflow.autocal import mat_check as MC
    ax = CH.BASE_AXIS_X[kind]
    R0, t0 = MC.contract_camera(ax)
    hx, hy = HH.SHEET_HALF_M
    for s in _all_spots():
        R, c = HH.spot_pose(s, ax)
        corners = np.array([c + R[:, 0] * a + R[:, 1] * b for a, b in ((hx, hy), (hx, -hy), (-hx, -hy), (-hx, hy))])
        want = MC.project(corners, R0, t0, HH._LENS0)
        got = HH.spot_outline_px(s, kind)
        assert np.allclose(got['sheet'], want, atol=1e-9), s.name
        assert got['foot'] == ([got['sheet'][3], got['sheet'][2]] if s.kind == 'stand' else None), s.name
        tags = MC.project(HS.Board().points() @ R.T + c, R0, t0, HH._LENS0)
        quad = np.asarray(got['sheet'])
        edges = np.roll(quad, -1, axis=0) - quad
        cross = edges[None, :, 0] * (tags[:, None, 1] - quad[None, :, 1]) - edges[None, :, 1] * (tags[:, None, 0]
                                                                                                - quad[None, :, 0])
        assert np.all(cross > 0) or np.all(cross < 0), s.name                       # inside the convex quad
    capture = HH.Capture(kind)
    ghost = capture.progress()['ghost']
    raw = HH.spot_outline_px(capture.spot, kind)
    assert ghost['sheet'] == [[round(u, 1), round(v, 1)] for u, v in raw['sheet']]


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


def _photos_of(poses, board, rng, lens=LENS):
    """The SAME physical poses with another print (``board``): each seen once (:func:`still_photos`)."""
    return still_photos(poses, rng, lens=lens, board=board)


@pytest.mark.parametrize('scale', [0.85, 0.92, 1.08, 1.15])
def test_the_solve_cannot_see_a_uniform_print_scale(scale):
    """FAILS FIRST without per-photo poses: a board printed at ``scale`` and held at ``scale`` × each distance
    images EXACTLY like the 100 % board (a pinhole and a radial lens see directions only), so the solve with the
    nominal geometry answers the same lens — whatever the print — to the solver's tolerance."""
    poses = frozen_poses('true_21')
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
    poses = frozen_poses('true_21')
    got = HH.solve(_photos_of(poses, HS.Board(sx=scale, sy=scale), np.random.default_rng(22)))
    assert got.ok, got.code
    _lens_ok(got)


@pytest.mark.parametrize('aniso', [0.003, 0.005])
def test_a_print_stretched_in_one_direction_is_a_parameter_of_the_solve(aniso):
    """A print 0.3 or 0.5 % longer along the board's x than its y: the solve finds the anisotropy and the lens
    stays within the tolerance; held at zero, the same photos put the focal length off by several pixels."""
    poses = frozen_poses('true_21')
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
            free[6] = False                       # the shared anisotropy (``handheld._solve_once``'s layout)
        if bow:
            free[HH._N_SHARED:].reshape(-1, HH._N_PER_PHOTO)[:, 6:] = False      # every photo's own bow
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
    poses = frozen_poses('true_21')
    photos = _photos_of(poses, HS.Board(b_yy=bow_mm / 1000.0), np.random.default_rng(24))
    got = HH.solve(photos)
    assert got.ok, (got.code, got.rms_px, got.bow_m)
    assert got.bow_m * 1000.0 == pytest.approx(bow_mm, abs=0.5)
    _lens_ok(got)
    flat = _solve_without(photos, bow=True)
    assert abs(flat['f'] - LENS.f) / LENS.f > 0.01, flat


def test_a_board_bent_beyond_eight_millimetres_is_refused_as_not_flat():
    poses = frozen_poses('true_21')
    photos = _photos_of(poses, HS.Board(b_yy=0.012), np.random.default_rng(25))
    got = HH.solve(photos)
    assert not got.ok and got.code == 'not_flat' and got.bow_m > HH.BOW_MAX_M
    assert got.message_de == T.HANDHELD_FAILED_BY_REASON_DE['not_flat']


def test_one_photo_bent_beyond_eight_millimetres_among_flat_ones_is_refused_as_not_flat():
    """FAILS FIRST (verification 2026-12-06: judging the photos' mean bow passed every test): the bow is per photo
    and so is the gate — the table plan's eight photos, seven of a flat board and one of the board bent 12 mm
    (each passing its own check), are refused as „nicht flach genug“."""
    rng = np.random.default_rng(28)
    photos = [still_photos([at_spot(sp)], rng, spot=sp.name,
                           board=HS.Board(b_yy=0.012 if sp.name == 'P3' else 0.0))[0] for sp in HH.SPOTS]
    assert [p.spot for p in photos] == [sp.name for sp in HH.SPOTS]
    got = HH.solve(photos, allow_more=False)
    assert not got.ok and got.code == 'not_flat' and got.bow_m > HH.BOW_MAX_M, (got.code, got.bow_m, got.dropped)
    assert got.dropped == () and got.message_de == T.HANDHELD_FAILED_BY_REASON_DE['not_flat']


def test_a_board_that_bends_differently_in_every_photo_still_measures_the_lens():
    """The board is in another physical state at every spot (lying, or standing where thin cardboard sags and a
    sheet curls), so the solve gives every photo its own bow: photos bent ±4 mm by turns, each passing its own
    check, still measure the lens (eight noise draws: f within 0.5 %, the whole image within 1.5 px)."""
    poses = frozen_poses('true_21')
    for seed in range(26, 34):
        rng = np.random.default_rng(seed)
        photos = still_photos(poses, rng, board=lambda: HS.Board(b_yy=float(rng.choice([-0.004, 0.004]))))
        assert all(p.rms_px <= HH.PHOTO_RMS_MAX_PX for p in photos)
        got = HH.solve(photos, allow_more=False)
        assert got.ok and got.code == 'ok' and all(got.gates.values()), (seed, got.code, got.rms_px)
        _lens_ok(got)


def test_photos_out_of_line_on_the_last_try_blame_the_board_but_never_the_plate():
    """Every photo passed its own check, yet some do not fit the others: the solve drops them; a set no longer
    ``enough`` sends the student back (``needs_more``) and, on the last try, reads „nicht flach genug“ for the
    Kamera-Tafel. A set of the rigid clip-on plate alone has no board to blame: it reads „unscharf“ (``rms``). (The
    capture no longer photographs the plate, decision D1; the solve keeps its support.)"""
    noise = np.random.default_rng(2)

    def spoiled(photos, indices):
        return [p._replace(pixels=p.pixels + noise.normal(0.0, 2.0, p.pixels.shape)) if k in indices else p
                for k, p in enumerate(photos)]
    rng = np.random.default_rng(28)
    board = [still_photos([at_spot(sp)], rng, spot=sp.name)[0] for sp in HH.SPOTS]
    got = HH.solve(spoiled(board, (1, 2, 3)), allow_more=False)
    assert not got.ok and got.code == 'not_flat' and set(got.dropped) == {1, 2, 3}, (got.code, got.dropped)
    assert got.message_de == T.HANDHELD_FAILED_BY_REASON_DE['not_flat']
    plate = still_photos(frozen_poses('plate_omx_30')[:7], np.random.default_rng(30), target='plate', kind='omx')
    assert len(plate) == 7 and {p.target for p in plate} == {'plate'}
    got = HH.solve(spoiled(plate, (1, 4)), allow_more=False)
    assert not got.ok and got.code == 'rms' and set(got.dropped) == {1, 4}, (got.code, got.dropped)
    assert got.message_de == T.HANDHELD_FAILED_BY_REASON_DE['rms']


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
    """The table plan's eight photos (through LENS), three standing ones out of line: the solve drops them
    (MAX_VIEW_DROPS) and five are left — not ``enough`` (D7) — so the answer sends the student back to those
    spots. With two out of line six are left, four of them standing: enough, the rest solves."""
    rng = np.random.default_rng(28)
    clean = [still_photos([at_spot(s)], rng, spot=s.name)[0] for s in HH.SPOTS]
    assert [p.spot for p in clean] == [s.name for s in HH.SPOTS]
    noise = np.random.default_rng(2)

    def spoiled(indices):
        return [p._replace(pixels=p.pixels + noise.normal(0.0, 2.0, p.pixels.shape)) if k in indices else p
                for k, p in enumerate(clean)]
    got = HH.solve(spoiled((1, 2, 3)))
    assert not got.ok and got.code == 'needs_more' and set(got.dropped) == {1, 2, 3}, (got.code, got.dropped)
    assert got.message_de == T.HANDHELD_NEEDS_MORE_DE
    got = HH.solve(spoiled((1, 2)))
    assert got.ok and set(got.dropped) == {1, 2}, (got.code, got.dropped)


# 2.41.14 (P4): one lens per LENS_BAND range, the nominal lens with ONE parameter beyond its range (2.41.12's two
# cases, f 1180 and a principal point 80 px off with k1 0.03, now lie inside f's range and refuse only by k1);
# photographed at the 2.41.4 call sites' frozen poses.
_OUTSIDE_THE_BAND = (
    ('lens_f', 'lens_f_29', HS.Lens(1120.0, 1.0, 979.5, 539.5, -0.135, -0.005)),       # f below 1150
    ('lens_f', 'lens_f_29', HS.Lens(1330.0, 1.0, 979.5, 539.5, -0.135, -0.005)),       # f above 1300
    ('lens_cx', 'lens_pp_29', HS.Lens(1251.0, 1.0, 1060.0, 539.5, -0.135, -0.005)),    # cx beyond 1039.5
    ('lens_cy', 'lens_pp_29', HS.Lens(1251.0, 1.0, 979.5, 595.0, -0.135, -0.005)),     # cy beyond 579.5
    ('lens_aspect', 'lens_f_29', HS.Lens(1251.0, 1.025, 979.5, 539.5, -0.135, -0.005)),  # aspect beyond 1.015
    ('lens_k1', 'lens_f_29', HS.Lens(1251.0, 1.0, 979.5, 539.5, -0.02, -0.005)),       # k1 above -0.05
    ('lens_k2', 'lens_f_29', HS.Lens(1251.0, 1.0, 979.5, 539.5, -0.135, 0.08)),        # k2 above 0.05
    ('lens_k2', 'lens_f_29', HS.Lens(1251.0, 1.0, 979.5, 539.5, -0.135, -0.08)),       # k2 below -0.05
)


@pytest.mark.parametrize('gate,poses,lens', _OUTSIDE_THE_BAND)
def test_a_lens_outside_the_lens_gates_is_refused(gate, poses, lens):
    result = HH.solve(still_photos(frozen_poses(poses), np.random.default_rng(29), lens=lens))
    assert result.rms_px <= HH.RMS_MAX_PX
    assert not result.ok and result.code == 'lens' and result.message_de == T.HANDHELD_FAILED_BY_REASON_DE['lens']
    assert [g for g, ok in result.gates.items() if not ok] == [gate], result.gates


def test_the_solve_still_takes_photos_of_the_plate():
    """The solve's plate support (decision D1: the capture photographs the board only, so no student reaches this
    path): this arm's clip-on plate seen at the 2.41.4 guided poses solves through every gate on each of these eight
    noise draws, f within 2 % (median within 0.8 %; over 200 draws f reaches 2.04 % and the image p95 15.4 px). Fifteen photos of a 7 cm plate fix the lens only loosely — over 32 draws
    (measured 2026-12-06) f median 0.55 %, worst 1.38 %, the whole image (p95) median 4.1 px, worst 10.4 px — so
    the bounds only catch a broken solve; the board's own tests carry the precision."""
    poses = frozen_poses('plate_omx_30')
    f_errs = []
    for seed in range(30, 38):
        photos = still_photos(poses, np.random.default_rng(seed), target='plate', kind='omx')
        assert len(photos) == len(poses) and {p.target for p in photos} == {'plate'}
        result = HH.solve(photos)
        assert result.ok and all(result.gates.values()), (seed, result.code, result.kb)
        f_errs.append(abs(result.kb['f'] - LENS.f) / LENS.f)
        assert f_errs[-1] <= 0.02 and HS.lens_error(result.kb, LENS)[1] <= 15.0, (seed, f_errs[-1], result.kb)
    assert float(np.median(f_errs)) <= 0.008, f_errs


_TABLE_CAMERA = HS.Camera(look_hz=5.0, exposure_s=0.033, readout_s=0.025, detector_px=0.30)     # the probes' 'real'
_TABLE_SEEDS = range(700, 706)


@pytest.mark.parametrize('kind', KINDS)
def test_the_table_student_measures_the_lens(kind):
    """FAILS FIRST: the non-oracle table student (``handheld_sim.table_session``: it lays or stands the board at each
    shown spot off by ±4 cm / ±10° until the robot's match says in place, the board resting, the arm at HOME
    hiding what it hides) on six kit cameras through their TRUE lenses: every session photographs the plan and
    solves through every gate, f within 0.9 %, the whole image within 7.0 px (p95), and the six kits' median
    within 2.5 px. The bounds sit above the distribution, not on it: 200 kit cameras per arm (2026-12-06, the
    per-photo bow) read f worst 0.60 %, the image p95 median 1.44 / p99 4.09 / worst 4.39 px; a solve that goes
    wrong moves the median (a board sagging 2 mm under a shared bow: ~7 px)."""
    p95s = []
    for seed in _TABLE_SEEDS:
        got = HS.table_session(kind, seed, camera=_TABLE_CAMERA, joints=_home(kind))
        r = got.result
        assert got.capture.finished and got.capture.enough, (seed, got.skipped, got.tries)
        assert got.skipped == (), (seed, got.skipped, got.tries)   # no spot out of reach (1200 sessions: none)
        assert r is not None and r.ok and all(r.gates.values()), (seed, r and r.code)
        f_err = abs(r.kb['f'] - got.lens.f) / got.lens.f
        p95 = HS.lens_error(r.kb, got.lens)[1]
        print(f'{kind} kit {seed}: {len(got.photos)} photos, skipped {got.skipped}, |df|/f {100 * f_err:.2f} %, '
              f'lens p95 {p95:.2f} px, {got.seconds:.0f} s')
        assert f_err <= 0.009 and p95 <= 7.0, (seed, f_err, p95)
        p95s.append(p95)
    assert float(np.median(p95s)) <= 2.5, p95s


def _sags_when_standing(mm):
    """The board flat on the table, bent by ``mm`` at its grid's ends whenever it stands (thin cardboard)."""
    return lambda spot, _rng: HS.Board(b_yy=0.0 if spot.kind == 'flat' else mm / 1000.0)


def _curls_each_time(mm):
    """A sheet bent by ±``mm`` at its grid's ends, the sign drawn at every placement."""
    return lambda _spot, rng: HS.Board(b_yy=float(rng.choice([-mm, mm])) / 1000.0)


@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('shape', ['sags_2mm', 'curls_3mm'])
def test_a_board_whose_shape_changes_between_spots_still_measures_the_lens(kind, shape):
    """The table student with a board that is flat when it lies but sags 2 mm when it stands, or one that curls
    ±3 mm differently at every placement, on the six kit cameras: every session photographs the plan and solves
    through every gate, f within 0.9 %, the whole image within 7.0 px (p95), the six kits' median within 2.5 px.
    200 kit cameras per arm (2026-12-06): sagging f worst 0.56 %, p95 median 1.44 / worst 5.39 px; curling f worst
    0.73 %, p95 median 1.51 / worst 5.88 px. With ONE bow shared by all photos the lens absorbed the difference
    (2 mm of sag: p95 typically ~7 px, 31 of 32 sessions beyond 0.6 % / 4 px, every gate passed), so this test
    fails on a shared bow."""
    board = _sags_when_standing(2.0) if shape == 'sags_2mm' else _curls_each_time(3.0)
    p95s = []
    for seed in _TABLE_SEEDS:
        got = HS.table_session(kind, seed, camera=_TABLE_CAMERA, joints=_home(kind), board=board)
        r = got.result
        assert got.capture.finished and got.capture.enough, (seed, got.skipped, got.tries)
        assert got.skipped == (), (seed, got.skipped, got.tries)   # no spot out of reach (1200 sessions: none)
        assert r is not None and r.ok and all(r.gates.values()), (seed, r and r.code)
        f_err = abs(r.kb['f'] - got.lens.f) / got.lens.f
        p95 = HS.lens_error(r.kb, got.lens)[1]
        print(f'{kind} {shape} kit {seed}: |df|/f {100 * f_err:.2f} %, lens p95 {p95:.2f} px, bow {1000 * r.bow_m:.1f} mm')
        assert f_err <= 0.009 and p95 <= 7.0, (seed, f_err, p95)
        p95s.append(p95)
    assert float(np.median(p95s)) <= 2.5, p95s


@pytest.mark.parametrize('kind', KINDS)
def test_the_fewest_photos_still_measure_the_lens(kind):
    """D7's floor: six photos, four of them standing — the two flat spots and each side's two steep standing ones
    (the table student skips P4 and P8 and every reserve) — on the six kit cameras: the capture says ``enough``,
    every gate, f within 0.9 %, the whole image within 8.0 px (p95), the six kits' median within 3.0 px. Measured
    2026-12-06: these six spots on 200 kit cameras per arm f worst 0.62 %, p95 median 1.63 / worst 5.83 px; every
    6-of-8 subset of a session on 32 kit cameras (896 sets) f worst 0.70 %, p95 worst 7.6 px."""
    six = ('P1', 'P2', 'P3', 'P5', 'P6', 'P7')
    p95s = []
    for seed in _TABLE_SEEDS:
        got = HS.table_session(kind, seed, camera=_TABLE_CAMERA, joints=_home(kind), only=six)
        assert [p.spot for p in got.photos] == list(six) and got.capture.enough, seed
        r = got.result
        assert r is not None and r.code == 'ok' and all(r.gates.values()), (seed, r and r.code)
        f_err = abs(r.kb['f'] - got.lens.f) / got.lens.f
        p95 = HS.lens_error(r.kb, got.lens)[1]
        print(f'{kind} kit {seed}: |df|/f {100 * f_err:.2f} %, lens p95 {p95:.2f} px')
        assert f_err <= 0.009 and p95 <= 8.0, (seed, f_err, p95)
        p95s.append(p95)
    assert float(np.median(p95s)) <= 3.0, p95s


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
    code = with_path(_SOLVE_CPU_CHILD, here, here.parent, *sys.path)
    child = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True,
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


@pytest.mark.parametrize('gone_already', [False, True])
def test_a_lens_that_is_used_up_does_not_come_back_from_memory(tmp_path, monkeypatch, gone_already):
    """FAILS FIRST (C4-11b; on ``release/2.41`` since 2.41.16): the store answers with what it knows while a file gives no
    answer, and a lens was deleted past it."""
    data = _result_file()
    HH.write(str(tmp_path), data)

    def refuse(path, *_how, **_more):
        raise OSError(errno.EMFILE, 'Too many open files', str(path))
    with monkeypatch.context() as patch:
        patch.setattr(STORE, 'open', refuse, raising=False)
        assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) == data
        if gone_already:                                           # somebody was faster: that it is not there is known all the same
            os.unlink(tmp_path / 'calibration' / 'intrinsics_handheld.json')
        HH.discard(str(tmp_path))
        assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None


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
    # 11 of the 12 image areas: 2.41.14's in-band test lens (f 1215, the 2.41.12 one f 1100) puts the frozen
    # guided set's board into 11 of them (every candidate in-band lens tried, f 1215 to 1290, gives 11)
    assert q['views'] == len(photos) and q['cells'] == 11 and q['rms_px'] == result.rms_px
    assert q['board_views'] == len(photos) and q['plate_views'] == 0 and q['dropped'] == 0
    assert q['grade'] == result.quality and 'bow_mm' in q and 'anisotropy' in q
    assert q['spots'] == [''] * len(photos) and q['skipped'] == []            # the frozen set: photos without spots
    json.dumps(data, allow_nan=False)
    named = [p._replace(spot=f'P{k % 8 + 1}') for k, p in enumerate(photos)]
    data = HH.result_dict(result, named, camera_profile_id='0123456789ab', image_size=(W, H),
                          created_utc='2026-11-20T09:00:00Z', skipped=('P3', 'R1'))
    assert data['quality']['spots'] == [p.spot for p in named] and data['quality']['skipped'] == ['P3', 'R1']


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
        env.svc._preview = lambda frame, tags, matched=False: env.previews.append((frame, dict(tags), matched))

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


def _at_current_spot(env, spot=None, spin=0.0):
    """The board resting exactly at ``spot`` (default the capture's current one) in the kit's true camera frame."""
    return HS.camera_pose(env.kit, spot or env.svc._handheld.capture.spot, spin)


_PLACING = HS.TableStudent(sig_pos_m=0.01, sig_deg=3.0)


def _place(env, rng, tries=30):
    """The student lays the board at the current spot — exactly, then (the kit camera is not the contract one)
    again and again a little off — until its photo is taken: ``True``, or ``False`` when it never was."""
    spot = env.svc._handheld.capture.spot
    for k in range(tries):
        placed, spin = (spot, 0.0) if k == 0 else HS.placed_spot(spot, rng, _PLACING)
        _hold(env, _at_current_spot(env, placed, spin))
        run = env.svc._handheld
        if run is None or run.solving or run.capture.spot is not spot:
            return True
    return False


def _complete(env, rng):
    """The table student through the whole plan; the step then solves on its worker thread."""
    for _ in range(40):
        run = env.svc._handheld
        if run is None or run.solving:
            return
        assert _place(env, rng), run.capture.spot
    raise AssertionError('the table plan did not complete')


@pytest.mark.parametrize('kind', KINDS)
def test_the_handheld_step_claims_the_mode_holds_the_camera_and_shows_the_live_picture(kind, tmp_path):
    """FAILS FIRST: /calibration/start step handheld claims the node's calibration mode, holds the studio camera,
    starts the capture thread and states handheld_running with the table plan; the state names the live picture's
    topic, and every look sends that frame and ITS tags to the node, at most 5 a second."""
    env = _handheld_env(kind, tmp_path)
    assert 'handheld' in SV.STEPS
    assert env.svc.start('handheld') == (True, T.handheld_running_de(0, 8))
    assert env.mode.calls == ['claim'] and env.camera.holds == 1
    assert SV.CAPTURE_THREAD in env.threads
    state = env.svc.state()
    assert (state['state'], state['code'], state['message_de']) == (
        'handheld_running', 'handheld_running', T.handheld_running_de(0, 8))
    hand = state['handheld']
    assert hand['photos'] == 0 and hand['photos_needed'] == 8 and [e['name'] for e in hand['plan']] == [
        s.name for s in HH.SPOTS]
    assert hand['preview'] == {'topic': '/edubotics/calibration_preview', 'width': 960, 'height': 540}
    assert hand['hint'] == {'code': 'place_flat', 'message_de': T.handheld_hint_de(
        'place_flat', k=1, n=8, label=T.HANDHELD_SPOT_LABELS_DE['P1'])}
    pose = _at_current_spot(env)
    _hold(env, pose)
    state = env.svc.state()
    assert state['message_de'] == T.handheld_running_de(1, 8) and state['handheld']['photos'] == 1
    assert state['handheld']['hint']['code'] == 'photo'
    assert set(env.detects) == {None}                               # full-frame looks: the hand is anywhere
    assert len(env.previews) == 4
    frame, tags, matched = env.previews[-1]
    assert isinstance(frame, type(env.camera.latest_frame(1.0)[0])) and set(tags) == set(BOARD_IDS)
    assert [m for _f, _t, m in env.previews] == [True, True, True, False]   # photographed, then off the next spot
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
    for frame, tags, _matched in env.previews:
        mine = per_frame[id(frame)]
        assert set(tags) == set(mine) and len(tags) >= HH.BOARD_MIN_TAGS
        assert all(np.array_equal(np.asarray(tags[t]), mine[t]) for t in tags)
    centres = [np.mean(np.concatenate(list(t.values())), axis=0)[0] for _f, t, _m in env.previews]
    assert centres == sorted(centres) and centres[-1] - centres[0] > 600     # it really moved


def test_without_a_preview_sink_the_state_names_no_picture(tmp_path):
    env = _handheld_env('v1', tmp_path, preview=False)
    assert env.svc.start('handheld')[0]
    assert 'preview' not in env.svc.state()['handheld']


@pytest.mark.parametrize('kind', KINDS)
def test_a_full_handheld_run_writes_the_lens_and_asks_for_the_arm_check(kind, tmp_path):
    """FAILS FIRST: the table plan -> the solve on a worker thread -> intrinsics_handheld.json with the camera's
    lens and the spots; the state says „Kamera vermessen (Qualität: …)“; camera and mode released."""
    env = _handheld_env(kind, tmp_path)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(23))
    assert env.threads.count(SV.WORK_THREAD) == 1
    got = HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID)
    assert got is not None and got['quality']['views'] == 8
    assert got['quality']['spots'] == [s.name for s in HH.SPOTS] and got['quality']['skipped'] == []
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
    """A lens whose focal length lies outside the contract's band (f 1330 > 1300; 2.41.12's f 1180 is inside
    2.41.14's band): the set completes, the solve refuses it, nothing is written, the state and the Protokoll say
    why."""
    env = _handheld_env(kind, tmp_path)
    env.lens = HS.Lens(1330.0, 1.0, 979.5, 539.5, -0.135, -0.005)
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
            assert _place(env, rng)
        run = env.svc._handheld
        assert run is not None and not run.solving and not run.closed and run.resumes == resume
        assert env.threads.count(SV.CAPTURE_THREAD) == 1 + resume
        state = env.svc.state()
        assert state['state'] == 'handheld_running' and state['handheld']['hint']['code'] == 'needs_more'
        assert state['handheld']['photos'] == calls[-1][0] - 2
        # the photos dropped were the first two of the set: their spots are open again, the first one current
        reopened = ('P1', 'P2') if resume == 1 else ('P3', 'P4')
        assert run.capture.spot.name == reopened[0] and run.capture.status[reopened[1]] == 'open'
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
    _hold(env, _at_current_spot(env))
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


def test_a_refused_handheld_solve_logs_the_gate_and_its_number(tmp_path):
    """2.41.14 (WP-R1): a handheld solve refused by the lens gate logs ONE English line naming the failing gate, its
    reading and its limit (f 1330 against LENS_BAND's 1150..1300); the existing summary line stays."""
    env = _handheld_env('v1', tmp_path)
    internal = []
    env.svc._log_internal = internal.append
    env.lens = HS.Lens(1330.0, 1.0, 979.5, 539.5, -0.135, -0.005)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(24))
    lines = [x for x in internal if x.startswith('handheld solve refused: ')]
    assert len(lines) == 1, internal
    assert lines[0].startswith('handheld solve refused: lens; failed lens_f=') and '(limit 1150..1300)' in lines[0]
    assert abs(float(lines[0].split('lens_f=', 1)[1].split(' ', 1)[0]) - 1330.0) < 15.0, lines[0]
    assert any(x.startswith('handheld solve lens: ') for x in internal)
    readings = HH.gate_readings(HH.Result(False, 'lens', '', {'f': 1330.0, 'aspect': 1.0, 'cx': 979.5, 'cy': 539.5,
                                                              'k1': -0.135, 'k2': -0.005}, 0.2, {}, bow_m=0.001))
    assert [r[0] for r in readings] == ['rms', 'bow', 'lens_f', 'lens_cx', 'lens_cy', 'lens_aspect', 'lens_k1',
                                        'lens_k2', 'lens_field']
    assert [r[0] for r in AC.failed_readings(readings)] == ['lens_f']


def test_after_a_failure_or_a_cancel_the_step_starts_again_from_nothing(tmp_path):
    """„noch einmal starten“: a failed run and a cancelled one leave nothing behind — the next start is a fresh
    capture (no photo, the plan from its first spot, the claim and the camera taken again) and completes to a
    written lens."""
    env = _handheld_env('v1', tmp_path)
    good = env.lens
    env.lens = HS.Lens(1330.0, 1.0, 979.5, 539.5, -0.135, -0.005)     # f outside the band: the first run fails
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(24))
    assert env.svc.state()['code'] == 'handheld_failed'
    env.lens = good
    assert env.svc.start('handheld') == (True, T.handheld_running_de(0, 8))
    hand = env.svc.state()['handheld']
    assert hand['photos'] == 0 and [e['status'] for e in hand['plan']] == ['active'] + ['open'] * 7
    assert env.camera.holds == 1
    _hold(env, _at_current_spot(env))
    assert env.svc.state()['handheld']['photos'] == 1
    assert env.svc.cancel() == (True, SV.HANDHELD_STOPPED_DE)
    assert env.svc.start('handheld') == (True, T.handheld_running_de(0, 8))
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


def _too_many_hidden(kind):
    """A joint vector inside the joint limits that leaves fewer than MIN_PHOTOS usable spots, reserves included (a
    deterministic grid)."""
    lim = _limits(kind)
    grid = [np.linspace(lo, hi, n) for (lo, hi), n in zip(lim[:4], (13, 7, 7, 5))]
    for q1 in grid[0]:
        for q2 in grid[1]:
            for q3 in grid[2]:
                for q4 in grid[3]:
                    q = (float(q1), float(q2), float(q3), float(q4), 0.0)
                    if len(HH.active_plan(kind, q)) < HH.MIN_PHOTOS:
                        return q
    raise AssertionError('no joint vector hides that many spots')


@pytest.mark.parametrize('kind', KINDS)
def test_the_handheld_step_refuses_when_the_arm_hides_too_many_spots(kind, tmp_path):
    """FAILS FIRST: the arm standing where it hides more spots than the reserves replace (fewer than MIN_PHOTOS
    left): refused with the way out (the Grundstellung), nothing claimed, the camera not held, the state unchanged."""
    env = _handheld_env(kind, tmp_path)
    env.enc = np.asarray(_too_many_hidden(kind))
    before = env.svc.state()['state']
    assert env.svc.start('handheld') == (False, T.HANDHELD_ARM_IN_THE_WAY_DE)
    assert env.mode.calls == [] and env.camera.holds == 0 and env.svc._handheld is None
    assert env.svc.state()['state'] == before and SV.CAPTURE_THREAD not in env.threads
    env.enc = np.asarray(_home(kind))                                     # at HOME every spot is there
    assert env.svc.start('handheld') == (True, T.handheld_running_de(0, 8))


def test_skipping_a_spot_needs_a_running_step(tmp_path):
    """FAILS FIRST: /calibration/start step ``handheld_skip_spot`` without a step under way answers that nothing is
    being measured; while its photos are solved, to wait; with the capture running it skips the current spot, the
    state is republished and the answer is the hint line now."""
    env = _handheld_env('v1', tmp_path)
    assert 'handheld_skip_spot' in SV.STEPS
    assert env.svc.start('handheld_skip_spot') == (False, T.HANDHELD_NOT_RUNNING_DE)
    assert env.svc.start('handheld')[0]
    n = len(env.states)
    label = T.HANDHELD_SPOT_LABELS_DE['R1']
    ok, sentence = env.svc.start('handheld_skip_spot')
    assert ok and sentence.startswith(f'Platz übersprungen. Platz 1 von 8 – {label}.'), sentence
    assert len(env.states) > n
    hand = env.svc.state()['handheld']
    assert [(e['name'], e['status']) for e in hand['plan']][:3] == [('P1', 'skipped'), ('R1', 'active'),
                                                                    ('P2', 'open')]
    assert env.svc._handheld.capture.skipped == ('P1',)
    pending = []
    env.svc._start_thread = lambda target, name: pending.append((name, target)) if name == SV.WORK_THREAD else None
    _complete(env, np.random.default_rng(41))
    assert [name for name, _t in pending] == [SV.WORK_THREAD] and env.svc._handheld.solving
    assert env.svc.start('handheld_skip_spot') == (False, T.HANDHELD_SOLVING_DE)
    pending[0][1]()
    assert env.svc.state()['code'] == 'handheld_done'
    assert env.svc.start('handheld_skip_spot') == (False, T.HANDHELD_NOT_RUNNING_DE)


def test_a_skip_that_finishes_the_plan_during_a_tick_starts_one_solve(tmp_path, monkeypatch):
    """FAILS FIRST (review finding F3): the skip arrives on the service thread while the capture thread's tick runs
    its detection outside the lock. The skip finishes the plan; the tick, once its detection is back, must not
    start a second solve: exactly ONE ``_handheld_solve`` is started, and a ``needs_more`` from it resumes the
    capture once."""
    env = _handheld_env('v1', tmp_path)
    assert env.svc.start('handheld')[0]
    rng = np.random.default_rng(42)
    while env.svc._handheld.capture.spot.name != 'P8':
        assert _place(env, rng)
    run = env.svc._handheld
    run.capture._spare.clear()                       # no reserve left: skipping P8 ends the plan
    work = []
    env.svc._start_thread = lambda target, name: work.append(target) if name == SV.WORK_THREAD else None
    monkeypatch.setattr(HH, 'solve', lambda photos, **kw: HH.Result(
        False, 'needs_more', T.HANDHELD_NEEDS_MORE_DE, {}, 0.9, {}, dropped=(0,)))
    in_detect, skip_done, answers = threading.Event(), threading.Event(), []
    detect = env.svc._detect

    def racing(frame, roi=None):
        seen = detect(frame, roi)
        in_detect.set()
        assert skip_done.wait(10.0)
        return seen

    def skipper():
        assert in_detect.wait(10.0)
        answers.append(env.svc.start('handheld_skip_spot'))
        skip_done.set()
    env.svc._detect = racing
    env.hand = _at_current_spot(env)
    other = threading.Thread(target=skipper)
    other.start()
    env.clock.advance(LOOK_S)
    env.svc.handheld_tick()
    other.join(10.0)
    assert answers and answers[0][0] is True
    assert len(work) == 1 and run.solving and run.capture.finished and run.capture.skipped == ('P8',)
    work[0]()
    assert run.resumes == 1 and not run.solving and run.capture.spot.name == 'P1'


def test_a_look_on_its_way_never_writes_the_running_state_over_the_last_one(tmp_path):
    """FAILS FIRST (verification 2026-12-06): a capture look can pass its ``closed`` check just before the step
    ends and write ``handheld_running`` after the step's last state, before the run is closed — the panel then
    shows a step running that nothing will end. Here the look lands in exactly that gap (inside the close), after
    too few photos and after a cancel during the solve: the last state stands."""
    env = _handheld_env('v1', tmp_path)
    assert env.svc.start('handheld')[0]
    run = env.svc._handheld
    run.capture._spare.clear()
    close = env.svc._close_handheld

    def late_look_then_close(r):
        env.svc._set_handheld_running(r, force=True)          # the look that passed its check before the end
        close(r)
    env.svc._close_handheld = late_look_then_close
    while env.svc._handheld is not None:
        env.svc.start('handheld_skip_spot')
    assert env.svc.state()['code'] == 'handheld_failed'
    assert env.svc.state()['handheld']['failure'] == 'too_few'

    env = _handheld_env('v1', tmp_path)
    before = env.svc.state()['code']
    assert env.svc.start('handheld')[0]
    work = []
    env.svc._start_thread = lambda target, name: work.append(target) if name == SV.WORK_THREAD else None
    _complete(env, np.random.default_rng(43))
    run = env.svc._handheld
    assert run.solving and len(work) == 1
    assert env.svc.cancel() == (True, SV.HANDHELD_STOPPED_DE)
    env.svc._set_handheld_running(run, force=True)              # a look still on its way
    assert env.svc.state()['code'] == before
    work[0]()                                                     # the solve sees the cancel and writes nothing
    assert env.svc.state()['code'] == before and env.svc._handheld is None


def test_a_cancel_once_the_result_is_being_written_is_refused(tmp_path, monkeypatch):
    """FAILS FIRST (verification 2026-12-06): a cancel between the solve's last cancel check and the lens file's
    write answered „nichts gespeichert“ while the file was written; one after the done state but before the run
    closed overwrote „done“ with the state before the step. Once the result is being written the cancel is refused
    and the result stands."""
    for moment in ('write', 'close'):
        env = _handheld_env('v1', tmp_path / moment)
        assert env.svc.start('handheld')[0]
        work = []
        env.svc._start_thread = lambda target, name: work.append(target) if name == SV.WORK_THREAD else None
        _complete(env, np.random.default_rng(44))
        answers = []
        if moment == 'write':
            write = HH.write
            monkeypatch.setattr(HH, 'write', lambda d, data: (answers.append(env.svc.cancel()), write(d, data)))
        else:
            close = env.svc._close_handheld
            env.svc._close_handheld = lambda r: (answers.append(env.svc.cancel()), close(r))
        work[0]()
        assert answers == [(False, T.HANDHELD_ALREADY_ENDED_DE)], (moment, answers)
        assert env.svc.state()['code'] == 'handheld_done', moment
        assert (tmp_path / moment / 'calibration' / HH.FILE_NAME).exists(), moment
        monkeypatch.undo()


def test_a_lens_another_program_keeps_from_its_place_for_a_moment_is_saved(tmp_path, monkeypatch):
    """Windows: a scanner has the file that was just written. The photos are not to be taken again for that."""
    env = _handheld_env('v1', tmp_path)
    assert env.svc.start('handheld')[0]
    work = []
    env.svc._start_thread = lambda target, name: work.append(target) if name == SV.WORK_THREAD else None
    _complete(env, np.random.default_rng(44))
    replace, refused = os.replace, []

    def held(path, new):
        if str(new).endswith(HH.FILE_NAME) and len(refused) < 3:
            refused.append(new)
            error = PermissionError(13, 'Zugriff verweigert', str(new))
            error.winerror = 5
            raise error
        return replace(path, new)
    monkeypatch.setattr(os, 'replace', held)
    work[0]()
    assert len(refused) == 3 and env.svc.state()['code'] == 'handheld_done'
    assert (tmp_path / 'calibration' / HH.FILE_NAME).exists()


def test_a_resume_that_raises_still_ends_the_step_and_releases_everything(tmp_path, monkeypatch):
    """FAILS FIRST (independent review 2026-12-06, m1): a ``needs_more`` resume marked itself resumed before it
    restarted the capture; when the restart raised, the failure was written, the ``finally`` skipped the close,
    and the step stayed claimed with its camera held — a cancel answered „schon zu Ende“, a new start „beschäftigt“,
    until a node restart. The step now counts as resumed only once its capture really runs again."""
    env = _handheld_env('v1', tmp_path)
    monkeypatch.setattr(HH, 'solve', lambda photos, **kw: HH.Result(
        False, 'needs_more', T.HANDHELD_NEEDS_MORE_DE, {}, 0.9, {}, dropped=(0,)))
    assert env.svc.start('handheld')[0]
    work = []
    env.svc._start_thread = lambda target, name: work.append(target) if name == SV.WORK_THREAD else None
    _complete(env, np.random.default_rng(36))
    assert len(work) == 1 and env.svc._handheld.solving

    def no_thread(_run):
        raise RuntimeError('no thread')
    env.svc._start_capture_loop = no_thread
    work[0]()                                                     # the solve answers needs_more; the restart raises
    assert env.svc._handheld is None and env.svc.cancel() is None
    assert env.svc.state()['code'] == 'handheld_failed'
    assert env.camera.holds == 0 and env.mode.calls == ['claim', 'release']


def test_a_second_cancel_during_the_solve_still_answers_stopped(tmp_path, monkeypatch):
    """FAILS FIRST (independent review 2026-12-06, m2): a second press of „Abbrechen“ while the cancelled step's
    solve still ran read „Das Vermessen ist schon zu Ende – Abbrechen ändert nichts mehr.“ although the step was
    cancelled and nothing is written. A cancel of a cancelled step gives the cancel's own answer again."""
    env = _handheld_env('v1', tmp_path)
    real = HH.solve
    answers = []

    def cancelled_twice(photos, **kw):
        out = real(photos, **kw)
        answers.append(env.svc.cancel())
        answers.append(env.svc.cancel())
        return out
    monkeypatch.setattr(HH, 'solve', cancelled_twice)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(36))
    assert answers == [(True, SV.HANDHELD_STOPPED_DE)] * 2
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    assert env.svc._handheld is None and env.svc.cancel() is None


@pytest.mark.parametrize('ending', ('failure', 'exception'))
def test_a_cancel_before_a_failure_is_written_leaves_no_failure_in_the_protokoll(ending, tmp_path, monkeypatch):
    """FAILS FIRST (independent review 2026-12-06, m3): on the failure path (and when the solve raised) the failure
    sentence went to the Protokoll before the last state was decided; a cancel landing in between left that
    sentence in the Protokoll while the state went back and the cancel said „nichts gespeichert“. The sentence
    is logged only when the failure state is really written."""
    env = _handheld_env('v1', tmp_path)
    before = env.svc.state()['code']
    if ending == 'failure':
        monkeypatch.setattr(HH, 'solve', lambda photos, **kw: HH.Result(
            False, 'lens', T.HANDHELD_FAILED_BY_REASON_DE['lens'], {}, 0.9, {}))
    assert env.svc.start('handheld')[0]
    answers, logged_at_cancel = [], []
    log = env.svc._log_internal

    def log_then_cancel(text):
        if answers:
            log(text)
            return
        if ending == 'exception' and text.startswith('handheld solve '):
            answers.append(env.svc.cancel())
            logged_at_cancel.append(len(env.logs))
            raise RuntimeError('the solve log line failed')
        log(text)
        if ending == 'failure' and text.startswith('handheld solve '):
            answers.append(env.svc.cancel())
            logged_at_cancel.append(len(env.logs))
    env.svc._log_internal = log_then_cancel
    _complete(env, np.random.default_rng(36))
    assert answers == [(True, SV.HANDHELD_STOPPED_DE)]
    assert env.logs[logged_at_cancel[0]:] == [], env.logs[logged_at_cancel[0]:]
    assert env.svc.state()['code'] == before and env.svc._handheld is None
    assert env.camera.holds == 0 and env.mode.calls == ['claim', 'release']


def test_a_cancel_just_before_the_step_ends_keeps_the_state_it_restored(tmp_path):
    """The cancel that arrives after the step decided to end but before it wrote its last state (here: too few
    photos, between its own cancel check and the failure) wins: the state is the one before the step, as the
    cancel's „nichts gespeichert“ says, not the failure."""
    env = _handheld_env('v1', tmp_path)
    before = env.svc.state()['code']
    assert env.svc.start('handheld')[0]
    env.svc._handheld.capture._spare.clear()
    answers = []
    log = env.svc._log_internal

    logged_at_cancel = []

    def log_then_cancel(text):
        log(text)
        if text.startswith('handheld too few'):
            answers.append(env.svc.cancel())
            logged_at_cancel.append(len(env.logs))
    env.svc._log_internal = log_then_cancel
    while env.svc._handheld is not None:
        env.svc.start('handheld_skip_spot')
    assert answers == [(True, SV.HANDHELD_STOPPED_DE)]
    assert env.svc.state()['code'] == before
    # and, since the independent review of 2026-12-06 (m3), no failure sentence in the Protokoll either
    assert env.logs[logged_at_cancel[0]:] == [], env.logs[logged_at_cancel[0]:]


def test_a_capture_loop_asleep_when_the_capture_resumed_stops(tmp_path, monkeypatch):
    """FAILS FIRST (verification 2026-12-06): a solve answering ``needs_more`` within the capture loop's sleep
    restarts the capture; the old loop, waking, saw ``solving`` false again and kept looking beside the new one.
    Every loop now carries a number, and a loop whose number is stale stops before its next look."""
    env = _handheld_env('v1', tmp_path)
    loops = []
    env.svc._start_thread = lambda target, name: loops.append(target) if name == SV.CAPTURE_THREAD else None
    assert env.svc.start('handheld')[0] and len(loops) == 1
    run = env.svc._handheld
    env.svc._start_capture_loop(run)                              # what a needs_more resume does
    assert len(loops) == 2
    ticks = []
    monkeypatch.setattr(env.svc, 'handheld_tick', lambda: ticks.append(1))
    env.svc._sleep = lambda s: setattr(run, 'closed', True) if len(ticks) >= 3 else None
    loops[0]()                                                    # the stale loop: no look at all
    assert ticks == []
    loops[1]()                                                    # the current loop looks until the run closes
    assert len(ticks) == 3


def test_skips_that_leave_too_few_photos_end_as_too_few(tmp_path):
    """FAILS FIRST: every spot skipped (the reserves too): no solve; the step ends at once with the reason, nothing
    written, the mode and the camera released."""
    env = _handheld_env('omx', tmp_path)
    assert env.svc.start('handheld')[0]
    answers = []
    while env.svc._handheld is not None:
        answers.append(env.svc.start('handheld_skip_spot'))
        assert len(answers) <= 12
    too_few = T.HANDHELD_FAILED_BY_REASON_DE['too_few']
    assert len(answers) == 12 and all(ok for ok, _s in answers) and answers[-1] == (True, too_few)
    state = env.svc.state()
    assert (state['state'], state['code'], state['message_de']) == ('needs_arm_check', 'handheld_failed', too_few)
    hand = state['handheld']
    assert hand['failure'] == 'too_few' and 'hint' not in hand and 'preview' not in hand and hand['photos'] == 0
    assert HH.read(str(tmp_path), (W, H), camera_profile_id=CAM_ID) is None
    assert env.logs == [too_few] and SV.WORK_THREAD not in env.threads
    assert env.mode.calls == ['claim', 'release'] and env.camera.holds == 0


def test_the_picture_is_green_only_in_place(tmp_path):
    """FAILS FIRST: the live picture of a look is drawn green (``matched``) exactly when that look's match was in
    place — the board off the spot, close to it, in place until its photo, then off the next spot."""
    env = _handheld_env('v1', tmp_path)
    assert env.svc.start('handheld')[0]
    capture = env.svc._handheld.capture
    p1 = capture.spot
    # 11 cm beside P1 (0.10, -0.25) is 'close' (6.9° on this kit, between 5° and 10°); 2.41.12 used 8 cm, which
    # reads 4.9° here — in place — because this kit's true principal point lies 51 px beside the nominal lens the
    # match assumes (2.41.14's production population, σ 20 px), where 2.41.12's lay nearer
    sequence = [HS.facing(env.lens, 400, 300, 0.5)] * 2 + [_at_current_spot(env, HH.Spot('P1', 'flat', 0.21, -0.25))]
    sequence += [_at_current_spot(env, p1)] * 3 + [_at_current_spot(env, p1)]
    seen = []
    for pose in sequence:
        env.hand = pose
        env.clock.advance(0.25)                    # > 1 / PREVIEW_MAX_HZ: every look sends its picture
        env.svc.handheld_tick()
        seen.append(capture.in_place)
        assert env.previews[-1][2] is capture.in_place
    assert [m for _f, _t, m in env.previews] == seen == [False, False, False, True, True, True, False]
    assert capture.photos[0].spot == 'P1'


def test_the_handheld_step_moves_nothing(tmp_path):
    """Rule §2: the step starts no program and stops none; the arm is never asked to move."""
    env = _handheld_env('v1', tmp_path)
    assert env.svc.start('handheld')[0]
    _complete(env, np.random.default_rng(37))
    assert env.programs == [] and env.stops == []
    with open(SV.__file__, encoding='utf-8') as f:
        tree = ast.parse(f.read())
    for name in ('start_handheld', 'handheld_tick', '_handheld_solve', '_handheld_loop', '_send_preview',
                 'skip_handheld_spot', '_finish_capture_locked', '_act_on_finish', '_fail_too_few'):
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
    """Through the service, „Kamera mit der Tafel vermessen“ and then the arm check on the same kit — the stored arm
    check's six lens parameters ARE the handheld lens (D89-1), and the arm check passes."""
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
    assert [a.arg for a in pub.args.args] == ['self', 'frame', 'tags', 'matched']
    assert [ast.unparse(d) for d in pub.args.defaults] == ['False']
    text = ast.unparse(pub)
    assert 'calibration_preview.render(frame, tags, calibration_service.PREVIEW_SIZE, matched=matched)' in text
    assert "msg.format = 'jpeg'" in text
