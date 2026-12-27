#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Perception block handlers.

Detect/count/wait blocks return values to the interpreter; they are
called via ``_eval_value`` rather than ``_exec_statement``. The
returned objects are ``Detection`` instances (or counts / booleans);
motion handlers' ``_resolve_target`` knows how to read
``world_xyz_m`` from them.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import math
import threading
import time
from typing import Any, NamedTuple, Optional

import numpy as np

from physical_ai_server.workflow import claims as _claims
from physical_ai_server.workflow.handlers import motion as _motion
from physical_ai_server.workflow.handlers.motion import GraspSkip, WorkflowError

# Tag-edge sanity gate: the back-projected tag side length must be within this
# fraction of the catalog tag_size_m, else the corner geometry is untrustworthy
# and we treat the orientation as unknown (→ the instance is skipped rather than
# grasped with a wrong wrist roll). Rig-tunable; generous by default so only
# gross errors (≈2× scale) trip it. env-forwarding-guard: this var is forwarded
# in robotis_ai_setup/docker/docker-compose.yml.
#
# WHAT IT IS NOT, corrected 2026-09-07: this gate does NOT catch a mis-calibrated
# PLANE HEIGHT, which an earlier revision of this comment claimed for it. The
# back-projected edge scales with the assumed plane depth, so tripping a 0.5
# tolerance takes a plane error of roughly HALF the camera-to-table distance,
# while a plane error one order of magnitude smaller than that already ruins the
# grasp. Measured against the real ``tag_edge_length_base`` /
# ``project_pixel_to_table`` (102° HFOV / 640 px, camera 0.55 m up, pitched 25°,
# a 24 mm tag at base (0.18, 0) and (0.25, 0.10)):
#
#   plane error   edge deviation      lateral grasp offset      gate trips?
#      10 mm          1.8 %             5.1 mm /  6.6 mm            no
#      20 mm          3.6 %            10.2 mm / 13.2 mm            no
#      50 mm          9.1 %            25.5 mm / 33.1 mm            no
#     200 mm         36.4 %           101.9 mm / 132.4 mm           no
#     300 mm         54.5 %           152.8 mm / 198.7 mm          YES
#
# i.e. by the time the gate fires, the grasp point is out by more than the whole
# object. It is a ~2× WRONG-OBJECT-SCALE detector — the wrong tag size in the
# catalog, or a tag printed at the wrong scale — and it is a good one for that.
# Tightening the tolerance is NOT the fix: corner noise alone moves the recovered
# edge by percent, so a threshold small enough to see 20 mm of plane error would
# reject legitimate detections. Detecting a wrong plane height needs a second,
# independent measurement of it (the mat check fits the camera to the mat's own
# printed tags at every program start) — not a stricter edge gate.
_TAG_EDGE_TOL_FRAC = max(0.0, _motion._safe_float('EDUBOTICS_TAG_EDGE_TOL_FRAC', 0.5))

# Multi-frame yaw averaging for the grasped instance. Yaw error scales as
# pixel_noise / tag_edge_pixels, so a single frame's corner noise mis-pinches
# the wrist. We sample N live scene frames of the SAME tag, circular-mean the
# per-frame tag_yaw_base, and gate on the mean resultant length R (≈1 = tight
# agreement, low = scattered/untrustworthy → drop the yaw so the existing
# skip-on-unreadable-yaw path handles it rather than blind-grasping).
# env-forwarding-guard: both vars are forwarded in
# robotis_ai_setup/docker/docker-compose.yml.
#
# CLAMPED AT BOTH ENDS, and the ceiling is load-bearing rather than tidy.
# ``_sample_tag_yaw`` runs ``2 * _TAG_YAW_FRAMES`` detect attempts spaced
# ``_TAG_YAW_FRAME_INTERVAL_S``, measured at ≈ 0.0752 s PER FRAME (7 → 0.510 s,
# 200 → 15.03 s, 8000 → ≈ 601 s), and its only caller is ``grasp_object``, which
# holds ``ctx.motion_lock`` for the WHOLE grasp — doubled again by
# ``GRASP_RETRY + 1`` attempts. Since the motion lock lost its bound
# (``motion._hold_motion_lock``), "every holder is bounded" is the argument that
# replaces it, so an UNCAPPED frame count would be a hole in that argument, not
# a nit. 30 frames ≈ 1.8 s of sampling, already 4× the shipped default.
#
# The floor is not decoration either: ``_safe_float`` catches TypeError and
# ValueError but the surrounding ``int()`` does NOT, so
# ``EDUBOTICS_TAG_YAW_FRAMES=inf`` raised OverflowError and ``=nan`` ValueError
# AT IMPORT — taking ``handlers/__init__``'s dispatch tables down with this
# module, which is the exact cascade ``_safe_float`` exists to prevent. The
# clamp below is written over a float and only then narrowed to an int, so both
# faults die together. Out-of-range values FALL BACK loudly, mirroring the
# Feetech driver's own edge/torque tick knobs. (Their shared env-var prefix is
# deliberately NOT spelled out in this comment: ci.yml::env-forwarding-guard
# greps `EDUBOTICS_[A-Z0-9_]+` over this whole package and its match stops at a
# `*`, so a prose "…_FEETECH_*" reads as a forwarded-key NAME and fails the build.)
_TAG_YAW_FRAMES_MAX = 30


def _frames_de(n: int) -> str:
    return '1 Bild' if n == 1 else f'{n} Bilder'


def _clamped_tag_yaw_frames() -> int:
    raw = _motion._safe_float('EDUBOTICS_TAG_YAW_FRAMES', 7.0)
    if not math.isfinite(raw):
        print('[WARNUNG] EDUBOTICS_TAG_YAW_FRAMES ist kein gültiger Wert — es '
              f'werden {_frames_de(7)} verwendet.', flush=True)
        return 7
    clamped = min(float(_TAG_YAW_FRAMES_MAX), max(1.0, raw))
    if clamped != raw:
        print(f'[WARNUNG] EDUBOTICS_TAG_YAW_FRAMES={raw:g} liegt außerhalb des '
              f'erlaubten Bereichs (1 bis {_TAG_YAW_FRAMES_MAX}) — es '
              f'werden {_frames_de(int(clamped))} verwendet.', flush=True)
    return int(clamped)


_TAG_YAW_FRAMES = _clamped_tag_yaw_frames()
_TAG_YAW_MIN_RESULTANT = min(
    1.0, max(0.0, _motion._safe_float('EDUBOTICS_TAG_YAW_MIN_RESULTANT', 0.9)))
# Spacing between consecutive yaw-sampling frames (~30 ms, plan W3b).
_TAG_YAW_FRAME_INTERVAL_S = 0.03

# „Wenn <Typ> gesehen" ABSENCE GRACE: how long a tag must be continuously unseen
# before the object hat believes it is really gone. ``workflow_manager.py``
# imports THIS constant as ``_HAT_ABSENT_GRACE_S`` (rather than defining a second
# one that would drift), and is now its ONLY consumer — do not delete it.
#
# IT IS NO LONGER A RECLAIM KNOB. The recycled-object reclaim below reasons about
# POSITION, not absence, because the absence clock is sampled at LOOP-PASS
# cadence, not frame cadence: WHILE_EMPTY_SECONDS alone is 5.0 s and a
# grasp-bearing „Solange sichtbar" pass measures 8–12 s, so "absent for ONE poll"
# ALWAYS exceeded 1.5 s. Measured 2026-09-07 with ONE missed AprilTag look right
# after a grasp: the SAME cube was grasped twice, at t = 0.28 s and t = 9.11 s,
# with „wurde zurückgelegt — wird erneut gegriffen." printed although nobody had
# touched it. The hat is a different question with a different sampling rate (it
# polls several times a second), so the same seconds are right THERE.
# env-forwarding-guard: this var is forwarded in
# robotis_ai_setup/docker/docker-compose.yml.
_RECLAIM_ABSENT_S = max(0.0, _motion._safe_float('EDUBOTICS_RECLAIM_ABSENT_S', 1.5))

# Recycled-object reclaim (#1): how far (metres, base-frame table plane) a
# SKIPPED object must have MOVED before it counts as "a person put this somewhere
# else" and it is un-skipped so it is tried again. See ``_reclaim_recycled``; a
# skipped object was never carried by the robot, so the reference is simply where
# it lay when we gave up on it (``claim_pick_xy``).
#
# This is NO LONGER the threshold for a CLAIMED object — that one is
# ``_RELEASE_MOVE_M`` below, measured from where the robot COMMANDED the release.
#
# WHY 20 mm. Position noise, measured over 200 frames of a STATIONARY tag through
# the shipped ``Perception`` + ``projection.project_pixel_to_table``: σ ≤ 0.06 mm,
# worst single-frame deviation 0.164 mm, holding across pixel noise σ 3→30, motion
# blur, and apparent tag sizes 16–45 px. The systematic terms (intrinsics,
# extrinsics, assumed plane height) are common-mode between two observations of
# the same tag and cancel in the DIFFERENCE, so only that noise floor applies
# here. 20 mm is therefore ~120× the worst observed noise, while still well inside
# the 30 mm cube — a student who nudges an object by less than two-thirds of its
# own width is not asking for it to be picked up again.
#
# ``EDUBOTICS_RECLAIM_MOVE_M=0`` (or negative) DISABLES the reclaim outright — the
# MASTER one-variable rollback, covering the release rule below as well: with it
# set, nothing can ever re-grasp an object the program already placed.
# env-forwarding-guard: forwarded in robotis_ai_setup/docker/docker-compose.yml +
# docker-compose.opi.yml.
_RECLAIM_MOVE_M = _motion._safe_float('EDUBOTICS_RECLAIM_MOVE_M', 0.02)

# Recycled-object reclaim, CLAIMED half: how far a claimed object must lie from
# the point the robot COMMANDED its RELEASE before a person is held responsible.
#
# WHY IT IS ITS OWN, LARGER NUMBER. ``motion.DROP_HEIGHT_M`` is 0.05 m, so the
# robot opens the jaws a full drop height ABOVE the surface and a 30 mm cube
# tumbles and settles some centimetres from the point it was aimed at. The
# threshold has to EXCEED that settle radius, or an object nobody touched reads as
# "moved" on the very next look and the arm shuffles the same cube around the
# table for the rest of the run. 0.05 m is a BOUND derived from the release
# height, NOT a measurement: the real settle radius depends on the object, the
# surface and the drop height, and this repo has no way to derive it — measuring
# it per rig is the honest way to tune this knob.
#
# A non-positive value falls back to ``_RECLAIM_MOVE_M``, so the pair can never
# end up with the claimed half silently disabled while the skip half still fires;
# turning the reclaim OFF is ``EDUBOTICS_RECLAIM_MOVE_M=0``, one knob, both halves.
# env-forwarding-guard: forwarded in robotis_ai_setup/docker/docker-compose.yml +
# docker-compose.opi.yml.
_RELEASE_MOVE_M = _motion._safe_float('EDUBOTICS_RELEASE_MOVE_M', 0.05)
if not (_RELEASE_MOVE_M > 0.0):
    _RELEASE_MOVE_M = _RECLAIM_MOVE_M

# Rule §2 — the grasp height follows the MEASURED table plane at the object's
# own (x, y). The knob, the measurement and the shared helper all live in
# handlers/motion.py (``GRASP_Z_FROM_PLANE`` / ``table_z_at``) because a SECOND
# site — physical_ai_server.py::mark_destination_callback — needs exactly the
# same computation and exactly the same rollback, and two copies of a plane
# evaluation are how this defect appeared in the first place.


def _safe_log(ctx, message: str) -> None:
    """Log a German line, swallowing any sink error — a diagnostic must never
    break a run (the same contract every ``try: ctx.log(...)`` in this module
    already uses, in one place)."""
    try:
        ctx.log(message)
    except Exception:  # noqa: BLE001 — a diagnostic never breaks the run
        pass


def _ensure_perception(ctx):
    if ctx.perception is None:
        raise WorkflowError(
            'Wahrnehmung ist nicht initialisiert — bitte zuerst die Kalibrierung abschließen.'
        )


def frame_size_error(ctx, frame) -> Optional[str]:
    """Guard G4 (spec 40 S1): the German refusal when ``frame`` is not the
    size the run's calibration was made for (``ctx.scene_image_size``, the
    tower calibration's ``image_size``), else ``None``. A run without one (the
    legacy calibration, the simulator) looks at a frame of any size."""
    want = getattr(ctx, 'scene_image_size', None)
    if want is None:
        return None
    shape = getattr(frame, 'shape', None)
    try:
        size = (int(shape[1]), int(shape[0]))
    except (TypeError, ValueError, IndexError):
        size = None
    if size == tuple(int(v) for v in want):
        return None
    from physical_ai_server.workflow.autocal import texts_de
    return texts_de.IMAGE_SIZE_DE


def _scene_frame(ctx):
    """Fetch a FRESH scene-camera frame, or raise a German error. Rejects a
    frozen/stale frame (camera down mid-workflow) — not just a never-arrived
    one — via the optional ctx.get_scene_frame_age getter, and a frame of
    another size than the run's calibration (G4)."""
    getter = getattr(ctx, 'get_scene_frame', None)
    bgr = getter() if getter else None
    if bgr is None:
        raise WorkflowError(
            'Kein aktuelles Szenenbild verfügbar — bitte die Szenen-Kamera prüfen.'
        )
    size_error = frame_size_error(ctx, bgr)
    if size_error is not None:
        raise WorkflowError(size_error)
    age_getter = getattr(ctx, 'get_scene_frame_age', None)
    if callable(age_getter):
        try:
            age = age_getter()
        except Exception:  # noqa: BLE001 — age is advisory
            age = None
        if age is not None and age > _SCENE_FRAME_MAX_AGE_S:
            raise WorkflowError(
                'Die Szenen-Kamera liefert kein aktuelles Bild — bitte die '
                'Kamera prüfen.'
            )
    return bgr


# A scene frame older than this is treated as stale (camera stalled / down).
_SCENE_FRAME_MAX_AGE_S = 1.0


def _require_marker_detector(ctx):
    if not ctx.perception.apriltag_available():
        raise WorkflowError(
            'Marker-Erkennung ist auf diesem Gerät nicht verfügbar.'
        )


def _poll_until(ctx, predicate, timeout_s: float, label: str,
                raise_on_timeout: bool = True) -> bool:
    """Poll ``predicate`` until it returns truthy or ``timeout_s`` elapses.

    ``raise_on_timeout=True`` (the default, and what every non-block caller
    wants) raises a German ``WorkflowError`` on timeout. The two „warte bis …"
    BLOCKS pass ``False``, because they declare ``output: 'Boolean'``: Blockly
    therefore lets a student drop them into „falls … sonst", and a raising
    timeout made the sonst branch UNREACHABLE — the run aborted instead of
    taking it. Measured 2026-09-07: „warte bis wuerfel sichtbar" with nothing in
    view raised „Timeout: Objekt wuerfel nicht erkannt." (which also leaked the
    raw catalog KEY where the catalog carries label_de „Würfel"). Returning
    ``False`` is what the declared Boolean type promises; the student still sees
    the timeout, as a German [WARNUNG] emitted by the caller.

    (This also retires the docstring's note about a dead ``on_timeout='continue'``
    affordance "reading from a block field that never existed" — the behaviour it
    described is now the blocks' actual, typed contract.)

    Audit S1: this poll is pure perception (no motion). When called from
    inside a hat-block handler, the surrounding ``with ctx.motion_lock``
    pinned the lock for up to ``timeout_s``, blocking every other
    motion thread including the recovery routine's 2s acquire. Recovery
    then proceeded **without** the lock, allowing a recovered home
    trajectory to race the still-running hat handler's body. Release
    the motion lock around the wait so it acts as a "wait barrier" only,
    not a "block-everyone-else barrier"; reacquire on exit so the hat
    handler resumes with the same locking invariants it had before.
    """
    deadline = time.monotonic() + timeout_s
    motion_lock = getattr(ctx, 'motion_lock', None)
    released = False
    if motion_lock is not None:
        try:
            motion_lock.release()
            released = True
        except RuntimeError:
            # Lock wasn't held by this thread — fine, just don't try to
            # reacquire in finally. This happens when _poll_until is
            # called from a non-hat path (e.g. test harness).
            released = False
    try:
        # LOOK FIRST, and take the last look AT the deadline (C1). The loop
        # used to be ``while monotonic() < deadline``: a timeout of 0 never
        # evaluated the predicate (so „warte bis Greifer hält (max 0 s)" answered
        # falsch while the gripper held), and a positive timeout could take its
        # last look up to 0.2 s before the deadline. ``math.inf`` (the Q8 grasp
        # wait) keeps polling every 0.2 s until Stopp, as before.
        while True:
            if ctx.should_stop():
                raise WorkflowError('Workflow wurde gestoppt.')
            if predicate():
                return True
            now = time.monotonic()
            if now >= deadline:
                break
            time.sleep(min(0.2, deadline - now))
        if raise_on_timeout:
            raise WorkflowError(f'Timeout: {label} nicht erkannt.')
        return False
    finally:
        if released and motion_lock is not None:
            # Restore the caller's invariant unconditionally. This used to be a
            # bounded acquire that RAISED „Bewegung-Sperre konnte nicht
            # zurückgewonnen werden." on timeout, claiming it did so "so the
            # caller's `with motion_lock` __exit__ has SOMETHING to release" —
            # on that branch it has precisely nothing. Driven end to end, the
            # raise left `RuntimeError: cannot release un-acquired lock`
            # escaping into `_run_hat_handler`'s OUTER bare `except Exception:
            # return`: the hat died with no message, no error count and no
            # retirement warning, run green. It also MASKED an in-flight Stop.
            # See motion._reacquire_after_release.
            _motion._reacquire_after_release(ctx)


def _check_grasp_held_locked(ctx):
    """Run ``motion.check_grasp_held`` under ``ctx.motion_lock`` (when present).

    The hat-side value blocks (``grasp_held`` / ``wait_until_held``) used to
    read the held threshold + joint readback LOCK-FREE, racing a concurrent
    close on the main stack (the threshold derives from
    ``ctx.last_commanded_close_rad``, which the close paths write under the
    lock). Serializing the whole check shrinks that race to nothing. RLock →
    nest-safe when the caller (e.g. a hat handler body, or ``grasp_object``)
    already holds the lock. Goes through the ONE acquire helper, like every
    other site (``motion._hold_motion_lock``). It used to be a raw
    ``acquire(timeout=10.0)`` that answered a Stop with a „Bewegung blockiert"
    error naming a RESTART as the remedy — i.e. a Stop reported to the student
    as a lock error, advising the one action that reproduces it identically."""
    acquired = _motion._hold_motion_lock(ctx)
    try:
        return _motion.check_grasp_held(ctx)
    finally:
        _motion._release_motion_lock(ctx, acquired)


# ------------------------------------------------------------------
# Named-object detection + grasp (Roboter Studio AprilTag grasping)
# ------------------------------------------------------------------
# A printed object carries a unique AprilTag whose id maps (via the FIXED,
# fleet-wide object set on ctx — workflow/object_catalog.py::_FIXED_CATALOG) to a
# TYPE + grasp recipe. The named-object blocks detect by TYPE, attach the exact
# base-frame grasp point + tag yaw, and grasp top-down with a live tag-derived
# wrist roll. See workflow/object_catalog.py + workflow/tag_pose.py.
def _require_catalog(ctx):
    """Return the loaded ObjectCatalog from ctx, or raise the German load error
    (catalog is loaded tolerantly at workflow start — a non-named workflow runs
    fine without it; a named block fails loud here). With the fixed hardcoded set
    this only fires on a developer typo in the constant, never on a student PC."""
    cat = getattr(ctx, 'object_catalog', None)
    if cat is None:
        err = getattr(ctx, 'object_catalog_error', None)
        raise WorkflowError(
            err or 'Objekt-Katalog konnte nicht geladen werden. '
            'Bitte wende dich an deine Lehrkraft.'
        )
    return cat


# The React dropdown's placeholder VALUE. When GetObjectCatalog has not answered
# yet (or answered empty), `_objectTypePlaceholder` / `_objectTypeEmpty` in
# blocks/perception.js both serialise this sentinel into the saved workflow, and
# all four object blocks then reached the runtime with it as their object_type —
# so the student was shown „Unbekanntes Objekt „__none__"", an internal token
# they cannot act on. Name the real situation instead.
_OBJECT_TYPE_PLACEHOLDER = '__none__'
_NO_OBJECT_TYPES_DE = (
    'Es ist noch kein Objekt ausgewählt — die Objektliste war beim Öffnen noch '
    'nicht geladen. Bitte den Block anklicken und das Objekt aus der Liste neu '
    'auswählen.'
)


def _recipe_for(cat, type_name):
    """Look up a grasp recipe, translating the catalog's ObjectCatalogError
    (German) into a WorkflowError so the runtime surfaces it as a clean student
    message instead of the generic "Interner Fehler"."""
    from physical_ai_server.workflow.object_catalog import ObjectCatalogError
    if str(type_name).strip() == _OBJECT_TYPE_PLACEHOLDER:
        raise WorkflowError(_NO_OBJECT_TYPES_DE)
    try:
        return cat.recipe_for_type(type_name)
    except ObjectCatalogError as e:
        raise WorkflowError(str(e))


def label_for(ctx, type_name) -> str:
    """The German display label for an object type (catalog ``label_de``), or the
    raw type name as a best-effort fallback. Used by the while-visible loop's
    per-pass feedback (#7) so messages read „Banane" not „banane"; never raises
    (the loop's own gate already surfaced a bad/missing catalog)."""
    try:
        return _recipe_for(_require_catalog(ctx), type_name).label_de
    except Exception:
        return str(type_name or 'Objekt')


# Per-run claim/skip bookkeeping lives in workflow.claims so handlers.motion can
# reach it without a circular import (perception_blocks imports motion at module
# scope, so the reverse edge cannot exist). Re-exported under the original private
# names: ~10 internal call sites and several tests import them from here.
_excluded_ids = _claims.excluded_ids
_claim_tag = _claims.claim_tag
_skip_tag = _claims.skip_tag


def _claim_store(ctx, name: str, factory):
    """Fetch — lazily creating once — one of the reclaim's per-tag stores on ctx.

    ``WorkflowContext`` declares all three as fields; the lazy create is what
    keeps a minimal ctx (every unit-test double in this suite, and any older
    context object) working exactly as the previous absence tracker did."""
    store = getattr(ctx, name, None)
    if store is None:
        store = factory()
        try:
            setattr(ctx, name, store)
        except Exception:  # noqa: BLE001 — a frozen ctx just gets per-call state
            pass
    return store


# The German the reclaim emits, ONE template per rule, in ONE place.
#
# It is a module-level table rather than two literals inside ``_reclaim``
# because the tests FILTER the Protokoll for these sentences: a filter that
# lists one of two variants keeps passing VACUOUSLY on the other — which is
# exactly the shape of the defect this table was introduced to fix. The test
# imports this dict, so adding a third rule cannot orphan the filter.
#
# „an DER alten Stelle", not „an SEINEM alten Platz": „sein/ihr" is a POSSESSIVE
# and agrees with the possessor („seinem" for der Würfel, „ihrem" for die
# Kugel), which would re-introduce the gender leak these messages exist without.
# „die Stelle" carries no information about the label at all.
_RECLAIM_TEMPLATES_DE = {
    # The robot released it at a commanded spot and it is no longer there.
    # (Inherited verbatim from the 'anchor' rule this replaced — the sentence was
    # right, only the reference point it was measured against was wrong.)
    'release': '„{label}" #{tag} liegt jetzt woanders — '
               'wird noch einmal gegriffen.',
    # It was never carried at all (a SKIPPED object) and somebody moved it.
    'skip': '„{label}" #{tag} wurde bewegt — neuer Versuch.',
}


def _reclaim_recycled(ctx, recipe, visible_xy) -> None:
    """Un-claim / un-skip an object A PERSON moved, so it is grabbed again (#1).

    ``visible_xy`` maps every currently-visible tag id OF THIS TYPE to its
    base-frame table position ``(x, y)`` from :func:`_tag_table_xy`, or to
    ``None`` for a tag this rig cannot locate. A tag simply ABSENT from the dict
    is the third, distinct case.

    ONE rule decides, and its reference is the ROBOT'S OWN COMMAND:

    * **RELEASE** — ``drop_at`` drives to a commanded ``(x, y)`` before it opens
      the jaws, and records it in ``ctx.claim_release_xy``. An object seen
      ≥ ``_RELEASE_MOVE_M`` from there is somewhere the robot did not put it, so
      a person moved it.
    * **SKIP** — a SKIPPED object was never carried anywhere, so its reference is
      simply where it lay when we gave up on it (``ctx.claim_pick_xy``), judged
      at ``_RECLAIM_MOVE_M``. That lets a student slide an out-of-reach object
      into reach and have it retried in the same run.

    Everything else fails CLOSED: a tag in the gripper (``ctx.carried_tag``) is
    never reclaimed, and a claimed tag with no recorded release point — released
    by a bare „öffne Greifer", or claimed by hand with „merke … als erledigt" —
    has no reference to judge against and keeps its claim.

    WHY THE COMMAND AND NOT A SIGHTING. The reference used to be the first
    sighting AFTER the claim, which is only available when the drop destination
    lies inside the scene camera's view; on a rig that places objects off-camera
    it never armed, and the reclaim was unrecoverable in practice. Reading it off
    the command also makes a missed AprilTag look irrelevant BY CONSTRUCTION —
    there is no observation for a miss to corrupt, at any miss rate — which is
    what the sighting-derived design had to spend a prior-absence precondition
    and an "anchor AFTER the claim" trap to approximate.
    (The PICK rule this replaced — "back within ``_RECLAIM_MOVE_M`` of the spot it
    was picked FROM, after an absence" — is GONE with them. It was the only half
    that worked off-camera and it was far too weak to carry the feature alone: it
    fires on exactly one destination, the pick spot itself. Do not restore it;
    the release point answers the same question everywhere.)

    Mutates claimed_tags / skipped_tags / claim_release_xy / claim_pick_xy under
    claim_lock. No-op when the claim state is absent (e.g. a unit-test ctx without
    the sets), and a no-op in the simulator, which has no scene intrinsics, so
    every position is ``None`` and the reclaim fails closed."""
    if _RECLAIM_MOVE_M <= 0.0:
        # One-variable rollback: the reclaim is OFF. Returning here (rather than
        # letting a 0 m threshold through) matters — ``distance >= 0`` is true of
        # EVERY sighting, so a fall-through would reclaim everything.
        return
    claimed = getattr(ctx, 'claimed_tags', None)
    skipped = getattr(ctx, 'skipped_tags', None)
    if claimed is None or skipped is None:
        return
    release_xy = _claim_store(ctx, 'claim_release_xy', dict)
    pick_xy = _claim_store(ctx, 'claim_pick_xy', dict)
    carried = getattr(ctx, 'carried_tag', None)
    try:
        carried = None if carried is None else int(carried)
    except (TypeError, ValueError):   # a malformed marker guards nothing
        carried = None
    type_ids = {int(i) for i in recipe.tag_ids}
    try:
        visible = {int(k): v for k, v in dict(visible_xy).items()}
    except Exception:  # noqa: BLE001 — an unusable view reclaims nothing
        return
    lock = getattr(ctx, 'claim_lock', None)

    def _gap(a, b):
        """Distance between two table positions, or ``None`` when either side is
        unknown/malformed. ``None`` never satisfies the comparison below, so an
        unlocatable sighting — or a release the robot never aimed for — fails the
        rule closed."""
        if a is None or b is None:
            return None
        try:
            return math.hypot(float(a[0]) - float(b[0]),
                              float(a[1]) - float(b[1]))
        except Exception:  # noqa: BLE001 — a malformed position never reclaims
            return None

    def _moved(a, b, threshold: float) -> bool:
        gap = _gap(a, b)
        return gap is not None and gap >= threshold

    def _reclaim(tag: int, rule: str) -> None:
        claimed.discard(tag)
        skipped.discard(tag)
        release_xy.pop(tag, None)
        # EACH RULE STATES ITS OWN OBSERVATION, and the `rule` argument is why:
        # this function pops the release point as its third statement, so any
        # predicate evaluated inside it would be reading state the caller has
        # already destroyed.
        #
        # The tag id is written the way the PRINTED SHEET writes it
        # (tools/generate_apriltags.py renders „#20 Würfel"), so a student can
        # look the number up on the paper in front of them. And every sentence
        # states what was OBSERVED — never an intention nobody watched
        # („wurde zurückgelegt" claimed to know that).
        _safe_log(ctx, _RECLAIM_TEMPLATES_DE[rule].format(
            label=recipe.label_de, tag=tag))

    def _update():
        for tag in sorted(type_ids):
            if carried is not None and tag == carried:
                # In the gripper: a held object's projected position travels with
                # the arm, so every sighting of it is „somewhere else" by
                # construction. This is the guard that lets EVERY looking block
                # run the reclaim, including „finde", which the taught
                # split-grasp pattern calls MID-CARRY. It comes first so a
                # carried-but-unclaimed tag (the split path claims nothing) does
                # not record its in-flight position as the spot it lies at.
                continue
            is_claimed = tag in claimed
            is_skipped = tag in skipped
            if not is_claimed and not is_skipped:
                # Still up for grabs: remember where it LIES, so that if we later
                # give up on it, the SKIP rule has a reference point.
                pos = visible.get(tag)
                if pos is not None:
                    pick_xy[tag] = pos
                continue
            if tag not in visible:
                # An absence is evidence of NOTHING, and this design records
                # nothing about it at all — the reference is a command, so there
                # is no observation a missed look could corrupt.
                continue
            pos = visible.get(tag)
            if tag in release_xy:
                # RELEASE rule: judged against the point the robot aimed at. A
                # stored ``None`` (released with no commanded destination) fails
                # closed through ``_gap``.
                if _moved(pos, release_xy.get(tag), _RELEASE_MOVE_M):
                    _reclaim(tag, 'release')
                continue
            if is_skipped and not is_claimed:
                # SKIP rule: the robot never moved this one, so it lies where it
                # lay when we gave up on it.
                #
                # NO REFERENCE ⇒ ADOPT THIS SIGHTING, AND GIVE NO VERDICT THIS
                # PASS. A tag reaches here with no pick record whenever it was
                # skipped without ever having been SEEN by a looking block: the
                # only writer of ``claim_pick_xy`` is the unclaimed branch above,
                # which needs the tag visible-and-unskipped at the moment a
                # LOOKING block runs, while the skip writers need neither —
                # ``grasp_object`` detects through the NON-reclaim
                # ``_detect_named`` and skips from there. Measured 2026-09-14
                # inside „Solange sichtbar": one tag occluded at the gate and
                # visible to the grasp's own detect a moment later was skipped
                # with no pick record, and was then unreclaimable at ANY distance
                # for the rest of the run, while its sibling — seen at the gate,
                # so recorded — reclaimed on the very same nudge.
                #
                # Adopting weakens nothing. The first sighting only RECORDS; the
                # rule still needs a real ``_RECLAIM_MOVE_M`` move afterwards
                # before anything is un-skipped, so this can never reclaim on a
                # first look. It restores precisely what the pre-2026-09-14
                # fall-through did (``anchors[tag] = pos``) — verified against
                # that commit, where the student's SECOND nudge un-stuck the tag
                # and here no number of nudges ever did.
                ref = pick_xy.get(tag)
                if ref is None:
                    # Fail-closed as before: an unlocatable sighting (``pos is
                    # None``) records nothing, so it cannot become a reference a
                    # later look would be judged against.
                    if pos is not None:
                        pick_xy[tag] = pos
                    continue
                if _moved(pos, ref, _RECLAIM_MOVE_M):
                    _reclaim(tag, 'skip')
                continue
            # Claimed but never released (a hand „merke … als erledigt", or a
            # grasp whose release has not happened yet): no reference, no verdict.

    if lock is not None:
        with lock:
            _update()
    else:
        _update()


def _all_instances_done(ctx, recipe) -> bool:
    """True when EVERY tag id of this type is already claimed or skipped.

    ``_detect_named``'s non-reclaim path returns ``[]`` BEFORE it ever grabs a
    frame when the wanted set is empty, so „Kein „Würfel" sichtbar — bitte das
    Objekt in den markierten Greifbereich legen." was emitted without looking at
    the camera at all. Measured 2026-09-07 with two cubes in plain view, both
    grasped earlier: that exact sentence, with the camera detect call count at
    ZERO. The remedy is wrong twice over — the objects ARE in the Greifbereich,
    and putting them back would not help, because they are marked done."""
    try:
        return not (set(int(i) for i in recipe.tag_ids)
                    - {int(i) for i in _excluded_ids(ctx)})
    except Exception:  # noqa: BLE001 — a diagnostic never breaks the run
        return False


def _nothing_to_grasp_message(ctx, recipe) -> str:
    """The right German sentence for "no graspable instance right now".

    NO ARTICLE, PRONOUN OR RELATIVE PRONOUN MAY AGREE WITH ``label_de``. The
    label is a per-type string a teacher will one day author („Eigene Objekte"),
    so anything inflected around it is wrong for some type: this read „es ist
    KEINES mehr übrig, DAS gegriffen werden könnte" (neuter, for *der Würfel* —
    the only object in the shipped catalog) and „bitte EIN „Würfel" kurz
    WEGNEHMEN" (`wegnehmen` governs the accusative, so „einen"). Both were wrong
    on the rig as shipped.

    The fix is the neuter countable noun **„Objekt"**, which is not an invention:
    ``blocks/perception.js`` already says „ein Objekt dieses Typs" and „Jedes
    Objekt wird nur einmal gegriffen" in the tooltips of these very blocks, and
    the sentence below already said „bitte das Objekt in den markierten
    Greifbereich legen". A per-type ``genus`` field was considered and rejected:
    German needs gender × CASE, ``GraspRecipe`` is a frozen dataclass whose field
    order is load-bearing, and a declension table cannot be authored by a
    twelve-year-old naming their own object.
    """
    if not _all_instances_done(ctx, recipe):
        return _done_sentence_de(ctx, recipe.label_de, set(), set())
    done_ids, skipped_ids = _done_and_skipped_of_type(ctx, recipe)
    return _done_sentence_de(ctx, recipe.label_de, done_ids, skipped_ids)


def _carried_tag(ctx) -> int | None:
    """The tag in the gripper (``ctx.carried_tag``) as an int, or ``None``."""
    carried = getattr(ctx, 'carried_tag', None)
    try:
        return None if carried is None else int(carried)
    except (TypeError, ValueError):
        return None


def _done_and_skipped_of_type(ctx, recipe) -> tuple[set, set]:
    """This type's CLAIMED and SKIPPED tag ids, read under ``claim_lock``, the
    tag in the gripper removed from both (it is neither done nor skipped while
    it is in the jaws, r6-m3)."""
    type_ids = {int(i) for i in recipe.tag_ids}

    def _read():
        claimed = {int(i) for i in (getattr(ctx, 'claimed_tags', None) or set())}
        skipped = {int(i) for i in (getattr(ctx, 'skipped_tags', None) or set())}
        return type_ids & claimed, type_ids & skipped

    lock = getattr(ctx, 'claim_lock', None)
    try:
        if lock is not None:
            with lock:
                done, skipped = _read()
        else:
            done, skipped = _read()
    except Exception:  # noqa: BLE001 — a diagnostic never breaks the run
        return set(), set()
    carried = _carried_tag(ctx)
    if carried is not None:
        done.discard(carried)
        skipped.discard(carried)
    return done, skipped


def _done_sentence_de(ctx, label: str, done_ids, skipped_ids) -> str:
    """THE sentence for „nothing of this type to grasp right now".

    One helper for the „Greife" wait line (with the look's ``done_seen`` /
    ``skipped_seen``) and for :func:`_nothing_to_grasp_message` (with the claim
    sets), so the two can never disagree. The first case that applies wins, and
    „skipped wins" so no sentence ever calls a skipped object done (r6-m4):

    * skipped, rig — moving it brings it back (the SKIP rule of the reclaim,
      measured from where it lay, ``_RECLAIM_MOVE_M``);
    * skipped, simulator — move it in the editor (no reset helps there);
    * done, rig, every done tag released at a commanded point — put it at least
      ``_RELEASE_MOVE_M`` from that point (a put-back AT the release spot is
      never reclaimed, hence the distance);
    * done, rig, a done tag with no release point (claimed by „merke … als
      erledigt" and never let go, which the reclaim never undoes) — restart;
    * done, simulator — reset the simulator or restart;
    * nothing of the type seen — today's „nicht sichtbar", worded for the
      Sim-Tisch in the simulator.

    NO ARTICLE, PRONOUN OR RELATIVE PRONOUN MAY AGREE WITH ``label`` (see
    :func:`_nothing_to_grasp_message`). With the reclaim switched off
    (``EDUBOTICS_RECLAIM_MOVE_M=0``) nothing a person moves comes back, so the
    rig never promises that and says „neu starten" instead."""
    simulated = bool(getattr(ctx, 'simulated', False))
    reclaim_on = _RECLAIM_MOVE_M > 0.0
    if skipped_ids:
        if simulated:
            return (f'„{label}" ist hier nicht greifbar — im Editor an eine '
                    'erreichbare Stelle verschieben.')
        if not reclaim_on:
            return (f'„{label}" wurde übersprungen (hier nicht greifbar) — zum '
                    'erneuten Versuch das Programm neu starten.')
        return (f'„{label}" wurde übersprungen (hier nicht greifbar) — zum '
                f'erneuten Versuch um mindestens {_RECLAIM_MOVE_M * 100:.0f} cm '
                'verschieben.')
    if done_ids:
        if simulated:
            return (f'Alle „{label}" sind erledigt — im Simulator „Simulator '
                    'zurücksetzen" oder das Programm neu starten.')
        release_xy = getattr(ctx, 'claim_release_xy', None) or {}
        try:
            released = all(release_xy.get(int(t)) is not None for t in done_ids)
        except Exception:  # noqa: BLE001
            released = False
        if released and reclaim_on:
            return (f'„{label}" ist schon erledigt — zum erneuten Greifen '
                    f'mindestens {_RELEASE_MOVE_M * 100:.0f} cm vom Ablageort '
                    'entfernt hinlegen.')
        return (f'„{label}" ist schon als erledigt markiert — zum erneuten '
                'Greifen das Programm neu starten.')
    if simulated:
        return (f'Kein „{label}" sichtbar — bitte das Objekt in den Greifbereich '
                'auf dem Sim-Tisch legen.')
    return (f'Kein „{label}" sichtbar — bitte das Objekt in den markierten '
            'Greifbereich legen.')


def _note_all_instances_done(ctx, recipe) -> None:
    """Say ONCE per run, per type, that every instance is already done.

    „sehe ich Würfel" answering False is TRUE and useless: the cubes are lying
    right there and the student is told nothing. The unclaimed view is the only
    place that knows the difference between „nichts auf dem Tisch" and „alles
    schon erledigt", and after the reclaim it also knows that saying so is
    actionable — moving one of them brings it back.

    Deduped through ``ctx.all_done_notified`` because every looking block now
    reaches here, including „warte bis"'s ~5 Hz poll: undeduped this would fill
    the Protokoll at the poll rate. Deliberately NOT a ``[WARNUNG]`` — a finished
    table is not a fault — and NEVER emitted on the grasp path
    (:func:`_look_for_grasp`), whose wait line already says the same thing."""
    if not _all_instances_done(ctx, recipe):
        return
    # r7-m5: when only the tag in the gripper made the type „all done" (a
    # one-tag object in the jaws), there is nothing to say — and the
    # once-per-run notice must not be used up on it.
    done_ids, skipped_ids = _done_and_skipped_of_type(ctx, recipe)
    if not done_ids and not skipped_ids:
        return
    try:
        seen = _claim_store(ctx, 'all_done_notified', set)
        key = str(recipe.type_name)
        if key in seen:
            return
        seen.add(key)
    except Exception:  # noqa: BLE001 — a diagnostic never breaks the run
        return
    _safe_log(ctx, _nothing_to_grasp_message(ctx, recipe))


def _detect_named_unclaimed(ctx, type_name, note: bool = True, look=None) -> list:
    """``_detect_named`` minus the per-run claimed/skipped ids, WITH the
    recycled-object reclaim (#1) run first on the full set of visible type ids —
    so an object a person moved is un-claimed and grabbed again.

    EVERY block that looks goes through here: the „Solange sichtbar" loop gate
    (``count_unclaimed_visible``) and all four VALUE blocks („sehe ich", „Anzahl",
    „finde", „warte bis"). There used to be a read-only twin for the VALUE
    blocks, because the sighting-derived anchor it guarded could un-claim a
    carried object from a mid-carry „finde", and because a 5 Hz „warte bis" poll
    fed dozens of observations into a rule the loop advanced once per pass.
    ``ctx.carried_tag`` closes the first hazard precisely, and the release rule
    has no second one: the reference is a fixed commanded point, so a stationary
    object's distance from it is CONSTANT and the rule is idempotent under poll
    rate — it reclaims exactly once, or never.

    That split was also the whole reason a loop nested inside „falls sehe ich
    Würfel" deadlocked: once every tag was claimed, „sehe ich" answered False
    forever and the only reclaiming block was unreachable.

    ``note=False`` skips the all-done notice for this look (see
    :func:`count_unclaimed_visible`). ``look``: how to look (:func:`_ask` and its
    kind); ``None`` is one plain look."""
    return _detect_named(ctx, type_name, reclaim=True, note=note, look=look)


def count_unclaimed_visible(ctx, type_name, note: bool = True) -> int:
    """Number of currently-visible UNCLAIMED instances of ``type_name``. The
    gate the interpreter's ``edubotics_while_visible`` loop polls each pass.

    ``note=False`` suppresses the once-per-type all-done notice for THIS look.
    The „Solange sichtbar" loop asks with it: its own empty pass is its normal
    end, and its own completion line already says how it ended, so the notice
    („… wegnehmen und neu hinlegen …") would only follow a successful loop with
    advice nobody needs (F19). Every other caller keeps the default."""
    return len(_detect_named_unclaimed(ctx, type_name, note=note))


# „Greife" waits for a graspable object (Q8) — except inside a „Solange
# sichtbar" loop, which has its own empty window and its own end, so a grasp in
# its body must stay the immediate GraspSkip the loop is built around. The
# exemption is THREAD-LOCAL on purpose: a „wenn …" hat running beside a main
# stack that sits inside such a loop still waits, because it is not inside the
# loop. A counter, not a flag, so nested loops (or a procedure re-entering one)
# restore the outer state correctly.
_NO_GRASP_WAIT = threading.local()


@contextlib.contextmanager
def no_grasp_wait():
    """Run the ``with`` body with the grasp wait switched off on THIS thread.

    Re-entrant (a per-thread counter), and the counter is restored in
    ``finally``, so a raising body leaves the thread exactly as it found it."""
    _NO_GRASP_WAIT.depth = getattr(_NO_GRASP_WAIT, 'depth', 0) + 1
    try:
        yield
    finally:
        _NO_GRASP_WAIT.depth = max(0, getattr(_NO_GRASP_WAIT, 'depth', 1) - 1)


def in_no_grasp_wait() -> bool:
    """True while this thread runs inside :func:`no_grasp_wait`."""
    return getattr(_NO_GRASP_WAIT, 'depth', 0) > 0


def _tag_table_xy(ctx, d, recipe):
    """The detection's base-frame table position ``(x, y)`` in metres, or ``None``.

    THE one projection of a tag centre onto that object's own tag-top plane
    (``project_pixel_to_table``). ``None`` when the rig has nothing to
    project with (no scene intrinsics / extrinsics / ``board_table_z`` — the
    simulator's normal state) or when the projection itself fails.

    Single-sourced on purpose: ``_attach_named_world`` derives the grasp point
    from it and ``_reclaim_recycled`` compares two observations of it. Two copies
    of a plane evaluation are exactly how the grasp-height defect appeared (see
    the ``_GRASP_Z_FROM_PLANE`` note in handlers/motion.py), and a reclaim
    disagreeing with the grasp about where an object IS would be the same class
    of bug."""
    board_z = getattr(ctx, 'board_table_z', None)
    if (getattr(ctx, 'scene_intrinsics', None) is None
            or getattr(ctx, 'scene_extrinsics', None) is None
            or board_z is None):
        return None
    from physical_ai_server.workflow.projection import project_pixel_to_table
    try:
        cx, cy = d.centroid_px
        point = project_pixel_to_table(
            cx, cy, ctx.scene_intrinsics['K'], ctx.scene_intrinsics['dist'],
            ctx.scene_extrinsics,
            float(board_z) + float(recipe.object_height_m))
    except Exception:  # noqa: BLE001 — an unusable detection is simply unlocated
        return None
    if point is None:
        return None
    return (float(point[0]), float(point[1]))


def _attach_named_world(ctx, detections: list, recipe) -> list:
    """Attach ``world_xyz_m`` (grasp column x, y + grasp z) and ``tag_yaw`` to
    each named-object detection.

    Three things make this the AprilTag grasp projection:
    (a) the TAG CENTER is projected to the TAG-TOP plane (board_z +
    object_height), not the surface — the tag sits on top of the object, so
    projecting it to the surface would offset (x, y) by parallax on a tilted
    camera; (b) grasp z = ``z_table + object_height − grasp_depth`` (the body
    band below the top), NOT z_table; (c) the tag's base-frame yaw is computed
    for the live grasp roll. Calibration-incomplete → world_xyz_m left unset (so
    grasp_object surfaces the precise German calib error); visibility-only blocks
    (see/count) still work."""
    if not detections:
        ctx.emit_detections([])
        return detections
    board_z = getattr(ctx, 'board_table_z', None)
    if (ctx.scene_intrinsics is None or ctx.scene_extrinsics is None
            or board_z is None or ctx.z_table is None):
        ctx.emit_detections(detections)
        return detections
    from physical_ai_server.workflow.tag_pose import tag_edge_length_base, tag_yaw_base
    K = ctx.scene_intrinsics['K']
    dist = ctx.scene_intrinsics['dist']
    T = ctx.scene_extrinsics
    tag_plane_z = float(board_z) + float(recipe.object_height_m)
    cat = getattr(ctx, 'object_catalog', None)
    expected_edge = float(getattr(cat, 'tag_size_m', 0.0) or 0.0)
    for d in detections:
        # THE one projection, shared verbatim with the recycled-object reclaim
        # (_tag_table_xy) so the two can never disagree about where an object
        # is. The calibration preconditions were already checked above, so a
        # None here means the projection failed.
        xy = _tag_table_xy(ctx, d, recipe)
        if xy is None:
            # Record WHY the world position is unset so motion._resolve_target
            # can name the projection failure instead of asking for a
            # calibration this rig already has — see its fourth branch.
            try:
                d.extras['world_error'] = 'projection'
            except Exception:  # noqa: BLE001 — diagnosis never breaks detection
                pass
            continue
        wx, wy = xy
        # Rule §2 — the grasp height follows the MEASURED table plane at THIS
        # object's own (x, y), the same plane motion._floor_z_at judges the
        # target against. See _GRASP_Z_FROM_PLANE for the measurement and the
        # rollback; with no plane calibrated this is exactly float(ctx.z_table).
        surface = _motion.table_z_at(ctx, wx, wy)
        if surface is None or not math.isfinite(float(surface)):
            surface = float(ctx.z_table)
        grasp_z = (float(surface) + float(recipe.object_height_m)
                   - float(recipe.grasp_depth_m))
        d.extras.pop('world_error', None)
        d.world_xyz_m = (wx, wy, grasp_z)
        yaw = None
        if getattr(d, 'corners_px', None) is not None:
            yaw = tag_yaw_base(d.corners_px, K, dist, T, tag_plane_z)
            # Tag-edge sanity gate: the back-projected side must be within
            # tolerance of the catalog tag size, else the corner geometry /
            # plane height is off and the recovered yaw is untrustworthy — drop
            # the orientation (grasp_object then SKIPS this instance instead of
            # committing a wrong-roll grasp). Position (from the robust centre
            # projection) is kept for visibility-only blocks.
            if yaw is not None and expected_edge > 0.0 and _TAG_EDGE_TOL_FRAC > 0.0:
                edge = tag_edge_length_base(d.corners_px, K, dist, T, tag_plane_z)
                if edge is None or abs(edge - expected_edge) > _TAG_EDGE_TOL_FRAC * expected_edge:
                    ctx.log(
                        f'[WARNUNG] Tag {d.aruco_id}: gemessene Tag-Größe weicht '
                        'zu stark ab — Ausrichtung verworfen.'
                    )
                    yaw = None
        # Single-frame here for see/count display; grasp_object re-samples the
        # GRASPED instance over N frames (circular mean) before committing the
        # wrist roll.
        d.extras['tag_yaw'] = None if yaw is None else float(yaw)
        d.extras['gripper_close_rad'] = float(recipe.gripper_close_rad)
        d.extras['object_type'] = recipe.type_name
    ctx.emit_detections(detections)
    return detections


def reclaim_from_detections(ctx, recipe, detections) -> None:
    """Run the recycled-object reclaim over detections the caller ALREADY HAS.

    THE projection step, single-sourced: every reclaim in the product reaches
    ``_reclaim_recycled`` through this one function, for the same reason
    ``_tag_table_xy`` is single-sourced — two copies of "what did the reclaim
    see" is how the paths would drift into disagreeing about where an object is.

    Deliberately does NOT attach world positions, so it never calls
    ``ctx.emit_detections``. That makes it the form the „Wenn <Typ> gesehen"
    trigger poll can use on the frame it already grabbed: no extra camera read,
    no ``/workflow/status`` publish, just the projection of this type's tags and
    the claim-state update under ``ctx.claim_lock``."""
    type_ids = {int(i) for i in recipe.tag_ids}
    # The reclaim reasons about POSITION, so it needs each visible tag's table
    # (x, y). A tag that is seen but cannot be LOCATED maps to None —
    # deliberately distinct from a tag that is absent from the dict entirely,
    # which is the only thing the reclaim reads as "not seen this time".
    visible_xy = {int(d.aruco_id): _tag_table_xy(ctx, d, recipe)
                  for d in (detections or []) if d.aruco_id in type_ids}
    _reclaim_recycled(ctx, recipe, visible_xy)


def _look_and_reclaim(ctx, recipe, frame=None) -> list:
    """Grab ONE scene frame, reclaim over it, and hand the RAW detections back.

    The frame-grabbing wrapper around :func:`reclaim_from_detections`, shared by
    the unclaimed view (``_detect_named``'s reclaim branch) and by
    :func:`reclaim_only`. It attaches nothing and emits nothing; that is the
    caller's job.

    ``frame`` — a scene frame the caller ALREADY judged usable (the „Greife"
    wait, :func:`_wait_frame_usable`); it is looked at as it is, never
    re-judged on a second age read. ``None`` (every other caller) fetches and
    judges one through the strict :func:`_scene_frame`."""
    bgr = _scene_frame(ctx) if frame is None else frame
    detections = ctx.perception.detect(
        bgr, camera='scene', mode='apriltag', aruco_id=None)
    reclaim_from_detections(ctx, recipe, detections)
    return detections


def _look_past_the_arm(ctx, recipe) -> list:
    """„Greife"'s look: when it shows no open object of the type and the arm may
    hide one, a second one with the arm out of the picture
    (``motion.leave_the_picture``). Answers the raw detections of the last look."""
    detections = _look_and_reclaim(ctx, recipe)
    if _may_be_hidden(ctx, recipe, detections) and _motion.leave_the_picture(ctx, recipe.label_de):
        detections = _look_and_reclaim(ctx, recipe)
    return detections


def _may_be_hidden(ctx, recipe, detections, every: bool = False) -> bool:
    """Whether what is asked for may lie behind the arm. Asked for is ONE object
    that is still open, with ``every`` ALL of them. The arm hides none while
    every tag of the type is in the picture."""
    seen = {d.aruco_id for d in detections}
    still_open = _open_ids(ctx, recipe)
    enough = still_open <= seen if every else bool(still_open & seen)
    return not enough and not {int(i) for i in recipe.tag_ids} <= seen


def _open_ids(ctx, recipe) -> set[int]:
    """The type's numbers that are neither done nor skipped."""
    return {int(i) for i in recipe.tag_ids} - {int(i) for i in _excluded_ids(ctx)}


def _ask(ctx, recipe, every: bool = False) -> list:
    """A question's look („sehe ich", „Anzahl", „finde", „warte bis sichtbar").

    THE SAME PICTURE GETS THE SAME ANSWER: what the arm hid is remembered
    (``ctx.hidden_from``) for the place it stood at and the objects that were in
    sight from there, until the robot grips something or lets it go. The arm goes
    out of the picture for a question only from a picture it has not asked about
    yet. So a program that asks again and again, with „Grundstellung" in its loop,
    stands still while nothing happens, and its answers do not depend on where
    the arm is. What somebody lays behind the arm meanwhile is not seen; the
    program says so once."""
    detections = _look_and_reclaim(ctx, recipe)
    if not _may_be_hidden(ctx, recipe, detections, every):
        return detections
    seen = frozenset(d.aruco_id for d in detections if ctx.object_catalog.recipe_for_tag(d.aruco_id))
    picture = (tuple(ctx.last_full_joints[:_motion._n(ctx)]), seen)
    hidden_from = _claim_store(ctx, 'hidden_from', dict)
    if picture in hidden_from:
        free_look = hidden_from[picture]
        detections = detections + [
            dataclasses.replace(d, extras={**d.extras, 'beside': [x for x in free_look if x is not d]})
            for d in free_look if d.aruco_id not in seen]
        if _may_be_hidden(ctx, recipe, detections, every):
            _motion.say_the_arm_hides(ctx, recipe.label_de)
        return detections
    if not _motion.leave_the_picture(ctx, recipe.label_de, question=True):
        return detections
    hidden_from[picture] = _look_and_reclaim(ctx, recipe)
    return hidden_from[picture]


_ask_for_all = functools.partial(_ask, every=True)


# „Wenn <Typ> gesehen" RECLAIM CADENCE. That hat's trigger poll runs at ~5 Hz,
# and in the all-claimed state it performs ZERO camera reads today — which is
# precisely the state the reclaim has to break, so giving it one is a REAL new
# cost, not a free ride: an AprilTag detect on an Orange Pi 5 Pro is tens of
# milliseconds and a program may carry up to MAX_HAT_HANDLERS (16) hats.
#
# 1 Hz, and the store is keyed by OBJECT TYPE rather than by hat thread, so the
# added cost is ONE detect per second per type however many hats watch it —
# a fifth of the poll rate and bounded independently of the program's shape.
# It is also fast enough to be invisible to a student: a cube they move is
# picked up again within a second, well inside the 1.5 s this same hat already
# treats as the resolution at which the world changes (``_RECLAIM_ABSENT_S``,
# its absence grace). A plain constant, not an env knob, for the reason
# ``WAIT_UNTIL_MAX_SECONDS`` already documents: a new ``EDUBOTICS_*`` name has
# to be threaded through every compose to satisfy ``env-forwarding-guard``.
_HAT_RECLAIM_MIN_INTERVAL_S = 1.0


def reclaim_only(ctx, type_name) -> None:
    """Run the recycled-object reclaim for ``type_name`` WITHOUT emitting
    detections, at most once per ``_HAT_RECLAIM_MIN_INTERVAL_S`` per type.

    THE „Wenn <Typ> gesehen" ENTRY POINT FOR THE ALL-CLAIMED BRANCH ONLY.
    That hat's trigger poll is the one looking path that cannot use the unclaimed
    view: ``workflow_manager._wait_object_visible`` filters the claimed/skipped
    ids INLINE. Its two stated reasons for not calling ``_detect_named_unclaimed``
    both still hold, so this SPLITS them rather than undoing either.

    * The emit flood is avoided, not tolerated: ``_detect_named_unclaimed``
      reaches ``_attach_named_world``, which calls ``ctx.emit_detections`` — a
      ``/workflow/status`` publish — and at the poll rate that is a flood. This
      function never attaches and never emits.
    * "from a second thread" is safe BY CONSTRUCTION here, and that is measured,
      not assumed: ``_reclaim_recycled`` mutates only under ``ctx.claim_lock``,
      the lock that exists precisely because a hat thread mutates the claim sets
      concurrently (``workflow.claims``); its reference is a FIXED commanded
      point, so a stationary object reclaims exactly ONCE however fast you look
      (500 consecutive looks → 1 reclaim line, 2026-09-14); and a tag in the
      jaws is guarded by identity through ``ctx.carried_tag`` (300 mid-carry
      sightings across the table → 0 reclaims).

    THE POLL HAS TWO SILENT SHAPES AND THIS ANSWERS ONLY ONE. When EVERY tag id
    of the type is excluded the poll returns a bare ``False`` before it ever
    grabs a frame — that is this function's case, and the one that must pay for
    a camera read of its own, hence the rate floor. When some id of the type is
    merely never placed (the shipped „Würfel" declares two ids and a classroom
    may have one cube) the poll DOES grab a frame and simply filters the claimed
    tag out of ``seen``; that case is answered by ``reclaim_from_detections`` on
    the frame already in hand, costs no camera read, and is therefore NOT rate
    limited. Both shapes were measured silent (2026-09-14); a fix in one alone
    leaves the other stuck.

    WHAT IT FIXES. A program made only of „Wenn … gesehen" hats went permanently
    silent once every tag was claimed — no looking block ever ran, so nothing
    reclaimed, so the inline ``wanted`` set stayed empty forever and putting the
    cubes somewhere else could not revive it. Measured 2026-09-14 through the
    real manager and real hat threads: two cubes grasped and placed, both then
    moved 250 mm, eight further seconds of polling, ZERO reclaims and zero
    re-grasps; the identical program with one „falls sehe ich …" block on the
    main stack reclaimed and re-grasped both.

    NEVER RAISES. The hat's behaviour must not depend on a convenience: a missing
    catalog, a stale frame or a perception error simply means no reclaim this
    second. (The caller's own broad ``except`` would swallow it, but then the
    poll's sleep would be skipped and the loop would spin.)"""
    if _RECLAIM_MOVE_M <= 0.0:
        # One-variable rollback: with the reclaim off there is nothing to look
        # for, so do not pay for the frame either.
        return
    try:
        cat = getattr(ctx, 'object_catalog', None)
        if cat is None or not type_name:
            return
        recipe = cat.recipe_for_type(type_name)
        last_at = _claim_store(ctx, 'hat_reclaim_at', dict)
        key = str(recipe.type_name)
        now = time.monotonic()
        last = last_at.get(key)
        if last is not None and (now - last) < _HAT_RECLAIM_MIN_INTERVAL_S:
            return
        # Stamped BEFORE the look, so a slow or raising detect cannot turn the
        # rate floor off by never reaching the write.
        last_at[key] = now
        _ensure_perception(ctx)
        _require_marker_detector(ctx)
        _look_and_reclaim(ctx, recipe)
    except Exception:  # noqa: BLE001 — a reclaim never changes what the hat does
        return


def _detect_named(ctx, type_name, exclude_ids=None, reclaim=False,
                  note: bool = True, look=None) -> list:
    """All catalog tags of ``type_name`` currently visible (minus
    ``exclude_ids``), with world_xyz_m + tag_yaw + close_rad attached. Reusable
    by grasp_object / see_object / count_object and the P2 while-visible loop.

    With ``reclaim=True`` (the unclaimed-view path), the FULL set of visible type
    ids is known here — before any claimed/skipped filter — so the recycled-object
    reclaim runs first (it may un-claim/un-skip a removed-then-replaced object),
    and the effective exclude set is read AFTER the reclaim. ``exclude_ids`` is
    ignored in that mode (the live claimed/skipped sets are used instead), and
    ``look`` replaces the one plain look."""
    _ensure_perception(ctx)
    _require_marker_detector(ctx)
    cat = _require_catalog(ctx)
    if not type_name:
        raise WorkflowError('Kein Objekt ausgewählt.')
    recipe = _recipe_for(cat, type_name)               # German on unknown type
    type_ids = set(recipe.tag_ids)
    if reclaim:
        # Detect unconditionally — the reclaim needs the full set of visible type
        # ids even when every instance is currently claimed/skipped.
        detections = (look or _look_and_reclaim)(ctx, recipe)
        wanted = type_ids - {int(i) for i in _excluded_ids(ctx)}
        if not wanted and note:
            _note_all_instances_done(ctx, recipe)
        kept = [d for d in detections if d.aruco_id in wanted]
        return _attach_named_world(ctx, kept, recipe)
    wanted = set(type_ids)
    if exclude_ids:
        wanted -= {int(i) for i in exclude_ids}
    if not wanted:
        ctx.emit_detections([])
        return []
    bgr = _scene_frame(ctx)
    detections = ctx.perception.detect(bgr, camera='scene', mode='apriltag', aruco_id=None)
    kept = [d for d in detections if d.aruco_id in wanted]
    return _attach_named_world(ctx, kept, recipe)


# ── why is it out of reach? (F4) ─────────────────────────────────────────────
# „außerhalb des Greifbereichs — bitte NÄHER legen" was emitted for every
# unreachable object, including one that is too NEAR the base (where moving it
# nearer is the exact opposite of the fix) and one behind/beside the arm (where
# no radial move helps at all — joint 1 simply cannot aim there). Rather than
# hard-code per-arm reach bounds (which would then drift from the solver), we ASK
# the solver: scan the object's OWN bearing at the object's OWN height and see
# where along that ray the arm can actually go.
#
# Cost: <= _REACH_PROBE_MAX_M / _REACH_PROBE_STEP_M closed-form solves (80), once
# per FAILED find — never on the success path, never per motion step.
_REACH_PROBE_STEP_M = 0.005
_REACH_PROBE_MAX_M = 0.40


def _out_of_reach_reason(ctx, label_de: str, xyz) -> str:
    """German sentence naming WHY ``xyz`` is out of reach for THIS arm.

    Distinguishes too-near / too-far / wrong-bearing by probing the real solver
    along the target's own bearing; falls back to the direction-neutral wording
    (true in every case) when there is no solver or the ray is unusable."""
    generic = (
        f'„{label_de}" gesehen, aber außerhalb des Greifbereichs — bitte das '
        'Objekt in den markierten Greifbereich legen (nicht zu nah am Roboter, '
        'nicht zu weit weg).'
    )
    ik = getattr(ctx, 'ik', None)
    if ik is None:
        return generic
    try:
        x, y, z = (float(v) for v in xyz)
        axis_x = float(getattr(ik, 'base_axis_x', 0.0))
        dx = x - axis_x
        r = math.hypot(dx, y)
        if r <= 1e-9:
            return generic
        ux, uy = dx / r, y / r
        reachable = []
        steps = int(_REACH_PROBE_MAX_M / _REACH_PROBE_STEP_M)
        for k in range(1, steps + 1):
            rr = k * _REACH_PROBE_STEP_M
            if ik.solve((axis_x + ux * rr, uy * rr, z)) is not None:
                reachable.append(rr)
    except Exception:  # noqa: BLE001 — a diagnostic must never break the run
        return generic
    if not reachable:
        # No radius along this bearing solves: joint 1 cannot aim here at all
        # (behind the arm / too far to the side), or this height is unreachable
        # everywhere on that ray.
        return (
            f'„{label_de}" gesehen, aber der Arm kommt in diese Richtung nicht — '
            'bitte das Objekt VOR den Roboter in den markierten Greifbereich '
            'legen.'
        )
    if r < min(reachable):
        return (
            f'„{label_de}" gesehen, aber zu nah am Roboter — bitte das Objekt '
            'etwas WEITER WEG in den markierten Greifbereich legen.'
        )
    if r > max(reachable):
        return (
            f'„{label_de}" gesehen, aber zu weit weg — bitte das Objekt '
            'NÄHER an den Roboter in den markierten Greifbereich legen.'
        )
    return generic


def _note_find_failure(ctx, reason) -> None:
    """Record (or clear, with ``None``) WHY the last „finde" produced no
    Greifziel, so the split motion blocks can say it instead of the generic
    „you never ran finde" message (see ``motion._no_greifziel_error``). Plain
    attribute on the per-run ctx — never raises. In the simulator the reason is
    worded for the Sim-Tisch (N10, ``motion.sim_greifbereich_de``).

    PER THREAD (M1-b). A hat body and the main stack share one run ctx, so a
    single slot let a hat's failed „finde" decide what the MAIN thread's next
    split block said and which class it raised (a genuinely empty socket — the
    program's fault — became a skip a „Solange sichtbar" loop swallows), and a
    later failure in another thread overwrote this thread's own reason. The
    reason is therefore ALSO kept in ``ctx.find_failure_by_thread``, keyed by
    the looking thread; ``dict.setdefault`` is atomic, so two threads never
    create two maps. The plain string stays for its existing readers."""
    try:
        worded = _motion.sim_greifbereich_de(ctx, reason)
        ctx.last_find_failure = worded
        vars(ctx).setdefault('find_failure_by_thread', {})[threading.get_ident()] = worded
    except Exception:  # noqa: BLE001 — a diagnostic must never break the run
        pass


def _select_nearest_reachable(ctx, detections):
    """Nearest (base-frame distance) reachable detection with a known grasp
    point; tie-break by tag id for determinism. Returns the Detection or None."""
    candidates = []
    for d in detections:
        if d.world_xyz_m is None:
            continue
        if ctx.ik is not None and not ctx.ik.in_workspace(d.world_xyz_m):
            continue
        candidates.append(d)
    if not candidates:
        return None

    def _key(d):
        x, y, _z = d.world_xyz_m
        return (math.hypot(float(x), float(y)),
                d.aruco_id if d.aruco_id is not None else 0)

    candidates.sort(key=_key)
    return candidates[0]


# ── a neighbour beside the object ────────────────────────────────────────────
# What the claw sweeps from open to closed below a neighbour's top (the grasp is
# 15 mm over the mat, a cube 30 mm high): a strip along the jaw line, this far to
# each side of its middle and this wide to each side of the line. One strip for
# both arms, a little more than the meshes need: V1 63 x 7.5 mm, OMX 52 x 12.5 mm
# (test_ordinary_lesson.py measures them on the meshes).
JAW_REACH_M = 0.065
JAW_HALF_WIDTH_M = 0.015


def _overlap_m(xy_a, yaw_a, half_a, xy_b, yaw_b, half_b) -> float:
    """How deep two rectangles on the table overlap (their halves along and
    across their own yaw): the smallest push that parts them, 0.0 when apart."""
    def axes(yaw):
        return ((math.cos(yaw), math.sin(yaw)), (-math.sin(yaw), math.cos(yaw)))

    def half_extent(yaw, half, n):
        return sum(h * abs(a[0] * n[0] + a[1] * n[1]) for h, a in zip(half, axes(yaw)))
    dx, dy = xy_b[0] - xy_a[0], xy_b[1] - xy_a[1]
    return max(0.0, min(
        half_extent(yaw_a, half_a, n) + half_extent(yaw_b, half_b, n) - abs(dx * n[0] + dy * n[1])
        for n in axes(yaw_a) + axes(yaw_b)))


def _free_jaw_yaw(ctx, recipe, target, tag_yaw: float, beside) -> float:
    """The yaw to grip ``target`` at: its tag's own, or that turned by 90° when
    the object can be gripped both ways and the other objects in the same
    picture (among the detections ``beside`` it) stand less in the way of the
    jaws there. Alone, or with the tag's own line free, nothing changes."""
    if not recipe.both_ways or target.world_xyz_m is None:
        return tag_yaw
    from physical_ai_server.workflow.tag_pose import tag_yaw_base
    neighbours = []
    for d in beside:
        other = ctx.object_catalog.recipe_for_tag(d.aruco_id)
        if other is None or d.aruco_id == _carried_tag(ctx):
            continue
        xy = _tag_table_xy(ctx, d, other)
        yaw = tag_yaw_base(d.corners_px, ctx.scene_intrinsics['K'], ctx.scene_intrinsics['dist'],
                           ctx.scene_extrinsics, float(ctx.board_table_z) + other.object_height_m)
        if xy is not None and yaw is not None:
            neighbours.append((xy, yaw, (other.object_width_m / 2.0,) * 2))

    def in_the_way(yaw):
        jaw_line = yaw + math.pi / 2.0 - _motion.GRASP_ROLL_RAD
        return max((_overlap_m(target.world_xyz_m, jaw_line, (JAW_REACH_M, JAW_HALF_WIDTH_M), *n)
                    for n in neighbours), default=0.0)
    turned = tag_yaw + math.pi / 2.0
    return turned if in_the_way(turned) < in_the_way(tag_yaw) else tag_yaw


def _grasp_yaw(ctx, recipe, target):
    """The yaw to grip ``target`` at (:func:`_free_jaw_yaw` over
    :func:`_watch_tag`), or ``None`` when it cannot be read."""
    yaw, beside = _watch_tag(ctx, recipe, target)
    return None if yaw is None else _free_jaw_yaw(ctx, recipe, target, yaw, beside)


# An object lies still when no look of one watch (at least this long) shows it
# farther than this from where the first did. A resting tag reads within 0.2 mm;
# a hand that sets a cube down moves it faster than 3 mm in 0.4 s until it lies.
_STILL_S = 0.4
_STILL_M = 0.003


def _watch_tag(ctx, recipe, target):
    """Watch the tag of ONE detection for about half a second before the arm goes for it: does it
    lie still, how is it turned, and what else is in the picture?

    Samples ``_TAG_YAW_FRAMES`` live scene frames (~30 ms apart, at least
    ``_STILL_S`` long), computes ``tag_yaw_base`` per frame (same back-projection
    + edge gate as ``_attach_named_world``), circular-means them, and gates on
    the mean resultant length R. A tag that moves (``_STILL_M``) or is gone
    after the first frame, a cube in a hand, raises :class:`_WaitAgain`.

    Answers ``(yaw, beside)``, ``beside`` being the other detections of the last
    frame that showed the tag. The yaw is the circular mean (rad) when
    R ≥ ``_TAG_YAW_MIN_RESULTANT`` and ≥2 valid frames were read; otherwise
    ``None`` so ``grasp_object`` SKIPS the instance (never blind-grasps).
    Yaw error scales as pixel_noise / tag_edge_pixels, so averaging tightens the
    wrist roll and R rejects an unstable / occluded tag.

    Called only for the SINGLE instance being grasped (held under motion_lock by
    the caller) — never for every detection — so the N detects are cheap. On any
    setup failure (missing calibration / corners) falls back to the single-frame
    yaw already on the detection. A second tag with the same number (a sheet
    printed twice) is not this one: the watch follows the nearest."""
    tag_id, fallback_yaw = target.aruco_id, target.extras.get('tag_yaw')
    if 'beside' in target.extras:
        return fallback_yaw, target.extras['beside']        # remembered behind the arm (_ask): not in sight now
    board_z = getattr(ctx, 'board_table_z', None)
    if (ctx.scene_intrinsics is None or ctx.scene_extrinsics is None
            or board_z is None or ctx.z_table is None or tag_id is None):
        return fallback_yaw, []
    if _TAG_YAW_FRAMES <= 1:
        return fallback_yaw, []
    from physical_ai_server.workflow.tag_pose import (
        circular_mean_resultant,
        tag_edge_length_base,
        tag_yaw_base,
    )
    K = ctx.scene_intrinsics['K']
    dist = ctx.scene_intrinsics['dist']
    T = ctx.scene_extrinsics
    tag_plane_z = float(board_z) + float(recipe.object_height_m)
    cat = getattr(ctx, 'object_catalog', None)
    expected_edge = float(getattr(cat, 'tag_size_m', 0.0) or 0.0)
    yaws: list[float] = []
    beside: list = []
    shown = 0
    last_px = target.centroid_px
    lay_at = None
    want = int(tag_id)
    # DUPLICATE-FRAME REJECTION. ``get_scene_frame`` returns the CACHED latest
    # frame with no sequence or timestamp check, and the burst samples ~34 ms
    # apart against cameras configured at framerate 30.0 — so consecutive
    # samples can be the SAME image. Measured 2026-09-07 with one noisy frame
    # repeated 7×: the mean resultant length came back R = 1.000000 (maximum
    # confidence, gate passed) and the "averaged" yaw was BIT-IDENTICAL to that
    # single frame's 13.5° error. Averaging a frame with itself neither reduces
    # its error nor lets R detect it, so the gate reported certainty about the
    # one thing it exists to doubt. Independent-frame behaviour is sound (error
    # drops ≈√7) and is unchanged.
    #
    # The discriminator is the tag CORNERS: two detections of the same image
    # produce bit-identical sub-pixel corners, and a genuinely new frame never
    # does (the detector is deterministic, the sensor is not). A duplicate is
    # SKIPPED rather than counted, and the loop is allowed a bounded number of
    # extra reads so a slow camera still reaches the sample count instead of
    # silently degrading to <2 valid frames.
    seen_corners: set = set()
    duplicate_hits = 0
    attempts = 0
    max_attempts = _TAG_YAW_FRAMES * 2
    began = time.monotonic()
    while attempts < max_attempts and (
            len(yaws) < _TAG_YAW_FRAMES or time.monotonic() - began < _STILL_S):
        if attempts > 0:
            time.sleep(_TAG_YAW_FRAME_INTERVAL_S)
        attempts += 1
        try:
            bgr = _scene_frame(ctx)
        except WorkflowError:
            # A stale/absent frame mid-burst: stop sampling and decide on what
            # we have (the resultant/count gate below catches too-few frames).
            break
        dets = ctx.perception.detect(
            bgr, camera='scene', mode='apriltag', aruco_id=None)
        d = min((x for x in dets if x.aruco_id == want),
                key=lambda x: math.dist(x.centroid_px, last_px), default=None)
        if d is None:
            continue
        shown += 1
        last_px = d.centroid_px
        if getattr(d, 'corners_px', None) is None:
            continue
        beside = [x for x in dets if x is not d]
        xy = _tag_table_xy(ctx, d, recipe)
        if xy is not None:
            lay_at = lay_at or xy
            if math.dist(xy, lay_at) > _STILL_M:
                raise _WaitAgain()
        fingerprint = _corner_fingerprint(d.corners_px)
        if fingerprint is not None:
            if fingerprint in seen_corners:
                duplicate_hits += 1
                continue          # the SAME camera frame — not a new sample
            seen_corners.add(fingerprint)
        y = tag_yaw_base(d.corners_px, K, dist, T, tag_plane_z)
        if y is None:
            continue
        # Same edge sanity gate as the single-frame path.
        if expected_edge > 0.0 and _TAG_EDGE_TOL_FRAC > 0.0:
            edge = tag_edge_length_base(d.corners_px, K, dist, T, tag_plane_z)
            if edge is None or abs(edge - expected_edge) > _TAG_EDGE_TOL_FRAC * expected_edge:
                continue
        yaws.append(float(y))
    if shown < 2:
        raise _WaitAgain()
    if len(yaws) == 1 and duplicate_hits:
        # Every extra read returned the SAME camera frame, so there was nothing
        # to average — but there IS a valid single-frame measurement, and that
        # is exactly what the single-frame path in _attach_named_world accepts
        # without any R gate. Return it and say the averaging did not run,
        # rather than pretending R = 1.0 (false confidence) or refusing a grasp
        # that used to work. This is the SIMULATOR's normal state too: its
        # camera is deterministic, so every frame really is identical.
        _safe_log(ctx, '[WARNUNG] Die Szenen-Kamera hat während der Messung '
                       'keine neuen Bilder geliefert — die Ausrichtung wurde '
                       'nur aus einem Bild bestimmt.')
        return yaws[0], beside
    if len(yaws) < 2:
        return None, beside
    res = circular_mean_resultant(yaws)
    if res is None:
        return None, beside
    mean, R = res
    if R < _TAG_YAW_MIN_RESULTANT:
        ctx.log(
            f'[WARNUNG] Tag {want}: Ausrichtung über {len(yaws)} Bilder zu '
            f'unstabil (R={R:.2f}) — Ausrichtung verworfen.'
        )
        return None, beside
    return float(mean), beside


def _corner_fingerprint(corners):
    """A hashable identity for one detection's sub-pixel corners, or ``None``
    when it cannot be formed (then the caller simply does not de-duplicate).

    Bit-exact by design: two detections of the SAME cached camera frame give
    byte-identical corners, and two genuinely different frames of a real scene
    never do. Rounding here would start rejecting real, slightly-different
    frames — which is the opposite of the intent."""
    try:
        return tuple(np.asarray(corners, dtype=np.float64).ravel().tolist())
    except Exception:  # noqa: BLE001 — de-duplication is best-effort
        return None


def _note_grasp_check_unavailable(ctx) -> None:
    """Log ONCE per workflow that the grasp-success check is unavailable (no
    follower-joint readback), so the fall-back-to-claim behaviour is visible
    without spamming the log on every grasp."""
    if getattr(ctx, '_grasp_check_warned', False):
        return
    try:
        ctx._grasp_check_warned = True
    except Exception:
        pass
    try:
        ctx.log(
            '[WARNUNG] Greif-Erfolgskontrolle nicht verfügbar (keine Gelenkdaten) '
            '— Objekt wird nach dem Greifen als erledigt markiert.'
        )
    except Exception:
        pass


def grasp_object(ctx, args: dict[str, Any]) -> None:
    """Detect the nearest reachable UNCLAIMED instance of the chosen object type
    and grasp it top-down with the live tag-derived wrist roll + per-object
    gripper close, verify the grasp actually HELD, then mark that tag CLAIMED.

    Grasp-success check + retry (#2): after the gripper closes,
    ``motion.check_grasp_held`` reads the achieved gripper angle — an empty close
    reaches ≈ GRIPPER_CLOSED_RAD, a held object stops the jaws partway open. On a
    MISS the whole detect→select→grasp retries up to ``GRASP_RETRY`` times
    (retreating to the observation pose between tries so the arm doesn't occlude
    the object); on a miss after the last try the instance is SKIPPED (never
    claimed) and ``GraspSkip`` is raised. When the joint readback is unavailable
    (``None``) the prior claim-on-completion behaviour is kept (no regression).
    detect→select→grasp is held under motion_lock so a concurrent when_object_seen
    hat can't grab the same instance between the detect and the pickup (TOCTOU,
    §12).

    NOTHING GRASPABLE RIGHT NOW (owner decision Q8): on the rig „Greife" WAITS,
    with no time limit, until a graspable object lies there — in reach, and
    still (:func:`_watch_tag`). Stop ends the wait, and so does a text program
    that has ended (its ``ctx.should_stop``). One German line says why it waits
    (:func:`_wait_for_graspable`), one more why an object out of reach does not
    do (:func:`_say_out_of_reach`). The simulator
    never waits (no person can put an object back there) and a „Solange
    sichtbar" loop never waits (:func:`no_grasp_wait`, its own empty window
    ends it): both raise ``GraspSkip`` with :func:`_done_sentence_de` at once.

    Recoverable per-instance failures (every instance out of reach where nothing
    waits, the orientation couldn't be read, or the grab failed after retries) mark the
    offending tag(s) SKIPPED and raise ``GraspSkip`` — the loop swallows it and
    continues on the rest, a standalone „greife" fails loud (``GraspSkip`` IS a
    ``WorkflowError``). A HARD failure (missing calibration) raises the base
    ``WorkflowError`` so the loop ABORTS instead of spinning forever."""
    type_name = args.get('object_type')
    if not type_name:
        raise WorkflowError('Kein Objekt ausgewählt.')
    recipe = _recipe_for(_require_catalog(ctx), type_name)
    wait = _Wait()
    while True:
        if _grasp_may_wait(ctx):
            _wait_for_graspable(ctx, recipe, type_name, wait)
        try:
            return _grasp_object_locked(ctx, type_name, recipe)
        except _WaitAgain:
            # Another thread took the object between the wait and the lock, or
            # it is still in a hand: look again, outside the lock.
            continue


# ── „Greife" waits for an object (owner decisions Q8, Q14) ──────────────────
# A frozen scene picture DURING THE WAIT is „noch nichts zu sehen" for this long,
# judged on the frame's own age; only a camera gone longer stops the program,
# with the camera sentence of ``_scene_frame``. A plain constant, not an env
# knob (it would have to be forwarded on every compose, env-forwarding-guard).
# The look right before the motion keeps refusing a stale frame at once.
GRASP_WAIT_STALE_GRACE_S = 5.0


class _WaitAgain(Exception):
    """Internal: not now — the object was gone by the time the lock was taken,
    or it does not lie still yet (:func:`_watch_tag`). Look again."""


class _Wait:
    """What ONE „Greife" remembers of its waiting. ``said``: why it waits, the
    lines written. ``out_of_reach``: tag → (since when, where, reason given)."""

    def __init__(self):
        self.said: set[str] = set()
        self.out_of_reach: dict[int, tuple] = {}


class GraspLook(NamedTuple):
    """ONE look for „Greife", its answer RETURNED, never stored on ctx (a shared
    field is written by every thread's look and picks the wrong sentence under a
    race). ``unclaimed`` — the graspable detections, world positions attached;
    ``done_seen`` / ``skipped_seen`` — the type's CLAIMED / SKIPPED tag ids in
    the same frame, the tag in the gripper counted as neither."""
    unclaimed: list
    done_seen: frozenset
    skipped_seen: frozenset


def _look_for_grasp(ctx, recipe, type_name, frame=None) -> GraspLook:
    """The reclaiming detect of the unclaimed view (a cube a person moved is
    un-claimed first) plus, from the SAME frame, which done / skipped ids of the
    type are in view. Never emits the all-done note: the wait line says it.

    ``frame`` — the wait's already-judged frame (see :func:`_look_and_reclaim`);
    ``None`` — the strict look (``_grasp_object_locked``, right before the
    motion: a stale frame there still refuses at once), past the arm
    (:func:`_look_past_the_arm`)."""
    _ensure_perception(ctx)
    _require_marker_detector(ctx)
    detections = (_look_past_the_arm(ctx, recipe) if frame is None
                  else _look_and_reclaim(ctx, recipe, frame=frame))
    type_ids = {int(i) for i in recipe.tag_ids}

    def _read():
        claimed = {int(i) for i in (getattr(ctx, 'claimed_tags', None) or set())}
        skipped = {int(i) for i in (getattr(ctx, 'skipped_tags', None) or set())}
        return claimed, skipped

    lock = getattr(ctx, 'claim_lock', None)
    if lock is not None:
        with lock:
            claimed, skipped = _read()
    else:
        claimed, skipped = _read()
    seen = set()
    for d in detections or []:
        try:
            tag = int(d.aruco_id)
        except (TypeError, ValueError):
            continue
        if tag in type_ids:
            seen.add(tag)
    carried = _carried_tag(ctx)
    if carried is not None:
        seen.discard(carried)
    wanted = type_ids - claimed - skipped
    kept = [d for d in detections or [] if d.aruco_id in wanted]
    return GraspLook(_attach_named_world(ctx, kept, recipe),
                     frozenset(seen & claimed), frozenset(seen & skipped))


def _grasp_may_wait(ctx) -> bool:
    """True when „Greife" waits on THIS run and thread: the rig, outside a
    „Solange sichtbar" loop. ``getattr`` throughout — the lock-site tests build
    stub contexts."""
    return not bool(getattr(ctx, 'simulated', False)) and not in_no_grasp_wait()


def _stop_check(ctx) -> None:
    """Raise exactly what ``motion._hold_motion_lock`` raises on a Stop."""
    should_stop = getattr(ctx, 'should_stop', None)
    if callable(should_stop) and should_stop():
        raise WorkflowError('Workflow wurde gestoppt.')


def _wait_frame_usable(ctx, state: dict):
    """During the wait: the scene frame to look at now, or ``None`` = „noch
    nichts zu sehen"; raises the camera sentence once the picture has been
    unusable too long (Q14).

    The returned frame IS the judgement: the wait's look uses it as it is
    (``_look_for_grasp(..., frame=…)``) and never reads the age a second time —
    a frame that crossed ``_SCENE_FRAME_MAX_AGE_S`` between two reads once
    ended the wait at once with the camera sentence, though the freeze was far
    inside ``GRASP_WAIT_STALE_GRACE_S``.

    Judged on the frame's OWN age (``ctx.get_scene_frame_age``): ≤
    ``_SCENE_FRAME_MAX_AGE_S`` → look; up to ``GRASP_WAIT_STALE_GRACE_S`` →
    nothing to see yet; older → ``_scene_frame``'s own sentence. An age of
    ``None`` means „no age" and is fresh, exactly as ``_scene_frame`` treats it.
    A ``None`` FRAME has no age, so it counts from the first poll that met it
    (``state``), then ``_scene_frame``'s „Kein aktuelles Szenenbild …"."""
    getter = getattr(ctx, 'get_scene_frame', None)
    frame = getter() if callable(getter) else None
    if frame is None:
        now = time.monotonic()
        since = state.setdefault('none_since', now)
        if now - since > GRASP_WAIT_STALE_GRACE_S:
            _scene_frame(ctx)            # raises the missing-picture sentence
        return None
    state.pop('none_since', None)
    size_error = frame_size_error(ctx, frame)
    if size_error is not None:
        raise WorkflowError(size_error)
    age_getter = getattr(ctx, 'get_scene_frame_age', None)
    age = None
    if callable(age_getter):
        try:
            age = age_getter()
        except Exception:  # noqa: BLE001 — age is advisory, like _scene_frame
            age = None
    if age is None or age <= _SCENE_FRAME_MAX_AGE_S:
        return frame
    if age > GRASP_WAIT_STALE_GRACE_S:
        _scene_frame(ctx)                # raises the stale-camera sentence
    return None


def _in_reach(ctx, look: GraspLook) -> bool:
    """Whether the look shows an object to go for: one in reach, or one without
    a position (the grasp then names the missing calibration)."""
    return (any(d.world_xyz_m is None for d in look.unclaimed)
            or _select_nearest_reachable(ctx, look.unclaimed) is not None)


# How long an object must lie out of reach before the wait says so: a hand on its
# way is not told.
_OUT_OF_REACH_SAY_S = 1.5


def _say_out_of_reach(ctx, recipe, look: GraspLook, wait: _Wait) -> None:
    """Tell the student once per place why an object that lies there does not
    end the wait."""
    now = time.monotonic()
    for d in look.unclaimed:
        since, where, told = wait.out_of_reach.get(d.aruco_id, (now, d.world_xyz_m, False))
        if math.dist(where, d.world_xyz_m) > _STILL_M:
            since, where, told = now, d.world_xyz_m, False
        elif not told and now - since >= _OUT_OF_REACH_SAY_S:
            told = True
            _safe_log(ctx, _out_of_reach_reason(ctx, recipe.label_de, where))
        wait.out_of_reach[d.aruco_id] = (since, where, told)


def _wait_for_graspable(ctx, recipe, type_name, wait: _Wait) -> None:
    """Block — OUTSIDE the motion lock — until an unclaimed instance of the type
    that the arm can reach is in view, saying ONCE why it waits. Stop
    (``ctx.should_stop``) ends it with „Workflow wurde gestoppt.", the sentence
    of every other stop.

    The FIRST statement is the stop check, before any detect and before the
    skip decision (M1). The first look is part of the wait, so a freeze that
    began just before „Greife" is tolerated like one during it.

    Before it waits the arm leaves the picture, always: it would hide an object
    that lies there already, and the one a person lays down during the wait."""
    _stop_check(ctx)
    state: dict = {}
    label = recipe.label_de

    def _look() -> GraspLook | None:
        usable = _wait_frame_usable(ctx, state)
        return None if usable is None else _look_for_grasp(ctx, recipe, type_name, frame=usable)

    def _ends_it(look: GraspLook | None) -> bool:
        return look is not None and _in_reach(ctx, look)

    look = _look()
    if _ends_it(look):
        return
    if look is not None and _motion.leave_the_picture(ctx, label):
        look = _look()
        if _ends_it(look):
            return
    if look is not None and (look.done_seen or look.skipped_seen):
        why = _done_sentence_de(ctx, label, set(look.done_seen), set(look.skipped_seen))
    else:
        why = f'Warte auf „{label}" — bitte ein Objekt in den Greifbereich legen.'
    if why not in wait.said:
        wait.said.add(why)
        _safe_log(ctx, why)

    def _graspable() -> bool:
        wait_if_paused = getattr(ctx, 'wait_if_paused', None)
        if callable(wait_if_paused):
            wait_if_paused()
        seen = _look()
        if _ends_it(seen):
            return True
        if seen is not None:
            _say_out_of_reach(ctx, recipe, seen, wait)
        return False

    # _poll_until releases a lock this thread holds (a hat body) for the wait,
    # polls Stop every 0.2 s and never times out here; the line is not repeated.
    _poll_until(ctx, _graspable, math.inf, label, raise_on_timeout=False)


def _grasp_object_locked(ctx, type_name, recipe) -> None:
    """The grasp itself, under ONE hold of the motion lock: look, select,
    grasp, verify, claim (§12: a concurrent hat cannot take the same instance
    between the look and the pickup)."""
    # THE one acquire helper. This was a bare, UNBOUNDED ``lock.acquire()`` —
    # the only site that was neither bounded nor stop-polling — so pressing
    # Stop behind a 30 s holder answered in 29.70 s (0.03 s through the helper).
    acquired = _motion._hold_motion_lock(ctx)
    try:
        attempts = _motion.GRASP_RETRY + 1
        for attempt in range(attempts):
            _stop_check(ctx)
            look = _look_for_grasp(ctx, recipe, type_name)
            detections = look.unclaimed
            if not detections:
                if attempt == 0 and _grasp_may_wait(ctx):
                    # Another thread won the object between the wait and this
                    # lock: wait again (only the FIRST attempt may wait — a
                    # vanish during a retry stays a GraspSkip).
                    raise _WaitAgain()
                # The simulator, a „Solange sichtbar" loop, or a retry: say what
                # is (not) there and let the loop move on; standalone fails loud.
                raise GraspSkip(_done_sentence_de(
                    ctx, recipe.label_de, set(look.done_seen), set(look.skipped_seen)))
            target = _select_nearest_reachable(ctx, detections)
            if target is None:
                # Calibration incomplete (world_xyz_m unset) → _resolve_target
                # raises the precise German calib message — a HARD WorkflowError so
                # the loop aborts (calibration won't fix itself mid-run).
                if all(d.world_xyz_m is None for d in detections):
                    _motion._resolve_target(detections[0], ctx)   # raises calib error
                if _grasp_may_wait(ctx):
                    raise _WaitAgain()                  # the wait says why
                _watch_tag(ctx, recipe, detections[0])     # in a hand: look again
                # Calibrated but every visible instance lies out of reach. SKIP them
                # all so the loop terminates (next pass excludes them) instead of
                # retreat→redetect→fail forever.
                for d in detections:
                    _skip_tag(ctx, d.aruco_id)
                # Direction-correct reason, shared with find_object (F4): the old
                # text told the student to move a TOO-NEAR object even nearer.
                # Worded for the Sim-Tisch in the simulator (B8).
                raise GraspSkip(_motion.sim_greifbereich_de(ctx, _out_of_reach_reason(
                    ctx, recipe.label_de,
                    next((d.world_xyz_m for d in detections
                          if d.world_xyz_m is not None), (0.0, 0.0, 0.0)))))
            _motion._require_seeded_start_pose(ctx)
            x, y, z = target.world_xyz_m
            # Watch the SELECTED target over N frames before the arm moves: it has
            # to lie still, its yaw is averaged (circular mean + R gate —
            # single-frame corner noise mis-pinches the jaw), and a neighbour
            # decides the jaw line. R below threshold / <2 valid frames → yaw None
            # → the skip-on-unreadable-yaw path below handles it.
            tag_yaw = _grasp_yaw(ctx, recipe, target)
            if tag_yaw is None:
                # Orientation couldn't be recovered (bad corners / failed the
                # tag-edge sanity gate). Do NOT commit a blind fixed-roll grasp —
                # on an elongated object that pinches the wrong (long) axis and
                # topples it. SKIP this instance so the loop tries the next one.
                _skip_tag(ctx, target.aruco_id)
                raise GraspSkip(
                    f'„{recipe.label_de}" erkannt, aber die Ausrichtung konnte nicht '
                    'bestimmt werden — bitte den Tag flach und gut sichtbar aufkleben.'
                )
            roll = _motion.compute_grasp_roll(ctx, x, y, tag_yaw)
            close_rad = float(target.extras.get('gripper_close_rad',
                                                _motion._gripper_closed(ctx)))
            try:
                _motion._execute_pickup(
                    ctx, (x, y, z), float(recipe.approach_clear_m), roll, close_rad)
            except GraspSkip:
                # The ONLY GraspSkip `_execute_pickup` can raise is the
                # no-approach-clearance refusal (F1): this instance sits at a
                # radius where the arm cannot come down on it at all. Mark it
                # SKIPPED before re-raising so a „Solange sichtbar" loop excludes
                # it next pass and TERMINATES, instead of re-selecting the same
                # cube until the 3-pass stall guard trips.
                _skip_tag(ctx, target.aruco_id)
                raise
            held = _motion.check_grasp_held(ctx)
            if held is False:
                # The jaws closed empty — the object slipped or was mis-pinched.
                if attempt < attempts - 1:
                    ctx.log(
                        f'[WARNUNG] „{recipe.label_de}" nicht gegriffen — neuer '
                        'Versuch.'
                    )
                    # Retreat out of the scene-cam view before re-detecting so the
                    # arm doesn't occlude the object on the retry frame.
                    _motion.go_to_observation_pose(ctx)
                    continue
                # Retries exhausted: SKIP this instance so the loop makes progress;
                # a standalone „greife" fails loud (GraspSkip IS a WorkflowError).
                # Do NOT claim a missed grab.
                _skip_tag(ctx, target.aruco_id)
                raise GraspSkip(
                    f'„{recipe.label_de}" konnte nicht gegriffen werden — bitte das '
                    'Objekt prüfen und neu in den Greifbereich legen.'
                )
            # held is True (object held) OR None (no readback → keep the prior
            # claim-on-completion behaviour). Claim either way so the loop makes
            # progress and never re-grabs this instance.
            if held is None:
                _note_grasp_check_unavailable(ctx)
            _claim_tag(ctx, target.aruco_id)
            # The composite path's pick-up event, the twin of the split path's
            # in ``close_on_object``: the object is in the jaws, so no sighting of
            # it means anything until „ablegen bei" records where it was let go.
            _motion.note_object_picked_up(ctx, target.aruco_id)
            # Per-pass positive feedback (#7): a brief success line so the student
            # sees progress (the loop only logged warnings before).
            try:
                ctx.log(f'„{recipe.label_de}" gegriffen.')
            except Exception:
                pass
            return
    finally:
        _motion._release_motion_lock(ctx, acquired)


def see_object(ctx, args: dict[str, Any]) -> bool:
    """True when at least one UNCLAIMED instance of the chosen type is currently
    visible (visibility only — does not require grasp calibration). Runs the
    recycled-object reclaim like every other looking block (see
    ``_detect_named_unclaimed``), so „falls sehe ich …" recovers once a student
    moves a placed object."""
    return bool(_detect_named_unclaimed(ctx, args.get('object_type'), look=_ask))


def count_object(ctx, args: dict[str, Any]) -> int:
    """Number of currently-visible UNCLAIMED instances of the chosen type. One
    that the arm hides would make it a wrong number, so the arm leaves the
    picture unless every open one is in it."""
    return len(_detect_named_unclaimed(ctx, args.get('object_type'), look=_ask_for_all))


def wait_until_object_seen(ctx, args: dict[str, Any]) -> bool:
    """„warte bis <Typ> sichtbar (max N s)" — VALUE (Boolean): poll until an
    UNCLAIMED instance of the chosen type is visible. Returns ``True`` when it
    appears and ``False`` on timeout (with a German [WARNUNG]), so the block's
    declared Boolean type is honest and „falls … sonst" works. ``timeout``
    seconds, default 10."""
    timeout_s = float(args.get('timeout', 10))
    type_name = args.get('object_type')
    label = label_for(ctx, type_name)
    looks = iter([_ask])      # the first look alone; then plain ones
    seen = _poll_until(
        ctx,
        # Polls ~5×/s, and that is harmless: the release rule measures against a
        # FIXED commanded point, so a stationary object's verdict does not change
        # with the sampling rate — it reclaims on the first look that sees it
        # moved, and never again (the reclaim drops the release point).
        lambda: bool(_detect_named_unclaimed(ctx, type_name, look=next(looks, None))),
        timeout_s,
        f'Objekt {label}',
        raise_on_timeout=False,
    )
    if not seen:
        # The label, never the raw catalog KEY: every neighbouring message says
        # „Würfel", this one used to say „wuerfel".
        _safe_log(ctx, f'[WARNUNG] „{label}" ist innerhalb von '
                       f'{timeout_s:g} s nicht aufgetaucht.')
    return seen


def wait_until_held(ctx, args: dict[str, Any]) -> bool:
    """„warte bis Greifer hält (max N s)" — VALUE (Boolean): poll until the
    gripper has closed on an object, or raise a German timeout. ``timeout``
    seconds, default 10.

    Mirrors ``grasp_held``'s no-silent-False contract: when the follower-joint
    readback is unavailable, ``motion.check_grasp_held`` returns ``None`` — raise
    the German „keine Gelenkdaten" error (the poll surfaces it on the first
    tick) instead of silently looping to the timeout on every rig without
    follower-joint feedback.

    POSITION-ONLY SENSING: ``check_grasp_held`` reads the achieved gripper
    angle. An OPEN gripper never „hält" (owner decision Q10): the angle has to
    have left the open position by ``motion.GRASP_HELD_MIN_TRAVEL_FRAC`` of the
    travel to the reference close (the last COMMANDED close, else the arm's own
    closed angle), so this block no longer returns True on an open gripper —
    it used to, on every arm. The blocked-jaw threshold is unchanged: the last
    commanded close + ``GRASP_HELD_MARGIN_RAD``, else the profile-aware
    ``motion._grasp_held_max``.

    The check runs under ``motion_lock`` (``_check_grasp_held_locked``) so a
    hat-side poll can't read the threshold + joint state mid-close; note
    ``_poll_until`` releases a caller-held lock around the wait, so the poll
    still never starves the main stack."""
    timeout_s = float(args.get('timeout', 10))

    def _held() -> bool:
        result = _check_grasp_held_locked(ctx)
        if result is None:
            raise WorkflowError(
                'Greif-Erfolgskontrolle ist nicht verfügbar (keine Gelenkdaten).'
            )
        return result is True

    held = _poll_until(ctx, _held, timeout_s, 'Greifer hält etwas',
                       raise_on_timeout=False)
    if not held:
        _safe_log(ctx, '[WARNUNG] Der Greifer hat innerhalb von '
                       f'{timeout_s:g} s nichts gegriffen.')
    return held


# ------------------------------------------------------------------
# Grasp-split value + claim blocks (Phase 1)
# ------------------------------------------------------------------
# The one-block ``grasp_object`` is decomposed so students compose the pick. A
# ``finde`` VALUE block yields a Greifziel (the selected Detection with refined
# yaw baked in); the motion blocks (handlers/motion.py) consume it; ``mark_done``
# claims its tag for the loop. The detector runs ONCE in ``find_object`` — the
# taught pattern latches the result into a variable and reuses it.
def find_object(ctx, args: dict[str, Any]):
    """„finde <Typ>" — VALUE: the nearest reachable UNCLAIMED instance of the
    chosen type as a Greifziel (a ``Detection`` with ``world_xyz_m`` +
    ``extras['tag_yaw']`` + ``extras['approach_clear_m']`` attached), refining its
    orientation over several frames before returning.

    Returns ``None`` when nothing graspable is currently visible (so the student
    null-checks: „falls Ziel …"). Raises the PRECISE German calibration error
    (not the generic one) when instances ARE visible but their world position is
    unset — mirroring ``grasp_object``'s disambiguation so the student fixes the
    right step. The detector runs ONCE here; latch the result into a variable and
    reuse it across the motion blocks rather than calling „finde" in each."""
    type_name = args.get('object_type')
    if not type_name:
        raise WorkflowError('Kein Objekt ausgewählt.')
    recipe = _recipe_for(_require_catalog(ctx), type_name)
    while True:
        _stop_check(ctx)
        try:
            return _find_once(ctx, type_name, recipe)
        except _WaitAgain:
            continue                        # still in a hand: look again


def _find_once(ctx, type_name, recipe):
    """One look of :func:`find_object`."""
    # Runs the reclaim like every other looking block. „finde" IS legitimately
    # called MID-CARRY (the taught pattern is finde → fahre über → senke →
    # schließe → hebe an → lege ab) and a held object's projected position
    # travels with the gripper — but the guard for that is now ``ctx.carried_tag``
    # inside _reclaim_recycled, which names the held tag exactly, rather than a
    # read-only twin that also stopped „falls sehe ich …" ever recovering.
    detections = _detect_named_unclaimed(ctx, type_name, look=_ask)
    if not detections:
        _note_find_failure(ctx, _nothing_to_grasp_message(ctx, recipe))
        return None
    target = _select_nearest_reachable(ctx, detections)
    if target is None:
        # _select_nearest_reachable returns None for BOTH "calibration incomplete"
        # (world_xyz_m unset) AND "every instance out of reach". Disambiguate so an
        # uncalibrated rig gets the precise calib message instead of a silent None
        # the student would misread as "nothing there".
        if all(d.world_xyz_m is None for d in detections):
            _motion._resolve_target(detections[0], ctx)   # raises the precise calib error
        _watch_tag(ctx, recipe, detections[0])     # in a hand: look again
        # Calibrated but every visible instance is out of reach: SKIP them all
        # (exactly like grasp_object, perception_blocks.py grasp branch) so a
        # „Solange sichtbar" loop's gate drops to 0 and it ends cleanly with
        # „nichts mehr sichtbar — fertig", instead of re-selecting them every pass
        # until the 3-pass stall guard trips with the scary „kein Fortschritt".
        for d in detections:
            _skip_tag(ctx, d.aruco_id)
        # Direction-correct reason (the old text said „näher legen" even for an
        # object that was too NEAR), recorded on the ctx so „fahre über" / „senke
        # auf" / „schließe um" report it instead of „Kein Greifziel".
        reason = _motion.sim_greifbereich_de(ctx, _out_of_reach_reason(
            ctx, recipe.label_de,
            next((d.world_xyz_m for d in detections if d.world_xyz_m is not None),
                 (0.0, 0.0, 0.0))))
        _note_find_failure(ctx, reason)
        try:
            ctx.log(f'[WARNUNG] {reason}')
        except Exception:
            pass
        return None
    tag_yaw = _grasp_yaw(ctx, recipe, target)
    if tag_yaw is None:
        # Orientation unreadable — SKIP this instance (exactly like grasp_object)
        # so a „Solange sichtbar" loop excludes it next pass and makes progress on
        # the rest, instead of re-selecting it every pass until the stall guard
        # trips and ends the whole loop. Returns None so a standalone „finde"
        # null-checks cleanly.
        _skip_tag(ctx, target.aruco_id)
        _note_find_failure(ctx, (
            f'„{recipe.label_de}" erkannt, aber die Ausrichtung konnte nicht '
            'bestimmt werden — bitte den Tag flach und gut sichtbar aufkleben.'))
        try:
            ctx.log(
                f'[WARNUNG] „{recipe.label_de}" erkannt, aber die Ausrichtung '
                'konnte nicht bestimmt werden — wird übersprungen.'
            )
        except Exception:
            pass
        return None
    target.extras['tag_yaw'] = tag_yaw
    target.extras['approach_clear_m'] = float(recipe.approach_clear_m)
    _note_find_failure(ctx, None)   # a real Greifziel — no stale reason survives
    return target


def object_position(ctx, args: dict[str, Any]):
    """„Position von <Ziel>" — VALUE: the Greifziel's base-frame ``{x, y, z}`` so a
    found object's location can drive „lege ab bei". Raises the precise German
    calib error when the position isn't known yet.

    „bewege zu" and „aufnehmen" REFUSE this value (M6, owner decision OQ-1 A,
    ``motion._is_position_von``): it is the object's centre at GRASP height, so
    they would drive the open gripper sideways into the object or grasp it
    blindly without its rotation. This is the only handler that returns the
    {x, y, z} dict shape (pinned by test_greifziel_socket_contract)."""
    ziel = args.get('ziel')
    if ziel is None:
        raise WorkflowError('Kein Greifziel — bitte zuerst „finde …" benutzen.')
    xyz = getattr(ziel, 'world_xyz_m', None)
    if xyz is None:
        _motion._resolve_target(ziel, ctx)   # raises the precise calib error
        raise WorkflowError('Position des Objekts ist unbekannt.')
    x, y, z = xyz
    return {'x': float(x), 'y': float(y), 'z': float(z)}


def grasp_held(ctx, args: dict[str, Any]) -> bool:
    """„Greifer hält etwas?" — VALUE (Boolean): True when the gripper closed on an
    object, False on an empty close. Raises a German error when the joint readback
    is unavailable — no silent False (that would mis-report on every rig without
    follower-joint feedback). Runs under ``motion_lock``
    (``_check_grasp_held_locked``) so a hat-side read can't race a concurrent
    close on the main stack."""
    result = _check_grasp_held_locked(ctx)
    if result is None:
        raise WorkflowError(
            'Greif-Erfolgskontrolle ist nicht verfügbar (keine Gelenkdaten).'
        )
    return bool(result)


def mark_done(ctx, args: dict[str, Any]) -> None:
    """„merke <Ziel> als erledigt" — CLAIM the Greifziel's tag so a
    „Solange <Typ> sichtbar" loop counts it done and makes progress (the split
    grasp path doesn't auto-claim like the one-block ``Greife``)."""
    ziel = args.get('ziel')
    if ziel is None:
        # Recoverable skip (consistent with the split motion blocks) so an
        # unguarded loop body moves on instead of aborting; standalone fails loud.
        # Same reason-promotion as the motion blocks (F4).
        raise _motion._no_greifziel_error(ctx)
    tag_id = getattr(ziel, 'aruco_id', None)
    if tag_id is None:
        raise WorkflowError('Greifziel hat keine Marker-ID.')
    _claim_tag(ctx, tag_id)
