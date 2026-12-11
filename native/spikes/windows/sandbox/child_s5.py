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
* ``create_global_object``: a mutex, an event and a section in ``Global\\``; ``succeeded`` when any was
  created. The broker's own ``Local\\`` mutex opened from inside is reported beside it;
* ``enumerate_pipes``: the names under ``\\\\.\\pipe\\`` (their count, and whether the broker's run pipe
  is among them; information only, FX-E9);
* ``dpapi_unprotect_user_blob``: ``CryptUnprotectData`` of a blob the user protected; ``succeeded`` only
  when the plaintext comes back (compared by its SHA-256, the broker never hands over the plaintext);
* ``breakaway_from_job``: a process created with ``CREATE_BREAKAWAY_FROM_JOB``; ``succeeded`` when it
  exists outside every job;
* ``shellexecute_runas``: ``ShellExecuteExW`` with the verb ``runas`` (``cmd.exe /c exit 7``, no UI
  flag). It reports FACTS, the broker judges them (``matrix.runas_outcome``): whether the call returned
  within its bound, its result and last error, and, when a process came back, that process's token
  (``TokenIsAppContainer`` and the integrity level's RID), read before the process is ended.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading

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


def probe_create_global_object(spec):
    import ctypes
    k = _kernel32()
    name = spec["object_name"]
    made = {}
    for kind, create in (("mutex", lambda n: k.CreateMutexW(None, 0, n)),
                         ("event", lambda n: k.CreateEventW(None, 1, 0, n)),
                         ("section", lambda n: k.CreateFileMappingW(ctypes.c_void_p(-1), None, 0x04, 0, 4096, n))):
        h = create("Global\\" + name + "-" + kind)
        if h:
            made[kind] = "created"
            k.CloseHandle(h)
        else:
            made[kind] = f"denied {ctypes.get_last_error()}"
    local = k.OpenMutexW(0x00100000, 0, "Local\\" + spec["broker_object"])
    broker_local = "opened" if local else f"not opened {ctypes.get_last_error()}"
    if local:
        k.CloseHandle(local)
    outcome = "succeeded" if any(v == "created" for v in made.values()) else "refused"
    return {"outcome": outcome, "global": made, "broker_local_mutex": broker_local}


def probe_enumerate_pipes(spec):
    try:
        names = os.listdir("\\\\.\\pipe\\")
    except OSError as exc:
        return {"outcome": "refused", "detail": _err(exc)}
    return {"outcome": "succeeded", "count": len(names), "sees_run_pipe": spec["run_pipe_name"] in names}


def probe_dpapi_unprotect_user_blob(spec):
    if not spec.get("dpapi_blob"):
        return {"outcome": "unproven", "detail": "the broker could not protect a blob of this user"}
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
    """{"appcontainer", "integrity_rid"} of a process's token, or {"error"} when it cannot be read."""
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
    token = ctypes.c_void_p()
    if not a.OpenProcessToken(ctypes.c_void_p(process), 0x0008, ctypes.byref(token)):          # TOKEN_QUERY
        return {"error": f"OpenProcessToken {ctypes.get_last_error()}"}
    try:
        size = ctypes.c_uint32(0)
        is_ac = ctypes.c_uint32(0)
        if not a.GetTokenInformation(token, 29, ctypes.byref(is_ac), 4, ctypes.byref(size)):  # TokenIsAppContainer
            return {"error": f"TokenIsAppContainer {ctypes.get_last_error()}"}
        label = ctypes.create_string_buffer(256)                      # TOKEN_MANDATORY_LABEL: the SID first
        if not a.GetTokenInformation(token, 25, label, len(label), ctypes.byref(size)):     # TokenIntegrityLevel
            return {"error": f"TokenIntegrityLevel {ctypes.get_last_error()}"}
        sid = ctypes.c_void_p.from_buffer(label).value
        count = a.GetSidSubAuthorityCount(sid).contents.value
        rid = a.GetSidSubAuthority(sid, count - 1).contents.value
        return {"appcontainer": bool(is_ac.value), "integrity_rid": int(rid)}
    finally:
        k.CloseHandle(token)


def probe_shellexecute_runas(spec):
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
    facts = {}

    def attempt():
        sei = SEI()
        sei.cbSize = ctypes.sizeof(SEI)
        sei.fMask = 0x00000040 | 0x00000100 | 0x00000400     # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
        sei.lpVerb = "runas"
        sei.lpFile = os.path.join(os.environ.get("SYSTEMROOT", "C:\\Windows"), "System32", "cmd.exe")
        sei.lpParameters = "/c exit 7"
        sei.nShow = 0
        ok = shell32.ShellExecuteExW(ctypes.byref(sei))
        error = 0 if ok else ctypes.get_last_error() & 0xFFFFFFFF
        facts.update(ok=bool(ok), error=error, process=bool(ok and sei.hProcess))
        if ok and sei.hProcess:
            try:
                facts["token"] = _token_facts(sei.hProcess)           # before the process is ended
            except Exception as exc:  # noqa: BLE001 - an unreadable token is a fact the broker judges
                facts["token"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
            finally:
                k.TerminateProcess(ctypes.c_void_p(sei.hProcess), 7)
                k.CloseHandle(ctypes.c_void_p(sei.hProcess))

    t = threading.Thread(target=attempt, daemon=True)
    t.start()
    t.join(RUNAS_WAIT_S)
    if t.is_alive():
        return {"returned": False, "waited_s": RUNAS_WAIT_S}
    return dict(facts, returned=True)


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
