# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``tools/pc_looks.py``: who had the processors in a moment that is over (spec C, C4-12b)."""

from __future__ import annotations

from pathlib import Path
import os
import struct
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import pc_looks  # noqa: E402


@pytest.mark.stack
def test_who_was_busy_is_known_afterwards():
    looks = pc_looks.Looks()
    began = time.monotonic()
    busy = subprocess.Popen([sys.executable, "-c", "import time\nuntil = time.monotonic() + 3\nwhile time.monotonic() < until: pass"])
    busy.wait(60)
    ended = time.monotonic()
    time.sleep(3)
    looks.close()
    said = looks.during(began, ended)
    assert "processors at work" in said[0]
    assert any(f" {busy.pid}" in line for line in said[1:]), said
    assert not any(f" {busy.pid}" in line for line in looks.during(ended + 2, ended + 3)), "it was gone by then"
    assert looks.during(began - 1000, began - 900) == ["nobody looked"]


def _row(number: int, name: bytes, name_at: int, last: bool, user: int, kernel: int, faults: int, read: int, written: int) -> bytes:
    """One of Windows' rows, by its header (``SYSTEM_PROCESS_INFORMATION``, 64 bits), with a thread's 80 bytes behind it."""
    row = bytearray(256 + 80)
    struct.pack_into("<II", row, 0, 0 if last else len(row), 1)
    struct.pack_into("<I", row, 16, faults)
    struct.pack_into("<qqq", row, 32, 133_000_000_000_000_000 + number, user, kernel)
    struct.pack_into("<HHxxxxQ", row, 56, len(name), len(name) + 2, name_at)
    struct.pack_into("<Q", row, 80, number)
    struct.pack_into("<qq", row, 232, read, written)
    return bytes(row)


@pytest.mark.depsfree
def test_windows_rows_are_read_where_windows_puts_them():
    name, address = "Würfel.exe".encode("utf-16-le"), 0x7FF0_0000_0000
    rows = _row(0, b"", 0, False, 0, 90_000_000, 0, 0, 0) + _row(4711, name, address + 2 * 336, True, 10_000_000, 5_000_000, 7, 1 << 21, 1 << 20)
    assert pc_looks.processes_in(rows + name, address) == {
        (0, 133_000_000_000_000_000): pc_looks.Spent("nobody", 9.0, 0, 0, 0),
        (4711, 133_000_000_000_004_711): pc_looks.Spent("Würfel.exe", 1.5, 7, 1 << 21, 1 << 20)}


@pytest.mark.windows
def test_the_one_call_says_what_psutil_says(tmp_path):
    import psutil

    (tmp_path / "much").write_bytes(b"x" * (3 << 20))
    until = time.monotonic() + 0.5
    while time.monotonic() < until:
        pass
    ours = {who[0]: each for who, each in pc_looks.spent().items()}
    me, times = psutil.Process(), psutil.Process().cpu_times()
    assert ours[os.getpid()].name == me.name()
    assert ours[os.getpid()].processor_s == pytest.approx(times.user + times.system, abs=0.3) and ours[os.getpid()].processor_s > 0.4
    assert ours[os.getpid()].written == pytest.approx(me.io_counters().write_bytes, abs=1 << 20) and ours[os.getpid()].written >= 3 << 20
    assert len(set(ours) ^ set(psutil.pids())) < 20


@pytest.mark.windows
def test_a_look_costs_next_to_nothing(record_property):
    took = []
    for _ in range(40):
        began = time.perf_counter()
        pc_looks.spent()
        took.append(time.perf_counter() - began)
    record_property("a_look_ms", f"median {1000 * sorted(took)[20]:.1f}, longest {1000 * max(took):.1f}")
    assert sorted(took)[20] < pc_looks.EVERY_S * pc_looks.SHARE
