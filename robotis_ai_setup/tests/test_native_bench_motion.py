# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The motion gates X4, X5, X6, X8, X9, X10 and VR11, whole, against the soft board and arms of seven shapes
(``native_bench_arms.py``): a sound arm is never called broken, a broken board or arm is found by the program meant to find it."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import SHAPES, ArmCase, S, lying, v1  # noqa: E402

import proposed_values as values  # noqa: E402
import vr11_joint4 as vr11  # noqa: E402
import x1_planner as x1  # noqa: E402
import x10_dead_zone as x10  # noqa: E402
import x4_jumps as x4  # noqa: E402
import x5_stops as x5  # noqa: E402
import x6_stall_at_speed as x6  # noqa: E402
import x8_noise_heat as x8  # noqa: E402
import x9_cycle_time as x9  # noqa: E402
from lib import bench_arm  # noqa: E402

SPEC = "generated/bp_arm_spec.h"
# Beyond an owner's bar, and no worse than the research's own slow servos: a question about the bar, so „no_bar".
SLOW_ONES = {"slow", "heavy", "heavy, plans nothing"}


def planner_of(shape):
    return {"planner": "none" if "nothing" in shape else "vc", "maximum_acceleration_register": 254, "bounded_by_register": 41, "why": "",
            "images": [], "joints": {}, "missing_images": []}


class Gates(ArmCase):
    def gate(self, program, shape="plans its goals", acceleration=254, tracker=False, core=None, answer=None, present=lying(), run=None, broken=False, **extra):
        """The program's (verdict, summary) on an arm of ``shape``, X1's and X2's answers given; ``broken``: it broke after X2."""
        args = self.args(trial=None, **extra)
        self.dump(args)
        self.loops(args, "plans its goals" if broken else shape)
        name = shape if isinstance(shape, str) else "plans its goals"
        with mock.patch.object(x1, "judge_records", lambda _args: planner_of(name)):
            verdict, doc, said = self.on_image(program, v1(shape, present=present), acceleration, tracker, core, args=args, run=run,
                                               answer=answer or (lambda prompt: "n" if "y/n" in prompt else ""))
        self.assertNotEqual(verdict, "stopped", doc)
        self.doc = doc
        return verdict, doc["summary"]

    def found_by(self, program, says, **kw):
        verdict, summary = self.gate(program, broken=True, **kw)
        self.assertEqual(verdict, "fail", summary["failures"])
        self.assertIn(says, " ".join(summary["failures"]))
        return summary


class SoundArms(Gates):
    def every_shape(self, program, every, tracker=False, **extra):
        for shape in SHAPES:
            with self.subTest(shape=shape, tracker=tracker):
                verdict, summary = self.gate(program, shape, tracker=tracker, **extra)
                self.assertEqual(summary["failures"], [])
                self.assertEqual(set(summary["not_run"]) - {"a bar to decide"}, set(every) - set(extra["cases"]))
                if shape not in SLOW_ONES and not tracker:
                    self.assertEqual(summary["beyond_the_bar"], [])
                self.assertEqual(set(summary["cases"]), set(extra["cases"]))

    def test_x5_stops(self):
        for tracker in (False, True):
            self.every_shape(x5, x5.CASES, tracker, cases=["2:3", "3:3", "5:2"])

    def test_x4_jumps(self):
        for tracker in (False, True):
            self.every_shape(x4, x4.CASES, tracker, cases=["first-row:2", "blend:5", "far:3"])

    def test_x6_the_stream_ends_at_full_speed(self):
        for tracker in (False, True):
            self.every_shape(x6, x6.CASES, tracker, cases=["relay-stall", "inference-loss"])

    def test_a_whole_run_passes(self):
        """Every case, on the arm the design assumes."""
        for program, tracker in ((x5, False), (x5, True), (x4, False), (x6, False), (x6, True)):
            with self.subTest(gate=program.GATE, tracker=tracker):
                verdict, summary = self.gate(program, tracker=tracker, cases=list(program.CASES))
                self.assertEqual((verdict, summary["failures"], summary["not_run"]), ("pass", [], {}))

    def test_the_trackers_own_overshoot_is_a_question_about_the_bar(self):
        """A jump of 0.1 to 0.15 rad through the tracker ends 11 to 15 ticks past its rest on a sound arm; the bar says 10."""
        verdict, summary = self.gate(x4, tracker=True, cases=["blend:5", "after-hold:5"])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertEqual(len(summary["beyond_the_bar"]), 2)

    def test_x4_tells_a_speed_limit_from_a_short_way(self):
        """A weak supply's top speed (2 450 ticks/s planted) is found to 5 %; a sound joint comes to the cap; a heavy one is still speeding up."""
        for shape, joint, speed, limit in (("weak supply", "1", 2450, True), ("plans its goals", "1", 2840, True), ("slow", "3", None, False)):
            with self.subTest(shape=shape):
                _verdict, summary = self.gate(x4, shape, cases=[f"far:{joint}"])
                numbers = summary["cases"][f"far:{joint}"]
                self.assertEqual(numbers["cycles_at_top_speed"] >= values.HELD_CYCLES, limit, numbers)
                if speed is not None:
                    self.assertAlmostEqual(numbers["top_speed_ticks_s"], speed, delta=0.05 * speed)

    def test_x9_the_cycle(self):
        for tracker in (False, True):
            verdict, summary = self.gate(x9, tracker=tracker, cases=list(x9.CASES))
            self.assertEqual((verdict, summary["failures"], summary["not_run"]), ("pass", [], {}))
            self.assertTrue(all(0 < n["max_cycle_us"] <= 3000 for n in summary["cases"].values()))

    def test_x10_finds_the_planted_dead_zone(self):
        """To a third of a tick, and what the friction may add to it. A step back has to cross it twice: three ticks already with the factory's one."""
        for shape, dead_zone, friction, back in (("plans its goals", 1, 900, 3), ("slow", 1, 900, 2), ("sagging, stiff gears", 3, 2200, None)):
            with self.subTest(shape=shape):
                verdict, summary = self.gate(x10, shape, cases=["5"])
                numbers = summary["cases"]["5"]
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                stiff = SHAPES[shape].get("wn", 52.0) ** 2
                self.assertTrue(dead_zone - 0.3 <= numbers["dead_zone_ticks"] <= dead_zone + friction / stiff + 0.3, numbers)
                self.assertEqual((numbers["smallest_step_onward_ticks"], numbers["smallest_step_back_ticks"]), (1, back), numbers)

    def test_vr11_the_wrist_at_both_ends(self):
        for shape in ("plans its goals", "slow", "sagging, stiff gears"):
            with self.subTest(shape=shape):
                verdict, summary = self.gate(vr11, shape, acceleration=50, answer=lambda p: "n" if "y/n" in p else "4,2 mm" if "gap" in p else "")
                self.assertEqual((verdict, summary["failures"], summary["not_run"]), ("pass", [], {}))
                self.assertEqual(summary["cases"]["plus"]["gap_mm"], 4.2)

    def half_hour(self, acceleration, room, levels, shape="plans its goals", args=None, minutes=1.0, **kw):
        batches = [[]] * 2 + [[(0.0, f"{level}")] for level in levels]
        args = args or self.args(trial=None, minutes=minutes)
        if not any(n.startswith("B9") for n in os.listdir(args.records_dir)):
            self.dump(args)
        verdict, doc, _said = self.on_image(x8, v1(shape, present=lying()), acceleration, args=args, run={"lines": bench_arm.ScriptedLines(batches)},
                                            answer=lambda p: str(room) if "dB(A)" in p else "", **kw)
        return verdict, doc["summary"], args

    def test_x8_louder_than_50_is_found_and_as_loud_is_not(self):
        verdict, summary, args = self.half_hour(50, 32, ["48,5", "49 dB", "49"])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []), "50 alone is only the measure for 254")
        for levels, expected in (((50, 50.5, 51), "pass"), ((53, 54, 54), "fail")):
            with self.subTest(levels=levels):
                verdict, summary, _args = self.half_hour(254, 32, levels, args=args)
                self.assertEqual(verdict, expected, summary["failures"])
        verdict, summary, _args = self.half_hour(254, 47, (49, 49, 49), args=args)
        self.assertEqual(verdict, "no_bar", "the room hides the arm")
        verdict, summary, _args = self.half_hour(254, 32, (), args=args)
        self.assertEqual((verdict, list(summary["not_run"])[0]), ("no_bar", "motion"), "nobody typed a level")


class BrokenOnes(Gates):
    """Each fault on the board or in the arm, and the gate it is found by."""

    def test_the_boards_faults(self):
        faults = {
            "the tracker lets a jump through": (x4, [(SPEC, "#define BP_TRACKER_AQ_INIT {216, 608, 339, 404, 475, 384}",
                                                      "#define BP_TRACKER_AQ_INIT {2160, 6080, 3390, 4040, 4750, 3840}"),
                                                     (SPEC, "#define BP_TRACKER_JQ_INIT {88, 203, 113, 179, 263, 154}",
                                                      "#define BP_TRACKER_JQ_INIT {880, 2030, 1130, 1790, 2630, 1540}")],
                                                "peak acceleration", dict(cases=["first-row:1"], tracker=True)),
            "a stop does not stop at once": (x5, [("kernel.c", "        if (c->kind == BP_STOP_KIND_PATH_DECEL) path_decel(k);\n",
                                                   "        if (c->kind != 99) path_decel(k);\n")],
                                             "beside those its own rule gives", dict(cases=["5:3"])),
            "the tracker brakes at a quarter": (x5, [(SPEC, "#define BP_TRACKER_STOP_AQ 650", "#define BP_TRACKER_STOP_AQ 160"),
                                                     (SPEC, "#define BP_TRACKER_STOP_JQ 512", "#define BP_TRACKER_STOP_JQ 128")],
                                                "beside those its own rule gives", dict(cases=["5:2"], tracker=True)),
            "a lost stream runs on for 200 ms": (x6, [(SPEC, "#define BP_H_TELE_US 30000", "#define BP_H_TELE_US 200000")], "went on for",
                                                 dict(cases=["teleop-loss"], tracker=True)),
        }
        cores = self.broken_cores([fault for _p, fault, _s, _kw in faults.values()], variant=S.BENCH)
        for (name, (program, _fault, says, kw)), core in zip(faults.items(), cores):
            with self.subTest(fault=name):
                self.found_by(program, says, core=core, **kw)

    def test_a_servo_that_forgets_its_limit(self):
        """One servo of six plans nothing while X1 found a planner: its jump is a knock."""
        self.found_by(x4, "peak", shape={"by": {5: {"planner": "none"}}}, cases=["first-row:5"])

    def test_a_joint_whose_motor_cannot_brake(self):
        self.found_by(x5, "joint 5 went on for", shape={"by": {5: {"am": 3000.0}}}, cases=["5:3"])

    def test_a_knock_the_operator_heard(self):
        self.found_by(x4, "knock", cases=["blend:5"], answer=lambda p: "y" if "knock" in p else "")

    def test_slow_servos_fill_the_cycle(self):
        with mock.patch.object(x9.hil, "BAR_CYCLE_US", 1500):
            self.found_by(x9, "cycle", cases=["path"])

    def test_a_joint_that_sticks(self):
        summary = self.found_by(x10, "not even a step", shape={"stick": 30000.0, "slide": 9000.0}, cases=["5"])
        self.assertTrue(summary["cases"]["5"]["small_signals_lost"])

    def test_a_wrist_that_strikes_its_neighbour(self):
        limit = vr11.moves.convert.waypoint_ticks(vr11.moves.at(vr11.PLACE, 1.70))[3]
        self.found_by(vr11, "joint 4", shape={"by": {4: {"stop": limit}}}, acceleration=50)
        self.found_by(vr11, "something touches", acceleration=50, answer=lambda p: "y" if "touch" in p else "")
        verdict, summary = self.gate(vr11, acceleration=50, answer=lambda _p: "")
        self.assertEqual((verdict, summary["failures"], set(summary["not_run"])), ("no_bar", [], set(vr11.CASES)), "no answer is no pass")

    def test_a_servo_that_gets_hot(self):
        bus = v1(present=lying())
        bus.servo(2).temperature_c = 66
        args = self.args(trial=None, minutes=0.5)
        self.dump(args)
        verdict, doc, _said = self.on_image(x8, bus, 254, args=args, run={"lines": bench_arm.ScriptedLines()}, answer=lambda p: "30" if "dB" in p else "")
        self.assertEqual(verdict, "fail")
        self.assertIn("servo 2 is at 66 °C", " ".join(doc["summary"]["failures"]))


if __name__ == "__main__":
    unittest.main()
