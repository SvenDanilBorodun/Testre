# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench's motions do not bring the arm into itself (``lib/moves.py``): every path of every program behind the HAT, the ways between them,
and how far a stopped joint of the slowest sound servo runs on after X5's stops, by the server's own model of the links."""

import importlib
import unittest

import native_bench_hat  # noqa: F401 - the bench on the path
from lib import driver_ast, hat_arm, moves, servo_model, stops
import x5_stops as x5

try:
    import reference_paths
    import sys
    sys.path.insert(0, reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
    from physical_ai_server.workflow import arm_geometry, v1_ik
except ImportError:                      # the server's model needs numpy, as this whole suite does in CI
    arm_geometry = None

PROGRAMS = ("x1_planner", "x2_inner_loop", "x4_jumps", "x5_stops", "x6_stall_at_speed", "x9_cycle_time", "x10_dead_zone", "vr11_joint4", "b10_seam", "b4_link_loss",
            "b5_stall_smoothness", "hil_checklist")
HOME = tuple(hat_arm.HOME)
APART_M = 0.003                          # between the boxes of two links, which are larger than the links


@unittest.skipIf(arm_geometry is None, "the server's model needs numpy")
class Clear(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.apart = arm_geometry.ArmGeometry(v1_ik.V1IKSolver()), {}

    def clear(self, a, b):
        """The least distance of two links that are no neighbours on the straight way from ``a`` to ``b``."""
        key = (tuple(a), tuple(b))
        if key not in self.apart:
            self.apart[key] = self.model.swept_self_clearance(list(a), list(b))
        self.assertIsNotNone(self.apart[key], (a, b))
        return self.apart[key]

    def test_every_path_of_every_program(self):
        walked = 0
        for name in PROGRAMS:
            program, at = importlib.import_module(name), HOME
            for case in getattr(program, "CASES", None) or program.ITEMS:
                paths = program.moves_of(case)[1] if hasattr(program, "moves_of") else program.MOVES.get(case, ("", []))[1]
                for path in paths:
                    walked += 1
                    for pose in (q for q, _t in path):
                        self.assertGreater(self.clear(at, pose), APART_M, (name, case, [round(q, 2) for q in pose]))
                        at = pose
            self.assertGreater(self.clear(at, HOME), APART_M, name)
        self.assertGreater(walked, 120)

    def runs_on(self, place, speed, tracker):
        """(where the goal stops, the farthest the joint comes) on the slowest sound servos, whether they plan their goals or not."""
        if tracker:                      # what the board makes of the stream and of its end: the program's own rows through the reference
            speed = min(speed, 0.98 * hat_arm.spec.SETPOINT_V_TICKS_S[place.joint] * hat_arm.spec.RAD_PER_TICK)
            rows = stops.ramp_rows(place, place.lo, min(place.lo + speed * x5.run_up(speed), place.hi), speed, 0.02, True, True)
            held = hat_arm.convert.command_ticks(moves.at(place, place.lo))
            goals = [g[place.joint] for g in stops.reference_goals(hat_arm.G.MODE_TELEOP, held, [(int(at * 1e6), row) for at, row in rows],
                                                                   [int(1e6 * moves.TICK_S * k) for k in range(300)], True)]
            goals = [(g - hat_arm.spec.CENTER_TICK) / moves.PER_RAD for g in goals]
        else:
            seconds = min(x5.run_up(speed), (min(place.lo + speed * (x5.run_up(speed) + 0.4), place.hi) - place.lo) / speed - 0.05)
            goals = [place.lo + speed * moves.TICK_S * k for k in range(1, int(seconds / moves.TICK_S) + 1)]
            goals += [goals[-1]] * 200
        ticks, far = [q * moves.PER_RAD for q in goals], -9.0
        for planner in ("vc", "none"):
            for loop in stops.SOUND:
                path = servo_model.run([[t] for t in ticks], place.lo * moves.PER_RAD, [loop], 25400.0, planner)[:, 0]
                far = max(far, max(path) / moves.PER_RAD)
        return goals[-1], far

    def test_a_joint_that_runs_on_after_a_stop(self):
        for place in x5.PLACES.values():
            if place.joint == 5:
                continue                 # the claw's blades: they meet each other
            for speed in x5.SPEEDS:
                for tracker in (False, True):
                    with self.subTest(joint=place.name, speed=speed, tracker=tracker):
                        _goal, far = self.runs_on(place, speed, tracker)
                        far = min(far, stops.spec.JOINT_LIMITS_RAD[place.joint][1])
                        self.assertGreater(self.clear(moves.at(place, place.lo), moves.at(place, far)), APART_M, far)
                        _what, paths = x5.moves_of(f"{place.name}:{speed:.0f}")
                        self.assertLessEqual(far, paths[0][-1][0][place.joint] + 0.01, "no farther than was said")

    def test_joint_2_is_what_it_was_moved_for(self):
        """Stopped where the other motions end, the slowest servo would bring the links' boxes into each other."""
        old = next(p for p in moves.PLACES if p.name == "2")
        _goal, far = self.runs_on(old, 3.0, True)
        self.assertLess(self.clear(moves.at(old, old.lo), moves.at(old, far)), APART_M)

    def test_nothing_touches_the_cushion(self):
        geometry = driver_ast.load_geometry()
        for place in moves.PLACES:
            low = geometry.swept_lowest_z(moves.at(place, place.lo)[:5], moves.at(place, place.hi)[:5], geometry.V1)
            self.assertGreater(100 * low, hat_arm.announce.CUSHION_CM, place.name)


if __name__ == "__main__":
    unittest.main()
