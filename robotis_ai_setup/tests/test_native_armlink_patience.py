# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How long the arm link waits for the board's answer (appendix protocol §3.4; ``bp_schema.ack``), over the soft board.

A command that is not answered goes out again with the same ``cmd_id`` at 0.1, 0.3 and 0.7 s and is given up after 1 s, when a
board that hears nothing has stopped the arm by itself. So a line that stands still for less than that costs no motion: the arm
begins late, from where it stands. What arrives late and more than once is done once, a stop overtakes it, and a deadline is judged
only when everything that had come has been read. The judge is the bus: which goals the servos were given, and which registers."""

from __future__ import annotations

import os
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import rail as R  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import codes, convert  # noqa: E402
from edubotics_devboard import armlink_rig  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402

NAMES = list(spec.JOINT_NAMES)
HOME = list(R.home_pose())
THERE = [HOME[0] + 0.3, *HOME[1:]]
STOP = {"kind": 1}


def tick(q):
    return convert.rad_to_tick(q, convert.JOINT_SIGNS[0])


class StillLine:
    """The board's port on a line that may stand still, both ways: what either side says waits and comes all at once."""

    def __init__(self, port, sb):
        self._port, self._sb, self._waits, self.still_until_us = port, sb, bytearray(), 0

    def __getattr__(self, name):
        return getattr(self._port, name)

    def __setattr__(self, name, value):
        if name in ("_port", "_sb", "_waits", "still_until_us", "in_waiting"):
            object.__setattr__(self, name, value)
        else:
            setattr(self._port, name, value)

    @property
    def _still(self):
        if self._sb.now_us < self.still_until_us:
            return True
        if self._waits:
            waited, self._waits = bytes(self._waits), bytearray()
            self._port.write(waited)
        return False

    @property
    def in_waiting(self):
        return 0 if self._still else self._port.in_waiting

    def write(self, data):
        if self._still:
            self._waits += data
            return len(data)
        return self._port.write(data)

    def read(self, size=1):
        if self._still:
            self._sb.advance(min(10_000, self.still_until_us - self._sb.now_us))
            return b""
        return self._port.read(size)


class Case(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def rig(self, **kw):
        rig = armlink_rig.RailRig(HOME, **kw)
        self.addCleanup(rig.close)
        rig.line = rig.client._transport.port = StillLine(rig.port, rig.sb)                         # noqa: SLF001
        return rig

    @staticmethod
    def stand_still(rig, seconds):
        rig.line.still_until_us = rig.sb.now_us + int(seconds * 1e6)

    @staticmethod
    def sent(rig, name):
        return [f["cmd_id"] for _t, n, f, _s in rig.sb.host_frames if n == name]

    @staticmethod
    def events(rig):
        code_of = {c.value: c.name for c in codes.CODES}
        return [code_of[f["code"]] for _t, n, f, _s in rig.sb.received() if n == "EVENT"]

    @staticmethod
    def goals(rig, since=0):
        return [goal for t, sid, goal in rig.goal_writes() if sid == 1 and t >= since]


class ALineThatStandsStill(Case):
    """Both ways, as a slow PC or a busy hub makes it."""

    def test_a_movement_begins_late_and_once(self):
        for still_s, copies in ((0.05, 1), (0.25, 2), (0.6, 3), (0.9, 4)):
            rig = self.rig()
            begun = rig.sb.now_us
            self.stand_still(rig, still_s)
            pending = rig.rail.submit(NAMES, [(0.0, HOME), (1.0, THERE)])
            rig.run_for(still_s + 1.5)
            with self.subTest(still_s=still_s):
                self.assertEqual((pending.result.code, rig.client.link_state, rig.aborts), ("ok", "ok", []))
                self.assertEqual(self.sent(rig, "TRAJ"), [pending.cmd_id] * copies, "the same one, all at once")
                self.assertEqual(self.events(rig).count("traj_done"), 1)
                goals = self.goals(rig, begun)
                self.assertLessEqual(max(abs(b - a) for a, b in zip([tick(HOME[0]), *goals], goals)), 4, "no jump: 0.3 rad/s are 2 ticks a cycle")
                self.assertEqual(goals, sorted(goals, reverse=goals[-1] < goals[0]), "and never back to its beginning")
                self.assertEqual(goals[-1], tick(THERE[0]))
                first = min(t for t, sid, goal in rig.goal_writes() if sid == 1 and t >= begun and goal != tick(HOME[0]))
                self.assertGreater(first - begun, still_s * 1e6)

    def test_a_stop_meanwhile_wins(self):
        """Ours goes out behind the copies that were sent already, and none follows it; the board's own key makes them all orders of
        before a stop."""
        for who, at_s in (("ours", 0.05), ("ours", 0.5), ("the key", 0.05), ("the key", 0.5), ("the key", 0.8)):
            rig = self.rig()
            self.stand_still(rig, 0.9)
            begun, pending = rig.sb.now_us, rig.rail.submit(NAMES, [(0.0, HOME), (1.0, THERE)])
            rig.run_for(at_s)
            if who == "ours":
                stop = rig.client.submit("STOP", STOP)
            else:
                rig.sb.io0_low = True
                rig.run_for(0.06)
                rig.sb.io0_low = False
            rig.run_for(2.5)
            with self.subTest(who=who, at_s=at_s):
                self.assertEqual(pending.result.code, "superseded" if who == "ours" else "stopped_since")
                order = [name for t, name, _f, _s in rig.sb.host_frames if t >= begun and name in ("TRAJ", "STOP")]
                if who == "ours":
                    self.assertEqual(stop.result.code, "ok")
                    self.assertEqual(order, sorted(order, reverse=True), "no movement behind the stop")
                moved = max([abs(goal - tick(HOME[0])) for goal in self.goals(rig, begun)], default=0)
                self.assertLessEqual(moved, 4)
                self.assertNotIn("traj_done", self.events(rig))
                self.assertEqual(rig.sb.view()["state_name"], "hold")

    def test_a_torque_on_that_lands_long_after_the_look(self):
        """The line loses it three times, and it lands 0.7 s after the arm was looked at. A joint that a hand has turned past its end
        meanwhile gets no torque; one that stands somewhere else inside its window is held where it stands now."""
        for turned_to, code in ((60, "band"), (2300, "ok")):
            rig, lost = self.rig(torque_on=False), []
            rig.run_for(0.2)
            asked = rig.sb.now_us

            def loses(name, fields, lost=lost):
                if name == "ENERGISE" and len(lost) < 3:
                    lost.append(fields["cmd_id"])
                    return None
                return fields
            rig.port.host_filter = loses
            pending = rig.client.submit("ENERGISE")
            rig.run_for(0.4)
            rig.bus.place(2, turned_to)
            mark = len(rig.bus.write_log)
            rig.run_for(0.8)
            with self.subTest(turned_to=turned_to):
                self.assertEqual((pending.result.code, len(lost)), (code, 3))
                landed = next(t for t, n, _f, _s in rig.sb.host_frames if n == "ENERGISE")
                self.assertTrue(680_000 < landed - asked < 740_000, landed - asked)
                self.assertEqual([s.reg[40] for s in rig.bus.servos], [int(code == "ok")] * 6)
                if code == "band":
                    self.assertEqual(rig.bus.write_log[mark:], [], "not one register was written")
                else:
                    self.assertAlmostEqual(rig.bus.servo(2).goal(), turned_to, delta=8)

    def test_from_the_boards_own_second_on_it_is_over(self):
        rig = self.rig()
        self.stand_still(rig, 1.3)
        begun, pending = rig.sb.now_us, rig.rail.submit(NAMES, [(0.0, HOME), (1.0, THERE)])
        rig.run_until(lambda: pending.done)
        self.assertEqual(pending.result.code, "busy")
        self.assertTrue(1_000_000 <= rig.sb.now_us - begun < 1_030_000)
        rig.run_for(3.0)
        self.assertEqual(rig.client.link_state, "ok", "a session of its own")
        self.assertLess(max([abs(goal - tick(HOME[0])) for goal in self.goals(rig, begun)], default=0), 40, "the rail's own STOP is right behind it")


class AProgramThatStandsStill(Case):
    """The board answers at once, and the arm link gets no processor. Then all its deadlines are over at once, while the answers lie
    in the port (GitHub's Windows, 2026-12-27: they had left the board 40 to 60 ms before the arm link gave up)."""

    ORDERS = (("CLEAR_LATCH", {"mask": 0}), ("STOP", STOP), ("CONFIG", {"key": 2, "value": 1000}), ("ENERGISE", {}))

    def stood_still(self, rig, seconds, where):
        """The board, its answers and the heartbeats' time go on without the arm link."""
        if where == "between two reads":
            rig.sb.advance(int(seconds * 1e6))
            return
        real, port = rig.port.read, rig.port                    # it has its bytes, and stands still before it looks at them

        def read(size=1):
            port.read = real
            data = real(size)
            rig.sb.advance(int(seconds * 1e6))
            return data
        port.read = read

    def test_nothing_is_lost_and_nothing_is_sent_again(self):
        for where in ("between two reads", "in the middle of one"):
            for seconds in (0.12, 0.45, 0.95, 1.2, 3.0):
                for name, fields in self.ORDERS:
                    rig = self.rig()
                    before = rig.client.stats()
                    pending = rig.client.submit(name, dict(fields))
                    self.stood_still(rig, seconds, where)
                    rig.client.pump()
                    rig.run_for(0.3)
                    after = rig.client.stats()
                    with self.subTest(where=where, seconds=seconds, name=name):
                        self.assertEqual(pending.result.code, "ok")
                        self.assertEqual((after["resends"], after["sessions"], after["busy"]), (before["resends"], before["sessions"], before["busy"]))
                        self.assertEqual(self.sent(rig, name).count(pending.cmd_id), 1)
                        self.assertEqual(rig.client.link_state, "ok")

    def test_what_goes_out_behind_it_has_its_whole_time(self):
        """The orders that waited for room behind eight others, and the copy that was due when it began."""
        rig = self.rig()
        orders = [rig.client.submit("CLEAR_LATCH", {"mask": 0}) for _ in range(12)]
        while not orders[-1].done:                              # one after another, whatever the read brought
            self.stood_still(rig, 0.15, "in the middle of one")
            rig.client.pump()
        self.assertEqual({order.result.code for order in orders}, {"ok"})
        self.assertEqual(rig.client.stats()["resends"], 0)

        rig = self.rig()
        rig.sb.answer_late("CLEAR_LATCH", 430_000)
        order = rig.client.submit("CLEAR_LATCH", {"mask": 0})
        rig.run_for(0.098)
        while rig.client.stats()["resends"] == 0:
            self.stood_still(rig, 0.15, "in the middle of one")
            rig.client.pump()
        rig.run_for(0.5)
        self.assertEqual((order.result.code, self.sent(rig, "CLEAR_LATCH").count(order.cmd_id)), ("ok", 2))


class ThePatienceItself(Case):
    def test_an_answer_that_gets_lost_is_asked_for_again(self):
        """The order was done, only its answers are missing: three of four."""
        rig = self.rig()
        real, lost = rig.client._complete, []                                                       # noqa: SLF001

        def loses(pending, code, detail):
            if pending.name == "TRAJ" and len(lost) < 3:
                lost.append(code)
                rig.client._pending[pending.cmd_id] = pending                                       # noqa: SLF001 - it never came
                return
            real(pending, code, detail)
        rig.client._complete = loses                                                                # noqa: SLF001
        pending = rig.rail.submit(NAMES, [(0.0, HOME), (0.4, THERE)])
        rig.run_for(1.5)
        self.assertEqual((pending.result.code, lost), ("ok", ["ok"] * 3))
        self.assertEqual(self.events(rig).count("traj_done"), 1)
        self.assertEqual(self.goals(rig)[-1], tick(THERE[0]))

    def test_the_boards_memory_outlasts_it(self):
        """Many other orders go out while one is unanswered: its last copy is still known, and answered as the first."""
        rig = self.rig()
        rig.sb.answer_late("TRAJ", 650_000)
        pending = rig.rail.submit(NAMES, [(0.0, HOME), (0.3, THERE)])
        for _ in range(60):
            rig.client.submit("CLEAR_LATCH", {"mask": 0})
            rig.run_for(0.012)
        rig.run_for(1.0)
        self.assertEqual(pending.result.code, "ok")
        self.assertEqual(self.events(rig).count("traj_done"), 1, "never run a second time")
        self.assertLessEqual(max(b - a for a, b in zip(sorted(set(self.sent(rig, "CLEAR_LATCH"))), sorted(set(self.sent(rig, "CLEAR_LATCH")))[1:])), 1)
        self.assertEqual(rig.sb.view()["state_name"], "hold")
        self.assertEqual(S.LATCH["link_lost"] & rig.sb.view()["latch"], 0)


if __name__ == "__main__":
    unittest.main()
