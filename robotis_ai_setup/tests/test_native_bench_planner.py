# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X1 (does the servo plan), whole, on arms whose servos are not the ones the program computes with
(``native_bench_arms.ShapedServo`` has friction, a motor lag, stiff gears and a flickering encoder): both planners are told apart, their
accelerations found within a stated error, and what the data do not carry is „can not tell". X2: ``test_native_bench_loop.py``."""

from __future__ import annotations

import contextlib
import copy
import math
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import SHAPES, ArmCase, lying, v1  # noqa: E402

import proposed_values as values  # noqa: E402
import x1_planner as x1  # noqa: E402
from lib import records  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
