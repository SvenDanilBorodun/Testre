# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rail's refusal order, its APPEND streaming and its size limit (spec B, B13 acceptance 4; FX-C12, FX-C10,
FX-A7; main spec §8.6).

``RailOrder``: the arm link refuses in today's driver's order — ``torque_off`` → ``bus_fault`` →
``unknown_joints`` → ``non_finite`` → ``empty_trajectory`` — over every combination of those faults, against
the driver's own ``_trajectory_cb``, and on the soft board for the two cases the spec names.
``RailAppend``: a new message drops every APPEND of the previous one that was not sent yet; long messages
(more than the board's 512-point queue) stream against ``queue_free`` and still give the driver's goals.
``RailSize``: a message whose IPC request would exceed ``IPC_MAX_PAYLOAD`` is refused before anything is
sent, and the running trajectory goes on. All on the injected clock.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import rail as R  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_devboard import armlink_rig  # noqa: E402

NAMES = list(convert.spec.JOINT_NAMES)
POSE = [0.1, 0.95, 1.05, -0.4, 0.1, 0.6]
CYCLE_US = 10_000
FIXTURE = os.path.join(_REPO, "native", "tests", "fixtures", "rail_messages_v1.json")


def wave(n, phase=0.0):
    """``n`` points 10 ms apart, a slow wave around ``POSE`` on every joint: ``[(positions, sec, nanosec)]``."""
    out = []
    for i in range(n):
        t = (i + 1) * 0.01
        s = math.sin(2 * math.pi * (t / 4.0) + phase) - math.sin(phase)
        q = [POSE[0] + 0.3 * s, POSE[1] + 0.2 * s, POSE[2] - 0.2 * s, POSE[3] + 0.3 * s, POSE[4] - 0.3 * s,
             POSE[5] + 0.2 * s]
        sec = math.floor(t)
        out.append((q, sec, round((t - sec) * 1e9)))
    return out


class RigCase(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def rig(self, torque_on=True):
        rig = armlink_rig.RailRig(POSE, torque_on=torque_on)
        self.addCleanup(rig.close)
        return rig

    def send(self, rig, points):
        pending = rig.rail.submit(NAMES, armlink_rig.rail_message(points))
        self.assertTrue(rig.run_until(lambda: pending.done))
        self.assertEqual(pending.result.code, "ok")
        return pending

    def assert_follows(self, rig, driver, base, start_us, end_us):
        """The written goal equals the driver's within one tick at every cycle in ``[start_us, end_us]`` after
        ``base``; the number of cycles checked."""
        rig.run_until(lambda: rig.states[-1].fields["board_us"] >= base + end_us + CYCLE_US, limit_s=1e4)
        writes = rig.goal_writes()
        checked = 0
        for received in rig.states:
            tau = received.fields["board_us"] - base
            if start_us <= tau <= end_us:
                written = rig.goal_at(received.fields["board_us"] + CYCLE_US // 2, writes)
                expected = driver.goal(tau)
                self.assertLessEqual(max(abs(a - b) for a, b in zip(written, expected)), 1,
                                     f"tau {tau}: board {written}, driver {expected}")
                checked += 1
        self.assertGreaterEqual(checked, (end_us - start_us) // CYCLE_US)
        return checked


class RailOrder(RigCase):
    def test_every_combination_answers_the_drivers_code(self):
        nan = float("nan")
        for torque_on, bus_fault, known, non_finite, empty in itertools.product((True, False), repeat=5):
            names = NAMES if known else ["shoulder", "elbow"]
            if empty:
                points = []
            else:
                points = [([0.2] * len(names), 0, 100_000_000), ([nan if non_finite else 0.3] * len(names), 0,
                                                                  200_000_000)]
            with self.subTest(torque_on=torque_on, bus_fault=bus_fault, known=known, non_finite=non_finite,
                              empty=empty):
                driver = armlink_rig.DriverRail(POSE, torque_on=torque_on, bus_fault=bus_fault)
                expected = driver.receive(names, points)
                got = R.accept(names, armlink_rig.rail_message(points), measured=POSE, torque_on=torque_on,
                               bus_fault=bus_fault)
                self.assertEqual(got.code, expected)
                if expected == "ok":
                    self.assertEqual(got.installed, driver.installed)

    def test_torque_off_before_non_finite(self):
        # A message that is both torque-off-time and non-finite answers the driver's first check.
        points = [([0.2] * 6, 0, 100_000_000), ([float("nan")] * 6, 0, 200_000_000)]
        self.assertEqual(armlink_rig.DriverRail(POSE, torque_on=False).receive(NAMES, points), "torque_off")
        rig = self.rig(torque_on=False)
        mark = len(rig.sb.host_frames)
        pending = rig.rail.submit(NAMES, armlink_rig.rail_message(points))
        self.assertEqual(pending.result.code, "torque_off")
        self.assertEqual(rig.traj_frames_sent(mark), [])

    def test_unknown_joints_before_non_finite(self):
        names = ["shoulder", "elbow"]
        points = [([float("nan"), 0.3], 0, 100_000_000)]
        self.assertEqual(armlink_rig.DriverRail(POSE).receive(names, points), "unknown_joints")
        rig = self.rig()
        mark = len(rig.sb.host_frames)
        pending = rig.rail.submit(names, armlink_rig.rail_message(points))
        self.assertEqual(pending.result.code, "unknown_joints")
        self.assertEqual(rig.traj_frames_sent(mark), [])

    def test_before_the_first_reading_home_and_the_open_claw(self):
        # The driver fills from HOME + claw 0.90 until its first full reading; so does the rail.
        points = [([0.3], 0, 400_000_000)]
        driver = armlink_rig.DriverRail(None)
        self.assertEqual(driver.receive(["joint1"], points), "ok")
        got = R.accept(["joint1"], armlink_rig.rail_message(points), measured=None, torque_on=True, bus_fault=False)
        self.assertEqual(got.installed, driver.installed)
        self.assertEqual(got.installed[0][0][1:], [0.64, 0.64, 0.0, 0.0, 0.9])

    def test_a_time_beyond_the_boards_offsets_is_refused(self):
        # The one deliberate deviation of §8.6 point 4: the driver would take it.
        points = [([0.2] * 6, 4300, 0)]
        self.assertEqual(armlink_rig.DriverRail(POSE).receive(NAMES, points), "ok")
        got = R.accept(NAMES, armlink_rig.rail_message(points), measured=POSE, torque_on=True, bus_fault=False)
        self.assertEqual(got.code, "time_range")
        inside = R.accept(NAMES, [(4293.9, [0.2] * 6)], measured=POSE, torque_on=True, bus_fault=False)
        self.assertEqual(inside.code, "ok")
        # judged by the latest time, whatever comes first
        later = R.accept(NAMES, [(0.5, [0.2] * 6), (4300.0, [0.3] * 6)], measured=POSE, torque_on=True,
                         bus_fault=False)
        self.assertEqual(later.code, "time_range")

    def test_a_non_finite_position_beyond_the_names_is_refused_like_the_driver(self):
        # The driver checks every position of a point, also those no name points at.
        points = [([0.2, float("nan")], 0, 100_000_000)]
        self.assertEqual(armlink_rig.DriverRail(POSE).receive(["joint1"], points), "non_finite")
        got = R.accept(["joint1"], armlink_rig.rail_message(points), measured=POSE, torque_on=True, bus_fault=False)
        self.assertEqual(got.code, "non_finite")


class RailAppend(RigCase):
    def test_new_message_drops_pending_appends(self):
        # A 300-point message: its APPENDs wait (for the JUMP's answer and the queue); a new message arrives
        # before they went out: none of them is ever sent (FX-C10).
        rig = self.rig()
        first = wave(300)
        mark = len(rig.sb.host_frames)
        old = rig.rail.submit(NAMES, armlink_rig.rail_message(first))
        self.assertFalse(old.done)
        second = wave(90, phase=0.5)
        driver = armlink_rig.DriverRail(POSE)
        self.assertEqual(driver.receive(NAMES, second), "ok")
        new = rig.rail.submit(NAMES, armlink_rig.rail_message(second))
        rig.run_for(1.5)
        frames = rig.traj_frames_sent(mark)
        old_frames = convert.traj_frames(R.plan(R.accept(NAMES, armlink_rig.rail_message(first), measured=POSE,
                                                            torque_on=True, bus_fault=False).installed))
        new_frames = convert.traj_frames(R.plan(driver.installed))
        self.assertEqual(len(old_frames), 5)
        self.assertEqual([f["points"] for f in frames], [old_frames[0]["points"]] + [f["points"] for f in new_frames])
        self.assertEqual(rig.rail.stats["appends_dropped"], 4)
        self.assertEqual(old.result.code, "superseded", "a newer motion epoch: its answer is not waited for")
        self.assertEqual(new.result.code, "ok")
        self.assert_follows(rig, driver, rig.base_of(new), 0, 900_000 + 1_000_000)

    def test_long_messages_back_to_back(self):
        # More than the board's 512-point queue, twice, the second while the first still streams: the first's
        # waiting APPENDs are dropped, no frame is refused, and both give the driver's goals within one tick.
        rig = self.rig()
        first, second = wave(2000), wave(1500, phase=1.0)
        driver_a = armlink_rig.DriverRail(POSE)
        self.assertEqual(driver_a.receive(NAMES, first), "ok")
        a = self.send(rig, first)
        base_a = rig.base_of(a)
        self.assertGreater(self.assert_follows(rig, driver_a, base_a, 0, 3_000_000), 290)
        waiting = len(rig.rail._frames)
        self.assertGreater(waiting, 0, "the first message's APPENDs must still be waiting for queue_free")
        mark = len(rig.sb.host_frames)
        # the measured pose the second message is filled from does not matter: it names every joint
        driver_b = armlink_rig.DriverRail(POSE)
        self.assertEqual(driver_b.receive(NAMES, second), "ok")
        b = rig.rail.submit(NAMES, armlink_rig.rail_message(second))
        base_b = rig.base_of(b)
        self.assertEqual(rig.rail.stats["appends_dropped"], waiting)
        self.assertGreater(self.assert_follows(rig, driver_b, base_b, 0, 16_000_000), 1590)
        frames = rig.traj_frames_sent(mark)
        expected = convert.traj_frames(R.plan(driver_b.installed))
        self.assertEqual([f["points"] for f in frames], [f["points"] for f in expected])
        self.assertIsNone(rig.rail.last_end, "no frame was refused")


class RailSize(RigCase):
    def test_too_large_refused_before_sending(self):
        # A 2 000-point message passes and runs; one above IPC_MAX_PAYLOAD is refused before anything is
        # sent, and the running trajectory goes on (FX-A7).
        rig = self.rig()
        running = wave(2000)
        self.assertFalse(R.too_large(NAMES, armlink_rig.rail_message(running)))
        driver = armlink_rig.DriverRail(POSE)
        self.assertEqual(driver.receive(NAMES, running), "ok")
        base = rig.base_of(self.send(rig, running))
        self.assert_follows(rig, driver, base, 0, 1_000_000)
        huge = wave(19_000)
        self.assertGreater(R.ipc_payload_size(NAMES, armlink_rig.rail_message(huge)), G.IPC_MAX_PAYLOAD)
        mark = len(rig.sb.host_frames)
        refused = rig.rail.submit(NAMES, armlink_rig.rail_message(huge))
        self.assertTrue(refused.done)
        self.assertEqual(refused.result.code, "traj_too_large")
        rig.run_for(0.5)
        self.assertEqual([f for f in rig.traj_frames_sent(mark) if f["flags"] == 0], [], "no JUMP was sent")
        self.assert_follows(rig, driver, base, 1_000_000, 21_000_000)

    def test_the_size_is_the_ipc_requests(self):
        # appendix protocol §3.8: req u32, op u8, stops u32, flags u8, purpose u8, n_names u8, each name (u8 length + ASCII),
        # n_points u16, each point t_s f64 + n_pos u8 + n_pos × f64.
        names = ["joint1", "RL_joint"]
        points = [(0.1, [0.2, 0.3]), (0.2, [0.4])]
        expected = 4 + 1 + 4 + 1 + 1 + 1 + (1 + 6) + (1 + 8) + 2 + (8 + 1 + 16) + (8 + 1 + 8)
        self.assertEqual(R.ipc_payload_size(names, points), expected)
        per_point = 8 + 1 + 8 * 6
        fixed = 4 + 1 + 7 + sum(1 + len(n) for n in NAMES) + 2
        fits = (G.IPC_MAX_PAYLOAD - fixed) // per_point
        self.assertFalse(R.too_large(NAMES, [(0.0, [0.0] * 6)] * fits))
        self.assertTrue(R.too_large(NAMES, [(0.0, [0.0] * 6)] * (fits + 1)))
        self.assertTrue(R.too_large(["joint1"], [(0.0, [])] * 65_536), "n_points is a u16")

    def test_the_fixtures_largest_message_passes(self):
        if not os.path.isfile(FIXTURE):
            self.skipTest("spec C's rail fixture is not in this checkout (C4-0R)")
        with open(FIXTURE, encoding="utf-8") as fh:
            entries = json.load(fh)
        largest = max(entries, key=lambda e: len(e["points"]))
        self.assertEqual(len(largest["points"]), 150)
        points = [(p["time_from_start"]["sec"] + p["time_from_start"]["nanosec"] * 1e-9, p["positions"])
                  for p in largest["points"]]
        self.assertFalse(R.too_large(largest["joint_names"], points))


if __name__ == "__main__":
    unittest.main()
