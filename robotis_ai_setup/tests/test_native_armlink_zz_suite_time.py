# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's test time (spec B, B14 acceptance 6, revision 11).

The logic tests of every ``test_native_armlink_*`` module together take at most ``LOGIC_BUDGET_S`` (160 s on CI's
runner: the coordinator's decision of 2026-12-12 — 45 s here × 3.4, main's measured CI factor, ≈ 153 s; back under
90 s once ``feetech_sim``'s 1 ms physics loop gets faster, spec B B06); the classes whose name says ``RealProcess`` (a
real child process on a real pipe on the wall clock) are excluded from that budget and held to
``REAL_PROCESS_BUDGET_S`` (120 s) of their own. Both are read from the
durations ``unittest`` records for each test of this run (Python 3.12 and later) — the whole set must have run
before this module, which ``zz`` in its name makes the last of them in discover's sorted order; a run of fewer
modules (one module alone, a ``-k`` filter) is skipped, never judged.
"""

from __future__ import annotations

import os
import re
import unittest

LOGIC_BUDGET_S = 160.0
REAL_PROCESS_BUDGET_S = 120.0
PREFIX = "test_native_armlink_"
_TESTS = os.path.dirname(os.path.abspath(__file__))
_ME = os.path.splitext(os.path.basename(__file__))[0]
_ID = re.compile(r"\((?P<module>[\w.]+?)\.(?P<cls>\w+)\.\w+\)")


def armlink_modules() -> list:
    return sorted(name[:-3] for name in os.listdir(_TESTS)
                  if name.startswith(PREFIX) and name.endswith(".py") and name[:-3] != _ME)


def split_durations(collected, modules) -> tuple:
    """``(logic seconds, real-process seconds, modules seen)`` of ``unittest``'s ``(description, seconds)`` pairs."""
    logic = real = 0.0
    seen = set()
    for description, seconds in collected:
        match = _ID.search(description)
        if match is None:
            continue
        module = match.group("module").rsplit(".", 1)[-1]
        if module not in modules:
            continue
        seen.add(module)
        if "RealProcess" in match.group("cls"):
            real += seconds
        else:
            logic += seconds
    return logic, real, seen


class SuiteTime(unittest.TestCase):
    def run(self, result=None):
        self._result = result                         # the run's durations so far
        return super().run(result)

    def test_logic_and_real_process_budgets(self):
        collected = getattr(self._result, "collectedDurations", None)
        if collected is None:
            self.skipTest("this Python records no test durations (3.12 and later do)")
        modules = armlink_modules()
        logic, real, seen = split_durations(collected, modules)
        missing = sorted(set(modules) - seen)
        if missing:
            self.skipTest(f"not the whole arm-link set in this run (missing {', '.join(missing[:3])}…)")
        print(f"\narm-link tests: logic {logic:.1f} s (budget {LOGIC_BUDGET_S:.0f} s), "
              f"RealProcess classes {real:.1f} s (budget {REAL_PROCESS_BUDGET_S:.0f} s)")
        self.assertLessEqual(logic, LOGIC_BUDGET_S)
        self.assertLessEqual(real, REAL_PROCESS_BUDGET_S)

    def test_the_split(self):
        collected = [("test_a (test_native_armlink_x.Logic.test_a)", 2.0),
                     ("test_b (test_native_armlink_x.IpcRealProcess.test_b)", 5.0),
                     ("test_c (tests.test_native_armlink_y.Logic.test_c)", 1.5),
                     ("test_d (test_native_kernel_z.Logic.test_d)", 100.0),
                     ("test_e (test_native_armlink_x.Logic.test_e) (sub=1)", 0.5)]
        logic, real, seen = split_durations(collected, ["test_native_armlink_x", "test_native_armlink_y"])
        self.assertEqual((logic, real, seen), (4.0, 5.0, {"test_native_armlink_x", "test_native_armlink_y"}))


if __name__ == "__main__":
    unittest.main()
