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
import re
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
from lib import records  # noqa: E402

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
EVERY_TIME = "stands still for more than a second in every motion"
STANDS_STILL = {"quiet": 0.0, "stood still for a moment": 0.35, "stood still for more than a second": 1.3, EVERY_TIME: 1.3}


class World(NamedTuple):
    """What is so."""
    board: str = "right"
    computer: str = "quiet"
    he: str = "does his part"
    arm: str = "as built"


# When each sentence is true. The board's fault counts as one that this run can show: „sometimes" may not have come.
TRUE = {
    "nothing was measured": lambda w: w.he == "names the wrong port",
    "the arm hangs low": lambda w: w.arm == "hangs low",
    "something failed": lambda w: w.board != "right" or w.he == "sees another joint move" or w.arm != "as built",
    "not measured": lambda w: w.computer == EVERY_TIME,
    "he ended it": lambda w: w.he == "presses Ctrl+C",
    "the program broke off": lambda w: w.he == "runs a program with a defect",
    "something is left": lambda w: w.board in ("right", "60 ms late one time in three") and w.he == "does not pull the cable",
}


class Reads(BenchCase):
    def setUp(self):
        self.runner = sitting.Runner(3, {"arm_serial": "V1-TEST"}, ask=lambda _q: "", say=lambda _t: None)

    def ends(self, step, folder, before):
        """(the row, the words) he reads after a program that wrote into ``folder``; None: the step is complete."""
        docs = records.load(folder)
        said = self.runner.what_now(sitting.every_step()[step], docs, before)
        end = self.runner.end(sitting.every_step()[step], docs, before)
        name = next(name for name, holds, _words in sitting.ENDS if holds(end))
        return name, said

    def held(self, world, name, said):
        self.assertTrue(TRUE[name](world), f"„{name}“ is not so: {said}")
        if "Nothing failed" in said:
            self.assertEqual((world.board, world.arm), ("right", "as built"), said)
        if "Call the build session" in said or "12 V off" in said:
            self.assertTrue(world.board != "right" or world.arm != "as built" or world.he != "does his part", said)


class Endings(Reads):
    def loss(self, world, core, folder, cases=("glide:again-1",)):
        """B4 on that board and that computer: the names of its records from before."""
        before, sb = {d["record_id"] for d in records.load(folder)}, self.board(core=core)
        hang = noisy.Hangs(sb, 0.2, STANDS_STILL[world.computer], 10**9 if world.computer == EVERY_TIME else 1)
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
            cases = tuple(f"glide:again-{k}" for k in range(1, 6)) if "one time in three" in board else ("glide:suspend-0.5",) if board == "right" else ("glide:again-1",)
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
                if computer == EVERY_TIME:
                    self.assertNotIn("Nothing failed", said)
                else:                              # one standstill costs a try and nothing else
                    self.assertEqual((name, board == "right"), ("something failed", False), summary)

    def test_every_stop_on_a_board_that_takes_commands_late(self):
        """The computer's own stop button."""
        core, = self.broken_cores([BOARDS["takes a command late"]])
        for board, computer in itertools.product(("right", "takes a command late"), ("quiet", "stood still for a moment", "stood still for more than a second")):
            world, folder = World(board, computer), self.tmp()
            with self.subTest(board=board, computer=computer):
                rig = Rig(self, core=None if board == "right" else core)
                port = busy(rig.sb, 3, 0) if computer == "quiet" else noisy.Hangs(rig.sb, 0.2, STANDS_STILL[computer])
                self.bench(hil, rig.sb, self.args(items=["stops-in-glide"], servo_port="sim", records_dir=folder), port=port, answer=rig.hand, servo_bus=rig.servo_bus)
                summary = records.load(folder)[-1]["summary"]
                if "stops-in-glide" in summary["not_run"] or summary["failures"]:
                    self.held(world, *self.ends("checklist", folder, set()))
                self.assertEqual(bool(summary["failures"]), board != "right", summary)

    def test_what_he_sees_counts(self):
        """The joints are mixed up on the way to the servos and back, which no reading shows: he alone sees it."""
        for computer in STANDS_STILL:
            world, folder = World(computer=computer, he="sees another joint move"), self.tmp()
            with self.subTest(computer=computer):
                rig = Rig(self)
                port = noisy.Hangs(rig.sb, 0.2, STANDS_STILL[computer], 10**9 if computer == EVERY_TIME else 1) if STANDS_STILL[computer] else busy(rig.sb, 3, 0)

                def wrong(prompt, rig=rig):
                    said = rig.hand(prompt)
                    return str(int(said) % 6 + 1) if said.strip().isdigit() else said
                self.bench(hil, rig.sb, self.args(items=["one-joint-at-a-time"], servo_port="sim", records_dir=folder), port=port, answer=wrong, servo_bus=rig.servo_bus)
                name, said = self.ends("checklist", folder, set())
                if computer != EVERY_TIME:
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

    def test_no_sentence_is_left_out(self):
        """The two that the boards above do not bring about, by their records; and every row has its oracle."""
        for name, summary, world in (("not measured", {"not_run": {"stream:0": "NOT MEASURED (3 of 3 tries): it stood still"}, "not_measured": ["stream:0"]}, World(computer=EVERY_TIME)),
                                     ("the arm hangs low", {"failures": ["joint 3 hangs"], "hangs": {"3": 61}}, World(arm="hangs low"))):
            doc = {"record_id": "B5-1", "gate": "B5", "rig": {"arm_serial": "V1-TEST", "pc": {"model": "t"}}, "verdict_by_script": "fail" if world.arm != "as built" else "no_bar",
                   "summary": dict({"cases": {}, "not_run": {}}, **summary)}
            said = self.runner.what_now(sitting.every_step()["stalls"], [doc], set())
            self.assertEqual(next(n for n, holds, _words in sitting.ENDS if holds(self.runner.end(sitting.every_step()["stalls"], [doc], set()))), name)
            self.held(world, name, said)
            trip = dict(doc, record_id="TRIP-1", gate="TRIP", summary={"touched": None}, verdict_by_script="no_bar")
            self.assertEqual(self.runner.what_now(sitting.every_step()["stalls"], [doc, trip], set()), said, "an entry of the list of trips is no record of the step")
        self.assertEqual([name for name, _holds, _words in sitting.ENDS], list(TRUE))
        self.assertTrue(self.runner.recorded(sitting.every_step()["stalls"], [dict(doc, summary={"not_run": {"x": "NOT MEASURED"}, "not_measured": ["x"]}, verdict_by_script="no_bar")], set(), 0)
                        .startswith("But not everything in it is measured. "), "a step that is complete without it says it, too")


HIS = {"ended_by": "Ctrl+C", "not_run": {"x": "the program was ended before it"}}
SHARED = [("fail", {"failures": ["it broke"], "cases": {}, "not_run": {}}, "wrong"), ("no_bar", dict(HIS, cases={}, failures=[]), "his")]
PAIR = [("fail", {"failures": ["no follower"], "ended_by": "its own stop"}, "wrong"), ("no_bar", {"failures": [], "ended_by": "Ctrl+C"}, "his")]
# What each program writes when it does not end well: (the verdict, the summary's part that says so, whose doing it was). ``test_every_program_is_in_it`` holds
# the keys against the programs' own source: a new way of ending needs its row.
WRITES = {
    "vr_checks.py": [("fail", {"failures": ["servo 3 moved"]}, "wrong"), ("no_bar", {"stopped_by": "servo 3 is an unknown model (777): nothing is written", "dry_run": None}, "wrong"),
                     ("no_bar", {"not_run": {"joints 2 and 3": "they always turned together"}}, "left")],
    "b9_register_dump.py": [], "spare_number.py": [], "trial_registers.py": [],          # they write a record only of what was done
    "b7_goal_write_autotorque.py": [("no_bar", {"sid": 1, "restored": False, "torque_off_at_end": True}, "wrong"),
                                    ("no_bar", {"sid": 1, "restored": True, "torque_off_at_end": False}, "wrong")],
    "s13c_echo_latency.py": [("fail", {"lost": 3, "verdict": "fail"}, "wrong")],
    "b3_port_open_reset.py": [("fail", {"ordered_reset_shows": False}, "wrong"), ("no_bar", dict(HIS), "his")],
    "b1_bus_timing.py": [("fail", {"failures": ["missed 4"]}, "wrong"), ("no_bar", dict(HIS, failures=[]), "his")],
    "pull_in_check.py": [("no_bar", {"cases": {"front": {"skipped": False, "energised": {"ok": False, "message": "joint 2 at its edge"}}}, "not_run": {}}, "wrong"),
                         ("no_bar", {"cases": {"front": {"skipped": False, "energised": {"ok": True, "message": ""}, "glide_ok": False, "message": "the way is not free"}}, "not_run": {}}, "wrong"),
                         ("no_bar", dict(HIS, cases={}), "his")],
    "shoulder_load.py": [("no_bar", {"stopped_by": "the glide was refused", "readings": {}}, "wrong"), ("no_bar", {"ended_by": "Ctrl+C", "readings": {}}, "his"),
                         ("no_bar", {"not_run": {"the load": "something carries the arm"}}, "left")],
    "rg_h1_hold_home.py": [("fail", {"failures": ["servo 3: 2100 mA > 1800 mA"], "interrupted": False}, "wrong"),
                           ("fail", {"failures": ["held 312 s of 7200 s"], "by_his_end": ["held 312 s of 7200 s"], "interrupted": True, "left_energised": None}, "his"),
                           ("fail", {"failures": ["held 312 s of 7200 s", "servo 3: 2100 mA > 1800 mA"], "by_his_end": ["held 312 s of 7200 s"], "interrupted": True}, "wrong")],
    "pf1_pinch_force.py": [("no_bar", {"fit": None, "stop_rules": {"crossings": 1, "first": [3.1, 6, "current", 900]}, "left_energised": "a stop rule crossed", "interrupted": False}, "wrong"),
                           ("no_bar", {"fit": None, "reset": "servo 6 read Torque_Enable 0", "interrupted": False}, "wrong"),
                           ("no_bar", {"fit": None, "refused": "the tower is in the way", "interrupted": False}, "wrong"),
                           ("no_bar", {"fit": None, "error": "OSError: gone", "interrupted": False}, "wrong"),
                           ("no_bar", {"fit": None, "interrupted": True, "left_energised": "Ctrl+C away from HOME", "stop_rules": {"crossings": 0, "first": None}}, "his")],
    "b2_power.py": [("fail", {"failures": ["servo 3: 9.1 V < 10.8 V"]}, "wrong"), ("no_bar", {"failures": [], "not_read": ["the meter"]}, "left"), ("no_bar", dict(HIS, failures=[]), "his")],
    "leader_limp_check.py": [("fail", {"complete": True, "servos": {"11": {"failures": ["the operator felt the joint resist"]}}}, "wrong"),
                             ("no_bar", {"complete": False, "servos": {}, "ended_by": "Ctrl+C"}, "his")],
    **dict.fromkeys(("b12_teleop_lag_v1.py", "b13_windows_soak.py", "x3_replay_parity.py", "x12_leader_noise.py"), PAIR),
    **dict.fromkeys(("hil_checklist.py", "b4_link_loss.py", "b5_stall_smoothness.py", "b10_seam.py", "vr11_joint4.py", "x1_planner.py", "x10_dead_zone.py", "x2_inner_loop.py",
                     "x4_jumps.py", "x5_stops.py", "x6_stall_at_speed.py", "x8_noise_heat.py", "x9_cycle_time.py", "p7_ota_power_cut.py"), SHARED),
    "b6_collision.py": [*SHARED, ("fail", {"failures": ["1 false trip(s): nothing touched the arm"], "false_trips": 1}, "wrong"), ("no_bar", {"failures": [], "ended_by": "Ctrl+C"}, "his"),
                        ("no_bar", {"failures": [], "cannot_say": "something touched the arm, so this half hour says nothing"}, "left")],
    "b6_fit.py": [("fail", {"failures": ["joint 2 hangs 3.6 times as far as designed"]}, "wrong"), ("no_bar", {"failures": [], "not_taken_over": "this arm has not been on the scale"}, "left")],
}


# Written, and it needs no row: a defect in the sums is raised again and says so itself; the holds and the stress run write each of these among their
# ``failures``, too; and a press has an end and a limit of its own, inside ``closes``.
NOT_IN_THE_TABLE = {"rg_h1_hold_home.py": {"summary_error", "error", "reset", "refused", "stop_rules"}, "pf1_pinch_force.py": {"summary_error", "ended_by", "restored"},
                    "b2_power.py": {"refused"}}


class EveryStep(Reads):
    """The table of sentences looked for one verdict, „fail", and a program without a bar never writes it: „Nothing failed" stood under a provisioning that had
    refused a servo. And his own Ctrl+C was a defect of the program in one step and a failure of the arm in another."""

    def program_of(self, step):
        return step.command(sitting.BY_HAND, step.left([], sitting.BY_HAND))[0]

    def test_every_program_is_in_it(self):
        used = {self.program_of(step) for step in sitting.every_step().values()}
        self.assertEqual(used, set(WRITES))
        for program, ways in WRITES.items():
            with open(os.path.join(os.path.dirname(sitting.__file__), program), encoding="utf-8") as fh:
                source = fh.read()
            shared = "hat_arm.cases_run(" in source or "hat_arm.main(" in source
            for _verdict, says, _whose in ways:
                for key in says if not shared else ():
                    self.assertIn(key, source, f"{program} writes no „{key}“")
        # the keys by which a program of its own says that something is wrong, or who ended it: each stands in the table where it is written
        KEYS = ("stopped_by", "refused", "error", "summary_error", "reset", "stop_rules", "left_energised", "interrupted", "restored", "torque_off_at_end", "ended_by", "by_his_end")
        for program, ways in WRITES.items():
            with open(os.path.join(os.path.dirname(sitting.__file__), program), encoding="utf-8") as fh:
                source = fh.read()
            if "hat_arm.cases_run(" in source or "hat_arm.main(" in source:
                continue
            into = set(re.findall(r"""(?:summary|phases|facts)\["(\w+)"\] =""", source)) | set(re.findall(r"""["'](\w+)["']: """, source))
            for call in re.findall(r"(?:summary|phases)\.update\((.*?)\)\n", source, re.S):
                into |= set(re.findall(r"\b(\w+)=", call))
            with self.subTest(program=program):
                self.assertEqual({key for key in KEYS if key in into} - {key for _v, says, _w in ways for key in says}, NOT_IN_THE_TABLE.get(program, set()))

    def test_what_he_reads_after_each(self):
        for name, step in sitting.every_step().items():
            for verdict, says, whose in WRITES[self.program_of(step)]:
                doc = {"record_id": "new", "gate": "G", "rig": {"arm_serial": "V1-TEST", "pc": {"model": "t"}}, "verdict_by_script": verdict, "summary": dict({"cases": {}}, **says)}
                said = self.runner.what_now(step, [doc], set())
                with self.subTest(step=name, writes=says):
                    if whose == "wrong":
                        self.assertNotIn("Nothing failed", said)
                        self.assertNotIn("You ended it", said)
                        self.assertIn(step.failed or step.otherwise, said)
                    elif whose == "his":
                        self.assertTrue(said.startswith("You ended it."), said)
                    else:
                        self.assertTrue(said.startswith("Nothing failed."), said)

    def test_a_step_that_is_complete_and_not_right(self):
        """„pull-in: recorded." after two refused glides, and the sitting went on."""
        for program, name in (("pull_in_check.py", "pull-in"), ("b7_goal_write_autotorque.py", "loose-3215-goal")):
            for verdict, says, whose in WRITES[program]:
                doc = {"record_id": "new", "gate": "G", "rig": {"arm_serial": "V1-TEST", "pc": {"model": "t"}}, "verdict_by_script": verdict, "summary": says}
                with self.subTest(step=name, writes=says):
                    said = self.runner.recorded(sitting.every_step()[name], [doc], set(), 0)
                    self.assertEqual(said is None, whose != "wrong", said)
        fine = dict(doc, summary={"sid": 1, "restored": True, "torque_off_at_end": True})
        self.assertIsNone(self.runner.recorded(sitting.every_step()["loose-3215-goal"], [fine], set(), 0))
        self.assertIn("did not come to its end (exit code 1)", self.runner.recorded(sitting.every_step()["loose-3215-goal"], [fine], set(), 1), "its torque-off failed after the record")


if __name__ == "__main__":
    unittest.main()
