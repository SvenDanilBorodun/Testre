# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the claw may carry before the collision stop takes it for a push, and what that costs (spec B, B16; D-20261225-b16-payload).

The stop's model knows the arm and not what its claw carries, so whatever is lifted reads as a push. θ of each joint is therefore
the sum of two things that act on the servo at the same time: what the heaviest object a school lifts (``arm_spec.COLLISION_PAYLOAD_G``)
asks of that joint, wherever the servos hold it, and the room an empty arm needs (``b6_fit.py``: max(6σ, 100)). The price is force: so
much more has to press on the arm before a contact stops it, and that must stay under the bench's 15 N over the whole reach.

„Wherever the servos hold it": under their overload threshold (``Overload_Torque`` percent of ``Max_Torque_Limit``). Beyond it a servo
protects itself after a while and gives way, and its overload bit trips the stop at once, whatever θ is.
"""

from __future__ import annotations

import functools
import math

from . import announce, bench_arm, driver_ast, gravity

from edubotics_boardproto import arm_spec_gen as spec

JOINTS = (2, 3, 4)
STEPS = 21                       # of each joint's range; with 41 no number below moves by one per cent
OUT_M = 0.15                     # nearer the base nothing is lifted, and a push there finds next to no lever
HOLDS = spec.OVERLOAD_TORQUE / 100.0
# Per mille of full output a N·m, by the vendors' stall torques.
PER_NM = {joint: 1000.0 / (gravity.STALL_KGF_CM[model] * gravity.KGF_CM_NM) for joint, model, _rated in gravity.HOLD_SERVOS}


def pose(q):
    """(what a kilogram in the claw asks of joints 2 to 4, what the arm itself does, N·m; how far out its claw is, how high, m)."""
    geometry = driver_ast.load_geometry()
    empty, one_kg = (gravity.holding_torques(geometry, list(q), grams, masses=gravity.CAD_MASSES_HIGH) for grams in (0.0, 1000.0))
    x, y, z = announce.fingertip(q)
    return tuple(b - a for a, b in zip(empty, one_kg)), empty, math.hypot(x, y), z


@functools.lru_cache(maxsize=1)
def reach():
    """``pose`` of every pose of a grid over joints 2 to 4 with the claw above the table and ``OUT_M`` or more from the base."""
    ranges = [[lo + (hi - lo) * k / (STEPS - 1) for k in range(STEPS)] for lo, hi in (spec.JOINT_LIMITS_RAD[j - 1] for j in JOINTS)]
    poses = (pose((0.0, a, b, c, 0.0)) for a in ranges[0] for b in ranges[1] for c in ranges[2])
    return tuple(p for p in poses if p[3] >= 0.0 and p[2] >= OUT_M)


@functools.lru_cache(maxsize=1)
def home():
    return pose(tuple(bench_arm.HOME_ARM_RAD))


def holds(pose, grams):
    """Do the servos hold ``grams`` in the claw there for good?"""
    a_kg, arm, _out, _z = pose
    return all(abs(own + kg * grams / 1000.0) * PER_NM[j] <= HOLDS * spec.MAX_TORQUE_EXPECTED[j - 1] for j, kg, own in zip(JOINTS, a_kg, arm))


@functools.lru_cache(maxsize=None)
def asks_nm(grams):
    """The most that ``grams`` in the claw ask of joints 1 to 5 (N·m) wherever the servos hold them."""
    held = [p for p in reach() if holds(p, grams)]
    return (0.0, *(max(abs(p[0][k]) for p in held) * grams / 1000.0 for k in range(3)), 0.0)


def load(grams, a):
    """The same in load units, by the model's gains ``a`` (load units a N·m)."""
    return tuple(abs(gain) * nm for gain, nm in zip(a, asks_nm(grams)))


def _force(pose, theta, a):
    """The push at the claw, straight up or down (N), that brings the first of joints 2 to 4 to its θ."""
    return min(theta[j - 1] / (abs(a[j - 1]) * abs(kg) / gravity.GRAVITY_M_S2) for j, kg in zip(JOINTS, pose[0]) if abs(kg) > 1e-9)


def force_n(theta, a):
    """(the push that trips at HOME, the most over the reach), N."""
    return _force(home(), theta, a), max(_force(p, theta, a) for p in reach())


@functools.lru_cache(maxsize=None)
def held_to_cm(grams):
    """How far out the claw may be with ``grams`` before the servos give way in some pose; None: everywhere."""
    given = [p[2] for p in reach() if not holds(p, grams)]
    return math.floor(100 * min(given)) if given else None


def line(grams, theta, a):
    """One line for the owner: what a weight costs."""
    at_home, most = force_n(theta, a)
    far = held_to_cm(grams)
    return (f"{grams} g: a push of {at_home:.1f} N stops the arm at HOME, of {most:.1f} N at the most over the reach (15 is the bar); the servos hold it "
            + ("everywhere" if far is None else f"for good up to {far} cm from the base"))


__all__ = ["asks_nm", "force_n", "held_to_cm", "holds", "line", "load", "pose", "reach"]
