# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S2 — the JVM and javac in an AppContainer, started by a standard user (spec B, B05; appendix
proofs §3.3 S2). GitHub and school PC.

The pinned Temurin 21 JDK (``jdk.json``, about 200 MB, downloaded as the user, sha256 checked) is
unpacked into ``<work>/sandbox/jdk`` after the package SID was granted read and execute there; every
``java`` and ``javac`` below runs inside the AppContainer ``EduBotics.Spike.Sandbox`` and a kill-on-close
job, from a run directory the package SID may modify, with the flags spec C's C6-03 (item 6) decided:
``java -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8 -Djava.io.tmpdir=<run> -Duser.home=<run>
-Djdk.net.unixdomain.tmpdir=<run> -XX:-UsePerfData -XX:+DisableAttachMechanism`` and ``javac
-J-Duser.language=en -J-Duser.country=US -J-Dstderr.encoding=UTF-8 -J-Djava.io.tmpdir=<run>
-J-XX:-UsePerfData -encoding UTF-8``. Judged:

* ``jdk_ready``; ``java_starts`` (``-version``, exit 0);
* ``javac_compiles`` (two classes; the program then prints „Größe" in UTF-8);
* ``javac_error_text``: a broken source gives javac's real report (``Broken.java:<n>: error: cannot find
  symbol`` and its ``symbol:`` line, what ``supervisor.parse_javac_output`` reads);
* ``jit_active``: ``-XX:+PrintCompilation`` lists compiled methods of a hot loop and ``-version`` says
  ``mixed mode``;
* ``no_hsperf_tmp_failure``: the program runs with exit 0 and no JVM warning (PerfData, tmp) on stderr.
Recorded: ``java_starts_bare`` (no flags, the user's own TEMP), javac's report in the machine's language
(no ``-J-Duser.language``), the hot loop under ``-Xint`` against the JIT, ``java -version`` under the
Win32k lockdown (the decided fix: keep it off if it breaks), ``java -version`` in a job with every
``JOB_OBJECT_UILIMIT_*`` (the product's job, spec C C6-03 item 4). ``java`` loads user32, which session 0's
service window station refuses to the container (sandbox run 48890633999, 0xC0000142): ``winsta.user32_gate``
records the station and, on GitHub, grants for the run and undoes it; a refused grant makes every check that
starts the JVM unproven (``winsta.check``) and the gate's ``user32_available`` a failure, so S2 never passes on
checks nothing judged. Spike results, never the product's rules.
"""

from __future__ import annotations

import os
import re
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
win32 = eb_spike_sandbox.load("win32")
winsta = eb_spike_sandbox.load("winsta")

SPIKE = "S2"
RUN_TIMEOUT_S = 180.0
HOT_ITERATIONS = 50_000_000
JVM_WARNING = re.compile(r"warning|perfdata|hsperf|could not (create|open)", re.IGNORECASE)
COMPILATION_LINE = re.compile(r"^\s*\d+\s+\d+\s", re.MULTILINE)
VERSION_MARKER = "version"                 # java -version writes 'openjdk version "21…"' (on stderr)

SOURCES = {
    "Hello.java": (
        "public class Hello {\n"
        "    public static void main(String[] args) {\n"
        "        System.out.println(\"Gr\\u00f6\\u00dfe ok\");\n"
        "    }\n"
        "}\n"),
    "Hot.java": (
        "public class Hot {\n"
        "    static long f(long x) { return (x * 2862933555777941757L + 3037000493L) ^ (x >>> 7); }\n"
        "    public static void main(String[] args) {\n"
        "        long n = Long.parseLong(args[0]);\n"
        "        long t0 = System.nanoTime();\n"
        "        long s = 0;\n"
        "        for (long i = 0; i < n; i++) { s = f(s + i); }\n"
        "        System.out.println(\"hot \" + (System.nanoTime() - t0) / 1000000L + \" \" + s);\n"
        "    }\n"
        "}\n"),
}
BROKEN = ("public class Broken {\n"
          "    public static void main(String[] args) {\n"
          "        undefinedName();\n"
          "    }\n"
          "}\n")


def java_flags(run_dir):
    """The JVM flags spec C's C6-03 (item 6) decided for a contained run."""
    return ["-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8", f"-Djava.io.tmpdir={run_dir}",
            f"-Duser.home={run_dir}", f"-Djdk.net.unixdomain.tmpdir={run_dir}", "-XX:-UsePerfData",
            "-XX:+DisableAttachMechanism"]


def javac_flags(run_dir, english=True):
    out = ["-J-Duser.language=en", "-J-Duser.country=US"] if english else []
    return out + ["-J-Dstderr.encoding=UTF-8", f"-J-Djava.io.tmpdir={run_dir}", "-J-XX:-UsePerfData", "-encoding", "UTF-8"]


def judge_error_text(rc, stderr):
    """(ok, observed): javac failed and its report names the file, the line and the symbol."""
    errors, symbol = jdk.javac_errors(stderr)
    ok = rc not in (0, None) and any(os.path.basename(f) == "Broken.java" and "cannot find symbol" in m
                                     for f, _l, m in errors) and symbol
    first = f"{errors[0][0]}:{errors[0][1]}: error: {errors[0][2]}" if errors else (stderr or "").strip()[:200]
    return ok, f"rc {broker.rc_value(rc)}; {first}; symbol line {'yes' if symbol else 'no'}"


def judge_jit(version_text, compile_stdout):
    """(ok, observed): ``mixed mode`` and at least one compiled method."""
    mixed = "mixed mode" in (version_text or "")
    compiled = len(COMPILATION_LINE.findall(compile_stdout or ""))
    return mixed and compiled > 0, f"mixed mode {'yes' if mixed else 'no'}; {compiled} compilation lines"


def hot_ms(stdout):
    m = re.search(r"^hot (\d+) ", stdout or "", re.MULTILINE)
    return int(m.group(1)) if m else None


def body(spike, args, log):  # pragma: no cover - Windows only
    if not win32.IS_WINDOWS:
        raise RuntimeError("S2 measures Windows AppContainers; run it on Windows")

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
                raise OSError(f"grant on the JDK folder: {detail}")

        try:
            home, detail = jdk.fetch(sandbox, grant, log)
            spike.check("jdk_ready", "the pinned JDK downloaded, sha256 checked, unpacked", detail, True)
        except OSError as exc:
            spike.check("jdk_ready", "the pinned JDK downloaded, sha256 checked, unpacked", str(exc)[:380], False)
            return
        java, javac = jdk.exe(home, "java"), jdk.exe(home, "javac")
        run_dir = ac.new_run_dir(args.work, "s2", sid)
        for name, text in {**SOURCES, "Broken.java": BROKEN}.items():
            with open(os.path.join(run_dir, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)

        def run(argv, env=None, timeout_s=RUN_TIMEOUT_S, win32k=False, ui=None):
            job = job_mod.Job(kill_on_close=True, die_on_unhandled=True, ui=ui)
            try:
                return ac.run_contained(argv, cwd=run_dir, env=env or ac.contained_env(run_dir), sid=sid, job=job,
                                        timeout_s=timeout_s, win32k_lockdown=win32k)
            finally:
                job.close()

        gate = winsta.user32_gate(spike, args.context, lambda: broker.control_result(
            run([java, *java_flags(run_dir), "-version"]), VERSION_MARKER))

        def check(name, expected, observed, ok, detail=""):
            return winsta.check(spike, gate, name, expected, observed, ok, detail)

        user_temp = os.environ.get("TEMP", run_dir)
        bare = run([java, "-version"], env=ac.contained_env(run_dir, {"TEMP": user_temp, "TMP": user_temp}))
        spike.info("java_starts_bare", broker.describe_run(bare)[:380],
                   expected="recorded (no flags, the user's own TEMP)")

        version = run([java, *java_flags(run_dir), "-version"])
        check("java_starts", "java -version exits 0 in the AppContainer", broker.describe_run(version)[:380],
              version.rc == 0)
        with_ui = run([java, *java_flags(run_dir), "-version"], ui="all")
        spike.info("java_starts_with_ui_limits", broker.describe_run(with_ui)[:380],
                   expected="recorded (the product's job: every JOB_OBJECT_UILIMIT_*, spec C C6-03 item 4)")

        built = run([javac, *javac_flags(run_dir), "Hello.java", "Hot.java"])
        hello = run([java, *java_flags(run_dir), "-cp", run_dir, "Hello"]) if built.rc == 0 else None
        printed = hello is not None and "Größe ok" in hello.out
        program = "printed „Größe ok“" if printed else (hello.tail(2) if hello else "not run")
        check("javac_compiles", "javac compiles in the AppContainer and the program prints UTF-8",
              f"javac {broker.rc_text(built)}; program {program}"[:380], built.rc == 0 and printed,
              built.tail(6)[:3900])
        if hello is not None:
            spike.metric("program_first_line_ms", hello.first_line_ms)
            warnings = [ln for ln in hello.err.splitlines() if JVM_WARNING.search(ln)]
            check("no_hsperf_tmp_failure", "exit 0 and no JVM warning about PerfData or tmp",
                  f"{broker.rc_text(hello)[:300]}; {len(warnings)} warning line(s)"
                  + (f": {warnings[0]}" if warnings else ""),
                  hello.rc == 0 and not warnings)

        broken = run([javac, *javac_flags(run_dir), "Broken.java"])
        ok, observed = judge_error_text(broken.rc, broken.err + broken.out)
        if broken.rc is None:                     # javac never ran: say why, never "rc None"
            observed = broker.rc_text(broken)[:380]
        check("javac_error_text", "javac's real report: Broken.java:<n>: error: cannot find symbol + symbol:",
              observed, ok, (broken.err or broken.out)[:3900])
        local = run([javac, *javac_flags(run_dir, english=False), "Broken.java"])
        spike.info("javac_error_text_default_locale", (local.err or local.out).strip().splitlines()[0][:380]
                   if (local.err or local.out).strip() else broker.rc_text(local)[:380],
                   expected="recorded (javac in this machine's language; spec C passes -J-Duser.language=en)")

        if built.rc == 0:
            jit = run([java, *java_flags(run_dir), "-XX:+PrintCompilation", "-cp", run_dir, "Hot", str(HOT_ITERATIONS)])
            ok, observed = judge_jit(version.err + version.out, jit.out)
            check("jit_active", "mixed mode and compiled methods of a hot loop", observed, ok)
            plain = run([java, *java_flags(run_dir), "-cp", run_dir, "Hot", str(HOT_ITERATIONS)])
            interp = run([java, *java_flags(run_dir), "-Xint", "-cp", run_dir, "Hot", str(HOT_ITERATIONS)], timeout_s=300)
            spike.metric("hot_loop_ms", {"jit": hot_ms(plain.out), "xint": hot_ms(interp.out),
                                         "iterations": HOT_ITERATIONS})

        locked = run([java, *java_flags(run_dir), "-version"], win32k=True)
        spike.info("win32k_lockdown", broker.describe_run(locked)[:380],
                   expected="recorded (the decided fix: keep the Win32k lockdown off if it breaks the JVM)")
    finally:
        if gate is not None:
            gate.close(spike)
        spike.info("profile_deleted", ac.delete_profile(), expected="recorded (cleanup)")
        shutil.rmtree(os.path.join(ac.sandbox_dir(args.work), "runs", "s2"), ignore_errors=True)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
