# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``edubotics_proc/win_timing.py`` (spec C, C4-04; main file S11): what it sets is what Windows then reports.

On the Windows leg a fresh child applies the settings and reads them back: ``GetProcessInformation
(ProcessPowerThrottling)`` answers both control bits with the state 0 (explicit HighQoS, timer requests honoured),
and the current timer resolution is at most 1 ms. It also measures how long ``Event.wait(0.001)`` takes before and
after, which is reported (JUnit property and a workflow notice), never judged: the bar is spec B's S11 result.
Elsewhere ``apply`` and ``read_back`` do nothing and say why.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path.insert(0, str(ENGINE))
from edubotics_proc import win_timing  # noqa: E402

CHILD_TIMEOUT_S = 120   # the child measured under 1 s on a workstation
CHILD = """
import json, statistics, sys, threading, time
sys.path.insert(0, sys.argv[1])
from edubotics_proc import win_timing

def waited_ms():
    event = threading.Event()
    samples = []
    for _ in range(40):
        start = time.perf_counter()
        event.wait(0.001)
        samples.append((time.perf_counter() - start) * 1000.0)
    return round(statistics.median(samples), 3)

before = {"state": win_timing.read_back(), "wait_1ms_median_ms": waited_ms()}
applied = win_timing.apply()
after = {"state": win_timing.read_back(), "wait_1ms_median_ms": waited_ms()}
print(json.dumps({"before": before, "applied": applied, "after": after}))
"""


@pytest.mark.depsfree
def test_elsewhere_nothing_is_set(monkeypatch):
    monkeypatch.setattr(win_timing.sys, "platform", "linux")
    assert win_timing.apply() == {"applied": False, "reason": "not Windows (linux)"}
    assert win_timing.read_back() == {"read": False, "reason": "not Windows (linux)"}


class _FakeWindows:
    """Stands in for kernel32, winmm and ntdll: records the calls, answers like Windows."""

    def __init__(self, ctypes):
        self.ctypes = ctypes
        self.calls = []
        self.state = None

    def __call__(self, name, use_last_error=False):
        fake = self

        class Library:
            def __getattr__(self, function):
                def call(*args):
                    fake.calls.append((name, function, args))
                    if function == "GetCurrentProcess":
                        return 0xFFFF
                    if function == "SetProcessInformation":
                        state = fake.ctypes.POINTER(fake.ctypes.c_uint32 * 3)
                        fake.state = fake.ctypes.cast(args[2], state).contents[:]
                        return 1
                    if function == "GetProcessInformation":
                        target = fake.ctypes.cast(args[2], fake.ctypes.POINTER(fake.ctypes.c_uint32 * 3)).contents
                        target[1], target[2] = fake.state[1], fake.state[2]
                        return 1
                    if function == "NtQueryTimerResolution":
                        for pointer, value in zip(args, (156250, 5000, 10000)):
                            fake.ctypes.cast(pointer, fake.ctypes.POINTER(fake.ctypes.c_uint32)).contents.value = value
                    return 0
                return call
        return Library()


@pytest.mark.depsfree
def test_the_calls_are_microsofts(monkeypatch):
    """Windows simulated on any platform: timeBeginPeriod(1), then SetProcessInformation(process,
    ProcessPowerThrottling = 4, {Version 1, ControlMask 0x5, StateMask 0}, 12); read_back reads both."""
    import ctypes
    fake = _FakeWindows(ctypes)
    monkeypatch.setattr(win_timing.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", fake, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 0, raising=False)
    assert win_timing.apply() == {"applied": True, "timer_period_ms": 1, "control_mask": 0x5, "state_mask": 0}
    assert ("winmm", "timeBeginPeriod", (1,)) in fake.calls
    process_set = next(args for name, function, args in fake.calls if function == "SetProcessInformation")
    assert process_set[1] == 4 and process_set[3] == 12 and fake.state == [1, 0x5, 0]
    assert win_timing.read_back() == {"read": True, "control_mask": 0x5, "state_mask": 0,
                                      "timer_resolution_100ns": 10000, "coarsest_100ns": 156250, "finest_100ns": 5000}


@pytest.mark.windows
def test_windows_reports_what_was_set(record_property, capsys):
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", CHILD, str(ENGINE)], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    record_property("win_timing", json.dumps(out))
    with capsys.disabled():
        before, after = out["before"]["wait_1ms_median_ms"], out["after"]["wait_1ms_median_ms"]
        print(f"\n::notice title=win_timing (Windows)::Event.wait(0.001) median {before} ms before, {after} ms "
              f"after; timer resolution "
              f"{out['after']['state']['timer_resolution_100ns'] / 10000} ms")
    assert out["applied"] == {"applied": True, "timer_period_ms": 1, "control_mask": 0x5, "state_mask": 0}
    state = out["after"]["state"]
    assert state["control_mask"] == 0x5 and state["state_mask"] == 0
    assert state["timer_resolution_100ns"] <= 10000, state
