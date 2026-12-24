# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Sittings 3 and 4 played whole by a simulated person, on the records of the first two, and the values and decisions drawn from
what the real programs wrote. The records of sitting 1 and 2 are the few that these steps rest on (``seed``): their own play is
``test_native_bench_play.py``. To keep it short, X8's half hours last a minute and B2b's ten minutes one, X1 is played on two of its four
images, and X2's fit begins at one place instead of four: ``test_native_bench_planner.py`` and
``test_native_bench_loop.py`` have them whole."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase  # noqa: E402
from native_bench_play import Table, VERSIONS  # noqa: E402

import b2_power  # noqa: E402
import decisions  # noqa: E402
import proposed_values as values  # noqa: E402
import sitting  # noqa: E402
import x1_planner as x1  # noqa: E402
import x8_noise_heat as x8  # noqa: E402
from lib import record, records, servo_model, trial  # noqa: E402

LEADERS = {"LEADER_ACCEPTED_MODELS", "LEADER_VOLTAGE_RANGE_DV", "GENERATOR_GRACE_US", "H_TELE_US", "SETPOINT_V_TICKS_S", "TRACKER_VQ", "TRACKER_AQ",
           "TRACKER_JQ"}


class PlayMotion(ArmCase):
    def seed(self, folder):
        """The first two sittings' records, as far as a later step or its B9 rests on them."""
        args = self.args(records_dir=folder)
        self.dump(args, model=777)

        def write(gate, summary, verdict="pass", image=None, **parameters):
            record.write_record(gate, sitting.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None,
                                parameters=dict(parameters, **({} if image is None else {"image": VERSIONS[image]})), summary=summary, proposed_bar={},
                                verdict=verdict, records_dir=folder)
        write("C0", {"arm_g": 940.0, "falls_and_payloads": True})
        for gate in ("VR1", "VR3", "PULL-IN", "B1"):
            write(gate, {})
        write("VR4", {"stopped_by": None}, "no_bar")
        write("HIL", {"cases": {c: {"failures": []} for c in sitting.LIMP_ITEMS}, "not_run": {}}, image="prod")
        for name, acceleration in (("bench-150", 150), ("bench-0", 0)):
            write("X1", {"cases": {c: {"steady": [], "failures": []} for c in x1.CASES}, "not_run": {}}, image=name, acceleration=acceleration, trial=None)
        write("RG-H1", {"held_s": 7200.0, "whole": {}}, part="both", hold_s=7200.0, payload_g=0.0, pose={"name": "home", "arm_rad": [0.0]})

    def test_the_last_two(self):
        folder = self.tmp()
        self.seed(folder)
        table = Table(self)
        with mock.patch.object(x8, "MINUTES", 1.0), mock.patch.object(table, "drains", lambda: [(0.0, "48,5")]), \
                mock.patch.object(servo_model, "STARTS", servo_model.STARTS[:1]), \
                mock.patch.object(b2_power, "STRESS_S", 60.0):
            self.assertEqual(table.sit(3, folder), 0, "".join(table.said)[-1500:])
            # at the far reach the simulated shoulder comes over the stop rule's line: he switches off, and goes on with the rest
            self.assertEqual(table.sit(4, folder), 1)
            self.assertRegex(table.said[-1], "waits for it: far-0g, far-20g, far-50g\\.")
        self.assertEqual(records.damaged(folder), [])
        self.assertIsNone(trial.note(folder))
        self.assertEqual({s.reg[21] for s in table.bus.servos}, {32}, "the servos carry what they came with")
        found = {e["constant"]: p for e, _r, p in values.propose(records.load(folder), "V1-TEST")}
        for constant, proposal in found.items():
            with self.subTest(constant=constant):
                self.assertNotIn("does not hold what the rule reads", proposal.why)
        for constant, word in (("ACCELERATION_TELEOP", values.CHANGE), ("WRITE_ACCELERATION", values.KEEP), ("A_STOP_TICKS_S2", values.KEEP),
                               ("GOAL_SPEED_CAP_STEPS", values.KEEP), ("GOAL_EDGE_MARGIN_TICKS", values.KEEP), ("SETTLE_MOST_S", values.KEEP),
                               ("STILL_S", values.KEEP), ("BAR_CYCLE_US", values.KEEP), ("LOOP_LAG_S", values.KEEP), ("REST_TICKS", values.KEEP),
                               ("GRIPPER_MAX_TORQUE", values.KEEP), ("HEALTH_WARN_CURRENT_US", values.KEEP), ("HEALTH_WARN_VOLTAGE_DV", values.KEEP),
                               ("DTR_BAR_US", values.KEEP), ("STOP_KEY_DEBOUNCE_CYCLES", values.KEEP), ("JOINT_LIMITS_RAD", values.KEEP)):
            self.assertEqual(found[constant].word, word, (constant, found[constant]))
        for constant in LEADERS:
            self.assertEqual(found[constant].word, values.OPEN, "they wait for the leader")
        draft = decisions.acceleration(records.load(folder), "V1-TEST")
        self.assertEqual(draft["proposed"], {"HOLD": 50, "GLIDE": 50, "REPLAY": 50, "TELEOP": 254, "SETPOINT": 254})
        self.assertEqual(decisions.problems(dict(draft, decided=dict(draft["proposed"]), decided_by="the owner", date="2027-01-08"),
                                            records.load(folder)), [])


if __name__ == "__main__":
    unittest.main()
