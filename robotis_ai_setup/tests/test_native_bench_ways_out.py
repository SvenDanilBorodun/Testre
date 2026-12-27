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
import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase, patient  # noqa: E402
from native_bench_hat import BenchCase, CablePort, G, S, SimClock, moves_unasked  # noqa: E402
from native_bench_play import Table  # noqa: E402

import hil_checklist  # noqa: E402
import sitting  # noqa: E402
from lib import announce, bench_arm, hat_arm, keyboard, record, records  # noqa: E402
from lib.hat_arm import convert  # noqa: E402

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

    def left_as_told(self, table, waits=False, sentence=hat_arm.HOLDS_ALONE):
        """The arm stands and it was said, or it is limp; ``waits``: five minutes later it is."""
        if any(self.torqued(table)):
            self.assertIn(sentence, "".join(table.said))
            if waits:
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
                    table.answers[""] = stop
                    code = self.start(table)
                    doc = self.doc()
                    if k == 0:
                        self.assertIsNone(doc, "nothing had moved")
                    elif k < len(whole.prompts) - 1:
                        self.assertEqual((doc["verdict_by_script"], code), ("no_bar", 130))
                        self.assertEqual(doc["summary"]["ended_by"], "Ctrl+C" if how is KeyboardInterrupt else doc["summary"]["ended_by"])
                    else:
                        self.assertEqual(doc["verdict_by_script"], "pass", "only the last question was left")
                    self.left_as_told(table)

    def test_ctrl_c_in_a_motion(self):
        table = self.table()
        table.answers["Joint 4 turns back"] = lambda t, _p: t.plan.append((t.clock.now_us + 900_000, self.interrupt)) or "back"
        code = self.start(table)
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"]), (130, "no_bar"))
        self.assertIn("minus", doc["summary"]["not_run"])
        self.left_as_told(table)

    def test_ctrl_c_at_the_last_question_of_x2(self):
        """It asks before it works the loops out, which takes minutes: his way out is open there (``free_to_leave``), and what was measured is
        worked out and recorded all the same."""
        table = self.table("bench-254")
        self.dump(self.args(records_dir=self.records_dir))
        table.answers["Type limp"] = KeyboardInterrupt
        code = self.start(table, ["x2_inner_loop.py", "--cases", "upright:6,reaching:6,folded:6", *WORDS])
        (doc,) = [d for d in records.load(self.records_dir) if d["gate"] == "X2"]
        self.assertEqual((code, list(doc["summary"]["loops"])), (130, ["6"]))
        self.assertEqual(sum("Type limp" in p for p in table.prompts), 1)
        self.left_as_told(table, waits=True)

    @staticmethod
    def interrupt():
        raise KeyboardInterrupt

    def in_motion(self, act):
        """``act(table)`` 0.9 s into the way to the second case."""
        table = self.table()
        table.answers["Joint 4 turns back"] = lambda t, _p: t.plan.append((t.clock.now_us + 900_000, lambda: act(t))) or "back"
        return table, self.start(table)

    def test_the_cable_out_of_the_computer(self):
        table, code = self.in_motion(lambda t: setattr(t, "cut", True))
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"]), (1, "fail"))
        self.assertIn("removed", " ".join(doc["summary"]["failures"]))
        self.assertEqual(doc["summary"]["cases"]["plus"]["failures"], [], "the case before it is measured")
        self.assertTrue(any(self.torqued(table)), "the board holds the arm by itself")
        self.left_as_told(table, waits=True, sentence=hat_arm.UNHEARD)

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
        self.assertEqual((code, doc["verdict_by_script"]), (0, "no_bar"), doc["summary"])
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
        """It is asked again until there is one; a word that is not the question's own moves nothing."""
        table = self.table()
        said = iter(["maybe", "", "n"] * 2)
        moved = iter(["", "vr", "yes", "vr11"])
        table.answers.update({"(y/n)": lambda _t, _p: next(said), "smallest gap": "about so", "vr11 and Enter": lambda _t, _p: next(moved)})
        code = self.start(table)
        doc = self.doc()
        self.assertEqual((code, doc["verdict_by_script"], next(said, None), next(moved, None)), (0, "pass", None, None))
        self.assertIsNone(doc["summary"]["cases"]["plus"]["gap_mm"])
        self.assertEqual(table.watch.wrong, [])

    # What is on the bus, the program and its own words, where Ctrl+C comes (s after the arm began to move)
    MOVING = {
        "the first glide": ("usb", ["pull_in_check.py"], 1.0), "the stress": ("usb", ["b2_power.py", "--profile", "stress"], 9.0),
        "the joint at the pad": ("usb", ["b2_power.py", "--profile", "blocked", "--joint", "3"], 8.0),
        "the joint pressing": ("usb", ["b2_power.py", "--profile", "blocked", "--joint", "3"], 15.0),
        "a hold away from HOME": ("usb", ["rg_h1_hold_home.py", "--part", "hold", "--hold-s", "60", "--pose", "stretched"], 6.0),
        "a hold at HOME": ("usb", ["rg_h1_hold_home.py", "--part", "hold", "--hold-s", "60"], 9.0),
        "the board's checklist": ("prod", ["hil_checklist.py", "--items", "stops-in-replay"], 9.0), "a stream": ("prod", ["b5_stall_smoothness.py"], 30.0),
        "the wrist": ("bench-50", ["vr11_joint4.py"], 8.0), "a ramp": ("bench-50", ["x1_planner.py"], 12.0),
    }

    def test_ctrl_c_in_the_middle_of_a_motion_does_what_was_said(self):
        """For every way there is of holding the arm: the sentence he read before, what the servos do then and six minutes later, the last
        words on the screen, and the record."""
        for name, (runs, argv, after_s) in self.MOVING.items():
            with self.subTest(program=name):
                table = self.table("prod" if runs == "usb" else runs)
                self.dump(self.args(records_dir=self.records_dir))
                before = len(records.load(self.records_dir))
                if runs == "usb":
                    table.at = sitting.USB
                    table.sw1(True)
                began, look = [None], table.watch.look

                def watched(t_us, began=began, look=look, after_s=after_s):
                    look(t_us)
                    if began[0] is None and any(table.watch.torque):
                        began[0] = t_us
                    if began[0] and t_us - began[0] > after_s * 1e6:
                        began[0] = 0
                        if runs == "usb":
                            raise KeyboardInterrupt
                        table.plan.insert(0, (0, self.interrupt))       # out of the board's own clock, which swallows it
                table.watch.look = watched
                table.answers["Type limp"] = lambda t, p: None if began[0] == 0 else "limp"
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = table.start([*argv, *WORDS, "--records-dir", self.records_dir])
                self.assertEqual(began[0], 0, "it was interrupted")
                self.assertIn(code, (2, 130))
                said = "".join(table.said)
                (doc,) = records.load(self.records_dir)[before:]
                self.assertNotEqual(doc["verdict_by_script"], "pass")
                self.assertFalse(records.whole(doc), "a run broken off is never a whole one")
                by = next(w for w in (announce.BOARD, announce.SERVOS, announce.ASKS) if announce.CTRL_C[w] in said)
                asks_at_home = by == announce.ASKS and name == "a hold at HOME"
                if asks_at_home:
                    self.assertIn("Type limp", table.prompts[-1], "it asks before it lets the arm go")
                    self.assertEqual(self.torqued(table), [0] * 6)
                    continue
                self.assertEqual(self.torqued(table), [1] * 6, "it holds where it stands")
                self.assertNotIn("Type limp", " ".join(table.prompts[-1:]))
                self.assertIn(hat_arm.HOLDS_ALONE if by == announce.BOARD else bench_arm.LEFT_ENERGISED, said + err.getvalue())
                self.assertEqual(by == announce.BOARD, runs != "usb")
                self.assertEqual(table.watch.wrong, [])
                table.answers.clear()
                table.watch.look = look
                table.clock.advance(1) if runs == "usb" else table.sb.advance(1)
                (table.clock if runs == "usb" else table.sb).advance(360_000_000)
                self.assertEqual(self.torqued(table), [0 if by == announce.BOARD else 1] * 6, "six minutes later")

    def test_every_program_says_in_a_sentence_that_its_port_does_not_open(self):
        """The wrong number, or the app holds it: no traceback, exit code 2, and what to look at."""
        class SerialException(OSError):
            pass

        class Serial:
            def __init__(self, *args, **_kw):
                if args and args[0]:
                    self.open()

            def open(self):
                raise SerialException("could not open port 'COM9': PermissionError(13, 'Zugriff verweigert', None, 5)")

            def close(self):
                pass
        fake = types.ModuleType("serial")
        fake.Serial, fake.SerialException = Serial, SerialException
        self.records_dir = self.tmp()
        args = self.args(records_dir=self.records_dir)
        self.dump(args)
        self.loops(args, "plans its goals")
        rig = dict(sitting.BY_HAND, arm_serial="V1-TEST", board_port="COM9", servo_port="COM9", leader_port="COM9", records_dir=self.records_dir, supply="t", pc_model="t",
                   os_build="t", cpu="t", ram_gb=8.0, power="mains")
        tried = set()
        with mock.patch.dict(sys.modules, {"serial": fake}), mock.patch.object(hat_arm, "CONNECT_S", 0.2), \
                mock.patch.object(keyboard, "KEYBOARD", types.SimpleNamespace(ask=patient(), listen=lambda: None, drain=list)):
            for step in sitting.every_step().values():
                argv = sitting.command_of(step, rig, step.left([], rig))
                key = (argv[0], argv[1] if argv[0] == "trial_registers.py" else "")
                if key in tried or "--manual" in argv or "--trial" in argv or argv[0].startswith(("x3", "x12", "b12", "b13", "b6_fit")):
                    continue                          # C0 and B6's evaluation open no port; the pair's port is the arm link's own process
                tried.add(key)
                out = io.StringIO()
                with self.subTest(program=" ".join(argv[:3])), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = importlib.import_module(argv[0][:-3]).main(argv[1:])
                    self.assertEqual(code, 2, out.getvalue()[-300:])
                    self.assertRegex(out.getvalue(), r"STOPPED: .*(COM9|does not open)")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(importlib.import_module("b3_port_open_reset").main(["--port", "COM9", "--records-dir", self.records_dir]), 2)
        self.assertGreater(len(tried), 24)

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
                spare = tempfile.mkdtemp(prefix="bench_spare_")
                self.addCleanup(shutil.rmtree, spare, True)

                def write(folder, doc, files, full=full):
                    if full[0] and os.path.abspath(folder).startswith(os.path.abspath(self.records_dir)):
                        raise OSError(errno.ENOSPC, "No space left on device")
                    return real(folder, doc, files)

                def room(_table, _prompt, full=full, makes_room=makes_room):
                    full[0] = not makes_room
                    return "" if makes_room else "n"
                table.answers["Make room"] = room
                with mock.patch.object(record, "_write_folder", write), mock.patch.object(record.tempfile, "gettempdir", lambda spare=spare: spare):
                    code = self.start(table)
                said = "".join(table.said)
                if makes_room:
                    self.assertEqual((code, self.doc()["verdict_by_script"]), (0, "pass"), said[-600:])
                else:
                    self.assertEqual(code, 2, said[-600:])
                    (kept,) = [os.path.join(d, f) for d, _s, files in os.walk(spare) for f in files if f == "record.json"]
                    self.assertIn(os.path.dirname(kept), said)
                    with open(kept, encoding="utf-8") as fh:
                        self.assertEqual(json.load(fh)["gate"], "VR11")
                self.left_as_told(table)

    def test_a_program_that_is_killed_leaves_its_cases(self):
        """The computer dies after the first case: the next run of any program finds what was measured."""
        table = self.table()

        class Died(BaseException):
            pass
        real = record.Keeper.save

        def save(keeper, summary, tables):
            real(keeper, summary, tables)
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


class AfterThePortWasGone(BenchCase):
    """His hand was at the cable, and where it ends is at the foot of the arm."""

    def back_again(self):
        """(the board, an arm at HOME whose port has been gone and is back, the board's clock when it went)."""
        sb, cable = self.board(), {"out": False, "pull_at": 1 << 62}
        arm = hat_arm.HatArm(lambda: CablePort(sb, cable), clock=SimClock(sb), say=lambda _text: None)
        self.addCleanup(arm.disconnect)
        arm.connect()
        arm.ready()
        arm.must("MODE", mode=G.MODE_SETPOINT, reserved=0)
        arm.rows = hat_arm.stream_rows(8.0, arm.clock.now())
        cable["pull_at"] = sb.now_us + 500_000
        with self.assertRaises(OSError):
            arm.run(2.0)
        sb.advance(2_000_000)                            # no hand and no Windows is faster; the board has stopped the arm by itself
        cable.update(out=False, pull_at=1 << 62)
        return sb, arm, cable["out_at"]

    def test_nothing_moves_the_arm_before_a_typed_word(self):
        sb, arm, out_at = self.back_again()
        arm.run(0.5)                                     # not what was left of the stream either
        arm.connect()
        row = convert.traj_frames([(0, arm.state()["goal"])])[0]
        for name, fields in (("ENERGISE", {}), ("TRAJ", row), *(("MODE", {"mode": m, "reserved": 0}) for m in (G.MODE_SETPOINT, G.MODE_TELEOP))):
            with self.subTest(command=name), self.assertRaisesRegex(hat_arm.PortGone, "nobody has typed a word"):
                arm.do(name, **fields)
        self.assertEqual(moves_unasked(sb, out_at, []), [])
        for name, fields in (("CLEAR_LATCH", {"mask": 0x7FF}), ("STOP", {"kind": G.STOP_KIND_HOLD_COMMANDED, "reserved": 0}), ("MODE", {"mode": G.MODE_HOLD, "reserved": 0})):
            with self.subTest(command=name):
                self.assertEqual(arm.do(name, **fields), "ok", "what stops it goes out at any time")
        words = ["", "y", "home"]
        arm.typed(lambda _question: words.pop(0), hat_arm.AFTER_THE_CABLE)
        self.assertEqual((words, arm.do("TRAJ", **row)), ([], "ok"))

    def test_a_port_that_is_missing_when_it_is_opened_was_gone_and_a_busy_one_was_not(self):
        """B4 gives its port away to a host that it kills. That one still has it for a moment, and nobody was at the cable; or the cable is out just then."""
        for refusal, moves in ((hat_arm.transport.PortBusy("COM5 is opened by another program"), True), (OSError("no such port"), False)):
            with self.subTest(refusal=str(refusal)):
                sb, refuses = self.board(), []

                def port(sb=sb, refuses=refuses, refusal=refusal):
                    if refuses:
                        refuses.pop()
                        raise refusal
                    return S.SoftBoardSerial(sb)
                arm = hat_arm.HatArm(port, clock=SimClock(sb), say=lambda _text: None)
                self.addCleanup(arm.disconnect)
                arm.connect()
                arm.ready()
                arm.disconnect()
                refuses += [True, True]
                arm.connect()
                self.assertEqual(refuses, [])
                if moves:
                    arm.glide_home()
                else:
                    self.assertRaisesRegex(hat_arm.PortGone, "nobody has typed a word", arm.glide_home)

    def test_what_he_had_seen_before_the_port_went_counts(self):
        sb = self.board()
        arm = hat_arm.HatArm(lambda: S.SoftBoardSerial(sb), clock=SimClock(sb), say=lambda _text: None)
        self.addCleanup(arm.disconnect)
        arm.connect()

        def one(_case):
            arm.sure("another joint moved")
            raise hat_arm.PortGone("the port does not open: no such port")
        summary, _rows = hat_arm.run_cases(arm, ["first", "second"], one, lambda: self.fail("the session is over"))
        self.assertEqual(summary["failures"], ["first: another joint moved"])
        self.assertEqual(summary["not_run"], {"first": "the port does not open: no such port", "second": "the session ended before it"})

    def test_the_checklist_asks_before_it_glides_home(self):
        _sb, arm, _out_at = self.back_again()
        arm.connect()
        asked = []
        hil_checklist.Items(arm, patient(lambda question: asked.append(question) or ""), None).standing()
        self.assertEqual(len(asked), 1)
        self.assertIn("THE ARM MOVES. It glides back to HOME", asked[0])


if __name__ == "__main__":
    unittest.main()
