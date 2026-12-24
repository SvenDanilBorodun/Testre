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

from lib import driver_ast, gravity, hat_arm  # noqa: E402

import reference_paths  # noqa: E402  (native/protocol, on the path through lib)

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
# Per mille of full output a N·m, by the vendors' stall torques, joints 2 to 4.
PER_NM = {joint: 1000.0 / (gravity.STALL_KGF_CM[model] * gravity.KGF_CM_NM) for joint, model, _rated in gravity.HOLD_SERVOS}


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


def text(blocks):
    return "[\n" + ",\n".join(" [\n" + ",\n".join(f"  {json.dumps(q)}" for q in block) + "\n ]" for block in blocks) + "\n]\n"


def main():
    made = text(make())
    with open(FILE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(made)
    print(f"wrote {FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
