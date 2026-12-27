# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who gets a processor first on a PC that has more to do than it can (spec C, C4-12b; ``native-station-supervisor.md``): the arm's processes
before everybody's, and the window's browser never before anybody. ``jobs.hold_to`` against a Windows in Python that keeps Windows' own rules
for jobs, and against the real one."""

from __future__ import annotations

import ctypes
import json
from pathlib import Path
import subprocess
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "engine"), str(NATIVE / "tests" / "tools")]
import fake_dll  # noqa: E402
from edubotics_proc import jobs, spawn  # noqa: E402

REALTIME = 0x100


@pytest.mark.depsfree
def test_the_arm_comes_first_then_the_page_and_nobody_before_the_mouse():
    """The station's and the window's own places: ``test_host_window.py``, ``test_host_start.py``, ``test_spawn_child.py``."""
    from edubotics_station import supervisor

    assert supervisor.PRIORITY == {"arm link": spawn.HOLDS_THE_ARM, "robot tier": spawn.HOLDS_THE_ARM, "capture process": spawn.STUDENT_SEES}
    base = {spawn.BELOW_NORMAL: 6, spawn.NORMAL: 8, spawn.ABOVE_NORMAL: 10, spawn.HIGH: 13, REALTIME: 24}            # learn.microsoft.com, scheduling priorities
    assert base[REALTIME] > base[spawn.HOLDS_THE_ARM] > base[spawn.STUDENT_SEES] > base[spawn.NORMAL]
    assert (spawn.NORMAL, spawn.BELOW_NORMAL, spawn.ABOVE_NORMAL, spawn.HIGH) == (0x20, 0x4000, 0x8000, 0x80), "winbase.h"
    assert REALTIME not in {value for name, value in vars(spawn).items() if name.isupper() and isinstance(value, int)}


class Windows(fake_dll.FakeDll):
    """Processes and jobs by Microsoft's rules (``AssignProcessToJobObject``, „Nested Jobs“, ``JOBOBJECT_BASIC_LIMIT_INFORMATION``): a process that
    sits in a job goes only into one that is empty; what a process starts sits in all its jobs; the class of a job that names one is its processes', whatever
    they ask for."""

    def __init__(self) -> None:
        self.processes: dict = {}                # pid: {"parent", "name", "class", "jobs"}
        self.jobs: dict = {}                     # handle: the class it holds to, or 0
        self.open: dict = {}                     # handle: what it is of
        self.gone, self.denied = set(), set()
        self._entries: list = []

    def starts(self, pid: int, parent: int = 0, name: str = "browser.exe", wants: int = spawn.NORMAL, own_job: bool = False) -> None:
        sits = set(self.processes[parent]["jobs"]) if parent in self.processes else set()
        if own_job:                              # Chromium's sandbox puts its children into one
            sits.add(self._job(0))
        self.processes[pid] = {"parent": parent, "name": name, "jobs": sits, "class": wants}
        self._settle()

    def _job(self, priority: int) -> int:
        self.jobs[handle := 0x1000 + 4 * len(self.jobs)] = priority
        return handle

    def _settle(self) -> None:
        for process in self.processes.values():
            for job in process["jobs"]:
                process["class"] = self.jobs[job] or process["class"]

    def _handle(self, of) -> int:
        self.open[handle := 0x10 + 4 * len(self.open)] = of
        return handle

    def do_CreateJobObjectW(self, attributes, name):
        return self._handle(self._job(0))

    def do_SetInformationJobObject(self, handle, kind, limits, size):
        limits = ctypes.cast(limits, ctypes.POINTER(jobs._types()[0])).contents.BasicLimitInformation
        assert limits.LimitFlags == jobs.JOB_OBJECT_LIMIT_PRIORITY_CLASS, "it would end the browser with us, or worse"
        self.jobs[self.open[handle]] = limits.PriorityClass
        return 1

    def do_OpenProcess(self, access, inherits, pid):
        self.last_error = 87 if pid in self.gone else 5
        return None if pid in self.gone | self.denied or pid not in self.processes else self._handle(("process", pid))

    def do_AssignProcessToJobObject(self, job, process):
        job, sits = self.open[job], self.processes[self.open[process][1]]["jobs"]
        if sits and any(job in each["jobs"] for each in self.processes.values()):
            self.last_error = 5
            return 0
        sits.add(job)
        self._settle()
        return 1

    def do_IsProcessInJob(self, process, job, out):
        ctypes.cast(out, ctypes.POINTER(ctypes.c_int))[0] = self.open[job] in self.processes[self.open[process][1]]["jobs"]
        return 1

    def do_CreateToolhelp32Snapshot(self, what, pid):
        assert what == jobs.TH32CS_SNAPPROCESS
        self._entries = list(self.processes.items())
        return self._handle("snapshot")

    def do_Process32FirstW(self, snapshot, entry):
        if not self._entries:
            return 0
        entry = ctypes.cast(entry, ctypes.POINTER(jobs._types()[2])).contents
        assert entry.dwSize == ctypes.sizeof(entry)
        entry.th32ProcessID, (entry.th32ParentProcessID, name) = (told := self._entries.pop(0))[0], (told[1]["parent"], told[1]["name"])
        entry.szExeFile[:] = [*map(ord, name), *[0] * (260 - len(name))]
        return 1
    do_Process32NextW = do_Process32FirstW

    def do_CloseHandle(self, handle):
        assert self.open.pop(handle, None) is not None, "closed twice"
        self.open[handle] = None
        return 1

    def _nothing(self, *given):
        raise AssertionError("not asked for here")
    do_TerminateJobObject = do_OpenThread = do_ResumeThread = do_Thread32First = do_Thread32Next = _nothing


@pytest.fixture
def pc(monkeypatch) -> Windows:
    """A browser of our window as it is once there is a page: Chromium's graphics process has put itself above normal."""
    pc = Windows().install(monkeypatch)
    pc.starts(10, name="python.exe")
    pc.starts(20, 10)
    pc.starts(21, 20, wants=spawn.ABOVE_NORMAL, own_job=True)
    pc.starts(22, 20)
    pc.starts(23, 21)
    pc.starts(30, 20, name="notepad.exe", wants=spawn.ABOVE_NORMAL)
    pc.starts(31, 1)
    pc.starts(32, 10, name="msedge.exe", wants=spawn.ABOVE_NORMAL)                 # a link the student opened: their own browser, our window's child
    return pc


@pytest.mark.depsfree
def test_the_whole_browser_is_held_and_nobody_else(pc):
    assert jobs.hold_to(20, spawn.NORMAL) == ([20, 21, 22, 23], [])
    assert {pid: process["class"] for pid, process in pc.processes.items()} == {
        10: spawn.NORMAL, 20: spawn.NORMAL, 21: spawn.NORMAL, 22: spawn.NORMAL, 23: spawn.NORMAL, 30: spawn.ABOVE_NORMAL, 31: spawn.NORMAL,
        32: spawn.ABOVE_NORMAL}
    assert not any(pc.processes[pid]["jobs"] for pid in (10, 31, 32)), "nobody else is held, for good, with our page"
    pc.starts(24, 20, wants=spawn.ABOVE_NORMAL, own_job=True)            # the graphics process died, and here is the next one
    pc.starts(25, 24, wants=spawn.HIGH)
    assert pc.processes[24]["class"] == pc.processes[25]["class"] == spawn.NORMAL
    assert not [each for each in pc.open.values() if each], "a handle is left"


@pytest.mark.depsfree
def test_one_that_is_gone_or_not_ours_costs_only_itself(pc):
    pc.gone, pc.denied = {22}, {23}
    held, others = jobs.hold_to(20, spawn.NORMAL)
    assert held == [20, 21] and [each.split(":")[0] for each in others] == ["22", "23"]
    assert not [each for each in pc.open.values() if each]


@pytest.mark.depsfree
def test_a_browser_that_is_gone_is_said(pc):
    pc.gone = {20}
    with pytest.raises(OSError):
        jobs.hold_to(20, spawn.NORMAL)
    assert not [each for each in pc.open.values() if each]


# ── the real one ────────────────────────────────────────────────────────────────────────────────────────────

CHILD = """import ctypes, sys
kernel32 = ctypes.WinDLL('kernel32'); kernel32.GetCurrentProcess.restype = ctypes.c_void_p
for line in sys.stdin:
    kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), 0x8000)
    print(kernel32.GetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess())), flush=True)
"""
ROOT = """import json, os, subprocess, sys
CHILD = json.loads(sys.argv[1]); children = {}
def start(name, **how):
    children[name] = subprocess.Popen([sys.executable, '-I', '-c', CHILD], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, **how)
def ask(name):
    children[name].stdin.write('?\\n'); children[name].stdin.flush()
    return int(children[name].stdout.readline())
start('before')
from edubotics_proc import jobs
start('before, in a job'); jobs.adopt_running(children['before, in a job']._handle)
print(json.dumps({name: ask(name) for name in children}), flush=True)
sys.stdin.readline()
start('after')
print(json.dumps({name: ask(name) for name in children}), flush=True)
"""


@pytest.mark.windows
@pytest.mark.parametrize("held", [0, spawn.NORMAL, spawn.STUDENT_SEES, spawn.BELOW_NORMAL])
def test_on_windows_a_whole_program_is_held_where_we_want_it(held, record_property):
    """Each child asks for the class above normal, before and after; without ``hold_to`` each gets it, and with it the class of the job. That a
    student's account may name one above normal is Windows' to say, and is said here."""
    root = subprocess.Popen([sys.executable, "-X", "utf8", "-I", "-c", ROOT, json.dumps(CHILD)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        before = json.loads(root.stdout.readline())
        assert set(before.values()) == {spawn.ABOVE_NORMAL} and len(before) == 2, before
        if held:
            taken, others = jobs.hold_to(root.pid, held)
            record_property("held", len(taken))
            assert root.pid in taken and len(taken) >= 3 and not others, (taken, others)
        root.stdin.write("on\n")
        root.stdin.flush()
        after = json.loads(root.stdout.readline())
        assert len(after) == 3 and set(after.values()) == {held or spawn.ABOVE_NORMAL}, after
    finally:
        root.kill()
        root.wait(30)
        root.stdin.close()
        root.stdout.close()
