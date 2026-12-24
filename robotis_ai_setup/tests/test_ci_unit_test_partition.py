# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ci.yml runs every module of robotis_ai_setup/tests exactly once (2026-12-11).

Round 1 of the native app took python-tests past its 45-minute limit (the
``test_native_*`` modules compile C and run the soft board), so the deps-free
suite is split: python-unit-tests' „Unit tests" step runs the part ``main``, the
job native-tests on a runner each the parts ``native-1`` and ``native-2`` of
.github/scripts/unit_test_partition.py, which puts every module in exactly one.
This holds ci.yml to exactly those three calls, the parts to every module
``unittest discover -s tests`` would load (none twice, none missing), the
script to unittest's own discovery rules, and a run of all parts to the same
tests, failures and skips as one discover of the whole.

``native`` runs a process per module, several at once (2026-12-24). ``EachModuleItsOwnProcess``
plants what could go unseen then: a red module, one that hangs (with a child of its own),
one that dies, one without a test, one that spoils ``sys.modules`` for the next.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import inspect
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import yaml

import ci_time_bounds

REPO = Path(__file__).resolve().parents[2]
TESTS = REPO / "robotis_ai_setup" / "tests"
CI = REPO / ".github" / "workflows" / "ci.yml"
SCRIPT = REPO / ".github" / "scripts" / "unit_test_partition.py"
_spec = importlib.util.spec_from_file_location("unit_test_partition", SCRIPT)
partition = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(partition)

# The jobs and the parts each runs.
JOB_PARTS = {"python-unit-tests": ["main"], "native-tests": ["native-1", "native-2"]}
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
    def test_the_two_jobs_call_the_three_parts(self):
        calls = []
        for job_id, job, step in _steps():
            run = step.get("run") or ""
            if "unit_test_partition.py" not in run:
                continue
            lines = [line.strip() for line in run.strip().splitlines()]
            self.assertEqual(lines[0], "cd robotis_ai_setup", (job_id, run))
            self.assertEqual(len(lines), 2, f"{job_id}: the call alone, nothing that filters or ignores it")
            strategy = job.get("strategy")
            for part in strategy["matrix"]["part"] if strategy else [None]:
                m = _CALL.match(lines[1].replace("${{ matrix.part }}", str(part)))
                self.assertIsNotNone(m, lines[1])
                calls.append((job_id, m.group(1)))
            if strategy:
                self.assertEqual(strategy, {"fail-fast": False, "matrix": {"part": [1, 2]}}, "side by side, each its own")
            for where in (job, step):
                self.assertFalse({"if", "continue-on-error"} & set(where), f"{job_id}: it always runs and counts")
        self.assertEqual(sorted(calls), sorted((job_id, part) for job_id, parts in JOB_PARTS.items() for part in parts),
                         "each part exactly once, in its job")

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
        everything = partition.all_modules(str(TESTS))
        parts = {part: partition.modules(str(TESTS), part) for part in partition.PARTS}
        self.assertEqual(sorted(m for part in parts.values() for m in part), everything, "none missing, none twice")
        native = [m for m in everything if m.startswith("test_native_")]
        self.assertEqual(sorted(parts["native-1"] + parts["native-2"]), native)
        self.assertEqual(partition.modules(str(TESTS), "native"), native, "a workstation's one call for both")
        self.assertIn("test_ci_unit_test_partition", parts["main"])
        self.assertTrue(parts["native-1"] and parts["native-2"], "this branch has the native modules")

    def test_the_arm_links_modules_stay_with_their_judge(self):
        """The judge fails without the time of every one of them; the others are dealt out alternately, so that
        neighbours by name, often siblings that take as long as each other, go to different runners."""
        first, second = (partition.modules(str(TESTS), part) for part in ("native-1", "native-2"))
        self.assertIn(partition.JUDGE, first)
        self.assertFalse([m for m in second if m.startswith(partition.TIMED)])
        dealt = [m for m in first if not m.startswith(partition.TIMED)]
        self.assertEqual([m for pair in itertools.zip_longest(dealt, second) for m in pair if m],
                         sorted(dealt + second))

    def test_every_part_is_a_known_one(self):
        self.assertEqual([part for parts in JOB_PARTS.values() for part in parts], list(partition.PARTS))
        for unknown in ("rest", "native-3"):
            with self.assertRaises(ValueError):
                partition.modules(str(TESTS), unknown)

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
        self.assertNotIn("EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE", jobs["python-unit-tests"].get("env") or {})
        self.assertNotIn("if", jobs["native-tests"], "it runs on every trigger of ci.yml")


def _run(args, cwd):
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, timeout=120)


_SUMMARY = re.compile(r"^Ran (\d+) tests? in ", re.M)


_TOTAL = re.compile(r"^TOTAL: (\d+) tests in \d+ modules, (\d+) skipped, (\d+) failures, (\d+) errors, ", re.M)


def _native_counts(out: str) -> tuple:
    """``_counts`` of the native part: its own last line."""
    (total,) = _TOTAL.findall(out)
    ran, skips, fails, errors = map(int, total)
    return ran, fails, errors, skips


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

    def test_the_parts_together_equal_one_discover(self):
        whole = _run(["-m", "unittest", "discover", "-s", "tests", "-v"], self.root)
        parts = [_run([str(SCRIPT), part], self.root) for part in partition.PARTS]
        main, *native = (p.stdout + p.stderr for p in parts)
        self.assertEqual(_counts(whole.stdout + whole.stderr),
                         tuple(map(sum, zip(_counts(main), *map(_native_counts, native)))))
        self.assertEqual(_counts(whole.stdout + whole.stderr), (7, 1, 2, 2))
        self.assertEqual([p.returncode for p in parts], [1, 0, 1], "a failure, nothing red, an import error")
        self.assertIn("test_broken", main, "the import failure names its module")
        self.assertIn("boom at import", native[1])

    def test_the_interpreters_own_path_stays_whole(self):
        """An interpreter that runs on a ``._pth`` (the native app's on Windows) or with ``-P`` puts no directory of the
        script first: what stands there is the standard library."""
        for name in self.FILES:
            os.remove(os.path.join(self.tests, name))
        with open(os.path.join(self.tests, "test_path.py"), "w", encoding="utf-8") as fh:
            fh.write("import json, sys, unittest\nprint(json.dumps(sys.path))\n"
                     "class T(unittest.TestCase):\n    def test_it(self): pass\n")
        for flags in ([], ["-P"]):
            with self.subTest(flags=flags):
                own = json.loads(_run([*flags, "-c", "import json, sys; print(json.dumps(sys.path))"], self.root).stdout)
                out = _run([*flags, str(SCRIPT), "main"], self.root).stdout
                path = json.loads(next(line for line in out.splitlines() if line.startswith("[")))
                self.assertEqual([os.path.realpath(p) for p in path[:2]],
                                 [os.path.realpath(self.tests), os.path.realpath(self.root)])
                self.assertEqual(path[2:], own if flags else own[1:])

    def test_a_folder_called_resource_is_not_the_clock_of_the_children(self):
        """Windows has no module ``resource``; ROS's marker folder of that name, on the native proof's path, is a package
        with nothing in it."""
        spec = importlib.util.spec_from_file_location("partition_beside_a_folder", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"resource": types.ModuleType("resource")}):
            spec.loader.exec_module(module)
        self.assertEqual(module.children_cpu_s(), 0.0)

    def test_a_branch_without_native_modules_passes(self):
        for name in ("test_native_beta.py", "test_native_skipped.py", "test_native_raises.py"):
            os.remove(os.path.join(self.tests, name))
        for part in ("native", "native-1", "native-2"):
            proc = _run([str(SCRIPT), part], self.root)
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
        self.assertIn("RED test_native_empty: it ran no test", proc.stdout)


class EachModuleItsOwnProcess(unittest.TestCase):
    def run_native(self, files: dict, *options, env=None) -> tuple:
        """``(exit code, stdout, stderr)`` of the native part over ``files``, three at once."""
        root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, root, True)
        os.makedirs(os.path.join(root, "tests"))
        for name, text in files.items():
            with open(os.path.join(root, "tests", name + ".py"), "w", encoding="utf-8") as fh:
                fh.write("import os, subprocess, sys, time, unittest\n" + textwrap.dedent(text))
        clean = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", partition.TIMES_ENV)}
        proc = subprocess.run([sys.executable, str(SCRIPT), "native", "--jobs", "3", *options], cwd=root,
                              capture_output=True, text=True, timeout=120, env={**clean, **(env or {})})
        return proc.returncode, proc.stdout, proc.stderr

    GOOD = """
        class Good(unittest.TestCase):
            def test_it(self): print("a green module's own words")
        """

    def test_a_red_module_is_named_with_its_whole_output(self):
        code, out, _err = self.run_native({"test_native_good": self.GOOD, "test_native_red": """
            class Red(unittest.TestCase):
                def test_one(self): print("what led to it"); self.assertEqual("apples", "pears")
            """})
        self.assertEqual(code, 1)
        self.assertTrue(out.rstrip().endswith("RED test_native_red: failures=1, errors=0"), out)
        block = out.split("===== test_native_red: RED")[1].split("\n===== ")[0]
        for words in ("what led to it", "AssertionError: 'apples' != 'pears'", "Ran 1 test in"):
            self.assertIn(words, block)
        self.assertIn("a green module's own words", out)
        self.assertEqual(_native_counts(out), (2, 1, 0, 0))

    def test_github_folds_the_green_and_annotates_the_red(self):
        _code, out, _err = self.run_native({"test_native_good": self.GOOD, "test_native_red": """
            class Red(unittest.TestCase):
                def test_one(self): self.fail("no")
            """}, env={"GITHUB_ACTIONS": "true"})
        self.assertRegex(out, r"(?m)^::group::test_native_good: ok, 1 tests, 0 skipped, ")
        self.assertRegex(out, r"(?m)^::error::test_native_red: RED, failures=1, errors=0; ")
        self.assertEqual((out.count("::group::"), out.count("::endgroup::")), (1, 1), "a red one stays open")

    def test_a_hanging_module_says_where_and_is_ended_with_its_children(self):
        begun = time.monotonic()
        code, out, _err = self.run_native({"test_native_good": self.GOOD, "test_native_hang": """
            class Hang(unittest.TestCase):
                def test_waits(self):
                    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
                    print("child", child.pid, flush=True)
                    child.wait()
            """}, "--bound", "3")
        self.assertLess(time.monotonic() - begun, 60)
        self.assertEqual(code, 1)
        self.assertIn("RED test_native_hang: it hung: ended after 3 s", out)
        self.assertIn("in test_waits", out, "the module's own stack")
        child = int(re.search(r"child (\d+)", out).group(1))
        for _ in range(100):                          # the system takes a moment to bury it
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            self.fail(f"the hanging module's child {child} lives on")
        self.assertEqual(_native_counts(out), (1, 0, 0, 0), "what it had run is not counted: it never reported")

    def test_a_module_that_dies_is_red(self):
        code, out, _err = self.run_native({"test_native_good": self.GOOD, "test_native_dies": """
            class Dies(unittest.TestCase):
                def test_it(self): print("last words", flush=True); os._exit(0)
            """})
        self.assertEqual(code, 1)
        self.assertIn("RED test_native_dies: it died without a report (exit code 0)", out)
        self.assertIn("last words", out)

    def test_a_module_without_a_test_is_red_and_a_skipped_one_is_not(self):
        code, out, _err = self.run_native({"test_native_empty": "X = 1", "test_native_good": self.GOOD})
        self.assertEqual(code, 1)
        self.assertTrue(out.rstrip().endswith("RED test_native_empty: it ran no test"), out)
        code, out, _err = self.run_native({"test_native_good": self.GOOD, "test_native_skipped": """
            class Skipped(unittest.TestCase):
                @classmethod
                def setUpClass(cls): raise unittest.SkipTest("not on this machine")
                def test_it(self): pass
            """})
        self.assertEqual((code, _native_counts(out)[3]), (0, 1), out)
        self.assertIn("not on this machine", out)

    def test_no_module_sees_what_another_left_behind(self):
        code, out, _err = self.run_native({
            "test_native_a_spoils": """
                sys.modules["json"] = None
                class A(unittest.TestCase):
                    def test_it(self): os.environ["LEFT"] = "behind"
                """,
            "test_native_b_needs": """
                class B(unittest.TestCase):
                    def test_it(self):
                        import json
                        self.assertNotIn("LEFT", os.environ)
                """}, "--jobs", "1")
        self.assertEqual((code, _native_counts(out)), (0, (2, 0, 0, 0)), out)

    def test_as_many_at_once_as_asked_and_the_timed_ones_half_as_many(self):
        """Each module notes when it runs; the arm-link ones come after the others, and the judge of their time last and
        alone, with the time of every test."""
        noted = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, noted, True)
        note = f"""
            class T(unittest.TestCase):
                def test_it(self):
                    begun = time.time()
                    time.sleep(0.6)
                    with open(os.path.join({noted!r}, type(self).__module__), "w") as fh:
                        fh.write(f"{{begun}} {{time.time()}}")
            """
        files = {f"test_native_{k}": note for k in "abcdefgh"}
        files.update({f"{partition.TIMED}{k}": note for k in "wxyz"})
        files[partition.JUDGE] = f"""
            import json
            class J(unittest.TestCase):
                def test_it(self):
                    with open(os.environ["{partition.TIMES_ENV}"]) as fh:
                        times = json.load(fh)
                    self.assertEqual(len(times), 12)
                    self.assertGreaterEqual(times["{partition.TIMED}w.T.test_it"][2], 0.6)
                    self.assertEqual(len(os.listdir({noted!r})), 12, "the last one")
            """
        code, out, err = self.run_native(files, "--jobs", "4")
        self.assertEqual(code, 0, out + err)
        spans = {}
        for name in os.listdir(noted):
            with open(os.path.join(noted, name), encoding="utf-8") as fh:
                spans[name] = tuple(map(float, fh.read().split()))
        timed = {n: s for n, s in spans.items() if n.startswith(partition.TIMED)}
        others = {n: s for n, s in spans.items() if n not in timed}

        def most_at_once(some):
            return max(sum(b <= at < e for b, e in some.values()) for at, _e in some.values())
        self.assertLessEqual(most_at_once(others), 4)
        self.assertGreater(most_at_once(others), 1, "not one after the other")
        self.assertLessEqual(most_at_once(timed), 2)
        self.assertLessEqual(max(e for _b, e in others.values()), min(b for b, _e in timed.values()))

    def test_every_module_is_in_exactly_one_stage(self):
        for part, jobs in itertools.product(("native", "native-1", "native-2"), (1, 2, 3, 4, 16)):
            names = partition.modules(str(TESTS), part)
            stages = partition.stages(names, jobs)
            self.assertEqual(sorted(n for stage, _at_once in stages for n in stage), names)
            self.assertTrue(all(1 <= at_once <= jobs for _stage, at_once in stages))

    def test_the_bounds(self):
        """A module's own bound is twice the slowest module's time and ends it before the job's, which leaves room for
        the whole set."""
        text = SCRIPT.read_text(encoding="utf-8")
        at = next(i for i, line in enumerate(text.splitlines()) if line.startswith("MODULE_BOUND_S = "))
        worst = ci_time_bounds.worst_s(ci_time_bounds.comment_beside(text, at))
        self.assertIsNotNone(worst, "its comment names the worst time and its run")
        self.assertGreaterEqual(partition.MODULE_BOUND_S, 2 * worst)
        job = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]["native-tests"]
        self.assertLess(partition.MODULE_BOUND_S + partition.AFTER_BOUND_S, job["timeout-minutes"] * 60 - 300)


if __name__ == "__main__":
    unittest.main()
