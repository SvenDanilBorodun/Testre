#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The camera-only calibration a skipped arm check leaves (owner request 2026-11-29).

The arm check measures the camera (lens and pose), the arm (joint offsets,
axis tilts, droop) and the kit's placement against the arm (the mat's pose
and slope, the tower's pose). Skipping it removes the ARM'S MOTION, so only
the camera can still be measured — at the mat, without moving anything:

1. THE LENS is never fitted here: it is a MEASURED lens of this camera (the
   handheld step's, or the lens of a stored camera-only record or arm check
   under the same ``camera_profile_id``), held fixed. A lens fitted from the
   mat alone gets the focal length wrong by up to 80 px, which puts the lens
   off its place by up to 48 mm along and 17 mm across the optical axis (the
   2026-11-29 probe, 60 simulated kits per arm): the tower checks would
   refuse about one kit in seven for no reason and could not see a tower that
   already leans.
2. STEP 1 is the mat check's own (``mat_check.screen``) on :data:`SKIP_FRAMES`
   looks.
3. THE CAMERA POSE is ``mat_check.measure`` against the CONTRACT baseline
   (:func:`contract_baseline`: the contract camera, the mat and the fixture
   tags at their contract place, the measured lens): the PnP on the field
   tags, then the fit ``G`` of the measured fixture tags onto their contract
   place — so Roboter Studio's world is anchored on the tower's pad, which is
   screwed to the arm's plate, rather than on the loose mat.
4. THE GATES (the arm check's camera gates, judged once): the mat check's
   ``mat_not_flat`` / ``inconsistent``; the fixture layout's fit RMS against
   the contract within ``TOWER_FIT_MAX_M`` (``fixture_layout``); the mat
   against the fixture tags within the mat check's ``mat_misplaced`` bounds;
   the lens across the optical axis within ``LENS_FOLLOW_MAX_M`` of where the
   tower carries it and the optical axis within ``arm_check.AXIS_MAX_RAD``
   (``tower``); along the axis within ``arm_check.LENS_AXIAL_MAX_M``
   (``lens``). A refusal's sentence is ``texts_de.skip_sentence_for``.
5. THE RECORD (:func:`record`): what ``mat_check.measure`` reads at every
   later start, in the arm check's shape — the camera against the current
   mat, the mat's pose in W, the fixture corners in M, the tower pose they
   carry, the lens — with ``kind: camera_only``. Nothing of the arm: the arm
   model, the tower guard and the arrival trim take their no-arm-check paths
   (``store.Store.read`` never answers this record).

Pure NumPy and the standard library.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import numpy as np

from physical_ai_server.workflow import scene_fixture as _sf
from physical_ai_server.workflow.autocal import arm_check as _ac
from physical_ai_server.workflow.autocal import mat_check as _mc
from physical_ai_server.workflow.autocal import store as _store
from physical_ai_server.workflow.autocal import texts_de as _t
from physical_ai_server.workflow.autocal.chain import BASE_AXIS_X, rvec_of

# Looks of the mat the record is measured from: more than a mat check's three, since it is the baseline every later
# mat check is held to (a tag must be seen in a majority of them).
SKIP_FRAMES = 5
LENS_SOURCES = ('handheld', 'camera_only', 'arm_check')
_KB_KEYS = ('f', 'aspect', 'cx', 'cy', 'k1', 'k2')


@dataclass
class Result:
    """``ok`` with the :func:`record` to store, or a refusal ``code`` and its sentence."""

    ok: bool
    code: str
    message_de: str
    record: dict | None = None
    readings: dict = field(default_factory=dict)


def _refuse(code, readings=None) -> Result:
    return Result(ok=False, code=code, message_de=_t.skip_sentence_for(code), readings=dict(readings or {}))


def contract_baseline(arm_key: str, kb: dict) -> dict:
    """The calibration ``mat_check.measure`` is held to before anything was measured: the
    contract camera against the mat at its contract place, the fixture corners at theirs,
    no slope, the tower at its contract place, the measured lens ``kb``."""
    ax = BASE_AXIS_X[arm_key]
    R_w, t_w = _mc.contract_camera(ax)
    T_wm = _mc.w_from_m(ax, (0.0, 0.0, 0.0))
    R_cm = R_w @ T_wm[:3, :3]
    t_cm = R_w @ T_wm[:3, 3] + t_w
    fixture_m = np.asarray(_sf.fixture_corners_w(0.0), dtype=np.float64)
    return {
        'kb': {k: float(kb[k]) for k in _KB_KEYS},
        'print_scale': 1.0,
        'camera_pose_mat': {'rvec': [float(v) for v in rvec_of(R_cm)], 't': [float(v) for v in t_cm]},
        'fixture_xy_mat': fixture_m.tolist(),
        'mat_pose': [0.0, 0.0, 0.0],
        'tilt': [0.0, 0.0],
        'tower_pose': [0.0, 0.0, 0.0],
        'lens_w': [float(v) for v in _mc.camera_centre(R_w, t_w)],
    }


def axis_angle(T_cam_to_w) -> float:
    """The angle (rad) between the camera's optical axis in W and the contract's."""
    axis = np.asarray(T_cam_to_w, dtype=np.float64)[:3, :3] @ np.array([0.0, 0.0, 1.0])
    return math.acos(max(-1.0, min(1.0, float(axis @ _mc.contract_axis()))))


def mat_pose_in_w(T_w_m, base_axis_x: float) -> list:
    """``(dx, dy, dpsi)`` of a mat frame's pose in W: the parameters ``mat_check.w_from_m``
    rebuilds it from."""
    T = np.asarray(T_w_m, dtype=np.float64)
    return [float(T[0, 3]) - float(base_axis_x), float(T[1, 3]), math.atan2(float(T[1, 0]), float(T[0, 0]))]


def run(frames, kb: dict, *, profile_id: str, profile, camera_streaming: bool, camera_profile_id, lens_source: str,
        created_utc: str, image_size=None) -> Result:
    """The camera-only calibration on ``frames`` (``tags.Frame`` looks) with the measured lens ``kb``
    (see the module docstring); never raises for what the looks hold."""
    arm_key = _sf.arm_key(profile_id)
    if arm_key is None:
        raise ValueError(f'no tower contract for profile {profile_id!r}')
    if lens_source not in LENS_SOURCES:
        raise ValueError(f'not a lens source: {lens_source!r}')
    size = tuple(int(v) for v in (image_size or (_sf.CAPTURE['width'], _sf.CAPTURE['height'])))
    found = _mc.screen(frames, arm_key, profile=profile, camera_streaming=camera_streaming, stamp=0.0)
    if isinstance(found, _mc.MatCheckResult):
        return Result(ok=False, code=found.code, message_de=found.message_de)
    ax = BASE_AXIS_X[arm_key]
    m = _mc.measure(found.field_med, found.fixture_med, contract_baseline(arm_key, kb), arm_key)
    axis = axis_angle(m.T_cam_to_w)
    readings = {
        'rms_px': m.rms_px, 'worst_tag_px': m.worst_tag_px, 'tags_used': m.tags_used,
        'fixture_fit_mm': m.fixture_fit_m * 1000.0, 'mat_shift_mm': m.mat_shift_m * 1000.0,
        'mat_turn_deg': math.degrees(m.mat_turn_rad), 'lens_offset_mm': m.lens_across_m * 1000.0,
        'lens_along_mm': m.lens_along_m * 1000.0, 'axis_deg': math.degrees(axis),
    }
    if m.code in ('mat_not_flat', 'inconsistent'):
        return _refuse(m.code, readings)
    if not (math.isfinite(m.fixture_fit_m) and m.fixture_fit_m <= _sf.TOWER_FIT_MAX_M):
        return _refuse('fixture_layout', readings)
    if m.mat_shift_m > _mc.MAT_MISPLACED_M or m.mat_turn_rad > math.radians(_mc.MAT_MISPLACED_DEG):
        return _refuse('mat_misplaced', readings)
    if m.lens_across_m > _sf.LENS_FOLLOW_MAX_M or axis > _ac.AXIS_MAX_RAD:
        return _refuse('tower', readings)
    if m.lens_along_m > _ac.LENS_AXIAL_MAX_M:
        return _refuse('lens', readings)

    T_w_m = m.T_w_m0 @ m.G
    F_m = np.asarray(m.fixture_xy_m, dtype=np.float64)
    F_w = F_m @ T_w_m[:2, :2].T + T_w_m[:2, 3]
    psi, tx, ty, fit = _sf.tower_pose_fit(F_w, ax)
    mat_pose = mat_pose_in_w(T_w_m, ax)
    lst = lambda a: [float(v) for v in np.asarray(a, dtype=np.float64).ravel()]  # noqa: E731
    rec = {
        'v': _store.FORMAT_VERSION,
        'kind': _store.CAMERA_ONLY_KIND,
        'fixture_id': _sf.FIXTURE_ID,
        'contract_hash': _sf.contract_hash(),
        'profile_id': profile_id,
        'camera_profile_id': camera_profile_id,
        'image_size': [int(v) for v in size],
        'created_utc': created_utc,
        'kb': {k: float(kb[k]) for k in _KB_KEYS},
        'lens_source': lens_source,
        'print_scale': 1.0,
        'tilt': [0.0, 0.0],
        'mat_pose': mat_pose,
        'camera_pose_mat': {'rvec': lst(rvec_of(m.R_cm)), 't': lst(m.t_cm)},
        'lens_w': lst(m.lens_w),
        'fixture_xy_mat': [lst(v) for v in F_m],
        'fixture_px': [lst(v) for v in m.fixture_px],
        'tower_pose': [float(psi), float(tx), float(ty)],
        'tower_fit_rms_m': float(fit),
        'target_removed': True,
        'quality': {
            'rms_px': float(m.rms_px),
            'field_tags': int(m.tags_used),
            'sharpness': found.sharpness,
            'lens_source': lens_source,
            'lens_offset_mm': float(m.lens_across_m * 1000.0),
            'lens_along_mm': float(m.lens_along_m * 1000.0),
        },
    }
    return Result(ok=True, code='ok', message_de=_t.SKIP_DONE_DE, record=rec, readings=readings)
