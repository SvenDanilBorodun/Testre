# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Named pipes with an explicit security descriptor and overlapped I/O (spec B, B05).

The run's data pipe of S1/S5 is created with ``data_pipe_sddl``: a PROTECTED DACL granting the user
everything and the package SID read and write, labelled low integrity with no-write-up
(``D:P(A;;GA;;;<user>)(A;;GRGW;;;<AC SID>)S:(ML;;NW;;;LW)`` — revision 7, seam SB2: spec C's
``DATA_PIPE_SDDL``), as the FIRST instance of its name (``FILE_FLAG_FIRST_PIPE_INSTANCE``: a name another
process created first fails), rejecting remote clients. ``control_pipe_sddl`` names the user only (spec
C's ``CONTROL_PIPE_SDDL``; S4's pipes outside any container use it).

``PipeEnd`` does every read, write and connect overlapped, so each wait has a bound and another thread
can end it (``cancel``): the semantics S4's socket adapter needs. Spike code, never the product's rules.
"""

from __future__ import annotations

import ctypes
import os
import re
import secrets
import threading

import eb_spike_sandbox

win32 = eb_spike_sandbox.load("win32")

PIPE_ACCESS_DUPLEX = 0x00000003
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
FILE_FLAG_OVERLAPPED = 0x40000000
PIPE_TYPE_BYTE = 0x0
PIPE_READMODE_BYTE = 0x0
PIPE_WAIT = 0x0
PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
PIPE_UNLIMITED_INSTANCES = 255
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
SECURITY_SQOS_PRESENT = 0x00100000
SECURITY_IDENTIFICATION = 0x00010000
SDDL_REVISION_1 = 1
SE_KERNEL_OBJECT = 6
DACL_SECURITY_INFORMATION = 0x00000004
LABEL_SECURITY_INFORMATION = 0x00000010
BUFFER_BYTES = 65536

PIPE_PREFIX = "\\\\.\\pipe\\"
LOCAL_PREFIX = PIPE_PREFIX + "LOCAL\\"


def data_pipe_sddl(user_sid, package_sid, label=True):
    """The data pipe's security descriptor (spec C's ``DATA_PIPE_SDDL``; ``label=False`` is C6-02's
    label-less comparison)."""
    for sid in (user_sid, package_sid):
        if not sid.startswith("S-1-"):
            raise ValueError(f"not a SID: {sid!r}")
    text = f"D:P(A;;GA;;;{user_sid})(A;;GRGW;;;{package_sid})"
    return text + "S:(ML;;NW;;;LW)" if label else text


def control_pipe_sddl(user_sid):
    """A pipe only this user reaches (spec C's ``CONTROL_PIPE_SDDL``)."""
    if not user_sid.startswith("S-1-"):
        raise ValueError(f"not a SID: {user_sid!r}")
    return f"D:P(A;;GA;;;{user_sid})"


def unique_name(prefix="eb-spike"):
    return f"{prefix}-{os.getpid()}-{secrets.token_hex(8)}"


def global_path(name):
    """How a process outside any container names a pipe."""
    return PIPE_PREFIX + name


_SESSIONS = re.compile(r"(?i)^sessions\\\d+\\")


def container_paths(named_object_path, name, session):
    """(the broker's path, the container's path) of a pipe in the container's named-object namespace
    (spec C, C6-02): created at ``\\\\.\\pipe\\Sessions\\<session>\\<named object path>\\<name>`` — Microsoft's
    form ``\\\\.\\pipe\\Sessions\\SessionNumber\\AppContainerNamedObjectPath\\name``: ``GetAppContainerNamedObjectPath``
    answers ``AppContainerNamedObjects\\<SID>`` and the session prefix is added unless the answer already
    carries one — and opened from inside as ``\\\\.\\pipe\\LOCAL\\<name>``. Sandbox run 48890633999 created the pipe
    without the prefix and the container's open found nothing (ERROR_FILE_NOT_FOUND)."""
    path = named_object_path.strip("\\")
    if not _SESSIONS.match(path):
        path = f"Sessions\\{int(session)}\\{path}"
    return PIPE_PREFIX + path + "\\" + name, LOCAL_PREFIX + name


def as_returned_path(named_object_path, name):
    """Run 2's create path: the named-object path as ``GetAppContainerNamedObjectPath`` answered it, with no
    session prefix (kept as an information route)."""
    return PIPE_PREFIX + named_object_path.strip("\\") + "\\" + name


def pipe_directory(path):
    """The folder part of a pipe's name, relative to ``\\\\.\\pipe\\``, lower case (pipe names are
    case-insensitive)."""
    rel = path[len(PIPE_PREFIX):] if path.lower().startswith(PIPE_PREFIX.lower()) else path
    return rel.rsplit("\\", 1)[0].lower() if "\\" in rel else ""


def local_location_verdict(create_path, local):
    """The recorded line of ``run_pipe_local_location`` (pure): where the pipe the child created as
    ``\\\\.\\pipe\\LOCAL\\<name>`` really lives (the child's own listing of ``\\\\.\\pipe\\``), and whether the
    namespace route's create path is that folder."""
    if not isinstance(local, dict):
        return "no result"
    if not local.get("created"):
        return f"not created: {local.get('error')}"
    seen = local.get("seen_as")
    if not isinstance(seen, list) or not seen:
        return f"created, not found in the pipe listing ({seen})"
    folder = pipe_directory(PIPE_PREFIX + seen[0])
    if create_path is None:
        return f"LOCAL lands in {folder or '(top level)'}; no namespace route was created"
    where = "is" if folder == pipe_directory(create_path) else "is NOT"
    return f"LOCAL lands in {folder or '(top level)'}; the namespace route's create path {where} there"


class SecurityDescriptor:
    """A self-relative security descriptor from SDDL (LocalFree'd on ``free``)."""

    def __init__(self, sddl):  # pragma: no cover - Windows only
        self.sddl = sddl
        self.ptr = win32.PVOID()
        win32.check(win32.api().ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, SDDL_REVISION_1, ctypes.byref(self.ptr), None), "ConvertStringSecurityDescriptorToSecurityDescriptorW")
        self.attributes = win32.SECURITY_ATTRIBUTES(ctypes.sizeof(win32.SECURITY_ATTRIBUTES), self.ptr, 0)

    def free(self):  # pragma: no cover - Windows only
        win32.free_local(self.ptr)
        self.ptr = None


def read_back_sddl(handle):  # pragma: no cover - Windows only
    """The DACL and label of a pipe handle as SDDL (``GetSecurityInfo``), or the error."""
    w = win32.api()
    sd = win32.PVOID()
    err = w.GetSecurityInfo(handle, SE_KERNEL_OBJECT, DACL_SECURITY_INFORMATION | LABEL_SECURITY_INFORMATION,
                            None, None, None, None, ctypes.byref(sd))
    if err:
        return f"GetSecurityInfo error {err}"
    try:
        text = ctypes.c_void_p()
        if not w.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                sd, SDDL_REVISION_1, DACL_SECURITY_INFORMATION | LABEL_SECURITY_INFORMATION, ctypes.byref(text), None):
            return f"ConvertSecurityDescriptorToStringSecurityDescriptorW error {win32.last_error()}"
        return win32.wide_string_at(text)
    finally:
        win32.free_local(sd)


class PipeClosed(Exception):
    """The pipe end was closed or shut down while an operation waited."""


class PipeTimeout(Exception):
    """An operation's bound passed (nothing was transferred)."""


class PipeEnd:
    """One end of a byte-mode pipe opened for overlapped I/O. Each operation owns its buffer, its
    OVERLAPPED and its event until the operation completed (also after a cancel), so another thread may
    ``cancel`` or ``close`` at any time."""

    def __init__(self, handle, server=False):
        self.handle = handle
        self.server = server
        self._lock = threading.Condition()
        self._inflight = 0
        self._closed = False
        self._shut = False

    # -- the one overlapped wait --------------------------------------------------------------
    def _io(self, start, timeout_s):  # pragma: no cover - Windows only
        """Run one overlapped operation. ``start(ov)`` issues it and returns (ok, error). Returns
        (bytes transferred, Win32 error or 0); raises PipeTimeout after a cancel that moved nothing."""
        w = win32.api()
        with self._lock:
            if self._closed or self._shut:
                raise PipeClosed("closed")
            self._inflight += 1
        event = w.CreateEventW(None, True, False, None)
        try:
            win32.check(event, "CreateEventW")
            ov = win32.OVERLAPPED()
            ov.hEvent = event
            ok, err = start(ov)
            if not ok and err not in (win32.ERROR_IO_PENDING, 0):
                return 0, err
            ms = win32.INFINITE if timeout_s is None else max(0, int(timeout_s * 1000))
            timed_out = w.WaitForSingleObject(event, ms) == win32.WAIT_TIMEOUT
            if timed_out:
                w.CancelIoEx(self.handle, ctypes.byref(ov))
            n = win32.DWORD(0)
            # bWait=TRUE: the buffer and the OVERLAPPED stay valid until the operation really ended.
            done = w.GetOverlappedResult(self.handle, ctypes.byref(ov), ctypes.byref(n), True)
            err = 0 if done else win32.last_error()
            if n.value:
                return n.value, err                 # what moved before a cancel still counts
            if timed_out and err in (0, win32.ERROR_OPERATION_ABORTED):
                raise PipeTimeout("timed out")
            if err == win32.ERROR_OPERATION_ABORTED and (self._closed or self._shut):
                raise PipeClosed("cancelled by close or shutdown")
            return 0, err
        finally:
            if event:
                w.CloseHandle(event)
            with self._lock:
                self._inflight -= 1
                self._lock.notify_all()

    def read_into(self, view, timeout_s):  # pragma: no cover - Windows only
        """Read up to ``len(view)`` bytes into ``view``; 0 at end of file."""
        n = len(view)
        if n == 0:
            return 0
        buf = ctypes.create_string_buffer(n)
        w = win32.api()

        def start(ov):
            ok = w.ReadFile(self.handle, buf, n, None, ctypes.byref(ov))
            return bool(ok), 0 if ok else win32.last_error()

        try:
            got, err = self._io(start, timeout_s)
        except PipeClosed:
            return 0
        if got:
            view[:got] = buf.raw[:got]
            return got
        if err in (0, win32.ERROR_BROKEN_PIPE, win32.ERROR_PIPE_NOT_CONNECTED, win32.ERROR_NO_DATA):
            return 0
        raise ctypes.WinError(err, f"ReadFile failed (Win32 error {err})")

    def write(self, data, timeout_s):  # pragma: no cover - Windows only
        """Write ``data``; returns how much the pipe took."""
        data = bytes(data)
        if not data:
            return 0
        buf = ctypes.create_string_buffer(data, len(data))
        w = win32.api()

        def start(ov):
            ok = w.WriteFile(self.handle, buf, len(data), None, ctypes.byref(ov))
            return bool(ok), 0 if ok else win32.last_error()

        try:
            sent, err = self._io(start, timeout_s)
        except PipeClosed:
            raise BrokenPipeError("the pipe end was shut down") from None
        if sent:
            return sent
        if err in (win32.ERROR_BROKEN_PIPE, win32.ERROR_NO_DATA, win32.ERROR_PIPE_NOT_CONNECTED):
            raise BrokenPipeError(f"the peer closed the pipe (Win32 error {err})")
        raise ctypes.WinError(err or win32.ERROR_NO_DATA, f"WriteFile moved nothing (Win32 error {err})")

    def wait_connected(self, timeout_s):  # pragma: no cover - Windows only
        """A server end: wait for a client (``ConnectNamedPipe``). True when one connected (a client that
        connected and already left counts: its reads then end at once)."""
        w = win32.api()

        def start(ov):
            ok = w.ConnectNamedPipe(self.handle, ctypes.byref(ov))
            if ok:
                return True, 0
            err = win32.last_error()
            if err in (win32.ERROR_PIPE_CONNECTED, win32.ERROR_NO_DATA):
                w.SetEvent(ov.hEvent)
                return True, 0
            return False, err

        try:
            _, err = self._io(start, timeout_s)
        except PipeTimeout:
            return False
        return err in (0, win32.ERROR_PIPE_CONNECTED, win32.ERROR_NO_DATA)

    def cancel(self):  # pragma: no cover - Windows only
        win32.api().CancelIoEx(self.handle, None)

    def shutdown(self):  # pragma: no cover - Windows only
        """End every waiting operation; a server end also disconnects its client (who then reads EOF)."""
        with self._lock:
            self._shut = True
        self.cancel()
        if self.server:
            win32.api().DisconnectNamedPipe(self.handle)

    def close(self, drain_s=2.0):  # pragma: no cover - Windows only
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self.cancel()
        with self._lock:
            self._lock.wait_for(lambda: self._inflight == 0, drain_s)
        win32.api().CloseHandle(self.handle)
        self.handle = None


def create_server(path, sddl, *, first=True, max_instances=PIPE_UNLIMITED_INSTANCES):  # pragma: no cover
    """A server instance of ``path`` (``\\\\.\\pipe\\…``), byte mode, overlapped, remote clients rejected."""
    w = win32.api()
    sd = SecurityDescriptor(sddl)
    try:
        mode = PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | (FILE_FLAG_FIRST_PIPE_INSTANCE if first else 0)
        pipe_mode = PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS
        handle = w.CreateNamedPipeW(path, mode, pipe_mode, max_instances, BUFFER_BYTES, BUFFER_BYTES, 0,
                                    ctypes.byref(sd.attributes))
        if handle == win32.INVALID_HANDLE_VALUE or not handle:
            err = win32.last_error()
            raise ctypes.WinError(err, f"CreateNamedPipeW failed (Win32 error {err})")
        return PipeEnd(handle, server=True)
    finally:
        sd.free()


def open_client(path, timeout_s=5.0):  # pragma: no cover - Windows only
    """The client end of ``path`` for overlapped I/O (identification-level impersonation only).
    ``FileNotFoundError`` when no instance exists; ``TimeoutError`` while every instance stays busy."""
    import time
    w = win32.api()
    deadline = time.monotonic() + (5.0 if timeout_s is None else timeout_s)
    while True:
        handle = w.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING,
                               FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, None)
        if handle and handle != win32.INVALID_HANDLE_VALUE:
            return PipeEnd(handle, server=False)
        err = win32.last_error()
        left = deadline - time.monotonic()
        if err == win32.ERROR_FILE_NOT_FOUND:
            raise FileNotFoundError(2, "no such pipe", path)
        if err == win32.ERROR_ACCESS_DENIED:
            raise PermissionError(13, "access denied", path)
        if err != win32.ERROR_PIPE_BUSY or left <= 0:
            if err == win32.ERROR_PIPE_BUSY:
                raise TimeoutError("every instance of the pipe stayed busy")
            raise ctypes.WinError(err, f"CreateFileW of a pipe failed (Win32 error {err})")
        w.WaitNamedPipeW(path, max(1, min(int(left * 1000), 1000)))


def serve_once(server, timeout_s, reply=b"ok\n", max_line=512):  # pragma: no cover - Windows only
    """S1/S5's run pipe: wait for one client, read one line, answer ``reply``. Returns
    {"connected", "line", "client_pid", "error"}."""
    out = {"connected": False, "line": None, "client_pid": None, "error": None}
    try:
        if not server.wait_connected(timeout_s):
            return out
        out["connected"] = True
        pid = win32.ULONG(0)
        if win32.api().GetNamedPipeClientProcessId(server.handle, ctypes.byref(pid)):
            out["client_pid"] = pid.value
        data = bytearray()
        view = bytearray(max_line)
        while b"\n" not in data and len(data) < max_line:
            got = server.read_into(memoryview(view), timeout_s)
            if not got:
                break
            data += view[:got]
        out["line"] = data.decode("utf-8", "replace").strip()
        server.write(reply, timeout_s)
    except (OSError, PipeTimeout) as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out
