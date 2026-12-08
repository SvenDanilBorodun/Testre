# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S7 — the curated cp313 lock and LeRobot's writer on Windows (spec B, B04; appendix proofs
§3.3 S7; spec C §3.1 S7/S8, C4-01).

Runs on the pinned interpreter (``stack/runtime.json``: python-build-standalone, the ONE base spec C
pins) as a standard user, and builds the stack the later spikes of the ``stack`` group use:

1. ``lock_install``: a venv of this interpreter, then ``pip install --require-hashes --only-binary
   :all: --no-deps -r stack/spike-lock-cp313-win.txt`` (no cache: the download is part of the run).
2. ``closure_imports``: the recorder/Daten/cloud-client closure imports module by module
   (``probes/stack_imports.py``), none of C4-01's excluded packages is imported; plus ``-X
   importtime`` of the whole closure, recorded.
3. ``libx264``: ``av.codec.Codec('libx264', 'w')`` exists (the recorder's ``vcodec='h264'``).
4. ``writer_smoke``: LeRobot's own two-camera writer: create, 300 frames, save, finalize, load,
   decode (``probes/writer_smoke.py``). A failure is a blocker for spec C's recorder.
5. ``fsm_smoke_attempt`` (recorded only): ``.github/scripts/record_fsm_smoke.py`` run again and again,
   each blocking import replaced by a stand-in on the next run, so the record lists every module the
   recorder's smoke cannot import on Windows and where it finally stopped.
Pass: 1–4.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S7"
LOCK = os.path.join(sc.HERE, "stack", "spike-lock-cp313-win.txt")
FSM_ITERATIONS = 12
FSM_BUDGET_S = 900.0
_IMPORTTIME = re.compile(r"^import time:\s+(\d+)\s+\|\s+(\d+)\s+\|(\s*)(\S+)\s*$")


def closure_modules():
    """The probe's closure list (``probes/stack_imports.py`` imports nothing but the stdlib at its top)."""
    sys.path.insert(0, os.path.join(sc.HERE, "probes"))
    try:
        import stack_imports
    finally:
        sys.path.pop(0)
    return stack_imports.CLOSURE


def lock_names(path=LOCK):
    with open(path, encoding="utf-8") as fh:
        return [m.group(1) for m in re.finditer(r"^([A-Za-z0-9_.-]+)==", fh.read(), re.MULTILINE)]


def build_venv(venv, timeout_s=2400):
    """The stack venv from the running interpreter, the spike lock installed into it."""
    if os.path.isdir(venv):
        shutil.rmtree(venv, ignore_errors=True)
    made = sc.run([sys.executable, "-m", "venv", venv], timeout=300, env=sc.child_env())
    if not made.ok:
        return made, None
    py = sc.venv_python(venv)
    res = sc.run([py, "-m", "pip", "install", "--require-hashes", "--only-binary", ":all:", "--no-deps",
                  "--no-cache-dir", "--disable-pip-version-check", "--no-input", "-r", LOCK],
                 timeout=timeout_s, env=sc.child_env())
    return res, py


def pip_error(res):
    lines = [ln for ln in (res.err + "\n" + res.out).splitlines() if ln.startswith("ERROR")]
    return lines[0][:380] if lines else res.tail(3)[:380]


def importtime(py, modules, timeout_s=600):
    """``-X importtime`` of the closure: total and each listed module's cumulative time (ms)."""
    code = "; ".join(f"import {m}" for m in modules)
    res = sc.run([py, "-I", "-X", "importtime", "-c", code], timeout=timeout_s, env=sc.child_env())
    cumulative, total = {}, 0
    for line in res.err.splitlines():
        m = _IMPORTTIME.match(line)
        if not m:
            continue
        name, depth = m.group(4), len(m.group(3)) - 1
        if depth == 0:
            total += int(m.group(2))
        if name in modules:
            cumulative[name] = round(int(m.group(2)) / 1000.0, 1)
    return {"ok": res.ok, "total_top_level_ms": round(total / 1000.0, 1), "cumulative_ms": cumulative,
            "seconds": round(res.seconds, 2)}


def fsm_attempt(py, work, timeout_s=300):
    """Run the recorder's FSM smoke until it stops on something that is not a missing module."""
    script = sc.reference("RECORD_FSM_SMOKE")
    env = sc.child_env({"PYTHONPATH": os.path.join(sc.REPO, *sc.REFERENCE_FILES["SERVER_PACKAGE_PARENT"].split("/")),
                        "EDUBOTICS_SMOKE_ROOT": os.path.join(work, "s7-fsm-smoke"), "HF_HUB_OFFLINE": "1"})
    stub, runs = [], []
    started = time.monotonic()
    for _ in range(FSM_ITERATIONS):
        left = FSM_BUDGET_S - (time.monotonic() - started)
        if left <= 10:
            runs.append({"outcome": "budget spent", "blocking_import": None, "error": None})
            break
        res = sc.run([py, sc.probe("fsm_smoke_attempt.py"), "--script", script, "--stub", ",".join(stub)],
                     timeout=min(timeout_s, left), env=env)
        found = sc.last_json_line(res.out) or {"outcome": "timed out" if res.timed_out else f"no result (rc {res.rc})"}
        runs.append({k: found.get(k) for k in ("outcome", "blocking_import", "error")})
        blocker = found.get("blocking_import")
        if not blocker:
            break
        top = blocker.split(".")[0]
        if top in stub:
            break                                   # a stub that does not satisfy the import: stop
        stub.append(top)
    return {"blocking_imports": stub, "final": runs[-1] if runs else None, "runs": len(runs)}


def body(spike, args, log):
    dirs = sc.stack_dirs(args.work)
    spike.metric("lock_packages", len(lock_names()))
    spike.metric("runtime", {"executable": sys.executable, "version": sys.version})

    if args.reuse_venv:
        if args.context != "dev":
            raise SystemExit("--reuse-venv is for a development run only")
        py = sc.stack_python(args.work)
        spike.info("lock_install", f"reused {py} (development run: nothing installed)")
        if py is None:
            return
    else:
        log.line("building the stack venv from the spike lock")
        res, py = build_venv(dirs["venv"])
        spike.metric("lock_install_seconds", round(res.seconds, 1))
        spike.check("lock_install", "pip install --require-hashes --only-binary :all: --no-deps of the spike lock",
                    "installed" if res.ok else ("timed out" if res.timed_out else f"failed: {pip_error(res)}"),
                    res.ok, "" if res.ok else res.tail(20)[:3900])
        if not res.ok:
            return

    log.line("closure imports")
    imp = sc.run([py, "-I", sc.probe("stack_imports.py")], timeout=900, env=sc.child_env())
    found = sc.last_json_line(imp.out) or {}
    spike.metric("closure", {"modules": found.get("modules"), "excluded_loaded": found.get("excluded_loaded"),
                             "av_versions": found.get("av_versions")})
    failed = found.get("failed")
    spike.check("closure_imports", "every closure module imports; none of rerun/wandb/pynput/imageio_ffmpeg/cmake loaded",
                ("all imported" if failed == [] and not found.get("excluded_loaded") else
                 f"failed {failed}, excluded loaded {found.get('excluded_loaded')}") if found else
                f"no result: {imp.tail(4)}",
                bool(found) and failed == [] and not found.get("excluded_loaded"),
                json.dumps([m for m in found.get("modules", []) if not m.get("ok")])[:3900])
    lib = found.get("libx264") or {}
    spike.check("libx264", "av.codec.Codec('libx264', 'w') exists",
                lib.get("name") if lib.get("ok") else f"missing: {lib.get('error')}", bool(lib.get("ok")))
    spike.metric("importtime", importtime(py, list(closure_modules())))

    log.line("LeRobot writer smoke")
    root = os.path.join(args.work, "s7-writer")
    shutil.rmtree(root, ignore_errors=True)
    ws = sc.run([py, "-I", sc.probe("writer_smoke.py"), "--root", root], timeout=1200, env=sc.child_env())
    wf = sc.last_json_line(ws.out) or {}
    spike.metric("writer_smoke", {k: wf.get(k) for k in ("steps", "loaded", "decoded", "default_video_backend")})
    spike.check("writer_smoke", "LeRobot 0.5.1 writes, finalizes, loads and decodes a 2-camera dataset",
                "ok" if wf.get("ok") else (wf.get("error") or f"no result: {ws.tail(3)}")[:380],
                bool(wf.get("ok")), (wf.get("trace") or "")[-3900:])

    log.line("record_fsm_smoke attempt")
    fa = fsm_attempt(py, args.work)
    spike.metric("fsm_smoke_attempt", fa)
    spike.info("fsm_smoke_attempt", f"blocking imports {fa['blocking_imports']}; final {fa['final']}"[:400],
               expected="recorded: the modules that block the recorder's smoke on Windows")


def extra_args(p):
    p.add_argument("--reuse-venv", action="store_true",
                   help="development only: use the stack venv already in --work instead of installing the lock")


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv, extra_args)


if __name__ == "__main__":
    sys.exit(main())
