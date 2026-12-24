# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The collision stop beside sound arms (spec B, B16; coordinator's decision 2026-12-24): what it must not do with nothing touched. The arms have the
weights of the V1 weight calculation, half of what the model of today expects."""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import native_collision_arms as arms  # noqa: E402
from native_bench_arms import SHAPES, hostbuild  # noqa: E402
from test_native_collision import FIT, _scratch_tree  # noqa: E402

from lib import gravity  # noqa: E402

SAMPLE = 20                      # of the 4,000 poses, every 200th: the whole of them was run once (docs/KNOWN-ISSUES.md)
RIGHT_WEIGHTS = ('GRAVITY_LINK_MASSES = _geometry["V1_LINK_MASSES"]', f"GRAVITY_LINK_MASSES = {gravity.CAD_MASSES!r}")


class SoundArms(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.poses = arms.poses()[::arms.POSES // SAMPLE]

    def test_a_model_nobody_has_fitted_stops_no_arm(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.assertEqual(arms.led_through(shape, self.poses), {"armed": False, "trips": []})

    def test_and_armed_it_would(self):
        """The finding: the same arm, the same poses, the stop armed with today's numbers. When this goes green by itself, the masses are right."""
        found = arms.led_through("plans its goals", self.poses, defines=arms.FITTED)
        self.assertTrue(found["armed"])
        self.assertTrue(found["trips"])
        self.assertEqual({joints for _pose, joints in found["trips"]}, {0b10}, "joint 2, whose weight is not there")

    def test_what_the_fit_has_to_reach(self):
        """With the right weights in the model and the stop armed as it ships: none of the seven is taken for a collision, at rest or in motion."""
        core = os.path.join(_scratch_tree(self, FIT, RIGHT_WEIGHTS), "native", "firmware", "core")
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.assertEqual(arms.led_through(shape, self.poses, core=core), {"armed": True, "trips": []})


if __name__ == "__main__":
    unittest.main()
