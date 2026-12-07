# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The simulated servo's dynamics (spec B, B06; appendix protocol §9.2).

The position loop (both planner variants the research could not tell apart, its fitted inner loop
and the heavy-joint variant), the window clamp with the raw goal read back, the naive wrap, the
goal-write auto-torque switch (F3), ``Torque_Limit``, the load and the overload bit — each on the
injected clock, every planner-dependent check under both planners.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_devboard import arm_cases  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

HOME = arm_cases.HOME_TICKS
MS = 1000


def _arm(planner="vc", torque=True, present=HOME, **kw):
    clock = fs.SimClock()
    return clock, fs.v1_arm(present=present, torque=torque, clock=clock, planner=planner, **kw)


def _goal(sim, sid, tick, acc=None, speed=None):
    """Write a goal block over the wire (WRITE, the 7 bytes at 41 the driver writes)."""
    s = sim.servo(sid)
    acc = s.reg[41] if acc is None else acc
    speed = s.peek(46, 2) if speed is None else speed
    data = bytes([acc, tick & 0xFF, tick >> 8, 0, 0, speed & 0xFF, speed >> 8])
    sim.send(fs.build_instruction(sid, fs.WRITE, bytes([41]) + data))


def _trace(clock, sim, sid, ms, step_ms=1):
    out = []
    for _ in range(ms // step_ms):
        clock.advance(step_ms * MS)
        out.append(sim.present(sid))
    return out


class PositionLoop(unittest.TestCase):
    def test_both_planners_reach_a_step_goal_within_the_dead_zone(self):
        for planner in fs.PLANNERS:
            with self.subTest(planner=planner):
                clock, sim = _arm(planner)
                _goal(sim, 1, 2900)
                trace = _trace(clock, sim, 1, 2000)
                self.assertLessEqual(abs(trace[-1] - 2900), 1)
                self.assertTrue(all(a <= b + 1 for a, b in zip(trace, trace[1:])), "no swing back")

    def test_vc_reference_obeys_goal_speed_and_acceleration(self):
        clock, sim = _arm("vc")
        s = sim.servo(1)
        _goal(sim, 1, 3000, acc=50, speed=1500)
        vrs = []
        for _ in range(1500):
            clock.advance(MS)
            sim.present(1)
            vrs.append(s.vr)
        self.assertLessEqual(max(abs(v) for v in vrs), 1500.0)
        self.assertGreater(max(vrs), 1499.0, "the speed limit is reached")
        steps = sorted(abs(b - a) for a, b in zip(vrs, vrs[1:]))
        a_dt = 50 * fs.ACC_STEPS_PER_LSB * 1e-3
        self.assertLessEqual(steps[-2], a_dt + 1e-9)
        # The one arrival step: the planner snaps to the goal from a speed of at most 3·A·dt.
        self.assertLessEqual(steps[-1], 3 * a_dt + 1e-9)

    def test_none_ignores_acceleration_and_vc_with_zero_is_unlimited(self):
        def run(planner, acc):
            clock, sim = _arm(planner)
            _goal(sim, 1, 2800, acc=acc)
            return _trace(clock, sim, 1, 400)

        self.assertEqual(run("none", 50), run("none", 254))
        self.assertNotEqual(run("vc", 50), run("vc", 254))
        self.assertEqual(run("vc", 0), run("none", 50))

    def test_a_ramp_trails_by_v_over_2a_under_vc_only(self):
        # Research §2.3/D-B8: a stream of goals trails by ≈ v/(2A) under `vc` (65 ms at 1 rad/s
        # with Acceleration 50, 13 ms with 254) and by nothing of the register's under `none`.
        def lag_ms(planner, acc):
            clock, sim = _arm(planner, present=(1200,) + HOME[1:], gravity=False)
            s = sim.servo(1)
            v = 1.0 / fs.TICK_RAD
            lags = []
            for k in range(250):
                t = k * 10 * MS
                clock.advance_to(t)
                g = 1200 + v * t / 1e6
                if k >= 150:
                    sim.present(1)                  # the loop run up to t
                    lags.append((g - s.r) / v)
                fs._put(s.reg, fs.REG_GOAL, 2, int(round(g)))
                s.reg[41] = acc
            return 1000 * sum(lags) / len(lags)

        base = lag_ms("none", 50)
        self.assertAlmostEqual(lag_ms("none", 254), base, places=9)
        self.assertAlmostEqual(lag_ms("vc", 50) - base, 65.2, delta=6.0)
        self.assertAlmostEqual(lag_ms("vc", 254) - base, 12.8, delta=4.0)

    def test_heavy_joints_follow_slower(self):
        def settle(heavy, sid):
            clock, sim = _arm("none", heavy=heavy)
            _goal(sim, sid, sim.present(sid) + 400)
            trace = _trace(clock, sim, sid, 600)
            return next(k for k, p in enumerate(trace) if abs(p - trace[-1]) <= 2)

        self.assertGreater(settle(True, 2), settle(False, 2))
        self.assertEqual(settle(True, 1), settle(False, 1), "the variant touches joints 2 and 3 only")

    def test_present_speed_is_sign_magnitude(self):
        clock, sim = _arm("none")
        _goal(sim, 1, 1500)
        clock.advance(40 * MS)
        raw = sim.read_register(1, 58, 2)
        self.assertTrue(raw & 0x8000, "moving to a smaller tick: the sign bit")
        self.assertGreater(raw & 0x7FFF, 100)


class GoalClamp(unittest.TestCase):
    def test_goal_outside_the_window_goes_to_the_edge_and_reads_back_raw(self):
        for planner in fs.PLANNERS:
            with self.subTest(planner=planner):
                clock, sim = _arm(planner)
                _goal(sim, 1, 500)                  # joint 1's window is [1024, 3072]
                trace = _trace(clock, sim, 1, 2000)
                self.assertLessEqual(abs(trace[-1] - 1024), 1)
                # Toward the edge, never toward 500 (the inner loop may overshoot a little under `none`).
                self.assertGreater(min(trace), 1000)
                self.assertEqual(sim.read_register(1, 42, 2), 500, "register 42 keeps the raw value (#3585)")


class NaiveWrap(unittest.TestCase):
    def test_a_torqued_joint_forced_across_the_seam_drives_the_long_way(self):
        for planner in fs.PLANNERS:
            with self.subTest(planner=planner):
                clock, sim = _arm(planner, present=arm_cases.by_name("wrongway_joint3_4090_to_5").present)
                sim.force_present(3, 5)             # +11 ticks across 4095/0
                trace = _trace(clock, sim, 3, 3000, step_ms=5)
                self.assertTrue(any(1000 < p < 3000 for p in trace), "it turned through the middle")
                self.assertLessEqual(abs(trace[-1] - 4090), 1)

    def test_a_limp_joint_forced_across_the_seam_stays_there(self):
        clock, sim = _arm(torque=False, present=arm_cases.by_name("wrongway_joint3_4090_to_5").present)
        sim.force_present(3, 5)
        self.assertEqual(_trace(clock, sim, 3, 500)[-1], 5)


class AutoTorque(unittest.TestCase):
    """F3 (LeRobot #3585): a goal write may energise a limp servo at the next 1 ms tick."""

    def _limp(self, mode):
        clock, sim = _arm(torque=False, goal_write_auto_torque=mode)
        return clock, sim

    def test_out_of_window_goal(self):
        for mode, energises in (("off", False), ("out_of_window", True), ("always", True)):
            with self.subTest(mode=mode):
                clock, sim = self._limp(mode)
                clock.advance(300)                  # mid-tick
                _goal(sim, 1, 500)
                self.assertEqual(sim.torque(1), 0, "not before the next tick")
                clock.advance(MS)
                self.assertEqual(sim.torque(1), int(energises))
                clock.advance(2000 * MS)
                self.assertLessEqual(abs(sim.present(1) - (1024 if energises else 2048)), 1)

    def test_in_window_goal(self):
        for mode, energises in (("off", False), ("out_of_window", False), ("always", True)):
            with self.subTest(mode=mode):
                clock, sim = self._limp(mode)
                _goal(sim, 1, 2500)
                clock.advance(2000 * MS)
                self.assertEqual(sim.torque(1), int(energises))
                self.assertLessEqual(abs(sim.present(1) - (2500 if energises else 2048)), 1)

    def test_default_is_out_of_window(self):
        self.assertEqual(fs.SimBus().goal_write_auto_torque, "out_of_window")
        with self.assertRaises(ValueError):
            fs.SimBus(goal_write_auto_torque="sometimes")


class TorqueLimit(unittest.TestCase):
    def test_max_torque_limit_is_copied_at_power_on(self):
        clock, sim = _arm(torque=False)
        self.assertEqual([sim.read_register(sid, 48, 2) for sid in range(1, 7)], [800] * 5 + [150])
        factory = fs.v1_arm(state="factory")
        self.assertEqual(factory.read_register(1, 48, 2), 1000)
        sim.send(fs.build_instruction(4, fs.WRITE, bytes([48, 0, 0])))
        self.assertEqual(sim.read_register(4, 48, 2), 0)
        sim.brown_out()
        self.assertEqual(sim.read_register(4, 48, 2), 800, "a power cycle re-copies register 16")

    def test_a_zero_limit_moves_exactly_like_a_limp_servo(self):
        clock, sim = _arm(torque=True)
        sim.send(fs.build_instruction(1, fs.WRITE, bytes([48, 0, 0])))
        _goal(sim, 1, 2900)
        self.assertEqual(_trace(clock, sim, 1, 1000)[-1], 2048)
        self.assertEqual(sim.load(1), 0)

    def test_the_provisioned_leader_is_structurally_limp(self):
        clock = fs.SimClock()
        leader = fs.leader_arm(state="provisioned", clock=clock)
        self.assertEqual([s.id for s in leader.servos], [11, 12, 13, 14, 15, 16])
        self.assertEqual([leader.read_register(sid, 16, 2) for sid in range(11, 17)], [0] * 6)
        self.assertEqual([leader.read_register(sid, 48, 2) for sid in range(11, 17)], [0] * 6)
        leader.send(fs.build_instruction(14, fs.WRITE, bytes([40, 1])))
        _goal(leader, 14, 2900)
        self.assertEqual(_trace(clock, leader, 14, 1000)[-1], 2048)

    def test_the_factory_leader_carries_the_factory_limit(self):
        leader = fs.leader_arm(state="factory")
        self.assertEqual([leader.read_register(sid, 16, 2) for sid in range(11, 17)], [1000] * 6)


class Load(unittest.TestCase):
    def test_gravity_load_at_home_through_the_drivers_decode(self):
        clock, sim = _arm(torque=True)
        taus = fs.v1_gravity([(t - 2048) * fs.TICK_RAD for t in HOME[:5]])
        expected = [0] + [math.floor(sim.servo(sid).load_gain * tau + 0.5) for sid, tau in zip((2, 3, 4), taus)]
        expected += [0, 0]
        self.assertEqual([sim.load(sid) for sid in range(1, 7)], expected)
        self.assertNotEqual(expected[1], 0)
        h = dh.DriverHarness(clock)
        node = h.node(h.open_bus(sim))
        node._read_tick()
        effort = node.published[-1].effort
        self.assertEqual([round(e * 1000) for e in effort], expected, "sign bit 10, per-mille")

    def test_external_load_and_saturation(self):
        clock, sim = _arm(torque=True)
        sim.set_external_load(1, 300)
        self.assertEqual(sim.load(1), 300)
        sim.set_external_load(1, -5000)
        self.assertEqual(sim.load(1), -800, "saturates at Torque_Limit")
        self.assertEqual(sim.read_register(1, 60, 2), 0x400 | 800)
        sim.send(fs.build_instruction(1, fs.WRITE, bytes([40, 0])))
        self.assertEqual(sim.load(1), 0, "a limp servo gives no output")


class Overload(unittest.TestCase):
    def test_overload_bit_after_two_seconds_above_overload_torque(self):
        clock, sim = _arm(torque=True)
        h = dh.DriverHarness(clock)
        bus = h.open_bus(sim)
        # Overload_Torque 80 % of Max_Torque_Limit 800 = 640 per-mille; the output saturates at 800.
        sim.set_external_load(4, 2000)
        self.assertEqual(sim.load(4), 800)
        clock.advance(1999 * MS)
        self.assertEqual(bus.read(4, 65, 1), (0, b"\x00"))
        clock.advance(2 * MS)
        error, data = bus.read(4, 65, 1)
        self.assertEqual((error, data), (0x20, b"\x20"))
        self.assertEqual(sim.load(4), 160, "then Protective_Torque 20 % of 800")
        # The driver rate-limits the warning to one per 5 s counted from monotonic 0 (its default
        # "last" time), so on a clock that starts at 0 its first warning comes after 5 s.
        clock.advance(4 * 1000 * MS)
        node = h.node(bus)
        node._read_tick()
        self.assertTrue(any("Servo 4 meldet: Überlast" in w for w in node.warnings))
        bus.write(4, 40, b"\x00")
        self.assertEqual(bus.read(4, 65, 1), (0, b"\x00"), "a torque-off clears it (ASSUMPTION)")

    def test_no_trip_below_the_threshold_or_without_the_protection_bit(self):
        clock, sim = _arm(torque=True)
        sim.set_external_load(1, 640)               # not above 640
        clock.advance(5000 * MS)
        self.assertEqual(sim.read_register(1, 65), 0)
        sim.send(fs.build_instruction(1, fs.WRITE, bytes([19, 44 & ~0x20])))   # Unload_Condition bit 5 off
        sim.set_external_load(1, 900)
        clock.advance(5000 * MS)
        self.assertEqual(sim.read_register(1, 65), 0)

    def test_a_load_that_drops_before_two_seconds_never_sets_it(self):
        clock, sim = _arm(torque=True)
        sim.set_external_load(4, 900)
        clock.advance(1500 * MS)
        sim.set_external_load(4, 0)
        clock.advance(3000 * MS)
        self.assertEqual(sim.read_register(4, 65), 0)


class Determinism(unittest.TestCase):
    def test_the_same_scenario_twice_gives_the_same_bytes_at_the_same_times(self):
        def run():
            clock = fs.SimClock()
            h = dh.DriverHarness(clock)
            sim = fs.v1_arm(state="factory", raw=(1500, 3100, 700, 2600, 3900, 23), clock=clock)
            bus = h.open_bus(sim, timeout_s=0.2)
            h.provision(bus, serial="V1-SIM")
            node = h.node(h.open_bus(sim))
            node.set_torque(True)
            _goal(sim, 2, 2600)
            replies = []
            for _ in range(50):
                clock.advance(10 * MS)
                replies.append(bus.sync_read(56, 6, [1, 2, 3, 4, 5, 6]))
            return [(p.t_us, p.raw) for p in sim.packets], replies, clock.now_us

        self.assertEqual(run(), run())


if __name__ == "__main__":
    unittest.main()
