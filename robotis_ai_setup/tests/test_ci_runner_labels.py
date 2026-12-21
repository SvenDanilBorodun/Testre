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
  read here (a label, a list of labels, ``${{ matrix.<key> }}`` over a literal matrix, or
  ``${{ inputs.<name> || '<label>' }}``, a called workflow's runner input with its pinned
  fallback), and every label it can run on is one of ``RUNNER_LABELS``: the fallback, and
  every literal label a caller passes for such an input. Any other form (another
  expression, a runner group, a matrix built by an expression, a remote reusable
  workflow) fails: a runner this cannot read never passes;
* every label of ``RUNNER_LABELS`` is used, so the set stays exactly the decision.

The one exception is ``CANARY``, the weekly canary on GitHub's NEWEST images (owner,
2026-12-14): it alone may name moving labels, exactly ``CANARY_LABELS``, so a newer image
that breaks the native proof or the installer build turns it red before a pin moves. It
must never block a merge or a release and never write anything, so this also holds it to:

* its triggers are exactly one weekly ``schedule`` and ``workflow_dispatch`` (no pull
  request, push or call: it is never a check anything waits for);
* one run at a time and never cancelled (its ``concurrency``), ``permissions`` exactly
  ``contents: read``, no credential, repository variable or release channel named anywhere,
  and no ``needs.`` or ``inputs.`` reference anywhere (it has no job output and no input, so
  GitHub would read an empty string);
* its jobs are exactly ``CANARY_CALLS``, each a call of the workflow it watches and nothing else
  (no permission, environment, secret, condition, ``needs`` or step of its own), so no copy of
  what it watches can drift: ``native-proof.yml`` itself (owner Q8, 2026-12-15, E2E-22) and
  ``installer-build.yml``, the read-only build ``release-installer.yml`` calls (owner, P19b,
  2026-12-15), each on the moving counterparts of the labels its jobs pin, with the proof's
  summaries and the build's ``.exe`` left unuploaded (``skip-upload``), and no secret. A called
  workflow sees the canary's event, and native-proof's ``changes`` job runs every leg on a
  schedule and on a dispatch, so no leg skips; the build has no ``version_tag`` here, so its
  payload pins ``latest``, as the copies it replaced did.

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
# A called workflow's runner input with its pinned fallback (a push or a dispatch gives no input).
_INPUT_VALUE = re.compile(r"^\$\{\{\s*inputs\.([A-Za-z_][\w-]*)\s*\|\|\s*'([^'$]+)'\s*\}\}$")
_LOCAL_WORKFLOW = re.compile(r"^\./\.github/workflows/[^/]+\.ya?ml$")

# The weekly canary (owner, 2026-12-14): the one file that may name a moving label, and only these.
CANARY = "canary-latest-images.yml"
CANARY_LABELS = frozenset({"ubuntu-latest", "windows-latest"})
# Weekly: one minute, one hour, any day of the month, any month, one day of the week.
_WEEKLY_CRON = re.compile(r"^\d{1,2} \d{1,2} \* \* [0-6]$")
# A credential, a repository variable or the release channel, named anywhere but in a comment.
_CREDENTIAL = re.compile(r"\bsecrets\b|\bvars\.|github\.token|RELEASES_REPO", re.IGNORECASE)
# A job output or an input: the canary has no `changes` job and no input, so GitHub reads either
# as an empty string and whatever it gates skips every week without a sound.
_ABSENT_CONTEXT = re.compile(r"\bneeds\.|\binputs\.")
# The canary's jobs, each a call of what it watches on the moving labels (owner Q8 and P19b, 2026-12-15):
# native-proof.yml itself, its summaries in the job log only, and the installer's read-only build, its .exe
# not uploaded (the rootfs still crosses to the installer job as the build's own artifact). Nothing else:
# no secret, no permission, no condition.
CANARY_CALLS = {
    "native-proof": {
        "uses": "./.github/workflows/native-proof.yml",
        "with": {"runner-linux": "ubuntu-latest", "runner-windows": "windows-latest", "skip-upload": True},
    },
    "installer-build": {
        "uses": "./.github/workflows/installer-build.yml",
        "with": {"runner-linux": "ubuntu-latest", "runner-windows": "windows-latest", "skip-upload": True},
    },
}
# The pinned label of each watched job and the moving label the canary passes for it.
MOVING_COUNTERPART = {"ubuntu-26.04": "ubuntu-latest", "windows-2025": "windows-latest"}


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


def runner_inputs(path: Path) -> set[str]:
    """The inputs a workflow of this directory reads in a ``runs-on`` (``${{ inputs.<name> || '<label>' }}``);
    empty for a file that is not there."""
    if not path.is_file():
        return set()
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    jobs = doc.get("jobs") if isinstance(doc, dict) else None
    found = set()
    for job in (jobs or {}).values():
        runs_on = job.get("runs-on") if isinstance(job, dict) else None
        for value in (runs_on if isinstance(runs_on, list) else [runs_on]):
            matched = _INPUT_VALUE.match(value.strip()) if isinstance(value, str) else None
            if matched:
                found.add(matched.group(1))
    return found


def runner_labels(job: object, root: Path = WORKFLOWS) -> list[str]:
    """Every label a job can run on; ValueError for a form this does not read. A call runs on the labels it
    passes for the called workflow's runner inputs (its jobs' own fallbacks are checked in that file)."""
    if not isinstance(job, dict):
        raise ValueError("the job is not a mapping")
    if "uses" in job:
        if "runs-on" in job or not _LOCAL_WORKFLOW.match(str(job["uses"])):
            raise ValueError(f"calls {job['uses']!r}, not a workflow of this directory")
        passed = job.get("with") or {}
        labels = []
        for name in sorted(runner_inputs(root / Path(str(job["uses"])).name)):
            if name not in passed:
                continue
            value = passed[name]
            if not isinstance(value, str) or "${{" in value:
                raise ValueError(f"passes {name} {value!r}, not a literal label")
            labels.append(value)
        return labels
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
        elif _INPUT_VALUE.match(value.strip()):
            labels.append(_INPUT_VALUE.match(value.strip()).group(2))
        elif "${{" in value:
            raise ValueError(f"runs-on {value!r} is an expression this does not read")
        else:
            labels.append(value)
    return labels


def check(text: str, allowed: frozenset = RUNNER_LABELS, moving: bool = False) -> tuple[list[str], set[str]]:
    """(the problems of one workflow's text, the labels its jobs run on). ``moving`` is the canary's
    licence to name moving labels; ``allowed`` the labels its jobs may run on."""
    problems = [] if moving else [f"line {n}: a moving runner label: {line.strip()}"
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
        problems += [f"job {job_id}: runs on {label!r}, not one of {sorted(allowed)}"
                     for label in labels if label not in allowed]
    return problems, used


def rules_for(name: str) -> tuple[frozenset, bool]:
    """The labels a workflow file may run on, and whether it may name moving ones."""
    return (CANARY_LABELS, True) if name == CANARY else (RUNNER_LABELS, False)


def _scalars(node: object):
    """Every mapping key and string value of a parsed document (a comment is not in it)."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _scalars(value)
    elif isinstance(node, list):
        for item in node:
            yield from _scalars(item)
    elif isinstance(node, str):
        yield node


def canary_problems(text: str) -> list[str]:
    """What would let the canary block a merge or a release, or write anything."""
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict):
        return ["the canary is not a mapping"]
    problems = []
    # PyYAML reads the bare key `on` as the boolean true (YAML 1.1).
    on = doc.get("on", doc.get(True))
    if not isinstance(on, dict) or set(on) != {"schedule", "workflow_dispatch"}:
        problems.append(f"triggers {sorted(map(str, on)) if isinstance(on, dict) else on!r}, "
                        "not exactly schedule and workflow_dispatch")
    else:
        crons = on["schedule"]
        if not (isinstance(crons, list) and len(crons) == 1 and isinstance(crons[0], dict)
                and set(crons[0]) == {"cron"} and _WEEKLY_CRON.match(str(crons[0]["cron"]))):
            problems.append(f"schedule {crons!r} is not one weekly cron")
        if on["workflow_dispatch"] not in (None, {}):
            problems.append("workflow_dispatch takes inputs")
    if doc.get("permissions") != {"contents": "read"}:
        problems.append(f"permissions {doc.get('permissions')!r}, not exactly contents: read")
    if doc.get("concurrency") != {"group": "canary-latest-images", "cancel-in-progress": False}:
        problems.append(f"concurrency {doc.get('concurrency')!r}, not one canary at a time, never cancelled")
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        return problems + ["no jobs"]
    if set(map(str, jobs)) != set(CANARY_CALLS):
        problems.append(f"jobs {sorted(map(str, jobs))}, not exactly the calls {sorted(CANARY_CALLS)}")
    for job_id, job in jobs.items():
        call = CANARY_CALLS.get(str(job_id))
        if not isinstance(job, dict) or {key: value for key, value in job.items() if key != "name"} != call:
            problems.append(f"job {job_id}: not exactly the call {call!r}")
    problems += [f"names {s!r}" for s in _scalars(doc) if _CREDENTIAL.search(s)]
    problems += [f"reads {s!r}, a context the canary has no value for" for s in _scalars(doc)
                 if _ABSENT_CONTEXT.search(s)]
    return problems


class TheRootWorkflowsPinTheirRunners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = workflow_files()
        cls.results = {p.name: check(p.read_text(encoding="utf-8"), *rules_for(p.name)) for p in cls.files}

    def test_the_scan_sees_the_workflows(self):
        # Never a vacuous pass: the directory holds the workflows CI and every release run, and the
        # one file the moving labels are allowed in exists.
        self.assertIn("ci.yml", self.results)
        self.assertIn("release.yml", self.results)
        self.assertIn("release-installer.yml", self.results)
        self.assertIn("installer-build.yml", self.results)
        self.assertIn(CANARY, self.results)

    def test_every_job_runs_on_a_pinned_label(self):
        for name, (problems, _) in self.results.items():
            with self.subTest(workflow=name):
                self.assertEqual(problems, [])

    def test_every_pinned_label_is_used(self):
        used = set().union(*(labels for name, (_, labels) in self.results.items() if name != CANARY))
        self.assertEqual(used, set(RUNNER_LABELS))
        self.assertEqual(self.results[CANARY][1], set(CANARY_LABELS))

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
                ("${{ format('ubuntu-{0}', 'latest') }}", "an expression this does not read"),
                # A runner input must carry its pinned fallback, and the fallback is a label like any other.
                ("${{ inputs.os }}", "an expression this does not read"),
                ("${{ inputs.os || vars.RUNNER }}", "an expression this does not read"),
                ("${{ inputs.os || 'ubuntu-22.04' }}", "runs on 'ubuntu-22.04'")):
            with self.subTest(runs_on=value):
                self.assertRefused(_runs_on(value), needle)
        self.assertEqual(check(_runs_on("${{ inputs.os || 'windows-2025' }}")), ([], set(RUNNER_LABELS)))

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
        # What a caller passes for a called workflow's runner input is a label like any other.
        for passed, needle in (("ubuntu-22.04", "runs on 'ubuntu-22.04'"),
                               ("${{ vars.RUNNER }}", "not a literal label")):
            with self.subTest(passed=passed):
                self.assertRefused(_with_job(f"uses: ./.github/workflows/native-proof.yml\n"
                                             f"with:\n  runner-windows: {passed!r}\n"), needle)
        problems, used = check(_with_job("uses: ./.github/workflows/native-proof.yml\n"
                                         "with:\n  runner-linux: ubuntu-24.04-arm\n  skip-upload: true\n"))
        self.assertEqual((problems, used), ([], set(RUNNER_LABELS)))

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


def _read(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


class TheCanaryIsHarmless(unittest.TestCase):
    """The canary on the newest images never blocks a merge or a release and writes nothing."""

    @classmethod
    def setUpClass(cls):
        cls.text = _read(CANARY)

    def test_the_canary_passes(self):
        self.assertEqual(canary_problems(self.text), [])

    def test_its_moving_labels_are_allowed_in_that_one_file(self):
        # Under any other file name, or with any other label, the label fence refuses it.
        self.assertEqual(check(self.text, *rules_for(CANARY)), ([], set(CANARY_LABELS)))
        problems, _ = check(self.text, *rules_for("canary-renamed.yml"))
        self.assertTrue(any("a moving runner label" in p for p in problems), problems)
        for call in (_PROOF_CALL, _BUILD_CALL):
            for label in ("macos-latest", "windows-2025"):
                with self.subTest(call=call.split("/")[-1].strip(), label=label):
                    self.assertIn(call, self.text)
                    problems, _ = check(self.text.replace(call, call.replace("windows-latest", label)),
                                        *rules_for(CANARY))
                    self.assertTrue(any(f"runs on {label!r}" in p for p in problems), problems)

    def test_the_planted_ways_to_block_or_to_write_are_caught(self):
        proof_uses = "    uses: ./.github/workflows/native-proof.yml\n"
        build_uses = "    uses: ./.github/workflows/installer-build.yml\n"
        build_with = build_uses + "    with:\n"
        not_the_build = "job installer-build: not exactly the call"
        planted = {
            "a pull_request trigger": ("on:\n", "on:\n  pull_request:\n", "triggers"),
            "a pull_request_target trigger": ("on:\n", "on:\n  pull_request_target:\n", "triggers"),
            "a push trigger": ("on:\n", "on:\n  push:\n    branches: [main]\n", "triggers"),
            "a workflow_call trigger": ("on:\n", "on:\n  workflow_call:\n", "triggers"),
            "a daily schedule": ('"17 3 * * 1"', '"17 3 * * *"', "weekly cron"),
            "a second schedule": ('    - cron: "17 3 * * 1"\n', '    - cron: "17 3 * * 1"\n    - cron: "17 4 * * 1"\n',
                                  "weekly cron"),
            "dispatch inputs": ("  workflow_dispatch:\n",
                                "  workflow_dispatch:\n    inputs:\n      runner:\n        type: string\n", "inputs"),
            "contents: write": ("permissions:\n  contents: read\n", "permissions:\n  contents: write\n", "permissions"),
            "write-all": ("permissions:\n  contents: read\n", "permissions: write-all\n", "permissions"),
            "a second permission": ("permissions:\n  contents: read\n",
                                    "permissions:\n  contents: read\n  packages: write\n", "permissions"),
            # One canary at a time, never cancelled: a dispatch waits for the weekly run.
            "a cancelling canary": ("  cancel-in-progress: false\n", "  cancel-in-progress: true\n", "concurrency"),
            "a group per run": ("  group: canary-latest-images\n", "  group: canary-${{ github.run_id }}\n",
                                "concurrency"),
            "no concurrency group": ("concurrency:\n", "x-concurrency:\n", "concurrency"),
            # Each call is CANARY_CALLS whole: no permission, environment, secret, condition or chain of its own.
            "a call's permission": (build_uses, build_uses + "    permissions:\n      contents: write\n", not_the_build),
            "an environment": (build_uses, build_uses + "    environment: production\n", not_the_build),
            "a secret handed to the build": (build_uses, build_uses + "    secrets:\n      T: ${{ secrets.HF_TOKEN }}\n",
                                             "names"),
            "every secret handed to the build": (build_uses, build_uses + "    secrets: inherit\n", not_the_build),
            "a repository variable": (build_with, build_with + "      version_tag: ${{ vars.TAG }}\n", "names"),
            "the job token": (build_with, build_with + "      version_tag: ${{ github.token }}\n", "names"),
            "the release channel": (build_with, build_with + "      version_tag: RELEASES_REPO\n", "names"),
            "a version": (build_with, build_with + "      version_tag: v9.9.9\n", not_the_build),
            "an input": (build_with, build_with + "      version_tag: ${{ inputs.version_tag }}\n", "the canary has no"),
            "a job output": (build_with, build_with + "      version_tag: ${{ needs.native-proof.outputs.x }}\n",
                             "the canary has no"),
            "a call that may fail green": (build_uses, build_uses + "    continue-on-error: true\n", not_the_build),
            "a skipped call": (build_uses, build_uses + "    if: false\n", not_the_build),
            "a chained call": (build_uses, build_uses + "    needs: native-proof\n", not_the_build),
            "the build on a pinned label": (_BUILD_CALL, _BUILD_CALL.replace("ubuntu-latest", "ubuntu-26.04"), not_the_build),
            "the build uploading its .exe": (_BUILD_CALL, _BUILD_CALL.replace("skip-upload: true", "skip-upload: false"),
                                             not_the_build),
            "the build without its upload switch": (_BUILD_CALL, _BUILD_CALL.replace("      skip-upload: true\n", ""),
                                                    not_the_build),
            # The writer instead of the read-only build (GitHub would refuse the call at startup).
            "the release workflow called": (build_uses, "    uses: ./.github/workflows/release-installer.yml\n",
                                            not_the_build),
            "the proof on a pinned label": (_PROOF_CALL, _PROOF_CALL.replace("ubuntu-latest", "ubuntu-26.04"),
                                            "job native-proof: not exactly the call"),
            "the proof uploading": (_PROOF_CALL, _PROOF_CALL.replace("skip-upload: true", "skip-upload: false"),
                                    "job native-proof: not exactly the call"),
            "the proof handed every secret": (proof_uses, proof_uses + "    secrets: inherit\n",
                                              "job native-proof: not exactly the call"),
            "the proof skipped": (proof_uses, proof_uses + "    if: false\n", "job native-proof: not exactly the call"),
            "another workflow called for the proof": (proof_uses, "    uses: ./.github/workflows/release-installer.yml\n",
                                                      "job native-proof: not exactly the call"),
            "a call gone": ("  native-proof:\n", "  native-proof-gone:\n", "not exactly the calls"),
            # A job of its own: a copy of what a call runs, an upload, anything with steps.
            "an installer copy": ("\njobs:\n", "\njobs:\n  installer:\n    runs-on: windows-latest\n    steps:\n"
                                  "      - run: pyinstaller build.spec --clean --noconfirm\n", "not exactly the calls"),
            "an upload": ("\njobs:\n", "\njobs:\n  upload:\n    runs-on: ubuntu-latest\n    steps:\n"
                          "      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2\n"
                          "        with:\n          name: x\n          path: .\n", "not exactly the calls"),
        }
        for label, (old, new, needle) in planted.items():
            with self.subTest(label):
                self.assertEqual(self.text.count(old), 1, label)
                text = self.text.replace(old, new, 1)
                problems = canary_problems(text)
                self.assertTrue(any(needle in p for p in problems), (label, problems))


# The two calls as the canary writes them.
_PROOF_CALL = ("    uses: ./.github/workflows/native-proof.yml\n    with:\n      runner-linux: ubuntu-latest\n"
               "      runner-windows: windows-latest\n      skip-upload: true\n")
_BUILD_CALL = _PROOF_CALL.replace("native-proof.yml", "installer-build.yml")


class TheCanaryCallsTheProofItWatches(unittest.TestCase):
    """native-proof.yml is called, not copied (owner Q8, 2026-12-15, E2E-22): its runner inputs are exactly
    the two the call passes, each leg falls back to its pin, the call passes each pin's moving counterpart."""

    @classmethod
    def setUpClass(cls):
        cls.proof = yaml.safe_load(_read("native-proof.yml"))
        cls.canary = yaml.safe_load(_read(CANARY))

    def test_the_call_is_the_canary_call(self):
        self.assertEqual({k: v for k, v in self.canary["jobs"]["native-proof"].items() if k != "name"},
                         CANARY_CALLS["native-proof"])

    def test_the_call_passes_every_input_the_proof_takes_and_nothing_else(self):
        on = self.proof.get("on", self.proof.get(True))
        self.assertEqual(set(on["workflow_call"]["inputs"]), set(CANARY_CALLS["native-proof"]["with"]))
        self.assertNotIn("secrets", on["workflow_call"])

    def test_each_leg_falls_back_to_its_pin_and_the_call_passes_its_moving_counterpart(self):
        self.assertEqual(runner_inputs(WORKFLOWS / "native-proof.yml"), {"runner-linux", "runner-windows"})
        for job_id, name in (("native-linux", "runner-linux"), ("native-windows", "runner-windows")):
            with self.subTest(job=job_id):
                found = _INPUT_VALUE.match(self.proof["jobs"][job_id]["runs-on"])
                self.assertEqual(found.group(1), name)
                self.assertIn(found.group(2), RUNNER_LABELS)
                self.assertEqual(CANARY_CALLS["native-proof"]["with"][name], MOVING_COUNTERPART[found.group(2)])
        # The job that decides the legs stays on its pin wherever it is called from.
        self.assertEqual(self.proof["jobs"]["changes"]["runs-on"], "ubuntu-26.04")


class TheCanaryCallsTheInstallerBuild(unittest.TestCase):
    """installer-build.yml is called, not copied (owner, P19b, 2026-12-15): the canary passes each of its runner
    inputs and its upload switch and leaves only the version out, each job falls back to its pin, and the call
    passes each pin's moving counterpart."""

    @classmethod
    def setUpClass(cls):
        cls.build = yaml.safe_load(_read("installer-build.yml"))
        cls.canary = yaml.safe_load(_read(CANARY))

    def test_the_call_is_the_canary_call(self):
        self.assertEqual({k: v for k, v in self.canary["jobs"]["installer-build"].items() if k != "name"},
                         CANARY_CALLS["installer-build"])

    def test_the_call_passes_every_input_the_build_takes_but_the_version(self):
        on = self.build.get("on", self.build.get(True))
        self.assertEqual(set(on["workflow_call"]["inputs"]), set(CANARY_CALLS["installer-build"]["with"]) | {"version_tag"})
        self.assertNotIn("secrets", on["workflow_call"])

    def test_each_job_falls_back_to_its_pin_and_the_call_passes_its_moving_counterpart(self):
        self.assertEqual(runner_inputs(WORKFLOWS / "installer-build.yml"), {"runner-linux", "runner-windows"})
        for job_id, name in (("build-rootfs", "runner-linux"), ("build-installer", "runner-windows")):
            with self.subTest(job=job_id):
                found = _INPUT_VALUE.match(self.build["jobs"][job_id]["runs-on"])
                self.assertEqual(found.group(1), name)
                self.assertIn(found.group(2), RUNNER_LABELS)
                self.assertEqual(CANARY_CALLS["installer-build"]["with"][name], MOVING_COUNTERPART[found.group(2)])


if __name__ == "__main__":
    unittest.main()
