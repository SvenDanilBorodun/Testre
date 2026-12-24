# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the QEMU harness of the HAT (A) image judges by, without QEMU (spec B, B09; ``hat_a/tools/qemu_board.py``): whose
fault a lost slot is, and which failed scenario may be begun again. The harness itself runs in ``build.sh --qemu-board``.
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


class Seen:
    """What a run left behind: the moments this computer was late [(host s, s)], packets left unanswered, HEALTH's missed
    replies [(host s, n)], the STATEs."""

    computer_late = qb.QemuBoard.computer_late
    answered = qb.QemuBoard.answered
    named = qb.QemuBoard.named

    def __init__(self, late=(), unanswered=0, missed=(), states=(), waited=(), starts=0, reason=None, overruns=0, asleep=False):
        self.late, self.unanswered, self.waited = list(late), unanswered, list(waited)
        self.frames = [(t, "STATE", {"cycle": c, "board_us": us}, 0) for t, c, us in states]
        self.frames += [(at, "HEALTH", {"bus_missed": n, "cycle_overruns": overruns}, 0) for at, n in missed or [(9.0, 0)]]
        self.lost_itself, self.resets_asked, self.first_reason, self.restarts, self.asleep = 0, 0, reason, starts, asleep
        self.where = "0x400fc3f1 and unread"

    @property
    def bus(self):
        return self

    def told(self):
        return [], set(), self.late, max([held for _at, held in self.late] or [0.0]), self.unanswered

    def restarted_by_itself(self):
        return self.restarts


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
                ("the core whose tick was missing slept", {"starts": 1, "reason": "int_wdt", "asleep": True}, 0.0, 0, True),
                ("a core that masked its interrupts, on a computer a little late", {"starts": 1, "reason": "int_wdt"}, 0.1, 0, False),
                ("a computer that stood still for half of its 300 ms", {"starts": 1, "reason": "int_wdt"}, 0.16, 0, True),
                ("our own monitor's restart, on a computer on time", {"starts": 1, "reason": "sw"}, 0.001, 0, False),
                ("it slept, and the board had lost a slot by itself before", {"starts": 1, "reason": "int_wdt", "asleep": True}, 0.0, 1, False),
                ("a watchdog on a computer on time", {"starts": 1, "reason": "task_wdt"}, 0.001, 0, False),
                ("a second's watchdog, and a tenth of it explained", {"starts": 1, "reason": "task_wdt"}, 0.1, 0, False),
                ("the same, and replies missed", {"starts": 1, "reason": "task_wdt", "missed": [(9.0, 6)]}, 0.1, 0, False),
                ("a second's watchdog on a computer that stood still", {"starts": 1, "reason": "task_wdt"}, 0.8, 0, True),
                ("a panic, however late", {"starts": 3, "reason": "panic", "missed": [(9.0, 6)]}, 0.3, 0, False)):
            with self.subTest(run=name):
                board = Seen(**seen)
                board.lost_itself = lost_itself
                self.assertEqual(qb.held_up(board, worst_s), want)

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
                life.excused, life.own_fault, life.restarts, life.resent = True, False, [], 0
                life.board = Seen(states=[(9.0 + k / states, 40 + k, 10_000 * k) for k in range(states)])
                life.board._cmd_id, life.board.do, life.board.now = 7, lambda *_a, **_kw: None, lambda: 9.999
                self.assertIsNone(life.ask("DFU_DATA", offset=0, data=b""))
                self.assertEqual((life.own_fault, life.begin_again(), life.resent), (own, not own, 2))
                self.assertIn(f"DFU_DATA never answered, {states} STATEs", life.restarts[0])


class WhereTheCoresWere(unittest.TestCase):
    """What the panic handler left, read through QEMU's monitor."""

    NM = ("40084e4c 00000009 T esp_cpu_wait_for_intr\n3ffb2d10 00000008 B g_exc_frames\n"
          "400fc3a0 00000060 T esp_vApplicationIdleHook\n3ffb0000 T _data_start\n")
    FRAMES, ASLEEP, AWAKE = 0x3FFB2D10, 0x40084E52, 0x400FC3F1

    def board(self, memory, symbols=True):
        board = qb.QemuBoard.__new__(qb.QemuBoard)
        board._symbols = qb.symbols_of(self.NM) if symbols else None

        def monitor(command):
            _xp, count, address = command.split()
            n, address = int(count.strip("/wx")), int(address, 16)
            words = memory.get(address)
            rows = "" if words is None else "".join(
                f"{address + 4 * k:08x}: " + " ".join(f"0x{w:08x}" for w in (list(words) + [0] * n)[k:min(k + 4, n)]) + "\r\n" for k in range(0, n, 4))
            return f"{command}\r\n" + (rows or "Cannot access memory\r\n") + "(qemu) "
        board._ask_monitor = monitor
        return board

    @staticmethod
    def frame(pc, blamed):
        return [0x400D0F3C, pc, 0x60034, *range(1, 17), 0, 5 + blamed]     # exit, pc, ps, a0 to a15, sar, exccause

    def test_the_images_own_names(self):
        symbols = qb.symbols_of(self.NM)
        self.assertEqual((symbols.frames, symbols.asleep), (self.FRAMES, range(0x40084E4C, 0x40084E55)))
        with self.assertRaises(KeyError):                         # an ESP-IDF that names them otherwise: not silently „awake"
            qb.symbols_of(self.NM.replace("g_exc_frames", "g_frames"))

    def test_the_core_whose_tick_was_missing(self):
        one, two, frame = 0x3FFD3D10, 0x3FFD4310, self.frame
        both = {self.FRAMES: (one, two)}
        for name, memory, want in (
                ("core 0 asleep, core 1 too", {**both, one: frame(self.ASLEEP, 0), two: frame(self.ASLEEP, 0)}, True),
                ("core 0 asleep, core 1 at work", {**both, one: frame(self.ASLEEP, 0), two: frame(self.AWAKE, 0)}, True),
                ("core 0 asleep, core 1 never came to the handler", {self.FRAMES: (one, 0), one: frame(self.ASLEEP, 0)}, True),
                ("core 1 asleep", {**both, one: frame(self.AWAKE, 1), two: frame(self.ASLEEP, 1)}, True),
                ("core 0 awake, core 1 asleep", {**both, one: frame(self.AWAKE, 0), two: frame(self.ASLEEP, 0)}, False),
                ("core 1 awake, core 0 asleep", {**both, one: frame(self.ASLEEP, 1), two: frame(self.AWAKE, 1)}, False),
                ("core 1 masks all and never came to the handler", {self.FRAMES: (one, 0), one: frame(self.ASLEEP, 1)}, False),
                ("two frames that contradict each other", {**both, one: frame(self.ASLEEP, 0), two: frame(self.ASLEEP, 1)}, False),
                ("another cause", {**both, one: frame(self.ASLEEP, 7), two: frame(self.ASLEEP, 7)}, False),
                ("overwritten already", {self.FRAMES: (0, 0)}, False),
                ("nothing can be read", {}, False)):
            with self.subTest(memory=name):
                self.assertIs(self.board(memory)._core_asleep(), want)
        self.assertIs(self.board({}, symbols=False)._core_asleep(), False)

    def test_only_of_the_interrupt_watchdog(self):
        """What the reader's thread makes of a restart: another crash's record holds other things in the same place."""
        for reason, want in (("int_wdt", True), ("task_wdt", False), ("panic", False), ("sw", False)):
            with self.subTest(reason=reason):
                board, (ours, line) = self.board({}), socket.socketpair()
                board.starts, board._rom, board.first_reason, board.asleep, board.frames, board._link = 1, b"", None, False, [], line
                board._core_asleep, board.reset_reason = lambda: True, lambda reason=reason: reason
                ours.sendall(b"rst:0x")
                ours.close()
                board._read_link()
                line.close()
                self.assertEqual((board.first_reason, board.asleep, board.starts), (reason, want, 2))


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
        time.sleep(0.05)
        os.kill(servos._process.pid, signal.SIGSTOP)                 # put aside, as a busy computer does
        ours.sendall(bytes.fromhex("ffff010201fb"))                  # a PING lies there meanwhile
        time.sleep(0.2)
        os.kill(servos._process.pid, signal.SIGCONT)
        ours.settimeout(5.0)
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
