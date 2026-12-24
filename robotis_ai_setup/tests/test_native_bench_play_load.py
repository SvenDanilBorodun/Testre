# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Sitting 4 played whole by a simulated person (``native_bench_play.py``): the payloads, the claw's force, noise and heat, the warm
restart; and what is drawn from it. X8's half hours last a minute; X1's records are the ones ``test_native_bench_values.py`` makes."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase  # noqa: E402
from native_bench_play import SEEDED, Table, seed  # noqa: E402
from test_native_bench_values import TWO_HOURS, hold, ramps  # noqa: E402

import decisions  # noqa: E402
import proposed_values as values  # noqa: E402
import x1_planner as x1  # noqa: E402
import x8_noise_heat as x8  # noqa: E402
from lib import records  # noqa: E402

LEADERS = {"LEADER_ACCEPTED_MODELS", "LEADER_VOLTAGE_RANGE_DV", "GENERATOR_GRACE_US", "H_TELE_US", "SETPOINT_V_TICKS_S", "TRACKER_VQ", "TRACKER_AQ",
           "TRACKER_JQ"}


class PlayLoad(ArmCase):
    def test_the_fourth(self):
        folder = self.tmp()
        write = seed(self, folder, third=True)
        for image in x1.IMAGES:
            made = ramps(image)
            write("X1", made["summary"], image=f"bench-{image}", **{k: v for k, v in made["parameters"].items() if k != "image"})
        long = hold(**TWO_HOURS)            # sitting 2's: C1b's hold at HOME without a load
        write("RG-H1", long["summary"], verdict=long["verdict_by_script"], **long["parameters"])
        table = Table(self, hasty=True)          # every key too early, and twice
        minute = mock.patch.object(x8, "MINUTES", 1.0)              # instead of half an hour, for the program and for the rule that reads it
        minute.start()
        self.addCleanup(minute.stop)
        with mock.patch.object(table, "drains", lambda: [(0.0, "48,5")]):
            # at the far reach the simulated shoulder comes over the stop rule's line: he switches off, and goes on with the rest
            self.assertEqual(table.sit(4, folder), 1)
        self.assertRegex(table.said[-1], "waits for it: far-0g, far-20g, far-50g\\.")
        self.assertEqual([table.bus.torque(sid) for sid in range(1, 7)], [0] * 6)
        self.assertEqual(records.damaged(folder), [])
        docs = records.load(folder)
        self.assertEqual(table.watch.wrong, [])
        found = {e["constant"]: p for e, _r, p in values.propose(docs, "V1-TEST")}
        for constant in set(found) - SEEDED:
            self.assertNotIn("does not hold what the rule reads", found[constant].why, constant)
        self.assertEqual((found["ARM_MAX_TORQUE"].word, found["GRIPPER_MAX_TORQUE"].word), (values.KEEP, values.KEEP))
        self.assertEqual((found["ACCELERATION_TELEOP"].word, found["ACCELERATION_TELEOP"].value), (values.CHANGE, 254))
        for constant in LEADERS:
            self.assertEqual(found[constant].word, values.MISSING, "they wait for the leader")
        draft = decisions.acceleration(docs, "V1-TEST")
        self.assertEqual(draft["proposed"], {"HOLD": 50, "GLIDE": 50, "REPLAY": 50, "TELEOP": 254, "SETPOINT": 254})
        self.assertEqual(decisions.problems(dict(draft, decided=dict(draft["proposed"]), decided_by="the owner", date="2027-01-08"), docs), [])


if __name__ == "__main__":
    unittest.main()
