# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Radians to servo ticks the driver's way, and the frames the arm link sends (spec B, B13; main spec
§8.3, §8.6, D-B7; appendix protocol §3.2, §5.4). Stdlib only.

**The tick map.** ``rad_to_tick``, ``tick_to_rad`` and ``rad_to_command_tick`` are today's V1 driver's
own functions, kept AST-equal to it (``test_native_armlink_traj.py``), on the arm spec's constants and
signs. ``command_ticks`` is the driver's ``_write_targets`` arithmetic for one sample: every joint
clamped into ``JOINT_LIMITS_RAD``, then ``rad_to_command_tick`` — so a value beyond a joint's limit
moves the arm to the limit, as today, and is never refused.

**TRAJ waypoints.** The board interpolates its waypoints in ticks and clamps every cycle's goal into
``[m, 4095 − m]`` itself (appendix protocol §5.4), which is the driver's per-sample command clamp. The
radian clamp it cannot do: clamping only the waypoints would make a segment that crosses a joint's
limit reach the limit late (up to 157 ticks off, §12 P10). ``subdivide`` therefore inserts a waypoint
wherever a joint's straight line crosses one of its radian limits (D-B7), and ``waypoint_ticks`` maps
each waypoint with the radian clamp and the REGISTER clamp only (``rad_to_tick``) — never the command
clamp, which must act on the interpolated goal. ``traj_frames`` cuts the waypoints into frames of at
most 60 points: the first a JUMP, the rest APPENDs with times from the same base (FX-C10).

**SETPOINT frames** (revision 6/7, MD1/MD2, §11 C31–C32). ``setpoint_frame`` clamps the row exactly like
a driver sample, takes the slope between the clamped row and its clamped successor ``q + v_ff·span``
(ticks/s, the signs included), and checks the frame by the board's own rules R1–R4. A slope the board
would refuse — a non-finite value, ``|v_ff| > V_j``, a span outside 5–100 ms, an extrapolation that
leaves ``W_j`` — is never dropped: the row goes out as a rest frame at its clamped ``q`` and is counted
``sp_slope_dropped``. A ``q`` that is not six finite numbers gives no frame at all (``sp_invalid``).
"""

from __future__ import annotations

import math
from typing import NamedTuple, Optional

from . import _generated as G
from . import arm_spec_gen as spec

# The driver's names, so the three ported functions read exactly as the driver writes them.
TICKS_PER_REV = spec.TICKS_PER_REV
CENTER_TICK = spec.CENTER_TICK
RAD_PER_TICK = spec.RAD_PER_TICK
GOAL_EDGE_MARGIN_TICKS = spec.GOAL_EDGE_MARGIN_TICKS
JOINT_LIMITS_RAD = spec.JOINT_LIMITS_RAD
JOINT_SIGNS = spec.JOINT_SIGNS
N = len(spec.SERVO_IDS)

TRAJ_POINTS_MAX = next(f["max"] for f in G.MESSAGE_BY_NAME["TRAJ"]["fields"] if f["name"] == "points")
TRAJ_APPEND = 1 << G.TRAJ_FLAGS_BIT_APPEND  # 0 = JUMP
US_PER_S = 1_000_000

# The board's setpoint rules (appendix protocol §5.4, compiled from the arm spec).
SETPOINT_WINDOWS = spec.SETPOINT_WINDOWS   # W_j: the EEPROM window ∩ [128, 3967]
SETPOINT_V_TICKS_S = spec.SETPOINT_V_TICKS_S
GENERATOR_GRACE_US = spec.GENERATOR_GRACE_US
H_TELE_US = spec.H_TELE_US
SPAN_MIN_US = spec.SPAN_MIN_US
SPAN_MAX_US = spec.SPAN_MAX_US
MODES = ("setpoint", "teleop")


def rad_to_tick(rad: float, sign: int) -> int:
    """The driver's ``rad_to_tick``: radians → the servo's tick, clamped into the register range."""
    tick = CENTER_TICK + int(round(rad * sign / RAD_PER_TICK))
    return max(0, min(TICKS_PER_REV - 1, tick))


def tick_to_rad(tick: int, sign: int) -> float:
    return (tick - CENTER_TICK) * RAD_PER_TICK * sign


def rad_to_command_tick(rad: float, sign: int, margin=None) -> int:
    """The driver's ``rad_to_command_tick``: ``rad_to_tick`` kept ``margin`` ticks clear of the seam."""
    margin = GOAL_EDGE_MARGIN_TICKS if margin is None else margin
    tick = rad_to_tick(rad, sign)
    if margin <= 0:
        return tick                    # explicit rollback: clamp disabled
    return max(margin, min(TICKS_PER_REV - 1 - margin, tick))


def clamp_rad(joint: int, rad: float) -> float:
    """The driver's radian clamp of one joint (``_write_targets``)."""
    lo, hi = JOINT_LIMITS_RAD[joint]
    return max(lo, min(hi, float(rad)))


def command_ticks(q) -> list:
    """The goal ticks the driver writes for the sample ``q`` (six radians, follower joint order)."""
    return [rad_to_command_tick(clamp_rad(j, q[j]), JOINT_SIGNS[j]) for j in range(N)]


def waypoint_ticks(q) -> list:
    """A TRAJ waypoint of ``q``: the radian clamp and the register clamp; the board applies the command
    clamp to every interpolated goal."""
    return [rad_to_tick(clamp_rad(j, q[j]), JOINT_SIGNS[j]) for j in range(N)]


def to_us(t_s: float) -> int:
    return int(round(t_s * US_PER_S))


def _limit_crossings(t0: float, q0, t1: float, q1) -> list:
    """The µs at which a joint's straight line from ``(t0, q0)`` to ``(t1, q1)`` strictly crosses one of
    its radian limits, inside the segment once rounded to whole µs."""
    a_us, b_us = to_us(t0), to_us(t1)
    cuts = set()
    for j in range(N):
        for limit in JOINT_LIMITS_RAD[j]:
            da, db = q0[j] - limit, q1[j] - limit
            if (da < 0.0 < db) or (db < 0.0 < da):
                cut = to_us(t0 + da / (da - db) * (t1 - t0))
                if a_us < cut < b_us:
                    cuts.add(cut)
    return sorted(cuts)


def subdivide(points) -> list:
    """``[(q, t_s)]`` with strictly increasing µs times → ``[(t_us, q)]``, with a waypoint inserted at every
    radian-limit crossing (D-B7). An inserted waypoint lies on the segment, evaluated the way the driver's
    ``interpolate_trajectory`` evaluates it at that time, so every other joint's path is unchanged."""
    out = []
    for i, (q, t) in enumerate(points):
        if i:
            q0, t0 = points[i - 1]
            for cut in _limit_crossings(t0, q0, t, q):
                s = (cut / US_PER_S - t0) / (t - t0)
                out.append((cut, [a + (b - a) * s for a, b in zip(q0, q)]))
        out.append((to_us(t), list(q)))
    return out


def traj_frames(waypoints, purpose: int = 0) -> list:
    """TRAJ message fields for ``[(t_us, ticks)]`` (strictly increasing, at least one): a JUMP of the first
    ``TRAJ_POINTS_MAX`` points, then APPENDs whose times count from the same base (FX-C10)."""
    if not waypoints:
        raise ValueError("a TRAJ needs at least one waypoint")
    frames = []
    for start in range(0, len(waypoints), TRAJ_POINTS_MAX):
        chunk = waypoints[start:start + TRAJ_POINTS_MAX]
        frames.append({"flags": TRAJ_APPEND if start else 0, "purpose": purpose, "start_at_us": 0,
                       "points": [{"t_us": t, "tick": list(ticks)} for t, ticks in chunk]})
    return frames


# ── SETPOINT ─────────────────────────────────────────────────────────────────
class SetpointFrame(NamedTuple):
    """A SETPOINT's ticks, slope (ticks/s) and span (µs); ``outcome`` is ``row`` (a slope the board takes),
    ``rest`` (no slope was given) or ``slope_dropped`` (a slope the board would refuse, sent as a rest frame)."""
    tick: list
    v_ff: list
    span_us: int
    outcome: str


def div_round_half_away(a: int, b: int) -> int:
    """``a / b`` rounded half away from zero (``b`` > 0), the board's ``div_round_half_away``."""
    return (a + b // 2) // b if a >= 0 else -((-a + b // 2) // b)


def slope_refusal(tick, v_ff, span_us: int, mode: str = "setpoint") -> Optional[str]:
    """The first of the board's rules R0–R4 (appendix protocol §5.4) the frame fails, or None."""
    if any(not lo <= tick[j] <= hi for j, (lo, hi) in enumerate(SETPOINT_WINDOWS)):
        return "R0"
    if any(abs(v_ff[j]) > SETPOINT_V_TICKS_S[j] for j in range(N)):
        return "R1"
    if span_us != 0 and not SPAN_MIN_US <= span_us <= SPAN_MAX_US:
        return "R2"
    if (mode == "setpoint" and span_us == 0 and any(v_ff)) or (mode == "teleop" and span_us != 0):
        return "R3"
    reach = H_TELE_US if mode == "teleop" else (span_us + GENERATOR_GRACE_US if span_us else 0)
    for j, (lo, hi) in enumerate(SETPOINT_WINDOWS):
        if not lo * US_PER_S <= tick[j] * US_PER_S + v_ff[j] * reach <= hi * US_PER_S:
            return "R4"
    return None


def _round_half_away(x: float) -> int:
    whole = int(math.floor(abs(x) + 0.5))
    return whole if x >= 0 else -whole


def _count(stats, key: str) -> None:
    if stats is not None:
        stats[key] = stats.get(key, 0) + 1


def _six_finite(values) -> Optional[list]:
    try:
        out = [float(x) for x in values]
    except (TypeError, ValueError):
        return None
    if len(out) != N or not all(math.isfinite(x) for x in out):
        return None
    return out


def setpoint_frame(q, v_ff=None, span_s=0.0, *, mode: str = "setpoint", stats=None) -> Optional[SetpointFrame]:
    """The SETPOINT of row ``q`` (radians, follower joint order) with the slope ``v_ff`` (rad/s) over
    ``span_s`` (the time to the next row; 0 or no ``v_ff``: a rest frame). ``mode`` "teleop": the slope is
    the relay's own velocity, no span. None (counted ``sp_invalid`` in ``stats``) when ``q`` is not six
    finite numbers."""
    if mode not in MODES:
        raise ValueError(f"mode {mode!r} is not one of {MODES}")
    row = _six_finite(q) if q is not None else None
    if row is None:
        _count(stats, "sp_invalid")
        return None
    tick = command_ticks(row)
    rest = SetpointFrame(tick, [0] * N, 0, "rest")
    if v_ff is None or (mode == "setpoint" and span_s == 0):
        return rest
    slope = _six_finite(v_ff)
    try:
        span = float(span_s)
    except (TypeError, ValueError):
        span = math.nan
    frame = None
    if slope is not None and math.isfinite(span) and span >= 0.0:
        if mode == "teleop":
            per_s = [v * JOINT_SIGNS[j] / RAD_PER_TICK for j, v in enumerate(slope)]
            if all(math.isfinite(x) for x in per_s):
                frame = SetpointFrame(tick, [_round_half_away(x) for x in per_s], to_us(span), "row")
        elif span > 0.0:
            successor = [x + v * span for x, v in zip(row, slope)]
            span_us = to_us(span)
            if all(math.isfinite(x) for x in successor) and span_us > 0:
                ahead = command_ticks(successor)
                v_ticks = [div_round_half_away((ahead[j] - tick[j]) * US_PER_S, span_us) for j in range(N)]
                frame = SetpointFrame(tick, v_ticks, span_us, "row")
    if frame is None or slope_refusal(frame.tick, frame.v_ff, frame.span_us, mode) is not None:
        _count(stats, "sp_slope_dropped")
        return SetpointFrame(tick, [0] * N, 0, "slope_dropped")
    return frame
