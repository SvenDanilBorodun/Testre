# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's test time (spec B, B14 acceptance 6, revision 11).

**CPU, not wall time** (the coordinator's decision, round 2): the wall clock of the same logic tests read 43.7 s
alone, 69.4 s inside the native partition and 84.6 s beside a parallel job, so a wall-time bar judged the machine's
load, not the tests. A clock (``unit_test_partition.py::install_clock``) records, per test, the CPU time of the test
process (every thread) and of the child processes it reaped; this module sums them per kind. In CI every module runs in
a process of its own (since 2026-12-24): the partition script runs this one last and names the file with every
module's times in ``TIMES_ENV``. In one ``unittest discover`` the clock is on the run's own result
(``test_native_armlink_00_cpu_clock``, the first arm-link module) and this module is the last in the sorted order
(``zz``). The kinds:

- the LOGIC tests of every ``test_native_armlink_*`` module: at most ``LOGIC_BUDGET_CPU_S`` (160 s: the coordinator's
  bar of 2026-12-12 — about 45 s here × 3.4, main's measured CI factor; back under 90 s once ``feetech_sim``'s 1 ms
  physics loop gets faster, spec B B06);
- the classes whose name says ``RealProcess`` (a real child on a real pipe): at most ``REAL_PROCESS_BUDGET_CPU_S``,
  at least twice their expected CI value (measured here × 3.4), children's CPU included.

The WALL time of every arm-link test together is reported beside them and held only to the loose
``WALL_CEILING_S`` (round 3, verifier MINOR-3): three times the wall measured here × 3.4, so it catches a hang or a
wait that grew, never a busy machine.

**Never silently unjudged on CI** (round 3, verifier MINOR-2): a run without the clock module, without the clock's
record on its result, or without every arm-link module (one module alone, a ``-k`` filter) is skipped on a
workstation and FAILS under GitHub Actions — ``hostbuild.need_compiler``'s rule —, where native-tests runs the whole
native partition. ``ModuleOrder`` holds the clock module first and this one last in ``unittest discover``'s order, and
this one to the partition script's last stage, the arm-link modules to a stage where no two of them share a
processor core.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import tempfile
import unittest
from unittest import mock

LOGIC_BUDGET_CPU_S = 160.0
REAL_PROCESS_BUDGET_CPU_S = 60.0
WALL_CEILING_S = 900.0            # ≥ 3 × 84 s (the most measured here: beside six parallel test runs) × 3.4 = 859
CPU_ATTR = "edubotics_cpu_s"                      # unit_test_partition.CPU_ATTR
TIMES_ENV = "EDUBOTICS_TEST_TIMES"                # unit_test_partition.TIMES_ENV
PREFIX = "test_native_armlink_"
CLOCK_MODULE = PREFIX + "00_cpu_clock"
_TESTS = os.path.dirname(os.path.abspath(__file__))
_ME = os.path.splitext(os.path.basename(__file__))[0]
_ID = re.compile(r"(?:^|\.)(?P<module>test_native_armlink_\w+?)\.(?P<cls>\w+)\.\w+$")
PARTITION_SCRIPT = os.path.join(_TESTS, "..", "..", ".github", "scripts", "unit_test_partition.py")


def armlink_modules() -> list:
    return sorted(name[:-3] for name in os.listdir(_TESTS)
                  if name.startswith(PREFIX) and name.endswith(".py") and name[:-3] != _ME)


def split_times(recorded: dict, modules) -> tuple:
    """``(logic CPU s, RealProcess CPU s, wall s, modules seen)`` of the clock's ``{test id: (own s, children s,
    wall s)}``."""
    logic = real = wall = 0.0
    seen = set()
    for test_id, (own, children, elapsed) in recorded.items():
        match = _ID.search(test_id)
        if match is None or match.group("module") not in modules:
            continue
        seen.add(match.group("module"))
        wall += elapsed
        if "RealProcess" in match.group("cls"):
            real += own + children
        else:
            logic += own + children
    return logic, real, wall, seen


def recorded_times(result):
    """The clock's record: the file the partition script names (a process per module), or the run's own result."""
    path = os.environ.get(TIMES_ENV)
    if path:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return getattr(result, CPU_ATTR, None)


def not_judged(case: unittest.TestCase, reason: str) -> None:
    """The budget cannot be judged in this run: skipped on a workstation, a failure under GitHub Actions."""
    if os.environ.get("GITHUB_ACTIONS"):
        case.fail(reason)
    case.skipTest(reason)


def judge(case: unittest.TestCase, result, modules) -> tuple:
    """Hold ``result``'s clock to the budgets over the arm-link ``modules`` (the clock module among them); the totals
    ``(logic CPU s, RealProcess CPU s, wall s)``."""
    if CLOCK_MODULE not in modules:
        not_judged(case, f"{CLOCK_MODULE} is missing: nothing records the tests' time")
    recorded = recorded_times(result)
    if recorded is None:
        not_judged(case, f"no CPU clock on this run ({CLOCK_MODULE} did not run first)")
    judged = [m for m in modules if m != CLOCK_MODULE]
    logic, real, wall, seen = split_times(recorded, judged)
    missing = sorted(set(judged) - seen)
    if missing:
        not_judged(case, f"not the whole arm-link set in this run (missing {', '.join(missing[:3])}…)")
    case.assertLessEqual(logic, LOGIC_BUDGET_CPU_S)
    case.assertLessEqual(real, REAL_PROCESS_BUDGET_CPU_S)
    case.assertLessEqual(wall, WALL_CEILING_S)
    return logic, real, wall


class SuiteTime(unittest.TestCase):
    def run(self, result=None):
        self._result = result                          # the run's CPU clock lives on it
        return super().run(result)

    def test_logic_and_real_process_budgets(self):
        logic, real, wall = judge(self, self._result, armlink_modules())
        print(f"\narm-link tests, CPU: logic {logic:.1f} s (budget {LOGIC_BUDGET_CPU_S:.0f} s), "
              f"RealProcess classes {real:.1f} s (budget {REAL_PROCESS_BUDGET_CPU_S:.0f} s); "
              f"wall {wall:.1f} s (ceiling {WALL_CEILING_S:.0f} s)")

    def test_the_split(self):
        recorded = {"test_native_armlink_x.Logic.test_a": (2.0, 0.0, 3.0),
                    "test_native_armlink_x.IpcRealProcess.test_b": (1.0, 4.0, 6.0),
                    "tests.test_native_armlink_y.Logic.test_c": (1.0, 0.5, 2.0),
                    "test_native_kernel_z.Logic.test_d": (100.0, 0.0, 100.0)}
        logic, real, wall, seen = split_times(recorded, ["test_native_armlink_x", "test_native_armlink_y"])
        self.assertEqual((logic, real, wall), (3.5, 5.0, 11.0))
        self.assertEqual(seen, {"test_native_armlink_x", "test_native_armlink_y"})


class Clocked:
    """A run's result with the clock's record: every module of ``modules`` with one test of ``times``."""

    def __init__(self, modules, times=(1.0, 0.0, 2.0)):
        setattr(self, CPU_ATTR, {f"{m}.Logic.test_a": times for m in modules})


class NeverSkippedOnCi(unittest.TestCase):
    """Verifier MINOR-2: what keeps the budget from being judged is a skip on a workstation and a failure under GitHub
    Actions; a whole run is judged in both."""

    MODULES = [CLOCK_MODULE, PREFIX + "a", PREFIX + "b"]

    def verdict(self, result, modules, ci: bool) -> str:
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"} if ci else {}):
            os.environ.pop(TIMES_ENV, None)           # the results made here, not this run's own record
            if not ci:
                os.environ.pop("GITHUB_ACTIONS", None)
            try:
                judge(self, result, modules)
            except unittest.SkipTest:
                return "skip"
            except AssertionError:
                return "fail"
        return "judged"

    def test_each_gap_skips_here_and_fails_on_ci(self):
        whole = Clocked(self.MODULES[1:])
        cases = (("no clock module", whole, self.MODULES[1:]),
                 ("no clock on the result", object(), self.MODULES),
                 ("too few modules", Clocked(self.MODULES[1:2]), self.MODULES))
        for label, result, modules in cases:
            with self.subTest(label):
                self.assertEqual(self.verdict(result, modules, ci=False), "skip")
                self.assertEqual(self.verdict(result, modules, ci=True), "fail")

    def test_a_whole_run_is_judged(self):
        for ci in (False, True):
            with self.subTest(ci=ci):
                self.assertEqual(self.verdict(Clocked(self.MODULES[1:]), self.MODULES, ci), "judged")
                for times in ((LOGIC_BUDGET_CPU_S, 0.0, 1.0), (0.0, 0.0, WALL_CEILING_S)):
                    self.assertEqual(self.verdict(Clocked(self.MODULES[1:], times), self.MODULES, ci), "fail",
                                     f"over a budget: {times}")


def discover_module_order(pattern: str) -> list:
    """The test modules matching ``pattern`` in the order ``unittest discover -s tests`` runs them."""
    order = []

    def walk(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                walk(item)
            else:
                module = item.id().split(".")[0]
                if module not in order:
                    order.append(module)

    walk(unittest.TestLoader().discover(_TESTS, pattern=pattern, top_level_dir=_TESTS))
    return order


def load_partition():
    loaded = importlib.util.spec_from_file_location("unit_test_partition", PARTITION_SCRIPT)
    partition = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(partition)
    return partition


class ModuleOrder(unittest.TestCase):
    """The clock module runs first and this module last among the arm-link modules (verifier MINOR-2)."""

    def assertClockFirstBudgetLast(self, order):
        armlink = [m for m in order if m.startswith(PREFIX)]
        self.assertEqual((armlink[0], armlink[-1]), (CLOCK_MODULE, _ME), armlink)

    def test_in_the_native_partition(self):
        """A process per module: this one alone at the end with every module's times, the arm-link modules before it with
        a processor core each (two processes on one core read more CPU time for the same work), all in one part."""
        partition = load_partition()
        self.assertEqual((partition.JUDGE, partition.TIMED, partition.CPU_ATTR, partition.TIMES_ENV),
                         (_ME, PREFIX, CPU_ATTR, TIMES_ENV))
        names = partition.modules(_TESTS, "native-1")
        *_rest, (timed, at_once), (judge, alone) = partition.stages(names, 4)
        self.assertEqual((timed, at_once, judge, alone), (armlink_modules(), 2, [_ME], 1))

    def test_the_record_of_a_run_in_many_processes(self):
        modules = [CLOCK_MODULE, PREFIX + "a", PREFIX + "b"]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "times.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({f"{m}.Logic.test_a": [1.0, 0.5, 2.0] for m in modules[1:]}, fh)
            with mock.patch.dict(os.environ, {TIMES_ENV: path}):
                self.assertEqual(judge(self, object(), modules), (3.0, 0.0, 4.0))

    def test_in_discover(self):
        self.assertClockFirstBudgetLast(discover_module_order(PREFIX + "*.py"))


if __name__ == "__main__":
    unittest.main()
