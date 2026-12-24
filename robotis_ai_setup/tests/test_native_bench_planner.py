# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X1 (does the servo plan) and X2 (its loop), whole, on arms whose servos are not the ones the programs compute with
(``native_bench_arms.ShapedServo`` has friction, a motor lag, stiff gears and a flickering encoder; ``lib/servo_model.py`` has
none): what is planted is found within a stated error, and what the data do not carry is „can not tell"."""

from __future__ import annotations

import contextlib
import copy
import math
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import SHAPES, ArmCase, loops_of, lying, v1  # noqa: E402

import proposed_values as values  # noqa: E402
import x1_planner as x1  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import hat_bars, records, servo_model  # noqa: E402


class Planner(ArmCase):
    def x1(self, shape, images, cases, args=None, trial=None, counts=False, sound=True, **registers):
        """X1 on these images: (its verdict over the records so far, the args, the last run's verdict)."""
        if args is None:
            args = self.args(trial=None, cases=list(cases))
            self.dump(args, **registers)
        args.trial, args.cases = trial, list(cases)
        for image in images:
            verdict, doc, said = self.on_image(x1, v1(shape, present=lying()), image, args=args)
            self.assertNotEqual(verdict, "stopped", doc)
            if sound:
                self.assertEqual(doc["summary"]["failures"], [])
        with mock.patch("lib.trial.counts", lambda *_a: True) if counts else contextlib.nullcontext():
            return x1.judge_records(args), args, verdict

    def test_both_planners_whole(self):
        """Every joint, both images; the acceleration of 50 within 9 %, that of 254 within 30 %, their medians within 3 and 10."""
        for shape, expected in (("plans its goals", "vc"), ("heavy, plans nothing", "none")):
            with self.subTest(shape=shape):
                said, args, verdict = self.x1(shape, (50, 254), x1.CASES)
                self.assertEqual((said["planner"], verdict), (expected, "pass"), said)
                self.assertEqual(said["missing_images"], [150, 0])
                for joint, found in said["joints"].items():
                    self.assertEqual(found["says"], expected, joint)
                    other = {"vc": "none", "none": "vc"}[expected]
                    self.assertLess(found["misfit_ms"][expected], x1.BAR_MS)
                    self.assertGreater(found["misfit_ms"][other], 3 * x1.BAR_MS)
                    if expected == "vc":
                        self.assertAlmostEqual(found["acceleration"]["50"]["ticks_s2"], 5000, delta=450)
                        self.assertAlmostEqual(found["acceleration"]["254"]["ticks_s2"], 25400, delta=7620)
                    else:
                        self.assertGreater(found["acceleration"]["50"]["at_least_ticks_s2"] or math.inf, 50000)
                if expected == "vc":
                    self.assertAlmostEqual(values._measured(said, 50), 5000, delta=150)
                    self.assertAlmostEqual(values._measured(said, 254), 25400, delta=2540)

    def cases_of(self, joint):
        return [c for c in x1.CASES if next(p.joint for p in x1.moves.PLACES if p.name == c.split(":")[1]) == joint - 1]

    def test_the_other_shapes_at_the_joint_gravity_pulls_and_one_it_does_not(self):
        for shape in set(SHAPES) - {"plans its goals", "heavy, plans nothing"}:
            for joint in (2, 5):
                with self.subTest(shape=shape, joint=joint):
                    # stiff gears leave fewer even ramps: that joint is told apart only with every image
                    said, _args, _verdict = self.x1(shape, x1.IMAGES if "sagging" in shape and joint == 2 else (50, 254), self.cases_of(joint))
                    self.assertEqual(said["joints"][str(joint)]["says"], "none" if "nothing" in shape else "vc", said["joints"][str(joint)])
                    self.assertEqual(said["planner"], "can not tell", "one joint is not the arm")

    def test_the_register_that_caps_it(self):
        """Register 85 at 100: the image 254 plans with 10 000, and the trial that raises it says so."""
        capped = {"registers": {85: 100}}
        said, args, _verdict = self.x1(capped, (50, 254), self.cases_of(5), maximum_acceleration=100)
        five = said["joints"]["5"]
        self.assertEqual(five["says"], "vc, capped by 85")
        self.assertAlmostEqual(five["acceleration"]["254"]["ticks_s2"], 10000, delta=1000)
        said, _args, _verdict = self.x1({}, (254,), self.cases_of(5), args=args, trial="acc85", counts=True)
        self.assertGreater(said["joints"]["5"]["acceleration"]["254 trial"]["ticks_s2"], 20000)

    def test_what_is_neither_planner_is_not_named(self):
        for name, shape in (("it plans with half the vendor's unit", {"acceleration_share": 0.5}), ("it starts anew at every goal", {"planner": "restart"})):
            with self.subTest(servo=name):
                said, _args, _verdict = self.x1(shape, (50, 254), self.cases_of(5), sound=False)
                self.assertEqual(said["joints"]["5"]["says"] if "half" in name else said["planner"], "can not tell", said["joints"]["5"])

    def test_too_little_data_is_no_answer(self):
        said, args, _verdict = self.x1({}, (50, 254), self.cases_of(5))
        docs = records.of(records.load(args.records_dir), "X1", args.arm_serial)
        self.assertEqual(x1.judge(docs[:1])["joints"]["5"]["says"], "can not tell", "one image")
        thin = copy.deepcopy(docs)
        for doc in thin:
            for case in doc["summary"]["cases"].values():
                case["steady"] = case.get("steady", [])[:2]
        self.assertEqual(x1.judge(thin)["joints"]["5"]["why"], "too few steady ramps")
        noisy = copy.deepcopy(docs)
        for k, doc in enumerate(noisy):
            for case in doc["summary"]["cases"].values():
                for i, ramp in enumerate(case.get("steady", ())):
                    ramp["e"] += (-1) ** (i // 2 + k) * 0.12 * abs(ramp["v"])
        self.assertEqual(x1.judge(noisy)["joints"]["5"]["says"], "can not tell", "data that fit neither")


class Loop(ArmCase):
    def x2(self, shape, joints, planner="vc", trial=None, **kw):
        args = self.args(trial=trial, cases=[c for c in x2.CASES if int(c.split(":")[1]) in joints])
        self.dump(args)
        said = {"planner": planner, "maximum_acceleration_register": 254, "bounded_by_register": 41}
        with mock.patch.object(x1, "judge_records", lambda _args: said):
            verdict, doc, _said = self.on_image(x2, v1(shape, present=lying()), 254, args=args, **kw)
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"], args

    def test_the_planted_loop_is_found(self):
        """What a loop trails a ramp by, to 6 ms; how much of the design's sag the arm has, to 0.15; an unseen swing to half the bar."""
        for shape, joints, planner in (("plans its goals", (3, 5), "vc"), ("heavy, plans nothing", (2,), "none"), ("sagging, stiff gears", (3,), "vc"),
                                       ("slow", (2,), "vc")):
            with self.subTest(shape=shape):
                verdict, summary, args = self.x2(shape, joints, planner)
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []), "some joints are not all")
                truth = loops_of(shape)
                for joint in map(str, joints):
                    found, right = summary["loops"][joint], truth[joint]
                    self.assertAlmostEqual(found["lag_ms"], 2000 * right["zeta"] * (1 - right["kappa"]) / right["wn"], delta=6.0, msg=found)
                    self.assertLess(found["validation_rms_ticks"], x2.BAR_RMS_TICKS / 2)
                    if joint in "23":
                        self.assertAlmostEqual(found["sag_share"], SHAPES[shape].get("sag", 1.0), delta=0.15, msg=found)
                    if shape == "slow":
                        self.assertAlmostEqual(found["loop"]["am_rad_s2"], right["am_rad_s2"], delta=0.25 * right["am_rad_s2"])
                        self.assertTrue(found["identified"]["am_rad_s2"], "a motor at its limit is seen")
                    self.assertFalse(found["identified"]["vm_rad_s"], "no motion here reaches the top speed, and it says so")
                left = x2.cases_left(records.load(args.records_dir), args.arm_serial)
                self.assertEqual({c.split(":")[1] for c in left}, set("123456") - set(map(str, joints)), "a joint without a loop is left")

    def test_what_it_returns_goes_into_the_simulator(self):
        _verdict, summary, _args = self.x2("plans its goals", (5,))
        loop = summary["simulator"]["5"]
        self.assertEqual(set(loop), set(fs.INNER_LOOPS["nominal"]))
        self.assertTrue(all(isinstance(v, float) for v in loop.values()))

    def test_a_servo_no_loop_explains_fails(self):
        """Gears that stick and let go, 25 ticks wide."""
        verdict, summary, _args = self.x2({"by": {5: {"stick": 90000.0, "slide": 20000.0}}}, (5,))
        self.assertEqual(verdict, "fail")
        self.assertIn("joint 5", " ".join(summary["failures"]))

    def test_a_joint_three_times_as_slow_is_in_the_numbers(self):
        """No bar of X2 names it: its loop is found as it is, and the value drawn from the lag of the slowest joint moves."""
        _verdict, summary, _args = self.x2({"by": {5: {"wn": 11.0, "damping": 14.0}}}, (5,))
        self.assertAlmostEqual(summary["loops"]["5"]["lag_ms"], 2000 * 14.0 / 2 / 11.0 * 0.85 / 11.0, delta=12)
        self.assertGreater(summary["loops"]["5"]["lag_ms"], 1000 * hat_bars.LOOP_LAG_S)

    def test_the_trial_has_no_bar_and_never_becomes_the_arms_loop(self):
        """LeRobot's gain: half as stiff, and more than its bar would allow."""
        _verdict, summary, args = self.x2({"registers": {21: 16}}, (5,), trial="p16")
        self.assertGreater(summary["loops"]["5"]["lag_ms"], 45.0)
        with mock.patch("lib.trial.counts", lambda *_a: True):
            docs = records.load(args.records_dir)
        self.assertEqual((set(x2.loops_of(docs, args.arm_serial)), set(x2.loops_of(docs, args.arm_serial, "p16"))), (set(), {"5"}))


class Model(unittest.TestCase):
    """``lib/servo_model.py`` is the research's servo, in the simulator's words."""

    def test_the_constants_are_the_simulators(self):
        self.assertEqual((servo_model.NOMINAL, servo_model.SO100), (fs.INNER_LOOPS["nominal"], fs.INNER_LOOPS["so100"]))
        for heavy, plain in ((servo_model.HEAVY, servo_model.NOMINAL), (servo_model.SO100_HEAVY, servo_model.SO100)):
            self.assertAlmostEqual(heavy["wn"], plain["wn"] * fs.HEAVY["wn_scale"])
            self.assertAlmostEqual(heavy["zeta"], plain["zeta"] * fs.HEAVY["zeta_scale"])
            self.assertEqual(heavy["am_rad_s2"], fs.HEAVY["am_rad_s2"])

    def test_the_researchs_stop_table(self):
        """RESEARCH's distances (mrad) after a stop from 1, 2 and 4 rad/s after a second of running, to a twentieth."""
        for planner, acceleration, table in (("vc", 25400.0, (40, 106, 313)), ("vc", 5000.0, (92, 315, 1170)), ("none", 25400.0, (31, 60, 121))):
            for speed, mrad in zip((1.0, 2.0, 4.0), table):
                step = speed / servo_model.TICK_RAD / 100
                goals = [round(2048 + step * min(k, 99)) for k in range(250)]
                with mock.patch.object(servo_model, "WRITE_STEPS", 0):
                    way, _back = servo_model.travel_after(goals, 2048, 100, acceleration, planner, servo_model.NOMINAL)
                self.assertAlmostEqual(way * servo_model.TICK_RAD * 1000, mrad, delta=0.05 * mrad + 1, msg=(planner, acceleration, speed))


if __name__ == "__main__":
    unittest.main()
