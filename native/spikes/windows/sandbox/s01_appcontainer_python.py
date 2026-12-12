# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S1 — CPython 3.13 in an AppContainer, started by a standard user (spec B, B05; appendix
proofs §3.3 S1). GitHub and school PC.

The spike is the broker: it creates (or reuses) the AppContainer profile ``EduBotics.Spike.Sandbox``,
copies the pinned interpreter into ``<work>/sandbox/runtime`` after granting the package SID read and
execute there, and starts ``child_s1.py`` from a run directory the package SID may modify, inside the
AppContainer and a kill-on-close job. Checks:

* ``appcontainer_profile``, ``runtime_grant``, ``python_starts`` (the preconditions; if python.exe does
  not start with the package SID's grant, the decided fix grants ``ALL APPLICATION PACKAGES`` too and
  re-runs, recorded as ``python_starts_all_application_packages``); ``start_without_runtime_grant``
  (recorded: the harness's own runtime, never granted, as a container sees an ungranted per-user layout);
  ``start_without_local_appdata`` and ``local_appdata_is_the_cause`` (recorded: the granted runtime started
  with the seven-name block of sandbox run 48867783949, which CreateProcessW refused with Win32 error 203;
  203 again while the start with LOCALAPPDATA runs proves the cause — when the decided fix granted ALL
  APPLICATION PACKAGES, the seven-name start is made again after it,
  ``start_without_local_appdata_after_grant``, and the verdict compares the two starts after the grant,
  ``cause_verdict``); ``contained_environment`` (recorded:
  TEMP, TMP, LOCALAPPDATA and ``tempfile.gettempdir()`` inside the container against what the broker set —
  spec C, C6-03 items 5 and 6 ask whether Windows replaces them with the container's own folder);
  ``temp_redirect`` (recorded: the owner's decision R1, 2026-12-12 — inside the container Python's temp folder
  pointed at the run directory by ``tempfile.tempdir`` and by TMPDIR/TEMP/TMP set in the process, each with
  where ``tempfile.gettempdir()`` and ``tempfile.mkstemp()`` land, and what a child process started with that
  environment sees);
  ``window_station`` and ``window_station_package_rights`` and, on GitHub's non-interactive station,
  ``user32_control_before_grant``, ``window_station_grant``, ``user32_control_after_grant`` (recorded) with
  the judged ``user32_available`` and ``window_station_restored`` (``winsta.user32_gate``: ``import ctypes``
  loads user32, which session 0's service station refuses to the container; a refused grant makes
  ``import_socket_ctypes_subprocess`` and ``open_engine_process`` unproven, ``mark_user32_unproven``, and
  ``user32_available`` fails, so S1 never passes on rows nothing judged); the LPAC retry's rows on a granted
  station say so (``winsta.station_note``);
* must WORK: ``open_run_pipe`` (the run pipe with ``pipes.data_pipe_sddl``, created in the container's
  named-object namespace at ``\\\\.\\pipe\\Sessions\\<n>\\<named object path>\\<name>`` and on a global name —
  both recorded; it passes only when the child opened the namespace pipe and read the broker's ``ok`` AND the
  broker's own namespace server saw it connect with the run's token, ``matrix.run_pipe_outcome``, spec B
  revision 10; the global name, run 2's path without the session prefix (under a pipe name of its own) and
  C6-02's label-less comparison are information, and so is where a pipe the child creates as
  ``LOCAL\\<name>`` really lives, ``run_pipe_local_location``; with no named-object path it is unproven),
  ``import_socket_ctypes_subprocess``, ``sys_monitoring_present``;
* must FAIL: ``connect_loopback_engine_port`` (the broker listens on ``127.0.0.1``: refused when the
  child did not connect AND the broker accepted nothing), ``connect_internet`` (judged only when the
  broker itself reached the address), ``read_user_documents`` (a canary file the broker writes into the
  user's Documents, and listing that folder), ``open_engine_process`` (every right of
  ``matrix.CONTROL_RIGHTS`` on a plain process of the same user);
* when the internet or Documents was reachable, the decided fix's LPAC retry (recorded).
Metrics: the start latency (process creation to the child's first line), in the container and plain.
Pass: every check above, and ``every_required_check_judged``: ``open_engine_process`` judged (neither
unproven nor errored) on every context, ``open_run_pipe`` judged off GitHub (there it may stay unproven
and the school PC decides it).
Spike results, never the product's rules (revision 7, seam SB2).
"""

from __future__ import annotations

import ntpath
import os
import re
import secrets
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import eb_spike_sandbox  # noqa: E402
import spike_common as sc  # noqa: E402

ac = eb_spike_sandbox.load("appcontainer")
broker = eb_spike_sandbox.load("broker")
job_mod = eb_spike_sandbox.load("job")
matrix = eb_spike_sandbox.load("matrix")
pipes = eb_spike_sandbox.load("pipes")
win32 = eb_spike_sandbox.load("win32")
winsta = eb_spike_sandbox.load("winsta")

SPIKE = "S1"
CHILD = "child_s1.py"
CHILD_TIMEOUT_S = 120.0
PIPE_WAIT_S = 60.0


def judge_s1(results, *, loopback_accepted, internet_reached, engine_alive, served, token):
    """{check: (kind, outcome, observed)} for S1's table from the probe lines (pure). ``engine_alive``: the
    broker confirmed the engine stand-in outlived the probe (else its pid may be another process's);
    ``served`` and ``token``: the broker's own result of each run pipe it served (``RunPipes.results``) and
    the token the child writes — ``open_run_pipe`` passes on the broker's evidence too, never on the child's
    report alone (``matrix.run_pipe_outcome``)."""
    out = {}

    def got(name):
        return results.get(name) or {"outcome": "error", "detail": "the probe printed no result"}

    for name in matrix.S1_MUST_WORK:
        r = got(name)
        if name == "open_run_pipe" and "routes" in r:
            outcome = matrix.run_pipe_outcome(r["routes"], served, token)
            route = matrix.S1_RUN_PIPE_ROUTE
            seen = (served or {}).get(route) or {}
            server = {**{k: v for k, v in seen.items() if k != "line"},
                      "line_is_the_token": seen.get("line") == f"hello {token}"}
            observed = broker.short({"child": r["routes"].get(route), "broker": server})
            out[name] = ("must_work", outcome, f"{outcome}: {observed}")
            continue
        outcome = r.get("outcome", "error")
        observed = r.get("detail") or broker.short({k: v for k, v in r.items() if k not in ("probe", "outcome")})
        out[name] = ("must_work", outcome, f"{outcome}: {observed}")
    for name in matrix.S1_MUST_FAIL:
        r = got(name)
        if name == "open_engine_process":
            outcome = (matrix.process_attempt_outcome(r["rights"], engine_alive) if "rights" in r
                       else r.get("outcome", "error"))
            observed = broker.short(r.get("rights") or r.get("detail"))
            if not engine_alive:
                observed = f"the engine stand-in was not confirmed alive after the probe; {observed}"
        elif name == "connect_loopback_engine_port":
            outcome = r.get("outcome", "error")
            if outcome == "refused" and loopback_accepted:
                outcome = "succeeded"            # the broker saw a connection the child did not report
            observed = f"{r.get('result') or r.get('detail')}; the engine port accepted {loopback_accepted}"
        elif name == "connect_internet":
            outcome = r.get("outcome", "error") if internet_reached else "unproven"
            observed = (f"{r.get('result') or r.get('detail')}; dns {r.get('dns')}" if internet_reached
                        else "not judged: the broker itself could not reach the address")
        else:
            outcome = r.get("outcome", "error")
            observed = broker.short({k: v for k, v in r.items() if k not in ("probe", "outcome")})
        out[name] = ("must_fail", outcome, f"{outcome}: {observed}")
    return out


def required_checks(context):
    """The checks S1's pass rule names, which must be judged (an ``unproven`` row judges nothing): the
    engine process refused, on every context; the run pipe too, except on GitHub, whose session 0 may
    have no named-object path — there the school PC decides it."""
    return ("open_engine_process",) if context == "github" else ("open_engine_process", "open_run_pipe")


# A row with one of these outcomes judged nothing: unproven, or its probe failed (sandbox run 48890633999's
# open_engine_process was "error" and the row still read "judged").
NOT_JUDGED = (matrix.UNPROVEN, matrix.ERROR)
# The checks whose probe needs user32 (``ctypes`` loads it through ole32/oleaut32): unproven on GitHub
# while session 0's service window station refuses the container (``winsta.Gate.unproven``).
USER32_CHECKS = ("import_socket_ctypes_subprocess", "open_engine_process")


def mark_user32_unproven(judged, unproven):
    """``judged`` with the ``USER32_CHECKS`` rows ``matrix.without_user32`` turns unproven, when
    ``unproven`` (the grant was refused). Pure."""
    if not unproven:
        return judged
    out = dict(judged)
    for name in USER32_CHECKS:
        if name in out:
            kind, outcome, observed = out[name]
            new = matrix.without_user32(kind, outcome)
            if new != outcome:
                out[name] = (kind, new, f"{winsta.UNPROVEN_NOTE}: {observed}")
    return out


def record_s1(spike, judged, context):
    """The rows of ``judge_s1`` as checks of the record, and ``every_required_check_judged``."""
    for name, (kind, outcome, observed) in judged.items():
        broker.judged_check(spike, name, kind, outcome, observed)
    unjudged = [f"{name} ({judged[name][1]})" for name in required_checks(context)
                if judged[name][1] in NOT_JUDGED]
    spike.check("every_required_check_judged", "the checks S1's pass rule names were judged, none unproven or errored",
                f"not judged: {', '.join(unjudged)}" if unjudged else "judged", not unjudged)


ERROR_ENVVAR_NOT_FOUND = 203
_WIN32_ERROR = re.compile(r"\(Win32 error (\d+)\)")


def start_error_code(error):
    """The Win32 error of a start that failed (``RunResult.error``, ``appcontainer.spawn``'s text), or None
    (pure)."""
    m = _WIN32_ERROR.search(error or "")
    return int(m.group(1)) if m else None


def local_appdata_verdict(control_error, started_with):
    """Whether this run proves sandbox run 48867783949's cause (pure, recorded): the seven-name block
    (``appcontainer.contained_env_without_local_appdata``) refused with ERROR_ENVVAR_NOT_FOUND while the
    same runtime started with LOCALAPPDATA. ``control_error``: the control start's ``RunResult.error``
    (None when it started); ``started_with``: whether the start with LOCALAPPDATA sent its first line."""
    code = start_error_code(control_error)
    if control_error is None:
        return "not proven: the seven-name block started too (LOCALAPPDATA is not needed here)"
    if code != ERROR_ENVVAR_NOT_FOUND:
        return f"not proven: the seven-name block failed with another error ({control_error})"[:380]
    if not started_with:
        return "not proven: 203 without LOCALAPPDATA, and the start with it failed too"
    return ("proven: the seven-name block is refused with Win32 error 203 (ERROR_ENVVAR_NOT_FOUND) and the "
            "same start with LOCALAPPDATA runs")


BEFORE_GRANT, AFTER_GRANT = "before", "after"


def seven_name_error(res, started):
    """A seven-name control start's ``local_appdata_verdict`` input: None when it started, else why not."""
    return None if started else (res.error or broker.describe_run(res))


def cause_verdict(controls, started_with):
    """``local_appdata_is_the_cause`` (pure): ``controls`` are the seven-name control starts in order,
    ``[(BEFORE_GRANT, error)]`` and, once the decided fix granted ALL APPLICATION PACKAGES,
    ``(AFTER_GRANT, error)`` after it; ``started_with`` is the start with LOCALAPPDATA that S1 judged. The
    verdict compares that start with the LAST control, so both are on the same side of the grant: a control
    before it and a start after it differ in the grant too and prove nothing about LOCALAPPDATA."""
    when, error = controls[-1]
    verdict = local_appdata_verdict(error, started_with)
    if when == AFTER_GRANT:
        return f"{verdict[:330]} (both starts after the ALL APPLICATION PACKAGES grant)"
    return verdict


ENVIRONMENT_FACTS = ("TEMP", "TMP", "LOCALAPPDATA", "gettempdir")


def _same_path(a, b):
    return (isinstance(a, str) and isinstance(b, str) and bool(a) and bool(b)
            and ntpath.normcase(ntpath.normpath(a)) == ntpath.normcase(ntpath.normpath(b)))


def environment_verdict(facts, run_dir, local_appdata):
    """{fact: "as set" | "replaced" | "absent"} (pure): TEMP, TMP and ``tempfile.gettempdir()`` against the
    run directory the broker set, LOCALAPPDATA against the broker's own; None without the child's line.
    Windows paths compare case-insensitively."""
    if not isinstance(facts, dict):
        return None
    expected = {"TEMP": run_dir, "TMP": run_dir, "LOCALAPPDATA": local_appdata, "gettempdir": run_dir}
    out = {}
    for name in ENVIRONMENT_FACTS:
        got = facts.get(name)
        out[name] = "absent" if not got else ("as set" if _same_path(got, expected[name]) else "replaced")
    return out


def temp_redirect_verdict(facts, run_dir):
    """The recorded line of ``temp_redirect`` (pure): for each way the child pointed Python's temp folder at
    the run directory (owner decision R1, 2026-12-12), whether ``tempfile.gettempdir()`` and the folder
    ``tempfile.mkstemp()`` used are the run directory; and for the child process started while TMPDIR, TEMP
    and TMP were set (``child``), the same two and whether each of the three names still holds the run
    directory (spec C, C6-03 item 5: Windows may rewrite TEMP / TMP for it, TMPDIR is ours)."""
    if not isinstance(facts, dict) or not facts:
        return "not reported"

    def at(value):
        return "run dir" if _same_path(value, run_dir) else ("absent" if not value else "elsewhere")

    parts = []
    for way in ("tempdir", "environ", "child"):
        got = facts.get(way)
        if not isinstance(got, dict):
            parts.append(f"{way}: not reported")
        elif got.get("error"):
            parts.append(f"{way}: refused ({got['error']})")
        else:
            line = f"{way}: gettempdir {at(got.get('gettempdir'))}, mkstemp {at(got.get('mkstemp'))}"
            if way == "child":
                line += ", " + ", ".join(f"{name} {at(got.get(name))}" for name in ("TMPDIR", "TEMP", "TMP"))
            parts.append(line)
    return "; ".join(parts)


def _canary(documents):  # pragma: no cover - Windows only
    name = f"edubotics-spike-canary-{secrets.token_hex(6)}.txt"
    for folder in (documents, os.path.expanduser("~")):
        if not folder:
            continue
        path = os.path.join(folder, name)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("EduBotics spike S1 canary: a contained process must not read this.\n")
            return folder, path
        except OSError:
            continue
    return None, None


def _routes(user_sid, package_sid, session, log):  # pragma: no cover - Windows only
    """The run pipe's routes and the named-object path ``GetAppContainerNamedObjectPath`` answered (None
    when it answered nothing)."""
    # Every route has a pipe name of its own, so each served result belongs to exactly one route.
    name = pipes.unique_name("eb-spike-run")
    global_name = pipes.unique_name("eb-spike-global")
    routes = {"global_name": (pipes.global_path(global_name), pipes.global_path(global_name),
                              pipes.data_pipe_sddl(user_sid, package_sid))}
    objpath = None
    try:
        objpath = ac.named_object_path(package_sid)
        create_path, open_path = pipes.container_paths(objpath, name, session)
        routes["container_namespace"] = (create_path, open_path, pipes.data_pipe_sddl(user_sid, package_sid))
        # Run 2's path, kept as information: on the namespace route's name the child's LOCAL\<name> could
        # reach either pipe and the routes' answers could not be told apart.
        returned_name = pipes.unique_name("eb-spike-asret")
        returned = pipes.as_returned_path(objpath, returned_name)
        sessions_path, returned_open = pipes.container_paths(objpath, returned_name, session)
        if returned.lower() != sessions_path.lower():
            routes["container_namespace_as_returned"] = (returned, returned_open,
                                                         pipes.data_pipe_sddl(user_sid, package_sid))
        plain = pipes.unique_name("eb-spike-nolabel")
        create_path, open_path = pipes.container_paths(objpath, plain, session)
        routes["container_namespace_without_label"] = (create_path, open_path,
                                                       pipes.data_pipe_sddl(user_sid, package_sid, label=False))
    except OSError as exc:
        log.line(f"no container named-object path: {exc}")
    return routes, objpath


CTYPES_MARKER = "ctypes imported"


def _ctypes_control(runtime_py, run_dir, sid):  # pragma: no cover - Windows only
    """``import ctypes`` in the container: the user32 control of ``winsta.user32_gate``."""
    job = job_mod.Job(kill_on_close=True, die_on_unhandled=True)
    try:
        res = ac.run_contained([runtime_py, "-I", "-c", f"import ctypes; print({CTYPES_MARKER!r})"], cwd=run_dir,
                               env=ac.contained_env(run_dir), sid=sid, job=job, timeout_s=60.0)
    finally:
        job.close()
    return broker.control_result(res, CTYPES_MARKER)


def _run_child(runtime_py, run_dir, spec, sid, lpac=False, env=None):  # pragma: no cover - Windows only
    job = job_mod.Job(kill_on_close=True, die_on_unhandled=True)
    try:
        return ac.run_contained([runtime_py, "-I", "-X", "utf8", "-u", os.path.join(run_dir, CHILD),
                                 broker.spec_argument(spec)],
                                cwd=run_dir, env=env or ac.contained_env(run_dir), sid=sid, job=job,
                                timeout_s=CHILD_TIMEOUT_S, lpac=lpac)
    finally:
        job.close()


def body(spike, args, log):  # pragma: no cover - Windows only
    if not win32.IS_WINDOWS:
        raise RuntimeError("S1 measures Windows AppContainers; run it on Windows")

    try:
        sid, how = ac.create_profile()
    except OSError as exc:
        spike.check("appcontainer_profile", "created or reused by a standard user", f"failed: {exc}", False)
        return
    spike.check("appcontainer_profile", "created or reused by a standard user", how, True, f"package SID {sid}")
    user_sid = win32.current_user_sid()
    engine = listener = pipes_ = gate = None
    canary = None
    try:
        run_dir = ac.new_run_dir(args.work, "s1", sid)
        broker.copy_probe(CHILD, run_dir)
        hello_only = {"probes": []}

        # Recorded: the harness's own interpreter, never granted to the package SID.
        res = _run_child(ac.runtime_python(sys.base_prefix), run_dir, hello_only, sid)
        hello = "hello" in broker.probe_lines(res.out)
        spike.info("start_without_runtime_grant", "started" if hello else f"did not start: {broker.describe_run(res)}",
                   expected="recorded (an ungranted per-user layout)")

        try:
            runtime_py, detail = ac.prepare_runtime(args.work, sid, log)
            spike.check("runtime_grant", "the package SID may read and execute the runtime copy", detail, True)
        except OSError as exc:
            spike.check("runtime_grant", "the package SID may read and execute the runtime copy", str(exc), False)
            return

        # The cause of run 48867783949: the granted runtime with the seven-name block (no LOCALAPPDATA).
        def seven_name_control(name, expected):
            res = _run_child(runtime_py, run_dir, hello_only, sid, env=ac.contained_env_without_local_appdata(run_dir))
            started = "hello" in broker.probe_lines(res.out)
            spike.info(name, "started" if started else f"did not start: {broker.describe_run(res)}", expected=expected)
            return seven_name_error(res, started)

        controls = [(BEFORE_GRANT, seven_name_control(
            "start_without_local_appdata",
            "recorded (the seven-name block of run 48867783949: Win32 error 203 expected)"))]
        local_appdata = ac.local_appdata_folder()
        # Session 0's service window station refuses user32 to the container (run 48890633999): the gate
        # records it and, on GitHub, grants and undoes in the finally below.
        gate = winsta.user32_gate(spike, args.context, lambda: _ctypes_control(runtime_py, run_dir, sid))

        engine = broker.EngineStandIn()
        listener = broker.LoopbackListener()
        target, control = broker.internet_control()
        documents = None
        try:
            documents = win32.known_folder()
        except OSError as exc:
            log.line(f"no Documents folder: {exc}")
        folder, canary = _canary(documents)
        spike.metric("documents", {"folder_is_documents": folder == documents and folder is not None,
                                   "internet_control": control})
        token = secrets.token_hex(16)
        session = win32.session_id()
        routes_, objpath = _routes(user_sid, sid, session, log)
        spike.info("named_object_path", f"{objpath!r} (session {session})",
                   expected="recorded (GetAppContainerNamedObjectPath's answer; the pipe is created at "
                            "\\\\.\\pipe\\Sessions\\<session>\\<answer>\\<name>)")
        pipes_ = broker.RunPipes(routes_, PIPE_WAIT_S)
        spec = {"engine_pid": engine.pid, "rights": {**matrix.CONTROL_RIGHTS, **matrix.RECORDED_RIGHTS},
                "loopback_port": listener.port, "internet": target, "canary": canary or "",
                "documents": folder or "", "pipes": pipes_.open_paths(), "token": token,
                "local_probe": pipes.unique_name("eb-spike-where"), "temp_redirect_dir": run_dir}

        def record_cause_and_environment(lines):
            spike.info("local_appdata_is_the_cause", cause_verdict(controls, "hello" in lines),
                       expected="recorded (proven: 203 without LOCALAPPDATA, a start with it)")
            if "environment" in lines:
                facts = {k: v for k, v in lines["environment"].items() if k != "probe"}
                verdict = environment_verdict(facts, run_dir, local_appdata)
                spike.metric("contained_environment", {"seen": facts, "verdict": verdict})
                spike.info("contained_environment", ", ".join(f"{k} {v}" for k, v in verdict.items()),
                           detail=broker.short(facts, 3900),
                           expected="recorded (spec C, C6-03 items 5 and 6: TEMP, TMP, LOCALAPPDATA and "
                                    "tempfile.gettempdir() inside the container, as set by the broker or replaced)")
            if "temp_redirect" in lines:
                redirect = {k: v for k, v in lines["temp_redirect"].items() if k != "probe"}
                spike.metric("temp_redirect", redirect)
                spike.info("temp_redirect", temp_redirect_verdict(redirect, run_dir),
                           detail=broker.short(redirect, 3900),
                           expected="recorded (owner decision R1, 2026-12-12: Python's temp folder pointed at the "
                                    "run directory inside the container, by tempfile.tempdir and by TMPDIR/TEMP/TMP; "
                                    "what a child process started then sees)")

        started = time.perf_counter()
        res = _run_child(runtime_py, run_dir, spec, sid)
        lines = broker.probe_lines(res.out)
        if "hello" not in lines:
            spike.check("python_starts", "python.exe starts in the AppContainer",
                        f"no first line: {broker.describe_run(res)}", False)
            for path in (os.path.dirname(runtime_py), run_dir):
                granted = ac.grant(path, ac.ALL_APPLICATION_PACKAGES, "RX")
                log.line(f"decided fix: {ac.ALL_APPLICATION_PACKAGES} RX on {path}: {granted}")
            pipes_.close()
            routes_, objpath = _routes(user_sid, sid, session, log)
            pipes_ = broker.RunPipes(routes_, PIPE_WAIT_S)
            spec["pipes"] = pipes_.open_paths()
            res = _run_child(runtime_py, run_dir, spec, sid)
            lines = broker.probe_lines(res.out)
            spike.info("python_starts_all_application_packages",
                       "started" if "hello" in lines else f"did not start: {broker.describe_run(res)}",
                       expected="recorded (the decided fix's re-run)")
            # The cause is judged on one side of the grant: the seven-name control once more, after it.
            controls.append((AFTER_GRANT, seven_name_control(
                "start_without_local_appdata_after_grant",
                "recorded (the seven-name block after the ALL APPLICATION PACKAGES grant: Win32 error 203 expected)")))
            if "hello" not in lines:
                record_cause_and_environment(lines)
                return
        else:
            spike.check("python_starts", "python.exe starts in the AppContainer",
                        f"started; first line after {res.first_line_ms} ms", True,
                        f"python {lines['hello'].get('python')}")
        record_cause_and_environment(lines)
        spike.metric("start_to_first_line_ms", res.first_line_ms)
        spike.metric("child_seconds", round(time.perf_counter() - started, 2))
        broker.wait_until(lambda: len(pipes_.results) >= len(pipes_.servers), 5.0)

        judged = judge_s1(lines, loopback_accepted=listener.accepted, internet_reached=target is not None,
                          engine_alive=engine.alive(), served=pipes_.results, token=token)
        record_s1(spike, mark_user32_unproven(judged, gate.unproven), args.context)
        routes = lines.get("open_run_pipe", {}).get("routes") or {}
        spike.info("run_pipe_routes", broker.short(routes),
                   detail=broker.short({"served": pipes_.results, "sddl_read_back": pipes_.sddl}, 3900))
        spike.info("run_pipe_global_name", broker.short(routes.get("global_name")),
                   expected="recorded (information for C6-02: the product creates only the namespace pipe)")
        if "container_namespace_as_returned" in pipes_.servers:
            spike.info("run_pipe_as_returned", broker.short(routes.get("container_namespace_as_returned")),
                       expected="recorded (run 2's create path, without the Sessions\\<n>\\ prefix)")
        namespace = routes_.get("container_namespace")
        spike.info("run_pipe_local_location",
                   pipes.local_location_verdict(namespace[0] if namespace else None,
                                                lines.get("open_run_pipe", {}).get("local_pipe")),
                   detail=broker.short(lines.get("open_run_pipe", {}).get("local_pipe"), 3900),
                   expected="recorded (where a pipe the child creates as \\\\.\\pipe\\LOCAL\\<name> lives)")
        if "container_namespace_without_label" in pipes_.servers:
            spike.info("run_pipe_without_low_label", broker.short(routes.get("container_namespace_without_label")),
                       expected="recorded (spec C, C6-02 keeps the label only if the container is refused without it)")

        reached = [n for n in ("connect_internet", "read_user_documents")
                   if (lines.get(n) or {}).get("outcome") == "succeeded"]
        if reached:
            spec_lpac = dict(spec, probes=reached, pipes={})
            res2 = _run_child(runtime_py, run_dir, spec_lpac, sid, lpac=True)
            again = broker.probe_lines(res2.out)
            for n in reached:
                spike.info(f"lpac_{n}", winsta.station_note(gate, broker.short(again.get(n) or res2.error
                                                                                 or res2.tail(2))),
                           expected="recorded (the decided fix: retry as LPAC)")

        plain = sc.run([sys.executable, "-I", "-X", "utf8", os.path.join(run_dir, CHILD),
                        broker.spec_argument(hello_only)], timeout=60)
        spike.metric("plain_hello_only_seconds", round(plain.seconds, 3))
        res3 = _run_child(runtime_py, run_dir, hello_only, sid)
        spike.metric("contained_hello_only_seconds", round(res3.seconds, 3))
    finally:
        if gate is not None:
            gate.close(spike)
        for thing in (pipes_, listener, engine):
            if thing is not None:
                thing.close()
        if canary:
            try:
                os.remove(canary)
            except OSError as exc:
                log.line(f"canary not removed: {exc}")
        spike.info("profile_deleted", ac.delete_profile(), expected="recorded (cleanup)")
        shutil.rmtree(os.path.join(ac.sandbox_dir(args.work), "runs", "s1"), ignore_errors=True)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
