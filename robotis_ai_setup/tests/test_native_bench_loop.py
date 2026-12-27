# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X2 (the servo's loop), whole, on arms whose servos are not the ones the program computes with
(``native_bench_arms.ShapedServo`` has friction, a motor lag, stiff gears and a flickering encoder; ``lib/servo_model.py`` has
none): what is planted is found within a stated error."""

from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import SHAPES, ArmCase, loops_of, lying, v1  # noqa: E402

import x1_planner as x1  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import hat_arm, hat_bars, records, servo_model  # noqa: E402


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
                    self.assertAlmostEqual(found["lag_ms"], 1000 * servo_model.trails_s(right, planner), delta=6.0, msg=found)
                    self.assertLess(found["validation_rms_ticks"], x2.BAR_RMS_TICKS / 2)
                    if joint in "23":
                        self.assertAlmostEqual(found["sag_share"], SHAPES[shape].get("sag", 1.0), delta=0.15, msg=found)
                    if shape == "slow":
                        self.assertAlmostEqual(found["loop"]["am_rad_s2"], right["am_rad_s2"], delta=0.25 * right["am_rad_s2"])
                        self.assertTrue(found["identified"]["am_rad_s2"], "a motor at its limit is seen")
                    self.assertFalse(found["identified"]["vm_rad_s"], "no motion here reaches the top speed, and it says so")
                left = x2.cases_left(records.load(args.records_dir), args.arm_serial)
                self.assertEqual({c.split(":")[1] for c in left}, set("123456") - set(map(str, joints)), "a joint without a loop is left")

    def test_what_a_held_up_try_showed_is_not_fitted(self):
        """A joint is fitted from its three poses. One that was not measured in three tries leaves the joint without a fit, however many tracks its tries left; and one that was
        measured in the second try is fitted from that one alone."""
        given = []

        def evaluate(tracks_of, *_a):
            given.append({joint: len(tracks) for joint, tracks in tracks_of.items()})
            return {}, {}
        of_joint_5 = [c for c in x2.CASES if c.endswith(":5")]
        for tries, tracks in ((1, 3 * len(of_joint_5)), (3, 3 * (len(of_joint_5) - 1))):
            left, given[:] = iter(["it stood still"] * tries + [None] * 9), []
            with self.subTest(tries=tries), mock.patch.object(x2, "evaluate", evaluate), mock.patch.object(hat_arm.HatArm, "held_up", lambda *_a, left=left, **_kw: next(left)):
                _verdict, summary, _args = self.x2("plans its goals", (5,))
                self.assertEqual(summary["not_measured"], of_joint_5[:1] if tries == 3 else [])
                self.assertEqual(given, [{4: tracks}])

    def test_what_it_returns_goes_into_the_simulator(self):
        _verdict, summary, _args = self.x2("plans its goals", (5,))
        loop = summary["simulator"]["5"]
        self.assertEqual(set(loop), set(fs.INNER_LOOPS["nominal"]))
        self.assertTrue(all(isinstance(v, float) for v in loop.values()))

    def test_a_joint_its_model_does_not_explain_is_recorded_and_the_measuring_goes_on(self):
        """Gears that stick and let go, 25 ticks wide; and a sound servo the model misses by a hair more than the bar (the SO-100's loop, heavy).
        No pass, no failure, no other joint thrown away, and nothing that would come round again for ever."""
        so100_heavy = {"wn": 27.4, "damping": 2 * 2.343 * 27.4, "kappa": 0.23, "am": 9800.0}
        for shape, joint in (({"by": {5: {"stick": 90000.0, "slide": 20000.0}}}, 5), ({"by": {2: so100_heavy}}, 2)):
            with self.subTest(shape=shape):
                verdict, summary, args = self.x2(shape, (joint, 6))
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                docs = records.load(args.records_dir)
                self.assertEqual({c.split(":")[1] for c in x2.cases_left(docs, args.arm_serial)}, set("123456") - {str(joint), "6"})
                self.assertIn("6", x2.loops_of(docs, args.arm_serial))
                missed = summary["loops"][str(joint)]["validation_rms_ticks"] > x2.BAR_RMS_TICKS
                self.assertTrue(missed or joint == 2, summary["loops"])
                self.assertEqual(f"joint {joint}'s loop" in summary["not_run"], missed)
                self.assertEqual(str(joint) in x2.loops_of(docs, args.arm_serial), not missed)

    def test_how_far_it_hangs_is_measured_and_not_failed(self):
        """3.4 times the tower guard's design, more than the guard counts on: X2 is what measures it, and it says what that means."""
        verdict, summary, _args = self.x2({"sag": 3.4}, (3,))
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertAlmostEqual(summary["loops"]["3"]["sag_share"], 3.4, delta=0.3)
        self.assertTrue(any(hat_bars.TOWER_COUNTS_ON_LESS in n for n in summary["notes"]), summary["notes"][:3])
        self.assertRegex("".join(summary["ill"]), r"^JOINT 3 HANGS LOW: 3\.[2-6]\d* times the tower protection's own drawing, it counts on 2\.6 at most: the tower protection counts on less")

    def test_an_ill_joint_is_said_at_once(self):
        """A shoulder that trails by 184 ms runs on for 39 cm: X2 measured it, and nobody said so until the end of the day."""
        def fit(lag_ms, sag=1.0, rms=1.0):
            return {"lag_ms": lag_ms, "sag_share": sag, "validation_rms_ticks": rms}
        self.assertEqual(x2.ill({"2": fit(149.0), "3": fit(60.0, 2.6), "4": fit(300.0, 4.0, rms=9.0)}), [], "sound, or not explained by the model")
        (said,) = x2.ill({"1": fit(40.0), "2": fit(184.0)})
        self.assertTrue(said.startswith("JOINT 2 IS ILL: it trails its goal by 184 ms, a sound one by 150 at most"), said)
        self.assertIn("tell the build session", said)

    def test_an_arm_with_another_gain_is_not_the_arm_that_ships(self):
        args = self.args(trial=None, cases=list(x2.CASES))
        folder = self.dump(args)
        path = os.path.join(folder, "record.json")
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["summary"]["servos"]["3"]["p_coefficient"] = 16
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        with mock.patch.object(x1, "judge_records", lambda _args: {"planner": "vc", "maximum_acceleration_register": 254}):
            verdict, why, _said = self.on_image(x2, v1(present=lying()), 254, args=args)
        self.assertEqual(verdict, "stopped")
        self.assertIn("other than the 32 the arm ships with: servo 3: 16", why)
        self.assertEqual(self.asked, [], "before anything is asked or moves")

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
