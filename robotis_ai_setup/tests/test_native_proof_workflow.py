# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The native app's proof workflow, written once (spec C, C4-01; owner R13, 2026-11-28).

R13 pre-approved exactly one CI edit: ``.github/workflows/native-proof.yml`` and the ONE ci.yml
job that calls it. The file keeps exactly its three jobs; later packages add tests under
``native/tests`` and extend the scripts it calls, never a job, a step or a path (a change here is
the owner's, OWNER-CI-EDIT). This module pins (acceptance 6):

* ci.yml gained exactly one job, ``native-proof``, and it only calls this file;
* the triggers are exactly ``workflow_call``, ``workflow_dispatch`` and a push to ``spike/c-**``;
  ``permissions: {contents: read}``; no secret; no ``${{`` inside a ``run:``; the call takes exactly
  the weekly canary's three inputs (owner Q8, 2026-12-15, E2E-22): each leg's runner, falling back to
  its pin, and ``skip-upload``, which keeps the run summaries in the job log;
* every ``uses:`` is pinned to the SHA the repository already pins; every checkout drops its
  credentials;
* the three jobs ``changes``, ``native-linux`` and ``native-windows``, each with its pinned step
  names and timeout; the Linux leg has no condition, the Windows leg exactly R13's; each leg is a
  matrix of parts side by side, exactly the ones ``native/tests/proof_times.json`` deals the files
  to, and every step with tests runs in exactly the parts of its suite;
* every bound is at least twice the worst time its own comment names, with the run; the Windows job's
  bound holds its steps' bounds; a run says it when a bound no longer is (a notice, never a red);
* the ``changes`` job's script, RUN against a real git history: the Windows leg runs for
  ``native/**`` and ``physical_ai_tools/physical_ai_server/**`` and nothing else, always on a
  dispatch, on the canary's schedule and on a spike push; an unknown base runs every leg;
* both legs install the two locks and nothing else and run the two test roots; the Windows leg
  runs them as a standard user through ``native/ci/run_proof_as_standard_user.ps1``, whose
  credentials never reach an output, a file or a command line;
* the Windows leg's two server-suite steps each name a diagnostics directory beside their log, and
  its run summary uploads them; no server test hands a child interpreter its path through
  PYTHONPATH, which that leg's ``._pth`` interpreter ignores (the download worker's ``-m``
  children aside);
* every text file the server suite compares by its bytes is checked out LF on that leg too.

``test_deploy_approval_gate.py`` stays green unchanged: the proof is no production workflow.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import yaml

import ci_time_bounds

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "protocol"), str(REPO / "native" / "tests" / "tools")]
import proof_parts  # noqa: E402
import reference_paths  # noqa: E402  (spec B §8.8: the one place naming today's product paths)

SERVER = reference_paths.SERVER_PACKAGE_PARENT
WF = REPO / ".github" / "workflows"
PROOF = WF / "native-proof.yml"
CI = WF / "ci.yml"
RUNNER = REPO / "native" / "ci" / "run_proof_as_standard_user.ps1"
PREPARE = REPO / "native" / "ci" / "prepare_windows_leg.ps1"
STAGE = REPO / "native" / "packaging" / "stage_base.ps1"
PROBE = REPO / "native" / "ci" / "probe_stage.py"
PROOF_CALL = "./.github/workflows/native-proof.yml"

JOBS = ["changes", "native-linux", "native-windows"]
TIMEOUTS = {"changes": 5, "native-linux": 90, "native-windows": 100}
CHECKOUT, SETUP_PYTHON, UPLOAD = "uses actions/checkout", "uses actions/setup-python", "Upload the run summary"
# Rule §5's cross-version fence (spec C, C5-00; gate OWNER-CI-EDIT, approved for exactly this step).
FENCE = "Train the native recorder's dataset with the trainer's LeRobot (the cross-version fence)"
STEPS = {
    "changes": [CHECKOUT, "Start the clock", "Decide which legs run", "Write the run summary", UPLOAD],
    "native-linux": [
        CHECKOUT, "Start the clock", "Read the CPython version python.pin names", SETUP_PYTHON,
        "Install the engine and test locks into a fresh venv (hash-checked wheels, no deps, nothing else)",
        "Run the server suite on the native stack", "Run the native tests on the native stack", FENCE,
        "Write the run summary", UPLOAD,
    ],
    "native-windows": [
        CHECKOUT, "Start the clock", "Prepare the Windows leg (the one administrator step)",
        "Stage python.pin's base with the engine and test sites", "Run the server suite as a standard user",
        "Run the native tests as a standard user",
        "The tower guard's runtime budget as a standard user (report-only)", "Write the run summary", UPLOAD,
    ],
}
# Each leg's parts side by side: a suite that is split has the parts of native/tests/proof_times.json, the Linux
# leg's server suite is one. For every step with tests its condition, and the parts that meet it.
PARTS = {"native-linux": ["server", *proof_parts.names("linux")], "native-windows": proof_parts.names("win32")}
SERVER_STEPS = "Run the server suite on the native stack", "Run the server suite as a standard user"
NATIVE_STEPS = "Run the native tests on the native stack", "Run the native tests as a standard user"
BUDGET_STEP = "The tower guard's runtime budget as a standard user (report-only)"
TEST_STEPS = {
    "native-linux": {SERVER_STEPS[0]: ("${{ matrix.part == 'server' }}", ["server"]),
                     NATIVE_STEPS[0]: ("${{ startsWith(matrix.part, 'native') }}", ["native-1", "native-2", "native-3", "native-4", "native-5"]),
                     FENCE: ("${{ matrix.part == 'native-1' && !cancelled() }}", ["native-1"])},
    "native-windows": {SERVER_STEPS[1]: ("${{ startsWith(matrix.part, 'server') }}", ["server-1", "server-2"]),
                       NATIVE_STEPS[1]: ("${{ startsWith(matrix.part, 'native') }}", ["native-1", "native-2", "native-3", "native-4", "native-5"]),
                       BUDGET_STEP: ("${{ matrix.part == 'server-1' && !cancelled() && steps.stage.outcome == 'success' }}", ["server-1"])},
}
WINDOWS_CONDITION = "${{ needs.changes.outputs.windows == 'true' }}"
BUDGET = "test/test_tower_guard.py::test_runtime_budget_here"
# The whole selection of each call: a -m, -k or --deselect beyond the budget's would choose tests away.
SERVER_OPTIONS = ["-q", "-rfEs", "-n", "auto", "--dist", "loadfile", "--max-worker-restart=0", "-p", "no:cacheprovider",
                  "--deselect", BUDGET]
NATIVE_OPTIONS = ["-q", "-rfEs", "-p", "no:cacheprovider"]
BUDGET_OPTIONS = ["-q", "-p", "no:cacheprovider"]
WINDOWS_RUNS = (SERVER_STEPS[1], NATIVE_STEPS[1], BUDGET_STEP)


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _on(doc: dict) -> dict:
    # YAML 1.1 reads a bare `on` key as the boolean True.
    return doc.get("on", doc.get(True))


def _step_id(step: dict) -> str:
    if "uses" in step and "name" not in step:
        return "uses " + step["uses"].split("@", 1)[0]
    return step["name"]


def _steps(job: dict) -> dict[str, dict]:
    return {_step_id(step): step for step in job.get("steps") or []}


def _pytest_calls(run: str) -> list[list[str]]:
    """Every pytest call of a bash `run:`, as the arguments after `-m pytest`."""
    calls = []
    for line in run.splitlines():
        words = shlex.split(line, comments=True)
        if "pytest" in words:
            at = words.index("pytest")
            assert words[at - 1] == "-m", line
            calls.append(words[at + 1:])
    return calls


def _runner_call(run: str) -> dict[str, list[str] | str]:
    """The one run_proof_as_standard_user.ps1 call of a PowerShell `run:`: each parameter's value,
    a comma list of quoted words as its list."""
    lines = [ln.strip() for ln in run.splitlines() if "run_proof_as_standard_user.ps1" in ln]
    assert len(lines) == 1, run
    params: dict[str, list[str] | str] = {}
    word = r"""(?:'[^']*'|"[^"]*")"""
    for name, value in re.findall(rf" -(\w+) ({word}(?:,{word})*|\S+)", lines[0]):
        params[name] = [quoted[1:-1] for quoted in re.findall(word, value)] if value.startswith("'") else value
    return params


def _repository_pins() -> dict[str, set[str]]:
    """action -> every `sha  # version` it is pinned to in the OTHER workflows."""
    pins: dict[str, set[str]] = {}
    for path in sorted(WF.glob("*.yml")):
        if path == PROOF:
            continue
        for action, ref in re.findall(r"uses: ([\w.-]+/[\w.-]+)@([0-9a-f]{40}  # v[\w.]+)", path.read_text(encoding="utf-8")):
            pins.setdefault(action, set()).add(ref)
    return pins


class CiCallsTheProofOnce(unittest.TestCase):
    def test_ci_calls_the_one_proof_workflow(self):
        jobs = _load(CI)["jobs"]
        callers = {job_id: job for job_id, job in jobs.items() if "uses" in job}
        self.assertEqual(list(callers), ["native-proof"], "ci.yml calls exactly one reusable workflow")
        self.assertEqual(callers["native-proof"], {"uses": PROOF_CALL}, "no with:, no secrets:, no permissions:")
        text = CI.read_text(encoding="utf-8")
        self.assertEqual(text.count("native-proof.yml"), 1, "named once, by the `uses:` line")
        self.assertEqual(text.count("uses: ./.github/workflows/"), 1)
        self.assertTrue(PROOF.is_file())

    def test_the_proof_is_no_production_workflow(self):
        text = PROOF.read_text(encoding="utf-8")
        self.assertNotIn("environment:", text)
        self.assertNotIn("secrets", text)
        self.assertNotIn("RAILWAY", text)


class TheTriggersAndPermissions(unittest.TestCase):
    def setUp(self):
        self.doc = _load(PROOF)

    def test_the_triggers_are_exactly_call_dispatch_and_spike_pushes(self):
        on = _on(self.doc)
        self.assertEqual(set(on), {"workflow_call", "workflow_dispatch", "push"})
        self.assertEqual(set(on["workflow_call"]), {"inputs"}, "the canary's inputs, no secrets")
        self.assertEqual({name: (spec["type"], spec["required"], spec.get("default"))
                          for name, spec in on["workflow_call"]["inputs"].items()},
                         {"runner-linux": ("string", False, None), "runner-windows": ("string", False, None),
                          "skip-upload": ("boolean", False, False)})
        self.assertIsNone(on["workflow_dispatch"], "no input: one base since OQ-C1")
        self.assertEqual(on["push"], {"branches": ["spike/c-**"]})

    def test_it_may_only_read_contents(self):
        self.assertEqual(self.doc["permissions"], {"contents": "read"})
        for job_id, job in self.doc["jobs"].items():
            self.assertNotIn("permissions", job, job_id)

    def test_no_secret_and_no_expression_in_a_run_block(self):
        self.assertNotIn("secrets.", PROOF.read_text(encoding="utf-8"))
        for job_id, job in self.doc["jobs"].items():
            for step in job.get("steps") or []:
                with self.subTest(step=f"{job_id}::{_step_id(step)}"):
                    self.assertNotIn("${{", step.get("run", ""))

    def test_its_concurrency_group_is_not_ci_ymls(self):
        group = self.doc["concurrency"]["group"]
        self.assertTrue(group.startswith("native-proof-"), group)
        self.assertNotEqual(group, _load(CI)["concurrency"]["group"])


class TheConcurrencyGroup(unittest.TestCase):
    """native-proof's group cancels an older run of the same pull request only. Every other run (a push
    to ``main`` or ``release/**``, called from ci.yml; a dispatch; the canary's call; a spike push) has a
    group of its own (``github.run_id``), as ci.yml's: a newer push to main cancelled the older push's
    proof legs through ``github.ref`` (CI run 50775391829, 2026-12-21; RV2C-4's class)."""

    @staticmethod
    def _group(context):
        expr = _load(PROOF)["concurrency"]["group"]
        names = {"workflow": "CI", "event.pull_request.number": None, "ref": "refs/heads/main", "run_id": 1}
        names.update(context)

        def value(m):
            for option in (o.strip() for o in m.group(1).split("||")):
                got = names[option[len("github."):]]
                if got:
                    return str(got)
            return ""
        return re.sub(r"\$\{\{\s*(.*?)\s*\}\}", value, expr)

    def test_it_cancels_an_older_run(self):
        self.assertIs(_load(PROOF)["concurrency"]["cancel-in-progress"], True)

    def test_two_pushes_to_a_branch_never_share_a_group(self):
        for ref in ("refs/heads/main", "refs/heads/release/2.41", "refs/heads/spike/c-01"):
            with self.subTest(ref=ref):
                self.assertNotEqual(self._group({"ref": ref, "run_id": 101}), self._group({"ref": ref, "run_id": 102}))

    def test_two_runs_of_one_pull_request_share_a_group_and_the_newer_cancels(self):
        pr = {"event.pull_request.number": 167, "ref": "refs/pull/167/merge"}
        self.assertEqual(self._group({**pr, "run_id": 101}), self._group({**pr, "run_id": 102}))
        self.assertNotEqual(self._group({**pr, "run_id": 101}),
                            self._group({"event.pull_request.number": 168, "ref": "refs/pull/168/merge"}))

    def test_it_never_names_the_ref(self):
        self.assertNotIn("github.ref", _load(PROOF)["concurrency"]["group"])


class EveryActionIsTheRepositorysPin(unittest.TestCase):
    def test_every_uses_is_pinned_to_the_sha_the_repository_pins(self):
        pins = _repository_pins()
        found = re.findall(r"uses: ([\w.-]+/[\w.-]+)@(\S+)(.*)", PROOF.read_text(encoding="utf-8"))
        self.assertTrue(found)
        for action, ref, comment in found:
            with self.subTest(action=action):
                self.assertIn(action, pins, "an action no other workflow pins")
                self.assertEqual(len(pins[action]), 1, "the repository pins it to one commit")
                self.assertEqual(f"{ref}{comment}", next(iter(pins[action])))

    def test_every_job_uploads_its_summary_with_the_pinned_action(self):
        for job_id, job in _load(PROOF)["jobs"].items():
            upload = _steps(job)[UPLOAD]
            with self.subTest(job=job_id):
                self.assertTrue(upload["uses"].startswith("actions/upload-artifact@"))
                # Uploaded unless a caller asks for the job log only (the canary); a push or a dispatch
                # has no input, and `!` of the missing value is true.
                self.assertEqual(upload["if"], "${{ always() && !inputs.skip-upload }}")
                self.assertEqual(upload["with"]["retention-days"], 7)
                self.assertEqual(upload["with"]["name"], {"changes": "native-proof-changes",
                                                          "native-linux": "native-proof-linux-${{ matrix.part }}",
                                                          "native-windows": "native-proof-windows-${{ matrix.part }}"}[job_id])

    def test_every_checkout_drops_its_credentials(self):
        for job_id, job in _load(PROOF)["jobs"].items():
            for step in job.get("steps") or []:
                if str(step.get("uses", "")).startswith("actions/checkout@"):
                    with self.subTest(job=job_id):
                        self.assertIs(step["with"]["persist-credentials"], False)


class ExactlyThreeJobs(unittest.TestCase):
    def setUp(self):
        self.jobs = _load(PROOF)["jobs"]

    def test_the_jobs_their_steps_and_timeouts(self):
        self.assertEqual(list(self.jobs), JOBS)
        for job_id in JOBS:
            with self.subTest(job=job_id):
                self.assertEqual([_step_id(s) for s in self.jobs[job_id]["steps"]], STEPS[job_id])
                self.assertEqual(self.jobs[job_id]["timeout-minutes"], TIMEOUTS[job_id])

    def test_the_runners(self):
        # Each leg on its pin unless a caller passes a runner (the canary: the moving counterpart);
        # the job that decides the legs always on its pin.
        self.assertEqual({j: self.jobs[j]["runs-on"] for j in JOBS},
                         {"changes": "ubuntu-26.04", "native-linux": "${{ inputs.runner-linux || 'ubuntu-26.04' }}",
                          "native-windows": "${{ inputs.runner-windows || 'windows-2025' }}"})

    def test_the_linux_leg_has_no_condition_and_the_windows_leg_r13s(self):
        self.assertNotIn("if", self.jobs["changes"])
        self.assertNotIn("if", self.jobs["native-linux"])
        self.assertEqual(self.jobs["native-linux"]["needs"], "changes")
        self.assertEqual(self.jobs["native-windows"]["needs"], "changes")
        self.assertEqual(self.jobs["native-windows"]["if"], WINDOWS_CONDITION)
        self.assertEqual(set(self.jobs["changes"]["outputs"]), {"windows", "packaging", "differential"})

    def test_the_parts_of_each_leg_run_every_step(self):
        """Split because a leg came near its bound, and because everybody waits for it: nothing of it is dropped, and a part that fails
        never cancels the others. A test step without its part's condition would run in every part, one with a condition no part meets
        never. That the parts together run every file, ``native/tests/test_proof_parts.py`` proves."""
        always = {"Write the run summary": "${{ always() }}", UPLOAD: "${{ always() && !inputs.skip-upload }}"}
        for job_id, steps in TEST_STEPS.items():
            job = self.jobs[job_id]
            with self.subTest(job=job_id):
                self.assertEqual(job["strategy"], {"fail-fast": False, "matrix": {"part": PARTS[job_id]}})
                conditions = {name: step["if"] for name, step in _steps(job).items() if "if" in step}
                self.assertEqual(conditions, {**{name: condition for name, (condition, _parts) in steps.items()}, **always})
                for name, (condition, parts) in steps.items():
                    self.assertEqual([part for part in PARTS[job_id] if self._meets(condition, part)], parts, name)
                self.assertEqual({part for _condition, parts in steps.values() for part in parts}, set(PARTS[job_id]))
                for name, step in _steps(job).items():
                    if "pytest" in step.get("run", ""):
                        self.assertIn(name, steps, "a step with tests belongs to its parts")
        self.assertEqual({job_id: self.jobs[job_id]["name"] for job_id in PARTS},
                         {"native-linux": "The native stack on Linux (${{ matrix.part }})",
                          "native-windows": "The native stack on Windows as a standard user (${{ matrix.part }})"})

    @staticmethod
    def _meets(condition: str, part: str) -> bool:
        named = re.search(r"matrix\.part == '([\w-]+)'", condition)
        return part == named.group(1) if named else part.startswith(re.search(r"startsWith\(matrix\.part, '(\w+)'\)", condition).group(1))

    def test_a_suite_that_is_split_is_told_its_part(self):
        """The step hands its part on; a suite that runs whole names none."""
        for job_id, steps in TEST_STEPS.items():
            for name, (_condition, parts) in steps.items():
                with self.subTest(step=name):
                    step = _steps(self.jobs[job_id])[name]
                    if name in (*NATIVE_STEPS, SERVER_STEPS[1]):
                        self.assertEqual(step["env"], {"PART": "${{ matrix.part }}"})
                        self.assertGreater(len(parts), 1)
                        self.assertEqual(step["run"].count("--proof-part="), 1)
                    else:
                        self.assertNotIn("--proof-part", step["run"])
                        self.assertEqual(len(parts), 1)

    def test_each_summary_names_its_part_and_every_suite(self):
        for job_id, call, suites in (
                ("native-linux", 'python3 -I - "$RUNNER_TEMP/native-proof" "native-linux-$PART" <<', r'for name in \(([^)]*)\):'),
                ("native-windows", 'job = "native-windows-$env:PART"', r"foreach \(\$name in @\(([^)]*)\)\) \{\s*foreach \(\$ext")):
            steps = _steps(self.jobs[job_id])
            summary = steps["Write the run summary"]
            with self.subTest(job=job_id):
                self.assertEqual(summary["env"]["PART"], "${{ matrix.part }}")
                self.assertIn(call, summary["run"])
                tests = "\n".join(steps[name]["run"] for name in TEST_STEPS[job_id])
                written = set(re.findall(r"--junitxml=[^\s']*?(\w+)\.xml", tests))
                self.assertGreaterEqual(len(written), 3)
                found = re.search(suites, summary["run"])
                self.assertEqual(set(re.findall(r"""["'](\w+)["']""", found.group(1))), written)
        # Two parts' files never have one name: somebody who downloads all of them keeps them.
        self.assertIn('"summary-native-windows-$env:PART.json"',
                      _steps(self.jobs["native-windows"])["Write the run summary"]["run"])

    def test_no_step_may_fail_quietly(self):
        for job_id, job in self.jobs.items():
            self.assertNotIn("continue-on-error", job, job_id)
            for step in job["steps"]:
                with self.subTest(step=f"{job_id}::{_step_id(step)}"):
                    self.assertNotIn("continue-on-error", step)
        # The runner fails a PowerShell step for its last exit code only, so every script's call ends in it; the ONE
        # report-only step ends in `exit 0` and says what the budget run returned.
        windows = _steps(self.jobs["native-windows"])
        budget = windows.pop("The tower guard's runtime budget as a standard user (report-only)")
        calls = {name: step["run"].rstrip().splitlines() for name, step in windows.items() if ".ps1" in step.get("run", "")}
        self.assertEqual(len(calls), 4)
        for name, lines in calls.items():
            with self.subTest(step=name):
                self.assertEqual((len(lines), lines[-1]), (2, "exit $LASTEXITCODE"))
        self.assertTrue(budget["run"].rstrip().endswith("exit 0"))
        self.assertIn("::notice::", budget["run"])


class EveryBoundIsTwiceTheWorstMeasuredTime(unittest.TestCase):
    """Owner rule 2026-12-13 (D-20261213-no-tight-budgets). The comment beside a bound names the worst time
    and its run, in one form, and this reads it: the native tests' bound once named 1 054 s and 2 700 s
    while they took 2 627."""

    def setUp(self):
        self.text = PROOF.read_text(encoding="utf-8")
        self.jobs = _load(PROOF)["jobs"]
        self.steps = _steps(self.jobs["native-windows"])

    def _comment_beside(self, line: str, job: str = "native-windows") -> str:
        lines = self.text.splitlines()
        at = next(i for i in range(lines.index(f"  {job}:"), len(lines)) if lines[i].strip() == line)
        return ci_time_bounds.comment_beside(self.text, at)

    def test_each_windows_step(self):
        for name in WINDOWS_RUNS:
            with self.subTest(step=name):
                bound = int(_runner_call(self.steps[name]["run"])["TimeoutSeconds"])
                said = re.search(r"Bound (\d[\d ]*) s; " + ci_time_bounds.WORST, self._comment_beside(f"- name: {name}"))
                self.assertIsNotNone(said, "its comment names the bound, the worst time and its run")
                self.assertEqual(ci_time_bounds.seconds(said.group(1)), bound)
                self.assertGreaterEqual(bound, 2 * ci_time_bounds.seconds(said.group(2)))

    def test_the_linux_legs_longest_part(self):
        worst = ci_time_bounds.worst_s(self._comment_beside(f"timeout-minutes: {TIMEOUTS['native-linux']}", "native-linux"))
        self.assertIsNotNone(worst)
        self.assertGreaterEqual(60 * self.jobs["native-linux"]["timeout-minutes"], 2 * worst)

    def test_the_windows_job_holds_the_bounds_of_any_part(self):
        """A step's own bound fires first, so the summary still runs: 60 s a step for the account around it,
        and twice what the other steps took at worst."""
        said = self._comment_beside(f"timeout-minutes: {TIMEOUTS['native-windows']}")
        others = 2 * int(re.search(r"twice the other steps' (\d+) s", said).group(1))
        for part in PARTS["native-windows"]:
            steps = [name for name, (_condition, parts) in TEST_STEPS["native-windows"].items() if part in parts]
            with self.subTest(part=part):
                bounds = [int(_runner_call(self.steps[name]["run"])["TimeoutSeconds"]) + 60 for name in steps]
                self.assertLessEqual(sum(bounds) + others, 60 * self.jobs["native-windows"]["timeout-minutes"])

    def test_the_windows_runner_measures_every_command_that_ended(self):
        text = RUNNER.read_text(encoding="utf-8-sig")
        self.assertRegex(text, r"else \{ Say \"\$Name ended with exit code \$result\"; \$exitCode = \[int\]\$result; "
                               r"Write-BoundNotice \$Name \(\(Get-Date\) - \$started\)\.TotalSeconds \$TimeoutSeconds \}")

    def test_the_linux_summary_says_when_it_no_longer_is(self):
        """The heredoc's own lines, RUN: a notice over half of the job's bound, nothing under it."""
        step = _steps(self.jobs["native-linux"])["Write the run summary"]
        self.assertEqual(step["env"]["BOUND_MINUTES"], str(self.jobs["native-linux"]["timeout-minutes"]))
        script = step["run"].split("<<'PY'\n", 1)[1].rsplit("PY", 1)[0]
        half = 30 * self.jobs["native-linux"]["timeout-minutes"]
        for seconds, notices in ((half - 100, 0), (half + 100, 1)):
            with self.subTest(seconds=seconds), tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "native-proof-started").write_text(str(int(time.time()) - seconds), encoding="utf-8")
                env = {name: "x" for name in re.findall(r'os\.environ\["(\w+)"\]', script)}
                env.update(PATH=os.environ["PATH"], RUNNER_TEMP=tmp, BOUND_MINUTES=step["env"]["BOUND_MINUTES"])
                done = subprocess.run([sys.executable, "-I", "-", tmp, "native-linux-server"], input=script, env=env,
                                      capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout.count("::notice"), notices, done.stdout)


def _decide_script() -> str:
    return _steps(_load(PROOF)["jobs"]["changes"])["Decide which legs run"]["run"]


class TheChangesJobDecidesByTheMergeBase(unittest.TestCase):
    """The `changes` job's own script, run with bash against a real git history."""

    @classmethod
    def setUpClass(cls):
        if shutil.which("bash") is None or shutil.which("git") is None:
            raise unittest.SkipTest("bash and git are needed")
        cls.tmp = tempfile.mkdtemp(prefix="native-proof-changes-")
        cls.script = Path(cls.tmp) / "decide.sh"
        cls.script.write_text(_decide_script(), encoding="utf-8")
        cls.repo = Path(cls.tmp) / "repo"
        cls.repo.mkdir()
        cls._git("init", "-q", "-b", "main")
        cls._git("config", "user.email", "ci@example.invalid")
        cls._git("config", "user.name", "ci")
        cls.base = cls._commit({"README.md": "base\n"})
        cls._git("update-ref", "refs/remotes/origin/main", cls.base)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _git(cls, *args) -> str:
        return subprocess.run(["git", "-C", str(cls.repo), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    @classmethod
    def _commit(cls, files: dict[str, str], parent: str | None = None) -> str:
        if parent is not None:
            cls._git("checkout", "-q", "--detach", parent)
        for rel, text in files.items():
            path = cls.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        cls._git("add", "-A")
        cls._git("commit", "-q", "-m", "x")
        return cls._git("rev-parse", "HEAD")

    def _decide(self, event: str, head: str, base_sha: str = "", before: str = "", ref: str = "main") -> dict:
        out = Path(self.tmp) / "out.txt"
        out.write_text("", encoding="utf-8")
        env = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(out), "EVENT_NAME": event, "REF_NAME": ref,
               "HEAD_SHA": head, "BASE_SHA": base_sha, "BEFORE_SHA": before}
        result = subprocess.run(["bash", "-e", str(self.script)], cwd=self.repo, env=env, capture_output=True,
                                text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").split())

    def _pr(self, files: dict[str, str]) -> dict:
        head = self._commit(files, parent=self.base)
        return self._decide("pull_request", head, base_sha=self.base)

    def test_r13s_two_paths_start_the_windows_leg(self):
        for path in ("native/armlink/x.py", "native/packaging/requirements-engine.in",
                     reference_paths.SERVER_PACKAGE + "/x.py", SERVER + "/test/test_x.py"):
            with self.subTest(path=path):
                self.assertEqual(self._pr({path: "1\n"})["windows"], "true")

    def test_the_camera_modules_the_app_runs_start_it(self):
        # C4-10: taken from where the app takes them, so a sixth module that is imported is missed here first.
        with open(REPO / "native/capture/edubotics_capture/today.py", encoding="utf-8") as fh:
            (names,) = [node.names for node in ast.walk(ast.parse(fh.read())) if isinstance(node, ast.ImportFrom)
                        and node.module == "edubotics_capture.gui_app"]
        gui = [f"{reference_paths.GUI_APP}/{alias.name}.py" for alias in names]
        ingest = [os.path.dirname(reference_paths.DRIVER_NODE) + name for name in ("/camera_ingest_node.py", "/scene_split.py")]
        self.assertGreaterEqual(len(gui), 5)
        for path in gui + ingest:
            with self.subTest(path=path):
                self.assertTrue((REPO / path).is_file())
                self.assertEqual(self._pr({path: "1\n"}), {"windows": "true", "packaging": "false", "differential": "false"})
        for path in (reference_paths.GUI_APP + "/gui_app.py", reference_paths.WIN_CAMERA + ".txt",
                     os.path.dirname(reference_paths.DRIVER_NODE) + "/x.py"):
            with self.subTest(path=path):
                self.assertEqual(self._pr({path: "1\n"})["windows"], "false")

    def test_nothing_else_starts_it(self):
        # R13: an interfaces-only change, a smoke script or the workflow file alone runs the Linux leg only.
        for path in ("physical_ai_tools/physical_ai_interfaces/msg/X.msg", reference_paths.DATEN_SMOKE,
                     ".github/workflows/native-proof.yml", "docs/x.md", "robotis_ai_setup/tests/test_x.py",
                     SERVER + "_extra/x.py", "nativex/x.py"):
            with self.subTest(path=path):
                self.assertEqual(self._pr({path: "1\n"}),
                                 {"windows": "false", "packaging": "false", "differential": "false"})

    def test_packaging_and_differential(self):
        self.assertEqual(self._pr({".github/scripts/python_locks.sh": "1\n"})["packaging"], "true")
        self.assertEqual(self._pr({"native/packaging/python.pin": "1\n"})["packaging"], "true")
        # Spec C Appendix 1 A6's paths, the fixtures among them, plus the re-check's own test, the differential
        # judge and the engine's message build whose definitions r20 records (owner approved 2026-12-14, MAJOR-3);
        # C4-06's rosbridge and MJPEG recordings, the characterisation, the subset's re-check and the two modules
        # the transcript holds beside rosbridge.py (the C4-06 verifier's MAJOR-3).
        for path in ("native/engine/edubotics_runtime/x.py", "native/engine/compat_ros/x.py",
                     "native/engine/edubotics_robot/rosbridge.py", "native/tests/differential/x.json",
                     "native/tests/fixtures/rclpy_reference/r01_default_group.json",
                     "native/tests/test_differential.py", "native/tests/test_reference_drift.py",
                     "native/engine/edubotics_idl/build.py", "native/engine/edubotics_idl/std/std_msgs/msg/Bool.msg",
                     "native/tests/fixtures/rosbridge_reference/topic_names.json",
                     "native/tests/characterisation/transcripts.py", "native/tests/test_rosbridge_subset.py",
                     "native/engine/edubotics_robot/mjpeg.py", "native/engine/edubotics_robot/internal_http.py"):
            with self.subTest(path=path):
                self.assertEqual(self._pr({path: "1\n"})["differential"], "true")
        for path in ("native/engine/edubotics_robot/other.py", "native/tests/fixtures/shim_callers.json",
                     "native/tests/fixtures/rclpy_reference_old/x.json", "native/tests/test_differential_more.py",
                     "native/tests/test_reference_drift.pyc", "native/engine/edubotics_idl_extra/x.py",
                     "native/engine/edubotics_idl.py", "native/tests/test_idl.py",
                     "native/tests/fixtures/rosbridge_reference_old/x.json", "native/tests/characterisation_old/x.py",
                     "native/tests/test_rosbridge_subset_more.py", "native/engine/edubotics_robot/mjpeg.pyc",
                     "native/engine/edubotics_robot/internal_http_extra.py"):
            with self.subTest(path=path):
                self.assertEqual(self._pr({path: "1\n"})["differential"], "false")

    def test_a_push_diffs_against_its_before(self):
        head = self._commit({"docs/y.md": "1\n"}, parent=self.base)
        self.assertEqual(self._decide("push", head, before=self.base)["windows"], "false")
        head = self._commit({"native/z.py": "1\n"}, parent=self.base)
        self.assertEqual(self._decide("push", head, before=self.base)["windows"], "true")

    def test_dispatch_the_canarys_schedule_and_spike_pushes_always_run_windows(self):
        head = self._commit({"docs/z.md": "1\n"}, parent=self.base)
        # A called workflow sees its caller's event: the weekly canary's schedule runs every leg like a dispatch.
        for event in ("workflow_dispatch", "schedule"):
            with self.subTest(event=event):
                self.assertEqual(self._decide(event, head),
                                 {"windows": "true", "packaging": "true", "differential": "true"})
        spike = self._decide("push", head, before="0" * 40, ref="spike/c-c401-20261212-1")
        self.assertEqual(spike, {"windows": "true", "packaging": "false", "differential": "false"})

    def test_an_unknown_base_runs_every_leg(self):
        head = self._commit({"docs/w.md": "1\n"}, parent=self.base)
        for before in ("0" * 40, "", "1" * 40):
            with self.subTest(before=before):
                self.assertEqual(self._decide("push", head, before=before),
                                 {"windows": "true", "packaging": "true", "differential": "true"})

    def test_any_other_event_is_refused(self):
        out = Path(self.tmp) / "out.txt"
        env = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(out), "EVENT_NAME": "pull_request_target",
               "REF_NAME": "main", "HEAD_SHA": self.base, "BASE_SHA": "", "BEFORE_SHA": ""}
        result = subprocess.run(["bash", "-e", str(self.script)], cwd=self.repo, env=env, capture_output=True,
                                text=True)
        self.assertNotEqual(result.returncode, 0)


class BothLegsRunTheLocksAndTheTwoRoots(unittest.TestCase):
    def setUp(self):
        jobs = _load(PROOF)["jobs"]
        self.linux, self.windows = _steps(jobs["native-linux"]), _steps(jobs["native-windows"])
        self.jobs = jobs

    def test_the_linux_leg_installs_the_two_linux_locks_and_nothing_else(self):
        run = self.linux["Install the engine and test locks into a fresh venv (hash-checked wheels, no deps, nothing else)"]["run"]
        installs = [line for line in run.splitlines() if "pip" in line and "install" in line and not line.strip().startswith("#")]
        self.assertEqual(len(installs), 1)
        args = installs[0].split()
        self.assertEqual(args[1:4], ["-m", "pip", "--isolated"])
        for flag in ("--require-hashes", "--no-deps", "--no-input"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--only-binary") + 1], ":all:")
        locks = [args[i + 1] for i, a in enumerate(args) if a == "-r"]
        self.assertEqual(locks, ["native/packaging/requirements-engine.linux.lock",
                                 "native/packaging/requirements-test.linux.lock"])
        self.assertEqual(args[args.index("--extra-index-url") + 1], "https://download.pytorch.org/whl/cpu")
        self.assertIn('python -m venv "$RUNNER_TEMP/native-stack"', run)

    def test_the_linux_leg_runs_pythonpins_cpython(self):
        setup = self.linux[SETUP_PYTHON]
        self.assertEqual(setup["with"], {"python-version": "${{ steps.pin.outputs.version }}"})
        self.assertIn("native/packaging/python.pin", self.linux["Read the CPython version python.pin names"]["run"])

    def test_the_linux_leg_runs_the_two_roots_and_the_budget_alone(self):
        server = self.linux["Run the server suite on the native stack"]
        self.assertEqual(server["working-directory"], SERVER)
        self.assertEqual(_pytest_calls(server["run"]), [
            ["test/", *SERVER_OPTIONS, "--junitxml=$RUNNER_TEMP/native-proof/server.xml"],
            [BUDGET, *BUDGET_OPTIONS, "--junitxml=$RUNNER_TEMP/native-proof/budget.xml"],
        ])
        native = self.linux["Run the native tests on the native stack"]["run"]
        self.assertEqual(_pytest_calls(native),
                         [["native/tests", "--proof-part=$PART", *NATIVE_OPTIONS, "--junitxml=$RUNNER_TEMP/native-proof/native.xml"]])
        # C4-06's roslib check reads the app's own roslib: the step installs the app's LOCKED
        # node_modules (npm ci, no install scripts) and nothing else before the native tests.
        lines = [line.strip() for line in native.strip().splitlines()]
        self.assertEqual(lines[0], "(cd physical_ai_tools/physical_ai_manager && npm ci --ignore-scripts --no-audit --no-fund)")
        self.assertEqual(len(lines), 2)
        self.assertTrue((REPO / "physical_ai_tools" / "physical_ai_manager" / "package-lock.json").is_file())

    def test_the_fence_runs_in_the_trainers_environment_and_nothing_else(self):
        """An environment of its own, on the trainer's CPython minor from the runner's tool cache; the marker that
        chooses the fence's tests is set for this step alone, so the native stack's run leaves them out."""
        step = self.linux[FENCE]
        self.assertEqual(step["env"], {"EDUBOTICS_REFERENCE_STACK": "1"})
        self.assertEqual(PROOF.read_text(encoding="utf-8").count("EDUBOTICS_REFERENCE_STACK"), 1)
        lines = [line.strip() for line in step["run"].strip().splitlines()]
        self.assertEqual(lines[:2], ['python312=("$RUNNER_TOOL_CACHE"/Python/3.12.*/x64/bin/python3.12)',
                                     '"${python312[0]}" -m venv "$RUNNER_TEMP/trainer-stack"'])
        self.assertIn("-r native/packaging/requirements-reference-lerobot051.linux.lock ", lines[2])
        self.assertEqual(_pytest_calls(step["run"]),
                         [["native/tests/fence", *NATIVE_OPTIONS, "--junitxml=$RUNNER_TEMP/native-proof/fence.xml"]])
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(line.startswith('"$RUNNER_TEMP/trainer-stack/bin/python" -m p') for line in lines[2:]))

    def test_the_windows_leg_runs_exactly_the_same_selection(self):
        """The same tests as the Linux leg, nothing chosen away: no -m, -k or other --deselect, only the part."""
        calls = {name: _runner_call(self.windows[name]["run"]) for name in WINDOWS_RUNS}
        self.assertEqual(calls["Run the server suite as a standard user"]["Arguments"],
                         ["-m", "pytest", "test/", "--proof-part=$env:PART", *SERVER_OPTIONS, r"--junitxml=C:\ebproof\results\server.xml"])
        self.assertEqual(calls["Run the native tests as a standard user"]["Arguments"],
                         ["-m", "pytest", "native/tests", "--proof-part=$env:PART", *NATIVE_OPTIONS, r"--junitxml=C:\ebproof\results\native.xml"])
        self.assertEqual(calls["The tower guard's runtime budget as a standard user (report-only)"]["Arguments"],
                         ["-m", "pytest", BUDGET, *BUDGET_OPTIONS, r"--junitxml=C:\ebproof\results\budget.xml"])

    def test_nothing_chooses_tests_behind_the_command_lines(self):
        # PYTEST_ADDOPTS or an ini file's addopts would choose tests the command lines do not show.
        self.assertNotIn("PYTEST_", PROOF.read_text(encoding="utf-8"))
        for root in (REPO, REPO / SERVER, REPO / "native", REPO / "native" / "tests"):
            for name in ("pytest.ini", ".pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml"):
                path = root / name
                if path.is_file():
                    with self.subTest(path=str(path.relative_to(REPO))):
                        text = path.read_text(encoding="utf-8")
                        self.assertNotIn("addopts", text)
                        self.assertNotIn("[pytest]", text)
                        self.assertNotIn("tool:pytest", text)
                        self.assertNotIn("tool.pytest", text)

    def test_the_legs_judge_their_skips_and_the_detector(self):
        env = self.jobs["native-linux"]["env"]
        self.assertEqual(env, {
            "EDUBOTICS_REQUIRE_PUPIL": "1",
            # The server suite's conftest applies native/tests/platform_skips.json only with this.
            "EDUBOTICS_NATIVE_STACK": "1",
            "EDUBOTICS_REFERENCE_CHECK": "${{ needs.changes.outputs.differential == 'true' && '1' || '0' }}",
            # C4-06: the subset's check with the app's own roslib fails, never skips, on this leg.
            "EDUBOTICS_REQUIRE_ROSLIB": "1",
        })
        calls = {name: _runner_call(self.windows[name]["run"]) for name in WINDOWS_RUNS}
        self.assertEqual(calls["Run the server suite as a standard user"]["Environment"],
                         ["EDUBOTICS_NATIVE_STACK=1", "EDUBOTICS_REQUIRE_PUPIL=1",
                          r"EDUBOTICS_PROOF_DIAGNOSTICS=C:\ebproof\results\server-diagnostics"])
        self.assertEqual(calls["Run the native tests as a standard user"]["Environment"],
                         ["EDUBOTICS_NATIVE_STACK=1", r"EDUBOTICS_WINDOWS_LEG_EVIDENCE=C:\ebproof\evidence\windows-leg.json"])
        self.assertEqual(calls["The tower guard's runtime budget as a standard user (report-only)"]["Environment"],
                         ["EDUBOTICS_NATIVE_STACK=1", r"EDUBOTICS_PROOF_DIAGNOSTICS=C:\ebproof\results\budget-diagnostics"])

    def test_both_summaries_name_the_interpreter_build_and_the_detector(self):
        linux = self.linux["Write the run summary"]["run"]
        windows = self.windows["Write the run summary"]["run"]
        probes = []
        for leg, run, pattern in (("linux", linux, r'^PROBE = "(.+)"$'), ("windows", windows, r"^\s*\$probe = '(.+)'$")):
            found = re.findall(pattern, run, re.M)
            self.assertEqual(len(found), 1, leg)
            probes.append(found[0].replace("''", "'"))
        self.assertEqual(probes[0], probes[1], "one probe on both legs")
        for fact in ("platform.python_build()", "platform.python_compiler()", "platform.python_version()",
                     "metadata.version('pupil-apriltags')", "sys.implementation.name"):
            self.assertIn(fact, probes[0])
        self.assertNotIn('"', probes[0])   # Windows PowerShell 5.1 drops a double quote from a native argument
        self.assertIn('"stack": stack', linux)
        self.assertIn("stack = $stack", windows)
        self.assertIn(r"& C:\ebproof\stage\python\python.exe -I -c $probe", windows)
        self.assertIn('os.path.join(os.environ["RUNNER_TEMP"], "native-stack", "bin", "python")', linux)

    def test_the_windows_leg_prepares_stages_and_runs_as_a_standard_user(self):
        self.assertEqual(self.jobs["native-windows"]["defaults"], {"run": {"shell": "powershell"}})
        prepare = self.windows["Prepare the Windows leg (the one administrator step)"]["run"]
        self.assertIn(r"native\ci\prepare_windows_leg.ps1", prepare)
        stage = self.windows["Stage python.pin's base with the engine and test sites"]
        self.assertEqual(stage["id"], "stage")
        self.assertIn(r"native\packaging\stage_base.ps1", stage["run"])
        self.assertIn(r"native\packaging\requirements-test.win.lock", stage["run"])
        runs = {name: self.windows[name]["run"] for name in (
            "Run the server suite as a standard user", "Run the native tests as a standard user",
            "The tower guard's runtime budget as a standard user (report-only)")}
        for name, run in runs.items():
            with self.subTest(step=name):
                self.assertIn(r"native\ci\run_proof_as_standard_user.ps1", run)
                self.assertIn(r"-Python C:\ebproof\stage\python\python.exe", run)
        self.assertIn("'test/'", runs["Run the server suite as a standard user"])
        self.assertIn(f"'--deselect','{BUDGET}'", runs["Run the server suite as a standard user"])
        self.assertIn("'native/tests'", runs["Run the native tests as a standard user"])
        self.assertIn(f"'{BUDGET}'", runs["The tower guard's runtime budget as a standard user (report-only)"])


class TheWindowsLegUploadsTheServerSuitesDiagnostics(unittest.TestCase):
    """Run 49104414649 printed the server suite's dots to [100%], never its summary, and was stopped
    at its bound: every failure's details went with it. The server suite's conftest writes them as
    the run goes, and each process's threads, children and stacks once its tests are done, into the
    directory EDUBOTICS_PROOF_DIAGNOSTICS names (native/tests/test_stack_lock.py runs that); the
    Windows leg names one per server-suite step and its run summary uploads them."""

    STEPS = {"server": "Run the server suite as a standard user",
             "budget": "The tower guard's runtime budget as a standard user (report-only)"}

    def setUp(self):
        self.windows = _steps(_load(PROOF)["jobs"]["native-windows"])

    def _directories(self) -> dict[str, tuple[str, str]]:
        found = {}
        for name, step in self.STEPS.items():
            call = _runner_call(self.windows[step]["run"])
            values = [pair.split("=", 1)[1] for pair in call["Environment"]
                      if pair.startswith("EDUBOTICS_PROOF_DIAGNOSTICS=")]
            self.assertEqual(len(values), 1, step)
            found[name] = (values[0], call["Log"])
        return found

    def test_each_server_suite_step_names_a_directory_of_its_own_beside_its_log(self):
        # Beside the log: the runner grants the standard user write access to the log's folder only.
        # Its own: each step runs as a new account, which must not have to append to the last one's files.
        for name, (directory, log) in self._directories().items():
            with self.subTest(step=name):
                self.assertEqual(directory, f"C:\\ebproof\\results\\{name}-diagnostics")
                self.assertEqual(directory.rsplit("\\", 1)[0], log.rsplit("\\", 1)[0])

    def test_the_variable_is_the_one_the_conftest_reads(self):
        source = (REPO / SERVER / "test" / "conftest.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^DIAGNOSTICS_ENV = '([A-Z_]+)'$", source, re.M), ["EDUBOTICS_PROOF_DIAGNOSTICS"])
        self.assertIn("DIAGNOSTICS_DIR = os.environ.get(DIAGNOSTICS_ENV, '') if NATIVE else ''", source)

    def test_the_run_summary_uploads_every_diagnostics_directory(self):
        run = self.windows["Write the run summary"]["run"]
        loop = re.search(r"foreach \(\$name in @\(([^)]*)\)\) \{\s*\n\s*\$diag = \"([^\"]+)\"\s*\n\s*"
                         r"if \(Test-Path -LiteralPath \$diag\) \{ Copy-Item -LiteralPath \$diag -Destination \$out "
                         r"-Recurse -Force \}", run)
        self.assertIsNotNone(loop, run)
        names = re.findall(r"'([a-z]+)'", loop.group(1))
        copied = {name: loop.group(2).replace("$name", name) for name in names}
        self.assertEqual(copied, {name: directory for name, (directory, _log) in self._directories().items()})
        # Copied into the folder the upload takes, before the upload.
        self.assertIn('$out = "$env:RUNNER_TEMP\\native-proof"', run)
        self.assertEqual(self.windows[UPLOAD]["with"]["path"], "${{ runner.temp }}/native-proof/")


class NoServerTestHandsAChildItsPathThroughPythonpath(unittest.TestCase):
    """The Windows leg's interpreter has a ``._pth`` file, and with one "all registry and environment
    variables are ignored, isolated mode is enabled" (docs.python.org/3.13/library/sys_path_init.html,
    "._pth files"): run 49104414649's tower budget child found no ``test_fixture_guard``. A child gets
    its path in the code it runs (``test/child_path.py``), the product's own workers too
    (``platform_compat.worker_argv``)."""

    def test_no_child_reads_pythonpath(self):
        found = set()

        def visit(node, file, where):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                where = node.name
            if ((isinstance(node, ast.Constant) and node.value == "PYTHONPATH")
                    or (isinstance(node, ast.keyword) and node.arg == "PYTHONPATH")):
                found.add((file, where))
            for child in ast.iter_child_nodes(node):
                visit(child, file, where)

        files = sorted((REPO / SERVER / "test").glob("*.py"))
        self.assertGreater(len(files), 100)
        for path in files:
            visit(ast.parse(path.read_text(encoding="utf-8")), path.name, "<module>")
        self.assertEqual(found, set())


class EveryFileTheServerSuiteComparesByItsBytesChecksOutLf(unittest.TestCase):
    """The Windows leg's checkout gives CRLF to every text file ``.gitattributes`` leaves at
    ``text=auto``, and run 49115332483 failed every byte or sha256 comparison of a generated file
    there. So each text file the server suite compares by its bytes is pinned LF: the six of
    ``robot_api.GENERATED_PATHS`` (``test_robot_api_generated.py``) and the files the checksum
    fixtures ``arm_cells.sha256`` and ``v1_urdf_assets.sha256`` list (a binary mesh git leaves
    alone)."""

    V1_ASSETS = "physical_ai_tools/physical_ai_manager/public/v1-urdf/"   # test_v1_ik.py's _ASSET

    def _compared_files(self) -> list[str]:
        robot_api = REPO / SERVER / "physical_ai_server" / "workflow" / "robot_api.py"
        tree = ast.parse(robot_api.read_text(encoding="utf-8"))
        generated = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                     and [getattr(t, "id", None) for t in node.targets] == ["GENERATED_PATHS"]]
        self.assertEqual(len(generated), 1)
        fixtures = REPO / SERVER / "test" / "fixtures"
        arm_cells = [line.split("  ", 1)[1] for line in
                     (fixtures / "arm_cells.sha256").read_text(encoding="utf-8").splitlines() if line.strip()]
        v1 = [self.V1_ASSETS + line.split()[1] for line in
              (fixtures / "v1_urdf_assets.sha256").read_text(encoding="ascii").splitlines() if line.strip()]
        self.assertEqual((len(generated[0]), len(arm_cells), len(v1)), (6, 14, 10))
        return sorted(set(generated[0].values()) | set(arm_cells) | set(v1))

    def test_each_is_lf_in_every_checkout_or_binary(self):
        files = self._compared_files()
        listing = subprocess.run(["git", "-C", str(REPO), "ls-files", "--eol", "-z", "--", *files],
                                 check=True, capture_output=True, text=True, timeout=60).stdout
        eol = {}
        for entry in filter(None, listing.split("\0")):
            info, path = entry.split("\t", 1)
            eol[path] = info
        self.assertEqual(sorted(eol), files, "every compared file is tracked")
        not_lf = [path for path, info in eol.items()
                  if not info.startswith("i/-text") and "eol=lf" not in info.split("attr/", 1)[1]]
        self.assertEqual(not_lf, [], "pin them `text eol=lf` in .gitattributes")
        self.assertTrue(any(info.startswith("i/-text") for info in eol.values()), "the meshes are binary")


def _code_lines(path: Path):
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            yield number, line


class TheRunnerKeepsItsCredentials(unittest.TestCase):
    """native/ci/run_proof_as_standard_user.ps1: spec B's harness rules for one command."""

    PASSWORD = re.compile(r"\$password\b", re.IGNORECASE)
    ALLOWED = (
        re.compile(r"^\s*\$password = \$null\s*$"),
        re.compile(r"^\s*\$password = New-ProofPassword\s*$"),
        re.compile(r"^\s*if \(\$env:GITHUB_ACTIONS -eq 'true'\) \{ Write-Output \"::add-mask::\$password\" \}\s*$"),
        re.compile(r"^\s*\$secure = ConvertTo-SecureString -String \$password -AsPlainText -Force\s*$"),
        re.compile(r"^\s*-User \$UserName -Password \$password -RunLevel Limited -Force -ErrorAction Stop \| Out-Null\s*$"),
    )

    def test_the_password_appears_only_where_it_is_made_masked_and_handed_to_the_task_scheduler(self):
        offenders = [f"{n}: {line.strip()}" for n, line in _code_lines(RUNNER)
                     if self.PASSWORD.search(line) and not any(p.match(line) for p in self.ALLOWED)]
        self.assertEqual(offenders, [])

    def test_the_mask_comes_right_after_the_password_is_made(self):
        lines = [line for _n, line in _code_lines(RUNNER)]
        made = next(i for i, ln in enumerate(lines) if "$password = New-ProofPassword" in ln)
        self.assertIn("::add-mask::$password", lines[made + 1])

    def test_no_password_on_a_command_line_or_in_a_transcript(self):
        text = RUNNER.read_text(encoding="utf-8-sig")
        for forbidden in ("schtasks", "/RP", "Start-Transcript", "Set-PSDebug", "net user", "Export-Clixml"):
            self.assertNotIn(forbidden, text)

    def test_the_task_runs_limited_at_normal_priority_and_the_user_goes_in_a_finally(self):
        text = RUNNER.read_text(encoding="utf-8-sig")
        self.assertIn("-RunLevel Limited", text)
        self.assertNotIn("RunLevel Highest", text)
        self.assertRegex(text, r"New-ScheduledTaskSettingsSet [^\n]*`\r?\n[^\n]*-Priority 4\b")
        self.assertRegex(text, r"\} finally \{(?:.*\n){0,14}?\s*Remove-ProofUser \$UserName")

    def test_every_value_reaches_the_launcher_checked(self):
        text = RUNNER.read_text(encoding="utf-8-sig")
        self.assertIn("Assert-CmdSafe '-Environment' $pair", text)
        self.assertIn("foreach ($value in @($Python, $WorkingDirectory, $Log, $Work, $ProbeScript) + $Arguments) "
                      "{ Assert-CmdSafe 'an argument' $value }", text)
        self.assertIn("'-I', '-X', 'utf8'", text, "the base runs isolated, its output as UTF-8")

    def test_the_prepare_step_is_the_only_one_that_sets_the_roots_acl(self):
        prepare = PREPARE.read_text(encoding="utf-8-sig")
        self.assertIn("/inheritance:r", prepare)
        self.assertIn("S-1-5-32-545", prepare)
        self.assertNotIn("/inheritance:r", RUNNER.read_text(encoding="utf-8-sig"))
        # The stage sets no ACE of its own: its one icacls call hands every site back to the root's
        # inheritance (TheStageResetsEverySiteItFills).
        stage = "\n".join(line for _n, line in _code_lines(STAGE))
        self.assertEqual(re.findall(r"^\s*&?\s*icacls\b.*$", stage, re.M),
                         ['    & icacls.exe $Target /reset /T /Q | ForEach-Object { Say "icacls: $_" }'])
        for forbidden in ("/grant", "/deny", "/inheritance", "/setowner", "/restore", "Set-Acl", "SetAccessControl"):
            self.assertNotIn(forbidden, stage)


def _find_pwsh() -> str | None:
    explicit = os.environ.get("EDUBOTICS_PWSH")
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    return shutil.which("pwsh")


# Loads functions out of a script by its PowerShell AST and runs them under test, never the
# script's own top level (which needs an elevated Windows).
_PS_HARNESS_HEAD = r'''
param([string]$Script, [string]$Data, [string]$Out)
$ErrorActionPreference = 'Continue'
Set-StrictMode -Version 2.0
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Script, [ref]$null, [ref]$parseErrors)
if (@($parseErrors).Count -gt 0) { throw "$Script does not parse" }
function Get-ScriptFunction([string]$Name) {
    $found = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $Name }.GetNewClosure(), $true)
    if ($null -eq $found) { throw "no function $Name in $Script" }
    return [scriptblock]::Create($found.Extent.Text)
}
$d = Get-Content -Raw -LiteralPath $Data | ConvertFrom-Json
'''


class _PwshCase(unittest.TestCase):
    """Runs a script's own functions under pwsh: skipped where there is none, FAILED on a GitHub
    runner without one (ubuntu-26.04 ships PowerShell 7; the executed fence must not evaporate)."""

    def setUp(self):
        self.pwsh = _find_pwsh()
        if self.pwsh is None:
            if os.environ.get("GITHUB_ACTIONS") == "true":
                self.fail("no pwsh on this GitHub runner: the stage's and the launcher's fences cannot run")
            self.skipTest("pwsh not installed (set EDUBOTICS_PWSH to a pwsh binary)")
        self.tmp = Path(tempfile.mkdtemp(prefix="native-proof-ps-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _run_ps(self, script: Path, body: str, data: dict, env: dict | None = None) -> Path:
        harness = self.tmp / "harness.ps1"
        harness.write_text(_PS_HARNESS_HEAD + body, encoding="utf-8")
        data_path, out = self.tmp / "data.json", self.tmp / "out.txt"
        data_path.write_text(json.dumps(data), encoding="utf-8")
        result = subprocess.run([self.pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness), str(script),
                                 str(data_path), str(out)], capture_output=True, text=True, timeout=120,
                                env={**os.environ, **(env or {})})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return out


class TheStageResetsEverySiteItFills(_PwshCase):
    """stage_base.ps1's Install-Site, RUN with a stand-in pip and icacls (run 49098577330).

    pip --target installs into tempfile.mkdtemp() and MOVES each package into the site; on Windows
    mkdtemp's folder has a protected DACL for SYSTEM, Administrators and its owner alone, and a move
    within one volume keeps it, so the standard user saw `site-test\\pytest` and could read nothing in
    it: `No module named pytest.__main__; 'pytest' is a package and cannot be directly executed`. Every
    site must go back to inheriting the stage's ACL, right after pip filled it."""

    BODY = r'''
. (Get-ScriptFunction 'Say')
. (Get-ScriptFunction 'Install-Site')
$global:calls = New-Object System.Collections.Generic.List[string]
function fake-python { $global:calls.Add('python ' + ($args -join ' ')); $global:LASTEXITCODE = [int]$env:FAKE_PIP_EXIT }
function icacls.exe { $global:calls.Add('icacls ' + ($args -join ' ')); 'Successfully processed 3 files; Failed processing 0 files'; $global:LASTEXITCODE = [int]$env:FAKE_ICACLS_EXIT }
$threw = ''
try { Install-Site 'fake-python' ([string]$d.lock) ([string]$d.target) } catch { $threw = $_.Exception.Message }
[IO.File]::WriteAllText($Out, (@{ threw = $threw; calls = @($global:calls) } | ConvertTo-Json -Depth 3))
'''

    def _install(self, pip_exit: int, icacls_exit: int) -> dict:
        lock = self.tmp / "requirements-test.win.lock"
        lock.write_text("pytest==9.2.0\n", encoding="utf-8")
        data = {"lock": str(lock), "target": r"C:\ebproof\stage\site-test"}
        out = self._run_ps(STAGE, self.BODY, data, env={"FAKE_PIP_EXIT": str(pip_exit), "FAKE_ICACLS_EXIT": str(icacls_exit)})
        return json.loads(out.read_text(encoding="utf-8-sig"))

    def test_every_site_inherits_again_right_after_pip_filled_it(self):
        result = self._install(0, 0)
        self.assertEqual(result["threw"], "")
        self.assertEqual(len(result["calls"]), 2, f"pip, then the reset: {result['calls']}")
        pip, reset = result["calls"]
        self.assertIn(r"--target C:\ebproof\stage\site-test -r ", pip)
        self.assertEqual(reset, r"icacls C:\ebproof\stage\site-test /reset /T /Q")

    def test_a_reset_that_fails_stops_the_stage(self):
        result = self._install(0, 5)
        self.assertEqual(result["threw"], r"icacls could not reset the ACL of C:\ebproof\stage\site-test (5)")

    def test_a_failed_pip_is_never_reset_over(self):
        result = self._install(1, 0)
        self.assertTrue(result["threw"].startswith("pip could not install "), result["threw"])
        self.assertEqual(len(result["calls"]), 1, result["calls"])

    def test_every_site_goes_through_install_site(self):
        """A site filled by a pip call of its own would skip the reset."""
        code = [line for _n, line in _code_lines(STAGE)]
        self.assertEqual(sum("--target" in line for line in code), 1)
        self.assertEqual(sum(re.search(r"\bInstall-Site \$python\b", line) is not None for line in code), 1)


class ARunSaysThatItsBoundIsNoLongerTwice(_PwshCase):
    """run_proof_as_standard_user.ps1's Write-BoundNotice, RUN: over half of the bound a notice GitHub shows at
    the run, under it nothing; never a failure."""

    BODY = r'''
. (Get-ScriptFunction 'Write-BoundNotice')
function Write-Host([string]$text) { [IO.File]::AppendAllText($Out, $text + "`n") }
[IO.File]::WriteAllText($Out, '')
Write-BoundNotice 'native-tests' ([double]$d.seconds) ([int]$d.bound)
'''

    def test_over_half_it_says_so_and_under_half_nothing(self):
        for seconds, said in ((4500.0, ""), (4500.6, "native-tests took 4501 s of its bound of 9000 s")):
            with self.subTest(seconds=seconds):
                out = self._run_ps(RUNNER, self.BODY, {"seconds": seconds, "bound": 9000}).read_text(encoding="utf-8")
                self.assertEqual(out.startswith("::notice title="), bool(said), out)
                self.assertIn(said, out)
                self.assertEqual(out.count("\n"), bool(said), "one line, or GitHub reads no notice")


class TheLauncherProbesTheStageFirst(_PwshCase):
    """run_proof_as_standard_user.ps1's Write-Launcher, RUN for each of the workflow's three calls:
    native/ci/probe_stage.py runs first, with the command's own interpreter and flags, and the command
    only when the probe passed (else exit 122, its report in the log)."""

    BODY = r'''
. (Get-ScriptFunction 'Assert-CmdSafe')
. (Get-ScriptFunction 'Write-Launcher')
$UserName = 'ebproof1'
$ProbeScript = [string]$d.probe
$Python = [string]$d.python
$WorkingDirectory = [string]$d.cwd
$Log = [string]$d.log
[string[]]$Environment = @($d.environment)
[string[]]$Arguments = @($d.arguments)
Write-Launcher $Out
'''
    WORKSPACE = r"D:\a\Testre\Testre"
    PROBE_PATH = WORKSPACE + r"\native\ci\probe_stage.py"

    def _launcher(self, call: dict) -> list[str]:
        workspace = lambda v: v.strip('"').replace("$env:GITHUB_WORKSPACE", self.WORKSPACE)  # noqa: E731
        data = {"probe": self.PROBE_PATH, "python": call["Python"], "cwd": workspace(call["WorkingDirectory"]),
                "log": call["Log"], "environment": call["Environment"], "arguments": call["Arguments"]}
        return self._run_ps(RUNNER, self.BODY, data).read_text(encoding="utf-8").splitlines()

    @staticmethod
    def _words(line: str) -> list[str]:
        return re.findall(r'"([^"]*)"', line.split(" 1>", 1)[0])

    def test_each_call_probes_with_its_own_interpreter_before_the_command(self):
        windows = _steps(_load(PROOF)["jobs"]["native-windows"])
        for name in WINDOWS_RUNS:
            call = _runner_call(windows[name]["run"])
            with self.subTest(step=name):
                lines = self._launcher(call)
                probes = [i for i, ln in enumerate(lines) if "probe_stage.py" in ln]
                self.assertEqual(len(probes), 1, f"one probe line in {lines}")
                probe_at = probes[0]
                command_at = len(lines) - 2
                self.assertEqual(lines[probe_at - 1], "if errorlevel 1 exit /b 121")
                self.assertEqual(lines[probe_at + 1], "if errorlevel 1 exit /b 122")
                self.assertEqual(command_at, probe_at + 2)
                self.assertEqual(lines[-1], "exit /b %ERRORLEVEL%")
                probe, command = self._words(lines[probe_at]), self._words(lines[command_at])
                self.assertEqual(probe[:4], [call["Python"], "-I", "-X", "utf8"])
                self.assertEqual(command, [call["Python"], "-I", "-X", "utf8", *call["Arguments"]])
                self.assertEqual(probe[4:], [self.PROBE_PATH, "--module", "pytest"])
                # The probe starts the log, the command appends to it: one log holds both.
                self.assertTrue(lines[probe_at].endswith(f' 1> "{call["Log"]}" 2>&1'), lines[probe_at])
                self.assertTrue(lines[command_at].endswith(f' 1>> "{call["Log"]}" 2>&1'), lines[command_at])

    def test_a_command_without_dash_m_is_probed_without_a_module(self):
        lines = self._launcher({"Python": r"C:\ebproof\stage\python\python.exe", "WorkingDirectory": self.WORKSPACE,
                                "Log": r"C:\ebproof\results\x.log", "Environment": ["EDUBOTICS_NATIVE_STACK=1"],
                                "Arguments": ["native/tools/x.py", "-m"]})
        probes = [ln for ln in lines if "probe_stage.py" in ln]
        self.assertEqual(len(probes), 1, f"one probe line in {lines}")
        probe = self._words(probes[0])
        self.assertEqual(probe, [r"C:\ebproof\stage\python\python.exe", "-I", "-X", "utf8", self.PROBE_PATH])

    def test_the_runner_names_the_probe_beside_itself_and_checks_it(self):
        text = RUNNER.read_text(encoding="utf-8-sig")
        self.assertIn("$ProbeScript = Join-Path $PSScriptRoot 'probe_stage.py'", text)
        self.assertIn("foreach ($path in @($Python, $WorkingDirectory, $Work, $ProbeScript))", text)
        self.assertTrue(PROBE.is_file())


class TheStageProbe(unittest.TestCase):
    """native/ci/probe_stage.py, RUN: what an account that cannot read part of the stage sees."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="native-proof-probe-"))
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for root, dirs, files in os.walk(self.tmp):
            for name in dirs + files:
                try:
                    os.chmod(os.path.join(root, name), 0o755)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _site(self, files: dict[str, str]) -> Path:
        site = self.tmp / "site-test"
        for rel, text in files.items():
            path = site / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        site.mkdir(exist_ok=True)
        return site

    def _probe(self, paths: list[Path], module: str | None) -> subprocess.CompletedProcess:
        # The probe's own function over the given paths, in a fresh isolated interpreter (so no import
        # cache of this process is involved).
        code = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('probe_stage', sys.argv[1]); "
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
                "sys.exit(m.probe(sys.argv[3:], sys.argv[2] or None))")
        return subprocess.run([sys.executable, "-I", "-c", code, str(PROBE), module or "", *map(str, paths)],
                              capture_output=True, text=True, timeout=120)

    def _needs_permissions(self):
        if sys.platform == "win32" or os.geteuid() == 0:
            self.skipTest("a POSIX account that file modes bind (not root, not Windows)")

    PYTEST = {"pytest/__init__.py": "", "pytest/__main__.py": "", "_pytest/__init__.py": "", "py.py": ""}

    def test_a_readable_stage_passes_and_names_what_runs(self):
        site = self._site(self.PYTEST)
        result = self._probe([site, self.tmp / "missing"], "pytest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"-m pytest: runs {site / 'pytest' / '__main__.py'}", result.stdout)
        self.assertIn(f"sys.path[0] {site}: 4 files", result.stdout)
        self.assertIn("missing: not there", result.stdout)

    def test_a_package_directory_it_cannot_read_is_named(self):
        """Run 49098577330's state: the directory is listed in the site, its content is not readable."""
        self._needs_permissions()
        site = self._site(self.PYTEST)
        os.chmod(site / "pytest", 0)
        result = self._probe([site], "pytest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"cannot read {site / 'pytest'} (", result.stdout)
        self.assertIn("FAILED: pytest is found only as a namespace package", result.stdout)

    def test_a_file_it_cannot_open_is_named(self):
        self._needs_permissions()
        site = self._site(self.PYTEST)
        os.chmod(site / "py.py", 0)
        result = self._probe([site], "pytest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"cannot read {site / 'py.py'} (", result.stdout)
        self.assertIn("FAILED: 1 path on sys.path this account cannot read", result.stdout)

    def test_a_namespace_package_is_refused_whatever_the_reason(self):
        site = self._site({"pytest/README": ""})
        result = self._probe([site], "pytest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAILED: pytest is found only as a namespace package", result.stdout)

    def test_a_package_without_main_or_no_module_at_all_is_refused(self):
        site = self._site({"pytest/__init__.py": ""})
        self.assertIn("FAILED: pytest has no __main__", self._probe([site], "pytest").stdout)
        self.assertIn("FAILED: nothere is not on sys.path", self._probe([site], "nothere").stdout)

    def test_a_dotted_module_is_looked_up_package_by_package(self):
        site = self._site({"pkg/__init__.py": "", "pkg/tool/__init__.py": "", "pkg/tool/__main__.py": ""})
        result = self._probe([site], "pkg.tool")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"-m pkg.tool: runs {site / 'pkg' / 'tool' / '__main__.py'}", result.stdout)

    def test_the_script_probes_its_own_sys_path(self):
        """As the launcher calls it: no module of the stage is imported to find -m NAME."""
        result = subprocess.run([sys.executable, "-I", str(PROBE), "--module", "unittest"], capture_output=True,
                                text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("-m unittest: runs ", result.stdout)
        self.assertNotIn(str(PROBE.parent) + ":", result.stdout, "-I: the script's own folder is not on sys.path")


if __name__ == "__main__":
    unittest.main()
