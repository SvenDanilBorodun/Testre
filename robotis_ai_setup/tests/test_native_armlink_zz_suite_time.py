# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's test time (spec B, B14 acceptance 6, revision 11).

**CPU, not wall time** (the coordinator's decision, round 2): the wall clock of the same logic tests read 43.7 s
alone, 69.4 s inside the native partition and 84.6 s beside a parallel job, so a wall-time bar judged the machine's
load, not the tests. ``test_native_armlink_00_cpu_clock`` (the first arm-link module) records, per test, the CPU time
of the test process (every thread) and of the child processes it reaped; this module (``zz``: the last arm-link
module in discover's sorted order) sums them per kind:

- the LOGIC tests of every ``test_native_armlink_*`` module: at most ``LOGIC_BUDGET_CPU_S`` (160 s: the coordinator's
  bar of 2026-12-12 — about 45 s here × 3.4, main's measured CI factor; back under 90 s once ``feetech_sim``'s 1 ms
  physics loop gets faster, spec B B06);
- the classes whose name says ``RealProcess`` (a real child on a real pipe): at most ``REAL_PROCESS_BUDGET_CPU_S``,
  at least twice their expected CI value (measured here × 3.4), children's CPU included.

A run without the clock, or of fewer modules (one module alone, a ``-k`` filter), is skipped, never judged.
"""

from __future__ import annotations

import os
import re
import unittest

LOGIC_BUDGET_CPU_S = 160.0
REAL_PROCESS_BUDGET_CPU_S = 60.0
CPU_ATTR = "edubotics_armlink_cpu_s"              # test_native_armlink_00_cpu_clock.CPU_ATTR
PREFIX = "test_native_armlink_"
_TESTS = os.path.dirname(os.path.abspath(__file__))
_ME = os.path.splitext(os.path.basename(__file__))[0]
_ID = re.compile(r"(?:^|\.)(?P<module>test_native_armlink_\w+?)\.(?P<cls>\w+)\.\w+$")


def armlink_modules() -> list:
    return sorted(name[:-3] for name in os.listdir(_TESTS)
                  if name.startswith(PREFIX) and name.endswith(".py") and name[:-3] != _ME)


def split_cpu(recorded: dict, modules) -> tuple:
    """``(logic CPU s, RealProcess CPU s, modules seen)`` of the clock's ``{test id: (own s, children s)}``."""
    logic = real = 0.0
    seen = set()
    for test_id, (own, children) in recorded.items():
        match = _ID.search(test_id)
        if match is None or match.group("module") not in modules:
            continue
        seen.add(match.group("module"))
        if "RealProcess" in match.group("cls"):
            real += own + children
        else:
            logic += own + children
    return logic, real, seen


class SuiteTime(unittest.TestCase):
    def run(self, result=None):
        self._result = result                          # the run's CPU clock lives on it
        return super().run(result)

    def test_logic_and_real_process_budgets(self):
        recorded = getattr(self._result, CPU_ATTR, None)
        if recorded is None:
            self.skipTest("no CPU clock on this run (test_native_armlink_00_cpu_clock did not run first)")
        modules = [m for m in armlink_modules() if not m.endswith("_00_cpu_clock")]
        logic, real, seen = split_cpu(recorded, modules)
        missing = sorted(set(modules) - seen)
        if missing:
            self.skipTest(f"not the whole arm-link set in this run (missing {', '.join(missing[:3])}…)")
        print(f"\narm-link tests, CPU: logic {logic:.1f} s (budget {LOGIC_BUDGET_CPU_S:.0f} s), "
              f"RealProcess classes {real:.1f} s (budget {REAL_PROCESS_BUDGET_CPU_S:.0f} s)")
        self.assertLessEqual(logic, LOGIC_BUDGET_CPU_S)
        self.assertLessEqual(real, REAL_PROCESS_BUDGET_CPU_S)

    def test_the_split(self):
        recorded = {"test_native_armlink_x.Logic.test_a": (2.0, 0.0),
                    "test_native_armlink_x.IpcRealProcess.test_b": (1.0, 4.0),
                    "tests.test_native_armlink_y.Logic.test_c": (1.0, 0.5),
                    "test_native_kernel_z.Logic.test_d": (100.0, 0.0)}
        logic, real, seen = split_cpu(recorded, ["test_native_armlink_x", "test_native_armlink_y"])
        self.assertEqual((logic, real, seen), (3.5, 5.0, {"test_native_armlink_x", "test_native_armlink_y"}))


if __name__ == "__main__":
    unittest.main()
