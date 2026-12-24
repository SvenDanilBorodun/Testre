# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ci.yml's Python suites run in two jobs, and the check named ``python-tests`` means that both are green.

``python-tests`` was one job; the server suite took it to 41 of its 45 minutes (2026-12-24). Its steps are now in
``python-unit-tests`` and ``server-tests``. The ruleset of ``release/**`` requires the check by its NAME (``main``
requires none), and GitHub counts a required check that was SKIPPED as passed: a job with ``needs`` is skipped when
one of them fails, unless its ``if`` says ``always()``. So this holds:

- ``python-tests`` needs exactly the two parts, always runs, and its script (run here with bash) is green for
  success and success alone: a part that failed, was cancelled (its timeout too), was skipped or gave no result at
  all is red;
- neither part can be skipped or excused: no ``if``, no ``continue-on-error``, no part without a bound;
- every command of the old job runs in exactly one part, once;
- a test that ends its own worker ends the parallel server run, red and named: without ``--max-worker-restart=0``
  pytest-xdist 3.8 waited for ever after such a crash (run 51496545916: 22 minutes at 98 %, until the job's timeout).
  Every other place that starts that suite over several workers names the option too.
"""

from __future__ import annotations

import itertools
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
CI = REPO / ".github" / "workflows" / "ci.yml"
GATE, UNIT, SERVER = "python-tests", "python-unit-tests", "server-tests"
PARTS = (UNIT, SERVER)
# What GitHub writes into needs.<job>.result; the empty string is a job that needs does not name.
RESULTS = ("success", "failure", "cancelled", "skipped", "")
# A command of each step the one job had, and the part it runs in now.
COMMANDS = {
    'python -m compileall -q "${ROOTS[@]}"': UNIT,
    "python ../.github/scripts/unit_test_partition.py main": UNIT,
    "python -m unittest discover -s app/tests -v": UNIT,
    "python -m pytest tests -q": UNIT,
    "python -m unittest discover -s tests -v": UNIT,
    "python -m pytest test/ -q -n auto --dist loadfile --max-worker-restart=0": SERVER,
    "python -m pytest test/test_tower_guard.py::test_runtime_budget_here -q": SERVER,
    "python -m pytest test/test_tower_guard.py::test_wiring_a_replay_is_one_polyline_with_the_rules_own_verdict_"
    "within_the_budget -q": SERVER,
    "python -m unittest discover -s tests -p test_pi_firewall_netns.py -v": UNIT,
}


def _jobs() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]


def _lines(job: dict) -> list[str]:
    runs = "\n".join(step.get("run", "") for step in job.get("steps") or [])
    return [line.split(" #", 1)[0].strip() for line in runs.replace("\\\n", " ").splitlines()]


def _parallel_server_run() -> list[str]:
    """The words of the parallel server run, without the environment before it."""
    (line,) = [line for line in _lines(_jobs()[SERVER]) if "pytest test/ " in line]
    words = shlex.split(line)
    return words[words.index("python"):]


class TheRequiredCheck(unittest.TestCase):
    def test_it_needs_both_parts_and_always_runs(self):
        job = _jobs()[GATE]
        self.assertEqual(set(job["needs"]), set(PARTS))
        self.assertEqual(job["if"], "${{ always() }}", "a skipped required check counts as passed")
        self.assertNotIn("name", job, "the check's name is the job's id")
        self.assertNotIn("strategy", job, "a matrix would add its values to the name")
        self.assertNotIn("continue-on-error", job)
        (step,) = job["steps"]
        self.assertFalse({"if", "continue-on-error"} & set(step))
        self.assertEqual({name: value for name, value in step["env"].items()},
                         {"UNIT": "${{ needs.%s.result }}" % UNIT, "SERVER": "${{ needs.%s.result }}" % SERVER})

    def test_only_two_successes_are_green(self):
        (step,) = _jobs()[GATE]["steps"]
        for unit, server in itertools.product(RESULTS, RESULTS):
            with self.subTest(unit=unit, server=server):
                done = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, text=True,
                                      env={"PATH": os.environ["PATH"], "UNIT": unit, "SERVER": server})
                self.assertEqual(done.returncode == 0, unit == server == "success", done.stdout + done.stderr)
                for name, result in ((UNIT, unit), (SERVER, server)):
                    if result != "success":
                        self.assertRegex(done.stdout, rf"::error::{name}\b", "it names the part")

    def test_no_part_is_skipped_excused_or_unbounded(self):
        jobs = _jobs()
        for part in PARTS:
            with self.subTest(part=part):
                job = jobs[part]
                self.assertFalse({"if", "continue-on-error", "needs", "strategy"} & set(job))
                self.assertIsInstance(job["timeout-minutes"], int)
                for step in job["steps"]:
                    self.assertFalse({"if", "continue-on-error"} & set(step), step.get("name"))


class NothingIsLost(unittest.TestCase):
    def test_every_command_of_the_one_job_runs_once_in_its_part(self):
        jobs = _jobs()
        for command, part in COMMANDS.items():
            with self.subTest(command=command):
                where = [job_id for job_id in jobs for line in _lines(jobs[job_id]) if command in " ".join(line.split())
                         and ("loadfile" in command or line.endswith(command) or "2>&1" in line)]
                self.assertEqual(where, [part])

    def test_both_parts_install_the_same_packages(self):
        """The suites skip a test whose package is missing: a list of its own could lose one without a word. The
        AprilTag detector is the server suite's alone, which fails without it (EDUBOTICS_REQUIRE_PUPIL)."""
        jobs = _jobs()
        pins = {part: {arg for line in _lines(jobs[part]) if " pip install " in f" {line} "
                       for arg in shlex.split(line) if "==" in arg} for part in PARTS}
        self.assertGreater(len(pins[UNIT]), 15)
        self.assertEqual(pins[SERVER] - pins[UNIT], {"pupil-apriltags==1.0.4"})
        self.assertEqual(pins[UNIT] - pins[SERVER], set())
        versions = {part: [str((s.get("with") or {}).get("python-version")) for s in jobs[part]["steps"]
                           if str(s.get("uses", "")).startswith("actions/setup-python@")] for part in PARTS}
        self.assertEqual(versions[SERVER], versions[UNIT], "the same interpreter")


class AWorkerThatDies(unittest.TestCase):
    """The parallel run's own options, over a suite whose fourth file ends its process in the middle."""

    def test_the_run_ends_red_and_names_the_test(self):
        try:
            import xdist  # noqa: F401
        except ImportError:
            if os.environ.get("GITHUB_ACTIONS") == "true":
                self.fail("pytest-xdist is not installed: ci.yml installs it")
            self.skipTest("pytest-xdist is not installed")
        words = _parallel_server_run()
        options = words[words.index("test/") + 1:]
        options = [w for i, w in enumerate(options) if w != "--deselect" and options[i - 1] != "--deselect"]
        options[options.index("-n") + 1] = "3"
        folder = tempfile.mkdtemp(prefix="xdist_crash_")
        self.addCleanup(shutil.rmtree, folder, True)
        os.makedirs(os.path.join(folder, "test"))
        for k in range(8):
            with open(os.path.join(folder, "test", f"test_part_{k}.py"), "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent(f"""
                    import os, signal, time
                    import pytest

                    @pytest.mark.parametrize("n", range(20))
                    def test_one(n):
                        time.sleep(0.01)
                        if {k} == 3 and n == 9:
                            os.kill(os.getpid(), signal.SIGKILL)
                    """))
        try:
            done = subprocess.run([sys.executable, "-m", "pytest", "test/", *options, "-p", "no:cacheprovider"],
                                  cwd=folder, capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            self.fail("the run hangs after a worker's death")
        self.assertEqual(done.returncode, 1, done.stdout[-3000:])
        self.assertRegex(done.stdout, r"crashed while running 'test/test_part_3\.py::test_one\[9\]'")
        self.assertRegex(done.stdout, r"1 failed, \d+ passed")

    def test_no_place_starts_the_suite_over_workers_without_the_option(self):
        """Workflows (native-proof.yml's Windows leg hands its words to PowerShell), scripts and the commands the
        documents hand out; docs/ is the record of what once ran."""
        files = subprocess.run(["git", "grep", "-lI", "loadfile", "--", ".", ":!docs"], cwd=REPO, check=True,
                               capture_output=True, text=True).stdout.splitlines()
        starts = [(name, line) for name in files
                  for line in re.sub(r"[\\`]\n", " ", (REPO / name).read_text(encoding="utf-8")).splitlines()
                  if re.search(r"\bpytest\W+test/\W.*\bloadfile\b", line)]
        places = [name for name, _line in starts if name.startswith(".github/")]
        self.assertEqual(places, [".github/workflows/ci.yml"] + [".github/workflows/native-proof.yml"] * 2)
        for name, line in starts:
            with self.subTest(place=name):
                self.assertRegex(line, r"--max-worker-restart=0(?!\d)", line.strip()[:200])


if __name__ == "__main__":
    unittest.main()
