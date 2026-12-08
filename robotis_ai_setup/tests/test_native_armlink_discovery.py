# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Port discovery (spec B, B13 acceptance 2; appendix protocol §4.2; FX-E6, owner R6, P49).

A simulated PC (``edubotics_devboard.usb_world.World``) on one injected clock: soft boards behind the HAT's
ESP32 socket, plain adapters on simulated Feetech buses, silent ports, a port another program holds. A byte
written at the wrong baud rate is lost there, so a PROBE sent at 1 Mbaud or a PING at 2 Mbaud finds nothing.
"""

from __future__ import annotations

import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import discovery as D  # noqa: E402
from edubotics_armlink import leader as L  # noqa: E402
from edubotics_armlink.transport import FEETECH_BAUD, LINK_BAUD  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import usb_world as W  # noqa: E402

PROBE_TYPE = G.TYPE_PROBE


def leader_bus():
    return fs.leader_arm(state="provisioned")


class DiscoveryCase(unittest.TestCase):
    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")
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
        # Three PROBEs spread over 1.0 s: the third reaches a board that has just reset.
        self.world.add_board("COM3", deaf_s=0.7)
        start = self.world.clock.now_us
        result = self.discover()
        self.assertEqual(result.follower_code, "ok")
        self.assertEqual(self.world.devices["COM3"].pulses, 0, "found without the EN pulse")
        probes = [d for b, d in self.frames_written("COM3") if b == LINK_BAUD]
        self.assertGreaterEqual(len(probes), 3)
        self.assertLess(self.world.clock.now_us - start, 1_500_000)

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
        probes = [d for b, d in self.frames_written("COM4") if not d.startswith(b"\xff\xff")]
        self.assertTrue(probes, "the adapter's port was PROBEd first")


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


class BoardClientOnTheWorld(DiscoveryCase):
    def test_the_kept_board_has_a_session(self):
        self.world.add_board("COM3")
        result = self.discover()
        self.assertIsInstance(result.follower.client, bc.BoardClient)
        self.assertEqual(result.follower.client.command("CONFIG", {"key": G.CONFIG_KEY_LINK_TIMEOUT_MS,
                                                                    "value": 1000}).code, "ok")


if __name__ == "__main__":
    unittest.main()
