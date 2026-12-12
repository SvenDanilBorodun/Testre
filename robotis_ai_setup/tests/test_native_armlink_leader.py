# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The leader's fingerprint, its sampling and the identity map (spec B, B13 acceptance 6; appendix protocol §6.5;
owner Q-B2 / D-B20; FX-C9, FX-E10).

A simulated leader (ids 11–16 on a bus of its own, ``feetech_sim.leader_arm``) in the state provisioning and a
power cycle leave it — ``Max_Torque_Limit`` 0, RAM ``Torque_Limit`` 0, ``Torque_Enable`` 0 — passes; each single
deviation is refused before PREPARE with its code, and in every case the leader's write log stays empty: the
arm link reads, it never repairs. Time is the simulated bus's own clock.
"""

from __future__ import annotations

import contextlib
import math
import os
import sys
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import leader as L  # noqa: E402
from edubotics_armlink import leader_bus as lb  # noqa: E402
from edubotics_armlink import mapping  # noqa: E402
from edubotics_armlink import teleop  # noqa: E402
from edubotics_armlink.transport import Transport  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert, texts_de  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

# The handover bound in force (B14 C1: 0.30 rad while every register cell is 50): the one rule's answer.
BOUND = teleop.handover_bound_rad(spec.ACCELERATION_TELEOP, False)
HOME_TICKS = [convert.rad_to_tick(q, s) for q, s in zip(list(spec.HOME_JOINTS_RAD) + [spec.GRIPPER_OPEN_RAD],
                                                         convert.JOINT_SIGNS)]


class BusClock:
    """The injected clock on a simulated bus's own time line."""

    def __init__(self, bus):
        self.bus = bus

    def monotonic_ns(self):
        return self.bus.clock.now_us * 1000

    def sleep(self, seconds):
        self.bus.clock.advance(int(round(seconds * 1e6)))


def leader(present=HOME_TICKS):
    bus = fs.leader_arm(state="provisioned", present=present)
    clock = BusClock(bus)
    return bus, lb.LeaderBus(Transport(bus.serial(timeout=0.01), clock), clock=clock), clock


class LeaderFingerprint(unittest.TestCase):
    def test_a_provisioned_power_cycled_leader_passes(self):
        sim, bus, clock = leader()
        for sid in L.LEADER_IDS:
            self.assertEqual(sim.read_register(sid, 16, 2), 0)
            self.assertEqual(sim.read_register(sid, 48, 2), 0)
            self.assertEqual(sim.read_register(sid, 40), 0)
        verdict, sample, action = L.prepare(bus, bound_rad=BOUND, clock=clock)
        self.assertEqual(verdict, L.OK)
        self.assertEqual(sample.ok_mask, 0x3F)
        self.assertEqual(list(sample.ticks), HOME_TICKS)
        self.assertEqual(action, mapping.follower_radians(HOME_TICKS))
        self.assertEqual(sim.write_log, [])

    def deviation(self, sid, addr, value, size=1, **kw):
        sim, bus, clock = leader()
        sim.servo(sid).poke(addr, value, size)
        verdict = L.fingerprint(bus, **kw)
        self.assertEqual(sim.write_log, [], "the arm link never repairs a leader")
        return verdict

    def test_each_single_deviation_is_refused(self):
        lo, hi = spec.LEADER_WINDOWS[2]
        cases = [
            ("factory Max_Torque_Limit", 13, 16, 1000, 2, "leader_fingerprint", "max_torque"),
            ("a follower's Max_Torque_Limit", 14, 16, 800, 2, "leader_fingerprint", "max_torque"),
            ("RAM Torque_Limit before the power cycle", 12, 48, 1000, 2, "leader_fingerprint", "torque_limit_ram"),
            ("a foreign RAM write of Torque_Limit", 16, 48, 1, 2, "leader_fingerprint", "torque_limit_ram"),
            ("Torque_Enable 1", 11, 40, 1, 1, "leader_torqued", ""),
            ("wheel mode", 15, 33, 1, 1, "leader_fingerprint", "mode"),
            ("multi-turn Phase bit 4", 12, 18, 0x10, 1, "leader_fingerprint", "phase"),
            ("a window off by 5 ticks", 13, 9, lo + 5, 2, "leader_fingerprint", "window"),
            ("a window off by 2 ticks", 13, 11, hi - 2, 2, "leader_fingerprint", "window"),
            ("Response_Status_Level 0", 16, 8, 0, 1, "leader_fingerprint", "response_level"),
        ]
        for label, sid, addr, value, size, code, fp_code in cases:
            with self.subTest(label):
                verdict = self.deviation(sid, addr, value, size)
                self.assertEqual((verdict.code, verdict.fp_code, verdict.sid), (code, fp_code, sid))

    def test_a_window_within_one_tick_passes(self):
        lo, _hi = spec.LEADER_WINDOWS[0]
        self.assertEqual(self.deviation(11, 9, lo + 1, 2), L.OK)

    def test_return_delay_is_judged_once_b9_has_read_register_7(self):
        # As on the board: compiled out until the arm spec turns it on (FX-C9); the rule itself is proven.
        self.assertFalse(spec.RETURN_DELAY_CHECKED)
        self.assertEqual(self.deviation(14, 7, 250), L.OK)
        verdict = self.deviation(14, 7, 250, check_return_delay=True)
        self.assertEqual((verdict.fp_code, verdict.sid, verdict.read), ("return_delay", 14, 250))

    def test_lock_is_not_checked(self):
        # Register 55 is RAM, power-on 1 (FX-C9; finding 11 of §14.2).
        for value in (0, 1):
            with self.subTest(lock=value):
                self.assertEqual(self.deviation(11, 55, value), L.OK)

    def test_a_missing_servo(self):
        sim, bus, _clock = leader()
        sim.set_silent(15)
        verdict = L.fingerprint(bus)
        self.assertEqual((verdict.code, verdict.fp_code, verdict.sid), ("leader_fingerprint", "missing", 15))

    def test_the_follower_on_the_leader_port(self):
        sim = fs.v1_arm()
        clock = BusClock(sim)
        bus = lb.LeaderBus(Transport(sim.serial(timeout=0.01), clock), clock=clock)
        self.assertEqual(L.fingerprint(bus).code, "follower_on_leader_port")
        self.assertEqual(sim.write_log, [])

    def test_out_of_range_names_the_joint(self):
        # A limp leader whose mapped joint 4 lies 0.5 rad beyond the follower's window (FX-E10).
        lo, _hi = L.follower_window_rad(3)
        present = list(HOME_TICKS)
        present[3] = convert.rad_to_tick(lo - 0.5, convert.JOINT_SIGNS[3])
        sim, bus, clock = leader(present)
        self.assertEqual(L.fingerprint(bus), L.OK)
        verdict, _sample, action = L.prepare(bus, bound_rad=BOUND, clock=clock)
        self.assertEqual((verdict.code, verdict.joint), ("leader_out_of_range", 4))
        self.assertLess(action[3], lo - BOUND)
        self.assertIn("(Gelenk 4)", texts_de.sentence("leader_out_of_range", joint=verdict.joint))
        self.assertEqual(sim.write_log, [])

    def test_within_the_proximity_bound_is_in_range(self):
        lo, _hi = L.follower_window_rad(3)
        present = list(HOME_TICKS)
        present[3] = convert.rad_to_tick(lo - 0.25, convert.JOINT_SIGNS[3])
        _sim, bus, clock = leader(present)
        self.assertEqual(L.prepare(bus, bound_rad=BOUND, clock=clock)[0], L.OK)


class LeaderSampling(unittest.TestCase):
    def test_one_sync_read_with_its_stamps(self):
        sim, bus, clock = leader()
        before = len(sim.packets)
        sample = L.sample(bus, clock)
        self.assertEqual(len(sim.packets) - before, 1)
        self.assertEqual(sim.packets[-1].instr, fs.SYNC_READ)
        self.assertLess(sample.request_mono_ns, sample.arrival_mono_ns)
        self.assertEqual(list(sample.ticks), HOME_TICKS)

    def test_a_silent_servo_ends_the_chain(self):
        sim, bus, clock = leader()
        sim.set_silent(13)
        sample = L.sample(bus, clock)
        self.assertEqual(sample.ok_mask, 0b11)
        self.assertEqual(sample.ticks[2:], (None,) * 4)
        self.assertIsNone(mapping.follower_radians(sample.ticks))


class ReplyPort:
    """A port that answers every PING with ``reply`` (raw bytes) at once."""

    def __init__(self, reply):
        self.reply = reply
        self.baudrate = 1_000_000
        self._out = bytearray()

    @property
    def in_waiting(self):
        return len(self._out)

    def write(self, data):
        self._out += self.reply
        return len(data)

    def read(self, size=1):
        out = bytes(self._out[:size])
        del self._out[:size]
        return out

    def reset_input_buffer(self):
        self._out.clear()


def status(sid, error=0, params=b""):
    body = bytes([sid, len(params) + 2, error]) + params
    return b"\xff\xff" + body + bytes([lb.checksum(body)])


class LeaderBusReplies(unittest.TestCase):
    def test_a_reply_with_a_wrong_checksum_is_no_reply(self):
        sim, bus, _clock = leader()
        sim.corrupt_replies(11, count=1)
        self.assertFalse(bus.ping(11))
        self.assertTrue(bus.ping(11), "the next reply is whole")
        sim.corrupt_replies(12, count=1)
        self.assertIsNone(bus.read(12, 3, 2))

    def test_a_reply_from_another_id_is_not_the_servos(self):
        clock = BusClock(fs.leader_arm())
        bus = lb.LeaderBus(Transport(ReplyPort(status(12)), clock), clock=clock)
        self.assertFalse(bus.ping(11))
        self.assertTrue(bus.ping(12))


class Mapping(unittest.TestCase):
    def test_the_interim_map_is_the_identity_in_ticks(self):
        for ticks in (HOME_TICKS, [1024, 2048, 4095, 796, 3072, 2048]):
            with self.subTest(ticks=ticks):
                rad = mapping.follower_radians(ticks)
                self.assertEqual([convert.rad_to_tick(q, s) for q, s in zip(rad, convert.JOINT_SIGNS)], ticks)


def mirrored_windows() -> tuple:
    """The follower's windows for joint signs −1: the same radians, so the ticks mirrored about 2048."""
    return tuple((4096 - hi, 4096 - lo) for lo, hi in spec.WINDOWS)


@contextlib.contextmanager
def signs_and_windows(sign: int):
    """Every joint at ``sign``, with the windows that sign's provisioning writes (mirrored for −1)."""
    signs = (sign,) * len(convert.JOINT_SIGNS)
    windows = spec.WINDOWS if sign == 1 else mirrored_windows()
    with mock.patch.object(convert, "JOINT_SIGNS", signs), mock.patch.object(spec, "WINDOWS", windows):
        yield


def centre_ticks() -> list:
    return [(lo + hi) // 2 for lo, hi in spec.WINDOWS]


class Seam(unittest.TestCase):
    """A leader reading just past a window end stays past that end (leader design O4 §6.3; verification of B14). The
    follower's joint-2 and joint-3 windows end at tick 4095 (+π), where a limp V1 laid forward rests; one tick further
    a single-turn servo reads 0. The map takes each reading as the representative nearest its window's centre, so
    ``0`` is π + one tick, never −π."""

    THREE_DEG = 34                                           # ticks: 3° (0.0879°/tick)

    def test_readings_past_the_seam_stay_past_the_window_end(self):
        for joint in (1, 2):
            for raw in list(range(4060, 4096)) + list(range(0, 34)):
                with self.subTest(joint=joint + 1, raw=raw):
                    ticks = list(HOME_TICKS)
                    ticks[joint] = raw
                    q = mapping.follower_radians(ticks)[joint]
                    self.assertEqual(q, convert.tick_to_rad(raw if raw >= 4060 else raw + 4096, 1))
                    self.assertGreater(q, 3.08, "within 3° of π on either side, never below 0")
                    self.assertLess(q, math.pi + math.radians(3.0))
        ticks = list(HOME_TICKS)
        ticks[1] = 0
        self.assertAlmostEqual(mapping.follower_radians(ticks)[1], 4096 / 2 * convert.RAD_PER_TICK, places=9,
                               msg="one tick past 4095 is π (4096 ticks from the centre's 2048), never −π")

    def test_every_tick_inside_every_window_maps_unchanged(self):
        for sign in (1, -1):
            with self.subTest(sign=sign), signs_and_windows(sign):
                for joint, (lo, hi) in enumerate(spec.WINDOWS):
                    for tick in range(lo, hi + 1):
                        ticks = list(HOME_TICKS)
                        ticks[joint] = tick
                        self.assertEqual(mapping.follower_radians(ticks)[joint], convert.tick_to_rad(tick, sign),
                                         f"joint {joint + 1} tick {tick}")

    def test_three_degrees_past_either_end(self):
        for joint, (lo, hi) in enumerate(spec.WINDOWS):
            for over in range(1, self.THREE_DEG + 1):
                for raw, expected in (((hi + over) % 4096, hi + over), ((lo - over) % 4096, lo - over)):
                    with self.subTest(joint=joint + 1, raw=raw):
                        ticks = list(HOME_TICKS)
                        ticks[joint] = raw
                        self.assertEqual(mapping.follower_radians(ticks)[joint],
                                         convert.tick_to_rad(expected, convert.JOINT_SIGNS[joint]))

    def test_prepare_at_tick_30_is_in_range(self):
        present = list(HOME_TICKS)
        present[1] = 30                                      # joint 2 laid forward one degree past +π
        bus, leader_bus, clock = leader(present)
        verdict, _sample, action = L.prepare(leader_bus, bound_rad=BOUND, clock=clock)
        self.assertEqual(verdict, L.OK)
        self.assertGreater(action[1], 3.14)
        self.assertEqual(convert.command_ticks(action)[1], 3967, "the relay's frame: clamped at the window end")
        self.assertEqual(bus.write_log, [])


class ContinuousLeader(unittest.TestCase):
    """The leader map of one session is continuous at every joint (verification of B14, round 2; the owner's rollover
    fix extended): each reading is taken as the representative nearest the previous accepted one — numpy.unwrap's
    rule, a step beyond half a turn is ±4096 —, the first of a session and the first after a gap longer than the
    arm link's leader freshness (``teleop.FRESH_S``) by the window-centre rule. A leader turned through ±180° then
    never flips the follower's goal; the follower-window clamp holds it at the window end instead."""

    STEP = 40                                                # ticks per 10 ms: 2.4 rad/s
    TURN = 3000                                              # ticks: about 264°, past ±180° from every centre
    DT_NS = 10_000_000

    def _turn(self, joint, sign):
        """Turn ``joint`` from its window's centre to +TURN, back, to −TURN and back: the unwrapped ticks, the actions
        and the relay's goals at each reading."""
        cmap = mapping.ContinuousMap(teleop.FRESH_S)
        start = centre_ticks()
        path = list(range(0, self.TURN + 1, self.STEP)) + list(range(self.TURN, -self.TURN - 1, -self.STEP)) + \
            list(range(-self.TURN, 1, self.STEP))
        out = []
        for i, k in enumerate(path):
            ticks = list(start)
            ticks[joint] = (start[joint] + k) % 4096          # what a single-turn servo reads
            action = cmap.follower_radians(ticks, i * self.DT_NS)
            out.append((start[joint] + k, action[joint], convert.command_ticks(action)[joint]))
        return out

    def test_turning_through_half_a_turn_never_jumps(self):
        for sign in (1, -1):
            for joint in range(6):
                with self.subTest(sign=sign, joint=joint + 1), signs_and_windows(sign):
                    lo_q, hi_q = convert.JOINT_LIMITS_RAD[joint]
                    ends = sorted(convert.rad_to_command_tick(q, sign) for q in (lo_q, hi_q))
                    lo_t, hi_t = spec.WINDOWS[joint]
                    out = self._turn(joint, sign)
                    for unwrapped, q, goal in out:
                        self.assertEqual(q, convert.tick_to_rad(unwrapped, sign), "the reading, unwrapped")
                        self.assertGreaterEqual(goal, ends[0])
                        self.assertLessEqual(goal, ends[1])
                        if unwrapped > hi_t + 200 or unwrapped < lo_t - 200:    # past an end (ticks and goals
                            self.assertEqual(goal, ends[1] if unwrapped > hi_t else ends[0],   # rise together)
                                             "held at the window end")
                    for (_u0, q0, g0), (_u1, q1, g1) in zip(out, out[1:]):
                        self.assertLessEqual(abs(q1 - q0), self.STEP * convert.RAD_PER_TICK + 1e-12)
                        self.assertLessEqual(abs(g1 - g0), self.STEP, "the goal never jumps")
                    self.assertEqual(out[-1][2], out[0][2], "and follows the leader back")

    def test_a_gap_restarts_from_the_window_centre(self):
        joint, centre = 0, centre_ticks()[0]
        for gap_ns, expected in ((int(teleop.FRESH_S * 1e9), centre + 2100),
                                 (int(teleop.FRESH_S * 1e9) + 1, centre + 2100 - 4096)):
            with self.subTest(gap_ms=gap_ns / 1e6):
                cmap = mapping.ContinuousMap(teleop.FRESH_S)
                ticks, t = centre_ticks(), 0
                for k in range(0, 2101, 100):                  # turned past half a turn, continuously
                    ticks[joint] = (centre + k) % 4096
                    q = cmap.follower_radians(ticks, t)[joint]
                    t += self.DT_NS
                self.assertEqual(q, convert.tick_to_rad(centre + 2100, 1))
                q = cmap.follower_radians(ticks, t - self.DT_NS + gap_ns)[joint]
                self.assertEqual(q, convert.tick_to_rad(expected, 1))

    def test_a_partial_reading_is_not_accepted(self):
        cmap = mapping.ContinuousMap(teleop.FRESH_S)
        ticks = centre_ticks()
        ticks[0] = (ticks[0] + 2100) % 4096
        cmap.follower_radians(centre_ticks(), 0)
        missing = list(ticks)
        missing[3] = None
        self.assertIsNone(cmap.follower_radians(missing, 10_000_000))
        self.assertEqual(cmap.follower_radians(ticks, 20_000_000)[0],
                         convert.tick_to_rad(centre_ticks()[0] + 2100 - 4096, 1),
                         "judged against the last ACCEPTED reading (the centre), not the partial one")

    def test_a_session_starts_from_the_window_centre(self):
        cmap = mapping.ContinuousMap(teleop.FRESH_S)
        ticks = centre_ticks()
        for k in range(0, 2101, 100):
            ticks[0] = (centre_ticks()[0] + k) % 4096
            cmap.follower_radians(ticks, k * 100_000)
        cmap.reset()
        self.assertEqual(cmap.follower_radians(ticks, 3_000_000_000), mapping.follower_radians(ticks))


if __name__ == "__main__":
    unittest.main()
