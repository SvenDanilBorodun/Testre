# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B10, the end of the position map, against the soft board (``native_bench_hat.py``)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase, PUT, SimClock  # noqa: E402

import b4_link_loss as b4  # noqa: E402
import b10_seam as b10  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import hat_arm, hat_bars  # noqa: E402


class B10(BenchCase):
    """The operator's hand is the ``answer``: it turns the limp joint to the tick the test says, and back."""

    def hand(self, sb, parks_at=4080, at_its_stop="y"):
        def answer(prompt):
            if "is that its hard stop" in prompt:
                return at_its_stop
            if "+180° stop" in prompt:
                sid = int(prompt.split("joint ")[1][0])
                for other, tick in zip((2, 3), HOME[1:3]):
                    sb.bus.move_by(other, (parks_at if other == sid else tick) - sb.bus.servo(other).present())
            elif "Turn the joint back" in prompt:
                for sid, tick in zip((2, 3), HOME[1:3]):
                    sb.bus.move_by(sid, tick - sb.bus.servo(sid).present())
            return ""
        return answer

    def run_b10(self, sb, cases=b10.CASES, parks_at=4080, at_its_stop="y"):
        verdict, doc, _said = self.bench(b10, sb, self.args(cases=list(cases)), answer=self.hand(sb, parks_at, at_its_stop))
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"]

    def test_the_board_as_it_is_under_either_servo_planner(self):
        for planner in ("vc", "none"):
            with self.subTest(planner=planner):
                sb = self.board(fs.v1_arm(present=HOME, planner=planner))
                verdict, summary = self.run_b10(sb)
                self.assertEqual((verdict, summary["failures"]), ("pass", []))
                cases = summary["cases"]
                self.assertEqual((cases["edge-2"]["detail"], cases["edge-3"]["detail"]), (0b10, 0b100))
                self.assertEqual(cases["clamp"]["farthest_goal_tick"], 3967)
                self.assertGreater(cases[b10.CASES[-1]]["peak_speed_ticks_s"], 2000, "the last run came near the cap")
                self.assertEqual(sb.view()["torque_mask"], 0)

    def test_the_first_tick_the_driver_refuses_and_the_last_it_takes(self):
        verdict, summary = self.run_b10(self.board(fs.v1_arm(present=HOME)), ["edge-2"], parks_at=4056)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertEqual(summary["cases"]["edge-2"]["tick"], 4056)
        verdict, summary = self.run_b10(self.board(fs.v1_arm(present=HOME)), ["edge-3"], parks_at=4055)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []), "a stop before the edge: nothing to judge")
        self.assertEqual({k: summary["cases"]["edge-3"][k] for k in ("tick", "stop_before_the_edge")}, {"tick": 4055, "stop_before_the_edge": True})
        _verdict, summary = self.run_b10(self.board(fs.v1_arm(present=HOME)), ["edge-3"], parks_at=3800, at_its_stop="n")
        self.assertIn("not turned to its stop: it came to tick 3800", summary["not_run"]["edge-3"], "a joint nobody turned far enough says nothing")

    def silent(self, sb, sid, seconds):
        """Its cable is out from now on; after ``seconds`` it is in again."""
        real, end = sb.bus._integrate, sb.bus.clock.now_us + seconds * 1e6             # noqa: SLF001

        def integrate(t_us):
            real(t_us)
            sb.bus.servo(sid).silent = t_us < end
        sb.bus._integrate = integrate                                                  # noqa: SLF001

    def test_a_servo_that_is_not_heard_has_no_position(self):
        """His hand is at the joint and pulls its cable loose. The board goes on telling where the joint stood before, and „it goes no further" was written of that."""
        sb = self.board(fs.v1_arm(present=HOME))
        turns = self.hand(sb, at_its_stop="y")

        def answer(prompt):
            if "+180° stop" in prompt:
                self.silent(sb, 3, 0.5)
            return turns(prompt)
        verdict, doc, _said = self.bench(b10, sb, self.args(cases=["edge-3"]), answer=answer)
        self.assertEqual((verdict, doc["summary"]["failures"]), ("no_bar", []))
        self.assertEqual(doc["summary"]["cases"]["edge-3"]["tick"], 4080)
        self.assertFalse(any("Does it go no further" in q for q in self.asked), "it stands at the edge")

    def test_a_servo_that_stays_away_is_named(self):
        sb = self.board(fs.v1_arm(present=HOME))
        arm = hat_arm.HatArm(lambda: S.SoftBoardSerial(sb), clock=SimClock(sb), say=lambda _text: None)
        self.addCleanup(arm.disconnect)
        arm.connect()
        self.assertEqual(arm.state()["pos"], list(HOME))
        self.silent(sb, 3, 60.0)
        state = arm.state()
        self.assertEqual((state["torque_mask"], state["missed_mask"]), (0, 0b100), "what the board itself knows is told")
        with self.assertRaisesRegex(hat_arm.BenchStop, "does not hear servo 3"):
            arm.pose()

    BROKEN = {
        "it energises at the edge": ("edge-3", [("generated/bp_arm_spec.h", "#define BP_EDGE_REFUSE_MARGIN_TICKS 40",
                                                  "#define BP_EDGE_REFUSE_MARGIN_TICKS 12")], "the board answered ok"),
        "it names another joint": ("edge-2", [("kernel.c",
            "        *detail = bp_edge_refusal(present, k->torque_mask, bus_fault_at_start);\n",
            "        *detail = (uint16_t)(bp_edge_refusal(present, k->torque_mask, bus_fault_at_start) << 1);\n")],
            "the driver names"),
        "it writes goals up to the edge": ("clamp", [("generated/bp_arm_spec.h", "#define BP_GOAL_EDGE_MARGIN_TICKS 128",
                                                       "#define BP_GOAL_EDGE_MARGIN_TICKS 0")], "beyond the driver's clamp"),
        "it writes more than it says": ("clamp", [("kernel.c", PUT, PUT.replace("(uint16_t)tick)",
            "(uint16_t)(tick == BP_TICKS_PER_REV - 1 - BP_GOAL_EDGE_MARGIN_TICKS ? tick + 90 : tick))"))], "joint 3 rests 8"),
        "it clamps too early": ("clamp", [("generated/bp_arm_spec.h", "#define BP_GOAL_EDGE_MARGIN_TICKS 128",
                                            "#define BP_GOAL_EDGE_MARGIN_TICKS 130")], "beside the path the driver"),
    }

    def test_every_broken_board_fails_and_is_named(self):
        cores = self.broken_cores([fault for _case, fault, _says in self.BROKEN.values()])
        for (name, (case, _fault, says)), core in zip(self.BROKEN.items(), cores):
            with self.subTest(board=name):
                sb = self.board(fs.v1_arm(present=HOME), core=core)
                verdict, summary = self.run_b10(sb, [case])
                self.assertEqual(verdict, "fail")
                self.assertIn(says, " ".join(summary["failures"]))
                self.assertEqual(sb.view()["torque_mask"], 0, "an arm energised at the edge is switched off at once")

    def test_a_joint_past_the_end_of_its_map_is_told_so_and_in_degrees(self):
        """4095 is followed by 0, 1, 2 …. Up to 39 ticks past the end the board refuses, as the driver does; further on both
        would take the torque-on and the joint would turn half a turn, so the program fails and never asks for it."""
        for past, answer in ((1, "edge"), (39, "edge"), (41, "not asked"), (200, "not asked")):
            with self.subTest(ticks_past=past):
                sb = self.board(fs.v1_arm(present=HOME))
                before = len(sb.bus.write_log)
                verdict, summary = self.run_b10(sb, ["edge-2"], parks_at=4095 + past)
                case = summary["cases"]["edge-2"]
                self.assertEqual((case["answer"], case["tick"]), (answer, past - 1))
                self.assertAlmostEqual(case["degrees_past_the_end"], past * 360 / 4096, delta=0.06)
                self.assertNotIn("before the edge", " ".join(summary["not_run"].values()))
                if answer == "edge":
                    self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                else:
                    self.assertEqual(verdict, "fail")
                    self.assertIn(f"{past * 360 / 4096:.1f} degrees past the end of its map: the torque-on guard does not cover",
                                  " ".join(summary["failures"]))
                torqued = [w for w in sb.bus.write_log[before:] if w.addr == 40 and w.data[:1] == b"\x01"]
                self.assertTrue(all(abs(w.t_us - torqued[0].t_us) < 10_000 for w in torqued), "one torque-on, after it lay right")

    def test_no_program_energises_a_joint_that_is_past_the_end(self):
        sb = self.board(fs.v1_arm(present=HOME))
        sb.bus.move_by(3, 4096 + 120 - sb.bus.servo(3).present())
        before = len(sb.bus.write_log)
        verdict, why, _said = self.bench(b4, sb, self.args(cases=["glide:suspend-0.2"]))
        self.assertEqual(verdict, "stopped")
        self.assertIn("joint 3 stands 10.6 degrees past the end of its position map", why)
        self.assertEqual(sb.bus.write_log[before:], [])

    def test_an_arm_that_runs_through_the_end_of_the_map_fails(self):
        """The simulator's heaviest joint under a servo without a planner: at the speed cap it overshoots tick 4095, and
        a servo then turns the long way round."""
        sb = self.board(fs.v1_arm(present=HOME, planner="none", heavy=True))
        verdict, summary = self.run_b10(sb, [b10.CASES[-1]])
        self.assertEqual(verdict, "fail")
        self.assertIn("past the END OF ITS MAP", " ".join(summary["failures"]))
        # and one that is thrown past it and stays there, as the servo reads it: 4075, 27, 54, … 170
        path = [(0, [2048] * 6), (1_000_000, [2048, 2048, 3967, 2048, 2048, 2048])]
        items = []
        for k in range(300):
            goal = b4.path_goal(path, k * 10_000)
            pos = list(goal)
            if k > 101:
                pos[2] = min(3967 + 27 * (k - 101), 4096 + 170) % 4096
            items.append({"board_us": k * 10_000, "kernel_state": S.STATE["moving"] if k < 101 else S.STATE["hold"],
                          "goal": goal, "pos": pos})
        numbers, failures = b10.judge_path(items, path, 3967, hat_bars.BEFORE_X2)
        self.assertEqual((numbers["farthest_tick"], numbers["rests_at_tick"]), (4266, 4266))
        self.assertIn("15.0 degrees past the END OF ITS MAP", " ".join(failures))

    def test_an_arm_that_runs_past_the_margin_fails(self):
        path = [(0, [2048] * 6), (1_000_000, [2048, 2048, 3967, 2048, 2048, 2048])]
        items = []
        for k in range(300):
            goal = b4.path_goal(path, k * 10_000)
            pos = list(goal)
            pos[2] += 127 * (k < 130) + (k == 105)
            items.append({"board_us": k * 10_000, "kernel_state": S.STATE["moving"] if k < 101 else S.STATE["hold"],
                          "goal": goal, "pos": pos})
        self.assertIn("128 ticks past its goal", " ".join(b10.judge_path(items, path, 3967, hat_bars.BEFORE_X2)[1]))
        items[105]["pos"][2] -= 1
        self.assertEqual(b10.judge_path(items, path, 3967, hat_bars.BEFORE_X2)[1], [])


if __name__ == "__main__":
    unittest.main()
