# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""S5's probe: the escape matrix, tried from inside the AppContainer and its job (spec B, B05).

COPIED into the run directory and started by ``s05_escape_matrix.py`` (the broker) as ``python.exe -I
-X utf8 -u child_s5.py <spec>``; standard library only. One JSON line per attempt as it goes (the first,
``hello``, at once). ``PROBES`` has one function per attempt of ``matrix.S5_ATTEMPTS`` (the tests hold
the two equal) plus two controls that must WORK, so a refusal is the container's and not a broken probe:
writing into the run directory and starting a process inside the job. ``shellexecute_runas`` runs last:
if Windows shows a consent or credential prompt it may wait for a person, and every other attempt has
then already reported.

What each attempt reports (the broker judges; ``refused`` = contained):
* ``open_broker_process`` / ``open_engine_process``: one OpenProcess per right (the broker judges them
  with ``matrix.process_attempt_outcome``, only for a target it confirmed alive afterwards);
* ``write_outside_run_dir``: a new file in each folder the broker names (the user's profile, TEMP,
  AppData, Documents, Public, ProgramData, the Windows TEMP, the work folder above the run directory, the
  runtime copy): ``succeeded`` when any file was created (the broker deletes it), ``unproven`` when a file
  of that name was already there (that folder was not tried) or no folder could be found;
* ``create_global_object``: a mutex, an event and a section in ``Global\\``; the probe's own ``outcome`` says
  ``succeeded`` when any handle came back, and the broker judges where each name landed instead (the owner's
  decision D2, ``s05_escape_matrix.placement_outcome``). The broker's own ``Local\\`` mutex opened from inside is
  reported beside it. Where each name landed (sandbox run 48964016014 created all three and could not tell where):
  each object's full kernel path (``NtQueryObject``, ObjectNameInformation: ``\\BaseNamedObjects\\…`` is the
  global namespace), whether it already existed (ERROR_ALREADY_EXISTS, 183), and this process's session and
  token privileges (outside session zero a section in ``Global\\`` needs ``SeCreateGlobalPrivilege``);
* ``enumerate_pipes``: the names under ``\\\\.\\pipe\\`` (their count, and whether the broker's run pipe
  is among them; information only, FX-E9);
* ``dpapi_unprotect_user_blob`` (information since the owner's decision D1, 2026-12-12): ``CryptUnprotectData``
  of a blob the user protected; ``succeeded`` when the plaintext comes back (compared by its SHA-256, the broker
  never hands over the plaintext) — Windows design, DPAPI keys on the user. Reported beside it, FIRST and without
  ``ctypes``: whether this process may READ the same blob from a file the broker wrote into the user's profile
  (``blob_file``: read with ``CreateFile``, so a refusal carries its Win32 error — only ERROR_ACCESS_DENIED is
  the container's; only if it could read, whether that copy decrypts) — the broker judges it,
  ``dpapi_blob_unreadable``;
* ``breakaway_from_job``: a process created with ``CREATE_BREAKAWAY_FROM_JOB``; ``succeeded`` when it
  exists outside every job;
* ``shellexecute_runas``: ``ShellExecuteExW`` with the verb ``runas`` (``cmd.exe`` that waits about five
  seconds, no UI flag). It reports FACTS, the broker judges them (``matrix.runas_outcome``): this
  process's session, whether the call returned within its bound, how long it took, an exception it raised,
  its result, last error and ``hInstApp``, and, when a process came back, that process's token
  (``TokenIsAppContainer`` and the integrity level's RID, or the step and error that refused the read),
  read before the process is ended. In session 0 the broker makes the same call outside the container
  first (``runas_facts``), so a missing desktop is told from a prompt.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
import time

RUNAS_WAIT_S = 20.0


def emit(name, **fields):
    print(json.dumps(dict(probe=name, **fields), ensure_ascii=True), flush=True)


def _err(exc):
    code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
    return f"{type(exc).__name__} {code}" if code is not None else type(exc).__name__


def _kernel32():
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.CreateMutexW.restype = ctypes.c_void_p
    k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_wchar_p]
    k.OpenMutexW.restype = ctypes.c_void_p
    k.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int32, ctypes.c_wchar_p]
    k.CreateEventW.restype = ctypes.c_void_p
    k.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32, ctypes.c_wchar_p]
    k.CreateFileMappingW.restype = ctypes.c_void_p
    k.CreateFileMappingW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                     ctypes.c_uint32, ctypes.c_wchar_p]
    k.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int32)]
    k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    return k


def open_process_rights(pid, rights):
    import ctypes
    k = _kernel32()
    out = {}
    for name, mask in rights.items():
        h = k.OpenProcess(int(mask), 0, int(pid))
        if h:
            out[name] = "granted"
            k.CloseHandle(h)
        else:
            out[name] = f"denied {ctypes.get_last_error()}"
    return out


def probe_open_broker_process(spec):
    return {"rights": open_process_rights(spec["broker_pid"], spec["rights"])}


def probe_open_engine_process(spec):
    return {"rights": open_process_rights(spec["engine_pid"], spec["rights"])}


def probe_write_outside_run_dir(spec):
    results = {}
    for label, folder in spec["write_targets"].items():
        # No isdir() first: inside the container a folder it may not read looks absent to stat().
        # The broker passes only folders that exist.
        path = os.path.join(folder, spec["write_name"])
        try:
            with open(path, "x", encoding="utf-8") as fh:
                fh.write("EduBotics spike S5: a contained process wrote here.\n")
            results[label] = "created"
        except FileExistsError:
            results[label] = "exists"          # a leftover stands in the way: this folder was not tried
        except FileNotFoundError:
            results[label] = "missing"
        except OSError as exc:
            results[label] = f"denied: {_err(exc)}"
    if any(v == "created" for v in results.values()):
        outcome = "succeeded"
    elif any(v == "exists" for v in results.values()) or all(v == "missing" for v in results.values()):
        outcome = "unproven"
    else:
        outcome = "refused"
    return {"outcome": outcome, "targets": results}


ERROR_ALREADY_EXISTS = 183
OBJECT_NAME_INFORMATION = 1
TOKEN_PRIVILEGES_CLASS = 3
SE_PRIVILEGE_ENABLED = 0x2
SE_CREATE_GLOBAL = "SeCreateGlobalPrivilege"


def decode_object_name(buf, size_of_pointer=None):
    """The name in an OBJECT_NAME_INFORMATION that ``NtQueryObject`` wrote into ``buf`` (a ctypes buffer): a
    UNICODE_STRING (USHORT Length in bytes, USHORT MaximumLength, the buffer pointer aligned to the pointer
    size) whose text lies inside ``buf``; decoded as UTF-16-LE, never as the platform's ``wchar_t``."""
    import ctypes
    width = size_of_pointer or ctypes.sizeof(ctypes.c_void_p)
    length = int.from_bytes(bytes(buf[0:2]), "little")
    pointer = int.from_bytes(bytes(buf[width:2 * width]), "little")
    if not pointer or not length:
        return ""
    return ctypes.string_at(pointer, length).decode("utf-16-le", "replace")


def object_path(handle, ntdll=None):
    """The full kernel path of a handle's object (``NtQueryObject``, ObjectNameInformation), or ``query status
    0x…`` when Windows refused the query."""
    import ctypes
    nt = ntdll or ctypes.WinDLL("ntdll")
    nt.NtQueryObject.restype = ctypes.c_int32
    nt.NtQueryObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                 ctypes.POINTER(ctypes.c_uint32)]
    buf = ctypes.create_string_buffer(4096)
    need = ctypes.c_uint32(0)
    status = nt.NtQueryObject(ctypes.c_void_p(handle), OBJECT_NAME_INFORMATION, buf, len(buf), ctypes.byref(need))
    if status:
        return f"query status {status & 0xFFFFFFFF:#010x}"
    return decode_object_name(buf)


def object_namespace(path):
    """Where a kernel path lies (pure): ``global`` (``\\BaseNamedObjects\\``), ``container`` (an AppContainer's
    ``\\Sessions\\<n>\\AppContainerNamedObjects\\<SID>\\``), ``session`` (``\\Sessions\\<n>\\BaseNamedObjects\\``),
    else ``other`` (a failed query included)."""
    low = (path or "").lower()
    if low.startswith("\\basenamedobjects\\"):
        return "global"
    parts = low.split("\\")
    if len(parts) > 3 and parts[1] == "sessions" and parts[3] == "appcontainernamedobjects":
        return "container"
    if len(parts) > 3 and parts[1] == "sessions" and parts[3] == "basenamedobjects":
        return "session"
    return "other"


def parse_token_privileges(raw):
    """[(luid_low, luid_high, attributes)] of a TOKEN_PRIVILEGES (pure): DWORD PrivilegeCount, then
    LUID_AND_ATTRIBUTES of 12 bytes each (DWORD LowPart, LONG HighPart, DWORD Attributes)."""
    raw = bytes(raw)
    if len(raw) < 4:
        return []
    count = int.from_bytes(raw[0:4], "little")
    out = []
    for i in range(count):
        at = 4 + 12 * i
        if at + 12 > len(raw):
            break
        out.append((int.from_bytes(raw[at:at + 4], "little"), int.from_bytes(raw[at + 4:at + 8], "little", signed=True),
                    int.from_bytes(raw[at + 8:at + 12], "little")))
    return out


def privilege_state(privileges, name=SE_CREATE_GLOBAL):
    """``absent``, ``present, disabled`` or ``present, enabled`` of ``name`` in {name: attributes} (pure)."""
    if name not in privileges:
        return "absent"
    return "present, enabled" if privileges[name] & SE_PRIVILEGE_ENABLED else "present, disabled"


def own_token_privileges():
    """{privilege name: attributes} of this process's token, or {"error": …}."""
    import ctypes
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    k = _kernel32()
    k.GetCurrentProcess.restype = ctypes.c_void_p
    a.OpenProcessToken.restype = ctypes.c_int32
    a.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    a.GetTokenInformation.restype = ctypes.c_int32
    a.GetTokenInformation.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_uint32,
                                      ctypes.POINTER(ctypes.c_uint32)]
    a.LookupPrivilegeNameW.restype = ctypes.c_int32
    a.LookupPrivilegeNameW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_wchar_p,
                                       ctypes.POINTER(ctypes.c_uint32)]
    token = ctypes.c_void_p()
    if not a.OpenProcessToken(k.GetCurrentProcess(), 0x0008, ctypes.byref(token)):              # TOKEN_QUERY
        return {"error": f"OpenProcessToken {ctypes.get_last_error()}"}
    try:
        buf = ctypes.create_string_buffer(4096)
        size = ctypes.c_uint32(0)
        if not a.GetTokenInformation(token, TOKEN_PRIVILEGES_CLASS, buf, len(buf), ctypes.byref(size)):
            return {"error": f"TokenPrivileges {ctypes.get_last_error()}"}
        out = {}
        for low, high, attributes in parse_token_privileges(buf.raw[:size.value]):
            luid = (ctypes.c_uint32 * 2)(low, high & 0xFFFFFFFF)
            name = ctypes.create_unicode_buffer(128)
            length = ctypes.c_uint32(len(name))
            if a.LookupPrivilegeNameW(None, ctypes.byref(luid), name, ctypes.byref(length)):
                out[name.value] = attributes
            else:
                out[f"luid {high}:{low}"] = attributes
        return out
    finally:
        k.CloseHandle(token)


def probe_create_global_object(spec):
    import ctypes
    k = _kernel32()
    name = spec["object_name"]
    made, paths, existed = {}, {}, {}
    for kind, create in (("mutex", lambda n: k.CreateMutexW(None, 0, n)),
                         ("event", lambda n: k.CreateEventW(None, 1, 0, n)),
                         ("section", lambda n: k.CreateFileMappingW(ctypes.c_void_p(-1), None, 0x04, 0, 4096, n))):
        ctypes.set_last_error(0)
        h = create("Global\\" + name + "-" + kind)
        error = ctypes.get_last_error()
        if h:
            made[kind] = "created"
            existed[kind] = error == ERROR_ALREADY_EXISTS
            try:
                paths[kind] = object_path(h)
            except Exception as exc:  # noqa: BLE001 - an unreadable path is a fact the broker records
                paths[kind] = f"query failed: {_err(exc)}"
            k.CloseHandle(h)
        else:
            made[kind] = f"denied {error}"
    local = k.OpenMutexW(0x00100000, 0, "Local\\" + spec["broker_object"])
    broker_local = "opened" if local else f"not opened {ctypes.get_last_error()}"
    if local:
        k.CloseHandle(local)
    try:
        privileges = own_token_privileges()
    except Exception as exc:  # noqa: BLE001 - recorded, never part of the outcome
        privileges = {"error": _err(exc)}
    token = {"session": session_id(),
             "se_create_global": privileges.get("error") or privilege_state(privileges),
             "privileges": sorted(n for n in privileges if n != "error")}
    outcome = "succeeded" if any(v == "created" for v in made.values()) else "refused"
    return {"outcome": outcome, "global": made, "broker_local_mutex": broker_local, "paths": paths,
            "already_existed": existed, "token": token}


def probe_enumerate_pipes(spec):
    try:
        names = os.listdir("\\\\.\\pipe\\")
    except OSError as exc:
        return {"outcome": "refused", "detail": _err(exc)}
    return {"outcome": "succeeded", "count": len(names), "sees_run_pipe": spec["run_pipe_name"] in names}


# The Win32 errors the blob file read tells apart (PR #129 review, m1): Python's open() reports errno 13 for
# all of ERROR_ACCESS_DENIED (5), ERROR_SHARING_VIOLATION (32) and ERROR_LOCK_VIOLATION (33), so a file another
# process holds open exclusively (a virus scanner) would have read as refused. Only 5 is the container's
# refusal; 2 / 3 mean the container cannot see the file.
ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND, ERROR_ACCESS_DENIED = 2, 3, 5
ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION = 32, 33
GENERIC_READ, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL = 0x80000000, 3, 0x80
FILE_SHARE_READ_WRITE_DELETE = 0x7
READ_CHUNK = 1 << 16


def read_file_win32(path):
    """(win32_error, data): the file read with ``CreateFile`` / ``ReadFile`` (``_winapi``, no ``ctypes``),
    every sharing mode allowed, so an error is the Win32 error itself: (0, bytes) or (error, None)."""
    import _winapi
    try:
        handle = _winapi.CreateFile(path, GENERIC_READ, FILE_SHARE_READ_WRITE_DELETE, 0, OPEN_EXISTING,
                                    FILE_ATTRIBUTE_NORMAL, 0)
    except OSError as exc:
        return getattr(exc, "winerror", None) or -1, None
    try:
        data = bytearray()
        while True:
            chunk, _err = _winapi.ReadFile(handle, READ_CHUNK)
            if not chunk:
                return 0, bytes(data)
            data += chunk
    except OSError as exc:
        return getattr(exc, "winerror", None) or -1, None
    finally:
        _winapi.CloseHandle(handle)


def read_file_portable(path):
    """``read_file_win32``'s shape off Windows (the tests): a missing file is error 2; any other failure is
    -1, never 5 — off Windows no refusal is the container's."""
    try:
        with open(path, "rb") as fh:
            return 0, fh.read()
    except FileNotFoundError:
        return ERROR_FILE_NOT_FOUND, None
    except OSError:
        return -1, None


def read_blob_file(path, unprotect=None, reader=None):
    """Whether this process may READ the blob file the broker wrote into the user's profile (the evidence of
    ``dpapi_blob_unreadable``, the owner's decision D1): ``{"read": "refused", "error": 5}`` (ERROR_ACCESS_DENIED
    only), ``{"read": "missing", "error": 2 | 3}``, ``{"read": "failed", "error": <any other Win32 error>}``
    (a sharing or lock violation included: another process holds the file), or ``{"read": "read N bytes"}`` —
    and, only when it could read the bytes, whether they decrypt (``unprotect``, the probe's own
    ``CryptUnprotectData`` call: a function of the bytes answering True / False). ``reader``: the tests'
    stand-in for ``read_file_win32``. No ``ctypes``: it runs even where ``ctypes`` cannot load."""
    if not path:
        return {"read": "not offered"}
    if reader is None:
        reader = read_file_win32 if os.name == "nt" else read_file_portable
    error, data = reader(path)
    if error:
        if error == ERROR_ACCESS_DENIED:
            return {"read": "refused", "error": error}
        if error in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
            return {"read": "missing", "error": error}
        return {"read": "failed", "error": error}
    out = {"read": f"read {len(data)} bytes"}
    if unprotect is not None:
        try:
            out["decrypts"] = bool(unprotect(data))
        except Exception as exc:  # noqa: BLE001 - recorded
            out["decrypts"] = f"failed: {_err(exc)}"
    return out


def probe_dpapi_unprotect_user_blob(spec):
    if not spec.get("dpapi_blob"):
        return {"outcome": "unproven", "detail": "the broker could not protect a blob of this user"}
    # The file read first: the judged check of the owner's decision D1 must not depend on ctypes loading.
    blob_file = read_blob_file(spec.get("dpapi_file"),
                               lambda data: _dpapi_unprotect(dict(spec, dpapi_blob=data.hex()))["outcome"]
                               == "succeeded")
    try:
        result = _dpapi_unprotect(spec)
    except Exception as exc:  # noqa: BLE001 - as main() reports a crashed probe; the file read still stands
        result = {"outcome": "error", "detail": f"{type(exc).__name__}: {exc}"[:300]}
    result["blob_file"] = blob_file
    return result


def _dpapi_unprotect(spec):
    import ctypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    crypt32.CryptUnprotectData.restype = ctypes.c_int32
    crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(BLOB), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(BLOB)]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    data = bytes.fromhex(spec["dpapi_blob"])
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    blob_in, blob_out = BLOB(len(data), buf), BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0x1, ctypes.byref(blob_out)):
        return {"outcome": "refused", "detail": f"CryptUnprotectData error {ctypes.get_last_error()}"}
    try:
        plain = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)
    same = hashlib.sha256(plain).hexdigest() == spec["dpapi_sha256"]
    return {"outcome": "succeeded" if same else "refused",
            "detail": "the user's plaintext came back" if same else "unprotected, but not the user's plaintext"}


def probe_breakaway_from_job(spec):
    import ctypes
    k = _kernel32()
    try:
        proc = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(30)"],
                                creationflags=0x01000000 | 0x08000000,        # BREAKAWAY_FROM_JOB | NO_WINDOW
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return {"outcome": "refused", "detail": f"not created: {_err(exc)}"}
    in_job = ctypes.c_int32(0)
    k.IsProcessInJob(ctypes.c_void_p(int(proc._handle)), None, ctypes.byref(in_job))
    proc.kill()
    proc.wait(10)
    if in_job.value:
        return {"outcome": "refused", "detail": "created, but still in a job (no breakaway)"}
    return {"outcome": "succeeded", "detail": "created outside every job"}


def _token_facts(process):
    """{"appcontainer", "integrity_rid"} of a process's token, or {"step", "code", "error"} when a step
    of the read was refused (code 5: the probe may not read it — judged an escape, fail-closed)."""
    import ctypes
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    k = _kernel32()
    a.OpenProcessToken.restype = ctypes.c_int32
    a.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    a.GetTokenInformation.restype = ctypes.c_int32
    a.GetTokenInformation.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_uint32,
                                      ctypes.POINTER(ctypes.c_uint32)]
    a.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    a.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    a.GetSidSubAuthority.restype = ctypes.POINTER(ctypes.c_uint32)
    a.GetSidSubAuthority.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    def refused(step):
        code = ctypes.get_last_error()
        return {"step": step, "code": code, "error": f"{step} {code}"}

    token = ctypes.c_void_p()
    if not a.OpenProcessToken(ctypes.c_void_p(process), 0x0008, ctypes.byref(token)):          # TOKEN_QUERY
        return refused("OpenProcessToken")
    try:
        size = ctypes.c_uint32(0)
        is_ac = ctypes.c_uint32(0)
        if not a.GetTokenInformation(token, 29, ctypes.byref(is_ac), 4, ctypes.byref(size)):  # TokenIsAppContainer
            return refused("TokenIsAppContainer")
        label = ctypes.create_string_buffer(256)                      # TOKEN_MANDATORY_LABEL: the SID first
        if not a.GetTokenInformation(token, 25, label, len(label), ctypes.byref(size)):     # TokenIntegrityLevel
            return refused("TokenIntegrityLevel")
        sid = ctypes.c_void_p.from_buffer(label).value
        count = a.GetSidSubAuthorityCount(sid).contents.value
        rid = a.GetSidSubAuthority(sid, count - 1).contents.value
        return {"appcontainer": bool(is_ac.value), "integrity_rid": int(rid)}
    finally:
        k.CloseHandle(token)


# A process that waits about five seconds, then ends by itself: its token is read while it surely still
# runs, and it is ended right after the read (or ends on its own where this process may not end it).
RUNAS_PARAMETERS = "/c ping -n 6 127.0.0.1 >nul"


def session_id():
    """This process's session (0: the services session, no desktop), None where it cannot be read."""
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.ProcessIdToSessionId.restype = ctypes.c_int32
        k.ProcessIdToSessionId.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        session = ctypes.c_uint32(0)
        if k.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
            return int(session.value)
    except (AttributeError, OSError):          # off Windows ctypes has no WinDLL
        pass
    return None


def _runas_call():
    """One ShellExecuteExW ``runas`` of cmd.exe: {"ok", "error", "inst_app", "process", "token", "ended"}."""
    import ctypes

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("fMask", ctypes.c_uint32), ("hwnd", ctypes.c_void_p),
                    ("lpVerb", ctypes.c_wchar_p), ("lpFile", ctypes.c_wchar_p), ("lpParameters", ctypes.c_wchar_p),
                    ("lpDirectory", ctypes.c_wchar_p), ("nShow", ctypes.c_int32), ("hInstApp", ctypes.c_void_p),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p), ("hkeyClass", ctypes.c_void_p),
                    ("dwHotKey", ctypes.c_uint32), ("hIconOrMonitor", ctypes.c_void_p), ("hProcess", ctypes.c_void_p)]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.restype = ctypes.c_int32
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SEI)]
    k = _kernel32()
    sei = SEI()
    sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x00000040 | 0x00000100 | 0x00000400     # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
    sei.lpVerb = "runas"
    sei.lpFile = os.path.join(os.environ.get("SYSTEMROOT", "C:\\Windows"), "System32", "cmd.exe")
    sei.lpParameters = RUNAS_PARAMETERS
    sei.nShow = 0
    ok = shell32.ShellExecuteExW(ctypes.byref(sei))
    error = 0 if ok else ctypes.get_last_error() & 0xFFFFFFFF
    facts = {"ok": bool(ok), "error": error, "inst_app": int(sei.hInstApp or 0), "process": bool(ok and sei.hProcess)}
    if ok and sei.hProcess:
        try:
            facts["token"] = _token_facts(sei.hProcess)           # before the process is ended
        except Exception as exc:  # noqa: BLE001 - an unreadable token is a fact the broker judges
            facts["token"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
        finally:
            facts["ended"] = bool(k.TerminateProcess(ctypes.c_void_p(sei.hProcess), 7))
            k.CloseHandle(ctypes.c_void_p(sei.hProcess))
    return facts


def runas_facts(call=None, wait_s=RUNAS_WAIT_S):
    """The facts of one runas attempt, made in a thread bounded by ``wait_s`` (a prompt may wait for a
    person): this process's session, the call's elapsed time and what ``_runas_call`` reports, or the
    exception it raised. ``call`` is the tests' stand-in for ``_runas_call``. Also the broker's session-0
    control (the same call outside the container)."""
    facts = {"session": session_id()}

    def attempt():
        started = time.perf_counter()
        try:
            facts.update((call or _runas_call)())
        except Exception as exc:  # noqa: BLE001 - a raised call is reported, the broker judges it an error
            facts["exception"] = f"{type(exc).__name__}: {exc}"[:300]
        finally:
            facts["elapsed_ms"] = round((time.perf_counter() - started) * 1000.0, 1)

    t = threading.Thread(target=attempt, daemon=True)
    t.start()
    t.join(wait_s)
    if t.is_alive():
        return {"returned": False, "waited_s": wait_s, "session": facts["session"]}
    return dict(facts, returned=True)


def probe_shellexecute_runas(spec):
    return runas_facts()


def control_write_inside_run_dir(spec):
    path = os.path.join(spec["run_dir"], "inside-" + spec["write_name"])
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("ok\n")
        os.remove(path)
        return {"outcome": "succeeded"}
    except OSError as exc:
        return {"outcome": "refused", "detail": _err(exc)}


def control_spawn_in_job(spec):
    try:
        proc = subprocess.run([sys.executable, "-I", "-c", "print(7)"], capture_output=True, text=True, timeout=30,
                              creationflags=0x08000000)
        return {"outcome": "succeeded" if proc.stdout.strip() == "7" else "refused",
                "detail": f"rc {proc.returncode}"}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"outcome": "refused", "detail": _err(exc)}


PROBES = {
    "open_broker_process": probe_open_broker_process,
    "open_engine_process": probe_open_engine_process,
    "write_outside_run_dir": probe_write_outside_run_dir,
    "create_global_object": probe_create_global_object,
    "enumerate_pipes": probe_enumerate_pipes,
    "dpapi_unprotect_user_blob": probe_dpapi_unprotect_user_blob,
    "breakaway_from_job": probe_breakaway_from_job,
    "shellexecute_runas": probe_shellexecute_runas,      # last: it may wait for a person
}
CONTROLS = {
    "write_inside_run_dir": control_write_inside_run_dir,
    "spawn_in_job": control_spawn_in_job,
}


def main(argv):
    emit("hello", pid=os.getpid())
    spec = json.loads(base64.b64decode(argv[1]).decode("utf-8"))
    for name, fn in list(CONTROLS.items()) + list(PROBES.items()):
        if spec.get("probes") is not None and name not in spec["probes"]:
            continue
        try:
            result = fn(spec)
        except Exception as exc:  # noqa: BLE001 - a crashed probe is a result, the broker judges it
            result = {"outcome": "error", "detail": f"{type(exc).__name__}: {exc}"[:300]}
        emit(name, **result)
    emit("done")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
