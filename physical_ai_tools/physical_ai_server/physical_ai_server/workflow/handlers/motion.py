#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Motion primitives for the Roboter Studio workflow runtime.

Each handler takes the ``WorkflowContext`` plus the block's args dict.
Args are pre-evaluated by the interpreter — value-block inputs come in
fully resolved (a destination value is already a ``{x, y, z}`` dict, a
detection is the ``Detection`` instance, etc.). Handlers raise
``WorkflowError`` with a German user-facing message on any failure.
"""

from __future__ import annotations

import functools
import logging
import math
import os
import threading
import time
from typing import Any

from physical_ai_server.workflow.path_guard import (
    ZONE_MARGIN_M,
    plan_safe_route,
    point_in_any_zone,
    segment_blocked,
)
from physical_ai_server.workflow.trajectory_builder import (
    build_segment,
    chunked_publish,
)


_logger = logging.getLogger(__name__)


def _safe_float(env_name: str, default: float) -> float:
    """Read a float from ``os.environ[env_name]`` at import time, falling
    back to ``default`` (with a logged English [WARNUNG]) on a malformed
    value instead of raising ``ValueError``.

    A non-numeric operator override (e.g. ``EDUBOTICS_GRASP_CLEARANCE_M=12mm``
    or an empty string) used to raise at module import — which cascades up
    through ``handlers/__init__.py`` (it imports this module to build the
    dispatch tables) and takes the WHOLE Roboter Studio dispatch down with an
    opaque traceback the student can't act on. Degrade to the tuned default
    and log loudly so the misconfiguration is visible without bricking the
    runtime."""
    raw = os.environ.get(env_name)
    if raw is None:
        return default
    if not raw.strip():
        # Empty/whitespace-only counts as UNSET, silently: docker-compose
        # forwards optional knobs as `${VAR:-}` (EMPTY default), so every
        # un-tuned rig delivers '' — warning about that would spam the log on
        # every boot. Only a genuinely malformed value warns below.
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        _logger.warning(
            '[WARNUNG] %s=%r is not a number — falling back to %s.',
            env_name, raw, default,
        )
        return default


HOME_JOINTS_RAD = [0.0, -math.pi / 2, math.pi / 2, 0.0, 0.0]
DEFAULT_APPROACH_HEIGHT_M = 0.06
GRIPPER_OPEN_RAD = 0.8
GRIPPER_CLOSED_RAD = -0.5

# Generic grasp (object-agnostic): the gripper descends to the run's table
# height (z_table: the fixture contract's, spec 40 S5) PLUS this conservative
# clearance, so the fingertips straddle the lower part of a low-profile object
# instead of driving into the table. Tuned on the rig (env-overridable).
GRASP_CLEARANCE_M = _safe_float('EDUBOTICS_GRASP_CLEARANCE_M', 0.012)
# Release height ABOVE the destination surface for `drop_at`. Deliberately much
# higher than the grasp clearance so the held object is dropped from a safe
# height that clears a low container/bucket rim, instead of pressing the gripper
# down to ~table level (which collides with anything standing at the target).
# Tune via EDUBOTICS_DROP_HEIGHT_M (metres above the surface). NOTE: a higher
# release shrinks the reachable XY radius slightly, so pin the drop spot a bit
# closer to the base if a high drop reports "außerhalb des Arbeitsbereichs".
DROP_HEIGHT_M = _safe_float('EDUBOTICS_DROP_HEIGHT_M', 0.05)
# Tool roll (j5) jaw constant. The OMX-F gripper's jaws separate along the
# end-effector Y axis (URDF: both fingers pivot about EE-Z, offset along EE-Y),
# whose base azimuth is π/2 + joint1 − joint5 — so the geometrically-correct
# top-down jaw constant is 90°, NOT 0° (0° would pinch the perpendicular axis).
# This is the additive const in the live named-object grasp roll
# (joint5 = base_yaw − tag_yaw + GRASP_ROLL) AND the fixed roll the legacy
# pickup/drop_at/move_to use. Default 90°, env-overridable, rig-validated by the
# P0 jaw-check (which may trim a few degrees — the finger pads are not perfectly
# symmetric about EE-Y).
GRASP_ROLL_RAD = math.radians(_safe_float('EDUBOTICS_GRASP_ROLL_DEG', 90.0))
# Workspace floor: never command the end-effector below the table plane.
WORKSPACE_FLOOR_MARGIN_M = 0.01

# Grasp-success check (#2): after the gripper closes, read the achieved gripper
# angle (follower joint index 5). A held object stops the jaws partway open; an
# empty close reaches ≈ the commanded close angle. The HELD/MISS threshold is
# PER-OBJECT: commanded close + GRASP_HELD_MARGIN_RAD (see _held_threshold_rad)
# — a single global threshold silently broke miss-detection for any object whose
# tuned gripper_close_rad sat ABOVE it (an empty close never crossed it, so a
# miss read as "held"). The margin 0.15 makes the shipped cube's derived
# threshold (−0.5 + 0.15 = −0.35) byte-identical to the previously rig-validated
# global value. Setting EDUBOTICS_GRASP_HELD_MAX_RAD to a NUMBER restores the
# fixed global threshold everywhere (operator rollback / rig tuning). Compose
# forwards the env with an EMPTY default on purpose (`${…:-}`): empty/whitespace
# counts as UNSET so the per-object threshold is live on every un-tuned rig — a
# baked compose default would silently disable the per-object path fleet-wide
# (the v2.12.x dead-code scar; see _grasp_held_env_override_set).
# GRASP_RETRY re-tries the whole detect→select→grasp that many times before the
# instance is skipped; GRASP_SETTLE_S lets the servo settle before the readback.
# Rig-tunable; env-forwarding-guard: all three envs are forwarded in
# robotis_ai_setup/docker/docker-compose.yml.
GRASP_HELD_MAX_RAD = _safe_float('EDUBOTICS_GRASP_HELD_MAX_RAD', -0.35)


def _grasp_held_env_override_set() -> bool:
    """True when the operator EXPLICITLY set ``EDUBOTICS_GRASP_HELD_MAX_RAD`` to
    a non-empty value (rig override / one-variable rollback to the fixed global
    threshold). Empty/whitespace counts as UNSET — compose always FORWARDS the
    env (`${EDUBOTICS_GRASP_HELD_MAX_RAD:-}` → '' on an un-tuned rig), so bare
    presence is meaningless (`is not None` shipped the per-object threshold as
    dead code). The override VALUE itself is parsed once at import into
    ``GRASP_HELD_MAX_RAD``; only this set/unset check is call-time, so tests can
    exercise both branches with a plain env monkeypatch instead of poking a
    module-level sentinel."""
    return os.environ.get('EDUBOTICS_GRASP_HELD_MAX_RAD', '').strip() != ''
# Plain constant (NOT env-tunable — an env name would need compose forwarding;
# tune per-rig via EDUBOTICS_GRASP_HELD_MAX_RAD instead). An object must stop
# the jaws at least this far ABOVE its commanded close to count as held, so
# catalog guidance is: command gripper_close_rad at least ~0.15 rad deeper than
# the angle where the jaws meet the body.
GRASP_HELD_MARGIN_RAD = 0.15
# Second half of the HELD test: how far the jaws must have MOVED away from the
# open command, as a fraction of the open→close travel. The close is the one
# commanded this run, else (owner decision Q10) the arm's own closed angle — so
# an OPEN gripper never reads „hält", whether or not a close was commanded.
#
# ``check_grasp_held`` was position-only and one-sided — ``gripper > threshold``
# — and an OPEN gripper is above that threshold by construction. So a close that
# never executed at all (a dropped trajectory, a halted arm, a servo fault) read
# as HELD. Measured 2026-09-07 with the follower gripper PINNED at its open
# angle: „Greife" returned OK, printed „„Würfel" gegriffen." and CLAIMED the
# tag, so a „Solange sichtbar" loop marked the object
# done and moved on having touched nothing. The genuine-miss path is correct by
# contrast (retry → skip, never claimed), which is what made this invisible.
#
# Requiring 5 % of the travel is deliberately tiny. Derived from the tree's own
# constants — ``gripper_open_rad``, the shipped catalog's
# ``gripper_close_rad``, and each profile's ``sim_held_block_offset_rad`` /
# ``sim_held_floor_rad``, which are DEFINED as where the jaws stop on a held
# 30 mm cube (``sim_arm._blocked_gripper``: max(floor, commanded + offset), and
# the OMX takes the module defaults 0.25 / −0.10):
#
#   profile     open   close  blocked   ‖open−blocked‖   5 % bar   ratio
#   omx_full    0.80   −0.50   −0.10        0.90          0.0650   13.8×
#   v1_studio   0.90    0.05    0.20        0.70          0.0425   16.5×
#
# i.e. 14–17× the bar on every arm. (The bar's basis is the open→close TRAVEL,
# a different quantity from ‖open−blocked‖, and the OMX figure includes the held
# FLOOR that clamps it.)
#
# It only ever converts True → False, and only for a reading that is
# still essentially AT the open command. DISCLOSED TRADE-OFF: an object nearly as
# wide as the maximum jaw gap blocks the jaws next to the open angle and would
# read as a MISS; the shipped 30 mm cube is nowhere near that.
#
# ONE-VARIABLE ROLLBACK: ``EDUBOTICS_GRASP_HELD_MIN_TRAVEL_FRAC=0`` disables the
# second half entirely, restoring the position-only test. env-forwarding-guard:
# forwarded in robotis_ai_setup/docker/docker-compose.yml + docker-compose.opi.yml.
GRASP_HELD_MIN_TRAVEL_FRAC = max(
    0.0, _safe_float('EDUBOTICS_GRASP_HELD_MIN_TRAVEL_FRAC', 0.05))
GRASP_RETRY = max(0, int(_safe_float('EDUBOTICS_GRASP_RETRY', 1.0)))

# ── the settle is a SLEEP HELD UNDER ctx.motion_lock, so it is bounded ───────
# ``check_grasp_held`` waits this long for the servo to reach its blocked angle
# before reading it back, and EVERY caller of it holds ``ctx.motion_lock``
# (``grasp_object`` takes it around the whole detect→grasp;
# ``perception_blocks._check_grasp_held_locked`` takes it for the read). So the
# value is not just a delay — it is how long one thread owns the arm.
#
# It used to be an unclamped ``_safe_float`` landing in a raw
# ``time.sleep(GRASP_SETTLE_S)`` with no stop poll, which made
# ``EDUBOTICS_GRASP_SETTLE_S`` the one env knob that could deterministically
# park a thread past ``stop()``'s joins (5.0 s main / 2.0 s hat) — the producer
# ``workflow_manager.start``'s zombie-guard comment ranks FIRST. Measured
# 2026-09-08 with the value at 10: Stop answered after 9.79 s (against 0.00 s
# now), the thread outlived both joins, and the run's own „Vorheriger Workflow
# läuft noch" guard then refused the next start. Two other values were plain
# crashes rather than parks: ``inf`` reached ``time.sleep(inf)`` →
# ``OverflowError`` → the run's catch-all („Interner Fehler …" + a traceback in
# the student's Protokoll, Rule §1), and a negative value silently disabled the
# settle.
#
# Both halves are needed and neither substitutes for the other: SLICING makes
# Stop prompt, the CEILING bounds how long the arm is owned while the run is
# NOT stopping (a 10 s settle inside ``grasp_object`` starves the main stack —
# RS-27's class, from a different producer). Since the motion lock lost its
# bound, this ceiling is one of the things that KEEPS every holder bounded, so
# it is load-bearing for the lock policy and not merely a courtesy.
#
# The ceiling is a plain constant, not an env var, for the reason
# ``interpreter.WAIT_UNTIL_MAX_SECONDS`` already documents: a new EDUBOTICS_*
# name has to be threaded through every compose file to satisfy
# env-forwarding-guard. 2.0 s is 6.7× the shipped default and under both joins;
# a servo that has not stopped moving in 2 s is not settling.
GRASP_SETTLE_MAX_S = 2.0


def _clamped_settle_s(raw: float) -> float:
    """Fold ``EDUBOTICS_GRASP_SETTLE_S`` into [0, GRASP_SETTLE_MAX_S].

    NaN → 0.0 (``max`` returns the first arg when the comparison is False),
    ``inf`` → the ceiling, negative → 0.0. Kept a named function so the shipped
    value AND the folding can each be pinned by a test that can fail."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0
    return min(GRASP_SETTLE_MAX_S, max(0.0, value))


GRASP_SETTLE_S = _clamped_settle_s(
    _safe_float('EDUBOTICS_GRASP_SETTLE_S', 0.3))

# ── Rule §2: how hard the OBJECT-AGNOSTIC „aufnehmen" squeezes ───────────────
# `pickup` grasps at a teacher-pinned coordinate and has NO catalog entry to
# consult, so it commanded ``gripper_closed_rad`` — the arm's HARDWARE-closed
# angle. On the OMX that is the right number by coincidence: its closed value
# (−0.5) IS what the shipped catalog commands for the 30 mm cube, and the cube
# blocks the jaws at ≈−0.35, i.e. 0.15 rad of bounded position error against the
# Dynamixel current limit. On the Feetech arm the same constant means something
# different — through the real profiles + the real catalogs:
#
#   profile       band [closed, open]   catalog close   pickup commanded
#   omx_full        [−0.50,  0.80]         −0.50            −0.50   (no-op)
#   v1_studio       [ 0.00,  0.90]          0.05             0.00   (0.05 deeper)
#
# On the V1 that is a claw closing into a 30 mm cube that is already blocking it
# at ≈0.20 rad — a stall at ``Max_Torque`` sustained through the close, the
# lift, the whole carry AND the descend, because ``_execute_pickup`` also records the commanded close as
# ``ctx.last_commanded_close_rad``, which ``drop_at`` then reuses as the CARRY
# close. It is EXACTLY the stall ``drop_at``'s own ``_carry_close`` comment says
# it fixed for the named-object path; the generic path was left on it.
#
# The fix is a per-profile GENERIC close: the angle this arm should command for
# an object of unknown size. It is a profile CONSTANT, deliberately not a
# runtime catalog lookup (`pickup` must keep working with no catalog at all).
# ``None``/absent → ``gripper_closed_rad``, so the OMX and every profile-less
# ctx are byte-identical.
#
# DISCLOSED TRADE-OFF: a generic close that is not the hardware limit cannot
# grip an object THINNER than the jaw gap at that angle. For a catalogued object use „Greife <Typ>" or the
# split blocks, which command the recipe's own close. The physical backstop
# either way is the servo current limit.
#
# WHAT IT ACTUALLY MOVES — narrower than "the generic close for the whole rig",
# which is what this said and which is not true of the block a student would
# name first. `pickup_close_rad` is read by `_pickup_close`, and `_pickup_close`
# has exactly TWO callers: „aufnehmen" (`_execute_pickup`) and
# `close_on_object`'s FALLBACK for a missing/malformed/out-of-band catalog
# angle. „schließe Greifer" (`close_gripper`) commands `_gripper_closed(ctx)`
# unconditionally and writes THAT into `ctx.last_commanded_close_rad`, so a rig
# opted into the bounded squeeze gets a bounded „aufnehmen" and an unchanged
# full-stall „schließe Greifer" — deliberate (an explicit „schließe Greifer" is
# a command, not a guess about an object) but easy to read the other way.
#
# ONE-VARIABLE ROLLBACK: ``EDUBOTICS_PICKUP_CLOSE_RAD`` pins that generic close
# for the whole rig. A rig runs exactly one profile, so setting it to that
# profile's ``gripper_closed_rad`` (0 on the V1 — the only arm whose behaviour
# changes at all) restores the previous full close exactly. Empty /
# whitespace counts as UNSET, because compose forwards it as `${…:-}` (the
# EDUBOTICS_GRASP_HELD_MAX_RAD scar). env-forwarding-guard: forwarded in
# robotis_ai_setup/docker/docker-compose.yml + docker-compose.opi.yml.
#
# A value OUTSIDE the running profile's band is USED, and the operator is told
# once per run — see `_warn_gripper_knob_out_of_band` for why clamping would be
# the wrong answer on this pair of knobs.
PICKUP_CLOSE_RAD = _safe_float('EDUBOTICS_PICKUP_CLOSE_RAD', float('nan'))


def _pickup_close_env_override_set() -> bool:
    """True when the operator EXPLICITLY set ``EDUBOTICS_PICKUP_CLOSE_RAD``.
    Empty/whitespace is UNSET (compose always forwards the name)."""
    return os.environ.get('EDUBOTICS_PICKUP_CLOSE_RAD', '').strip() != ''


def _profile_for_ctx(ctx):
    """The :class:`~physical_ai_server.robot_profiles.ArmProfile` this ctx is
    running, resolved from the SOLVER's ``backend`` string, or ``None``.

    ``WorkflowContext`` stamps individual geometry fields, not the profile
    object, so a handler that needs a profile value the ctx does not carry has
    to identify the arm some other way. ``arm_geometry.resolve_geometry`` set
    the precedent — it keys its link-box table on exactly this ``backend``
    string — and going back to the REGISTRY (rather than copying the value into
    a private table here) is what keeps ``robot_profiles`` the single source of
    truth. Both OMX profiles share ``ik_backend='omx'`` and every gripper value,
    so the first match is unambiguous for this purpose.

    Never raises: no solver, a solver whose ``backend`` throws, or an id the
    registry does not know all resolve to ``None`` — the caller then uses its
    own OMX-constant fallback, i.e. today's behaviour."""
    ik = getattr(ctx, 'ik', None)
    if ik is None:
        return None
    try:
        backend = str(getattr(ik, 'backend', '') or '').strip()
    except Exception:  # noqa: BLE001 — identity lookup must never raise
        return None
    if not backend:
        return None
    try:
        from physical_ai_server import robot_profiles as _rp
    except Exception:  # noqa: BLE001 — deps-free test stubs may not have it
        return None
    for profile in _rp.ROBOT_PROFILES.values():
        try:
            suffix = str(getattr(profile, 'ik_backend', '') or '')
        except Exception:  # noqa: BLE001
            continue
        expected = 'closed-form' if suffix == 'omx' else f'closed-form-{suffix}'
        if expected == backend:
            return profile
    return None


def _pickup_close(ctx) -> float:
    """Gripper close angle for the OBJECT-AGNOSTIC „aufnehmen" block.

    Operator override → ``ctx.pickup_close_rad`` (the seam a future
    ``WorkflowContext`` field fills) → the resolved profile's
    ``pickup_close_rad`` → ``gripper_closed_rad``. See the ``PICKUP_CLOSE_RAD``
    block comment for the measurement and the rollback. Never returns a
    non-finite value."""
    if _pickup_close_env_override_set() and math.isfinite(PICKUP_CLOSE_RAD):
        _warn_gripper_knob_out_of_band(
            ctx, 'EDUBOTICS_PICKUP_CLOSE_RAD', PICKUP_CLOSE_RAD,
            'Der eingestellte Greif-Winkel')
        return PICKUP_CLOSE_RAD
    val = getattr(ctx, 'pickup_close_rad', None)
    if val is None:
        profile = _profile_for_ctx(ctx)
        val = getattr(profile, 'pickup_close_rad', None) if profile else None
    if val is not None:
        try:
            val = float(val)
        except (TypeError, ValueError):
            val = None
        if val is not None and math.isfinite(val):
            return val
    return _gripper_closed(ctx)

DEFAULT_HOME_DURATION_S = 3.0
DEFAULT_MOVE_DURATION_S = 2.5
DEFAULT_GRIPPER_DURATION_S = 0.5
DEFAULT_APPROACH_DURATION_S = 1.5
DEFAULT_GRASP_DURATION_S = 1.0

# ── Phase-2 Tempo (global run-bar speed multiplier + optional per-move) ───────
# Tempo is a Roboter-Studio *teaching* speed knob on the workflow runtime — a
# multiplier on every motion DURATION. Rule §2: it is NOT an inference safety
# envelope. It runs ONLY on the workflow runtime, never reshapes a
# recorded/replayed action, and is invisible to the inference path. >1 = faster
# (shorter duration; the build_segment velocity floor still protects a too-fast
# move), <1 = slower (longer duration; capped below the controller goal_time).
# Plain module constants (NOT env vars — a new EDUBOTICS_* knob would need a
# docker-compose forward per the env-forwarding-guard); tests monkeypatch them.
_TEMPO_MIN = 0.5   # „langsam" — half speed (clamp floor)
_TEMPO_MAX = 2.0   # „schnell" — double speed (clamp ceiling)
# Cap on a tempo-slowed (or velocity-floored) SEGMENT duration. A slow tempo
# LENGTHENS a move; this bounds the per-segment duration so a slowed move stays in
# a sane range (the longest default move, HOME at 3.0 s, would otherwise be 6.0 s
# at _TEMPO_MIN). NOTE: the goal_time comparison is MOOT — chunked_publish splits
# every trajectory into <= 1 s chunks, each published with its own
# time_from_start restarted per chunk, so the controller never sees a single
# > goal_time (5.0 s) segment regardless of this cap; it stays purely a
# teaching-speed sanity bound. The build_segment velocity floor independently
# maxes a segment at ~4.1 s for the worst ~2π joint swing.
_MAX_STRETCHED_DURATION_S = 4.5

# Per-move „mit Tempo" dropdown values → speed multiplier. The default option
# value 'global' (and any absent/unknown value) → None = use the workflow-global
# ctx.tempo. Strictly additive: a transit block authored before this field
# carries no `geschwindigkeit`, so every existing saved workflow keeps the global
# tempo. Values mirror the run-bar control + the cloud validator window.
_MOVE_TEMPO_PRESETS = {
    'langsam': _TEMPO_MIN,
    'normal': 1.0,
    'schnell': _TEMPO_MAX,
}


# True iff EDUBOTICS_OBSERVE_POSE was set to a well-formed numeric list (of ANY
# length). Pre-declared so _observe_joints can read it even when the env is unset
# (the parse runs at import and only flips it on a well-formed value).
_OBSERVE_POSE_FROM_ENV = False


def _parse_observe_pose() -> list[float]:
    """Observation pose ("Beobachtungspose") — the arm joints (rad) the
    named-object loop retreats to between passes so the arm is out of the scene
    camera's view and doesn't occlude the remaining objects during re-detection.
    ``EDUBOTICS_OBSERVE_POSE`` = comma-separated joint radians; default HOME.

    Parsed at module IMPORT, where the arm-joint count is unknown (no ctx). The
    VALUE is validated here (a non-numeric env warns + falls back); the per-profile
    LENGTH check is deferred to :func:`_observe_joints`, which knows ``_n(ctx)``."""
    global _OBSERVE_POSE_FROM_ENV
    raw = os.environ.get('EDUBOTICS_OBSERVE_POSE')
    if not raw:
        return list(HOME_JOINTS_RAD)
    try:
        vals = [float(v) for v in raw.split(',')]
    except (TypeError, ValueError):
        _logger.warning(
            '[WARNUNG] EDUBOTICS_OBSERVE_POSE=%r enthält keine kommagetrennten '
            'Zahlen — HOME wird verwendet.', raw)
        return list(HOME_JOINTS_RAD)
    _OBSERVE_POSE_FROM_ENV = True
    return vals


OBSERVE_POSE_JOINTS = _parse_observe_pose()
# Latch so the per-profile length-mismatch warning fires at most once per process.
_OBSERVE_POSE_WARNED = False


# ── ArmProfile ctx accessors (§16.4 slice 2b) ────────────────────────────────
# Every handler reads the arm's DOF/pose/gripper geometry through these instead
# of the OMX module constants. A ctx that carries no profile fields (every
# existing caller, every test SimpleNamespace) gets EXACTLY the old constants —
# OMX behaviour is bit-identical by construction. The node/workflow_manager
# stamp the fields from the resolved ArmProfile (PR 4).

def _n(ctx) -> int:
    """Arm-joint count (gripper index == n; full vector width == n + 1)."""
    try:
        n = int(getattr(ctx, 'num_arm_joints', None) or 0)
    except (TypeError, ValueError):
        n = 0
    return n if n > 0 else 5


def _roll_idx(ctx) -> int:
    """Index of the tool-roll joint (OMX and V1 joint5 → 4). Defaults to the
    LAST arm joint — true for every shipped geometry."""
    idx = getattr(ctx, 'roll_joint_index', None)
    if idx is None:
        return _n(ctx) - 1
    try:
        return int(idx)
    except (TypeError, ValueError):
        return _n(ctx) - 1


def _roll_arg(ctx, joints) -> float:
    """The ``roll=`` value that reproduces ``joints``' CURRENT wrist angle.

    NEVER pass ``joints[_roll_idx(ctx)]`` into ``roll=`` directly. The roll
    argument and the roll JOINT are the same number on the OMX
    (``theta5 = roll``) but NOT on the V1 (``q5 = fold(wrap(−roll))``), so the
    shortcut would mirror the V1 wrist on every Cartesian move. The solver owns the conversion; this is just the
    profile-tolerant lookup, falling back to the old behaviour only for a
    solver/test-double that predates the method (OMX-identical there)."""
    idx = _roll_idx(ctx)
    ik = getattr(ctx, 'ik', None)
    convert = getattr(ik, 'roll_from_joints', None)
    if convert is not None:
        value = convert(joints)
        if value is not None:
            return float(value)
    return float(joints[idx])


def _home_joints(ctx) -> list[float]:
    """The profile HOME arm pose (length ``_n(ctx)``); OMX constant fallback."""
    pose = getattr(ctx, 'home_joints_rad', None)
    if pose is not None and len(pose) == _n(ctx):
        return [float(v) for v in pose]
    return list(HOME_JOINTS_RAD)


def _observe_joints(ctx) -> list[float]:
    """Observation pose. A profile-supplied pose wins; else the import-time
    ``EDUBOTICS_OBSERVE_POSE`` parse when its length matches this profile's
    arm-joint count; else HOME. A set-but-wrong-length env warns ONCE (German,
    with the expected count) instead of being silently ignored on an n≠5 rig."""
    pose = getattr(ctx, 'observe_pose_joints', None)
    if pose is not None and len(pose) == _n(ctx):
        return [float(v) for v in pose]
    if _OBSERVE_POSE_FROM_ENV:
        if len(OBSERVE_POSE_JOINTS) == _n(ctx):
            return list(OBSERVE_POSE_JOINTS)
        global _OBSERVE_POSE_WARNED
        if not _OBSERVE_POSE_WARNED:
            _OBSERVE_POSE_WARNED = True
            _logger.warning(
                '[WARNUNG] EDUBOTICS_OBSERVE_POSE hat %d Werte, benötigt werden '
                '%d — HOME wird verwendet.', len(OBSERVE_POSE_JOINTS), _n(ctx))
    return _home_joints(ctx)


def _gripper_open(ctx) -> float:
    val = getattr(ctx, 'gripper_open_rad', None)
    if val is None:
        return GRIPPER_OPEN_RAD
    try:
        val = float(val)
    except (TypeError, ValueError):
        return GRIPPER_OPEN_RAD
    return val if math.isfinite(val) else GRIPPER_OPEN_RAD


def _gripper_closed(ctx) -> float:
    val = getattr(ctx, 'gripper_closed_rad', None)
    if val is None:
        return GRIPPER_CLOSED_RAD
    try:
        val = float(val)
    except (TypeError, ValueError):
        return GRIPPER_CLOSED_RAD
    return val if math.isfinite(val) else GRIPPER_CLOSED_RAD


def _grasp_held_margin(ctx) -> float:
    """Per-profile grasp-held margin (rad above the commanded close that a
    blocked jaw must read to count as HELD). OMX 0.15; V1 0.10."""
    val = getattr(ctx, 'grasp_held_margin_rad', None)
    if val is None:
        return GRASP_HELD_MARGIN_RAD
    try:
        val = float(val)
    except (TypeError, ValueError):
        return GRASP_HELD_MARGIN_RAD
    return val if (math.isfinite(val) and val > 0.0) else GRASP_HELD_MARGIN_RAD


def _grasp_held_max(ctx) -> float:
    """The FALLBACK held/miss threshold for a run in which no gripper close has
    been commanded yet — the profile-aware replacement for the bare module
    constant ``GRASP_HELD_MAX_RAD``.

    ``GRASP_HELD_MAX_RAD`` (−0.35) is an OMX-BAND number: it is exactly
    ``gripper_closed_rad + GRASP_HELD_MARGIN_RAD`` = −0.5 + 0.15 for that arm.
    Reused verbatim on a gripper whose band does not contain it, it decides
    nothing:

        omx_full     band [−0.50, 0.80]  OPEN → True   CLOSED-EMPTY → False  ✓
        v1_studio    band [ 0.00, 0.90]  OPEN → True   CLOSED-EMPTY → TRUE   ✗

    i.e. on the Feetech arm every readable gripper angle sits above −0.35, so
    „Greifer hält etwas?" and „warte bis Greifer hält" would be CONSTANT TRUE —
    an empty full close read as a successful grasp, on a profile whose ONLY
    capability is Roboter Studio.

    Resolution order — TWO rungs, not three:

    1. an explicit ``EDUBOTICS_GRASP_HELD_MAX_RAD`` (the operator rollback /
       fixed global threshold) still wins everywhere — checked by the caller;
    2. DERIVED from fields the ctx already carries:
       ``gripper_closed_rad + grasp_held_margin_rad`` — the same rule the
       per-object threshold uses for a full close. On the OMX that is
       −0.5 + 0.15 = −0.35 EXACTLY, so its behaviour is byte-identical; on the
       V1 it is 0.00 + 0.10 = 0.10, inside its band, which is what makes an
       empty close read as a MISS.

    There is deliberately no rung between them reading a
    ``ctx.grasp_held_max_rad``: ``WorkflowContext`` has no such field and
    ``workflow_manager.start()`` never stamps one, so such a lookup would read
    as coverage of a path that does not run.

    A ctx with no profile fields at all (every non-Roboter-Studio path, every
    plain test double) still lands on the OMX constants and therefore on −0.35.
    """
    closed = getattr(ctx, 'gripper_closed_rad', None)
    if closed is None:
        # No profile geometry on this ctx → the historical OMX constant.
        return GRASP_HELD_MAX_RAD
    return _gripper_closed(ctx) + _grasp_held_margin(ctx)


# Rule §2 surface, and the answer is WARN, never CLAMP.
#
# `EDUBOTICS_PICKUP_CLOSE_RAD` and `EDUBOTICS_GRASP_HELD_MAX_RAD` are both
# operator knobs that reach the published trajectory's gripper column / the
# HELD decision, and both were guarded by `math.isfinite` alone. Measured:
# `EDUBOTICS_PICKUP_CLOSE_RAD=5.0` on a V1 (band 0.00..0.90) commands 5.0,
# and `=-9.0` commands −9.0; the shipped `GRASP_HELD_MAX_RAD` default of −0.35
# sits BELOW the whole Feetech band, so with the env set „Greifer hält etwas?"
# answers TRUE for every readable angle.
#
# CLAMPING IS THE WRONG ANSWER HERE and this comment exists so nobody "fixes" it
# into one. `EDUBOTICS_GRASP_HELD_MAX_RAD` EXISTS to restore an out-of-band
# constant as the documented one-variable rollback (CLAUDE.md: "Setting … to a
# NUMBER restores the fixed global threshold everywhere"); clamping it into the
# band would silently disable the very rollback it is, and refusing it would
# too. So the value is used verbatim and the operator is TOLD, once per run.
#
# This is deliberately NOT `close_on_object`'s treatment of a CATALOG value: a
# catalog number has a documented fallback (the generic close) and no rollback
# meaning, so there the out-of-band branch warns AND falls back. Same warning
# shape, different second half, because the two values mean different things.
_GRIPPER_KNOB_OUT_OF_BAND_DE = (
    '[WARNUNG] {was} ({env} = {value:.2f}) liegt außerhalb des '
    'Greifer-Bereichs dieses Roboters ({lo:.2f} bis {hi:.2f}). {folge}'
    'Der Wert wird trotzdem benutzt — das Programm läuft normal weiter.'
)


def _warn_gripper_knob_out_of_band(ctx, env: str, value: float, was: str,
                                   folge: str = '') -> None:
    """Emit ONE German ``[WARNUNG]`` per run when an operator gripper knob sits
    outside the running profile's physical band. Never changes the value."""
    if not math.isfinite(value):
        return
    lo = min(_gripper_closed(ctx), _gripper_open(ctx))
    hi = max(_gripper_closed(ctx), _gripper_open(ctx))
    if lo <= value <= hi:
        return
    # Once per run: a „Solange sichtbar" loop asks for the close and the HELD
    # threshold on every pass, and a warning repeated forty times reads as forty
    # faults. `_output_rate_state` sets the precedent for un-locked per-run
    # bookkeeping on the ctx; a lost race here costs one duplicate line.
    seen = getattr(ctx, 'gripper_knob_warned', None)
    if seen is not None:
        if env in seen:
            return
        seen.add(env)
    log = getattr(ctx, 'log', None)
    if callable(log):
        log(_GRIPPER_KNOB_OUT_OF_BAND_DE.format(
            was=was, env=env, value=value, lo=lo, hi=hi, folge=folge))


def _velocity_limit(ctx) -> float:
    """Per-profile joint velocity limit for ``build_segment``'s floor (OMX 4.8,
    V1 4.72)."""
    from physical_ai_server.workflow.trajectory_builder import (
        JOINT_VELOCITY_LIMIT_RAD_S,
    )
    val = getattr(ctx, 'velocity_limit_rad_s', None)
    if val is None:
        return JOINT_VELOCITY_LIMIT_RAD_S
    try:
        val = float(val)
    except (TypeError, ValueError):
        return JOINT_VELOCITY_LIMIT_RAD_S
    return val if (math.isfinite(val) and val > 0.0) else JOINT_VELOCITY_LIMIT_RAD_S


def tool_tip_rise_m(ik, q_full, num_arm_joints: int) -> float:
    """How far the tool's LOWEST point sits ABOVE the modelled TCP for the gripper
    angle carried in ``q_full[num_arm_joints]`` — 0.0 on every arm whose solver
    does not model it (OMX: parallel jaws, constant tip height). May be
    slightly NEGATIVE (the V1's tips dip before they rise), which only makes a
    floor check stricter.

    For a floor check on a RECORDED or hand-guided pose only: on a rotating claw
    (V1) the TCP is the CLOSED fingertip, and an open claw's tips ride up, so a
    take in which the OPEN claw touched the table read as below it and was
    refused („Die Aufnahme führt unter die Tischebene"). Never raises; any
    failure answers 0.0, i.e. the old, stricter check."""
    fn = getattr(ik, 'tool_tip_rise_m', None)
    if not callable(fn):
        return 0.0
    try:
        n = int(num_arm_joints)
        if len(q_full) <= n:
            return 0.0
        rise = float(fn(float(q_full[n])))
    except Exception:  # noqa: BLE001
        return 0.0
    # Bounded both ways: a solver bug must never turn this into a large credit
    # (a floor bypass) nor a large penalty (every take refused).
    if not math.isfinite(rise):
        return 0.0
    return max(-0.005, min(0.06, rise))


def tool_tip_rise_world_z_m(ik, q_full, num_arm_joints: int, rot) -> float:
    """The WORLD-z share of :func:`tool_tip_rise_m` at the tool orientation
    ``rot`` (the ``fk`` rotation of the same arm joints): the tip is set back
    ALONG the tool's world approach axis (``rot @ ik.approach_axis_local``),
    the very point ``home_planner.pose_floor_clearance`` judges, so a claw
    tilted by θ is credited ``rise · cos θ`` and never the whole rise straight
    up (a tool pointing up is credited a negative share of a positive rise:
    stricter; in the dip band near 0.1 rad, where the rise is negative, a
    tilted or upturned tool is penalised less than one pointing straight down,
    by at most about 0.9 mm, the true geometry of the judged point).

    For the replay floor checks, which judge the TCP's z: crediting the full
    rise vertically let a tilted, hand-opened claw pass with its blades and
    housing tens of millimetres under the table. 0.0 on every arm that models
    no rise (OMX) without reading ``rot``; any failure answers 0.0, the
    uncredited check. Never raises."""
    rise = tool_tip_rise_m(ik, q_full, num_arm_joints)
    if rise == 0.0:
        return 0.0
    try:
        local = [float(v) for v in ik.approach_axis_local]
        norm = math.sqrt(sum(v * v for v in local))
        down = -sum(float(r) * v for r, v in zip(rot[2], local)) / norm
    except Exception:  # noqa: BLE001
        return 0.0
    if not math.isfinite(down):
        return 0.0
    return rise * max(-1.0, min(1.0, down))


class WorkflowError(Exception):
    """Raised by handlers with a German message ready for the editor's
    log strip and toast."""


class GraspSkip(WorkflowError):
    """A per-instance, RECOVERABLE grasp failure: the selected object can't be
    grasped right now — it vanished between detect and grasp, every visible
    instance is out of reach, or its orientation couldn't be read — but OTHER
    instances may be fine. ``grasp_object`` marks the offending tag(s) SKIPPED
    before raising this, so the „Solange <Typ> sichtbar" loop can swallow it and
    make progress on the rest. A standalone „greife" lets it propagate (it IS a
    WorkflowError) and fails loud with the German message. Distinct from a hard
    ``WorkflowError`` (missing calibration, stopped) which MUST abort the loop —
    the loop catches ONLY ``GraspSkip``, never the base class.

    THE CONTRACT — classify by CAUSE, never by caller: ``GraspSkip`` is for a
    cause THE WORLD can fix (nothing of this type visible, out of reach, tag
    orientation unreadable, no room to approach from above, not held after the
    retries). A cause the PROGRAM has to fix — a socket the student wired to the
    wrong kind of value, or left empty with nothing to explain why — is a base
    ``WorkflowError``, because no further loop pass and no hat re-fire can make
    it succeed: swallowing it repeats the same wrong motion until a cap trips
    and still reports the run finished."""


# The dataclass default for ctx.last_full_joints (workflow_manager seeds the
# real follower pose over it at start, best-effort). All-exactly-zero is never
# a real arm pose — HOME alone is [0, -π/2, π/2, 0, 0, …] — so an unchanged
# all-zero vector means the synchronous seed never ran (no follower joints had
# arrived / the joint source was unavailable). Commanding a motion FROM this
# fake zero pose makes the first waypoint ≈ [0]*6, yanking j2/j3 toward 0
# before the arm starts tracking — a lurch. We fail loud instead.
_UNSEEDED_POSE_TOL_RAD = 1e-6


def _require_seeded_start_pose(ctx) -> None:
    """Raise a German error if ``ctx.last_full_joints`` is still the unseeded
    all-zero sentinel, so the first move never commands from a fake pose."""
    pose = getattr(ctx, 'last_full_joints', None)
    if not pose:
        raise WorkflowError(
            'Aktuelle Armstellung ist noch nicht bekannt — bitte kurz warten, '
            'bis der Roboter verbunden ist, und erneut starten.'
        )
    if all(abs(float(v)) <= _UNSEEDED_POSE_TOL_RAD for v in pose):
        raise WorkflowError(
            'Aktuelle Armstellung ist noch nicht bekannt — bitte kurz warten, '
            'bis der Roboter verbunden ist, und erneut starten.'
        )


def _resolve_tempo(ctx, tempo: float | None) -> float:
    """Resolve the effective speed multiplier for one motion.

    Uses the per-move override ``tempo`` when given, else the workflow-global
    ``ctx.tempo`` (default 1.0 — a non-Roboter-Studio ctx or a run with no Tempo
    set). Non-finite / non-positive / non-numeric → 1.0. Clamped to
    ``[_TEMPO_MIN, _TEMPO_MAX]``.

    Rule §2: a teaching speed knob, not an inference safety envelope."""
    raw = tempo if tempo is not None else getattr(ctx, 'tempo', 1.0)
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(val) or val <= 0.0:
        return 1.0
    return max(_TEMPO_MIN, min(_TEMPO_MAX, val))


def _tempo_scaled_duration(ctx, duration_s: float, tempo: float | None) -> float:
    """Scale a REQUESTED motion duration by the effective tempo.

    Faster tempo (>1) SHORTENS the duration; build_segment's velocity floor
    (``_velocity_safe_duration``) then extends it back up if the shrunk move
    would exceed the safe per-joint velocity, so a fast tempo can never drive the
    arm dangerously quickly. A slow tempo (<1) LENGTHENS it; the result is capped
    at ``_MAX_STRETCHED_DURATION_S`` so a slowed move stays strictly below the
    ros2_control goal_time tolerance (5.0 s)."""
    eff = _resolve_tempo(ctx, tempo)
    scaled = duration_s / eff
    if scaled > _MAX_STRETCHED_DURATION_S:
        scaled = _MAX_STRETCHED_DURATION_S
    return scaled


def _move_tempo(args: dict[str, Any]) -> float | None:
    """Resolve an OPTIONAL per-move „mit Tempo" override from a transit block's
    ``geschwindigkeit`` field (interpreter lowercases the field name). Absent /
    'global' / unknown → ``None`` (use the workflow-global ctx.tempo). A named
    preset → its multiplier. Never raises."""
    raw = args.get('geschwindigkeit')
    if raw is None:
        return None
    return _MOVE_TEMPO_PRESETS.get(str(raw).strip().lower())


def _publish_motion_t(ctx, q_start, q_end, duration_s, tempo) -> None:
    """Forward to ``_publish_motion``, passing the per-move ``tempo`` only when
    set. Keeping the no-override call at the original 4-arg arity preserves the
    4-arg ``_publish_motion`` monkeypatches in the motion tests (and is a no-op
    behavioural difference: ``_publish_motion`` applies the global ctx.tempo when
    its ``tempo`` is ``None``)."""
    if tempo is None:
        _publish_motion(ctx, q_start, q_end, duration_s)
    else:
        _publish_motion(ctx, q_start, q_end, duration_s, tempo)


# ── ONE stop-aware motion-lock acquire, used at EVERY site (RS-18 / A-4) ─────
# Every composite motion (`_execute_pickup`, `drop_at`, `grasp_object`) used a
# plain, UNBOUNDED ``lock.acquire()``; the single publish inside
# ``_publish_motion`` used ``acquire(timeout=10.0)`` and RAISED; the hat handler
# used a blocking ``with ctx.motion_lock:``. This is the ONE implementation
# every one of those shapes collapses into, and using it EVERYWHERE is the
# point of it.
#
# WHY EVERY SITE MUST USE THIS ONE — it is not tidiness. A RE-ENTERING timed
# acquire loses every handoff to a thread parked in a BLOCKING acquire.
# Measured 2026-09-09 on a plain ``threading.RLock`` with no repo code at all
# (1 hog holding 1 s at a time, 12 s window):
#
#   1 blocking waiter + 1 polling waiter, slice 0.05 s → blocking 12, polling  0
#                                         slice 0.50 s → blocking 12, polling  5
#   2 polling waiters (uniform)                        → 11 and 20, no starvation
#   2 blocking waiters (uniform)                       → 22
#
# Each timeout puts the poller at the BACK of the queue while the blocking
# waiter never leaves the front; at the shipped 0.05 s slice that is TOTAL
# starvation. An intermediate revision of this branch converted the composite
# motions to a poll loop and left ``workflow_manager._run_hat_handler``'s
# ``with ctx.motion_lock:`` blocking, and that MIXED DISCIPLINE — not the
# timeout value — turned an ordinary event program (one arm-moving „wenn …
# empfangen" hat plus an arm-moving main loop) that finished 3/3 into one that
# errored 3/3.
#
#   So: convert the hat handler too, or do not convert anything.
#
# An earlier revision of this comment said „it is the BOUND, not the asymmetry,
# that ends the run". That was measured on a program in which BOTH trees die,
# which is precisely the program that cannot tell the two apart. It is the
# asymmetry. ``test_a_polling_waiter_is_not_starved_by_a_blocking_one`` and the
# AST fence ``test_every_motion_lock_acquire_goes_through_the_one_helper`` are
# what keep it that way.
#
# AND THERE IS NO BOUND ANY MORE. Waiting for the arm is not an error:
#   * Stop latency — the property the bound was credited with — comes from the
#     POLL, not the bound: 0.03 s at a polling site against 29.70 s measured at
#     an unconverted blocking one behind a 30 s holder.
#   * Every holder is bounded. ``_publish_motion``/``chunked_publish`` by the
#     trajectory duration (each segment ≤ ``_MAX_STRETCHED_DURATION_S``); the
#     composites by a fixed sequence of those plus ``GRASP_SETTLE_MAX_S`` over
#     ``GRASP_RETRY + 1`` attempts; ``replay_trajectory`` by
#     ``MAX_TRAJECTORY_SPAN_S / REPLAY_SPEED_MIN``. THREE were not, not two, and
#     all three are bounded by this round:
#     ``perception_blocks._TAG_YAW_FRAMES_MAX``, the breakpoint pause below —
#     and ``replay_trajectory`` itself, whose bound above was only ever true of
#     an honest recording. ``MAX_TRAJECTORY_SPAN_S`` bounded the ENDPOINTS while
#     the cost is per-pair, so a 115-byte payload with an internal time spike
#     resegmented to 600 002 waypoints (≈5.5 h of publishing, lock held
#     throughout) with a span of 0.1 s. ``extract_points`` now also requires the
#     time column to be NON-DECREASING, which is what makes ``sum(dt)`` equal
#     that span and the citation above true.
#   * The bound's one remaining effect was to run a STOPWATCH ON THE STUDENT. A
#     breakpoint inside a „wenn …"-Block pauses while ``_run_hat_handler`` holds
#     this lock, so the main stack died exactly the OLD bound after
#     the pause (12.54 − 2.53 = 10.01 s, 3/3) — with a German message blaming
#     the student for something they did not do, while the debugger UI still
#     said „pausiert". A debugger that gives a twelve-year-old ten seconds to
#     think is not a debugger.
#
# Rule §2 / „the manual-mode arbiter/lock order" — this WAS an owner decision
# and it was taken (2026-09-09): wait, warn once, never raise. Lock ORDER is
# unchanged; ``_mode_lock``/``_manual_lock`` are not touched.
#
# What is left of the number is a NOTICE. Past ``MOTION_LOCK_NOTICE_S`` we say
# so in German, ONCE, and carry on. It is read at CALL time and must never
# become a default ARGUMENT — Python binds those once at ``def`` time, so
# rebinding the module constant silently did nothing while looking like it
# worked (found 2026-09-08 by an experiment that set 3 s and measured 10.6 s).
MOTION_LOCK_NOTICE_S = 10.0
_MOTION_LOCK_POLL_S = 0.05

# The ONE German [WARNUNG] a queue at ANY of the sites produces. „…es geht
# weiter" is the load-bearing half: with no bound, a hat's motion queued behind
# a slow replay can wait minutes, and silence reads as a hang.
_MOTION_LOCK_BUSY_DE = (
    '[WARNUNG] Zwei Teile des Programms wollen den Arm gleichzeitig bewegen — '
    'es geht weiter, sobald der Arm frei ist.'
)


def _hold_motion_lock(ctx, *, notice_s: float | None = None,
                      stop_raises: bool = True) -> bool:
    """Take ``ctx.motion_lock``, polling ``ctx.should_stop`` while waiting.

    Returns True when THIS call took the lock (pass that flag to
    :func:`_release_motion_lock`), False when the ctx carries no lock. Raises
    ONLY „Workflow wurde gestoppt." — never on the wait itself. Past
    ``notice_s`` it logs ONE German [WARNUNG] and keeps waiting.

    THE ONE RULE: every acquire of ``ctx.motion_lock`` in this package goes
    through here. See the block comment above for the measurement — a mixed
    discipline on one lock starves the polling waiter completely (12 vs 0).

    ``stop_raises=False`` is for :func:`_reacquire_after_release` ALONE: a
    re-acquire runs in a ``finally`` under somebody else's
    ``with ctx.motion_lock``, whose ``__exit__`` releases unconditionally, so
    coming back without the lock is not an error that can be reported — it is a
    corruption of the caller's invariant. It keeps this function's discipline
    (0.05 s slices, one [WARNUNG]) and drops only the raise.

    While the run is PAUSED the notice is suppressed and its clock re-armed:
    the queue is legitimate and the arm is not busy, it is stopped because a
    human stopped it. ``ctx.is_paused`` is non-consuming ON PURPOSE —
    ``wait_for_resume`` eats the student's single „Schritt" token via
    ``_consume_step_token`` and ``wait_if_paused`` blocks, so neither of the two
    predicates that already existed could be used as a probe here.
    """
    lock = getattr(ctx, 'motion_lock', None)
    if lock is None:
        return False
    if notice_s is None:
        notice_s = MOTION_LOCK_NOTICE_S
    # Snapshotted once per call, deliberately: in production ``ctx.should_stop``
    # is the bound ``_stop_event.is_set`` for a Blockly run, and for a code run
    # the wrapper ``code_rpc.RunSession`` installs before the first call and
    # removes only after its worker has joined — stable for any call's life.
    should_stop = getattr(ctx, 'should_stop', None)
    is_paused = getattr(ctx, 'is_paused', None)
    deadline = time.monotonic() + max(0.0, float(notice_s))
    notified = False
    while True:
        if stop_raises and callable(should_stop) and should_stop():
            raise WorkflowError('Workflow wurde gestoppt.')
        if lock.acquire(timeout=_MOTION_LOCK_POLL_S):
            return True
        if callable(is_paused) and is_paused():
            notified = False
            deadline = time.monotonic() + max(0.0, float(notice_s))
            continue
        if not notified and time.monotonic() >= deadline:
            notified = True
            try:
                ctx.log(_MOTION_LOCK_BUSY_DE)
            except Exception:  # noqa: BLE001 — diagnostics never gate motion
                pass


def _release_motion_lock(ctx, acquired: bool) -> None:
    """Release ``ctx.motion_lock`` iff :func:`_hold_motion_lock` took it."""
    if not acquired:
        return
    lock = getattr(ctx, 'motion_lock', None)
    if lock is None:
        return
    try:
        lock.release()
    except RuntimeError:
        pass


def _reacquire_after_release(ctx) -> None:
    """Re-take ``ctx.motion_lock`` after a DELIBERATE release. Never raises.

    Whoever releases the lock for a wait (``wait_seconds`` here,
    ``perception_blocks._poll_until`` and ``interpreter._exec_wait_until``) is
    running inside somebody else's ``with``-shaped hold —
    ``workflow_manager._run_hat_handler``'s, which wraps the whole hat body and
    releases UNCONDITIONALLY. So coming back without the lock is not an error we
    can report, it is a corruption of the caller's invariant.

    Measured 2026-09-08/09 with the real ``_run_hat_handler`` shape and another
    motion thread holding past the old bound: the bounded-reacquire-then-raise
    form produced „Bewegung-Sperre konnte nicht zurückgewonnen werden.", the
    inner ``except (WorkflowError, InterpreterError)`` logged it and kept the
    handler alive as designed — and then the release raised ``RuntimeError:
    cannot release un-acquired lock``, which lands in that function's OUTER bare
    ``except Exception: return``. The hat is dead for the rest of the run, with
    NO message, no error count, no retirement warning, and the run still reports
    green: RS-16's exact failure mode through a new door. And a Stop in flight is
    MASKED, because the ``finally`` raise wins over „Workflow wurde gestoppt.".
    (Its own comment claimed the raise happened "so the caller's `with
    motion_lock` __exit__ always has something to release" — on that branch it
    has precisely nothing.)

    So: keep waiting. Every holder releases in bounded time and every one of
    them polls stop, so pressing Stop frees this thread too, via the holder.

    ``ctx.motion_lock`` is an RLock and this releases/re-takes exactly ONE
    level. At recursion depth ≥ 2 (no such path exists today: no handler that
    holds the lock also runs nested statements) the single release does not free
    the lock for other threads, so the surrounding wait simply does not help —
    a no-op, never an imbalance.
    """
    _hold_motion_lock(ctx, stop_raises=False)


# How long the lock stays free after a command that moved the arm.
_HAND_OVER_S = 0.005


def moves_the_arm(handler):
    """A handler that moves the arm reads where the arm stands, plans the way and
    drives it under ONE hold of ``ctx.motion_lock``.

    An event block may move the arm beside the main program. Whoever read
    ``ctx.last_full_joints`` before it had the lock drove from a place the arm had
    left meanwhile: the first point it sent was up to 1.6 rad away, and the floor,
    the tower, the Sperrzonen, the carry roll and the claw had been judged for a
    way nobody drove. The lock is re-entrant, so a handler may call another.

    After it the lock stays free for a moment: a thread that waits for it takes it
    then, before the next block of this one does."""
    @functools.wraps(handler)
    def under_one_hold(ctx, *args, **kwargs):
        acquired = _hold_motion_lock(ctx)
        try:
            return handler(ctx, *args, **kwargs)
        finally:
            _release_motion_lock(ctx, acquired)
            time.sleep(_HAND_OVER_S)
    return under_one_hold


# ── The camera tower (spec 40 S6.2 'Where', S6.4; WP-12; decisions D34, D57, D65) ──
# ``ctx.fixture_guard`` is the run's bound tower check (``fixture_guard.TowerGuard``
# or ``RefusingGuard``), handed in by the node's provider; ``None`` is no guard —
# ``legacy``, every context built without a provider (the existing tests, every
# path outside Roboter Studio) — and then nothing here runs: each caller keeps
# its old code path, byte for byte. It is read ONLY as
# ``getattr(ctx, 'fixture_guard', None)``.
#
# Every program publish is judged at the one choke point, ``_publish_motion``
# (``_publish_motion_t`` forwards to it). Every planner that returns several legs
# — ``safe_move`` after ``plan_safe_route``, ``home``, ``go_to_observation_pose``
# and ``_move_to_position`` — has ALL of them judged before the first publish
# (``_guarded_route``), and those legs are not judged a second time. The guard
# judges, it never reroutes: ``ctx.zones`` stays the student's own list and
# ``path_guard`` plans around it alone.
#
# A leg whose claw moves is judged in pieces of at most TOWER_CLAW_BAND_RAD of
# claw travel (each piece the leg's own section, claw and arm in step, so the
# pieces cover the leg exactly). The guard grows a blade box by r_max · half its
# claw interval; one interval for a full close refused 60 of the V1's 675 and 77
# of the OMX's 1 056 grasps of the printed zone, pieces of 0.1 rad none
# (scratch/build-WP-12/probes/p01_close_interval.py).
TOWER_CLAW_BAND_RAD = 0.1
# A replay's path is judged this many waypoint pairs at a time, and a Stop is
# asked for before every piece (X-REPLAYCHECK): a 120 s take in one call held a
# Stop for up to 1.2 s here (a very fast take), plausibly five times that on a
# Pi. Measured over 72 takes of 120 s (both arms, both residuals, three speeds):
# a piece costs at most 42 ms here, and the pieces cost a median 3 % (at most a
# fifth) more than the take in one call; a refusal is often found sooner.
TOWER_CHECK_CHUNK_PAIRS = 100
# The legs a route has judged, for this thread's publishes of them.
_tower_local = threading.local()


class TowerCheckStopped(WorkflowError):
    """A replay's tower check ended because its run or its manual session was
    stopped: nothing has been published."""


def _tower_unjudgeable():
    from physical_ai_server.workflow import fixture_guard as _fg
    return _fg.Verdict(True, 'unjudgeable', _fg.TOWER_UNJUDGEABLE_DE)


class TooNearTheTower(WorkflowError):
    """The run's tower guard judged a way and it comes too near the tower: another
    place helps. A way it cannot judge, and an arm that stands too near itself, are
    a plain ``WorkflowError``."""


# Whatever the target is: the arm stands there already, led by a hand or left there. No click gets it out, only the hand.
TOWER_ARM_STANDS_DE = ('Der Arm steht zu nah am Kameraturm und fährt von hier nicht los. Drücke bei „Steuern“ auf „Arm '
                       'freischalten“, führe ihn mit der Hand nach vorne und drücke auf „Arm festsetzen“.')


def arm_stands_too_near(verdict, guard, stands, n) -> bool:
    """The guard has refused a movement that sets out from ``stands`` (a full joint vector), and it refuses that pose itself, with the
    space between two samples that every way out of it has to keep (a leg of no length is judged without it)."""
    return getattr(verdict, 'reason', None) == 'too_close' and guard.judge_pose(stands[:n], stands[n]).refused


def tower_refusal(verdict, guard, stands, n) -> WorkflowError:
    """The German refusal of a guard's verdict on a movement that sets out from ``stands``: its own sentence, which asks for another
    target, or the one about the arm, for which none helps."""
    from physical_ai_server.workflow import fixture_guard as _fg
    if arm_stands_too_near(verdict, guard, stands, n):
        return WorkflowError(TOWER_ARM_STANDS_DE)
    kind = TooNearTheTower if getattr(verdict, 'reason', None) == 'too_close' else WorkflowError
    return kind(getattr(verdict, 'sentence_de', None) or _fg.TOWER_UNJUDGEABLE_DE)


def _refuse_grasp_at_the_tower(ctx, above_arm_q, grasp_arm_q, close_rad: float) -> None:
    """Raise :func:`tower_refusal` when the guard refuses the way down, the close
    or the way up again: before the arm goes there, so never with an object
    already in the jaws."""
    guard = getattr(ctx, 'fixture_guard', None)
    if guard is None:
        return
    above, grasp, opened = list(above_arm_q), list(grasp_arm_q), _gripper_open(ctx)
    for a, b in ((above + [opened], grasp + [opened]), (grasp + [opened], grasp + [close_rad]),
                 (grasp + [close_rad], above + [close_rad])):
        verdict = tower_leg_verdict(guard, a, b, _n(ctx))
        if verdict is not None:
            raise tower_refusal(verdict, guard, ctx.last_full_joints, _n(ctx))


def skip_at_the_tower(ctx, tag_id) -> GraspSkip:
    """Skip the object beside the tower, like one out of reach, and answer why:
    a loop goes on with the others, and moving it brings it back."""
    from physical_ai_server.workflow import claims as _claims
    _claims.skip_tag(ctx, tag_id)
    recipe = ctx.object_catalog.recipe_for_tag(tag_id) if getattr(ctx, 'object_catalog', None) else None
    label = recipe.label_de if recipe is not None else 'Objekt'
    calibrated = getattr(getattr(ctx, 'fixture_guard', None), 'calibrated', True)
    return GraspSkip(
        f'„{label}" liegt zu nah am Kamera-Turm oder am Roboter, dort greift der Arm nicht — bitte '
        'etwa 5 cm weiter weg vom Turm hinlegen.'
        + ('' if calibrated else ' Mit dem Arm-Check (Roboter Studio → Kalibrierung) kommt der Arm '
           'näher heran.'))


def _claw_pieces(q_a, q_b, n):
    """``[(arm_a, arm_b, claw_a, claw_b), …]``: the straight leg ``q_a → q_b``
    (full vectors: n arm joints, then the claw) cut where its claw moves more
    than TOWER_CLAW_BAND_RAD. A vector without its claw or with a non-finite
    one stays one piece, which the guard refuses as unjudgeable."""
    a = [float(v) for v in q_a]
    b = [float(v) for v in q_b]
    g_a = a[n] if len(a) > n else math.nan
    g_b = b[n] if len(b) > n else math.nan
    pieces = 1
    if math.isfinite(g_a) and math.isfinite(g_b):
        pieces = max(1, int(math.ceil(abs(g_b - g_a) / TOWER_CLAW_BAND_RAD - 1e-9)))
    if pieces == 1:
        return [(a[:n], b[:n], g_a, g_b)]
    cut = ([a[:n + 1]]
           + [[x + (y - x) * i / pieces for x, y in zip(a[:n + 1], b[:n + 1])] for i in range(1, pieces)]
           + [b[:n + 1]])
    return [(cut[i][:n], cut[i + 1][:n], cut[i][n], cut[i + 1][n]) for i in range(pieces)]


def tower_leg_verdict(guard, q_a, q_b, n):
    """The guard's refusal of the straight leg ``q_a → q_b`` (full joint
    vectors), or ``None`` when it passes. A guard that fails cannot pass a leg."""
    for arm_a, arm_b, g_a, g_b in _claw_pieces(q_a, q_b, n):
        try:
            verdict = guard.judge_leg(arm_a, arm_b, g_a, g_b)
        except Exception:  # noqa: BLE001 — an unjudged leg is refused, never passed
            return _tower_unjudgeable()
        if getattr(verdict, 'refused', True):
            return verdict
    return None


def _polyline_verdict(guard, points, n, g_lo, g_hi):
    """One run of a path whose claw stays within ``[g_lo, g_hi]``: the guard's
    travel-bound rule over its waypoints as ONE polyline (spec 40 S6.2: a replay
    is one polyline whose waypoints are its coarse samples), the blades judged
    over the run's claw interval as for a leg (``judge_polyline``'s interval
    form). A guard that fails cannot pass a run."""
    waypoints = [p[:n] for p in points]
    try:
        if g_lo == g_hi:
            return guard.judge_polyline(waypoints, g_lo)
        return guard.judge_polyline(waypoints, g_lo, g_hi)
    except Exception:  # noqa: BLE001 — an unjudged run is refused, never passed
        return _tower_unjudgeable()


def _run_verdict(guard, points, n, g_lo, g_hi, should_stop):
    """One run judged in pieces of at most TOWER_CHECK_CHUNK_PAIRS pairs, each
    starting at the waypoint where the last ended, with the run's claw interval:
    the first refusal, else the last piece's verdict. ``should_stop`` (or None)
    is asked before every piece."""
    verdict = None
    step = TOWER_CHECK_CHUNK_PAIRS
    for start in range(0, max(len(points) - 1, 1), step):
        if should_stop is not None and should_stop():
            raise TowerCheckStopped('Workflow wurde gestoppt.')
        verdict = _polyline_verdict(guard, points[start:start + step + 1], n, g_lo, g_hi)
        if getattr(verdict, 'refused', False):
            return verdict
    return verdict


def tower_path_verdict(guard, points, n, should_stop=None):
    """The guard's refusal of the polyline through ``points`` (full joint
    vectors: n arm joints, then the claw), or ``None`` when it passes. A pair
    whose claw moves more than TOWER_CLAW_BAND_RAD is cut like a leg, and the
    path is judged in runs whose claw spans at most that much (each run starts
    where the last ended, so every pair belongs to one).

    A run is judged in pieces (:func:`_run_verdict`). The guard's travel-bound
    rule is a conjunction over the waypoints and their consecutive pairs, and
    every pair lies in exactly one piece, so the pieces refuse exactly what the
    run in one call refuses. The refusal named is the first refusing piece's,
    as between runs: its margin and part are the smallest found in that piece,
    and a path both too close and too droopy names whichever comes first.
    ``should_stop`` (or None) is asked before every piece; when it answers true
    the check raises :class:`TowerCheckStopped`."""
    try:
        rows = [[float(v) for v in p[:n + 1]] for p in points]
    except (TypeError, ValueError):
        return _tower_unjudgeable()
    if not rows or any(len(r) != n + 1 or not all(math.isfinite(v) for v in r) for r in rows):
        return _tower_unjudgeable()
    fine = [rows[0]]
    for a, b in zip(rows[:-1], rows[1:]):
        for _arm_a, arm_b, _g_a, g_b in _claw_pieces(a, b, n):
            fine.append(list(arm_b) + [g_b])
    start, lo, hi = 0, fine[0][n], fine[0][n]
    for i in range(1, len(fine) + 1):
        if i < len(fine):
            g = fine[i][n]
            if max(hi, g) - min(lo, g) <= TOWER_CLAW_BAND_RAD + 1e-12:
                lo, hi = min(lo, g), max(hi, g)
                continue
        verdict = _run_verdict(guard, fine[start:i], n, lo, hi, should_stop)
        if getattr(verdict, 'refused', False):
            return verdict
        if i < len(fine):
            start = i - 1
            lo, hi = min(fine[i - 1][n], fine[i][n]), max(fine[i - 1][n], fine[i][n])
    return None


def _leg_key(q_a, q_b):
    return tuple(float(v) for v in q_a), tuple(float(v) for v in q_b)


def _tower_check_publish(ctx, q_start, q_end) -> None:
    """The publish choke point's check: refuse a leg the run's guard refuses,
    unless its route already judged it on this thread."""
    guard = getattr(ctx, 'fixture_guard', None)
    if guard is None:
        return
    if _leg_key(q_start, q_end) in (getattr(_tower_local, 'judged', None) or ()):
        return
    verdict = tower_leg_verdict(guard, q_start, q_end, _n(ctx))
    if verdict is not None:
        raise tower_refusal(verdict, guard, q_start, _n(ctx))


def _transit_plan(ctx, q_start, q_end, duration_s, roll=None):
    """``(legs, rerouted)``: exactly what ``safe_move`` publishes for this
    transit — the one direct leg, or ``plan_safe_route``'s detour around the
    student's Sperrzonen (its German refusal raises here, before anything moves)."""
    zones = getattr(ctx, 'zones', None)
    ik = getattr(ctx, 'ik', None)
    if zones:
        _warn_unreadable_zones(ctx, zones)
    if (not zones or ik is None or not hasattr(ik, 'link_points')
            or not segment_blocked(ik, q_start, q_end, zones, ZONE_MARGIN_M)):
        return [(q_start, q_end, duration_s)], False
    return list(plan_safe_route(ctx, q_start, q_end, zones, duration_s, roll=roll)), True


def _route_plan(ctx, legs, roll=None):
    """Every planned leg's transit plan, in order (see :func:`_transit_plan`)."""
    return [_transit_plan(ctx, a, b, d, roll=roll) for a, b, d in legs]


def _route_refusal(ctx, plan):
    """The run's guard's refusal of the first published leg of ``plan`` it
    refuses, or ``None``."""
    guard = getattr(ctx, 'fixture_guard', None)
    if guard is None:
        return None
    n = _n(ctx)
    for sub, _rerouted in plan:
        for a, b, _d in sub:
            verdict = tower_leg_verdict(guard, a, b, n)
            if verdict is not None:
                return verdict
    return None


def _publish_route(ctx, plan, tempo=None, on_leg=None) -> None:
    """Publish a judged ``plan`` like ``safe_move`` publishes each leg (the
    Sperrzone note for a detour, then its legs), its legs exempt from a second
    judgement. ``on_leg(planned_index)`` follows each planned leg."""
    judged = frozenset(_leg_key(a, b) for sub, _r in plan for a, b, _d in sub)
    previous = getattr(_tower_local, 'judged', None)
    _tower_local.judged = judged | (previous or frozenset())
    try:
        for index, (sub, rerouted) in enumerate(plan):
            if rerouted:
                log = getattr(ctx, 'log', None)
                if callable(log):
                    log('[WARNUNG] Sperrzone auf dem Weg — Ausweichroute wird gefahren.')
            for a, b, d in sub:
                _publish_motion_t(ctx, a, b, d, tempo)
            if on_leg is not None:
                on_leg(index)
    finally:
        _tower_local.judged = previous


def _same_pose(a, b) -> bool:
    return len(a) == len(b) and all(abs(float(x) - float(y)) <= 1e-9 for x, y in zip(a, b))


# An arm this near to the observation pose stands there: it was sent there, and
# what the reading lacks is its sag, a few hundredths of a radian. The tower
# guard's allowance for a pose already covers a sag of that size
# (TOWER_DROOP_KAPPA x the envelope: 0.07 rad on joints 2 and 3).
_STANDS_THERE_RAD = 0.05


def start_pose(ctx, measured):
    """The pose a run (or the glide to the Grundstellung) starts from: the
    measured joints, or the observation pose itself when the arm stands there,
    the claw as measured. The guard judges the way from there as it judged the
    way there; from the reading it would count the sag twice, and refuse on the
    V1 without an arm check, whose way there clears the tower by 0.1 mm."""
    n = _n(ctx)
    observe = _observe_joints(ctx)
    if (len(measured) <= n or _same_pose(observe, _home_joints(ctx))
            or any(abs(float(a) - b) > _STANDS_THERE_RAD for a, b in zip(measured[:n], observe))):
        return list(measured)
    return observe + list(measured[n:])


def home_from_observation(ctx, q_start):
    """The Grundstellung with the claw of ``q_start`` when ``q_start`` is the
    observation pose, from where every way the guard refuses goes over it (spec
    40 S6.4, decisions C2, D57 Q2); else ``None``."""
    n = _n(ctx)
    observe, home = _observe_joints(ctx), _home_joints(ctx)
    if (len(q_start) <= n or not _same_pose(q_start[:n], observe) or _same_pose(observe, home)):
        return None
    return home + [float(q_start[n])]


def _leave_observation_rung(ctx, legs):
    """The ladder's second rung for a move that LEAVES the observation pose:
    ``[OBS → HOME, HOME → target]``, the claw carried to HOME. ``None`` when the
    move does not start at OBS or ends at HOME."""
    if len(legs) != 1:
        return None
    q_start, q_end, duration_s = legs[0]
    via = home_from_observation(ctx, q_start)
    if via is None or _same_pose(q_end[:_n(ctx)], via[:_n(ctx)]):
        return None
    return [(list(q_start), via, DEFAULT_MOVE_DURATION_S), (via, list(q_end), duration_s)]


def _guarded_route(ctx, legs, roll=None, tempo=None, second_rung=None, says=tower_refusal) -> None:
    """Publish ``legs`` (each a transit, as ``safe_move`` publishes it) with
    every published leg judged by the run's guard BEFORE the first publish.
    ``second_rung()`` (optional) is the ladder's other route, tried when the
    guard refuses the first; it never shows the refusal sentence itself — only
    a route with no rung left does. ``says``: which one, asked like :func:`tower_refusal`."""
    plan = _route_plan(ctx, legs, roll=roll)
    refusal = _route_refusal(ctx, plan)
    if refusal is not None and second_rung is not None:
        try:
            other = second_rung()
        except WorkflowError:
            other = None
        if other:
            other_plan = _route_plan(ctx, other, roll=roll)
            if _route_refusal(ctx, other_plan) is None:
                plan, refusal = other_plan, None
    if refusal is not None:
        raise says(refusal, getattr(ctx, 'fixture_guard', None), legs[0][0], _n(ctx))
    _publish_route(ctx, plan, tempo=tempo)


def _warn_refinement(ctx, target_xyz, label: str) -> None:
    """D42: the arm model's pose for ``target_xyz`` misses it by more than its
    acceptance (the sector edge) — the move still goes; the student hears it
    ONCE per target per run (``ctx.refine_warned``, declared on the
    WorkflowContext). Call right after the commanded solve, on its thread: the
    miss is the calling thread's."""
    ik = getattr(ctx, 'ik', None)
    if ik is None:
        return
    from physical_ai_server.workflow import arm_model as _arm_model
    text = _arm_model.refinement_warning(ik, label)
    if text is None:
        return
    try:
        key = (str(label), tuple(round(float(v), 4) for v in target_xyz))
    except (TypeError, ValueError):
        key = (str(label), None)
    warned = getattr(ctx, 'refine_warned', None)
    if not isinstance(warned, set):
        warned = set()
        try:
            ctx.refine_warned = warned
        except Exception:  # noqa: BLE001 — a diagnostic never breaks a move
            pass
    if key in warned:
        return
    warned.add(key)
    try:
        ctx.log(text)
    except Exception:  # noqa: BLE001 — a diagnostic never breaks a move
        pass


def _publish_motion(ctx, q_start: list[float], q_end: list[float],
                    duration_s: float, tempo: float | None = None) -> None:
    # The camera tower: a leg the run's guard refuses is refused here, before
    # anything is published (a route's legs were judged together before it).
    _tower_check_publish(ctx, q_start, q_end)
    # Phase-2 Tempo: scale the REQUESTED duration by the per-move override
    # (`tempo`) or, when None, the workflow-global ctx.tempo — BEFORE
    # build_segment, so the velocity floor protects a fast tempo and the
    # goal_time cap bounds a slow one. This is the SINGLE choke point every
    # motion passes through, so the global tempo reaches every transit, gripper,
    # and grasp-corridor move with no per-handler wiring. Rule §2: teaching-only.
    duration_s = _tempo_scaled_duration(ctx, duration_s, tempo)
    waypoints = build_segment(q_start, q_end, duration_s,
                              velocity_limit=_velocity_limit(ctx))
    # Serialize motion across the main stack and any concurrent hat
    # handler. The hat scheduler holds ctx.motion_lock for its whole
    # body; the main stack acquires it for the publish window so
    # cooperative perception value-blocks (which don't move the arm)
    # are not stalled.
    #
    # We use threading.RLock so a hat handler holding the lock can
    # re-enter via its own motion blocks without deadlocking on the
    # outer body lock. Audit §A2 — we used to proceed WITHOUT the lock
    # on timeout, silently re-introducing the race the lock was added
    # to prevent. There is no timeout any more: `_hold_motion_lock`
    # waits, warns once and only ever returns holding the lock (or
    # raises „Workflow wurde gestoppt."), so „proceed unlocked" is not
    # a state this function can reach.
    acquired = _hold_motion_lock(ctx)
    try:
        ok = chunked_publish(
            publisher=ctx.publisher,
            points=waypoints,
            should_stop=ctx.should_stop,
        )
    finally:
        _release_motion_lock(ctx, acquired)
    if not ok:
        raise WorkflowError('Workflow wurde gestoppt.')


def safe_move(
    ctx,
    q_start: list[float],
    q_end: list[float],
    duration_s: float,
    roll: float | None = None,
    tempo: float | None = None,
) -> None:
    """Issue a TRANSIT move with no-go-zone (Sperrzone) avoidance.

    ``tempo`` is the OPTIONAL per-move „mit Tempo" override (Phase-2). It is
    forwarded to every published leg (direct OR rerouted) so a whole reroute
    runs at the requested speed; ``None`` falls back to the workflow-global
    ctx.tempo inside ``_publish_motion``.

    Rule §2 note: this is a Roboter-Studio *workflow-level* guard — the SAME
    class as the ``WORKSPACE_FLOOR_MARGIN_M`` table-floor refusal in
    ``_solve_or_raise``/``_try_solve``. It reroutes/refuses a transit around
    user-drawn keep-out boxes. It is NOT an inference safety envelope: it runs
    only on the workflow runtime and never reshapes a recorded/replayed action.

    Backward-safe: zones are read defensively via ``getattr(ctx, 'zones',
    None)``. Empty/None (every non-Roboter-Studio path, and a Roboter-Studio run
    with no zones drawn) → behaves EXACTLY like a raw ``_publish_motion`` — no
    reroute, no extra IK, no regression. Only TRANSIT legs route through here;
    the descend/grasp corridor + gripper-only moves call raw ``_publish_motion``
    (zones are user obstacles, never the table/target — there is deliberately NO
    hard zone backstop inside ``_publish_motion``).

    With the run's tower guard (``ctx.fixture_guard``) the same legs are planned
    first and judged together before the first publish; a move that starts at
    the observation pose takes the ladder's second rung, via HOME, when the
    direct route is refused (spec 40 S6.4).
    """
    if getattr(ctx, 'fixture_guard', None) is not None:
        legs = [(q_start, q_end, duration_s)]
        _guarded_route(ctx, legs, roll=roll, tempo=tempo,
                       second_rung=lambda: _leave_observation_rung(ctx, legs))
        return
    zones = getattr(ctx, 'zones', None)
    ik = getattr(ctx, 'ik', None)
    if zones:
        _warn_unreadable_zones(ctx, zones)
    if not zones or ik is None or not hasattr(ik, 'link_points'):
        _publish_motion_t(ctx, q_start, q_end, duration_s, tempo)
        return
    if not segment_blocked(ik, q_start, q_end, zones, ZONE_MARGIN_M):
        _publish_motion_t(ctx, q_start, q_end, duration_s, tempo)
        return
    # Direct path crosses a zone — plan a reroute (lift-and-travel → base-swing
    # → refuse). plan_safe_route raises a German WorkflowError when no safe
    # route exists (→ red banner + stop).
    legs = plan_safe_route(ctx, q_start, q_end, zones, duration_s, roll=roll)
    log = getattr(ctx, 'log', None)
    if callable(log):
        log('[WARNUNG] Sperrzone auf dem Weg — Ausweichroute wird gefahren.')
    for leg_start, leg_end, leg_dur in legs:
        _publish_motion_t(ctx, leg_start, leg_end, leg_dur, tempo)


def _warn_unreadable_zones(ctx, zones) -> None:
    """Emit ONE German [WARNUNG] per run when Sperrzonen were sent but NONE of
    them could be read, so the student is not silently unprotected.

    ``path_guard.build_zones`` skips a malformed entry and never raises or logs
    — a defensive choice that is right (a crafted ``/workflow/start`` payload
    must not crash the runtime) but was SILENT. Measured 2026-09-07:
    ``zones=[{'min': 'x', 'max': 3}]`` produces ZERO boxes, the run finishes
    green, and nothing is protected. Warning once per run (latched on the ctx,
    which is rebuilt per run) keeps it out of the per-segment hot path —
    ``safe_move`` runs this on every transit.

    TWO LIMITS, both real (recorded 2026-09-08 rather than fixed here):

    * The SHAPE this can see is a LIST of malformed boxes, and only that. An
      earlier revision also cited ``zones={'a': 1}``; a non-list never reaches
      ``ctx.zones`` at all, because ``WorkflowManager._parse_zones`` returns
      ``None`` for it and ``safe_move``'s ``if zones:`` is then False — so that
      payload is neither warned about nor protected, and the warning is not the
      place that could change it.
    * The warning fires from ``safe_move``, i.e. on a TRANSIT leg. A program
      that draws zones and performs no transit („Greife" + „hebe an" only)
      never reaches it.

    Deliberately fires only on the ALL-malformed case: a payload with one bad
    box among good ones still gets its good boxes. Per-entry counts are nobody's
    job today — an earlier revision of this line called them „the manager's",
    but ``_parse_zones`` is four lines and reports nothing (the ``read-only
    companion`` that was supposed to serve it is gone; see ``path_guard``)."""
    if getattr(ctx, '_zones_unreadable_warned', False):
        return
    from physical_ai_server.workflow.path_guard import build_zones
    if build_zones(zones, 0.0):
        return
    try:
        ctx._zones_unreadable_warned = True
    except Exception:  # noqa: BLE001 — a diagnostic never breaks a move
        return
    log = getattr(ctx, 'log', None)
    if callable(log):
        log('[WARNUNG] Die Sperrzonen konnten nicht gelesen werden — der Arm '
            'fährt OHNE Sperrzonen-Schutz. Bitte die Sperrzonen im Editor neu '
            'zeichnen.')


def _point_in_zone(ctx, x: float, y: float, z: float) -> bool:
    """True when (x, y, z) lies inside any (raw, un-inflated) no-go zone on
    ``ctx``. Used by the start-time pre-flight to warn about concrete
    destination pins placed in a Sperrzone. Reads ``getattr(ctx, 'zones',
    None)`` so a zone-less ctx is always False (backward-safe)."""
    zones = getattr(ctx, 'zones', None)
    if not zones:
        return False
    return point_in_any_zone(zones, (float(x), float(y), float(z)))


def _floor_z_at(ctx, x: float, y: float) -> float | None:
    """Return the table-surface z at base-frame (x, y) for the workspace-floor
    refusal, or ``None`` when no table height is known.

    L1 fix: when a run carries a tilted ``table_plane = (a, b, c)``
    (``z = a·x + b·y + c``; the removed touch-off measured one, no real run
    carries one now: the mat is flat and the arm model carries its tilt) the
    legitimate grasp z VARIES across the table, so comparing every target
    against the SCALAR ``z_table`` would falsely refuse a low corner
    ("Tischebene"). With the plane present we evaluate the plane z at the
    target's own (x, y); otherwise we fall back to the flat ``z_table``.
    """
    plane = getattr(ctx, 'table_plane', None)
    if plane is not None:
        try:
            a, b, c = (float(v) for v in plane)
            return a * float(x) + b * float(y) + c
        except (TypeError, ValueError):
            # A malformed plane must not fail-open the floor; fall through to
            # the scalar z_table so the floor stays enforced.
            pass
    z_table = getattr(ctx, 'z_table', None)
    return None if z_table is None else float(z_table)


# Rule §2 — WHERE THE GRIPPER DESCENDS on a tilted table. ONE knob, ONE helper,
# for EVERY site that needs "how high is the table at this (x, y)".
#
# ``ctx.z_table`` is a SCALAR: the touch-off (removed, decision D15) set it
# to ``a·cx + b·cy + c`` evaluated at the TAP CENTROID. The workspace floor
# (``_floor_z_at``) already evaluates the measured plane at the TARGET's own
# (x, y) — but the GRASP height did not, so on a tilted table the two disagreed
# and the grasp was commanded BELOW the local surface with no guard objecting.
# Measured 2026-09-07 (tap centroid (0.18, 0), object 12 cm further out,
# z_table = 0 at the centroid):
#
#   tilt   surface at the object   commanded grasp z   clearance   refused?
#    4°          +8.39 mm              +15.00 mm        +6.61 mm     no
#    8°         +16.86 mm              +15.00 mm        −1.86 mm     no   ← into the table
#   11°         +23.33 mm              +15.00 mm        −8.33 mm     no   ← into the table
#   14°         +29.92 mm              +15.00 mm       −14.92 mm     YES
#
# — a ~10 mm window in which the tool is under the local surface and NOTHING
# refuses, because the floor refusal only fires at
# ``plane(x, y) − z_table > WORKSPACE_FLOOR_MARGIN_M``. Over the SAME 12 cm
# lever the table has already eaten the whole 15 mm grasp depth at 7.13°, and
# nothing bounded the plane slope (the touch-off's tilt gate judged per-tap
# GRIPPER verticality, not slope). An earlier revision of this line said „3.4°
# over a 25 cm lever is already 15 mm" — arithmetically true (0.25·tan 3.4° =
# 14.85 mm) but a DIFFERENT lever from the table three lines above, which reads
# as one scenario and understates the angle by 2×.
# The LATERAL half is fine (0.22–1.8 mm at 1–8°); the VERTICAL half was the gap.
#
# TWO SITES read this and they must agree, which is why it is a shared helper
# rather than a second copy of the plane evaluation:
#   * ``handlers/perception_blocks._attach_named_world`` — the named-object grasp
#     height (this repo half);
#   * ``resolve_destination_z`` — a PINNED destination's z, which ``pickup``
#     then descends to plus ``GRASP_CLEARANCE_M``, so a pin at the far corner of
#     a tilted table inherits the identical error.
# ``capture_pose_callback`` is deliberately NOT a caller: it persists a MEASURED
# FK height at that very point, which is already the right answer.
#
# No guard is weakened: ``_floor_z_at`` — the workspace-floor refusal — is
# untouched and stays plane-aware unconditionally. Only the COMMANDED height
# moves, and only toward the plane the guard already uses.
#
# ONE-VARIABLE ROLLBACK for BOTH sites: ``EDUBOTICS_GRASP_Z_FROM_PLANE=0``
# restores the scalar height everywhere. env-forwarding-guard: forwarded in
# robotis_ai_setup/docker/docker-compose.yml + docker-compose.opi.yml.
GRASP_Z_FROM_PLANE = _safe_float('EDUBOTICS_GRASP_Z_FROM_PLANE', 1.0) != 0.0


def table_z_at(ctx, x: float, y: float) -> float | None:
    """The MEASURED table height at base-frame ``(x, y)``, or ``None`` when no
    table height is known at all.

    THE single place any site should ask "how high is the table here" before
    commanding a descend or persisting a pinned z. Honours
    ``GRASP_Z_FROM_PLANE``: with the knob off it returns the scalar
    ``ctx.z_table`` exactly as before.

    ``ctx`` is duck-typed — anything exposing ``table_plane`` (an ``(a, b, c)``
    triple) and ``z_table`` works, so a caller outside the workflow runtime (the
    node's ``mark_destination_callback``) can pass its own calibration holder
    instead of copying the plane arithmetic. A malformed plane falls back to the
    scalar rather than failing open, the same rule ``_floor_z_at`` uses.

    NOT a replacement for :func:`_floor_z_at`: that one is the workspace-floor
    REFUSAL and stays plane-aware unconditionally, knob or no knob."""
    if not GRASP_Z_FROM_PLANE:
        z_table = getattr(ctx, 'z_table', None)
        return None if z_table is None else float(z_table)
    value = _floor_z_at(ctx, x, y)
    if value is None or not math.isfinite(value):
        z_table = getattr(ctx, 'z_table', None)
        return None if z_table is None else float(z_table)
    return value


# The PIN half of the same question. `table_z_at` answers "how high is the table
# at (x, y)"; this answers "which z does THIS stored destination resolve to for
# THIS run", and the difference is provenance.
#
# A destination pinned by clicking the scene camera is a point ON THE TABLE. Its
# height was never independently measured — it was READ OFF the table plane in
# force at the moment of the click. `entry['z']` is therefore a CACHED answer to
# a question the plane already answers, and when the calibration changes
# NOTHING invalidates the cache: a pin baked in September would be descended to
# under October's plane. Both
# carriers stale independently — the saved workflow's Z field and
# `WorkflowManager._persisted_destinations`, which only `set_destination` writes
# and nothing ever clears.
#
# Measured (flat table, 3 mm tap noise, layout re-drawn until the shipped spread
# gates accept, object 12 cm from the tap centroid): a PERSISTED plane-evaluated
# pin carries several times the re-calibration variance of a persisted scalar at
# that lever, growing linearly with it. The scalar half is 1.51 mm SD at the
# shipped 4-tap gate and reproduces on every layout tried. For the PLANE half,
# quote the number the touch-off's module carried for the same quantity under
# the same method — **5.10 mm SD at 4 taps** — and do not restate
# it here; an independent re-run got 5.4-9.6 mm across plausible random layouts,
# i.e. that file's figure, not the 3.48 mm an earlier revision of this comment
# claimed (3.48 reproduces only under a FIXED diamond layout, which is not the
# stated method). The RATIO is NOT layout-robust either — measured 1.56x to
# 6.33x — so do not quote one. The direction is what matters and it is safe: the
# real effect is LARGER than the number this comment used to give.
#
# Re-asking removes the
# staleness class outright instead of trading one stale number for another, and
# it makes the two `table_z_at` call sites symmetrical: this is exactly what
# `perception_blocks._attach_named_world` already does for a NAMED object, which
# computes its height inside the run against the plane in force right now.
#
# PROVENANCE, not geometry, decides. A height a student MEASURED must survive
# verbatim — „Position merken" (`capture_pose_callback`, `destination_current`)
# persists an FK reading at that very point, which is already the right answer
# and is deliberately NOT a `table_z_at` caller. So the flag is written by the
# WRITER, in code, never read from persisted data: `plane_tracked` is True on
# the camera-click paths and absent/False everywhere else, and an entry with no
# flag at all (an old in-memory entry, a hand-built test dict) keeps its stored
# z. NO NEW KNOB: `EDUBOTICS_GRASP_Z_FROM_PLANE=0` still routes the whole thing
# back to the scalar through `table_z_at`.
#
# UNCALIBRATED RIG: `table_z_at` returns None when no table height is known at
# all, and the stored z then stays the answer. That is NOT the forbidden
# `z_table = 0.0` fallback — nothing is invented here; the pin simply keeps the
# only height anybody ever gave it.
def resolve_destination_z(ctx, entry: Any) -> float:
    """The z a stored destination resolves to for THIS run."""
    z = float(entry['z'])
    if not entry.get('plane_tracked'):
        return z
    live = table_z_at(ctx, float(entry['x']), float(entry['y']))
    if live is None or not math.isfinite(live):
        return z
    return float(live)


def _solve_or_raise(
    ctx,
    target_xyz: tuple[float, float, float],
    free_yaw: bool = True,
    roll: float | None = None,
    unreachable_de: str | None = None,
    label: str | None = None,
) -> list[float]:
    """Solve ``target_xyz`` or refuse in German.

    ``unreachable_de`` is the caller's sentence for an unreachable target (B8:
    „bewege zu" / „aufnehmen" / „ablegen bei" name the Ziel or the point, see
    :func:`_unreachable_target_de`); ``None`` keeps the object sentence of the
    composite „Greife" path. Every sentence goes through
    :func:`sim_greifbereich_de`, so the simulator never reads the rig's
    „markierten Greifbereich".

    ``label`` marks a COMMANDED solve: the pose is driven to, so the arm
    model's refinement warning (D42) names it once per target per run
    (:func:`_warn_refinement`). ``None`` — a caller that warns itself (the
    node's jog)."""
    if ctx.ik is None:
        raise WorkflowError(
            'Roboter-Beschreibung nicht verfügbar — der Bewegungsrechner (IK) '
            'konnte nicht gestartet werden. Bitte die Umgebung neu starten.'
        )
    # Workspace floor: never drive the end-effector below the table plane. When
    # a tilted table_plane is calibrated the floor follows the plane at the
    # target (x, y), not the scalar z_table (L1).
    floor_z = _floor_z_at(ctx, target_xyz[0], target_xyz[1])
    if floor_z is not None and float(target_xyz[2]) < floor_z - WORKSPACE_FLOOR_MARGIN_M:
        raise WorkflowError('Zielpunkt liegt unter der Tischebene.')
    seed = ctx.last_arm_joints or _home_joints(ctx)
    solution = ctx.ik.solve(target_xyz=target_xyz, seed=seed, free_yaw=free_yaw, roll=roll)
    if solution is None:
        raise WorkflowError(sim_greifbereich_de(
            ctx, unreachable_de if unreachable_de is not None else _UNREACHABLE_OBJECT_DE))
    if label is not None:
        _warn_refinement(ctx, target_xyz, label)
    return list(solution)


# The object sentence: the composite „Greife" path, whose target IS an object.
_UNREACHABLE_OBJECT_DE = (
    'Position außerhalb des Arbeitsbereichs — bitte das Objekt in den '
    'markierten Greifbereich legen (nicht zu nah am Roboter, nicht zu weit).'
)
# B8: „bewege zu" / „aufnehmen" / „ablegen bei" with an unreachable ZIEL or
# point used to say the object sentence above, which names neither the Ziel nor
# the fix.
_UNREACHABLE_ZIEL_DE = ('Das Ziel „{name}“ liegt außerhalb des Arbeitsbereichs — bitte '
                        'das Ziel neu setzen, nicht zu nah am Roboter und nicht zu weit weg.')
_UNREACHABLE_ZIEL_SIM_DE = ('Das Ziel „{name}“ liegt außerhalb des Arbeitsbereichs — '
                            'bitte das Ziel auf dem Sim-Tisch im Greifbereich neu setzen.')
_UNREACHABLE_POINT_DE = ('Dieser Punkt liegt außerhalb des Arbeitsbereichs — bitte einen '
                         'Punkt im Greifbereich wählen, nicht zu nah am Roboter und nicht '
                         'zu weit weg.')
# The no-approach-room skip. It ends „in den markierten Greifbereich legen." so
# that sim_greifbereich_de can word it for the Sim-Tisch (review-3 MJ-C: the old
# „… in die Mitte des markierten Greifbereichs legen." was left untouched).
_NO_APPROACH_ROOM_DE = (
    'Kein Platz, um von oben anzufahren — über diesem Punkt ist der Arm schon '
    'ganz ausgestreckt. Er könnte das Objekt nur von der Seite anschieben und '
    'würde es umwerfen. Bitte das Objekt etwas weiter zur Mitte hin in den '
    'markierten Greifbereich legen.'
)


def _unreachable_target_de(ctx, dest: Any) -> str | None:
    """The sentence for an unreachable DESTINATION of „bewege zu" /
    „aufnehmen" / „ablegen bei": a Ziel name names the Ziel (worded for the
    mode), a point (list, tuple or dict) says „Dieser Punkt"; anything else
    keeps the object sentence (``None``)."""
    if isinstance(dest, str):
        template = (_UNREACHABLE_ZIEL_SIM_DE if getattr(ctx, 'simulated', False)
                    else _UNREACHABLE_ZIEL_DE)
        return template.format(name=dest)
    if isinstance(dest, (list, tuple, dict)):
        return _UNREACHABLE_POINT_DE
    return None


# How close (metres) the bisected approach height is allowed to converge to the
# grasp height before we accept it. A 2 mm step is below the grasp clearance, so
# the worst-case "shrunk" approach is still a visibly distinct lift above the
# grasp — never an approach that coincides with the grasp.
_APPROACH_BISECT_TOL_M = 0.002

# Smallest APPROACH clearance that still counts as an approach (metres).
#
# The comment above used to be a WISH, not a guarantee: the bisect below can and
# does converge to exactly 0, and the code then returned ``approach == grasp``
# and called it a success. Measured 2026-07-26 through the real OMX solver,
# grasping the shipped 30 mm cube (requested clearance 0.06): 2 / 958 radii in
# [0.020, 0.300] (0.2 %), one band at the very lip of its annulus,
# r ∈ [0.2800, 0.2802] at grasp z = 0.012 (GRASP_CLEARANCE_M); at z = 0.015 it
# shifts to r ∈ [0.2795, 0.2797]. Quote the grasp HEIGHT with any such interval
# or it means nothing. A refused radius need not rise exactly zero — it can rise
# one bisect step: "zero clearance" is the failure MODE, not universally the
# measured value; see
# test_a_real_but_sub_floor_rise_is_refused_not_just_an_exactly_zero_one.
#
# In that state ``above_q == grasp_q`` AND ``lift_q == closed_q``: there is no
# descend and no lift-out, the TCP stays pinned at grasp height for the whole
# „Greife", the arm travels SIDEWAYS into the object at grasp height and knocks
# it over — and ``check_grasp_held`` then reports HELD (the jaws really are
# blocked, just by an object being shoved rather than grasped) so the German
# success line prints. A grasp with no clearance to descend through is not a
# grasp, so we refuse it by name instead of claiming it worked.
#
# WHY 2 mm and not a larger, more physical number: the bisect's own resolution
# is ``_APPROACH_BISECT_TOL_M``, so the smallest non-zero clearance it can even
# REPORT is ~1.9 mm — at or below that, "some clearance" and "no clearance" are
# indistinguishable, and accepting the value would be accepting a number we
# cannot verify. Tying the floor to the tolerance therefore refuses EXACTLY the
# measured non-grasps and nothing else: every radius that previously produced a
# real, non-zero clamped approach still produces the identical one, so the
# reachable band is NOT widened (nor narrowed beyond the non-grasps).
#
# The physically ideal threshold is larger — the fingertips only clear the
# object's top once the clearance reaches ``object_height_m − grasp_depth_m``
# (15 mm for the shipped cube), which would refuse part of an arm's band (a
# COUNT of radii below that threshold is not a fire rate; see
# _APPROACH_WARN_FRAC, where the two were once conflated). That is a PRODUCT
# decision (it removes reach the student can see on the mat), not a
# correctness fix, so it is left to the rig gate; below that clearance the run
# now WARNS instead.
_MIN_APPROACH_CLEARANCE_M = _APPROACH_BISECT_TOL_M

# The clamped-approach warning fires only when the achieved clearance falls below
# this FRACTION of the requested one.
#
# It used to fire on ANY reduction, which on an arm whose 60 mm hover is
# unreachable at every radius means every single grasp. A warning that always
# fires is not a warning, it is noise that teaches students to ignore the log
# strip.
#
# 0.25 is not a taste value: the requested clearance is the recipe's
# ``approach_clear_m`` (0.060 on BOTH shipped catalogs) and the clearance at
# which the fingertips are exactly level with the object's top is
# ``object_height_m − grasp_depth_m`` = 0.030 − 0.015 = 0.015 m — precisely
# 0.25 × 0.060. So the threshold is "the hover no longer clears the object it is
# about to grasp", expressed relative to the request so it tracks a re-tuned
# recipe instead of hard-coding metres.
#
# Measured fire rate on the OMX: 0.8 % — 8 / 965 radii, the outer ~2 mm lip
# (was 6.2 %). So the OMX is far quieter, NOT silent — it still warns at the very lip of its
# annulus, which is correct: that is where its hover really is clamped.
_APPROACH_WARN_FRAC = 0.25


def _max_reachable_rise(
    ctx,
    base_xyz: tuple[float, float, float],
    requested_m: float,
    roll: float | None = None,
    fallback_q: list[float] | None = None,
) -> tuple[float, list[float] | None]:
    """Largest reachable RISE in ``[0, requested_m]`` straight above
    ``base_xyz``, as ``(rise_m, arm_q_at_that_rise)``.

    THE single bisect behind all three "go as high as this arm can" callers —
    the grasp/place approach hover (:func:`_solve_grasp_and_approach`), the
    release rim clearance (:func:`_reachable_release_clearance`) and „hebe an"
    (:func:`lift`). They had three copies of the same loop, which is how the
    approach copy grew a grasp-specific warning that :func:`lift` then emitted
    about a lift (F2).

    Reachability of a fixed XY column is monotone in height (the strict-vertical
    annulus shrinks as z rises), so a bisect between 0 (assumed reachable — every
    caller has already solved its base point) and the requested rise finds the
    maximum. ``fallback_q`` is returned for a rise of 0, i.e. the base point's
    own solution.

    The workspace-floor ``WorkflowError`` is SWALLOWED (a below-table candidate
    is an invalid candidate, not a fatal error — the licence
    ``path_guard._try_via`` already takes). For the two approach callers that is
    provably a no-op: their base point passed ``_solve_or_raise``'s floor check,
    so ``base_z + rise`` with ``rise > 0`` can never be below the floor. For
    ``_reachable_release_clearance`` it is load-bearing — its target may itself
    sit under the table, and at ``rise → 0`` the probe reaches that height."""
    bx, by, bz = (float(v) for v in base_xyz)
    requested = max(0.0, float(requested_m))
    if requested <= 0.0:
        return 0.0, fallback_q

    def _probe(z: float) -> list[float] | None:
        try:
            return _try_solve(ctx, (bx, by, z), roll=roll)
        except WorkflowError:
            return None

    q = _probe(bz + requested)
    if q is not None:
        return requested, q
    # The annulus shrank at this height — bisect down toward the base point.
    # ``lo`` is always reachable (the base point, proven by the caller); ``hi``
    # is the unreachable requested height.
    lo, hi = 0.0, requested
    best_q, best_rise = fallback_q, 0.0
    while hi - lo > _APPROACH_BISECT_TOL_M:
        mid = 0.5 * (lo + hi)
        q = _probe(bz + mid)
        if q is not None:
            lo, best_q, best_rise = mid, q, mid
        else:
            hi = mid
    return best_rise, best_q


def _solve_grasp_and_approach(
    ctx,
    grasp_xyz: tuple[float, float, float],
    approach_height_m: float,
    roll: float | None = None,
    refuse_without_clearance: bool = True,
    purpose: str = 'grasp',
    unreachable_de: str | None = None,
    label: str = 'Ziel',
) -> tuple[list[float], list[float]]:
    """Solve the GRASP first, then the APPROACH derived from the reachable
    envelope. Returns ``(grasp_arm_q, approach_arm_q)``.

    HIGH-5 fix: the strict-vertical reach annulus SHRINKS with height, so at the
    outer ring a target whose GRASP is reachable can have its
    ``+approach_height_m`` approach pose fall outside the annulus. The old code
    solved the approach FIRST and refused the whole pickup/drop ("Arbeitsbereich")
    even though the object was graspable. Instead we:

      1. Solve the grasp. If THAT is unreachable, refuse (the object really is
         out of the workspace) — ``_solve_or_raise`` raises the German message.
      2. Try the full requested approach height. If reachable, use it.
      3. Otherwise bisect the lift between the grasp height and the requested
         approach height down to the MAX reachable lift, so the arm still
         approaches from above — just by a smaller, reachable amount — rather
         than refusing a graspable object.
      4. But for a GRASP, a clearance at or below ``_MIN_APPROACH_CLEARANCE_M``
         is NOT an approach: there is nothing to descend through, the whole
         „Greife" would be a lateral slide into the object at grasp height, and it
         would report success. That case is refused by name (see the constant for
         the measurement and for why the floor is the bisect's own resolution).

    An unreachable GRASP, and a grasp with no room to approach from above, are
    refused. Everything in between is clamped — and only reported to the student
    when the clamp is consequential (``_APPROACH_WARN_FRAC``).

    ``purpose`` selects whose WORDING the step-3 clamp warning uses, and
    ``'place'`` suppresses it outright. The text names „Greifpunkt", „Anfahrhöhe"
    and „wenn der Greifer das Objekt beim Anfahren berührt" — all of which are
    about arriving at an object that is still on the table, none of which is true
    of a PLACE, where the object is already in the jaws. The ``_APPROACH_WARN_FRAC``
    threshold is derived from grasp geometry too (``object_height_m −
    grasp_depth_m`` = 0.25 × ``approach_clear_m``) and has no meaning for a place,
    whose 0.06 approach is stacked on an ALREADY-bisected release clearance.
    Measured 2026-09-07 over the pick band, target z = 0, counting successful
    places that printed the grasp wording: omx_full 8 / 109 = 7.3 %, and on an
    arm with a low top-down ceiling most of every placement. The meaningful place-side signal already exists and is
    correctly worded: ``_reachable_release_clearance``'s „Ablegehöhe … reduziert".
    This is the same defect class ``lift`` was split out of this helper to fix
    (F2); ``drop_at`` was left on it.

    ``refuse_without_clearance=False`` keeps step 4 OFF, and ``drop_at`` is the
    one caller that sets it. A PLACE has neither half of the harm the refusal
    exists to prevent: the object is already in the jaws (nothing to knock over by
    arriving sideways) and nothing claims a grasp succeeded. Its clearance is
    additionally documented as OPTIONAL — the hard requirement is placing the
    object AT the target — and refusing a place over a missing rim clearance is
    precisely the regression the 2026-07-26 release-clearance bisect removed
    (measured: it costs the whole place to save 1.6 mm of clearance at the OMX
    outer ring, and most of the pick band on an arm with a low top-down
    ceiling). Re-introducing it here would undo that fix.

    ``unreachable_de`` is handed to :func:`_solve_or_raise` (B8): the caller's
    sentence for an unreachable grasp/drop point, ``None`` for the object one.
    ``label`` names the grasp/drop point in the refinement warning (D42).
    """
    gx, gy, gz = (float(v) for v in grasp_xyz)
    grasp_arm_q = _solve_or_raise(ctx, (gx, gy, gz), roll=roll,
                                  unreachable_de=unreachable_de, label=label)

    requested = max(0.0, float(approach_height_m))
    best_lift, best_q = _max_reachable_rise(
        ctx, (gx, gy, gz), requested, roll=roll, fallback_q=grasp_arm_q)
    if best_lift >= requested:
        # Fast path: the full requested approach height was reachable.
        return grasp_arm_q, best_q

    if (refuse_without_clearance and requested > 0.0
            and best_lift <= _MIN_APPROACH_CLEARANCE_M):
        # GraspSkip, not the base WorkflowError: this is POSITIONAL and
        # per-instance — exactly GraspSkip's documented contract ("the selected
        # object can't be grasped right now … but OTHER instances may be fine").
        # The zero-clearance bands are the innermost and outermost rings of the
        # pick band, and `_select_nearest_reachable` sorts by distance, so a cube
        # pushed near the base is picked FIRST: a hard abort there would kill a
        # 3-cube program over one badly-placed cube while a perfectly good one sat
        # at mid-band. A standalone „Greife" / „fahre über" still fails loud
        # (GraspSkip IS a WorkflowError) with this exact message.
        raise GraspSkip(sim_greifbereich_de(ctx, _NO_APPROACH_ROOM_DE))
    if purpose == 'grasp' and best_lift < _APPROACH_WARN_FRAC * requested:
        # PLACE deliberately excluded — see the ``purpose`` note in the docstring.
        ctx.log(
            f'[WARNUNG] Anfahrhöhe auf {best_lift * 1000:.0f} mm über dem '
            f'Greifpunkt verkleinert (gewünscht: {requested * 1000:.0f} mm) — '
            'höher kommt der Arm über dieser Stelle nicht. Wenn der Greifer das '
            'Objekt beim Anfahren berührt, das Objekt weiter in die Mitte des '
            'Greifbereichs legen.'
        )
    return grasp_arm_q, best_q


def _reachable_release_clearance(
    ctx,
    target_xyz: tuple[float, float, float],
    requested_m: float,
    roll: float | None = None,
) -> float:
    """Largest RELEASE clearance in ``[0, requested_m]`` whose pose is reachable
    above ``target_xyz``. Same shape as the approach bisect above, and for the
    same reason.

    ``drop_at`` releases ``DROP_HEIGHT_M`` ABOVE the target so the jaws clear a
    container rim. That clearance is OPTIONAL — the hard requirement is placing
    the object AT the target — but the old code baked it into the solved point,
    so an unreachable +clearance refused an otherwise perfectly placeable target.

    On the OMX that never showed: its ceiling is ~0.25 m, so target+0.05 is
    reachable everywhere and this returns ``requested_m`` on the fast path,
    byte-identical to before. On an arm with a low top-down ceiling
    „lege ab bei (Position von X)" stacks TWO clearances — `object_position`
    already returns the GRASP height (0.015 for a 30 mm cube) and the release
    adds 0.05 on top — which can leave only a narrow band of the pick area
    reachable, refusing everywhere else on what is the most natural thing a
    student writes.

    Bisecting keeps the FULL rim clearance wherever it is reachable (so nothing
    regresses mid-band) and shrinks it only where the geometry forces it. A
    clearance of 0 is not a failure mode: it releases at exactly the height the
    object was gripped from, which is precisely right for placing back onto a
    flat surface — only a deep container wants more, and that is what the German
    warning tells the student.
    """
    requested = max(0.0, float(requested_m))
    if requested <= 0.0:
        return 0.0
    # Same bisect as the approach hover — ``_max_reachable_rise`` owns it (and
    # swallows the workspace-floor error, which is load-bearing HERE: the drop
    # target may itself sit under the table and at ``rise → 0`` the probe reaches
    # exactly that height, so a raise would start refusing a path that previously
    # accepted it at +clearance. The single refusal point stays the
    # ``_solve_grasp_and_approach`` call below, with its own message).
    clearance, _q = _max_reachable_rise(ctx, target_xyz, requested, roll=roll)
    if clearance >= requested:
        return requested
    # Warn only when the reduction is CONSEQUENTIAL, the same rule (and the same
    # fraction) ``_APPROACH_WARN_FRAC`` applies to the approach hover. This used
    # to fire on ANY reduction, i.e. on every place whose rim clearance was
    # clamped even by a millimetre — on a low-ceiling arm, a third of all
    # successful places. A rim clearance that
    # came back at, say, 45 of the requested 50 mm still clears a container rim;
    # one that came back at 5 mm does not, and THAT is what the sentence is for.
    if clearance >= _APPROACH_WARN_FRAC * requested:
        return clearance
    ctx.log(
        f'[WARNUNG] Ablegehöhe auf {clearance * 1000:.0f} mm über dem Ziel '
        f'reduziert (angefordert: {requested * 1000:.0f} mm) — höher ist an '
        'dieser Stelle nicht erreichbar. Zum Ablegen IN einen Behälter das Ziel '
        'näher an den Roboter legen.'
    )
    return clearance


def _try_solve(
    ctx,
    target_xyz: tuple[float, float, float],
    roll: float | None = None,
) -> list[float] | None:
    """Solve ``target_xyz`` like ``_solve_or_raise`` but return ``None`` (rather
    than raising) when the point is unreachable — used by the approach-height
    bisection where an unreachable lift is an expected, recoverable outcome.

    The workspace-floor refusal still RAISES: an approach point can never be
    below the table (it is always above the grasp), so hitting the floor here
    is a genuine error, not an annulus-edge case to clamp.
    """
    floor_z = _floor_z_at(ctx, target_xyz[0], target_xyz[1])
    if floor_z is not None and float(target_xyz[2]) < floor_z - WORKSPACE_FLOOR_MARGIN_M:
        raise WorkflowError('Zielpunkt liegt unter der Tischebene.')
    if ctx.ik is None:
        raise WorkflowError(
            'Roboter-Beschreibung nicht verfügbar — der Bewegungsrechner (IK) '
            'konnte nicht gestartet werden. Bitte die Umgebung neu starten.'
        )
    seed = ctx.last_arm_joints or _home_joints(ctx)
    solution = ctx.ik.solve(target_xyz=target_xyz, seed=seed, roll=roll)
    return None if solution is None else list(solution)


def _is_greifziel(value: Any) -> bool:
    """True when ``value`` is a Greifziel — the ``Detection`` that
    ``perception_blocks.find_object`` returns (or its dict shape).

    Deliberately structural, not an isinstance check: the handlers accept test
    doubles and the sim's own detections, and ``perception.Detection`` is not
    importable from here without a cycle. A Greifziel is the ONLY value that
    carries a ``world_xyz_m`` slot; a destination NAME is a str, a „Position
    von" is a plain ``{x, y, z}`` dict, a pinned destination is a dict with a
    ``label`` — none of them has it."""
    if isinstance(value, dict):
        return 'world_xyz_m' in value
    if hasattr(value, 'world_xyz_m'):
        return True
    # A Greifziel always carries the recipe extras find_object baked onto it
    # (tag_yaw / gripper_close_rad / approach_clear_m). Accepting that shape too
    # keeps every Detection double working, and no non-Greifziel value a student
    # can produce has it: a „Position von" is a plain dict, a destination is a
    # str, and a number/text/list has no attributes at all.
    return isinstance(getattr(value, 'extras', None), dict)


# German wording for a Greifziel handed to a block that takes a DESTINATION.
# Named per block so the message can say what to press instead.
_GREIFZIEL_IN_DESTINATION_DE = {
    'aufnehmen': (
        'Ein Greifziel gehört nicht in „aufnehmen" — dieser Block fährt zu '
        'einem gepinnten Ziel und greift dort blind von oben. Für ein '
        'gefundenes Objekt bitte „Greife <Typ>" benutzen oder „fahre über" → '
        '„senke auf" → „schließe um" → „hebe an".'
    ),
    # F5: „Position von <Ziel>" is NOT recommended here: it drives sideways to
    # the cube's grasp height with the fixed jaw roll, the blind move this
    # refusal exists to prevent — and it is refused here itself now (M6,
    # _POSITION_VON_IN_DESTINATION_DE).
    'bewege zu': (
        'Ein Greifziel gehört nicht in „bewege zu" — dieser Block fährt zu '
        'einem gepinnten Ziel. Für ein gefundenes Objekt bitte „fahre über" '
        'benutzen.'
    ),
    'ablegen bei': (
        'Ein Greifziel gehört nicht in „ablegen bei" — dieser Block legt an '
        'einem gepinnten Ziel ab. Wenn du an der Stelle eines gefundenen '
        'Objekts ablegen willst, bitte „Position von <Ziel>" hier einsetzen.'
    ),
}


def _is_position_von(value: Any) -> bool:
    """True when ``value`` is what „Position von <Ziel>" answers: a plain
    ``{x, y, z}`` dict with no ``world_xyz_m`` (M6).

    In a Blockly run this shape has exactly ONE producer,
    ``perception_blocks.object_position`` (pinned by
    test_greifziel_socket_contract). A text program's point is a list/tuple on
    the wire and in the handler, carries no provenance and is never judged
    here."""
    return (isinstance(value, dict)
            and all(k in value for k in ('x', 'y', 'z'))
            and 'world_xyz_m' not in value)


# M6, owner decision OQ-1 A: „Position von <Ziel>" is the found object's centre
# at GRASP height. „aufnehmen" grasps it blindly from above without the object's
# rotation and too high (measured: fingertip 27.0 mm, roll joint ±1.571 rad,
# where „Greife" closes at 15.0 mm with the tag's own roll); „bewege zu" drives
# the open gripper sideways into the object. „ablegen bei" keeps accepting it.
_POSITION_VON_IN_DESTINATION_DE = {
    'aufnehmen': (
        '„Position von <Ziel>" gehört nicht in „aufnehmen" — dieser Block greift '
        'blind von oben, ohne die Drehung des Objekts zu kennen, und packt es zu '
        'hoch. Für ein gefundenes Objekt bitte „Greife <Typ>" benutzen oder „fahre '
        'über" → „senke auf" → „schließe um" → „hebe an".'
    ),
    'bewege zu': (
        '„Position von <Ziel>" gehört nicht in „bewege zu" — der Greifer würde '
        'seitlich in das Objekt fahren. Um über ein gefundenes Objekt zu fahren, '
        'bitte „fahre über" benutzen; „Position von" passt in „ablegen bei".'
    ),
}


def _refuse_greifziel(value: Any, block_de: str) -> None:
    """Refuse a Greifziel handed to a DESTINATION socket.

    The three destination blocks („aufnehmen", „bewege zu", „ablegen bei")
    carry NO Blockly ``check`` on their value input, so a Greifziel — which
    ``find_object`` outputs as type 'Greifziel' — connects to them with a single
    drag. ``_resolve_target`` then happily reads its ``world_xyz_m``, and the
    block does the WRONG thing silently. Measured 2026-09-08 with the real OMX
    solver, tag yaw 1.1 rad, the object ON the arm's +x axis (base_yaw = 0) at
    its own band radius, against the split blocks' correct answer for the SAME
    detection — the ROLL JOINT:

        arm            correct (split)                pickup(Greifziel)
        omx_full       z 0.0150  q_roll +0.4708       z 0.0270  q_roll +1.5708

    i.e. +12.0 mm of descend height (``GRASP_CLEARANCE_M`` added on top of a z
    that IS already the grasp band) and — because pickup(Greifziel) never sees
    the tag yaw — a wrist error of exactly THAT YAW, 1.1 rad = 63.03°. So: a
    blind grasp on the wrong axis, at the wrong height, reported as success, on
    a 30 mm cube that grips 3 mm below its top. ``move_to(Greifziel)`` likewise
    ends at EE z = 0.0150, i.e. it drives LATERALLY at cube height.

    Refused rather than silently re-interpreted. „Position von <Ziel>" returns a
    plain ``{x, y, z}`` at the object's grasp height, which drives the same
    blind motion: „aufnehmen" and „bewege zu" refuse it too
    (``_is_position_von``, M6, owner decision OQ-1 A), and only „ablegen bei"
    accepts it — releasing where a found object lies is its intended use."""
    if _is_greifziel(value):
        raise WorkflowError(_GREIFZIEL_IN_DESTINATION_DE[block_de])
    if block_de in _POSITION_VON_IN_DESTINATION_DE and _is_position_von(value):
        raise WorkflowError(_POSITION_VON_IN_DESTINATION_DE[block_de])


# F22 / N5: ONE sentence for a Ziel name this run does not know, whichever path
# met it — the Blockly reference block (``destinations.destination_ref``) and a
# text program's ``robot.move_to("X")`` (this module's ``_resolve_target``) used
# to say two different things, neither of them where a Ziel is made. The
# simulator has no scene camera, so there the remedy is the Sim-Tisch.
_UNKNOWN_DESTINATION_DE = ('Das Ziel „{name}" gibt es in diesem Programm nicht — '
                           'lege es in der Sammlung unter „Ziele" an ({how}).')
_UNKNOWN_DESTINATION_HOW_RIG_DE = 'Vormachen oder Klick in die Szenen-Kamera'
_UNKNOWN_DESTINATION_HOW_SIM_DE = 'im Simulator: auf den Tisch tippen'


def unknown_destination_de(ctx, name: Any) -> str:
    """The German refusal for an unknown Ziel ``name``, worded for the mode."""
    how = (_UNKNOWN_DESTINATION_HOW_SIM_DE if getattr(ctx, 'simulated', False)
           else _UNKNOWN_DESTINATION_HOW_RIG_DE)
    return _UNKNOWN_DESTINATION_DE.format(name=name, how=how)


# N10: in the simulator the find-failure wording of a move that got no
# Greifziel says WHERE the Greifbereich is — on the Sim-Tisch; there is no
# „markierten" area drawn on a real mat there.
_MARKED_GREIFBEREICH_DE = 'in den markierten Greifbereich'
_SIM_GREIFBEREICH_DE = 'in den Greifbereich auf dem Sim-Tisch'


def sim_greifbereich_de(ctx, text: Any) -> Any:
    """``text`` with the rig's „markierten Greifbereich" worded for the
    simulator when the run is simulated; unchanged otherwise (and for a
    non-string)."""
    if not isinstance(text, str) or not getattr(ctx, 'simulated', False):
        return text
    return text.replace(_MARKED_GREIFBEREICH_DE, _SIM_GREIFBEREICH_DE)


# Spec 40 S7: the ONE sentence where a block or the jog needs the grasp height
# and the run has none (it replaced every sentence that sent a student to the
# removed touch-off step).
CALIBRATION_FIRST_DE = 'Bitte zuerst die Kalibrierung abschließen (Roboter Studio → Kalibrierung).'
# The two camera sentences of _resolve_target, worded for the tower calibration
# (the Kalibrierung panel's „Erneut prüfen" is the mat check, „Arm-Check
# starten" the arm check): a run without the camera calibration, and a complete
# calibration whose projection of this object failed.
CAMERA_NOT_CALIBRATED_DE = ('Die Szenen-Kamera ist noch nicht kalibriert — bitte zuerst den Arm-Check '
                            'starten (Roboter Studio → Kalibrierung).')
PROJECTION_FAILED_DE = ('Die Position dieses Objekts lässt sich mit der aktuellen Kamera-Kalibrierung nicht '
                        'auf den Tisch umrechnen — bitte die Kalibrierung erneut prüfen und, wenn das nicht '
                        'hilft, den Arm-Check starten (Roboter Studio → Kalibrierung).')


def _resolve_target(value: Any, ctx) -> tuple[float, float, float]:
    """Turn an evaluated input value into a base-frame (x, y, z) point.

    Accepts: a destination name (str → looked up in ``ctx.destinations``),
    a destination dict, a Detection instance, or an ``(x, y, z)`` tuple.
    """
    if value is None:
        raise WorkflowError('Block hat kein Ziel erhalten.')
    if isinstance(value, str):
        if value not in ctx.destinations:
            raise WorkflowError(unknown_destination_de(ctx, value))
        d = ctx.destinations[value]
        # The pin's height is re-asked here rather than trusted from storage —
        # see resolve_destination_z. This is the ONE run-time read of a named
        # destination, so it is where the plane in force gets to speak.
        return float(d['x']), float(d['y']), resolve_destination_z(ctx, d)
    if isinstance(value, dict):
        if 'world_xyz_m' in value and value['world_xyz_m'] is not None:
            x, y, z = value['world_xyz_m']
            return float(x), float(y), float(z)
        if all(k in value for k in ('x', 'y', 'z')):
            return float(value['x']), float(value['y']), float(value['z'])
    if hasattr(value, 'world_xyz_m') and value.world_xyz_m is not None:
        x, y, z = value.world_xyz_m
        return float(x), float(y), float(z)
    if isinstance(value, (list, tuple)) and len(value) == 3:
        return float(value[0]), float(value[1]), float(value[2])
    # A Detection whose world_xyz_m is still None reached a motion block.
    # perception_blocks._attach_named_world leaves it None (silently — so the
    # see/count blocks keep working) when the calibration is incomplete:
    # ctx.z_table / scene_intrinsics / scene_extrinsics is missing. Name the
    # exact missing step instead of the generic "could not evaluate" message,
    # so the student knows to finish the calibration rather than re-running the
    # detect block. (Both the dict shape with a None world_xyz_m and the
    # Detection object shape land here.)
    has_world_key = (
        (isinstance(value, dict) and 'world_xyz_m' in value)
        or hasattr(value, 'world_xyz_m')
    )
    if has_world_key:
        # Distinguish the two reasons world_xyz_m is unset so the student fixes
        # the RIGHT step. The camera→table projection needs intrinsics +
        # extrinsics + the board surface height; the grasp DESCEND additionally
        # needs the grasp height z_table. With per-rig intrinsics now
        # mandatory (#1), "camera not calibrated" is the common early case and
        # must not be mislabelled as a missing table measurement.
        cam_uncalibrated = (
            getattr(ctx, 'scene_intrinsics', None) is None
            or getattr(ctx, 'scene_extrinsics', None) is None
            or getattr(ctx, 'board_table_z', None) is None
        )
        if cam_uncalibrated:
            raise WorkflowError(CAMERA_NOT_CALIBRATED_DE)
        # FOURTH cause, and it used to be misattributed to the third: the
        # calibration is COMPLETE and the camera→table projection itself failed
        # (a ray parallel to the table plane, a degenerate extrinsic, a corner
        # behind the camera). `_attach_named_world` `continue`s on a None from
        # project_pixel_to_table, leaving world_xyz_m unset — indistinguishable
        # here from "never projected". Measured 2026-09-07 with intrinsics,
        # extrinsics AND board_table_z all present: „sehe ich" → True, „Anzahl"
        # → 1, and „finde"/„Greife" asked for the missing grasp height — a
        # calibration step the student had already done. The perception side
        # now stamps the reason on the detection so this branch can tell the
        # two apart.
        reason = None
        if isinstance(value, dict):
            extras = value.get('extras')
        else:
            extras = getattr(value, 'extras', None)
        if isinstance(extras, dict):
            reason = extras.get('world_error')
        if reason == 'projection':
            raise WorkflowError(PROJECTION_FAILED_DE)
        raise WorkflowError(CALIBRATION_FIRST_DE)
    raise WorkflowError('Ziel-Wert konnte nicht ausgewertet werden.')


# Arrival tolerance for the workflow-side Grundstellung check. Deliberately the
# SAME 0.30 rad the Feetech driver's boot-home verifier uses
# (feetech_arm_node.BOOT_HOME_VERIFY_TOL_RAD) and the same value the OMX
# entrypoint's Phase-3 verifier uses — one number for "did the arm actually get
# where it was told", not three.
HOME_ARRIVAL_TOL_RAD = 0.30


def _warn_if_home_not_reached(ctx) -> None:
    """Emit ONE German [WARNUNG] if the arm did not actually arrive at HOME.

    WARN-ONLY, and never re-sends. The driver already owns the re-send (its
    boot-home verifier retries once from the MEASURED pose); duplicating that
    here would mean two writers racing the same rail. And a workflow may be
    stopping legitimately, in which case not arriving is correct — raising would
    turn a clean stop into an error.

    Best-effort throughout: no joint source, a short readback or a raising
    getter all mean "cannot tell", and a diagnostic must never break a home.
    """
    getter = getattr(ctx, 'get_follower_joints', None)
    log = getattr(ctx, 'log', None)
    if not callable(getter) or not callable(log):
        return
    try:
        actual = getter()
    except Exception:  # noqa: BLE001 — a diagnostic never breaks the move
        return
    n = _n(ctx)
    if not actual or len(actual) < n:
        return
    target = _home_joints(ctx)
    try:
        worst = max(abs(float(actual[i]) - float(target[i])) for i in range(n))
    except (TypeError, ValueError):
        return
    if not math.isfinite(worst) or worst <= HOME_ARRIVAL_TOL_RAD:
        return
    log('[WARNUNG] Der Arm hat die Grundstellung nicht ganz erreicht '
        f'(Abweichung {worst:.2f} rad). Bitte prüfen, ob etwas im Weg steht.')


@moves_the_arm
def home(ctx, args: dict[str, Any]) -> None:
    _require_seeded_start_pose(ctx)
    q_start = ctx.last_full_joints
    # CARRY the current gripper state (index 5) instead of forcing it open.
    # Behavior change (deliberate): `home` used to hardcode GRIPPER_OPEN_RAD, so
    # a `pickup` (closed) followed by `home` opened the gripper mid-flight and
    # DROPPED the held object — the flagship tutorial does exactly pickup→home.
    # Every other motion handler already carries last_full_joints[5]; home now
    # matches, so a held object stays held across a home. Use `open_gripper`
    # explicitly to release.
    q_end = _home_joints(ctx) + [q_start[_n(ctx)]]
    # TRANSIT (whole-arm move to the Grundstellung).
    #
    # The route is PLANNED first (home_planner), then each leg published through
    # safe_move so it still gets the Sperrzone reroute, the velocity floor and
    # the global Tempo exactly as before. Straight to safe_move was NOT enough:
    # with no zones drawn safe_move is a pass-through, so the joint-space line
    # was judged by nothing — and HOME is outside the solver's image, so the
    # Cartesian workspace floor in _solve_or_raise can never see it either.
    # Measured: that line drove a link up to 167.9 mm BELOW the table in roughly
    # 1 in 100 attainable start poses.
    #
    # The OMX (no link-box table) is judged too since 2026-09-13 (owner-approved):
    # plan_floor_checked_home_route adds a point-model floor rung over
    # ik.link_points — direct when the line clears the table (every grasp/tap pose
    # measured), else a straight-up lift first, else the German refusal. A
    # profile-less ctx or a solver without link_points still gets one direct leg.
    #
    # `home` is a pure Blockly block (handlers/__init__ `edubotics_home`), never
    # an un-catchable recovery/teardown, so the planner's German refusal is safe
    # to raise here.
    from physical_ai_server.workflow import home_planner
    legs = home_planner.plan_floor_checked_home_route(ctx, q_start, q_end,
                                                      DEFAULT_HOME_DURATION_S)
    if getattr(ctx, 'fixture_guard', None) is not None:
        # The camera tower: every leg of the route judged before the first.
        _guarded_route(ctx, legs, says=home_planner.tower_home_refusal)
    else:
        for leg_start, leg_end, leg_dur in legs:
            safe_move(ctx, leg_start, leg_end, leg_dur)
    ctx.last_arm_joints = _home_joints(ctx)
    ctx.last_full_joints = q_end
    _warn_if_home_not_reached(ctx)


@moves_the_arm
def go_to_observation_pose(ctx) -> None:
    """Move the arm to the observation pose (out of the scene-cam view) so the
    named-object loop's re-detection between passes isn't occluded by the arm.
    Carries the current gripper state (index 5) so a held object is NOT dropped.
    Used by the interpreter's ``edubotics_while_visible`` branch, by the grasp's
    retry and by :func:`clear_view`."""
    _require_seeded_start_pose(ctx)
    q_start = ctx.last_full_joints
    arm = _observe_joints(ctx)
    q_end = arm + [q_start[_n(ctx)]]
    # TRANSIT (whole-arm retreat out of the scene-cam view) — same class of move
    # as `home`, and by default the same TARGET (`_observe_joints` falls back to
    # HOME), so it gets the same treatment: plan the route, then publish each leg
    # through safe_move for the Sperrzone reroute + velocity floor + Tempo.
    # Without this the retreat is the identical unjudged joint-space line `home`
    # was, and it runs on every pass of a „Solange … sichtbar" loop.
    # No zones and no link-box table → one leg, byte-identical to before.
    #
    # Every caller (interpreter `edubotics_while_visible` loop body, the
    # grasp_object retry branch in perception_blocks.py, `clear_view`) runs on a
    # path where a WorkflowError propagates as a normal German error — NONE is a
    # `finally`/un-catchable teardown — so a refusal here is safe (it ends the
    # run/loop cleanly, the intended "trapped arm" behavior).
    #
    # With the run's tower guard the route is the LADDER of spec 40 S6.4
    # (decisions C2, D57 Q2): this route when the guard passes every leg of it,
    # else via HOME (its floor-checked way there, then HOME → OBS). Leaving OBS
    # again is the next block's ordinary move, whose ``safe_move`` carries the
    # same second rung.
    from physical_ai_server.workflow import home_planner
    legs = home_planner.plan_home_route(ctx, q_start, q_end,
                                        DEFAULT_MOVE_DURATION_S)
    if getattr(ctx, 'fixture_guard', None) is not None:
        home = _home_joints(ctx) + [q_start[_n(ctx)]]

        def via_home():
            if _same_pose(arm, home[:_n(ctx)]):
                return None
            return (list(home_planner.plan_floor_checked_home_route(
                        ctx, q_start, home, DEFAULT_HOME_DURATION_S, log=lambda _text: None))
                    + list(home_planner.plan_home_route(
                        ctx, home, q_end, DEFAULT_MOVE_DURATION_S, log=lambda _text: None)))
        _guarded_route(ctx, legs, second_rung=via_home)
    else:
        for leg_start, leg_end, leg_dur in legs:
            safe_move(ctx, leg_start, leg_end, leg_dur)
    ctx.last_arm_joints = arm
    ctx.last_full_joints = q_end


# ── the arm before the tower camera ──────────────────────────────────────────
# The tower camera looks over the arm onto the mat: at the Grundstellung the arm
# stands before 18 % (V1) and 23 % (OMX) of the printed zone, over a Ziel before
# 14 % and 22 %, at the observation pose before nothing
# (test_ordinary_lesson.py). A cube there is simply not in the picture. The
# program takes the arm away, never the robot by itself (owner decision
# 2026-12-27).
#
# Rest after the arm left the picture, so that the next frame shows it gone (the
# „Solange sichtbar" loop's WHILE_SETTLE_S).
_PICTURE_SETTLE_S = 0.2


@moves_the_arm
def clear_view(ctx, args: dict[str, Any]) -> None:
    """„Arm aus dem Bild fahren" — the arm at the observation pose, out of the
    tower camera's picture, the gripper as it is. When it stands there already
    nothing moves, so a loop may ask for it on every pass."""
    _require_seeded_start_pose(ctx)
    if not is_out_of_the_picture(ctx):
        go_to_observation_pose(ctx)
    _settle(ctx, _PICTURE_SETTLE_S)


def is_out_of_the_picture(ctx) -> bool:
    """Whether the arm stands at the observation pose."""
    return _is_at(ctx, _observe_joints(ctx), 1e-6)


_CLAW_BESIDE_TOWER_DE = ('Neben dem Kamera-Turm hat der Greifer keinen Platz für diese Bewegung — '
                         'der Arm fährt dafür in die Grundstellung.')


def _move_claw(ctx, claw_rad: float, tempo: float | None = None) -> bool:
    """Open or close the claw where the arm stands (gripper-only, no transit).
    At the observation pose, beside the tower, the guard may refuse that (the V1
    without an arm check): the arm then goes to the Grundstellung for it and
    STAYS there. True when it did."""
    n = _n(ctx)
    guard = getattr(ctx, 'fixture_guard', None)
    q_start = ctx.last_full_joints
    q_end = q_start[:n] + [claw_rad]
    went_home = (guard is not None and home_from_observation(ctx, q_start) is not None
                 and tower_leg_verdict(guard, q_start, q_end, n) is not None)
    if went_home:
        ctx.log(_CLAW_BESIDE_TOWER_DE)
        home(ctx, {})
        q_start = ctx.last_full_joints
        q_end = q_start[:n] + [claw_rad]
    _publish_motion_t(ctx, q_start, q_end, DEFAULT_GRIPPER_DURATION_S, tempo)
    ctx.last_full_joints = q_end
    return went_home


@moves_the_arm
def open_gripper(ctx, args: dict[str, Any]) -> None:
    _require_seeded_start_pose(ctx)
    went_home = _move_claw(ctx, _gripper_open(ctx))
    # The gripper is empty now, so whatever was carried is released HERE — and
    # the robot DOES know where it was standing when it let go. The reclaim's
    # reference is a COMMANDED point, and ``last_full_joints`` is exactly that:
    # the pose this module has commanded, updated one line above. FK it (see
    # ``_current_tool_xy``) so „öffne Greifer" records the same kind of reference
    # „ablegen bei" does, and a student who then moves the object gets it grabbed
    # again.
    #
    # THIS USED TO STORE ``None`` UNCONDITIONALLY, on the reasoning that running
    # FK here was a dependency not worth adding. That reasoning was wrong and the
    # hole it left was two blocks wide: measured 2026-09-14, „Greife Würfel" →
    # „öffne Greifer" (instead of „ablegen bei") left that cube unreclaimable for
    # the rest of the run, at any distance — ``claim_release_xy[tag] = None``
    # makes the ``tag in release_xy`` branch TRUE and then fails every comparison.
    # The split path ending „öffne Greifer" → „merke … als erledigt" is the same
    # shape. FK is not a new dependency here either: this module already calls
    # ``ctx.ik.fk`` in ``_is_straight_down`` and in ``lift``.
    #
    # ``None`` is still the answer whenever FK cannot say, and
    # ``note_object_released(ctx, None)``'s documented meaning — „released
    # somewhere the robot did not aim for", which fails the reclaim CLOSED — is
    # unchanged and still reached from there. Never guess a position: a wrong
    # reference would re-grasp an object nobody touched.
    note_object_released(ctx, _current_tool_xy(ctx))
    if went_home:
        go_to_observation_pose(ctx)


@moves_the_arm
def close_gripper(ctx, args: dict[str, Any]) -> None:
    _require_seeded_start_pose(ctx)
    went_home = _move_claw(ctx, _gripper_closed(ctx))
    # Record the COMMANDED close for the per-object grasp-held threshold (only
    # the close paths write this — see _held_threshold_rad).
    ctx.last_commanded_close_rad = _gripper_closed(ctx)
    if went_home:
        go_to_observation_pose(ctx)


# ── Positions: the taught ARM pose (owner decisions Q2, Q9, Q12) ────────────
# A Position is what „Position vormachen" teaches: the arm's own joint angles,
# not only a point. „bewege zu <Position>" drives there in JOINT space — the
# old path re-solved the stored point with the fixed jaw roll, which refuses
# most taught Positions on the V1 (its HOME and many taught poses are outside
# the strict-vertical image) and picked another wrist on the OMX.
#
# THE ONE PREDICATE is ``is_position`` (spec principle 8): a payload entry
# whose ``kind`` is 'pose', on the entry IN FORCE for that name this run. Only
# the payload parser keeps ``kind``; a program's own pin/current statement
# replaces the entry with one that has none, so its result is a Ziel — and so
# is everything the robot writes by itself (``destination_current``, the
# capture service, ``_persisted_destinations``). Q12: „setze X = aktuelle
# Position" stays a Ziel.
#
# The joint route is GATED twice. By profile: only a profile in
# ``_POSITION_JOINT_PROFILES`` takes it; any other keeps the point path without
# a word. By robot: the
# joints are used only for a pose taught on THIS arm (``robot_type`` equals the
# profile's ``data_robot_type`` AND ``joint_names`` equals its joint names,
# gripper included — the strict form of ``armProfile.ghostJointsFromEntry``).
# Anything else takes the point path with one German [WARNUNG] per name and
# run. A Position without joints (taught before they were captured) takes the
# point path silently.
#
# Rule §2 (owner-signed, Q2): the joint-space line is judged by the SAME floor
# ladder as the Grundstellung (``home_planner``), planned and published under
# ONE hold of the motion lock (M2), each leg through ``safe_move`` for the
# Sperrzonen. The gripper is CARRIED like on every „bewege zu" (C1).
_POSITION_JOINT_PROFILES = ('omx_full', 'omx_follower', 'v1_studio')
# A taught joint value may sit this far outside the arm's limit (servo readback
# noise at a hard stop) and is then clamped; beyond it the Position is refused.
_POSITION_LIMIT_TOL_RAD = 0.005
_POSITION_OTHER_ROBOT_DE = (
    '[WARNUNG] Die Position „{name}" wurde an einem anderen Roboter vorgemacht — '
    'der Arm fährt nur zu ihrem Punkt, nicht in ihre Armstellung.'
)
_POSITION_OUT_OF_LIMITS_DE = (
    'Die Position „{name}" liegt außerhalb der Gelenkgrenzen dieses Arms.'
)
_POSITION_FLOOR_DE = (
    'Der Weg zur Position „{name}" würde durch die Tischebene führen — '
    'bitte die Position etwas höher neu vormachen.'
)
# Fix round (owner): a Position whose taught pose ITSELF lies below this rig's
# table is refused before any route is planned — the reversed rung would
# otherwise let the target set its own floor allowance and drive there.
_POSITION_BELOW_TABLE_DE = (
    'Die Position „{name}" liegt unter der Tischebene — '
    'bitte die Position an diesem Roboter neu vormachen.'
)
_POSITION_VIA_DE = 'Fahre zur Position „{name}" über einen Zwischenpunkt.'
_POSITION_VIA_HOME_DE = 'Fahre zur Position „{name}" über die Grundstellung.'


def is_position(entry: Any) -> bool:
    """True when ``entry`` (a stored destination) is a taught Position."""
    return isinstance(entry, dict) and entry.get('kind') == 'pose'


def position_joint_route(entry: Any, profile: Any) -> str | None:
    """Which route a stored destination takes on ``profile``, purely.

    ``'joints'`` — a Position with joints taught on this arm, on a profile in
    ``_POSITION_JOINT_PROFILES``: the joint route. ``'other_robot'`` — a
    Position with joints taught on ANOTHER arm: the point path, with the
    warning. ``None`` — everything else (a Ziel, a Position without joints, an
    unknown profile): the point path, silently. Shared with the
    start-time pre-check, which skips exactly the ``'joints'`` entries."""
    if not is_position(entry) or entry.get('joints') is None:
        return None
    if profile is None or getattr(profile, 'profile_id', None) not in _POSITION_JOINT_PROFILES:
        return None
    joints = entry.get('joints')
    names = entry.get('joint_names')
    try:
        same_robot = (
            entry.get('robot_type') == profile.data_robot_type
            and isinstance(names, (list, tuple))
            and tuple(names) == tuple(profile.joint_names)
            and isinstance(joints, (list, tuple)) and len(joints) == len(names)
        )
    except Exception:  # noqa: BLE001 — an odd entry is simply not this robot's
        same_robot = False
    return 'joints' if same_robot else 'other_robot'


def _stored_pose_joints(ctx, name: Any) -> list[float] | None:
    """The taught ARM joints of the Position ``name`` for the joint route, or
    ``None`` for the point path (see :func:`position_joint_route`)."""
    if not isinstance(name, str):
        return None
    entry = (getattr(ctx, 'destinations', None) or {}).get(name)
    route = position_joint_route(entry, _profile_for_ctx(ctx))
    if route is None:
        return None
    if route == 'other_robot':
        warned = getattr(ctx, 'position_warned', None)
        if warned is None:
            warned = set()
            try:
                ctx.position_warned = warned
            except Exception:  # noqa: BLE001
                pass
        if name not in warned:
            warned.add(name)
            ctx.log(_POSITION_OTHER_ROBOT_DE.format(name=name))
        return None
    n = _n(ctx)
    try:
        arm = [float(v) for v in entry['joints'][:n]]
    except (TypeError, ValueError):
        return None
    if len(arm) != n or not all(math.isfinite(v) for v in arm):
        return None
    limits = getattr(getattr(ctx, 'ik', None), 'joint_limits', None)
    if limits:
        clamped = []
        for q, (lo, hi) in zip(arm, limits):
            if q < lo - _POSITION_LIMIT_TOL_RAD or q > hi + _POSITION_LIMIT_TOL_RAD:
                raise WorkflowError(_POSITION_OUT_OF_LIMITS_DE.format(name=name))
            clamped.append(min(max(q, float(lo)), float(hi)))
        arm = clamped + arm[len(clamped):]
    return arm


def _pose_route(ctx, q_start, q_end, name) -> tuple[list, str]:
    """Plan the joint route to a Position: ``(legs, rung)``, rung ``'direct'``
    / ``'via'`` / ``'home'``. A PURE planner: the caller holds the motion lock.

    1. forward: ``plan_floor_checked_home_route(start → target)``;
    2. reversed: plan target → start and reverse the legs (a target near the
       table judges its lift from ITS end);
    3. via the Grundstellung: start → HOME forward, HOME → target as the
       reversed target → HOME plan;
    4. else the German refusal naming the Position.

    A rung falls through ONLY on :class:`home_planner.FloorRefusal`; a
    Sperrzone refusal or any other ``WorkflowError`` reaches the student
    verbatim (r4-M2). The rungs are planned QUIETLY: their notes describe the
    Grundstellung (and the reversed rung the reversed direction), so they go to
    a sink that is thrown away; ``move_to`` says its own one line."""
    from physical_ai_server.workflow import home_planner
    quiet: list[str] = []
    sink = quiet.append
    try:
        legs = home_planner.plan_floor_checked_home_route(
            ctx, q_start, q_end, DEFAULT_MOVE_DURATION_S, log=sink)
        return list(legs), ('direct' if len(legs) == 1 else 'via')
    except home_planner.FloorRefusal:
        pass
    try:
        legs = home_planner.plan_floor_checked_home_route(
            ctx, q_end, q_start, DEFAULT_MOVE_DURATION_S, log=sink)
        # Labelled by leg count like the forward rung: ONE reversed leg is a
        # straight move and never says „über einen Zwischenpunkt".
        return ([(list(b), list(a), d) for (a, b, d) in reversed(legs)],
                ('direct' if len(legs) == 1 else 'via'))
    except home_planner.FloorRefusal:
        pass
    home = _home_joints(ctx) + [q_end[_n(ctx)]]
    try:
        up = home_planner.plan_floor_checked_home_route(
            ctx, q_start, home, DEFAULT_HOME_DURATION_S, log=sink)
        down = home_planner.plan_floor_checked_home_route(
            ctx, q_end, home, DEFAULT_MOVE_DURATION_S, log=sink)
    except home_planner.FloorRefusal:
        raise WorkflowError(_POSITION_FLOOR_DE.format(name=name)) from None
    return (list(up) + [(list(b), list(a), d) for (a, b, d) in reversed(down)],
            'home')


def _refuse_position_below_table(ctx, q_end, name) -> None:
    """Refuse a Position whose taught pose lies below THIS rig's table.

    Judged by ``home_planner.pose_floor_clearance``: the point model on every
    joint-route arm — the arm's joint points and its fingertip at the CARRIED
    claw opening ``q_end[n]`` — against the run's table height minus the
    solver's ``tool_tip_below_ee_m``, else the base plane z = 0. A judged point more
    than ``WORKSPACE_FLOOR_MARGIN_M`` (1 cm, exactly a Ziel's margin) below the
    surface refuses, so a pose taught with the fingertips on the table passes.
    Geometry the model cannot judge is refused too — never an approval.
    ``home_planner.FLOOR_TOL_M <= 0`` (the rollback
    ``EDUBOTICS_HOME_FLOOR_TOL_M=0``) switches the check off, like the ladder;
    read at call time, so a test or the rollback sees the live value."""
    from physical_ai_server.workflow import home_planner
    if float(home_planner.FLOOR_TOL_M) <= 0.0:
        return
    clearance = home_planner.pose_floor_clearance(ctx, q_end)
    if clearance is None or clearance < -WORKSPACE_FLOOR_MARGIN_M:
        raise WorkflowError(_POSITION_BELOW_TABLE_DE.format(name=name))


def _move_to_position(ctx, name: str, pose: list[float], tempo) -> None:
    """Drive to a Position's taught arm pose (see the block comment above).

    ``move_to`` holds the motion lock (:func:`moves_the_arm`). Before the
    route, the taught pose itself must lie above the table
    (:func:`_refuse_position_below_table`); nothing moves on a refusal."""
    q_start = list(ctx.last_full_joints)
    n = _n(ctx)
    q_end = list(pose) + [q_start[n]]
    _refuse_position_below_table(ctx, q_end, name)
    legs, rung = _pose_route(ctx, q_start, q_end, name)
    if getattr(ctx, 'fixture_guard', None) is not None:
        # The camera tower: every leg judged before the first moves.
        plan = _route_plan(ctx, legs)
        refusal = _route_refusal(ctx, plan)
        via = home_from_observation(ctx, q_start)
        if refusal is not None and via is not None:
            legs = [(q_start, via, DEFAULT_MOVE_DURATION_S), *_pose_route(ctx, via, q_end, name)[0]]
            rung = 'home'
            plan = _route_plan(ctx, legs)
            refusal = _route_refusal(ctx, plan)
        if refusal is not None:
            raise tower_refusal(refusal, getattr(ctx, 'fixture_guard', None), q_start, n)
        if rung == 'via':
            ctx.log(_POSITION_VIA_DE.format(name=name))
        elif rung == 'home':
            ctx.log(_POSITION_VIA_HOME_DE.format(name=name))

        def arrived(index):
            ctx.last_full_joints = list(legs[index][1])
            ctx.last_arm_joints = list(legs[index][1][:n])
        _publish_route(ctx, plan, tempo=tempo, on_leg=arrived)
        return
    if rung == 'via':
        ctx.log(_POSITION_VIA_DE.format(name=name))
    elif rung == 'home':
        ctx.log(_POSITION_VIA_HOME_DE.format(name=name))
    for leg_start, leg_end, leg_dur in legs:
        safe_move(ctx, leg_start, leg_end, leg_dur, tempo=tempo)
        ctx.last_full_joints = list(leg_end)
        ctx.last_arm_joints = list(leg_end[:n])


_POSITION_NOT_HERE_DE = (
    '„{name}" ist eine Position — dieser Block braucht ein Ziel auf dem Tisch. '
    'Für eine Position bitte „bewege zu" und dann „öffne Greifer" bzw. '
    '„schließe Greifer" benutzen.'
)
_POSITION_NOT_HERE_CODE_DE = (
    '„{name}" ist eine Position — {method} braucht ein Ziel auf dem Tisch. '
    'Für eine Position bitte {move} und dann {open_} bzw. {close} benutzen.'
)


def _method_name(ctx, row: str) -> str:
    """The text-API spelling of ``row`` in the run's language (Python name, or
    the Java spelling for a Java run), from the ONE table, ``robot_api``."""
    from physical_ai_server.workflow import robot_api as _api
    call = _api.ROBOT_API_BY_NAME.get(row)
    if call is None:
        return row
    return call.java_name if getattr(ctx, 'code_language', None) == 'java' else call.name


def _refuse_position(ctx, value: Any, row: str) -> None:
    """Q9: a Position in „ablegen bei" / „aufnehmen" (``drop_at`` / ``pickup``)
    is refused — they place and pick at a table point, and joint-space
    place/pick is a non-goal. Keyed on :func:`is_position` with or without
    joints, on EVERY profile. A „setze X = aktuelle Position" entry is a Ziel and
    never refused (Q12)."""
    if not isinstance(value, str):
        return
    entry = (getattr(ctx, 'destinations', None) or {}).get(value)
    if not is_position(entry):
        return
    if getattr(ctx, 'code_language', None) in ('python', 'java'):
        raise WorkflowError(_POSITION_NOT_HERE_CODE_DE.format(
            name=value, method=_method_name(ctx, row),
            move=_method_name(ctx, 'move_to'),
            open_=_method_name(ctx, 'open_gripper'),
            close=_method_name(ctx, 'close_gripper')))
    raise WorkflowError(_POSITION_NOT_HERE_DE.format(name=value))


# ── a table Ziel is approached from above (owner decisions Q3, Q11) ─────────
# „bewege zu <Tisch-Ziel>" used to drive the end effector ONTO the table point:
# with a cube in the jaws that pressed its bottom ~15 mm into the table, while
# the API text said „über". Every plane-tracked destination (a camera or
# Sim-Tisch pin, whose height IS the table) is now approached at the release
# height „ablegen bei" uses, so „bewege zu Ablage; öffne Greifer" releases where
# „ablegen bei Ablage" does. Accepted cost (Q3): saved programs that drive to a
# table Ziel stop about 5 cm higher. The pin block's „fahre dorthin" (the jog's
# drive_to) uses the same helper, over the table in force (Q11).
_HOVER_REDUCED_DE = ('[WARNUNG] Anfahrhöhe über „{name}" auf {mm:.0f} mm reduziert — '
                     'höher ist hier nicht erreichbar.')
_HOVER_REDUCED_NAMELESS_DE = ('[WARNUNG] Anfahrhöhe über dem Ziel auf {mm:.0f} mm '
                              'reduziert — höher ist hier nicht erreichbar.')


def table_ziel_hover(ctx, target_xyz, roll, name: str | None = None):
    """``(x, y, z + clearance)`` over a TABLE Ziel at ``target_xyz``.

    ``clearance`` is the largest rise up to ``DROP_HEIGHT_M`` that solves
    straight above the point FOR THE ROLL ACTUALLY USED (``_max_reachable_rise``,
    the bisect every „as high as this arm can" caller shares). Warns only when
    it fell below ``_APPROACH_WARN_FRAC`` of the request — the rule
    ``_reachable_release_clearance`` applies — with the Ziel's name, or
    nameless for the jog's drive_to (``WorkshopJog.srv`` carries no name).
    ``drop_at`` is NOT a user: it keeps ``_reachable_release_clearance`` and its
    own sentence."""
    x, y, z = (float(v) for v in target_xyz)
    clearance, _q = _max_reachable_rise(ctx, (x, y, z), DROP_HEIGHT_M, roll=roll)
    if clearance < _APPROACH_WARN_FRAC * DROP_HEIGHT_M:
        mm = clearance * 1000.0
        try:
            ctx.log(_HOVER_REDUCED_DE.format(name=name, mm=mm) if name is not None
                    else _HOVER_REDUCED_NAMELESS_DE.format(mm=mm))
        except Exception:  # noqa: BLE001 — a diagnostic never breaks the move
            pass
    return (x, y, z + clearance)


def _is_table_ziel(ctx, value: Any) -> bool:
    """True when ``value`` names a plane-tracked (table) destination in force."""
    if not isinstance(value, str):
        return False
    entry = (getattr(ctx, 'destinations', None) or {}).get(value)
    return isinstance(entry, dict) and bool(entry.get('plane_tracked'))


def _target_label(dest: Any) -> str:
    """How the refinement warning (D42) names a destination: a Ziel by its
    name, anything else (a point) as „Ziel"."""
    return dest if isinstance(dest, str) and dest.strip() else 'Ziel'


@moves_the_arm
def move_to(ctx, args: dict[str, Any]) -> None:
    _require_seeded_start_pose(ctx)
    _refuse_greifziel(args.get('destination'), 'bewege zu')
    pose = _stored_pose_joints(ctx, args.get('destination'))
    if pose is not None:
        _move_to_position(ctx, args.get('destination'), pose, _move_tempo(args))
        return
    dest = args.get('destination')
    target = _resolve_target(dest, ctx)
    label = _target_label(dest)
    roll = _carry_roll(ctx)
    if _is_table_ziel(ctx, dest):
        # The roll is decided FIRST (the drop_at rule: the carry roll when it
        # solves at the point, else the fixed jaw roll), so the hover is
        # bisected for the roll this move really uses.
        if roll != GRASP_ROLL_RAD and _try_solve(ctx, target, roll=roll) is None:
            roll = GRASP_ROLL_RAD
        target = table_ziel_hover(ctx, target, roll, dest)
    arm_q = _solve_with_carry_roll(ctx, target, roll)
    if arm_q is not None:
        _warn_refinement(ctx, target, label)
    else:
        roll = GRASP_ROLL_RAD
        arm_q = _solve_or_raise(ctx, target, roll=GRASP_ROLL_RAD,
                                unreachable_de=_unreachable_target_de(ctx, dest), label=label)
    q_end = arm_q + [ctx.last_full_joints[_n(ctx)]]
    # TRANSIT — route around any no-go zone (raw _publish_motion when none).
    # Optional per-move „mit Tempo" override; None → workflow-global tempo.
    safe_move(ctx, ctx.last_full_joints, q_end, DEFAULT_MOVE_DURATION_S,
              roll=roll, tempo=_move_tempo(args))
    ctx.last_arm_joints = arm_q
    ctx.last_full_joints = q_end


# ── carrying a held object: keep its orientation (RS-28) ─────────────────────
# „bewege zu" and „ablegen bei" re-solve with the FIXED jaw constant
# GRASP_ROLL_RAD, so a transit after an ORIENTED grasp twists the held object
# back to the fleet-wide 90° jaw axis. Measured 2026-09-07 after a split grasp at
# tag yaw 0.7 rad:
#
#   block            omx_full wrist travel
#   „bewege zu"          +40.1°
#   „ablegen bei"        +40.1°   (same solve, same twist)
#   „hebe an"             +0.0°   ← already correct: it pins the current roll
#   „Heimposition"       +49.9°   ← a deliberate whole-arm move to a fixed pose
#
# The object is in the jaws for that whole rotation, the no-go-zone model covers arm
# LINKS only (never a held object), and the place then happens on an axis the
# grasp never chose. „hebe an" already documents the fix ("preserving the wrist
# roll (j5) so a held object isn't twisted"); these two were left on the fixed
# constant.
#
# The carry roll is used ONLY while something is actually held, and ONLY when it
# SOLVES — an unreachable carried-roll target falls straight back to the fixed
# constant, so no target that used to be reachable becomes unreachable.
#
# ONE-VARIABLE ROLLBACK: EDUBOTICS_CARRY_KEEP_ROLL=0 restores the fixed
# GRASP_ROLL_RAD on both blocks. env-forwarding-guard: forwarded in
# robotis_ai_setup/docker/docker-compose.yml + docker-compose.opi.yml.
CARRY_KEEP_ROLL = _safe_float('EDUBOTICS_CARRY_KEEP_ROLL', 1.0) != 0.0


def _is_carrying(ctx) -> bool:
    """True when the gripper is CURRENTLY commanded to the close this run last
    asked for — i.e. something is (or is meant to be) in the jaws.

    Reads only state the close paths already maintain: the commanded close
    (``ctx.last_commanded_close_rad``, written by ``_execute_pickup`` /
    ``close_gripper`` / ``close_on_object``) and the gripper channel of the last
    commanded pose. An OPEN gripper, or a run in which nothing was ever closed,
    is never "carrying"."""
    commanded = getattr(ctx, 'last_commanded_close_rad', None)
    if commanded is None:
        return False
    try:
        commanded = float(commanded)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(commanded):
        return False
    pose = getattr(ctx, 'last_full_joints', None)
    n = _n(ctx)
    if not pose or len(pose) <= n:
        return False
    try:
        current = float(pose[n])
    except (TypeError, ValueError):
        return False
    return math.isfinite(current) and abs(current - commanded) <= 1e-6


def _carry_roll(ctx) -> float:
    """The wrist roll a transit should aim for: the CURRENT roll while carrying,
    else the fixed jaw constant."""
    if not CARRY_KEEP_ROLL or not _is_carrying(ctx):
        return GRASP_ROLL_RAD
    pose = getattr(ctx, 'last_full_joints', None)
    if not pose:
        return GRASP_ROLL_RAD
    try:
        roll = _roll_arg(ctx, pose)
    except Exception:  # noqa: BLE001 — a comfort feature never breaks a move
        return GRASP_ROLL_RAD
    return roll if math.isfinite(roll) else GRASP_ROLL_RAD


def _solve_with_carry_roll(ctx, target, roll: float):
    """Solve ``target`` at the carry ``roll``, or ``None`` when that roll is the
    fixed constant (nothing to try) or the target is unreachable at it.

    The workspace-floor refusal is NOT swallowed: a below-table target must keep
    raising, exactly as it does on the fixed-roll path."""
    if roll == GRASP_ROLL_RAD:
        return None
    return _try_solve(ctx, target, roll=roll)


def compute_grasp_roll(ctx, x: float, y: float, tag_yaw: float) -> float:
    """Live tool roll (joint5) for a top-down named-object grasp::

        joint5 = base_yaw(x, y) − tag_yaw + GRASP_ROLL_RAD

    wrapped to (−π, π]. ``tag_yaw`` is the tag's base-frame yaw
    (``tag_pose.tag_yaw_base``); ``GRASP_ROLL_RAD`` is the rig-pinned jaw
    constant. Keeps the const + ``base_yaw`` in this one place (the named-object
    detection handler only carries the raw ``tag_yaw`` on the Detection). Raises
    a German error if IK is unavailable."""
    from physical_ai_server.workflow.tag_pose import grasp_joint5
    if ctx.ik is None:
        raise WorkflowError(
            'Roboter-Beschreibung nicht verfügbar — der Bewegungsrechner (IK) '
            'konnte nicht gestartet werden. Bitte die Umgebung neu starten.'
        )
    base = ctx.ik.base_yaw(float(x), float(y))
    return grasp_joint5(base, float(tag_yaw), GRASP_ROLL_RAD)


# ── The arrival trim (spec 40 S6.6; decisions C8, D33, D34, D42; WP-14) ──────
# Before the gripper closes in ``_execute_pickup`` the MEASURED joints 2..4 are
# compared with the model pose the arm was commanded to, and what the arm still
# lacks is commanded once more, at most ARM_TRIM_ROUNDS times: a sagging arm
# closes where the calibrated model put the object, not a few millimetres low.
# Each round waits ARM_TRIM_SETTLE_S (stop-polled; Stop raises), reads the
# source ``check_grasp_held`` reads, and ends the trim when every error is within
# ARM_TRIM_DONE_RAD (two encoder ticks). A round is skipped — and the trim ends
# with one German [WARNUNG] — when
#   (a) an error exceeds ``arm_trim_bounds``: larger than anything the arm check
#       saw in free space, so something holds the arm; or
#   (b) the calibrated model says the correction would LOWER the fingertip by
#       more than ARM_TRIM_LOWER_MAX_M (raise-only, C8: a finger resting on an
#       object is never pushed down).
# The total correction per joint is clamped to the same bound, and never past
# the arm model's joint limits. ``ctx.last_full_joints`` keeps the MODEL pose;
# the close and the lift start from what was really commanded (a leg from the
# model pose would let the arm sag back before the jaws close).
#
# Decision D33/D42: ``autocal.arm_check.DROOP_ENVELOPE_MAX_RAD`` × 1.4 stays at
# or below ARM_TRIM_CAP_RAD, so bound (a) never stands in a free arm's way for
# an arm without the droop warning; an arm with it may skip at a far-edge grasp
# (``test_arrival_trim.py``).
#
# Never in the simulator, only with a valid arm check (``ctx.arm_trim_envelope_rad``,
# the stored envelope the node hands a run the calibration gate approved), and
# ``EDUBOTICS_ARM_TRIM=0`` is the one-variable rollback. It runs inside
# ``_execute_pickup``'s motion-lock hold and takes none of its own.
ARM_TRIM_ENV = 'EDUBOTICS_ARM_TRIM'
ARM_TRIM_ROUNDS = 2
ARM_TRIM_SETTLE_S = 0.25
ARM_TRIM_DONE_RAD = 0.0031          # two ticks of 2π/4096 (0.00307 rad)
ARM_TRIM_ENVELOPE_FACTOR = 2.0
ARM_TRIM_ENVELOPE_MARGIN_RAD = 0.010
ARM_TRIM_CAP_RAD = 0.15
ARM_TRIM_LOWER_MAX_M = 0.0005
# Requested duration of one correction leg (the velocity floor may extend it).
ARM_TRIM_MOVE_S = 0.5
# Joints 2..4 (indices into the arm vector); joints 1 and 5 are never trimmed.
_ARM_TRIM_JOINTS = (1, 2, 3)
_ARM_TRIM_SKIPPED_DE = ('[WARNUNG] Der Arm ist nicht genau angekommen – '
                        'die Feinkorrektur wurde ausgelassen.')


def arm_trim_enabled() -> bool:
    """``EDUBOTICS_ARM_TRIM`` read when the pickup runs: unset or blank is on,
    ``0`` is the rollback (a malformed value warns and stays on)."""
    return _safe_float(ARM_TRIM_ENV, 1.0) != 0.0


def arm_trim_bounds(envelope) -> tuple[float, float, float] | None:
    """Bound (a) per trimmed joint (2..4): ``min(2 × envelope[j] + 0.010,
    ARM_TRIM_CAP_RAD)`` from the arm check's stored droop envelope (one value per
    arm joint). ``None`` — no trim — for anything that is not a finite,
    non-negative envelope covering joints 2..4."""
    if isinstance(envelope, (str, bytes, dict)):
        return None
    try:
        values = [float(envelope[j]) for j in _ARM_TRIM_JOINTS]
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) and v >= 0.0 for v in values):
        return None
    return tuple(min(ARM_TRIM_ENVELOPE_FACTOR * v + ARM_TRIM_ENVELOPE_MARGIN_RAD, ARM_TRIM_CAP_RAD)
                 for v in values)


def _settle(ctx, seconds: float) -> None:
    """Wait ``seconds`` in ``_MOTION_LOCK_POLL_S`` slices; Stop raises."""
    should_stop = getattr(ctx, 'should_stop', None)
    deadline = time.monotonic() + seconds
    while True:
        if callable(should_stop) and should_stop():
            raise WorkflowError('Workflow wurde gestoppt.')
        remaining = deadline - time.monotonic()
        if remaining <= 0.0:
            return
        time.sleep(min(_MOTION_LOCK_POLL_S, remaining))


def _trim_readback(ctx, n: int) -> list[float] | None:
    """The measured arm joints (``n`` finite values), or ``None``."""
    try:
        joints = ctx.get_follower_joints()
        if not joints or len(joints) < n:
            return None
        values = [float(v) for v in joints[:n]]
    except Exception:  # noqa: BLE001 — no readback is no trim
        return None
    return values if all(math.isfinite(v) for v in values) else None


def _model_fingertip_z(ik, arm_q) -> float | None:
    """The calibrated model's fingertip height at the arm joints ``arm_q``:
    ``fk`` plus ``tool_tip_below_ee_m`` along the tool's world approach axis
    (``home_planner.pose_floor_clearance``'s closed fingertip). ``None`` when the
    model cannot answer."""
    try:
        got = ik.fk([float(v) for v in arm_q])
        if got is None:
            return None
        rot, tcp = got
        local = [float(v) for v in ik.approach_axis_local]
        norm = math.sqrt(sum(v * v for v in local))
        down = sum(float(rot[2][k]) * local[k] for k in range(3)) / norm
        z = float(tcp[2]) + float(getattr(ik, 'tool_tip_below_ee_m', 0.0) or 0.0) * down
    except Exception:  # noqa: BLE001 — an unjudgeable correction is never published
        return None
    return z if math.isfinite(z) else None


def _trim_arrival(ctx, model_q: list[float], tempo: float | None = None) -> list[float]:
    """The arrival trim (see the block comment above) at the model pose
    ``model_q`` (arm joints + gripper). Returns the full joint vector the arm is
    commanded to now: ``model_q`` itself when nothing was published."""
    if getattr(ctx, 'simulated', False) or not arm_trim_enabled():
        return model_q
    bounds = arm_trim_bounds(getattr(ctx, 'arm_trim_envelope_rad', None))
    n = _n(ctx)
    if (bounds is None or n <= max(_ARM_TRIM_JOINTS)
            or not callable(getattr(ctx, 'get_follower_joints', None))):
        return model_q
    ik = getattr(ctx, 'ik', None)
    try:
        limits = [(float(lo), float(hi)) for lo, hi in ik.joint_limits]
    except Exception:  # noqa: BLE001 — no stated limits: the bound alone clamps
        limits = []
    model = [float(v) for v in model_q]
    command = model_q
    errors_log: list[list[float]] = []
    applied, skipped, rounds = False, None, 0
    while rounds < ARM_TRIM_ROUNDS:
        rounds += 1
        _settle(ctx, ARM_TRIM_SETTLE_S)
        measured = _trim_readback(ctx, n)
        if measured is None:
            skipped = 'no_readback'
            break
        errors = [model[j] - measured[j] for j in _ARM_TRIM_JOINTS]
        errors_log.append([round(e, 5) for e in errors])
        if all(abs(e) <= ARM_TRIM_DONE_RAD for e in errors):
            break
        if any(abs(e) > b for e, b in zip(errors, bounds)):
            skipped = 'bound'
            break
        new = [float(v) for v in command]
        for j, e, b in zip(_ARM_TRIM_JOINTS, errors, bounds):
            total = max(-b, min(b, float(command[j]) + e - model[j]))
            value = model[j] + total
            if j < len(limits):
                value = max(limits[j][0], min(limits[j][1], value))
            new[j] = value
        if all(new[j] == float(command[j]) for j in _ARM_TRIM_JOINTS):
            break                                   # nothing left to command (bound or limit)
        after = list(measured)
        for j in _ARM_TRIM_JOINTS:
            after[j] += new[j] - float(command[j])
        z_now, z_after = _model_fingertip_z(ik, measured), _model_fingertip_z(ik, after)
        if z_now is None or z_after is None:
            skipped = 'unjudgeable'
            break
        if z_after < z_now - ARM_TRIM_LOWER_MAX_M:
            skipped = 'lowers'
            break
        _publish_motion_t(ctx, command, new, ARM_TRIM_MOVE_S, tempo)
        command = new
        applied = True
    _logger.info('arrival trim: errors_rad=%s rounds=%d applied=%s%s', errors_log, rounds, applied,
                 f' skipped={skipped}' if skipped else '')
    if skipped in ('bound', 'lowers', 'unjudgeable'):
        try:
            ctx.log(_ARM_TRIM_SKIPPED_DE)
        except Exception:  # noqa: BLE001 — diagnostics never gate motion
            pass
    return command


def _execute_pickup(
    ctx,
    grasp_xyz: tuple[float, float, float],
    approach_height_m: float,
    roll: float,
    close_rad: float,
    tempo: float | None = None,
    unreachable_de: str | None = None,
    label: str = 'Ziel',
) -> None:
    """Open → hover above → descend straight down → close → lift, at the FINAL
    ``grasp_xyz`` (NO extra clearance added here — the caller supplies the exact
    descend point; this is what avoids the §23.7 ``+GRASP_CLEARANCE_M``
    double-add on the named-object path). ``roll`` is joint5; ``close_rad`` is
    the gripper close angle. Shared by the ``pickup`` block (fixed roll +
    table-clearance + full close) and the named-object ``grasp_object`` handler
    (live roll + per-object close).

    HIGH-5: solve the GRASP first; derive the approach from the reachable
    envelope (clamping the lift at the annulus edge) instead of refusing a
    graspable object because its +approach pose fell outside the annulus.

    ``unreachable_de``: the ``pickup`` block names its Ziel or point (B8); the
    composite „Greife" passes nothing and keeps the object sentence. ``label``:
    how the refinement warning (D42) names the grasp point.

    Between the descend and the close runs the arrival trim
    (:func:`_trim_arrival`, spec 40 S6.6).
    """
    grasp_arm_q, above_arm_q = _solve_grasp_and_approach(
        ctx, grasp_xyz, approach_height_m, roll=roll, unreachable_de=unreachable_de,
        label=label)
    lift_arm_q = above_arm_q

    above_q = above_arm_q + [_gripper_open(ctx)]
    grasp_q = grasp_arm_q + [_gripper_open(ctx)]
    closed_q = grasp_arm_q + [close_rad]
    lift_q = lift_arm_q + [close_rad]
    _refuse_grasp_at_the_tower(ctx, above_arm_q, grasp_arm_q, close_rad)

    # Audit round-3 §22+§23: hold motion_lock for the whole pickup
    # sequence so a hat handler cannot interleave between the descend,
    # grasp, and lift sub-motions. Without this, a hat thread that
    # acquires the lock between two _publish_motion calls can move the
    # arm somewhere else mid-grasp. RLock allows _publish_motion's
    # inner acquire to re-enter without deadlock. Also update
    # last_full_joints after EACH successful sub-motion so a mid-
    # sequence failure leaves an accurate record for recovery.
    acquired = _hold_motion_lock(ctx)
    try:
        # Phase-2 Tempo: the per-move override (or global ctx.tempo when None)
        # scales every sub-motion uniformly, so the whole pickup runs at the
        # requested speed.
        # Gripper-only open — arm joints unchanged → EXEMPT (raw).
        _move_claw(ctx, _gripper_open(ctx), tempo)
        # APPROACH (free-space hover) — TRANSIT, zone-avoided.
        safe_move(ctx, ctx.last_full_joints, above_q, DEFAULT_MOVE_DURATION_S, roll=roll, tempo=tempo)
        ctx.last_full_joints = above_q
        ctx.last_arm_joints = above_arm_q
        # DESCEND onto the target — EXEMPT (raw): zones are user obstacles,
        # never the table/target; the grasp corridor is never zone-checked.
        _publish_motion_t(ctx, above_q, grasp_q, DEFAULT_GRASP_DURATION_S, tempo)
        ctx.last_full_joints = grasp_q
        ctx.last_arm_joints = grasp_arm_q
        # ARRIVAL TRIM (spec 40 S6.6): raise-only, at most two rounds, inside
        # this hold. ctx.last_full_joints stays the MODEL pose; the close and
        # the lift start from what was really commanded (the model pose itself
        # whenever nothing was trimmed).
        commanded_arm_q = _trim_arrival(ctx, grasp_q, tempo)[:_n(ctx)]
        # Gripper-only close — EXEMPT (raw).
        _publish_motion_t(ctx, commanded_arm_q + [_gripper_open(ctx)],
                          commanded_arm_q + [close_rad], DEFAULT_GRIPPER_DURATION_S, tempo)
        ctx.last_full_joints = closed_q
        # Record the COMMANDED close (the recipe's gripper_close_rad on the
        # named-object path) for the per-object grasp-held threshold.
        ctx.last_commanded_close_rad = close_rad
        # LIFT-OUT (carry up to the hover) — TRANSIT, zone-avoided.
        safe_move(ctx, commanded_arm_q + [close_rad], lift_q, DEFAULT_APPROACH_DURATION_S,
                  roll=roll, tempo=tempo)
        ctx.last_arm_joints = lift_arm_q
        ctx.last_full_joints = lift_q
    finally:
        _release_motion_lock(ctx, acquired)


def _held_threshold_rad(ctx) -> float:
    """HELD/MISS gripper-angle threshold for :func:`check_grasp_held`.

    Per-object when possible: the last COMMANDED gripper close
    (``ctx.last_commanded_close_rad`` — written ONLY by the close paths
    :func:`_execute_pickup` / :func:`close_gripper` / :func:`close_on_object`,
    where after a named-object close it IS the recipe's ``gripper_close_rad``)
    plus ``GRASP_HELD_MARGIN_RAD`` — an empty close reaches ≈ the commanded
    angle, a held object stops the jaws at least the margin above it. This is
    what lets a wide-object recipe with a gentle close (e.g. −0.25) still detect
    a miss; the old fixed −0.35 read every empty gentle close as "held".

    Deliberately NOT derived from ``ctx.last_full_joints[5]``: workflow start
    boot-seeds that from the MEASURED follower pose, so a still-held gripper
    (~−0.1 measured) masqueraded as a commanded close and skewed the threshold
    before any close was commanded this run.

    Falls back to the global ``GRASP_HELD_MAX_RAD`` when the operator set
    ``EDUBOTICS_GRASP_HELD_MAX_RAD`` to a non-empty value (rig override /
    rollback wins everywhere), and otherwise to the PROFILE-AWARE
    :func:`_grasp_held_max` when no gripper close has been commanded this run
    (``last_commanded_close_rad`` is None / malformed / outside the band). An
    OPEN gripper is judged by :func:`_jaws_left_the_open_position`, not here: it
    never „hält" (Q10). That fallback used to be
    the bare OMX constant, which sits BELOW the whole Feetech gripper band and
    therefore reported HELD for every reading on the V1 (see
    :func:`_grasp_held_max`)."""
    if _grasp_held_env_override_set():
        _warn_gripper_knob_out_of_band(
            ctx, 'EDUBOTICS_GRASP_HELD_MAX_RAD', GRASP_HELD_MAX_RAD,
            'Die eingestellte Griff-Schwelle',
            '„Greifer hält etwas?" kann damit nicht mehr zwischen Griff und '
            'Fehlgriff unterscheiden. ')
        return GRASP_HELD_MAX_RAD
    commanded = getattr(ctx, 'last_commanded_close_rad', None)
    if commanded is None:
        return _grasp_held_max(ctx)
    try:
        commanded = float(commanded)
    except (TypeError, ValueError):
        return _grasp_held_max(ctx)
    if not math.isfinite(commanded):
        return _grasp_held_max(ctx)
    closed = _gripper_closed(ctx)
    opened = _gripper_open(ctx)
    if closed < 0.0 and commanded >= 0.0:
        # OMX rule, verbatim: on a negative-close gripper a non-negative
        # "commanded close" is garbage — fall back to the fixed threshold.
        return _grasp_held_max(ctx)
    if not (min(closed, opened) <= commanded < max(closed, opened)):
        # Band sanity for a non-negative-close profile (V1 closes 0..0.90):
        # a command outside the physical band is equally garbage.
        return _grasp_held_max(ctx)
    return commanded + _grasp_held_margin(ctx)


def _settle_for_readback(ctx) -> None:
    """Sleep ``GRASP_SETTLE_S`` in ``_MOTION_LOCK_POLL_S`` slices, bailing out
    of the REMAINING sleep on Stop.

    Bails rather than raises: the caller returns a HELD/MISS bool and every
    consumer of it (``grasp_object``'s retry/claim, the ``grasp_held`` /
    ``wait_until_held`` value blocks) is about to abort on the same flag, so a
    reading taken a little early on a stopping run drives nothing. Raising here
    instead would put a second „Workflow wurde gestoppt." into a path whose
    contract is „True | False | None, never an exception"."""
    remaining = GRASP_SETTLE_S
    if remaining <= 0:
        return
    should_stop = getattr(ctx, 'should_stop', None)
    deadline = time.monotonic() + remaining
    while time.monotonic() < deadline:
        if callable(should_stop) and should_stop():
            return
        time.sleep(max(0.0, min(_MOTION_LOCK_POLL_S,
                                deadline - time.monotonic())))


def check_grasp_held(ctx) -> bool | None:
    """Decide HELD vs EMPTY after a gripper close, from the achieved gripper
    angle (follower joint index ``_n(ctx)`` — 5 on the OMX and the V1).

    Returns ``True`` (object held), ``False`` (empty close — the grasp missed),
    or ``None`` when the follower-joint readback is unavailable (the caller then
    falls back to claim-on-completion — no regression). A held object leaves the
    jaws partway open (ABOVE the per-object :func:`_held_threshold_rad`); an
    empty close reaches ≈ the commanded close angle. Settles ``GRASP_SETTLE_S``
    so the servo has reached its blocked/closed angle before the readback."""
    getter = getattr(ctx, 'get_follower_joints', None)
    if not callable(getter):
        return None
    _settle_for_readback(ctx)
    try:
        joints = getter()
    except Exception:  # noqa: BLE001 — readback is best-effort
        return None
    if not joints or len(joints) < _n(ctx) + 1:
        return None
    try:
        gripper = float(joints[_n(ctx)])
    except (TypeError, ValueError):
        return None
    if not math.isfinite(gripper):
        return None
    if gripper <= _held_threshold_rad(ctx):
        return False
    return _jaws_left_the_open_position(ctx, gripper)


def _jaws_left_the_open_position(ctx, gripper: float) -> bool:
    """Second half of the HELD test — see ``GRASP_HELD_MIN_TRAVEL_FRAC``.

    ``True`` unless the achieved angle is still essentially at the OPEN command
    — within ``GRASP_HELD_MIN_TRAVEL_FRAC`` of the travel from open to the
    reference close. „Ein offener Greifer hält nie etwas" (owner decision Q10,
    Rule §2 sign-off): with no close commanded this run the reference is the
    arm's own closed angle (``_gripper_closed``), so an OPEN gripper reads
    „hält nicht" — it used to read „hält" through ``grasp_held`` and
    ``wait_until_held`` on every arm, the simulator included. There is NO
    close-command requirement: a replayed grasp (whose close the run never
    commanded) still reads „hält" because its jaws really left the open
    position. ``EDUBOTICS_GRASP_HELD_MIN_TRAVEL_FRAC=0`` stays the one-variable
    rollback."""
    if GRASP_HELD_MIN_TRAVEL_FRAC <= 0.0:
        return True
    commanded = getattr(ctx, 'last_commanded_close_rad', None)
    if commanded is None:
        commanded = _gripper_closed(ctx)
    try:
        commanded = float(commanded)
    except (TypeError, ValueError):
        return True
    if not math.isfinite(commanded):
        return True
    opened = _gripper_open(ctx)
    travel = abs(opened - commanded)
    if travel <= 0.0:
        return True
    return abs(gripper - opened) > GRASP_HELD_MIN_TRAVEL_FRAC * travel


# ── carry bookkeeping for the recycled-object reclaim ────────────────────────
# The reclaim (handlers/perception_blocks.py::_reclaim_recycled) judges a claimed
# object against the point the robot COMMANDED its release, so exactly two events
# matter and both are recorded here rather than at their four call sites: the
# object is PICKED UP (its old release point stops being the truth, and while it
# is in the jaws no sighting of it means anything) and it is LET GO (the
# commanded destination becomes the new reference).
#
# They live in this module, not in ``claims.py``, because BOTH families of writer
# need them: the composite ``grasp_object`` / split ``close_on_object`` on the
# pick-up side, ``drop_at`` / ``open_gripper`` on the release side —
# ``perception_blocks`` already imports this module at module scope, so the call
# reaches it, while the reverse edge cannot exist. Two copies of this pair is how
# a half-updated carry state would silently disable the reclaim for one path.
#
# getattr/try-guarded throughout, like the rest of this module: a minimal
# unit-test ctx without the stores is a no-op, never an AttributeError on a
# motion path.


def _current_tool_xy(ctx):
    """The tool's CURRENT base-frame ``(x, y)`` from forward kinematics, or
    ``None`` when it cannot be known.

    THE FRAME IS THE ONE THE RECLAIM COMPARES IN, and that is checked, not
    assumed: ``_is_straight_down`` above already compares this very quantity
    against a grasp target's (x, y), and those targets come from
    ``perception_blocks._tag_table_xy`` — the same base-frame table positions the
    reclaim judges. solve(target) → fk(joints) round-trips to 1.6 mm on the OMX
    solver (measured 2026-09-14) and 2.4e-6 m on the V1; both are far inside the
    50 mm ``_RELEASE_MOVE_M`` threshold, and the OMX residual
    is the solver's own strict-vertical approximation, not an error in this read.

    EVERY failure answers ``None`` — no solver, a raising ``fk``, an ``fk`` that
    answers ``None``, a short or unseeded joint vector, a non-finite coordinate —
    which is exactly what the caller stored before this existed. Fails CLOSED by
    construction: an unknown release point simply never reclaims that tag.
    """
    ik = getattr(ctx, 'ik', None)
    pose = getattr(ctx, 'last_full_joints', None)
    if ik is None or not pose:
        return None
    try:
        fk = ik.fk([float(v) for v in pose[:_n(ctx)]])
    except Exception:  # noqa: BLE001 — an unknown pose is simply unknown
        return None
    if fk is None:
        return None
    try:
        _R, t = fk
        x, y = float(t[0]), float(t[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return (x, y)


def note_object_picked_up(ctx, tag_id) -> None:
    """Record that ``tag_id`` is now IN THE GRIPPER (and drop its stale release
    point, which describes where it used to lie, not where it will).

    Called by BOTH grasp paths. The split path does not CLAIM, and a
    ``carried_tag`` for an unclaimed tag is harmless — the reclaim only ever
    consults claimed or skipped tags — while forgetting to set it there would let
    a mid-carry „finde" judge a held object against its previous release point."""
    if tag_id is None:
        return
    try:
        tag = int(tag_id)
    except (TypeError, ValueError):
        return
    try:
        ctx.carried_tag = tag
    except Exception:  # noqa: BLE001 — bookkeeping never breaks a grasp
        pass
    release_xy = getattr(ctx, 'claim_release_xy', None)
    if release_xy is not None:
        try:
            release_xy.pop(tag, None)
        except Exception:  # noqa: BLE001 — bookkeeping never breaks a grasp
            pass


def note_object_released(ctx, xy) -> None:
    """Record that the carried object was LET GO at commanded ``(x, y)`` — or at
    an unknown place when ``xy`` is ``None`` — and that the gripper is empty.

    A ``None`` position is stored DELIBERATELY rather than skipped: it says „this
    tag was released somewhere the robot did not aim for", which fails the reclaim
    CLOSED for that tag (``_gap`` answers ``None`` and no comparison succeeds).
    Leaving no entry at all would mean the same thing today, but the explicit
    ``None`` is what a reader — and the next writer — can see.

    A no-op when nothing is carried, so a bare „öffne Greifer" in a program that
    never grasped anything changes nothing."""
    tag = getattr(ctx, 'carried_tag', None)
    if tag is None:
        return
    try:
        tag = int(tag)
    except (TypeError, ValueError):
        tag = None
    release_xy = getattr(ctx, 'claim_release_xy', None)
    if tag is not None and release_xy is not None:
        try:
            if xy is None:
                release_xy[tag] = None
            else:
                release_xy[tag] = (float(xy[0]), float(xy[1]))
        except Exception:  # noqa: BLE001 — bookkeeping never breaks a place
            pass
    try:
        ctx.carried_tag = None
    except Exception:  # noqa: BLE001 — bookkeeping never breaks a place
        pass


@moves_the_arm
def pickup(ctx, args: dict[str, Any]) -> None:
    _require_seeded_start_pose(ctx)
    _refuse_greifziel(args.get('target'), 'aufnehmen')
    _refuse_position(ctx, args.get('target'), 'pickup')
    target = _resolve_target(args.get('target'), ctx)
    # Conservative descend: grasp at the measured table plane + clearance so the
    # fingertips straddle the lower part of a low object, not the table itself.
    grasp_xyz = (target[0], target[1], target[2] + GRASP_CLEARANCE_M)
    # Rule §2: the GENERIC close, not the arm's hardware-closed angle — see the
    # PICKUP_CLOSE_RAD block comment. On the OMX the two are the same number, so
    # that arm is byte-identical.
    _execute_pickup(ctx, grasp_xyz, DEFAULT_APPROACH_HEIGHT_M,
                    GRASP_ROLL_RAD, _pickup_close(ctx), tempo=_move_tempo(args),
                    unreachable_de=_unreachable_target_de(ctx, args.get('target')),
                    label=_target_label(args.get('target')))


@moves_the_arm
def drop_at(ctx, args: dict[str, Any]) -> None:
    """Place the held object at ``destination``. Symmetric with ``pickup``:
    approach +DEFAULT_APPROACH_HEIGHT_M above the target with the gripper
    closed, descend to the target, open, then retreat back above. The v1
    ship moved straight to the target XYZ in joint space, which produced
    a swept-arc carry path — adjacent obstacles could be clipped on the
    way in. The bounded-quintic approach is consistent with pickup."""
    _require_seeded_start_pose(ctx)
    _refuse_greifziel(args.get('destination'), 'ablegen bei')
    _refuse_position(ctx, args.get('destination'), 'drop_at')
    target = _resolve_target(args.get('destination'), ctx)
    # Optional per-move „mit Tempo" override; None → workflow-global tempo. Scales
    # every sub-motion of the place uniformly.
    tempo = _move_tempo(args)
    # Keep a held object's orientation across the place (RS-28); falls back to
    # the fixed jaw constant when nothing is held OR the carried roll cannot
    # reach the destination.
    roll = _carry_roll(ctx)
    if roll != GRASP_ROLL_RAD and _try_solve(ctx, target, roll=roll) is None:
        roll = GRASP_ROLL_RAD
    # Release from a safe height above the surface (clears a low container rim),
    # not just the grasp clearance — see DROP_HEIGHT_M. The clearance is OPTIONAL,
    # so it is bisected down to whatever is reachable here instead of refusing an
    # otherwise placeable target (see _reachable_release_clearance).
    _release_clear = _reachable_release_clearance(
        ctx, target, DROP_HEIGHT_M, roll=roll)
    drop_xyz = (target[0], target[1], target[2] + _release_clear)

    # HIGH-5 (symmetric with pickup): solve the DROP first; derive the approach
    # from the reachable envelope so an outer-ring destination whose drop is
    # reachable isn't refused because its +approach pose fell outside the annulus.
    # refuse_without_clearance=False: a place with no room above it still places
    # (see _solve_grasp_and_approach) — refusing here would undo the release-
    # clearance bisect two lines above.
    # purpose='place': the clamped-approach warning is GRASP-worded (Greifpunkt,
    # „wenn der Greifer das Objekt beim Anfahren berührt") and its 0.25 threshold
    # is derived from grasp geometry — see _solve_grasp_and_approach.
    drop_arm_q, above_arm_q = _solve_grasp_and_approach(
        ctx, drop_xyz, DEFAULT_APPROACH_HEIGHT_M, roll=roll,
        refuse_without_clearance=False, purpose='place',
        unreachable_de=_unreachable_target_de(ctx, args.get('destination')),
        label=_target_label(args.get('destination')))

    # Carry at the close the GRASP actually commanded, not at the profile's
    # full-closed value. The two are the same number on the OMX
    # (gripper_closed_rad −0.5 == the catalog close −0.5), so this is a no-op
    # there — but on the V1 the catalog closes at +0.05 inside a 0…0.90 band
    # while gripper_closed_rad is 0.0, so carrying at "closed" would demand more
    # closure than the grasp, into a 30 mm cube that is already blocking the
    # claw at ≈0.20 rad. That is a stall at Max_Torque for the whole carry +
    # descend, on EVERY place (invisible on the OMX by construction).
    #
    # None (a `lege ab` with nothing ever grasped this run) falls back to the old
    # value, so that path is unchanged too.
    _carry_close = getattr(ctx, 'last_commanded_close_rad', None)
    if _carry_close is None or not math.isfinite(float(_carry_close)):
        _carry_close = _gripper_closed(ctx)
    _carry_close = float(_carry_close)
    above_closed_q = above_arm_q + [_carry_close]
    drop_closed_q = drop_arm_q + [_carry_close]
    drop_open_q = drop_arm_q + [_gripper_open(ctx)]
    retreat_open_q = above_arm_q + [_gripper_open(ctx)]

    # APPROACH (carry to the hover above the target) — TRANSIT, zone-avoided.
    safe_move(ctx, ctx.last_full_joints, above_closed_q, DEFAULT_MOVE_DURATION_S,
              roll=roll, tempo=tempo)
    ctx.last_full_joints = above_closed_q
    ctx.last_arm_joints = above_arm_q
    # DESCEND to the place point — EXEMPT (raw).
    _publish_motion_t(ctx, above_closed_q, drop_closed_q, DEFAULT_APPROACH_DURATION_S, tempo)
    ctx.last_full_joints = drop_closed_q
    ctx.last_arm_joints = drop_arm_q
    # Gripper-only open (release) — EXEMPT (raw).
    _publish_motion_t(ctx, drop_closed_q, drop_open_q, DEFAULT_GRIPPER_DURATION_S, tempo)
    ctx.last_full_joints = drop_open_q
    # THE reference point of the recycled-object reclaim: the robot knows
    # where it put this object, because it drove there. Recorded only AFTER
    # the release publish has actually gone out — a refusal above (unreachable
    # drop, zone reroute failure) leaves the object still in the gripper, and
    # claiming a release that never happened would judge the next sighting
    # against a place the object has never been.
    note_object_released(ctx, (target[0], target[1]))
    # RETREAT back up to the hover — TRANSIT, zone-avoided.
    safe_move(ctx, drop_open_q, retreat_open_q, DEFAULT_APPROACH_DURATION_S,
              roll=roll, tempo=tempo)
    ctx.last_arm_joints = above_arm_q
    ctx.last_full_joints = retreat_open_q


# ── Grasp-split primitives (Phase 1) ─────────────────────────────────────────
# The one-block ``grasp_object`` ("Greife <Typ>") is decomposed into composable
# blocks the student sequences: ``fahre über`` (move_above) → ``senke auf``
# (descend_to) → ``schließe um`` (close_on_object) → ``hebe an`` (lift), each
# acting on a Greifziel (a ``Detection`` produced by perception_blocks.find_object,
# normally latched into a Blockly variable first). They reuse the SAME IK +
# trajectory path as ``_execute_pickup``; each is a single ``_publish_motion``.
# UNLIKE ``pickup``/``move_to`` (fixed ``GRASP_ROLL_RAD``, tag yaw ignored), the
# split blocks use the ORIENTED roll derived from the Greifziel's
# ``extras['tag_yaw']`` so an elongated object is pinched on the correct axis.
# Note (deliberate): each block re-solves its own target, so the HIGH-5
# approach/grasp coupling and cross-step ``motion_lock`` atomicity of the canned
# ``_execute_pickup`` are not shared — acceptable for the teaching path; the
# canned ``Greife`` remains the atomic option (and the loop body in Beginner mode).


# German wording for a value that is NOT a Greifziel handed to one of the three
# split-grasp ZIEL sockets. Named per block so the message says which block is
# holding the wrong value; the sentence is otherwise identical, because the
# remedy is. („schließe um" shipped this sentence first — the other two adopt it
# verbatim rather than each drifting their own phrasing.)
#
# This is a PROGRAM error, not a GraspSkip: no loop pass and no hat retry can
# turn a number/text/destination into a Greifziel, so swallowing it lets a
# „Solange sichtbar" loop descend on the object again and again with an open
# gripper and still report the run finished. See GraspSkip's contract.
_NOT_A_GREIFZIEL_DE = {
    'fahre über': (
        'Das ist kein Greifziel — „fahre über" braucht das Ergebnis von '
        '„finde …". Bitte „finde …" in einer Variable speichern und diese '
        'Variable hier einsetzen.'
    ),
    'senke auf': (
        'Das ist kein Greifziel — „senke auf" braucht das Ergebnis von '
        '„finde …". Bitte „finde …" in einer Variable speichern und diese '
        'Variable hier einsetzen.'
    ),
    'schließe um': (
        'Das ist kein Greifziel — „schließe um" braucht das Ergebnis von '
        '„finde …". Bitte „finde …" in einer Variable speichern und diese '
        'Variable hier einsetzen.'
    ),
}


# The generic „you never ran finde" message — correct ONLY when we have no idea
# why the Greifziel is missing.
_NO_GREIFZIEL_MSG = (
    'Kein Greifziel — bitte „finde …" benutzen, das Ergebnis in einer '
    'Variable speichern und mit „falls" prüfen.'
)


def _no_greifziel_error(ctx) -> WorkflowError:
    """The error for a split-grasp block that got no Greifziel.

    ``find_object`` returns ``None`` for FOUR different reasons — nothing of that
    type visible, visible but out of reach, visible but the orientation could not
    be read, and (the real one) the student never called „finde". Only the last
    is what the generic message describes, yet it was raised for all four: a
    student who did latch „finde" into a variable AND guard it with „falls" was
    told to do exactly the three things they had just done, while the true reason
    („außerhalb des Greifbereichs") appeared only as a ``[WARNUNG]`` log line.

    ``perception_blocks.find_object`` now records the reason on
    ``ctx.last_find_failure`` (a plain attribute, like ``ctx._grasp_check_warned``
    — the ctx is rebuilt per run, so it can never carry over between runs), and
    this promotes it to the error the student actually sees. No reason recorded →
    the generic message, byte-identical to before.

    CLASS follows the CAUSE, not the caller. A RECORDED reason is a per-instance
    world failure („außerhalb des Greifbereichs", „nichts sichtbar") that another
    loop pass on another object can succeed at → ``GraspSkip``. NO recorded
    reason means „finde …" never ran at all, i.e. the socket is empty in the
    PROGRAM: no pass and no retry can fill it, so it is a base ``WorkflowError``
    that ends the run instead of being swallowed by the „Solange sichtbar" loop
    for MAX_LOOP_ITERATIONS passes.

    The reason is THIS thread's (M1-b): ``find_failure_by_thread`` holds what
    each thread's last „finde" recorded, so another thread's failure never
    explains this thread's empty socket and never erases this thread's reason.
    A ctx that carries only the plain ``last_find_failure`` string (an older
    caller, a test that sets it) is read as before."""
    by_thread = getattr(ctx, 'find_failure_by_thread', None)
    if isinstance(by_thread, dict):
        reason = by_thread.get(threading.get_ident())
    else:
        reason = getattr(ctx, 'last_find_failure', None)
    if not isinstance(reason, str) or not reason.strip():
        return WorkflowError(_NO_GREIFZIEL_MSG)
    reason = sim_greifbereich_de(ctx, reason)
    return GraspSkip(
        f'{reason.strip()} (Der Block hat deshalb kein Greifziel bekommen — '
        'mit „falls Ziel" prüfen, bevor der Arm bewegt wird.)'
    )


def _greifziel_xyz_roll(ctx, ziel, block_de: str) -> tuple[float, float, float, float]:
    """Resolve a Greifziel (a ``Detection`` value) into the grasp ``(x, y, z)``
    plus the oriented wrist roll. ``block_de`` names the calling block for the
    wrong-value message („fahre über" / „senke auf").

    Raises a ``GraspSkip`` when a RECORDED per-instance reason explains the
    missing Greifziel, or when the tag orientation couldn't be read
    (``extras['tag_yaw']`` is ``None``) — both recoverable, so a "Solange
    sichtbar" loop swallows them and moves on instead of ABORTING the whole run,
    while a standalone use still fails loud (``GraspSkip`` IS a
    ``WorkflowError``). Raises a base ``WorkflowError`` for the two PROGRAM
    errors — an empty socket with no recorded reason, and a value that is not a
    Greifziel at all. Raises the PRECISE calibration error via ``_resolve_target``
    when the detection has no ``world_xyz_m`` yet. Never commits a blind
    fixed-roll grasp that would pinch an elongated object on its long axis."""
    if ziel is None:
        raise _no_greifziel_error(ctx)
    # A value that is NOT a Greifziel (a number, a text, a destination name, a
    # „Position von" dict): `variables_get` has output:null in Blockly, so ANY
    # variable plugs into this check:'Greifziel' socket in one drag. Refuse
    # BEFORE _resolve_target — it accepts a destination name and a {x, y, z}
    # dict happily, then hands back a point with no tag_yaw, and the student was
    # told „Die Ausrichtung des Objekts konnte nicht bestimmt werden — bitte den
    # Tag flach … aufkleben." about a pinned destination that has no tag at all.
    if not _is_greifziel(ziel):
        raise WorkflowError(_NOT_A_GREIFZIEL_DE[block_de])
    x, y, z = _resolve_target(ziel, ctx)   # Detection.world_xyz_m + precise calib error
    tag_yaw = None
    extras = getattr(ziel, 'extras', None)
    if isinstance(extras, dict):
        tag_yaw = extras.get('tag_yaw')
    if tag_yaw is None:
        raise GraspSkip(
            'Die Ausrichtung des Objekts konnte nicht bestimmt werden — bitte den '
            'Tag flach und gut sichtbar aufkleben.'
        )
    roll = compute_grasp_roll(ctx, x, y, float(tag_yaw))
    return float(x), float(y), float(z), roll


def _greifziel_approach(ziel) -> float:
    """Hover/approach height for a Greifziel: the recipe value baked onto the
    detection by ``find_object`` (``extras['approach_clear_m']``), else the
    module default. Never raises.

    NaN/inf passes ``float()`` and then poisons the whole approach: NaN makes
    ``max(0.0, nan)`` = nan, the bisect's first probe reaches the grasp height
    itself, and „fahre über" silently BECOMES „senke auf" — measured 2026-09-07
    with ``approach_clear_m = nan``: 75 waypoints published, ending at TCP z =
    the grasp height, with zero log lines. Not reachable through the shipped
    hardcoded catalog, so this is a fail-loud-on-garbage guard, not a live fix."""
    extras = getattr(ziel, 'extras', None)
    if isinstance(extras, dict):
        raw = extras.get('approach_clear_m')
        if raw is not None:
            try:
                value = float(raw)
            except (TypeError, ValueError):
                value = None
            if value is not None and math.isfinite(value):
                return value
    return DEFAULT_APPROACH_HEIGHT_M


@moves_the_arm
def move_above(ctx, args: dict[str, Any]) -> None:
    """„fahre über <Ziel>" — hover straight above the Greifziel at its approach
    height, with the oriented wrist roll. Gripper state carried unchanged."""
    _require_seeded_start_pose(ctx)
    ziel = args.get('ziel')
    x, y, z, roll = _greifziel_xyz_roll(ctx, ziel, 'fahre über')
    approach = _greifziel_approach(ziel)
    # Clamp the hover to the reachable envelope (reuse the canned path's HIGH-5
    # bisection) instead of REFUSING an outer-ring object whose grasp `finde`
    # already accepted but whose +approach pose is just outside the shrinking
    # annulus — solves the grasp first (raises only if THAT is unreachable) and
    # derives the largest reachable hover.
    try:
        _grasp_q, arm_q = _solve_grasp_and_approach(ctx, (x, y, z), approach, roll=roll)
    except GraspSkip:
        # The only GraspSkip this can raise is the no-approach-clearance refusal:
        # this instance sits at a radius where the arm cannot come down on it at
        # all. Mark it SKIPPED before re-raising, exactly as grasp_object does, so
        # a „Solange sichtbar" loop excludes it next pass and TERMINATES. Without
        # this the loop swallowed the GraspSkip, nothing grew the claim/skip
        # count, and it burned its three stall passes before ending on the
        # alarming „kein Fortschritt" instead of simply moving on.
        from physical_ai_server.workflow import claims as _claims
        _claims.skip_tag(ctx, getattr(ziel, 'aruco_id', None))
        raise
    q_end = arm_q + [ctx.last_full_joints[_n(ctx)]]
    # TRANSIT (hover above the object) — route around any no-go zone. Optional
    # per-move „mit Tempo" override; None → workflow-global tempo.
    try:
        safe_move(ctx, ctx.last_full_joints, q_end, DEFAULT_MOVE_DURATION_S, roll=roll,
                  tempo=_move_tempo(args))
    except TooNearTheTower:
        raise skip_at_the_tower(ctx, ziel.aruco_id) from None
    ctx.last_arm_joints = arm_q
    ctx.last_full_joints = q_end


# How far the tool may already be off the target column and still count as a
# STRAIGHT-DOWN descend (metres). Below this the move is the grasp corridor,
# which is deliberately EXEMPT from the Sperrzone check (zones are user
# obstacles, never the table or the target — see ``_execute_pickup``). Above it
# the move is a whole-arm TRANSIT and must be zone-checked like every other one.
# 5 mm is well under the 12 mm grasp clearance, so the exemption still covers a
# genuine descend from a hover that the previous block just reached.
# Pinned in the WIDENING direction (the one that could silently revert the fix):
# mutation-tested 2026-09-08 at 0.05 and 9.99, both fail
# test_motion_handlers::test_descend_to_from_elsewhere_is_a_transit_and_IS_zone_checked.
# Narrowing it to 0 makes every descend a transit, which is the safe side.
_DESCEND_TRANSIT_TOL_M = 0.005


@moves_the_arm
def descend_to(ctx, args: dict[str, Any]) -> None:
    """„senke auf <Ziel>" — descend straight down to the Greifziel's grasp height
    with the oriented wrist roll. Gripper state carried unchanged (open,
    normally).

    Sperrzonen: a descend from DIRECTLY above the target is the grasp corridor
    and stays exempt (raw ``_publish_motion``), but this block is only a descend
    when the arm is already over the target. Whenever it is not — the first
    motion of a program, after „Heimposition", after a replay, after „lege ab" —
    it is a whole-arm TRANSIT, and it used to publish that transit raw. Measured
    2026-09-07, omx_full, zone {min [0.125, −0.035, 0.038], max [0.175, 0.035,
    0.058]}: 31 waypoints, **22 blocked segments**, and NOT ONE zone log line,
    while „fahre über"/„bewege zu"/„aufnehmen" all correctly refused the same
    geometry. Worse, it left the arm's own links INSIDE the box, so every
    subsequent zone-checked block then refused via
    ``path_guard._static_overlap_refusal`` with „Die Sperrzone liegt schon in der
    jetzigen Stellung des Arms auf dem Roboter selbst … bitte weiter weg vom
    Roboterfuß zeichnen" — about a zone nowhere near the foot. Routing the
    transit half through ``safe_move`` fixes both: the arm never enters the box,
    so it is never trapped in it."""
    _require_seeded_start_pose(ctx)
    ziel = args.get('ziel')
    x, y, z, roll = _greifziel_xyz_roll(ctx, ziel, 'senke auf')
    arm_q = _solve_or_raise(ctx, (x, y, z), roll=roll, label='Ziel')
    # F21 (owner decision Q3): from anywhere but straight above, the block
    # first runs „fahre über" for the same Greifziel and only then descends — a
    # descend that started elsewhere used to swing in LOW, sideways at grasp
    # height.
    if not _is_straight_down(ctx, x, y):
        move_above(ctx, {'ziel': ziel})
    q_end = arm_q + [ctx.last_full_joints[_n(ctx)]]
    try:
        if _is_straight_down(ctx, x, y):
            # Grasp corridor — EXEMPT (raw), same rule as _execute_pickup's descend.
            _publish_motion(ctx, ctx.last_full_joints, q_end, DEFAULT_GRASP_DURATION_S)
        else:
            # The hover could not be reached straight above (a clamped edge):
            # still a transit, still zone-checked.
            safe_move(ctx, ctx.last_full_joints, q_end, DEFAULT_GRASP_DURATION_S,
                      roll=roll)
    except TooNearTheTower:
        raise skip_at_the_tower(ctx, ziel.aruco_id) from None
    ctx.last_arm_joints = arm_q
    ctx.last_full_joints = q_end


def _is_straight_down(ctx, x: float, y: float) -> bool:
    """True when the tool is already within ``_DESCEND_TRANSIT_TOL_M`` of the
    (x, y) column it is about to descend onto.

    Fails CLOSED (returns False → the move is treated as a transit and gets the
    zone check) whenever the current pose cannot be read: no solver, a raising
    ``fk``, or a short joint vector. Treating an unknown as "already above" would
    reinstate the exact bypass this exists to close."""
    ik = getattr(ctx, 'ik', None)
    pose = getattr(ctx, 'last_full_joints', None)
    if ik is None or not pose:
        return False
    try:
        fk = ik.fk([float(v) for v in pose[:_n(ctx)]])
    except Exception:  # noqa: BLE001 — unknown pose ⇒ treat as a transit
        return False
    if fk is None:
        return False
    try:
        _R, t = fk
        return math.hypot(float(t[0]) - float(x),
                          float(t[1]) - float(y)) <= _DESCEND_TRANSIT_TOL_M
    except (TypeError, ValueError, IndexError):
        return False


@moves_the_arm
def close_on_object(ctx, args: dict[str, Any]) -> None:
    """„schließe um <Ziel>" — close the gripper to the Greifziel's tuned close
    angle (``extras['gripper_close_rad']``) at the current arm pose, falling back
    to the generic close (:func:`_pickup_close`) when the angle is
    missing/malformed."""
    ziel = args.get('ziel')
    # Consistent with the other split blocks: a missing Greifziel is a recoverable
    # skip (a loop moves on; standalone fails loud) — NOT a silent full-close,
    # which could over-close (overload) on a wide object.
    if ziel is None:
        raise _no_greifziel_error(ctx)
    # A value that is NOT a Greifziel (a number, a text, a destination name, a
    # position dict — `variables_get` has output:null in Blockly, so ANY variable
    # plugs into this check:'Greifziel' socket) used to fall silently through to
    # the profile's HARDEST close: measured 2026-09-07 with a variable holding
    # 42.0 → err=None, commanded −0.5 / 0.0 / 0.0 with an EMPTY log on all three
    # arms. There are FIVE ``check: 'Greifziel'`` sockets in the block set
    # (`edubotics_move_above`, `edubotics_descend_to`, `edubotics_close_on_object`
    # in blocks/motion.js; `edubotics_object_position`, `edubotics_mark_done` in
    # blocks/perception.js) and three of them already fail loud („Ziel-Wert
    # konnte nicht ausgewertet werden." / „Greifziel hat keine Marker-ID.").
    # This one squeezed the jaws shut instead, which is the worst possible
    # answer to "I don't understand this value" — and the argument is „three of
    # five", not the „three of four" an earlier revision claimed, so consistency
    # is the weaker half of the case and the SQUEEZE is the strong half.
    #
    # A base WorkflowError, NOT a GraspSkip: the wrong VALUE is a program error
    # no loop pass can fix. Measured 2026-09-07 with this raised as a GraspSkip,
    # 3 cubes, body = the split blocks: the loop swallowed it three times, the
    # arm descended onto the cube three times with an OPEN gripper, 21 motion
    # chunks were published, and the run reported phase `finished`, green.
    if not _is_greifziel(ziel):
        raise WorkflowError(_NOT_A_GREIFZIEL_DE['schließe um'])
    _require_seeded_start_pose(ctx)
    close_rad = _pickup_close(ctx)
    extras = getattr(ziel, 'extras', None)
    if isinstance(extras, dict):
        raw = extras.get('gripper_close_rad')
        if raw is not None:
            try:
                parsed = float(raw)
            except (TypeError, ValueError):
                parsed = None
            if parsed is None or not math.isfinite(parsed):
                # NaN/inf passes float() but would command a garbage angle.
                close_rad = _pickup_close(ctx)
            elif not (min(_gripper_closed(ctx), _gripper_open(ctx)) <= parsed
                      <= max(_gripper_closed(ctx), _gripper_open(ctx))):
                # A catalog value OUTSIDE the physical band is corrupt, and the
                # old code CLAMPED it — which on a non-negative-close gripper
                # clamps toward the OPEN end: gripper_close_rad=100 → the open
                # command, i.e. the jaws opened FULLY on a „schließe um", and that value was then stored as
                # ctx.last_commanded_close_rad, pushing _held_threshold_rad onto
                # its out-of-band fallback so check_grasp_held answered True
                # unconditionally. Fall back to the documented generic close
                # instead of commanding the opposite of what the block says.
                close_rad = _pickup_close(ctx)
                ctx.log(
                    '[WARNUNG] Der hinterlegte Greif-Winkel für dieses Objekt '
                    'liegt außerhalb des Greifer-Bereichs — es wird der '
                    'Standard-Greifwinkel benutzt.'
                )
            else:
                close_rad = parsed
    q_start = ctx.last_full_joints
    q_end = q_start[:_n(ctx)] + [close_rad]
    _publish_motion(ctx, q_start, q_end, DEFAULT_GRIPPER_DURATION_S)
    ctx.last_full_joints = q_end
    # Record the COMMANDED close (the Greifziel's tuned angle) for the
    # per-object grasp-held threshold.
    ctx.last_commanded_close_rad = close_rad
    # The split grasp path's pick-up event: from here until „ablegen bei" /
    # „öffne Greifer" this tag travels with the gripper, so the reclaim must not
    # judge any sighting of it. The split path never CLAIMS (that is „merke … als
    # erledigt"), and marking an unclaimed tag as carried is harmless.
    note_object_picked_up(ctx, getattr(ziel, 'aruco_id', None))


_LIFT_NOT_SOLVABLE_DE = (
    '[WARNUNG] „hebe an" hat den Arm nicht bewegt — aus dieser Stellung '
    'kann der Arm nicht senkrecht nach oben fahren.'
)
_LIFT_NOT_SOLVABLE_HOME_DE = (
    _LIFT_NOT_SOLVABLE_DE + ' „hebe an" gehört hinter „Greife" oder „schließe '
    'um"; aus der Grundstellung heraus gibt es nichts anzuheben.'
)
# B7: „hebe an" that cannot rise any further. The „Greife" clause is said only
# while an object is carried (``ctx.carried_tag``): right after „Greife" the
# hover is already the top, so it explains the no-op; in a program that never
# grasped it described an object that is not there.
_LIFT_AT_TOP_DE = (
    '[WARNUNG] „hebe an" hat den Arm nicht bewegt — über dieser Stelle ist er '
    'schon so hoch, wie er kommt.'
)
_LIFT_AT_TOP_CARRYING_DE = _LIFT_AT_TOP_DE + ' „Greife" hebt das Objekt bereits vom Tisch ab.'
# „In the Grundstellung" for N8's wording: every arm joint within this of HOME
# (the same 0.01 rad the manual home glide calls „steht bereits in der
# Grundstellung").
_HOME_POSE_TOL_RAD = 0.01


def _is_at(ctx, joints, tol_rad: float) -> bool:
    """True when every arm joint of ``ctx.last_full_joints`` is within
    ``tol_rad`` of ``joints``. Never raises."""
    try:
        n = _n(ctx)
        pose = [float(v) for v in list(getattr(ctx, 'last_full_joints', None) or [])[:n]]
        if len(pose) != n or len(joints) != n:
            return False
        return all(abs(a - b) <= tol_rad for a, b in zip(pose, joints))
    except Exception:  # noqa: BLE001 — an unknown pose is at no known one
        return False


def _is_home_pose(ctx) -> bool:
    """True when the arm stands at the profile's HOME."""
    return _is_at(ctx, _home_joints(ctx), _HOME_POSE_TOL_RAD)


@moves_the_arm
def lift(ctx, args: dict[str, Any]) -> None:
    """„hebe an" — raise the end-effector straight up by the default approach
    height from its CURRENT position, preserving the wrist roll (j5) so a held
    object isn't twisted, and the gripper state so a held object stays held.

    A lift that cannot rise at all is reported as exactly that and does NOT
    move the arm. It used to borrow :func:`_solve_grasp_and_approach` wholesale,
    which meant two wrong things on an arm with a low top-down ceiling:
    ``_execute_pickup`` already ends AT the hover, which is already clamped at
    that ceiling, so a following „hebe an" bisected to 0 mm — and it then blamed
    „Ziel liegt am Rand des Greifbereichs" in the middle of the pick band, not at
    an edge. It also cannot raise :func:`_solve_grasp_and_approach`'s new
    no-clearance refusal: a maxed-out lift is a legitimate no-op, not a failed
    grasp, and aborting the run there would break „Greife" → „hebe an"."""
    _require_seeded_start_pose(ctx)
    cur = ctx.last_full_joints
    if ctx.ik is None:
        raise WorkflowError(
            'Roboter-Beschreibung nicht verfügbar — der Bewegungsrechner (IK) '
            'konnte nicht gestartet werden. Bitte die Umgebung neu starten.'
        )
    pose = ctx.ik.fk(cur[:_n(ctx)])
    if pose is None:
        raise WorkflowError('Aktuelle Position ist unbekannt.')
    _R, t = pose
    x, y, z = float(t[0]), float(t[1]), float(t[2])
    # Step 1 keeps BOTH of the guards the old ``_solve_or_raise`` call carried,
    # but stops conflating them.
    #
    #   * BELOW THE TABLE is still a HARD refusal, unchanged and unchangeable
    #     (Rule §2): the current pose has the tool under the measured plane and
    #     no lift may be computed from it.
    #   * NOT SOLVABLE is now a German warn-and-do-nothing. „hebe an" raises a
    #     straight-up lift, which only EXISTS for a pose inside the solver's
    #     strict-vertical image — and the Feetech HOME is deliberately
    #     OUTSIDE it:
    #
    #       omx_full     fk(HOME) = [0.1582, −0.0016, 0.1390]  solve → ok    lift OK
    #       v1_studio    fk(HOME) = [0.0125,  0.0000, 0.5541]  solve → None  lift ERROR
    #
    #     and the error was „Position außerhalb des Arbeitsbereichs — bitte das
    #     Objekt in den markierten Greifbereich legen", i.e. it blamed an OBJECT
    #     for the arm's own pose and HARD-ABORTED the run. Reached by
    #     home→lift, replay→lift, open_gripper→lift, wait→lift and every
    #     permutation where „hebe an" precedes „fahre über"/„senke auf". A lift the arm cannot compute is a no-op, the
    #     same verdict the „already as high as it goes" branch below reaches, so
    #     it says so and moves on instead of killing the program.
    floor_z = _floor_z_at(ctx, x, y)
    if floor_z is not None and z < floor_z - WORKSPACE_FLOOR_MARGIN_M:
        raise WorkflowError('Zielpunkt liegt unter der Tischebene.')
    cur_arm_q = _try_solve(ctx, (x, y, z))
    if cur_arm_q is None:
        # N8: the Grundstellung half of the sentence is said only when the arm
        # IS there — anywhere else it would describe a pose the arm is not in.
        ctx.log(_LIFT_NOT_SOLVABLE_HOME_DE if _is_home_pose(ctx)
                else _LIFT_NOT_SOLVABLE_DE)
        ctx.last_arm_joints = list(cur[:_n(ctx)])
        return
    # Clamp the lift to the reachable envelope so an outer-ring grasp is never
    # STRANDED at table level by an unreachable full +approach lift: the current
    # (reachable) pose is the lower bound, the lift bisects up to the max
    # reachable height.
    rise_m, above_q = _max_reachable_rise(
        ctx, (x, y, z), DEFAULT_APPROACH_HEIGHT_M, fallback_q=cur_arm_q)
    if rise_m <= _MIN_APPROACH_CLEARANCE_M:
        # Nothing to gain — say so plainly and publish NOTHING (the old code
        # published a zero-length move and warned about the wrong thing).
        ctx.log(_LIFT_AT_TOP_CARRYING_DE
                if getattr(ctx, 'carried_tag', None) is not None
                else _LIFT_AT_TOP_DE)
        ctx.last_arm_joints = list(cur[:_n(ctx)])
        return
    if rise_m < _APPROACH_WARN_FRAC * DEFAULT_APPROACH_HEIGHT_M:
        ctx.log(
            f'[WARNUNG] Nur {rise_m * 1000:.0f} mm angehoben (gewünscht: '
            f'{DEFAULT_APPROACH_HEIGHT_M * 1000:.0f} mm) — höher kommt der Arm '
            'über dieser Stelle nicht.'
        )
    # j5 is (very nearly) pure tool roll about the top-down tool axis — the tip
    # sits within ~1.6 mm of that axis (the EE y-offset the IK itself ignores) —
    # so overriding j5 after the solve keeps the position to sub-grasp-tolerance
    # while preserving the held object's orientation.
    arm_q = list(above_q)
    arm_q[_roll_idx(ctx)] = cur[_roll_idx(ctx)]
    q_end = arm_q + [cur[_n(ctx)]]
    # TRANSIT (straight-up lift) — route around any no-go zone. Optional per-move
    # „mit Tempo" override; None → workflow-global tempo.
    # roll= must be the SOLVER's roll argument, not the joint value (see
    # _roll_arg): a no-go-zone reroute re-solves its via-points with it, and on
    # the V1 the raw joint value would mirror the wrist at every one of them.
    safe_move(ctx, cur, q_end, DEFAULT_APPROACH_DURATION_S,
              roll=_roll_arg(ctx, cur), tempo=_move_tempo(args))
    ctx.last_arm_joints = arm_q
    ctx.last_full_joints = q_end


WAIT_SECONDS_MAX = 300.0  # 5 minutes — anything longer is almost certainly a mistake


_WAIT_NEEDS_A_NUMBER_DE = '„warte" braucht eine Zahl (Sekunden).'


def wait_seconds(ctx, args: dict[str, Any]) -> None:
    # F14: a text value or an EMPTY socket used to wait a silent 1 s (and a
    # digit text like "2" was coerced). Reachable without a crafted payload:
    # `variables_get` has no Blockly output type, so any variable connects to
    # the check:'Number' SECONDS socket. Refused in German now, like every
    # other number socket of the interpreter (area A's _as_number); a bool is
    # not a number of seconds either.
    raw = args.get('seconds')
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise WorkflowError(_WAIT_NEEDS_A_NUMBER_DE)
    try:
        duration = float(raw)
    except (OverflowError, ValueError):
        raise WorkflowError(_WAIT_NEEDS_A_NUMBER_DE) from None
    # NaN falls through EVERY comparison below (`nan < 0`, `nan > MAX` and
    # `monotonic() < nan` are all False), so „warte N Sekunden" silently waited
    # 0.000 s and logged nothing — measured 2026-09-07. It is refused like any
    # other value that is not a number of seconds.
    #
    # NaN ONLY — `inf` is deliberately left to the WAIT_SECONDS_MAX branch
    # below, which handles it correctly: it waits to the cap and logs the
    # German [WARNUNG]. Using isfinite() here would swallow that warning.
    if math.isnan(duration):
        raise WorkflowError(_WAIT_NEEDS_A_NUMBER_DE)
    if duration < 0:
        duration = 0.0
    if duration > WAIT_SECONDS_MAX:
        # Hard cap so a student typing 99999 doesn't wedge the
        # workflow for 27 hours. Audit §G4.
        ctx.log(
            f'[WARNUNG] Warte-Dauer auf {WAIT_SECONDS_MAX:.0f} s begrenzt '
            f'(angefordert: {duration:.0f} s).'
        )
        duration = WAIT_SECONDS_MAX
    # Release ctx.motion_lock for the wait, exactly like
    # perception_blocks._poll_until and interpreter._exec_wait_until already do,
    # and for the same reason (audit S1): a hat handler runs its whole body
    # under `with ctx.motion_lock`, so a „warte N Sekunden" inside a „wenn …"
    # block pinned the lock for its whole duration and starved every other
    # motion thread. Measured 2026-09-07: a hat running `warte 2 s` under the
    # lock made the main stack wait 1.89 s for its next move (3.22 s vs a 0.53 s
    # baseline in a second run). Waiting is not moving, so the lock is a
    # "wait barrier", never a "block-everyone-else barrier". Re-acquired in the
    # `finally` so the hat handler resumes with the invariants it had.
    motion_lock = getattr(ctx, 'motion_lock', None)
    released = False
    if motion_lock is not None:
        try:
            motion_lock.release()
            released = True
        except RuntimeError:
            # Not held by this thread (the ordinary main-stack case) — nothing
            # to release, and nothing to re-acquire in the finally.
            released = False
    try:
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            if ctx.should_stop():
                raise WorkflowError('Workflow wurde gestoppt.')
            # max(0.0, ...) guards against negative sleep arg in the
            # final iteration where deadline can be < monotonic() by a few
            # microseconds (audit §F10).
            time.sleep(max(0.0, min(0.05, deadline - time.monotonic())))
    finally:
        if released and motion_lock is not None:
            # Restore the caller's invariant unconditionally — see
            # _reacquire_after_release for why a bounded-then-raise reacquire
            # here silently killed the hat handler for the rest of the run.
            _reacquire_after_release(ctx)
