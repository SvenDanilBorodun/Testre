# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S4 — the code RPC over named pipes (spec B, B05; appendix proofs §3.3 S4). GitHub only.

OUTSIDE any container (revision 7, seam SB2): S4 proves the pipe adapter's timeout semantics, not the
sandbox — spec C's C6-02 proves ``code_rpc`` inside the AppContainer. As the standard user: a venv of
the pinned interpreter with ``s04-lock-cp313-win.txt`` (``--require-hashes --only-binary :all:
--no-deps``), then pytest over the listed subset of the server's unedited code-RPC tests (read-only
use; ``s04_subset.json``: the files, the excluded tests with their reasons, the count) with
``-p s04_pipe_plugin``, which puts every AF_UNIX socket of those tests and of ``code_rpc`` /
``code_program`` on named pipes (``pipe_socket_adapter.py``). Judged: ``venv_install``, ``subset_green``
(every selected test passed, none failed or errored; the count recorded beside the listed one) and
``stop_deadline_holds`` (the tests that prove ``CODE_STOP_DEADLINE_S`` passed). A failure → the decided
fix: the adapter's timeout semantics (overlapped I/O) are fixed and the deadline re-derived.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import spike_common as sc  # noqa: E402

SPIKE = "S4"
LOCK = os.path.join(HERE, "s04-lock-cp313-win.txt")
SUBSET = os.path.join(HERE, "s04_subset.json")
PYTEST_TIMEOUT_S = 1500


def load_subset(path=SUBSET):
    return sc.load_json(path)


def server_parent():
    """The server package's parent (the pytest root; its ``test`` directory is read only)."""
    return sc.reference("SERVER_PACKAGE_PARENT")


def test_dir():
    return os.path.join(server_parent(), "test")


def pytest_argv(subset, junit):
    """The pytest command line of the subset, run with the server package's parent as the working
    directory and root: the files as ``test/<file>``, one ``--deselect test/<file>::<test>`` per excluded
    test (pytest matches a deselect against node ids relative to its root, never an absolute path)."""
    argv = ["-m", "pytest", "-p", "no:cacheprovider", "-p", "s04_pipe_plugin", "--rootdir=.", "-q", "-rfE",
            f"--junitxml={junit}", "-o", "junit_family=xunit1"]
    argv += [f"test/{f}" for f in subset["files"]]
    for node in subset["excluded"]:
        argv += ["--deselect", f"test/{node}"]
    return argv


def junit_outcomes(path):
    """{"<file>::<test>": "passed" | "failed" | "error" | "skipped"} from pytest's junit XML."""
    out = {}
    root = ET.parse(path).getroot()
    for case in root.iter("testcase"):
        file_part = os.path.basename((case.get("file") or "").replace("\\", "/"))
        if not file_part:
            file_part = (case.get("classname") or "").split(".")[-1] + ".py"
        name = f"{file_part}::{case.get('name')}"
        kinds = {child.tag for child in case}
        if "failure" in kinds:
            out[name] = "failed"
        elif "error" in kinds:
            out[name] = "error"
        elif "skipped" in kinds:
            out[name] = "skipped"
        else:
            out[name] = "passed"
    return out


def judge_subset(outcomes, subset):
    """(subset green, observed, deadline ok, deadline observed) (pure)."""
    counts = {k: sum(1 for v in outcomes.values() if v == k) for k in ("passed", "failed", "error", "skipped")}
    bad = sorted(n for n, v in outcomes.items() if v in ("failed", "error"))
    excluded_ran = sorted(n for n in outcomes if n in subset["excluded"])
    green = bool(outcomes) and not bad and not excluded_ran and counts["skipped"] == 0
    observed = (f"{counts['passed']} passed, {counts['failed']} failed, {counts['error']} errors, "
                f"{counts['skipped']} skipped of {len(outcomes)} run (listed {subset['expected_selected']})")
    if bad:
        observed += f"; first: {bad[0]}"
    if excluded_ran:
        observed += f"; an excluded test ran: {excluded_ran[0]}"
    deadline = {n: outcomes.get(n, "not run") for n in subset["deadline_tests"]}
    return green, observed, all(v == "passed" for v in deadline.values()), json.dumps(deadline)


def body(spike, args, log):  # pragma: no cover - Windows only (the subset needs the pipe backend)
    if sys.platform != "win32":
        raise RuntimeError("S4 measures named pipes; run it on Windows")
    subset = load_subset()
    venv = os.path.join(args.work, "sandbox", "s4-venv")
    shutil.rmtree(venv, ignore_errors=True)
    made = sc.run([sys.executable, "-m", "venv", venv], timeout=300, env=sc.child_env())
    py = sc.venv_python(venv)
    res = made if not made.ok else sc.run(
        [py, "-m", "pip", "install", "--require-hashes", "--only-binary", ":all:", "--no-deps", "--no-cache-dir",
         "--disable-pip-version-check", "--no-input", "-r", LOCK], timeout=1200, env=sc.child_env())
    spike.check("venv_install", "pip install --require-hashes --only-binary :all: --no-deps of the S4 lock",
                "installed" if res.ok else f"failed: {res.tail(3)}"[:380], res.ok)
    spike.metric("venv_install_seconds", round(res.seconds, 1))
    if not res.ok:
        return
    junit = os.path.join(args.work, "sandbox", "s4-junit.xml")
    env = sc.child_env({"PYTHONPATH": os.pathsep.join([server_parent(), HERE]), "PYTHONDONTWRITEBYTECODE": "1"})
    run = sc.run([py, *pytest_argv(subset, junit)], timeout=PYTEST_TIMEOUT_S, env=env, cwd=server_parent())
    log.line(run.tail(40))
    spike.metric("pytest", {"rc": run.rc, "seconds": round(run.seconds, 1), "timed_out": run.timed_out})
    if not os.path.isfile(junit):
        spike.check("subset_green", "every test of the listed subset passes over named pipes",
                    f"no junit report (rc {run.rc}): {run.tail(3)}"[:380], False)
        return
    outcomes = junit_outcomes(junit)
    green, observed, deadline_ok, deadline_observed = judge_subset(outcomes, subset)
    spike.metric("subset", {"files": subset["files"], "excluded": subset["excluded"], "ran": len(outcomes),
                            "listed": subset["expected_selected"]})
    spike.check("subset_green", "every test of the listed subset passes over named pipes", observed, green,
                json.dumps(sorted(n for n, v in outcomes.items() if v != "passed"))[:3900])
    spike.check("stop_deadline_holds", "the tests that prove CODE_STOP_DEADLINE_S pass over named pipes",
                deadline_observed, deadline_ok)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
