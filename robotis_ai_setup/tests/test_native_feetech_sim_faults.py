# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The simulated bus's wire timing and its fault injection (spec B, B06; appendix protocol §9).

The byte-level view B08's soft board uses (``SimBus.send``/``recv``, the firmware HAL's shape),
the pyserial view today's bus module uses (``FakeSerial``), and every fault the spec lists: a
dropped or corrupt reply, a silent servo, a brown-out, the overload bit, an all-silent bus (SW1),
extra devices at 7 and 11–16, a dropped instruction, an ignored write, a busy (committing) servo,
and the register hazards the driver's guards exist for (register 40 = 128, Phase bit 4).
"""

from __future__ import annotations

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

SIX = [1, 2, 3, 4, 5, 6]


def _setup(state="provisioned", **kw):
    clock = fs.SimClock()
    h = dh.DriverHarness(clock)
    if state == "provisioned":
        sim = fs.v1_arm(present=kw.pop("present", arm_cases.HOME_TICKS), clock=clock, **kw)
    else:
        sim = fs.v1_arm(state="factory", clock=clock, **kw)
    return clock, h, sim


class Wire(unittest.TestCase):
    """The HAL's shape: send returns when the last bit left the line; recv by a deadline."""

    def test_sync_read_reply_timing(self):
        clock, _h, sim = _setup()
        req = fs.build_instruction(fs.BROADCAST_ID, fs.SYNC_READ, bytes([56, 2, 1, 2, 3]))
        self.assertEqual(len(req), 11)
        t_end = sim.send(req)
        self.assertEqual((t_end, clock.now_us), (110, 110))
        got, first = sim.recv(24, t_end + 5000)
        # Return_Delay 0 provisioned: each reply 20 µs after the end of the one before; 8 bytes each.
        self.assertEqual(first, 110 + 20 + 10)
        self.assertEqual(clock.now_us, 110 + 3 * (20 + 80))
        self.assertEqual([got[k * 8 + 2] for k in range(3)], [1, 2, 3])
        self.assertEqual(got[:8], fs.build_status(1, 0, bytes([0x00, 0x08])))

    def test_turnaround_follows_return_delay(self):
        clock, _h, sim = _setup("factory")
        t_end = sim.send(fs.build_instruction(1, fs.PING))
        _got, first = sim.recv(6, t_end + 5000)
        self.assertEqual(first - t_end, fs.DEFAULT_BASE_TURNAROUND_US + 2 * 250 + fs.US_PER_BYTE)

    def test_recv_waits_until_its_deadline_and_never_without_one(self):
        clock, _h, sim = _setup()
        self.assertEqual(sim.recv(1, 500), (b"", None))
        self.assertEqual(clock.now_us, 500)
        with self.assertRaises(fs.SimDeadlock):
            sim.recv(1, None)

    def test_hal_send_drops_stale_bytes_pyserial_write_does_not(self):
        clock, _h, sim = _setup()
        sim.send(fs.build_instruction(1, fs.PING))
        clock.advance(2000)
        self.assertEqual(sim.in_waiting(), 6)
        serial = sim.serial(timeout=0.01)
        serial.write(fs.build_instruction(2, fs.PING))
        self.assertEqual(serial.in_waiting, 6, "pyserial keeps it until reset_input_buffer")
        self.assertEqual(serial.read(12)[2::6], bytes([1, 2]))
        sim.send(fs.build_instruction(1, fs.PING))
        clock.advance(2000)
        sim.send(fs.build_instruction(3, fs.PING))
        got, _first = sim.recv(12, clock.now_us + 2000)
        self.assertEqual(got, fs.build_status(3, 0), "the board HAL's send drops what was waiting")

    def test_fake_serial_reads_like_pyserial(self):
        clock, _h, sim = _setup()
        serial = sim.serial(timeout=0.02)
        self.assertEqual(serial.read(1), b"")
        self.assertEqual(clock.now_us, 20_000, "an empty read waits its timeout")
        serial.write(fs.build_instruction(4, fs.READ, bytes([56, 2])))
        self.assertEqual(serial.read(3), b"\xff\xff\x04")
        self.assertEqual(serial.read(100), bytes([4, 0, 0x00, 0x08, (~(4 + 4 + 0 + 0 + 8)) & 0xFF]))
        serial.timeout = 0
        t = clock.now_us
        self.assertEqual(serial.read(1), b"")
        self.assertEqual(clock.now_us, t, "a timeout of 0 never waits")


class Faults(unittest.TestCase):
    def test_a_dropped_reply_times_out_once(self):
        _clock, h, sim = _setup()
        bus = h.open_bus(sim)
        sim.drop_replies(2)
        with self.assertRaises(h.fb.FeetechBusError):
            bus.read(2, 56, 2)
        self.assertEqual(bus.read_u16(2, 56), arm_cases.HOME_TICKS[1])
        sim.drop_replies(3)
        self.assertFalse(bus.ping(3))
        self.assertTrue(bus.ping(3))

    def test_a_corrupt_reply_fails_its_checksum(self):
        _clock, h, sim = _setup()
        bus = h.open_bus(sim)
        sim.corrupt_replies(2)
        with self.assertRaisesRegex(h.fb.FeetechBusError, "checksum mismatch"):
            bus.read(2, 56, 2)
        sim.corrupt_replies(2)
        self.assertEqual(sorted(bus.sync_read(56, 2, SIX)), [1], "the bus module stops at a bad reply")
        # On the wire the chain goes on: a corrupt reply is still a reply the next servo heard.
        sim.corrupt_replies(2)
        t_end = sim.send(fs.build_instruction(fs.BROADCAST_ID, fs.SYNC_READ, bytes([56, 2] + SIX)))
        got, _first = sim.recv(48, t_end + 10_000)
        self.assertEqual(len(got), 48)

    def test_an_all_silent_bus_is_the_supply_sentence(self):
        _clock, h, sim = _setup()
        sim.connected = False                       # SW1 in its other position
        ok, message, _notes = h.probe(h.open_bus(sim))
        self.assertFalse(ok)
        self.assertIn("Kein Servo antwortet", message)

    def test_extra_devices_at_7_and_11_to_16(self):
        _clock, h, sim = _setup()
        for sid in (7, 11, 12, 13, 14, 15, 16):
            sim.add_servo(fs.extra_device(sid))
        bus = h.open_bus(sim)
        self.assertTrue(all(bus.ping(sid) for sid in (7, 11, 12, 13, 14, 15, 16)))
        self.assertEqual(sorted(bus.sync_read(56, 2, SIX + [7])), SIX + [7])
        self.assertEqual(h.probe(bus)[:2], (True, ""), "the driver's probe asks ids 1–6 only")

    def test_two_servos_with_one_id_garble_their_reply(self):
        _clock, h, sim = _setup()
        twin = fs.provisioned_servo(3, 2, present=1000)
        sim.add_servo(twin)
        bus = h.open_bus(sim)
        with self.assertRaises(h.fb.FeetechBusError):
            bus.read(3, 56, 2)

    def test_an_ignored_torque_off_write(self):
        _clock, h, sim = _setup(torque=True)
        bus = h.open_bus(sim)
        sim.ignore_writes(3, 40)
        bus.sync_write(40, {sid: b"\x00" for sid in SIX})
        self.assertEqual([sim.torque(sid) for sid in SIX], [0, 0, 1, 0, 0, 0])
        bus.sync_write(40, {sid: b"\x00" for sid in SIX})
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def test_a_dropped_instruction_reaches_no_servo(self):
        _clock, h, sim = _setup(torque=True)
        bus = h.open_bus(sim)
        sim.drop_instructions(1, instr=fs.SYNC_WRITE, addr=40)
        bus.sync_write(40, {sid: b"\x00" for sid in SIX})
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)
        self.assertEqual(len(sim.write_log), 6, "the host still sent it")

    def test_a_forced_overload_bit_reaches_the_drivers_warning(self):
        clock, h, sim = _setup()
        sim.force_status_bits(4, 0x20)
        bus = h.open_bus(sim)
        self.assertEqual(bus.read(4, 56, 2)[0], 0x20)
        clock.advance(6_000_000)                    # past the driver's 5 s rate limit from monotonic 0
        node = h.node(bus)
        node._read_tick()
        self.assertEqual(node.warnings, ["[WARNUNG] Servo 4 meldet: Überlast (Status 0x20)."])

    def test_a_silent_servo_misses_every_read_until_it_is_back(self):
        _clock, h, sim = _setup()
        bus = h.open_bus(sim)
        sim.set_silent(6)
        self.assertEqual(sorted(bus.sync_read(56, 2, SIX)), [1, 2, 3, 4, 5])
        self.assertFalse(bus.ping(6))
        sim.set_silent(6, False)
        self.assertEqual(sorted(bus.sync_read(56, 2, SIX)), SIX)

    def test_a_committing_servo_answers_after_the_commit(self):
        # Response_Status_Level 0 (the only servo the provisioning tool writes un-awaited): no
        # status for the write, and the next READ is answered once the commit is done.
        clock, h, sim = _setup("factory", eeprom_commit_ms=40)
        sim.servo(1).poke(8, 0)
        bus = h.open_bus(sim, timeout_s=0.2)
        bus.write(1, 55, b"\x00", await_status=False)
        bus.write(1, 31, bytes([5, 0]), await_status=False)
        t = clock.now_us
        bus.read(1, 56, 2)
        self.assertGreaterEqual(clock.now_us - t, 40_000, "the READ waited for the EEPROM commit")
        bus.write(1, 31, bytes([6, 0]), await_status=False)
        fast = h.open_bus(sim, timeout_s=0.02)
        with self.assertRaises(h.fb.FeetechBusError):
            fast.read(1, 56, 2)

    def test_an_unawaited_write_to_an_acking_servo_leaves_its_late_status_in_the_way(self):
        # Level 1: the servo still answers the write, after its commit — and that status is the
        # first packet the next READ finds.
        clock, h, sim = _setup("factory", eeprom_commit_ms=40)
        bus = h.open_bus(sim, timeout_s=0.2)
        bus.write(1, 55, b"\x00")
        bus.write(1, 31, bytes([5, 0]), await_status=False)
        with self.assertRaisesRegex(h.fb.FeetechBusError, "want id=1 len=2"):
            bus.read(1, 56, 2)

    def test_response_level_zero_acks_no_write(self):
        _clock, h, sim = _setup()
        sim.servo(2).poke(8, 0)
        bus = h.open_bus(sim)
        with self.assertRaises(h.fb.FeetechBusError):
            bus.write(2, 41, b"\x32")
        self.assertEqual(bus.write(2, 41, b"\x33", await_status=False), 0)
        self.assertEqual(bus.read(2, 41, 1)[1], b"\x33", "READ and PING are still answered")

    def test_an_id_write_moves_the_servo_and_persists_only_unlocked(self):
        _clock, h, sim = _setup("factory")
        bus = h.open_bus(sim, timeout_s=0.2)
        self.assertEqual(bus.write(1, 5, bytes([21])), 0, "acknowledged under the old id")
        self.assertTrue(bus.ping(21))
        self.assertFalse(bus.ping(1))
        sim.brown_out([21])
        self.assertTrue(bus.ping(1), "Lock 1: not committed, so a power cycle undoes it")
        bus.write(1, 55, b"\x00")
        bus.write(1, 5, bytes([21]))
        sim.brown_out([21])
        self.assertTrue(bus.ping(21))

    def test_a_baud_rate_write_makes_the_servo_deaf(self):
        _clock, h, sim = _setup()
        bus = h.open_bus(sim)
        bus.write(1, 6, bytes([4]))
        self.assertFalse(bus.ping(1))

    def test_register_40_value_128_re_datums_where_the_joint_stands(self):
        # The hazard the driver's register-40 rule refuses: the joint reads 2048 where it stands and
        # the boot fingerprint still passes.
        ticks = list(arm_cases.HOME_TICKS)
        ticks[0] = 2600
        _clock, h, sim = _setup(present=ticks)
        bus = h.open_bus(sim)
        with self.assertRaises(ValueError):
            bus.write(1, 40, b"\x80")
        sim.send(fs.build_instruction(1, fs.WRITE, bytes([40, 128])))
        self.assertEqual(sim.present(1), 2048)
        self.assertEqual(sim.torque(1), 0)
        self.assertEqual(h.probe(bus)[:2], (True, ""))

    def test_phase_bit_4_reads_past_the_seam_and_the_probe_refuses(self):
        ticks = list(arm_cases.HOME_TICKS)
        ticks[2] = 4050
        _clock, h, sim = _setup(present=ticks)
        sim.servo(3).poke(18, 0x10)
        sim.move_by(3, 100)
        self.assertEqual(sim.present(3), 4150, "multi-turn: not wrapped")
        sim.servo(3).poke(18, 0)
        self.assertEqual(sim.present(3), 54)
        sim.servo(3).poke(18, 0x10)
        ok, message, _notes = h.probe(h.open_bus(sim))
        self.assertFalse(ok)
        self.assertIn("Servo 3: Multi-Turn-Modus", message)


if __name__ == "__main__":
    unittest.main()
