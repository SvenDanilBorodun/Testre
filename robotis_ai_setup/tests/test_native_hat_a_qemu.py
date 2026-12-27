# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the QEMU harness of the HAT (A) image judges by, without QEMU (spec B, B09; ``hat_a/tools/qemu_board.py``): whose
fault a lost slot is, and which failed scenario may be begun again. The harness itself runs in ``build.sh --qemu-board``.
``TheChainsWitness``: the same question for one step of the whole chain (``qemu_serve.why``), asked of one moment.
"""

from __future__ import annotations

import ast
import functools
import itertools
import os
import random
import re
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "firmware", "host"), os.path.join(_REPO, "native", "firmware", "hat_a", "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qemu_board as qb  # noqa: E402
import qemu_serve  # noqa: E402
import qemu_update as qu  # noqa: E402

SLOT = qb.SLOT_US


def run_of(slots, *, skip=(), late=None, travel=0.002, jitter=0, seed=1):
    """The STATEs of a board that ran ``slots`` slots but the ``skip`` ones, as the host saw them: [(host s, cycle, µs)].
    ``late``: {slot: µs its reads ended late}."""
    rng, out, cycle = random.Random(seed), [], 40
    for slot in range(slots):
        if slot in skip:
            continue
        cycle += 1
        us = 3_000_000 + slot * SLOT + 1_300 + rng.randrange(-jitter, jitter + 1) + (late or {}).get(slot, 0)
        out.append((us / 1e6 + 7.0 + travel + rng.random() * 0.004, cycle, us))
    return out


MOMENTS = itertools.count(1000.0, 60.0)          # no two at once, unless a test says so


class Seen:
    """What a run left behind: the moments this computer was late [(host s, s)], packets left unanswered, HEALTH's missed
    replies [(host s, n)], the STATEs."""

    computer_late = qb.QemuBoard.computer_late
    answered = qb.QemuBoard.answered
    named = qb.QemuBoard.named

    def __init__(self, late=(), unanswered=0, missed=(), states=(), waited=(), starts=0, reason=None, overruns=0, at=None, acks=()):
        self.late, self.unanswered, self.waited = list(late), unanswered, list(waited)
        self.frames = [(t, "STATE", {"cycle": c, "board_us": us}, 0) for t, c, us in states]
        self.frames += [(at, "HEALTH", {"bus_missed": n, "cycle_overruns": overruns}, 0) for at, n in missed or [(9.0, 0)]]
        self.frames += [(9.0, "ACK", {"result": next(v for v, name in qb.CODE.items() if name == code), "detail": detail, "cmd_id": 7}, 0) for code, detail in acks]
        self.lost_itself, self.resets_asked, self.first_reason, self.restarts = 0, 0, reason, starts
        self.where, self.ended = "0x400fc3f1 and unread", None
        self.restarted_at = next(MOMENTS) if at is None else at

    @property
    def bus(self):
        return self

    def told(self):
        return [], set(), self.late, max([held for _at, held in self.late] or [0.0]), self.unanswered

    def restarted_by_itself(self):
        return self.restarts

    def reason_read(self):
        """A stand-in knows its reason from the start."""

    def qemu_ended(self):
        return self.ended


class EveryNameIsThere(unittest.TestCase):
    def test_what_the_scenarios_ask_of_a_board(self):
        """They run in the container only, and one asked for an attribute that was gone (2026-12-24)."""
        trees = {}
        for module in (qb, qu):
            with open(module.__file__, encoding="utf-8") as fh:
                trees[module] = ast.parse(fh.read())

        def attributes(tree, owner, stored):
            """The names X of ``owner.X`` in it, set or read; ``owner`` a variable or the last name of a chain."""
            return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store) is stored
                    and (getattr(node.value, "id", None) or getattr(node.value, "attr", None)) == owner}
        for module, name, owner in ((qb, "QemuBoard", "board"), (qu, "Life", "life")):
            cls = next(node for node in trees[module].body if isinstance(node, ast.ClassDef) and node.name == name)
            there = attributes(cls, "self", True) | {node.name for node in cls.body if isinstance(node, ast.FunctionDef)}
            for tree in trees.values():
                there |= attributes(tree, owner, True)
            asked = set().union(*(attributes(tree, owner, False) for tree in trees.values())) | attributes(cls, "self", False)
            self.assertGreater(len(asked), 10)
            self.assertEqual(asked - there, set(), f"nobody gives a {name} these")


class TheChainsWitness(unittest.TestCase):
    """A step is begun again only when the board suffered from something AND this computer was late in that very moment. Asked about
    the whole attempt the second half was true in 43 of 48 green ones."""

    READ = next(number for number, name in qb.CODE.items() if name == "read")
    SILENT = next(number for number, name in qb.CODE.items() if name == "bus_fault_latched")
    MODEL = next(number for number, name in qb.CODE.items() if name == "model")

    def why(self, *frames, lates=(), restart=None, since=0.0):
        return qemu_serve.why([(at, name, fields, 0) for at, name, fields in frames], list(lates), restart, since)

    def test_an_answer_that_came_too_late(self):
        answer = (10.0, "ACK", {"result": self.READ})
        self.assertIn("too late for the read at 10.00 s", self.why(answer, lates=[(9.9, 0.004)]))
        for told, given in (("nobody was late", {}), ("long before", {"lates": [(9.0, 0.004)]}), ("afterwards", {"lates": [(10.2, 0.004)]}),
                            ("before what is under way", {"lates": [(9.9, 0.004)], "since": 10.5})):
            with self.subTest(told):
                self.assertEqual(self.why(answer, **given), "")
        self.assertEqual(self.why((10.0, "ACK", {"result": 0}), lates=[(9.9, 0.004)]), "", "nothing went wrong")

    def test_a_probe_that_read_nothing(self):
        def hello(code, model):
            return 5.0, "HELLO_ACK", {"probe_code": code, "servos": [{"present": True, "model": model}]}
        late = [(3.0, 0.004)]
        self.assertTrue(self.why(hello(self.READ, 777), lates=late))
        self.assertTrue(self.why(hello(self.MODEL, 0), lates=late), "an unreadable model is a wrong one to the board")
        self.assertEqual(self.why(hello(self.MODEL, 1234), lates=late), "", "another servo is another servo")
        self.assertEqual(self.why(hello(0, 777), lates=late), "")

    def test_a_bus_that_was_silent(self):
        silent = (7.0, "EVENT", {"code": self.SILENT})
        self.assertIn("silent at 7.00 s", self.why(silent, lates=[(6.8, 0.3)]))
        self.assertEqual(self.why(silent, lates=[(5.0, 0.3)]), "", "a plug that is loose")

    def test_torn_readings_only_those_of_a_late_moment_and_only_many(self):
        def states(torn):
            return [(k / 100, "STATE", {"missed_mask": int(k in torn)}) for k in range(1000)]
        many, few = range(300, 420), range(300, 380)
        self.assertIn("120 of 1000", self.why(*states(many), lates=[(k / 100, 0.001) for k in many]))
        self.assertEqual(self.why(*states(few), lates=[(k / 100, 0.001) for k in few]), "")
        self.assertEqual(self.why(*states(many), lates=[(9.0, 0.02)]), "", "a servo that does not answer is a servo")

    def test_a_chip_that_starts_again_by_itself(self):
        self.assertEqual(self.why(restart=(20.0, "sw"), lates=[(19.9, 0.004)]), "", "a few milliseconds restart nothing")
        self.assertIn("again by itself at 20.00 s (task_wdt)", self.why(restart=(20.0, "task_wdt"), lates=[(19.5, 1.1)]))
        self.assertEqual(self.why(restart=(20.0, "task_wdt"), lates=[(18.6 + k / 100, 0.004) for k in range(140)]), "",
                         "140 small delays are no standstill")
        self.assertEqual(self.why(restart=(20.0, "panic")), "")
        self.assertTrue(self.why(restart=(20.0, "int_wdt")), "this emulator's own: 1 of 200 starts")
        self.assertEqual(self.why(restart=(20.0, "int_wdt"), since=21.0), "", "and never of what came after it")


class LostSlots(unittest.TestCase):
    def test_none_is_lost_while_every_slot_runs(self):
        self.assertEqual(qb.lost_slots(run_of(300, jitter=900)), [])
        self.assertEqual(qb.lost_slots(run_of(300, late={50: 9_000, 51: 6_000, 120: 8_500})), [], "late is not lost")

    def test_each_lost_slot_is_found_at_its_place(self):
        found = qb.lost_slots(run_of(300, skip=(20, 100, 101, 250), jitter=500))
        self.assertEqual([n for _a, _b, n in found], [1, 2, 1])
        for (start, end, _n), slot in zip(found, (20, 100, 250)):
            self.assertAlmostEqual(start, 7.002 + 3.0 + (slot - 1) * 0.01, delta=0.006)
            self.assertGreater(end, start + 0.018)

    def test_a_state_the_link_dropped_is_no_lost_slot(self):
        """A HELLO drops the STATE made for the session before; a full link drops some: the cycles ran."""
        states = run_of(300, jitter=500)
        del states[150], states[60:64]
        self.assertEqual(qb.lost_slots(states), [])

    def test_whose_fault_it_is(self):
        """Every lost slot fails its scenario; it is the computer's only when it was seen late in that very cycle."""
        states = run_of(300, skip=(20, 100, 250))
        at = [7.002 + 3.0 + slot * 0.01 for slot in (20, 100, 250)]
        for name, seen, own in (
                ("a quiet computer", {}, 3),
                ("the servos late in one of them", {"late": [(at[1] + 0.004, 0.0012)]}, 2),
                ("QEMU kept waiting in one of them", {"waited": [(at[0] + 0.006, 0.004)]}, 2),
                ("late all the time but then", {"late": [(at[0] - 0.05, 0.004), (at[1] + 0.06, 0.004), (at[2] - 0.09, 0.02)]}, 3),
                ("a hair, as every program is", {"late": [(t, 0.0004) for t in at]}, 3),
                ("a long delay that ends after it", {"late": [(at[2] + 0.05, 0.06)]}, 2),
                ("replies missed in that tenth, all of them sent", {"missed": [(at[0] + 0.07, 6)]}, 2),
                ("replies missed in another tenth", {"missed": [(at[0] + 0.4, 6)]}, 3),
                ("replies missed because a servo was silent", {"missed": [(at[0] + 0.07, 6)], "unanswered": 1}, 3)):
            with self.subTest(computer=name):
                board, p = Seen(states=states, **seen), qb.Problems()
                qb.slots_lost(board, p, 0, "here")
                self.assertEqual(board.lost_itself, own)
                self.assertEqual(len(p), 1, "a lost slot was tolerated")
                self.assertIn("3 of 300 slots lost", p[0])

    def test_no_slot_lost_is_no_problem(self):
        board, p = Seen(states=run_of(300, jitter=500)), qb.Problems()
        qb.slots_lost(board, p, 0, "here")
        self.assertEqual((p, board.lost_itself), ([], 0))


class BegunAgain(unittest.TestCase):
    """Which failed scenario may be begun again."""

    def setUp(self):
        patched = mock.patch.object(qb, "TALLY", qb.Tally())
        patched.start()
        self.addCleanup(patched.stop)

    def test_only_what_this_computer_did(self):
        for name, seen, worst_s, lost_itself, want in (
                ("nothing was late", {}, 0.0, 0, False),
                ("late, and the board shows no sign of it", {}, 0.05, 0, False),
                ("the board missed replies that were sent", {"missed": [(9.0, 6)]}, 0.0, 0, True),
                ("a silent servo", {"missed": [(9.0, 6)], "unanswered": 4}, 0.0, 0, False),
                ("DFU_BEGIN beside servos that said nothing", {"acks": [("dfu_state", 0x21)]}, 0.0, 0, True),
                ("the same, and one of them really does not answer", {"acks": [("dfu_state", 0x21)], "unanswered": 2}, 0.0, 0, False),
                ("DFU_BEGIN refused for another reason, on a late computer", {"acks": [("dfu_state", 0)]}, 0.05, 0, False),
                ("a silent servo and a late computer", {"missed": [(9.0, 6)], "unanswered": 4}, 0.01, 0, True),
                ("long cycles on a computer on time", {"overruns": 1}, 0.001, 0, False),
                ("long cycles on a late computer", {"overruns": 1}, 0.01, 0, True),
                ("the board lost a slot by itself, whatever else", {"missed": [(9.0, 6)], "overruns": 1}, 0.05, 1, False),
                ("the interrupt watchdog, on a computer a little late: counted too", {"starts": 1, "reason": "int_wdt"}, 0.1, 0, True),
                ("a computer that stood still for half of its 300 ms", {"starts": 1, "reason": "int_wdt"}, 0.16, 0, True),
                ("our own monitor's restart, on a computer on time: counted (NobodyCanExplain)", {"starts": 1, "reason": "sw"}, 0.001, 0, True),
                ("one of them, and the board had lost a slot by itself before", {"starts": 1, "reason": "sw"}, 0.001, 1, False),
                ("a computer that stood still for half of the monitor's 200 ms", {"starts": 1, "reason": "sw"}, 0.11, 0, True),
                ("a reason nobody knows, on a late computer", {"starts": 1, "reason": "unread"}, 0.4, 0, False),
                ("a restart nobody could read to its end, on a late computer", {"starts": 1, "reason": None}, 0.04, 0, False),
                ("a computer that stood still, and the board had lost a slot by itself before", {"starts": 1, "reason": "int_wdt"}, 0.4, 1, False),
                ("a watchdog on a computer on time", {"starts": 1, "reason": "task_wdt"}, 0.001, 0, False),
                ("a second's watchdog, and a tenth of it explained", {"starts": 1, "reason": "task_wdt"}, 0.1, 0, False),
                ("the same, and replies missed", {"starts": 1, "reason": "task_wdt", "missed": [(9.0, 6)]}, 0.1, 0, False),
                ("a second's watchdog on a computer that stood still", {"starts": 1, "reason": "task_wdt"}, 0.8, 0, True),
                ("a panic, however late", {"starts": 3, "reason": "panic", "missed": [(9.0, 6)]}, 0.3, 0, False)):
            with self.subTest(run=name):
                board = Seen(**seen)
                board.lost_itself = lost_itself
                self.assertEqual(qb.held_up(board, worst_s), want)

    def passes(self, name, *, late, loses, rounds=2000):
        """How often ``run`` passes a board: ``late``, the share of its tries in which this computer disturbed it, ``loses``, the share in which it
        loses a slot by itself. In a disturbed try nobody sees that it was its own (the worst case)."""
        draw, passed, tries = random.Random(5), 0, []
        with mock.patch.object(qb.os, "sched_getaffinity", lambda _p: [0], create=True), mock.patch("builtins.print"):
            for _round in range(rounds):
                def board(*_a):
                    disturbed, own = draw.random() < late, draw.random() < loses
                    seen = Seen(missed=[(9.0, 6)] if disturbed else ())
                    seen.lost_itself, seen.red = int(own and not disturbed), disturbed or own
                    seen.computer_worst, seen.close = lambda: 0.0, lambda: None
                    return seen
                with mock.patch.object(qb, "QemuBoard", board):
                    p, _told, again = qb.run(name, lambda b, p: p.expect(not b.red, "a slot lost"), lambda: None, None, None, None, 0)
                passed += not p
                tries.append(again + 1)
        return passed / rounds, max(tries)

    def test_more_tries_of_a_flood_hide_nothing(self):
        """A board passes no more often than in one run on a quiet computer, however many tries it gets."""
        for loses in (0.1, 0.3, 0.7, 1.0):
            for late in (0.0, 0.5, 0.8):
                with self.subTest(loses=loses, late=late):
                    self.assertLessEqual(self.passes("shipped_flood", late=late, loses=loses)[0], 1 - loses + 0.03)
        for name, tries, least, most in (("shipped_flood", 6, 0.97, 1.0), ("hooked_flood_never_sleeps", 6, 0.97, 1.0), ("shipped_limp", 3, 0.85, 0.91)):
            with self.subTest(sound_board=name):
                share, longest = self.passes(name, late=0.47, loses=0.0)          # three tries in a row, as often as on GitHub's runners
                self.assertEqual(longest, tries)
                self.assertTrue(least <= share <= most, share)

    def test_one_board_of_a_life_that_failed_by_itself(self):
        """An update is several starts on one flash; an earlier one on a late computer excuses no later one's fault."""
        for order in ((0, 1), (1, 0)):
            life = qu.Life.__new__(qu.Life)
            life.excused, life.own_fault, life.restarts, life._log = False, False, [], None
            boards = (Seen(missed=[(9.0, 6)]), Seen(starts=1, reason="task_wdt"))
            for n in order:
                life.board = boards[n]
                life.board.computer_worst, life.board.close = lambda: 0.05, lambda: None
                life.power_off()
            with self.subTest(order=order):
                self.assertTrue(life.excused)
                self.assertFalse(life.begin_again())
                self.assertEqual(life.restarts, ["task_wdt, the cores at 0x400fc3f1 and unread, this computer late by 50 ms at the worst"])


    def test_a_deaf_board_is_never_excused(self):
        """No answer three times: its own fault while its STATE goes on; a board that stands still altogether is another matter."""
        for name, states, own in (("its STATE goes on", 100, True), ("half of it", 50, True), ("it stands still", 3, False)):
            with self.subTest(board=name):
                life = qu.Life.__new__(qu.Life)
                life.excused, life.own_fault, life.restarts, life.asked, life.resent = True, False, [], 0, 0
                life.board = Seen(states=[(9.0 + k / states, 40 + k, 10_000 * k) for k in range(states)])
                life.board._cmd_id, life.board.do, life.board.now = 7, lambda *_a, **_kw: None, lambda: 9.999
                self.assertIsNone(life.ask("DFU_DATA", offset=0, data=b""))
                self.assertEqual((life.own_fault, life.begin_again(), life.asked, life.resent), (own, not own, 1, 2))
                self.assertIn(f"DFU_DATA never answered, {states} STATEs", life.restarts[0])


class WentWellAllTheSame(unittest.TestCase):
    """A scenario that passes although its board did something nobody asked for."""

    def lived(self, problems=(), **facts):
        """(problems, begun again, what is said of it) of a scenario on a life that ended with ``facts``."""
        life = types.SimpleNamespace(**dict({"board": None, "own_fault": False, "excused": True, "restarts": [], "asked": 700, "resent": 0, "unheard": []}, **facts))
        life.begin_again = functools.partial(qu.Life.begin_again, life)
        with mock.patch.object(qu, "Life", lambda *_a: life), mock.patch("builtins.print"):
            got, p, again, life = qu.lived("qemu", "folder", b"", lambda _life, p: p.extend(problems) or "done")
        self.assertEqual(got, "done")
        return list(p), again, qu.notes_of(life)

    def test_what_a_life_did_besides(self):
        restart = "sw, the cores at here, this computer late by 3 ms at the worst"
        self.assertEqual(self.lived(), ([], 0, []))
        p, again, _notes = self.lived(own_fault=True, restarts=[restart])
        self.assertEqual((p, again), (["nothing else went wrong, but", f"by itself: {restart}"], 0), "its own restart fails it, and is never begun again")
        self.assertEqual(self.lived(restarts=[restart]), ([], 0, [f"by itself: {restart}"]), "a computer that stood still: named, not failed")
        self.assertEqual(self.lived(problems=["red"], restarts=[restart]), (["red", f"by itself: {restart}"], qb.REPEATS, [f"by itself: {restart}"]))

    def test_a_begin_that_heard_nothing_of_a_servo_says_of_which(self):
        for code, detail, said in (("dfu_state", 0x21, ["DFU_BEGIN heard nothing of servo(s) 1, 6, this computer late by 30 ms meanwhile"]), ("dfu_state", 0, []),
                                   ("ok", 0, [])):
            with self.subTest(answer=code, detail=detail):
                life = qu.Life.__new__(qu.Life)
                life.board, life.asked, life.resent, life.unheard, life.restarts = Seen(late=[(5.0, 0.03)], acks=[(code, detail)]), 0, 0, [], []
                life.board._cmd_id, life.board.now, life.board.do = 7, lambda: 5.0, lambda *_a, code=code, **_kw: code
                self.assertEqual(life.begin(b"image", 2), code)
                self.assertEqual(qu.notes_of(life), said)

    def test_lost_answers(self):
        for resent, fails in ((0, False), (4, False), (10, False), (11, True), (17, True)):      # 17: one answer in 40
            with self.subTest(resent=resent):
                p, _again, notes = self.lived(resent=resent)
                self.assertEqual("too many answers were lost" in p, fails)
                self.assertEqual(notes, [f"{resent} of 700 commands were sent again, for their answer had not come"] if resent else [])

    def test_a_board_that_restarted_by_itself_in_a_run_of_the_kernel(self):
        for name, seen, worst_s, fails in (("on a computer on time", {"starts": 1, "reason": "task_wdt"}, 0.001, True), ("nothing happened", {}, 0.001, False),
                                           ("on one that stood still", {"starts": 1, "reason": "sw"}, 0.3, False)):
            with self.subTest(restart=name):
                board, said = Seen(**seen), []
                board.computer_worst, board.close = lambda worst_s=worst_s: worst_s, lambda: None
                with mock.patch.object(qb, "QemuBoard", lambda *_a: board), mock.patch.object(qb.os, "sched_getaffinity", lambda _p: [0], create=True), \
                        mock.patch("builtins.print", lambda text, **_kw: said.append(text)):
                    p, _told, _again = qb.run("limp", lambda _board, _p: None, lambda: None, None, None, None, 0)
                self.assertEqual(bool(p), fails, p)
                self.assertEqual(f"the board restarted by itself: {seen.get('reason')}, the cores at" in "\n".join(said), bool(seen))


class WhereTheCoresWere(unittest.TestCase):
    """What the panic handler left, read through QEMU's console."""

    NM = ("40084e4c 00000009 T esp_cpu_wait_for_intr\n3ffb2d10 00000008 B g_exc_frames\n3ffb2b65 00000001 b int_wdt_cpu1_ticked\n"
          "400fc3a0 00000060 T esp_vApplicationIdleHook\n3ffb0000 T _data_start\n")
    FRAMES, TICKED, ASLEEP, AWAKE = 0x3FFB2D10, 0x3FFB2B64, 0x40084E52, 0x400FC3F1

    def board(self, memory, symbols=True):
        board = qb.QemuBoard.__new__(qb.QemuBoard)
        board._symbols, board.where = qb.symbols_of(self.NM) if symbols else None, ""

        def monitor(command):
            n, address = re.fullmatch(r"xp /(\d+)wx (0x[0-9a-f]+)", command).groups()
            n, address = int(n), int(address, 16)
            words = memory.get(address)
            rows = "" if words is None else "".join(
                f"{address + 4 * k:08x}: " + " ".join(f"0x{w:08x}" for w in (list(words) + [0] * n)[k:min(k + 4, n)]) + "\r\n" for k in range(0, n, 4))
            return f"{command}\r\n" + (rows or "Cannot access memory\r\n") + "(qemu) "
        board._ask_monitor = monitor
        return board

    def test_the_images_own_names(self):
        symbols = qb.symbols_of(self.NM)
        self.assertEqual((symbols.frames, symbols.asleep, symbols.ticked), (self.FRAMES, range(0x40084E4C, 0x40084E55), 0x3FFB2B65))
        for name in ("g_exc_frames", "int_wdt_cpu1_ticked", "esp_cpu_wait_for_intr"):
            with self.subTest(gone=name), self.assertRaises(KeyError):
                qb.symbols_of(self.NM.replace(name, "g_other"))

    def test_whose_tick_had_not_come(self):
        """The byte says it: 1 is core 0, for core 1 came last. Its three neighbours are not zero, and the record's EXCCAUSE names
        core 0 whichever it was: nobody asks it."""
        one, two, a, w = 0x3FFD3D10, 0x3FFD4310, self.ASLEEP, self.AWAKE
        for name, byte, pcs, asleep in (("core 0, asleep", 1, (a, w), True), ("core 1, asleep", 0, (w, a), True),
                                        ("core 0 at work, core 1 asleep", 1, (w, a), False), ("core 1 at work, core 0 asleep", 0, (a, w), False),
                                        ("core 1 masks all and never came to the handler", 0, (a, None), False)):
            with self.subTest(missing=name):
                board = self.board({self.FRAMES: (one, two if pcs[1] else 0), one: (0, pcs[0]), two: (0, pcs[1] or 0),
                                    self.TICKED: (0x02000000 | byte << 8 | 0x07,)})
                board._read_the_cores("int_wdt")
                self.assertIs("and it slept" in board.where, asleep)
                self.assertIn(f"core {1 - byte}'s tick missing", board.where)
        for reason, memory, symbols in (("sw", {self.FRAMES: (one, two), one: (0, a), two: (0, a)}, True), ("int_wdt", {}, True), ("int_wdt", {}, False)):
            board = self.board(memory, symbols)
            board._read_the_cores(reason)
            self.assertNotIn("missing", board.where)

    def test_nobody_asks_a_running_machine_for_its_registers(self):
        """``info registers`` writes the register window back while it prints: it crashed sound images (2026-12-24)."""
        for module in (qb, qu):
            with open(module.__file__, encoding="utf-8") as fh:
                code = re.sub(r'""".*?"""', "", fh.read(), flags=re.S)
            self.assertNotRegex(code, r"info registers|_ask_monitor\(.*(stop|cont)")

    def test_the_consoles_answer(self):
        """Over a real socket, in pieces; the greeting is no answer, and none that comes is waited for only so long."""
        for name, answer, want in (("in pieces", (b"said xp\r\n(qe", b"mu) "), "said xp"), ("none", (), "")):
            with self.subTest(answer=name), tempfile.TemporaryDirectory(dir="/tmp") as folder, mock.patch.object(qb, "MONITOR_S", 0.5):
                server = socket.socket(socket.AF_UNIX)
                self.addCleanup(server.close)
                server.bind(os.path.join(folder, "m"))
                server.listen(1)

                def console(server=server, answer=answer):
                    line, _ = server.accept()
                    line.sendall(b"QEMU 9 monitor\r\n(qe")
                    line.sendall(b"mu) ")
                    line.recv(4096)
                    for piece in answer:
                        line.sendall(piece)
                    line.recv(1)
                    line.close()
                threading.Thread(target=console, daemon=True).start()
                board = qb.QemuBoard.__new__(qb.QemuBoard)
                board._monitor = os.path.join(folder, "m")
                said = board._ask_monitor("xp /1wx 0x0")
                self.assertIn(want, said)
                self.assertNotIn("QEMU 9", said)

    def test_a_restart_is_read_to_its_end_before_it_is_judged(self):
        """The console of a machine that has just crashed takes seconds; without the reason a starved task was excused (2026-12-24)."""
        for name, starts, asked, late, waits, reason in (("read in time", 2, 0, 0.1, True, "task_wdt"), ("never read", 2, 0, None, True, None),
                                                         ("no restart", 1, 0, None, False, None), ("one that was asked for", 2, 1, None, False, None)):
            with self.subTest(board=name):
                board = self.board({})
                board.starts, board.resets_asked, board.first_reason = starts, asked, None
                if late:
                    threading.Timer(late, setattr, (board, "first_reason", "task_wdt")).start()
                began = time.monotonic()
                board.reason_read(timeout=0.4 if late is None else 10.0)
                self.assertEqual((time.monotonic() - began > 0.05, board.first_reason), (waits, reason))

    def test_a_board_that_is_crashed_on_purpose_did_not_restart_by_itself(self):
        """The awaited restart, the second crash of its start, the reset of the machine (three such were charged to a sound image)."""
        for starts, asked, want in ((1, 0, 0), (2, 0, 1), (3, 0, 2), (2, 2, 0), (4, 2, 0), (5, 2, 0)):
            board = self.board({})
            board.starts, board.resets_asked = starts, asked
            self.assertEqual(board.restarted_by_itself(), want, (starts, asked))

    def test_the_first_restart_is_the_one_that_is_read(self):
        """What the reader's thread makes of the ROM's greeting."""
        board, (ours, line) = self.board({}), socket.socketpair()
        board.starts, board._rom, board.first_reason, board.frames, board._link, asked = 1, b"", None, [], line, []
        board.reset_reason, board._read_the_cores, board._t0 = lambda: "sw", asked.append, time.monotonic()
        ours.sendall(b"rst:0x")
        time.sleep(0.05)
        ours.sendall(b"rst:0x")
        ours.close()
        board._read_link()
        line.close()
        self.assertEqual((board.first_reason, asked), ("sw", ["sw"]))
        self.assertAlmostEqual(board.first_restart, board.restarted_at - board._t0, delta=0.05)


class BeforeTheFirstWord(unittest.TestCase):
    """The chip's ROM has said nothing yet: the board has not begun, and so it has not begun AGAIN."""

    def test_no_start_is_no_restart(self):
        board = qb.QemuBoard.__new__(qb.QemuBoard)
        for starts, asked, want in ((0, 0, 0), (1, 0, 0), (2, 0, 1), (4, 0, 3), (0, 1, 0), (2, 1, 0)):
            with self.subTest(starts=starts, resets_asked=asked):
                board.starts, board.resets_asked = starts, asked
                self.assertEqual(board.restarted_by_itself(), want)

    def test_the_app_is_heard_once_the_chip_has_booted(self):
        """-1 read as „restarted“, the wait ended at once, and every byte of the app was dropped: „kein EduBotics-Roboterarm gefunden“ (the
        whole chain on GitHub, 2026-12-25)."""
        class Boots(qemu_serve.Served):
            def __init__(self):                                      # no emulator: the ROM speaks after 0.1 s, the servo bus after 0.2 s
                self.resets_asked, self._begun, self._listens = 0, time.monotonic(), threading.Event()

            starts = property(lambda self: int(time.monotonic() - self._begun > 0.1))
            instructions = property(lambda self: {qb.fs.PING} if time.monotonic() - self._begun > 0.2 else set())
        board = Boots()
        board._until_it_listens()
        self.assertTrue(board._listens.is_set())
        self.assertGreater(time.monotonic() - board._begun, 0.19)


class NobodyCanExplain(unittest.TestCase):
    """The interrupt watchdog's or our monitor's restart on a computer on time: this emulator does it once in some hundred
    starts, and a tick we had switched off looks the same. What tells them apart is how often."""

    def setUp(self):
        patched = mock.patch.object(qb, "TALLY", qb.Tally())
        patched.start()
        self.addCleanup(patched.stop)

    def test_which_restarts(self):
        for reason, late, want in (("int_wdt", 0.02, True), ("sw", 0.02, True), ("task_wdt", 0.02, False), ("panic", 0.02, False),
                                   ("unread", 0.02, False), (None, 0.02, False), ("sw", 0.11, False), ("int_wdt", 0.16, False)):
            with self.subTest(reason=reason, late=late):
                self.assertIs(qb.unexplained(Seen(starts=1, reason=reason), late), want)
        self.assertFalse(qb.unexplained(Seen(), 0.02), "no restart")

    def count(self, share, starts, seed=1):
        """The start at which a board that restarts by itself in ``share`` of its starts is found out; None: never."""
        rng, tally = random.Random(seed), qb.Tally()
        for n in range(1, starts + 1):
            if tally.add(Seen(starts=int(rng.random() < share), reason="sw"), 0.02):
                return n
        return None

    def test_how_often_is_too_often(self):
        found = {share: [self.count(share, 640, seed) for seed in range(300)] for share in (1.0, 0.5, 0.05, 0.02, 1 / 250)}
        self.assertEqual(set(found[1.0]), {qb.UNEXPLAINED + 1}, "a board that restarts in every start")
        self.assertLess(max(found[0.5]), 30)
        self.assertEqual([n for n in found[0.05] if n is None], [])
        self.assertLess(sum(n is None for n in found[0.02]), 300 * 0.1)
        self.assertLess(sum(n is not None for n in found[1 / 250]), 300 * 0.05, "the emulator alone")

    def test_boards_that_stop_in_the_same_second_are_one_event(self):
        tally = qb.Tally()
        for at, counted in ((100.0, 1), (100.02, 1), (100.3, 1), (99.8, 1), (250.0, 2), (250.9, 2), (252.0, 3)):
            tally.add(Seen(starts=1, reason="int_wdt", at=at), 0.02)
            self.assertEqual(tally.unexplained, counted, at)
        self.assertEqual(tally.starts, 7)

    def test_a_life_and_a_run_ask_the_tally(self):
        life = qu.Life.__new__(qu.Life)
        life.excused, life.own_fault, life.restarts, life._log = False, False, [], None
        for n, own in ((1, False), (2, False), (3, True)):
            life.board = Seen(starts=1, reason="int_wdt")
            life.board.computer_worst, life.board.close = lambda: 0.01, lambda: None
            life.power_off()
            self.assertEqual((life.excused, life.own_fault), (True, own), f"the {n}.")
        self.assertIn("3 such in 3 starts: too many", life.restarts[2])
        board = Seen(starts=1, reason="sw")
        board.computer_worst, board.close = lambda: 0.01, lambda: None
        with mock.patch.object(qb, "QemuBoard", lambda *_a: board), mock.patch.object(qb.os, "sched_getaffinity", lambda _p: [0], create=True), \
                mock.patch("builtins.print"):
            p, _told, again = qb.run("limp", lambda _board, _p: None, lambda: None, None, None, None, 0)
        self.assertEqual((again, "4 such in 4 starts: too many" in "".join(p)), (0, True), "a fourth, though the scenario itself went well")


class TheServosWitness(unittest.TestCase):
    def test_it_sees_itself_late_with_a_packet_waiting(self):
        """The hole of the first witness: it timed only the waits in which nothing came."""
        import multiprocessing
        import signal
        if "fork" not in multiprocessing.get_all_start_methods():
            self.skipTest("no fork: the harness runs in a Linux container")
        ours, line = socket.socketpair()
        servos = qb.Servos(qb._arm(), line, time.monotonic())
        self.addCleanup(ours.close)
        self.addCleanup(line.close)
        self.addCleanup(servos.stop)
        ours.settimeout(5.0)
        ours.sendall(bytes.fromhex("ffff010201fb"))
        self.assertEqual(ours.recv(64)[:3], b"\xff\xff\x01", "it is up: put aside before that, it would only have begun late")
        os.kill(servos._process.pid, signal.SIGSTOP)                 # put aside, as a busy computer does
        ours.sendall(bytes.fromhex("ffff010201fb"))                  # a PING lies there meanwhile
        time.sleep(0.2)
        os.kill(servos._process.pid, signal.SIGCONT)
        self.assertEqual(ours.recv(64)[:3], b"\xff\xff\x01")
        _writes, instructions, late, worst, unanswered = servos.told()
        self.assertEqual(instructions, {1})
        self.assertGreater(worst, 0.15)
        self.assertTrue(any(held > 0.15 for _at, held in late), late)
        self.assertEqual(unanswered, 0)
        servos.set_silent(1, True)
        ours.sendall(bytes.fromhex("ffff010201fb"))
        time.sleep(0.05)
        self.assertEqual(servos.told()[4], 1, "a servo that does not answer")

    def test_half_a_packet_does_not_end_it(self):
        """What a chip leaves that restarts in the middle of one: no servo would ever answer that board again."""
        import multiprocessing
        if "fork" not in multiprocessing.get_all_start_methods():
            self.skipTest("no fork: the harness runs in a Linux container")
        ours, line = socket.socketpair()
        servos = qb.Servos(qb._arm(), line, time.monotonic())
        for thing in (ours.close, line.close, servos.stop):
            self.addCleanup(thing)
        ours.settimeout(5.0)
        for half in ("ffff0100", "ffff010202fa", "ffff01030203f6", "fffffe0482", "ffff"):
            with self.subTest(left=half):
                ours.sendall(bytes.fromhex(half))
                time.sleep(0.12)                                     # the start of the chip lies between: what is left is thrown away
                ours.sendall(bytes.fromhex("ffff010201fb"))
                self.assertEqual(ours.recv(64)[:3], b"\xff\xff\x01")
        self.assertEqual(servos.told()[4], 0)

    def test_what_a_packet_asks_for(self):
        """Against what the simulated servos do answer."""
        for name, body in (("PING", "010201"), ("READ of 15", "0104023800"[:8] + "0f"), ("SYNC_READ of 2 from 3", "fe0782380201" + "0203"),
                           ("WRITE", "010403280005"[:12]), ("SYNC_WRITE", "fe0a832a0201080002080700"[:22])):
            with self.subTest(packet=name):
                raw = b"\xff\xff" + bytes.fromhex(body)
                raw = raw[:3] + bytes([len(raw) - 3]) + raw[4:]
                raw += bytes([~sum(raw[2:]) & 0xFF])
                bus = qb._arm()
                bus.send(raw)
                got = len(bus.take_replies())
                self.assertEqual(qb.wanted(raw), 0 if name in ("WRITE", "SYNC_WRITE") else got)
                self.assertTrue(got or "WRITE" in name, "the packet itself is wrong")


if __name__ == "__main__":
    unittest.main()
