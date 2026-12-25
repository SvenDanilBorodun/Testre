# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How long a leader takes to answer on this computer, and what the recorder's bound on it costs (spec C, C5-01).

A recorded action is dated by the middle of the arm link's question and its answer, so a reading whose answer took longer than
``leader_action.LEADER_ANSWER_MAX_S`` is left out. On a PC with too much to do answers take longer. The arm link is the real process
on serial lines it opens itself (``test_arm_link_on_a_serial_line.py``), in calm and beside twice as many busy programs as there
are processors; the numbers go into the test's output for every bound one could choose. The leader is a program as well here and
has to wait for a processor too, which a servo has not: what is measured is the worst of both. A school PC's CH343 is the bench's (X12).

GitHub's Windows, four processors, 25 December 2026: 5.3 ms at worst in calm. Full, half of the answers came within 3.3 ms and one in
twenty after more than 33 ms, up to 140, with little between: 20 ms lies in the gap between the two kinds. A bound that keeps the second
kind has to be 100 ms, and dates an action wrong by up to 50."""

from __future__ import annotations

import contextlib
import json
import math
import os
import subprocess
import sys
import time

import pytest

from test_arm_link_on_a_serial_line import bench  # noqa: F401  (a fixture; first: the paths)
import bridge_rig  # noqa: F401  (the shim: leader_action imports message packages)
from edubotics_robot.arm_bridge import leader_action

pytestmark = pytest.mark.stack
SECONDS = 12.0
HOLE_S = 0.25                                    # capture_timeline.SOURCE_GAP_S
BOUNDS_S = (0.010, 0.020, 1 / 30, 0.050, 0.100, math.inf)
BUSY = f"import time\nend = time.monotonic() + {SECONDS + 20}\nwhile time.monotonic() < end: pass"


@contextlib.contextmanager
def busy_programs(count: int):
    """They end by themselves, too."""
    programs = [subprocess.Popen([sys.executable, "-I", "-S", "-c", BUSY]) for _ in range(count)]
    try:
        yield
    finally:
        for program in programs:
            program.kill()
        for program in programs:
            program.wait(30)


def left_with(readings, bound: float) -> dict:
    """What the recorder gets with this bound: the share that is left out, the longest time without a reading, and how many times
    without one cost a take."""
    whole = [r for r in readings if r.ok_mask == 0x3F]
    kept = [r for r in whole if (r.arrival_mono_ns - r.request_mono_ns) / 1e9 <= bound]
    middles = [(r.request_mono_ns + r.arrival_mono_ns) / 2e9 for r in kept]
    gaps = [b - a for a, b in zip(middles, middles[1:])]
    return {"bound ms": None if bound == math.inf else round(bound * 1000), "left out %": round(100 * (1 - len(kept) / len(readings)), 2),
            "longest gap ms": round(1000 * max(gaps, default=math.inf)), "holes": sum(gap >= HOLE_S for gap in gaps)}


@pytest.mark.parametrize("per_processor", [0, 2], ids=["calm", "full"])
def test_the_bound_itself_makes_no_hole(bench, record_property, per_processor):  # noqa: F811
    station = bench.station(leader=True)
    station.until(lambda: station.links[-1][:2] == ("ok", "ok"), "both arms")
    assert station.client.energise().ok and station.client.teleop_prepare().result.ok and station.client.teleop_on().ok
    with busy_programs(per_processor * (os.cpu_count() or 1)):
        time.sleep(1.0)
        first = len(station.leaders)
        time.sleep(SECONDS)
        readings = station.leaders[first:]
    took = sorted((r.arrival_mono_ns - r.request_mono_ns) / 1e6 for r in readings)
    said = {"readings a second": round(len(readings) / SECONDS, 1), "answer ms": {
        name: round(took[min(int(share * len(took)), len(took) - 1)], 2) for name, share in (("half", 0.5), ("99 %", 0.99), ("99.9 %", 0.999), ("worst", 1.0))},
        "bounds": [left_with(readings, bound) for bound in BOUNDS_S]}
    print(json.dumps(said))
    record_property("leader answers", json.dumps(said))
    chosen, all_of_them = left_with(readings, leader_action.LEADER_ANSWER_MAX_S), said["bounds"][-1]
    assert chosen["longest gap ms"] < HOLE_S * 1000 or all_of_them["longest gap ms"] >= HOLE_S * 1000, said
    if not per_processor:
        assert chosen["left out %"] < 1.0, said
