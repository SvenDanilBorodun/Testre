# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What he reads last when a step is not complete (``sitting.ENDS``), and whether it is true. He is alone at the table and does what it says. So the
programs are played on boards, computers and hands of which it is known what is wrong with them, and each sentence is held against that: a wrong board
is never „nothing failed“, and a right one never „call the build session“, whatever the computer did."""

from __future__ import annotations

import itertools
import os
import sys
import unittest
from typing import NamedTuple
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import native_bench_hat  # noqa: E402 - first: it puts the packages on the path
from native_bench_hat import BenchCase, busy  # noqa: E402
from native_bench_rig import Rig  # noqa: E402
import test_native_bench_noisy_link as noisy  # noqa: E402

import b4_link_loss as b4  # noqa: E402
import hil_checklist as hil  # noqa: E402
import sitting  # noqa: E402
from lib import hat_bars, records  # noqa: E402

WAITS = "    int left = BP_KCMD_QUEUE;\n"
BOARDS = {
    "right": None,
    "never stops": noisy.late(20_000),
    "60 ms late": noisy.late(60),
    "30 ms early": noisy.late(-30),
    "60 ms late one time in three": [("kernel.c", "static void watchdogs(bp_kernel_t *k)\n{\n", "static int g_stops;\nstatic void watchdogs(bp_kernel_t *k)\n{\n"),
                                     ("kernel.c", "    link = bp_watch_link_expired(&k->watch, k->board_us);\n",
                                      "    link = bp_watch_link_expired(&k->watch, k->board_us - (g_stops % 3 == 1 ? 60000 : 0));\n"),
                                     ("kernel.c", "        k->latch = (uint16_t)(k->latch | L_LINK_LOST);\n",
                                      "        k->latch = (uint16_t)(k->latch | L_LINK_LOST);\n        g_stops++;\n")],
    "takes a command late": [("kernel.c", WAITS, WAITS + "    static uint32_t since; if (!bp_spsc_waiting(&k->command_pos)) since = k->cycle;\n"
                              "    if (k->cycle - since < 10u && k->state == S_MOVING) return;\n")],
}
STANDS_STILL = {"quiet": 0.0, "stood still for a moment": 0.35, "stood still for more than a second": 1.3}


class World(NamedTuple):
    """What is so."""
    board: str = "right"
    computer: str = "quiet"
    he: str = "does his part"
    arm: str = "as built"
    tries: int = 1


# When each sentence is true. The board's fault counts as one that this run can show: „sometimes" may not have come.
TRUE = {
    "nothing was measured": lambda w: w.he == "names the wrong port",
    "the arm hangs low": lambda w: w.arm == "hangs low",
    "only a stream's rows failed": lambda w: w.computer != "quiet" or w.board != "right",
    "something failed": lambda w: w.board != "right" or w.he == "sees another joint move" or w.arm != "as built",
    "no verdict, again and again": lambda w: w.computer != "quiet" and w.tries >= sitting.NO_VERDICT_MOST,
    "no verdict": lambda w: w.computer != "quiet",
    "he ended it": lambda w: w.he == "presses Ctrl+C",
    "the program broke off": lambda w: w.he == "runs a program with a defect",
    "something is left": lambda w: w.board in ("right", "60 ms late one time in three") and w.he == "does not pull the cable",
}


class Endings(BenchCase):
    def setUp(self):
        self.runner = sitting.Runner(3, {"arm_serial": "V1-TEST"}, ask=lambda _q: "", say=lambda _t: None)

    def ends(self, step, folder, before):
        """(the row, the words) he reads after a program that wrote into ``folder``; None: the step is complete."""
        docs = records.load(folder)
        said = self.runner.what_now(sitting.every_step()[step], docs, before)
        end = sitting.End(sitting.every_step()[step], [d for d in docs if d["record_id"] not in before], docs)
        name = next(name for name, holds, _words in sitting.ENDS if holds(end))
        return name, said

    def held(self, world, name, said):
        self.assertTrue(TRUE[name](world), f"„{name}“ is not so: {said}")
        if "Nothing failed" in said:
            self.assertEqual((world.board, world.arm), ("right", "as built"), said)
        if "Call the build session" in said or "12 V off" in said:
            self.assertTrue(world.board != "right" or world.arm != "as built" or world.he != "does his part" or world.tries >= sitting.NO_VERDICT_MOST, said)

    def loss(self, world, core, folder, cases=("glide:again-1",)):
        """B4 on that board and that computer: the names of its records from before."""
        before, sb = {d["record_id"] for d in records.load(folder)}, self.board(core=core)
        hang = noisy.Hangs(sb, 0.2, STANDS_STILL[world.computer])
        hang.armed, real = False, b4.one_case

        def one_case(arm, *args, **kw):
            hang.armed = STANDS_STILL[world.computer] > 0.0
            if world.he == "presses Ctrl+C":
                raise KeyboardInterrupt
            if world.he == "runs a program with a defect":
                raise ZeroDivisionError("division by zero")
            return real(arm, *args, **kw)
        one_of_them = mock.patch.object(native_bench_hat, "the_record", lambda _folder: records.load(folder)[-1]["folder"])       # there may be older ones
        with mock.patch.object(b4, "CASES", tuple(cases)), mock.patch.object(b4, "one_case", one_case), one_of_them:
            try:
                self.bench(b4, sb, self.args(cases=list(cases), records_dir=folder), port=hang)
            except (KeyboardInterrupt, ZeroDivisionError):
                pass
        return before

    def test_every_board_on_every_computer(self):
        cores = dict(zip([b for b in BOARDS if BOARDS[b]], self.broken_cores([BOARDS[b] for b in BOARDS if BOARDS[b]])))
        for board, computer in itertools.product(BOARDS, STANDS_STILL):
            world = World(board, computer)
            cases = tuple(f"glide:again-{k}" for k in range(1, 4)) if "one time in three" in board else ("glide:suspend-0.5",) if board == "right" else ("glide:again-1",)
            with self.subTest(board=board, computer=computer):
                folder = self.tmp()
                before = self.loss(world, cores.get(board), folder, cases)
                summary = records.load(folder)[-1]["summary"]
                name, said = self.ends("link-loss", folder, before)
                complete = not summary["failures"] and not summary["not_run"]
                if complete:                       # he reads „recorded": right, when nothing was wrong that this run could show
                    self.assertIn(board, ("right", "takes a command late"), "B4 gives no command while the arm moves")
                    continue
                self.held(world, name, said)
                if board not in ("right", "takes a command late") and computer != "stood still for more than a second":
                    self.assertEqual(name, "something failed", summary)

    def test_every_stop_on_a_board_that_takes_commands_late(self):
        """The computer's own stop button."""
        core, = self.broken_cores([BOARDS["takes a command late"]])
        for board, computer in itertools.product(("right", "takes a command late"), ("quiet", "stood still for a moment")):
            world, folder = World(board, computer), self.tmp()
            with self.subTest(board=board, computer=computer):
                rig = Rig(self, core=None if board == "right" else core)
                port = busy(rig.sb, 3, 0) if computer == "quiet" else noisy.Hangs(rig.sb, 0.2, 0.35)
                self.bench(hil, rig.sb, self.args(items=["stops-in-glide"], servo_port="sim", records_dir=folder), port=port, answer=rig.hand, servo_bus=rig.servo_bus)
                summary = records.load(folder)[-1]["summary"]
                if "stops-in-glide" in summary["not_run"] or summary["failures"]:
                    self.held(world, *self.ends("checklist", folder, set()))
                if board != "right" and computer == "quiet":
                    self.assertTrue(summary["failures"])

    def test_what_he_sees_counts(self):
        """The joints are mixed up on the way to the servos and back, which no reading shows: he alone sees it."""
        for computer in STANDS_STILL:
            world, folder = World(computer=computer, he="sees another joint move"), self.tmp()
            with self.subTest(computer=computer):
                rig = Rig(self)
                port = noisy.Hangs(rig.sb, 0.2, STANDS_STILL[computer]) if STANDS_STILL[computer] else busy(rig.sb, 3, 0)

                def wrong(prompt, rig=rig):
                    said = rig.hand(prompt)
                    return str(int(said) % 6 + 1) if said.strip().isdigit() else said
                self.bench(hil, rig.sb, self.args(items=["one-joint-at-a-time"], servo_port="sim", records_dir=folder), port=port, answer=wrong, servo_bus=rig.servo_bus)
                name, said = self.ends("checklist", folder, set())
                if computer != "stood still for more than a second":           # then the motion broke off before he was asked
                    self.assertEqual(name, "something failed", said)
                self.held(world, name, said)

    def test_he_and_the_program(self):
        for he, words in (("presses Ctrl+C", "You ended it. "), ("runs a program with a defect", "The program broke off by itself: a defect in this program (ZeroDivisionError")):
            with self.subTest(he=he):
                folder = self.tmp()
                name, said = self.ends("link-loss", folder, self.loss(World(he=he), None, folder))
                self.assertTrue(said.startswith(words), said)
                self.held(World(he=he), name, said)
        folder = self.tmp()
        with mock.patch.object(b4, "CASES", ("glide:unplug",)):                # nobody pulls it: the program waits, and the motion ends
            self.bench(b4, self.board(), self.args(cases=["glide:unplug"], records_dir=folder))
        self.held(World(he="does not pull the cable"), *self.ends("link-loss", folder, set()))
        self.held(World(he="names the wrong port"), *self.ends("link-loss", self.tmp(), set()))

    def test_the_same_computer_three_times(self):
        folder, names = self.tmp(), []
        for tries in range(1, 4):
            world = World(computer="stood still for more than a second", tries=tries)
            name, said = self.ends("link-loss", folder, self.loss(world, None, folder, ("glide:suspend-0.5",)))
            self.held(world, name, said)
            names.append(name)
        self.assertEqual(names, ["no verdict", "no verdict", "no verdict, again and again"])
        self.assertIn("this computer said nothing for 1", said)

    def test_no_sentence_is_left_out(self):
        """The two that the boards above do not bring about, by their records; and every row has its oracle."""
        rows = [str(hat_bars.Timed("3 of 200 goals lay beside their row, by up to 9 ticks"))]
        for name, summary, world in (("only a stream's rows failed", {"failures": rows, "timed": rows}, World(computer="stood still for a moment")),
                                     ("the arm hangs low", {"failures": ["joint 3 hangs"], "hangs": {"3": 61}}, World(arm="hangs low"))):
            doc = {"record_id": "B5-1", "gate": "B5", "rig": {"arm_serial": "V1-TEST", "pc": {"model": "t"}}, "verdict_by_script": "fail", "summary": dict({"cases": {}, "not_run": {}}, **summary)}
            said = self.runner.what_now(sitting.every_step()["stalls"], [doc], set())
            end = sitting.End(sitting.every_step()["stalls"], [doc], [doc])
            self.assertEqual(next(n for n, holds, _words in sitting.ENDS if holds(end)), name)
            self.held(world, name, said)
        mixed = dict(doc, summary={"cases": {}, "not_run": {}, "failures": [*rows, "a latch: ['bus_fault']"], "timed": rows})
        self.assertNotIn("a right board", self.runner.what_now(sitting.every_step()["stalls"], [mixed], set()))
        self.assertEqual([name for name, _holds, _words in sitting.ENDS], list(TRUE))


if __name__ == "__main__":
    unittest.main()
