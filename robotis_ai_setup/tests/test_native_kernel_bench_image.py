# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the ``bench`` image offers the motion gates X1, X2, X4, X5, X6, X8, X9 and X10 (spec B, B09; appendix proofs
§2.1): a goal ``Acceleration`` and the tracker chosen when it is built, and only in that variant; ramps, steps, a
re-target and a hold at speed over the ordinary commands; goal, position, speed and load of every cycle in STATE and
in the ring; the cycle's time in HEALTH.
"""

from __future__ import annotations

import math
import os
import sys
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, Rig  # noqa: E402

VALUES = (0, 50, 150, 254)   # X1's four


def accelerations(r, since):
    """The Acceleration byte of every goal block since the mark."""
    return {w.data[0] for w in r.bus.write_log[since:] if w.addr == 41 and len(w.data) == 7}


class TheCurrents(unittest.TestCase):
    """Every servo's current in every cycle, for the records; nothing acts on it. The bench image alone reads and sends it."""

    def rig(self, variant=S.BENCH, **kw):
        hostbuild.need_compiler(self)
        r = Rig(fs.v1_arm(present=HOME), trace=False, variant=variant)
        self.addCleanup(r.close)
        r.cycles(2)
        r.session()
        return r

    def held(self, r):
        self.assertEqual(r.do("ENERGISE"), "ok")
        since, packets = len(r.sb.received()), len(r.bus.packets)
        r.traj([(0, HOME), (300_000, (HOME[0] + 200, *HOME[1:]))])
        r.run_us(600_000)
        return [(n, f) for _t, n, f, _s in r.sb.received()[since:] if n in ("STATE", "DIAG_CURRENTS")], r.bus.packets[packets:]

    def test_one_behind_every_state(self):
        """Whether a servo gives its current a sign only the bench shows; the simulator's does here, and the board passes it on."""
        def signed(load):
            return math.copysign(math.floor(abs(load) * fs.CURRENT_PER_LOAD + 0.5), load)
        with mock.patch.object(fs, "_current", lambda load: int(signed(load))):
            got, _packets = self.held(self.rig())
        self.assertGreater(len(got), 100, "50 cycles at least, two messages each")
        for (first, state), (then, currents) in zip(got[::2], got[1::2]):
            self.assertEqual((first, then), ("STATE", "DIAG_CURRENTS"))
            self.assertEqual((state["board_us"], state["cycle"]), (currents["board_us"], currents["cycle"]))
            for load, current in zip(state["load"], currents["current"]):
                self.assertAlmostEqual(current, signed(load), delta=2, msg="the simulator makes the one of the other")
        signs = {math.copysign(1, c) for _n, f in got[1::2] for c in f["current"] if c}
        self.assertEqual(signs, {1.0, -1.0}, "both ways")

    def test_a_lost_reply(self):
        """The servos behind the lost one are asked again, for six bytes as in every image: the cycle stays inside the bar B1
        has for the longer read (4 ms, on the simulated bus), and the currents of that cycle are unread, nothing else."""
        r = self.rig()
        self.assertEqual(r.do("ENERGISE"), "ok")
        r.run_us(300_000)
        for corrupt, count, missed in ((False, 1, 0), (False, 2, 1 << 2), (True, 1, None)):     # corrupt: partial in every image
            with self.subTest(corrupt=corrupt, count=count):
                since = len(r.sb.received())
                (r.bus.corrupt_replies if corrupt else r.bus.drop_replies)(3, count=count, addr=56)
                r.run_us(200_000)
                new = r.sb.received()[since:]
                got = [f for _t, n, f, _s in new if n in ("STATE", "DIAG_CURRENTS")]
                lost = [(a["missed_mask"], [c == spec.CURRENT_UNREAD for c in b["current"]]) for a, b in zip(got[::2], got[1::2])
                        if spec.CURRENT_UNREAD in b["current"]]
                self.assertEqual([unread for _missed, unread in lost], [[False, False, True, True, True, True]])
                self.assertIn(missed, (None, lost[0][0]))
                health = [f for _t, n, f, _s in new if n == "HEALTH"]
                self.assertGreater(len(health), 1)
                self.assertLess(max(h["max_cycle_us"] for h in health), 4_000)

    def test_what_nobody_read_is_no_current(self):
        """Without the 12 V the board reads no servo, and says its cycle all the same: unread, never 0 A. Also after a restart, and in
        the first cycle after the supply came back, whose time went into finding the servos again."""
        r = self.rig()
        seen = []

        def scene(us):
            since = len(r.sb.received())
            r.run_us(us)
            got = [f for _t, n, f, _s in r.sb.received()[since:] if n in ("STATE", "DIAG_CURRENTS")]
            for state, currents in zip(got[::2], got[1::2]):
                self.assertEqual(state["cycle"], currents["cycle"])
                unread = [c == spec.CURRENT_UNREAD for c in currents["current"]]
                self.assertTrue(all(u for j, u in enumerate(unread) if state["missed_mask"] >> j & 1), (state["missed_mask"], currents))
                seen.append((state["kernel_state"], state["missed_mask"], all(unread)))

        def supply(is_on):
            for sid in spec.SERVO_IDS:
                r.bus.set_silent(sid, not is_on)
        silent = G.KERNEL_STATE_BUS_SILENT
        self.assertEqual(r.do("ENERGISE"), "ok")
        supply(False)
        r.sb.reset()
        r.session()
        scene(500_000)
        self.assertGreater(len(seen), 40)
        self.assertEqual(set(seen), {(silent, 0x3F, True)})
        supply(True)
        scene(1_500_000)
        first = next(k for k, (state, _missed, _unread) in enumerate(seen) if state != silent)
        self.assertEqual(seen[first][1:], (0x3F, True), "the first cycle with the supply")
        self.assertEqual({one[1:] for one in seen[first + 1:]}, {(0, False)})

    def test_a_full_line_loses_them_before_an_event(self):
        """They take the places of the stream in the board's queue, never those kept for events: the STOP key pressed while the
        line to the computer stands still for half a second is said afterwards."""
        r = self.rig()
        self.assertEqual(r.do("ENERGISE"), "ok")
        r.run_us(100_000)
        since = len(r.sb.received())
        r.sb.link_full = True
        r.run_us(400_000)
        r.sb.io0_low = True
        r.run_us(60_000)
        r.sb.io0_low = False
        r.run_us(40_000)
        r.sb.link_full = False
        r.run_us(200_000)
        new = [(n, f) for _t, n, f, _s in r.sb.received()[since:]]
        self.assertLess(sum(n == "STATE" for n, _f in new), 60, "the line was never full")
        self.assertIn(codes.BY_NAME["stop_key"].value, [f["code"] for n, f in new if n == "EVENT"])

    def test_no_other_image_reads_or_sends_it(self):
        """What the product's image asks of the bus is as it was: six bytes a servo. The bench image asks for fifteen, and for
        nothing else more."""
        asked = {}
        for variant in (S.PROD, G.VARIANT_DIAG, S.BENCH):
            got, packets = self.held(self.rig(variant))
            asked[variant] = [bytes(p.params[:2]) if p.instr in (fs.READ, fs.SYNC_READ) else bytes(p.params) for p in packets]
            self.assertEqual("DIAG_CURRENTS" in {n for n, _f in got}, variant == S.BENCH)
        self.assertIn(bytes([56, 6]), asked[S.PROD])
        self.assertNotIn(bytes([56, 15]), asked[S.PROD])
        self.assertEqual(asked[S.PROD], asked[G.VARIANT_DIAG])
        self.assertEqual({a for a in asked[S.BENCH] if a[0] == 56}, {bytes([56, 15])})
        two = {variant: {a for a in asked[variant] if len(a) == 2} for variant in asked}
        self.assertEqual(two[S.PROD] - {bytes([56, 6])}, two[S.BENCH] - {bytes([56, 15])})


class TheChosenAcceleration(unittest.TestCase):
    def rig(self, **kw):
        hostbuild.need_compiler(self)
        r = Rig(fs.v1_arm(present=HOME, gravity=False), trace=False, **kw)
        self.addCleanup(r.close)
        r.cycles(2)
        r.session()
        return r

    def test_it_goes_with_every_goal_of_every_mode_and_not_with_the_torque_on(self):
        for value in VALUES:
            with self.subTest(acceleration=value):
                r = self.rig(variant=S.BENCH, defines=(f"BP_BENCH_ACCELERATION={value}",))
                mark = r.mark()
                self.assertEqual(r.do("ENERGISE"), "ok")
                self.assertEqual(accelerations(r, mark), {spec.WRITE_ACCELERATION}, "the seed is the driver's")
                mark = r.mark()
                self.assertEqual(r.traj([(0, HOME), (300_000, (HOME[0] + 100, *HOME[1:]))]), "ok")
                r.run_us(500_000)
                for mode in (G.MODE_TELEOP, G.MODE_SETPOINT):
                    self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                    r.setpoint(HOME)
                    r.run_us(100_000)
                    self.assertEqual(r.do("MODE", mode=G.MODE_HOLD, reserved=0), "ok")
                self.assertEqual(accelerations(r, mark), {value})

    def test_without_it_the_bench_image_moves_as_prod_does(self):
        r = self.rig(variant=S.BENCH)
        self.assertEqual(r.do("ENERGISE"), "ok")
        r.traj([(0, HOME), (300_000, (HOME[0] + 100, *HOME[1:]))])
        r.run_us(500_000)
        self.assertEqual(accelerations(r, 0), {50})

    def test_no_other_variant_can_be_built_with_it(self):
        hostbuild.need_compiler(self)
        for variant in (S.PROD, G.VARIANT_DIAG):
            with self.subTest(variant=variant):
                with self.assertRaisesRegex(RuntimeError, "bench image alone"):
                    hostbuild.build_kernel_lib(variant, defines=("BP_BENCH_ACCELERATION=254",))
        with self.assertRaisesRegex(RuntimeError, "0 to 254"):
            hostbuild.build_kernel_lib(S.BENCH, defines=("BP_BENCH_ACCELERATION=255",))


class WhatTheGatesDo(unittest.TestCase):
    """Each gate's motion runs over the ordinary commands, and STATE shows it cycle by cycle."""

    def setUp(self):
        hostbuild.need_compiler(self)
        self.r = Rig(fs.v1_arm(present=HOME, gravity=False), trace=False, variant=S.BENCH)
        self.addCleanup(self.r.close)
        self.r.cycles(2)
        self.r.session()
        self.assertEqual(self.r.do("ENERGISE"), "ok")

    def goals(self, since):
        return [f["goal"][0] for f in self.r.h.named("STATE")[since:]]

    def test_x1_a_ramp_of_3_rad_a_second_steps_every_cycle(self):
        since = len(self.r.h.named("STATE"))
        far = HOME[0] + 978                                  # 1.5 rad in 0.5 s: 1 956 ticks/s
        self.assertEqual(self.r.traj([(0, HOME), (500_000, (far, *HOME[1:]))]), "ok")
        self.r.run_us(1_500_000)
        goals = self.goals(since)
        steps = [b - a for a, b in zip(goals, goals[1:]) if b != a]
        self.assertEqual(len(steps), 50)
        self.assertTrue(all(18 <= s <= 21 for s in steps), steps)
        self.assertEqual(goals[-1], far)

    def test_x1_x4_a_step_and_a_new_target_in_mid_motion_are_written_at_once(self):
        since = len(self.r.h.named("STATE"))
        step = HOME[0] + 326                                 # 0.5 rad
        self.assertEqual(self.r.traj([(0, (step, *HOME[1:]))]), "ok")
        self.r.cycles(3)
        self.assertEqual(self.r.traj([(0, (HOME[0] - 65, *HOME[1:]))]), "ok")
        self.r.cycles(3)
        goals = self.goals(since)
        self.assertEqual(sorted(set(goals), key=goals.index), [step, HOME[0] - 65])

    def test_x5_a_hold_at_speed_keeps_the_goal_of_that_cycle(self):
        self.assertEqual(self.r.traj([(0, HOME), (500_000, (HOME[0] + 978, *HOME[1:]))]), "ok")
        self.r.run_us(250_000)
        self.assertEqual(self.r.do("STOP", kind=G.STOP_KIND_HOLD_COMMANDED, reserved=0), "ok")
        held = self.r.last_state()["goal"][0]
        self.r.run_us(500_000)
        self.assertEqual(self.r.last_state()["goal"][0], held)
        self.assertLess(abs(held - HOME[0] - 489), 45)

    def test_x10_the_smallest_step_is_one_tick(self):
        """The servo's goal is a whole tick, so X10's 0.5 tick step does not exist on any wire of this arm."""
        for step in range(1, 6):
            self.assertEqual(self.r.traj([(0, (HOME[0] + step, *HOME[1:]))]), "ok")
            self.r.cycles(2)
            self.assertEqual(self.r.last_state()["goal"][0], HOME[0] + step)

    def test_x2_x9_the_ring_and_health_carry_what_the_fits_read(self):
        self.r.run_us(500_000)
        since = len(self.r.sb.received())
        self.assertEqual(self.r.do("DIAG_STATE_RING", from_index=0, count=50, max_cycles=5), "ok")
        items = [f for _t, n, f, _s in self.r.sb.received()[since:] if n == "DIAG_STATE_RING_ITEM"]
        self.assertEqual(len(items), 50)
        self.assertTrue({"board_us", "pos", "goal"} <= set(items[0]))
        self.assertTrue({"pos", "vel", "load", "goal"} <= set(self.r.last_state()))
        self.assertGreater(self.r.h.last("HEALTH")["max_cycle_us"], 0)


if __name__ == "__main__":
    unittest.main()
