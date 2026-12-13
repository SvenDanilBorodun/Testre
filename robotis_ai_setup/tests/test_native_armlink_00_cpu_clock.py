# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The CPU clock of the arm-link tests (spec B, B14 acceptance 6, revision 11 round 2).

Acceptance 6 judges CPU time, not wall time: the wall clock of the same tests read 43.7 s alone, 69.4 s inside the
native partition and 84.6 s beside a parallel job (verification of B14, round 2), while the CPU they use does not
depend on what else the machine runs. This module — ``00`` in its name makes it the first arm-link module in
discover's sorted order — puts a clock on THIS run's result object: for every test from here on, the CPU time of
the test process (``time.process_time()``, every thread), of the children it reaped (``RUSAGE_CHILDREN``) and its
wall time (``time.perf_counter()``; reported and held only to a loose ceiling), under ``result.<CPU_ATTR>[test id]``.
``test_native_armlink_zz_suite_time`` (the last one) judges the totals. Only the result object of this run is
touched; nothing global.
"""

from __future__ import annotations

import time
import unittest

try:
    import resource
except ImportError:                                # Windows: no RUSAGE_CHILDREN (CI runs Linux)
    resource = None

CPU_ATTR = "edubotics_armlink_cpu_s"


def children_cpu_s() -> float:
    """User + system CPU of every child process reaped so far (0 where the platform has no such count)."""
    if resource is None:
        return 0.0
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def install(result) -> None:
    """Record ``(own CPU s, children's CPU s, wall s)`` per test on ``result`` from the next test on (once per
    result)."""
    if result is None or hasattr(result, CPU_ATTR):
        return
    times = {}
    setattr(result, CPU_ATTR, times)
    own_start, own_stop = result.startTest, result.stopTest
    started = {}

    def start(test):
        started[test.id()] = (time.process_time(), children_cpu_s(), time.perf_counter())
        own_start(test)

    def stop(test):
        own_stop(test)
        begun = started.pop(test.id(), None)
        if begun is not None:
            times[test.id()] = (time.process_time() - begun[0], children_cpu_s() - begun[1],
                                time.perf_counter() - begun[2])

    result.startTest, result.stopTest = start, stop


class CpuClock(unittest.TestCase):
    def run(self, result=None):
        install(result)
        return super().run(result)

    def test_the_clock_records_each_test(self):
        # This test itself was started before the clock existed; the next one is the first recorded. Proven on a
        # result of its own: a test that burns CPU is recorded with it.
        result = unittest.TestResult()
        install(result)

        class Burn(unittest.TestCase):
            def test_burn(self):
                end = time.process_time() + 0.05
                while time.process_time() < end:
                    pass

        Burn("test_burn").run(result)
        recorded = getattr(result, CPU_ATTR)
        self.assertEqual(len(recorded), 1)
        own, children, wall = next(iter(recorded.values()))
        self.assertGreaterEqual(own, 0.05)
        self.assertGreaterEqual(children, 0.0)
        self.assertGreaterEqual(wall, 0.05, "one thread's 50 ms of CPU take at least 50 ms of wall time")

        # The wall time is the wall clock's, not the CPU's: a test that sleeps uses next to no CPU and is recorded
        # with its full wall time (verification of round 3: a CPU clock in the wall's place went unnoticed).
        class Sleep(unittest.TestCase):
            def test_sleep(self):
                time.sleep(0.1)

        result = unittest.TestResult()
        install(result)
        Sleep("test_sleep").run(result)
        _own, _children, wall = next(iter(getattr(result, CPU_ATTR).values()))
        self.assertGreaterEqual(wall, 0.1)


if __name__ == "__main__":
    unittest.main()
