# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Port discovery (spec B, B13 acceptance 2; appendix protocol §4.2; FX-E6, owner R6, P49; owner decisions D2
and D3 on review findings AL-5 and AL-6).

A simulated PC (``edubotics_devboard.usb_world.World``) on one injected clock: soft boards behind the HAT's
ESP32 socket, plain adapters on simulated Feetech buses, silent ports, a port another program holds. A byte
written at the wrong baud rate is lost there, so a PROBE sent at 1 Mbaud or a PING at 2 Mbaud finds nothing.
Every port is PINGed at 1 Mbaud first and PROBEd for a board only when nothing answered (D3); the leader link
hands out the read-only bus alone, never a port anything could write to (D2).
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import discovery as D  # noqa: E402
from edubotics_armlink import leader as L  # noqa: E402
from edubotics_armlink import leader_bus as lb  # noqa: E402
from edubotics_armlink.link import probe_params  # noqa: E402
from edubotics_armlink.transport import FEETECH_BAUD, LINK_BAUD, PortBusy, Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import usb_world as W  # noqa: E402

PROBE_TYPE = G.TYPE_PROBE


def leader_bus():
    return fs.leader_arm(state="provisioned")


def writable_from(link, depth=3):
    """The public attribute paths from ``link`` that reach something with a ``write`` method."""
    found, seen = [], set()

    def walk(obj, path, left):
        if id(obj) in seen or left < 0 or isinstance(obj, (str, bytes, int, float, bool, type(None))):
            return
        seen.add(id(obj))
        if callable(getattr(obj, "write", None)):
            found.append(path)
        for name in dir(obj):
            if not name.startswith("_"):
                try:
                    value = getattr(obj, name)
                except Exception:          # noqa: BLE001 - a property that cannot be read reaches nothing
                    continue
                if not callable(value) or hasattr(value, "write"):
                    walk(value, f"{path}.{name}", left - 1)

    walk(link, "leader", depth)
    return found


class DiscoveryCase(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.world = W.World()
        self.addCleanup(self.world.close)

    def discover(self, bench=False):
        result = D.discover(ports=self.world.ports, opener=self.world.open, clock=self.world.clock, bench=bench)
        if result.follower is not None:
            self.addCleanup(result.follower.client.close)
        return result

    def frames_written(self, device):
        """``[(baud, bytes)]`` of every write to ``device``."""
        return [(baud, data) for name, baud, data in self.world.writes if name == device]


class Discovery(DiscoveryCase):
    def test_follower_board_found(self):
        self.world.add_board("COM3")
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code), ("ok", "leader_absent"))
        self.assertEqual(result.follower.device, "COM3")
        self.assertEqual(result.follower.client.link_state, "ok")

    def test_leader_adapter_found(self):
        self.world.add_board("COM3")
        self.world.add_adapter("COM4", leader_bus())
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code), ("ok", "ok"))
        self.assertEqual(result.leader.device, "COM4")
        self.assertEqual(L.fingerprint(result.leader.bus), L.OK)

    def test_cables_swapped(self):
        # The follower's servos on the plain adapter, the leader's on the board's bus.
        self.world.add_board("COM3", S.SoftBoard(leader_bus()))
        self.world.add_adapter("COM4", fs.v1_arm())
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code),
                         ("leader_on_follower_bus", "follower_on_leader_port"))

    def test_a_leader_without_its_supply_is_a_silent_port(self):
        """So what is said of a silent port is read by somebody beside a leader without a supply: it says whose the 12 V are."""
        dead = leader_bus()
        for sid in D.LEADER_IDS:
            dead.set_silent(sid)
        self.world.add_adapter("COM4", dead)
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code), ("port_silent", "leader_absent"))
        self.assertIn("12-V-Netzteil des Follower-Arms", texts_de.sentence("port_silent"))

    def test_a_second_follower_on_a_plain_adapter_is_no_swap(self):
        """An older V1 beside a sound one: nobody has to cut the sound one's supply."""
        self.world.add_board("COM3")
        self.world.add_adapter("COM4", fs.v1_arm())
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code), ("ok", "multiple_followers"))
        self.assertEqual(result.follower.device, "COM3")

    def test_a_leader_beside_the_boards_own_six_is_no_second_arm(self):
        """Its servos stand on the follower's 12 V: that is the sentence to be read."""
        bus = fs.v1_arm()
        bus.add_servo(fs.extra_device(11))
        self.world.add_board("COM3", S.SoftBoard(bus))
        self.world.add_adapter("COM4", fs.v1_arm())
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code), ("leader_on_follower_bus", "follower_on_leader_port"))

    def test_a_servo_too_many_is_named(self):
        bus = fs.v1_arm()
        bus.add_servo(fs.extra_device(9))
        self.world.add_board("COM3", S.SoftBoard(bus))
        ack = self.discover().follower.hello_ack
        self.assertEqual(probe_params(ack["probe_code"], ack)["ids"], [9])

    def test_a_follower_whose_servos_are_not_all_on_its_board_may_be_swapped(self):
        bus = fs.v1_arm()
        bus.set_silent(3)
        self.world.add_board("COM3", S.SoftBoard(bus))
        self.world.add_adapter("COM4", fs.v1_arm())
        self.assertEqual(self.discover().leader_code, "follower_on_leader_port")

    def test_all_silent_board_bus(self):
        self.world.add_board("COM3", S.SoftBoard(fs.SimBus()))
        result = self.discover()
        self.assertEqual(result.follower_code, "board_bus_silent")
        self.assertEqual(result.follower.device, "COM3", "the board is kept: its probe heals by itself")

    def test_plain_adapter_with_the_follower(self):
        self.world.add_adapter("COM4", fs.v1_arm())
        result = self.discover()
        self.assertEqual(result.follower_code, "unconverted_follower")
        self.assertIsNone(result.follower)
        self.assertEqual([d for b, d in self.frames_written("COM4") if b == LINK_BAUD], [], "pinged, never PROBEd")

    def test_two_boards(self):
        self.world.add_board("COM3")
        self.world.add_board("COM5")
        result = self.discover()
        self.assertEqual(result.follower_code, "multiple_followers")
        self.assertIsNone(result.follower)

    def test_a_port_another_program_holds(self):
        self.world.add_board("COM3", busy=True)
        result = self.discover()
        self.assertEqual(result.follower_code, "port_busy")
        self.assertEqual(result.ports, (D.PortVerdict("COM3", "busy"),))

    def test_bench_firmware_unless_bench(self):
        self.world.add_board("COM3", S.SoftBoard(fs.v1_arm(), variant=S.BENCH))
        result = self.discover()
        self.assertEqual(result.follower_code, "bench_firmware")
        self.assertIsNone(result.follower)
        world = W.World()
        self.addCleanup(world.close)
        world.add_board("COM3", S.SoftBoard(fs.v1_arm(), variant=S.BENCH))
        result = D.discover(ports=world.ports, opener=world.open, clock=world.clock, bench=True)
        self.addCleanup(result.follower.client.close)
        self.assertEqual(result.follower_code, "ok")
        self.assertEqual(result.follower.hello_ack["variant"], G.VARIANT_BENCH)

    def test_a_board_that_answers_only_700_ms_after_open(self):
        # After the pings (12 × 20 ms), three PROBEs spread over 1.0 s: the second, 0.5 s after the first, reaches
        # a board that has just reset — in about three quarters of a second, not a second and a quarter.
        self.world.add_board("COM3", deaf_s=0.7)
        start = self.world.clock.now_us
        result = self.discover()
        self.assertEqual(result.follower_code, "ok")
        self.assertEqual(self.world.devices["COM3"].pulses, 0, "found without the EN pulse")
        probes = [d for b, d in self.frames_written("COM3") if b == LINK_BAUD]
        self.assertGreaterEqual(len(probes), 3)
        self.assertLess(self.world.clock.now_us - start, 1_000_000)

    def test_a_board_stuck_silent_is_found_after_the_one_en_pulse(self):
        self.world.add_board("COM3", stuck=True)
        result = self.discover()
        self.assertEqual(result.follower_code, "ok")
        self.assertEqual(self.world.devices["COM3"].pulses, 1)

    def test_a_silent_ch343_port(self):
        # The cable in the HAT's servo socket while SW1 is glued to the ESP32 side (FX-E6).
        self.world.add_silent("COM6")
        result = self.discover()
        self.assertEqual(result.follower_code, "port_silent")
        self.assertEqual(result.ports, (D.PortVerdict("COM6", "silent"),))
        world = W.World()
        self.addCleanup(world.close)
        world.add_board("COM3")
        world.add_silent("COM6")
        both = D.discover(ports=world.ports, opener=world.open, clock=world.clock)
        self.addCleanup(both.follower.client.close)
        self.assertEqual((both.follower_code, both.leader_code), ("ok", "leader_absent"))

    def test_sw1_in_the_set_up_position(self):
        # P49 (revision 7): the board's bus is cut off (all_silent) and the HAT's servo socket reaches the
        # servos 1–6 on a plain CH343 port: unconverted_follower, never follower_on_leader_port.
        bus = fs.v1_arm()
        bus.connected = False
        self.world.add_board("COM3", S.SoftBoard(bus))
        self.world.add_adapter("COM7", fs.v1_arm())
        result = self.discover()
        self.assertEqual(result.follower_code, "unconverted_follower")
        self.assertNotEqual(result.leader_code, "follower_on_leader_port")

    def test_a_plain_adapter_with_the_follower_beats_a_port_another_program_holds(self):
        # The verdict that names the fix the student can make: the follower needs the board.
        self.world.add_board("COM3", busy=True)
        self.world.add_adapter("COM4", fs.v1_arm())
        self.assertEqual(self.discover().follower_code, "unconverted_follower")

    def test_leader_ids_of_a_foreign_model_are_no_leader(self):
        bus = leader_bus()
        for servo in bus.servos:
            servo.poke(3, 1234, 2)                  # Model_Number: not an STS3215 or STS3250
        self.world.add_board("COM3")
        self.world.add_adapter("COM4", bus)
        result = self.discover()
        self.assertEqual((result.leader_code, result.leader_missing), ("leader_fingerprint", ()), "each of them answers")
        self.assertIsNone(result.leader)
        self.assertIn(D.PortVerdict("COM4", "leader_partial"), result.ports)

    def test_only_the_kept_board_and_leader_stay_open(self):
        self.world.add_board("COM3")
        self.world.add_adapter("COM4", leader_bus())
        self.world.add_adapter("COM5", leader_bus())
        self.world.add_silent("COM6")
        partial = leader_bus()
        partial.set_silent(16)
        self.world.add_adapter("COM7", partial)
        result = self.discover()
        self.assertEqual(result.leader.device, "COM4")
        self.assertIn(D.PortVerdict("COM7", "leader_partial"), result.ports)
        self.assertEqual(self.world.open_now(), ["COM3", "COM4"])

    def test_only_known_usb_ids_are_candidates(self):
        self.world.add_board("COM3")
        self.world.add_adapter("COM9", leader_bus(), vid_pid=(0x0403, 0x6001))
        result = self.discover()
        self.assertEqual(result.leader_code, "leader_absent")
        self.assertNotIn("COM9", [name for name, _baud in self.world.opens])

    def test_probe_at_2_mbaud_and_pings_at_1_mbaud(self):
        self.world.add_board("COM3")
        self.world.add_adapter("COM4", leader_bus())
        self.discover()
        for name, baud, data in self.world.writes:
            with self.subTest(port=name, data=data[:6].hex()):
                if data.startswith(b"\xff\xff"):
                    self.assertEqual(baud, FEETECH_BAUD, "a Feetech packet")
                else:
                    self.assertEqual(baud, LINK_BAUD, "a board frame")
        pings = [d for b, d in self.frames_written("COM4") if d.startswith(b"\xff\xff")]
        self.assertEqual(sorted(d[2] for d in pings if d[4] == 0x01), list(range(1, 7)) + list(range(11, 17)))
        self.assertEqual([d for b, d in self.frames_written("COM4") if b == LINK_BAUD], [],
                         "a port that answered the pings is never PROBEd")
        board = [b for b, _d in self.frames_written("COM3")]
        self.assertEqual(board[:12], [FEETECH_BAUD] * 12, "the board's port: the twelve pings first …")
        self.assertEqual(set(board[12:]), {LINK_BAUD}, "… then the PROBE and the session")

    def test_a_plain_leader_adapter_is_found_by_its_pings_alone(self):
        # D3: a quarter of a second, where PROBE-first spent 2.75 s on the port before its first PING.
        self.world.add_adapter("COM4", leader_bus())
        start = self.world.clock.now_us
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code), ("no_board", "ok"))
        self.assertLessEqual(self.world.clock.now_us - start, 250_000)
        self.assertEqual([d for b, d in self.frames_written("COM4") if b == LINK_BAUD], [], "no PROBE, no pulse")

    def test_the_leader_link_offers_no_port_to_write_to(self):
        # D2: the link and the scan hand out the read-only bus alone. The review wrote Torque_Enable 1 to a
        # leader servo through the raw transport a link used to carry.
        bus = leader_bus()
        self.world.add_board("COM3")
        self.world.add_adapter("COM4", bus)
        result = self.discover()
        self.assertEqual(writable_from(result.leader), [])
        scan = D.LeaderScan(owned=lambda: ["COM3"], ports=self.world.ports, opener=self.world.open,
                            clock=self.world.clock)
        result.leader.bus.close()
        self.assertEqual(writable_from(scan.poll()), [])
        self.assertEqual(L.fingerprint(scan.leader.bus), L.OK)
        self.assertEqual(bus.write_log, [], "the leader's servos were never written")


class LeaderRescan(DiscoveryCase):
    def test_a_leader_plugged_later_is_found_by_the_rescan(self):
        # Owner R6: a board and no leader is follower ok / leader absent; a leader plugged 3 s later is found
        # by the 2.0 s re-scan, which never touches the port the arm link owns.
        self.world.add_board("COM3")
        result = self.discover()
        self.assertEqual((result.follower_code, result.leader_code), ("ok", "leader_absent"))
        plugged_at = self.world.clock.now_us + 3_000_000
        self.world.add_adapter("COM4", leader_bus(), at_s=plugged_at / 1e6)
        events = []
        scan = D.LeaderScan(owned=lambda: [result.follower.device], ports=self.world.ports,
                            opener=self.world.open, clock=self.world.clock, on_event=events.append)
        found_at, scans = None, []
        opens = len(self.world.opens)
        for _ in range(100):
            before = len(self.world.opens)
            link = scan.poll()
            if len(self.world.opens) != before or link is not None:
                scans.append(self.world.clock.now_us)
            if link is not None:
                found_at = self.world.clock.now_us
                break
            self.world.clock.sleep(0.1)
        self.assertIsNotNone(found_at)
        self.assertGreaterEqual(found_at, plugged_at)
        self.assertLessEqual(found_at - plugged_at, 2_100_000)
        self.assertEqual(events, ["leader_ok"])
        self.assertEqual(L.fingerprint(scan.leader.bus), L.OK)
        self.assertNotIn("COM3", [name for name, _baud in self.world.opens[opens:]])
        self.assertTrue(all(baud == FEETECH_BAUD for _name, baud in self.world.opens[opens:]))
        self.assertIsNone(scan.poll(), "no scan while a leader is found")
        scan.lost()
        self.assertEqual(events, ["leader_ok", "leader_lost"])

    def test_scans_are_two_seconds_apart(self):
        self.world.add_board("COM3")
        result = self.discover()
        self.world.add_silent("COM6")
        scan = D.LeaderScan(owned=lambda: [result.follower.device], ports=self.world.ports,
                            opener=self.world.open, clock=self.world.clock)
        times = []
        for _ in range(70):
            before = len(self.world.opens)
            scan.poll()
            if len(self.world.opens) != before:
                times.append(self.world.clock.now_us)
            self.world.clock.sleep(0.1)
        gaps = [b - a for a, b in zip(times, times[1:])]
        self.assertGreaterEqual(len(gaps), 2)
        self.assertTrue(all(2_000_000 <= g <= 2_200_000 for g in gaps), gaps)


class OneAnswerThatIsMissing(DiscoveryCase):
    """The scan of a port behind a PC that hands one answer over late, or loses it."""

    def scanned(self, late, bus=None):
        port = fs.LateSerial(bus or leader_bus(), late)
        clock = mock.Mock(monotonic_ns=lambda: port.bus.clock.now_us * 1000)
        return D.scan_feetech(lb.LeaderBus(Transport(port, clock), clock=clock)), port

    def test_it_makes_no_leader_a_partial_one(self):
        found, port = self.scanned(lambda n: 0.0)
        self.assertEqual((found, len(port.asked)), (("leader", ()), 18))
        for at in range(12):                                    # the six of 11–16, then their models
            for late in (None, 0.021, 0.060):
                with self.subTest(question=at, late=late):
                    self.assertEqual(self.scanned(lambda n: late if n == at else 0.0)[0], ("leader", ()))

    def test_a_servo_that_stays_silent_does(self):
        bus = leader_bus()
        bus.set_silent(16)
        self.assertEqual(self.scanned(lambda n: 0.0, bus)[0], ("leader_partial", (16,)))

    def test_a_silent_port_is_asked_nothing_twice(self):
        found, port = self.scanned(lambda n: None)
        self.assertEqual((found, len(port.asked)), (("silent", ()), 12))
        self.assertLess(port.bus.clock.now_us, 400_000, "nor waited for: most ports have no leader")


class ACableThatGoesWhileItIsAsked(DiscoveryCase):
    """At any of its questions. The arm link lives on, knows the other port, and keeps none of this one."""

    def test_the_boards_cable_at_every_question(self):
        self.at_every_question("COM3", lambda result: result.follower, lambda result: result.leader)

    def test_the_leaders_cable_at_every_question(self):
        self.at_every_question("COM4", lambda result: result.leader, lambda result: result.follower)

    def at_every_question(self, pulled, its, the_other):
        for questions in range(200):
            world = W.World()
            self.addCleanup(world.close)
            world.add_board("COM3")
            world.add_adapter("COM4", leader_bus())
            world.pull(pulled, after_writes=questions)
            result = D.discover(ports=world.ports, opener=world.open, clock=world.clock)
            if its(result) is not None:                          # it was not asked that often: every moment has been seen
                self.assertGreater(questions, 6)
                return
            with self.subTest(questions=questions):
                self.assertIsNotNone(the_other(result))
                self.assertEqual(world.open_now(), [the_other(result).device])
                if pulled == "COM3":
                    self.assertEqual(result.follower_code, "no_board")
        self.fail("it was never found")

    def test_the_scan_asks_the_next_port_when_one_goes(self):
        for name in ("COM4", "COM5"):
            self.world.add_adapter(name, leader_bus())
        self.world.pull("COM4", after_writes=5)
        scan = D.LeaderScan(owned=lambda: [], ports=self.world.ports, opener=self.world.open, clock=self.world.clock)
        self.assertEqual(scan.poll().device, "COM5")
        self.assertEqual(self.world.open_now(), ["COM5"])

    def test_the_scan_for_a_leader_goes_on(self):
        self.world.add_adapter("COM4", leader_bus())
        scan = D.LeaderScan(owned=lambda: [], ports=self.world.ports, opener=self.world.open, clock=self.world.clock)
        self.world.pull("COM4", after_writes=5)
        self.assertIsNone(scan.poll())
        self.assertEqual(self.world.open_now(), [], "it keeps no port that failed")
        self.world.plug("COM4")
        self.world.clock.sleep(D.LEADER_RESCAN_S)
        self.assertEqual(scan.poll().device, "COM4")


class ThePcItself(DiscoveryCase):
    def test_a_port_belongs_to_one_opener_at_a_time(self):
        """Its own opener included: an arm link that kept a dead port open would find itself in the way."""
        self.world.add_board("COM5")
        first = self.world.open("COM5", LINK_BAUD)
        with self.assertRaises(PortBusy):
            self.world.open("COM5", LINK_BAUD)
        first.close()
        self.world.open("COM5", LINK_BAUD).close()


class BoardClientOnTheWorld(DiscoveryCase):
    def test_the_kept_board_has_a_session(self):
        self.world.add_board("COM3")
        result = self.discover()
        self.assertIsInstance(result.follower.client, bc.BoardClient)
        self.assertEqual(result.follower.client.command("CONFIG", {"key": G.CONFIG_KEY_LINK_TIMEOUT_MS,
                                                                    "value": 1000}).code, "ok")


if __name__ == "__main__":
    unittest.main()
