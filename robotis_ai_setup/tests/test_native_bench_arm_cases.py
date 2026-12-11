# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The 12 enumerated arms the bench's energise is held to (spec B, B02 acceptance 1; the module is B06's
``arm_cases.py``, shared with B08): exactly twelve, numbered 1–12, each named and described, the four verdicts
of the driver's choke point all represented — so the byte comparison in ``test_native_bench_arm.py`` can
neither shrink to a subset nor run on an unnamed arm.
"""

from __future__ import annotations

import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DEVBOARD = os.path.join(_REPO, "native", "devboard")
if _DEVBOARD not in sys.path:
    sys.path.insert(0, _DEVBOARD)

from edubotics_devboard import arm_cases  # noqa: E402


class TwelveArms(unittest.TestCase):
    def test_exactly_twelve_named_cases(self):
        self.assertEqual(len(arm_cases.CASES), 12)
        self.assertEqual([c.number for c in arm_cases.CASES], list(range(1, 13)))
        names = [c.name for c in arm_cases.CASES]
        self.assertEqual(len(set(names)), 12)
        for case in arm_cases.CASES:
            with self.subTest(case=case.number):
                self.assertRegex(case.name, r"^[a-z][a-z0-9_]+$")
                self.assertTrue(case.summary.strip())
                self.assertEqual(len(case.present), 6)
                self.assertIs(arm_cases.by_name(case.name), case)

    def test_every_verdict_of_the_choke_point_is_there(self):
        verdicts = {c.expect for c in arm_cases.CASES}
        self.assertEqual(verdicts, {"ok", "edge", "read", "wrongway"})
        self.assertEqual({c.read_stage for c in arm_cases.CASES if c.expect == "read"}, {"seed", "post"})
        self.assertTrue(any(c.torque_on and not c.bus_fault for c in arm_cases.CASES), "a redundant energise")
        self.assertTrue(any(c.torque_on and c.bus_fault for c in arm_cases.CASES), "the bus-fault latch")


if __name__ == "__main__":
    unittest.main()
