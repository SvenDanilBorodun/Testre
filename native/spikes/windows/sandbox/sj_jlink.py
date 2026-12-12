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

Recorded beside ``smoke_compiles`` (sandbox run 48964016014: javac failed on its FIRST class file, „error while
writing Parser: …\\classes\\edubotics\\EduJson$Parser.class", a message that names only the path — access denied
or not found — while S2's javac, which writes into the run directory itself, passed): ``javac_verbose`` (the
same compile with ``-verbose`` into a fresh folder: the files it wrote and its error); ``write_probe_python``
and ``write_probe_java`` (a contained Python and a contained Java program — the image's ``java`` running a
single source file — each creating a package subfolder and an ``X$Y.class`` file in a broker-made folder of
the run directory, with the exception class and its Windows error); ``classes_acl`` (``icacls`` of the run
directory, ``classes`` and ``classes\\edubotics`` after the failing compile: the package SID's ACEs and the
mandatory label); and two candidate fixes, ``smoke_compiles_package_dir_precreated`` (the broker creates
``edubotics`` first) and ``smoke_compiles_d_run_dir`` (``-d`` the run directory), with
``smoke_main_with_candidate`` when the judged compile failed and a candidate compiled.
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


WRITE_PROBE_FILE = "X$Y.class"
WRITE_PROBE_MARKER = "WRITEPROBE"
# A contained Python: create <target>\edubotics and the class file in it; one JSON line.
PY_WRITE_PROBE = (
    "import json, os, sys\n"
    "target = os.path.join(sys.argv[1], 'edubotics')\n"
    "out = {}\n"
    "def err(exc):\n"
    "    return f\"{type(exc).__name__} {getattr(exc, 'winerror', None) or getattr(exc, 'errno', None)}\"\n"
    "try:\n"
    "    os.makedirs(target)\n"
    "    out['mkdir'] = 'ok'\n"
    "except OSError as exc:\n"
    "    out['mkdir'] = err(exc)\n"
    "try:\n"
    "    with open(os.path.join(target, 'X$Y.class'), 'wb') as fh:\n"
    "        fh.write(b'\\xca\\xfe\\xba\\xbe')\n"
    "    out['write'] = 'ok'\n"
    "except OSError as exc:\n"
    "    out['write'] = err(exc)\n"
    "print(json.dumps(out))\n")
# A contained Java (the image's java runs this one source file; nothing is written by javac): the same with
# java.nio (as javac writes) and java.io, each failure with its exception class and FileSystemException's reason.
JAVA_WRITE_PROBE_NAME = "WriteProbe.java"
JAVA_WRITE_PROBE = """import java.io.FileOutputStream;
import java.nio.file.FileSystemException;
import java.nio.file.Files;
import java.nio.file.Path;

public class WriteProbe {
    static String why(Throwable e) {
        if (e instanceof FileSystemException fse) {
            return e.getClass().getName() + " reason=" + fse.getReason();
        }
        return e.getClass().getName() + " message=" + e.getMessage();
    }

    public static void main(String[] args) {
        Path dir = Path.of(args[0], "edubotics");
        String mkdir, nio, io;
        try {
            Files.createDirectories(dir);
            mkdir = "ok";
        } catch (Throwable e) {
            mkdir = why(e);
        }
        try {
            Files.write(dir.resolve("X$Y.class"), new byte[] {(byte) 0xca, (byte) 0xfe});
            nio = "ok";
        } catch (Throwable e) {
            nio = why(e);
        }
        try (FileOutputStream out = new FileOutputStream(dir.resolve("X$Z.class").toFile())) {
            out.write(1);
            io = "ok";
        } catch (Throwable e) {
            io = why(e);
        }
        System.out.println("WRITEPROBE mkdir=" + mkdir + " nio=" + nio + " io=" + io);
    }
}
"""


def verbose_lines(text, limit=12):
    """The lines of ``javac -verbose`` that say what it wrote or why it failed (pure): ``[wrote …]`` and every
    line with ``error``, the last ``limit`` of them."""
    keep = [ln.strip() for ln in (text or "").splitlines()
            if ln.strip().startswith("[wrote") or "error" in ln.lower()]
    return keep[-limit:]


def acl_lines(icacls_text, package_sid):
    """The lines of an ``icacls`` listing that matter here (pure): the package SID's ACEs (also when icacls
    names the profile instead of the SID, ``edubotics.spike.sandbox``), ALL APPLICATION PACKAGES and the
    mandatory label."""
    keys = (package_sid.lower(), "edubotics.spike.sandbox", "all application packages", "s-1-15-2-1",
            "mandatory label")
    return [ln.strip() for ln in (icacls_text or "").splitlines() if any(k in ln.lower() for k in keys)]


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
        sources = [os.path.join("src", f.replace("/", os.sep)) for f in files]

        def compile_into(out_dir, extra=()):
            return run([*compile_cmd, *s2.javac_flags(run_dir), "-Xlint:all", "-Werror", *extra, "-d", out_dir,
                        *sources])

        built = compile_into(classes)
        missing = missing_module(built.err + built.out)
        winsta.check(spike, gate, "smoke_compiles",
                     "the runner's Java tree compiles with the image's javac in the AppContainer",
                     broker.rc_text(built)[:300] + (f"; missing: {missing}" if missing else ""), built.rc == 0,
                     built.tail(8)[:3900])
        candidate = diagnose_writes(spike, run, run_dir, classes, compile_into, image, sid, args.work, log)
        if built.rc != 0:
            if candidate is not None:
                smoke = run([jdk.exe(image, "java"), *s2.java_flags(run_dir), "-cp", candidate, "edubotics.SmokeMain"])
                spike.info("smoke_main_with_candidate",
                           f"{broker.rc_text(smoke)[:300]}; {'printed' if SMOKE_OK in smoke.out else 'not printed'}",
                           detail=smoke.tail(8)[:3900],
                           expected=f"recorded (SmokeMain from the first candidate that compiled: {SMOKE_OK} expected)")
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


def diagnose_writes(spike, run, run_dir, classes, compile_into, image, sid, work, log):  # pragma: no cover
    """The recorded rows on javac's write (Windows only): the ACLs of ``classes`` after the judged compile,
    ``javac -verbose``, the Python and Java write probes and the two candidate fixes. Returns the folder of
    the first candidate that compiled, or None."""
    def made(name):
        path = os.path.join(run_dir, name)
        os.makedirs(path)
        return path

    listings = {}
    for label, path in (("run_dir", run_dir), ("classes", classes),
                        ("classes\\edubotics", os.path.join(classes, "edubotics"))):
        res = sc.run(["icacls", path], timeout=60)
        listings[label] = (res.out or res.err or "").strip()
    spike.info("classes_acl", "; ".join(f"{label}: {' | '.join(acl_lines(text, sid)) or text[:120]}"
                                        for label, text in listings.items())[:380],
               detail=broker.short(listings, 3900),
               expected="recorded (the package SID's ACEs and the mandatory label of the run directory, classes and "
                        "classes\\edubotics after the judged compile, read back with icacls)")
    verbose = compile_into(made("classes_verbose"), extra=("-verbose",))
    spike.info("javac_verbose", f"{broker.rc_text(verbose)[:200]}; " + " | ".join(verbose_lines(verbose.err +
                                                                                             verbose.out, 4))[:170],
               detail="\n".join(verbose_lines(verbose.err + verbose.out))[:3900],
               expected="recorded (the same compile with -verbose into a fresh folder: what javac wrote, its error)")
    try:
        runtime_py, _detail = ac.prepare_runtime(work, sid, log)
        py = run([runtime_py, "-I", "-c", PY_WRITE_PROBE, made("probe_py")])
        observed = broker.short(sc.last_json_line(py.out) or broker.rc_text(py))
    except OSError as exc:
        observed = f"no runtime: {exc}"[:380]
    spike.info("write_probe_python", observed,
               expected=f"recorded (a contained Python creates a package subfolder and {WRITE_PROBE_FILE} in it)")
    source = os.path.join(run_dir, JAVA_WRITE_PROBE_NAME)
    with open(source, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(JAVA_WRITE_PROBE)
    jv = run([jdk.exe(image, "java"), *s2.java_flags(run_dir), source, made("probe_java")])
    line = next((ln for ln in (jv.out or "").splitlines() if ln.startswith(WRITE_PROBE_MARKER)), None)
    spike.info("write_probe_java", line or broker.rc_text(jv)[:380], detail=jv.tail(8)[:3900],
               expected="recorded (the image's java creates a package subfolder and a class file with java.nio and "
                        "java.io: the exception class and its reason)")
    candidate = None
    pre = made("classes_pre")
    os.makedirs(os.path.join(pre, "edubotics"))
    for name, out_dir in (("smoke_compiles_package_dir_precreated", pre), ("smoke_compiles_d_run_dir", run_dir)):
        res = compile_into(out_dir)
        spike.info(name, broker.rc_text(res)[:380], detail=res.tail(8)[:3900],
                   expected="recorded (a candidate fix for smoke_compiles)")
        if res.rc == 0 and candidate is None:
            candidate = out_dir
    return candidate


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
