# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A computer that hangs while a gate runs, for a moment or all the time. How long after the last word the arm stopped is read from the board's clock
alone, so no board that stops at the wrong time passes and no right one fails, whatever the link does. Where this computer's clock does count, a
link too uneven for it costs the case its verdict: no pass, and no failure of the board."""

from __future__ import annotations

import contextlib
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase, SimClock, SlowPort, busy  # noqa: E402
from native_bench_rig import Rig  # noqa: E402
from test_native_bench_motion import Gates  # noqa: E402

from edubotics_boardproto import frame, unpack  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402

import b4_link_loss as b4  # noqa: E402
import b5_stall_smoothness as b5  # noqa: E402
import hil_checklist as hil  # noqa: E402
import x4_jumps as x4  # noqa: E402
import x5_stops as x5  # noqa: E402
import x6_stall_at_speed as x6  # noqa: E402
from lib import hat_arm  # noqa: E402

SPEC = "generated/bp_arm_spec.h"


def late(ms):
    """A board whose second lasts so much longer, for the heartbeats and for a stream's rows."""
    return [(SPEC, f"#define BP_T_{name}_US 1000000", f"#define BP_T_{name}_US {1_000_000 + 1000 * ms}") for name in ("LINK", "STREAM")]


@contextlib.contextmanager
def noisy(when):
    """The measurement of the link as it is, and too uneven a link where ``when(its number)`` says so. It gives the commands that move the arm
    behind such a link, but for the ways HOME."""
    Arm = hat_arm.HatArm
    compare_, do_, home_, count, on_its_way, moved = Arm.compare_clocks, Arm.do, Arm.glide_home, [], [], []

    def compare(arm, *a, **kw):
        compare_(arm, *a, **kw)
        count.append(True)
        if when(len(count)):
            arm.uneven = "the link is uneven by 175 ms, 5 are the most"

    def do(arm, name, **fields):
        if (name == "TRAJ" or name == "MODE" and fields["mode"] != hat_arm.G.MODE_HOLD) and not on_its_way and count and arm.uneven:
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


class ByTheBoardsClock(BenchCase):
    """Boards that are early, right and late, on computers that hang two and seven times a second, and on a slow one."""
    LINKS = ((2.0, 0), (7.0, 0), (0.0, 15_000))
    WRONG = (-100, -30, -15, 20, 30, 60, 120, 180, 220)

    def boards(self):
        yield 0, None
        yield from zip(self.WRONG, self.broken_cores([late(ms) for ms in self.WRONG]))

    def test_b4(self):
        cases = ("glide:suspend-2.0", "replay:suspend-2.0")
        for ms, core in self.boards():
            for seed, (hangs, slower_us) in enumerate(self.LINKS):
                with self.subTest(late_ms=ms, hangs_a_second=hangs, slower_us=slower_us), mock.patch.object(b4, "CASES", cases):
                    sb = self.board(core=core)
                    verdict, doc, _said = self.bench(b4, sb, self.args(cases=list(cases)), port=busy(sb, seed, hangs, slower_us))
                    failed = [c for c in cases if any("after the last word the board heard" in f for f in doc["summary"]["cases"][c]["failures"])]
                    self.assertEqual((verdict, failed), ("fail", list(cases)) if ms else ("pass", []), doc["summary"])

    def test_the_checklist(self):
        """Its silences and its line; the commands it gives itself carry a number of their own."""
        items = ["teleop-without-rows", "rows-without-heartbeats"]
        for ms, core in self.boards():
            for seed, (hangs, slower_us) in enumerate(self.LINKS[1:]):
                with self.subTest(late_ms=ms, hangs_a_second=hangs, slower_us=slower_us):
                    rig = Rig(self, core=core)
                    _verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=items, servo_port="sim"), port=busy(rig.sb, seed, hangs, slower_us),
                                                      answer=rig.hand, servo_bus=rig.servo_bus)
                    found = [i for i in items if any("after the last word the board heard" in f for f in doc["summary"]["cases"][i]["failures"])]
                    self.assertEqual(found, items if ms else [], doc["summary"]["failures"])
                    self.assertFalse(set(items) & set(doc["summary"]["not_run"]))

    def test_a_state_that_got_lost(self):
        """The one that shows the command may be the cycle after: then nobody knows, and the word is said once more."""
        arm = hat_arm.HatArm(lambda: None)

        def heard(*cycles):
            arm.heard = [(0.0, "STATE", {"board_us": 10_000 * c, "last_cmd_id": 7 if c >= 5 else 6}) for c in cycles]
            return arm.taken(7)
        self.assertEqual(heard(3, 4, 5, 6), 50_000)
        self.assertEqual([heard(3, 4, 6, 7), heard(3, 4), heard(5, 6)], [None] * 3)

    def test_the_command_goes_ahead_of_the_word_in_the_same_write(self):
        """Behind it, the word could have come a cycle before the one that is counted from, and a right stop would look 10 ms early. The simulated line brings both
        at once, so this is looked at where they are written."""
        sb, writes = self.board(), []

        class Port(S.SoftBoardSerial):
            def write(self, data):
                writes.append([unpack(packet)[0] for packet in frame.StreamDecoder().feed(bytes(data))])
                return super().write(data)
        arm = hat_arm.HatArm(lambda: Port(sb), clock=SimClock(sb), say=lambda _text: None)
        with arm:
            arm.connect()
            arm.ready()
            writes.clear()
            arm.last_heartbeat_taken()
            self.assertEqual(writes[0], ["CLEAR_LATCH", "HEARTBEAT", "DIAG_ECHO"])
            arm.beating, arm.marked = True, True
            writes.clear()
            arm.run(0.2)
            self.assertEqual({tuple(w) for w in writes}, {("CLEAR_LATCH", "HEARTBEAT")})
            arm.marked = False
            arm.must("MODE", mode=hat_arm.G.MODE_TELEOP, reserved=0)
            arm.rows = hat_arm.stream_rows(1.0, arm.clock.now(), teleop=True)
            arm.run(0.2)
            writes.clear()
            arm.last_row_taken()
            self.assertIn(["CLEAR_LATCH", "SETPOINT", "DIAG_ECHO"], writes)
            arm.torque_mask = 0

    def test_a_leader_whose_row_came_first(self):
        """In TELEOP the board also counts from the last row. One follows the last heartbeat, or that count would end first."""
        sb = self.board()
        arm = hat_arm.HatArm(busy(sb, 1, 0), clock=SimClock(sb), say=lambda _text: None)
        with arm:
            arm.connect()
            arm.ready()
            for after_s in (0.5 + k / 1000 for k in range(10)):       # every phase of the row before
                arm.must("MODE", mode=hat_arm.G.MODE_TELEOP, reserved=0)
                arm.rows = hat_arm.stream_rows(3.0, arm.clock.now(), teleop=True)
                arm.run(after_s)
                word = arm.silence(1.1)
                self.assertGreater(arm.sent[-1][0], arm.last_heartbeat)
                stop = next(f for f in hat_arm.newest_motion(arm.ring()) if f["latch_mask"])
                self.assertEqual(b4.moment(stop["board_us"], word)[1], [])
                arm.clear_latches()
            arm.torque_mask = 0

    def test_a_board_late_by_a_cycle_is_found_in_every_five_stops(self):
        """In one stop 12 ms are seen one time in five: the board looks once a cycle."""
        self.assertEqual(b4.all_late([101] * 5)[0][:52], "every one of 5 stops began in cycle 101 after the la")
        for right in ([101] * 4, [101, 101, 100, 101, 101, 101], []):
            self.assertEqual(b4.all_late(right), [])

    def test_the_moment(self):
        T = 5_000_000
        for after_us, right in ((1_000_000, True), (1_010_000, True), (998_000, True), (1_012_500, True), (990_000, False), (1_020_000, False), (1_016_000, False),
                                (994_000, False)):
            self.assertEqual(b4.moment(T + after_us, T)[1] == [], right, after_us)
        self.assertEqual(b4.moment(T + 1_050_000, (T, T + 50_000))[1], [], "another heartbeat may have arrived")
        self.assertEqual(b4.moment(T + 1_050_000, (T, T + 30_000))[1], ["the stop began 1.0500 s after the last word the board heard"])
        self.assertEqual(b4.moment(T + 980_000, (T, T + 50_000))[1], ["the stop began 0.9800 s after the last word the board heard"])


class Hangs:
    """The computer stands still for ``seconds``, ``after_s`` into the first motion that begins once it is ``armed``: the port's reads and writes wait, the
    board goes on."""

    def __init__(self, sb, after_s, seconds):
        self.sb, self.after_s, self.seconds, self.armed, self.at_us, self.done = sb, after_s, seconds, True, None, False

    def __call__(self):
        hang = self

        class Port(S.SoftBoardSerial):
            def write(self, data):
                if hang.armed and hang.at_us is None and any(unpack(p)[0] in ("TRAJ", "MODE") for p in frame.StreamDecoder().feed(bytes(data))):
                    hang.at_us = hang.sb.now_us + hang.after_s * 1e6
                return super().write(data)

            def read(self, size=1):
                if not hang.done and hang.at_us is not None and hang.sb.now_us >= hang.at_us:
                    hang.done = True
                    hang.sb.advance(int(hang.seconds * 1e6))
                return super().read(size)
        return Port(self.sb)


class AnExcuseNamesItsCause(BenchCase):
    """A computer that stood still excuses what comes of it, a board that stopped because it heard nothing, and nothing else."""
    WRONG = {"never stops": (late(20_000), "the arm did not stop"), "60 ms late": (late(60), "after the last word the board heard"),
             "a servo lets go in the stop": ([("kernel.c", "        k->latch = (uint16_t)(k->latch | L_LINK_LOST);\n",
                                               "        k->latch = (uint16_t)(k->latch | L_LINK_LOST);\n        k->torque_mask = 0x1F;\n")], "a servo let go")}

    def test_a_wrong_board_fails_all_the_same(self):
        for (name, (_fault, words)), core in zip(self.WRONG.items(), self.broken_cores([fault for fault, _words in self.WRONG.values()])):
            with self.subTest(board=name), mock.patch.object(b4, "CASES", ("glide:again-1",)):
                sb = self.board(core=core)
                hang = Hangs(sb, 0.2, 0.35)
                real = hat_arm.HatArm.stand
                hang.armed = False                                             # not on the first way HOME

                def stand(arm, *args, real=real, hang=hang, **kw):
                    real(arm, *args, **kw)
                    hang.armed = True
                with mock.patch.object(hat_arm.HatArm, "stand", stand):
                    verdict, doc, _said = self.bench(b4, sb, self.args(cases=["glide:again-1"]), port=hang)
                self.assertTrue(hang.done)
                self.assertEqual(verdict, "fail", doc["summary"])
                self.assertIn(words, " ".join(doc["summary"]["failures"]))
                self.assertIn("glide:again-1", doc["summary"]["cases"], "with its numbers")

    def test_his_own_word_stands(self):
        """He sees another joint move than the one the board named, or that the claw is stiff; and the computer had hung for a moment."""
        for item in ("one-joint-at-a-time", "limp-claw"):
            with self.subTest(item=item):
                rig = Rig(self)
                hang = Hangs(rig.sb, 0.2, 0.35)

                def wrong(prompt, rig=rig):
                    said = rig.hand(prompt)
                    return "n" if "(y/n)" in prompt else str(int(said) % 6 + 1) if said.strip().isdigit() else said
                verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=[item], servo_port="sim"), port=hang, answer=wrong, servo_bus=rig.servo_bus)
                self.assertTrue(hang.done)
                self.assertEqual((verdict, item in doc["summary"]["cases"], "excused" in doc["summary"]), ("fail", True, False), doc["summary"])

    def test_what_is_excused_stays_in_the_record(self):
        """A second and a third without a word, in a motion that should have gone on: the arm stops, as it must."""
        sb = self.board()
        hang, real = Hangs(sb, 0.2, 1.3), b4.one_case
        hang.armed = False

        def one_case(*args, **kw):
            hang.armed = True
            return real(*args, **kw)
        with mock.patch.object(b4, "CASES", ("glide:suspend-0.5",)), mock.patch.object(b4, "one_case", one_case):
            verdict, doc, _said = self.bench(b4, sb, self.args(cases=["glide:suspend-0.5"]), port=hang)
        excused = doc["summary"]["excused"]["glide:suspend-0.5"]
        self.assertEqual((verdict, doc["summary"]["uneven"]), ("no_bar", ["glide:suspend-0.5"]))
        self.assertRegex(excused["why"], r"^this computer said nothing for 1\.\d s, and the board stopped a second after its last word, as it must$")
        self.assertIn("a host away for less than a second latched ['link_lost']", excused["failures"])
        self.assertTrue(excused["numbers"]["stopped"])

    def stood_still(self, program, cases, case, after_s, seconds, core=None):
        """(the summary, the port that hung) of ``case``, in which this computer stands still once, ``after_s`` into its first motion."""
        rig = Rig(self, core=core)
        hang = Hangs(rig.sb, after_s, seconds)
        hang.armed, real = False, hat_arm.run_cases

        def run_cases(arm, names, one, *more, **kw):
            def begins(name):
                hang.armed = hang.armed or name == case
                return one(name)
            return real(arm, names, begins, *more, **kw)
        asked = {"items": cases, "servo_port": "sim"} if program is hil else {"cases": cases}
        hands = dict(answer=rig.hand, servo_bus=rig.servo_bus) if program is hil else {}
        with mock.patch.object(hat_arm, "run_cases", run_cases), contextlib.nullcontext() if program is hil else mock.patch.object(program, "CASES", tuple(cases)):
            _verdict, doc, _said = self.bench(program, rig.sb, self.args(**asked), port=hang, **hands)
        self.assertTrue(hang.done, "it never stood still")
        return doc["summary"]

    def test_what_follows_from_the_stop_is_excused_with_it(self):
        """The arm stops because this computer stood still. That the rows are refused then, that the arm had stopped before it was asked to, that the memory does not
        hold the whole run: all of it comes of that. On a right board it was „something failed: call the build session"."""
        for program, cases, case, moments in ((b4, ["setpoint"], "setpoint", (0.5, 6.0, 14.0)), (b5, ["stream:0", "stream:250"], "stream:250", (1.5, 4.0)),
                                              (hil, ["stops-in-glide"], "stops-in-glide", (0.4, 0.9)), (hil, ["stops-in-teleop"], "stops-in-teleop", (0.4, 0.9))):
            for after_s in moments:
                with self.subTest(case=case, after_s=after_s):
                    summary = self.stood_still(program, cases, case, after_s, 1.3)
                    self.assertEqual(summary["failures"], [])
                    self.assertTrue(case in summary["cases"] or "as it must" in summary["not_run"][case], summary["not_run"])

    def test_rows_that_come_again_late(self):
        """Less than a second, so the board goes on: the goal jumps to the newest row and the arm runs behind it. A right board, and no word against its servos."""
        for program, cases, case, after_s in ((b5, ["stream:0", "stream:250"], "stream:250", 1.5), (hil, ["stops-in-teleop"], "stops-in-teleop", 0.25)):
            with self.subTest(case=case):
                summary = self.stood_still(program, cases, case, after_s, 0.7)
                self.assertEqual(set(summary["failures"]) - set(summary.get("timed", ())), set())

    def test_what_no_stop_brings_about_counts_all_the_same(self):
        servo = self.broken_cores([self.WRONG["a servo lets go in the stop"][0]])[0]
        summary = self.stood_still(b4, ["glide:suspend-2.0"], "glide:suspend-2.0", 0.4, 1.3, core=servo)
        of_the_case = [f for f in summary["failures"] if not f.startswith("after ")]
        self.assertEqual((len(of_the_case), "a servo let go" in of_the_case[0]), (1, True), summary["failures"])
        self.assertIn("glide:suspend-2.0", summary["excused"], "and what else it showed is no word about the board")

        arm = hat_arm.HatArm(lambda: None, say=lambda _text: None)
        arm.link, arm.clock = object(), types.SimpleNamespace(now=lambda: 0.0)
        arm.went_silent = lambda since=0: "this computer said nothing for 1.3 s, and the board stopped a second after its last word, as it must"
        arm.rest_failures = list
        for found, left in ((["the claw did not come"], []), ([hat_arm.Certain("the operator saw joint 3 move"), "the claw did not come"], ["x: the operator saw joint 3 move"])):
            summary, _rows = hat_arm.run_cases(arm, ["x"], lambda _case, found=found: ({}, found, []), lambda: None)
            self.assertEqual((summary["failures"], summary.get("uneven", [])), (left, [] if left else ["x"]))
            self.assertEqual(summary["excused"]["x"]["failures"], ["the claw did not come"])

    def test_a_case_that_showed_nothing_wrong_was_another_one_too(self):
        """A program that only measures has no bar to miss: its numbers would be those of an arm that stood."""
        arm = hat_arm.HatArm(lambda: None, say=lambda _text: None)
        arm.link, arm.clock, arm.rest_failures = object(), types.SimpleNamespace(now=lambda: 0.0), list
        arm.went_silent = lambda since=0: "this computer said nothing for 1.3 s, and the board stopped a second after its last word, as it must"
        summary, _rows = hat_arm.run_cases(arm, ["x"], lambda _case: ({"gain": 1.0}, [], []), lambda: None)
        self.assertEqual((summary["cases"], summary["uneven"], summary["excused"]["x"]["numbers"]), ({"x": {"failures": []}}, ["x"], {"gain": 1.0}))

    def test_a_silence_that_does_not_fit_excuses_nothing(self):
        """The board's own time of the latch decides: a second after the last word, and no other latch than for want of one."""
        arm = hat_arm.HatArm(lambda: None)

        def heard(latched_at, bit="link_lost", restarted=False):
            arm.heard = [(100.0 + k / 100, "STATE", {"board_us": 5_000_000 + 10_000 * k, "latch_mask": hat_arm.LATCH[bit] if k / 100 >= latched_at else 0}) for k in range(400)]
            if restarted:
                arm.heard = [(at - 500.0, name, dict(f, board_us=f["board_us"] + 900_000_000)) for at, name, f in arm.heard] + arm.heard
            return arm.went_silent()
        arm.silences = [(100.5, 101.8)]
        self.assertIn("said nothing for 1.3 s", heard(1.5))
        self.assertIn("said nothing for 1.3 s", heard(1.5, restarted=True))
        for wrong in (0.9, 1.3, 1.7, 3.0):
            self.assertIsNone(heard(wrong), wrong)
        self.assertIsNone(heard(1.5, bit="bus_fault"))
        arm.silences = []
        self.assertIsNone(heard(1.5), "nobody was silent: the board stopped by itself")

    def test_a_board_that_takes_a_stop_too_late(self):
        """On a quiet computer. The question sent with the command comes back at once, so it is not the way there."""
        waits = "    int left = BP_KCMD_QUEUE;\n"
        slow = {"every 8th cycle": "    if (k->cycle % 8u) return;\n",
                "after 100 ms": "    static uint32_t since; if (!bp_spsc_waiting(&k->command_pos)) since = k->cycle;\n    if (k->cycle - since < 10u && k->state == S_MOVING) return;\n"}
        for name, core in zip(slow, self.broken_cores([[("kernel.c", waits, waits + code)] for code in slow.values()])):
            with self.subTest(board=name):
                rig = Rig(self, core=core)
                verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["stops-in-glide"], servo_port="sim"), port=busy(rig.sb, 3, 0), answer=rig.hand, servo_bus=rig.servo_bus)
                self.assertEqual((verdict, doc["summary"].get("uneven")), ("fail", None), doc["summary"])
                self.assertRegex(" ".join(doc["summary"]["failures"]), r"the arm began to stop \d+ ms after the command had arrived, 20 is the most")


class TheLastWord(BenchCase):
    def arm(self, sb, port=None):
        arm = hat_arm.HatArm(port or (lambda: S.SoftBoardSerial(sb)), clock=SimClock(sb), say=lambda _text: None)
        self.addCleanup(arm.disconnect)
        arm.connect()
        return arm

    def test_it_comes_at_any_moment_of_the_boards_cycle(self):
        """The loop wakes when a STATE arrives, and behind a steady link that is always the same moment."""
        sb = self.board()
        arm, at = self.arm(sb), []
        for _ in range(24):
            arm.run(0.1)
            arm.last_heartbeat_taken()
            at.append(round(arm.last_heartbeat * 1e6) % hat_arm.TICK_US)
            arm.beating = True
        self.assertGreater(max(at) - min(at), hat_arm.TICK_US // 2, at)

    def test_what_the_board_said_while_this_computer_stood_still_is_read(self):
        """The answer lay in the port, the second was over, and „no answer came" was the board's fault."""
        sb = self.board()
        arm, real = self.arm(sb), hat_arm.HatArm._listen

        left = [True]

        def listen(arm_):
            if left and arm_.last_command:                 # it stands still before it reads
                left.pop()
                sb.advance(1_300_000)
            else:
                real(arm_)
        with mock.patch.object(hat_arm.HatArm, "_listen", listen):
            self.assertEqual(arm.do("CLEAR_LATCH", mask=0), "ok")
        self.assertEqual(left, [])

    def test_a_part_of_the_boards_memory_that_got_lost(self):
        """It says how many it sent. Fewer that arrive are the way here, and no hole in what it remembers."""
        sb = self.board()
        arm, real = self.arm(sb), hat_arm.HatArm._listen
        arm.run(1.0)

        def listen(arm_):
            real(arm_)
            arm_.heard[:] = [one for one in arm_.heard if one[1] != "DIAG_STATE_RING_ITEM" or one[2]["index"] % 40]
        self.assertTrue(arm.ring())
        with mock.patch.object(hat_arm.HatArm, "_listen", listen), self.assertRaisesRegex(hat_arm.Uneven, "three times a part of the board's memory got lost on the way"):
            arm.ring()


class LineAndWire(SlowPort):
    """The port with its DTR, which pulls the BOOT key's line."""
    dtr = property(lambda self: self.sb.io0_low, lambda self, low: setattr(self.sb, "io0_low", bool(low)))


class NoneJudged:
    def none_judged(self, summary, cases, moved):
        self.assertEqual([f for f in summary["failures"] if "uneven" in f], [], "the noise is this computer's, not the board's")
        for case in cases:
            self.assertIn("the link is uneven by 175 ms", summary["not_run"].get(case, "judged"), case)
        self.assertEqual(summary.get("uneven", []), list(cases), "and the sitting can tell it from everything else that was not done")
        self.assertEqual(moved, [], "the arm moves for nothing")


class Programs(NoneJudged, BenchCase):
    def test_only_the_rows_of_b4_rest_on_this_computers_clock(self):
        """One noisy moment costs one case; the arm stands on, the next measurement is a quiet one, and the program goes on."""
        cases = ["glide:suspend-2.0", "setpoint", "replay:suspend-2.0"]
        with noisy(lambda k: k == 2) as moved, mock.patch.object(b4, "CASES", tuple(cases)):
            verdict, doc, _said = self.bench(b4, self.board(), self.args(cases=cases))
        self.none_judged(doc["summary"], ["setpoint"], moved)
        self.assertEqual((verdict, doc["summary"]["failures"], list(doc["summary"]["not_run"])), ("no_bar", [], ["setpoint"]))

    def test_b5(self):
        cases = ("stream:0", "replay:0", "stream:500")
        with noisy(lambda k: k > 1) as moved, mock.patch.object(b5, "CASES", cases):
            verdict, doc, _said = self.bench(b5, self.board(), self.args())
        self.none_judged(doc["summary"], cases[2:], [name for name in moved if name == "MODE"])
        self.assertEqual((verdict, doc["summary"]["failures"], list(doc["summary"]["not_run"])), ("no_bar", [], ["stream:500"]),
                         "a replay is judged on the board's own clock")

    def test_a_replay_needs_no_comparison_at_all(self):
        with noisy(lambda _k: True) as moved, mock.patch.object(b5, "CASES", ("replay:0", "replay:500")), \
                mock.patch.object(hat_arm.HatArm, "board_time", lambda *_a: self.fail("a time by this computer's clock")):
            verdict, doc, _said = self.bench(b5, self.board(), self.args())
        self.assertEqual((verdict, doc["summary"]["failures"], set(moved)), ("pass", [], {"TRAJ"}))

    def test_b5_without_its_yardstick(self):
        """The streams with a stall are measured against the one without: when that one was not done they are not either. It was a ``KeyError``, and the arm stood."""
        cases = ("replay:0", "stream:0", "stream:100", "stream:500", "replay:500")
        with noisy(lambda k: k == 2), mock.patch.object(b5, "CASES", cases):
            verdict, doc, _said = self.bench(b5, self.board(), self.args())
        self.assertEqual((verdict, doc["summary"]["failures"], sorted(doc["summary"]["not_run"])), ("no_bar", [], ["stream:0", "stream:100", "stream:500"]))
        self.assertIn("it is measured against stream:0, which was not done", doc["summary"]["not_run"]["stream:500"])

    def test_a_board_that_shows_nothing_in_time(self):
        """120 ms each way, all the time: whether a word arrived in time nobody can say."""
        cases = ["glide:suspend-2.0"]
        sb = self.board()
        with mock.patch.object(b4, "CASES", tuple(cases)):
            verdict, doc, _said = self.bench(b4, sb, self.args(cases=cases), port=busy(sb, 1, 0, 120_000))
        self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"]["uneven"]), ("no_bar", [], cases))
        self.assertIn("8 times the board did not show within 100 ms", doc["summary"]["not_run"][cases[0]])

    def test_a_computer_that_stands_still_is_no_failure_of_the_board(self):
        """More than a second in the middle of a motion: the arm stops by itself, as it must, before the program has said its last word."""
        cases = ["glide:suspend-0.5", "glide:suspend-2.0", "replay:suspend-2.0"]
        # (its words and its numbers stay in the record: ``AnExcuseNamesItsCause``)
        for where, hangs, not_done in (("in a case", [("glide:suspend-0.5", 0.3)], cases[:1]), ("before its last word", [("glide:suspend-2.0", 0.3)], cases[1:2]),
                                       ("on the way home", [("glide:suspend-2.0", 5.5)], []), ("in a case it passes all the same", [("glide:suspend-2.0", 3.0)], [])):
            with self.subTest(where=where), mock.patch.object(b4, "CASES", tuple(cases)):
                sb = self.board()
                clock, begun, left = SimClock(sb), {}, list(hangs)
                read = S.SoftBoardSerial.read

                class Port(S.SoftBoardSerial):
                    def read(self, size=1):
                        if left and left[0][0] in begun and clock.now() > begun[left[0][0]] + left[0][1]:
                            left.pop()
                            sb.advance(1_300_000)
                        return read(self, size)
                tells = b4.tells

                def told(case, tells=tells, begun=begun, clock=clock):
                    begun.setdefault(case, clock.now())
                    return tells(case)
                with mock.patch.object(b4, "tells", told):
                    verdict, doc, said = self.bench(b4, sb, self.args(cases=cases), port=lambda sb=sb: Port(sb))
                self.assertEqual(left, [])
                self.assertEqual((doc["summary"]["failures"], list(doc["summary"]["not_run"]), doc["summary"].get("uneven", [])), ([], not_done, not_done), said)
                self.assertEqual(verdict, "no_bar" if not_done else "pass")
                self.assertEqual(any("once more" in line for line in said), where == "on the way home", "the glide that broke off is made again")

    def test_a_slow_answer_to_a_stop_is_no_verdict_and_a_late_stop_is_a_failure(self):
        for name, fault, slower_us, failed in (
                ("this computer", None, 40_000, False),
                ("the board", [("kernel.c", "static void apply(", "static bp_stop_t g_stop;\nstatic int g_late;\nstatic void apply("),
                               ("kernel.c", "    case BP_TYPE_STOP: result = cmd_stop(k, &m->u.stop); break;\n",
                                "    case BP_TYPE_STOP: g_stop = m->u.stop; g_late = 4; result = BP_RESULT_OK; break;\n"),
                               ("kernel.c", "    take_down(k); /* the frame of this cycle's goal",
                                "    if (g_late > 0 && --g_late == 0) (void)cmd_stop(k, &g_stop);\n    take_down(k); /* the frame of this cycle's goal")], 0, True)):
            with self.subTest(slow=name):
                rig = Rig(self, core=self.broken_cores([fault])[0] if fault else None)
                verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["stops-in-glide"], servo_port="sim"), port=busy(rig.sb, 3, 0, slower_us), answer=rig.hand,
                                                 servo_bus=rig.servo_bus)
                self.assertEqual((verdict == "fail", bool(doc["summary"]["failures"]), doc["summary"].get("uneven")),
                                 (True, True, None) if failed else (False, False, ["stops-in-glide"]), doc["summary"])

    def test_the_line_is_pulled_and_this_computer_hangs(self):
        """DTR carries no number: it was pulled between two words that do. A right board, whatever the link does, is never a failure."""
        ends = set()
        for seed in range(6):
            rig = Rig(self)
            _verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["dtr-alone"], servo_port="sim"), port=busy(rig.sb, seed, 7.0, port=LineAndWire), answer=rig.hand,
                                              servo_bus=rig.servo_bus)
            self.assertEqual(doc["summary"]["failures"], [], seed)
            ends.add("uneven" in doc["summary"])
        self.assertIn(False, ends)


    def test_the_line_pulled_during_a_hang(self):
        """This computer hangs for 60 ms between the first word and the line: when it was pulled nobody can say."""
        class Hangs(LineAndWire):
            def pull(self, low):
                if low:
                    SimClock(self.sb).sleep(0.06)
                self.sb.io0_low = bool(low)
            dtr = property(lambda self: self.sb.io0_low, pull)
        rig = Rig(self)
        verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["dtr-alone"], servo_port="sim"), port=busy(rig.sb, 1, 0, port=Hangs), answer=rig.hand,
                                         servo_bus=rig.servo_bus)
        self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"].get("uneven")), ("no_bar", [], ["dtr-alone"]))


class TheClocks(BenchCase):
    def compared(self, *links):
        """The arm after a comparison behind each of ``links`` (µs slower each way), 6 s apart, or what stopped it."""
        sb = self.board()
        way = [links[0]]
        arm = hat_arm.HatArm(lambda: SlowPort(sb, lambda: 1_000 + way[0], lambda: 1_000 + way[0]), clock=self.clock(sb), say=lambda _text: None)
        with arm:
            arm.connect()
            for slower_us in links:
                way[0] = slower_us
                arm.run(6.0)
                arm.compare_clocks()
        return arm

    rate = 1.0

    def clock(self, sb):
        real, rate = SimClock(sb), self.rate
        begun = real.now()
        real.now, now = lambda: begun + (now() - begun) * rate, real.now
        return real

    def test_a_link_that_becomes_slower_is_no_wrong_clock(self):
        self.assertTrue(self.compared(0, 0).clock_proven)
        arm = self.compared(0, 30_000)
        self.assertFalse(arm.clock_proven, "nor is it a proven one")
        self.assertTrue(self.compared(0, 30_000, 0).clock_proven)

    def test_a_wrong_clock_is_the_boards_failure(self):
        for rate in (0.99, 1.01):
            self.rate = rate
            with self.subTest(rate=rate), self.assertRaisesRegex(hat_arm.BenchStop, "the board's clock runs") as stop:
                self.compared(0, 0)
            self.assertNotIsInstance(stop.exception, hat_arm.NotDone)

    def test_a_question_that_gets_no_answer_in_time_is_no_failure(self):
        for slower_us, says in ((510_000, "the link is uneven: a command got no answer within a second"),
                                (499_500, "the link is uneven: 3 of 3 questions got no answer within a second")):
            with self.subTest(slower_us=slower_us):
                real = hat_arm.HatArm.do
                with mock.patch.object(hat_arm.HatArm, "do", lambda arm, name, slow=slower_us, **kw: real(arm, name, **kw) or ("ok" if slow < 500_000 else None)):
                    arm = self.compared(0, slower_us)
                self.assertEqual(arm.uneven, says)
                with self.assertRaises(hat_arm.Uneven):
                    arm.need_steady_link()

    def test_an_old_answer_is_not_taken_for_a_new_one(self):
        """``connect`` asks five times in half a second; the answers it did not wait for were counted for the first questions of the comparison, before those had
        been asked, and then a right clock was called wrong."""
        sb = self.board()
        arm = hat_arm.HatArm(lambda: SlowPort(sb, lambda: 120_000, lambda: 120_000), clock=SimClock(sb), say=lambda _text: None)
        with arm:
            arm.connect()
            arm.compare_clocks()
            self.assertGreater(arm._trip_us, 230_000)
            self.assertIsNone(arm.uneven)

    def test_one_item_that_lasts_proves_the_clock_at_its_end(self):
        """The sitting asks for what is left, and that may be one item: five minutes of silence, and the clocks compared only before it."""
        rig = Rig(self)
        _verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["idle-torque-off"], servo_port="sim"), port=rig.port, answer=rig.hand, servo_bus=rig.servo_bus)
        self.assertEqual((doc["summary"]["failures"], "idle-torque-off" in doc["summary"]["not_run"]), ([], False))
        for case in ("glide:suspend-1.0", "setpoint"):
            _verdict, doc, _said = self.bench(b4, self.board(), self.args(cases=[case]))
            self.assertEqual((doc["summary"]["failures"], case in doc["summary"]["not_run"]), ([], False))

    def test_without_a_proven_clock_no_silence_is_judged(self):
        with mock.patch.object(hat_arm, "CLOCK_SPAN_S", 1e6), mock.patch.object(b4, "CASES", ("glide:suspend-0.2", "glide:suspend-2.0")):
            verdict, doc, _said = self.bench(b4, self.board(), self.args(cases=["glide:suspend-0.2", "glide:suspend-2.0"]))
        self.assertEqual((verdict, doc["summary"]["failures"], list(doc["summary"]["not_run"])), ("no_bar", [], ["glide:suspend-2.0"]))

    def test_the_limit_itself(self):
        arm = hat_arm.HatArm(lambda: None)
        with self.assertRaisesRegex(hat_arm.Uneven, "the clocks were not compared"):
            _ = arm.jitter_us
        arm.uneven, arm.measured_jitter_us = None, 5_000
        self.assertEqual(arm.jitter_us, 5_000)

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

    def test_x6_on_a_late_board(self):
        core, = self.broken_cores([late(30)], variant=S.BENCH)
        for case in ("teleop-loss", "inference-loss"):
            summary = self.found_by(x6, "the stop began 1.0300 s after the last word the board heard", cases=[case], core=core)
            self.assertEqual(summary["cases"][case]["cycles_after"], 103)

    def test_x4_asks_about_the_jumps_that_were_made(self):
        """One noisy moment among six: he is asked about the other five, and the one that is left keeps its own question."""
        jumps, asked = [c for c in x4.CASES if c.startswith("blend:")], []

        def answer(prompt):
            asked.append(prompt)
            return "n" if "y/n" in prompt else ""
        for noisy_one in (3, len(jumps)):
            asked.clear()
            with self.subTest(noisy=jumps[noisy_one - 1]), noisy(lambda k, n=noisy_one: k == n):
                _verdict, summary = self.gate(x4, tracker=True, cases=jumps, answer=answer)
                left = jumps[noisy_one - 1]
                self.assertEqual([c for c in jumps if summary["cases"][c].get("knock") is False], [c for c in jumps if c != left])
                self.assertEqual(set(summary["not_run"]) & set(jumps), {left})
                question, = [q for q in asked if "Did the arm knock" in q]
                self.assertIn(", ".join(c.split(":")[1] for c in jumps if c != left), question)

    def test_x4_a_jump_nobody_was_asked_about_is_not_done(self):
        jumps = [c for c in x4.CASES if c.startswith("blend:")]

        def answer(prompt):
            if "Did the arm knock" in prompt:
                raise KeyboardInterrupt
            return ""
        written = []
        real = hat_arm.record.write_record
        with mock.patch.object(hat_arm.record, "write_record", lambda *a, **kw: written.append(kw["summary"]) or real(*a, **kw)), self.assertRaises(KeyboardInterrupt):
            self.gate(x4, tracker=True, cases=jumps[:2], answer=answer)
        self.assertEqual(written[-1]["not_run"].get(jumps[0]), "nobody was asked whether the arm knocked in it")


if __name__ == "__main__":
    unittest.main()
