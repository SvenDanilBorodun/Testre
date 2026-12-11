# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Job Objects for the sandbox spikes (spec B, B05; appendix proofs §3.3 S3).

``Job`` creates an anonymous job (or a named one, for S5's global-object attempt it is never named),
sets its limits (kill-on-close, no breakaway unless asked, die on an unhandled exception, the active
process count, the per-process and the job-wide memory, the UI restrictions, a hard CPU-rate cap),
associates a completion port and reads the job's messages (the limit notifications the broker ends a
run on, spec C C6-03 items 3 and 6). ``limit_flags`` and ``ui_flags`` are pure and held by the tests.
Spike code, never the product's rules (revision 7, seam SB2).
"""

from __future__ import annotations

import ctypes

import eb_spike_sandbox

win32 = eb_spike_sandbox.load("win32")

JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_PRIORITY_CLASS = 0x00000020
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

UI_LIMITS = {
    "handles": 0x0001,
    "readclipboard": 0x0002,
    "writeclipboard": 0x0004,
    "systemparameters": 0x0008,
    "displaysettings": 0x0010,
    "globalatoms": 0x0020,
    "desktop": 0x0040,
    "exitwindows": 0x0080,
}
UI_ALL = 0x00FF

JOB_OBJECT_CPU_RATE_CONTROL_ENABLE = 0x1
JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP = 0x4

# JOBOBJECTINFOCLASS
JobObjectBasicAccountingInformation = 1
JobObjectBasicUIRestrictions = 4
JobObjectAssociateCompletionPortInformation = 7
JobObjectExtendedLimitInformation = 9
JobObjectCpuRateControlInformation = 15

MESSAGES = {
    1: "end_of_job_time", 2: "end_of_process_time", 3: "active_process_limit", 4: "active_process_zero",
    6: "new_process", 7: "exit_process", 8: "abnormal_exit_process", 9: "process_memory_limit",
    10: "job_memory_limit", 11: "notification_limit",
}

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
NORMAL_PRIORITY_CLASS = 0x00000020
# GetPriorityClass's answers by name (S3 records the class of the spike, its tick and its load: a
# scheduled task's default priority 7 is BELOW_NORMAL, and a child of a BELOW_NORMAL process inherits it,
# which made sandbox run 48867783949's "capped" and "capped_below_normal" cases one configuration).
PRIORITY_CLASS_NAMES = {
    0x00000040: "idle",
    BELOW_NORMAL_PRIORITY_CLASS: "below_normal",
    NORMAL_PRIORITY_CLASS: "normal",
    0x00008000: "above_normal",
    0x00000080: "high",
    0x00000100: "realtime",
}


def priority_class_name(value):
    """The name of a ``GetPriorityClass`` answer; 0 (the call failed) is ``unreadable`` (pure)."""
    if not value:
        return "unreadable"
    return PRIORITY_CLASS_NAMES.get(value, f"0x{value:x}")


def priority_class_of(process_handle=None):  # pragma: no cover - Windows only
    """The priority class of a process (this one by default), by name."""
    w = win32.api()
    return priority_class_name(w.GetPriorityClass(process_handle or w.GetCurrentProcess()))


def priority_class_of_pid(pid):  # pragma: no cover - Windows only
    """The priority class of a running process of this user, by name (``unreadable`` when it cannot be
    opened for PROCESS_QUERY_LIMITED_INFORMATION)."""
    w = win32.api()
    h = w.OpenProcess(0x1000, False, int(pid))
    if not h:
        return "unreadable"
    try:
        return priority_class_name(w.GetPriorityClass(h))
    finally:
        w.CloseHandle(h)


def limit_flags(*, kill_on_close=True, breakaway_ok=False, die_on_unhandled=True, active_process=None,
                process_memory=None, job_memory=None, priority_class=None):
    """The ``LimitFlags`` of a job with these limits (pure)."""
    flags = 0
    if kill_on_close:
        flags |= JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if breakaway_ok:
        flags |= JOB_OBJECT_LIMIT_BREAKAWAY_OK
    if die_on_unhandled:
        flags |= JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
    if active_process is not None:
        flags |= JOB_OBJECT_LIMIT_ACTIVE_PROCESS
    if process_memory is not None:
        flags |= JOB_OBJECT_LIMIT_PROCESS_MEMORY
    if job_memory is not None:
        flags |= JOB_OBJECT_LIMIT_JOB_MEMORY
    if priority_class is not None:
        flags |= JOB_OBJECT_LIMIT_PRIORITY_CLASS
    return flags


def ui_flags(names):
    """The ``UIRestrictionsClass`` of the named limits (``"all"`` = every one)."""
    if names == "all":
        return UI_ALL
    out = 0
    for name in names:
        out |= UI_LIMITS[name]
    return out


def cpu_rate(percent):
    """``CpuRate`` in hundredths of a percent of ALL processors, 1..10000."""
    rate = int(round(percent * 100))
    if not 1 <= rate <= 10000:
        raise ValueError(f"a CPU rate of {percent} % is outside 0.01..100 %")
    return rate


class Job:
    """One job and its completion port. Every limit is set at construction (spike use only)."""

    def __init__(self, *, kill_on_close=True, breakaway_ok=False, die_on_unhandled=True, active_process=None,
                 process_memory=None, job_memory=None, ui=None, cpu_percent=None, priority_class=None,
                 port=True):
        w = win32.api()
        self.handle = w.CreateJobObjectW(None, None)
        win32.check(self.handle, "CreateJobObjectW")
        self.port = None
        try:
            info = win32.JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = limit_flags(
                kill_on_close=kill_on_close, breakaway_ok=breakaway_ok, die_on_unhandled=die_on_unhandled,
                active_process=active_process, process_memory=process_memory, job_memory=job_memory,
                priority_class=priority_class)
            if active_process is not None:
                info.BasicLimitInformation.ActiveProcessLimit = int(active_process)
            if priority_class is not None:
                info.BasicLimitInformation.PriorityClass = int(priority_class)
            if process_memory is not None:
                info.ProcessMemoryLimit = int(process_memory)
            if job_memory is not None:
                info.JobMemoryLimit = int(job_memory)
            win32.check(w.SetInformationJobObject(self.handle, JobObjectExtendedLimitInformation, ctypes.byref(info),
                                                  ctypes.sizeof(info)), "SetInformationJobObject(extended limits)")
            if ui is not None:
                restrictions = win32.JOBOBJECT_BASIC_UI_RESTRICTIONS(ui_flags(ui))
                win32.check(w.SetInformationJobObject(self.handle, JobObjectBasicUIRestrictions,
                                                      ctypes.byref(restrictions), ctypes.sizeof(restrictions)),
                            "SetInformationJobObject(UI restrictions)")
            if cpu_percent is not None:
                rate = win32.JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(
                    JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP, cpu_rate(cpu_percent))
                win32.check(w.SetInformationJobObject(self.handle, JobObjectCpuRateControlInformation,
                                                      ctypes.byref(rate), ctypes.sizeof(rate)),
                            "SetInformationJobObject(CPU rate)")
            if port:
                self.port = w.CreateIoCompletionPort(win32.INVALID_HANDLE_VALUE, None, 0, 1)
                win32.check(self.port, "CreateIoCompletionPort")
                assoc = win32.JOBOBJECT_ASSOCIATE_COMPLETION_PORT(None, self.port)
                win32.check(w.SetInformationJobObject(self.handle, JobObjectAssociateCompletionPortInformation,
                                                      ctypes.byref(assoc), ctypes.sizeof(assoc)),
                            "SetInformationJobObject(completion port)")
        except BaseException:
            self.close()                      # a job whose limits did not all hold is not kept
            raise

    def assign(self, process_handle):  # pragma: no cover - Windows only
        win32.check(win32.api().AssignProcessToJobObject(self.handle, process_handle), "AssignProcessToJobObject")

    def terminate(self, code=1):  # pragma: no cover - Windows only
        return bool(win32.api().TerminateJobObject(self.handle, code))

    def messages(self, wait_s=0.0, limit=256):  # pragma: no cover - Windows only
        """Every message queued on the port (the first waits up to ``wait_s``): [(name, pid)]."""
        out = []
        if self.port is None:
            return out
        w = win32.api()
        timeout = int(wait_s * 1000)
        while len(out) < limit:
            msg, key, ov = win32.DWORD(0), win32.ULONG_PTR(0), win32.PVOID()
            if not w.GetQueuedCompletionStatus(self.port, ctypes.byref(msg), ctypes.byref(key), ctypes.byref(ov),
                                               timeout):
                break
            out.append((MESSAGES.get(msg.value, f"msg_{msg.value}"), ov.value or 0))
            timeout = 0
        return out

    def accounting(self):  # pragma: no cover - Windows only
        info = win32.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
        win32.check(win32.api().QueryInformationJobObject(self.handle, JobObjectBasicAccountingInformation,
                                                          ctypes.byref(info), ctypes.sizeof(info), None),
                    "QueryInformationJobObject(accounting)")
        return {"cpu_s": (info.TotalUserTime + info.TotalKernelTime) / 1e7, "active": info.ActiveProcesses,
                "total": info.TotalProcesses, "terminated": info.TotalTerminatedProcesses}

    def close(self):
        w = win32.api()
        for name in ("handle", "port"):
            h = getattr(self, name, None)
            if h:
                w.CloseHandle(h)
                setattr(self, name, None)


def in_a_job(process_handle=None):  # pragma: no cover - Windows only
    """Whether a process (this one by default) is in any job."""
    w = win32.api()
    result = win32.BOOL(0)
    win32.check(w.IsProcessInJob(process_handle or w.GetCurrentProcess(), None, ctypes.byref(result)),
                "IsProcessInJob")
    return bool(result.value)
