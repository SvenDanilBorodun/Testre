# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Two processes read one clock (spec C, C5-01 acceptance 6b and 8; SPEC-B §8.4, spike S11's ``B-S11-XPROC``).

The arm link's process says when the leader was read, the engine's when a frame is due, and they are compared as they are.
Python 3.13 reads ``QueryPerformanceCounter`` for ``time.monotonic`` on Windows, which is one for the whole PC; before, it was
a counter of 15.6 ms. Neither is taken for granted: another process is asked on every machine the proof runs on."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.stack
ROUNDS = 400
CHILD = """
import json, sys, time
clock = time.get_clock_info("monotonic")
print(json.dumps([list(sys.version_info[:2]), clock.resolution, clock.implementation]), flush=True)
for _ in sys.stdin:
    print(time.monotonic_ns(), flush=True)
"""


@pytest.fixture(scope="module")
def other():
    process = subprocess.Popen([sys.executable, "-X", "utf8", "-I", "-c", CHILD], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True)
    process.says = json.loads(process.stdout.readline())
    yield process
    process.stdin.close()
    process.wait(30)
    process.stdout.close()


def test_another_process_s_reading_lies_between_two_of_ours(other):
    trips = []
    for _ in range(ROUNDS):
        before = time.monotonic_ns()
        other.stdin.write("\n")
        other.stdin.flush()
        theirs = int(other.stdout.readline())
        after = time.monotonic_ns()
        assert before <= theirs <= after, (before - theirs, after - theirs)
        trips.append(after - before)
    # a bracket of a second would prove nothing: the clock's own steps have to be far below a reading's 10 ms
    assert min(trips) < 5_000_000, f"the quickest of {ROUNDS} round trips took {min(trips) / 1e6:.1f} ms"


def test_its_steps_are_far_below_a_reading_s_period(other):
    version, resolution, implementation = other.says
    ours = time.get_clock_info("monotonic")
    assert (resolution, implementation) == (ours.resolution, ours.implementation)
    assert tuple(version) >= (3, 13) and sys.version_info >= (3, 13)
    assert resolution <= 1e-6, implementation
    readings = {time.monotonic_ns() for _ in range(20_000)}
    assert len(readings) > 1_000, "the clock stands still between its steps"


def test_every_process_that_stamps_runs_on_this_python():
    """The engine, the arm link and the capture process start from the one interpreter the product stages."""
    pinned = json.loads((REPO / "native/packaging/python.pin").read_text(encoding="utf-8"))["version"]
    assert tuple(map(int, pinned.split(".")[:2])) >= (3, 13), pinned
    stage = (REPO / "native/packaging/stage_base.ps1").read_text(encoding="utf-8")
    assert re.search(r"python\.pin", stage), "the staged interpreters are not the pinned one any more"
