# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every job of every workflow GitHub runs names a pinned runner (owner, 2026-12-14).

``ubuntu-latest`` moved every Linux job of this repository from Ubuntu 24.04 to 26.04
between 2026-11-12 and 2026-11-15 without a commit, the release builds and the
production deploys included (GitHub's announced migration of that label). The owner
pinned the labels instead: x86 Linux ``ubuntu-26.04``, the opi legs
``ubuntu-24.04-arm``, Windows ``windows-2025``. A later move is a deliberate pull
request that changes the workflows and ``RUNNER_LABELS`` together.

This holds every workflow file in the repository root's ``.github/workflows/`` to:

* no moving ``-latest`` runner label (ubuntu, windows, macos; any case) anywhere in its
  text, comments and scripts included, so neither a job, a matrix value, an expression
  nor a reusable workflow's input can bring one back;
* every job either calls a workflow of this directory or names its runner in a form
  read here (a label, a list of labels, or ``${{ matrix.<key> }}`` over a literal
  matrix), and every label it can run on is one of ``RUNNER_LABELS``. Any other form
  (another expression, a runner group, a matrix built by an expression, a remote
  reusable workflow) fails: a runner this cannot read never passes;
* every label of ``RUNNER_LABELS`` is used, so the set stays exactly the decision.

GitHub runs only the workflows in the repository root's ``.github/workflows/``.
``open_manipulator/.github/workflows/`` and ``physical_ai_tools/.github/workflows/``
are absorbed upstream files GitHub never runs: they are out of scope here and keep
their upstream labels.
"""

from __future__ import annotations

import re
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

_REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = _REPO / ".github" / "workflows"
# The owner's pins (2026-12-14): x86 Linux, the opi legs' arm64 Linux, the Windows builds.
RUNNER_LABELS = frozenset({"ubuntu-26.04", "ubuntu-24.04-arm", "windows-2025"})
# A label GitHub points at a newer image by itself.
MOVING_LABEL = re.compile(r"\b(?:ubuntu|windows|macos)-latest\b", re.IGNORECASE)
_MATRIX_VALUE = re.compile(r"^\$\{\{\s*matrix\.([A-Za-z_][\w-]*)\s*\}\}$")
_LOCAL_WORKFLOW = re.compile(r"^\./\.github/workflows/[^/]+\.ya?ml$")


def workflow_files(root: Path = WORKFLOWS) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_file() and p.suffix in (".yml", ".yaml"))


def _matrix_labels(key: str, strategy: object) -> list[object]:
    matrix = strategy.get("matrix") if isinstance(strategy, dict) else None
    if not isinstance(matrix, dict):
        raise ValueError(f"runs-on reads matrix.{key}, but the matrix is not a literal mapping")
    labels: list[object] = []
    axis = matrix.get(key)
    if axis is not None:
        if not isinstance(axis, list):
            raise ValueError(f"the matrix axis {key} is not a literal list")
        labels += axis
    include = matrix.get("include", [])
    if not isinstance(include, list):
        raise ValueError("the matrix include is not a literal list")
    for entry in include:
        if not isinstance(entry, dict):
            raise ValueError("a matrix include entry is not a mapping")
        if key in entry:
            labels.append(entry[key])
        elif axis is None:
            raise ValueError(f"a matrix include entry has no {key}, so its runs-on is empty")
    if not labels:
        raise ValueError(f"the matrix gives matrix.{key} no value")
    return labels


def runner_labels(job: object) -> list[str]:
    """Every label a job can run on; ValueError for a form this does not read."""
    if not isinstance(job, dict):
        raise ValueError("the job is not a mapping")
    if "uses" in job:
        if "runs-on" in job or not _LOCAL_WORKFLOW.match(str(job["uses"])):
            raise ValueError(f"calls {job['uses']!r}, not a workflow of this directory")
        return []
    if "runs-on" not in job:
        raise ValueError("names no runs-on")
    runs_on = job["runs-on"]
    values = runs_on if isinstance(runs_on, list) else [runs_on]
    if not values:
        raise ValueError("runs-on is an empty list")
    labels: list[str] = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError(f"runs-on {value!r} is not a label (a runner group or a mapping)")
        found = _MATRIX_VALUE.match(value.strip())
        if found:
            for label in _matrix_labels(found.group(1), job.get("strategy")):
                for one in (label if isinstance(label, list) else [label]):
                    if not isinstance(one, str) or "${{" in one:
                        raise ValueError(f"the matrix gives runs-on {one!r}, not a literal label")
                    labels.append(one)
        elif "${{" in value:
            raise ValueError(f"runs-on {value!r} is an expression this does not read")
        else:
            labels.append(value)
    return labels


def check(text: str) -> tuple[list[str], set[str]]:
    """(the problems of one workflow's text, the labels its jobs run on)."""
    problems = [f"line {n}: a moving runner label: {line.strip()}"
                for n, line in enumerate(text.splitlines(), 1) if MOVING_LABEL.search(line)]
    doc = yaml.safe_load(text)
    jobs = doc.get("jobs") if isinstance(doc, dict) else None
    if not isinstance(jobs, dict) or not jobs:
        return problems + ["no jobs"], set()
    used: set[str] = set()
    for job_id, job in jobs.items():
        try:
            labels = runner_labels(job)
        except ValueError as exc:
            problems.append(f"job {job_id}: {exc}")
            continue
        used.update(labels)
        problems += [f"job {job_id}: runs on {label!r}, not one of {sorted(RUNNER_LABELS)}"
                     for label in labels if label not in RUNNER_LABELS]
    return problems, used


class TheRootWorkflowsPinTheirRunners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = workflow_files()
        cls.results = {p.name: check(p.read_text(encoding="utf-8")) for p in cls.files}

    def test_the_scan_sees_the_workflows(self):
        # Never a vacuous pass: the directory holds the workflows CI and every release run.
        self.assertIn("ci.yml", self.results)
        self.assertIn("release.yml", self.results)
        self.assertIn("release-installer.yml", self.results)
        self.assertIn("installer-build.yml", self.results)

    def test_every_job_runs_on_a_pinned_label(self):
        for name, (problems, _) in self.results.items():
            with self.subTest(workflow=name):
                self.assertEqual(problems, [])

    def test_every_pinned_label_is_used(self):
        used = set().union(*(labels for _, labels in self.results.values()))
        self.assertEqual(used, set(RUNNER_LABELS))

    def test_the_scan_reads_both_suffixes_and_only_the_directory_itself(self):
        # GitHub runs .yml and .yaml files of the directory itself, never a subdirectory's.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a.yml", "b.yaml", "c.txt", "sub/d.yml"):
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_text("jobs: {}\n", encoding="utf-8")
            self.assertEqual([p.name for p in workflow_files(root)], ["a.yml", "b.yaml"])


_CLEAN = """\
name: t
on: push
jobs:
  linux:
    runs-on: ubuntu-26.04
    steps:
      - run: echo
  legs:
    runs-on: ${{ matrix.runner }}
    strategy:
      matrix:
        include:
          - platform: amd64
            runner: ubuntu-26.04
          - platform: opi
            runner: ubuntu-24.04-arm
    steps:
      - run: echo
  windows:
    runs-on: windows-2025
    steps:
      - run: echo
  call:
    uses: ./.github/workflows/other.yml
"""


def _with_job(job: str) -> str:
    """The clean workflow plus one job ``x`` whose keys are ``job`` (YAML, unindented)."""
    return _CLEAN + "  x:\n" + textwrap.indent(textwrap.dedent(job), "    ")


def _runs_on(value: str) -> str:
    return _with_job(f"runs-on: {value}\nsteps:\n  - run: echo\n")


class TheFenceRefusesWhatItMust(unittest.TestCase):
    """The negative controls: every planted form fails, the clean workflow passes."""

    def assertRefused(self, text: str, needle: str):
        problems, _ = check(text)
        self.assertTrue(any(needle in p for p in problems), problems)

    def test_the_clean_workflow_passes(self):
        self.assertEqual(check(_CLEAN), ([], set(RUNNER_LABELS)))

    def test_a_planted_moving_label(self):
        for label in ("ubuntu-latest", "windows-latest", "macos-latest", "Ubuntu-Latest",
                      "macos-latest-xlarge"):
            with self.subTest(label=label):
                self.assertRefused(_runs_on(label), "a moving runner label")

    def test_a_matrix_entry(self):
        self.assertRefused(_CLEAN.replace("runner: ubuntu-26.04", "runner: ubuntu-latest"),
                           "a moving runner label")
        self.assertRefused(_with_job("""\
            runs-on: ${{ matrix.os }}
            strategy:
              matrix:
                os: [ubuntu-26.04, ubuntu-22.04]
            """), "runs on 'ubuntu-22.04'")

    def test_an_expression(self):
        for value, needle in (
                ("${{ inputs.os || 'ubuntu-latest' }}", "a moving runner label"),
                ("${{ fromJSON('[\"ubuntu-latest\"]') }}", "a moving runner label"),
                ("${{ vars.RUNNER }}", "an expression this does not read"),
                ("${{ format('ubuntu-{0}', 'latest') }}", "an expression this does not read")):
            with self.subTest(runs_on=value):
                self.assertRefused(_runs_on(value), needle)

    def test_a_matrix_this_cannot_read(self):
        for strategy, needle in (
                ("matrix: ${{ fromJSON(needs.a.outputs.m) }}", "not a literal mapping"),
                ("matrix:\n  runner: ${{ fromJSON(needs.a.outputs.m) }}", "not a literal list"),
                ("matrix:\n  include: ${{ fromJSON(needs.a.outputs.m) }}", "include is not a literal list"),
                ("matrix:\n  include:\n    - runner: ${{ inputs.r }}", "not a literal label"),
                ("matrix:\n  include:\n    - platform: amd64", "its runs-on is empty")):
            with self.subTest(strategy=strategy):
                self.assertRefused(_with_job("runs-on: ${{ matrix.runner }}\nstrategy:\n"
                                             + textwrap.indent(strategy, "  ") + "\n"), needle)

    def test_a_label_outside_the_decision(self):
        for label in ("ubuntu-24.04", "ubuntu-22.04", "ubuntu-26.04-arm", "windows-2022",
                      "windows-2025-vs2026", "ubuntu-slim", "self-hosted"):
            with self.subTest(label=label):
                self.assertRefused(_runs_on(label), f"runs on {label!r}")

    def test_a_list_a_group_and_no_runner_or_job(self):
        self.assertRefused(_runs_on("[self-hosted, linux]"), "runs on 'self-hosted'")
        self.assertRefused(_runs_on("[ubuntu-26.04, self-hosted]"), "runs on 'self-hosted'")
        self.assertRefused(_runs_on("{group: larger, labels: [ubuntu-26.04]}"), "not a label")
        self.assertRefused(_runs_on("[]"), "an empty list")
        self.assertRefused(_with_job("steps:\n  - run: echo\n"), "names no runs-on")
        self.assertRefused("name: t\non: push\n", "no jobs")

    def test_a_reusable_call(self):
        self.assertRefused(_with_job("""\
            uses: ./.github/workflows/other.yml
            with:
              runner: ubuntu-latest
            """), "a moving runner label")
        self.assertRefused(_with_job(
            "uses: octo/elsewhere/.github/workflows/build.yml@0123456789abcdef0123456789abcdef01234567\n"),
            "not a workflow of this directory")

    def test_a_comment_and_an_alias(self):
        self.assertRefused(_CLEAN.replace("  linux:", "  # was ubuntu-latest\n  linux:"),
                           "a moving runner label")
        aliased = _CLEAN.replace("on: push", "on: push\nx-runner: &runner windows-2022").replace(
            "runs-on: windows-2025", "runs-on: *runner")
        self.assertRefused(aliased, "runs on 'windows-2022'")

    def test_an_unused_pin_shows_in_the_labels(self):
        problems, used = check(_CLEAN.replace("runs-on: windows-2025", "runs-on: ubuntu-26.04"))
        self.assertEqual(problems, [])
        self.assertEqual(used, {"ubuntu-26.04", "ubuntu-24.04-arm"})


if __name__ == "__main__":
    unittest.main()
