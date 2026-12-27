#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Replay of hand-guided trajectories on the Roboter Studio workflow runtime.

A recorded trajectory (CONTRACT B: ``{"fps": int, "points": [[j1..j5, grip,
t_s], ...]}``) is played back by ``replay_trajectory`` (a first-class Blockly
statement block) OR by the ``/workshop/replay`` service in ``physical_ai_server``
— both go through the SAME ``resegment_trajectory`` helper here so the safety
story is identical.

CRITICAL SAFETY (Rule §2 divergence, documented): a replay drives the arm along
an ARBITRARY recorded JOINT path, so it deliberately BYPASSES the IK reach
annulus that gates every other motion block (it protects against unreachable
Cartesian targets; a recorded joint path is reachable by construction — the arm
was physically hand-guided through it). What it does NOT bypass:

* the WORKSPACE FLOOR — every recorded waypoint AND the synthetic lead-in are
  floor-checked (``point_floor_check`` / ``lead_in_floor_check``) and a dip below
  the table REFUSES the replay;
* the SPERRZONEN — this list used to omit them and the code used to match:
  measured 2026-09-07, omx_full, one zone {min [0.125, −0.035, 0.038], max
  [0.175, 0.035, 0.058]}, a replay published 75 waypoints of which 11 consecutive
  pairs swept the zone, with NO zone log line at all. A recorded path cannot be
  REROUTED (there is nothing to re-solve — that is the whole point of a replay),
  so the only correct answer is the one the floor check already gives: REFUSE,
  in German, before publishing anything;
* the per-joint VELOCITY floor: the recorded timestamps are never
published raw × speed. Each consecutive recorded pair is re-segmented through
``build_segment`` (whose ``_velocity_safe_duration`` floor extends any segment
that would exceed the safe per-joint velocity), so a ``speed`` of ×2 becomes
"≤×2, clamped where unsafe". A velocity-safe quintic lead-in from the arm's
CURRENT pose to the first recorded point is prepended so playback never jumps the
arm from wherever it is to the recording's start.

This is a WORKFLOW-LEVEL teaching feature (Rule §2), NOT an inference safety
envelope: it runs only on the workflow runtime and never reshapes a
recorded/replayed *inference* action.
"""

from __future__ import annotations

import math
import threading
from typing import Any

from physical_ai_server.workflow.handlers.motion import (
    TowerCheckStopped,
    WorkflowError,
    _hold_motion_lock,
    _release_motion_lock,
    _require_seeded_start_pose,
    _warn_unreadable_zones,
    home,
    home_from_observation,
    tower_path_verdict,
    tower_refusal,
)
from physical_ai_server.workflow.trajectory_builder import (
    DEFAULT_FPS,
    JOINT_VELOCITY_LIMIT_RAD_S,
    build_linear_segment,
    build_segment,
    chunked_publish,
)


# Playback speed multiplier clamp. Below the floor a replay would crawl; above
# the ceiling the velocity floor would extend most segments anyway (so a higher
# request is meaningless), and we never want a runaway multiplier from a crafted
# workflow_json. The velocity floor is the real safety bound; this just keeps the
# knob sane.
REPLAY_SPEED_MIN = 0.25
REPLAY_SPEED_MAX = 3.0
# Requested duration of the velocity-safe quintic lead-in from the arm's current
# pose to the first recorded waypoint (build_segment extends it if the arm is far
# from the recording's start).
DEFAULT_LEAD_IN_S = 1.5
# Hard bound on a recording's own TIME COLUMN (seconds from its first to its
# last point). It bounds the whole stream ONLY together with extract_points'
# non-decreasing check — alone it measures the endpoints while the cost is
# per-pair; see extract_points for the measured 114-byte bypass. The recorder's
# cap is RECORD_MAX_S = 120 s, so this is ~5x any real recording and refuses
# only a corrupt or hand-crafted one.
MAX_TRAJECTORY_SPAN_S = 600.0
# Replay streams are published POSITION-ONLY, and that is load-bearing on the
# OMX. `resegment_trajectory(with_velocities=True)` attaches central-difference
# velocities, so the LAST point of every ~1 s chunk carries the arm's non-zero
# mid-motion velocity — and ros2_controllers' JointTrajectoryController rejects
# any trajectory whose last point has a non-zero velocity
# (`allow_nonzero_velocity_at_trajectory_end`, default FALSE since
# ros2_controllers 4.0.0, i.e. every ROS 2 Jazzy build; the overlay YAML does not
# set it). The rejection is a controller log line only ("Velocity of last
# trajectory point of joint … is not zero") — nothing reaches the student.
# Measured 2026-09-13 on a 15 s recording through this module + chunked_publish:
# 13 of 14 chunks rejected, 0.8 s of 16.4 s accepted — the arm did not move, or
# only for the last fraction of a second. Position-only chunks are the shape
# every workflow move has always published, and the controller interpolates
# them linearly at 30 Hz. The Feetech driver ignores velocities either way.
# Do NOT turn this back on without also making every chunk end at rest (a stop
# every second) or setting that controller parameter (an overlay + Rule §2
# review), and a rig measurement.
REPLAY_PUBLISHES_VELOCITIES = False
# Floor on one recorded pair's playback step (see resegment_trajectory).
_MIN_PAIR_DT_S = 0.001
# The joint-1 window on replays (spec 40 S6.3; decision D34). The arm model cuts
# joint 1 to the contract's window (the OMX: ±100°) in ``joint_limits``, which
# the IK, the jog and the Positionen honour; a recorded take is a joint path
# and never asks the IK, so both replay paths check it here. A reading at the
# window's edge may sit this far outside it (servo readback noise at a stop,
# the Positionen's tolerance).
TOWER_JOINT1_WINDOW_DE = 'Diese Bewegung dreht den Arm zu weit nach hinten zum Kameraturm.'
_JOINT1_WINDOW_TOL_RAD = 0.005
# The tower check of a long take takes a moment (decision D70: a 120 s take
# judged before its first chunk, about 0.5-1.3 s here, plausibly 3-5 times that
# on a Pi): past this much the Protokoll says why the arm waits, once.
TOWER_CHECK_SLOW_S = 1.0
TOWER_CHECK_SLOW_DE = 'Die Bewegung wird auf Abstand zum Kameraturm geprüft – einen Moment …'
# /workshop/replay answers once the take's tower check has ended, and on a Pi
# that check of a fast 120 s take can outlast the page's 10 s service timeout
# (useRosServiceCaller): a refusal answered later than this is said on
# /task/status too (X-REPLAYCHECK).
MANUAL_REPLAY_ANSWER_LATE_S = 8.0
# A manual replay that „Beenden" (hand_guide false) ended before the arm moved.
MANUAL_REPLAY_ENDED_DE = ('Wiedergabe abgebrochen — der Handbetrieb wurde beendet, '
                          'bevor sich der Arm bewegt hat. Bitte erneut abspielen.')
# Contract-B point layout: [j1..jn, grip, t_s] — (num_arm_joints + 2) floats.
# 7 is the OMX width (n=5); extract_points/resegment_trajectory take the arm's
# ``num_arm_joints`` and derive the width, asserting it EXACTLY (§16.4 rail #2).
_POINT_LEN = 7


def _replay_tempo(ctx) -> float:
    """The workflow-global run-bar Tempo as a replay speed multiplier.

    Reads ``ctx.tempo`` through motion's own resolver so the clamp window
    ([_TEMPO_MIN, _TEMPO_MAX]) and the "non-finite / non-positive / non-numeric →
    1.0" rule are the SAME ones every other motion block uses — one definition of
    Tempo, not two. Never raises: any ctx without the field (every
    non-Roboter-Studio path, every test double) resolves to 1.0, i.e. today's
    behaviour."""
    try:
        from physical_ai_server.workflow.handlers.motion import _resolve_tempo
        return float(_resolve_tempo(ctx, None))
    except Exception:  # noqa: BLE001 — a teaching knob never breaks a replay
        return 1.0


def clamp_speed(raw: Any) -> float:
    """Clamp a replay-speed request to ``[REPLAY_SPEED_MIN, REPLAY_SPEED_MAX]``;
    non-numeric / non-finite / non-positive → 1.0 (normal speed)."""
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(val) or val <= 0.0:
        return 1.0
    return max(REPLAY_SPEED_MIN, min(REPLAY_SPEED_MAX, val))


def extract_points(traj: Any, num_arm_joints: int = 5) -> list[list[float]]:
    """Validate a CONTRACT-B trajectory (``{"fps", "points"}`` dict OR a bare
    points list) and return the list of ``[j1..jn, grip, t_s]`` rows.

    Width is asserted EXACTLY ``num_arm_joints + 2`` (§16.4 permanent rail #2):
    a short row was always refused; a WIDE row used to be silently TRUNCATED
    (``p[:_POINT_LEN]``) — an 8-wide point from a 6-DOF arm on a 5-DOF build
    would narrow silently into a plausible-but-wrong command. Both directions now refuse.

    The TIME COLUMN is bounded too — by MONOTONICITY *and* the endpoint span,
    and the pair is the point. Nothing else bounds it: the cloud's
    ``validate_trajectory`` caps the point count, the width, the JSON size and
    the fps, but never ``t_s``, and ``/workflow/start`` over rosbridge
    authenticates nobody. ``resegment_trajectory`` turns each pair into
    ``round(dt * 30)`` waypoints, so the time column is a direct multiplier on
    memory. Measured 2026-09-07: dt = 1 s → 31 waypoints, dt = 1000 s → 30 001
    (~6 MB), and a TWO-POINT payload of 97 BYTES with dt = 1e9 implies ~3·10^10
    waypoints against a 6 GB container ``mem_limit`` — i.e. an OOM-kill of the
    whole ROS node from a payload smaller than this docstring.

    The endpoint span ALONE did not deliver that (measured 2026-09-08 on a
    working-tree revision — it never reached a student, and neither check exists
    on the pre-round `main`): it bounds ``rows[-1][-1] - rows[0][-1]`` while the cost is
    per-pair, so a payload with an internal time SPIKE and a tiny span sailed
    through — ``[0, 2000, 0.1]`` is 114 bytes and 60 002 waypoints. Requiring the
    column to be NON-DECREASING closes it, because then ``sum(dt)`` IS that span
    and one number bounds the whole stream. Both caps are generous by two orders
    of magnitude against the recorder's own ``RECORD_MAX_S`` of 120 s and its
    strictly-increasing ``time.monotonic()`` stamps, so no real recording can
    reach either.

    Raises a German ``WorkflowError`` on a malformed/short/corrupt recording so
    replay fails loud instead of driving garbage."""
    if isinstance(traj, dict):
        points = traj.get('points')
    else:
        points = traj
    if not isinstance(points, (list, tuple)) or len(points) < 2:
        raise WorkflowError('Die Aufnahme enthält keine Bewegung.')
    point_len = int(num_arm_joints) + 2
    rows: list[list[float]] = []
    for p in points:
        if not isinstance(p, (list, tuple)) or len(p) != point_len:
            raise WorkflowError('Die Aufnahme ist beschädigt.')
        try:
            row = [float(v) for v in p[:point_len]]
        except (TypeError, ValueError):
            raise WorkflowError('Die Aufnahme ist beschädigt.')
        if not all(math.isfinite(v) for v in row):
            raise WorkflowError('Die Aufnahme ist beschädigt.')
        rows.append(row)
    # TWO conditions, and NEITHER is sufficient alone (measured 2026-09-08).
    # The endpoint span was the only check and it bounds the wrong quantity: the
    # cost is driven by the PER-PAIR dt, because resegment_trajectory emits
    # round(dt * 30) waypoints per consecutive pair. A three-point payload whose
    # first and last stamps are close but which contains an internal SPIKE has a
    # tiny span and an enormous per-pair dt:
    #   0 -> 2000  -> 0.1   (114 B)  ->  60 002 waypoints   (span 0.1 s: passed)
    #   0 -> 20000 -> 0.1   (115 B)  -> 600 002 waypoints   (span 0.1 s: passed)
    # scaled to 1e9 that is ~6·10^10 waypoints against the 6 GB container
    # mem_limit — the OOM-kill of the whole ROS node, from a payload under
    # 120 bytes, i.e. exactly what this cap exists to prevent.
    # MONOTONICITY is what makes the endpoint check complete: with every dt >= 0,
    # sum(dt) IS the endpoint span, so one bound covers the total waypoint count
    # (<= 30 * span + pairs). It costs honest recordings nothing —
    # _manual_record_sample stamps t = time.monotonic() - start, strictly
    # increasing by construction. Both failures are one refusal because the
    # sentence already names both ("zu lang ODER ihre Zeitangaben sind
    # beschädigt"): a student cannot act differently on the two.
    times = [r[-1] for r in rows]
    span = times[-1] - times[0]
    monotonic = all(times[i + 1] >= times[i] for i in range(len(times) - 1))
    if not monotonic or not (0.0 <= span <= MAX_TRAJECTORY_SPAN_S):
        raise WorkflowError(
            'Die Aufnahme ist zu lang oder ihre Zeitangaben sind beschädigt — '
            f'bitte eine neue Aufnahme machen (höchstens {MAX_TRAJECTORY_SPAN_S:.0f} '
            'Sekunden).'
        )
    return rows


def refuse_wrapped_joint_jumps(points, joint_limits, num_arm_joints: int = 5) -> None:
    """Refuse (German ``WorkflowError``) a recording in which a FULL-CIRCLE joint
    jumps by more than half a turn between two consecutive samples.

    That is never a motion: it is the ±180° SEAM. A joint whose limits span the
    whole circle reads about +3.13 then −3.12 rad when the student's hand turns
    it a few degrees across the seam, and the replay interpolates the NUMBERS —
    a short hand motion replayed as nearly a full rotation, with the gripper
    cable running through the wrist. The servo cannot cross the seam, so there
    is nothing to unwrap to; the take has to be re-recorded. (No shipped arm has
    such a joint today: the check reads ``joint_limits`` and is inert without
    one.)

    Judged only on joints whose limits cover a full turn (every other joint's
    whole range is under 2π, so a > π step in one sample pair cannot occur on it
    without the arm teleporting). ``joint_limits`` None/short → no check (a
    profile-less caller keeps today's behaviour)."""
    if not joint_limits:
        return
    n = int(num_arm_joints)
    full_circle = []
    for j in range(min(n, len(joint_limits))):
        try:
            lo, hi = (float(v) for v in joint_limits[j])
        except (TypeError, ValueError):
            continue
        if hi - lo >= 2.0 * math.pi - 1e-3:
            full_circle.append(j)
    if not full_circle:
        return
    for i in range(len(points) - 1):
        for j in full_circle:
            if abs(float(points[i + 1][j]) - float(points[i][j])) > math.pi:
                raise WorkflowError(
                    f'Die Aufnahme wurde bei Gelenk {j + 1} über die ±180°-Grenze '
                    'gedreht. Der Motor kann diese Grenze nicht überfahren und '
                    'würde beim Abspielen fast eine ganze Umdrehung zurückdrehen. '
                    f'Bitte neu aufnehmen, ohne Gelenk {j + 1} über die Grenze zu '
                    'drehen.')


def refuse_wrapped_lead_in(current, first_point, joint_limits,
                           num_arm_joints: int = 5) -> None:
    """Refuse (German ``WorkflowError``) a replay whose LEAD-IN would turn a
    FULL-CIRCLE joint by more than half a turn.

    The seam check above judges the recording; this judges the arm against it.
    A joint turned by hand across ±180° AFTER the take (live +3.0 rad, recording
    starting at −3.0) is 16° away physically but 344° away for a servo that cannot
    cross the seam — and the quintic lead-in drives that long way round, the same
    wrist-cable hazard. Any lead-in of more than π on such a joint is the long
    way, so it is refused and the student brings the arm closer by hand."""
    if not joint_limits or current is None or first_point is None:
        return
    n = int(num_arm_joints)
    for j in range(min(n, len(joint_limits), len(current), len(first_point))):
        try:
            lo, hi = (float(v) for v in joint_limits[j])
            delta = abs(float(first_point[j]) - float(current[j]))
        except (TypeError, ValueError):
            continue
        if hi - lo >= 2.0 * math.pi - 1e-3 and delta > math.pi:
            raise WorkflowError(
                f'Gelenk {j + 1} steht mehr als eine halbe Umdrehung von der '
                'Startstellung der Aufnahme entfernt und müsste den langen Weg '
                'fahren. Bitte den Arm freischalten, Gelenk '
                f'{j + 1} von Hand näher an die Startstellung drehen und erneut '
                'abspielen.')


def refuse_outside_joint1_window(points, joint_limits, num_arm_joints: int = 5) -> None:
    """Refuse (German ``WorkflowError``, :data:`TOWER_JOINT1_WINDOW_DE`) a
    recording whose joint 1 leaves ``joint_limits[0]`` — on the arm model, the
    contract's joint-1 window (spec 40 S6.3). ``joint_limits`` None/empty → no
    check (a profile-less caller keeps today's behaviour)."""
    if not joint_limits or int(num_arm_joints) < 1:
        return
    try:
        lo, hi = (float(v) for v in joint_limits[0])
    except (TypeError, ValueError):
        return
    for p in points:
        joint1 = float(p[0])
        if joint1 < lo - _JOINT1_WINDOW_TOL_RAD or joint1 > hi + _JOINT1_WINDOW_TOL_RAD:
            raise WorkflowError(TOWER_JOINT1_WINDOW_DE)


def judge_replay_tower(guard, path, num_arm_joints: int, notice=None, should_stop=None) -> None:
    """Judge a replay's path — the lead-in's start (when there is one) and the
    take's recorded points, full joint vectors — against the camera tower as
    ONE polyline (spec 40 S6.2, D70), before its first chunk; raise the German
    refusal. ``notice`` (optional) is told :data:`TOWER_CHECK_SLOW_DE` once when
    the check runs longer than :data:`TOWER_CHECK_SLOW_S`, while it runs.
    ``should_stop`` (optional) is asked between the check's pieces; when it
    answers true the check ends with ``motion.TowerCheckStopped``."""
    timer = None
    if notice is not None:
        timer = threading.Timer(TOWER_CHECK_SLOW_S, notice, args=(TOWER_CHECK_SLOW_DE,))
        timer.daemon = True
        timer.start()
    try:
        verdict = tower_path_verdict(guard, path, int(num_arm_joints), should_stop=should_stop)
    finally:
        if timer is not None:
            timer.cancel()
            timer.join(1.0)          # a notice already being said is said before the first chunk
    if verdict is not None:
        raise tower_refusal(verdict)


def _add_finite_diff_velocities(
    segmented: list[tuple[list[float], float]],
) -> list[tuple[list[float], float, list[float]]]:
    """Attach a per-joint velocity to each ``(q, t)`` waypoint via a CENTRAL finite
    difference over the global stream, with ``v = 0`` at the very first + last
    waypoint (start/stop at rest); return ``(q, t, v)`` 3-tuples.

    Replay-only smoothness layer: with velocities present the controller uses a
    cubic spline that keeps velocity continuity ACROSS separately-published chunk
    boundaries (no hold/near-stop at each ~1 s boundary → smooth playback), while
    the swept joint PATH is unchanged. Velocities are bounded by construction — the
    segment times already passed ``build_segment``'s per-joint velocity floor, so a
    central difference cannot exceed the safe per-joint velocity."""
    n = len(segmented)
    out: list[tuple[list[float], float, list[float]]] = []
    for i in range(n):
        q_i = segmented[i][0]
        t_i = segmented[i][1]
        m = len(q_i)
        if i == 0 or i == n - 1:
            v = [0.0] * m
        else:
            q_prev, t_prev = segmented[i - 1][0], segmented[i - 1][1]
            q_next, t_next = segmented[i + 1][0], segmented[i + 1][1]
            dt = t_next - t_prev
            if not math.isfinite(dt) or dt <= 0.0:
                v = [0.0] * m
            else:
                v = [(q_next[j] - q_prev[j]) / dt for j in range(m)]
        out.append((list(q_i), float(t_i), v))
    return out


def resegment_trajectory(
    points: list[list[float]],
    speed: float = 1.0,
    lead_in_from: list[float] | None = None,
    lead_in_duration: float = DEFAULT_LEAD_IN_S,
    lead_in_floor_check=None,
    point_floor_check=None,
    with_velocities: bool = False,
    num_arm_joints: int = 5,
    velocity_limit: float = JOINT_VELOCITY_LIMIT_RAD_S,
) -> list[tuple[list[float], float]] | list[tuple[list[float], float, list[float]]]:
    """Turn a CONTRACT-B point list into a velocity-safe, monotonic-time waypoint
    stream ready for ``chunked_publish``.

    Each consecutive recorded pair ``(q_i, q_{i+1})`` is re-segmented through
    ``build_segment(q_i, q_{i+1}, dt_i / speed)`` — so the quintic per-joint
    velocity floor bounds the playback speed (a fast ``speed`` on a big recorded
    jump gets clamped). A quintic lead-in from ``lead_in_from`` (the arm's current
    pose) to the first recorded waypoint is prepended so the arm is never jumped
    to the recording's start. Times are made globally increasing so
    ``chunked_publish`` paces each chunk correctly.

    ``lead_in_floor_check`` (optional): a ``callable(q6) -> bool`` that returns
    True when a lead-in waypoint's tool dips BELOW the table floor. The synthetic
    current-pose→recording-start lead-in is a straight JOINT-space interpolation
    that is NOT reach/floor-checked like every other motion (the recorded points
    themselves are reachable-above-table by construction; the lead-in is not). If
    a checker is supplied and any lead-in waypoint dips below the floor we REFUSE
    (raise ``WorkflowError``) rather than drive the tool through the table.
    DECISION: refuse rather than lift-to-safe-Z first — lifting needs IK inside
    this pure helper (too invasive); the student lifts the arm above the table and
    replays again. When no checker is supplied (or the floor is unknown) the
    lead-in behaves exactly as before (backward-safe).

    ``point_floor_check`` (optional): the SAME ``callable(q6) -> bool`` contract as
    ``lead_in_floor_check``, but applied to EACH RECORDED waypoint. A hand-guided
    recording is above-table by construction (you cannot hand-guide the tool
    through a solid table) and the checker uses the same
    ``z < fz - WORKSPACE_FLOOR_MARGIN_M`` slack as every other motion, so this
    never false-refuses a normal recording — it catches a corrupt / out-of-frame
    recording whose joint path dips the tool below the table. Refuses (raises
    ``WorkflowError``) rather than driving the tool through the table. When no
    checker is supplied (or the floor is unknown) the recorded points are used
    exactly as before (backward-safe).

    ``points`` MUST already be validated (see :func:`extract_points`)."""
    speed = clamp_speed(speed)
    width = int(num_arm_joints) + 1  # full joint vector: n arm joints + gripper
    seq: list[tuple[list[float], float]] = [
        ([float(v) for v in p[:width]], float(p[width])) for p in points
    ]
    segmented: list[tuple[list[float], float]] = []
    t_offset = 0.0

    # Non-finite guard: a NaN/Inf follower readback would publish NaN straight
    # through the trajectory (garbage arm command) or crash build_segment on an
    # Inf delta. Drop such a lead-in and fall back to the safe first-pose seed.
    use_lead_in = (
        lead_in_from is not None
        and len(lead_in_from) >= width
        and all(math.isfinite(float(v)) for v in lead_in_from[:width])
    )
    if use_lead_in:
        lead = build_segment([float(v) for v in lead_in_from[:width]], seq[0][0],
                             max(0.0, float(lead_in_duration)),
                             velocity_limit=velocity_limit)
        if lead_in_floor_check is not None:
            for q, _t in lead:
                below = False
                try:
                    below = bool(lead_in_floor_check(q))
                except Exception:  # noqa: BLE001 — a checker error must not block replay
                    below = False
                if below:
                    raise WorkflowError(
                        'Der Arm ist zu nah an der Tischebene, um sicher zur '
                        'Aufnahme-Startstellung zu fahren. Bitte den Arm zuerst '
                        'anheben und erneut abspielen.'
                    )
        for q, t in lead:
            segmented.append((q, t))
        t_offset = lead[-1][1] if lead else 0.0
    else:
        # No (usable) lead-in supplied: seed the stream with the first recorded
        # pose so the controller interpolates to it from the arm's actual pose
        # over one frame (the caller accepts a small initial jump).
        first_dt = 1.0 / DEFAULT_FPS
        segmented.append((list(seq[0][0]), first_dt))
        t_offset = first_dt

    # FIX 5 — floor-check EACH recorded waypoint (not just the synthetic lead-in):
    # a corrupt / out-of-frame recording could carry a joint path that dips the
    # tool below the table plane. Runs AFTER the lead-in check so a below-floor
    # lead-in keeps its own „anheben" message. Each checker call is guarded — a
    # checker error must not block replay (treat as not-below), exactly like the
    # lead-in check above.
    if point_floor_check is not None:
        for q_i, _t_i in seq:
            below = False
            try:
                below = bool(point_floor_check(q_i))
            except Exception:  # noqa: BLE001 — a checker error must not block replay
                below = False
            if below:
                raise WorkflowError(
                    'Die Aufnahme führt unter die Tischebene — bitte eine neue '
                    'Aufnahme oberhalb des Tisches machen.'
                )

    for i in range(len(seq) - 1):
        q0, t0 = seq[i]
        q1, t1 = seq[i + 1]
        dt = (t1 - t0) / speed
        if not math.isfinite(dt) or dt <= 0.0:
            # Coincident/backwards timestamps (should not happen post-validation)
            # → one frame, so the arm still traverses q0→q1 at the velocity floor.
            dt = 1.0 / DEFAULT_FPS
        elif dt < _MIN_PAIR_DT_S:
            # A POSITIVE but sub-millisecond step (a crafted or corrupt payload —
            # the recorder rounds to 1 ms and 25 Hz is 40 ms) produced waypoints
            # whose time_from_start collapsed to the SAME nanosecond on the wire,
            # and the OMX controller rejects a message whose times are not
            # strictly increasing: measured, 2 of 3 chunks dropped silently.
            dt = _MIN_PAIR_DT_S
        # LINEAR, not quintic: consecutive recorded samples are one continuous
        # motion. See trajectory_builder.build_linear_segment for the measurement
        # and why the 0.6 × limit floor is preserved. (The lead-in above stays a
        # quintic — it really is a move from rest.)
        seg = build_linear_segment(q0, q1, dt, velocity_limit=velocity_limit)
        for q, t in seg:
            segmented.append((q, t_offset + t))
        if seg:
            t_offset += seg[-1][1]
    # Replay opts into per-waypoint velocities (smooth cubic playback); every
    # other caller / the tests get the unchanged (q, t) 2-tuple stream.
    if with_velocities:
        return _add_finite_diff_velocities(segmented)
    return segmented


def _refuse_if_replay_crosses_a_zone(ctx, segmented, num_arm_joints: int) -> None:
    """Refuse, in German, when the resegmented replay would sweep a Sperrzone.

    Checked on the FINAL waypoint stream (lead-in included) and BEFORE anything
    is published, so a refusal costs zero motion — the same shape as the
    workspace-floor refusal above. A replay cannot be REROUTED: its joint path is
    the recording, and there is nothing to re-solve. See the module docstring for
    the measurement (11 of 75 published waypoint pairs swept a zone, silently).

    Backward-safe throughout: no zones, no solver, or a solver without
    ``link_points`` (both OMX profiles never reach here without zones drawn)
    behaves exactly as before. ``segment_blocked`` already reports False for
    geometry it cannot reason about — which is precisely why an UNREADABLE zone
    payload has to be reported before that early return."""
    zones = getattr(ctx, 'zones', None)
    if zones:
        # The warning belongs to the ZONES being unreadable, not to whether
        # THIS path can act on them — and it must sit ABOVE the early return,
        # because an all-malformed payload is TRUTHY: `build_zones` skips every
        # entry silently by design, `segment_blocked` then finds zero boxes to
        # sweep, and the replay ran with no protection and not one word to the
        # student. Of the two paths this is the worse one: „bewege zu"
        # re-solves and reroutes, a replay drives the recorded joint path
        # verbatim — a hand-guided recording through arbitrary space is exactly
        # where an unprotected run matters.
        #
        # The latch lives on the ctx (`_zones_unreadable_warned`), so a run that
        # both MOVES and REPLAYS still emits exactly one warning. That is why it
        # must not become per-function state.
        _warn_unreadable_zones(ctx, zones)
    ik = getattr(ctx, 'ik', None)
    if not zones or ik is None or not callable(getattr(ik, 'link_points', None)):
        return
    from physical_ai_server.workflow.path_guard import segment_blocked
    width = int(num_arm_joints) + 1
    prev = None
    for item in segmented:
        q = list(item[0])[:width]
        if prev is not None:
            try:
                blocked = segment_blocked(ik, prev, q, zones)
            except Exception:  # noqa: BLE001 — never block a replay on a guard error
                blocked = False
            if blocked:
                raise WorkflowError(
                    'Die Aufnahme führt durch eine Sperrzone — eine Aufnahme '
                    'kann nicht um eine Sperrzone herumfahren. Bitte die '
                    'Sperrzone anpassen oder eine neue Aufnahme machen.'
                )
        prev = q


# F10: a text program's recordings are SCANNED out of its files
# (codeProject.collectCodeReplayNames), so a name that is not a literal inside
# replay(…) — a variable, a concatenation — is never sent with the run, and
# neither is a literal name the cloud answered 404 for. The sentence says both,
# in the run's language. A Blockly run keeps the short form, with the
# Roboter-Studio noun „Bewegung".
_UNKNOWN_RECORDING_DE = 'Unbekannte Bewegung: {name}'
_UNSENT_RECORDING_DE = ('Die Bewegung „{name}" gibt es nicht oder steht nicht direkt '
                        'in {call} — schreibe ihren Namen direkt in Anführungszeichen.')


def _unknown_recording_de(ctx, name: str) -> str:
    language = getattr(ctx, 'code_language', None)
    if language == 'java':
        return _UNSENT_RECORDING_DE.format(name=name, call='Robot.replay("…")')
    if language == 'python':
        return _UNSENT_RECORDING_DE.format(name=name, call='robot.replay("…")')
    return _UNKNOWN_RECORDING_DE.format(name=name)


_REPLAY_OVER_HOME_DE = 'Der Arm fährt über die Grundstellung zum Anfang der Bewegung.'


def replay_trajectory(ctx, args: dict[str, Any]) -> None:
    """„Aufnahme abspielen" — replay a recorded hand-guided trajectory named
    ``args['name']`` from ``ctx.trajectories`` at ``args['speed']`` (default 1.0).

    Fails loud (German ``WorkflowError``) on an unknown name / empty recording.
    Re-segments through the velocity floor (see :func:`resegment_trajectory`),
    holds ``ctx.motion_lock`` for the publish (so a hat handler can't interleave),
    and polls ``ctx.should_stop`` between chunks so a Stop halts it. Works in sim
    too (``ctx.publisher`` is the SimArm sink)."""
    from physical_ai_server.workflow.handlers.motion import (
        _n as _num_joints,
        _velocity_limit,
    )
    name = (str(args.get('name') or '')).strip()
    if not name:
        raise WorkflowError('Kein Aufnahme-Name angegeben.')
    trajectories = getattr(ctx, 'trajectories', None) or {}
    traj = trajectories.get(name)
    if traj is None:
        raise WorkflowError(_unknown_recording_de(ctx, name))
    n = _num_joints(ctx)
    points = extract_points(traj, num_arm_joints=n)
    refuse_wrapped_joint_jumps(
        points, getattr(getattr(ctx, 'ik', None), 'joint_limits', None),
        num_arm_joints=n)
    refuse_outside_joint1_window(
        points, getattr(getattr(ctx, 'ik', None), 'joint_limits', None),
        num_arm_joints=n)
    # Run-bar Tempo. „langsam"/„schnell" slow or speed up EVERY other motion
    # block (via motion._publish_motion's single choke point) and had no effect
    # at all here: replay does not go through _publish_motion, and the Blockly
    # block carries no SPEED field, so clamp_speed(args.get('speed')) was always
    # 1.0. Measured 2026-09-07: ctx.tempo 0.5 / 1.0 / 2.0 all produced the same
    # 69 waypoints over the same 0.500 s span. Folding the tempo into the replay
    # speed is safe by the same argument the module docstring already makes for
    # `speed`: build_segment's per-joint VELOCITY FLOOR re-extends any segment a
    # fast request would make unsafe, so a tempo of 2 is "≤×2, clamped where
    # unsafe". clamp_speed bounds the product to [0.25, 3.0].
    speed = clamp_speed(clamp_speed(args.get('speed')) * _replay_tempo(ctx))

    # Lead-in from the arm's current pose so the replay never jumps to the
    # recording's start. Requires a seeded start pose (same guard as every other
    # motion block).
    _require_seeded_start_pose(ctx)
    current = list(getattr(ctx, 'last_full_joints', None) or [])
    lead_in = current if len(current) >= n + 1 else None

    # Floor guard for the synthetic lead-in (the recorded points are reachable-
    # above-table by construction; the current-pose→start interpolation is not).
    # Reuses motion._floor_z_at so the plane/scalar table-height logic matches
    # every other motion. Returns False (no refusal) when the floor is unknown.
    from physical_ai_server.workflow.handlers.motion import (
        WORKSPACE_FLOOR_MARGIN_M as _FLOOR_MARGIN,
        _floor_z_at,
        tool_tip_rise_world_z_m,
    )

    def _lead_floor(q6):
        ik = getattr(ctx, 'ik', None)
        if ik is None:
            return False
        if getattr(ctx, 'z_table', None) is None and getattr(ctx, 'table_plane', None) is None:
            return False
        try:
            pose = ik.fk([float(v) for v in q6[:n]])
        except Exception:  # noqa: BLE001
            return False
        if pose is None:
            return False
        rot, t = pose
        fz = _floor_z_at(ctx, float(t[0]), float(t[1]))
        if fz is None:
            return False
        return float(t[2]) + tool_tip_rise_world_z_m(ik, q6, n, rot) < fz - _FLOOR_MARGIN

    def _judged_from(lead_in):
        """The whole way from ``lead_in``, every refusal raised."""
        if lead_in is not None:
            refuse_wrapped_lead_in(
                lead_in, points[0], getattr(getattr(ctx, 'ik', None), 'joint_limits', None),
                num_arm_joints=n)
        segmented = resegment_trajectory(
            points, speed, lead_in_from=lead_in, lead_in_floor_check=_lead_floor,
            point_floor_check=_lead_floor,
            with_velocities=REPLAY_PUBLISHES_VELOCITIES,   # False — see the constant
            num_arm_joints=n, velocity_limit=_velocity_limit(ctx))
        if not segmented:
            raise WorkflowError('Die Aufnahme enthält keine Bewegung.')
        _refuse_if_replay_crosses_a_zone(ctx, segmented, n)
        # The camera tower: the lead-in and the take as ONE polyline, before the
        # first chunk (the lead-in is the straight joint line from the arm's pose
        # to the take's start, each recorded pair a straight line too).
        guard = getattr(ctx, 'fixture_guard', None)
        if guard is not None:
            path = ([lead_in[:n + 1]] if lead_in is not None else []) + [p[:n + 1] for p in points]
            judge_replay_tower(guard, path, n, notice=ctx.log, should_stop=ctx.should_stop)
        return segmented

    try:
        segmented = _judged_from(lead_in)
    except TowerCheckStopped:
        raise
    except WorkflowError:
        # From the observation pose, behind the robot, the straight way to the
        # take's start may be refused: then over the Grundstellung, once the
        # rest from there is judged.
        via = home_from_observation(ctx, lead_in) if lead_in is not None else None
        if via is None:
            raise
        segmented = _judged_from(via)
        ctx.log(_REPLAY_OVER_HOME_DE)
        home(ctx, {})

    # Serialize against the main stack + hat handlers through the ONE acquire
    # helper (motion._hold_motion_lock), exactly like motion._publish_motion.
    # This was a raw ``acquire(timeout=10.0)`` that answered a Stop with a
    # „Bewegung blockiert" error naming a RESTART as the remedy — a Stop
    # reported to the student as a lock error, advising the one action that
    # reproduces it identically.
    acquired = _hold_motion_lock(ctx)
    try:
        ok = chunked_publish(
            publisher=ctx.publisher,
            points=segmented,
            should_stop=ctx.should_stop,
        )
    finally:
        _release_motion_lock(ctx, acquired)
    if not ok:
        raise WorkflowError('Workflow wurde gestoppt.')
    # Chain subsequent motion from the final replayed pose.
    final_q = list(segmented[-1][0])
    ctx.last_full_joints = final_q
    ctx.last_arm_joints = final_q[:n]
