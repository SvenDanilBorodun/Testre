# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A computer that becomes busy in the middle of a gate. The link's jitter is added to the bars that count from this computer's clock, so a
large one hides a board that stops too late: B4 let boards pass that stopped up to 180 ms too late, because it held the jitter against its
limit only once, at the start. Now ``HatArm.jitter_us`` gives no jitter over the limit to anybody, and a case has no verdict then."""

from __future__ import annotations

import contextlib
import os
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase, SlowPort  # noqa: E402
from native_bench_rig import Rig  # noqa: E402
from test_native_bench_motion import Gates  # noqa: E402

import b4_link_loss as b4  # noqa: E402
import b5_stall_smoothness as b5  # noqa: E402
import hil_checklist as hil  # noqa: E402
import x4_jumps as x4  # noqa: E402
import x5_stops as x5  # noqa: E402
import x6_stall_at_speed as x6  # noqa: E402
from lib import hat_arm  # noqa: E402


@contextlib.contextmanager
def noisy(when):
    """The measurement of the link as it is, and a jitter of 175 ms where ``when(its number)`` says so. It gives the commands that move the arm
    behind such a link, but for the ways HOME."""
    Arm = hat_arm.HatArm
    compare_, do_, home_, count, on_its_way, moved = Arm.compare_clocks, Arm.do, Arm.glide_home, [], [], []

    def compare(arm, *a, **kw):
        compare_(arm, *a, **kw)
        count.append(True)
        if when(len(count)):
            arm.measured_jitter_us = 175_000

    def do(arm, name, **fields):
        if (name == "TRAJ" or name == "MODE" and fields["mode"] != hat_arm.G.MODE_HOLD) and not on_its_way and \
                (arm.measured_jitter_us or 0) > hat_arm.MAX_JITTER_US:
            moved.append(name)
        return do_(arm, name, **fields)

    def home(arm, *a, **kw):
        on_its_way.append(True)
        try:
            return home_(arm, *a, **kw)
        finally:
            on_its_way.pop()
    with mock.patch.object(Arm, "compare_clocks", compare), mock.patch.object(Arm, "do", do), mock.patch.object(Arm, "glide_home", home):
        yield moved


class LateBoards(BenchCase):
    CASES = ("glide:suspend-0.5", "glide:suspend-2.0", "replay:suspend-2.0", "setpoint")

    def test_none_of_them_passes_behind_a_noisy_link(self):
        """Quiet while the clocks are first compared, noisy from the moment the arm stands."""
        late = (60, 120, 150, 180, 220)
        cores = self.broken_cores([[("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000", f"#define BP_T_LINK_US {1_000_000 + 1000 * ms}")]
                                   for ms in late])
        for ms, core in zip(late, cores):
            with self.subTest(late_ms=ms), mock.patch.object(b4, "CASES", self.CASES):
                sb, draw = self.board(core=core), random.Random(ms)
                verdict, doc, said = self.bench(b4, sb, self.args(cases=list(self.CASES)), port=lambda sb=sb, draw=draw: SlowPort(
                    sb, lambda: draw.randrange(1_000, 195_000) if sb.view()["torque_mask"] else 1_000, lambda: 500))
                self.assertEqual((verdict, doc["summary"]["failures"]), ("no_bar", []))
                self.assertGreater(doc["summary"]["jitter_us"], 60_000)
                self.assertEqual(sorted(doc["summary"]["not_run"]), sorted(self.CASES[1:]))
                for case, why in doc["summary"]["not_run"].items():
                    self.assertRegex(why, r"^the link jitters by \d+ µs, 5000 is the most: .* measure again$", case)
                    self.assertIn(f"  not done: {why}", "\n".join(said))


class NoneJudged:
    def none_judged(self, summary, cases, moved):
        self.assertEqual([f for f in summary["failures"] if "jitter" in f], [], "the noise is this computer's, not the board's")
        for case in cases:
            self.assertIn("the link jitters by 175000 µs", summary["not_run"].get(case, "judged"), case)
        self.assertEqual(moved, [], "the arm moves for nothing")


class Programs(NoneJudged, BenchCase):
    def test_one_noisy_moment_costs_one_case(self):
        """The arm stands on, the next measurement is a quiet one, and the program goes on."""
        cases = ["glide:suspend-2.0", "replay:suspend-2.0", "setpoint"]
        with noisy(lambda k: k == 2) as moved, mock.patch.object(b4, "CASES", tuple(cases)):
            verdict, doc, _said = self.bench(b4, self.board(), self.args(cases=cases))
        self.none_judged(doc["summary"], cases[1:2], moved)
        self.assertEqual((verdict, doc["summary"]["failures"], list(doc["summary"]["not_run"])), ("no_bar", [], cases[1:2]))

    def test_b5(self):
        cases = ("stream:0", "replay:0", "stream:500")
        with noisy(lambda k: k > 1) as moved, mock.patch.object(b5, "CASES", cases):
            verdict, doc, _said = self.bench(b5, self.board(), self.args())
        self.none_judged(doc["summary"], cases[2:], [name for name in moved if name == "MODE"])
        self.assertEqual((verdict, doc["summary"]["failures"], list(doc["summary"]["not_run"])), ("no_bar", [], ["stream:500"]),
                         "a replay is judged on the board's own clock")

    def checklist(self, items):
        self.assertLessEqual(set(items), set(hil.ITEMS))
        rig = Rig(self)
        with noisy(lambda k: k > 1) as moved:
            verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=items, servo_port="sim"), port=rig.port, answer=rig.hand,
                                             servo_bus=rig.servo_bus)
        self.assertEqual((verdict, doc["summary"]["failures"]), ("no_bar", []))
        return doc["summary"], moved

    def test_the_checklist(self):
        items = ["stops-in-glide", "teleop-without-rows", "dtr-alone"]
        summary, moved = self.checklist(items)
        self.none_judged(summary, items, moved)

    def test_a_key_is_judged_on_the_boards_own_clock(self):
        summary, moved = self.checklist(["boot-key-glide"])
        self.assertNotIn("boot-key-glide", summary["not_run"])
        self.assertTrue(moved)

    def test_the_limit_itself(self):
        arm = hat_arm.HatArm(lambda: None)
        arm.measured_jitter_us = 5_000
        self.assertEqual(arm.jitter_us, 5_000)
        arm.measured_jitter_us = 5_001
        with self.assertRaisesRegex(hat_arm.NotDone, "measure again"):
            _ = arm.jitter_us

    def test_nobody_goes_around_the_limit(self):
        """The raw number is for the record; whoever wants to add it to a bar gets it from ``jitter_us``."""
        folder = os.path.dirname(os.path.abspath(b4.__file__))
        found = {}
        for where, _dirs, names in os.walk(folder):
            for name in names:
                if name.endswith(".py"):
                    with open(os.path.join(where, name), encoding="utf-8") as fh:
                        found[name] = [line.strip() for line in fh if "measured_jitter_us" in line]
        self.assertEqual({k: v for k, v in found.items() if v and k != "hat_arm.py"},
                         {"b4_link_loss.py": ['summary["jitter_us"] = arm.measured_jitter_us']})


class MotionGates(NoneJudged, Gates):
    def test_x4_x5_x6(self):
        for program, cases in ((x4, ["first-row:2", "blend:5"]), (x5, ["2:2", "3:3"]), (x6, ["relay-stall", "inference-loss"])):
            for tracker in (False, True):
                with self.subTest(gate=program.GATE, tracker=tracker), noisy(lambda k: k > 1) as moved:
                    verdict, summary = self.gate(program, tracker=tracker, cases=cases)
                    self.none_judged(summary, cases[1:], moved)
                    self.assertNotIn(cases[0], summary["not_run"], "its measurement was a quiet one")
                    self.assertEqual((verdict, summary["failures"]), ("no_bar", []))


if __name__ == "__main__":
    unittest.main()
