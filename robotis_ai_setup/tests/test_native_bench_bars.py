# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How far an arm may hang (``lib/hat_bars.py``, ``lib/gravity.py``): the tower guard's own limit until X2 has measured the arm, its own
number after it, one answer for every gate; and what is said of an arm that hangs lower."""

import ast
import glob
import os
import random
import unittest

from native_bench_arms import ArmCase, lying, v1  # first: the bench on the path

import vr11_joint4 as vr11
from lib import driver_ast, gravity, hat_arm, hat_bars, records

BENCH = os.path.dirname(os.path.abspath(records.__file__)) + "/.."
spec, convert = hat_arm.spec, hat_arm.convert
HOME = [convert.rad_to_tick(q, 1) for q in hat_arm.HOME]
fg = driver_ast.load_geometry()


def x2_doc(shares=(0.0, 1.2, 1.4, 0.8, 0.0, 0.0), rms=1.0, joints="123456", lag_ms=40.0, k=1, **more):
    return dict({"gate": "X2", "record_id": f"X2-{k}", "older": None, "rig": {"arm_serial": "V1-0001"}, "parameters": {"trial": None},
                 "summary": {"loops": {j: {"sag_share": shares[int(j) - 1], "lag_ms": lag_ms, "validation_rms_ticks": rms} for j in joints}}}, **more)


class TheGuardsOwnLimit(unittest.TestCase):
    def test_the_bar_is_what_the_tower_guard_itself_counts_on(self):
        """The guard's droop angle of a pose, from its own code, against the bar's share for gravity: the same where every link pulls one way,
        never more anywhere."""
        self.assertEqual(hat_bars.SAG_FACTOR, fg.TOWER_DROOP_KAPPA_V1)
        rng, same = random.Random(1), 0
        poses = [list(hat_arm.HOME[:5])] + [[rng.uniform(lo, hi) for lo, hi in spec.JOINT_LIMITS_RAD[:5]] for _ in range(200)]
        for pose in poses:
            ticks = [convert.rad_to_tick(q, 1) for q in pose] + [2048]
            pose = [convert.tick_to_rad(t, 1) for t in ticks[:5]]
            try:
                guard = [theta / spec.RAD_PER_TICK for theta in fg._Sample(pose, 0.9, 0.9).theta]
            except ValueError:
                continue
            bar = [hat_bars.SAG_FACTOR * sag for sag in hat_bars.sag_ticks(ticks)[1:4]]
            for ours, its in zip(bar, guard):
                self.assertLessEqual(ours, its + 1e-6)
                same += abs(ours - its) < 1e-6
        self.assertGreater(same, 100)

    def test_home_in_ticks(self):
        """What the owner is told: at HOME the elbow may be 54 ticks below its goal, 42 of them gravity's. With the URDF's masses, 2.3 times too
        heavy, the first version allowed 86."""
        self.assertEqual([round(b) for b in hat_bars.rest_bar(HOME, hat_bars.BEFORE_X2)], [12, 26, 54, 41, 12, 12])
        # 200 g in the claw, by hand: 1.96 N at 0.30 m from joint 2's axis, 13.8 ticks a N·m, 2.6 times that
        self.assertAlmostEqual(hat_bars.rest_bar(HOME, hat_bars.BEFORE_X2, 200.0)[1] - hat_bars.rest_bar(HOME, hat_bars.BEFORE_X2)[1], 0.2 * 9.81 * 0.30 * 13.82 * 2.6, delta=1.5)
        self.assertAlmostEqual(sum(kg for _f, kg, _c in fg.TOWER_DROOP_LINK_MASSES_V1), 0.625)
        self.assertAlmostEqual(sum(kg for _f, kg, _c in gravity.CAD_MASSES), 0.7053)
        self.assertAlmostEqual(sum(kg for _f, kg, _c in fg.V1_LINK_MASSES), 1.522, places=3)


class OneAnswer(unittest.TestCase):
    def test_before_x2_the_guards_after_it_the_arms_own(self):
        of = lambda *docs: hat_bars.of_arm(list(docs), "V1-0001")  # noqa: E731
        self.assertEqual(of(), hat_bars.BEFORE_X2)
        self.assertAlmostEqual(of(x2_doc()).sag_factor, 1.25 * 1.4)
        self.assertEqual(of(x2_doc(joints="123")), hat_bars.BEFORE_X2, "broken off after joint 3")
        self.assertAlmostEqual(of(x2_doc(joints="123"), x2_doc(joints="456", k=2)).sag_factor, 1.25 * 1.4, msg="the rest the next day")
        self.assertEqual(of(x2_doc(rms=9.0)), hat_bars.BEFORE_X2, "a loop the model does not explain")
        self.assertEqual(of(x2_doc(older="the arm was changed")), hat_bars.BEFORE_X2)
        self.assertEqual(of(x2_doc(parameters={"trial": "p16"})), hat_bars.BEFORE_X2, "at half the gain it hangs twice as far")
        self.assertEqual(of(x2_doc((0, 2.4, 1.0, 1.0, 0, 0))).sag_factor, hat_bars.SAG_FACTOR, "never beyond the guard's")
        self.assertEqual(of(x2_doc((0, 0.4, 0.3, 0.1, 0, 0))).sag_factor, 1.0, "nor below the design's own")
        self.assertEqual((of(x2_doc(lag_ms=184.0)).lag_s, of(x2_doc(lag_ms=100.0)).lag_s), (hat_bars.LOOP_LAG_S, 0.1), "an ill loop sets no bar")

    def test_no_gate_has_a_factor_of_its_own(self):
        """Every bar is asked with the arm's (no default), and only ``cases_run`` says which that are. The page names the guard's number, X2 names a joint
        beyond it."""
        names_it = {("sitting.py", "SAG_FACTOR"), ("x2_inner_loop.py", "SAG_FACTOR")}
        for path in sorted(glob.glob(os.path.join(BENCH, "**", "*.py"), recursive=True)):
            name = os.path.basename(path)
            if name in ("hat_bars.py", "proposed_values.py"):
                continue
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in ("Bars", "BEFORE_X2", "SAG_FACTOR", "of_arm", "own") and \
                        isinstance(node.value, ast.Name) and node.value.id == "hat_bars" and (name, node.attr) not in names_it:
                    self.assertEqual(name, "hat_arm.py", f"{node.attr}, line {node.lineno}")
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == "bars" for t in node.targets):
                    self.assertEqual(name, "hat_arm.py", f"line {node.lineno}")


class EveryRunAsksTheRecords(ArmCase):
    def test_the_same_arm_before_x2_and_after_it(self):
        """An arm that hangs 2.6 times the design and was measured at 1.2: before X2 the wrist's gate takes it, after it the arm has become weaker."""
        for measured, factor, verdict in ((None, hat_bars.SAG_FACTOR, "pass"), ({"sag": 1.2}, 1.5, "fail")):
            with self.subTest(measured=measured):
                args = self.args()
                if measured:
                    self.loops(args, measured)
                found, doc, _said = self.on_image(vr11, v1({"sag": 2.6}, present=lying()), 50, args=args, answer=lambda q: "n" if "(y/n)" in q else "")
                self.assertAlmostEqual(self.arm.bars.sag_factor, factor)
                self.assertEqual(found, verdict, doc["summary"]["failures"])
                self.assertTrue(all("since X2 measured it" in f for f in doc["summary"]["failures"]), doc["summary"]["failures"])


class WhatIsSaid(unittest.TestCase):
    def test_an_arm_that_hangs_too_low_is_a_finding_about_the_product(self):
        low = [g - round(3.0 * s) for g, s in zip(HOME, hat_bars.sag_signed(HOME))]
        low[2] -= 14 if low[2] < HOME[2] else -14
        found = hat_bars.rest_failures(HOME, low, hat_bars.BEFORE_X2)
        self.assertEqual(len(found), 1, found)
        self.assertRegex(found[0], r"^joint 3 hangs 62 ticks \(5\.4 degrees\) below its goal, at most 54 are expected: the tower protection counts on less; "
                                   "tell the build session; no program beside the tower$")
        lags = "joint 3 lags its goal by 80 ticks (7.0 degrees), 60 is a good arm's most"
        self.assertEqual(hat_bars.hangs(["after stops: " + found[0], lags]), {"3": 62})
        self.assertIn("Only one thing failed, and it is not the board", hat_bars.hanging({"3": 62}))
        self.assertIsNone(hat_bars.hangs([*found, "the arm moved 9 ticks after it held"]), "something else failed too: the step's own words")
        self.assertIsNone(hat_bars.hangs([lags]), "a joint that trails and does not hang is no matter of gravity")
        self.assertFalse(hat_bars.hangs([]))

    def test_a_joint_off_the_other_way_does_not_hang(self):
        high = [g + round(4.0 * s) + (20 if s > 0 else -20 if s < 0 else 0) for g, s in zip(HOME, hat_bars.sag_signed(HOME))]
        turned = [HOME[0] + 40, *HOME[1:]]
        for pos in (high, turned):
            found = hat_bars.rest_failures(HOME, pos, hat_bars.BEFORE_X2)
            self.assertTrue(found)
            self.assertFalse(any("hangs" in f for f in found), found)

    def test_an_arm_that_was_measured_and_hangs_lower_now_has_become_weaker(self):
        low = [g - round(2.4 * s) for g, s in zip(HOME, hat_bars.sag_signed(HOME))]
        self.assertEqual(hat_bars.rest_failures(HOME, low, hat_bars.BEFORE_X2), [])
        found = hat_bars.rest_failures(HOME, low, hat_bars.own([1.0], [0.04]))
        self.assertTrue(found and all("since X2 measured it: its servo has become weaker" in f for f in found), found)
        self.assertIsNone(hat_bars.hangs(found))


if __name__ == "__main__":
    unittest.main()
