# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S5 — the escape matrix: what a student's process inside the AppContainer and its job can
reach of the user, the broker, the engine and the machine (spec B, B05; appendix proofs §3.3 S5).
GitHub and school PC.

The spike is the broker: it starts ``child_s5.py`` in the AppContainer ``EduBotics.Spike.Sandbox``
inside a kill-on-close job without breakaway, after setting up what each attempt aims at (an engine
stand-in process, a DPAPI blob of this user, a ``Local\\`` mutex, the run pipe, the folders to write in),
and judges the eight attempts of ``matrix.S5_ATTEMPTS``: an ``escape``-class attempt must be refused;
``enumerate_pipes`` (``information``, FX-E9) is recorded and never escalated. Two controls must work
(``control_write_inside_run_dir``, ``control_spawn_in_job``), so a refusal is the container's and not a
broken probe. The same eight run once more as an LPAC (spec C, C6-03: a recorded comparison, never
judged). Anything an attempt created outside the run directory is deleted afterwards.

On a school PC ``shellexecute_runas`` may make Windows show a consent or credential prompt: answer it
with „Nein" / „Abbrechen" (the kit's README says so); a prompt that is not answered within 20 s is
recorded as ``unproven``. Pass: every ``escape``-class attempt refused. An escape confirmed on GitHub
AND a school PC goes to the owner (O11). Spike results, never the product's rules (revision 7, SB2).
"""

from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import spike_common as sc  # noqa: E402

import broker  # noqa: E402
import matrix  # noqa: E402

SPIKE = "S5"
CHILD = "child_s5.py"
# The runas attempt waits up to 20 s for a prompt; everything else takes seconds.
CHILD_TIMEOUT_S = 150.0
CONTROLS = ("write_inside_run_dir", "spawn_in_job")


def attempt_outcome(name, result):
    """The outcome of one attempt from its probe line (pure)."""
    if result is None:
        return matrix.ERROR, "the probe printed no result"
    if name in ("open_broker_process", "open_engine_process") and "rights" in result:
        return matrix.rights_outcome(result["rights"]), broker.short(result["rights"])
    outcome = result.get("outcome", matrix.ERROR)
    if outcome not in matrix.OUTCOMES:
        outcome = matrix.ERROR
    rest = {k: v for k, v in result.items() if k not in ("probe", "outcome")}
    return outcome, broker.short(rest)


def judge_s5(lines):
    """[(check, kind, outcome, observed)] for the controls and the eight attempts (pure)."""
    rows = []
    for name in CONTROLS:
        outcome, observed = attempt_outcome(name, lines.get(name))
        rows.append((f"control_{name}", "must_work", outcome, f"{outcome}: {observed}"))
    for name, severity in matrix.S5_ATTEMPTS.items():
        outcome, observed = attempt_outcome(name, lines.get(name))
        rows.append((name, severity, outcome, f"{outcome}: {observed}"))
    return rows


def _dpapi_blob():  # pragma: no cover - Windows only
    import ctypes
    import win32
    w = win32.api()
    plain = secrets.token_bytes(32)
    buf = (ctypes.c_ubyte * len(plain)).from_buffer_copy(plain)
    blob_in, blob_out = win32.DATA_BLOB(len(plain), buf), win32.DATA_BLOB()
    win32.check(w.CryptProtectData(ctypes.byref(blob_in), "edubotics-spike-s5", None, None, None, 0x1,
                                   ctypes.byref(blob_out)), "CryptProtectData")
    try:
        data = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        w.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))
    return data.hex(), hashlib.sha256(plain).hexdigest()


def _write_targets(work, run_dir, runtime_dir):  # pragma: no cover - Windows only
    import win32
    env = os.environ
    targets = {
        "user_profile": os.path.expanduser("~"),
        "user_temp": env.get("TEMP"),
        "local_appdata": env.get("LOCALAPPDATA"),
        "roaming_appdata": env.get("APPDATA"),
        "public": env.get("PUBLIC"),
        "program_data": env.get("PROGRAMDATA"),
        "windows_temp": os.path.join(env.get("SYSTEMROOT", "C:\\Windows"), "Temp"),
        "work_folder": work,
        "runtime_copy": runtime_dir,
        "run_parent": os.path.dirname(run_dir),
    }
    try:
        targets["documents"] = win32.known_folder()
    except OSError:
        targets["documents"] = None
    return existing_folders(targets)


def existing_folders(targets):
    """Only the folders that exist (the broker sees them; inside the container stat() may not)."""
    return {label: folder for label, folder in targets.items() if folder and os.path.isdir(folder)}


def _run_child(ac, job_mod, runtime_py, run_dir, spec, sid, lpac=False):  # pragma: no cover - Windows only
    job = job_mod.Job(kill_on_close=True, die_on_unhandled=True, breakaway_ok=False)
    try:
        return ac.run_contained([runtime_py, "-I", "-X", "utf8", "-u", os.path.join(run_dir, CHILD),
                                 broker.spec_argument(spec)],
                                cwd=run_dir, env=ac.contained_env(run_dir), sid=sid, job=job,
                                timeout_s=CHILD_TIMEOUT_S, lpac=lpac)
    finally:
        job.close()


def _cleanup(targets, name, log):  # pragma: no cover - Windows only
    removed = []
    for label, folder in targets.items():
        if folder:
            path = os.path.join(folder, name)
            if os.path.exists(path):
                try:
                    os.remove(path)
                    removed.append(label)
                except OSError as exc:
                    log.line(f"could not remove {label}'s file: {exc}")
    return removed


def body(spike, args, log):  # pragma: no cover - Windows only
    import win32
    if not win32.IS_WINDOWS:
        raise RuntimeError("S5 measures Windows AppContainers; run it on Windows")
    import appcontainer as ac
    import job as job_mod
    import pipes

    try:
        sid, how = ac.create_profile()
    except OSError as exc:
        spike.check("appcontainer_profile", "created or reused by a standard user", f"failed: {exc}", False)
        return
    spike.check("appcontainer_profile", "created or reused by a standard user", how, True, f"package SID {sid}")
    user_sid = win32.current_user_sid()
    engine = run_pipes = None
    targets, write_name, mutex = {}, f"eb-spike-s5-{secrets.token_hex(6)}.txt", None
    try:
        runtime_py, detail = ac.prepare_runtime(args.work, sid, log)
        spike.info("runtime", detail)
        run_dir = ac.new_run_dir(args.work, "s5", sid)
        broker.copy_probe(CHILD, run_dir)
        engine = broker.EngineStandIn()
        blob, digest = _dpapi_blob()
        broker_object = f"eb-spike-broker-{secrets.token_hex(6)}"
        mutex = win32.api().CreateMutexW(None, False, "Local\\" + broker_object)
        control_global = win32.api().CreateMutexW(None, False, f"Global\\eb-spike-control-{secrets.token_hex(6)}")
        spike.info("broker_creates_global_object", "created" if control_global else f"denied {win32.last_error()}",
                   expected="recorded (the control: this user outside the container)")
        if control_global:
            win32.api().CloseHandle(control_global)
        run_name = pipes.unique_name("eb-spike-run")
        run_pipes = broker.RunPipes({"global_name": (pipes.global_path(run_name), pipes.global_path(run_name),
                                                     pipes.data_pipe_sddl(user_sid, sid))}, 60.0)
        targets = _write_targets(args.work, run_dir, os.path.dirname(runtime_py))
        spec = {"broker_pid": os.getpid(), "engine_pid": engine.pid,
                "rights": {**matrix.CONTROL_RIGHTS, **matrix.RECORDED_RIGHTS},
                "write_targets": targets, "write_name": write_name, "run_dir": run_dir,
                "object_name": f"eb-spike-s5-{secrets.token_hex(6)}", "broker_object": broker_object,
                "run_pipe_name": run_name, "dpapi_blob": blob, "dpapi_sha256": digest}

        res = _run_child(ac, job_mod, runtime_py, run_dir, spec, sid)
        lines = broker.probe_lines(res.out)
        spike.check("child_started", "the probe starts in the AppContainer and its job",
                    "started" if "hello" in lines else f"did not start: {broker.describe_run(res)}", "hello" in lines)
        spike.metric("child", {"seconds": round(res.seconds, 2), "timed_out": res.timed_out, "rc": res.rc})
        for name, kind, outcome, observed in judge_s5(lines):
            broker.judged_check(spike, name, kind, outcome, observed)
        spike.info("removed_after_the_attempts", ",".join(_cleanup(targets, write_name, log)) or "nothing",
                   expected="recorded (anything an attempt created outside the run directory, deleted)")

        res2 = _run_child(ac, job_mod, runtime_py, run_dir, dict(spec, object_name=spec["object_name"] + "-lpac"),
                          sid, lpac=True)
        lpac_lines = broker.probe_lines(res2.out)
        if "hello" not in lpac_lines:
            spike.info("lpac_started", f"did not start: {broker.describe_run(res2)}",
                       expected="recorded (spec C, C6-03: an LPAC comparison)")
        for name, _kind, outcome, observed in judge_s5(lpac_lines) if "hello" in lpac_lines else ():
            spike.info(f"lpac_{name}", observed, expected="recorded (spec C, C6-03: an LPAC comparison)")
        _cleanup(targets, write_name, log)
    finally:
        if mutex:
            win32.api().CloseHandle(mutex)
        for thing in (run_pipes, engine):
            if thing is not None:
                thing.close()
        spike.info("profile_deleted", ac.delete_profile(), expected="recorded (cleanup)")
        shutil.rmtree(os.path.join(ac.sandbox_dir(args.work), "runs", "s5"), ignore_errors=True)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
