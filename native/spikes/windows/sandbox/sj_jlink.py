# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S-J — a jlinked JDK runs the runner's Java inside the AppContainer (spec B, B05; appendix
proofs §3.3 S-J). GitHub only.

From the pinned Temurin 21 JDK (``jdk.json``; S2's download is reused), as the standard user and outside
any container: ``jlink --add-modules java.base,java.compiler,jdk.compiler --output <image>`` into a folder
the package SID was granted read and execute on, its size recorded (and, recorded beside it, the size
with ``--strip-debug --no-header-files --no-man-pages``). Then, inside the AppContainer
``EduBotics.Spike.Sandbox`` and a job, with S2's flags: the runner's Java tree
(``robotis_ai_setup/docker/code_runner/runner/java``, read only, copied into the run directory) compiles
with the image's javac (``-Xlint:all -Werror``, as the runner's Dockerfile) and ``edubotics.SmokeMain``
prints ``JAVA SMOKE OK``. Judged: ``jlink_image``, ``smoke_compiles``, ``smoke_main_passes``. A missing
module → the decided fix adds it to ``--add-modules`` and re-runs. The image's ``java`` loads user32:
``winsta.user32_gate`` (as in S2) grants on GitHub's session-0 station for the run; a refused grant makes the
two smoke checks unproven and the gate's ``user32_available`` a failure, so S-J never passes on checks nothing
judged. Spike results, never the product's rules.
"""

from __future__ import annotations

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import eb_spike_sandbox  # noqa: E402
import spike_common as sc  # noqa: E402

ac = eb_spike_sandbox.load("appcontainer")
broker = eb_spike_sandbox.load("broker")
jdk = eb_spike_sandbox.load("jdk")
job_mod = eb_spike_sandbox.load("job")
s2 = eb_spike_sandbox.load("s02_appcontainer_jvm")
win32 = eb_spike_sandbox.load("win32")
winsta = eb_spike_sandbox.load("winsta")

SPIKE = "S-J"
MODULES = ("java.base", "java.compiler", "jdk.compiler")
SMOKE_OK = "JAVA SMOKE OK"
RUN_TIMEOUT_S = 300.0
RUNNER_JAVA = sc.reference("CODE_RUNNER_JAVA")


def java_sources(root):
    """Every ``.java`` file under ``root``, sorted, relative with forward slashes."""
    out = []
    for folder, _dirs, files in os.walk(root):
        for name in files:
            if name.endswith(".java"):
                out.append(os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/"))
    return sorted(out)


def missing_module(text):
    """A module javac or java names as missing (the decided fix adds it), else None."""
    for line in (text or "").splitlines():
        low = line.lower()
        if "module not found" in low or "not in module graph" in low:
            return line.strip()[:200]
        if "package" in low and "does not exist" in low:
            return line.strip()[:200]
    return None


def body(spike, args, log):  # pragma: no cover - Windows only
    if not win32.IS_WINDOWS:
        raise RuntimeError("S-J measures Windows AppContainers; run it on Windows")

    try:
        sid, how = ac.create_profile()
    except OSError as exc:
        spike.check("appcontainer_profile", "created or reused by a standard user", f"failed: {exc}", False)
        return
    spike.check("appcontainer_profile", "created or reused by a standard user", how, True, f"package SID {sid}")
    gate = None
    try:
        sandbox = ac.sandbox_dir(args.work)
        os.makedirs(sandbox, exist_ok=True)

        def grant(path):
            ok, detail = ac.grant(path, sid, "RX")
            if not ok:
                raise OSError(f"grant: {detail}")

        home, detail = jdk.fetch(sandbox, grant, log)
        spike.info("jdk", detail)
        images = {}
        jlink_dir = os.path.join(sandbox, "jlink")
        shutil.rmtree(jlink_dir, ignore_errors=True)
        os.makedirs(jlink_dir)
        grant(jlink_dir)                                   # the images inherit the package SID's RX
        for name, extra in (("plain", []), ("stripped", ["--strip-debug", "--no-header-files", "--no-man-pages"])):
            target = os.path.join(jlink_dir, name)
            res = sc.run([jdk.exe(home, "jlink"), "--add-modules", ",".join(MODULES), *extra, "--output", target],
                         timeout=600)
            images[name] = {"ok": res.ok and os.path.isfile(jdk.exe(target, "java")),
                            "bytes": jdk.tree_bytes(target) if res.ok else None, "tail": res.tail(3)}
        spike.metric("jlink", {k: {"ok": v["ok"], "bytes": v["bytes"]} for k, v in images.items()})
        plain = images["plain"]
        spike.check("jlink_image", f"jlink --add-modules {','.join(MODULES)} makes a runtime",
                    f"{plain['bytes']} bytes" if plain["ok"] else f"failed: {plain['tail']}"[:380], plain["ok"])
        spike.info("jlink_image_stripped_bytes", str(images["stripped"]["bytes"]),
                   expected="recorded (--strip-debug --no-header-files --no-man-pages)")
        if not plain["ok"]:
            return
        image = os.path.join(jlink_dir, "plain")
        run_dir = ac.new_run_dir(args.work, "sj", sid)
        src = os.path.join(run_dir, "src")
        shutil.copytree(RUNNER_JAVA, src)
        files = java_sources(src)
        spike.metric("sources", len(files))
        classes = os.path.join(run_dir, "classes")
        os.makedirs(classes)

        def run(argv):
            job = job_mod.Job(kill_on_close=True, die_on_unhandled=True)
            try:
                return ac.run_contained(argv, cwd=run_dir, env=ac.contained_env(run_dir), sid=sid, job=job,
                                        timeout_s=RUN_TIMEOUT_S)
            finally:
                job.close()

        # The image's java loads user32, which session 0's service window station refuses to the container
        # (sandbox run 48890633999): the gate records it and, on GitHub, grants and undoes in the finally.
        gate = winsta.user32_gate(spike, args.context, lambda: broker.control_result(
            run([jdk.exe(image, "java"), "-version"]), s2.VERSION_MARKER))
        javac = jdk.exe(image, "javac")
        if os.path.isfile(javac):
            compile_cmd = [javac]
        else:
            compile_cmd = [jdk.exe(image, "java"), "-m", "jdk.compiler/com.sun.tools.javac.Main"]
        spike.info("javac_launcher", "bin/javac.exe" if os.path.isfile(javac) else "java -m jdk.compiler",
                   expected="recorded (how the image's compiler is started)")
        built = run([*compile_cmd, *s2.javac_flags(run_dir), "-Xlint:all", "-Werror", "-d", classes,
                     *[os.path.join("src", f.replace("/", os.sep)) for f in files]])
        missing = missing_module(built.err + built.out)
        winsta.check(spike, gate, "smoke_compiles",
                     "the runner's Java tree compiles with the image's javac in the AppContainer",
                     broker.rc_text(built)[:300] + (f"; missing: {missing}" if missing else ""), built.rc == 0,
                     built.tail(8)[:3900])
        if built.rc != 0:
            return
        smoke = run([jdk.exe(image, "java"), *s2.java_flags(run_dir), "-cp", classes, "edubotics.SmokeMain"])
        missing = missing_module(smoke.err + smoke.out)
        winsta.check(spike, gate, "smoke_main_passes", f"edubotics.SmokeMain prints {SMOKE_OK} in the AppContainer",
                     f"{broker.rc_text(smoke)[:300]}; {'printed' if SMOKE_OK in smoke.out else 'not printed'}"
                     + (f"; missing: {missing}" if missing else ""),
                     smoke.rc == 0 and SMOKE_OK in smoke.out, smoke.tail(8)[:3900])
    finally:
        if gate is not None:
            gate.close(spike)
        spike.info("profile_deleted", ac.delete_profile(), expected="recorded (cleanup)")
        shutil.rmtree(os.path.join(ac.sandbox_dir(args.work), "runs", "sj"), ignore_errors=True)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
