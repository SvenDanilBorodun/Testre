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
