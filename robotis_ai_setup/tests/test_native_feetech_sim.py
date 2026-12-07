# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Feetech bus simulator against today's driver and provisioning tool (spec B, B06).

The simulator is the oracle of the kernel tests (B08) and of the provisioning tests (B11), so it
is proven here the only way an oracle can be: today's driver node, its bus module and the
provisioning tool — all unchanged, loaded read-only through ``native/protocol/reference_paths.py``
— run against it and reach the verdicts they reach on the bench. Their clock is the simulator's
(the bus module and the driver node get its ``time`` stand-in), so every timeline is exact and no
test waits on the wall clock; one class (``RealClockCommitDelay``) runs the unmodified bus module
on the real clock.
"""

from __future__ import annotations

import math
import os
import sys
import time
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_devboard import arm_cases  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

V1_WINDOWS = [(1024, 3072), (2048, 4095), (2048, 4095), (796, 3300), (1024, 3072), (2048, 3072)]
SIX = (1, 2, 3, 4, 5, 6)
# A jig: the raw encoder ticks of a freshly assembled arm whose joints all stand at the URDF zero
# (any value but the seam's 0 works; the provisioning tool turns each into its designed 2048).
JIG_RAW = (1500, 3100, 700, 2600, 3900, 23)


def _factory_arm(raw=JIG_RAW, **kw):
    return fs.v1_arm(state="factory", raw=raw, **kw)


def _provisioned(present=arm_cases.HOME_TICKS, **kw):
    return fs.v1_arm(state="provisioned", present=present, **kw)


def _torque_writes(sim):
    """[(servo id, value)] of every Torque_Enable byte the host wrote, in order."""
    return [(w.sid, w.data[40 - w.addr]) for w in sim.write_log if w.addr <= 40 < w.addr + len(w.data)]


class DriverAgainstSim(unittest.TestCase):
    """Acceptance 1 and 2: the driver's boot probe, the provisioning tool and the driver's torque
    choke point reach on the simulated arm the verdicts they reach on a real one."""

    def setUp(self):
        self.clock = fs.SimClock()
        self.h = dh.DriverHarness(self.clock)

    def test_probe_refuses_unprovisioned_sim_arm(self):
        sim = _factory_arm(clock=self.clock)
        ok, message, notes = self.h.probe(self.h.open_bus(sim))
        self.assertFalse(ok)
        self.assertIn("EEPROM-Positionsgrenzen", message)
        # The first servo's factory window, named exactly as the driver names it.
        self.assertIn("Servo 1: EEPROM-Positionsgrenzen [0, 4095]", message)
        self.assertIn("[1024, 3072]", message)
        self.assertEqual(notes, [])
        self.assertEqual(sim.write_log, [], "the probe never writes")

    def test_provision_then_probe_passes(self):
        sim = _factory_arm(clock=self.clock)
        bus = self.h.open_bus(sim, timeout_s=0.2)
        record, out = self.h.provision(bus, serial="V1-SIM")
        self.assertEqual([(s["range_min"], s["range_max"]) for s in record["servos"]], V1_WINDOWS)
        self.assertEqual([s["model_number"] for s in record["servos"]], [777, 2825, 2825, 777, 777, 777])
        self.assertEqual([s["max_torque"] for s in record["servos"]], [800] * 5 + [150])
        self.assertEqual(record["profile_id"], "v1_studio")
        self.assertIn("Jig-Endkontrolle", out)
        for sid in SIX:
            self.assertEqual(sim.present(sid), 2048, sid)
        ok, message, notes = self.h.probe(self.h.open_bus(sim))
        self.assertEqual((ok, message), (True, ""))
        self.assertEqual(notes, [])
        # The provisioning persisted (it wrote with Lock 0): a power cycle keeps it.
        sim.brown_out()
        self.assertEqual(self.h.probe(self.h.open_bus(sim))[:2], (True, ""))

    def test_provision_normalises_quirky_factory_servos(self):
        # Servo 2 ships Response_Status_Level 0 (acks no WRITE), servo 3 multi-turn (Phase bit 4),
        # servo 5 Angular_Resolution 2 and servo 6 a legacy Homing_Offset of +85 with its jig raw
        # tick at 23, the bench-observed seam case.
        sim = _factory_arm(clock=self.clock)
        sim.servo(2).poke(8, 0)
        sim.servo(3).poke(18, 0x10)
        sim.servo(5).poke(30, 2)
        sim.servo(6).poke_u16(31, 85)
        self.assertEqual(sim.present(6), (23 - 85) % 4096)
        record, _out = self.h.provision(self.h.open_bus(sim, timeout_s=0.2), serial="V1-SIM")
        self.assertEqual(record["servos"][5]["homing_offset"], 23 - 2048)
        self.assertEqual([s["angular_resolution"] for s in record["servos"]], [1] * 6)
        self.assertEqual(sim.servo(2).peek(8), 1)
        self.assertEqual(sim.servo(3).peek(18) & 0x10, 0)
        self.assertEqual(self.h.probe(self.h.open_bus(sim))[:2], (True, ""))

    def test_set_torque_refuses_edge_joint3_4060(self):
        ticks = list(arm_cases.HOME_TICKS)
        ticks[2] = 4060
        sim = _provisioned(present=ticks, clock=self.clock)
        node = self.h.node(self.h.open_bus(sim))
        self.assertFalse(node.set_torque(True))
        self.assertEqual(node._torque_refusal[0], "edge")
        self.assertIn("Gelenk 3 (Tick 4060)", node._torque_refusal[1])
        self.assertEqual(sim.write_log, [], "an edge refusal touches no register")
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def test_set_torque_aborts_a_forced_wrap_wrong_way(self):
        ticks = list(arm_cases.HOME_TICKS)
        ticks[2] = 4050  # 45 ticks from the seam: the edge guard allows it
        sim = _provisioned(present=ticks, clock=self.clock)
        # At the Torque_Enable write the joint is forced across the 4095/0 seam (+51 ticks).
        sim.on_write(40, 1, lambda s: s.force_present(3, 5))
        node = self.h.node(self.h.open_bus(sim))
        self.assertFalse(node.set_torque(True))
        self.assertEqual(node._torque_refusal[0], "wrongway")
        self.assertIn("Gelenk 3 (Ziel 4050, Ist 5)", node._torque_refusal[1])
        self.assertFalse(node._torque_on)
        last = sim.write_log[-6:]
        self.assertEqual([(w.instr, w.sid, w.addr, w.data) for w in last],
                         [("SYNC_WRITE", sid, 40, b"\x00") for sid in SIX])
        self.assertEqual(_torque_writes(sim), [(sid, 1) for sid in SIX] + [(sid, 0) for sid in SIX])
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def test_set_torque_energises_a_healthy_arm_and_seeds_goal_equals_present(self):
        sim = _provisioned(clock=self.clock)
        node = self.h.node(self.h.open_bus(sim))
        self.assertTrue(node.set_torque(True), node._torque_refusal)
        seed = [w for w in sim.write_log if w.addr == 41]
        self.assertEqual([w.sid for w in seed], list(SIX))
        for w, tick in zip(seed, arm_cases.HOME_TICKS):
            # Acceleration 50, Goal = Present, Goal_Time 0, Goal_Speed 200 (the driver's seed block).
            self.assertEqual(w.data, bytes([50, tick & 0xFF, tick >> 8, 0, 0, 200, 0]))
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)
        self.clock.advance(500_000)
        self.assertEqual([sim.present(sid) for sid in SIX], list(arm_cases.HOME_TICKS), "it holds where it was")


class BrownOut(unittest.TestCase):
    """Acceptance 3: a brown-out is a power cycle of the servo — RAM to its power-on values,
    the EEPROM to what was last written with Lock 0."""

    def test_brown_out_resets_ram_and_keeps_only_committed_eeprom(self):
        clock = fs.SimClock()
        h = dh.DriverHarness(clock)
        sim = _provisioned(clock=clock)
        bus = h.open_bus(sim, timeout_s=0.2)   # an EEPROM commit needs the provisioning tool's budget
        node = h.node(bus)
        self.assertTrue(node.set_torque(True))
        bus.write(4, 48, bytes([0x2C, 0x01]))          # Torque_Limit 300 (RAM)
        bus.write(4, 13, bytes([65]))                  # Max_Temperature with Lock 1: not committed
        bus.write(4, 55, b"\x00")                      # Lock 0 (RAM) …
        bus.write(4, 36, bytes([70]))                  # … so Overload_Torque 70 is committed
        self.assertEqual(sim.torque(4), 1)
        sim.brown_out([4])
        self.assertEqual(bus.read(4, 40, 1)[1], b"\x00")              # Torque_Enable 0
        self.assertEqual(bus.read(4, 41, 1)[1], b"\x00")              # Acceleration 0
        self.assertEqual(bus.read_u16(4, 46), 0)                       # Goal_Speed 0
        self.assertEqual(bus.read_u16(4, 44), 0)                       # Goal_Time 0
        self.assertEqual(bus.read(4, 55, 1)[1], b"\x01")              # Lock 1
        self.assertEqual(bus.read_u16(4, 48), 800)                     # Torque_Limit = Max_Torque_Limit
        self.assertEqual(bus.read_u16(4, 42), bus.read_u16(4, 56))     # goal = present
        self.assertEqual(bus.read(4, 13, 1)[1][0], fs.FACTORY_DEFAULTS[13])
        self.assertEqual(bus.read(4, 36, 1)[1][0], 70)
        # The other servos kept their RAM: still torqued.
        self.assertEqual([sim.torque(sid) for sid in SIX], [1, 1, 1, 0, 1, 1])
        # The driver's belief does not see it (its documented residual): it still says torqued.
        self.assertTrue(node._torque_on)


class SyncReadTailBreak(unittest.TestCase):
    """Acceptance 4: a silent servo ends the SYNC_READ, and the driver's read-fail latch keeps its
    1.0 s wall-clock timeline against the simulator."""

    def test_sync_read_with_servo4_silent_returns_replies_1_to_3(self):
        clock = fs.SimClock()
        h = dh.DriverHarness(clock)
        sim = _provisioned(clock=clock)
        sim.set_silent(4)
        bus = h.open_bus(sim)
        replies = bus.sync_read(56, 2, list(SIX))
        self.assertEqual(sorted(replies), [1, 2, 3])
        for sid in (1, 2, 3):
            self.assertEqual(h.fb.from_le16(*replies[sid][1]), arm_cases.HOME_TICKS[sid - 1])
        # The same at the byte level (the HAL view B08's soft board uses).
        req = fs.build_instruction(0xFE, 0x82, bytes([56, 2, 1, 2, 3, 4, 5, 6]))
        t_end = sim.send(req)
        got, first = sim.recv(3 * 8 + 1, t_end + 20_000)
        self.assertEqual(len(got), 3 * 8)
        self.assertEqual([got[k * 8 + 2] for k in range(3)], [1, 2, 3])
        self.assertEqual(first, t_end + 20 + 10)

    def test_read_fail_latch_timeline_matches_driver(self):
        clock = fs.SimClock()
        h = dh.DriverHarness(clock)
        sim = _provisioned(clock=clock)
        node = h.node(h.open_bus(sim))
        ticks = []
        real_tick = node._read_tick

        def recorded_tick():
            real_tick()
            since = node._read_fail_since
            ticks.append((clock.now_us, node._bus_fault, len(node.published),
                          None if since is None else round(since * 1e6)))

        node._read_tick = recorded_tick
        node.run_read_loop(until_s=0.5)
        t0 = clock.now_us
        sim.set_silent(4)
        node.run_read_loop(until_s=0.5 + 1.6)
        sim.set_silent(4, False)
        node.run_read_loop(until_s=0.5 + 1.6 + 0.2)

        healthy = [t for t in ticks if t[0] <= t0]
        self.assertGreaterEqual(len(healthy), 20)
        self.assertTrue(all(not f for _t, f, _n, _s in healthy))
        self.assertEqual(healthy[-1][2], len(healthy), "every healthy tick published")
        failing = [t for t in ticks if t[0] > t0 and t[3] is not None]
        first_miss = failing[0][3]
        self.assertEqual(failing[0][0], first_miss)
        latched = [t for t in failing if t[1]]
        self.assertTrue(latched)
        latch_t = latched[0][0]
        before = [t for t in failing if t[0] < latch_t]
        self.assertTrue(all(not f for _t, f, _n, _s in before))
        self.assertTrue(all((t - first_miss) < 1_000_000 for t, _f, _n, _s in before))
        self.assertGreaterEqual(latch_t - first_miss, 1_000_000)
        tick_us = failing[1][0] - failing[0][0]
        self.assertLess(latch_t - first_miss, 1_000_000 + tick_us)
        # Wall clock, not an iteration count: a silent servo stretches each read to the bus
        # module's whole sync_read deadline, so far fewer than LOOP_HZ ticks fill the second.
        self.assertEqual(len(before), math.ceil(1_000_000 / tick_us))
        self.assertLess(len(before), 50)
        self.assertEqual(sum(1 for e in node.errors if "liefern keine Daten mehr" in e), 1)
        self.assertIn("Servo(s) [4, 5, 6]", next(e for e in node.errors if "keine Daten" in e))
        self.assertEqual(failing[-1][2], len(healthy), "nothing published while a servo is missing")
        # Recovery: the first full read publishes and clears the latch.
        recovered = [t for t in ticks if t[3] is None and t[0] > latch_t]
        self.assertTrue(recovered)
        self.assertFalse(recovered[0][1])
        self.assertEqual(recovered[0][2], len(healthy) + 1)
        self.assertIn("Servobus wieder erreichbar", " ".join(node.infos))


class EepromCommitDelay(unittest.TestCase):
    """Acceptance 5: while Lock is 0 the status reply of an EEPROM WRITE waits for the commit, and
    the provisioning tool's own reply budget is what covers it (FX-D1)."""

    def _provision(self, commit_ms, timeout_s):
        clock = fs.SimClock()
        h = dh.DriverHarness(clock)
        sim = _factory_arm(clock=clock, eeprom_commit_ms=commit_ms)
        return sim, h.fb.FeetechBusError, lambda: h.provision(h.open_bus(sim, timeout_s=timeout_s), serial="V1-SIM")

    def test_tools_budget_covers_the_default_commit(self):
        _sim, _error, run = self._provision(fs.DEFAULT_EEPROM_COMMIT_MS, 0.2)
        record, _out = run()
        self.assertEqual([(s["range_min"], s["range_max"]) for s in record["servos"]], V1_WINDOWS)

    def test_tools_budget_covers_a_commit_up_to_its_turnaround(self):
        # The largest commit whose 6-byte status reply still lands inside the tool's 0.2 s: the
        # budget minus the factory turnaround (base + 2 µs × Return_Delay 250) and the reply's wire time.
        turnaround = fs.DEFAULT_BASE_TURNAROUND_US + 2 * fs.FACTORY_DEFAULTS[7]
        largest = (200_000 - turnaround - 6 * fs.US_PER_BYTE) // 1000
        self.assertEqual(largest, 199)
        _sim, _error, run = self._provision(largest, 0.2)
        record, _out = run()
        self.assertEqual(len(record["servos"]), 6)

    def test_a_commit_of_exactly_the_budget_misses_it_by_the_turnaround(self):
        # The spec's literal pair (200 ms against 0.2 s) sits exactly on the edge: the reply still
        # needs its turnaround and its own bytes, so the first EEPROM write times out.
        sim, error, run = self._provision(200, 0.2)
        with self.assertRaises(error):
            run()
        self.assertEqual(sim.packets[-1].instr, 0x03)
        self.assertEqual(sim.packets[-1].params[0], 31, "the first EEPROM write is Homing_Offset")

    def test_the_drivers_20_ms_budget_cannot_provision(self):
        for commit in (fs.DEFAULT_EEPROM_COMMIT_MS, 200):
            with self.subTest(commit_ms=commit):
                sim, error, run = self._provision(commit, 0.02)
                with self.assertRaises(error):
                    run()
                self.assertEqual(sim.packets[-1].params[0], 31)

    def test_no_commit_delay_while_locked(self):
        clock = fs.SimClock()
        h = dh.DriverHarness(clock)
        sim = _factory_arm(clock=clock, eeprom_commit_ms=200)
        bus = h.open_bus(sim, timeout_s=0.02)
        t = clock.now_us
        bus.write(1, 13, bytes([60]))   # Lock 1: a RAM-only change, replied at once
        self.assertLess(clock.now_us - t, 2_000)
        bus.write(1, 55, b"\x00")
        with self.assertRaises(h.fb.FeetechBusError):
            bus.write(1, 13, bytes([61]))


class RealClockCommitDelay(unittest.TestCase):
    """The commit delay on the real clock with the bus module exactly as imported (loose bounds)."""

    def test_unmodified_bus_module_on_the_real_clock(self):
        fb = dh.plain_bus_module()
        sim = _factory_arm(clock=fs.RealClock(), eeprom_commit_ms=100)
        slow = fb.FeetechBus("sim", timeout_s=0.25, serial_factory=sim.serial_factory())
        slow.write(1, 55, b"\x00")
        t = time.monotonic()
        self.assertEqual(slow.write(1, 31, bytes([1, 0])), 0)
        self.assertGreaterEqual(time.monotonic() - t, 0.09)
        fast = fb.FeetechBus("sim", timeout_s=0.02, serial_factory=sim.serial_factory())
        with self.assertRaises(fb.FeetechBusError):
            fast.write(1, 31, bytes([2, 0]))


class ArmCases(unittest.TestCase):
    """Acceptance 6 and the cross-check of the shared module: the 12 enumerated arms of B02 and B08."""

    def test_twelve_named_cases(self):
        self.assertEqual(len(arm_cases.CASES), 12)
        self.assertEqual([c.number for c in arm_cases.CASES], list(range(1, 13)))
        names = [c.name for c in arm_cases.CASES]
        self.assertEqual(len(set(names)), 12)
        for case in arm_cases.CASES:
            with self.subTest(case=case.name):
                self.assertRegex(case.name, r"^[a-z][a-z0-9_]+$")
                self.assertTrue(case.summary)
                self.assertIs(arm_cases.by_name(case.name), case)
                self.assertIn(case.expect, ("ok", "edge", "read", "wrongway"))
                clock = fs.SimClock()
                sim = case.load(clock=clock)
                self.assertEqual(tuple(sim.present(sid) for sid in SIX), case.present)
                self.assertEqual(tuple(sim.torque(sid) for sid in SIX), (int(case.torque_on),) * 6)
                serial = case.reply_serial(clock=fs.SimClock())
                self.assertIsNotNone(serial)

    def test_home_ticks_are_the_drivers_home(self):
        ns = dh.DriverHarness(fs.SimClock()).ns
        home = [ns["rad_to_tick"](r, 1) for r in ns["HOME_JOINTS_RAD"]] + [ns["rad_to_tick"](ns["GRIPPER_OPEN_RAD"], 1)]
        self.assertEqual(tuple(home), arm_cases.HOME_TICKS)

    def test_driver_verdict_and_writes_agree_on_script_and_sim(self):
        for case in arm_cases.CASES:
            with self.subTest(case=case.name):
                outcomes = []
                for source in ("script", "sim"):
                    clock = fs.SimClock()
                    h = dh.DriverHarness(clock)
                    if source == "script":
                        target = case.reply_serial(clock=clock)
                    else:
                        target = case.load(clock=clock)
                    node = h.node(h.open_bus(target), **case.driver_belief())
                    ok = node.set_torque(True)
                    outcomes.append((ok, node._torque_refusal, [p.raw for p in target.packets]))
                ok, refusal, packets = outcomes[0]
                self.assertEqual(ok, case.expect == "ok")
                self.assertEqual(None if refusal is None else refusal[0], None if case.expect == "ok" else case.expect)
                self.assertEqual(outcomes[0], outcomes[1], "the same verdict, the refusal's sentence, the packets")
                writes = [w for raw in packets for w in fs.write_records(fs.HostPacket(0, raw, True))]
                enabled = any(w.addr == 40 and w.data == b"\x01" for w in writes)
                if case.read_stage is not None:
                    self.assertEqual(enabled, case.read_stage == "post", "the read stage")

    def test_both_end_a_sync_read_at_a_silent_servo(self):
        case = arm_cases.by_name("seed_read_servo4_silent")
        for source in ("script", "sim"):
            with self.subTest(source=source):
                clock = fs.SimClock()
                h = dh.DriverHarness(clock)
                target = case.reply_serial(clock=clock) if source == "script" else case.load(clock=clock)
                self.assertEqual(sorted(h.open_bus(target).sync_read(56, 2, list(SIX))), [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
