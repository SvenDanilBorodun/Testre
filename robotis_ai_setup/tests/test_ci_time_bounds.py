# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every time bound of ci.yml is at least twice the worst time measured, and the long jobs say when it is not.

Owner rule 2026-12-13. native-tests had reached 39 of its 50 minutes and nothing said so (run 51580569984), since the
time beside a bound was only text. So the comment beside each ``timeout-minutes`` names the worst time and its run in
one form (ci_time_bounds.py), and this holds the bound to twice of it. native-proof.yml's bounds are
test_native_proof_workflow.py's, a module's own is test_ci_unit_test_partition.py's.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import yaml

import ci_time_bounds

REPO = Path(__file__).resolve().parents[2]
CI = REPO / ".github" / "workflows" / "ci.yml"
NOTICE = REPO / ".github" / "scripts" / "bound_notice.py"
# A job with a longer bound than this measures itself.
LONG_MINUTES = 30


class EveryBoundIsTwiceTheWorstMeasuredTime(unittest.TestCase):
    def test_each_bound_of_ci_yml(self):
        text = CI.read_text(encoding="utf-8")
        found = [(at, int(m.group(1))) for at, line in enumerate(text.splitlines())
                 if (m := re.match(r" +timeout-minutes: (\d+)\b", line))]
        jobs = yaml.safe_load(text)["jobs"]
        bounds = [entry["timeout-minutes"] for job in jobs.values() for entry in (job, *job.get("steps", ()))
                  if "timeout-minutes" in entry]
        self.assertEqual([minutes for _at, minutes in found], bounds, "every bound is read, in the file's order")
        for at, minutes in found:
            with self.subTest(line=at + 1):
                worst = ci_time_bounds.worst_s(ci_time_bounds.comment_beside(text, at))
                self.assertIsNotNone(worst, "its comment names the worst time and its run")
                self.assertGreaterEqual(60 * minutes, 2 * worst)

    def test_no_job_is_without_a_bound(self):
        jobs = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
        self.assertEqual([job_id for job_id, job in jobs.items() if "timeout-minutes" not in job], ["native-proof"],
                         "GitHub's own is six hours; the called workflow's jobs have theirs")


class TheReaderOfTheComment(unittest.TestCase):
    def test_on_the_line_and_above_it(self):
        for text, worst in (
                ("    x: 1\n    timeout-minutes: 5  # the worst measured is 27 s (run 51409970096)\n", 27),
                ("    # Bound: the worst measured\n    # is 1 246 s (run 51546821159).\n    timeout-minutes: 50\n", 1246),
                ("    # the worst measured is 9 s (run 51546821159)\n    x: 1\n    timeout-minutes: 50\n", None),
                ("    timeout-minutes: 50  # the worst measured is 9 s\n", None)):
            with self.subTest(text=text):
                at = next(i for i, line in enumerate(text.splitlines()) if "timeout-minutes" in line)
                self.assertEqual(ci_time_bounds.worst_s(ci_time_bounds.comment_beside(text, at)), worst)


class ALongJobSaysWhenItsBoundIsTooShort(unittest.TestCase):
    CALL = "python3 -I .github/scripts/bound_notice.py"

    def test_every_long_job_ends_with_it_and_no_other(self):
        jobs = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
        long = [job_id for job_id, job in jobs.items() if job.get("timeout-minutes", 0) > LONG_MINUTES]
        self.assertEqual(set(long), {"python-unit-tests", "server-tests", "native-tests", "firmware-build"})
        for job_id, job in jobs.items():
            steps = job.get("steps") or []
            with self.subTest(job=job_id):
                self.assertEqual([i for i, step in enumerate(steps) if "bound_notice" in step.get("run", "")],
                                 [len(steps) - 1] if job_id in long else [])
                if job_id in long:
                    self.assertEqual({k: v for k, v in steps[-1].items() if k != "name"}, {"run": self.CALL})
                    self.assertTrue(steps[0]["uses"].startswith("actions/checkout@"), "the checkout is its clock")

    def _say(self, job: str, took_s: float, minutes: int = 60) -> subprocess.CompletedProcess:
        """The script in a checkout that is ``took_s`` seconds old, whose ci.yml bounds ``job`` with ``minutes``."""
        with tempfile.TemporaryDirectory() as tmp:
            for folder in (".git", ".github/workflows"):
                os.makedirs(os.path.join(tmp, folder))
            head = Path(tmp, ".git", "HEAD")
            head.write_text("x", encoding="utf-8")
            os.utime(head, (time.time() - took_s,) * 2)
            Path(tmp, ".github", "workflows", "ci.yml").write_text(
                f"jobs:\n  other:\n    timeout-minutes: 1\n  long-job:\n    # a comment\n\n    timeout-minutes: {minutes}\n"
                "    steps:\n      - run: x\n        timeout-minutes: 2\n  boundless:\n    steps:\n"
                "      - run: x\n        timeout-minutes: 2\n  last:\n    timeout-minutes: 3\n", encoding="utf-8")
            return subprocess.run([sys.executable, "-I", str(NOTICE)], cwd=tmp, env={"GITHUB_JOB": job},
                                  capture_output=True, text=True, timeout=60)

    def test_over_half_of_its_bound_a_notice_and_under_it_none(self):
        for took, notices in ((1700, 0), (1900, 1), (4000, 1)):
            with self.subTest(took=took):
                done = self._say("long-job", took)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertRegex(done.stdout, rf"(?m)^long-job: {took // 10}\d s of its bound of 3600 s$")
                self.assertEqual(done.stdout.count("::notice title=Raise a bound::long-job took "), notices)

    def test_a_job_that_is_not_there_or_has_no_bound_is_an_error(self):
        """Never the bound of the next job, or of a step."""
        for job in ("nobody", "boundless"):
            with self.subTest(job=job):
                self.assertNotEqual(self._say(job, 10).returncode, 0)

    def test_it_reads_the_real_ci_yml(self):
        jobs = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
        sys.path.insert(0, str(NOTICE.parent))
        self.addCleanup(sys.path.remove, str(NOTICE.parent))
        import bound_notice
        for job_id, job in jobs.items():
            if "timeout-minutes" in job:
                self.assertEqual(bound_notice.bound_s(CI.read_text(encoding="utf-8"), job_id), 60 * job["timeout-minutes"])


if __name__ == "__main__":
    unittest.main()
