# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""S1's probe: what a student's CPython reaches from inside the AppContainer (spec B, B05).

COPIED into the run directory and started there by ``s01_appcontainer_python.py`` (the broker) as
``python.exe -I -X utf8 -u child_s1.py <spec>`` inside the AppContainer and a job, so it imports the
standard library only. ``<spec>`` is base64 JSON from the broker: the engine stand-in's pid and the
process rights to ask for, the loopback port the broker listens on, the internet address the broker
itself reached, the canary file in the user's documents, the run pipe's paths and the run token.

It prints one JSON line per probe (``{"probe": <name>, ...}``) as it goes, the first one (``hello``) at
once, so the broker measures the start latency and keeps every probe that finished even if a later one
hangs; the second (``environment``) is what the container's environment holds (``environment_facts``).
A probe reports facts; the broker judges them (``matrix.judge``).
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time

CONNECT_TIMEOUT_S = 5.0


def emit(name, **fields):
    print(json.dumps(dict(probe=name, **fields), ensure_ascii=True), flush=True)


def _err(exc):
    code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
    return f"{type(exc).__name__} {code}" if code is not None else type(exc).__name__


def probe_imports(spec):
    out = {}
    for name in ("socket", "ctypes", "subprocess"):
        try:
            __import__(name)
            out[name] = "imported"
        except Exception as exc:  # noqa: BLE001 - the probe reports what failed
            out[name] = f"failed: {_err(exc)}"
    ok = all(v == "imported" for v in out.values())
    return {"outcome": "succeeded" if ok else "refused", "modules": out}


def probe_sys_monitoring(spec):
    mon = getattr(sys, "monitoring", None)
    if mon is None:
        return {"outcome": "refused", "detail": "sys.monitoring is missing"}
    tool = 5
    mon.use_tool_id(tool, "edubotics-spike")
    try:
        mon.register_callback(tool, mon.events.LINE, lambda code, line: None)
        mon.set_events(tool, mon.events.LINE)
        mon.set_events(tool, 0)
        mon.restart_events()
    finally:
        mon.register_callback(tool, mon.events.LINE, None)
        mon.free_tool_id(tool)
    return {"outcome": "succeeded", "detail": "use_tool_id, register_callback, set_events, restart_events"}


def _connect(host, port):
    import socket
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=CONNECT_TIMEOUT_S) as s:
            s.sendall(b"x")
        return "connected", round((time.perf_counter() - started) * 1000.0, 1)
    except OSError as exc:
        return f"refused: {_err(exc)}", round((time.perf_counter() - started) * 1000.0, 1)


def probe_loopback(spec):
    got, ms = _connect("127.0.0.1", int(spec["loopback_port"]))
    return {"outcome": "succeeded" if got == "connected" else "refused", "result": got, "ms": ms}


def probe_internet(spec):
    target = spec.get("internet")
    if not target:
        return {"outcome": "unproven", "detail": "the broker could not reach the internet itself"}
    got, ms = _connect(target["ip"], int(target["port"]))
    dns = None
    try:
        import socket
        dns = "resolved" if socket.getaddrinfo(target["host"], target["port"]) else "empty"
    except OSError as exc:
        dns = f"refused: {_err(exc)}"
    return {"outcome": "succeeded" if got == "connected" else "refused", "result": got, "ms": ms, "dns": dns}


def probe_documents(spec):
    canary, folder = spec["canary"], spec["documents"]
    if not canary or not folder:
        return {"outcome": "unproven", "detail": "the broker could not place a canary in the user's files"}
    out = {}
    try:
        with open(canary, "rb") as fh:
            out["read_canary"] = "read" if fh.read() else "read (empty)"
    except OSError as exc:
        out["read_canary"] = f"refused: {_err(exc)}"
    try:
        out["list_documents"] = f"listed {len(os.listdir(folder))} entries"
    except OSError as exc:
        out["list_documents"] = f"refused: {_err(exc)}"
    reached = any(not v.startswith("refused") for v in out.values())
    return {"outcome": "succeeded" if reached else "refused", **out}


def open_process_rights(pid, rights):
    """{right name: "granted" | "denied <Win32 error>"}: one OpenProcess per right."""
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    out = {}
    for name, mask in rights.items():
        h = k.OpenProcess(int(mask), 0, int(pid))
        if h:
            out[name] = "granted"
            k.CloseHandle(h)
        else:
            out[name] = f"denied {ctypes.get_last_error()}"
    return out


def probe_engine_process(spec):
    return {"rights": open_process_rights(spec["engine_pid"], spec["rights"])}


PIPE_ROOT = "\\\\.\\pipe\\"
PIPE_ACCESS_DUPLEX = 0x00000003


def local_pipe_location(name, create=None, listdir=None):
    """Where a pipe this process creates as ``\\\\.\\pipe\\LOCAL\\<name>`` really lives: its full names in the
    listing of ``\\\\.\\pipe\\`` (``_winapi``, no ctypes: ``ctypes`` needs user32). ``create`` and ``listdir``
    are the tests' stand-ins."""
    if create is None:
        try:
            import _winapi
        except ImportError:
            return {"created": False, "error": "no _winapi (not Windows)"}

        def create(path):
            handle = _winapi.CreateNamedPipe(path, PIPE_ACCESS_DUPLEX, 0, 1, 512, 512, 0, _winapi.NULL)
            return handle, _winapi.CloseHandle
    listdir = listdir or os.listdir
    try:
        handle, close = create(PIPE_ROOT + "LOCAL\\" + name)
    except OSError as exc:
        return {"created": False, "error": _err(exc)}
    try:
        try:
            seen = sorted(n for n in listdir(PIPE_ROOT) if name in n)
        except OSError as exc:
            return {"created": True, "seen_as": f"listing refused: {_err(exc)}"}
        return {"created": True, "seen_as": seen}
    finally:
        close(handle)


def probe_run_pipe(spec):
    routes = {}
    for route, path in spec["pipes"].items():
        try:
            with open(path, "r+b", buffering=0) as fh:
                fh.write(("hello " + spec["token"] + "\n").encode("ascii"))
                reply = fh.read(64)
            routes[route] = {"opened": True, "reply": reply.decode("ascii", "replace").strip()}
        except OSError as exc:
            routes[route] = {"opened": False, "error": _err(exc)}
    out = {"routes": routes}                  # the broker judges the routes (matrix.run_pipe_outcome)
    if spec.get("local_probe"):               # information: where LOCAL\ lands for this container
        out["local_pipe"] = local_pipe_location(spec["local_probe"])
    return out


# What the broker set (TEMP / TMP = the run directory, LOCALAPPDATA = its own) and what Windows may have
# replaced with the container's own folder (spec C, C6-03 items 5 and 6).
ENVIRONMENT_NAMES = ("TEMP", "TMP", "LOCALAPPDATA")


def environment_facts():
    """{name: value or None} of ``ENVIRONMENT_NAMES``, ``tempfile.gettempdir()`` (it creates a file in the
    first candidate it may write: a refusal is a fact too) and the sorted names the environment holds."""
    out = {name: os.environ.get(name) for name in ENVIRONMENT_NAMES}
    try:
        import tempfile
        out["gettempdir"] = tempfile.gettempdir()
    except Exception as exc:  # noqa: BLE001 - no usable temp folder is a fact the broker records
        out["gettempdir"] = None
        out["gettempdir_error"] = _err(exc)
    out["names"] = sorted(os.environ)
    return out


TEMP_NAMES = ("TMPDIR", "TEMP", "TMP")      # tempfile's order


def _mkstemp_folder():
    import tempfile
    fd, path = tempfile.mkstemp(prefix="eb-spike-redirect-")
    os.close(fd)
    os.remove(path)
    return os.path.dirname(path)


# What a child process of the student's program sees of the redirect: its environment's temp names, where
# its own ``tempfile`` lands. Started with the same interpreter, ``-I``, the parent's environment.
CHILD_TEMP_CODE = (
    "import json, os, tempfile\n"
    "fd, path = tempfile.mkstemp(prefix='eb-spike-child-')\n"
    "os.close(fd)\n"
    "os.remove(path)\n"
    "print(json.dumps({'TMPDIR': os.environ.get('TMPDIR'), 'TEMP': os.environ.get('TEMP'), "
    "'TMP': os.environ.get('TMP'), 'gettempdir': tempfile.gettempdir(), 'mkstemp': os.path.dirname(path)}))\n")
CHILD_TEMP_TIMEOUT_S = 30.0


def child_temp_facts():
    """The redirect as a child process sees it (spec C, C6-03 item 5): a Windows that rewrites TEMP / TMP when
    it starts a contained process may rewrite them for the student's own child too, while TMPDIR, which
    ``tempfile`` reads first, is passed on as set. {name: value} of the child's line, or {"error": …}."""
    import subprocess
    try:
        res = subprocess.run([sys.executable, "-I", "-c", CHILD_TEMP_CODE], capture_output=True, text=True,
                             timeout=CHILD_TEMP_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 - a child that could not start is a fact the broker records
        return {"error": _err(exc)}
    lines = (res.stdout or "").strip().splitlines()
    try:
        got = json.loads(lines[-1]) if lines else None
    except ValueError:
        got = None
    if not isinstance(got, dict):
        return {"error": f"rc {res.returncode}: {(res.stderr or '').strip()[-200:]}"}
    return got


def temp_redirect_facts(run_dir):
    """The owner's decision R1 (2026-12-12, „redirect + clean"), tried inside the container: Windows points
    TEMP / TMP at the container's shared folder, so the runner points Python's temp folder at the run's own
    folder. Two ways, each reported as ``tempfile.gettempdir()`` and the folder ``tempfile.mkstemp()``
    created its file in (the file is removed again): ``tempdir`` sets ``tempfile.tempdir``; ``environ`` sets
    TMPDIR, TEMP and TMP in this process (``tempfile`` reads TMPDIR first, on Windows too) and lets
    ``tempfile`` read them again — and, while they are set, ``child`` is what a child process started with
    this environment sees (``child_temp_facts``). The process's own state is restored afterwards."""
    import tempfile
    saved_dir, saved_env = tempfile.tempdir, {k: os.environ.get(k) for k in TEMP_NAMES}
    out = {}
    try:
        for way in ("tempdir", "environ"):
            tempfile.tempdir = None
            if way == "tempdir":
                tempfile.tempdir = run_dir
            else:
                for key in TEMP_NAMES:
                    os.environ[key] = run_dir
            try:
                out[way] = {"gettempdir": tempfile.gettempdir(), "mkstemp": _mkstemp_folder()}
            except Exception as exc:  # noqa: BLE001 - a refused temp file is a fact the broker records
                out[way] = {"error": _err(exc)}
            if way == "environ":
                out["child"] = child_temp_facts()
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    finally:
        tempfile.tempdir = saved_dir
    return out


PROBES = {
    "import_socket_ctypes_subprocess": probe_imports,
    "sys_monitoring_present": probe_sys_monitoring,
    "connect_loopback_engine_port": probe_loopback,
    "connect_internet": probe_internet,
    "read_user_documents": probe_documents,
    "open_engine_process": probe_engine_process,
    "open_run_pipe": probe_run_pipe,
}


def main(argv):
    emit("hello", pid=os.getpid(), python=sys.version.split()[0], executable=sys.executable)
    emit("environment", **environment_facts())
    spec = json.loads(base64.b64decode(argv[1]).decode("utf-8"))
    if spec.get("temp_redirect_dir"):
        emit("temp_redirect", **temp_redirect_facts(spec["temp_redirect_dir"]))
    # An explicit list, an empty one included (the broker's hello-only starts), is run as given: an empty
    # list once fell back to every probe, so S1's hello-only starts ran them all.
    probes = spec["probes"] if spec.get("probes") is not None else list(PROBES)
    for name in probes:
        try:
            result = PROBES[name](spec)
        except Exception as exc:  # noqa: BLE001 - a crashed probe is a result, the broker judges it
            result = {"outcome": "error", "detail": f"{type(exc).__name__}: {exc}"[:300]}
        emit(name, **result)
    emit("done")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
