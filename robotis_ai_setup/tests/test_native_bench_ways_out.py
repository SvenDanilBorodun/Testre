# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every way out of a bench program (spec B, B17): Ctrl+C at every prompt and in the middle of a motion, the cable, the 12 V, a full
disk, the wrong port, the lid, an operator who answers nonsense or takes ten minutes. Afterwards three things hold: what was
measured is in a whole record that never says „pass“, the operator has read what the arm does now, and it does that.

The programs run from their command lines on the simulated table (``native_bench_play.Table``). They share one session
(``lib/hat_arm.py``: ``main``, ``cases_run``), so two of them stand for all: VR11, whose prompts come under power, and X10."""

from __future__ import annotations

import contextlib
import errno
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase  # noqa: E402
from native_bench_play import Table  # noqa: E402

import sitting  # noqa: E402
from lib import hat_arm, record, records  # noqa: E402

WORDS = ["--bench", "--port", "COM5", "--arm-serial", "V1-TEST"]
VR11 = ["vr11_joint4.py", *WORDS]


class WaysOut(ArmCase):
    def table(self, image="bench-50", **kw):
        table = Table(self, **kw)
        table.at = sitting.ESP32
        table.flash(image)
        self.records_dir = self.tmp()
        table.answers.setdefault("(y/n)", "n")
        table.answers.setdefault("smallest gap", "4,2")
        return table

    def start(self, table, argv=VR11):
        return table.start([*argv, "--records-dir", self.records_dir])

    def doc(self):
        """The one record, whole; None without one."""
        docs = records.load(self.records_dir)
        self.assertEqual(records.damaged(self.records_dir), [])
        self.assertLessEqual(len(docs), 1)
        self.assertEqual(os.listdir(os.path.join(self.records_dir, "_open")) if os.path.isdir(os.path.join(self.records_dir, "_open")) else [], [],
                         "nothing is left open")
        return docs[0] if docs else None

    def torqued(self, table):
        return [table.bus.torque(sid) for sid in range(1, 7)]

    def left_as_told(self, table):
        """The arm stands and it was said, or it is limp."""
        said = "".join(table.said)
        if any(self.torqued(table)):
            self.assertIn(hat_arm.HOLDS_ALONE, said)
            table.sb.advance(301_000_000)
        self.assertEqual(self.torqued(table), [0] * 6, "limp by itself after five minutes")

    def test_the_run_as_it_should_be(self):
        table = self.table()
        self.assertEqual(self.start(table), 0, "".join(table.said)[-600:])
        self.assertEqual(self.doc()["verdict_by_script"], "pass")
        self.prompts = len(table.prompts)
        self.assertGreaterEqual(self.prompts, 6)

    def test_ctrl_c_and_a_closed_console_at_every_prompt(self):
        whole = self.table()
        self.start(whole)
        for how in (KeyboardInterrupt, EOFError):
            for k in range(len(whole.prompts)):
                with self.subTest(how=how.__name__, prompt=whole.prompts[k][-60:]):
                    table = self.table()

                    def stop(table_, _prompt, k=k):
                        if len(table_.prompts) == k + 1:
                            raise how()
                    table.answers = {"": stop, **table.answers}
                    code = self.start(table)
                    doc = self.doc()
                    if k == 0:
                        self.assertIsNone(doc, "nothing had moved")
                    elif k < len(whole.prompts) - 1:
                        self.assertEqual((doc["verdict_by_script"], code), ("no_bar", 2))
                        self.assertEqual(doc["summary"]["ended_by"], "Ctrl+C" if how is KeyboardInterrupt else doc["summary"]["ended_by"])
                    else:
                        self.assertEqual(doc["verdict_by_script"], "pass", "only the last question was left")
                    self.left_as_told(table)

    def test_ctrl_c_in_a_motion(self):
        table = self.table()
        table.answers["Does anything touch"] = lambda t, _p: t.plan.append((t.clock.now_us + 900_000, self.interrupt)) or "n"
        code = self.start(table)
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"]), (2, "no_bar"))
        self.assertIn("minus", doc["summary"]["not_run"])
        self.left_as_told(table)

    @staticmethod
    def interrupt():
        raise KeyboardInterrupt

    def in_motion(self, act):
        """``act(table)`` 0.9 s into the way to the second case."""
        table = self.table()
        table.answers["smallest gap"] = lambda t, _p: t.plan.append((t.clock.now_us + 900_000, lambda: act(t))) or "4,2"
        return table, self.start(table)

    def test_the_cable_out_of_the_computer(self):
        table, code = self.in_motion(lambda t: setattr(t, "cut", True))
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"]), (1, "fail"))
        self.assertIn("removed", " ".join(doc["summary"]["failures"]))
        self.assertEqual(doc["summary"]["cases"]["plus"]["failures"], [], "the case before it is measured")
        self.assertTrue(any(self.torqued(table)), "the board holds the arm by itself")
        self.left_as_told(table)

    def test_the_12_v_goes(self):
        table, code = self.in_motion(lambda t: t.power(False))
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"]), (1, "fail"))
        self.assertTrue(doc["summary"]["failures"])
        table.power(True)
        self.assertEqual(self.torqued(table), [0] * 6, "a servo that lost its power is limp")

    def test_an_answer_after_ten_minutes(self):
        """The lid was closed, or he was on the phone: the arm has gone limp by itself, the case is not done, and the next one begins from
        the start."""
        table = self.table()
        table.answers["Does anything touch"] = lambda t, _p: t.sb.advance(600_000_000) or "n"
        code = self.start(table)
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"]), (1, "no_bar"), doc["summary"])
        self.assertIn("5 minutes the board holds the arm", " ".join(doc["summary"]["not_run"].values()))
        self.assertEqual(doc["summary"]["failures"], [])
        self.left_as_told(table)

    def test_two_slow_answers_in_a_row_are_two_and_not_one(self):
        """Four minutes for each of two questions: the board hears a word between them, and nothing falls."""
        table = self.table()
        for words, said in (("Does anything touch", "n"), ("smallest gap", "4,2")):
            table.answers[words] = lambda t, _p, said=said: t.sb.advance(240_000_000) or said
        self.assertEqual(self.start(table), 0)
        self.assertEqual(self.doc()["verdict_by_script"], "pass")

    def test_nonsense_is_no_answer(self):
        table = self.table()
        table.answers.update({"(y/n)": "maybe", "smallest gap": "about so"})
        code = self.start(table)
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"], doc["summary"]["failures"]), (1, "no_bar", []))
        self.assertEqual(set(doc["summary"]["not_run"]), {"plus", "minus"})

    def test_the_wrong_port_and_no_board(self):
        for name, spoil in (("nobody answers", lambda t: setattr(t, "rom", True)), ("the port is not there", lambda t: setattr(t, "cut", True))):
            with self.subTest(port=name):
                table = self.table()
                spoil(table)
                self.assertEqual(self.start(table), 2)
                self.assertRegex("".join(table.said), "STOPPED: (no PROBE_ACK|the port does not open)")
                self.assertIsNone(self.doc())
                self.assertEqual(self.torqued(table), [0] * 6)

    def test_the_wrong_image_and_another_arm_under_power(self):
        table = self.table(image="prod")
        self.assertEqual(self.start(table, ["x10_dead_zone.py", *WORDS]), 2)
        self.assertIn("no register dump of V1-TEST yet", "".join(table.said))
        self.assertEqual(self.start(table, ["x1_planner.py", *WORDS]), 2)
        self.assertIn("needs a bench image", "".join(table.said))
        self.assertIsNone(self.doc())

    def test_a_disk_without_room_is_seen_before_anything_moves(self):
        table = self.table()
        with mock.patch.object(record.shutil, "disk_usage", lambda _p: types.SimpleNamespace(free=50_000_000)):
            code = self.start(table)
        self.assertEqual((code, table.prompts), (2, []), "".join(table.said))
        self.assertRegex("".join(table.said), "MB")

    def test_a_disk_that_fills_up_meanwhile(self):
        """He is asked to make room; if he cannot, the record goes to the temporary folder and he reads where."""
        real = record._write_folder
        for makes_room in (True, False):
            with self.subTest(makes_room=makes_room):
                table, full = self.table(), [True]
                spare = tempfile.mkdtemp(prefix="bench_spare_", dir=self.records_dir + "/..")
                self.addCleanup(contextlib.suppress(OSError).__enter__)

                def write(folder, doc, files, full=full):
                    if full[0] and os.path.abspath(folder).startswith(os.path.abspath(self.records_dir)):
                        raise OSError(errno.ENOSPC, "No space left on device")
                    return real(folder, doc, files)

                def room(_table, _prompt, full=full, makes_room=makes_room):
                    full[0] = not makes_room
                    return ""
                table.answers = {"room": room, **table.answers}
                with mock.patch.object(record, "_write_folder", write), mock.patch.object(record.tempfile, "gettempdir", lambda spare=spare: spare):
                    code = self.start(table)
                said = "".join(table.said)
                if makes_room:
                    self.assertEqual((code, self.doc()["verdict_by_script"]), (0, "pass"), said[-600:])
                else:
                    self.assertEqual(code, 2, said[-600:])
                    kept = [os.path.join(d, f) for d, _s, files in os.walk(spare) for f in files if f == "record.json"]
                    self.assertEqual(len(kept), 1, said[-600:])
                    self.assertIn(os.path.dirname(kept[0]), said)
                    with open(kept[0], encoding="utf-8") as fh:
                        self.assertEqual(json.load(fh)["gate"], "VR11")
                self.left_as_told(table)

    def test_a_program_that_is_killed_leaves_its_cases(self):
        """The computer dies after the first case: the next run of any program finds what was measured."""
        table = self.table()

        class Died(BaseException):
            pass

        def die(self_, *_a, **_k):
            raise Died()
        saved = []
        real = record.Keeper.save

        def save(keeper, summary, tables):
            real(keeper, summary, tables)
            saved.append(keeper)
            if keeper.alive is not None:
                keeper.alive.close()               # what the operating system does with a dead process's lock
            raise Died()
        with mock.patch.object(record.Keeper, "save", save), self.assertRaises(Died):
            self.start(table)
        self.assertEqual(records.load(self.records_dir), [])
        found = record.adopt_open(self.records_dir)
        self.assertEqual(len(found), 1)
        doc = self.doc()
        self.assertEqual((doc["verdict_by_script"], list(doc["summary"]["cases"])), ("no_bar", ["plus"]))
        self.assertEqual(record.adopt_open(self.records_dir), [], "once")

    def test_a_run_in_another_window_is_not_taken_for_a_dead_one(self):
        table = self.table()
        real = record.Keeper.save

        def save(keeper, summary, tables):
            real(keeper, summary, tables)
            self.assertEqual(record.adopt_open(self.records_dir), [])
        with mock.patch.object(record.Keeper, "save", save):
            self.assertEqual(self.start(table), 0)
        self.assertEqual(self.doc()["verdict_by_script"], "pass")


if __name__ == "__main__":
    unittest.main()
