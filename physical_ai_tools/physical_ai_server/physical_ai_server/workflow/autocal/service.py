#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Roboter Studio's tower calibration service (spec 40 S4; WP-13).

:class:`SceneCalibration` is Roboter Studio's one calibration: the legacy
steps (the board extrinsic, the intrinsic photos, the touch-off) are gone
(spec 40 S7). Like the rest of this package it imports NumPy, the standard
library and the fixture contract only: the node hands it the studio camera,
a tag detector, the measured follower joints, the arm model's FK, the
``guard_margin`` gate's arm model and guard, the start and stop of an
internal program and two sinks (a Protokoll line, the state topic), and the
tests hand it fakes.

* THE MAT CHECK (:meth:`run_mat_check`): three full-resolution looks of the
  tower camera through ``mat_check.run``. The result is kept in memory (the
  last ``ok`` one of this boot is the fallback below) and in
  ``mat_check_last.json``; a target tag seen clears the stored
  ``target_removed`` again. It runs on ``/calibration/start`` step
  ``mat_check``, after step ``target_removed`` and at the start of every real
  program (:meth:`program_start_gate`, called by the real ``WorkflowManager``
  before a run): there a result that fails only with ``tags_hidden`` or
  ``fixture_hidden`` falls back to the last ``ok`` result of this boot with
  one ``[WARNUNG]``; any other refusal refuses the start with its sentence.
  Under ``legacy`` a real start is refused with ``camera_not_tower`` without
  a mat check (such a rig has no Roboter-Studio calibration); with no
  statement (``None``) the mat check answers ``profile_unknown`` (D63).
* THE ARM CHECK (:meth:`start_arm_check`, decision D8; the arm moves on its
  own, approved by D34): an internal program (:func:`arm_check_program`)
  started through the node's ordinary program start, so mode arbitration, the
  leader gate, the torque assertion, the table floor and the tower guard all
  apply; the mat-check gate does not (a one-shot token lets exactly that
  program through). No tag has to be visible to start (review B4), but the
  arm must stand at HOME: every measured arm joint within
  ``ARM_CHECK_HOME_TOL_RAD`` of it, joints that cannot be read refused like a
  pose elsewhere (X-TARGETSTART: the tower guard models the arm, never the
  clipped target, and from the observation pose the first leg drives the
  target through the tower column). A capture thread at 10 Hz
  (:meth:`capture_tick`) follows the program's own
  blocks (``/workflow/status``): while pose ``i``'s dwell runs and the arm has
  moved less than 0.002 rad for 0.3 s, the pose is a RESTED record (its
  encoder readings: every ``PoseRecord.measured`` is the arm's encoders,
  never the commanded joints, D84); it is CAPTURED when the encoders lie
  within 0.15 rad of the contract pose and three consecutive looks into the
  target's predicted image region (its nominal projection grown by 120 px)
  show at least six target tags whose centres (the mean of the four corners,
  D89-2) moved less than 0.4 px (``arm_check.still_between``). One
  full-frame look per pose collects the field and fixture tags. POSE 1 IS THE
  IDENTITY CHECK: still at AC01 for 3.0 s with fewer than six of this arm's
  target tags seen -> the program is stopped, a second program holding only
  the Grundstellung is started and the sentence is the state (the other
  arm's target, a covered mat or hidden fixture tags have their own
  sentences); nothing is written.
* THE SOLVE (:meth:`on_program_end` with ``finished``, on a worker thread):
  ``arm_check.run`` and then the last gate, :func:`guard_margin`, the box
  guard on the solved arm model with the ladder; on success
  ``arm_check.json`` with ``target_removed: false`` and the state
  ``confirm_target_removed``. The droop warning is a warning (D42). A
  pending handheld lens made under the camera state's ``profile_id`` the
  arm check started with (``handheld.read``) is held fixed in the solve
  (``lens_prior``, D89-1), and a written arm check uses it up.
* THE WAY HOME (:meth:`go_home`, step ``home``): the panel's way to the
  Grundstellung while Roboter Studio shows only the calibration panel. It
  looks first and refuses while any target tag of either arm is seen; at HOME
  already it moves nothing; otherwise :func:`home_program` through the same
  internal start as the identity check's way home.
* THE HANDHELD STEP („Kamera mit der Tafel vermessen“, :meth:`start_handheld`,
  decision D9's fallback; the Kamera-Tafel since 2.41.4, resting on the table
  since release 2.41.8): the arm's measured joints decide the
  capture's plan once (``handheld.active_plan``: a spot the arm hides is
  replaced by a reserve; fewer than ``handheld.MIN_PHOTOS`` spots left refuses
  the start with ``HANDHELD_ARM_IN_THE_WAY_DE`` before anything is claimed);
  then the node's calibration mode is claimed (``claim_mode``: nothing else
  moves the arm or starts while the student lays the board on the table), the
  studio picture held, and a capture thread at up to 10 Hz
  (:meth:`handheld_tick`) hands every full-frame look, timed by its frame, to
  ``handheld.Capture`` (the match against the current spot, the rest rule,
  the median photo) and the look's frame with ITS tags and whether that look
  lay in place to the node's ``preview`` sink (the live picture, outlined
  green in place and orange otherwise, at most ``PREVIEW_MAX_HZ``). Step
  ``handheld_skip_spot`` (:meth:`skip_handheld_spot`) skips the current spot
  from the service thread. The capture's end is decided ONCE, under the lock,
  by whichever of the tick and the skip sees it first
  (:meth:`_finish_capture_locked`): enough photos -> ``handheld.solve`` on a
  worker thread -> ``intrinsics_handheld.json`` and the state
  ``needs_arm_check`` (code ``handheld_done`` with the quality word, or
  ``handheld_failed`` with the reason's sentence); too few (skipped spots) ->
  ``handheld_failed`` with ``too_few`` at once. A solve that drops photos the
  set needs (``needs_more``) reopens their spots, at most
  ``handheld.MAX_RESUMES`` times. No new frame for ``HANDHELD_NO_FRAME_S`` or a
  frame of another size is the camera's own hint. ``/calibration/cancel`` ends
  it: nothing written, the state the one before. Nothing moves.
* SKIPPING THE ARM CHECK (:meth:`skip_arm_check`, step ``skip_arm_check``;
  owner request 2026-11-29): nothing moves. With a MEASURED lens of this
  camera (the pending handheld lens, else a stored camera-only record's or
  arm check's under the camera state's ``profile_id``; none -> refused,
  ``SKIP_NEEDS_LENS_DE``) ``camera_only.run`` measures the camera at the mat
  (five looks) and, on success, its record is written
  (``camera_only.json``), a stored arm check is moved aside
  (``Store.retire_arm_check``), a handheld lens it used is used up, one
  ``[WARNUNG]`` names the risks and the mat check runs. ``Store.read`` never
  answers that record, so the arm model, the tower guard and the arrival
  trim take their no-arm-check paths; the mat check and the start gate read
  ``Store.read_baseline``, and every real start under it logs the same
  ``[WARNUNG]``. Refused while the arm check, the handheld step or a real
  run (this service's own way home included) is under way, and over a
  stored arm check the mat check still accepts (only where the panel offers
  the skip). A real arm check written later removes the record.
* THE STATE (:meth:`state`): ``STATE_TOPIC``'s JSON, ``{"v":1, "state",
  "code", "message_de", "notes", "camera", "arm_check", "handheld",
  "quality", "fixture"}`` as S4 gives it, plus ``"droop_warning"``
  (``{joint, deg, message_de}`` or ``null``), ``"mat_check"`` (the last
  mat check's readings for the panel's „Details", or ``null``) and
  ``"skip"`` (``{"lens_ready", "active"}``: a measured lens a skip could use
  exists; the mat check measures against a camera-only record). Its codes:
  the mat check's and the arm check's (``texts_de.BY_CODE``), and
  ``unknown`` (nothing checked yet), ``arm_check_running``,
  ``arm_check_saving`` (under the same state: it is over and waits for its file),
  ``confirm_target_removed`` (an arm check just stored), ``check_failed``,
  ``handheld_running``, ``handheld_done``, ``handheld_failed``; ``"handheld"``
  is ``handheld.Capture.progress(now)`` while that step runs (``photos``,
  ``photos_needed``, the ``plan`` with each spot's status, footprint and
  facing, the current ``spot``, its ``ghost`` in capture pixels, the last
  look's ``match``, ``view_rotation_deg``, the ``hint`` ``{code, message_de}``
  and, when the node publishes the live picture, ``preview`` ``{topic,
  width, height}``), with the solve's ``rms_px`` and ``quality`` or
  ``failure`` after it (``too_few`` when skipped spots left too few photos).

A click on the outside stream (:meth:`SceneCalibration.click`) is mapped to
its studio pixel (:func:`studio_pixel`, A17); a detection of a run on the
studio picture goes back to the page's outside stream (:func:`outside_pixel`).
"""

from __future__ import annotations

from dataclasses import dataclass
import functools
import hashlib
import json
import math
import threading
import time
from typing import Callable, Optional

import numpy as np

from physical_ai_server.utils import platform_compat as _pc
from physical_ai_server.workflow import scene_fixture as _sf
from physical_ai_server.workflow.autocal import arm_check as _ac
from physical_ai_server.workflow.autocal import camera_only as _co
from physical_ai_server.workflow.autocal import chain as _chain
from physical_ai_server.workflow.autocal import handheld as _hh
from physical_ai_server.workflow.autocal import mat_check as _mc
from physical_ai_server.workflow.autocal import store as _store
from physical_ai_server.workflow.autocal import tags as _tags
from physical_ai_server.workflow.autocal import texts_de as _t
from physical_ai_server.workflow.autocal.camera_model import KB

STATE_TOPIC = '/edubotics/calibration_state'
STATE_VERSION = 1
# /calibration/start's steps; the node refuses every other step (the legacy wizard is gone, decision D15).
# 'skip_arm_check': the camera-only calibration a skipped arm check leaves (owner request 2026-11-29).
# 'handheld_skip_spot': „Diesen Platz überspringen“ while „Kamera mit der Tafel vermessen“ runs.
STEPS = ('mat_check', 'arm_check', 'target_removed', 'handheld', 'home', 'skip_arm_check', 'handheld_skip_spot')
PROGRAM_PREFIX = 'armcheck-'
HOME_PROGRAM_PREFIX = 'armcheck-home-'
CAPTURE_THREAD = 'calibration-capture'
WORK_THREAD = 'calibration-work'
MODE_WAIT_S = 60.0           # a finished arm check waits that long for whoever has the arm, then it is written all the same
MODE_POLL_S = 0.25

# ── the arm-check program (S4) ───────────────────────────────────────────────
ARM_CHECK_TEMPO = 0.5
FIRST_DWELL_S = 4.0          # after AC01: the identity check needs 3.0 s of rest
DWELL_S = 2.5
_MOVE_PREFIX = 'armcheck-move-'
_WAIT_PREFIX = 'armcheck-wait-'
_MOVE_ID = _MOVE_PREFIX + '{:02d}'
_WAIT_ID = _WAIT_PREFIX + '{:02d}'
_CLOSE_ID = 'armcheck-close'
_HOME_ID = 'armcheck-home'

# ── the capture rule (S4; arm_check.capturable is its static half, arm_check.still_between its stillness) ──
CAPTURE_PERIOD_S = 0.1
STILL_WINDOW_S = 0.3
STILL_TOL_RAD = 0.002
CAPTURE_LOOKS = 3
LOOK_STABLE_PX = 0.4
REGION_MARGIN_PX = 120.0
POSE1_CHECK_S = 3.0
# The arm check starts only with every measured arm joint this close to HOME (X-TARGETSTART): above every
# profile's design droop envelope (the OMX's 0.061 rad on joint 2) plus servo settling, so an arm resting at HOME
# is never refused, and small enough that the program's first leg from any start inside it keeps the clipped
# target clear of the tower (test_arm_check_target_fence.py proves it from every corner of the box).
ARM_CHECK_HOME_TOL_RAD = 0.10
MAT_CHECK_FRAMES = 3
# a look older than this is no look of the arm's rest
LOOK_MAX_AGE_S = 0.5
# after the picture's first frame the mat check waits this long for three distinct frames, then takes what it has
MAT_FRAMES_WAIT_S = 0.5
_FRAME_POLL_S = 0.01

# ── the handheld step's live picture and camera hint (2.41.4) ────────────────
# The node publishes ``<PREVIEW_TOPIC>/compressed`` (sensor_msgs/CompressedImage, JPEG): the whole capture frame
# reduced to PREVIEW_SIZE with the tags of THAT look drawn in (``calibration_preview.render``), at most
# PREVIEW_MAX_HZ and only while the step runs; the page streams it through web_video_server (``/video/stream``,
# ``type=ros_compressed``: the bytes go through unchanged). Not one of the studio camera's topics: nothing the
# isolation guards fence (G2) names it.
PREVIEW_TOPIC = '/edubotics/calibration_preview'
PREVIEW_SIZE = (960, 540)
PREVIEW_MAX_HZ = 5.0
# No new frame for this long during the step: the hint says the camera delivers no picture.
HANDHELD_NO_FRAME_S = 2.0

# ── guard_margin (S4 revision 4) ─────────────────────────────────────────────
GUARD_HOVER_RADII = 6
GUARD_HOVER_AZIMUTHS = 13
GUARD_HOVER_ABOVE_MAT_M = 0.075

# The sentences of this service the spec does not word live in texts_de with
# the others; the names stay importable from here.
ARM_CHECK_BUSY_DE = _t.ARM_CHECK_BUSY_DE
CHECK_FAILED_DE = _t.CHECK_FAILED_DE
HANDHELD_BUSY_DE = _t.HANDHELD_BUSY_DE
HANDHELD_STOPPED_DE = _t.HANDHELD_STOPPED_DE

_FIXTURE_STATE = {'id': _sf.FIXTURE_ID, 'lift_m': _sf.LIFT_M}
# Beside every needs_arm_check code, the mat-check refusals whose sentence ends in „… den Arm-Check starten": with a
# stored arm check a skip is accepted only after one of them (the panel's BLOCKED_CODES_OFFERING_ARM_CHECK).
SKIP_OFFERED_CODES = ('mat_not_flat', 'inconsistent', 'tower_displaced')
# The arm check's refusals judged BEFORE its solve (``arm_check.run``): the lens plays no part in them, so a
# refusal with the handheld lens held is never solved again with the lens free.
PRE_SOLVE_CODES = ('too_few_poses', 'tags_hidden', 'fixture_hidden')
_CAPTURE_SIZE = (int(_sf.CAPTURE['width']), int(_sf.CAPTURE['height']))


def _rest_window(samples, now):
    """The capture rule's stillness window at ``now`` and how long it covers.

    ``samples`` are the run's ``(t, q)`` readings, oldest first, the newest
    taken at ``now``. The window runs from the NEWEST reading taken at least
    ``STILL_WINDOW_S`` before ``now`` (it opens the window) to ``now``.
    ``_capture_loop`` sleeps ``CAPTURE_PERIOD_S`` after each tick's work, so
    two readings are always a little MORE than a period apart and none is
    taken exactly ``STILL_WINDOW_S`` ago: a window of only the readings at
    most ``STILL_WINDOW_S`` old covered about two periods and never proved
    rest, and every real arm check ended ``too_few_poses`` (efficiency review
    of 2.41.0, 2026-11-24). A reading older than the one that opens the window
    can never open a later one, so the window is also all the run keeps.
    Without a reading that old the window is every reading and covers less
    than ``STILL_WINDOW_S``.
    """
    start = 0
    for k, (t, _q) in enumerate(samples):
        if t <= now - STILL_WINDOW_S + 1e-9:
            start = k
    kept = samples[start:]
    return kept, now - kept[0][0]


def _start_daemon(target, name):
    thread = threading.Thread(target=target, name=name, daemon=True)
    thread.start()
    return thread


# ── the outside stream's window (A17) ────────────────────────────────────────
def _window():
    o = _sf.OUTSIDE
    return (o['window_w'] / o['width'], o['window_h'] / o['height'], o['window_x0'], o['window_y0'])


def studio_pixel(u, v):
    """The studio (capture) pixel of a pixel of the outside stream: the
    contract's ``OUTSIDE`` window reduced by ``sx = window_w / width``, pixel
    centres on the integers on both sides (A17, guard G5), ``u_full = sx·u + x0
    + (sx − 1)/2`` — OpenCV's area and linear centre convention through both of
    ``scene_split``'s stages. Since 2.41.14 (the 1440x1080 window at (300, 0),
    2.25:1): ``u_full = 2.25·u + 300.625``, ``v_full = 2.25·v + 0.625``."""
    sx, sy, x0, y0 = _window()
    return (sx * float(u) + x0 + (sx - 1.0) / 2.0, sy * float(v) + y0 + (sy - 1.0) / 2.0)


def outside_pixel(u_full, v_full):
    """The way back: the outside-stream pixel of a studio pixel."""
    sx, sy, x0, y0 = _window()
    return ((float(u_full) - x0 - (sx - 1.0) / 2.0) / sx, (float(v_full) - y0 - (sy - 1.0) / 2.0) / sy)


def outside_size(w_full, h_full):
    """A width and height in studio pixels, in outside-stream pixels."""
    sx, sy, _x0, _y0 = _window()
    return float(w_full) / sx, float(h_full) / sy


# ── the detector the node hands in ───────────────────────────────────────────
def detect_tags(perception, frame, roi=None) -> _tags.Frame:
    """Every AprilTag in ``frame`` (BGR, full resolution) or in its region
    ``roi = (x0, y0, x1, y1)``, as a ``tags.Frame`` in full-frame pixels; the
    decision margin of ``perception.Detection.confidence`` (``margin / 100``).
    The ONE intake of the mat check, the arm check, the skip and the handheld
    step: a tag with a corner within ``tags.EDGE_MARGIN_PX`` of the FRAME's
    border (never the region's) is left out (``tags.near_border``, 2.41.14)."""
    h, w = frame.shape[:2]
    x0 = y0 = 0
    image = frame
    if roi is not None:
        x0 = max(0, int(math.floor(roi[0])))
        y0 = max(0, int(math.floor(roi[1])))
        x1 = min(w, int(math.ceil(roi[2])) + 1)
        y1 = min(h, int(math.ceil(roi[3])) + 1)
        image = frame[y0:y1, x0:x1]
    found = {}
    if image.size:
        for d in perception.detect(image, camera='scene', mode='apriltag'):
            if d.aruco_id is None or d.corners_px is None:
                continue
            corners = np.asarray(d.corners_px, dtype=np.float64).reshape(4, 2) + (x0, y0)
            if _tags.near_border(corners, w, h):
                continue
            found[int(d.aruco_id)] = _tags.TagObs(corners, float(d.confidence) * 100.0)
    grey = float(np.mean(frame)) if roi is None else 0.0
    return _tags.Frame(int(w), int(h), grey, found)


# ── the internal programs ────────────────────────────────────────────────────
def _block(btype, block_id, **extra):
    out = {'type': btype, 'id': block_id}
    out.update(extra)
    return out


def _wait(block_id, seconds):
    return _block('edubotics_wait_seconds', block_id, inputs={'SECONDS': {'shadow': {
        'type': 'math_number', 'fields': {'NUM': seconds}}}})


def _chain_blocks(blocks):
    for prev, nxt in zip(blocks, blocks[1:]):
        prev['next'] = {'block': nxt}
    return blocks[0]


def arm_check_program(profile, fk) -> dict:
    """The arm check as a Blockly program (S4): ``schließe Greifer``; per
    contract pose ``bewege zu AC01 … AC20`` (each a Position: the pose's joints
    on this arm, so every leg is ``motion._move_to_position`` with its table
    and tower checks) and ``warte`` 4.0 s after AC01, 2.5 s after the others;
    then ``Grundstellung``; tempo 0.5; no zone. ``fk(q)`` -> ``(R, t)`` gives
    each Position its point (the payload's ``x, y, z``)."""
    kind = _sf.arm_key(profile.profile_id)
    closed = float(profile.gripper_closed_rad)
    blocks = [_block('edubotics_close_gripper', _CLOSE_ID)]
    destinations = []
    for i, pose in enumerate(_sf.ARMS[kind]['arm_check_poses_rad'], start=1):
        name = f'AC{i:02d}'
        blocks.append(_block('edubotics_move_to', _MOVE_ID.format(i), inputs={'DESTINATION': {'block': {
            'type': 'edubotics_destination_ref', 'id': f'armcheck-ref-{i:02d}', 'fields': {'NAME': name}}}}))
        blocks.append(_wait(_WAIT_ID.format(i), FIRST_DWELL_S if i == 1 else DWELL_S))
        _R, t = fk(list(pose) + [closed])
        destinations.append({'name': name, 'kind': 'pose', 'x': float(t[0]), 'y': float(t[1]), 'z': float(t[2]),
                             'joints': [float(v) for v in pose] + [closed],
                             'joint_names': list(profile.joint_names), 'robot_type': profile.data_robot_type})
    blocks.append(_block('edubotics_home', _HOME_ID))
    return {'blocks': {'languageVersion': 0, 'blocks': [_chain_blocks(blocks)]},
            'tempo': ARM_CHECK_TEMPO, 'zones': [], 'destinations': destinations}


def home_program() -> dict:
    """The program the failed identity check starts: the Grundstellung only."""
    return {'blocks': {'languageVersion': 0, 'blocks': [_block('edubotics_home', _HOME_ID)]},
            'tempo': ARM_CHECK_TEMPO, 'zones': [], 'destinations': []}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _finite_or_none(value):
    """A non-finite float as ``None`` (the state is JSON a browser parses)."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


# ── guard_margin ─────────────────────────────────────────────────────────────
def guard_margin_envelope(calibration, kind):
    """The droop envelope (joints 2..4) the gate judges with: the kit's own,
    capped at the design envelope. The gate asks whether the arm's BUILD keeps
    its observation pose and its route clear of the tower; an arm that sags
    more than designed is a WARNING, never a refusal (D42), and its programs are
    judged with its own envelope by the runtime guard."""
    design = _sf.TOWER_DROOP_DESIGN_ENV_RAD[kind]
    own = list(calibration['droop_envelope_rad'])[1:4]
    return [min(float(e), float(cap)) for e, cap in zip(own, design)]


def guard_margin_hovers(model, profile_id) -> list:
    """(c)'s hovers: 6 radii from ``zone_inner_m`` to the reach × 13 azimuths
    −90 … +90°, roll 0, the fingertip ``GUARD_HOVER_ABOVE_MAT_M`` above the
    mat, solved through ``model``; the ones it solves, as joint lists."""
    kind = _sf.arm_key(profile_id)
    spec = _sf.ARMS[kind]
    z = _sf.MAT_THICKNESS_M + GUARD_HOVER_ABOVE_MAT_M + _sf.FINGERTIP_BELOW_EE_M[kind]
    out = []
    for r in np.linspace(spec['zone_inner_m'], spec['reach_m'][1], GUARD_HOVER_RADII):
        for az in np.linspace(-90.0, 90.0, GUARD_HOVER_AZIMUTHS):
            a = math.radians(float(az))
            q = model.solve((model.base_axis_x + r * math.cos(a), r * math.sin(a), z), roll=0.0)
            if q is not None:
                out.append([float(v) for v in q])
    return out


def guard_margin(calibration, profile, guard_parts):
    """``(ok, detail)``: the arm model of the solved parameters judged by the
    tower guard exactly as a program would be (the calibrated residual, the
    tower where the arm check placed it, :func:`guard_margin_envelope`): (a)
    HOME ↔ OBS with the claw open and closed, (b) the pinned route HOME → AC01
    … AC20 → HOME with the claw closed, (c) for every hover of the 78-pose grid
    with the claw open EITHER the direct line OBS ↔ hover OR hover ↔ HOME —
    with (a), the ladder of S6.4. ``guard_parts(calibration)`` -> ``(model,
    guard)`` builds the solved arm model and its guard (the node's: the arm
    model and the guard are not this package's)."""
    kind = _sf.arm_key(profile.profile_id)
    spec = _sf.ARMS[kind]
    model, guard = guard_parts(calibration)
    home = [float(v) for v in profile.home_joints_rad]
    obs = [float(v) for v in (profile.observe_pose_joints or spec['observe_joints_rad'])]
    g_open, g_closed = float(profile.gripper_open_rad), float(profile.gripper_closed_rad)

    def refused(a, b, g):
        return bool(guard.judge_leg(a, b, g, g).refused)

    detail = {'hovers': 0, 'via_home': 0}
    for g in (g_open, g_closed):
        if refused(home, obs, g):
            return False, dict(detail, failed='home_obs')
    route = [home] + [[float(v) for v in p] for p in spec['arm_check_poses_rad']] + [home]
    for k, (a, b) in enumerate(zip(route[:-1], route[1:])):
        if refused(a, b, g_closed):
            return False, dict(detail, failed='route', leg=k)
    for q in guard_margin_hovers(model, profile.profile_id):
        detail['hovers'] += 1
        if not refused(obs, q, g_open):
            continue
        if refused(q, home, g_open):
            return False, dict(detail, failed='hover', hover=q)
        detail['via_home'] += 1
    return True, detail


# ── one arm-check run ────────────────────────────────────────────────────────
class _Run:
    """What the capture thread and the program hooks share about one arm check."""

    def __init__(self, workflow_id, poses):
        self.workflow_id = workflow_id
        self.poses = [np.asarray(p, dtype=np.float64) for p in poses]
        self.pose = None             # 0-based pose of the program's current block
        self.dwell = False           # True while that pose's dwell (its wait block) runs
        self.samples = []            # (t, q (5,)) the stillness window's readings (_rest_window)
        self.still_since = None
        self.rested = {}             # pose -> median encoder readings of its rest
        self.captured = {}           # pose -> (median encoder readings, {tag id: median corners})
        self.looks = {}              # pose -> {tag id: TagObs} of its full-frame look
        self.streak = []             # the consecutive target looks of the current dwell: ({id: corners}, q)
        self.last_frame = None
        self.fresh = {}              # pose -> how many new pictures its rest was looked at in
        self.pose1_target = 0        # the most of this arm's target tags seen in pose 1's region
        self.pose1_foreign = 0
        self.failure = None          # (code, sentence) of a failed identity check
        self.cancelled = False
        self.ended = False           # the arm-check program ended
        self.home_id = None          # the identity check's way home
        self.final = False           # the arm check is being written: a cancel can no longer undo it
        self.mode = False            # the calibration mode is held: from the program's end to the result
        self.closed = False
        self.camera_profile_id = None
        self.board = _store.board()  # which arm it is, as known when the program started: the result is this one's


class _HandheldRun:
    """What the capture thread, the solve and a cancel share about one handheld step."""

    def __init__(self, capture, previous, camera_profile_id, started):
        self.capture = capture
        self.previous = previous     # the state before the step: a cancel returns to it
        self.camera_profile_id = camera_profile_id
        self.started = started
        self.last_frame = None
        self.last_frame_at = started     # when the last new frame arrived (no frame for long: the camera's hint)
        self.fault = None            # 'no_picture' | 'image_size': the camera's own hint, before the capture's
        self.published = None        # the progress last published (a look republishes only a change)
        self.last_preview = -math.inf
        self.preview_failed = False
        self.solving = False         # the capture ended; the solve is on its way
        self.resumes = 0             # solves that sent the student back for more photos
        self.cancelled = False
        self.closed = False
        self.final = False           # the step's last state is written (done, failed, cancelled): no look may
                                     # publish ``handheld_running`` over it, in the gap before the run is closed
        self.loop = 0                # the running capture loop's number: a loop whose number is stale stops


@dataclass
class Click:
    """A click of the outside stream for the tower calibration: the refusal
    (``message_de``), or the studio pixel to project with ``calibration`` onto
    the mat's top (``surface_z``) and the grasp height a Ziel there gets."""

    message_de: Optional[str] = None
    u_full: float = 0.0
    v_full: float = 0.0
    calibration: Optional[dict] = None
    surface_z: float = 0.0
    grasp_z: float = 0.0


class SceneCalibration:
    """See the module docstring. Thread-safe; nothing it calls back is called
    while its own lock is held."""

    STEPS = STEPS

    def __init__(self, profile, camera, calib_dir, *, detect: Callable, get_joints: Callable, fk: Callable,
                 guard_parts: Callable, start_program: Callable, stop_program: Callable,
                 claim_mode: Optional[Callable] = None, release_mode: Optional[Callable] = None,
                 log: Optional[Callable] = None, log_internal: Optional[Callable] = None,
                 on_state: Optional[Callable] = None, preview: Optional[Callable] = None, clock=time.monotonic,
                 wall=time.time, sleep=time.sleep, start_thread=_start_daemon) -> None:
        """``fk(q)`` -> ``(R, t)``: the real arm model's end effector (the
        program's Positions); ``guard_parts(calibration)`` -> ``(model,
        guard)``: :func:`guard_margin`'s; ``claim_mode()`` -> ``(ok,
        sentence)`` / ``release_mode()``: the node's calibration mode, which
        the handheld step owns while it runs; ``log``: a German Protokoll
        line; ``log_internal``: an English line for the server log only;
        ``on_state``: the state, at every change; ``preview(frame, tags,
        matched)``: the handheld step's live picture (the node draws and
        publishes it, the tags green when ``matched``; ``None``: no picture, and
        the state names none)."""
        self.profile = profile
        self.kind = _sf.arm_key(getattr(profile, 'profile_id', None))
        self.calib_dir = str(calib_dir)
        self._camera = camera
        self._store = _store.Store(self.calib_dir)
        self._detect = detect
        self._get_joints = get_joints
        self._fk = fk
        self._guard_parts = guard_parts
        self._start_program = start_program
        self._stop_program = stop_program
        self._claim_mode = claim_mode or (lambda: (True, ''))
        self._release_mode = release_mode or (lambda: None)
        self._log = log or (lambda _text: None)
        self._log_internal = log_internal or (lambda _text: None)
        self._on_state = on_state or (lambda _state: None)
        self._preview = preview
        self._clock = clock
        self._wall = wall
        self._sleep = sleep
        self._start_thread = start_thread
        self._lock = threading.RLock()
        self._run: Optional[_Run] = None
        self._handheld: Optional[_HandheldRun] = None
        self._internal = None        # (workflow_id, digest) of the program this service is starting
        self._internal_running = set()   # workflow ids of this service's own programs not yet ended
        self._approved = None        # the calibration the gate approved for the real run starting now
        self._gate_hold = None       # the workflow id of the real run holding the studio picture
        self._last_ok = None         # the last ok mat check of this boot
        self._state = self._state_dict('unknown', 'unknown', '')
        # The camera's own state rides the state: a change of it is published at once (release 2.41.12), so the
        # page sees a camera that was missing at a mat check come back without waiting for the 1 Hz re-send.
        listen = getattr(camera, 'add_state_listener', None)
        if callable(listen):
            listen(lambda: self._on_state(self.state()))

    # ── the state ────────────────────────────────────────────────────────────
    def _state_dict(self, state, code, message, *, notes=(), arm_check=None, quality=None, droop=None,
                    mat=None, handheld=None):
        return {'v': STATE_VERSION, 'state': state, 'code': code, 'message_de': message, 'notes': list(notes),
                'camera': None, 'arm_check': arm_check, 'handheld': handheld, 'quality': quality,
                'fixture': dict(_FIXTURE_STATE), 'droop_warning': droop, 'mat_check': mat, 'skip': None}

    def _set_state(self, state, code, message, **kw):
        with self._lock:
            self._state = self._state_dict(state, code, message, **kw)
        self._on_state(self.state())

    def state(self) -> dict:
        """The state topic's object (a copy; the camera's latest state and the skip's facts filled in now)."""
        with self._lock:
            out = json.loads(json.dumps(self._state))
        try:
            out['camera'] = self._camera.camera_state()
        except Exception:  # noqa: BLE001 — an unreadable camera state is no state
            out['camera'] = None
        camera_profile_id = out['camera'].get('profile_id') if isinstance(out['camera'], dict) else None
        try:
            out['skip'] = {'lens_ready': self._measured_lens(camera_profile_id) is not None,
                           'active': self._skipped()}
        except Exception:  # noqa: BLE001 — unreadable files are no facts
            out['skip'] = None
        return out

    def state_json(self) -> str:
        return json.dumps(self.state(), separators=(',', ':'), ensure_ascii=False)

    def _arm_state(self, run, pose=None):
        n = len(run.poses)
        i = run.pose if pose is None else pose
        return {'pose': max(1, min(n, (i or 0) + 1)), 'poses': n, 'captured': len(run.captured)}

    def _set_running(self, run, pose=None):
        arm = self._arm_state(run, pose)
        self._set_state('arm_check_running', 'arm_check_running', _t.arm_check_running_de(arm['pose'], arm['poses']),
                        arm_check=arm)

    # ── what is stored ───────────────────────────────────────────────────────
    def _read(self):
        return self._store.read(self.profile.profile_id, _CAPTURE_SIZE)

    def _read_baseline(self):
        """What the mat check measures against: a valid arm check, else a skip's camera-only record."""
        return self._store.read_baseline(self.profile.profile_id, _CAPTURE_SIZE)

    def _skipped(self) -> bool:
        """The mat check measures against a camera-only record: this robot runs without an arm check."""
        got = self._read_baseline()
        return got.status == 'ok' and _store.is_camera_only(got.data)

    def _measured_lens(self, camera_profile_id):
        """``(source, kb)`` of a measured lens of the streaming camera a skip may hold fixed — the
        pending handheld lens, else a stored camera-only record's, else a stored arm check's, each
        only under the same ``camera_profile_id`` (unknown on either side: none) — or ``None``."""
        hand = _hh.read(self.calib_dir, _CAPTURE_SIZE, camera_profile_id=camera_profile_id)
        if hand is not None:
            return 'handheld', dict(hand['kb'])
        if type(camera_profile_id) is not str:
            return None
        pid = self.profile.profile_id
        for source, got in (('camera_only', self._store.read_camera_only(pid, _CAPTURE_SIZE)),
                            ('arm_check', self._store.read(pid, _CAPTURE_SIZE))):
            if got.status == 'ok' and got.data.get('camera_profile_id') == camera_profile_id:
                return source, dict(got.data['kb'])
        return None

    def status(self):
        """``(a valid arm check exists, the state's sentence)`` for ``/calibration/status``."""
        return self._read().status == 'ok', self.state()['message_de']

    def _busy_message(self):
        """The sentence of the arm check or the handheld step under way, or ``None``."""
        with self._lock:
            if self._run is not None and not self._run.closed:
                return ARM_CHECK_BUSY_DE
            if self._handheld is not None:
                return HANDHELD_BUSY_DE
        return None

    def _busy(self) -> bool:
        return self._busy_message() is not None

    # ── /calibration/start ───────────────────────────────────────────────────
    def start(self, step):
        """``(ok, sentence)`` of a step of ``STEPS``. Never raises (it answers
        a ROS service callback)."""
        try:
            if step == 'mat_check':
                busy = self._busy_message()
                if busy is not None:
                    return False, busy
                result = self.run_mat_check()
                return result.ok, result.message_de
            if step == 'arm_check':
                return self.start_arm_check()
            if step == 'target_removed':
                return self.confirm_target_removed()
            if step == 'handheld':
                return self.start_handheld()
            if step == 'home':
                return self.go_home()
            if step == 'skip_arm_check':
                return self.skip_arm_check()
            if step == 'handheld_skip_spot':
                return self.skip_handheld_spot()
        except Exception as e:  # noqa: BLE001 — logged; the student gets the sentence
            self._log_internal(f'calibration step {step!r} failed: {type(e).__name__}: {e}')
            return False, CHECK_FAILED_DE
        raise ValueError(f'not a step of this service: {step!r}')

    # ── the mat check ────────────────────────────────────────────────────────
    def _streaming(self):
        try:
            state = self._camera.camera_state()
        except Exception:  # noqa: BLE001
            state = None
        return isinstance(state, dict) and state.get('state') == 'streaming'

    def _frames(self, n):
        """Up to ``n`` distinct full-resolution looks (the detector's
        ``tags.Frame``): the first once the picture has a frame (the camera's
        own first-frame wait after a fresh subscription), the others within
        ``MAT_FRAMES_WAIT_S`` of it. The window starts at the first frame, not
        at the request: the picture is released when idle, and a window
        counted from the request ran out during that wait (K-2)."""
        frames, seen = [], []
        deadline = None
        for _ in range(n + int(MAT_FRAMES_WAIT_S / _FRAME_POLL_S)):
            if len(frames) >= n:
                break
            got = self._camera.latest_frame(math.inf)
            if got is None:
                break
            if deadline is None:
                deadline = self._clock() + MAT_FRAMES_WAIT_S
            frame = got[0]
            if any(frame is s for s in seen):
                if self._clock() >= deadline:
                    break
                self._sleep(_FRAME_POLL_S)
                continue
            seen.append(frame)
            frames.append(self._detect(frame, None))
        return frames

    def run_mat_check(self, extra_notes=()):
        """The mat check now (three looks, no motion); its result, kept. A
        check that raised is the refusal ``check_failed``. ``extra_notes``
        join the state's notes (the skip's ``zone_outside_window``)."""
        profile = self._camera.profile()
        streaming = self._streaming()
        try:
            frames = self._frames(MAT_CHECK_FRAMES) if (profile == _sf.FIXTURE_ID and streaming) else []
            result = _mc.run(frames, self._store.baseline(), _sf.ARMS[self.kind],
                             profile_id=self.profile.profile_id, profile=profile, camera_streaming=streaming,
                             now=self._wall())
        except Exception as e:  # noqa: BLE001 — never into the caller (a ROS callback, a program start)
            self._log_internal(f'mat check failed: {type(e).__name__}: {e}')
            result = _mc.MatCheckResult(ok=False, code='check_failed', message_de=CHECK_FAILED_DE,
                                        stamp=float(self._wall()))
        try:
            self._store.write_mat_check_last(result.to_json())
        except (OSError, TypeError, ValueError) as e:
            self._log_internal(f'mat_check_last.json not written: {type(e).__name__}')
        if result.target_seen:
            got = self._read()
            if got.status == 'ok' and got.data.get('target_removed'):
                self._store.set_target_removed(self.profile.profile_id, False)
        with self._lock:
            if result.ok:
                self._last_ok = result
        if not self._busy():
            self._state_from_mat(result, extra_notes)
        return result

    def _state_from_mat(self, result, extra_notes=()):
        if result.ok:
            state = 'ok'
        elif result.code.startswith('needs_arm_check'):
            state = 'needs_arm_check'
        elif result.code == 'target_not_confirmed':
            state = 'confirm_target_removed'
        else:
            state = 'blocked'
        got = self._read_baseline()
        droop = quality = None
        if got.status == 'ok':
            quality = got.data.get('quality')
            if not _store.is_camera_only(got.data):
                droop = self._droop_state(got.data.get('droop_warning'))
        mat = {k: _finite_or_none(v) for k, v in result.to_json().items()
               if k not in ('T_cam_to_w', 'message_de', 'code', 'ok')}
        self._set_state(state, result.code, result.message_de, notes=tuple(result.notes) + tuple(extra_notes),
                        quality=quality, droop=droop, mat=mat)

    @staticmethod
    def _droop_state(warning):
        if not isinstance(warning, dict):
            return None
        joint, deg = warning.get('joint'), warning.get('deg')
        return {'joint': joint, 'deg': deg, 'message_de': _t.droop_warning_de(joint, deg)}

    def _usable_calibration(self):
        """``(calibration, warnings, refusal)`` for a real use of the camera (a
        program, a click): the mat check now; ``tags_hidden`` /
        ``fixture_hidden`` fall back to the last ok result of this boot."""
        result = self.run_mat_check()
        warnings = []
        if not result.ok:
            with self._lock:
                last = self._last_ok
            if result.code not in ('tags_hidden', 'fixture_hidden') or last is None:
                return None, [], result.message_de
            result = last
            warnings.append(_t.LAST_RESULT_WARNING_DE)
        got = self._read_baseline()
        if got.status != 'ok':
            return None, [], _t.BY_CODE['needs_arm_check/' + got.status]
        kb = got.data['kb']
        lens = KB(kb['f'], kb['aspect'], kb['cx'], kb['cy'], kb['k1'], kb['k2'])
        if _store.is_camera_only(got.data):
            # A skipped arm check: the real run is allowed, the risks are named in the Protokoll every time.
            warnings.append('[WARNUNG] ' + _t.ARM_CHECK_SKIPPED_DE)
        else:
            droop = self._droop_state(got.data.get('droop_warning'))
            if droop is not None:
                warnings.append('[WARNUNG] ' + droop['message_de'])
        calibration = {'intrinsics': lens.to_intrinsics_dict(), 'T_cam_to_w': np.asarray(result.T_cam_to_w),
                       'image_size': _CAPTURE_SIZE}
        return calibration, warnings, None

    # ── the program-start gate ───────────────────────────────────────────────
    def program_start_gate(self, workflow_json, workflow_id):
        """``None`` = the real program may start, else the German refusal. The
        service's own internal program passes once (its token). Under
        ``legacy`` every other real start is refused with the panel's
        ``camera_not_tower`` sentence, before anything is looked at: such a rig
        has no Roboter-Studio calibration (S7) while every real run carries the
        kit's arm model and table height, and the page alone (it holds such a
        rig in the simulator) is no fence against a start over rosbridge. An
        approved start holds the studio picture until :meth:`on_program_end`
        names it."""
        with self._lock:
            internal = self._internal
            if internal is not None and internal == (workflow_id, _digest(str(workflow_json))):
                self._internal = None
                self._approved = None
                return None
            self._approved = None
        if self._camera.profile() == 'legacy':
            return _t.CAMERA_NOT_TOWER_DE
        with self._lock:                 # a finished arm check is on its way: the arm model would change under the program
            if self._run is not None and not self._run.closed:
                return ARM_CHECK_BUSY_DE
        try:
            calibration, warnings, refusal = self._usable_calibration()
        except Exception as e:  # noqa: BLE001 — a gate that raised refuses, never passes
            self._log_internal(f'program start gate failed: {type(e).__name__}: {e}')
            return CHECK_FAILED_DE
        if refusal is not None:
            return refusal
        for text in warnings:
            self._log(text)
        with self._lock:
            self._approved = calibration
            hold, self._gate_hold = self._gate_hold is None, workflow_id
        if hold:
            self._camera.hold()
        return None

    def run_calibration(self):
        """The tower calibration the gate approved for the real run starting
        now and running until :meth:`on_program_end` (``_load_workflow_calibration``),
        or ``None``."""
        with self._lock:
            return self._approved

    def tower_scope(self) -> bool:
        """True unless the arm container states ``legacy`` (D63: ``None`` is the tower's scope too)."""
        return self._camera.profile() != 'legacy'

    # ── the click ────────────────────────────────────────────────────────────
    def click(self, camera, u, v):
        """A click on the outside stream for the tower calibration (A17): its
        studio pixel and the calibration to project it with, or the refusal;
        ``None`` when the click is not the tower's (another camera, ``legacy``)."""
        if camera != 'scene' or not self.tower_scope():
            return None
        calibration, _warnings, refusal = self._usable_calibration()
        if refusal is not None:
            return Click(message_de=refusal)
        u_full, v_full = studio_pixel(u, v)
        return Click(None, u_full, v_full, calibration, _sf.MAT_THICKNESS_M,
                     _sf.MAT_THICKNESS_M + _sf.FINGERTIP_BELOW_EE_M[self.kind])

    # ── the arm check ────────────────────────────────────────────────────────
    def _start_internal(self, payload, workflow_id):
        """Start one of this service's own programs; it counts as running (``_internal_running``,
        what a skip waits for) from before the start until :meth:`on_program_end` names it or the
        start fails."""
        text = json.dumps(payload, separators=(',', ':'))
        with self._lock:
            self._internal = (workflow_id, _digest(text))
            self._internal_running.add(workflow_id)
        started = False
        try:
            result = self._start_program(text, workflow_id)
            started = bool(result and result[0])
            return result
        finally:
            with self._lock:
                self._internal = None
                if not started:
                    self._internal_running.discard(workflow_id)

    def _home_deviation(self):
        """The largest ``|measured − HOME|`` over the arm joints (radians), or
        ``None`` when the joints cannot be read (none, short, non-finite)."""
        home = np.asarray([float(v) for v in self.profile.home_joints_rad], dtype=np.float64)
        q = self._measured()
        if q is None or q.shape != home.shape:
            return None
        return float(np.max(np.abs(q - home)))

    @staticmethod
    def _at_home(deviation) -> bool:
        """Every arm joint within ``ARM_CHECK_HOME_TOL_RAD`` of HOME; joints that
        could not be read (``None``) are not at HOME (fail closed)."""
        return deviation is not None and deviation <= ARM_CHECK_HOME_TOL_RAD

    def start_arm_check(self):
        """``(ok, sentence)``: start the arm-check program (see the module
        docstring). Only from HOME (X-TARGETSTART): the tower guard models the
        arm, never the clipped target, and from the observation pose the first
        leg would drive the target through the tower column; the route from
        HOME keeps it clear (``test_arm_check_target_fence.py``)."""
        profile = self._camera.profile()
        if profile is None:
            return False, _t.PROFILE_UNKNOWN_DE
        if profile != _sf.FIXTURE_ID or self.kind is None:
            return False, _t.CAMERA_NOT_TOWER_DE
        if not self._streaming():
            return False, _t.CAMERA_MISSING_DE
        busy = self._busy_message()
        if busy is not None:
            return False, busy
        deviation = self._home_deviation()
        if not self._at_home(deviation):
            self._log_internal(f'arm check refused: not at HOME (largest joint deviation {deviation} rad, '
                               f'tolerance {ARM_CHECK_HOME_TOL_RAD} rad)')
            return False, _t.ARM_CHECK_NEEDS_HOME_DE
        workflow_id = f'{PROGRAM_PREFIX}{int(self._wall())}'
        run = _Run(workflow_id, _sf.ARMS[self.kind]['arm_check_poses_rad'])
        try:
            run.camera_profile_id = (self._camera.camera_state() or {}).get('profile_id')
        except Exception:  # noqa: BLE001
            run.camera_profile_id = None
        with self._lock:
            busy = self._busy_message()
            if busy is not None:
                return False, busy
            self._run = run
            previous = self._state
        self._camera.hold()
        self._set_running(run, 0)
        try:
            ok, message = self._start_internal(arm_check_program(self.profile, self._fk), workflow_id)
        except Exception as e:  # noqa: BLE001 — a start that raised is a start that did not happen
            self._log_internal(f'arm check program not started: {type(e).__name__}: {e}')
            ok, message = False, _t.STOPPED_DE
        if not ok:
            with self._lock:
                run.closed = True
                if self._run is run:
                    self._run = None
                self._state = previous
            self._camera.release()
            self._on_state(self.state())
            return False, message
        self._start_thread(lambda: self._capture_loop(run), CAPTURE_THREAD)
        return True, _t.arm_check_running_de(1, len(run.poses))

    def confirm_target_removed(self):
        """Step ``target_removed``: set the stored flag, then the mat check."""
        busy = self._busy_message()
        if busy is not None:
            return False, busy
        if not self._store.set_target_removed(self.profile.profile_id, True):
            result = self.run_mat_check()
            return False, result.message_de
        result = self.run_mat_check()
        return result.ok, result.message_de

    def go_home(self):
        """Step ``home``: the panel's way to the Grundstellung, where the arm
        check starts. It looks first: one full-frame look showing any target
        tag of EITHER arm refuses with ``target_attached`` and nothing moves (a
        target clipped on away from HOME may pass the tower on the way). At
        HOME already: nothing to do. Otherwise :func:`home_program` through
        the same internal start the identity check's way home takes."""
        profile = self._camera.profile()
        if profile is None:
            return False, _t.PROFILE_UNKNOWN_DE
        if profile != _sf.FIXTURE_ID or self.kind is None:
            return False, _t.CAMERA_NOT_TOWER_DE
        busy = self._busy_message()
        if busy is not None:
            return False, busy
        if not self._streaming():
            return False, _t.CAMERA_MISSING_DE
        looks = self._frames(1)
        if not looks:
            return False, _t.CAMERA_MISSING_DE
        groups = _tags.classify(looks[0].tags, self.kind)
        if groups['target'] or groups['foreign_target']:
            return False, _t.TARGET_ATTACHED_DE
        if self._at_home(self._home_deviation()):
            return True, _t.ARM_AT_HOME_DE
        ok, message = self._start_internal(home_program(), f'{HOME_PROGRAM_PREFIX}{int(self._wall())}')
        return (True, _t.ARM_GOING_HOME_DE) if ok else (False, message)

    # ── skipping the arm check (owner request 2026-11-29) ────────────────────
    def skip_arm_check(self):
        """Step ``skip_arm_check``: ``(ok, sentence)`` — the camera-only calibration (see the
        module docstring). Nothing moves; refused while the arm check, the handheld step or a
        real run (this service's own way home included) is under way, over a stored arm check the
        mat check still accepts, and without a measured lens of this camera."""
        profile = self._camera.profile()
        if profile is None:
            return False, _t.PROFILE_UNKNOWN_DE
        if profile != _sf.FIXTURE_ID or self.kind is None:
            return False, _t.CAMERA_NOT_TOWER_DE
        busy = self._busy_message()
        if busy is not None:
            return False, busy
        with self._lock:
            program = self._gate_hold is not None or bool(self._internal_running)
        if program:
            # A real run (a student's, or this service's own way home) moves with the arm model: a retired arm check
            # would change that arm model under its feet.
            return False, _t.PROGRAM_RUNNING_DE
        if not self._streaming():
            return False, _t.CAMERA_MISSING_DE
        if self._read().status == 'ok':
            # A stored arm check is given up only where the panel offers the skip: when the mat check asks for a new
            # arm check (or the camera's sentence ends in it); never over an arm check still in force.
            check = self.run_mat_check()
            if check.ok:
                return False, _t.SKIP_NOT_NEEDED_DE
            if not (check.code.startswith('needs_arm_check') or check.code in SKIP_OFFERED_CODES):
                return False, check.message_de
        try:
            camera_profile_id = (self._camera.camera_state() or {}).get('profile_id')
        except Exception:  # noqa: BLE001
            camera_profile_id = None
        lens = self._measured_lens(camera_profile_id)
        if lens is None:
            return False, _t.SKIP_NEEDS_LENS_DE
        (source, kb), board = lens, _store.board()
        frames = self._frames(_co.SKIP_FRAMES)
        result = _co.run(frames, kb, profile_id=self.profile.profile_id, profile=profile, camera_streaming=True,
                         camera_profile_id=camera_profile_id, lens_source=source, image_size=_CAPTURE_SIZE,
                         created_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(self._wall())))
        readings = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in result.readings.items()}
        if not result.ok:
            self._log_internal(f'arm check skip refused: {result.code} {readings}')
            return False, result.message_de
        self._store.write_camera_only(_store.measured_with(result.record, board))
        zone_note = ('zone_outside_window',) if self._zone_outside_window(result.record) else ()
        try:
            retired = self._store.retire_arm_check()
        except OSError:                  # Windows, another program has it: the skip has failed, and none of it counts
            self._store.take_back_camera_only()
            raise
        if source == 'handheld':
            self._use_up_handheld()
        with self._lock:
            self._last_ok = None
        self._log_internal(f'arm check skipped: camera-only record written (lens {source}, an arm check retired: '
                           f'{retired}) {readings}')
        self._log('[WARNUNG] ' + _t.ARM_CHECK_SKIPPED_DE)
        mat = self.run_mat_check(extra_notes=zone_note)
        return (True, _t.SKIP_DONE_DE) if mat.ok else (False, mat.message_de)

    def cancel(self):
        """``/calibration/cancel`` while an arm check is under way: stop its
        program; nothing is written — refused (``ARM_CHECK_ALREADY_ENDED_DE``)
        once the arm check is being written (``run.final``). While the handheld step is under way: end
        it, nothing is written, the state is the one before the step — refused
        (``HANDHELD_ALREADY_ENDED_DE``) once the step's last state is decided
        (``run.final``: the lens file or the failure is being written); a second
        cancel of a cancelled step that is still ending gives the same answer
        again. ``None`` when neither is under way."""
        with self._lock:
            hand = self._handheld
            if hand is not None:
                if hand.cancelled:       # pressed again while the cancelled step's solve still runs: still stopped
                    return True, HANDHELD_STOPPED_DE
                if hand.final:           # the result is being written: a cancel can no longer undo it
                    return False, _t.HANDHELD_ALREADY_ENDED_DE
                hand.cancelled = True
                hand.final = True
                solving = hand.solving
                self._state = hand.previous
        if hand is not None:
            if not solving:          # else the solve sees the cancel, writes nothing and ends the step
                self._close_handheld(hand)
            self._on_state(self.state())
            return True, HANDHELD_STOPPED_DE
        with self._lock:
            run = self._run
            if run is None or run.closed:
                return None
            if run.final:
                return False, _t.ARM_CHECK_ALREADY_ENDED_DE
            run.cancelled = True
            running = not run.ended
        if running:
            try:
                self._stop_program(run.workflow_id)
            except Exception as e:  # noqa: BLE001 — a cancel answers a ROS callback
                self._log_internal(f'arm check program not stopped: {type(e).__name__}: {e}')
        return True, _t.STOPPED_DE

    # ── the program's own progress ───────────────────────────────────────────
    def on_workflow_status(self, payload):
        """A ``/workflow/status`` payload: follows the arm-check program's blocks."""
        try:
            block = str(payload.get('current_block_id') or '')
            if payload.get('phase') != 'running' or not block.startswith(PROGRAM_PREFIX):
                return
            workflow_id = payload.get('workflow_id')
        except AttributeError:
            return
        with self._lock:
            run = self._run
            if run is None or run.workflow_id != workflow_id or run.ended:
                return
            pose, dwell = None, False
            for prefix, is_dwell in ((_MOVE_PREFIX, False), (_WAIT_PREFIX, True)):
                if block.startswith(prefix) and block[len(prefix):].isdigit():
                    pose, dwell = int(block[len(prefix):]) - 1, is_dwell
            if pose is None or not 0 <= pose < len(run.poses):
                run.dwell = False
                return
            if pose != run.pose or dwell != run.dwell:
                run.streak = []
            run.pose, run.dwell = pose, dwell
            failed = run.failure is not None
        if not failed:
            self._set_running(run)

    def on_program_end(self, workflow_id, phase):
        """A real program ended (``phase`` ``None``: it never started). Releases
        the studio picture of a gated run; for the arm check: the solve, the
        stopped sentence, or the identity check's way home."""
        release = False
        with self._lock:
            self._internal_running.discard(workflow_id)
            self._approved = None        # an approval is the run's, never the next caller's
            if self._gate_hold is not None and self._gate_hold == workflow_id:
                self._gate_hold = None
                release = True
            run = self._run
        if release:
            self._camera.release()
        if run is None or run.closed:
            return
        if workflow_id == run.home_id:
            self._close(run)
            return
        if workflow_id != run.workflow_id:
            return
        with self._lock:
            if run.ended:
                return
            run.ended = True
            failure, cancelled = run.failure, run.cancelled
        if failure is not None:
            self._start_thread(lambda: self._go_home(run), WORK_THREAD)
        elif phase == 'finished' and not cancelled:
            self._hold_mode(run)
            self._start_thread(functools.partial(self._solve, run), WORK_THREAD)
        else:
            self._set_state('needs_arm_check', 'stopped', _t.STOPPED_DE)
            self._close(run)

    def _hold_mode(self, run) -> bool:
        """Nothing else moves the arm until the result is in force or has failed: its model and the tower guard change
        with it. The arm check's program has just given the arm back, so somebody may have been quicker."""
        if not run.mode:
            try:
                run.mode = bool(self._claim_mode()[0])
            except Exception as e:  # noqa: BLE001 — a claim that raised is a claim refused
                self._log_internal(f'calibration mode not claimed: {type(e).__name__}: {e}')
        return run.mode

    def _close(self, run):
        with self._lock:
            if run.closed:
                return
            run.closed = True
            if self._run is run:
                self._run = None
        self._camera.release()
        if run.mode:
            self._release_mode()

    def _go_home(self, run):
        home_id = f'{HOME_PROGRAM_PREFIX}{int(self._wall())}'
        with self._lock:
            run.home_id = home_id
        try:
            ok, message = self._start_internal(home_program(), home_id)
        except Exception as e:  # noqa: BLE001
            ok, message = False, f'{type(e).__name__}: {e}'
        if not ok:
            self._log_internal(f'arm check: way home not started: {message}')
            self._close(run)

    # ── the capture thread ───────────────────────────────────────────────────
    def _capture_loop(self, run):
        logged = False
        while True:
            with self._lock:
                if run.closed or run.ended or run.failure is not None:
                    return
            try:
                self.capture_tick()
            except Exception as e:  # noqa: BLE001 — logged once; the run's end decides
                if not logged:
                    logged = True
                    self._log_internal(f'arm check capture failed: {type(e).__name__}: {e}')
            self._sleep(CAPTURE_PERIOD_S)

    def _measured(self):
        try:
            q = self._get_joints()
        except Exception:  # noqa: BLE001
            return None
        try:
            if q is None or len(q) < 5:
                return None
            q = np.asarray([float(v) for v in list(q)[:5]], dtype=np.float64)
        except (TypeError, ValueError):
            return None
        return q if np.all(np.isfinite(q)) else None

    def _region(self, i):
        """The target's predicted image region at contract pose ``i``: the
        nominal arm and mount seen by the contract camera, grown by
        ``REGION_MARGIN_PX`` and cut to the image."""
        _ids, Xt = _ac.target_model(self.kind)
        M = _ac.mount_nominal(self.kind)
        E = _chain.ee(self.kind, np.asarray(_sf.ARMS[self.kind]['arm_check_poses_rad'][i], dtype=np.float64))
        X = (Xt @ M[:3, :3].T + M[:3, 3]) @ E[:3, :3].T + E[:3, 3]
        X[:, 2] += _sf.LIFT_M
        R0, t0 = _mc.contract_camera(_chain.BASE_AXIS_X[self.kind])
        lens = _sf.LENS_NOMINAL
        uv = _mc.project(X, R0, t0, (lens['f_px'], lens['aspect'], lens['cx'], lens['cy'], lens['k1'], lens['k2']))
        w, h = _CAPTURE_SIZE
        lo = np.maximum(uv.min(axis=0) - REGION_MARGIN_PX, 0.0)
        hi = np.minimum(uv.max(axis=0) + REGION_MARGIN_PX, (w - 1.0, h - 1.0))
        return float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])

    def _look(self, run, roi):
        """A NEW frame's tags (``tags.Frame``), or ``None``."""
        got = self._camera.latest_frame(LOOK_MAX_AGE_S, 0.0)
        if got is None:
            return None
        frame = got[0]
        if frame is run.last_frame:
            return None
        run.last_frame = frame
        if run.pose is not None:
            run.fresh[run.pose] = run.fresh.get(run.pose, 0) + 1
        return self._detect(frame, roi)

    def capture_tick(self):
        """One step of the capture rule (the capture thread calls it at 10 Hz)."""
        with self._lock:
            run = self._run
            if run is None or run.closed or run.ended or run.failure is not None:
                return
        now = self._clock()
        q = self._measured()
        if q is None:
            # a reading that cannot be taken breaks the rest and its look streak: no window bridges it
            with self._lock:
                run.samples = []
                run.still_since = None
                run.streak = []
            return
        with self._lock:
            run.samples, span = _rest_window(run.samples + [(now, q)], now)
            stack = np.stack([s for _t, s in run.samples])
            still = span >= STILL_WINDOW_S - 1e-9 and float(np.max(stack.max(axis=0) - stack.min(axis=0))) < \
                STILL_TOL_RAD
            if not still:
                run.still_since = None
                run.streak = []
                return
            if run.still_since is None:
                # counted from STILL_WINDOW_S before the tick that proved it, never from an older reading: a
                # stalled thread's gap is no rest the pose-1 check may count
                run.still_since = now - min(span, STILL_WINDOW_S)
            i, dwell = run.pose, run.dwell
            if i is None or not dwell:
                return
            median = np.median(stack, axis=0)
            run.rested[i] = median
            need_look = i not in run.looks
            need_target = i not in run.captured
        if need_look:
            look = self._look(run, None)
            if look is not None:
                with self._lock:
                    run.looks[i] = dict(look.tags)
        if need_target:
            look = self._look(run, self._region(i))
            if look is not None:
                self._target_look(run, i, look, median)
        if i == 0:
            self._identity_check(run, now)

    def _target_look(self, run, i, look, q):
        groups = _tags.classify(look.tags, self.kind)
        own = {tid: np.asarray(look.tags[tid].corners, dtype=np.float64) for tid in groups['target']}
        with self._lock:
            if i == 0:
                run.pose1_target = max(run.pose1_target, len(own))
                run.pose1_foreign = max(run.pose1_foreign, len(groups['foreign_target']))
            if len(own) < _ac.CAPTURE_MIN_TARGET_TAGS:
                run.streak = []
                return
            if run.streak and not _ac.still_between(run.streak[-1][0], own, LOOK_STABLE_PX):
                run.streak = []
            run.streak.append((own, q))
            if len(run.streak) < CAPTURE_LOOKS:
                return
            looks = run.streak[-CAPTURE_LOOKS:]
            common = [tid for tid in looks[-1][0] if all(tid in lk for lk, _q in looks)]
            target = {tid: np.median(np.stack([lk[tid] for lk, _q in looks]), axis=0) for tid in common}
            measured = np.median(np.stack([s for _lk, s in looks]), axis=0)
            if _ac.capturable(run.poses[i], measured, len(target)):
                run.captured[i] = (measured, target)
            run.streak = []
        self._set_running(run)

    def _identity_check(self, run, now):
        with self._lock:
            if run.failure is not None or run.still_since is None or now - run.still_since < POSE1_CHECK_S - 1e-9:
                return
            if run.fresh.get(0, 0) <= CAPTURE_LOOKS:
                return               # a PC that stood still has not looked: as many as _for_want_of_pictures asks of a pose
            failure = None
            if 0 not in run.captured and run.pose1_target < _ac.CAPTURE_MIN_TARGET_TAGS:
                failure = 'foreign_target' if run.pose1_foreign > 0 else 'target_not_seen'
            elif 0 in run.looks:
                groups = _tags.classify(run.looks[0], self.kind)
                if (len(groups['foreign_mat']) >= _mc.WRONG_MAT_TAGS
                        and len(groups['field']) < _mc.WRONG_MAT_TAGS):
                    failure = 'wrong_mat'
                elif len(groups['field']) < _mc.MIN_FIELD_TAGS:
                    failure = 'tags_hidden'
                elif len(groups['fixture']) < len(_tags.FIXTURE_IDS):
                    failure = 'fixture_hidden'
            if failure is None:
                return
            run.failure = (failure, _t.BY_CODE[failure])
        self._set_state('needs_arm_check', failure, _t.BY_CODE[failure])
        self._log(_t.BY_CODE[failure])
        try:
            self._stop_program(run.workflow_id)
        except Exception as e:  # noqa: BLE001 — the program then ends on its own; the failure stands
            self._log_internal(f'arm check program not stopped: {type(e).__name__}: {e}')

    # ── the solve ────────────────────────────────────────────────────────────
    def _records(self, run):
        with self._lock:
            records = []
            for i in sorted(set(run.rested) | set(run.captured)):
                commanded = tuple(float(v) for v in run.poses[i])
                if i in run.captured:
                    measured, target = run.captured[i]
                else:
                    measured, target = run.rested[i], None
                records.append(_ac.PoseRecord(i, commanded, tuple(float(v) for v in measured), target))
            looks = [run.looks[i] for i in sorted(run.looks)]
        return records, looks

    def _judged(self, run, records, looks, lens_prior):
        """``(result, refusal)`` of one solve of the captured data: ``arm_check.run`` with ``lens_prior``, then
        ``guard_margin`` on a solve that passed; ``refusal`` is ``(code, sentence)`` or ``None``."""
        result = _ac.run(records, looks, profile_id=self.profile.profile_id, image_size=_CAPTURE_SIZE,
                         camera_profile_id=run.camera_profile_id, lens_prior=lens_prior)
        refusal = None if result.ok else (result.code, result.message_de)
        if not result.ok and isinstance(result.details, dict) and 'gates' in result.details:
            try:                 # 2.41.14 (WP-R1): which gate refused and by how much, for the maintainer
                failed = _ac.failed_readings(_ac.gate_readings(result.details))
                self._log_internal(f'arm check refused: {result.code}; failed {_ac.readings_text(failed)}')
            except Exception as e:  # noqa: BLE001 — a log line never changes a verdict
                self._log_internal(f'arm check refused: {result.code}; readings unavailable ({type(e).__name__})')
        if refusal is None:
            ok, detail = guard_margin(result.calibration, self.profile, self._guard_parts)
            if not ok:
                self._log_internal(f'arm check refused by guard_margin: {detail}')
                refusal = ('guard_margin', _t.GUARD_MARGIN_DE)
        return result, refusal

    def _for_want_of_pictures(self, run):
        """The refusal that names the pictures, or ``None``. A pose needs one new picture for the table and ``CAPTURE_LOOKS`` for the target; a
        rest with fewer cannot be captured whatever the light. They have to be the reason: with those poses the arm check had had enough."""
        with self._lock:
            captured, n = len(run.captured), len(run.poses)
            late = sum(run.fresh.get(i, 0) <= CAPTURE_LOOKS for i in range(n) if i not in run.captured)
        if captured + late < _ac.MIN_POSES:
            return None
        self._log_internal(f'arm check: {late} of {n} poses had {CAPTURE_LOOKS} new pictures or fewer')
        return 'pictures_late', _t.pictures_late_de(captured, n)

    def _solve(self, run):
        try:
            records, looks = self._records(run)
            handheld = _hh.read(self.calib_dir, _CAPTURE_SIZE, camera_profile_id=run.camera_profile_id)
            result, refusal = self._judged(run, records, looks, handheld)
            if handheld is not None and refusal is not None and refusal[0] not in PRE_SOLVE_CODES:
                # The held handheld lens did not fit this arm check (its model cannot carry every camera's
                # decentering, or the hand photos were off): the SAME captured data is solved once more with the
                # lens free, as an arm check without a handheld lens does. Nothing moves again; a pass is written
                # and uses the handheld lens up, so the camera never loops between the arm check and the hand step.
                free, free_refusal = self._judged(run, records, looks, None)
                if free_refusal is None:
                    self._log_internal(f'arm check with the handheld lens refused ({refusal[0]}); '
                                       'the free-lens solve of the same data passes')
                    self._log(_t.ARM_CHECK_LENS_FREED_DE)
                    result, refusal = free, None
                else:
                    self._log_internal(f'arm check with the handheld lens refused ({refusal[0]}); '
                                       f'the free-lens solve too ({free_refusal[0]})')
            if refusal is not None and refusal[0] == 'too_few_poses':
                refusal = self._for_want_of_pictures(run) or refusal
            with self._lock:             # the cancel's last chance: past this the arm check is written and stands
                cancelled = run.cancelled
                run.final = refusal is None and not cancelled
            droop = self._droop_state(result.droop_warning)
            for text in result.warnings_de:
                self._log('[WARNUNG] ' + text)
            if cancelled:
                self._set_state('needs_arm_check', 'stopped', _t.STOPPED_DE)
            elif refusal is not None:
                self._log(refusal[1])
                self._set_state('needs_arm_check', refusal[0], refusal[1], notes=result.notes, droop=droop)
            else:
                notes = tuple(result.notes)
                if self._zone_outside_window(result.calibration):
                    notes += ('zone_outside_window',)
                    result.calibration['notes'] = list(notes)
                self._set_state('arm_check_running', 'arm_check_saving', _t.ARM_CHECK_SAVING_DE,
                                arm_check=self._arm_state(run, len(run.poses)))
                end = self._clock() + MODE_WAIT_S
                while not self._hold_mode(run) and self._clock() < end:      # a jog, a way home: seconds
                    self._sleep(MODE_POLL_S)
                with _pc.patience(_pc.SCAN_WAIT_S):          # this worker's own time; no callback waits (Windows)
                    self._store.write(_store.measured_with(result.calibration, run.board))
                    # A real arm check replaces a skip's camera-only record.
                    self._store.discard_camera_only()
                if handheld is not None:
                    self._use_up_handheld()
                with self._lock:
                    self._last_ok = None
                self._set_state('confirm_target_removed', 'confirm_target_removed', _t.CONFIRM_TARGET_REMOVED_DE,
                                notes=notes, quality=result.calibration['quality'], droop=droop)
        except Exception as e:  # noqa: BLE001 — a solve that raised writes nothing
            self._log_internal(f'arm check solve failed: {type(e).__name__}: {e}')
            self._set_state('needs_arm_check', 'stopped', _t.NOT_SAVED_DE if run.final else _t.STOPPED_DE)
        finally:
            self._close(run)

    def _zone_outside_window(self, record) -> bool:
        """2.41.14 (WP-R3, data quality, never a refusal): True — and ONE ``[WARNUNG]`` — when part of this arm's
        printed zone at a cube's top lies outside the window a recording keeps, seen by the camera ``record``
        stores (``arm_check.zone_in_window``)."""
        try:
            kind = _sf.arm_key(self.profile.profile_id)
            margin = _ac.zone_in_window(*_ac.camera_of_record(record, kind), kind)
        except Exception as e:  # noqa: BLE001 — a note never stops a calibration
            self._log_internal(f'zone in the window not judged: {type(e).__name__}: {e}')
            return False
        if margin >= 0.0:
            return False
        self._log_internal(f'zone outside the recorded window: smallest margin {margin:.1f} px')
        self._log('[WARNUNG] ' + _t.ZONE_OUTSIDE_WINDOW_DE)
        return True

    def _use_up_handheld(self):
        """The written arm check holds the handheld lens now: the result is used
        up. A file left behind is held by the next arm check too (the same lens)."""
        try:
            _hh.discard(self.calib_dir)
        except OSError as e:
            self._log_internal(f'{_hh.FILE_NAME} not removed: {type(e).__name__}')

    # ── the handheld step („Kamera mit der Tafel vermessen“, decision D9's fallback) ──
    def start_handheld(self):
        """``(ok, sentence)``: the plan for the arm where it stands (too few
        spots: refused, nothing claimed or held), then claim the calibration
        mode, hold the studio camera and start the capture thread (see the
        module docstring)."""
        profile = self._camera.profile()
        if profile is None:
            return False, _t.PROFILE_UNKNOWN_DE
        if profile != _sf.FIXTURE_ID or self.kind is None:
            return False, _t.CAMERA_NOT_TOWER_DE
        if not self._streaming():
            return False, _t.CAMERA_MISSING_DE
        try:
            camera_profile_id = (self._camera.camera_state() or {}).get('profile_id')
        except Exception:  # noqa: BLE001
            camera_profile_id = None
        joints = self._measured()
        capture = _hh.Capture(self.kind, image_size=_CAPTURE_SIZE, joints=joints)
        busy = self._busy_message()
        if busy is not None:
            return False, busy
        if len(capture.plan) < _hh.MIN_PHOTOS:
            self._log_internal(f'handheld refused: the arm leaves {len(capture.plan)} spots '
                               f'({" ".join(s.name for s in capture.plan) or "none"})')
            return False, _t.HANDHELD_ARM_IN_THE_WAY_DE
        with self._lock:
            busy = self._busy_message()
            if busy is not None:
                return False, busy
            run = _HandheldRun(capture, self._state, camera_profile_id, self._clock())
            self._handheld = run         # from here on a second start is busy
        try:
            ok, message = self._claim_mode()
        except Exception as e:  # noqa: BLE001 — a claim that raised is a claim refused
            self._log_internal(f'calibration mode not claimed: {type(e).__name__}: {e}')
            ok, message = False, CHECK_FAILED_DE
        if not ok:
            with self._lock:
                run.closed = True
                self._handheld = None
            return False, message
        replaced = ', '.join(f'{a}->{b or "none"}' for a, b in capture.replaced)
        self._log_internal(f'handheld plan: {" ".join(s.name for s in capture.plan)} (joints '
                           f'{"unknown" if joints is None else "measured"}'
                           f'{"; replaced: " + replaced if replaced else ""})')
        self._camera.hold()
        self._set_handheld_running(run)
        self._start_capture_loop(run)
        return True, _t.handheld_running_de(0, len(capture.plan))

    def _handheld_progress(self, run, now):
        """The state's ``handheld`` object: the capture's progress and hint (a camera fault's own hint first),
        plus the live picture's topic and size when the node publishes one (a page reads its absence as a robot
        without the picture)."""
        with self._lock:
            progress = run.capture.progress(now)
            fault = run.fault
        if fault is not None:
            progress['hint'] = {'code': fault, 'message_de': _t.handheld_hint_de(fault)}
        if self._preview is not None:
            progress['preview'] = {'topic': PREVIEW_TOPIC, 'width': PREVIEW_SIZE[0], 'height': PREVIEW_SIZE[1]}
        return progress

    def _set_handheld_running(self, run, force=True):
        """The state ``handheld_running`` with the progress now; published only when it changed (a look comes
        several times a second, the hint and the counts change far less often) unless ``force``. The check and the
        write are ONE lock hold: a look still on its way when the step ended (too few photos, the solve's answer,
        a cancel) never writes the running state over the last one (:meth:`_set_final_state`)."""
        progress = self._handheld_progress(run, self._clock())
        key = json.dumps(progress, sort_keys=True)
        message = _t.handheld_running_de(progress['photos'], progress['photos_needed'])
        with self._lock:
            if run.closed or run.final or (not force and key == run.published):
                return
            run.published = key
            self._state = self._state_dict('handheld_running', 'handheld_running', message, handheld=progress)
        self._on_state(self.state())

    def _set_final_state(self, run, state, code, message, **kw):
        """The step's last state, written in the lock hold that marks the run ``final`` (nothing after it may
        publish ``handheld_running``); a cancelled run keeps the state its cancel restored. ``True`` when the
        state was written: only then may the caller log its sentence (a cancel in between logs nothing)."""
        with self._lock:
            if run.cancelled:
                return False
            run.final = True
            self._state = self._state_dict(state, code, message, **kw)
        self._on_state(self.state())
        return True

    def _start_capture_loop(self, run):
        """Start the capture thread under a new loop number: a loop asleep when a ``needs_more`` resumed the capture
        wakes to a stale number and stops, so one loop looks at a time."""
        with self._lock:
            run.loop += 1
            number = run.loop
        self._start_thread(lambda: self._handheld_loop(run, number), CAPTURE_THREAD)

    def _handheld_loop(self, run, number):
        logged = False
        while True:
            with self._lock:
                if run.closed or run.solving or run.loop != number:
                    return
            try:
                self.handheld_tick()
            except Exception as e:  # noqa: BLE001 — logged once; a cancel ends the step
                if not logged:
                    logged = True
                    self._log_internal(f'handheld capture failed: {type(e).__name__}: {e}')
            self._sleep(CAPTURE_PERIOD_S)

    def handheld_tick(self):
        """One full-frame look of the handheld capture (the capture thread calls
        it at up to 10 Hz): the look is timed by its frame (``latest_frame``'s
        age), the live picture of that frame with its tags (green when that look
        lay in place) goes to the node (at most ``PREVIEW_MAX_HZ``), the state
        follows the capture; with no spot left open the capture's end is decided
        once (:meth:`_finish_capture_locked`)."""
        with self._lock:
            run = self._handheld
            if run is None or run.closed or run.solving:
                return
        now = self._clock()
        got = self._camera.latest_frame(LOOK_MAX_AGE_S, 0.0)
        if got is None:
            with self._lock:
                if now - run.last_frame_at > HANDHELD_NO_FRAME_S:
                    run.fault = 'no_picture'
            self._set_handheld_running(run, force=False)
            return
        frame, age = got
        if frame is run.last_frame:
            return
        run.last_frame = frame
        seen = self._detect(frame, None)
        with self._lock:
            run.last_frame_at = now
            run.fault = None if (int(seen.width), int(seen.height)) == _CAPTURE_SIZE else 'image_size'
            if run.fault is not None or run.closed or run.solving:
                taken = None
            else:
                taken = run.capture.offer(seen.tags, now - float(age))
            outlines = dict(run.capture.last_tags) if run.fault is None else {}
            matched = run.fault is None and run.capture.in_place
            finish = self._finish_capture_locked(run) if run.fault is None else None
            photo = run.capture.photos[-1] if taken == 'photo' else None
            n_photos = len(run.capture.photos)
            match = run.capture.last_match
            refused_at = run.capture.spot.name if taken == 'unsharp' and run.capture.spot is not None else None
            refused_rms = run.capture.last_refused_rms
        if photo is not None:
            ray, normal = match if match is not None else (float('nan'), float('nan'))
            self._log_internal(
                f'handheld photo {n_photos}: spot {photo.spot}, {len(photo.ids)} tags, rms {photo.rms_px:.3f} px, '
                f'ray {ray:.1f} deg, normal {normal:.1f} deg, tilt {photo.tilt_deg:.0f} deg, distance '
                f'{photo.distance_m:.2f} m, dropped tags {list(photo.dropped)}')
        elif taken == 'unsharp':
            rms = 'unknown' if refused_rms is None else f'{refused_rms:.3f} px'
            self._log_internal(f'handheld photo refused at {refused_at}: unsharp (rms {rms})')
        if run.fault is None:
            self._send_preview(run, frame, outlines, matched, now)
        if finish != 'too_few':
            self._set_handheld_running(run, force=False)
        self._act_on_finish(run, finish)

    def _finish_capture_locked(self, run):
        """The capture's end, decided ONCE (called with ``self._lock`` held by
        both the tick and the skip: the skip arrives on the service thread while
        the tick runs its detection outside the lock, review finding F3):
        ``None`` unless the run is open, not yet solving and has no spot left
        open; then ``run.solving`` is set and the answer is ``'solve'`` with
        enough photos, else ``'too_few'``. The caller acts on it after the lock
        (:meth:`_act_on_finish`)."""
        if run.closed or run.solving or not run.capture.finished:
            return None
        run.solving = True
        return 'solve' if run.capture.enough else 'too_few'

    def _act_on_finish(self, run, finish):
        if finish == 'solve':
            self._start_thread(functools.partial(self._handheld_solve, run), WORK_THREAD)
        elif finish == 'too_few':
            self._fail_too_few(run)

    def _fail_too_few(self, run):
        """Skipped spots left too few photos (``handheld.enough``): the step ends at once, nothing written."""
        with self._lock:
            cancelled = run.cancelled
            photos, skipped = len(run.capture.photos), run.capture.skipped
        try:
            if cancelled:
                return
            message = _t.HANDHELD_FAILED_BY_REASON_DE['too_few']
            handheld = self._handheld_progress(run, self._clock())
            handheld.pop('hint', None)
            handheld.pop('preview', None)
            handheld['failure'] = 'too_few'
            self._log_internal(f'handheld too few: {photos} photos, skipped {list(skipped)}')
            if self._set_final_state(run, 'needs_arm_check', 'handheld_failed', message, handheld=handheld):
                self._log(message)
        finally:
            self._close_handheld(run)

    def skip_handheld_spot(self):
        """``(ok, sentence)`` of step ``handheld_skip_spot``: skip the current
        spot (a reserve takes the place after it, ``handheld.Capture.skip``);
        refused without a step under way and while its photos are solved. With
        no spot left open the capture's end is decided here
        (:meth:`_finish_capture_locked`). The answer is the hint line now."""
        with self._lock:
            run = self._handheld
            if run is None or run.closed:
                return False, _t.HANDHELD_NOT_RUNNING_DE
            if run.solving:
                return False, _t.HANDHELD_SOLVING_DE
            now = self._clock()
            skipped = run.capture.spot
            following = run.capture.skip(now)
            finish = self._finish_capture_locked(run)
            code, fields = run.capture.hint(now)
        self._log_internal(f'handheld spot skipped: {skipped.name if skipped is not None else None} '
                           f'(next {following.name if following is not None else "none"})')
        if finish == 'too_few':
            self._act_on_finish(run, finish)
            return True, _t.HANDHELD_FAILED_BY_REASON_DE['too_few']
        self._set_handheld_running(run)
        self._act_on_finish(run, finish)
        return True, _t.handheld_hint_de(code, **fields)

    def _send_preview(self, run, frame, outlines, matched, now):
        """The live picture of this look (the frame and ITS tags: one frame by construction; ``matched``: that
        look's board lay in place), at most ``PREVIEW_MAX_HZ``; never raises into the capture."""
        if self._preview is None or now - run.last_preview < 1.0 / PREVIEW_MAX_HZ - 1e-9:
            return
        run.last_preview = now
        try:
            self._preview(frame, outlines, matched)
        except Exception as e:  # noqa: BLE001 — the picture is a courtesy; the capture goes on
            if not run.preview_failed:
                run.preview_failed = True
                self._log_internal(f'calibration preview failed: {type(e).__name__}: {e}')

    def _handheld_solve(self, run):
        resumed = False
        try:
            with self._lock:
                photos = list(run.capture.photos)
                looks, rejected = run.capture.looks, dict(run.capture.rejected)
                skipped = run.capture.skipped
            started = self._clock()
            result = _hh.solve(photos, allow_more=run.resumes < _hh.MAX_RESUMES)
            with self._lock:
                cancelled = run.cancelled
            if cancelled:
                return
            kb = {k: round(v, 4) for k, v in result.kb.items()}
            if not result.ok and result.gates:
                # 2.41.14 (WP-R1): the gate that refused the solve and its number
                self._log_internal(f'handheld solve refused: {result.code}; failed '
                                   f'{_ac.readings_text(_ac.failed_readings(_hh.gate_readings(result)))}')
            self._log_internal(
                f'handheld solve {result.code}: {len(photos)} photos '
                f'({sum(1 for p in photos if p.target == "board")} board), {looks} looks in '
                f'{started - run.started:.0f} s, refused {rejected}, rms {result.rms_px:.3f} px, per photo '
                f'{[round(v, 3) for v in result.per_photo_rms]}, dropped {list(result.dropped)}, bow '
                f'{result.bow_m * 1000.0:.2f} mm, anisotropy {result.anisotropy:.4f}, kb {kb}, skipped '
                f'{list(skipped)}, solve {self._clock() - started:.1f} s')
            if result.code == 'needs_more':
                with self._lock:
                    if run.cancelled or run.closed:
                        return
                    run.capture.drop(result.dropped)
                    run.capture.note('needs_more', self._clock())
                    run.solving = False
                    run.resumes += 1
                self._set_handheld_running(run)
                self._start_capture_loop(run)
                resumed = True           # only now: a restart that raised ends the step in ``finally`` below
                return
            handheld = self._handheld_progress(run, self._clock())
            handheld.pop('hint', None)
            handheld.pop('preview', None)
            handheld['rms_px'] = _finite_or_none(float(result.rms_px))
            if result.ok:
                with self._lock:         # the cancel's last chance: past this the file is written and stands
                    if run.cancelled:
                        return
                    run.final = True
                handheld['quality'] = result.quality
                with _pc.patience(_pc.SCAN_WAIT_S):          # as the arm check's
                    _hh.write(self.calib_dir, _hh.result_dict(
                        result, photos, camera_profile_id=run.camera_profile_id, image_size=_CAPTURE_SIZE,
                        created_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(self._wall())), skipped=skipped))
                self._set_final_state(run, 'needs_arm_check', 'handheld_done', result.message_de, handheld=handheld)
            else:
                handheld['failure'] = result.code
                if self._set_final_state(run, 'needs_arm_check', 'handheld_failed', result.message_de,
                                         handheld=handheld):
                    self._log(result.message_de)
        except Exception as e:  # noqa: BLE001 — a solve that raised writes nothing
            self._log_internal(f'handheld solve failed: {type(e).__name__}: {e}')
            if self._set_final_state(run, 'needs_arm_check', 'handheld_failed', _t.HANDHELD_FAILED_DE):
                self._log(_t.HANDHELD_FAILED_DE)
        finally:
            if not resumed:
                self._close_handheld(run)

    def _close_handheld(self, run):
        with self._lock:
            if run.closed:
                return
            run.closed = True
            if self._handheld is run:
                self._handheld = None
        self._camera.release()
        self._release_mode()
