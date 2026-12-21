# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench arm against today's driver (spec B, B02 acceptance 1, and the bench's fail-safe exits).

``bench_arm`` composes the driver's own functions and methods, loaded read-only by ``lib/driver_ast.py``.
The oracles are the driver itself, loaded a second, independent way: the dev board's ``DriverHarness``
(B06, proven against the bus simulator) for the torque choke point, and the driver's own ``run_home`` and
``_write_loop`` bound on a stand-in for the glide and the write loop. Everything runs on the simulator's
clock, so every byte and every timeline is exact.
"""

from __future__ import annotations

import ast
import contextlib
import io
import itertools
import math
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "bench"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import reference_paths  # noqa: E402
from edubotics_devboard import arm_cases  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import bench_arm, bench_bus, driver_ast  # noqa: E402

SIX = (1, 2, 3, 4, 5, 6)
TICK_RAD = fs.TICK_RAD
# Today's driver refuses the HOME glide from this limp-collapse pose: the straight joint line drives a link
# ~190 mm below the table on its box model (the witness of the driver's own unit test).
FLOOR_WITNESS_RAD = (0.039, 3.023, 0.019, -1.356, 0.554, 0.90)
# A V1 lying back toward the camera tower: its activation glide is refused at the tower's block (one of the
# 605 refused limp starts of tests/fixtures/v1_limp_starts_b.json), and the floor passes it.
TOWER_WITNESS_RAD = (0.5836, 0.0, 1.4155, 0.5674, 0.0, 0.0)
UPRIGHT_RAD = (0.0, 0.64, 1.48, 0.90, 0.0, 0.90)   # the V1's previous HOME: a healthy start


def _ticks(rad):
    return tuple(2048 + int(round(v / TICK_RAD)) for v in rad)


def _bench_on(target, clock, **arm_kw):
    """A bench arm over ``target`` (a reply serial or a SimBus) on ``clock``."""
    tm = clock.time_module()
    fb = driver_ast.load_bus(tm)
    bus = bench_bus.open_bus("sim", fb=fb, serial_factory=target.serial_factory())
    return bench_arm.BenchArm(bus, time_module=tm, say=lambda _text: None, **arm_kw)


def _sim_arm(rad=None, torque=False, dead_zone=None):
    clock = fs.SimClock()
    sim = fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS if rad is None else _ticks(rad),
                    torque=torque, clock=clock)
    if dead_zone is not None:
        for sid in SIX:
            sim.servo(sid).db = dead_zone
    return clock, sim


def _torque_writes(sim):
    return [(w.sid, w.data[40 - w.addr]) for w in sim.write_log if w.addr <= 40 < w.addr + len(w.data)]


GOAL_SPEED_CAP = (2840).to_bytes(2, "little")   # the write loop's Goal_Speed; the seed writes 200


def _goal_blocks(sim):
    """Every packet of the driver's write loop (a SYNC_WRITE of the 7-byte block at 41 carrying the goal
    speed cap; the energise's seed carries the seed speed), raw."""
    return [p.raw for p in sim.packets if p.instr == fs.SYNC_WRITE and p.params[:2] == bytes([41, 7])
            and p.params[8:10] == GOAL_SPEED_CAP]


class EnergiseMatchesDriver(unittest.TestCase):
    """For each of the 12 enumerated arms, the bench's energise writes exactly the packets the driver's
    ``set_torque(True)`` writes on the same replies, and refuses with the same kind and sentence."""

    def test_same_bytes_as_driver_set_torque(self):
        for case in arm_cases.CASES:
            with self.subTest(case=case.name):
                clock = fs.SimClock()
                harness = dh.DriverHarness(clock)
                driver_target = case.reply_serial(clock=clock)
                node = harness.node(harness.open_bus(driver_target), **case.driver_belief())
                ok = node.set_torque(True)
                refusal = node._torque_refusal
                want = (ok, None if refusal is None else refusal[0], None if refusal is None else refusal[1],
                        [p.raw for p in driver_target.packets])

                bench_clock = fs.SimClock()
                bench_target = case.reply_serial(clock=bench_clock)
                arm = _bench_on(bench_target, bench_clock)
                arm.node._torque_on = case.torque_on      # the driver's belief this case starts from
                arm.node._bus_fault = case.bus_fault
                result = arm.energise()
                got = (result.ok, result.kind, result.message, [p.raw for p in bench_target.packets])
                self.assertEqual(got, want)
                self.assertEqual(result.ok, case.expect == "ok")
                self.assertEqual(result.kind, None if case.expect == "ok" else case.expect)


class ProbeIsTheDrivers(unittest.TestCase):
    def test_probe_passes_a_provisioned_arm_and_writes_nothing(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        probe = arm.probe()
        self.assertTrue(probe.ok, probe.message)
        self.assertEqual(sim.write_log, [])

    def test_probe_refuses_an_unprovisioned_arm_with_the_drivers_sentence(self):
        clock = fs.SimClock()
        sim = fs.v1_arm(state="factory", clock=clock)
        arm = _bench_on(sim, clock)
        harness = dh.DriverHarness(fs.SimClock())
        want = harness.probe(harness.open_bus(fs.v1_arm(state="factory", clock=harness.clock)))
        probe = arm.probe()
        self.assertFalse(probe.ok)
        self.assertEqual((probe.ok, probe.message), want[:2])
        self.assertEqual(sim.write_log, [])


class _InlineThread:
    """``threading.Thread`` stand-in: run_home's arrival verifier is not started (the bench has none)."""

    started = []

    def __init__(self, target=None, args=(), name=None, daemon=None):
        self._target = target

    def start(self):
        _InlineThread.started.append(self._target)


def _driver_run_home(rad, tower, dead_zone=None):
    """The driver's own ``run_home`` on a stand-in over a simulated arm at ``rad`` (energised):
    ``(ok, message, installed points)``."""
    clock, sim = _sim_arm(rad, torque=True, dead_zone=dead_zone)
    tm = clock.time_module()
    fb = driver_ast.load_bus(tm)
    d = driver_ast.load_driver(fb, tm, extra_methods=("run_home",))
    if tower:
        d["os"].environ[d["SCENE_PROFILE_ENV"]] = d["scene_split"].PROFILE_TOWER
    d["threading"] = types.SimpleNamespace(Thread=_InlineThread, Lock=threading.Lock, Event=threading.Event)
    installed = []
    bus = fb.FeetechBus("sim", serial_factory=sim.serial_factory())
    methods = {name: d[name] for name in ("run_home", "_read_positions_once", "_reading_after_pull_in")}

    def record(self, points, start_mono=None):
        installed.append(list(points))
        return len(installed)

    methods["_replace_trajectory"] = record
    methods["_boot_home_verify"] = lambda self, gen: None
    node = type("RunHomeStub", (bench_arm.BenchNode,), methods)(bus, tm, lambda _t: None)
    node._torque_on = True
    ok, message = node.run_home()
    return ok, message, installed


class GlideHomeIsRunHome(unittest.TestCase):
    """``glide_home`` installs exactly the trajectory the driver's ``run_home`` installs from the same pose,
    and refuses exactly where it refuses, leaving the arm torqued where it stands."""

    def _bench_glide(self, rad, tower_kit=False, dead_zone=None):
        clock, sim = _sim_arm(rad, dead_zone=dead_zone)
        arm = _bench_on(sim, clock, tower_kit=tower_kit)
        self.assertTrue(arm.energise().ok)
        installed = []
        real = arm.node._replace_trajectory

        def record(points, start_mono=None):
            installed.append(list(points))
            return real(points, start_mono)

        arm.node._replace_trajectory = record
        glide = arm.glide_home()
        return glide, installed, sim, arm

    def test_a_healthy_start_glides_the_drivers_trajectory(self):
        glide, installed, sim, arm = self._bench_glide(UPRIGHT_RAD)
        ok, message, want = _driver_run_home(UPRIGHT_RAD, tower=False)
        self.assertTrue(ok and glide.ok, (message, glide.message))
        self.assertEqual(installed, want)
        self.assertEqual(len(installed[0]), 150, "3 s at 50 Hz")
        # it ran to the end: HOME reached in the simulator, the rail empty again
        self.assertEqual(arm.node._traj_points, [])
        home = arm.driver["HOME_JOINTS_RAD"]
        for sid, q in zip(SIX, home):
            self.assertAlmostEqual((sim.present(sid) - 2048) * TICK_RAD, q, delta=0.02)

    def test_the_floor_refusal_is_the_drivers_and_the_arm_stays_torqued(self):
        glide, installed, sim, arm = self._bench_glide(FLOOR_WITNESS_RAD)
        ok, message, want = _driver_run_home(FLOOR_WITNESS_RAD, tower=False)
        self.assertFalse(ok)
        self.assertEqual((glide.ok, glide.message), (False, message))
        self.assertEqual(installed, want)
        self.assertEqual(installed, [])
        self.assertLess(glide.floor_depth_m, -0.15)
        self.assertTrue(arm.node._torque_on)
        self.assertNotIn((1, 0), _torque_writes(sim))
        self.assertEqual(_goal_blocks(sim), [])

    def test_the_tower_refusal_only_with_the_tower_kit(self):
        glide, installed, sim, arm = self._bench_glide(TOWER_WITNESS_RAD, tower_kit=True)
        ok, message, want = _driver_run_home(TOWER_WITNESS_RAD, tower=True)
        self.assertFalse(ok)
        self.assertEqual((glide.ok, glide.message), (False, message))
        self.assertEqual(message, arm.driver["TOWER_GLIDE_REFUSAL_DE"])
        self.assertEqual(glide.tower[0], "refused")
        self.assertEqual(installed, want)
        self.assertTrue(arm.node._torque_on)
        self.assertNotIn((1, 0), _torque_writes(sim))
        # without the kit the driver has no tower check, and neither has the bench
        glide, installed, _sim, _arm = self._bench_glide(TOWER_WITNESS_RAD, tower_kit=False)
        ok, message, want = _driver_run_home(TOWER_WITNESS_RAD, tower=False)
        self.assertTrue(ok and glide.ok)
        self.assertEqual(installed, want)

    def test_on_the_tower_the_glide_starts_after_the_pull_in(self):
        """A claw resting 300 ticks below its window: on the tower the driver re-reads until the torque-on's
        pull-in brought it inside (``_reading_after_pull_in``) and glides from there; without the tower it
        glides from the first reading. The simulated servos stop on their target here (dead zone 0): with the
        default dead zone of one tick the pull-in ends one tick outside the window, and the driver's own tower
        check then refuses the glide as unjudgeable — bench and driver alike."""
        claw_below = arm_cases.HOME_TICKS[:5] + (1748,)
        rad = tuple((t - 2048) * TICK_RAD for t in claw_below)
        for tower in (True, False):
            with self.subTest(tower=tower):
                glide, installed, _sim, arm = self._bench_glide(rad, tower_kit=tower, dead_zone=0.0)
                ok, message, want = _driver_run_home(rad, tower=tower, dead_zone=0.0)
                self.assertTrue(ok and glide.ok, (message, glide.message))
                self.assertEqual(installed, want)
                start = installed[0][0][0]
                excess = arm.driver["tower_window_excess_ticks"](start)
                self.assertEqual(excess, 0.0) if tower else self.assertGreater(excess, 290)

    def test_a_limp_arm_is_not_glided(self):
        clock, sim = _sim_arm(UPRIGHT_RAD)
        arm = _bench_on(sim, clock)
        glide = arm.glide_home()
        self.assertFalse(glide.ok)
        self.assertEqual(sim.write_log, [])


class GlideToIsJudgedFirst(unittest.TestCase):
    def test_a_target_through_the_table_is_refused_and_nothing_moves(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        self.assertTrue(arm.energise().ok)
        before = len(sim.write_log)
        glide = arm.glide_to(FLOOR_WITNESS_RAD, 2.5)
        self.assertFalse(glide.ok)
        self.assertEqual(glide.message, arm.driver["BOOT_HOME_FLOOR_REFUSAL_DE"])
        self.assertEqual(len(sim.write_log), before)
        self.assertTrue(arm.node._torque_on)

    def test_a_target_lying_back_toward_the_tower_is_refused_with_the_kit(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock, tower_kit=True)
        self.assertTrue(arm.energise().ok)
        glide = arm.glide_to(TOWER_WITNESS_RAD, 2.5)
        self.assertFalse(glide.ok)
        self.assertEqual(glide.tower[0], "refused")
        self.assertEqual(_goal_blocks(sim), [])

    def test_a_clear_target_runs_the_program_leg(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock, tower_kit=True)
        self.assertTrue(arm.energise().ok)
        start = arm.read_positions()
        installed = []
        real = arm.node._replace_trajectory
        arm.node._replace_trajectory = lambda p, s=None: installed.append(list(p)) or real(p, s)
        target = (0.0, 0.10, 2.20, -1.61, 0.0, 0.90)       # the contract's observation pose
        glide = arm.glide_to(target, 2.5)
        self.assertTrue(glide.ok, glide.message)
        self.assertEqual(installed[0], bench_arm.quintic_leg(start, target, 2.5))
        for sid, q in zip(SIX, target):
            self.assertAlmostEqual((sim.present(sid) - 2048) * TICK_RAD, q, delta=0.03)


STRETCHED_RAD = (0.0, 1.5708, 2.85, -1.2792, 0.0, 0.90)     # RG-H1's stretched preset, the claw open


def _goal_ticks(sim, sid):
    """Servo ``sid``'s goal ticks, in the order the write loop sent them (its 7-byte blocks at register 41 carrying
    the goal speed cap; the energise's seed carries the seed speed)."""
    return [w.data[1] | w.data[2] << 8 for w in sim.write_log
            if w.sid == sid and w.addr == 41 and len(w.data) == 7 and bytes(w.data[5:7]) == GOAL_SPEED_CAP]


class AGlideNeedsEveryServoPowered(unittest.TestCase):
    """A glide starts only while all six servos read ``Torque_Enable`` 1: a servo that reset (a brown-out; its
    power-on value is 0) is never glided, whatever the driver's own flag believes, and nothing is written — a goal
    write may energise a limp servo by itself (F3, bench B7 unmeasured), past the driver's seed and its guards
    (verifier finding P15-3)."""

    def test_a_reset_servo_refuses_both_glides(self):
        for kind in ("home", "to"):
            with self.subTest(glide=kind):
                clock, sim = _sim_arm(UPRIGHT_RAD)
                arm = _bench_on(sim, clock)
                self.assertTrue(arm.energise().ok)
                sim.brown_out([3])
                mark = len(sim.packets)
                glide = arm.glide_home() if kind == "home" else arm.glide_to(STRETCHED_RAD, 2.5)
                self.assertFalse(glide.ok)
                self.assertIn("servo 3", glide.message)
                self.assertIn("Torque_Enable 0", glide.message)
                self.assertEqual([p for p in sim.packets[mark:] if p.instr in (fs.WRITE, fs.SYNC_WRITE)], [])
                self.assertTrue(arm.node._torque_on, "the driver's own flag still believes the arm energised")

    def test_a_servo_that_never_answers_the_torque_read_refuses_the_glide(self):
        """``Torque_Enable`` is read again while a servo does not answer; one that never does is no proof of torque.
        A missing reply ends a SYNC_READ's chain, so the servo after it goes unread too."""
        for drops, runs in ((bench_arm.GLIDE_READ_ATTEMPTS - 1, True), (bench_arm.GLIDE_READ_ATTEMPTS, False)):
            with self.subTest(drops=drops):
                clock, sim = _sim_arm(UPRIGHT_RAD)
                arm = _bench_on(sim, clock)
                self.assertTrue(arm.energise().ok)
                sim.drop_replies(5, count=drops, addr=40)
                glide = arm.glide_home()
                self.assertEqual(glide.ok, runs, glide.message)
                if not runs:
                    self.assertIn("no Torque_Enable reading of servo(s) [5, 6]", glide.message)
                    self.assertEqual(_goal_ticks(sim, 5), [])

    def test_a_servo_in_another_torque_mode_is_no_powered_servo(self):
        """``Torque_Enable`` 2 (the damping mode some firmware has) or 128 holds no goal: only 1 is powered (verifier
        finding RVQ-11, mutant V12)."""
        for value in (2, 128):
            with self.subTest(value=value):
                clock, sim = _sim_arm(UPRIGHT_RAD)
                arm = _bench_on(sim, clock)
                self.assertTrue(arm.energise().ok)
                sim.servo(4).reg[40] = value
                glide = arm.glide_home()
                self.assertFalse(glide.ok)
                self.assertIn(f"servo 4 reads Torque_Enable {value}", glide.message)


class TheBenchClockIsFine(unittest.TestCase):
    """The bench PC runs Python 3.12 on Windows, where ``time.monotonic`` is GetTickCount64 and steps every 15.6 ms
    (gh-88494; 3.13 moved it to QueryPerformanceCounter). The bench's clock is the performance counter
    (QueryPerformanceCounter there, system-wide since 3.10 and monotonic) for the arm and the driver's bus module
    alike (verifier finding RVQ-2)."""

    def test_the_default_clock(self):
        self.assertTrue(time.get_clock_info("perf_counter").monotonic)
        self.assertIs(driver_ast.fine_time().monotonic, time.perf_counter)
        self.assertIs(driver_ast.fine_time().sleep, time.sleep)
        fb = driver_ast.load_bus()
        self.assertIs(fb.time.monotonic, time.perf_counter, "the bus module's reply deadlines")
        _clock, sim = _sim_arm()
        arm = bench_arm.BenchArm(bench_bus.open_bus("sim", serial_factory=sim.serial_factory()),
                                 say=lambda _text: None)
        self.assertIs(arm.time.monotonic, time.perf_counter, "the loops' periods, the glides, the samples")
        self.assertIs(arm.driver["time"].monotonic, time.perf_counter, "the driver's own methods")


class _Quantised:
    """The simulator's clock read through a 15.625 ms floor (Python 3.12's ``time.monotonic`` on Windows); its
    ``sleep`` exact (3.11+ sleeps on a high-resolution timer)."""

    STEP_S = 0.015625

    def __init__(self, clock):
        self._time = clock.time_module()

    def monotonic(self):
        return math.floor(self._time.monotonic() / self.STEP_S) * self.STEP_S

    def sleep(self, seconds):
        self._time.sleep(seconds)


class ACoarseClockNeverSlowsAGlide(unittest.TestCase):
    """On a clock that steps every 15.6 ms a period measures 15.6 or 31.25 ms: the stall rule must not take that for a
    stall. Measured on the old rule, the glide to the stretched pose ended its goals at 3.18 s against its planned
    2.5 s, and returned with its leg still on the rail (verifier finding RVQ-2)."""

    def _leg(self, coarse):
        clock, sim = _sim_arm()
        tm = _Quantised(clock) if coarse else clock.time_module()
        bus = bench_bus.open_bus("sim", fb=driver_ast.load_bus(clock.time_module()),
                                 serial_factory=sim.serial_factory())
        arm = bench_arm.BenchArm(bus, time_module=tm, say=lambda _text: None)
        self.assertTrue(arm.energise().ok)
        mark = len(sim.write_log)
        planned = bench_arm.quintic_leg(arm.read_positions(), STRETCHED_RAD, 2.5)[-1][1]
        glide = arm.glide_to(STRETCHED_RAD, 2.5)
        self.assertTrue(glide.ok, glide.message)
        self.assertEqual(arm.node._traj_points, [], "the glide returns with its leg off the rail")
        goals = [(w.t_us / 1e6, w.data[1] | w.data[2] << 8) for w in sim.write_log[mark:]
                 if w.sid == 3 and w.addr == 41 and len(w.data) == 7 and bytes(w.data[5:7]) == GOAL_SPEED_CAP]
        final = goals[-1][1]
        return next(t for t, g in goals if g == final) - goals[0][0], planned, arm.period_s

    def test_the_glide_keeps_its_planned_time(self):
        """Both clocks end the leg's goals within its planned time and two periods, and the coarse clock's differs
        from the fine clock's by no more than its own resolution: a 15.6 ms step at the leg's install and one at each
        reading, and the write after them (measured: 2.488 s against 2.44 s, planned 2.5 s; the old rule: 3.06 s)."""
        fine, planned, period = self._leg(False)
        coarse, _planned, _period = self._leg(True)
        self.assertLessEqual(fine, planned + 2 * period)
        self.assertLessEqual(coarse, planned + 2 * period)
        self.assertLessEqual(abs(coarse - fine), 2 * _Quantised.STEP_S + period)


class AGlideTheDriverStopsIsNotDone(unittest.TestCase):
    """A servo silent for a second mid-glide makes the driver latch its bus fault and empty the rail: the arm halts
    where it is. The glide then reports itself stopped, never done (verifier finding RVQ-4)."""

    def test_both_glides(self):
        for kind in ("home", "to"):
            with self.subTest(glide=kind):
                clock, sim = _sim_arm(UPRIGHT_RAD if kind == "home" else None)
                arm = _bench_on(sim, clock)
                self.assertTrue(arm.energise().ok)

                def on_tick(_arm, k, _t):
                    if k == 40:
                        sim.set_silent(5)

                glide = (arm.glide_home(on_tick=on_tick) if kind == "home"
                         else arm.glide_to(STRETCHED_RAD, 2.5, on_tick=on_tick))
                self.assertFalse(glide.ok)
                self.assertTrue(glide.stopped)
                self.assertIn("the driver's bus fault", glide.message)
                self.assertTrue(arm.node._bus_fault)

    def test_a_leg_taken_off_the_rail_is_no_arrival(self):
        """A leg replaced on the rail mid-way (here an ``on_tick`` that halts the arm) did not run to its end either,
        bus fault or not: the glide reports itself stopped."""
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        self.assertTrue(arm.energise().ok)

        def on_tick(a, k, _t):
            if k == 40:
                a.halt()

        glide = arm.glide_to(STRETCHED_RAD, 2.5, on_tick=on_tick)
        self.assertFalse(glide.ok)
        self.assertTrue(glide.stopped)
        self.assertIn("taken off the rail", glide.message)
        self.assertFalse(arm.node._bus_fault)

    def test_a_refusal_before_motion_is_not_stopped(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        self.assertTrue(arm.energise().ok)
        glide = arm.glide_to(FLOOR_WITNESS_RAD, 2.5)
        self.assertFalse(glide.ok)
        self.assertFalse(glide.stopped)


class ThePeriodsCheckComesBeforeItsWrite(unittest.TestCase):
    """``on_tick`` runs after the period's read and before its goal write: a check there (RG-H1's reset watch)
    decides whether that goal is written at all (verifier finding RVQ-5)."""

    def test_an_on_tick_that_raises_leaves_its_period_unwritten(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        self.assertTrue(arm.energise().ok)

        def on_tick(_arm, k, _t):
            if k == 30:
                raise RuntimeError("a check stops the glide")

        with self.assertRaises(RuntimeError):
            arm.glide_to(STRETCHED_RAD, 2.5, on_tick=on_tick)
        self.assertEqual(len(_goal_ticks(sim, 3)), 30, "periods 0 to 29 wrote their goals, period 30 none")


class AGlideStartsFromTwoReadingsThatAgree(unittest.TestCase):
    """A reply whose one-byte checksum passed a corrupted value must not become a leg's start: the leg's first goal
    would step the servo by the corruption. A start is two consecutive readings that agree within
    ``START_AGREE_TICKS`` (verifier finding RVQ-8)."""

    def test_a_corrupted_start_reading(self):
        """The first or the second read corrupted by 300 ticks: the leg starts within a few ticks of where the arm
        stands (a bound of the test's own: one read from the constant would move with it)."""
        self.assertEqual(bench_arm.START_AGREE_TICKS, 4)
        for kind, nth in itertools.product(("home", "to"), (1, 2)):
            with self.subTest(glide=kind, corrupted_read=nth):
                clock, sim = _sim_arm(UPRIGHT_RAD)
                arm = _bench_on(sim, clock)
                self.assertTrue(arm.energise().ok)
                real, corrupted, reads = arm.bus.sync_read, [], []

                def sync_read(addr, length, ids, nth=nth):
                    out = real(addr, length, ids)
                    if addr == 56 and length == 6:
                        reads.append(1)
                        if len(reads) == nth and 3 in out:
                            error, data = out[3]
                            tick = (data[0] | data[1] << 8) + 300
                            out[3] = (error, bytes([tick & 0xFF, tick >> 8]) + bytes(data[2:]))
                            corrupted.append(tick)
                    return out

                arm.bus.sync_read = sync_read
                before = sim.present(3)
                glide = arm.glide_home() if kind == "home" else arm.glide_to(STRETCHED_RAD, 2.5)
                self.assertTrue(glide.ok, glide.message)
                self.assertEqual(len(corrupted), 1)
                self.assertLessEqual(abs(_goal_ticks(sim, 3)[0] - before), 4)


class AGlideReadsItsStartAgain(unittest.TestCase):
    """A glide's start reading is read again when a reply is dropped (the driver's own rule for its post-energise
    read: one dropped CDC-ACM reply never ends a step); only ``GLIDE_READ_ATTEMPTS`` dropped in a row refuse the
    glide, and then nothing moves (verifier finding P15-2: one dropped reply at the glide to a hold's pose ended the
    session with a torque-off at HOME)."""

    def test_dropped_replies(self):
        attempts = bench_arm.GLIDE_READ_ATTEMPTS
        self.assertGreaterEqual(attempts, 3, "twice the one dropped reply measured, retried")
        for kind in ("home", "to"):
            for drops in (1, attempts - 1, attempts):
                with self.subTest(glide=kind, drops=drops):
                    clock, sim = _sim_arm(UPRIGHT_RAD)
                    arm = _bench_on(sim, clock)
                    self.assertTrue(arm.energise().ok)
                    sim.drop_replies(3, count=drops, addr=56)
                    glide = arm.glide_home() if kind == "home" else arm.glide_to(STRETCHED_RAD, 2.5)
                    self.assertEqual(glide.ok, drops < attempts, glide.message)
                    self.assertEqual(bool(_goal_ticks(sim, 3)), drops < attempts)

    def test_a_fresh_reading_is_read_again(self):
        """``read_positions`` (a glide's arrival, B2's and PULL-IN's readings) reads again while a reply is missing:
        ``GLIDE_READ_ATTEMPTS`` dropped in a row are no reading, one fewer is; a port error is a dropped reply."""
        attempts = bench_arm.GLIDE_READ_ATTEMPTS
        for drops in (attempts - 1, attempts):
            with self.subTest(drops=drops):
                clock, sim = _sim_arm(UPRIGHT_RAD)
                arm = _bench_on(sim, clock)
                sim.drop_replies(3, count=drops, addr=56)
                self.assertEqual(arm.read_positions() is not None, drops < attempts)
        clock, sim = _sim_arm(UPRIGHT_RAD)
        arm = _bench_on(sim, clock)
        real, raised = arm.node._read_positions_once, []

        def once_wedged():
            if not raised:
                raised.append(True)
                raise OSError("Write timeout")
            return real()

        arm.node._read_positions_once = once_wedged
        self.assertIsNotNone(arm.read_positions())
        self.assertEqual(raised, [True])

    def test_a_port_error_at_the_start_read_is_a_dropped_reply(self):
        """pyserial's write timeout (an ``OSError``) on the start reading is read again like a missing reply."""
        clock, sim = _sim_arm(UPRIGHT_RAD)
        arm = _bench_on(sim, clock)
        self.assertTrue(arm.energise().ok)
        real, raised = arm.node._read_positions_once, []

        def once_wedged():
            if not raised:
                raised.append(True)
                raise OSError("Write timeout")
            return real()

        arm.node._read_positions_once = once_wedged
        glide = arm.glide_to(STRETCHED_RAD, 2.5)
        self.assertTrue(glide.ok, glide.message)
        self.assertEqual(raised, [True])


class AStallNeverMakesAJump(unittest.TestCase):
    """The bench runs its loops on one thread, so anything that holds it up (a print into a Windows console in
    selection mode, a slow read) stops the goal writes for that long. When the loop resumes, the goal moves on along
    its path by one period a step, never by the stall: measured on the old loop, a 1 s stall 40 ticks into the glide
    to the stretched pose made servo 3 step 919 ticks (1.41 rad) between two writes, against 22 without one
    (verifier finding P15-7)."""

    def _largest_step(self, stall_s):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        self.assertTrue(arm.energise().ok)

        def on_tick(_arm, k, _t):
            if k == 40 and stall_s:
                clock.advance(int(stall_s * 1e6))

        glide = arm.glide_to(STRETCHED_RAD, 2.5, on_tick=on_tick)
        self.assertTrue(glide.ok, glide.message)
        self.assertEqual(arm.node._traj_points, [], "the glide returns with its leg off the rail after any stall")
        goals = _goal_ticks(sim, 3)
        self.assertAlmostEqual((goals[-1] - 2048) * TICK_RAD, STRETCHED_RAD[2], delta=0.002, msg="it got there")
        return max(abs(b - a) for a, b in zip(goals, goals[1:]))

    def test_a_stall_mid_glide(self):
        calm = self._largest_step(0.0)
        self.assertLess(calm, 40)
        for stall_s in (0.1, 1.0, 2.0):     # five periods (past the two a coarse clock may show), 1 s, 2 s
            with self.subTest(stall_s=stall_s):
                self.assertLessEqual(self._largest_step(stall_s), calm + 1)


class QuinticLegIsBuildSegment(unittest.TestCase):
    """``quintic_leg`` is the server's ``build_segment`` (the leg every Roboter-Studio program publishes)."""

    def test_equal_points_and_times(self):
        parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
        if parent not in sys.path:
            sys.path.insert(0, parent)
        from physical_ai_server.workflow import trajectory_builder as tb
        cases = [((0.0, 0.64, 0.64, 0.0, 0.0, 0.9), (0.0, 0.1, 2.2, -1.61, 0.0, 0.9), 2.5),
                 ((0.0, 0.64, 0.64, 0.0, 0.0, 0.9), (1.5, 1.9, 2.0, -1.6, 1.0, 0.05), 1.25),   # stretched
                 ((0.1, 0.2, 0.3, 0.4, 0.5, 0.6), (0.1, 0.2, 0.3, 0.4, 0.5, 0.6), 0.5),        # no motion
                 ((0.0,) * 6, (0.3,) * 6, 0.0)]                                                   # duration 0
        for a, b, dur in cases:
            with self.subTest(dur=dur):
                self.assertEqual(bench_arm.quintic_leg(a, b, dur), tb.build_segment(list(a), list(b), dur))


class WriteStepIsTheDriversWriteLoop(unittest.TestCase):
    """``BenchArm.write_step`` is one iteration of the driver's ``_write_loop``: on the same trajectory and the
    same clock both put the same goal blocks on the wire, and both stop writing one second after its end."""

    def _points(self):
        return bench_arm.quintic_leg((0.0, 0.64, 0.64, 0.0, 0.0, 0.9), (0.0, 0.1, 2.2, -1.61, 0.0, 0.9), 2.5)

    def test_same_goal_blocks(self):
        n_iter = 200
        points = self._points()
        # the driver's loop
        clock, sim = _sim_arm(torque=True)
        tm = clock.time_module()
        fb = driver_ast.load_bus(tm)
        d = driver_ast.load_driver(fb, tm, extra_methods=("_write_loop",))
        node = type("WriteLoopStub", (bench_arm.BenchNode,),
                    {name: d[name] for name in ("_write_loop", "_write_targets", "_replace_trajectory")})(
            fb.FeetechBus("sim", serial_factory=sim.serial_factory()), tm, lambda _t: None)
        node._torque_on = True
        node._replace_trajectory(points, tm.monotonic())
        left = [n_iter]

        class _Stop:
            def is_set(self):
                left[0] -= 1
                return left[0] < 0

        node._stop = _Stop()
        node._write_loop()
        want = _goal_blocks(sim)
        # the bench's step, paced the way the driver's loop paces itself
        clock2, sim2 = _sim_arm(torque=True)
        arm = _bench_on(sim2, clock2)
        arm.node._torque_on = True
        arm.node._replace_trajectory(points, arm.time.monotonic())
        for _ in range(n_iter):
            t0 = arm.time.monotonic()
            arm.write_step()
            arm.time.sleep(max(0.0, arm.period_s - (arm.time.monotonic() - t0)))
        got = _goal_blocks(sim2)
        self.assertEqual(got, want)
        # the leg's 2.5 s and one second holding its end at 50 Hz (iterations 0 … 175), and the iteration that
        # finds it over still writes its end before it drops it (the driver's order)
        self.assertEqual(len(got), int(round((2.5 + 1.0) * 50)) + 2)


class _AsTheDriverSpellsIt(ast.NodeTransformer):
    """``write_step``'s spelling turned into the driver's: ``node`` → ``self``, ``t`` → ``time``,
    ``self.driver["interpolate_trajectory"]`` → ``interpolate_trajectory``."""

    def visit_Name(self, node):
        return ast.copy_location(ast.Name({"node": "self", "t": "time"}.get(node.id, node.id), node.ctx), node)

    def visit_Subscript(self, node):
        if (isinstance(node.value, ast.Attribute) and node.value.attr == "driver"
                and isinstance(node.slice, ast.Constant)):
            return ast.copy_location(ast.Name(node.slice.value, ast.Load()), node)
        return self.generic_visit(node)


def _function(path, name, class_name=None):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    scope = tree.body
    if class_name is not None:
        scope = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name).body
    return next(n for n in scope if isinstance(n, ast.FunctionDef) and n.name == name)


def write_loop_iteration():
    """The driver's ``_write_loop`` iteration minus its pacing: the ``while`` body without its first statement
    (``t0 = time.monotonic()``) and its last two (``elapsed``, ``time.sleep``), the annotation of ``target``
    dropped — as ``ast.dump`` strings."""
    loop = _function(reference_paths.abspath(reference_paths.DRIVER_NODE), "_write_loop", "FeetechArmNode")
    (while_node,) = [n for n in loop.body if isinstance(n, ast.While)]
    body = while_node.body
    pacing_head, pacing_tail = ast.dump(body[0]), [ast.dump(n) for n in body[-2:]]
    assert "monotonic" in pacing_head and "sleep" in pacing_tail[-1], (pacing_head, pacing_tail)
    out = []
    for n in body[1:-2]:
        if isinstance(n, ast.AnnAssign):
            n = ast.Assign(targets=[n.target], value=n.value)
        out.append(ast.dump(n))
    return out


def write_step_iteration():
    """The bench's ``write_step`` without its first statement (``node, t = self.node, self.time``), in the
    driver's spelling."""
    step = _function(os.path.join(_REPO, "native", "bench", "lib", "bench_arm.py"), "write_step", "BenchArm")
    body = [n for n in step.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    assert ast.dump(body[0]).count("Tuple") == 2, ast.dump(body[0])
    return [ast.dump(_AsTheDriverSpellsIt().visit(n)) for n in body[1:]]


class WriteStepIsTheLoopsAst(unittest.TestCase):
    """The one mirrored piece, by its syntax: ``write_step`` is the driver's write-loop iteration statement
    for statement (every gate included), so a gate added to the driver, or dropped from the bench, fails here
    before it can change a byte."""

    def test_same_statements(self):
        self.assertEqual(write_step_iteration(), write_loop_iteration())

    def test_the_comparison_sees_a_dropped_gate(self):
        loop = write_loop_iteration()
        mutated = [d.replace("Attribute(value=Name(id='self', ctx=Load()), attr='_bus_fault', ctx=Load())",
                             "Constant(value=False)") for d in loop]
        self.assertNotEqual(mutated, loop, "the driver's loop gates on _bus_fault")


class HalfLoadedDriverIsRefused(unittest.TestCase):
    """``load_driver`` raises ``LookupError`` naming whatever the driver file no longer defines: a constant, a
    function, a method — never a namespace with a hole the bench would find only on the arm."""

    def _load_with(self, old, new):
        path = reference_paths.abspath(reference_paths.DRIVER_NODE)
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        self.assertEqual(source.count(old), 1, old)
        tmp = tempfile.mkdtemp(prefix="driver_")
        self.addCleanup(shutil.rmtree, tmp, True)
        copy = os.path.join(tmp, os.path.basename(path))
        with open(copy, "w", encoding="utf-8") as fh:
            fh.write(source.replace(old, new))
        driver_ast.load_scene_split()        # the driver's sibling, from its real directory (loaded once)
        real = driver_ast._path
        with mock.patch.object(driver_ast, "_path", lambda name: copy if name == "DRIVER_NODE" else real(name)):
            return driver_ast.load_driver(driver_ast.load_bus())

    def test_the_real_driver_loads_whole(self):
        d = driver_ast.load_driver(driver_ast.load_bus())
        for name in driver_ast.CONSTANTS + driver_ast.FUNCTIONS + driver_ast.METHODS:
            self.assertIn(name, d)

    def test_a_missing_function_method_or_constant(self):
        for old, new, name in (("\ndef interpolate_trajectory(", "\ndef interpolate_trajectory_v2(",
                                "interpolate_trajectory"),
                               ("    def _write_targets(", "    def _write_targets_v2(", "_write_targets"),
                               ("\nTOWER_PULL_IN_POLL_S = ", "\nTOWER_PULL_IN_POLL_S_V2 = ",
                                "TOWER_PULL_IN_POLL_S")):
            with self.subTest(name=name):
                with self.assertRaises(LookupError) as ctx:
                    self._load_with(old, new)
                self.assertIn(repr(name), str(ctx.exception))


class TheLoop(unittest.TestCase):
    def test_hold_reads_at_50_hz_and_writes_nothing(self):
        clock, sim = _sim_arm(torque=True)
        arm = _bench_on(sim, clock)
        arm.node._torque_on = True
        seen = []
        arm.node.on_joint_state = seen.append
        arm.hold(1.0)
        self.assertEqual(len(seen), 50)
        self.assertEqual(sim.write_log, [])
        self.assertEqual(list(seen[-1].name), list(arm.driver["JOINT_NAMES"]))

    def test_on_tick_sees_every_period(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        ticks = []
        arm.run(0.5, on_tick=lambda a, k, t: ticks.append((k, round(t, 4))))
        self.assertEqual([k for k, _t in ticks], list(range(25)))


class LeavingSwitchesTheTorqueOff(unittest.TestCase):
    """Every way out of a bench session ends with the driver's torque-off."""

    def _energised(self):
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        self.assertTrue(arm.energise().ok)
        return arm, sim

    def assert_limp(self, sim):
        self.assertEqual(_torque_writes(sim)[-6:], [(sid, 0) for sid in SIX])
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def test_an_exception_inside_the_session(self):
        arm, sim = self._energised()
        with self.assertRaises(RuntimeError):
            with arm:
                raise RuntimeError("operator script failed")
        self.assert_limp(sim)

    def test_ctrl_c_inside_the_session(self):
        arm, sim = self._energised()
        with self.assertRaises(KeyboardInterrupt):
            with arm:
                raise KeyboardInterrupt
        self.assert_limp(sim)

    def test_a_normal_end_and_close_twice(self):
        arm, sim = self._energised()
        with arm:
            pass
        arm.close()
        self.assert_limp(sim)
        self.assertEqual(len([w for w in _torque_writes(sim) if w[1] == 0]), 6, "one torque-off, not two")

    def test_a_failed_torque_off_says_to_switch_off_the_supply(self):
        arm, sim = self._energised()
        sim.brown_out()
        for sid in SIX:
            sim.set_silent(sid)
        arm.node._bus.sync_write = lambda *a, **k: (_ for _ in ()).throw(OSError("port gone"))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            arm.close()
        self.assertIn("Switch off the arm's 12 V supply", err.getvalue())

    def test_a_second_ctrl_c_during_the_torque_off_is_retried(self):
        """The operator's second Ctrl+C lands in the torque-off write: the torque-off is tried once more, the
        arm ends limp, and the interrupt still ends the program."""
        arm, sim = self._energised()
        real = arm.node._bus.sync_write
        calls = []

        def interrupted_once(addr, per_servo):
            calls.append(addr)
            if addr == 40 and calls.count(40) == 1:
                raise KeyboardInterrupt
            return real(addr, per_servo)

        arm.node._bus.sync_write = interrupted_once
        err = io.StringIO()
        with self.assertRaises(KeyboardInterrupt), contextlib.redirect_stderr(err):
            with arm:
                raise KeyboardInterrupt
        self.assert_limp(sim)
        self.assertTrue(arm.closed)
        self.assertEqual(err.getvalue(), "")

    def test_a_torque_off_that_never_lands_warns_and_leaves_close_to_atexit(self):
        arm, sim = self._energised()
        real = arm.node._bus.sync_write

        def always_interrupted(addr, per_servo):
            if addr == 40:
                raise KeyboardInterrupt
            return real(addr, per_servo)

        arm.node._bus.sync_write = always_interrupted
        err = io.StringIO()
        with self.assertRaises(KeyboardInterrupt), contextlib.redirect_stderr(err):
            arm.close()
        self.assertIn("TORQUE-OFF FAILED", err.getvalue())
        self.assertFalse(arm.closed, "atexit tries again")
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)
        arm.node._bus.sync_write = real            # atexit's call, the port still open
        with contextlib.redirect_stderr(io.StringIO()):
            arm.close()
        self.assertTrue(arm.closed)
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def test_left_energised_for_the_operators_12v_switch(self):
        """After ``leave_energised`` (a held pose the script could not glide back from) every way out closes the
        port and sends no torque-off — the operator supports the arm and switches the 12 V off — and says so."""
        arm, sim = self._energised()
        arm.leave_energised()
        err = io.StringIO()
        with self.assertRaises(KeyboardInterrupt), contextlib.redirect_stderr(err):
            with arm:
                raise KeyboardInterrupt
        self.assertEqual([w for w in _torque_writes(sim) if w[1] == 0], [])
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)
        self.assertTrue(arm.closed)
        self.assertIn(bench_arm.LEFT_ENERGISED, err.getvalue())
        with contextlib.redirect_stderr(err):
            arm.close()                            # atexit's call: nothing more
        self.assertEqual(err.getvalue().count(bench_arm.LEFT_ENERGISED), 1)
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)

    def test_left_to_a_script_that_never_energised_it_sends_and_says_nothing(self):
        """A script that keeps every torque-off to itself (``leave_energised`` before its first torque-on) and ends
        before one: the way out writes nothing — an arm energised by an earlier run is never dropped by a run that
        did not touch it — and does not claim to have left the torque on."""
        clock, sim = _sim_arm()
        arm = _bench_on(sim, clock)
        arm.leave_energised()
        err = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(err):
            with arm:
                raise SystemExit("refused before anything was sent")
        self.assertEqual(sim.write_log, [])
        self.assertEqual(err.getvalue(), "")
        self.assertTrue(arm.closed)

    def test_left_energised_says_what_the_servos_answer(self):
        """The way out's sentence is read from the servos, not from the driver's flag (a reset does not clear
        ``_torque_on``): the capitals only while a servo reads Torque_Enable 1; a servo that does not answer (the 12 V
        the operator switched off, a loose plug) the plain line; all six limp, nothing (verifier finding RVQ-3: the
        capitals after the operator had switched the 12 V off taught him to ignore them)."""
        cases = (("all reset", None, (), None), ("one reset", [3], (), bench_arm.LEFT_ENERGISED),
                 ("one silent", [], (5,), bench_arm.LEFT_ENERGISED),
                 ("only a silent one may hold", [1, 2, 3, 4, 5], (6,), "No answer from servo(s) [6]"),
                 ("the 12 V off", [], SIX, "No answer from servo(s) [1, 2, 3, 4, 5, 6]"))
        for case, reset, silent, said in cases:
            with self.subTest(case=case):
                arm, sim = self._energised()
                arm.leave_energised()
                if reset is None or reset:
                    sim.brown_out(reset)
                for sid in silent:
                    sim.set_silent(sid)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    arm.close()
                if said is None:
                    self.assertEqual(err.getvalue(), "")
                else:
                    self.assertIn(said, err.getvalue())
                if said != bench_arm.LEFT_ENERGISED:
                    self.assertNotIn("STILL ENERGISED", err.getvalue())
                self.assertEqual([w for w in _torque_writes(sim) if w[1] == 0], [], "and nothing switched off")

    def test_a_servo_neither_on_nor_off_is_said_energised(self):
        """A servo that answers Torque_Enable 2 (a damping mode) or 128 while the rest read 0 is no proof the arm is
        limp: the way out says the capitals (verifier finding FVQ-4)."""
        for value in (2, 128):
            with self.subTest(value=value):
                arm, sim = self._energised()
                arm.leave_energised()
                for sid in SIX:
                    sim.servo(sid).reg[40] = value if sid == 6 else 0
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    arm.close()
                self.assertIn(bench_arm.LEFT_ENERGISED, err.getvalue())

    def test_an_arm_built_keeping_its_torque(self):
        """A script that keeps every torque-off to itself says so when it builds the arm (``keep_torque``), before
        anything can end it: a way out before its first line sends nothing (verifier finding RVQ-10)."""
        clock, sim = _sim_arm(torque=True)
        arm = _bench_on(sim, clock, keep_torque=True)
        with self.assertRaises(KeyboardInterrupt), contextlib.redirect_stderr(io.StringIO()):
            with arm:
                raise KeyboardInterrupt
        self.assertEqual(sim.write_log, [])
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)

    def test_only_an_answer_to_the_question_releases_the_torque_off(self):
        """After ``leave_energised`` the record's ``write_then_release`` asks ``LIMP_AT_END``: an answer releases the
        torque-off at the way out; a question that gets none (end of input, Ctrl+C) leaves the arm energised."""
        for answer, limp in (("", True), (EOFError, False), (KeyboardInterrupt, False)):
            with self.subTest(answer=answer):
                arm, sim = self._energised()
                arm.leave_energised()

                def ask(prompt, answer=answer):
                    self.assertEqual(prompt, bench_arm.LIMP_AT_END)
                    if isinstance(answer, str):
                        return answer
                    raise answer

                try:
                    self.assertEqual(bench_arm.write_then_release(arm, ask, lambda: "folder"), "folder")
                except (EOFError, KeyboardInterrupt):
                    self.assertFalse(limp)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    arm.close()
                self.assertEqual([sim.torque(sid) for sid in SIX], [0 if limp else 1] * 6)
                self.assertEqual(bench_arm.LEFT_ENERGISED in err.getvalue(), not limp)

    def test_sigterm_becomes_keyboard_interrupt(self):
        arm, _sim = self._energised()
        before = {name: signal.getsignal(getattr(signal, name)) for name in ("SIGTERM",)}
        try:
            bench_arm.protect(arm)
            handler = signal.getsignal(signal.SIGTERM)
            with self.assertRaises(KeyboardInterrupt):
                handler(signal.SIGTERM, None)
        finally:
            signal.signal(signal.SIGTERM, before["SIGTERM"])
            arm.close()


if __name__ == "__main__":
    unittest.main()
