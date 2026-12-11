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

import contextlib
import io
import os
import signal
import sys
import threading
import types
import unittest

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


def _sim_arm(rad=None, torque=False):
    clock = fs.SimClock()
    sim = fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS if rad is None else _ticks(rad),
                    torque=torque, clock=clock)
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


def _driver_run_home(rad, tower):
    """The driver's own ``run_home`` on a stand-in over a simulated arm at ``rad`` (energised):
    ``(ok, message, installed points)``."""
    clock, sim = _sim_arm(rad, torque=True)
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

    def _bench_glide(self, rad, tower_kit=False):
        clock, sim = _sim_arm(rad)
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
