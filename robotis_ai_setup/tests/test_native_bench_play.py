# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Sittings 1 and 2 played whole by a simulated person, from the runner's own command lines (``native_bench_play.py``): the limp arm, the
first glides, two hours at HOME, three falls. Sitting 3: ``test_native_bench_play_motion.py``, sitting 4:
``test_native_bench_play_load.py``."""

from __future__ import annotations

import argparse
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase  # noqa: E402
from native_bench_play import COMMIT, GROUND, VERSIONS, Lost, Table, seed  # noqa: E402

import p7_ota_power_cut as p7  # noqa: E402
import proposed_values as values  # noqa: E402
import sitting  # noqa: E402
from lib import before, keyboard, record, records, trial  # noqa: E402


def record_of(folder, gate, cases, image, **parameters):
    """These cases, done on a day before."""
    args = argparse.Namespace(arm_serial="V1-TEST", supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains", notes="", records_dir=folder)
    record.write_record(gate, sitting.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None, parameters={"image": image, "git_sha": COMMIT, **parameters},
                        summary={"cases": {c: {"failures": []} for c in cases}, "not_run": {}}, proposed_bar={}, verdict="no_bar", records_dir=folder)


class Play(ArmCase):
    def ran(self, table):
        return [argv[0] for argv, _code in table.programs]

    def test_the_first_two(self):
        """By a man in a hurry, who types everything before it is asked, and once more after; the tests below have a calm one."""
        table, folder = Table(self, hasty=True), self.tmp()
        for number in (1, 2):
            self.assertEqual(table.sit(number, folder), 0, "".join(table.said)[-1500:])
        self.assertEqual(records.damaged(folder), [])
        self.assertGreater(table.clock.now_us / 1e6, 7200, "two hours are two hours")
        self.assertEqual([table.bus.torque(sid) for sid in range(1, 7)], [0] * 6, "the arm lies limp at the end")
        self.assertEqual(sum("slide switch SW1" in p for p in table.prompts), 3, "to the servo socket, to the board, and back for sitting 2")
        self.assertFalse([p for p in table.prompts if "servo answers" in p], "every plug was in and the 12 V on when a program began: somebody had said so")
        self.assertEqual(table.watch.wrong, [], "nothing moved, came under power or fell without a word of its own before it")
        before = len(table.programs)
        for number in (1, 2):
            self.assertEqual(table.sit(number, folder), 0)
        self.assertEqual(len(table.programs), before, "nothing is asked twice")
        found = {e["constant"]: p for e, _r, p in values.propose(records.load(folder), "V1-TEST")}
        for constant, word in (("JOINT_SIGNS", values.KEEP), ("STS_ACCEPTED_MODELS", values.KEEP), ("GRIPPER_OPEN_RAD", values.KEEP),
                               ("SEED_SPEED_STEPS", values.KEEP), ("BUS_BAUD", values.KEEP), ("LINK_BAUD", values.KEEP), ("HOME_JOINTS_RAD", values.KEEP),
                               ("HEALTH_WARN_TEMP_C", values.MISSING), ("BP_BUS_REPLY_MARGIN_US", values.KEEP), ("PHASE_EXPECTED", values.CHANGE),
                               ("UNLOCK_DEADLINE_MS", values.KEEP), ("END_DEADLINE_MS", values.MISSING),
                               ("RESTART_S", values.KEEP)):
            self.assertEqual(found[constant].word, word, (constant, found[constant]))
        for constant, proposal in found.items():
            self.assertNotIn("does not hold what the rule reads", proposal.why, constant)

    def test_the_plugs_pulled_in_the_middle_of_updates(self):
        """Sitting 6 by hand: every NOW, its one cable out, and in again. He stops after some cuts, and goes on another day."""
        table, folder = Table(self), self.tmp()
        seed(self, folder)
        for case in sitting.UPDATE_ITEMS:
            record_of(folder, "HIL", [case], VERSIONS["prod"])
        record_of(folder, "P7", p7.CASES[:40], p7.IMAGE, update_ground=GROUND)
        pulled = []

        def enough(t, _prompt):
            pulled.append(t.clock.now_us)
            if len(pulled) == 3:
                raise KeyboardInterrupt
        table.answers = {"Is it out? Wait 3 s": enough, "next goes on with the next step": "next"}
        self.assertEqual(table.sit(6, folder), 1)
        self.assertEqual([(argv[0], code) for argv, code in table.programs], [("flash_image.py", 0), ("p7_ota_power_cut.py", 130)])
        self.assertIn("left: cut-43", " ".join(table.said))
        table.answers = {}
        self.assertEqual(table.sit(6, folder), 0, "".join(table.said)[-1500:])
        self.assertEqual([(argv[0], code) for argv, code in table.programs[2:]], [("flash_image.py", 0), ("p7_ota_power_cut.py", 0)])
        argv = table.programs[-1][0]
        self.assertEqual(argv[argv.index("--cases") + 1], ",".join(p7.CASES[42:]))
        found = {e["constant"]: p for e, _r, p in values.propose(records.load(folder), "V1-TEST")}
        self.assertEqual([found[c].word for c in ("CONFIG_ESP_TASK_WDT_TIMEOUT_S", "END_DEADLINE_MS")], [values.KEEP] * 2, found["END_DEADLINE_MS"])
        self.assertEqual((records.damaged(folder), table.watch.wrong), ([], []))
        self.assertFalse([p for p in table.prompts if "servo answers" in p], "the arm need not be there")
        self.assertEqual([p for p in table.prompts if "something else feeds it" in p], [], "what the page asks for lets every cut be one")

    def test_a_supply_he_forgot_is_named_before_the_first_cut(self):
        """The 12 V, which every other sitting has on: the arm's servos answer, the screen says so, and every cut is one."""
        table, folder = Table(self), self.tmp()
        seed(self, folder)
        for case in sitting.UPDATE_ITEMS:
            record_of(folder, "HIL", [case], VERSIONS["prod"])
        record_of(folder, "P7", [case for case in p7.CASES if case not in p7.CASES[40:44]], p7.IMAGE, update_ground=GROUND)
        table.answers = {"next goes on with the next step": "next", "one USB cable is in, the one in the ESP32 socket": lambda t, _p: t.power(True) or ""}
        table.sit(6, folder)
        self.assertEqual(len([p for p in table.prompts if "something else feeds it" in p]), 1)
        doc = records.newest(records.load(folder), "P7", "V1-TEST")
        self.assertEqual((doc["summary"]["failures"], [c for c in p7.CASES[40:44] if c in doc["summary"]["not_run"]]), ([], []))
        self.assertEqual((table.watch.wrong, table.programs[-1][1]), ([], 0))

    def test_a_heavy_arm_is_held_and_never_dropped(self):
        """Its shoulder says 1.4 times the drawing: the two hours, and no fall."""
        table, folder = Table(self, shape={"weight": 1.4, "sag": 1.5}), self.tmp()
        table.sit(1, folder)
        table.answers["go starts it"] = lambda t, _p: "go" if t.programs[-1][0][0] != "shoulder_load.py" else "q"
        self.assertEqual(table.sit(2, folder), 1)
        self.assertAlmostEqual(records.newest(records.load(folder), "SHOULDER", "V1-TEST")["summary"]["times_the_drawing"], 1.4, delta=0.03)
        command = next(line for line in reversed(table.said) if "rg_h1_hold_home.py" in line)
        self.assertIn("--part hold", command)

    def test_a_wrong_way_joint_ends_the_first_sitting_and_the_second_never_begins(self):
        """Joint 2's reading falls when it is turned forward: a mirrored servo."""
        table, folder = Table(self), self.tmp()
        table.turned[2] = -230
        table.sit(1, folder)
        self.assertIn("order", table.said[-1])
        before = len(table.programs)
        for number in (2, 3, 4):
            self.assertEqual(table.sit(number, folder), 1)
        self.assertEqual(self.ran(table)[before:], [], "no program that energises the arm ran")
        found = {e["constant"]: p for e, _r, p in values.propose(records.load(folder), "V1-TEST")}
        self.assertEqual((found["JOINT_SIGNS"].word, found["JOINT_SIGNS"].value), (values.STOP, [1, -1, 1, 1, 1, 1]))

    def test_a_question_he_does_not_know_stops_him(self):
        table = Table(self)
        with self.assertRaises(Lost):
            table.answer("Is the moon out? ")
        table.bus.servo(1).reg[40] = 1
        with self.assertRaises(Lost):
            table.answer(before.changes({"power": "on"}, {"sw1": sitting.ESP32})[0].question("on"))

    def test_a_trial_of_another_day(self):
        """The P-16 value set, everything unplugged, the sitting started again: each plug has its word, and the old value is back at the first try. In
        the same hour, with everything still plugged in, the value is still there when it is put back."""
        for another_day in (True, False):
            with self.subTest(another_day=another_day):
                table, folder = Table(self), self.tmp()
                seed(self, folder)
                table.at = sitting.USB
                table.sw1(True)
                self.assertEqual(table.start(["trial_registers.py", "set", "p16", "--bench", "--port", "COM6", "--arm-serial", "V1-TEST", "--records-dir", folder]), 0)
                self.assertEqual([s.reg[21] for s in table.bus.servos], [16] * 6)
                table.said.clear(), table.prompts.clear(), table.programs.clear()
                if not another_day:
                    table.unplugs = table.lie                   # ``sit`` begins with an empty table
                    table.power = lambda on, *a, real=table.power: real(on, *a) if table.prompts else None
                table.answers["go starts it"] = "q"
                self.assertEqual(table.sit(3, folder), 1)
                self.assertEqual([(argv[1], code) for argv, code in table.programs], [("restore", 0)], "".join(table.said)[-900:])
                self.assertNotIn("STOPPED", "".join(table.said))
                self.assertIsNone(trial.note(folder))
                self.assertEqual([s.reg[21] for s in table.bus.servos], [32] * 6)
                (note,) = trial.closed(folder)
                self.assertEqual(set(note["found_at_restore"].values()), {32 if another_day else 16}, "a run made with it counts only in the second case")

    def test_a_program_broken_off_leaves_an_arm_that_stands(self):
        """Ctrl+C in the checklist: the next word is a hand under the forearm and the 12 V off, and never „Lies the arm limp?"."""
        table, folder = Table(self), self.tmp()
        seed(self, folder)
        stood = []

        def go(t, _prompt):
            name = next(s for s in reversed(t.said) if "NEXT: " in s).split("NEXT: ")[1].split(",")[0]
            return "s" if name != "checklist" else "q" if stood else "go"

        def off(t, prompt):
            if t.programs and not stood:
                stood.append([t.bus.torque(sid) for sid in range(1, 7)])
                self.assertIn("it falls now: first a hand under its forearm. Then 12 V off", prompt)
        table.answers = {"go starts it": go, "Which joint moved": KeyboardInterrupt, "Type off and Enter": off, "next goes on with the next step": "r"}
        self.assertEqual(table.sit(3, folder), 1)
        self.assertEqual((table.programs[-1][0][0], table.programs[-1][1], stood), ("hil_checklist.py", 130, [[1] * 6]))
        after = [p for p in table.prompts[table.prompts.index(next(p for p in table.prompts if "Which joint moved" in p)) + 1:]]
        self.assertIn("next goes on", after[0])
        self.assertEqual([keyboard.WORD.search(p).group(1) for p in after[1:] if "when that is so" in p], ["off", "usb", "arm", "esp32", "12v"])
        self.assertNotIn("Lies the arm limp? Then", "".join(after))
        self.assertEqual(table.watch.wrong, [])

    def test_what_he_forgets_is_asked_about_and_never_judged(self):
        """„12v" typed, and the plug lies beside the HAT; the cable of the arm not pushed in: no servo answers. That is a question, and no record
        says anything of the arm. (Every other program: ``test_native_bench_fences.py``.)"""
        for forgotten, steps in (("12v", {"order", "registers"}), ("arm", {"order"})):
            with self.subTest(forgotten=forgotten):
                table, folder = Table(self), self.tmp()
                table.forgets = (forgotten,)

                def go(t, _prompt, steps=steps):
                    name = next(s for s in reversed(t.said) if "NEXT: " in s).split("NEXT: ")[1].split(",")[0]
                    if name not in steps:
                        return "s"
                    if t.sits and t.has_power:
                        t.power(False)
                    return "go"

                def puts_right(t, _prompt):
                    t.plugged = True
                    t.power(True)
                    return "again"
                table.answers["go starts it"], table.answers["servo answers"] = go, puts_right
                table.sit(1, folder)
                asked = [p for p in table.prompts if "servo answers" in p]
                self.assertEqual(len(asked), len(steps), asked)
                self.assertTrue(all("That is a question to you, and no result" in p and "Is the 12 V on?" in p for p in asked))
                docs = records.load(folder)
                self.assertEqual([d["gate"] for d in docs if d["verdict_by_script"] == "fail"], [], docs)
                self.assertTrue({"VR1", "VR3"} <= {d["gate"] for d in docs})


if __name__ == "__main__":
    unittest.main()
