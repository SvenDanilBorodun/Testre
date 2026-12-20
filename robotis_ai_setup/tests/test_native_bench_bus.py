# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench's bus (spec B, B02 acceptance 2): register 40 takes only {0, 1}, the EEPROM is written only
where a step says so, and the bench's extra reads decode what the servo holds.

Every refusal is checked on the wire too: a refused write puts no byte on the simulated bus.
"""

from __future__ import annotations

import ast
import glob
import os
import sys
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "bench"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import bench_bus, driver_ast  # noqa: E402

SIX = (1, 2, 3, 4, 5, 6)


def _bus(sim, clock, **kw):
    fb = driver_ast.load_bus(clock.time_module())
    return bench_bus.open_bus("sim", fb=fb, serial_factory=sim.serial_factory(), **kw)


def _arm(**kw):
    clock = fs.SimClock()
    sim = fs.v1_arm(state="provisioned", clock=clock, **kw)
    return sim, _bus(sim, clock), clock


class RegisterFortyIsTheDrivers(unittest.TestCase):
    """Values 2 and 128 are refused on every write path the bench has, before anything is framed; there is no
    damping method anywhere in the bench (owner R5)."""

    def test_two_and_128_refused_always(self):
        for value in (2, 128):
            with self.subTest(value=value):
                sim, bus, _clock = _arm()
                attempts = [
                    (bus.write, (1, 40, bytes([value]))),
                    (bus.write, (1, 40, bytes([value, 0]))),
                    (bus.write, (1, 40, bytes([value]), False)),
                    (bus.write, (0xFE, 40, bytes([value]))),
                    (bus.sync_write, (40, {sid: bytes([value]) for sid in SIX})),
                    (bus.sync_write, (40, {1: b"\x00", 2: bytes([value])})),
                ]
                for call, args in attempts:
                    with self.assertRaises(ValueError):
                        call(*args)
                self.assertEqual(sim.packets, [], "nothing reached the bus")
                self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def test_a_span_that_covers_forty_from_the_eeprom_is_refused_too(self):
        sim, bus, _clock = _arm()
        with self.assertRaises(ValueError):
            bus.write(1, 38, bytes([0, 0, 128]))
        with self.assertRaises(ValueError):
            bus.sync_write(39, {1: bytes([0, 2])})
        self.assertEqual(sim.packets, [])

    def test_zero_and_one_pass(self):
        sim, bus, _clock = _arm()
        bus.write(1, 40, b"\x01")
        bus.sync_write(40, {sid: b"\x00" for sid in SIX})
        self.assertEqual([(w.sid, w.data) for w in sim.write_log],
                         [(1, b"\x01")] + [(sid, b"\x00") for sid in SIX])

    def test_no_damping_method_exists(self):
        names = set()
        for path in glob.glob(os.path.join(_REPO, "native", "bench", "**", "*.py"), recursive=True):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=path)
            names |= {n.name.lower() for n in ast.walk(tree)
                      if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))}
        self.assertFalse([n for n in names if "damp" in n])
        bus_type = bench_bus.bench_bus_type(driver_ast.load_bus())
        self.assertFalse([n for n in dir(bus_type) if "damp" in n.lower()])


class TheEepromFence(unittest.TestCase):
    def test_eeprom_and_lock_writes_refused_by_default(self):
        sim, bus, _clock = _arm()
        for attempt in (lambda: bus.write(1, 9, b"\x00\x08"), lambda: bus.write(1, 31, b"\x00\x00"),
                        lambda: bus.write(1, 55, b"\x00"), lambda: bus.write(1, 54, b"\x00\x00"),
                        lambda: bus.sync_write(11, {1: b"\xff\x0f"}), lambda: bus.sync_write(55, {1: b"\x00"})):
            with self.assertRaises(bench_bus.BenchRefused):
                attempt()
        self.assertEqual(sim.packets, [])
        bus.write(1, 41, b"\x32")               # a RAM register outside the fence still goes through
        self.assertEqual([(w.sid, w.addr) for w in sim.write_log], [(1, 41)])

    def test_only_the_named_ids_may_be_written(self):
        clock = fs.SimClock()
        sim = fs.SimBus(clock)
        sim.add_servo(fs.factory_servo(1))
        bus = _bus(sim, clock, eeprom_ids=(1,))
        bus.write(1, 9, b"\x10\x00")
        self.assertEqual(sim.read_register(1, 9, 2), 16)
        for attempt in (lambda: bus.write(2, 9, b"\x10\x00"), lambda: bus.write(0xFE, 9, b"\x10\x00"),
                        lambda: bus.sync_write(9, {1: b"\x10\x00", 2: b"\x10\x00"})):
            with self.assertRaises(bench_bus.BenchRefused):
                attempt()


class TheBenchReads(unittest.TestCase):
    def test_health_decodes_the_servo(self):
        sim, bus, _clock = _arm(torque=True)
        sim.set_external_load(3, 400)
        sim.set_temperature(3, 47)
        sim.servo(3).voltage_dv = 117
        h = bus.health(3)
        self.assertTrue(h.ok)
        self.assertEqual((h.sid, h.voltage_dv, h.temperature_c, h.torque_enable), (3, 117, 47, 1))
        self.assertEqual(h.current_raw, sim.read_register(3, 69, 2) & 0x7FFF)
        self.assertGreater(h.current_raw, 0)
        self.assertEqual(h.current_ma, h.current_raw * 6.5)
        self.assertEqual(h.status, sim.read_register(3, 65, 1))

    def test_a_silent_servo_reads_not_ok(self):
        sim, bus, _clock = _arm()
        sim.set_silent(4)
        h = bus.health(4)
        self.assertFalse(h.ok)
        self.assertIsNone(h.voltage_dv)

    def test_a_port_error_is_a_failed_read(self):
        """A pyserial ``SerialException`` (an ``OSError``: the driver's write timeout on a wedged CDC-ACM endpoint,
        a port gone) is a failed read like a missing reply, never an exception out of the read (verifier finding
        P15-1: one such error mid-hold used to end the session, and the torque-off then dropped the arm)."""
        sim, bus, _clock = _arm(torque=True)
        port = bus._ser

        class Wedged:
            def __getattr__(self, name):
                return getattr(port, name)

            def write(self, _data):
                raise OSError("Write timeout")

        bus._ser = Wedged()
        self.assertEqual(bus.health(3), bench_bus.Health(3, False))
        bus._ser = port
        self.assertTrue(bus.health(3).ok, "the next read, the port back, is a reading again")

    def test_dump_is_the_register_file(self):
        sim, bus, _clock = _arm()
        got = bus.dump(2, 0, 87)
        self.assertEqual(len(got), 87)
        self.assertEqual(got[3] | got[4] << 8, sim.servo(2).model)
        self.assertEqual(got[0:2], [sim.read_register(2, 0), sim.read_register(2, 1)])
        self.assertEqual(sim.write_log, [])

    def test_dump_falls_back_to_blocks_and_single_registers(self):
        sim, bus, _clock = _arm()
        sim.drop_replies(5, count=1)            # the whole-range READ gets nothing
        sim.drop_replies(5, count=1, addr=16)   # one block too: read one register at a time
        got = bus.dump(5, 0, 87)
        self.assertEqual(len(got), 87)
        self.assertNotIn(None, got)
        self.assertEqual(got[9] | got[10] << 8, 1024, "servo 5's window starts at 1024")


class LeaderLimpEnable(unittest.TestCase):
    """LEADER-LIMP's one-servo enable: the driver's seed rule for one servo, then Torque_Enable 1."""

    def test_seed_then_enable_on_one_servo(self):
        clock = fs.SimClock()
        sim = fs.leader_arm(state="provisioned", present=(2048, 2500, 2600, 2048, 2048, 2300), clock=clock)
        bus = _bus(sim, clock)
        driver = driver_ast.load_driver(bus.fb, clock.time_module())
        tick = bus.seed_and_enable(12, driver)
        self.assertEqual(tick, 2500)
        writes = [(w.sid, w.addr, w.data) for w in sim.write_log]
        seed = (bytes([driver["WRITE_ACCELERATION"]]) + bus.fb.le16(2500) + bus.fb.le16(0)
                + bus.fb.le16(driver["SEED_SPEED_STEPS"]))
        self.assertEqual(writes, [(12, 41, seed), (12, 40, b"\x01")])
        self.assertEqual(sim.torque(12), 1)
        self.assertTrue(bus.torque_off_one(12))
        self.assertEqual(sim.torque(12), 0)

    def test_an_edge_reading_and_a_silent_servo_are_refused_with_nothing_written(self):
        clock = fs.SimClock()
        sim = fs.leader_arm(state="provisioned", present=(2048, 4070, 2600, 2048, 2048, 2300), clock=clock)
        bus = _bus(sim, clock)
        driver = driver_ast.load_driver(bus.fb, clock.time_module())
        with self.assertRaises(bench_bus.BenchRefused):
            bus.seed_and_enable(12, driver)
        sim.set_silent(13)
        with self.assertRaises(bench_bus.BenchRefused):
            bus.seed_and_enable(13, driver)
        self.assertEqual(sim.write_log, [])



class _FakeSerial:
    """pyserial's ``Serial`` as far as the arm link's open uses it; records the order of what was set."""
    opened = []

    def __init__(self):
        self.log = []

    def __setattr__(self, name, value):
        if name != "log":
            self.log.append((name, value))
        object.__setattr__(self, name, value)

    def open(self):
        self.log.append(("open", None))
        _FakeSerial.opened.append(self)


class TheRealPortIsTheArmLinksOpen(unittest.TestCase):
    """A real port opens through the arm link's ``open_serial`` (exclusive, DTR and RTS low before ``open()``,
    round 1's D12), then takes the driver's reply and write timeouts."""

    def test_exclusive_serial(self):
        fake = types.ModuleType("serial")
        fake.Serial = _FakeSerial
        _FakeSerial.opened = []
        with mock.patch.dict(sys.modules, {"serial": fake}):
            ser = bench_bus.exclusive_serial("COM7", 1_000_000, bench_bus.DRIVER_TIMEOUT_S)
        self.assertEqual(_FakeSerial.opened, [ser])
        names = [name for name, _v in ser.log]
        before_open = dict(ser.log[:names.index("open")])
        self.assertEqual((before_open["dtr"], before_open["rts"], before_open["exclusive"]), (False, False, True))
        self.assertEqual((before_open["port"], before_open["baudrate"]), ("COM7", 1_000_000))
        self.assertEqual((ser.timeout, ser.write_timeout),
                         (bench_bus.DRIVER_TIMEOUT_S, bench_bus.DRIVER_WRITE_TIMEOUT_S))

    def test_open_bus_uses_it_by_default(self):
        seen = []
        with mock.patch.object(bench_bus, "exclusive_serial",
                               side_effect=lambda *a: seen.append(a) or fs.SimBus(fs.SimClock()).serial_factory()(*a)):
            bench_bus.open_bus("COM7", fb=driver_ast.load_bus())
        self.assertEqual(seen, [("COM7", 1_000_000, bench_bus.DRIVER_TIMEOUT_S)])


if __name__ == "__main__":
    unittest.main()
