# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The collision stop (spec B, B16; appendix protocol §7.4): the Python reference of
``native/firmware/core/gravity.c`` and ``core/collision.c``, the oracle of ``vectors/collision/*.json``.

``gravity_tau`` is the driver geometry's ``limp_gravity_torques`` (τ2..τ4, the same float64 operations in
the same order, held bit-equal to the driver by the tests) with τ1 = τ5 = 0, from the arm spec's chain,
which ``arm_spec.py`` reads from the driver. The firmware computes the same in float32 (within 1·10⁻⁴ N·m).

The detector, per joint 1–5 (the claw is excluded), in the servo's own direction (ticks, steps/s; the
joint sign turns the joint-frame torque into it): ``pred = a·τ + b·sign(ω)·[|ω| > ω0] + c·ω + d``,
``r = load − pred``; a candidate is ``|r| ≥ θ`` at ``|vel| ≤ GATE_STEPS`` (0.05 rad/s); ``DEBOUNCE``
consecutive candidates trip; the overload status bit of a joint that answered trips at once. A limp joint is not
judged and its count restarts. A missed reply (owner decision 2026-12-14): the gravity model reads each joint's
last answered position, at most ``STALE`` cycles old and only from a joint last read within the gate (a faster one
is too far from it: coordinator 2026-12-14); a torqued joint is not judged while its own reply is missed or, for a
joint with a gravity torque (``GRAVITY_JOINTS``, 2–4, each read from every joint's angle), while a position fails
that (joints 1 and 5 carry none and stay judged; a joint never seen since the last reset fails it): its count is
held, and more than ``STALE`` such cycles in a row restart it (coordinator 2026-12-14). A pause never counts, so the
15 candidates of a trip still span at least 150 ms. Both speed comparisons are integer: |ω| ≤ g ⇔
|vel| ≤ ⌊g / RAD_PER_TICK⌋ for an integer vel.

``in_scope`` is the scope rule: TELEOP always once the model is fitted (a design value's judges only what CONFIG
names), SETPOINT and PROGRAM (MOVING/STOPPING) when the compiled scope or CONFIG key 1 has their bit; ``event_data`` packs a trip into EVENT ``collision``'s four
words and ``event_residuals`` unpacks them.

``hold_goals`` is the hold at the measured position (HOLD_MEASURED; the trip's and STOP's): the reading plus the hang the
model gives, so the arm neither presses on nor sinks.
"""

from __future__ import annotations

import math

from .. import _generated as G
from .. import arm_spec_gen as spec

N = spec.COLLISION_JOINTS
ARM_MASK = (1 << N) - 1
DEBOUNCE = spec.COLLISION_DEBOUNCE_CYCLES
STALE = spec.COLLISION_STALE_CYCLES
AGE_UNKNOWN = 255                                   # never answered since the last reset
GRAVITY_JOINTS = 0x0E                               # gravity_tau's joints 2–4 (gravity.h's BP_GRAVITY_JOINT_MASK)
GATE_STEPS = math.floor(spec.COLLISION_VELOCITY_GATE_RAD_S / spec.RAD_PER_TICK)
OVERLOAD_BIT = {name: mask for mask, name in spec.STATUS_BITS}["overload"]
SCOPE_BIT = G.BITS["collision_scope"]
_KERNEL_STATE = G.ENUMS["kernel_state"]


class Model:
    """The per-joint residual model (load units, N·m, rad/s); ``omega0_steps`` is ⌊ω0 / RAD_PER_TICK⌋."""

    def __init__(self, a, b, c, d, theta, omega0_steps, hang=(0.0,) * 5):
        self.a, self.b, self.c, self.d, self.theta, self.hang = (tuple(float(v) for v in x) for x in (a, b, c, d, theta, hang))
        self.omega0_steps = tuple(int(s) for s in omega0_steps)


COMPILED = Model(spec.COLLISION_A, spec.COLLISION_B, spec.COLLISION_C, spec.COLLISION_D, spec.COLLISION_THETA,
                 tuple(math.floor(w / spec.RAD_PER_TICK) for w in spec.COLLISION_OMEGA0_RAD_S), spec.HANG_TICKS_PER_LOAD)


# ── the gravity model: the driver's limp_gravity_torques ─────────────────────
_IDENT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
_RZ_PI = ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0))


def _axis_rot(axis, th):
    norm = math.sqrt(sum(float(v) ** 2 for v in axis))
    ax, ay, az = (float(v) / norm for v in axis)
    c, s = math.cos(th), math.sin(th)
    t = 1.0 - c
    return (
        (t * ax * ax + c, t * ax * ay - s * az, t * ax * az + s * ay),
        (t * ax * ay + s * az, t * ay * ay + c, t * ay * az - s * ax),
        (t * ax * az - s * ay, t * ay * az + s * ax, t * az * az + c),
    )


def _mat_mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _apply(rot, vec):
    return (
        rot[0][0] * vec[0] + rot[0][1] * vec[1] + rot[0][2] * vec[2],
        rot[1][0] * vec[0] + rot[1][1] * vec[1] + rot[1][2] * vec[2],
        rot[2][0] * vec[0] + rot[2][1] * vec[1] + rot[2][2] * vec[2],
    )


def gravity_tau(q):
    """(τ1, …, τ5) in N·m, positive toward a larger joint value, at joint angles ``q[0..4]`` (rad)."""
    rot, pos = _IDENT, (0.0, 0.0, 0.0)
    frames = [(_RZ_PI, (0.0, 0.0, 0.0))]
    for i in range(5):
        pos = tuple(pos[k] + _apply(rot, spec.GRAVITY_JOINT_XYZ[i])[k] for k in range(3))
        rot = _mat_mul(_mat_mul(rot, spec.GRAVITY_FIXED_ROT[i]), _axis_rot(spec.GRAVITY_JOINT_AXES[i], float(q[i])))
        frames.append((_mat_mul(_RZ_PI, rot), _apply(_RZ_PI, pos)))
    out = [0.0, 0.0, 0.0, 0.0, 0.0]
    for j in (2, 3, 4):
        rot_j, origin = frames[j]
        u = _apply(rot_j, spec.GRAVITY_TORQUE_AXIS)
        tau = 0.0
        for f, mass, com in spec.GRAVITY_LINK_MASSES:
            if f >= j:
                rot, pos = frames[f]
                c = _apply(rot, com)
                w0, w1 = c[0] + pos[0] - origin[0], c[1] + pos[1] - origin[1]
                tau -= spec.GRAVITY_M_S2 * mass * (u[0] * w1 - u[1] * w0)
        out[j - 1] = tau
    return tuple(out)


def joint_angles(pos):
    """Joints 1–5 in radians (joint frame) from their ticks."""
    return tuple((pos[j] - spec.CENTER_TICK) * spec.RAD_PER_TICK * spec.JOINT_SIGNS[j] for j in range(5))


# ── the detector ────────────────────────────────────────────────────────────
def predicted_load(model, j, tau, vel):
    """Joint ``j``'s (0–4) predicted load at its joint-frame gravity torque ``tau`` and speed ``vel`` (steps/s)."""
    omega = vel * spec.RAD_PER_TICK
    friction = (1.0 if vel > 0 else -1.0) if abs(vel) > model.omega0_steps[j] else 0.0
    return model.a[j] * (spec.JOINT_SIGNS[j] * tau) + model.b[j] * friction + model.c[j] * omega + model.d[j]


class Step:
    """One cycle's decisions; ``judged`` (the joints whose residual was computed) is the reference's alone."""

    __slots__ = ("candidate", "trip", "overload", "residual", "judged")

    def __init__(self):
        self.candidate = self.trip = self.overload = self.judged = 0
        self.residual = [0.0] * N


class Detector:
    def __init__(self, model=COMPILED):
        self.model = model
        self.reset()

    def reset(self):
        self.count = [0] * N
        self.age = [AGE_UNKNOWN] * N
        self.last_pos = [0] * N
        self.last_vel = [0] * N
        self.idle = [0] * N

    def step(self, pos, vel, load, status, torqued, missed) -> Step:
        """One armed cycle over this cycle's reading (six entries each; the claw's are ignored, and so are those of
        a joint that did not answer)."""
        out = Step()
        for j in range(N):
            if missed >> j & 1:
                self.age[j] = min(self.age[j] + 1, AGE_UNKNOWN)
            else:
                self.age[j], self.last_pos[j], self.last_vel[j] = 0, pos[j], vel[j]
        fed = all(age == 0 or (age <= STALE and abs(v) <= GATE_STEPS) for age, v in zip(self.age, self.last_vel))
        tau = gravity_tau(joint_angles(self.last_pos)) if fed else (0.0,) * N
        for j in range(N):
            bit = 1 << j
            if not (torqued & bit):
                self.count[j], self.idle[j] = 0, 0
                continue
            if missed & bit:
                self._not_judged(j)
                continue
            if status[j] & OVERLOAD_BIT:
                out.trip |= bit
                out.overload |= bit
            if (GRAVITY_JOINTS & bit) and not fed:
                self._not_judged(j)
                continue
            self.idle[j] = 0
            out.judged |= bit
            r = load[j] - predicted_load(self.model, j, tau[j], vel[j])
            out.residual[j] = r
            if abs(r) >= self.model.theta[j] and abs(vel[j]) <= GATE_STEPS:
                out.candidate |= bit
                self.count[j] = min(self.count[j] + 1, DEBOUNCE)
            else:
                self.count[j] = 0
            if self.count[j] >= DEBOUNCE:
                out.trip |= bit
        return out

    def _not_judged(self, j):
        """A torqued joint not judged this cycle: its count is held, and more than STALE such cycles in a row restart
        it."""
        self.idle[j] = min(self.idle[j] + 1, AGE_UNKNOWN)
        if self.idle[j] > STALE:
            self.count[j] = 0


# ── the scope and the event ─────────────────────────────────────────────────
def compiled_scope_bits(compiled=spec.COLLISION_SCOPE_COMPILED):
    """CONFIG key 1's bits the compiled scope holds (TELEOP is always in it and has no bit)."""
    bits = 0
    for name in compiled:
        if name != "teleop":
            bits |= 1 << SCOPE_BIT[name]
    return bits


def in_scope(kernel_state, added, compiled=spec.COLLISION_SCOPE_COMPILED, fitted=spec.COLLISION_FIT_RECORD is not None):
    """Whether the detector is armed in ``kernel_state`` (its number) with CONFIG key 1's ``added`` bits."""
    bits = compiled_scope_bits(compiled) | added
    if kernel_state == _KERNEL_STATE["teleop"]:
        return fitted
    if kernel_state == _KERNEL_STATE["setpoint"]:
        return bool(bits >> SCOPE_BIT["setpoint"] & 1)
    if kernel_state in (_KERNEL_STATE["moving"], _KERNEL_STATE["stopping"]):
        return bool(bits >> SCOPE_BIT["program"] & 1)
    return False


# ── the hold at the measured position ───────────────────────────────────────
def hold_goals(pos, goal, torqued, missed, model=COMPILED, fitted=spec.COLLISION_FIT_RECORD is not None):
    """The six goals of HOLD_MEASURED from this cycle's readings: a joint that did not answer keeps its goal (its reading may be a second old); every
    other one its reading, and joints 2 to 4 the hang the model expects there at rest beside it. No hang while the model is not fitted, nor in a cycle
    in which a joint of the arm did not answer: the model needs the whole pose. The hang never takes a goal out of its window (``SETPOINT_WINDOWS``), and
    a reading outside it is held as it is. A limp joint's value is never written."""
    knows = fitted and not missed & ARM_MASK
    tau = gravity_tau(joint_angles(pos)) if knows else (0.0,) * N
    out = []
    for s in range(len(pos)):
        if torqued >> s & 1 and missed >> s & 1:
            out.append(goal[s])
            continue
        hang = residual_word(model.hang[s] * predicted_load(model, s, tau[s], 0)) if knows and s < N else 0
        lo, hi = spec.SETPOINT_WINDOWS[s]
        out.append(max(min(lo, pos[s]), min(max(hi, pos[s]), pos[s] + hang)))
    return out


def residual_word(r) -> int:
    """A residual as EVENT collision carries it: rounded half away from zero, held in a signed 16-bit range."""
    r = max(-32768.0, min(32767.0, r))
    return int(r + 0.5) if r >= 0 else -int(-r + 0.5)


def _pack(lo, hi) -> int:
    v = (lo & 0xFFFF) | ((hi & 0xFFFF) << 16)
    return v - (1 << 32) if v >= 1 << 31 else v


def event_data(residuals, overload):
    """EVENT collision's ``data``: the residuals of joints 1–5 as signed 16-bit halves (data[0] = r1 | r2 << 16,
    data[1] = r3 | r4 << 16, data[2] = r5) and data[3] = the joints the overload bit tripped; ``joint_mask``
    names every joint that tripped."""
    w = [residual_word(r) for r in residuals]
    return [_pack(w[0], w[1]), _pack(w[2], w[3]), _pack(w[4], 0), overload]


def event_residuals(data):
    """``(r1, …, r5)`` and the overload mask from EVENT collision's ``data``."""
    halves = []
    for word in data[:3]:
        u = word & 0xFFFFFFFF
        for part in (u & 0xFFFF, u >> 16):
            halves.append(part - 0x10000 if part >= 0x8000 else part)
    return tuple(halves[:5]), data[3]
