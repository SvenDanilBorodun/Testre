# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The CPU clock of the arm-link tests (spec B, B14 acceptance 6, revision 11 round 2).

Acceptance 6 judges CPU time, not wall time: the wall clock of the same tests read 43.7 s alone, 69.4 s inside the
native partition and 84.6 s beside a parallel job (verification of B14, round 2), while the CPU they use does not
depend on what else the machine runs. The clock is the partition script's (``.github/scripts/unit_test_partition.py::
install_clock``): for every test the CPU time of the test process (``time.process_time()``, every thread), of the
children it reaped (``RUSAGE_CHILDREN``) and its wall time (``time.perf_counter()``; reported and held only to a loose
ceiling), under ``result.<CPU_ATTR>[test id]``. The script puts it on every module's run itself. In a ``unittest
discover`` of a workstation this module does it, ``00`` in its name making it the first arm-link module in the sorted
order. ``test_native_armlink_zz_suite_time`` (the last one) judges the totals. Only the result object of a run is
touched; nothing global.
"""

from __future__ import annotations

import importlib.util
import os
import time
import unittest

PARTITION_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "scripts",
                                "unit_test_partition.py")
_spec = importlib.util.spec_from_file_location("unit_test_partition", PARTITION_SCRIPT)
partition = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(partition)
CPU_ATTR, install = partition.CPU_ATTR, partition.install_clock


class CpuClock(unittest.TestCase):
    def run(self, result=None):
        install(result)
        return super().run(result)

    def recorded(self, work):
        """What the clock recorded of a test that does ``work``: no less than the same two clocks measured inside it, no more than they
        did around it. That holds whatever a clock's step is. Windows counts a process's CPU time in ticks of 15.6 ms, and 50 ms of it
        were over after 47 ms of the wall's (2026-12-25)."""
        def clocks():
            return time.process_time(), time.perf_counter()
        inside = []

        class Works(unittest.TestCase):
            def test_work(self):
                begun = clocks()
                work()
                inside.extend(now - then for now, then in zip(clocks(), begun))

        result = unittest.TestResult()
        install(result)
        begun = clocks()
        Works("test_work").run(result)
        around = [now - then for now, then in zip(clocks(), begun)]
        self.assertTrue(result.wasSuccessful(), result.errors)
        ((own, children, wall),) = getattr(result, CPU_ATTR).values()
        self.assertGreaterEqual(children, 0.0)
        for name, value, least, most in zip(("CPU", "wall"), (own, wall), inside, around):
            self.assertTrue(least <= value <= most, f"the {name} time {value} is not between {least} and {most}")
        return own, wall

    def test_the_clock_records_each_test(self):
        # This test itself was started before the clock existed; the next one is the first recorded. Proven on a
        # result of its own: a test that burns CPU is recorded with it.
        def burn():
            end = time.process_time() + 0.05
            while time.process_time() < end:
                pass

        self.assertGreater(self.recorded(burn)[0], 0.0)
        # The wall time is the wall clock's, not the CPU's, and the CPU's not the wall's: a test that sleeps uses next to no CPU and
        # is recorded with its full wall time (verification of round 3: a CPU clock in the wall's place went unnoticed).
        self.recorded(lambda: time.sleep(0.1))


if __name__ == "__main__":
    unittest.main()
