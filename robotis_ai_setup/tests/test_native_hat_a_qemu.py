# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the QEMU harness of the HAT (A) image judges by, without QEMU (spec B, B09; ``hat_a/tools/qemu_board.py``): whose
fault a lost slot is, and which failed scenario may be begun again. The harness itself runs in ``build.sh --qemu-board``.
``TheChainsWitness``: the same question for one step of the whole chain (``qemu_serve.why``), asked of one moment.
"""

from __future__ import annotations

import os
import random
import socket
import sys
import time
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "firmware", "host"), os.path.join(_REPO, "native", "firmware", "hat_a", "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qemu_board as qb  # noqa: E402
import qemu_serve  # noqa: E402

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


class Seen:
    """What a run left behind: the moments this computer was late [(host s, s)], packets left unanswered, HEALTH's missed
    replies [(host s, n)], the STATEs."""

    computer_late = qb.QemuBoard.computer_late
    answered = qb.QemuBoard.answered
    named = qb.QemuBoard.named

    def __init__(self, late=(), unanswered=0, missed=(), states=(), waited=(), starts=0, reason=None, overruns=0):
        self.late, self.unanswered, self.waited = list(late), unanswered, list(waited)
        self.frames = [(t, "STATE", {"cycle": c, "board_us": us}, 0) for t, c, us in states]
        self.frames += [(at, "HEALTH", {"bus_missed": n, "cycle_overruns": overruns}, 0) for at, n in missed or [(9.0, 0)]]
        self.lost_itself, self.resets_asked, self.first_reason, self.restarts = 0, 0, reason, starts

    @property
    def bus(self):
        return self

    def told(self):
        return [], set(), self.late, max([held for _at, held in self.late] or [0.0]), self.unanswered

    def restarted_by_itself(self):
        return self.restarts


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

    def test_only_what_this_computer_did(self):
        for name, seen, worst_s, lost_itself, want in (
                ("nothing was late", {}, 0.0, 0, False),
                ("late, and the board shows no sign of it", {}, 0.05, 0, False),
                ("the board missed replies that were sent", {"missed": [(9.0, 6)]}, 0.0, 0, True),
                ("a silent servo", {"missed": [(9.0, 6)], "unanswered": 4}, 0.0, 0, False),
                ("a silent servo and a late computer", {"missed": [(9.0, 6)], "unanswered": 4}, 0.01, 0, True),
                ("long cycles on a computer on time", {"overruns": 1}, 0.001, 0, False),
                ("long cycles on a late computer", {"overruns": 1}, 0.01, 0, True),
                ("the board lost a slot by itself, whatever else", {"missed": [(9.0, 6)], "overruns": 1}, 0.05, 1, False),
                ("a watchdog on a late computer", {"starts": 1, "reason": "int_wdt"}, 0.01, 0, True),
                ("a watchdog on a computer on time", {"starts": 1, "reason": "task_wdt"}, 0.001, 0, False),
                ("a panic, however late", {"starts": 3, "reason": "panic", "missed": [(9.0, 6)]}, 0.3, 0, False)):
            with self.subTest(run=name):
                board = Seen(**seen)
                board.lost_itself = lost_itself
                self.assertEqual(qb.held_up(board, worst_s), want)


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
