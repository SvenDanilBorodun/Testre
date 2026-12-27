# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A computer that hangs while a gate runs, for a moment or all the time. How long after the last word the arm stopped is read from the board's clock
alone, so no board that stops at the wrong time passes and no right one fails, whatever the link does. Where this computer's clock does count, a
link too uneven for it costs the case its verdict: no pass, and no failure of the board."""

from __future__ import annotations

import contextlib
import io
import itertools
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase, CablePort, SimClock, SlowPort, busy  # noqa: E402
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
from lib import hat_arm, hat_bars, keyboard  # noqa: E402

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
            arm.beating = True
            writes.clear()
            arm.run(0.2)
            self.assertEqual({tuple(w) for w in writes}, {("CLEAR_LATCH", "HEARTBEAT")})
            arm.must("MODE", mode=hat_arm.G.MODE_TELEOP, reserved=0)
            arm.rows = hat_arm.stream_rows(1.0, arm.clock.now(), teleop=True)
            arm.run(0.2)
            writes.clear()
            arm.last_row_taken()
            self.assertIn(["CLEAR_LATCH", "SETPOINT", "DIAG_ECHO"], writes)
            arm.torque_mask = 0

    def test_the_marks_go_out_in_their_order(self):
        """The last row waits for its moment and the heartbeats go on meanwhile. A row that carried an older number than the heartbeat before it was dated to that one, up
        to 50 ms too early, and a right board was late."""
        sb, seen = self.board(), []

        class Port(S.SoftBoardSerial):
            def write(self, data):
                seen.extend(fields["cmd_id"] for name, fields in map(unpack, frame.StreamDecoder().feed(bytes(data))) if name == "CLEAR_LATCH")
                return super().write(data)
        arm = hat_arm.HatArm(lambda: Port(sb), clock=SimClock(sb), say=lambda _text: None)
        with arm:
            arm.connect()
            arm.ready()
            for after_s in (0.5 + k / 100 for k in range(8)):
                arm.must("MODE", mode=hat_arm.G.MODE_TELEOP, reserved=0)
                arm.rows = [(arm.clock.now() + 0.1 * k, fields) for k, (_due, fields) in enumerate(hat_arm.stream_rows(1.0, 0.0, teleop=True))]      # ten a second
                arm.run(after_s)
                arm.last_row_taken()
                arm.must("MODE", mode=hat_arm.G.MODE_HOLD, reserved=0)
            arm.torque_mask = 0
        self.assertEqual(seen, sorted(seen))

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
    """The computer stands still for ``seconds``, ``after_s`` into a motion that begins once it is ``armed``: the port's reads and writes wait, the
    board goes on. In the first one, or in as many as ``times`` says; ``by``: the commands that begin one."""

    def __init__(self, sb, after_s, seconds, times=1, by=("TRAJ", "MODE")):
        self.sb, self.after_s, self.seconds, self.left, self.by, self.armed, self.at_us, self.done = sb, after_s, seconds, times, by, True, None, False

    def __call__(self):
        hang = self

        class Port(S.SoftBoardSerial):
            def write(self, data):
                if hang.armed and hang.at_us is None and hang.left and any(unpack(p)[0] in hang.by for p in frame.StreamDecoder().feed(bytes(data))):
                    hang.at_us = hang.sb.now_us + hang.after_s * 1e6
                return super().write(data)

            def read(self, size=1):
                if hang.at_us is not None and hang.sb.now_us >= hang.at_us:
                    hang.done, hang.at_us = True, None
                    hang.left -= 1
                    hang.sb.advance(int(hang.seconds * 1e6))
                return super().read(size)
        return Port(self.sb)


class ACaseThisComputerHeldUp(BenchCase):
    """It tells nothing, whatever came out of it, and is run again. So a sound board does not fail by this computer and a wrong one does not pass by it."""
    IN_THE_STOP = "        latch(k, L_LINK_LOST);\n"
    WRONG = {"never stops": late(20_000), "60 ms late": late(60), "300 ms early": late(-300), "does not brake": [("kernel.c", IN_THE_STOP + "        path_decel(k);\n",
                                                                                                                IN_THE_STOP + "        hold(k, HOLD_COMMANDED);\n")]}
    LETS_GO = [("kernel.c", IN_THE_STOP, IN_THE_STOP + "        { uint8_t said; torque_off(k, 0x20u, &said); k->torque_mask = k->torque_read_mask = 0x1Fu; }\n")]

    def stood_still(self, program, cases, case, after_s, seconds, core=None, times=1, answer=None, by=("TRAJ", "MODE")):
        """(the verdict, the summary) of ``cases``: this computer stands still ``after_s`` into the first motion of ``case``, or into ``times`` motions from there on."""
        rig = Rig(self, core=core)
        hang = Hangs(rig.sb, after_s, seconds, times, by)
        hang.armed, real, rig.hang = False, hat_arm.run_cases, hang

        def run_cases(arm, names, one, *more, **kw):
            def begins(name):
                hang.armed = hang.armed or name == case
                return one(name)
            return real(arm, names, begins, *more, **kw)
        asked = {"items": cases, "servo_port": "sim"} if program is hil else {"cases": cases}
        hands = dict(answer=(lambda prompt: answer(rig, prompt)) if answer else rig.hand, servo_bus=rig.servo_bus) if program is hil else {}
        with mock.patch.object(hat_arm, "run_cases", run_cases), contextlib.nullcontext() if program is hil else mock.patch.object(program, "CASES", tuple(cases)):
            verdict, doc, _said = self.bench(program, rig.sb, self.args(**asked), port=hang, **hands)
        self.assertTrue(hang.done, "it never stood still")
        return verdict, doc["summary"]

    def test_a_right_board_never_fails_by_it(self):
        """Whatever it was doing: the rows are refused, the arm stopped before it was asked to, the goal jumps when the rows come again, the memory does not hold the whole
        run. One standstill, and the case is there in its second try."""
        for program, cases, after_s, seconds in ((b4, ["setpoint"], 0.5, 0.7), (b4, ["setpoint"], 6.0, 1.3), (b5, ["stream:0", "stream:250"], 1.5, 0.7), (b5, ["stream:0"], 1.5, 1.3),
                                                 (b4, ["glide:suspend-0.5"], 0.2, 1.3), (hil, ["stops-in-glide"], 0.4, 1.3), (hil, ["stops-in-teleop"], 0.25, 0.7),
                                                 (hil, ["rows-without-heartbeats"], 2.3, 0.35)):         # no heartbeat, no mark: there the arm's lag is not judged
            with self.subTest(case=cases[-1], after_s=after_s, seconds=seconds):
                _verdict, summary = self.stood_still(program, cases, cases[-1], after_s, seconds, by=("MODE",) if program is hil and "glide" not in cases[-1] else ("TRAJ", "MODE"))
                self.assertEqual((summary["failures"], summary["not_measured"], [c for c in cases if c in summary["not_run"]]), ([], [], []), summary.get("held_up"))
                self.assertEqual(cases[-1] in summary.get("held_up", ()), cases != ["rows-without-heartbeats"])

    def test_a_wrong_board_never_passes_by_it(self):
        """A standstill too short to touch the case: it fails at once. One that stops the arm: it fails in the next try. One in every motion: nobody knows."""
        for (name, core), (seconds, times) in itertools.product(zip(self.WRONG, self.broken_cores(list(self.WRONG.values()))), ((0.35, 1), (1.3, 1), (1.3, 10**9))):
            with self.subTest(board=name, seconds=seconds, times=times):
                verdict, summary = self.stood_still(b4, ["glide:again-1"], "glide:again-1", 0.2, seconds, core=core, times=times)
                if times == 1:
                    self.assertEqual((verdict, bool(summary["failures"]), summary["not_measured"]), ("fail", True, []), summary)
                    self.assertEqual("held_up" in summary, seconds > 1, summary)
                else:
                    self.assertNotEqual(verdict, "pass")
                    self.assertTrue(summary["failures"] or summary["not_measured"], summary)

    def test_a_computer_that_does_it_again_and_again(self):
        """Three tries, and it is not measured. No failure of the board, and nothing that says it was right."""
        verdict, summary = self.stood_still(b4, ["glide:suspend-0.5", "replay:suspend-0.5"], "glide:suspend-0.5", 0.2, 1.3, times=10**9)
        self.assertEqual((verdict, summary["failures"], summary["not_measured"]), ("no_bar", [], ["glide:suspend-0.5", "replay:suspend-0.5"]))
        for case in summary["not_measured"]:
            self.assertRegex(summary["not_run"][case], r"^NOT MEASURED.*: the board heard nothing for 1\.\d\d s, and this computer said nothing")

    def test_a_standstill_in_a_cases_last_moment(self):
        """The board has not shown the next heartbeat yet when the case is judged."""
        sb, tries = self.board(), []
        arm = hat_arm.HatArm(lambda: S.SoftBoardSerial(sb), clock=SimClock(sb), say=lambda _text: None)

        def one(_case):
            tries.append(True)
            arm.start(arm.leg(b4.GLIDE_TARGET, 3.0))
            arm.run(0.5)
            if len(tries) == 1:
                sb.advance(1_300_000)
                return {}, ["the arm did not come to rest"], []
            return {}, [], []
        with arm:
            arm.connect()
            arm.ready()
            summary, _rows = hat_arm.run_cases(arm, ["x"], one, lambda: (arm.clear_latches(), arm.glide_home()))
            arm.torque_mask = 0
        self.assertEqual((summary["failures"], summary["not_run"], len(tries)), ([], {}, 2))

    def test_what_no_silence_brings_about_fails_at_once(self):
        servo = self.broken_cores([self.LETS_GO])[0]
        for times in (1, 10**9):
            verdict, summary = self.stood_still(b4, ["glide:suspend-2.0"], "glide:suspend-2.0", 0.4, 1.3, core=servo, times=times)
            of_the_case = [f for f in summary["failures"] if not f.startswith("after ")]
            self.assertEqual((verdict, len(of_the_case), "a servo let go" in of_the_case[0]), ("fail", 1, True), summary["failures"])
            self.assertEqual(len(summary["held_up"]["glide:suspend-2.0"]), 1, "not run again: the arm may be falling")

    def test_his_own_word_stands(self):
        """He sees another joint move than the one the board named; and the computer stands still after his first answer."""
        def another(rig, prompt):
            said = rig.hand(prompt)
            if said.strip().isdigit() and not rig.hang.done:
                rig.hang.by, rig.hang.at_us = ("TRAJ",), None
            return str(int(said) % 6 + 1) if said.strip().isdigit() else said
        for seconds in (0.35, 1.3):
            with self.subTest(seconds=seconds):
                verdict, summary = self.stood_still(hil, ["one-joint-at-a-time"], "one-joint-at-a-time", 0.2, seconds, answer=another, by=())
                self.assertEqual((verdict, any("the operator saw" in f for f in summary["failures"])), ("fail", True), summary)
                self.assertEqual((sum("Which joint moved" in q for q in self.asked), "held_up" in summary), (1 if seconds > 1 else 6, seconds > 1), "at once: he is not asked again")

    def test_whatever_he_has_seen_is_certain(self):
        """The way it went, his „no" to a question, something that touches, and the reading of another joint: each by itself."""
        class Arm(types.SimpleNamespace):
            sure, typed = hat_arm.HatArm.sure, hat_arm.HatArm.typed
        at, moved = [list(hat_arm.HOME)], [0] * 6

        def play(target):
            moved[:] = [round((b - a) / hat_arm.spec.RAD_PER_TICK) for a, b in zip(at[0], target)]
        arm = Arm(certain=[], glide_home=lambda: moved.__setitem__(slice(None), [0] * 6), leg=lambda target, _s: target, play=play, run=lambda _s: None,
                  state=lambda: {"pos": [m + 40 * (any(moved) and j == 5) for j, m in enumerate(moved)], "goal": list(moved)})

        def answer(prompt):
            if "Which joint moved" in prompt:
                return str(next(j for j, m in enumerate(moved) if m) + 1)
            return "b" if "a) " in prompt else "n" if "(y/n)" in prompt else keyboard.WORD.search(prompt).group(1)
        items = hil.Items(arm, answer, None)
        with mock.patch.object(items, "standing", lambda: None):
            items.one_joint_at_a_time()
        said = " ".join(arm.certain)
        self.assertIn("joint 1 was sent and joint 6's reading moved 40 ticks", said)
        self.assertIn("the operator says it did not", said)
        arm.certain.clear()
        self.assertEqual((items.says("Is it soft?", "it is stiff"), arm.certain), (["it is stiff"], ["it is stiff"]))
        self.assertTrue(all(isinstance(f, hat_arm.Certain) for f in arm.certain))

    def test_what_he_saw_before_he_ended_it(self):
        """He says that another joint moved, and presses Ctrl+C at the next question."""
        rig, said = Rig(self), []

        def hand(prompt):
            if said:
                raise KeyboardInterrupt
            answer = rig.hand(prompt)
            if "Which joint moved" in prompt:
                said.append(str(int(answer) % 6 + 1))
                return said[0]
            return answer
        written, real = [], hat_arm.record.write_record
        with mock.patch.object(hat_arm.record, "write_record", lambda *a, **kw: written.append(kw) or real(*a, **kw)), self.assertRaises(KeyboardInterrupt):
            self.bench(hil, rig.sb, self.args(items=["one-joint-at-a-time"], servo_port="sim"), port=rig.port, answer=hand, servo_bus=rig.servo_bus)
        self.assertEqual((written[-1]["verdict"], written[-1]["summary"]["ended_by"]), ("fail", "Ctrl+C"))
        self.assertIn("one-joint-at-a-time: the board moved joint 1, the operator saw 2 move", written[-1]["summary"]["failures"])

    def test_a_key_he_missed_is_not_the_next_items_fault(self):
        """The board still stood in SETPOINT or TELEOP: „TRAJ was answered bad_mode"."""
        for missed in ("boot-key-setpoint", "boot-key-teleop"):
            with self.subTest(missed=missed):
                rig = Rig(self)
                rig.sleepy = True
                _verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=[missed, "stops-in-glide"], servo_port="sim"), port=rig.port,
                                                  answer=lambda prompt, rig=rig: "n" if "(y/n)" in prompt else rig.hand(prompt), servo_bus=rig.servo_bus)
                self.assertEqual((doc["summary"]["failures"], missed in doc["summary"]["not_run"], "stops-in-glide" in doc["summary"]["not_run"]), ([], True, False), doc["summary"])

    def test_a_line_that_holds_back_what_is_written(self):
        """The program runs on and knows of nothing; only the board can tell."""
        rig, held = Rig(self), {}

        def way():
            begun = held.get("from")
            now = rig.sb.now_us
            return 1000 if begun is None or not begun <= now < begun + 1_200_000 else int(begun + 1_200_000 - now) + 1000
        real = b4.tells

        def tells(case):
            held.setdefault("from", rig.sb.now_us + 200_000)
            return real(case)
        with mock.patch.object(b4, "CASES", ("glide:suspend-0.5",)), mock.patch.object(b4, "tells", tells):
            verdict, doc, _said = self.bench(b4, rig.sb, self.args(cases=["glide:suspend-0.5"]), port=lambda: SlowPort(rig.sb, way, lambda: 1000))
        self.assertEqual((verdict, doc["summary"]["failures"]), ("pass", []))
        self.assertRegex(doc["summary"]["held_up"]["glide:suspend-0.5"][0]["why"], r"^the board heard nothing for 1\.\d\d s, though this computer spoke: its line, or the board itself$")

    def test_a_board_that_reads_its_line_late(self):
        """Five times a second it leaves what arrives lying for 30 ms; this computer is sound. (Its bytes come to the board later: from outside nothing else shows.) B5 does not
        pass it, and nobody is told that it was the computer."""
        import sitting  # noqa: PLC0415
        sb, args = self.board(), self.args(cases=["stream:0"])
        with mock.patch.object(b5, "CASES", ("stream:0",)):
            verdict, doc, said = self.bench(b5, sb, args, port=lambda: SlowPort(sb, lambda: 1000 + max(0, 30_000 - sb.now_us % 200_000), lambda: 1000))
        self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"]["not_measured"]), ("no_bar", [], ["stream:0"]))
        words = sitting.Runner(3, {"arm_serial": "V1-TEST"}, ask=lambda _q: "", say=lambda _t: None).what_now(
            sitting.every_step()["stalls"], hat_arm.records.load(args.records_dir), set())
        self.assertRegex(words, r"^stream:0: NOT MEASURED \(3 of 3 tries\): the board heard nothing for 0\.(08|09|1\d) s, though this computer spoke: its line, or the board itself\. "
                                r"So nothing is known, neither good nor bad\. What helps, in this order: .*If it is the same there, suspect the board: call the build session\.")
        self.assertEqual(sum("once more" in line.lower() for line in said), 2)

    def test_what_touches_a_case(self):
        """By the board's clock: how long it heard no heartbeat, beyond what the program had meant. (gap at the board, meant, rows ran, held up; the same when the goal was not where it should have been.)"""
        off = [hat_bars.OfARow("3 of 200 goals lay beside their row")]
        for gap_s, meant_s, rows, held, failed in ((0.06, 0.0, True, False, False), (0.08, 0.0, True, False, True), (0.08, 0.0, False, False, False), (0.14, 0.0, True, False, True),
                                                   (0.15, 0.0, True, True, True), (0.85, 0.0, False, False, False), (0.9, 0.0, False, True, True), (0.56, 0.5, True, False, False),
                                                   (0.56, 0.5, False, False, False), (0.95, 0.5, False, True, True), (0.7, 0.5, True, True, True), (1.3, 1.25, False, False, False),
                                                   (5.0, float("inf"), True, False, False)):
            arm = hat_arm.HatArm(lambda: None)
            at = [0.05 * k if k <= 10 else 0.5 + gap_s + 0.05 * (k - 11) for k in range(1, 40)]
            arm.beats = [(k, meant_s if k == 11 else 0.0, rows, t) for k, t in zip(range(1, 40), at)]
            arm.heard = [(0.0, "STATE", {"board_us": 10_000 * c + 7_000_000, "last_cmd_id": sum(a <= c / 100 for a in at), "kernel_state": hat_arm.G.KERNEL_STATE_SETPOINT})
                         for c in range(int(100 * at[-1]))]
            with self.subTest(gap_s=gap_s, meant_s=meant_s, rows=rows):
                self.assertEqual((arm.held_up() is not None, arm.held_up(found=off) is not None), (held, failed))
                self.assertEqual(arm.held_up(found=[*off, "the arm did not stop"]) is not None, held, "another failure beside it is no late row's")
            lost = [f for f in arm.heard if not 7_500_000 < f[2]["board_us"] < 7_490_000 + 1e6 * gap_s]
            arm.heard = lost                                           # what it sent meanwhile got lost: the gap is the same
            self.assertEqual(arm.held_up() is not None, held)
            arm.heard = [(at_, name, dict(f, kernel_state=hat_arm.G.KERNEL_STATE_HOLD)) for at_, name, f in lost]
            self.assertIsNone(arm.held_up(found=off), "a hold hears nothing and changes nothing: he reads, or a file is written")
        arm.heard = lost
        arm.heard = [(at, name, dict(f, board_us=f["board_us"] - (7_300_000 if f["board_us"] > 7_300_000 else 0))) for at, name, f in arm.heard]
        self.assertIsNone(arm.held_up(), "a board that restarted counts anew")
        # it had run for 0.3 s when it restarted, and the first heartbeat reaches it 1.5 s after that
        arm.beats = [(k, 0.0, False, 0.0) for k in range(1, 9)]
        times = [(c, 1 + c // 5) for c in range(30)] + [(c, 0 if c < 150 else 7) for c in range(200)]
        arm.heard = [(0.0, "STATE", {"board_us": 10_000 * c, "last_cmd_id": last, "kernel_state": hat_arm.G.KERNEL_STATE_MOVING}) for c, last in times]
        self.assertIsNone(arm.held_up())

    def test_numbers_of_a_case_that_was_held_up_are_nobodys(self):
        """A program that only measures has no bar to miss, and B5 measures its stalls against a run without one."""
        def run(whys, found=()):
            arm = hat_arm.HatArm(lambda: None, say=lambda _text: None)
            arm.link, arm.run, arm.rest_failures, tells = object(), lambda _s: None, list, iter(whys)
            arm.held_up = lambda since=0, found=(): next(tells)
            return hat_arm.run_cases(arm, ["x"], lambda _case: ({"gain": 1.0}, list(found), [("x", 1)]), lambda: None)
        summary, rows = run(["it stood still", None])
        self.assertEqual((summary["cases"], summary["not_run"], summary["not_measured"], rows), ({"x": {"gain": 1.0, "failures": []}}, {}, [], [("x", 1)]))
        self.assertEqual(summary["held_up"], {"x": [{"why": "it stood still", "failures": [], "numbers": {"gain": 1.0}}]})
        summary, rows = run(["it stood still"] * 3, ["it broke"])
        self.assertEqual((summary["cases"], summary["failures"], summary["not_measured"], rows), ({"x": {"failures": []}}, [], ["x"], []))
        self.assertEqual(summary["not_run"], {"x": "NOT MEASURED (3 of 3 tries): it stood still"})
        arm = hat_arm.HatArm(lambda: None, say=lambda _text: None)
        arm.link, arm.run, arm.rest_failures, arm.held_up = object(), lambda _s: None, list, lambda since=0, found=(): None

        def breaks_off(case):
            if case == "x":
                arm.sure("he saw joint 3 move")
            raise hat_arm.NotDone("the cable was not pulled")
        summary, _rows = hat_arm.run_cases(arm, ["x", "y"], breaks_off, lambda: None)
        self.assertEqual((summary["failures"], summary["not_run"]), (["x: he saw joint 3 move", "x: the cable was not pulled"], {"y": "the cable was not pulled"}))

        def ends_with_it(_case):
            raise hat_arm.BenchStop(arm.sure("the board did not take a word it had"))
        summary, _rows = hat_arm.run_cases(arm, ["x"], ends_with_it, lambda: None)
        self.assertEqual(summary["failures"], ["x: the board did not take a word it had"], "said once")
        summary, _rows = run(["it stood still"], ["it broke", hat_arm.Certain("he saw joint 3 move")])
        self.assertEqual((summary["failures"], summary["not_measured"], summary["not_run"]), (["x: he saw joint 3 move"], [], {}))

    def test_a_board_that_takes_a_stop_too_late(self):
        """On a quiet computer. The question sent with the command comes back at once, so it is not the way there."""
        waits = "    int left = BP_KCMD_QUEUE;\n"
        slow = {"every 8th cycle": "    if (k->cycle % 8u) return;\n",
                "after 100 ms": "    static uint32_t since; if (!bp_spsc_waiting(&k->command_pos)) since = k->cycle;\n    if (k->cycle - since < 10u && k->state == S_MOVING) return;\n"}
        for name, core in zip(slow, self.broken_cores([[("kernel.c", waits, waits + code)] for code in slow.values()])):
            with self.subTest(board=name):
                rig = Rig(self, core=core)
                verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["stops-in-glide"], servo_port="sim"), port=busy(rig.sb, 3, 0), answer=rig.hand, servo_bus=rig.servo_bus)
                self.assertEqual((verdict, doc["summary"]["not_measured"]), ("fail", []), doc["summary"])
                self.assertRegex(" ".join(doc["summary"]["failures"]), r"the arm began to stop \d+ ms after the command had arrived, 20 is the most")

    def test_a_board_that_is_late_now_and_then(self):
        """It takes the commands in their order, so a STOP it takes late holds up the marks behind it: its own lateness looked like a line that was held up, the case was run
        again, and passed. The later the stop, the milder the word. Two times of the board's own clock, and no computer between them: it counts at once."""
        first = "        const bp_kcmd_t *c = &k->commands[bp_spsc_first(&k->command_pos, BP_KCMD_QUEUE)];\n"

        def late_stop(ms, every):
            return [("kernel.c", first, first + "        static uint32_t seen, since, n;\n        if (c->msg.type == BP_TYPE_STOP && k->state != S_HOLD && k->state != S_LIMP) {\n"
                     "            if (seen != cmd_id_of(&c->msg)) { seen = cmd_id_of(&c->msg); since = k->cycle; n++; }\n"
                     f"            if (n % {every}u == {1 % every}u && k->cycle - since < {ms // 10}u) return;\n        }}\n")]
        waits = "    int left = BP_KCMD_QUEUE;\n"
        deaf_once = [("kernel.c", waits, waits + "    static uint32_t begun, n; if (k->state != S_TELEOP) begun = k->cycle; else if (k->cycle - begun == 1u) n++;\n"
                                                 "    if (n == 1u && k->state == S_TELEOP && k->cycle - begun > 190u && k->cycle - begun < 260u) return;\n")]
        plants = [("one STOP in seven, 300 ms", late_stop(300, 7), "stops-in-teleop", r"began to stop 3\d\d ms after the command had arrived"),
                  ("one STOP in seven, 700 ms", late_stop(700, 7), "stops-in-setpoint", r"began to stop 7\d\d ms after the command had arrived"),
                  ("no command for 0.7 s, once", deaf_once, "teleop-without-rows", r"3 times the board had a word of this computer and did not take it")]
        cores = self.broken_cores([fault for _name, fault, _item, _says in plants])
        deaf = cores[2]
        for (name, _fault, item, says), core in zip(plants, cores):
            with self.subTest(board=name):
                rig = Rig(self, core=core)
                stood_still_too = mock.patch.object(hat_arm.HatArm, "held_up", lambda *_a, **_kw: "it stood still") if core is deaf else contextlib.nullcontext()
                with stood_still_too:
                    verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=[item], servo_port="sim"), port=busy(rig.sb, 3, 0), answer=rig.hand, servo_bus=rig.servo_bus)
                self.assertEqual((verdict, doc["summary"]["not_measured"], len(doc["summary"].get("held_up", {}).get(item, ())) <= 1), ("fail", [], True), doc["summary"])
                self.assertRegex(" ".join(doc["summary"]["failures"]), says)

    def test_a_board_that_restarts_while_the_cable_is_out(self):
        """Its memory is empty then, and that ended the case four lines later: „not done", and nobody learned why."""
        sb, cable = self.board(), {"out": False, "pull_at": 1 << 62}

        def hand(prompt):
            if "pull its USB cable" in prompt:
                cable["pull_at"] = sb.now_us + 700_000
            elif "Plug the cable" in prompt:
                sb.reset(9)
                sb.advance(2_500_000)
                cable.update(out=False, pull_at=1 << 62)
            return ""
        with mock.patch.object(b4, "CASES", ("glide:unplug",)):
            verdict, doc, _said = self.bench(b4, sb, self.args(cases=["glide:unplug"]), port=lambda: CablePort(sb, cable), answer=hand)
        self.assertEqual(verdict, "fail")
        self.assertIn("glide:unplug: the board restarted", doc["summary"]["failures"])

    def test_what_the_boards_own_clock_proves(self):
        T = 5_000_000
        for after_us, certain in ((1_060_000, True), (700_000, False), (-300_000, False)):          # too early it is also when this computer was silent before that word
            (said,) = b4.moment(T + after_us, T)[1]
            self.assertEqual(isinstance(said, hat_arm.Certain), certain, said)
        (said,) = hil.judge_cycles([{"max_cycle_us": 2_000, "bus_missed": 0, "bus_corrupt": 0, "cycle_overruns": 3}])[1]
        self.assertIsInstance(said, hat_arm.Certain)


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
        self.assertEqual(summary["not_measured"], list(cases), "and the sitting can tell it from everything else that was not done")
        self.assertEqual(moved, [], "the arm moves for nothing")


class Programs(NoneJudged, BenchCase):
    def test_only_the_rows_of_b4_rest_on_this_computers_clock(self):
        """One noisy moment costs one case; the arm stands on, the next measurement is a quiet one, and the program goes on."""
        cases = ["glide:suspend-2.0", "setpoint", "replay:suspend-2.0"]
        with noisy(lambda k: 2 <= k <= 4) as moved, mock.patch.object(b4, "CASES", tuple(cases)):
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
        with noisy(lambda k: 2 <= k <= 4), mock.patch.object(b5, "CASES", cases):
            verdict, doc, _said = self.bench(b5, self.board(), self.args())
        self.assertEqual((verdict, doc["summary"]["failures"], sorted(doc["summary"]["not_run"])), ("no_bar", [], ["stream:0", "stream:100", "stream:500"]))
        self.assertIn("it is measured against stream:0, which was not done", doc["summary"]["not_run"]["stream:500"])

    def test_b5s_yardstick_is_a_run_that_was_not_held_up(self):
        """Beside the lag of a run in which the rows came late a broken board would pass."""
        with mock.patch.object(b5, "CASES", ("stream:0", "stream:250")), mock.patch.object(hat_arm.HatArm, "held_up", lambda *_a, **_kw: "it stood still"):
            _verdict, doc, _said = self.bench(b5, self.board(), self.args())
        self.assertEqual((doc["summary"]["failures"], doc["summary"]["not_measured"]), ([], ["stream:0"]))
        self.assertIn("it is measured against stream:0, which was not done", doc["summary"]["not_run"]["stream:250"])

    def test_the_killed_host_says_what_the_board_did(self):
        """„It never moved the arm", the record said of a board that takes no word in time."""
        lines = ["moving\n", f"{b4.WRONG}3 times the board had a word of this computer and did not take it within 50 ms\n"]
        out = type("Out", (), {"__iter__": lambda _s: iter(lines), "close": lambda _s: None})()
        proc = types.SimpleNamespace(stdout=out, kill=lambda: None, wait=lambda: None)
        with mock.patch.object(b4.subprocess, "Popen", lambda *_a, **_kw: proc), self.assertRaisesRegex(hat_arm.BenchStop, "^3 times the board had a word") as said:
            b4.kill_a_child(types.SimpleNamespace(disconnect=lambda: None), types.SimpleNamespace(port="x"), "glide")
        self.assertNotIsInstance(said.exception, hat_arm.NotDone)
        arm = types.SimpleNamespace(connect=lambda: None, start=lambda _p: None, run=lambda _s: None, stall=lambda _s: None, leg=lambda *_a: [])

        def takes_none():
            raise hat_arm.BenchStop("3 times the board had a word")
        arm.last_heartbeat_taken, out = takes_none, io.StringIO()
        with contextlib.redirect_stdout(out):
            b4.child(arm, types.SimpleNamespace(child="glide"))
        self.assertIn(f"{b4.WRONG}3 times the board had a word", out.getvalue())

    def test_a_board_that_shows_nothing_in_time(self):
        """120 ms each way, all the time: whether a word arrived in time nobody can say."""
        cases = ["glide:suspend-2.0"]
        sb = self.board()
        with mock.patch.object(b4, "CASES", tuple(cases)):
            verdict, doc, _said = self.bench(b4, sb, self.args(cases=cases), port=busy(sb, 1, 0, 120_000))
        self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"]["not_measured"]), ("no_bar", [], cases))
        self.assertIn("8 times the board did not show within 100 ms", doc["summary"]["not_run"][cases[0]])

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
                self.assertEqual((verdict == "fail", bool(doc["summary"]["failures"]), doc["summary"]["not_measured"]),
                                 (True, True, []) if failed else (False, False, ["stops-in-glide"]), doc["summary"])

    def test_the_line_is_pulled_and_this_computer_hangs(self):
        """DTR carries no number: it was pulled between two words that do. A right board, whatever the link does, is never a failure."""
        ends = set()
        for seed in range(6):
            rig = Rig(self)
            _verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["dtr-alone"], servo_port="sim"), port=busy(rig.sb, seed, 7.0, port=LineAndWire), answer=rig.hand,
                                              servo_bus=rig.servo_bus)
            self.assertEqual(doc["summary"]["failures"], [], seed)
            ends.add(bool(doc["summary"]["not_measured"]))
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
        self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"]["not_measured"]), ("no_bar", [], ["dtr-alone"]))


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
        """One of six was not measured, three times: he is asked about the other five, and the one that is left keeps its own question."""
        jumps, asked = [c for c in x4.CASES if c.startswith("blend:")], []

        def answer(prompt):
            asked.append(prompt)
            return "n" if "y/n" in prompt else ""
        for noisy_one in (3, len(jumps)):
            asked.clear()
            with self.subTest(noisy=jumps[noisy_one - 1]), noisy(lambda k, n=noisy_one: n <= k <= n + 2):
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
