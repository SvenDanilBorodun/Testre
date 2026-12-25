#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Run one part of robotis_ai_setup/tests: ci.yml's python-unit-tests or native-tests.

    cd robotis_ai_setup
    python ../.github/scripts/unit_test_partition.py main       # python-unit-tests' „Unit tests"
    python ../.github/scripts/unit_test_partition.py native-1   # native-tests, a runner each
    python ../.github/scripts/unit_test_partition.py native-2
    python ../.github/scripts/unit_test_partition.py native     # both, on a workstation

The deps-free suite is one directory, run before as ``python -m unittest
discover -s tests -v``. Round 1 of the native app added the ``test_native_*``
modules (C compiles, the soft board), which took the one Python job past its
45-minute limit, so they run in a job of their own (owner decision 2026-12-11).

The split reads the modules' file names alone, so every module is in exactly
one part: of the modules ``discover`` would load (``test*.py`` directly in
``tests/``, an identifier name) those whose name starts with ``test_native_``
are ``native``, every other one is ``main``. ``modules`` deals the native ones
out to two runners (2026-12-24: one took 39 minutes) alternately in the order
of their names. tests/test_ci_unit_test_partition.py holds ci.yml to exactly
these three calls and the union of the parts to every module.

Each part runs as discover runs the whole: the tests directory first on
``sys.path``, then the working directory; one module that cannot be imported
is one failing test that names it, one that raises ``SkipTest`` at import one
skipped test; ``-v``'s output. ``main`` without a module fails (a renamed
directory), ``native`` without one passes with a notice (a branch from before
the native app, release/2.41, has none); a part whose modules run no test
fails, like ``unittest`` since Python 3.12.

``native`` runs every module in a PROCESS OF ITS OWN, as many at once as there
are processors (2026-12-24: one process took 32 to over 40 minutes on a runner
with four). So no module sees what another left in ``sys.modules``. A module's
output is printed whole when it ends; the parent's last lines count the tests
and the skips and name every red module. Red is also: a module that ran no test
and skipped none, one that died before it could report, and one that hangs. That
one says where it stands after ``MODULE_BOUND_S`` and is then ended, its children
with it.

Two modules' names mean something here. The arm-link modules (``TIMED``) are held
to a budget of CPU time, and two processes on one processor core read more CPU time
for the same work; so they run after the others, half as many at once. And
``JUDGE`` holds them to it: it runs last, with every test's times in the file that
``TIMES_ENV`` names, so they are all in ``native-1``.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import faulthandler
import fnmatch
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import traceback
import unittest

try:
    from resource import RUSAGE_CHILDREN, getrusage
except ImportError:  # Windows has none; a folder of that name on the path has nothing in it
    getrusage = None

DISCOVER_PATTERN = "test*.py"  # unittest discover's default
NATIVE_PREFIX = "test_native_"
PARTS = ("main", "native-1", "native-2")
# unittest.loader's VALID_MODULE_NAME: discover loads only such a file.
_VALID_MODULE_NAME = re.compile(r"[_a-z]\w*\.py$", re.IGNORECASE)

# Twice the slowest module, test_native_bench_play_motion: the worst measured is 1 037 s (run 51580569984); on the
# slow runner of run 51579911087 it would be 1 534 s, by the modules both runs share (COMPUTED).
MODULE_BOUND_S = 3300
AFTER_BOUND_S = 10  # for a hanging module's own word on where it stands
TIMED = "test_native_armlink_"
JUDGE = "test_native_armlink_zz_suite_time"
TIMES_ENV = "EDUBOTICS_TEST_TIMES"
CPU_ATTR = "edubotics_cpu_s"
BUILDS_ENV = "EDUBOTICS_HOST_BUILDS"  # native/firmware/host/hostbuild.py: a C build is made once for all processes


def all_modules(tests_dir: str) -> list[str]:
    """Every module ``discover -s tests`` loads: the files directly in it."""
    return sorted(name[:-3] for name in os.listdir(tests_dir)
                  if os.path.isfile(os.path.join(tests_dir, name))
                  and fnmatch.fnmatch(name, DISCOVER_PATTERN) and _VALID_MODULE_NAME.match(name))


def modules(tests_dir: str, part: str) -> list[str]:
    """The modules of one part; ``native`` is both native parts."""
    if part not in (*PARTS, "native"):
        raise ValueError(f"unknown part {part!r}; the parts are {PARTS}")
    names = all_modules(tests_dir)
    native = [m for m in names if m.startswith(NATIVE_PREFIX)]
    if part == "native":
        return native
    timed = [m for m in native if m.startswith(TIMED)]
    dealt = [m for m in native if m not in timed]
    return {"main": [m for m in names if m not in native],
            "native-1": sorted(timed + dealt[0::2]), "native-2": dealt[1::2]}[part]


def stages(names: list[str], jobs: int) -> list[tuple[list[str], int]]:
    """``[(modules, how many at once)]`` in their order; every module in exactly one."""
    timed = [m for m in names if m.startswith(TIMED) and m != JUDGE]
    judge = [m for m in names if m == JUDGE]
    rest = [m for m in names if m not in timed and m not in judge]
    return [(part, at_once) for part, at_once in ((rest, jobs), (timed, max(1, jobs // 2)), (judge, 1)) if part]


def _failed_import(module: str, message: str) -> unittest.TestCase:
    class ModuleImportFailure(unittest.TestCase):
        def runTest(self):
            raise ImportError(message)
    ModuleImportFailure.__qualname__ = ModuleImportFailure.__name__ = module
    return ModuleImportFailure()


def _skipped_module(module: str, reason: str) -> unittest.TestCase:
    class ModuleSkipped(unittest.TestCase):
        def runTest(self):
            self.skipTest(reason)
    ModuleSkipped.__qualname__ = ModuleSkipped.__name__ = module
    return ModuleSkipped()


def suite(names: list[str]) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    out = unittest.TestSuite()
    for name in names:
        try:
            out.addTests(loader.loadTestsFromName(name))
        except unittest.SkipTest as exc:
            out.addTest(_skipped_module(name, str(exc)))
        except Exception:  # noqa: BLE001 - discover turns any import failure into a failing test
            out.addTest(_failed_import(name, f"Failed to import test module: {name}\n{traceback.format_exc()}"))
    return out


# ── the clock of a run ──────────────────────────────────────────────────────
def children_cpu_s() -> float:
    """User + system CPU of every child process reaped so far (0 where the platform has no such count)."""
    if getrusage is None:
        return 0.0
    usage = getrusage(RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def install_clock(result):
    """Record ``(own CPU s, children's CPU s, wall s)`` per test on ``result`` under ``CPU_ATTR``, from the next test
    on (once per result); the result."""
    if result is None or hasattr(result, CPU_ATTR):
        return result
    times = {}
    setattr(result, CPU_ATTR, times)
    own_start, own_stop = result.startTest, result.stopTest
    started = {}

    def start(test):
        started[test.id()] = (time.process_time(), children_cpu_s(), time.perf_counter())
        own_start(test)

    def stop(test):
        own_stop(test)
        begun = started.pop(test.id(), None)
        if begun is not None:
            times[test.id()] = (time.process_time() - begun[0], children_cpu_s() - begun[1],
                                time.perf_counter() - begun[2])

    result.startTest, result.stopTest = start, stop
    return result


# ── one module in its own process ───────────────────────────────────────────
def run_module(name: str, report: str, bound_s: float) -> int:
    """The child: runs ``name`` and writes what it found to ``report``."""
    faulthandler.dump_traceback_later(bound_s, file=sys.stderr)
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *a, **kw: install_clock(unittest.TextTestResult(*a, **kw))).run(suite([name]))
    with open(report, "w", encoding="utf-8") as fh:
        json.dump({"ran": result.testsRun, "skipped": len(result.skipped),
                   "skips": {test.id(): reason for test, reason in result.skipped},
                   "failures": len(result.failures) + len(result.unexpectedSuccesses), "errors": len(result.errors),
                   "times": getattr(result, CPU_ATTR)}, fh)
    return 0 if result.wasSuccessful() else 1


class Outcome:
    """What became of one module: its counts, its whole output, and why it is red (None: it is not)."""

    def __init__(self, name: str):
        self.name, self.output, self.why, self.wall_s = name, "", None, 0.0
        self.report = {"ran": 0, "skipped": 0, "failures": 0, "errors": 0, "times": {}}


def _end_group(process) -> None:
    """The process and whatever it started, gone."""
    if hasattr(os, "killpg"):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):  # it had ended, and left nobody behind
            pass
    elif process.poll() is None:
        process.kill()
    process.wait()


def run_in_process(name: str, tests_dir: str, bound_s: float, env: dict) -> Outcome:
    out = Outcome(name)
    with tempfile.TemporaryDirectory(prefix="unit_test_partition_") as folder:
        report, log = os.path.join(folder, "report.json"), os.path.join(folder, "output")
        # a file and no pipe: a grandchild that lives on would keep a pipe open for ever
        with open(log, "wb") as fh:
            begun = time.monotonic()
            process = subprocess.Popen(
                [sys.executable, "-u", os.path.abspath(__file__), "native", "--tests-dir", tests_dir, "--module", name,
                 "--report", report, "--bound", str(bound_s)],
                stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, env=env, start_new_session=True)
            try:
                code = process.wait(bound_s + AFTER_BOUND_S)
            except subprocess.TimeoutExpired:
                code = None
            finally:
                _end_group(process)
            out.wall_s = time.monotonic() - begun
        with open(log, encoding="utf-8", errors="replace") as fh:
            out.output = fh.read()
        try:
            with open(report, encoding="utf-8") as fh:
                out.report = json.load(fh)
        except (OSError, ValueError):
            out.why = f"it hung: ended after {bound_s:.0f} s" if code is None else \
                f"it died without a report (exit code {code})"
            return out
    if code is None:
        out.why = f"its tests ended and it did not: ended after {bound_s:.0f} s"
    elif code != 0:
        out.why = f"failures={out.report['failures']}, errors={out.report['errors']}"
    elif not out.report["ran"] and not out.report["skipped"]:
        out.why = "it ran no test"
    return out


def tell(out: Outcome) -> None:
    """One module's block: folded on GitHub when it is green, open and annotated when it is red."""
    on_github = bool(os.environ.get("GITHUB_ACTIONS"))
    counts = f"{out.report['ran']} tests, {out.report['skipped']} skipped, {out.wall_s:.1f} s"
    head = f"{out.name}: {'RED, ' + out.why + '; ' if out.why else 'ok, '}{counts}"
    if on_github and out.why:
        print(f"::error::{head}")
    print(f"::group::{head}" if on_github and not out.why else f"===== {head}")
    print(out.output.rstrip("\n"))
    if on_github and not out.why:
        print("::endgroup::")
    sys.stdout.flush()


def run_native(part: str, tests_dir: str, names: list[str], jobs: int, bound_s: float) -> int:
    begun = time.monotonic()
    done: list[Outcome] = []
    print(f"{part}: {len(names)} modules, a process each, {jobs} at once", flush=True)
    with tempfile.TemporaryDirectory(prefix="unit_test_run_") as folder:
        times = os.path.join(folder, "times.json")
        env = {k: v for k, v in os.environ.items() if k != TIMES_ENV}
        env[BUILDS_ENV] = os.path.join(folder, "builds")
        os.mkdir(env[BUILDS_ENV])
        for stage, at_once in stages(names, jobs):
            if stage == [JUDGE]:
                with open(times, "w", encoding="utf-8") as fh:
                    json.dump({test: spent for out in done for test, spent in out.report["times"].items()}, fh)
                env[TIMES_ENV] = times
            with concurrent.futures.ThreadPoolExecutor(at_once) as pool:
                running = [pool.submit(run_in_process, name, tests_dir, bound_s, env) for name in stage]
                for future in concurrent.futures.as_completed(running):
                    done.append(future.result())
                    tell(done[-1])
    if sorted(out.name for out in done) != sorted(names):
        print("::error::a module was not run, or run twice", file=sys.stderr)
        return 1
    total = {key: sum(out.report[key] for out in done) for key in ("ran", "skipped", "failures", "errors")}
    print("\nThe slowest: " + ", ".join(f"{out.name} {out.wall_s:.0f} s" for out in
                                       sorted(done, key=lambda out: -out.wall_s)[:5]))
    print(f"TOTAL: {total['ran']} tests in {len(done)} modules, {total['skipped']} skipped, {total['failures']} failures, "
          f"{total['errors']} errors, {time.monotonic() - begun:.0f} s")
    red = sorted((out for out in done if out.why), key=lambda out: out.name)
    for out in red:
        print(f"RED {out.name}: {out.why}")
    sys.stdout.flush()
    if not total["ran"]:
        print(f"::error::the {part} part ran no test", file=sys.stderr)
        return 5
    return 1 if red else 0


def processors() -> int:
    """How many this process may use."""
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("part", choices=(*PARTS, "native"))
    parser.add_argument("--tests-dir", default="tests")
    parser.add_argument("--jobs", type=int, default=processors(), help="native: how many modules at once")
    parser.add_argument("--bound", type=float, default=MODULE_BOUND_S, help="native: a module's bound, seconds")
    parser.add_argument("--module", help=argparse.SUPPRESS)  # one module's process, and where it reports
    parser.add_argument("--report", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    tests_dir = os.path.abspath(args.tests_dir)
    names = modules(tests_dir, args.part)
    if not names:
        if args.part != "main":
            print(f"No {NATIVE_PREFIX}* module in {args.tests_dir}: nothing to run (a branch from before "
                  "the native app).")
            return 0
        print(f"::error::no test module in {args.tests_dir}: renamed or moved?", file=sys.stderr)
        return 1
    # As `python -m unittest discover -s tests` sets it up: the tests directory first, then
    # the working directory, and not the script's own. An interpreter that runs on a ``._pth``
    # (the native app's on Windows) puts none there: its first entry is the standard library.
    own = os.path.dirname(os.path.realpath(__file__))
    sys.path[:] = [tests_dir, os.getcwd(), *(p for p in sys.path if os.path.realpath(p) != own)]
    if args.module:
        return run_module(args.module, args.report, args.bound)
    if args.part != "main":
        return run_native(args.part, tests_dir, names, max(1, args.jobs), args.bound)
    print(f"{args.part}: {len(names)} modules", flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(suite(names))
    if result.testsRun == 0:
        print(f"::error::the {args.part} part ran no test", file=sys.stderr)
        return 5
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
