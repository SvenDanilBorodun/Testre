# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The judge of the long run (``edubotics_devboard.long_run``): what counts as growth over a day, and what does not. The run
itself takes hours and is started by hand."""

from __future__ import annotations

import os
import random
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO, "native", "devboard"))

from edubotics_devboard import long_run  # noqa: E402

KB, HANDLES = long_run.TOLERANCE["memory_kb"], long_run.TOLERANCE["handles"]


class Growth(unittest.TestCase):
    def setUp(self):
        self.random = random.Random(7)

    def noisy(self, rounds, per_round=0.0, noise=0.0, level=20_000.0):
        return [level + per_round * n + self.random.uniform(-noise, noise) for n in range(rounds)]

    def test_a_slow_leak_under_its_noise_is_growth(self):
        """60 KB a round, less than what one round differs from the next: 120 rounds are half an hour."""
        self.assertTrue(long_run.growth(self.noisy(120, 60.0, 300.0), KB)[0])

    def test_noise_a_step_and_the_warm_up_are_none(self):
        warm = [5_000.0 + 1_000 * n for n in range(20)] + self.noisy(100, 0.0, 300.0, 25_000.0)
        step = self.noisy(60, 0.0, 50.0) + self.noisy(60, 0.0, 50.0, 20_600.0)
        spike = self.noisy(120, 0.0, 50.0)
        spike[70] = 90_000.0
        for name, values in (("noise", self.noisy(120, 0.0, 2_000.0)), ("warm-up", warm), ("a small step", step),
                             ("a spike", spike), ("shrinking", self.noisy(120, -60.0, 300.0))):
            with self.subTest(name):
                self.assertFalse(long_run.growth(values, KB)[0], long_run.growth(values, KB))

    def test_a_handle_now_and_then_is_growth(self):
        self.assertTrue(long_run.growth([14 + n // 30 for n in range(120)], HANDLES)[0], "one in 30 rounds")
        self.assertFalse(long_run.growth([14 + (n % 7 == 0) for n in range(120)], HANDLES)[0], "one more now and then")

    def test_too_few_rounds_say_nothing(self):
        self.assertEqual(long_run.growth([1.0], KB), (False, 0.0, 0.0))
        self.assertEqual(long_run.growth([], KB), (False, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
