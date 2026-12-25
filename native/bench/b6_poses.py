# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Where B6's load maps hold the arm: the generator of ``b6_poses.json`` (spec B, B16; appendix proofs B6). For the desk, not for the bench.

    python native/bench/b6_poses.py            writes the file anew

Seeded poses in blocks. Every block begins and ends at HOME, so each can be run alone. Every glide stays ``FLOOR_CLEARANCE_M`` above the table (the
driver's box model) and clear of the arm itself (the server's), and asks no joint for more than ``LOAD_FRACTION`` of its Max_Torque_Limit; a pose that
is held asks for ``POSE_FRACTION`` at most. The bound is the shoulder's own stop rule (``shoulder_load.refusal``: 1.8 A, 43 % of its output): an arm whose
shoulder carries a third more than the drawing must still come through all of them. (The servo's overload protection acts at 80 % of its Max_Torque_Limit.)
What gravity asks is computed with the weight calculation's upper weights (``lib/gravity.CAD_MASSES_HIGH``) and never with the collision stop's own model:
that is what the maps are there to find.
"""

from __future__ import annotations

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lib import announce, driver_ast, gravity, hat_arm, payload  # noqa: E402

import reference_paths  # noqa: E402  (native/protocol, on the path through lib)
import shoulder_load  # noqa: E402

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference.rng import SplitMix64  # noqa: E402

FILE = os.path.join(HERE, "b6_poses.json")
SEED = 0xB6
BLOCKS, POSES_A_BLOCK = 5, 40
FLOOR_CLEARANCE_M = 0.030
LOAD_FRACTION = 0.40
POSE_FRACTION = 0.95 * LOAD_FRACTION
POSE_MARGIN_RAD = 0.15
LOAD_STEP_RAD = 0.01             # along a glide: 0.0005 rad finds the same maxima within 0.01 load units
PER_NM = payload.PER_NM


def load_fraction(geometry, q):
    """The largest share of its Max_Torque_Limit that gravity asks of a joint that holds ``q``."""
    return max(abs(tau) * PER_NM[joint] / spec.MAX_TORQUE_EXPECTED[joint - 1]
               for joint, tau in zip((2, 3, 4), gravity.holding_torques(geometry, list(q[:5]), masses=gravity.CAD_MASSES_HIGH)))


def glide_load_fraction(geometry, a, b):
    n = max(1, math.ceil(max(abs(y - x) for x, y in zip(a[:5], b[:5])) / LOAD_STEP_RAD))
    return max(load_fraction(geometry, [x + (y - x) * k / n for x, y in zip(a[:5], b[:5])]) for k in range(n + 1))


def self_collision_model():
    """The product's box model of the V1 (``workflow/arm_geometry.py`` on ``workflow/v1_ik.py``'s frames), from this checkout's server package (numpy)."""
    parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    from physical_ai_server.workflow import arm_geometry, v1_ik  # noqa: PLC0415 - numpy and the server package
    return arm_geometry.ArmGeometry(v1_ik.V1IKSolver())


def glide_ok(a, b, geometry, arm):
    if glide_load_fraction(geometry, a, b) > LOAD_FRACTION:
        return False
    clear = geometry.swept_lowest_z(list(a[:5]), list(b[:5]), geometry.V1)
    if clear is None or clear < FLOOR_CLEARANCE_M:
        return False
    gap = arm.swept_self_clearance(list(a[:5]), list(b[:5]))
    return gap is not None and gap > 0.0


def make(blocks=BLOCKS, poses=POSES_A_BLOCK, seed=SEED):
    """[[the six joints in rad, …], …]: the poses of every block, HOME not among them."""
    geometry, arm, r = driver_ast.load_geometry(), self_collision_model(), SplitMix64(seed)
    limits = [(lo + POSE_MARGIN_RAD, hi - POSE_MARGIN_RAD) for lo, hi in spec.JOINT_LIMITS_RAD[:5]]
    home, out = list(hat_arm.HOME), []
    for _block in range(blocks):
        mine = []
        while len(mine) < poses:
            q = [round(lo + (hi - lo) * r.below(1_000_001) / 1_000_000, 4) for lo, hi in limits] + [spec.GRIPPER_OPEN_RAD]
            if load_fraction(geometry, q) <= POSE_FRACTION and glide_ok(mine[-1] if mine else home, q, geometry, arm) \
                    and (len(mine) < poses - 1 or glide_ok(q, home, geometry, arm)):
                mine.append(q)
        out.append(mine)
    return out


# ── the poses in which the arm lifts the heaviest object ────────────────────
LIFT_FILE = os.path.join(HERE, "b6_lift.json")
LIFTS_A_JOINT = 4
LIFT_TRIES = 4000
LIFT_OUT_M, LIFT_TIP_M = 0.15, 0.20     # the claw off the base, and the bag that hangs from it off the table, on the whole way
LIFT_APART_RAD = 0.3
LIFT_SPEED_RAD_S, LIFT_REST_S = 0.5, 1.5
HEAVIER, FRICTION = 1.2, 50.0           # an arm whose shoulder carries a fifth more than the drawing, and as much friction as a servo has, still does them all


def lift_path(q, home=hat_arm.HOME):
    """HOME, the pose, a rest in it, and back."""
    seconds = max(1.0, max(abs(y - x) for x, y in zip(home[:5], q[:5])) / LIFT_SPEED_RAD_S)
    return [(list(home), 0.0), (list(q), seconds), (list(q), seconds + LIFT_REST_S), (list(home), 2 * seconds + LIFT_REST_S)]


def the_shoulder_may(q, grams):
    """The bench's own stop rule for joint 2 (``shoulder_load.refusal``)."""
    return shoulder_load.refusal(shoulder_load.Shoulder(HEAVIER, FRICTION, shoulder_load.current_line(), ""), [shoulder_load.asked([lift_path(q)])], grams) is None


def lifts_ok(a, b, geometry, arm, grams):
    n = max(1, math.ceil(max(abs(y - x) for x, y in zip(a[:5], b[:5])) / 0.05))
    way = [[x + (y - x) * k / n for x, y in zip(a[:5], b[:5])] for k in range(n + 1)]
    return all(announce.fingertip(q)[2] >= LIFT_TIP_M for q in way) and all(payload.holds(payload.pose(q), grams) for q in way) and glide_ok(a, b, geometry, arm)


def make_lifts(grams=spec.COLLISION_PAYLOAD_G, seed=SEED):
    """{"grams", "poses": {joint: [the six joints in rad, …]}}: for each of joints 2 to 4 the poses, reached from HOME in one leg, in which ``grams`` in the
    claw ask the most of it."""
    geometry, arm, r = driver_ast.load_geometry(), self_collision_model(), SplitMix64(seed)
    limits = [(lo + POSE_MARGIN_RAD, hi - POSE_MARGIN_RAD) for lo, hi in spec.JOINT_LIMITS_RAD[:5]]
    home, found = list(hat_arm.HOME), []
    for _ in range(LIFT_TRIES):
        q = [round(lo + (hi - lo) * r.below(1_000_001) / 1_000_000, 4) for lo, hi in limits] + [spec.GRIPPER_OPEN_RAD]
        pose = payload.pose(q)
        if load_fraction(geometry, q) <= POSE_FRACTION and pose[2] >= LIFT_OUT_M and pose[3] >= LIFT_TIP_M and payload.holds(pose, grams):
            found.append((q, pose[0]))
    out = {}
    for k, joint in enumerate(payload.JOINTS):
        mine = out[str(joint)] = []
        for q, _kg in sorted(found, key=lambda one: -abs(one[1][k])):
            if all(max(abs(x - y) for x, y in zip(q[1:4], other[1:4])) >= LIFT_APART_RAD for other in mine) and the_shoulder_may(q, grams) \
                    and lifts_ok(home, q, geometry, arm, grams):
                mine.append(q)
                if len(mine) == LIFTS_A_JOINT:
                    break
    return {"grams": grams, "poses": out}


def lift_text(made):
    return json.dumps({"grams": made["grams"]})[:-1] + ', "poses": {\n' + ",\n".join(
        f' "{joint}": [\n' + ",\n".join(f"  {json.dumps(q)}" for q in poses) + "\n ]" for joint, poses in made["poses"].items()) + "\n}}\n"


def text(blocks):
    return "[\n" + ",\n".join(" [\n" + ",\n".join(f"  {json.dumps(q)}" for q in block) + "\n ]" for block in blocks) + "\n]\n"


def main():
    for path, made in ((FILE, lambda: text(make())), (LIFT_FILE, lambda: lift_text(make_lifts()))):
        made = made()
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(made)
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
