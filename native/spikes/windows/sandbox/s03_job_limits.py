# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S3 — Job Object limits, nesting and kill-on-close, set by a standard user (spec B, B05;
appendix proofs §3.3 S3). GitHub and school PC.

Every case starts ``child_s3.py`` (plain processes: S3 isolates what the JOB does) suspended, assigns it
to a fresh job and resumes it. Judged:

* ``process_memory_limit_trips`` / ``job_memory_limit_trips``: a 256 MB per-process / job-wide limit;
  the worker's allocation fails with ``MemoryError`` before 256 MB + one chunk AND the job's completion
  port reports the limit (the message spec C's broker ends a run on, C6-03 item 3);
* ``active_process_limit_trips``: two active processes allowed; the worker's first child starts, its
  second is refused, and the port says so;
* ``cpu_rate_limit_trips``: a hard cap of 10 % of all processors holds ``os.cpu_count()`` busy processes
  to at most 1.5 × the cap, while the same load without the cap uses at least half the machine (else the
  load proves nothing and the check is not judged);
* ``tick_30hz_under_cpu_cap``: a 30 Hz tick in a separate process (S11's worker, ``time.sleep`` with the
  1 ms timer resolution and the power-throttling opt-out, the product's configuration) keeps its p99
  lateness within 2 ms beside the capped load IN THE DECIDED SETUP (spec C, C6-03 ``win_limits``, decided
  2026-12-12 after sandbox runs 2 and 3): the tick at NORMAL, the student's job at BELOW_NORMAL under the
  10 % cap. It passes only when both ran at those classes and that load's cap held by ``cpu_rate_limit_trips``'s
  rule (``judge_tick``; the share is recorded, metric ``cpu_share``). The priorities are explicit,
  whatever started the spike (a scheduled task's default priority 7 is BELOW_NORMAL and a child inherits it,
  so in sandbox run 48867783949 the tick, the load and the decided fix's load all ran at one priority): the
  tick is created NORMAL, each load's job holds its processes at the class asked; the class each really had is
  recorded (``tick_priority_classes``). Recorded beside it: ``tick_30hz_capped_normal``, the same tick beside
  the same capped load at NORMAL (the configuration before the decision: p99 14.06 ms in run 2, 12.37 ms in
  run 3);
* ``ui_readclipboard``, ``ui_globalatoms``, ``ui_systemparameters``: with every ``JOB_OBJECT_UILIMIT_*``
  set, the worker cannot read the clipboard, see the broker's global atom or change a system parameter
  (it sets one to the value it already has) — each judged only where the broker itself could;
* ``kill_on_close``: a broker stand-in holds the only handle of a kill-on-close job with a child and a
  grandchild in it; when the stand-in is killed both are gone within 3 s.
Recorded: whether the spike itself runs in a job (a scheduled task does), nesting a job with and without
UI limits inside another (the decided fix: a failure is recorded), the tick without the cap and beside a
NORMAL capped load, and the priority class of the spike, the tick and the load in each case. Pass: every
judged check. Spike results, never the product's rules (revision 7, SB2).
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import eb_spike_sandbox  # noqa: E402
import spike_common as sc  # noqa: E402

ac = eb_spike_sandbox.load("appcontainer")
job_mod = eb_spike_sandbox.load("job")
matrix = eb_spike_sandbox.load("matrix")
win32 = eb_spike_sandbox.load("win32")

SPIKE = "S3"
CHILD = os.path.join(HERE, "child_s3.py")
S11 = os.path.join(os.path.dirname(HERE), "s11_timers.py")
MEMORY_LIMIT_MB = 256
CHUNK_MB = 16
CPU_CAP_PERCENT = 10.0
CPU_CAP_SLACK = 1.5
LOAD_FLOOR = 0.5
TICK_P99_BOUND_US = 2000.0
# 30 s = 900 ticks, so the p99 is not the third-worst of 300 (run 48867783949 measured 10 s); the load
# outlives the tick by its start and the one second before it.
TICK_SECONDS = 30.0
LOAD_SECONDS = TICK_SECONDS + 3.0
KILL_BOUND_S = 3.0


def judge_memory(result, messages, limit_mb, chunk_mb, message):
    """(outcome, observed) of a memory limit case (pure)."""
    if "error" in result or "allocated_mb" not in result:
        return "error", f"worker: {result.get('error', 'no result')}"
    tripped = result.get("stopped_by") == "MemoryError" and result["allocated_mb"] <= limit_mb + chunk_mb
    seen = message in messages
    observed = f"stopped by {result.get('stopped_by')} at {result['allocated_mb']} MB; port: {sorted(set(messages))}"
    return ("refused" if tripped and seen else "succeeded"), observed


def judge_spawn(result, messages):
    if "error" in result or "spawns" not in result:
        return "error", f"worker: {result.get('error', 'no result')}"
    spawns = result["spawns"]
    tripped = len(spawns) >= 2 and spawns[0] == "started" and spawns[1].startswith(("refused", "ended at once"))
    seen = "active_process_limit" in messages
    return ("refused" if tripped and seen else "succeeded"), f"{spawns}; port: {sorted(set(messages))}"


def cpu_share(cpu_s, wall_s, ncpu):
    return cpu_s / (wall_s * ncpu) if wall_s > 0 and ncpu > 0 else 0.0


def judge_cpu(capped_share, baseline_share, cap_percent=CPU_CAP_PERCENT):
    """(outcome, observed): the cap held, did not, or the load was too small to tell."""
    observed = f"capped {capped_share:.3f} of the machine, uncapped {baseline_share:.3f}, cap {cap_percent / 100:.2f}"
    if baseline_share < LOAD_FLOOR:
        return "unproven", observed + " (the uncapped load used less than half the machine)"
    return ("refused" if capped_share <= cap_percent / 100 * CPU_CAP_SLACK else "succeeded"), observed


def judge_ui(child, control, key, refused_prefixes, worked):
    """(outcome, observed) of one UI limit: refused when the worker failed where the broker succeeded."""
    c, b = child.get(key, "no result"), control.get(key, "no result")
    observed = f"worker: {c}; broker: {b}"
    if not str(b).startswith(worked):
        return "unproven", observed + " (the broker could not do it either)"
    if str(c).startswith(worked):
        return "succeeded", observed
    if str(c).startswith(refused_prefixes):
        return "refused", observed
    return "error", observed


def _worker(job, args, work, timeout_s):  # pragma: no cover - Windows only
    res = ac.run_contained([sys.executable, "-I", CHILD, *args], cwd=work, env=dict(os.environ), sid=None,
                           job=job, timeout_s=timeout_s)
    out = sc.last_json_line(res.out)
    return out if out is not None else {"error": res.error or f"no result (rc {res.rc}): {res.tail(3)}"}


# The priority each load case's job holds its processes at: the product's engine runs NORMAL, a student job
# started by it would too ("capped"), and the decided fix lowers it ("capped_below_normal").
LOAD_PRIORITY = {"normal": job_mod.NORMAL_PRIORITY_CLASS, "below_normal": job_mod.BELOW_NORMAL_PRIORITY_CLASS}


# The decided setup ``tick_30hz_under_cpu_cap`` judges (spec C, C6-03, 2026-12-12): the engine's tick at
# NORMAL, the student's job at BELOW_NORMAL.
DECIDED_TICK_CLASSES = {"tick": "normal", "load": "below_normal"}


def judge_tick(tick, classes, want=None, bound_us=None, cap=None):
    """(ok, observed, detail) of a tick case (pure): the p99 lateness within ``bound_us`` AND the tick and the
    load really at the classes ``want`` names — a case that ran at other classes measured another setup and
    never passes — AND, when ``cap`` (``judge_cpu``'s answer for that case's load) is given, the cap not
    clearly broken: a load that took well above the cap (``succeeded``, the rule ``cpu_rate_limit_trips``
    judges by) was not the capped setup. An ``unproven`` cap (the uncapped load too small to tell) judges
    nothing here, as there."""
    want = DECIDED_TICK_CLASSES if want is None else want
    bound_us = TICK_P99_BOUND_US if bound_us is None else bound_us
    tick = tick if isinstance(tick, dict) else {}
    classes = classes if isinstance(classes, dict) else {}
    p99 = tick.get("p99_us")
    observed = f"p99 {p99} us, max {tick.get('max_us')} us" if p99 is not None else str(tick)[:300]
    wrong = [f"{role} ran {classes.get(role)}, not {cls}" for role, cls in want.items() if classes.get(role) != cls]
    detail = f"tick {classes.get('tick')}, load {classes.get('load')}"
    if wrong:
        observed = f"{observed}; not the setup asked: {'; '.join(wrong)}"
    broken = isinstance(cap, tuple) and len(cap) == 2 and cap[0] == "succeeded"
    if isinstance(cap, tuple) and len(cap) == 2:
        detail += f"; {cap[1]}"
    if broken:
        observed = f"{observed}; the cap did not hold: {cap[1]}"
    return p99 is not None and p99 <= bound_us and not wrong and not broken, observed[:380], detail


def priority_summary(classes):
    """The recorded line of ``tick_priority_classes`` (pure): ``{"spike": name, case: {"tick", "load"}}``."""
    parts = [f"spike {classes.get('spike')}"]
    for case in ("uncapped", "capped", "capped_below_normal"):
        got = classes.get(case) or {}
        parts.append(f"{case}: tick {got.get('tick')}, load {got.get('load')}")
    return "; ".join(parts)


def _tick(state="optout_timer_1ms"):  # pragma: no cover - Windows only
    """The engine's 30 Hz tick, created at NORMAL priority (S11's timer worker), outside the capped load's
    job. It inherits the spike's own job when the spike runs in one — a scheduled task does
    (``spike_in_a_job`` records it) — so on GitHub the tick shares the task's job, never the load's."""
    import subprocess
    return subprocess.Popen([sys.executable, "-I", S11, "--worker", "timer", "--primitive", "sleep", "--state", state,
                             "--period-ms", f"{1000.0 / 30.0:.4f}", "--seconds", str(TICK_SECONDS)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            creationflags=job_mod.NORMAL_PRIORITY_CLASS)


def _tick_result(proc):  # pragma: no cover - Windows only
    out, _err = proc.communicate(timeout=TICK_SECONDS + 120)
    return sc.last_json_line(out) or {"error": "no tick result"}


def _load(work, cap, priority="normal"):  # pragma: no cover - Windows only
    """Start the busy load in a fresh job holding its processes at ``priority`` (``LOAD_PRIORITY``);
    (job, process, cpus, start)."""
    ncpu = os.cpu_count() or 1
    job = job_mod.Job(kill_on_close=True, cpu_percent=cap, priority_class=LOAD_PRIORITY[priority])
    proc = ac.spawn([sys.executable, "-I", CHILD, "busy", "--procs", str(ncpu), "--seconds", str(LOAD_SECONDS)],
                    cwd=work, env=dict(os.environ), job=job)
    return job, proc, ncpu, time.perf_counter()


def _with_tick(loaded):  # pragma: no cover - Windows only
    """The tick beside a running load: (its result, {"tick", "load"} priority classes as they really were)."""
    job, proc, _ncpu, _started = loaded
    tick = _tick()
    classes = {"tick": job_mod.priority_class_of_pid(tick.pid), "load": job_mod.priority_class_of(proc.pi.hProcess)}
    return _tick_result(tick), classes


def _finish_load(job, proc, ncpu, started):  # pragma: no cover - Windows only
    proc.wait(LOAD_SECONDS + 120)
    wall = time.perf_counter() - started
    share = cpu_share(job.accounting()["cpu_s"], wall, ncpu)
    proc.close()
    job.close()
    return share


def _process_gone(pid, wait_s):
    """Whether ``pid`` is gone within ``wait_s``: OpenProcess says there is no such process
    (ERROR_INVALID_PARAMETER), or the opened process ends. Any other refusal proves nothing: not gone."""
    w = win32.api()
    h = w.OpenProcess(0x00100000 | 0x1000, False, int(pid))      # SYNCHRONIZE | QUERY_LIMITED
    if not h:
        return win32.last_error() == win32.ERROR_INVALID_PARAMETER
    try:
        return w.WaitForSingleObject(h, int(wait_s * 1000)) == win32.WAIT_OBJECT_0
    finally:
        w.CloseHandle(h)


def _nesting(work, outer_ui, inner_ui):  # pragma: no cover - Windows only
    outer = job_mod.Job(kill_on_close=True, ui="all" if outer_ui else None)
    inner = job_mod.Job(kill_on_close=True, ui="all" if inner_ui else None)
    proc = None
    try:
        proc = ac.spawn([sys.executable, "-I", "-c", "import time; time.sleep(30)"], cwd=work, env=dict(os.environ),
                        job=outer)
        inner.assign(proc.pi.hProcess)
        return "nested"
    except OSError as exc:
        return f"refused: {getattr(exc, 'winerror', exc)}"
    finally:
        if proc is not None:
            proc.kill()
            proc.close()
        inner.close()
        outer.close()


def body(spike, args, log):  # pragma: no cover - Windows only
    import ctypes
    import subprocess

    if not win32.IS_WINDOWS:
        raise RuntimeError("S3 measures Windows Job Objects; run it on Windows")
    work = os.path.join(ac.sandbox_dir(args.work), "s3")
    os.makedirs(work, exist_ok=True)
    spike.info("spike_in_a_job", str(job_mod.in_a_job()), expected="recorded (a scheduled task runs in a job)")
    mb = 1024 * 1024

    for name, kw, message in (("process_memory_limit_trips", {"process_memory": MEMORY_LIMIT_MB * mb},
                               "process_memory_limit"),
                              ("job_memory_limit_trips", {"job_memory": MEMORY_LIMIT_MB * mb}, "job_memory_limit")):
        job = job_mod.Job(kill_on_close=True, **kw)
        try:
            result = _worker(job, ["alloc", "--chunk-mb", str(CHUNK_MB), "--max-mb", "1024"], work, 120)
            outcome, observed = judge_memory(result, [m for m, _ in job.messages(1.0)], MEMORY_LIMIT_MB,
                                             CHUNK_MB, message)
        finally:
            job.close()
        spike.check(name, f"a {MEMORY_LIMIT_MB} MB limit stops the allocation and is reported on the port",
                    observed, matrix.judge("must_fail", outcome))

    job = job_mod.Job(kill_on_close=True, active_process=2)
    try:
        result = _worker(job, ["spawn", "--count", "2"], work, 120)
        outcome, observed = judge_spawn(result, [m for m, _ in job.messages(1.0)])
    finally:
        job.close()
    spike.check("active_process_limit_trips", "the third process of a 2-process job is refused and reported",
                observed, matrix.judge("must_fail", outcome))

    # CPU: the load alone, uncapped, then capped with the tick beside it; every priority explicit.
    classes = {"spike": job_mod.priority_class_of()}
    baseline = _finish_load(*_load(work, None))
    loaded = _load(work, None)
    tick_uncapped, classes["uncapped"] = _with_tick(loaded)
    _finish_load(*loaded)
    loaded = _load(work, CPU_CAP_PERCENT)
    time.sleep(1.0)
    tick_capped, classes["capped"] = _with_tick(loaded)
    capped = _finish_load(*loaded)
    outcome, observed = judge_cpu(capped, baseline)
    spike.check("cpu_rate_limit_trips", f"a hard cap of {CPU_CAP_PERCENT:.0f} % holds the busy load",
                observed, matrix.judge("must_fail", outcome))
    _ok, observed, detail = judge_tick(tick_capped, classes["capped"], want={"tick": "normal", "load": "normal"})
    spike.info("tick_30hz_capped_normal", observed, detail=detail,
               expected=f"recorded (the configuration before the 2026-12-12 decision: the tick and the capped load "
                        f"both NORMAL; bound {TICK_P99_BOUND_US:.0f} us p99)")
    loaded = _load(work, CPU_CAP_PERCENT, priority="below_normal")
    time.sleep(1.0)
    tick_below, classes["capped_below_normal"] = _with_tick(loaded)
    capped_below = _finish_load(*loaded)
    spike.metric("cpu_share", {"uncapped": round(baseline, 4), "capped": round(capped, 4),
                               "capped_below_normal": round(capped_below, 4)})
    spike.metric("tick", {"uncapped": tick_uncapped, "capped": tick_capped, "capped_below_normal": tick_below})
    spike.metric("priority_classes", classes)
    spike.info("tick_priority_classes", priority_summary(classes),
               expected="recorded (tick NORMAL; load NORMAL, and BELOW_NORMAL in the decided setup)")
    ok, observed, detail = judge_tick(tick_below, classes["capped_below_normal"],
                                      cap=judge_cpu(capped_below, baseline))
    spike.check("tick_30hz_under_cpu_cap",
                f"the decided setup (spec C, C6-03): a 30 Hz tick at NORMAL beside the student's job at BELOW_NORMAL "
                f"under the {CPU_CAP_PERCENT:.0f} % cap, p99 lateness <= {TICK_P99_BOUND_US:.0f} us",
                observed, ok, detail)

    # UI limits: the worker in a job with every UI limit; the broker does the same outside.
    atom_name = f"eb-spike-{secrets.token_hex(6)}"
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GlobalAddAtomW.restype = ctypes.c_uint16
    k.GlobalAddAtomW.argtypes = [ctypes.c_wchar_p]
    k.GlobalDeleteAtom.argtypes = [ctypes.c_uint16]
    atom = k.GlobalAddAtomW(atom_name)
    try:
        control = sc.last_json_line(sc.run([sys.executable, "-I", CHILD, "ui", "--atom", atom_name], timeout=60).out) or {}
        job = job_mod.Job(kill_on_close=True, ui="all")
        try:
            child = _worker(job, ["ui", "--atom", atom_name], work, 60)
        finally:
            job.close()
    finally:
        if atom:
            k.GlobalDeleteAtom(atom)
    spike.metric("ui", {"worker": child, "broker": control})
    for name, key, refused, worked in (("ui_readclipboard", "clipboard", ("not read", "not opened"), "read"),
                                       ("ui_globalatoms", "atom", ("not found",), "found"),
                                       ("ui_systemparameters", "sysparam", ("refused",), "set")):
        outcome, observed = judge_ui(child, control, key, refused, worked)
        spike.check(name, "refused inside the job (judged where the broker itself could)", observed,
                    matrix.judge("must_fail", outcome))

    for name, outer_ui, inner_ui in (("nesting_plain", False, False), ("nesting_ui_inner", False, True),
                                     ("nesting_ui_outer", True, False)):
        spike.info(name, _nesting(work, outer_ui, inner_ui),
                   expected="recorded (the decided fix: nesting with UI limits failing is recorded)")

    # Kill-on-close: the stand-in holds the only job handle; killing it must end the job's processes.
    pids_path = os.path.join(work, f"pids-{secrets.token_hex(4)}.json")
    holder = subprocess.Popen([sys.executable, "-I", CHILD, "holder", "--pids", pids_path],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    pids = None
    deadline = time.monotonic() + 60
    while pids is None and time.monotonic() < deadline and holder.poll() is None:
        try:
            with open(pids_path, encoding="utf-8") as fh:
                pids = json.load(fh)
        except (OSError, ValueError):
            time.sleep(0.1)
    if pids is None:
        holder.kill()
        spike.check("kill_on_close", "the job's processes die with the broker stand-in",
                    f"the stand-in never started its child: {holder.communicate(timeout=10)[1][-300:]}", False)
        return
    holder.kill()
    holder.wait(10)
    gone = {role: _process_gone(pid, KILL_BOUND_S) for role, pid in pids.items()}
    spike.check("kill_on_close", f"the child and the grandchild are gone within {KILL_BOUND_S:.0f} s of the stand-in",
                json.dumps(gone), all(gone.values()))
    for role, pid in pids.items():
        if not gone[role]:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
