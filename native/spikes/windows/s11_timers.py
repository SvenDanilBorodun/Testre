# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S11 — timers, one monotonic clock across processes, the full-pipe heartbeat and the
pre-connected IPC (spec B, B04; appendix proofs §3.3 S11; main spec §8.2, §8.5, §8.7, §8.9; FX-E1).

What it measures, each in a child process of its own (a timer resolution or a throttling opt-out is
process-wide, so the configurations never share a process):

1. The timer matrix: ``time.sleep``, ``threading.Event.wait`` and a high-resolution waitable timer
   (``CreateWaitableTimerExW(CREATE_WAITABLE_TIMER_HIGH_RESOLUTION)``) at 33.3 ms and 10 ms, each in
   three states: Windows' default, ``timeBeginPeriod(1)``, and ``timeBeginPeriod(1)`` plus the power
   throttling opt-out (``PROCESS_POWER_THROTTLING_EXECUTION_SPEED | _IGNORE_TIMER_RESOLUTION``, state
   0, read back with ``GetProcessInformation``). Every wake is judged against an absolute deadline.
   Pass: one configuration keeps both periods within ±2 ms at p99.
2. A 20 Hz timer next to a CPU-bound thread (the heartbeat case, §8.5): no gap ≥ 0.5 s.
3. The bracket test (§8.7, §12 P26): a child returns ``time.monotonic_ns()``; the parent brackets
   each answer with its own stamps; 10 000 round trips; 0 answers outside the bracket.
4. The full-pipe heartbeat (§8.9): the latest-wins mailbox client over a pipe end whose peer never
   reads; 2 000 ``heartbeat()`` calls, p99 ≤ 100 µs and max ≤ 1 ms, all ``True``; then the peer is
   killed and ``heartbeat()`` must answer ``False`` within 100 ms.
5. The pre-connected IPC (FX-E1, §8.2): ``multiprocessing.Pipe()`` ends handed to two children
   (Windows: ``STARTUPINFO.lpAttributeList['handle_list']`` with ``close_fds``; POSIX: ``pass_fds``),
   the parent closing its copies: the children talk; a silent child costs the other exactly its
   handshake deadline; EOF within 100 ms after a peer exits or is killed; with the parent's copies
   left open no EOF is seen (recorded, the P41 contrast); a third process — of the same user, and on
   GitHub of the harness's second user ``ebspike2`` (the companion, ``--role third``) — finds nothing
   it can open.
6. School PC only (``--window minimised``): items 1 (the chosen configuration) and 2 again while
   this process owns a minimised window (Windows classifies a window owner's descendants by the
   window's visibility; spec C §3.1 S11).

Only Windows answers the questions; on POSIX the same code runs as a development check (the IPC's
POSIX leg is main spec §12 P41).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S11"
PRIMITIVES = ("sleep", "event_wait", "waitable_timer_hr")
STATES = ("default", "timer_1ms", "optout_timer_1ms")
PERIODS_MS = (1000.0 / 30.0, 10.0)
P99_BOUND_MS = 2.0
HEARTBEAT_GAP_BOUND_S = 0.5
BRACKET_ROUND_TRIPS = 10_000
HB_CALLS = 2_000
HB_CALL_P99_BOUND_US = 100.0
HB_CALL_MAX_BOUND_US = 1_000.0
HB_FALSE_BOUND_MS = 100.0
EOF_BOUND_MS = 100.0
HANDSHAKE_S = 2.0
ANSWER_WAIT_S = 60.0          # how long the spike waits for its companion's answer once it asked
# The product's choice is tried first (spec C §3.1 S11: time.sleep, timeBeginPeriod(1), the opt-out).
PREFERENCE = [(p, s) for p in PRIMITIVES for s in reversed(STATES)]

IS_WINDOWS = sys.platform == "win32"


# ---------------------------------------------------------------------------------------------
# Windows plumbing (ctypes, no third-party module)
# ---------------------------------------------------------------------------------------------

def _kernel32():  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateWaitableTimerExW.restype = wintypes.HANDLE
    k.CreateWaitableTimerExW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    k.SetWaitableTimer.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_longlong), wintypes.LONG,
                                   ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL]
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.GetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    return k


PROCESS_POWER_THROTTLING = 4                     # PROCESS_INFORMATION_CLASS ProcessPowerThrottling
THROTTLE_EXECUTION_SPEED = 0x1
THROTTLE_IGNORE_TIMER_RESOLUTION = 0x4
THROTTLE_MASK = THROTTLE_EXECUTION_SPEED | THROTTLE_IGNORE_TIMER_RESOLUTION


def apply_state(state):
    """Set up this process for ``state``; returns what was done and read back."""
    done = {"state": state}
    if not IS_WINDOWS or state == "default":
        return done
    import ctypes  # pragma: no cover - Windows only
    winmm = ctypes.WinDLL("winmm")
    done["time_begin_period_1"] = winmm.timeBeginPeriod(1)          # 0 = TIMERR_NOERROR
    if state == "optout_timer_1ms":
        k = _kernel32()

        class PPTS(ctypes.Structure):
            _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong),
                        ("StateMask", ctypes.c_ulong)]

        want = PPTS(1, THROTTLE_MASK, 0)
        ok = k.SetProcessInformation(k.GetCurrentProcess(), PROCESS_POWER_THROTTLING,
                                     ctypes.byref(want), ctypes.sizeof(want))
        done["optout_set"] = bool(ok)
        done["optout_set_error"] = 0 if ok else ctypes.get_last_error()
        got = PPTS(1, 0, 0)
        ok = k.GetProcessInformation(k.GetCurrentProcess(), PROCESS_POWER_THROTTLING,
                                     ctypes.byref(got), ctypes.sizeof(got))
        done["optout_readback"] = {"control": got.ControlMask, "state": got.StateMask} if ok else None
        done["optout_readback_error"] = 0 if ok else ctypes.get_last_error()
    return done


class Waiter:
    """Waits until an absolute ``time.perf_counter()`` deadline with one primitive."""

    def __init__(self, primitive):
        self.primitive = primitive
        self._event = threading.Event()
        self._timer = None
        if primitive == "waitable_timer_hr":
            if not IS_WINDOWS:
                raise RuntimeError("the high-resolution waitable timer exists on Windows only")
            self._k = _kernel32()  # pragma: no cover - Windows only
            self._timer = self._k.CreateWaitableTimerExW(None, None, 0x00000002, 0x1F0003)
            if not self._timer:
                raise OSError("CreateWaitableTimerExW(CREATE_WAITABLE_TIMER_HIGH_RESOLUTION) failed")

    def wait_until(self, deadline):
        delay = deadline - time.perf_counter()
        if delay <= 0:
            return
        if self.primitive == "sleep":
            time.sleep(delay)
        elif self.primitive == "event_wait":
            self._event.wait(delay)
        else:  # pragma: no cover - Windows only
            import ctypes
            due = ctypes.c_longlong(-max(1, int(delay * 1e7)))   # relative, 100 ns units
            self._k.SetWaitableTimer(self._timer, ctypes.byref(due), 0, None, None, False)
            self._k.WaitForSingleObject(self._timer, 0xFFFFFFFF)


def pace(primitive, period_s, seconds):
    """Deadline-paced loop; per wake the lateness against its absolute deadline, in µs."""
    waiter = Waiter(primitive)
    n = max(1, int(seconds / period_s))
    start = time.perf_counter() + 0.05
    late = []
    for k in range(1, n + 1):
        deadline = start + k * period_s
        waiter.wait_until(deadline)
        late.append((time.perf_counter() - deadline) * 1e6)
    return late


def lateness_summary(late_us):
    absolute = [abs(x) for x in late_us]
    return {"n": len(late_us), "p50_us": round(sc.percentile(absolute, 50), 1),
            "p99_us": round(sc.percentile(absolute, 99), 1), "max_us": round(max(absolute), 1),
            "late_over_period": sum(1 for x in late_us if x > 0)}


# ---------------------------------------------------------------------------------------------
# Workers (each runs in a process of its own)
# ---------------------------------------------------------------------------------------------

def worker_timer(primitive, period_ms, state, seconds):
    out = {"primitive": primitive, "period_ms": period_ms, "setup": apply_state(state)}
    try:
        late = pace(primitive, period_ms / 1000.0, seconds)
        out.update(lateness_summary(late))
    except (OSError, RuntimeError) as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def worker_heartbeat20(state, seconds):
    """A 20 Hz ``time.sleep`` loop next to a thread that never yields voluntarily."""
    setup = apply_state(state)
    stop = threading.Event()

    def burn():
        x = 0
        while not stop.is_set():
            x += 1

    t = threading.Thread(target=burn, daemon=True)
    t.start()
    period = 0.05
    start = time.perf_counter()
    last, gaps = start, []
    k = 0
    while time.perf_counter() - start < seconds:
        k += 1
        Waiter("sleep").wait_until(start + k * period)
        now = time.perf_counter()
        gaps.append(now - last)
        last = now
    stop.set()
    return {"setup": setup, "ticks": len(gaps), "max_gap_s": round(max(gaps), 4),
            "p99_gap_s": round(sc.percentile(gaps, 99), 4)}


# ---------------------------------------------------------------------------------------------
# Handing a pipe end to a child (the station's job in the product, §8.2)
# ---------------------------------------------------------------------------------------------

def spawn_with_end(conn, args, *, stdout=subprocess.PIPE):
    """Start ``python -I <this file> <args> --handle <n>`` holding ``conn``'s end by inheritance.

    Windows: the handle is made inheritable and listed in ``STARTUPINFO.lpAttributeList
    ['handle_list']`` with ``close_fds=True``, so the child inherits that ONE handle. POSIX:
    ``pass_fds``. The caller closes its own copy afterwards (with it open no EOF is ever seen)."""
    handle = conn.fileno()
    cmd = [sys.executable, "-I", os.path.abspath(__file__), *args, "--handle", str(handle)]
    if IS_WINDOWS:  # pragma: no cover - Windows only
        os.set_handle_inheritable(handle, True)
        si = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [handle]})
        return subprocess.Popen(cmd, close_fds=True, startupinfo=si, stdout=stdout,
                                stderr=subprocess.DEVNULL, text=True)
    return subprocess.Popen(cmd, pass_fds=(handle,), stdout=stdout, stderr=subprocess.DEVNULL, text=True)


def wrap_end(handle):
    """The child's side: a ``Connection`` over the inherited number."""
    import multiprocessing.connection as mpc
    if IS_WINDOWS:  # pragma: no cover - Windows only
        return mpc.PipeConnection(handle)
    return mpc.Connection(handle)


def _stamp():
    return time.monotonic_ns()


def exit_with_parent():
    """A worker ends itself when the spike that started it is gone, so a killed spike leaves no
    pair of children holding each other's pipe ends."""
    ppid = os.getppid()
    if IS_WINDOWS:  # pragma: no cover - Windows only
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        handle = k.OpenProcess(0x00100000, False, ppid)          # SYNCHRONIZE
        if not handle:
            return

        def watch():
            k.WaitForSingleObject(ctypes.c_void_p(handle), 0xFFFFFFFF)
            os._exit(9)
    else:
        def watch():
            while os.getppid() == ppid:
                time.sleep(0.25)
            os._exit(9)
    threading.Thread(target=watch, daemon=True).start()


def worker_ipc(role, handle, deadline_s, linger_s):
    """The IPC roles. Prints one JSON line (stdout) and exits with the role's code."""
    exit_with_parent()
    conn = wrap_end(handle)
    if role == "armlink":
        t0 = time.monotonic()
        if not conn.poll(deadline_s):
            print(json.dumps({"role": role, "handshake_timeout_s": round(time.monotonic() - t0, 3),
                              "t_ns": _stamp()}), flush=True)
            return 4
        hello = conn.recv_bytes()
        conn.send_bytes(b"ACK:" + hello)
        echoed = 0
        try:
            while True:
                conn.send_bytes(conn.recv_bytes())
                echoed += 1
        except (EOFError, OSError) as exc:
            print(json.dumps({"role": role, "eof": type(exc).__name__, "echoed": echoed, "t_ns": _stamp()}),
                  flush=True)
            return 0
    if role == "engine":
        conn.send_bytes(b"v1")
        ack = conn.recv_bytes()
        n = 0
        for i in range(50):
            conn.send_bytes(b"x%d" % i)
            if conn.recv_bytes() == b"x%d" % i:
                n += 1
        print(json.dumps({"role": role, "ack": ack.decode("ascii", "replace"), "echoes": n,
                          "t_ns": _stamp()}), flush=True)
        time.sleep(linger_s)
        print(json.dumps({"role": role, "exit_t_ns": _stamp()}), flush=True)
        return 0
    if role == "silent":
        time.sleep(linger_s)
        return 0
    if role == "bracket":
        try:
            while True:
                if conn.recv_bytes() == b"q":
                    return 0
                conn.send_bytes(b"%d" % time.monotonic_ns())
        except (EOFError, OSError):
            return 0
    if role == "never_read":
        time.sleep(linger_s)
        return 0
    raise SystemExit(f"unknown ipc role {role}")


def _json_lines(text):
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


# ---------------------------------------------------------------------------------------------
# The cases (importable: the POSIX leg runs in the repository's tests)
# ---------------------------------------------------------------------------------------------

def bracket(round_trips=BRACKET_ROUND_TRIPS):
    import multiprocessing.connection as mpc
    a, b = mpc.Pipe(duplex=True)
    child = spawn_with_end(b, ["--worker", "ipc", "--role-ipc", "bracket", "--linger", "0"],
                           stdout=subprocess.DEVNULL)
    b.close()
    outside, rtts, worst = 0, [], 0
    try:
        for _ in range(round_trips):
            t0 = time.monotonic_ns()
            a.send_bytes(b"?")
            tc = int(a.recv_bytes())
            t1 = time.monotonic_ns()
            if not (t0 <= tc <= t1):
                outside += 1
                worst = max(worst, t0 - tc if tc < t0 else tc - t1)
            rtts.append(t1 - t0)
        a.send_bytes(b"q")
    finally:
        a.close()
        child.wait(timeout=10)
    return {"round_trips": round_trips, "outside": outside, "worst_outside_ns": worst,
            "rtt_p50_us": round(sc.percentile(rtts, 50) / 1e3, 1),
            "rtt_p99_us": round(sc.percentile(rtts, 99) / 1e3, 1),
            "clock": str(time.get_clock_info("monotonic"))}


class MailboxClient:
    """The heartbeat path of §8.9 in miniature: one writer thread owns the send side; ``heartbeat``
    only swaps a single latest-wins slot and wakes the writer, and never raises."""

    def __init__(self, conn):
        self._conn = conn
        self._lock = threading.Lock()
        self._slot = None
        self._wake = threading.Event()
        self.link_up = True
        self.coalesced = 0
        self.sent = 0
        self._writer = threading.Thread(target=self._run, daemon=True)
        self._writer.start()

    def heartbeat(self, sensor_age_s):
        try:
            if not self.link_up:
                return False
            frame = b"\x82" + int(min(sensor_age_s * 1000, 65535)).to_bytes(2, "little")
            with self._lock:
                if self._slot is not None:
                    self.coalesced += 1
                self._slot = frame
            self._wake.set()
            return True
        except Exception:  # noqa: BLE001 - never into the caller's timer callback
            return False

    def _run(self):
        while self.link_up:
            self._wake.wait()
            self._wake.clear()
            with self._lock:
                frame, self._slot = self._slot, None
            if frame is None:
                continue
            try:
                self._conn.send_bytes(frame)
                self.sent += 1
            except (OSError, EOFError, ValueError):
                self.link_up = False


def heartbeat_full_pipe(calls=HB_CALLS, poll_bound_s=2.0):
    """The §8.9 contract on a full pipe. ONE writer only: the client's own writer fills the pipe (a
    second thread sending on the same end is not allowed — CPython's ``PipeConnection`` refuses
    concurrent ``send_bytes`` with ``ValueError``), then ``heartbeat()`` is timed while that writer
    is blocked, then the peer is killed."""
    import multiprocessing.connection as mpc
    a, b = mpc.Pipe(duplex=True)
    peer = spawn_with_end(b, ["--worker", "ipc", "--role-ipc", "never_read", "--linger", "600"],
                          stdout=subprocess.DEVNULL)
    b.close()
    try:
        client = MailboxClient(a)
        last, still_since, deadline = -1, time.monotonic(), time.monotonic() + 30
        while time.monotonic() < deadline:                 # feed until the writer stops sending
            client.heartbeat(0.01)
            time.sleep(0.0005)
            if client.sent != last:
                last, still_since = client.sent, time.monotonic()
            elif time.monotonic() - still_since > 0.5:
                break
        frames_before_block, coalesced_before = client.sent, client.coalesced
        times, all_true = [], True
        for _ in range(calls):
            t0 = time.perf_counter_ns()
            ok = client.heartbeat(0.01)
            times.append(time.perf_counter_ns() - t0)
            all_true &= ok
        result = {"frames_before_block": frames_before_block, "link_up_when_full": client.link_up,
                  "calls": calls, "all_true": all_true,
                  "p50_us": round(sc.percentile(times, 50) / 1e3, 2),
                  "p99_us": round(sc.percentile(times, 99) / 1e3, 2),
                  "max_us": round(max(times) / 1e3, 2), "coalesced": client.coalesced - coalesced_before}
        t_kill = time.monotonic()
        peer.kill()
        first_false = None
        call_max = 0
        while time.monotonic() - t_kill < poll_bound_s:
            t0 = time.perf_counter_ns()
            r = client.heartbeat(0.01)
            call_max = max(call_max, time.perf_counter_ns() - t0)
            if not r:
                first_false = time.monotonic() - t_kill
                break
            time.sleep(0.001)
        result["false_after_kill_ms"] = None if first_false is None else round(first_false * 1000, 2)
        result["call_max_after_kill_us"] = round(call_max / 1e3, 2)
        return result
    finally:
        peer.kill()
        peer.wait(timeout=10)
        try:
            a.close()
        except OSError:
            pass


def _pair(armlink_deadline, engine_role, engine_linger):
    import multiprocessing.connection as mpc
    a, b = mpc.Pipe(duplex=True)
    pa = spawn_with_end(a, ["--worker", "ipc", "--role-ipc", "armlink", "--deadline", str(armlink_deadline),
                            "--linger", "0"])
    pb = spawn_with_end(b, ["--worker", "ipc", "--role-ipc", engine_role, "--linger", str(engine_linger)])
    return a, b, pa, pb


def ipc_cases(handshake_s=HANDSHAKE_S, third=None):
    """The FX-E1 cases. ``third(pid)`` (optional) probes from a third process while a pair is up and
    returns its findings."""
    out = {}
    # (a) two children talk; the engine exits normally; the arm link sees EOF.
    a, b, pa, pb = _pair(handshake_s, "engine", 0.2)
    a.close(); b.close()                               # the station keeps no copy
    out_b = pb.communicate(timeout=30)[0]
    out_a = pa.communicate(timeout=30)[0]
    lb, la = _json_lines(out_b), _json_lines(out_a)
    ack = next((x.get("ack") for x in lb if "ack" in x), None)
    exit_b = next((x["exit_t_ns"] for x in lb if "exit_t_ns" in x), None)
    eof_a = next((x["t_ns"] for x in la if "eof" in x), None)
    out["talk"] = {"ack": ack, "echoes": next((x.get("echoes") for x in lb if "echoes" in x), None),
                   "codes": [pb.returncode, pa.returncode]}
    out["eof_after_exit_ms"] = None if (exit_b is None or eof_a is None) else round((eof_a - exit_b) / 1e6, 2)
    # (b) a silent peer costs the arm link its handshake deadline and nothing else.
    a, b, pa, pb = _pair(handshake_s, "silent", handshake_s + 10)
    a.close(); b.close()
    t0 = time.monotonic()
    out_a = pa.communicate(timeout=handshake_s + 20)[0]
    elapsed = time.monotonic() - t0
    pb.kill(); pb.communicate(timeout=10)
    la = _json_lines(out_a)
    out["silent"] = {"code": pa.returncode, "elapsed_s": round(elapsed, 3),
                     "timeout_s": next((x.get("handshake_timeout_s") for x in la), None)}
    # (c) the engine is killed: EOF at the arm link.
    a, b, pa, pb = _pair(handshake_s, "engine", 600)
    a.close(); b.close()
    _wait_line(pb)                                     # handshake done, echoes done
    t_kill = time.monotonic_ns()
    pb.kill(); pb.communicate(timeout=10)
    out_a = pa.communicate(timeout=30)[0]
    eof_a = next((x["t_ns"] for x in _json_lines(out_a) if "eof" in x), None)
    out["eof_after_kill_ms"] = None if eof_a is None else round((eof_a - t_kill) / 1e6, 2)
    # (d) the contrast (P41): the station keeps its copies; the arm link sees no EOF.
    a, b, pa, pb = _pair(handshake_s, "engine", 0.1)
    pb.communicate(timeout=30)
    try:
        pa.communicate(timeout=1.0)
        out["copies_kept"] = {"blocked_after_peer_exit": False}
    except subprocess.TimeoutExpired:
        out["copies_kept"] = {"blocked_after_peer_exit": True}
        pa.kill(); pa.communicate(timeout=10)
    a.close(); b.close()
    # (e) while a connected pair is up, a third process looks for anything to open.
    if third is not None:
        a, b, pa, pb = _pair(handshake_s, "engine", 600)
        a.close(); b.close()
        _wait_line(pb)                                 # connected and talking
        try:
            out["third_same_user"] = third(os.getpid())
        finally:
            pb.kill(); pb.communicate(timeout=10)
            pa.communicate(timeout=30)
    return out


def _wait_line(proc, timeout_s=30):
    """Read the child's first JSON line (blocking, bounded by the caller's child timeouts)."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        line = proc.stdout.readline()
        if not line:
            return None
        if line.strip().startswith("{"):
            return json.loads(line)
    return None


def third_process_probe(owner_pid):
    """What a third process finds to connect to while a pair is up: on Windows every named pipe whose
    name CPython's ``Pipe()`` would give ``owner_pid`` (``pyc-<pid>-…``), opened three ways; on POSIX
    there is no name at all (a socketpair)."""
    if not IS_WINDOWS:
        return {"platform": "posix", "names": [], "opened": 0, "note": "socketpair: no address"}
    import ctypes  # pragma: no cover - Windows only
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    invalid = wintypes.HANDLE(-1).value
    try:
        names = [n for n in os.listdir("\\\\.\\pipe\\") if n.startswith(f"pyc-{owner_pid}-")]
    except OSError as exc:
        return {"platform": "windows", "list_error": f"{type(exc).__name__}: {exc}", "opened": 0, "names": []}
    attempts, opened = [], 0
    for name in names:
        for label, access in (("rw", 0xC0000000), ("r", 0x80000000), ("w", 0x40000000)):
            h = k.CreateFileW("\\\\.\\pipe\\" + name, access, 0, None, 3, 0, None)
            if h and h != invalid:
                opened += 1
                k.CloseHandle(h)
                attempts.append({"name": name, "access": label, "result": "OPENED"})
            else:
                attempts.append({"name": name, "access": label, "result": ctypes.get_last_error()})
    return {"platform": "windows", "names": names, "attempts": attempts, "opened": opened}


# ---------------------------------------------------------------------------------------------
# The main run and the companion
# ---------------------------------------------------------------------------------------------

def _child(args, timeout_s):
    res = sc.run([sys.executable, "-I", os.path.abspath(__file__), *args], timeout=timeout_s)
    obj = sc.last_json_line(res.out)
    if obj is None:
        return {"error": "no result", "rc": res.rc, "timed_out": res.timed_out, "tail": res.tail(6)}
    return obj


def timer_matrix(seconds, configs=None):
    rows = []
    for primitive, state in (configs or [(p, s) for s in STATES for p in PRIMITIVES]):
        for period in PERIODS_MS:
            rows.append(_child(["--worker", "timer", "--primitive", primitive, "--state", state,
                                "--period-ms", f"{period:.4f}", "--seconds", str(seconds)],
                               timeout_s=seconds + 120) | {"state": state, "primitive": primitive})
    return rows


def choose(rows):
    """The first configuration (product preference first) that keeps every period within bound."""
    for primitive, state in PREFERENCE:
        mine = [r for r in rows if r.get("primitive") == primitive and r.get("state") == state]
        if len(mine) == len(PERIODS_MS) and all("p99_us" in r and r["p99_us"] <= P99_BOUND_MS * 1000
                                                for r in mine):
            return primitive, state, mine
    return None


def _best(rows):
    ok = [r for r in rows if "p99_us" in r]
    return min(ok, key=lambda r: r["p99_us"]) if ok else None


def body(spike, args, log):
    rv = sc.Rendezvous(args.rendezvous) if args.rendezvous else None
    spike.metric("monotonic_clock", str(time.get_clock_info("monotonic")))
    spike.metric("perf_counter_clock", str(time.get_clock_info("perf_counter")))

    # 1. the timer matrix
    log.line("timer matrix")
    rows = timer_matrix(args.timer_seconds)
    spike.metric("timer_matrix", rows)
    opt = [r["setup"] for r in rows if r.get("state") == "optout_timer_1ms" and "setup" in r]
    if IS_WINDOWS and opt:  # pragma: no cover - Windows only
        s0 = opt[0]
        spike.check("optout_set", "SetProcessInformation(ProcessPowerThrottling) succeeds",
                    "ok" if s0.get("optout_set") else f"failed, error {s0.get('optout_set_error')}",
                    bool(s0.get("optout_set")))
        rb = s0.get("optout_readback")
        spike.check("optout_readback", f"control 0x{THROTTLE_MASK:x}, state 0 read back",
                    "unsupported (error %s)" % s0.get("optout_readback_error") if rb is None else
                    f"control 0x{rb['control']:x}, state 0x{rb['state']:x}",
                    None if rb is None else (rb["control"] == THROTTLE_MASK and rb["state"] == 0))
    chosen = choose(rows)
    best = _best(rows)
    spike.check("timers_p99_2ms", "a primitive keeps 30 Hz and 100 Hz within ±2 ms at p99",
                (f"{chosen[0]}/{chosen[1]}: " + ", ".join(f"{r['period_ms']:.1f} ms p99 {r['p99_us'] / 1000:.2f} ms"
                                                          for r in chosen[2])) if chosen else
                ("none; best " + (f"{best['primitive']}/{best['state']} {best['period_ms']:.1f} ms p99 "
                                  f"{best['p99_us'] / 1000:.2f} ms" if best else "nothing measured")),
                chosen is not None)
    chosen_cfg = (chosen[0], chosen[1]) if chosen else ("sleep", "optout_timer_1ms")

    # 2. 20 Hz next to a CPU-bound thread
    log.line("20 Hz heartbeat next to a busy thread")
    hb = _child(["--worker", "heartbeat20", "--state", chosen_cfg[1], "--seconds", str(args.heartbeat_seconds)],
                timeout_s=args.heartbeat_seconds + 120)
    spike.metric("heartbeat20", hb)
    spike.check("heartbeat_20hz_gap", "the 20 Hz timer never gaps >= 0.5 s next to a CPU-bound thread",
                f"max gap {hb.get('max_gap_s')} s over {hb.get('ticks')} ticks" if "max_gap_s" in hb else str(hb),
                "max_gap_s" in hb and hb["max_gap_s"] < HEARTBEAT_GAP_BOUND_S)

    # 3. one monotonic clock across processes
    log.line("bracket test")
    br = bracket(args.round_trips)
    spike.metric("bracket", br)
    spike.check("xproc_monotonic_bracket", "0 child stamps outside the parent's bracket",
                f"{br['outside']} of {br['round_trips']} outside (rtt p99 {br['rtt_p99_us']} us)",
                br["outside"] == 0)

    # 4. the full-pipe heartbeat
    log.line("full-pipe heartbeat")
    hbp = heartbeat_full_pipe(args.hb_calls)
    spike.metric("heartbeat_full_pipe", hbp)
    spike.check("heartbeat_full_pipe_call", "heartbeat() p99 <= 100 us and max <= 1 ms, all True, pipe full",
                f"p99 {hbp['p99_us']} us, max {hbp['max_us']} us, all True {hbp['all_true']}",
                hbp["all_true"] and hbp["p99_us"] <= HB_CALL_P99_BOUND_US and hbp["max_us"] <= HB_CALL_MAX_BOUND_US)
    spike.check("heartbeat_false_after_peer_death", "heartbeat() returns False within 100 ms after the peer dies",
                f"False after {hbp['false_after_kill_ms']} ms" if hbp["false_after_kill_ms"] is not None
                else "still True 2 s after the kill",
                hbp["false_after_kill_ms"] is not None and hbp["false_after_kill_ms"] <= HB_FALSE_BOUND_MS)

    # 5. the pre-connected IPC
    log.line("pre-connected IPC")
    other = {}

    def third(pid):
        mine = third_process_probe(pid)
        if rv is not None:
            rv.post("ipc_window", {"owner_pid": pid, "posted_ns": time.monotonic_ns()})
            other.update(rv.wait("third", ANSWER_WAIT_S) or {"error": "the companion did not answer"})
        return mine

    ipc = ipc_cases(args.handshake_s, third=third)
    if rv is not None:
        rv.post("done", {"ok": True})
    spike.metric("ipc", ipc)
    talk = ipc["talk"]
    spike.check("ipc_inherited_end_works", "two children talk over the inherited ends",
                f"ack {talk['ack']!r}, {talk['echoes']} of 50 echoes, exit codes {talk['codes']}",
                talk["ack"] == "ACK:v1" and talk["echoes"] == 50 and talk["codes"] == [0, 0])
    sil = ipc["silent"]
    # Judged on the arm link's own clock from the start of its wait (the interpreter's start-up, slow
    # on a cold school PC, is in elapsed_s and recorded only).
    waited = sil.get("timeout_s")
    spike.check("ipc_silent_child_costs_handshake_only",
                f"a silent peer ends the other side by its {args.handshake_s:.1f} s handshake deadline (exit 4)",
                f"exit {sil['code']} after waiting {waited} s ({sil['elapsed_s']} s from the spawn)",
                sil["code"] == 4 and waited is not None and args.handshake_s - 0.05 <= waited <= args.handshake_s + 0.5)
    spike.check("ipc_eof_after_peer_exit", "EOF within 100 ms after the peer exits",
                f"{ipc['eof_after_exit_ms']} ms", ipc["eof_after_exit_ms"] is not None
                and ipc["eof_after_exit_ms"] <= EOF_BOUND_MS)
    spike.check("ipc_eof_after_peer_killed", "EOF within 100 ms after the peer is killed",
                f"{ipc['eof_after_kill_ms']} ms", ipc["eof_after_kill_ms"] is not None
                and ipc["eof_after_kill_ms"] <= EOF_BOUND_MS)
    spike.info("ipc_copies_kept_contrast", "blocked" if ipc["copies_kept"]["blocked_after_peer_exit"] else "EOF seen",
               "P41's contrast: with the station's copies open a dead peer is never seen",
               expected="no EOF while the parent keeps its copies")
    same = ipc.get("third_same_user") or {}
    spike.check("ipc_nothing_to_connect_same_user", "a third process of the same user opens nothing",
                f"{same.get('opened')} opened of {len(same.get('names') or [])} name(s)",
                same.get("opened") == 0, json.dumps(same)[:3500])
    if rv is None:
        spike.info("ipc_nothing_to_connect_other_user", "not run: no second user in this context",
                   expected="the second user opens nothing")
    else:
        credible = other.get("user") == sc.COMPANION_USER and other.get("standard_user") is True
        spike.check("ipc_nothing_to_connect_other_user", f"{sc.COMPANION_USER} (standard user) opens nothing",
                    f"user {other.get('user')}, standard {other.get('standard_user')}, "
                    f"{other.get('opened')} opened of {len(other.get('names') or [])} name(s)",
                    credible and other.get("opened") == 0, json.dumps(other)[:3500])

    # 6. a minimised window (school PC)
    if args.window == "minimised":
        _minimised(spike, args, chosen_cfg, log)


def _minimised(spike, args, cfg, log):  # pragma: no cover - needs a desktop
    try:
        import tkinter
        root = tkinter.Tk()
        root.title("EduBotics spike S11 (minimised on purpose)")
        root.update()
        root.iconify()
        root.update()
    except Exception as exc:  # noqa: BLE001 - no desktop, no tkinter
        spike.check("minimised_window", "a window this process owns, minimised", f"unavailable: {exc}", False)
        return
    result = {}

    def work():
        result["rows"] = timer_matrix(args.timer_seconds, [cfg])
        result["hb"] = _child(["--worker", "heartbeat20", "--state", cfg[1], "--seconds", str(args.heartbeat_seconds)],
                              timeout_s=args.heartbeat_seconds + 120)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        root.update()                                  # keep the window responsive while minimised
        time.sleep(0.05)
    state = root.state()
    root.destroy()
    rows, hb = result.get("rows", []), result.get("hb", {})
    spike.metric("minimised", {"window_state": state, "rows": rows, "heartbeat20": hb})
    good = all("p99_us" in r and r["p99_us"] <= P99_BOUND_MS * 1000 for r in rows) and len(rows) == len(PERIODS_MS)
    spike.check("minimised_timers_p99_2ms", f"{cfg[0]}/{cfg[1]} keeps ±2 ms p99 while minimised",
                ", ".join(f"{r.get('period_ms', 0):.1f} ms p99 {r.get('p99_us', 0) / 1000:.2f} ms" for r in rows)
                + f" (window {state})", good)
    spike.check("minimised_heartbeat_gap", "the 20 Hz timer never gaps >= 0.5 s while minimised",
                f"max gap {hb.get('max_gap_s')} s", "max_gap_s" in hb and hb["max_gap_s"] < HEARTBEAT_GAP_BOUND_S)


def companion_third(args):
    """``--role third``: the harness's second user, looking for anything to connect to while the
    spike's pair is up. Writes ``third.json`` into the rendezvous; never a record of its own."""
    rv = sc.Rendezvous(args.rendezvous)
    window = rv.wait("ipc_window", args.companion_wait_s)
    tokens = sc.token_facts()
    if window is None:
        rv.post("third", {"error": "no ipc window posted", "user": tokens.user})
        return 0
    found = third_process_probe(int(window["owner_pid"]))
    found.update({"user": tokens.user, "standard_user": tokens.is_standard_user, "integrity": tokens.integrity})
    rv.post("third", found)
    return 0


def _worker_main(argv):
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--worker", required=True, choices=["timer", "heartbeat20", "ipc"])
    p.add_argument("--primitive", default="sleep")
    p.add_argument("--state", default="default")
    p.add_argument("--period-ms", type=float, default=10.0)
    p.add_argument("--seconds", type=float, default=10.0)
    p.add_argument("--role-ipc", default="")
    p.add_argument("--handle", type=int, default=-1)
    p.add_argument("--deadline", type=float, default=HANDSHAKE_S)
    p.add_argument("--linger", type=float, default=0.0)
    a = p.parse_args(argv)
    if a.worker == "timer":
        print(json.dumps(worker_timer(a.primitive, a.period_ms, a.state, a.seconds)), flush=True)
        return 0
    if a.worker == "heartbeat20":
        print(json.dumps(worker_heartbeat20(a.state, a.seconds)), flush=True)
        return 0
    return worker_ipc(a.role_ipc, a.handle, a.deadline, a.linger)


def extra_args(p):
    p.add_argument("--role", choices=["main", "third"], default="main")
    p.add_argument("--window", choices=["none", "minimised"], default="none")
    p.add_argument("--timer-seconds", type=float, default=15.0)
    p.add_argument("--heartbeat-seconds", type=float, default=60.0)
    p.add_argument("--round-trips", type=int, default=BRACKET_ROUND_TRIPS)
    p.add_argument("--hb-calls", type=int, default=HB_CALLS)
    p.add_argument("--handshake-s", type=float, default=HANDSHAKE_S)
    # The companion waits this long for the spike to reach its IPC cases (after the timer matrix).
    p.add_argument("--companion-wait-s", type=float, default=1500.0)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--worker" in argv:
        return _worker_main(argv)
    if "--role" in argv and argv[argv.index("--role") + 1] == "third":
        p = sc.parser(SPIKE, "S11 companion")
        extra_args(p)
        return companion_third(p.parse_args(argv))
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv, extra_args)


if __name__ == "__main__":
    sys.exit(main())
