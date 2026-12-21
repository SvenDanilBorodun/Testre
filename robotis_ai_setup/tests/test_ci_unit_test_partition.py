# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ci.yml runs every module of robotis_ai_setup/tests exactly once (2026-12-11).

Round 1 of the native app took python-tests past its 45-minute limit (the
``test_native_*`` modules compile C and run the soft board), so the deps-free
suite is split in two: python-tests' „Unit tests" step runs the part ``main``,
the job native-tests the part ``native`` of .github/scripts/unit_test_partition.py,
whose one predicate over the file name puts every module in exactly one part.
This holds ci.yml to exactly those two calls, the parts to every module
``unittest discover -s tests`` would load (none twice, none missing), the
script to unittest's own discovery rules, and a run of both parts to the same
tests, failures and skips as one discover of the whole.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import inspect
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
TESTS = REPO / "robotis_ai_setup" / "tests"
CI = REPO / ".github" / "workflows" / "ci.yml"
SCRIPT = REPO / ".github" / "scripts" / "unit_test_partition.py"
_spec = importlib.util.spec_from_file_location("unit_test_partition", SCRIPT)
partition = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(partition)

# The jobs and the part each runs.
JOB_PARTS = {"python-tests": "main", "native-tests": "native"}
# A step that runs ONE module a second time, on purpose: the firewall test as root (SA-05), and the secret
# scan's real-binary class with the installed gitleaks (secret-scan's self-test; it skips in the partition run).
SECOND_RUNS = {"test_pi_firewall_netns.py", "test_secret_scan_config.py"}
_CALL = re.compile(r"^python \.\./\.github/scripts/unit_test_partition\.py (\S+)$")
_DISCOVER = re.compile(r"\bunittest discover\b.*?-s\s+(\S+)(.*)$")
_CD = re.compile(r"^cd\s+(\S+)")


def _steps():
    jobs = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
    for job_id, job in jobs.items():
        for step in job.get("steps") or []:
            yield job_id, job, step


class CiRunsEachModuleOnce(unittest.TestCase):
    def test_the_two_jobs_call_the_two_parts(self):
        calls = []
        for job_id, job, step in _steps():
            run = step.get("run") or ""
            if "unit_test_partition.py" not in run:
                continue
            lines = [line.strip() for line in run.strip().splitlines()]
            self.assertEqual(lines[0], "cd robotis_ai_setup", (job_id, run))
            self.assertEqual(len(lines), 2, f"{job_id}: the call alone, nothing that filters or ignores it")
            m = _CALL.match(lines[1])
            self.assertIsNotNone(m, lines[1])
            for where in (job, step):
                self.assertFalse({"if", "continue-on-error"} & set(where), f"{job_id}: it always runs and counts")
            calls.append((job_id, m.group(1)))
        self.assertEqual(sorted(calls), sorted(JOB_PARTS.items()), "each part exactly once, in its job")

    def test_no_other_step_discovers_the_whole_suite(self):
        """A plain `discover` of robotis_ai_setup/tests would run the native modules
        twice; only a named module may run a second time (``-p <one file>``).
        Another directory's discover (pi_agent/tests, app/tests) is its own suite."""
        seconds = set()
        for job_id, _, step in _steps():
            cwd = "."
            for line in (step.get("run") or "").replace("\\\n", " ").splitlines():
                line = line.strip()
                cd = _CD.match(line)
                if cd:
                    cwd = os.path.normpath(os.path.join(cwd, cd.group(1)))
                match = _DISCOVER.search(line)
                if not match or os.path.normpath(os.path.join(cwd, match.group(1))) != "robotis_ai_setup/tests":
                    continue
                pattern = re.search(r"-p\s+(\S+)", match.group(2))
                self.assertIsNotNone(pattern, f"{job_id}: {line}")
                seconds.add(pattern.group(1).strip("'\""))
        self.assertEqual(seconds, SECOND_RUNS)

    def test_the_parts_are_every_module_once(self):
        everything = set(partition.all_modules(str(TESTS)))
        main = partition.modules(str(TESTS), "main")
        native = partition.modules(str(TESTS), "native")
        self.assertEqual(set(main) | set(native), everything, "none missing")
        self.assertFalse(set(main) & set(native), "none twice")
        self.assertEqual(len(main) + len(native), len(everything))
        self.assertEqual(set(native), {m for m in everything if m.startswith("test_native_")})
        self.assertIn("test_ci_unit_test_partition", main)
        self.assertTrue(native, "this branch has the native modules")

    def test_every_part_is_a_known_one(self):
        self.assertEqual(set(JOB_PARTS.values()), set(partition.PARTS))
        with self.assertRaises(ValueError):
            partition.modules(str(TESTS), "rest")

    def test_the_script_reads_discovers_own_rules(self):
        loader = unittest.loader
        self.assertEqual(partition.DISCOVER_PATTERN,
                         inspect.signature(unittest.TestLoader.discover).parameters["pattern"].default)
        self.assertEqual(partition._VALID_MODULE_NAME.pattern, loader.VALID_MODULE_NAME.pattern)
        self.assertEqual(partition._VALID_MODULE_NAME.flags, loader.VALID_MODULE_NAME.flags)
        found = {name[:-3] for name in os.listdir(TESTS) if fnmatch.fnmatch(name, "test*.py")
                 and loader.VALID_MODULE_NAME.match(name) and (TESTS / name).is_file()}
        self.assertEqual(set(partition.all_modules(str(TESTS))), found)

    def test_the_native_job_requires_the_exact_rail_fixture(self):
        jobs = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
        self.assertEqual(str((jobs["native-tests"].get("env") or {}).get("EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE")),
                         "1")
        self.assertNotIn("EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE", jobs["python-tests"].get("env") or {})
        self.assertNotIn("if", jobs["native-tests"], "it runs on every trigger of ci.yml")


def _run(args, cwd):
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, timeout=120)


_SUMMARY = re.compile(r"^Ran (\d+) tests? in ", re.M)


def _counts(out: str) -> tuple:
    ran = sum(int(n) for n in _SUMMARY.findall(out))
    fails = sum(int(n) for n in re.findall(r"failures=(\d+)", out))
    errors = sum(int(n) for n in re.findall(r"errors=(\d+)", out))
    skips = sum(int(n) for n in re.findall(r"skipped=(\d+)", out))
    return ran, fails, errors, skips


class ThePartsRunWhatDiscoverRuns(unittest.TestCase):
    """On a crafted tests directory: an ordinary module, a native one, one whose
    import fails, one that raises at import, one that skips at import, a helper
    discover ignores."""

    FILES = {
        "test_alpha.py": """
            import unittest
            class A(unittest.TestCase):
                def test_one(self): pass
                def test_two(self): self.assertEqual(1, 2)
                @unittest.skip("not here")
                def test_three(self): pass
            """,
        "test_native_beta.py": """
            import unittest
            import helper_mod
            class B(unittest.TestCase):
                def test_one(self): self.assertEqual(helper_mod.X, 1)
            """,
        "test_broken.py": "import does_not_exist_anywhere\n",
        "test_native_raises.py": "raise RuntimeError('boom at import')\n",
        "test_native_skipped.py": "import unittest\nraise unittest.SkipTest('a Windows module')\n",
        "helper_mod.py": "X = 1\n",
        "test-not-a-module.py": "raise SystemExit(3)\n",
    }

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.root, True)
        self.tests = os.path.join(self.root, "tests")
        os.makedirs(self.tests)
        for name, text in self.FILES.items():
            with open(os.path.join(self.tests, name), "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent(text))

    def test_main_and_native_together_equal_one_discover(self):
        whole = _run(["-m", "unittest", "discover", "-s", "tests", "-v"], self.root)
        parts = [_run([str(SCRIPT), part], self.root) for part in partition.PARTS]
        self.assertEqual(_counts(whole.stdout + whole.stderr),
                         tuple(map(sum, zip(*(_counts(p.stdout + p.stderr) for p in parts)))))
        self.assertEqual(_counts(whole.stdout + whole.stderr), (7, 1, 2, 2))
        self.assertEqual([p.returncode for p in parts], [1, 1], "each part has a failure or an import error")
        self.assertIn("test_broken", parts[0].stdout + parts[0].stderr, "the import failure names its module")
        self.assertIn("boom at import", parts[1].stdout + parts[1].stderr)

    def test_a_branch_without_native_modules_passes(self):
        for name in ("test_native_beta.py", "test_native_skipped.py", "test_native_raises.py"):
            os.remove(os.path.join(self.tests, name))
        proc = _run([str(SCRIPT), "native"], self.root)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("nothing to run", proc.stdout)
        whole = _run(["-m", "unittest", "discover", "-s", "tests", "-p", "test_native_*.py"], self.root)
        self.assertEqual(whole.returncode, 5, "what plain discover would do here (Python >= 3.12)")

    def test_a_directory_without_modules_fails_the_main_part(self):
        for name in os.listdir(self.tests):
            os.remove(os.path.join(self.tests, name))
        proc = _run([str(SCRIPT), "main"], self.root)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("::error::", proc.stderr)

    def test_modules_that_run_no_test_fail(self):
        for name in list(self.FILES):
            os.remove(os.path.join(self.tests, name))
        with open(os.path.join(self.tests, "test_native_empty.py"), "w", encoding="utf-8") as fh:
            fh.write("X = 1\n")
        proc = _run([str(SCRIPT), "native"], self.root)
        self.assertEqual(proc.returncode, 5, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
