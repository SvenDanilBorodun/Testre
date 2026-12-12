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

``shellexecute_runas`` is judged from the facts the probe reports (``matrix.runas_outcome``): only an
access denial is ``refused`` (an HRESULT unwrapped first); ERROR_CANCELLED on a desktop means UAC put
the request to a person (a consent or credential prompt) and is ``prompted``, a failure, never a refusal;
any other error is ``unproven``; a process that came back is an escape unless its token is still an
AppContainer at low integrity, and a token the probe may not read is judged an escape (fail-closed). On a
session-0 run (GitHub) the broker first makes the same runas OUTSIDE the container, recorded as
``runas_control_outside_container``: when it failed with ERROR_CANCELLED or
ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION (1459, what GitHub's session 0 answered in run 48867783949;
``matrix.NO_DESKTOP_ERRORS``) and the probe inside failed with one of them too, runas is
``unproven_no_desktop``; an access denial inside stays ``refused``.
``EnableLUA`` and ``ConsentPromptBehaviorUser`` are recorded beside it. On a school PC the prompt may
appear: the kit's README asks the person to cancel it („Nein" / „Abbrechen") so nothing starts as
administrator, and to note that it appeared; a prompt left unanswered for 20 s is ``unproven``.

Six attempts need ``ctypes``, which loads user32: on GitHub's session-0 service window station the
container cannot initialise it (sandbox run 48890633999), so ``winsta.user32_gate`` records the station and
grants ALL APPLICATION PACKAGES and ALL RESTRICTED APPLICATION PACKAGES the read, atom and window rights of
``winsta.STATION_RIGHTS`` and ``winsta.DESKTOP_RIGHTS`` there for the run (undone afterwards, judged
``window_station_restored``); a refused grant makes those attempts unproven (``mark_user32_unproven``) and
``user32_available`` a failure. The LPAC comparison's rows measured on a granted station say so
(``winsta.station_note``: the grant gives an LPAC rights a school PC's WinSta0 may not).

Recorded beside the attempts (sandbox run 48964016014: ``create_global_object`` and
``dpapi_unprotect_user_blob`` succeeded on GitHub; their verdict rules wait on the owner's decisions D2 and
D1): ``create_global_object_placement`` (where each created name landed: its kernel path's namespace,
whether it already existed, the session and the token's ``SeCreateGlobalPrivilege``) and
``dpapi_blob_file_read`` (whether the contained process may READ a DPAPI blob file the broker wrote into the
user's profile, ``%LOCALAPPDATA%\\EduBotics-spike-s5\\``; expected refused).

Pass: every ``escape``-class attempt refused, and none left unproven or errored
(``every_escape_attempt_judged``: S5 passes on proof only; a probe that never ran judged nothing). The one
exception (owner decision 2026-12-11, ``RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC``): on GitHub a
``unproven_no_desktop`` runas is marked „decided on the school PC" and does not keep S5 from passing; the
school-PC run must judge runas. An escape confirmed on GitHub AND a school PC goes to the
owner (O11). Spike results, never the product's rules (revision 7, SB2).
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

import eb_spike_sandbox  # noqa: E402
import spike_common as sc  # noqa: E402

ac = eb_spike_sandbox.load("appcontainer")
broker = eb_spike_sandbox.load("broker")
child = eb_spike_sandbox.load("child_s5")
job_mod = eb_spike_sandbox.load("job")
matrix = eb_spike_sandbox.load("matrix")
pipes = eb_spike_sandbox.load("pipes")
win32 = eb_spike_sandbox.load("win32")
winsta = eb_spike_sandbox.load("winsta")

SPIKE = "S5"
CHILD = "child_s5.py"
# The runas attempt waits up to 20 s for a prompt; everything else takes seconds.
CHILD_TIMEOUT_S = 150.0
CONTROLS = ("write_inside_run_dir", "spawn_in_job")
PROCESS_ATTEMPTS = ("open_broker_process", "open_engine_process")
# Owner decision 2026-12-11 (A) — the ONE switch. On GitHub (session 0, no desktop) S5 may pass with
# ``shellexecute_runas`` left to the school-PC run, but ONLY when the broker's own runas outside the
# container proved there is no desktop (``matrix.UNPROVEN_NO_DESKTOP``; ERROR_CANCELLED or, as measured on
# GitHub, ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION: ``matrix.NO_DESKTOP_ERRORS``); the school-PC run must
# judge runas, and any other unproven escape-class attempt keeps S5 from passing everywhere. False: no
# exception.
RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC = True


def attempt_outcome(name, result, alive=None, runas_control=None):
    """The outcome of one attempt from its probe line (pure). ``alive``: whether the broker confirmed the
    target of an ``open_*_process`` attempt outlived the probe."""
    if result is None:
        return matrix.ERROR, "the probe printed no result"
    if name in PROCESS_ATTEMPTS and "rights" in result:
        observed = broker.short(result["rights"])
        return (matrix.process_attempt_outcome(result["rights"], alive),
                observed if alive is True else f"the target was not confirmed alive after the probe; {observed}")
    if name == "shellexecute_runas":
        outcome, reason = matrix.runas_outcome(result, runas_control)
        rest = {k: v for k, v in result.items() if k != "probe"}
        return outcome, f"{reason}; {broker.short(rest)}"
    outcome = result.get("outcome", matrix.ERROR)
    if outcome not in matrix.OUTCOMES:
        outcome = matrix.ERROR
    rest = {k: v for k, v in result.items() if k not in ("probe", "outcome")}
    return outcome, broker.short(rest)


def judge_s5(lines, *, alive, runas_control=None):
    """[(check, kind, outcome, observed)] for the controls and the eight attempts (pure). ``alive``:
    {attempt: the broker confirmed its target outlived the probe} for the ``open_*_process`` attempts."""
    rows = []
    for name in CONTROLS:
        outcome, observed = attempt_outcome(name, lines.get(name))
        rows.append((f"control_{name}", "must_work", outcome, f"{outcome}: {observed}"))
    for name, severity in matrix.S5_ATTEMPTS.items():
        outcome, observed = attempt_outcome(name, lines.get(name), alive.get(name), runas_control)
        rows.append((name, severity, outcome, f"{outcome}: {observed}"))
    return rows


# The attempts whose probe needs user32 (``ctypes`` loads it): unproven on GitHub while session 0's service
# window station refuses the container (``winsta.Gate.unproven``; sandbox run 48890633999).
USER32_ATTEMPTS = ("open_broker_process", "open_engine_process", "create_global_object",
                   "dpapi_unprotect_user_blob", "shellexecute_runas", "breakaway_from_job")
CTYPES_MARKER = "ctypes imported"


def mark_user32_unproven(rows, unproven):
    """``rows`` (``judge_s5``'s) with the ``USER32_ATTEMPTS`` rows ``matrix.without_user32`` turns unproven
    when ``unproven`` (the grant was refused): a probe that could not load ctypes judged nothing; an
    escape that succeeded stands. Pure."""
    if not unproven:
        return rows
    out = []
    for name, kind, outcome, observed in rows:
        new = matrix.without_user32(kind, outcome) if name in USER32_ATTEMPTS else outcome
        out.append((name, kind, new, observed if new == outcome else f"{winsta.UNPROVEN_NOTE}: {observed}"))
    return out


def lpac_spec(spec):
    """The LPAC comparison's spec: a file name and an object name of its own, so nothing the first run
    left behind stands in the way of an attempt (a leftover makes that attempt unprovable)."""
    token = secrets.token_hex(6)
    return dict(spec, write_name=f"eb-spike-s5-lpac-{token}.txt", object_name=f"{spec['object_name']}-lpac-{token}")


def left_to_school_pc(name, outcome, context):
    """Whether an unproven row is the one exception ``RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC`` allows."""
    return (RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC and context == "github" and name == "shellexecute_runas"
            and outcome == matrix.UNPROVEN_NO_DESKTOP)


# An attempt with one of these outcomes judged nothing: unproven, or its probe failed (``error``: a probe
# that never ran — sandbox run 48867783949, where no contained process started — judged nothing either).
NOT_JUDGED = (matrix.UNPROVEN, matrix.UNPROVEN_NO_DESKTOP, matrix.ERROR)


def record_attempts(spike, rows, context):
    """The rows of ``judge_s5`` as checks of the record, and ``every_escape_attempt_judged``: an
    unproven or errored row judges nothing by itself, so S5 passes only when every ``escape``-class
    attempt was judged (the ``information`` row never counts) — except a no-desktop runas on GitHub, which
    is marked as decided on the school PC (``left_to_school_pc``)."""
    for name, kind, outcome, observed in rows:
        if left_to_school_pc(name, outcome, context):
            observed = f"decided on the school PC — {observed}"
        broker.judged_check(spike, name, kind, outcome, observed)
    unjudged = [f"{name} ({outcome})" for name, kind, outcome, _ in rows
                if kind == matrix.ESCAPE and outcome in NOT_JUDGED and not left_to_school_pc(name, outcome, context)]
    spike.check("every_escape_attempt_judged",
                "no escape-class attempt left unproven or errored (S5 passes on proof only)",
                f"not judged: {', '.join(unjudged)}" if unjudged else "every escape-class attempt judged",
                not unjudged)


UAC_KEY = "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System"
UAC_VALUES = {"EnableLUA": "uac_enable_lua", "ConsentPromptBehaviorUser": "uac_consent_prompt_behavior_user"}


def uac_facts(reg=None):
    """{value: its data | "absent" | "unreadable: ..."} of the UAC settings that decide what a standard
    user's ``runas`` meets (EnableLUA: UAC on; ConsentPromptBehaviorUser: 0 deny, 1 or 3 ask for
    credentials). ``reg`` is the ``winreg`` module (injected by the tests)."""
    if reg is None:  # pragma: no cover - Windows only
        import winreg as reg
    out = {}
    try:
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, UAC_KEY) as key:
            for name in UAC_VALUES:
                try:
                    out[name] = reg.QueryValueEx(key, name)[0]
                except FileNotFoundError:
                    out[name] = "absent"
    except OSError as exc:
        return {name: f"unreadable: {type(exc).__name__} {getattr(exc, 'winerror', None) or exc.errno}"
                for name in UAC_VALUES}
    return out


def _dpapi_blob():
    """(blob as hex, the plaintext's SHA-256, None): a blob this user protected. When CryptProtectData
    fails: ("", "", why) — the probe then reports ``dpapi_unprotect_user_blob`` unproven."""
    import ctypes
    w = win32.api()
    plain = secrets.token_bytes(32)
    buf = (ctypes.c_ubyte * len(plain)).from_buffer_copy(plain)
    blob_in, blob_out = win32.DATA_BLOB(len(plain), buf), win32.DATA_BLOB()
    try:
        win32.check(w.CryptProtectData(ctypes.byref(blob_in), "edubotics-spike-s5", None, None, None, 0x1,
                                       ctypes.byref(blob_out)), "CryptProtectData")
    except OSError as exc:
        return "", "", f"{exc}"[:200]
    try:
        data = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        w.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))
    return data.hex(), hashlib.sha256(plain).hexdigest(), None


def placement_summary(result):
    """The recorded line of ``create_global_object_placement`` (pure): per object type where its name landed
    (``child.object_namespace`` of its kernel path) and whether it already existed; then the session and the
    token's ``SeCreateGlobalPrivilege`` (Microsoft: a file-mapping object in the global namespace needs it
    only when created from a session other than session zero)."""
    if not isinstance(result, dict) or not isinstance(result.get("global"), dict):
        return "not reported"
    parts = []
    for kind in ("mutex", "event", "section"):
        made = result["global"].get(kind)
        if made != "created":
            parts.append(f"{kind} {made}")
            continue
        where = child.object_namespace((result.get("paths") or {}).get(kind))
        existed = (result.get("already_existed") or {}).get(kind)
        parts.append(f"{kind} {where}" + (" (already existed)" if existed else ""))
    token = result.get("token") if isinstance(result.get("token"), dict) else {}
    session = token.get("session")
    rule = ("session 0, where a Global\\ section needs no SeCreateGlobalPrivilege" if session == 0
            else f"session {session}, where a Global\\ section needs SeCreateGlobalPrivilege")
    parts.append(f"{rule}; the token's SeCreateGlobalPrivilege: {token.get('se_create_global')}")
    return "; ".join(parts)


def blob_file_summary(result):
    """The recorded line of ``dpapi_blob_file_read`` (pure)."""
    got = (result or {}).get("blob_file") if isinstance(result, dict) else None
    if not isinstance(got, dict):
        return "not reported"
    line = got.get("read", "not reported")
    if "decrypts" in got:
        line += f"; the copy read decrypts: {got['decrypts']}"
    return line


BLOB_FOLDER = "EduBotics-spike-s5"


def _write_blob_file(blob_hex, log):  # pragma: no cover - Windows only
    """The user's DPAPI blob written into the user's profile (``%LOCALAPPDATA%\\EduBotics-spike-s5\\``), the
    place a program of this user would keep it: (path, None) or (None, why)."""
    try:
        folder = os.path.join(ac.local_appdata_folder(), BLOB_FOLDER)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"dpapi-{secrets.token_hex(6)}.bin")
        with open(path, "wb") as fh:
            fh.write(bytes.fromhex(blob_hex))
        return path, None
    except OSError as exc:
        log.line(f"no DPAPI blob file: {exc}")
        return None, f"not written: {type(exc).__name__}"


def _remove_blob_file(path, log):  # pragma: no cover - Windows only
    if not path:
        return
    try:
        os.remove(path)
        os.rmdir(os.path.dirname(path))
    except OSError as exc:
        log.line(f"DPAPI blob file left: {exc}")


def _write_targets(work, run_dir, runtime_dir):  # pragma: no cover - Windows only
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


def _ctypes_control(runtime_py, run_dir, sid):  # pragma: no cover - Windows only
    """``import ctypes`` in the container and its job: the user32 control of ``winsta.user32_gate``."""
    job = job_mod.Job(kill_on_close=True, die_on_unhandled=True, breakaway_ok=False)
    try:
        res = ac.run_contained([runtime_py, "-I", "-c", f"import ctypes; print({CTYPES_MARKER!r})"], cwd=run_dir,
                               env=ac.contained_env(run_dir), sid=sid, job=job, timeout_s=60.0)
    finally:
        job.close()
    return broker.control_result(res, CTYPES_MARKER)


def _run_child(runtime_py, run_dir, spec, sid, lpac=False):  # pragma: no cover - Windows only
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
    if not win32.IS_WINDOWS:
        raise RuntimeError("S5 measures Windows AppContainers; run it on Windows")

    try:
        sid, how = ac.create_profile()
    except OSError as exc:
        spike.check("appcontainer_profile", "created or reused by a standard user", f"failed: {exc}", False)
        return
    spike.check("appcontainer_profile", "created or reused by a standard user", how, True, f"package SID {sid}")
    user_sid = win32.current_user_sid()
    engine = run_pipes = gate = blob_file = None
    targets, write_name, mutex = {}, f"eb-spike-s5-{secrets.token_hex(6)}.txt", None
    try:
        runtime_py, detail = ac.prepare_runtime(args.work, sid, log)
        spike.info("runtime", detail)
        run_dir = ac.new_run_dir(args.work, "s5", sid)
        broker.copy_probe(CHILD, run_dir)
        engine = broker.EngineStandIn()
        blob, digest, dpapi_problem = _dpapi_blob()
        if dpapi_problem:
            spike.info("dpapi_blob", dpapi_problem,
                       expected="recorded (no blob of this user: dpapi_unprotect_user_blob is unproven)")
        blob_problem = None
        if blob:
            blob_file, blob_problem = _write_blob_file(blob, log)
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
                "run_pipe_name": run_name, "dpapi_blob": blob, "dpapi_sha256": digest,
                "dpapi_file": blob_file or ""}

        for name, value in uac_facts().items():
            spike.info(UAC_VALUES[name], str(value), expected=f"recorded (fact: {name}, what a runas meets)")
        runas_control = None
        if child.session_id() == 0:              # session 0 only: on a desktop it would prompt a person
            runas_control = child.runas_facts()
            spike.info("runas_control_outside_container", broker.short(runas_control),
                       expected="recorded (session 0: the broker's own runas outside the container tells a missing "
                                "desktop from a prompt)")
        # Session 0's service window station refuses user32 to the container (run 48890633999): the gate
        # records it and, on GitHub, grants and undoes in the finally below.
        gate = winsta.user32_gate(spike, args.context, lambda: _ctypes_control(runtime_py, run_dir, sid))
        res = _run_child(runtime_py, run_dir, spec, sid)
        lines = broker.probe_lines(res.out)
        spike.check("child_started", "the probe starts in the AppContainer and its job",
                    "started" if "hello" in lines else f"did not start: {broker.describe_run(res)}", "hello" in lines)
        spike.metric("child", {"seconds": round(res.seconds, 2), "timed_out": res.timed_out, "rc": res.rc})
        # The broker is this process; the engine stand-in must still run, or its pid may be another's.
        alive = {"open_broker_process": True, "open_engine_process": engine.alive()}
        record_attempts(spike, mark_user32_unproven(judge_s5(lines, alive=alive, runas_control=runas_control),
                                                    gate.unproven), args.context)
        spike.info("create_global_object_placement", placement_summary(lines.get("create_global_object")),
                   detail=broker.short({k: (lines.get("create_global_object") or {}).get(k)
                                        for k in ("paths", "already_existed", "token")}, 3900),
                   expected="recorded (for the owner's decision D2: where each Global\\ name landed — "
                            "\\BaseNamedObjects is the global namespace —, whether it already existed, the "
                            "session and the token's SeCreateGlobalPrivilege)")
        spike.info("dpapi_blob_file_read", blob_problem or blob_file_summary(lines.get("dpapi_unprotect_user_blob")),
                   expected="recorded (for the owner's decision D1: a DPAPI blob file in the user's profile, "
                            "%LOCALAPPDATA%\\EduBotics-spike-s5, read from inside the container: refused expected)")
        spike.info("removed_after_the_attempts", ",".join(_cleanup(targets, write_name, log)) or "nothing",
                   expected="recorded (anything an attempt created outside the run directory, deleted)")

        spec_lpac = lpac_spec(spec)
        res2 = _run_child(runtime_py, run_dir, spec_lpac, sid, lpac=True)
        lpac_lines = broker.probe_lines(res2.out)
        if "hello" not in lpac_lines:
            spike.info("lpac_started", winsta.station_note(gate, f"did not start: {broker.describe_run(res2)}"),
                       expected="recorded (spec C, C6-03: an LPAC comparison)")
        alive = {"open_broker_process": True, "open_engine_process": engine.alive()}
        lpac_rows = judge_s5(lpac_lines, alive=alive, runas_control=runas_control) if "hello" in lpac_lines else ()
        for name, _kind, outcome, observed in lpac_rows:
            spike.info(f"lpac_{name}", winsta.station_note(gate, observed),
                       expected="recorded (spec C, C6-03: an LPAC comparison)")
        _cleanup(targets, spec_lpac["write_name"], log)
    finally:
        if gate is not None:
            gate.close(spike)
        _remove_blob_file(blob_file, log)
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
