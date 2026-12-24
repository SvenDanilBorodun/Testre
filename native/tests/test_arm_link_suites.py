# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's own tests (spec B, ``robotis_ai_setup/tests/test_native_armlink_*.py``) on Windows, where the students
are: the staged interpreter, a standard user, the simulated arm built there by GCC.

ci.yml's native-tests runs them on Linux. Here they run the same way, by the same script: a process per module, two at
once, one build of the board for all. A module that fails, hangs, dies or runs nothing is red. What a module skips on
Windows is in ``NOT_ON_WINDOWS`` with its reason, nothing else may be skipped, and each entry is a line of its own in the leg's
log and JUnit file."""

from __future__ import annotations

import concurrent.futures
import contextlib
import os
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
SUITE = REPO / "robotis_ai_setup" / "tests"
sys.path.insert(0, str(REPO / ".github" / "scripts"))
import unit_test_partition as partition  # noqa: E402

MODULES = [name for name in partition.all_modules(str(SUITE)) if name.startswith(partition.TIMED)]
AT_ONCE = 2                      # as in native-tests: half of the runner's four processors
ONE_MODULE_S = 900.0           # the slowest, test_native_armlink_teleop: 78 s (run 51608759306)
NOT_ON_WINDOWS = {
    "test_native_armlink_ipc.IpcRealProcess.test_a_half_frame_ends_it_with_exit_4":
        "a Windows pipe hands over whole messages, so a frame cannot stop in its middle; what a cut-off message does there is "
        "test_a_cut_off_frame_is_a_whole_message_on_windows",
    "test_native_armlink_board_transport.TransportOnAPort.test_an_opening_that_fails_so_too":
        "Windows has no termios, and pyserial's own way to open a port there raises none of its errors",
    f"{partition.JUDGE}.SuiteTime.test_logic_and_real_process_budgets":
        "the budget of CPU time is judged where it was measured, in native-tests on Linux; Windows counts no children's time",
}


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory, record_testsuite_property):
    """``{module: what became of it}``, each run once."""
    env = {**os.environ, partition.BUILDS_ENV: str(tmp_path_factory.mktemp("builds"))}
    with contextlib.chdir(SUITE.parent), concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        done = {out.name: out for out in pool.map(
            lambda name: partition.run_in_process(name, str(SUITE), ONE_MODULE_S, env), MODULES)}
    for out in done.values():
        record_testsuite_property(out.name, f"{out.report['ran']} tests, {out.wall_s:.1f} s")
    return done


@pytest.mark.windows
@pytest.mark.parametrize("module", MODULES)
def test_the_arm_link_s_own_tests(outcomes, module):
    out = outcomes[module]
    assert out.why is None, f"{out.why}\n{out.output[-6000:]}"
    assert set(out.report["skips"]) == {test for test in NOT_ON_WINDOWS if test.startswith(module + ".")}, out.report["skips"]


@pytest.mark.windows
@pytest.mark.parametrize("test", NOT_ON_WINDOWS)
def test_what_does_not_run_on_windows(outcomes, test):
    assert test in outcomes[test.split(".")[0]].report["skips"]
    pytest.skip(NOT_ON_WINDOWS[test])


@pytest.mark.depsfree
def test_the_whole_suite_is_meant():
    assert len(MODULES) >= 26 and partition.JUDGE in MODULES
    assert {test.split(".")[0] for test in NOT_ON_WINDOWS} <= set(MODULES)
