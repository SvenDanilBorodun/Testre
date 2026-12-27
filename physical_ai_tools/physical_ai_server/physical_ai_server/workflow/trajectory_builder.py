#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Quintic-interpolated joint trajectories with chunked publishing.

The Roboter Studio workflow runtime publishes ``JointTrajectory``
messages onto the same ``/leader/joint_trajectory`` topic the inference
path uses (the topic is then remapped to the controller's
``/arm_controller/joint_trajectory`` per
``omx_f_follower_ai.launch.py:144``). This is intentional — we do not
introduce a parallel motion path.

To honour the <100 ms command-side stop guarantee, ``chunked_publish``
splits the full trajectory into <= 1 s pieces and calls
``should_stop()`` between pieces. The physical arm may overshoot by up
to one chunk while finishing the in-flight trajectory — that's the
documented v1 stop behaviour.

A rail that keeps the arm fed by itself takes a movement whole
(``takes_whole_movements``): the native app's arm link. A pause of the PC in
a movement costs nothing then, and a stop is a request to the arm.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Iterable

import numpy as np


DEFAULT_FPS = 30
DEFAULT_CHUNK_DURATION_S = 1.0
# 6 000 points at 30 a second, 334 kB in the arm link's pipe, which takes 1 MiB.
WHOLE_MOVEMENT_S = 200.0
# How often „Stopp" is looked for beside a whole movement.
STOP_LOOK_S = 0.02

# OMX joint velocity limit (rad/s) — every revolute joint in omx_f.urdf
# carries velocity="4.8". We size segment durations so no joint's PEAK
# quintic velocity exceeds this fraction of the limit.
JOINT_VELOCITY_LIMIT_RAD_S = 4.8
_VELOCITY_SAFETY_FRACTION = 0.6
# A quintic blend (10s³−15s⁴+6s⁵) has a peak velocity factor of 15/8 = 1.875
# at s=0.5, so peak joint velocity = |delta| · 1.875 / duration.
_QUINTIC_PEAK_VELOCITY_FACTOR = 15.0 / 8.0


def quintic_blend(s: float) -> float:
    """Smooth scalar blend ``s in [0, 1]`` -> blended position with zero
    velocity and zero acceleration at the endpoints."""
    s = max(0.0, min(1.0, s))
    return 10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5


def _velocity_safe_duration(
    delta: "np.ndarray",
    duration_s: float,
    velocity_limit: float = JOINT_VELOCITY_LIMIT_RAD_S,
) -> float:
    """Return a duration at least large enough that no joint's peak quintic
    velocity exceeds ``_VELOCITY_SAFETY_FRACTION`` of ``velocity_limit``.

    A large single-joint swing — most dangerously a joint1 base-yaw that
    sweeps the long way (~2π) when consecutive targets straddle ±π, e.g. a
    front-of-arm point followed by a manually-pinned behind-the-base
    destination — would otherwise hit the requested 2.5 s and graze the
    4.8 rad/s limit (peak ≈ |delta|·1.875/duration → 6.28·1.875/2.5 ≈
    4.71 rad/s). Scaling the duration with the largest joint delta keeps the
    motion smooth and within limits for ANY swing; small moves keep their
    requested (faster) duration unchanged. ``velocity_limit`` defaults to the
    OMX URDF limit (4.8 rad/s); an ArmProfile with a different limit passes its
    own through ``build_segment``."""
    if delta.size == 0:
        return duration_s
    max_delta = float(np.max(np.abs(delta)))
    if max_delta <= 0.0:
        return duration_s
    v_safe = _VELOCITY_SAFETY_FRACTION * velocity_limit
    min_duration = max_delta * _QUINTIC_PEAK_VELOCITY_FACTOR / v_safe
    return max(duration_s, min_duration)


def build_segment(
    q_start: list[float],
    q_end: list[float],
    duration_s: float,
    fps: int = DEFAULT_FPS,
    velocity_limit: float = JOINT_VELOCITY_LIMIT_RAD_S,
) -> list[tuple[list[float], float]]:
    """Return a list of (q, t_from_start_s) waypoints sampled at ``fps``
    Hz over a quintic-blended path from q_start to q_end. The first
    sample is at ``t = dt`` (not 0) so chained segments don't emit a
    zero-time duplicate.

    ``duration_s`` is the REQUESTED duration; it is automatically extended
    (never shortened) when a large joint delta would otherwise exceed the
    safe per-joint velocity fraction — see ``_velocity_safe_duration``."""
    if len(q_start) != len(q_end):
        raise ValueError('q_start and q_end must have the same length')
    # A non-positive requested duration must NOT collapse into a single
    # instantaneous waypoint — a large joint delta would then be an unsafe instant
    # jump that bypasses the per-joint velocity floor. Floor the duration to one
    # frame and fall through to _velocity_safe_duration below, which stretches it
    # back up for a big delta (a zero/tiny delta keeps the one-frame move, so the
    # degenerate result is behaviourally identical to the old single-point return).
    if duration_s <= 0:
        duration_s = 1.0 / fps

    q_start_arr = np.asarray(q_start, dtype=np.float64)
    q_end_arr = np.asarray(q_end, dtype=np.float64)
    delta = q_end_arr - q_start_arr

    duration_s = _velocity_safe_duration(delta, duration_s, velocity_limit)

    num_samples = max(1, int(round(duration_s * fps)))
    dt = duration_s / num_samples
    samples: list[tuple[list[float], float]] = []
    for i in range(1, num_samples + 1):
        s = i / num_samples
        q = q_start_arr + delta * quintic_blend(s)
        samples.append((q.tolist(), i * dt))
    return samples


def build_linear_segment(
    q_start: list[float],
    q_end: list[float],
    duration_s: float,
    fps: int = DEFAULT_FPS,
    velocity_limit: float = JOINT_VELOCITY_LIMIT_RAD_S,
) -> list[tuple[list[float], float]]:
    """``(q, t)`` waypoints on the STRAIGHT (constant-velocity) line from
    ``q_start`` to ``q_end``, first sample at ``t = dt``.

    For replaying a DENSE hand-guided recording, where consecutive samples are
    one point of ONE continuous motion — not the rest-to-rest moves
    :func:`build_segment` is for. Judging each 40 ms recorded pair as a quintic
    (peak = 15/8 × mean) slowed any joint above 0.6·limit·8/15 (1.54 rad/s on
    the OMX) and put a stop-and-go ripple inside every stretched pair: measured
    2026-09-13, a take peaking at 2.0 rad/s replayed 26 % slower, at 2.8 rad/s
    76 % slower.

    THE FLOOR IS KEPT, only measured correctly: on this line every joint moves at
    exactly ``|Δq| / duration``, so the duration is extended until that is at most
    ``_VELOCITY_SAFETY_FRACTION × velocity_limit`` — the same 0.6 × limit
    ceiling, now on the velocity the arm is actually commanded (the controller
    interpolates linearly between position-only points, the Feetech driver too).
    It only ever EXTENDS. Owner sign-off (Rule §2): 2026-09-13."""
    if len(q_start) != len(q_end):
        raise ValueError('q_start and q_end must have the same length')
    if duration_s <= 0:
        duration_s = 1.0 / fps
    q_start_arr = np.asarray(q_start, dtype=np.float64)
    delta = np.asarray(q_end, dtype=np.float64) - q_start_arr
    if delta.size:
        max_delta = float(np.max(np.abs(delta)))
        v_safe = _VELOCITY_SAFETY_FRACTION * velocity_limit
        if max_delta > 0.0 and v_safe > 0.0:
            duration_s = max(duration_s, max_delta / v_safe)
    num_samples = max(1, int(round(duration_s * fps)))
    dt = duration_s / num_samples
    return [((q_start_arr + delta * (i / num_samples)).tolist(), i * dt)
            for i in range(1, num_samples + 1)]


_takes_whole: dict = {}


def takes_whole_movements(
    publisher: Callable,
    stop: Callable[[], None],
    begins_at: Callable[[list[float]], list[float]],
) -> None:
    """From now on ``publisher``, a function or the methods made of it, gets a
    movement as ONE message (up to ``WHOLE_MOVEMENT_S``). ``stop()`` ends the
    movement that is at the arm and returns once the arm stands. It is called
    again and again, from another thread while ``publisher`` is still handing
    the movement over, and once more when that has ended: a movement that was
    on its way when „Stopp" fell may reach the arm behind the first of them.
    ``begins_at(reading)`` answers for :func:`begins_at`."""
    _takes_whole[publisher] = stop, begins_at


def begins_at(publisher: Callable, reading: list[float]) -> list[float]:
    """Where the next movement of an arm that is at ``reading`` begins.

    A held arm hangs a little below what its servos were told. A movement that
    begins at the reading makes that its goal, for the joints too that it does
    not move; the arm hangs as much again below it, and with every step by hand
    and every program's start it sinks further. So where the rail of
    ``publisher`` knows what the servos are told, it begins there. Everywhere
    else it begins at the reading."""
    entered = _takes_whole.get(getattr(publisher, '__func__', publisher))
    return list(reading) if entered is None else entered[1](list(reading))


def chunked_publish(
    publisher: Callable[[list[tuple[list[float], float]]], None],
    points: Iterable[tuple[list[float], float]],
    should_stop: Callable[[], bool],
    chunk_duration_s: float = DEFAULT_CHUNK_DURATION_S,
    fps: int = DEFAULT_FPS,
) -> bool:
    """Publish ``points`` to ``publisher``, whole where it takes whole movements
    (``takes_whole_movements``), else in chunks of ``chunk_duration_s``. Returns
    when the movement is over: ``True``, or ``False`` when ``should_stop()``
    ended it before its time. ``should_stop()`` stays true until then."""
    entered = _takes_whole.get(getattr(publisher, '__func__', publisher))
    if entered is None:
        return _publish_in_chunks(publisher, points, should_stop, chunk_duration_s, fps)
    stop = entered[0]
    over = threading.Event()

    def look_for_a_stop() -> None:
        # Beside the movement: ``publisher`` returns with the arm's answer, and a
        # PC that stands still holds that back for as long as a second.
        while not over.wait(STOP_LOOK_S):
            if should_stop():
                stop()
    beside = threading.Thread(target=look_for_a_stop, daemon=True, name='stop-look')
    beside.start()
    try:
        done = _publish_in_chunks(publisher, points, should_stop, WHOLE_MOVEMENT_S, fps)
    finally:
        over.set()
        beside.join()
    if not done:
        stop()                               # it has been handed over: nothing is behind this one
    return done


def _publish_in_chunks(
    publisher: Callable[[list[tuple[list[float], float]]], None],
    points: Iterable[tuple[list[float], float]],
    should_stop: Callable[[], bool],
    chunk_duration_s: float,
    fps: int,
) -> bool:
    """Publish ``points`` to ``publisher`` in chunks of ``chunk_duration_s``.

    Between chunks ``should_stop()`` is polled — a True return cancels
    the rest of the publish and returns ``False`` from this function.

    Every chunk after the first starts with the previous chunk's last point
    at ``t = 0`` (its head). The V1 driver's ``interpolate_trajectory`` and the
    native arm link's JUMP apply a chunk's first point the moment they receive
    it, and the OMX JointTrajectoryController heads for it from the MEASURED
    pose, so a chunk that began at ``t = 1/30 s`` made the commanded goal jump
    33 ms of path at every join (data-pipeline review D2: 1.48 rad/s on a path
    peaking at 0.90 rad/s on the V1 driver). With the head every executor
    starts where it was last told to be. The head is the only addition: a
    chunk still holds ``chunk_size`` points of the move, and pacing and stop
    polling are unchanged. It is left out when the chunk's first point is
    already at ``t <= 0`` (two points at one time would make the controller
    refuse the chunk).

    Returns ``True`` if the entire trajectory was published, ``False`` if
    cancellation aborted it.
    """
    chunk_size = max(1, int(round(chunk_duration_s * fps)))
    chunk: list[tuple[list[float], float]] = []
    chunk_start_t = 0.0
    # The last point of the chunk published before, the next chunk's head.
    previous_last = None
    # The move's own points in ``chunk`` (the head is not one of them).
    in_chunk = 0

    def _pace(seconds: float) -> bool:
        """Block ``seconds`` of real wall-clock time (polling should_stop)
        so the controller has time to consume the just-published chunk
        before anything else is published onto the same topic. Returns
        ``False`` if a stop was requested mid-pace."""
        sleep_target = time.monotonic() + seconds
        while time.monotonic() < sleep_target:
            if should_stop():
                return False
            # max(0.0, ...) guards the final iteration: the clock advances
            # between the `while` test and this line, so the remaining time can
            # go negative by a few microseconds and time.sleep() raises
            # ValueError („sleep length must be non-negative"). Under load that
            # window is wide enough to hit — it failed
            # test_dof_n6.py::test_home_handler_emits_7_wide_vectors in a full-
            # suite run while passing 4/4 in isolation. This is the same guard
            # motion.wait_seconds already carries and documents as audit §F10;
            # this copy was the one site that never got it.
            time.sleep(max(0.0, min(0.05, sleep_target - time.monotonic())))
        return True

    for pt in points:
        if should_stop():
            return False
        q = pt[0]
        t = pt[1]
        rebased_t = t - chunk_start_t
        if not chunk and previous_last is not None and rebased_t > 0.0:
            chunk.append((list(previous_last[0]), 0.0) + tuple(previous_last[2:]))
        # Carry an optional per-point velocity (3-tuple, replay only) through the
        # time re-basing; workflow moves / jog pass 2-tuples (position-only).
        chunk.append((q, rebased_t, pt[2]) if len(pt) >= 3
                     else (q, rebased_t))
        in_chunk += 1
        if in_chunk >= chunk_size:
            publisher(chunk)
            previous_last = chunk[-1]
            in_chunk = 0
            # Pace by the chunk's ACTUAL playback span (its last point's re-based
            # time), NOT the fixed chunk_duration_s. A fixed 1.0 s under-waits a
            # 25 Hz replay chunk (~1.2 s span), so the next JointTrajectory
            # preempts the still-running one early → a forward jump every chunk.
            # This mirrors the remainder branch below. A 30 Hz workflow/jog chunk
            # already spans ~1.0 s, so this is a no-op there (zero regression).
            span = chunk[-1][1]
            chunk = []
            chunk_start_t = t
            if not _pace(span):
                return False

    if chunk:
        if should_stop():
            return False
        # The remainder (a sub-chunk_size tail) is the LAST piece of this
        # segment. Pace it by its own remaining duration before returning so
        # the NEXT _publish_motion call can't pre-empt it the instant it's
        # sent. Without this, a short segment whose whole trajectory fits in
        # one remainder (e.g. a 0.5 s / 15-point gripper close, below the
        # 1.0 s / 30-point chunk_size) returns in ~0 ms and the following
        # segment (the lift) is published immediately — the arm starts
        # lifting before the gripper has physically closed, slipping the
        # object. ``chunk[-1][1]`` is the remainder's end-time measured from
        # ``chunk_start_t`` (build_segment emits monotonically increasing
        # per-chunk times), i.e. exactly how long the controller needs to
        # play it out.
        remainder_duration_s = chunk[-1][1] if chunk else 0.0
        publisher(chunk)
        if remainder_duration_s > 0.0:
            if not _pace(remainder_duration_s):
                return False
    return True
