# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board client's motion epoch: one arbitration point for every motion command (review AL-R6, AL-R7, AL-R8;
spec B, B13a).

Every MODE, STOP, TORQUE_OFF and TRAJ JUMP from any caller opens a new epoch, under the client's lock, at its
submit (``bc.opens_motion_epoch``); its ``Pending`` carries it, and so does every other command (the epoch it was
submitted in). Opening one answers every TRAJ of an older epoch still unanswered ``superseded`` — never written,
never sent again, its late answer ignored — and a command submitted with an ``epoch`` that is no longer the
current one is answered ``superseded`` and never written (how the rail's APPENDs and its owed STOP ride on their
message). ``motion_taken_over(epoch)`` tells the rail whether a later motion command took the board over: True
once a later STOP, TORQUE_OFF or MODE HOLD was submitted, or a later MODE or JUMP was answered ``ok``; None while
such a later MODE or JUMP is unanswered; False when every later one was refused or lost, or there is none.
Against a scripted board on the injected clock.
"""

from __future__ import annotations

import os
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import clock as C  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402
from test_native_armlink_board_acks import HOME, LINK_TIMEOUT  # noqa: E402
from test_native_armlink_board_priority import ScriptedBoard, _wire  # noqa: E402

JUMP = {"flags": 0, "purpose": 0, "start_at_us": 0, "points": [{"t_us": 200_000, "tick": HOME}]}
APPEND = {"flags": 2, "purpose": 0, "start_at_us": 0, "points": [{"t_us": 400_000, "tick": HOME}]}
OPENS = (("MODE", {"mode": G.MODE_TELEOP}), ("MODE", {"mode": G.MODE_SETPOINT}), ("MODE", {"mode": G.MODE_HOLD}),
         ("STOP", {"kind": 1}), ("TORQUE_OFF", {"mask": 0x3F}), ("TRAJ", JUMP))
KEEPS = (("ENERGISE", {}), ("CONFIG", {"key": LINK_TIMEOUT, "value": 900}), ("CLEAR_LATCH", {"mask": 1}))
BAD_MODE = codes.BY_NAME["bad_mode"].value


class EpochCase(unittest.TestCase):
    def setUp(self):
        self.clock = C.FakeClock(10 ** 9)
        self.written = []                        # (name, cmd_id) of every command written, re-sends included
        self.board = ScriptedBoard(self.clock, lambda name, cmd_id: self.written.append((name, cmd_id)))
        self.client = bc.BoardClient(self.board, clock=self.clock)
        self.assertEqual(self.client.connect().code, "ok")
        self.client.heartbeat()

    def submit(self, name, fields=None, **kw):
        return self.client.submit(name, dict(fields or {}), **kw)

    def answer(self, pending, result=0):
        self.client.feed(_wire("ACK", cmd_id=pending.cmd_id, result=result), self.clock.monotonic_ns())

    def writes_of(self, pending):
        return self.written.count((pending.name, pending.cmd_id))

    def run_for(self, seconds, step=0.01):
        end = self.clock.monotonic_ns() + int(seconds * 1e9)
        while self.clock.monotonic_ns() < end:
            self.clock.advance(step)
            self.client.pump()


class WhatOpensAnEpoch(EpochCase):
    def test_a_motion_command_opens_one_and_nothing_else_does(self):
        for name, fields in OPENS:
            with self.subTest(name=name, fields=fields):
                before = self.client.motion_epoch
                p = self.submit(name, fields)
                self.assertTrue(bc.opens_motion_epoch(name, fields))
                self.assertEqual((p.epoch, self.client.motion_epoch), (before + 1, before + 1))
        for name, fields in KEEPS + (("TRAJ", APPEND),):
            with self.subTest(name=name, fields=fields):
                before = self.client.motion_epoch
                p = self.submit(name, fields)
                self.assertFalse(bc.opens_motion_epoch(name, fields))
                self.assertEqual((p.epoch, self.client.motion_epoch), (before, before))

    def test_an_append_rides_on_its_jumps_epoch(self):
        jump = self.submit("TRAJ", JUMP)
        append = self.submit("TRAJ", APPEND, epoch=jump.epoch)
        self.assertEqual(self.writes_of(append), 1)
        self.assertIsNone(append.result)
        self.answer(jump)
        newer = self.submit("TRAJ", JUMP)
        late = self.submit("TRAJ", APPEND, epoch=jump.epoch)
        self.assertEqual(late.result.code, "superseded")
        self.assertEqual(self.writes_of(late), 0, "never written")
        self.assertEqual(append.result.code, "superseded", "the APPEND in flight belongs to the older epoch")
        self.assertIsNone(newer.result)


class AnOlderTrajIsSuperseded(EpochCase):
    def test_in_flight_it_is_answered_at_once_never_sent_again_and_its_late_answer_ignored(self):
        jump = self.submit("TRAJ", JUMP)
        stop = self.submit("STOP", {"kind": 1})
        self.assertEqual(jump.result.code, "superseded")
        self.answer(stop)
        self.run_for(0.5)                         # five times its ACK deadline
        self.assertEqual(self.writes_of(jump), 1, "never sent again")
        stale = self.client.stats()["stale_acks"]
        self.answer(jump)                         # its late ok
        self.assertEqual(jump.result.code, "superseded")
        self.assertEqual(self.client.stats()["stale_acks"], stale + 1)
        self.assertEqual(self.client.stats()["sessions"], 1, "a superseded frame costs no session")

    def test_not_yet_written_it_is_never_written(self):
        for _ in range(bc.CMD_WINDOW):
            self.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 1000})   # never answered: the window is full
        jump = self.submit("TRAJ", JUMP)
        self.assertEqual(self.writes_of(jump), 0)
        mode = self.submit("MODE", {"mode": G.MODE_TELEOP})
        self.assertEqual(jump.result.code, "superseded")
        self.assertIsNone(mode.result, "a MODE into TELEOP waits for the window like any command")
        self.assertEqual(self.writes_of(jump), 0)

    def test_a_command_given_an_older_epoch_is_never_written(self):
        jump = self.submit("TRAJ", JUMP)
        self.submit("MODE", {"mode": G.MODE_TELEOP})
        stop = self.submit("STOP", {"kind": 1}, epoch=jump.epoch)
        self.assertEqual(stop.result.code, "superseded")
        self.assertEqual(self.writes_of(stop), 0)
        current = self.submit("STOP", {"kind": 1}, epoch=self.client.motion_epoch)
        self.assertEqual(self.writes_of(current), 1)

    def test_other_commands_are_not_superseded(self):
        energise = self.submit("ENERGISE")
        config = self.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 900})
        self.submit("MODE", {"mode": G.MODE_TELEOP})
        self.assertIsNone(energise.result)
        self.assertIsNone(config.result)


class TakenOver(EpochCase):
    def test_nothing_later_and_later_commands_that_move_nothing(self):
        jump = self.submit("TRAJ", JUMP)
        self.assertIs(self.client.motion_taken_over(jump.epoch), False)
        for name, fields in KEEPS + (("TRAJ", APPEND),):
            self.submit(name, fields, **({"epoch": jump.epoch} if name == "TRAJ" else {}))
        self.assertIs(self.client.motion_taken_over(jump.epoch), False)

    def test_a_later_stop_takes_over_at_once(self):
        for name, fields in (("STOP", {"kind": 1}), ("TORQUE_OFF", {"mask": 0x3F}), ("MODE", {"mode": G.MODE_HOLD})):
            with self.subTest(name=name):
                jump = self.submit("TRAJ", JUMP)
                self.submit(name, fields)
                self.assertIs(self.client.motion_taken_over(jump.epoch), True, "even before it is answered")

    def test_a_later_mode_or_jump_takes_over_once_answered_ok(self):
        for name, fields in (("MODE", {"mode": G.MODE_TELEOP}), ("MODE", {"mode": G.MODE_SETPOINT}), ("TRAJ", JUMP)):
            with self.subTest(name=name, fields=fields):
                jump = self.submit("TRAJ", JUMP)
                later = self.submit(name, fields)
                self.assertIsNone(self.client.motion_taken_over(jump.epoch), "undecided while unanswered")
                self.answer(later)
                self.assertIs(self.client.motion_taken_over(jump.epoch), True)

    def test_a_later_mode_the_board_refuses_or_loses_takes_nothing_over(self):
        jump = self.submit("TRAJ", JUMP)
        refused = self.submit("MODE", {"mode": G.MODE_TELEOP})
        self.answer(refused, BAD_MODE)
        self.assertEqual(refused.result.code, "bad_mode")
        self.assertIs(self.client.motion_taken_over(jump.epoch), False)
        lost = self.submit("MODE", {"mode": G.MODE_SETPOINT})
        self.assertIsNone(self.client.motion_taken_over(jump.epoch))
        self.run_for(0.4)                         # its budget runs out: busy, and the session is lost
        self.assertEqual(lost.result.code, "busy")
        self.assertIs(self.client.motion_taken_over(jump.epoch), False)

    def test_only_commands_after_the_epoch_count(self):
        self.submit("STOP", {"kind": 1})
        mode = self.submit("MODE", {"mode": G.MODE_TELEOP})
        self.answer(mode)
        jump = self.submit("TRAJ", JUMP)
        self.assertIs(self.client.motion_taken_over(jump.epoch), False)


if __name__ == "__main__":
    unittest.main()
