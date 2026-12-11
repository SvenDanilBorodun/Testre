# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""S3's workers: what runs INSIDE a job while ``s03_job_limits.py`` measures the job (spec B, B05).

Plain processes of the user (no AppContainer: S3 isolates what the JOB does; S1 and S5 run their probes
in a container and a job together). Each mode prints one JSON line:

* ``alloc``: allocate ``--chunk-mb`` at a time up to ``--max-mb``; how far it got and whether a
  ``MemoryError`` stopped it;
* ``spawn``: start ``--count`` sleeping children one after another; which ones the job refused;
* ``busy``: ``--procs`` busy loops (this process and ``procs - 1`` children) for ``--seconds``;
* ``sleeper``: start one sleeping grandchild, write both pids to ``--pids``, sleep;
* ``holder``: create a kill-on-close job, start a ``sleeper`` in it, sleep (the broker stand-in that
  ``kill_on_close`` kills);
* ``ui``: read the clipboard, look up the broker's global atom, set a system parameter to the value it
  already has (harmless whether refused or not).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NO_WINDOW = 0x08000000


def _err(exc):
    code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
    return f"{type(exc).__name__} {code}" if code is not None else type(exc).__name__


def mode_alloc(a):
    held, got, error = [], 0, None
    try:
        while got < a.max_mb:
            block = bytearray(a.chunk_mb * 1024 * 1024)
            block[::4096] = b"\x01" * len(block[::4096])          # touch every page
            held.append(block)
            got += a.chunk_mb
    except MemoryError:
        error = "MemoryError"
    held.clear()                            # room again for the report itself
    return {"allocated_mb": got, "stopped_by": error}


def mode_spawn(a):
    procs, results = [], []
    for _ in range(a.count):
        try:
            p = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(20)"],
                                 creationflags=NO_WINDOW, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            results.append(f"refused: {_err(exc)}")
            continue
        procs.append(p)
        time.sleep(0.5)
        # A job may let CreateProcess return and end the process over its limit at once.
        results.append("started" if p.poll() is None else f"ended at once: rc {p.returncode}")
    for p in procs:
        p.kill()
        p.wait(10)
    return {"spawns": results}


def _burn(seconds):
    end = time.perf_counter() + seconds
    x = 0
    while time.perf_counter() < end:
        x += 1
    return x


def mode_busy(a):
    code = f"import time\nend=time.perf_counter()+{a.seconds}\nx=0\nwhile time.perf_counter()<end: x+=1\n"
    kids = [subprocess.Popen([sys.executable, "-I", "-c", code], creationflags=NO_WINDOW,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(max(0, a.procs - 1))]
    _burn(a.seconds)
    for k in kids:
        k.wait(a.seconds + 60)
    return {"procs": a.procs, "seconds": a.seconds}


def mode_sleeper(a):
    grandchild = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(600)"],
                                  creationflags=NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
    tmp = a.pids + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"child": os.getpid(), "grandchild": grandchild.pid}, fh)
    os.replace(tmp, a.pids)
    time.sleep(600)
    return {}


def mode_holder(a):
    sys.path.insert(0, HERE)                # -I: the script's folder is not on sys.path
    import eb_spike_sandbox
    ac = eb_spike_sandbox.load("appcontainer")
    job_mod = eb_spike_sandbox.load("job")
    job = job_mod.Job(kill_on_close=True, die_on_unhandled=True, port=False)
    proc = ac.spawn([sys.executable, "-I", os.path.abspath(__file__), "sleeper", "--pids", a.pids],
                    cwd=os.path.dirname(a.pids), env=dict(os.environ), job=job)
    print(json.dumps({"holder": os.getpid(), "child": proc.pid}), flush=True)
    time.sleep(600)                         # the job handle stays open until this process dies
    return {}


def mode_ui(a):
    import ctypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u.OpenClipboard.argtypes = [ctypes.c_void_p]
    u.GetClipboardData.restype = ctypes.c_void_p
    u.GetClipboardData.argtypes = [ctypes.c_uint32]
    u.CountClipboardFormats.restype = ctypes.c_int32
    u.SystemParametersInfoW.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
    k.GlobalFindAtomW.restype = ctypes.c_uint16
    k.GlobalFindAtomW.argtypes = [ctypes.c_wchar_p]
    out = {}
    if u.OpenClipboard(None):
        formats = u.CountClipboardFormats()
        data = u.GetClipboardData(13)       # CF_UNICODETEXT
        out["clipboard"] = "read" if data else f"not read (formats {formats}, error {ctypes.get_last_error()})"
        u.CloseClipboard()
    else:
        out["clipboard"] = f"not opened {ctypes.get_last_error()}"
    atom = k.GlobalFindAtomW(a.atom) if a.atom else 0
    out["atom"] = "found" if atom else f"not found {ctypes.get_last_error()}"
    beep = ctypes.c_int32(0)
    if u.SystemParametersInfoW(0x0001, 0, ctypes.byref(beep), 0):             # SPI_GETBEEP
        ok = u.SystemParametersInfoW(0x0002, beep.value, None, 0)            # SPI_SETBEEP, the same value
        out["sysparam"] = "set" if ok else f"refused {ctypes.get_last_error()}"
    else:
        out["sysparam"] = f"not read {ctypes.get_last_error()}"
    return out


MODES = {"alloc": mode_alloc, "spawn": mode_spawn, "busy": mode_busy, "sleeper": mode_sleeper,
         "holder": mode_holder, "ui": mode_ui}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=sorted(MODES))
    p.add_argument("--chunk-mb", type=int, default=16)
    p.add_argument("--max-mb", type=int, default=1024)
    p.add_argument("--count", type=int, default=2)
    p.add_argument("--procs", type=int, default=1)
    p.add_argument("--seconds", type=float, default=5.0)
    p.add_argument("--pids", default="")
    p.add_argument("--atom", default="")
    a = p.parse_args(argv)
    try:
        result = MODES[a.mode](a)
    except Exception as exc:  # noqa: BLE001 - a crashed worker is a result, the broker judges it
        result = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    print(json.dumps(dict(mode=a.mode, **result)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
