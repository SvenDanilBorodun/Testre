# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who gets a processor first on a PC that has more to do than it can (spec C, C4-12b; ``native-station-supervisor.md``): what holds the arm,
then what the student sees and presses, then every other program. That the lessons' own processes stand so, and what it is worth:
``test_phase4_full_pc.py``."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "engine")]
from edubotics_proc import spawn  # noqa: E402

REALTIME = 0x100
BASE = {spawn.BELOW_NORMAL: 6, spawn.NORMAL: 8, spawn.ABOVE_NORMAL: 10, spawn.HIGH: 13, REALTIME: 24}    # learn.microsoft.com, scheduling priorities


@pytest.mark.depsfree
def test_the_arm_comes_first_then_the_page_and_nobody_before_the_mouse():
    from edubotics_station import supervisor

    assert supervisor.PRIORITY == {"arm link": spawn.HOLDS_THE_ARM, "robot tier": spawn.HOLDS_THE_ARM, "capture process": spawn.STUDENT_SEES}
    assert (spawn.NORMAL, spawn.BELOW_NORMAL, spawn.ABOVE_NORMAL, spawn.HIGH) == (0x20, 0x4000, 0x8000, 0x80), "winbase.h"
    assert BASE[REALTIME] > BASE[spawn.HOLDS_THE_ARM] > BASE[spawn.STUDENT_SEES] > BASE[spawn.NORMAL]
    assert REALTIME not in {value for name, value in vars(spawn).items() if name.isupper() and isinstance(value, int)}


WANTS = """import ctypes, sys
kernel32 = ctypes.WinDLL('kernel32'); kernel32.GetCurrentProcess.restype = ctypes.c_void_p
me = ctypes.c_void_p(kernel32.GetCurrentProcess())
for wanted in map(int, sys.argv[1:]): kernel32.SetPriorityClass(me, wanted); print(kernel32.GetPriorityClass(me), flush=True)
"""
WINDOW = """import json, subprocess, sys
from edubotics_proc import jobs, spawn
wants, holds = sys.argv[1], sys.argv[2] == 'holds'
if holds: jobs.this_process_goes(spawn.STUDENT_SEES)
def says(child): return [int(line) for line in child.communicate(timeout=60)[0].split()]
browser = subprocess.Popen([sys.executable, '-I', '-c', wants, str(spawn.NORMAL), str(spawn.ABOVE_NORMAL), str(spawn.HIGH)], stdout=subprocess.PIPE)
station = spawn.spawn_child(spawn.python_argv('-c', wants, str(spawn.HIGH)), kill_on_close=False, priority=spawn.STUDENT_SEES)
print(json.dumps([says(browser), says(station)]))
"""


@pytest.mark.windows
@pytest.mark.parametrize("holds", [False, True])
def test_on_windows_what_the_window_starts_stays_where_it_is_put(holds):
    """The browser asks for three classes, one after the other, and gets each only without the job. Whoever has a place of its own is outside: the
    station's children go above it. That a student's account may name a class above normal is Windows' to say, and is said here."""
    ran = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", f"import sys; sys.path.insert(0, {str(NATIVE / 'engine')!r})\n" + WINDOW, WANTS,
                          "holds" if holds else "-"], capture_output=True, text=True, timeout=120)
    assert ran.returncode == 0, ran.stderr
    browser, station = json.loads(ran.stdout)
    assert browser == ([spawn.STUDENT_SEES] * 3 if holds else [spawn.NORMAL, spawn.ABOVE_NORMAL, spawn.HIGH])
    assert station == [spawn.HIGH]
