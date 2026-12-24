# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Sitting 3 played whole by a simulated person (``native_bench_play.py``): power, the checklist, the stops, the motion gates, the trial
value; and the values and the decision drawn from what the real programs wrote. He is in a hurry: he types everything before it is asked, and once more after. To keep it short, B2b's ten minutes last one, X1 is
played on two of its four images and X2's fit begins at one place instead of four: ``test_native_bench_planner.py`` and
``test_native_bench_loop.py`` have them whole, the trial's own run too, which he leaves out here after its value is in the servos."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase  # noqa: E402
from native_bench_play import SEEDED, Table, seed  # noqa: E402

import b2_power  # noqa: E402
import decisions  # noqa: E402
import proposed_values as values  # noqa: E402
import x1_planner as x1  # noqa: E402
from lib import records, servo_model, trial  # noqa: E402


class PlayMotion(ArmCase):
    def test_the_third(self):
        folder = self.tmp()
        write = seed(self, folder)
        for name, acceleration in (("bench-150", 150), ("bench-0", 0)):
            write("X1", {"cases": {c: {"steady": [], "failures": []} for c in x1.CASES}, "not_run": {}}, image=name, acceleration=acceleration, trial=None)
        table = Table(self, hasty=True)          # every key too early, and twice
        table.answers["go starts it"] = lambda t, _p: "s" if "NEXT: trial-p16-run" in next(s for s in reversed(t.said) if "NEXT: " in s) else "go"
        minute = mock.patch.object(b2_power, "STRESS_S", 60.0)      # instead of ten, for the program and for the rule that reads it
        minute.start()
        self.addCleanup(minute.stop)
        with mock.patch.object(servo_model, "STARTS", servo_model.STARTS[:1]):
            self.assertEqual(table.sit(3, folder), 1)
        self.assertRegex(table.said[-1], "waits for it: trial-p16-set, trial-p16-run\\.")
        self.assertEqual([argv[1] for argv, code in table.programs if argv[0] == "trial_registers.py" and code == 0], ["set", "restore"])
        self.assertEqual(records.damaged(folder), [])
        self.assertEqual(table.watch.wrong, [], "nothing moved, came under power or fell without a word of its own before it")
        self.assertIsNone(trial.note(folder))
        self.assertEqual({s.reg[21] for s in table.bus.servos}, {32}, "the servos carry what they came with")
        found = {e["constant"]: p for e, _r, p in values.propose(records.load(folder), "V1-TEST")}
        for constant in set(found) - SEEDED:
            self.assertNotIn("does not hold what the rule reads", found[constant].why, constant)
        for constant in ("WRITE_ACCELERATION", "A_STOP_TICKS_S2", "GOAL_SPEED_CAP_STEPS", "GOAL_EDGE_MARGIN_TICKS", "EDGE_REFUSE_MARGIN_TICKS",
                         "SETTLE_MOST_S", "STILL_S", "BAR_CYCLE_US", "LOOP_LAG_S", "REST_TICKS", "SAG_FACTOR", "HEALTH_WARN_CURRENT_US",
                         "HEALTH_WARN_VOLTAGE_DV", "DTR_BAR_US", "STOP_KEY_DEBOUNCE_CYCLES", "JOINT_LIMITS_RAD", "TRACKER_STOP_AQ"):
            self.assertEqual(found[constant].word, values.KEEP, (constant, found[constant]))
        self.assertEqual(found["TRACKER_NV"].word, values.KEEP, "the tracker passes X4 once its stream is let run out")
        self.assertEqual(found["STOP_MOST_CM"].word, values.DECIDE)
        self.assertEqual(found["ACCELERATION_TELEOP"].word, values.MISSING)
        self.assertIn("no record of X8", found["ACCELERATION_TELEOP"].why)
        self.assertEqual(decisions.acceleration(records.load(folder), "V1-TEST")["proposed"]["TELEOP"], None)


if __name__ == "__main__":
    unittest.main()
