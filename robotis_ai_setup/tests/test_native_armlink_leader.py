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

import arm_spec  # noqa: E402
from edubotics_armlink import discovery  # noqa: E402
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
# Owner decision A (2026-12-13): a leader reading more than 10° past the follower's window ends teleop. The tests
# judge 9° and 11° in ticks of their own, never through the constant they check.
NINE_DEG = round(9 / 360 * 4096)                       # 102 ticks
ELEVEN_DEG = round(11 / 360 * 4096)                    # 125 ticks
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
            ("a servo of another model", 14, 3, 1234, 2, "leader_fingerprint", "model"),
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

    # ── a servo that does not answer ───────────────────────────────────────
    def behind_a_late_pc(self, late, poke=()):
        """The check of a leader whose answers a PC hands over by ``late``; ``(verdict, the port, ms it took)``."""
        sim = fs.leader_arm(state="provisioned", present=HOME_TICKS)
        for sid, addr, value, size in poke:
            sim.servo(sid).poke(addr, value, size)
        clock, port = BusClock(sim), fs.LateSerial(sim, late)
        start = sim.clock.now_us
        verdict = L.fingerprint(lb.LeaderBus(Transport(port, clock), clock=clock))
        self.assertEqual(sim.write_log, [])
        return verdict, port, (sim.clock.now_us - start) / 1000

    def test_one_late_answer_is_waited_for_and_a_lost_one_asked_for_again(self):
        """At every single question of the check. It cost a student „nicht korrekt eingerichtet“ for a busy PC."""
        _, port, whole_ms = self.behind_a_late_pc(lambda n: 0.0)
        questions = len(port.asked)
        self.assertGreater(questions, 50)
        for at in range(questions):
            for late in (None, 0.021, 0.035, 0.050, 0.100):
                with self.subTest(question=at, late=late):
                    verdict, port, ms = self.behind_a_late_pc(lambda n: late if n == at else 0.0)
                    self.assertEqual(verdict, L.OK)
                    asked_again = len(port.asked) - questions           # a PING once, a READ behind a PING
                    self.assertEqual(asked_again, 0 if late else 1 if at < 6 else 2)
                    self.assertLess(ms, whole_ms + 130, "20 ms, and 100 of patience")

    def test_an_answer_that_is_lost_and_late_when_asked_again_is_waited_for(self):
        for late in (0.030, 0.090):
            verdict, port, _ = self.behind_a_late_pc(lambda n: {20: None, 22: late}.get(n, 0.0))
            self.assertEqual((verdict, port.asked[20]), (L.OK, port.asked[22]))

    def test_a_pc_that_is_slow_for_a_while_is_waited_for(self):
        """Late answers come in a row, and a check asks one servo seven questions in a row."""
        _, port, whole_ms = self.behind_a_late_pc(lambda n: 0.0)
        for start in range(len(port.asked)):
            for length in (2, 3, 7, 12):
                with self.subTest(start=start, length=length):
                    verdict, _, _ = self.behind_a_late_pc(lambda n: 0.041 if start <= n < start + length else 0.0)
                    self.assertEqual(verdict, L.OK)

    def test_a_program_that_stood_still_looks_into_the_port_before_it_gives_up(self):
        """The PC had the answer all the time; the arm link did not get round to it."""
        for scan in (False, True):
            for at in range(12 if scan else 60):
                for stood_us in (30_000, 200_000):
                    with self.subTest(scan=scan, question=at, stood_us=stood_us):
                        sim = fs.leader_arm(state="provisioned", present=HOME_TICKS)
                        clock, port = BusClock(sim), fs.LateSerial(sim, lambda n: 0.0)
                        now, looks = clock.monotonic_ns, []

                        def stands_still():                 # between two looks at the clock, the question on its way
                            looks.append(len(port.asked))
                            if looks.count(at + 1) == 2 and looks[-1] == at + 1:
                                sim.clock.advance(stood_us)
                            return now()
                        clock.monotonic_ns = stands_still
                        bus, asked = lb.LeaderBus(Transport(port, clock), clock=clock), port.asked
                        if scan:
                            self.assertEqual(discovery.scan_feetech(bus), ("leader", ()))
                        else:
                            self.assertEqual(L.fingerprint(bus), L.OK)
                            self.assertEqual(len(asked), 60, "nothing is asked twice for it")

    def test_the_patience_of_a_check_has_an_end(self):
        _, port, whole_ms = self.behind_a_late_pc(lambda n: 0.0)
        verdict, late, ms = self.behind_a_late_pc(lambda n: 0.0 if n < 6 else 0.110)
        self.assertEqual(verdict.silent, (11,))
        self.assertLess(ms, whole_ms + 1000 * lb.CHECK_PATIENCE_S + 20 * (len(late.asked) - 6))

    def test_no_late_answer_passes_for_the_answer_to_another_question(self):
        """A leader that is not limp stays refused however late whichever answers come: the protocol numbers nothing, so
        Max_Torque_Limit's 0, come late, would pass for Torque_Limit's."""
        wrong = {"torque_limit_ram": (13, 48, 1000, 2), "leader_torqued": (13, 40, 1, 1),
                 "max_torque": (13, 16, 1000, 2), "window": (13, 11, 77, 2)}
        _, port, _ = self.behind_a_late_pc(lambda n: 0.0)
        its = [n for n, asked in enumerate(port.asked) if asked[2] == 13]
        for name, poke in wrong.items():
            for at in its:
                for late in (0.021, 0.045, 0.100, 0.121, 0.130, 0.150, 0.200, 0.260):
                    for which, rule in (("one", lambda n: n == at), ("two", lambda n: n in (at, at + 1)),
                                        ("three", lambda n: at <= n < at + 3), ("every one from there", lambda n: n >= at),
                                        ("every other one", lambda n: n >= at and (n - at) % 2 == 0)):
                        with self.subTest(name, at=at, late=late, which=which):
                            verdict, _, _ = self.behind_a_late_pc(lambda n: late if rule(n) else 0.0, [poke])
                            self.assertNotEqual(verdict.code, "ok")

    def test_a_wrong_value_is_never_asked_for_twice(self):
        for sid, addr, value, size in ((13, 16, 1000, 2), (12, 48, 1000, 2), (11, 40, 1, 1), (15, 33, 1, 1)):
            with self.subTest(addr):
                _, port, _ = self.behind_a_late_pc(lambda n: 0.0, [(sid, addr, value, size)])
                self.assertEqual(sum(1 for q in port.asked if q[2] == sid and q[4:6] == b"\x02" + bytes([addr])), 1)

    def test_a_servo_that_is_silent_twice_in_a_check_is_named(self):
        """The question between, the same question again, or another one of that servo later on."""
        _, port, _ = self.behind_a_late_pc(lambda n: 0.0)
        first, later = [n for n, asked in enumerate(port.asked) if asked[2] == 13][2:4]
        for name, silences in (("the one between", (first, first + 1)), ("the same again", (first, first + 2)),
                               ("another", (first, later + 2))):
            with self.subTest(name):
                verdict, port, _ = self.behind_a_late_pc(lambda n: None if n in silences else 0.0)
                self.assertEqual((verdict.code, verdict.fp_code, verdict.sid, verdict.silent),
                                 ("leader_fingerprint", "read_failed", 13, (13,)))
                self.assertEqual(len(port.asked), silences[1] + 1, "it ends there")

    def test_each_servo_has_its_own_second_chance(self):
        _, port, whole_ms = self.behind_a_late_pc(lambda n: 0.0)
        again = {}                                              # each servo's READ of its mode: one silence each
        for n, asked in enumerate(port.asked):
            if asked[4:6] == b"\x02" + bytes([33]):
                again[n + 2 * len(again)] = asked[2]            # two more questions for every one before
        self.assertEqual(sorted(again.values()), list(L.LEADER_IDS))
        for late in (None, 0.100):                              # 0.100: as late as it is waited for
            verdict, _, ms = self.behind_a_late_pc(lambda n: late if n in again else 0.0)
            self.assertEqual(verdict, L.OK)
            self.assertLess(ms, whole_ms + 1000 * lb.CHECK_PATIENCE_S + 6 * 30, "PREPARE's readings take 200 more, the app waits 2000")

    def test_a_dead_bus_is_no_servo(self):
        verdict, port, ms = self.behind_a_late_pc(lambda n: None)
        self.assertEqual((verdict.fp_code, verdict.silent), ("missing", L.LEADER_IDS))
        self.assertEqual(len(port.asked), 12, "each id once: 11–16, then the follower's")
        self.assertLess(ms, 1000 * lb.CHECK_PATIENCE_S + 12 * 30)

    def test_a_missing_servo(self):
        sim, bus, _clock = leader()
        sim.set_silent(15)
        verdict = L.fingerprint(bus)
        self.assertEqual((verdict.code, verdict.fp_code, verdict.sid), ("leader_fingerprint", "missing", 15))
        self.assertEqual(verdict.silent, (15,))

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
        present[3] = convert.rad_to_tick(lo - 0.15, convert.JOINT_SIGNS[3])        # 8.6°: inside the 10° margin too
        _sim, bus, clock = leader(present)
        self.assertEqual(L.prepare(bus, bound_rad=BOUND, clock=clock)[0], L.OK)

    def test_beyond_the_margin_is_out_of_range_within_the_bound(self):
        # Owner decision A: 11° past the window is out of range although the handover bound (0.30 rad, 17°) is wider —
        # the relay would end teleop on that reading.
        _lo, hi = spec.WINDOWS[3]
        present = list(HOME_TICKS)
        present[3] = hi + ELEVEN_DEG
        sim, bus, clock = leader(present)
        verdict, _sample, action = L.prepare(bus, bound_rad=BOUND, clock=clock)
        self.assertEqual((verdict.code, verdict.joint), ("leader_out_of_range", 4))
        self.assertLess(action[3] - L.follower_window_rad(3)[1], BOUND)
        self.assertEqual(sim.write_log, [])

    def test_below_the_margin_the_bound_decides(self):
        # The bound the caller passes still decides inside the 10° margin: at 0.10 rad (Acc 254 without the tracker)
        # a leader 0.11 rad (6.3°) past the window is out of range, 0.09 rad past is not.
        lo, _hi = L.follower_window_rad(3)
        for past, out in ((0.09, False), (0.11, True)):
            with self.subTest(past=past):
                present = list(HOME_TICKS)
                present[3] = convert.rad_to_tick(lo - past, convert.JOINT_SIGNS[3])
                _sim, bus, clock = leader(present)
                verdict = L.prepare(bus, bound_rad=0.10, clock=clock)[0]
                self.assertEqual((verdict.code, verdict.joint), ("leader_out_of_range", 4) if out else ("ok", 0))


class LeaderSampling(unittest.TestCase):
    def test_a_reading_with_a_late_answer_is_taken_again_and_is_the_later_one(self):
        """Not a mixture: the leader turns between the two."""
        there = [tick + 50 for tick in HOME_TICKS]
        for late in (None, 0.140, 0.180):                       # all six have 120 ms together
            with self.subTest(late=late):
                sim = fs.leader_arm(state="provisioned", present=HOME_TICKS)

                def late_by(n):
                    if n == 1:                                  # the question between is on its way
                        for sid, tick in zip(L.LEADER_IDS, there):
                            sim.force_present(sid, tick)
                    return late if n == 0 else 0.0
                clock, port = BusClock(sim), fs.LateSerial(sim, late_by)
                taken = L.Questions(lb.LeaderBus(Transport(port, clock), clock=clock)).sample(clock)
                self.assertEqual((list(taken.ticks), taken.ok_mask), (there, 0x3F))
                self.assertLess(sim.clock.now_us, 240_000)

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
    """A port that answers every request with ``reply`` (raw bytes) at once, or says it without end (``babbles``). A read of
    nothing takes its 10 ms, as on every port."""

    def __init__(self, reply, clock, babbles=False):
        self.reply, self.clock, self.babbles = reply, clock, babbles
        self.baudrate = 1_000_000
        self._out = bytearray()

    @property
    def in_waiting(self):
        return len(self._out)

    def write(self, data):
        self._out += self.reply
        return len(data)

    def read(self, size=1):
        if self.babbles:
            self._out += self.reply
            self.clock.sleep(0.0001)
        elif not self._out:
            self.clock.sleep(0.01)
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
        bus = lb.LeaderBus(Transport(ReplyPort(status(12), clock), clock), clock=clock)
        self.assertFalse(bus.ping(11))
        self.assertTrue(bus.ping(12))

    def test_a_line_full_of_other_answers_ends_a_question_at_its_deadline(self):
        clock = BusClock(fs.leader_arm())
        bus = lb.LeaderBus(Transport(ReplyPort(status(12) * 3, clock, babbles=True), clock), clock=clock)
        start = clock.monotonic_ns()
        self.assertIsNone(bus.read(11, 3, 2))
        self.assertLess(clock.monotonic_ns() - start, 25_000_000)


class Mapping(unittest.TestCase):
    def test_the_interim_map_is_the_identity_in_ticks(self):
        for ticks in (HOME_TICKS, [1024, 2048, 4095, 796, 3072, 2048]):
            with self.subTest(ticks=ticks):
                rad = mapping.follower_radians(ticks)
                self.assertEqual([convert.rad_to_tick(q, s) for q, s in zip(rad, convert.JOINT_SIGNS)], ticks)


def provisioned_windows(sign: int) -> tuple:
    """The follower's windows that provisioning writes with every joint at ``sign`` (``arm_spec``'s formula): for −1
    the same radians mirrored about 2048, clamped to 0–4095 (joints 2 and 3 then 0–2048)."""
    return tuple(arm_spec.position_limit_window(lo, hi, sign) for lo, hi in arm_spec.JOINT_LIMITS_RAD)


@contextlib.contextmanager
def signs_and_windows(sign: int):
    """Every joint at ``sign``, with the windows that sign's provisioning writes."""
    signs = (sign,) * len(convert.JOINT_SIGNS)
    windows = provisioned_windows(sign)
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


class LeaderRange(unittest.TestCase):
    """The leader's range (owner decision A, 2026-12-13): each whole reading mapped on its own by the window-centre rule
    and judged against the follower's window: up to 10° past an end it is mapped as it is (the relay's clamp holds the
    end), beyond 10° it is ``leader_out_of_range`` with the first such joint. Every joint, the claw included, both
    ends, both signs (the windows provisioning writes for each). The relay's own tests: ``test_native_armlink_teleop``'s
    ``LeaderRange`` and ``RelayBothSigns``."""

    def test_the_margin_is_ten_degrees(self):
        self.assertEqual(teleop.LEADER_RANGE_MARGIN_TICKS, 114)
        self.assertEqual(teleop.LEADER_RANGE_MARGIN_TICKS, round(10 / 360 * spec.TICKS_PER_REV))

    def test_every_joint_both_ends_both_signs(self):
        for sign in (1, -1):
            with signs_and_windows(sign):
                for joint, (lo, hi) in enumerate(spec.WINDOWS):
                    ends = sorted(convert.rad_to_command_tick(q, sign) for q in convert.JOINT_LIMITS_RAD[joint])
                    for end, step, clamped in ((hi, 1, ends[1]), (lo, -1, ends[0])):
                        for past in (0, 1, NINE_DEG, 114, 115, ELEVEN_DEG, 300):
                            with self.subTest(sign=sign, joint=joint + 1, end=end, past=past):
                                ticks = centre_ticks()
                                ticks[joint] = (end + step * past) % 4096          # what a single-turn servo reads
                                mapped = mapping.follower_ticks(ticks)
                                self.assertEqual(mapped[joint], end + step * past, "mapped on its own, unwrapped")
                                beyond = teleop.beyond_margin_joint(mapped)
                                if past <= 114:
                                    self.assertEqual(beyond, 0)
                                    action = mapping.follower_radians(ticks)
                                    self.assertEqual(action[joint], convert.tick_to_rad(end + step * past, sign))
                                    self.assertEqual(convert.command_ticks(action)[joint], clamped,
                                                     "followed: the clamp holds the window end")
                                else:
                                    self.assertEqual(beyond, joint + 1)

    def test_every_tick_inside_every_window_is_in_range(self):
        for sign in (1, -1):
            with self.subTest(sign=sign), signs_and_windows(sign):
                for joint, (lo, hi) in enumerate(spec.WINDOWS):
                    for tick in range(lo, hi + 1):
                        ticks = centre_ticks()
                        ticks[joint] = tick
                        mapped = mapping.follower_ticks(ticks)
                        self.assertEqual(mapped, [tick if j == joint else c for j, c in enumerate(centre_ticks())])
                        self.assertEqual(teleop.beyond_margin_joint(mapped), 0, f"joint {joint + 1} tick {tick}")

    def test_the_first_joint_is_named(self):
        ticks = centre_ticks()
        for joint in (5, 3, 1):
            _lo, hi = spec.WINDOWS[joint]
            ticks[joint] = (hi + ELEVEN_DEG) % 4096
            self.assertEqual(teleop.beyond_margin_joint(mapping.follower_ticks(ticks)), joint + 1)

    def test_nothing_is_carried_between_readings(self):
        # A half-turn glitch, two big ones, then the pose: the pose maps exactly as it does alone.
        pose = centre_ticks()
        for glitch in ((2048,), (1500, 3000), (2047,)):
            for g in glitch:
                bad = list(pose)
                bad[0] = (pose[0] + g) % 4096
                mapping.follower_ticks(bad)
            self.assertEqual(mapping.follower_ticks(pose), pose)
        missing = list(pose)
        missing[3] = None
        self.assertIsNone(mapping.follower_ticks(missing), "a partial reading is never mapped")
        self.assertIsNone(mapping.follower_radians(missing))


if __name__ == "__main__":
    unittest.main()
