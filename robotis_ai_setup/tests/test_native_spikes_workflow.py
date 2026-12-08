# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Windows spike workflow draft (spec B, B04 acceptance 1; §3.4, §12 P16).

``native/spikes/github/windows-spikes.yml`` is NOT a workflow on any long-lived branch: only a
``spike/*`` branch's one extra commit copies it to ``.github/workflows/``. So it must be safe to
push as it is: it fires on ``spike/**`` pushes only, reads the repository and nothing else, names no
secret, pins every action to the exact commit the repository's own workflows already trust, keeps no
token in the checkout, interpolates nothing into a shell, bounds every job, and keeps its artifacts
three days at most. These tests read the YAML; zizmor and actionlint are run on a copy by hand
(``native/spikes/README.md``).
"""

from __future__ import annotations

import glob
import json
import os
import re
import unittest

import yaml

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DRAFT = os.path.join(_REPO, "native", "spikes", "github", "windows-spikes.yml")
_LIVE = os.path.join(_REPO, ".github", "workflows", "windows-spikes.yml")
_REPO_WORKFLOWS = os.path.join(_REPO, ".github", "workflows")
_GROUPS_JSON = os.path.join(_REPO, "native", "spikes", "windows", "groups.json")
# Checkout, Python, the interpreter download, two users, the icacls grants over the checkout, the
# gate self-test, the upload and the verdict, before and after the spikes' own bounds.
SETUP_MARGIN_S = 600
COMPANION_TAIL_S = 60          # the harness waits this long for a companion after its spike ended
GITHUB_JOB_MAX_MINUTES = 360   # GitHub-hosted runners end any job after 6 hours

GROUPS = ("platform", "stack", "sandbox")
SHA_PIN = re.compile(r"^(?P<action>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_./-]+)?)@(?P<sha>[0-9a-f]{40})$")
USES_LINE = re.compile(r"^\s*(?:-\s+)?uses:\s*([^\s#]+)", re.MULTILINE)


def _load(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    return text, yaml.safe_load(text)


def _on(doc):
    # YAML 1.1 (PyYAML) reads the bare key ``on`` as the boolean True.
    if "on" in doc:
        return doc["on"]
    return doc.get(True)


def _steps(doc):
    for job_name, job in (doc.get("jobs") or {}).items():
        for step in job.get("steps") or []:
            yield job_name, step


def _repo_pins():
    """action -> set of 40-hex SHAs used by the repository's live workflows."""
    pins = {}
    for path in sorted(glob.glob(os.path.join(_REPO_WORKFLOWS, "*.yml"))):
        with open(path, encoding="utf-8") as fh:
            for ref in USES_LINE.findall(fh.read()):
                m = SHA_PIN.match(ref)
                if m:
                    pins.setdefault(m.group("action"), set()).add(m.group("sha"))
    return pins


class _Draft(unittest.TestCase):
    def setUp(self):
        if not os.path.isfile(_DRAFT):
            self.fail(f"the spike workflow draft is missing: {os.path.relpath(_DRAFT, _REPO)}")
        self.text, self.doc = _load(_DRAFT)


class OnlySpikeBranches(_Draft):
    def test_trigger_is_exactly_spike_branches(self):
        self.assertEqual(_on(self.doc), {"push": {"branches": ["spike/**"]}})

    def test_the_draft_is_not_a_live_workflow_here(self):
        # The copy under .github/workflows/ exists only on a spike/* branch (§3.4), where ci.yml never
        # runs; on any other branch it would be a live workflow.
        self.assertFalse(os.path.exists(_LIVE), "windows-spikes.yml is committed as a workflow only on a spike/* branch")

    def test_each_job_is_gated_by_its_branch_prefix(self):
        jobs = self.doc.get("jobs") or {}
        self.assertEqual(set(jobs), set(GROUPS))
        for group in GROUPS:
            with self.subTest(job=group):
                self.assertEqual(
                    jobs[group].get("if"),
                    f"startsWith(github.ref_name, 'spike/{group}') || startsWith(github.ref_name, 'spike/all')",
                )
                self.assertEqual(jobs[group].get("runs-on"), "windows-2025")


class PermissionsAreReadOnly(_Draft):
    def test_top_level_permissions_read_contents_only(self):
        self.assertEqual(self.doc.get("permissions"), {"contents": "read"})

    def test_no_job_widens_them(self):
        for name, job in (self.doc.get("jobs") or {}).items():
            with self.subTest(job=name):
                self.assertIn(job.get("permissions"), (None, {"contents": "read"}))


class EveryActionIsPinnedToTheRepositorysPin(_Draft):
    def test_every_uses_is_a_full_sha_equal_to_the_repo_pin(self):
        pins = _repo_pins()
        self.assertTrue(pins, "no pinned action found in .github/workflows/*.yml")
        refs = USES_LINE.findall(self.text)
        self.assertTrue(refs, "the draft uses no action at all")
        for ref in refs:
            with self.subTest(uses=ref):
                m = SHA_PIN.match(ref)
                self.assertIsNotNone(m, f"{ref} is not pinned to a 40-hex commit")
                action, sha = m.group("action"), m.group("sha")
                self.assertIn(action, pins, f"{action} is not used by any repository workflow")
                self.assertEqual(pins[action], {sha}, f"{action} must use the repository's one pin")

    def test_every_step_uses_parses_like_the_text(self):
        # A ``uses:`` hidden from the line regex (a flow mapping, a quoted key) would escape the pin test.
        parsed = [step["uses"] for _job, step in _steps(self.doc) if "uses" in step]
        self.assertEqual(sorted(parsed), sorted(USES_LINE.findall(self.text)))


class CheckoutKeepsNoToken(_Draft):
    def test_every_checkout_has_persist_credentials_false(self):
        checkouts = [(job, step) for job, step in _steps(self.doc)
                     if str(step.get("uses", "")).startswith("actions/checkout@")]
        self.assertEqual(len(checkouts), len(GROUPS))
        for job, step in checkouts:
            with self.subTest(job=job):
                self.assertIs((step.get("with") or {}).get("persist-credentials"), False)


class NoSecretAndNoInterpolationIntoAShell(_Draft):
    def test_no_secrets_anywhere(self):
        self.assertNotIn("secrets.", self.text)
        self.assertNotIn("secrets[", self.text)

    def test_no_expression_inside_any_run(self):
        runs = [(job, step["run"]) for job, step in _steps(self.doc) if "run" in step]
        self.assertTrue(runs)
        for job, run in runs:
            with self.subTest(job=job):
                self.assertNotIn("${{", run)


class EveryJobIsBounded(_Draft):
    def test_timeout_minutes_on_every_job(self):
        for name, job in (self.doc.get("jobs") or {}).items():
            with self.subTest(job=name):
                minutes = job.get("timeout-minutes")
                self.assertIsInstance(minutes, int)
                self.assertTrue(0 < minutes <= GITHUB_JOB_MAX_MINUTES, minutes)

    def test_each_job_outlasts_its_spikes_bounds_plus_setup(self):
        # CI-18: a job that ends before its last spike's own bound loses that spike's record.
        with open(_GROUPS_JSON, encoding="utf-8") as fh:
            groups = json.load(fh)["groups"]
        for name, job in (self.doc.get("jobs") or {}).items():
            spikes = [s for s in groups[name] if "github" in s["runs_in"]]
            need = sum(s["timeout_s"] for s in spikes) + COMPANION_TAIL_S * sum("companion" in s for s in spikes)
            with self.subTest(job=name, need_min=round((need + SETUP_MARGIN_S) / 60, 1)):
                self.assertGreater(job["timeout-minutes"] * 60, need + SETUP_MARGIN_S)

    def test_artifacts_kept_three_days_at_most(self):
        uploads = [(job, step) for job, step in _steps(self.doc)
                   if str(step.get("uses", "")).startswith("actions/upload-artifact@")]
        self.assertEqual(len(uploads), len(GROUPS))
        for job, step in uploads:
            with self.subTest(job=job):
                days = (step.get("with") or {}).get("retention-days")
                self.assertIsInstance(days, int)
                self.assertTrue(1 <= days <= 3, days)


class TheGateIsProvenToRefuseAnAdministratorFirst(_Draft):
    def test_every_job_runs_the_gate_self_test_as_the_runner_before_the_harness(self):
        # CI-15: the runner's own elevated administrator must be refused by the same token reader the
        # spikes use; the step fails the job otherwise, before any spike runs.
        for name, job in (self.doc.get("jobs") or {}).items():
            steps = job.get("steps") or []
            runs = [str(step.get("run", "")) for step in steps]
            gate = [i for i, r in enumerate(runs) if re.search(r"spike_common\.py gate-self-test\b", r)]
            harness = [i for i, r in enumerate(runs) if "run_as_standard_user.ps1" in r]
            with self.subTest(job=name):
                self.assertEqual(len(gate), 1)
                self.assertEqual(len(harness), 1)
                self.assertLess(gate[0], harness[0])
                step = steps[gate[0]]
                self.assertNotIn("if", step)
                self.assertNotIn("continue-on-error", step)
                self.assertIn("exit $LASTEXITCODE", step["run"])


class EachJobRunsItsOwnGroupAsAStandardUser(_Draft):
    def test_the_harness_runs_the_jobs_group(self):
        for name, job in (self.doc.get("jobs") or {}).items():
            with self.subTest(job=name):
                runs = "\n".join(step.get("run", "") for step in job.get("steps") or [])
                self.assertIn("run_as_standard_user.ps1", runs)
                self.assertRegex(runs, rf"-Group {name}\b")
                self.assertRegex(runs, r"-Context github\b")


if __name__ == "__main__":
    unittest.main()
