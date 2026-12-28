# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Nothing older than a STOP undoes it (spec B, B11; appendix protocol §2 „The stops an order knows of“), on the soft board.

The board counts its stops in one number: every latch it sets moves it, also one that is set already, and a start begins at
its random ``boot_id``. ENERGISE, TRAJ, MODE teleop and setpoint and CLEAR_LATCH name the number their asker had read; with
another one the board does nothing and says ``stopped_since``. What was done is read off the servos (the bus's write log),
never off a message."""

from __future__ import annotations

import os
import random
import re
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import NAMES_STOPS  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, NAME_OF_CODE  # noqa: E402
from test_native_kernel_scenarios import KernelCase, tick_path  # noqa: E402

TELEOP, SETPOINT = 1, 2
EVERY_LATCH = 0x7FF
THERE = [HOME[0] + 200, *HOME[1:]]
# Every latch the board sets today, by the event that tells of it, and the start.
LATCH_EVENTS = {"stop_key", "link_lost", "teleop_lost", "setpoint_lost", "bus_fault_latched", "servo_torque_lost",
                "idle_torque_off", "restart_hold", "collision"}

ORDERS = {
    "the torque-on": ("ENERGISE", {}),
    "a path": ("TRAJ", {"flags": 0, "purpose": 0, "start_at_us": 0,
                        "points": [{"t_us": 0, "tick": list(HOME)}, {"t_us": 400_000, "tick": THERE}]}),
    "the rest of a path": ("TRAJ", {"flags": 2, "purpose": 0, "start_at_us": 0, "points": [{"t_us": 9_000_000, "tick": THERE}]}),
    "teleoperation": ("MODE", {"mode": TELEOP, "reserved": 0}),
    "a cloud run": ("MODE", {"mode": SETPOINT, "reserved": 0}),
    "the clear": ("CLEAR_LATCH", {"mask": EVERY_LATCH}),
}


def press(r):
    """The BOOT key, as a finger does it."""
    r.sb.io0_low = True
    r.run_us(60_000)
    r.sb.io0_low = False
    r.run_us(60_000)


def link_lost(r):
    assert r.traj(tick_path(HOME, THERE, 3_000_000)) == "ok"
    r.run_us(200_000)
    r.heartbeat(None)
    r.run_us(1_800_000)
    r.heartbeat(50_000)


def teleop_lost(r):
    assert r.do("MODE", mode=TELEOP, reserved=0) == "ok"
    r.run_us(1_100_000)


def setpoint_lost(r):
    assert r.do("MODE", mode=SETPOINT, reserved=0) == "ok"
    r.heartbeat(None)
    r.run_us(1_100_000)
    r.heartbeat(50_000)


def bus_silent(r):
    r.bus.set_silent(4, True)
    r.run_us(1_200_000)
    r.bus.set_silent(4, False)
    r.run_us(1_300_000)                      # a limp arm is probed again before anything is done with it


def brown_out(r):
    r.bus.brown_out(ids=[2])
    r.run_us(100_000)


def left_alone(r):
    r.heartbeat(None)
    r.run_us(spec.T_IDLE_TORQUE_OFF_US + 100_000)
    r.heartbeat(50_000)


def restarts(r):
    r.sb.reset(3)
    r.session()
    r.run_us(60_000)


class AnOrderFromBefore(KernelCase):
    """Every order against everything that stops the arm: asked before, heard after."""

    def refused_all(self, r, knew, what):
        servos = [list(s.reg[40:48]) for s in r.bus.servos]
        latch, mark = r.latch, r.mark()
        for order, (name, fields) in ORDERS.items():
            with self.subTest(after=what, order=order):
                self.assertEqual(r.do(name, stops=knew, **fields), "stopped_since")
        r.run_us(300_000)
        with self.subTest(after=what):
            self.assertEqual(r.writes(mark), [], "not one register of a servo was written")
            self.assertEqual([list(s.reg[40:48]) for s in r.bus.servos], servos)
            self.assertEqual(r.latch, latch, "and no latch was cleared")

    def test_an_arm_under_power(self):
        for what, happens in (("the STOP key", press), ("a lost link", link_lost), ("a lost teleoperation", teleop_lost),
                              ("a lost cloud run", setpoint_lost), ("a bus fault that has healed", bus_silent),
                              ("a servo without power", brown_out), ("five minutes alone", left_alone), ("a restart", restarts)):
            r = self.energised(fs.v1_arm(present=HOME, gravity=False), trace=what != "five minutes alone")
            knew = r.last_state()["stops"]
            happens(r)
            self.assertNotEqual(r.last_state()["stops"], knew, what)
            self.refused_all(r, knew, what)
            # and whoever has read on gets through: the way of an activation
            with self.subTest(after=what):
                self.assertEqual(r.do("ENERGISE"), "ok")
                self.assertEqual(r.do("CLEAR_LATCH", mask=EVERY_LATCH), "ok")
                self.assertEqual(r.traj(tick_path(HOME, THERE, 400_000)), "ok")

    def test_a_limp_arm(self):
        """No latch keeps a torque-on away: only the number does."""
        for what, happens in (("the STOP key", press), ("a bus fault that has healed", bus_silent), ("a restart", restarts)):
            r = self.rig(fs.v1_arm(present=HOME))
            r.cycles(2)
            r.session()
            r.run_us(50_000)
            knew = r.last_state()["stops"]
            happens(r)
            self.refused_all(r, knew, what)
            self.assertEqual([s.reg[40] for s in r.bus.servos], [0] * 6)
            self.assertEqual(r.do("ENERGISE"), "ok", "the next one, by somebody who has seen it")

    def test_a_second_stop_is_a_stop_of_its_own(self):
        """The clear of the first was on its way when the key was pressed again (5 of 8 tries with a line that stood still: the
        board was free after the second STOP, and a goal turned joint 1 by 28.6 degrees)."""
        r = self.energised(fs.v1_arm(present=HOME))
        press(r)
        first = r.last_state()["stops"]
        press(r)
        self.assertEqual(r.do("CLEAR_LATCH", mask=EVERY_LATCH, stops=first), "stopped_since")
        self.assertEqual(r.latch, S.LATCH["stop_key"])
        mark = r.mark()
        self.assertEqual(r.traj(tick_path(HOME, THERE, 400_000)), "latched")
        self.assertEqual(r.writes(mark), [])
        self.assertEqual(r.do("CLEAR_LATCH", mask=EVERY_LATCH), "ok", "the student has seen this one")

    def test_a_stop_in_the_very_cycle_of_the_order(self):
        """The order waits in the board's own queue while the key's third low reading falls: the key is looked at first."""
        for order, (name, fields) in ORDERS.items():
            r = self.energised(fs.v1_arm(present=HOME))
            if name == "CLEAR_LATCH":
                press(r)
            knew, latch = r.view()["stops"], r.latch
            r.sb.io0_low = True
            r.cycles(2)
            with self.subTest(order=order):
                self.assertEqual(r.latch, latch, "not down yet")
                self.assertEqual(r.do(name, stops=knew, **fields), "stopped_since")
                self.assertEqual(r.latch, S.LATCH["stop_key"])

    def test_what_stops_the_arm_is_asked_for_no_number(self):
        for name, fields in (("STOP", {"kind": 0, "reserved": 0}), ("STOP", {"kind": 1, "reserved": 0}),
                             ("MODE", {"mode": 0, "reserved": 0, "stops": 0}), ("TORQUE_OFF", {"mask": 0x3F, "reserved": 0})):
            r = self.energised(fs.v1_arm(present=HOME))
            self.assertEqual(r.traj(tick_path(HOME, THERE, 3_000_000)), "ok")
            r.run_us(200_000)
            with self.subTest(name=name, fields=fields):
                self.assertEqual(r.do(name, **fields), "ok")

    def test_the_mode_the_board_is_in(self):
        """The arm link's start of a teleoperation leans on it: the same MODE again is „ok“ and says that the setpoint before it
        has arrived. Unless a stop came between the two."""
        r = self.energised(fs.v1_arm(present=HOME))
        knew = r.last_state()["stops"]
        self.assertEqual(r.do("MODE", mode=TELEOP, reserved=0, stops=knew), "ok")
        r.setpoint(THERE)
        self.assertEqual(r.do("MODE", mode=TELEOP, reserved=0, stops=knew), "ok")
        self.assertEqual(r.view()["goal"][0], THERE[0], "the setpoint before it is known with it")
        press(r)
        self.assertEqual(r.do("MODE", mode=TELEOP, reserved=0, stops=knew), "stopped_since")
        self.assertEqual(r.state, "hold")

    def test_a_refusal_is_remembered_like_every_answer(self):
        r = self.energised(fs.v1_arm(present=HOME))
        knew = r.last_state()["stops"]
        press(r)
        cid, path = 777, ORDERS["a path"][1]
        self.assertEqual(r.do("TRAJ", cmd_id=cid, stops=knew, **path), "stopped_since")
        self.assertEqual(r.do("CLEAR_LATCH", mask=EVERY_LATCH), "ok")
        self.assertEqual(r.do("TRAJ", cmd_id=cid, stops=r.view()["stops"], **path), "stopped_since", "the same id is the same order")


class TheNumber(KernelCase):
    def test_it_begins_at_the_starts_own_and_is_never_0(self):
        for boot_id in (1, 0x1234, 0xFFFFFFFF):
            r = self.rig(fs.v1_arm(present=HOME), boot_id=boot_id)
            r.session()
            r.run_us(50_000)
            self.assertEqual(r.last_state()["stops"], boot_id)
            press(r)
            self.assertEqual(r.last_state()["stops"], 1 if boot_id == 0xFFFFFFFF else boot_id + 1)
            self.assertEqual(r.do("ENERGISE", stops=0), "stopped_since", "0 is nobody's number")

    def test_whoever_names_it(self):
        self.assertEqual(NAMES_STOPS, {"ENERGISE", "TRAJ", "MODE", "CLEAR_LATCH"})

    def test_a_latch_is_set_in_one_place(self):
        """… which counts. One that is set beside it is a stop an older order undoes. (The collision stop's goes through it too:
        ``test_native_collision.py::ACollisionIsAStop``.)"""
        found = {}
        for name in sorted(os.listdir(hostbuild.CORE)):
            if name.endswith((".c", ".h")):
                with open(os.path.join(hostbuild.CORE, name), encoding="utf-8") as fh:
                    text = re.sub(r"/\*.*?\*/", "", fh.read(), flags=re.S)
                for line in text.splitlines():
                    if re.search(r"\blatch\s*(\|=|\+=|=(?!=))", line) and "~" not in line and "v->latch = k->latch" not in line:
                        found.setdefault(name, []).append(line.strip())
        self.assertEqual(found, {"kernel.c": ["k->latch = (uint16_t)(k->latch | bit);"]})


class ALesson(KernelCase):
    """Random hours of a host that knows the board only by what has reached it, some of it late. The number is held against the
    board's events: an order is refused exactly when a latch was set between the STATE its sender went by and its own turn."""

    def walk(self, seed, *, stops, cycles=6000):
        rng = random.Random(seed)
        r = self.energised(fs.v1_arm(present=HOME, gravity=False), trace=False)
        orders = {k: v for k, v in ORDERS.items() if k != "the rest of a path"}
        frames, refused, done, silent_until, down_until, quiet_until = r.sb.received(), 0, 0, 0, 0, 0
        for _ in range(cycles):
            now = r.now
            if stops and down_until == 0 and rng.random() < 0.004:
                r.sb.io0_low, down_until = True, now + rng.randrange(20_000, 200_000)
            if down_until and now >= down_until:
                r.sb.io0_low, down_until = False, 0
            if silent_until == 0 and rng.random() < (0.004 if stops else 0.01):        # a servo loses answers for a moment
                sid = rng.randrange(1, 7)
                r.bus.drop_replies(sid, count=rng.randrange(1, 5))
            if stops and silent_until == 0 and rng.random() < 0.0015:
                r.bus.set_silent(rng.randrange(1, 7), True)
                silent_until = now + rng.randrange(20_000, 1_500_000)
            if silent_until and now >= silent_until:
                for sid in range(1, 7):
                    r.bus.set_silent(sid, False)
                silent_until = 0
            if quiet_until == 0 and rng.random() < 0.003:                               # the PC stands still
                r.heartbeat(None)
                quiet_until = now + rng.randrange(100_000, 1_600_000 if stops else 900_000)
            if quiet_until and now >= quiet_until:
                r.heartbeat(50_000)
                quiet_until = 0
            if r.state == "teleop" and not quiet_until:
                r.setpoint([HOME[0] + rng.randrange(-5, 6), *HOME[1:]])
            r.cycles(1)
            if rng.random() < 0.12 and not (quiet_until and r.state == "teleop"):
                states = [i for i, (_t, n, _f, _s) in enumerate(frames) if n == "STATE"]
                by = states[-1 - min(int(rng.expovariate(0.15)), len(states) - 1)]      # what it has read is that old
                name, fields = orders[rng.choice(sorted(orders))] if rng.random() < 0.8 else ("MODE", {"mode": 0, "reserved": 0})
                fields = dict(fields, stops=frames[by][2]["stops"]) if name in NAMES_STOPS else fields
                before = len(frames)
                result = r.do(name, **fields)
                ack = next(i for i in range(before, len(frames)) if frames[i][1] == "ACK")
                between = [NAME_OF_CODE[f["code"]] for _t, n, f, _s in frames[by:ack] if n == "EVENT"]
                stopped = [code for code in between if code in LATCH_EVENTS]
                if name == "MODE" and fields["mode"] == 0:
                    self.assertNotEqual(result, "stopped_since", "what stops is never refused for it")
                    continue
                self.assertEqual(result == "stopped_since", bool(stopped), (seed, r.now, name, result, between))
                refused += bool(stopped)
                done += result == "ok"
        return refused, done, r

    def test_an_order_is_refused_exactly_when_the_arm_has_stopped_since(self):
        refused = done = 0
        for seed in range(6):
            a, b, _r = self.walk(seed, stops=True)
            refused, done = refused + a, done + b
        self.assertGreater(refused, 60)
        self.assertGreater(done, 200)

    def test_a_healthy_lesson_is_never_told_so(self):
        """Lost answers, a PC that stands still for up to 0.9 s, orders by readings that are old: nobody stopped the arm, and
        nobody is told that somebody had."""
        done = 0
        for seed in range(100, 106):
            refused, ok, r = self.walk(seed, stops=False)
            told = {NAME_OF_CODE[f["code"]] for _t, n, f, _s in r.sb.received() if n == "EVENT"} & LATCH_EVENTS
            self.assertEqual((refused, told), (0, set()), seed)
            done += ok
        self.assertGreater(done, 400)


if __name__ == "__main__":
    unittest.main()
