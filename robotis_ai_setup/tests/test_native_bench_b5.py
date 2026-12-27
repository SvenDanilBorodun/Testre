# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B5, the computer stalls, against the soft board (``native_bench_hat.py``)."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase, NEVER_WRITTEN, ROW  # noqa: E402

import b5_stall_smoothness as b5  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402


class B5(BenchCase):
    def run_b5(self, sb, **kw):
        verdict, doc, _said = self.bench(b5, sb, self.args(), **kw)
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"]

    def test_the_board_as_it_is_under_either_servo_planner(self):
        for planner, variant, tracker in (("vc", S.PROD, False), ("none", S.BENCH, True)):
            with self.subTest(planner=planner, tracker=tracker):
                verdict, summary = self.run_b5(self.board(fs.v1_arm(present=HOME, planner=planner), variant=variant,
                                                          tracker=tracker))
                self.assertEqual((verdict, summary["failures"]), ("pass", []))
                self.assertEqual(max(summary["cases"]["replay:500"]["p99_ratio"]), 1.0)
                self.assertGreater(max(summary["cases"]["stream:500"]["p99_ratio"]), 1.5,
                                   "why the whole run's ratio is recorded and not judged")

    BROKEN = {
        "a silent host slows the replay": ([("kernel.c", "    if (moving_state(k->state)) f = bp_exec_cycle(&k->exec, k->board_us, g);\n",
            "    static int64_t late;\n"
            "    if (moving_state(k->state)) f = bp_exec_cycle(&k->exec, k->board_us - (late += k->board_us - k->watch.last_hb_us > 150000 ?"
            " 9000 : 0), g);\n")], ["replay:500: a goal lay"]),
        "a late row runs on": ([("generator.c", "    if (age > (int64_t)span_us) age = (int64_t)span_us;\n",
                                 "    if (age > (int64_t)span_us * 9) age = (int64_t)span_us;\n")], ["the goal moved on"]),
        "a late row snaps back": ([("generator.c", "    if (age > (int64_t)span_us) age = (int64_t)span_us;\n",
                                    "    if (age > (int64_t)span_us) age = 0;\n")], ["swung back"]),
        "half a second is a lost link": ([("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                           "#define BP_T_LINK_US 450000")], ["replay:500: a latch", "stream:500: a latch"]),
        "joint 5 never gets a goal": (NEVER_WRITTEN, ["replay:0: joint 5 lags its goal", "stream:0: joint 5 lags its goal"]),
        "a row is not interpolated": ([("generator.c", ROW, "    (void)v_ff;\n    (void)age;\n    return q;")],
                                      ["stream:0: ", "goals lay beside their row"]),
        "a row runs at twice its slope": ([("generator.c", ROW, ROW.replace("v_ff * age", "v_ff * 2 * age"))],
                                          ["stream:0: ", "goals lay beside their row"]),
        "a late row leaves the servos slow": ([("kernel.c",
            "        accel = k->state == S_TELEOP ? BP_ACCELERATION_TELEOP : BP_ACCELERATION_SETPOINT;\n",
            "        static uint8_t slow;\n        if (k->inbox.has_frame && k->board_us - k->inbox.arrival_us > 90000)"
            " slow = 1;\n        accel = slow ? 4 : BP_ACCELERATION_SETPOINT;\n")], ["times the one without a stall"]),
    }

    def test_every_broken_board_fails_and_is_named(self):
        cores = self.broken_cores([fault for fault, _says in self.BROKEN.values()])
        for (name, (_fault, says)), core in zip(self.BROKEN.items(), cores):
            with self.subTest(board=name):
                with mock.patch.object(b5, "CASES", ("replay:0", "replay:500", "stream:0", "stream:500")):
                    verdict, summary = self.run_b5(self.board(core=core))
                self.assertEqual(verdict, "fail")
                for sentence in says:
                    self.assertIn(sentence, " ".join(summary["failures"]))


if __name__ == "__main__":
    unittest.main()
