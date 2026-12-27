# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The motion gates X4, X5, X6, X8, X9, X10 and VR11, whole, against the soft board and arms of seven shapes
(``native_bench_arms.py``): a sound arm is never called broken, a broken board or arm is found by the program meant to find it."""

from __future__ import annotations

import itertools
import json
import math
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import SHAPES, ArmCase, S, Typed, lying, v1  # noqa: E402

import proposed_values as values  # noqa: E402
import vr11_joint4 as vr11  # noqa: E402
import x1_planner as x1  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
import x10_dead_zone as x10  # noqa: E402
import x4_jumps as x4  # noqa: E402
import x5_stops as x5  # noqa: E402
import x6_stall_at_speed as x6  # noqa: E402
import x8_noise_heat as x8  # noqa: E402
import x9_cycle_time as x9  # noqa: E402
from lib import announce, hat_arm, moves, stops  # noqa: E402
from lib.hat_arm import convert, spec  # noqa: E402

SPEC = "generated/bp_arm_spec.h"
# Arms whose motor is weaker than the stop or the jump they are asked for: they swing, and the bars say so. That is the gates' answer
# (without the tracker E0 fails, and the tracker goes on: owner MD6), and no other bar fails with it.
WEAK_ONES = {"slow", "heavy", "heavy, plans nothing"}
SWINGS = re.compile(r"joint \d swung back by \d+ ticks, 10 is the most|it passed its rest by \d+ ticks, 10 is the most|a joint swung back by")
YOURS = {"the most centimetres"}         # not decided yet: x5_stops.STOP_MOST_CM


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
    def every_shape(self, program, every, tracker=False, also=lambda _summary, _where: None, **extra):
        for shape in SHAPES:
            with self.subTest(shape=shape, tracker=tracker):
                verdict, summary = self.gate(program, shape, tracker=tracker, **extra)
                swings = [f for f in summary["failures"] if SWINGS.search(f)]
                self.assertEqual([f for f in summary["failures"] if f not in swings], [])
                if swings:
                    self.assertIn(shape, WEAK_ONES, swings)
                self.assertEqual(set(summary["not_run"]) - YOURS, set(every) - set(extra["cases"]))
                self.assertEqual(set(summary["cases"]), set(extra["cases"]))
                also(summary, shape)

    def test_x5_stops(self):
        """What this arm's own servo needs is what it takes, to a tenth: where gravity turns over in the stop too (joint 2 at 2 rad/s, which
        the first version of the bar called broken on a sagging arm)."""
        def near(summary, where):
            for case, n in summary["cases"].items():
                self.assertAlmostEqual(n["went_on_ticks"], n["own_servo_ticks"], delta=max(6, 0.1 * n["own_servo_ticks"]), msg=(where, case))
        for tracker in (False, True):
            self.every_shape(x5, x5.CASES, tracker, near, cases=["2:2", "2:3", "3:3", "5:2"])

    def test_x4_jumps(self):
        for tracker in (False, True):
            self.every_shape(x4, x4.CASES, tracker, cases=["first-row:2", "blend:5", "far:3"])

    def test_x6_the_stream_ends_at_full_speed(self):
        for tracker in (False, True):
            self.every_shape(x6, x6.CASES, tracker, cases=["relay-stall", "inference-loss"])

    def test_a_whole_run_passes(self):
        """Every case, on the arm the design assumes."""
        for program, tracker in ((x5, False), (x5, True), (x4, False), (x4, True), (x6, False), (x6, True)):
            with self.subTest(gate=program.GATE, tracker=tracker):
                verdict, summary = self.gate(program, tracker=tracker, cases=list(program.CASES))
                yours = YOURS if program is x5 else set()
                self.assertEqual((verdict, summary["failures"], set(summary["not_run"])), ("no_bar" if yours else "pass", [], yours))

    def test_a_stream_that_runs_out_makes_no_overshoot_of_its_own(self):
        """The tracker's goal alone, without any servo: it ends a tick past the stream's end, never 17 as after a stream that stopped dead."""
        for kind in x4.KINDS:
            for name in ("1", "3", "5"):
                place = x4.PLACES[name]
                rows, (_at, way, _speed) = x4.rows_of(kind, place, 0.05)
                held = convert.waypoint_ticks(moves.at(place, place.lo + 0.1))
                times = [k * 10_000 for k in range(int((rows[-1][0] + 0.4) * 100))]
                direct, tracked = ([g[place.joint] for g in stops.reference_goals(x4.G.MODE_SETPOINT, held, [(t * 1e6, r) for t, r in rows], times, on)]
                                   for on in (False, True))
                side = 1 if way * spec.JOINT_SIGNS[place.joint] > 0 else -1
                with self.subTest(kind=kind, joint=name):
                    self.assertLessEqual(max((goal - direct[-1]) * side for goal in tracked), 3)
                    self.assertEqual(tracked[-1], direct[-1])
                    steps = [abs(b - a) for a, b in zip(direct, direct[1:])]
                    self.assertLessEqual(max(steps[-60:]), 2, "it is let run out")

    def test_how_far_the_claw_ran_on_is_said_and_not_judged(self):
        """In degrees and centimetres, beside what was computed; measured here a second time, on the simulated servos and with the arm's
        geometry, by nobody but this test."""
        real, seen = x5.held_stop, {}

        def kept(arm, place, speed):
            states, stop, right, joint = real(arm, place, speed)
            at = [announce.fingertip([convert.tick_to_rad(t, spec.JOINT_SIGNS[j]) for j, t in enumerate(states[k]["pos"])]) for k in range(stop, len(states))]
            seen[f"{place.name}:{speed:.0f}"] = 100 * max(math.dist(at[0], b) for b in at)    # its way added up would count the encoder's flicker
            return states, stop, right, joint
        with mock.patch.object(x5, "held_stop", kept):
            verdict, summary = self.gate(x5, cases=["1:3", "2:3", "3:1", "5:3", "6:3"])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        cases = summary["cases"]
        for case in ("1:3", "2:3", "3:1"):
            self.assertGreater(cases[case]["claw_ran_on_cm"], 0.5)
            self.assertLess(cases[case]["claw_ran_on_cm"], cases[case]["computed_today_cm"][1])
            self.assertAlmostEqual(cases[case]["computed_cm"][0] / cases[case]["claw_from_the_axis_cm"], (7.0 if case[-1] == "3" else 1.5) / 34, delta=0.02)
        self.assertLess(cases["5:3"]["claw_ran_on_cm"], 0.5, "the claw's tip lies on the axis of the roll")
        self.assertIsNone(cases["6:3"]["claw_ran_on_cm"])
        said = "\n".join(self.said)
        self.assertIn("HOW FAR DID THE CLAW RUN ON AFTER A STOP AT FULL SPEED?", said)
        self.assertRegex(said, r"joint 1, stopped from 3 rad/s: the claw ran on for \d+ cm \(\d+ degrees; it was 3[56] cm from the joint's axis\)\. Computed before: about 7 cm, up "
                               r"to 17 for a slow but sound servo; with today's setting 24 to 3[34]\.")
        self.assertIn("The numbers you know, 7 cm, up to 17, and 23 to 32 with today's setting, were for a claw 34 cm from the axis", said)
        self.assertRegex(said, r"joint 5 only turns the claw on the spot \(1[23] degrees on\)")       # 12.6 where the bench image reads longer
        self.assertIn("it is yours to decide (D-20261224-stop-distance-after-the-bench)", said)
        self.assertIn("Until then the new app cannot be released", said)
        self.assertIn("the owner decides", summary["not_run"]["the most centimetres"])
        for case, cm in seen.items():
            self.assertAlmostEqual(cases[case]["claw_ran_on_cm"] or 0.0, cm if case != "6:3" else 0.0, delta=0.5 + 0.1 * cm)

    def test_once_he_has_decided_the_number_is_a_bar(self):
        with mock.patch.object(x5, "STOP_MOST_CM", 30.0):
            verdict, summary = self.gate(x5, cases=list(x5.CASES))
            self.assertEqual((verdict, summary["not_run"]), ("pass", {}))
            self.assertNotIn("yours to decide", "\n".join(self.said))
        with mock.patch.object(x5, "STOP_MOST_CM", 2.0):
            verdict, summary = self.gate(x5, cases=["1:3"])
            self.assertEqual(verdict, "fail")
            self.assertIn(", 2.0 is the most (D-20261224", " ".join(summary["failures"]))

    def test_a_joint_x2_could_not_explain_is_recorded_and_not_judged(self):
        """The others are judged all the same."""
        args = self.args(trial=None, cases=["2:3", "5:3"])
        self.dump(args)
        self.loops(args, "plans its goals")
        real = x2.explained
        with mock.patch.object(x1, "judge_records", lambda _args: planner_of("")), \
                mock.patch.object(x2, "fits_of", lambda docs, arm, trial=None, was=x2.fits_of: {
                    j: (dict(f, validation_rms_ticks=8.6 if j == "2" else 1.0), a) for j, (f, a) in was(docs, arm, trial).items()}):
            verdict, doc, said = self.on_image(x5, v1(present=lying()), 254, args=args)
        self.assertTrue(real({"validation_rms_ticks": 8.0}))
        summary = doc["summary"]
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("joint 2's distance", summary["not_run"])
        self.assertNotIn("joint 5's distance", summary["not_run"])
        self.assertEqual([summary["cases"][c]["own_servo_ticks"] is None for c in ("2:3", "5:3")], [True, False])
        self.assertIsNotNone(summary["cases"]["2:3"]["claw_ran_on_cm"], "how far it went is measured")
        self.assertTrue(any("no answer for joint 2" in s for s in said))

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

    def test_x9_counts_only_tenths_of_a_second_without_a_lost_reply(self):
        """A lost or a broken reply costs a timeout the bar is not about (the owner's word); the same cycle with every reply counts, and an
        arm that loses replies half of the time says nothing about the cycle."""
        quick = {"max_cycle_us": 2100, "cycle_overruns": 0, "bus_missed": 0, "bus_corrupt": 0}
        for lost in ({"bus_missed": 1}, {"bus_corrupt": 1}):
            numbers, failures = x9.hil.judge_cycles([quick] * 9 + [dict(quick, max_cycle_us=4200, **lost)])
            self.assertEqual((numbers["max_cycle_us"], numbers["with_lost_replies_us"], failures), (2100, 4200, []))
            self.assertIn("without a lost reply", " ".join(x9.hil.judge_cycles([quick] * 4 + [dict(quick, **lost)] * 6)[1]))
        self.assertIn("a cycle took 4.2 ms", " ".join(x9.hil.judge_cycles([quick] * 9 + [dict(quick, max_cycle_us=4200)])[1]))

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

    def test_vr11_what_touches_is_not_looked_at_twice(self):
        with mock.patch.object(hat_arm.HatArm, "held_up", lambda *_a, **_kw: "it stood still"):
            verdict, summary = self.gate(vr11, acceleration=50, answer=lambda p: "y" if "y/n" in p else "0" if "gap" in p else "")
        self.assertEqual((verdict, len(summary["held_up"]["plus"])), ("fail", 1))
        self.assertIn("plus: something touches at +110 degrees", summary["failures"])

    def test_vr11_nobody_goes_near_before_the_arm_stands(self):
        asked = []
        with mock.patch.object(moves, "comes_to_rest", side_effect=hat_arm.NotDone("the arm does not come to rest: nobody goes near it")):
            verdict, summary = self.gate(vr11, acceleration=50, answer=lambda p: asked.append(p) or ("n" if "y/n" in p else ""))
        self.assertNotEqual(verdict, "pass")
        self.assertIn("does not come to rest", json.dumps(summary))
        self.assertFalse([p for p in asked if "Does anything touch" in p])

    def half_hour(self, acceleration, room, levels, shape="plans its goals", args=None, minutes=1.0, **kw):
        batches = [[]] * 2 + [[(0.0, f"{level}")] for level in levels]
        args = args or self.args(trial=None, minutes=minutes)
        if not any(n.startswith("B9") for n in os.listdir(args.records_dir)):
            self.dump(args)
        verdict, doc, _said = self.on_image(x8, v1(shape, present=lying()), acceleration, args=args, run={"lines": Typed(batches)},
                                            answer=lambda p: str(room) if "type its level" in p else "", **kw)
        return verdict, doc["summary"], args

    def test_half_an_hour_is_not_run_again_for_one_round(self):
        """X8: it was as loud and as warm; only how the joints followed is not judged in it. When it happens all the time, nothing is."""
        def held(rounds):
            calls = itertools.count(1)
            return lambda _arm, since=0, found=(): "it stood still" if since == 0 and next(calls) in rounds else None
        for rounds, most, left in (((2,), 0.2, []), ((2, 3), 0.2, ["motion"])):
            with self.subTest(rounds=rounds), mock.patch.object(x8, "HELD_UP_MOST", most), mock.patch.object(hat_arm, "TRIES", 1), \
                    mock.patch.object(hat_arm.HatArm, "held_up", held(rounds)), mock.patch.object(x8.hat_bars, "follow_failures", lambda *_a: ({}, [])):
                verdict, summary, _args = self.half_hour(50, 32, ["48", "49", "49"])
                self.assertEqual((verdict, summary["failures"], summary["not_measured"]), ("no_bar", [], left))
                if not left:
                    self.assertEqual(summary["cases"]["motion"]["rounds_held_up"], 1)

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
        self.found_by(vr11, "something touches", acceleration=50, answer=lambda p: "y" if "Does anything touch" in p else "")
        said = iter([" ", " ", "n"] * 2)
        verdict, summary = self.gate(vr11, acceleration=50, answer=lambda p: next(said) if "Does anything touch" in p else "")
        self.assertEqual((verdict, summary["failures"], next(said, None)), ("pass", [], None), "an Enter is no answer: it was asked until there was one")

    def test_a_servo_that_gets_hot(self):
        bus = v1(present=lying())
        bus.servo(2).temperature_c = 66
        args = self.args(trial=None, minutes=0.5)
        self.dump(args)
        verdict, doc, _said = self.on_image(x8, bus, 254, args=args, run={"lines": Typed()}, answer=lambda p: "30" if "type its level" in p else "")
        self.assertEqual(verdict, "fail")
        self.assertIn("servo 2 is at 66 °C", " ".join(doc["summary"]["failures"]))


if __name__ == "__main__":
    unittest.main()
