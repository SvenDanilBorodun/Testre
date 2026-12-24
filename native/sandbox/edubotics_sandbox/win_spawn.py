# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The wall around a student's program on Windows (spec C, C6-03): an AppContainer in a Job Object. The standard library only.

**The AppContainer** is another security principal than the user: no network, no file, no other process, Low integrity,
except where an access list names its package SID (``win_acl``: the sandbox's own folder; ``code_transport``: the run's
pipe). It gets no capability, whatever a program would like to do. Its name is ONE constant (``CONTAINER_NAME``) and the SID
follows from the name alone, so one entry of the per-machine installer serves every account; its profile, with the one
folder it may write, is each account's own.

**The Job Object** holds the program and all it starts: how much memory, how many processes, which share of the
processors, nothing of the user interface outside it, no way out (no breakaway is allowed), and an end for all of them
at once - when the broker says so, or when the broker is gone and Windows closes the one handle there is.

**The pipes' folder** is Windows' own, and it is there as long as a token of the container is; so the broker holds one
(``HeldFolder``).

The program is IN the job from its creation (``PROC_THREAD_ATTRIBUTE_JOB_LIST``, as Chromium starts its targets), so there
is no moment, suspended or not, in which it exists outside. It inherits its three standard handles, the breakpoint
pipe's end, and no other handle of the broker.

This module and ``edubotics_proc.spawn`` are the only two places of the native app that start a process
(``test_spawn_child.py``): a contained start needs a list of attributes ``subprocess`` cannot carry.
"""

from __future__ import annotations

import contextlib
import ctypes
import math
import os
import subprocess
import sys
import threading
import time
from typing import NamedTuple, Optional
import weakref

from edubotics_proc import jobs
from edubotics_sandbox import CONTAINER_NAME, package_sid, win_acl, win_api, win_limits
from edubotics_sandbox.todays import code_transport
from edubotics_sandbox.win_api import api, check, check_hresult

if sys.platform == "win32":
    import _winapi
    import msvcrt

_ALREADY_EXISTS = 183
ENDS_WITHIN_S = 5.0                          # a program whose job was closed

_HANDLE_LIST, _SECURITY_CAPABILITIES, _JOB_LIST = 0x20002, 0x20009, 0x2000D      # PROC_THREAD_ATTRIBUTE_…
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_NO_WINDOW = 0x08000000
_STARTF_USESTDHANDLES = 0x00000100
_FILE_SHARE_READ_WRITE = 0x3

_UI_RESTRICTIONS, _ASSOCIATE_COMPLETION_PORT, _ACCOUNTING, _EXTENDED_LIMITS, _CPU_RATE_CONTROL = 4, 7, 8, 9, 15   # JOBOBJECTINFOCLASS
_TOKEN_QUERY = 0x8
_APP_MEMORY = 2                              # PROCESS_INFORMATION_CLASS
ACTIVE_PROCESS_LIMIT = 3                     # JOB_OBJECT_MSG_…


class Container(NamedTuple):
    """The account's container: its package SID, and the one folder of the disk it may write (``…\\AC``)."""

    sid: str
    folder: str

    @property
    def local(self) -> str:
        """The account's own folder for programs, ``%LOCALAPPDATA%``, in which Windows keeps the containers'."""
        return os.path.dirname(os.path.dirname(os.path.dirname(self.folder)))


def step_back() -> None:
    """This process behind the engine, like the programs it starts: it is in no program's job, and an endless output keeps
    it as busy as the program that writes it."""
    check(api().SetPriorityClass(api().GetCurrentProcess(), win_limits.BELOW_NORMAL_PRIORITY_CLASS), "SetPriorityClass")


def open_container() -> Container:
    """The account's container, made at its first use; its folder is made anew whenever it is not there (measured: run
    51416650373). ``OSError`` where the PC allows none."""
    made = win_api.SID()
    try:
        check_hresult(api().CreateAppContainerProfile(CONTAINER_NAME, CONTAINER_NAME, CONTAINER_NAME, None, 0,
                                                      ctypes.byref(made)), "CreateAppContainerProfile")
        api().FreeSid(made)
    except OSError as error:
        if error.winerror != _ALREADY_EXISTS:
            raise
    win_acl.take_its_registry(CONTAINER_NAME, code_transport.current_user_sid())
    sid, folder = package_sid(), win_api.POINTER()
    check_hresult(api().GetAppContainerFolderPath(sid, ctypes.byref(folder)), "GetAppContainerFolderPath")
    try:
        return Container(sid, ctypes.wstring_at(folder.value))
    finally:
        api().CoTaskMemFree(folder)


class Standing(NamedTuple):
    """How a job stands, by its own counters."""

    turned_away: int                         # the processes that were one too many
    written: int                             # the bytes it wrote to anything, a pipe included


class Job:
    """The Job Object of one run, with every limit set before anything is in it."""

    def __init__(self, limits: win_limits.Limits) -> None:
        self.handle = jobs.new_job()
        self._port = None
        try:
            basic = jobs._types()[0]()
            basic.BasicLimitInformation.LimitFlags = win_limits.LIMIT_FLAGS
            basic.BasicLimitInformation.ActiveProcessLimit = limits.processes
            basic.BasicLimitInformation.PriorityClass = win_limits.BELOW_NORMAL_PRIORITY_CLASS
            basic.JobMemoryLimit = limits.memory
            self._set(_EXTENDED_LIMITS, basic)
            self._set(_UI_RESTRICTIONS, win_api.DWORD(win_limits.UI_LIMITS))
            self._set(_CPU_RATE_CONTROL, win_api.CpuRate(win_limits.CPU_HARD_CAP, limits.cpu_rate))
            self._port = check(api().CreateIoCompletionPort(jobs.INVALID_HANDLE_VALUE, None, 0, 1),
                               "CreateIoCompletionPort")
            self._set(_ASSOCIATE_COMPLETION_PORT, win_api.CompletionPort(None, self._port))
        except BaseException:
            self.close()
            raise

    def _set(self, kind: int, value) -> None:
        check(api().SetInformationJobObject(self.handle, kind, ctypes.byref(value), ctypes.sizeof(value)),
              f"SetInformationJobObject({kind})")

    def next_message(self, timeout_s: float) -> Optional[int]:
        """What Windows says about the job within ``timeout_s`` (``JOB_OBJECT_MSG_…``), or ``None``. Microsoft promises the
        delivery of none of these, so nothing is concluded from a silence: ``standing`` knows."""
        message, key, value = win_api.DWORD(), win_api.SIZE(), win_api.POINTER()
        if api().GetQueuedCompletionStatus(self._port, ctypes.byref(message), ctypes.byref(key), ctypes.byref(value),
                                           math.ceil(timeout_s * 1000)):
            return message.value
        return None

    def standing(self) -> Standing:
        counted = win_api.JobAccounting()
        check(api().QueryInformationJobObject(self.handle, _ACCOUNTING, ctypes.byref(counted), ctypes.sizeof(counted), None),
              "QueryInformationJobObject")
        return Standing(counted.TotalTerminatedProcesses, counted.IoInfo.WriteTransferCount)

    def terminate(self) -> None:
        """End every process in it."""
        jobs.terminate(self.handle)

    def close(self) -> None:
        for handle in (self.handle, self._port):
            if handle:
                api().CloseHandle(handle)
        self.handle = self._port = None


class Contained:
    """A program in the container, with what the runner's supervisor asks of a ``Popen``."""

    def __init__(self, argv: list[str], process: int, pid: int, stdout, stderr) -> None:
        self.args, self.pid, self.stdout, self.stderr = argv, pid, stdout, stderr
        self.returncode: Optional[int] = None
        self._process = process
        weakref.finalize(self, _winapi.CloseHandle, process)

    def wait(self, timeout: Optional[float] = None) -> int:
        """Its exit code as a program writes one: ``sys.exit(-1)`` is -1, which Windows keeps as 4294967295."""
        if self.returncode is None:
            milliseconds = _winapi.INFINITE if timeout is None else math.ceil(max(0.0, timeout) * 1000)
            if _winapi.WaitForSingleObject(self._process, milliseconds) == _winapi.WAIT_TIMEOUT:
                raise subprocess.TimeoutExpired(self.args, timeout)
            code = _winapi.GetExitCodeProcess(self._process)
            self.returncode = code - 2 ** 32 if code >= 2 ** 31 else code
        return self.returncode

    def shared(self) -> int:
        """The shared memory that everything in its job holds, in bytes, which the job's own limit does not count."""
        found = win_api.AppMemory()
        if not api().GetProcessInformation(self._process, _APP_MEMORY, ctypes.byref(found), ctypes.sizeof(found)):
            error = ctypes.WinError(ctypes.get_last_error(), "GetProcessInformation")
            if _winapi.WaitForSingleObject(self._process, 0) == _winapi.WAIT_TIMEOUT:
                raise error
            return 0                         # it ended between two looks
        return found.TotalCommitUsage - found.PrivateCommitUsage

    def communicate(self, timeout: float):
        """All it wrote and its end, both within ``timeout``."""
        deadline = time.monotonic() + timeout
        read: list = []
        reader = threading.Thread(target=lambda: read.append(self.stdout.read()), daemon=True, name="contained-output")
        reader.start()
        self.wait(timeout)
        reader.join(max(0.0, deadline - time.monotonic()))
        if reader.is_alive():
            raise subprocess.TimeoutExpired(self.args, timeout)
        self.stdout.close()
        return b"".join(read), None


class HeldFolder:
    """One folder for the container's pipes (``\\\\.\\pipe\\LOCAL\\``) as long as this object lives. Windows drops it with the last
    token of the container, and every pipe that was made in it is lost with it: made while the last program was still being
    cleared away, a run's pipe was found by nobody (run 51470047706). The token is that of a program that ends at once; whether
    it could read its own files does not matter, it is made before it looks."""

    def __init__(self, container: Container, program: str) -> None:
        token, job = win_api.HANDLE(), Job(win_limits.limits("python", 1))
        try:
            first = spawn([program, "-I", "-c", ""], container=container, job=job, cwd=container.folder,
                          env={"SYSTEMROOT": os.environ["SYSTEMROOT"], "LOCALAPPDATA": container.local}, stderr_to_stdout=True)
            first.stdout.close()
            check(api().OpenProcessToken(first._process, _TOKEN_QUERY, ctypes.byref(token)), "OpenProcessToken")
        finally:
            job.close()
        weakref.finalize(self, _winapi.CloseHandle, token.value)
        with contextlib.suppress(subprocess.TimeoutExpired):     # the folder it stands in is about to be moved away
            first.wait(ENDS_WITHIN_S)


def pipe_to_child():
    """A pipe for the program to read: the HANDLE it inherits, and the file this side writes."""
    theirs, ours = _winapi.CreatePipe(None, 0)
    return theirs, open(msvcrt.open_osfhandle(ours, 0), "wb", buffering=0)


def close_handle(handle: int) -> None:
    _winapi.CloseHandle(handle)


def spawn(argv: list[str], *, container: Container, job: Job, cwd: str, env: dict, inherit=(),
          stderr_to_stdout: bool = False) -> Contained:
    """Start ``argv`` in ``container`` and in ``job``. It reads an empty stdin and writes two pipes, or one. ``OSError`` with
    Windows' reason when it does not start; nothing is left of it then."""
    outputs, given = [], []                  # what this side reads; what the program inherits and this side then closes
    try:
        for _ in range(1 if stderr_to_stdout else 2):
            ours, theirs = _winapi.CreatePipe(None, 0)
            given.append(theirs)
            outputs.append(open(msvcrt.open_osfhandle(ours, os.O_RDONLY), "rb", buffering=0))
        # Opened here: the container itself may not open NUL, and a stdin that is a pipe would be one more thing to fill.
        nothing = _winapi.CreateFile("NUL", _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, _FILE_SHARE_READ_WRITE,
                                     _winapi.NULL, _winapi.OPEN_EXISTING, 0, _winapi.NULL)
        given.append(nothing)
        process, pid = _create(argv, container.sid, job.handle, cwd, env, (nothing, given[0], given[-2]), inherit)
    except BaseException:
        for stream in outputs:
            stream.close()
        raise
    finally:
        for handle in given:
            _winapi.CloseHandle(handle)
    return Contained(argv, process, pid, outputs[0], outputs[1] if len(outputs) > 1 else None)


def _create(argv, sid_text, job, cwd, env, standard, inherit) -> tuple[int, int]:
    """``CreateProcessW`` with the three attributes: the process's handle and its id."""
    handles = [*dict.fromkeys((*standard, *inherit))]
    with win_api.Sid(sid_text) as sid:
        attributes = {_SECURITY_CAPABILITIES: win_api.SecurityCapabilities(sid, None, 0, 0),
                      _HANDLE_LIST: (win_api.HANDLE * len(handles))(*handles),
                      _JOB_LIST: (win_api.HANDLE * 1)(job)}
        size = win_api.SIZE()
        api().InitializeProcThreadAttributeList(None, len(attributes), 0, ctypes.byref(size))
        block = ctypes.create_string_buffer(size.value)
        check(api().InitializeProcThreadAttributeList(block, len(attributes), 0, ctypes.byref(size)),
              "InitializeProcThreadAttributeList")
        try:
            for attribute, value in attributes.items():     # each value lives until the list is deleted
                check(api().UpdateProcThreadAttribute(block, 0, attribute, ctypes.byref(value), ctypes.sizeof(value),
                                                      None, None), f"UpdateProcThreadAttribute({attribute:#x})")
            startup = win_api.StartupInfoEx(cb=ctypes.sizeof(win_api.StartupInfoEx), dwFlags=_STARTF_USESTDHANDLES,
                                            hStdInput=standard[0], hStdOutput=standard[1], hStdError=standard[2],
                                            lpAttributeList=ctypes.addressof(block))
            started = win_api.ProcessInformation()
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
            environment = ctypes.create_unicode_buffer(environment_block(env))
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            try:
                check(api().CreateProcessW(
                    argv[0], command, None, None, True,
                    _EXTENDED_STARTUPINFO_PRESENT | _CREATE_UNICODE_ENVIRONMENT | _CREATE_NO_WINDOW,
                    environment, cwd, ctypes.byref(startup), ctypes.byref(started)), "CreateProcessW")
            finally:
                for handle in handles:
                    os.set_handle_inheritable(handle, False)
        finally:
            api().DeleteProcThreadAttributeList(block)
    _winapi.CloseHandle(started.hThread)
    return started.hProcess, started.dwProcessId


def environment_block(env: dict) -> str:
    """``NAME=value`` for each name, in Windows' order, each ended by a NUL and all of them by one more (which the buffer
    adds)."""
    for name, value in env.items():
        if not name or "=" in name or "\0" in name + value:
            raise ValueError(f"{name!r} is no environment entry")
    return "".join(f"{name}={env[name]}\0" for name in sorted(env, key=str.upper))
