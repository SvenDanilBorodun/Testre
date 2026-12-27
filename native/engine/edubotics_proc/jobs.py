# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The kill-on-close Job Object: a parent's children end with it (spec C, C4-05; Appendix 4 B1.3). Windows only;
the standard library only (ctypes).

Each parent holds ONE job for all its children (``job()``, created at first use and never closed: Windows closes
it when the process ends, however it ends, and then ends every process in it - a crash or „Task beenden" of the
station or the robot tier ends their children at once, as a SIGKILL does today). The host holds none for the
station (C4-12), which must outlive a killed host long enough to finalize a recording. The job also sets
``JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION``, as libuv's does: a child that crashes ends at once instead of
waiting, invisible and holding its pipes, on Windows Error Reporting's dialog.

A child joins the job before it runs one instruction, so nothing it starts can escape: ``spawn_child`` creates it
suspended, ``adopt_suspended(process, pid)`` assigns it to the job through the process handle ``CreateProcess``
returned (``Popen._handle``, libuv's ``hProcess``: never a handle opened again by the id) and then resumes it - the
order libuv's ``uv_spawn`` uses (``src/win/process.c``: ``CREATE_SUSPENDED``, ``AssignProcessToJobObject``,
``ResumeThread``). ``subprocess`` closes the new thread's handle, so the process's threads are found again through
the documented Tool Help snapshot and each is resumed (a thread something else started in it runs already:
resuming it changes nothing). Any failure raises; ``spawn_child`` then kills the child through the same handle,
waits for it and closes its pipes, so none is left suspended.

``hold_to(pid, priority)`` is for the one tree of processes nobody here starts: the window's browser. Its jobs end nobody.
"""

from __future__ import annotations

import threading

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9        # JOBOBJECTINFOCLASS::JobObjectExtendedLimitInformation
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x0400
JOB_OBJECT_LIMIT_PRIORITY_CLASS = 0x0020
PROCESS_SET_QUOTA, PROCESS_TERMINATE, PROCESS_QUERY_LIMITED_INFORMATION = 0x0100, 0x0001, 0x1000
THREAD_SUSPEND_RESUME = 0x0002
TH32CS_SNAPTHREAD, TH32CS_SNAPPROCESS = 0x00000004, 0x00000002
INVALID_HANDLE_VALUE = -1

_lock = threading.Lock()
_job = None


def _types():
    """The structures, with Windows' widths (DWORD 32 bits, SIZE_T and ULONG_PTR pointer-wide): also right where a
    C long has 64 bits, so the layout is checked off Windows too."""
    import ctypes

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount", "ReadTransferCount",
            "WriteTransferCount", "OtherTransferCount")]

    class BasicLimitInformation(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32),
                    ("SchedulingClass", ctypes.c_uint32)]

    class ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BasicLimitInformation), ("IoInfo", IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class ThreadEntry32(ctypes.Structure):
        _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32), ("th32ThreadID", ctypes.c_uint32),
                    ("th32OwnerProcessID", ctypes.c_uint32), ("tpBasePri", ctypes.c_int32),
                    ("tpDeltaPri", ctypes.c_int32), ("dwFlags", ctypes.c_uint32)]

    class ProcessEntry32(ctypes.Structure):
        _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32), ("th32ProcessID", ctypes.c_uint32),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_uint32), ("cntThreads", ctypes.c_uint32),
                    ("th32ParentProcessID", ctypes.c_uint32), ("pcPriClassBase", ctypes.c_int32), ("dwFlags", ctypes.c_uint32),
                    ("szExeFile", ctypes.c_uint16 * 260)]
    return ExtendedLimitInformation, ThreadEntry32, ProcessEntry32


def _kernel32():
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = ctypes.c_void_p
    for name, argtypes, restype in (
            ("CreateJobObjectW", (ctypes.c_void_p, ctypes.c_wchar_p), handle),
            ("SetInformationJobObject", (handle, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32), ctypes.c_int),
            ("AssignProcessToJobObject", (handle, handle), ctypes.c_int),
            ("TerminateJobObject", (handle, ctypes.c_uint32), ctypes.c_int),
            ("OpenThread", (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32), handle),
            ("ResumeThread", (handle,), ctypes.c_uint32),
            ("CloseHandle", (handle,), ctypes.c_int),
            ("OpenProcess", (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32), handle),
            ("IsProcessInJob", (handle, handle, ctypes.c_void_p), ctypes.c_int),
            ("CreateToolhelp32Snapshot", (ctypes.c_uint32, ctypes.c_uint32), handle),
            ("Process32FirstW", (handle, ctypes.c_void_p), ctypes.c_int),
            ("Process32NextW", (handle, ctypes.c_void_p), ctypes.c_int),
            ("Thread32First", (handle, ctypes.c_void_p), ctypes.c_int),
            ("Thread32Next", (handle, ctypes.c_void_p), ctypes.c_int)):
        function = getattr(kernel32, name)
        function.argtypes, function.restype = argtypes, restype
    return kernel32


def _check(ok, what: str):
    import ctypes

    if not ok:
        raise ctypes.WinError(ctypes.get_last_error(), f"{what} failed")
    return ok


def new_job(flags: int = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION,
            priority: int = 0) -> int:
    """A kill-on-close job of its own; ``close`` it, or the end of this process does. ``flags``, ``priority``: ``hold_to``'s."""
    import ctypes

    kernel32 = _kernel32()
    handle = _check(kernel32.CreateJobObjectW(None, None), "CreateJobObjectW")
    limits = _types()[0]()
    limits.BasicLimitInformation.LimitFlags, limits.BasicLimitInformation.PriorityClass = flags, priority
    if not kernel32.SetInformationJobObject(handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                            ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.WinError(ctypes.get_last_error(), "SetInformationJobObject failed")
        kernel32.CloseHandle(handle)
        raise error
    return handle


def job() -> int:
    """This process's kill-on-close job (created at the first call, never closed)."""
    global _job
    with _lock:
        if _job is None:
            _job = new_job()
        return _job


def _resume_threads(kernel32, pid: int) -> None:
    """Resume every thread of the suspended process ``pid`` (at least one)."""
    import ctypes

    entry_type = _types()[1]
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    if snapshot in (None, ctypes.c_void_p(INVALID_HANDLE_VALUE).value):
        raise ctypes.WinError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    threads = []
    try:
        entry = entry_type()
        entry.dwSize = ctypes.sizeof(entry)
        more = kernel32.Thread32First(snapshot, ctypes.byref(entry))
        while more:
            if entry.th32OwnerProcessID == pid:
                threads.append(entry.th32ThreadID)
            more = kernel32.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    if not threads:
        raise OSError(f"the suspended process {pid} has no thread")
    for thread_id in threads:
        thread = _check(kernel32.OpenThread(THREAD_SUSPEND_RESUME, 0, thread_id), "OpenThread")
        try:
            if kernel32.ResumeThread(thread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error(), "ResumeThread failed")
        finally:
            kernel32.CloseHandle(thread)


def adopt_suspended(process: int, pid: int, into=None) -> None:
    """Put the suspended process (``process``: the handle ``CreateProcess`` returned for it, ``pid``: its id) into
    this process's job (or the job ``into``), then let it run. Any failure raises, and the caller ends the child
    (``spawn_child``)."""
    kernel32 = _kernel32()
    _check(kernel32.AssignProcessToJobObject(job() if into is None else into, process), "AssignProcessToJobObject")
    _resume_threads(kernel32, pid)


def adopt_running(process: int) -> None:
    """Put a process that already runs into this process's job (the server package's Hugging Face worker, which
    ``multiprocessing`` starts). What it started before this call stays outside; it starts nothing that early."""
    _check(_kernel32().AssignProcessToJobObject(job(), process), "AssignProcessToJobObject")


def _processes(kernel32) -> list:
    """Every process there is: ``(its id, its parent's, its program's name)``."""
    import ctypes

    entry_type = _types()[2]
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot in (None, ctypes.c_void_p(INVALID_HANDLE_VALUE).value):
        raise ctypes.WinError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    found = []
    try:
        entry = entry_type()
        entry.dwSize = ctypes.sizeof(entry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found.append((entry.th32ProcessID, entry.th32ParentProcessID, bytes(entry.szExeFile).decode("utf-16-le").split("\0")[0]))
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return found


def hold_to(pid: int, priority: int) -> tuple:
    """Hold the process ``pid``, which runs already, and every one of its program below it to the class ``priority``: those that are there
    and whatever they start from now on. Answers ``(the held ones, why the others are not)``; the first alone may raise.

    A job's class is the one that stays: nobody in the job can change its own, and Chromium's graphics process puts itself above normal
    the moment it runs. The first job takes ``pid``, and with it everything it starts later. What it had started before gets a job of its
    own each: one that sits in a job already (Chromium's sandbox) goes only into one that is empty. Nothing is kept: a job lives on as long as
    somebody is in it, and these end nobody."""
    import ctypes

    kernel32, held, others = _kernel32(), [], []

    def hold(which: int, unless=None):
        process = _check(kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, 0, which), "OpenProcess")
        try:
            inside = ctypes.c_int()
            if unless is not None and _check(kernel32.IsProcessInJob(process, unless, ctypes.byref(inside)), "IsProcessInJob") and inside.value:
                return None
            job_handle = new_job(JOB_OBJECT_LIMIT_PRIORITY_CLASS, priority)
            try:
                _check(kernel32.AssignProcessToJobObject(job_handle, process), "AssignProcessToJobObject")
            except BaseException:
                kernel32.CloseHandle(job_handle)
                raise
            return job_handle
        finally:
            kernel32.CloseHandle(process)
    first = hold(pid)
    try:
        held.append(pid)
        there = _processes(kernel32)
        program = next((name for each, _, name in there if each == pid), "")
        family = {pid}
        while more := {each for each, parent, name in there if parent in family and name == program and each not in family}:
            family |= more
        for each in sorted(family - {pid}):
            try:
                job_handle = hold(each, unless=first)
            except OSError as error:                     # gone by now, or not ours to hold: the browser runs on
                others.append(f"{each}: {error}")
                continue
            held.append(each)
            if job_handle is not None:
                kernel32.CloseHandle(job_handle)
    finally:
        kernel32.CloseHandle(first)
    return held, others


def terminate(job_handle: int) -> None:
    """End every process of a job ``new_job`` made (``TerminateJobObject``)."""
    _check(_kernel32().TerminateJobObject(job_handle, 1), "TerminateJobObject")


def close(job_handle: int) -> None:
    """Close a job ``new_job`` made; Windows ends every process still in it."""
    _kernel32().CloseHandle(job_handle)
