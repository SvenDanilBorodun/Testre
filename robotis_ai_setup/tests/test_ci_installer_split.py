# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""W5 is split: a read-only build anyone may call, and one job that writes (owner, 2026-12-15, P19b).

``release-installer.yml`` (W5) built the rootfs and EduBotics_Setup.exe and attached the .exe to the GitHub
Release in one job that asked for ``contents: write``: every step of the build (pip, PyInstaller, Chocolatey,
Inno Setup) ran with a token that could rewrite the release every PC and Pi updates from, and the read-only
weekly canary could not call it, since GitHub refuses at startup a call whose caller grants less than the
called workflow asks for. The owner decided the split (``docs/decisions/D-20261215-p19b-installer-split.md``):

* ``installer-build.yml`` is the build and is only ever called (``workflow_call``): ``contents: read`` for the
  whole file and no job permission, no secret, variable or token named, no environment, no concurrency group
  (a group would be shared by every caller), nothing that may fail green or be skipped but the .exe upload a
  caller turns off (``skip-upload``, the canary); W5's steps as they were, plus one step per product that
  records its SHA-256 as a job output (which no other job can write) and the check of the rootfs on receipt;
* ``release-installer.yml`` keeps its triggers, inputs and concurrency; its ``build`` job calls the build
  read-only and hands it no secret, and its ``publish`` job, the one job of W5 that may write, checks out
  nothing, downloads the .exe, refuses it unless its SHA-256 equals the build's output, and on a tag push
  checks the release channel and attaches it as before;
* every caller grants what its callee asks for (GitHub refuses the run at startup otherwise), and no
  workflow but the build builds the rootfs or the installer, so no copy of it is left.

Every key of both files and jobs is held, the four hand-off steps verbatim and every other step by the
SHA-256 of its parsed content (``STEP_PINS``), so an edit of the build or of ``publish`` is made twice, on
purpose, as the canary's copies forced before the split; the build's own invariants (Inno Setup 6.7.0,
Python 3.11, the 100 MB floors, versions.env) are held apart, so a re-pin cannot drop them unseen.
The hand-off steps and the versions.env step run here under bash with real files (the Windows runner runs
them in Git Bash).
``test_deploy_approval_gate.py`` simulates W5's job graph for a tag; ``test_ci_runner_labels.py`` holds the
canary's call.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from test_ci_runner_labels import _CREDENTIAL, _scalars

REPO = Path(__file__).resolve().parents[2]
WF = REPO / ".github" / "workflows"
BUILD = "installer-build.yml"
RELEASE = "release-installer.yml"
CANARY = "canary-latest-images.yml"

ROOTFS = "robotis_ai_setup/installer/assets/edubotics-rootfs.tar.gz"
EXE = "robotis_ai_setup/installer/output/EduBotics_Setup.exe"
TAG_ONLY = "startsWith(github.ref, 'refs/tags/v')"
# What a check says when the producing job handed over no digest of the one shape a record step writes.
NO_DIGEST = "handed over no SHA-256"

# The build, job by job: W5's steps as they were, plus the hand-off (a record step per product, the rootfs
# checked on receipt). A step is its name, or the action it uses.
BUILD_STEPS = {
    "build-rootfs": [
        "actions/checkout",
        "Build rootfs tarball via Docker",
        "Record the rootfs's SHA-256",
        "Upload rootfs artifact",
    ],
    "build-installer": [
        "actions/checkout",
        "Set up Python 3.11",
        "Download rootfs artifact from previous job",
        "Check the rootfs against the SHA-256 its job recorded",
        "Emit docker/versions.env for the installer payload",
        "Verify rootfs artifact",
        "Install GUI build deps",
        "Build GUI with PyInstaller",
        "Install Inno Setup",
        "Build installer",
        "Record the installer's SHA-256",
        "Upload installer as CI artifact",
    ],
}
PUBLISH_STEPS = [
    "Download the installer the build uploaded",
    "Check the installer against the SHA-256 the build recorded",
    "Check the public release channel (tag pushes only)",
    "Attach installer to GitHub Release (tag pushes only)",
]
# What the build takes: today's version input, each job's runner (empty is its pin) and the canary's switch.
BUILD_INPUTS = {
    "version_tag": {"type": "string", "required": False, "default": ""},
    "runner-linux": {"type": "string", "required": False},
    "runner-windows": {"type": "string", "required": False},
    "skip-upload": {"type": "boolean", "required": False, "default": False},
}
BUILD_OUTPUTS = {
    "rootfs-sha256": "${{ jobs.build-rootfs.outputs.rootfs-sha256 }}",
    "installer-sha256": "${{ jobs.build-installer.outputs.installer-sha256 }}",
}
# The actions the build may use: nothing that publishes, caches or signs.
BUILD_ACTIONS = {"actions/checkout", "actions/setup-python", "actions/upload-artifact", "actions/download-artifact"}
# The commands that build a product: no workflow but the build runs one (no copy of it anywhere). A lint
# of build_rootfs.sh or a read of the .iss's AppVersion builds nothing.
BUILD_COMMANDS = re.compile(r"\bbash\s+(?:\S*/)?build_rootfs\.sh\b|\bpyinstaller\s+build\.spec\b"
                            r"|\bchoco\s+install\s+innosetup\b|\$env:ISCC\b|\bISCC(?:\.exe)?\s+\S*\.iss\b",
                            re.IGNORECASE)

# The four hand-off steps whole, their scripts verbatim (RVB-1): a script that believes a digest shipped
# inside the artifact, or prints instead of refusing, cannot pass for a check. A change re-pins it here.
HANDOFF_STEPS = [
    (BUILD, "build-rootfs", {
        "name": "Record the rootfs's SHA-256",
        "id": "rootfs",
        "shell": "bash",
        "run": """\
set -euo pipefail
tgz=robotis_ai_setup/installer/assets/edubotics-rootfs.tar.gz
sha="$(sha256sum -b "$tgz" | cut -d' ' -f1)"
sidecar="$(cut -d' ' -f1 "$tgz.sha256")"
if ! [[ "$sha" =~ ^[0-9a-f]{64}$ ]] || [ "$sidecar" != "$sha" ]; then
  echo "::error::the rootfs tarball is '${sha}', its sidecar says '${sidecar}'"
  exit 1
fi
echo "sha256=${sha}" >> "$GITHUB_OUTPUT"
echo "rootfs SHA-256: ${sha}"
""",
    }),
    (BUILD, "build-installer", {
        "name": "Check the rootfs against the SHA-256 its job recorded",
        "shell": "bash",
        "env": {"EXPECTED_SHA256": "${{ needs.build-rootfs.outputs.rootfs-sha256 }}"},
        "run": """\
set -euo pipefail
tgz=robotis_ai_setup/installer/assets/edubotics-rootfs.tar.gz
if ! [[ "${EXPECTED_SHA256}" =~ ^[0-9a-f]{64}$ ]]; then
  echo "::error::the rootfs job handed over no SHA-256 ('${EXPECTED_SHA256}')"
  exit 1
fi
sha="$(sha256sum -b "$tgz" | cut -d' ' -f1)"
sidecar="$(cut -d' ' -f1 "$tgz.sha256")"
if [ "$sha" != "$EXPECTED_SHA256" ] || [ "$sidecar" != "$EXPECTED_SHA256" ]; then
  echo "::error::the downloaded rootfs is '${sha}' (sidecar '${sidecar}'), the rootfs job built ${EXPECTED_SHA256}"
  exit 1
fi
echo "rootfs SHA-256 ${sha}: the bytes the rootfs job built"
""",
    }),
    (BUILD, "build-installer", {
        "name": "Record the installer's SHA-256",
        "id": "installer",
        "shell": "bash",
        "run": """\
set -euo pipefail
exe=robotis_ai_setup/installer/output/EduBotics_Setup.exe
sha="$(sha256sum -b "$exe" | cut -d' ' -f1)"
if ! [[ "$sha" =~ ^[0-9a-f]{64}$ ]]; then
  echo "::error::no SHA-256 for ${exe}: '${sha}'"
  exit 1
fi
echo "sha256=${sha}" >> "$GITHUB_OUTPUT"
echo "EduBotics_Setup.exe SHA-256: ${sha}"
""",
    }),
    (RELEASE, "publish", {
        "name": "Check the installer against the SHA-256 the build recorded",
        "shell": "bash",
        "env": {"EXPECTED_SHA256": "${{ needs.build.outputs.installer-sha256 }}",
                "ROOTFS_SHA256": "${{ needs.build.outputs.rootfs-sha256 }}"},
        "run": """\
set -euo pipefail
exe=robotis_ai_setup/installer/output/EduBotics_Setup.exe
if ! [[ "${EXPECTED_SHA256}" =~ ^[0-9a-f]{64}$ ]]; then
  echo "::error::the build handed over no SHA-256 for EduBotics_Setup.exe ('${EXPECTED_SHA256}'): nothing is attached"
  exit 1
fi
sha="$(sha256sum -b "$exe" | cut -d' ' -f1)"
if [ "$sha" != "$EXPECTED_SHA256" ]; then
  echo "::error::the downloaded EduBotics_Setup.exe is '${sha}', the build built ${EXPECTED_SHA256}: nothing is attached"
  exit 1
fi
echo "EduBotics_Setup.exe SHA-256 ${sha}: the bytes the build built (its rootfs: ${ROOTFS_SHA256})"
""",
    }),
]
# Every other step of the build and of `publish`, pinned by the SHA-256 of its parsed content (a YAML comment
# is not in it; a comment inside a `run` script is; an action's commit is not, `_pin`): the tripwire the canary's
# copies were (RVB-2). A change
# to a step fails here until it is re-pinned with its new value in the same pull request, deliberately; the
# invariants a re-pin must keep (Inno Setup 6.7.0, Python 3.11, the size floors, versions.env) are held on
# their own in `TheBuildKeepsItsInvariants`.
STEP_PINS = {
    ("installer-build.yml", "build-rootfs", "actions/checkout"):
        "53bd7d801347a571c367a57d256ae6544e523ecd9b3bf9f54ebbc0fd2aac6173",
    ("installer-build.yml", "build-rootfs", "Build rootfs tarball via Docker"):
        "d45599b879d215b84c8e5e2c530fa6bacaf195f63e769ffaafffba615f6e0267",
    ("installer-build.yml", "build-rootfs", "Upload rootfs artifact"):
        "6ff4f1decebf7604eab029c0cec11a41d437a48766eddadf49662072022d098f",
    ("installer-build.yml", "build-installer", "actions/checkout"):
        "53bd7d801347a571c367a57d256ae6544e523ecd9b3bf9f54ebbc0fd2aac6173",
    ("installer-build.yml", "build-installer", "Set up Python 3.11"):
        "6069c497863055e48c7414a3aa3420d677b253287a8ddbde542d080af083434a",
    ("installer-build.yml", "build-installer", "Download rootfs artifact from previous job"):
        "a9abec82d3d6009ddf114b211ee0e1a274db9c5f4abe3ad73ef6880e4fd00d9c",
    ("installer-build.yml", "build-installer", "Emit docker/versions.env for the installer payload"):
        "9c5301f9bb6d0ec73b545a2b653a6a90d193e116d1b1706434f9836ec403a18e",
    ("installer-build.yml", "build-installer", "Verify rootfs artifact"):
        "8fbe0f0e798f18953c7729ee74522d45b919dea8357c980ef85e60a89a0d5ab9",
    ("installer-build.yml", "build-installer", "Install GUI build deps"):
        "c83d5a74b5b82c8b266bd133063b7489512b7ab0f4e346c30029e51ba4db275d",
    ("installer-build.yml", "build-installer", "Build GUI with PyInstaller"):
        "5d9abc446f36274e6a4b5acf4f730de3ae004baa264cc7ebd07dd169d4112e9a",
    ("installer-build.yml", "build-installer", "Install Inno Setup"):
        "daa567c84e3a0f7f905e2939542f1c3c3e20041795b9afd986bf511036161285",
    ("installer-build.yml", "build-installer", "Build installer"):
        "40df50941b7351311d014ad045e33b15d2df87b6aa46d0874cbfc8e9647255b1",
    ("installer-build.yml", "build-installer", "Upload installer as CI artifact"):
        "536ae135b61ba85645649f9b643d06762768cf9dfa6a986067eaabc2b50014ea",
    ("release-installer.yml", "publish", "Download the installer the build uploaded"):
        "5a85274f402ff63539046b5750a29f64e83bdeaaec3df47e508e5fcb804c8f2b",
    ("release-installer.yml", "publish", "Check the public release channel (tag pushes only)"):
        "d137d40af85e92b2420d819b0c7d9e9d4babbad146c075b54fc3c3196a30ab8f",
    ("release-installer.yml", "publish", "Attach installer to GitHub Release (tag pushes only)"):
        "24f692c7a40ca7b9f30c878f76b46c326956c97daa38eddd2ebada733f4589c4",
}
# The keys of each file and job, whole (RVB-1): no `env` (a BASH_ENV, a token), `defaults`, `container`,
# `services`, `strategy` or `concurrency` can join one unseen. PyYAML reads `on` as true.
TOP_KEYS = {BUILD: {"name", True, "permissions", "jobs"},
            RELEASE: {"name", True, "concurrency", "permissions", "jobs"}}
JOB_KEYS = {(BUILD, "build-rootfs"): {"name", "runs-on", "timeout-minutes", "outputs", "steps"},
            (BUILD, "build-installer"): {"name", "needs", "runs-on", "timeout-minutes", "outputs", "steps"},
            (RELEASE, "build"): {"name", "permissions", "uses", "with"},
            (RELEASE, "publish"): {"name", "needs", "runs-on", "timeout-minutes", "permissions", "steps"}}

_LEVELS = {"none": 0, "read": 1, "write": 2}


def _load(name: str) -> dict:
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))


def _on(doc: dict) -> dict:
    # PyYAML reads the bare key `on` as the boolean true (YAML 1.1).
    return doc.get("on", doc.get(True))


def _key(step: dict) -> str:
    return step.get("name") or str(step.get("uses", "")).split("@", 1)[0]


def _step(job: dict, name: str) -> dict:
    (step,) = [s for s in job.get("steps") or [] if s.get("name") == name]
    return step


def _as_list(value) -> list:
    return [value] if isinstance(value, str) else list(value or [])


def _levels(value, where: str) -> dict[str, int]:
    """A `permissions:` mapping as scope -> level; any other form (read-all, write-all) is refused."""
    if not isinstance(value, dict):
        raise ValueError(f"{where}: permissions {value!r} is a form this does not read")
    out = {}
    for scope, level in value.items():
        if level not in _LEVELS:
            raise ValueError(f"{where}: {scope}: {level!r} is not none, read or write")
        out[scope] = _LEVELS[level]
    return out


def requested(name: str, root: Path = WF) -> dict[str, int]:
    """The most a workflow asks for: its own permissions and every job's (a call's job asks what it grants)."""
    doc = yaml.safe_load((root / name).read_text(encoding="utf-8"))
    asked: dict[str, int] = {}
    for where, value in [(name, doc.get("permissions"))] + [
            (f"{name}::{job_id}", job.get("permissions")) for job_id, job in (doc.get("jobs") or {}).items()]:
        if value is not None:
            for scope, level in _levels(value, where).items():
                asked[scope] = max(asked.get(scope, 0), level)
    return asked


def caller_problems(root: Path = WF) -> list[str]:
    """Every call whose caller grants less than its callee asks for: GitHub refuses that run at startup,
    a skipped job included ("permissions can only be maintained or reduced ... throughout the chain")."""
    problems = []
    for path in sorted(p for p in root.iterdir() if p.suffix in (".yml", ".yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_id, job in (doc.get("jobs") or {}).items():
            if not isinstance(job, dict) or "uses" not in job:
                continue
            where = f"{path.name}::{job_id}"
            grant = job.get("permissions", doc.get("permissions"))
            if grant is None:
                problems.append(f"{where}: grants the repository's default permissions, which this cannot read")
                continue
            given = _levels(grant, where)
            callee = Path(str(job["uses"])).name
            for scope, level in sorted(requested(callee, root).items()):
                if given.get(scope, 0) < level:
                    problems.append(f"{where} grants {scope}: {given.get(scope, 0)}, {callee} asks for {level}")
    return problems


def build_commands(root: Path = WF) -> dict[tuple[str, str, str], list[str]]:
    """(file, job, step) -> the build commands its `run` holds, over every workflow of the directory."""
    found = {}
    for path in sorted(p for p in root.iterdir() if p.suffix in (".yml", ".yaml")):
        for job_id, job in (yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs") or {}).items():
            for step in job.get("steps") or []:
                commands = sorted({m.group(0).lower() for m in BUILD_COMMANDS.finditer(step.get("run", ""))})
                if commands:
                    found[(path.name, job_id, _key(step))] = commands
    return found


def calls(root: Path = WF) -> dict[str, set[tuple[str, str]]]:
    """Each workflow of the directory a job calls -> the (file, job) that call it."""
    found: dict[str, set[tuple[str, str]]] = {}
    for path in sorted(p for p in root.iterdir() if p.suffix in (".yml", ".yaml")):
        for job_id, job in (yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs") or {}).items():
            if isinstance(job, dict) and "uses" in job:
                found.setdefault(Path(str(job["uses"])).name, set()).add((path.name, job_id))
    return found


class TheBuildIsAReadOnlyReusableWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _load(BUILD)
        cls.jobs = cls.doc["jobs"]

    def test_it_is_only_ever_called(self):
        on = _on(self.doc)
        self.assertEqual(set(on), {"workflow_call"}, "no push, tag, schedule or dispatch of its own")
        call = on["workflow_call"]
        self.assertEqual(set(call), {"inputs", "outputs"}, "no secrets: the build needs none")
        self.assertEqual({name: {k: spec[k] for k in ("type", "required", "default") if k in spec}
                          for name, spec in call["inputs"].items()}, BUILD_INPUTS)
        self.assertEqual({name: spec["value"] for name, spec in call["outputs"].items()}, BUILD_OUTPUTS)

    def test_it_reads_the_repository_and_nothing_more(self):
        self.assertEqual(self.doc["permissions"], {"contents": "read"})
        self.assertEqual([j for j, job in self.jobs.items() if "permissions" in job], [],
                         "no job asks for more, or for anything else")

    def test_it_names_no_credential_environment_or_concurrency(self):
        self.assertEqual([s for s in _scalars(self.doc) if _CREDENTIAL.search(s)], [])
        self.assertNotIn("concurrency", self.doc, "a group here would be shared by every caller")
        for job_id, job in self.jobs.items():
            with self.subTest(job=job_id):
                self.assertFalse({"environment", "concurrency", "secrets", "uses"} & set(job), job_id)

    def test_nothing_fails_green_and_no_job_is_skipped(self):
        for job_id, job in self.jobs.items():
            with self.subTest(job=job_id):
                self.assertNotIn("continue-on-error", job)
                self.assertNotIn("if", job)
                for step in job["steps"]:
                    self.assertNotIn("continue-on-error", step, _key(step))
        self.assertEqual(_as_list(self.jobs["build-installer"].get("needs")), ["build-rootfs"])
        self.assertNotIn("needs", self.jobs["build-rootfs"])
        # The one step a caller may turn off: the .exe's upload (the canary keeps it in the job log).
        conditional = [(j, _key(s), s["if"]) for j, job in self.jobs.items() for s in job["steps"] if "if" in s]
        self.assertEqual(conditional, [("build-installer", "Upload installer as CI artifact",
                                        "${{ !inputs.skip-upload }}")])

    def test_it_publishes_nothing(self):
        used = {str(s["uses"]).split("@", 1)[0] for job in self.jobs.values() for s in job["steps"] if "uses" in s}
        self.assertEqual(used, BUILD_ACTIONS)
        for job in self.jobs.values():
            for step in job["steps"]:
                self.assertNotRegex(step.get("run", ""), r"\bgh\s+release\b|api\.github\.com|uploads\.github\.com",
                                    _key(step))

    def test_its_jobs_are_the_build_step_for_step(self):
        self.assertEqual({job_id: [_key(s) for s in job["steps"]] for job_id, job in self.jobs.items()},
                         BUILD_STEPS)
        self.assertEqual(self.jobs["build-rootfs"]["runs-on"], "${{ inputs.runner-linux || 'ubuntu-26.04' }}")
        self.assertEqual(self.jobs["build-installer"]["runs-on"], "${{ inputs.runner-windows || 'windows-2025' }}")
        # Today's budgets, unchanged.
        self.assertEqual(self.jobs["build-rootfs"]["timeout-minutes"], 30)
        self.assertEqual(self.jobs["build-installer"]["timeout-minutes"], 90)
        for job in self.jobs.values():
            checkout = job["steps"][0]
            self.assertIs(checkout["with"]["persist-credentials"], False)
            self.assertEqual(set(checkout["with"]), {"persist-credentials"}, "the event's own commit")
        emit = _step(self.jobs["build-installer"], "Emit docker/versions.env for the installer payload")
        self.assertEqual(emit["env"], {"INPUT_TAG": "${{ inputs.version_tag }}"})


class TheReleaseWorkflowCallsTheBuildThenPublishes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _load(RELEASE)
        cls.jobs = cls.doc["jobs"]

    def test_triggers_inputs_and_concurrency_are_as_they_were(self):
        on = _on(self.doc)
        self.assertEqual(set(on), {"workflow_call", "workflow_dispatch"})
        self.assertEqual(set(on["workflow_call"]), {"inputs"})
        self.assertEqual({k: v for k, v in on["workflow_call"]["inputs"]["version_tag"].items() if k != "description"},
                         {"required": False, "default": "", "type": "string"})
        self.assertEqual({k: v for k, v in on["workflow_dispatch"]["inputs"]["version_tag"].items()
                          if k != "description"}, {"required": True, "default": "v0.0.0-test", "type": "string"})
        self.assertEqual(set(on["workflow_call"]["inputs"]), {"version_tag"})
        self.assertEqual(set(on["workflow_dispatch"]["inputs"]), {"version_tag"})
        self.assertEqual(self.doc["concurrency"], {"group": "release-installer-${{ github.ref }}",
                                                   "cancel-in-progress": False})

    def test_the_build_is_called_read_only_without_a_secret(self):
        self.assertEqual(set(self.jobs), {"build", "publish"})
        self.assertEqual({k: v for k, v in self.jobs["build"].items() if k != "name"}, {
            "permissions": {"contents": "read"},
            "uses": f"./.github/workflows/{BUILD}",
            "with": {"version_tag": "${{ inputs.version_tag }}"},
        })

    def test_the_publish_job_alone_writes(self):
        self.assertEqual(self.doc["permissions"], {})
        self.assertEqual(self.jobs["publish"]["permissions"], {"contents": "write"})
        writers = [(name, job_id) for name in (RELEASE, BUILD)
                   for job_id, job in _load(name)["jobs"].items()
                   if 2 in _levels(job.get("permissions", {}), job_id).values()]
        self.assertEqual(writers, [(RELEASE, "publish")])
        releases = [(name, job_id) for name in (RELEASE, BUILD) for job_id, job in _load(name)["jobs"].items()
                    for s in job.get("steps") or [] if str(s.get("uses", "")).startswith("softprops/")]
        self.assertEqual(releases, [(RELEASE, "publish")])

    def test_the_publish_job_waits_for_the_build_and_runs_every_time(self):
        job = self.jobs["publish"]
        self.assertEqual(_as_list(job["needs"]), ["build"])
        for key in ("if", "continue-on-error", "environment", "strategy", "uses"):
            self.assertNotIn(key, job)
        self.assertEqual(job["runs-on"], "ubuntu-26.04")
        # The budget its steps had inside the old build-installer job; no measurement of them alone yet.
        self.assertEqual(job["timeout-minutes"], 90)

    def test_the_publish_steps_check_before_they_attach(self):
        steps = self.jobs["publish"]["steps"]
        self.assertEqual([_key(s) for s in steps], PUBLISH_STEPS)
        self.assertFalse([s for s in steps if str(s.get("uses", "")).startswith("actions/checkout")],
                         "the job that writes checks out no code")
        download, check, channel, attach = steps
        self.assertEqual(str(download["uses"]).split("@", 1)[0], "actions/download-artifact")
        self.assertEqual(download["with"], {"name": "EduBotics_Setup", "path": "robotis_ai_setup/installer/output/"})
        for step in (download, check):
            self.assertNotIn("if", step)
        for step in steps:
            self.assertNotIn("continue-on-error", step)
        self.assertEqual(channel["if"], TAG_ONLY)
        self.assertEqual(attach["if"], TAG_ONLY)
        self.assertEqual(str(attach["uses"]).split("@", 1)[0], "softprops/action-gh-release")
        self.assertEqual(attach["with"], {
            "files": EXE,
            "fail_on_unmatched_files": True,
            "repository": "${{ vars.RELEASES_REPO || github.repository }}",
            "token": "${{ vars.RELEASES_REPO && secrets.RELEASES_REPO_TOKEN || secrets.GITHUB_TOKEN }}",
            "draft": False,
            "prerelease": False,
        })


class TheHandOffIsWired(unittest.TestCase):
    """Each product's SHA-256 goes from the step that measured it, through job outputs, to the step that
    checks it, and each artifact's name and place agree on both sides."""

    @classmethod
    def setUpClass(cls):
        cls.build = _load(BUILD)["jobs"]
        cls.publish = _load(RELEASE)["jobs"]["publish"]

    def test_the_outputs_lead_from_the_record_steps(self):
        self.assertEqual(self.build["build-rootfs"]["outputs"], {"rootfs-sha256": "${{ steps.rootfs.outputs.sha256 }}"})
        self.assertEqual(self.build["build-installer"]["outputs"],
                         {"installer-sha256": "${{ steps.installer.outputs.sha256 }}"})
        self.assertEqual(_step(self.build["build-rootfs"], "Record the rootfs's SHA-256")["id"], "rootfs")
        self.assertEqual(_step(self.build["build-installer"], "Record the installer's SHA-256")["id"], "installer")

    def test_each_check_reads_the_output_of_the_job_that_built_it(self):
        check = _step(self.build["build-installer"], "Check the rootfs against the SHA-256 its job recorded")
        self.assertEqual(check["env"], {"EXPECTED_SHA256": "${{ needs.build-rootfs.outputs.rootfs-sha256 }}"})
        check = _step(self.publish, "Check the installer against the SHA-256 the build recorded")
        self.assertEqual(check["env"], {"EXPECTED_SHA256": "${{ needs.build.outputs.installer-sha256 }}",
                                        "ROOTFS_SHA256": "${{ needs.build.outputs.rootfs-sha256 }}"})

    def test_the_hand_off_steps_are_bash_without_an_expression(self):
        steps = [_step(self.build["build-rootfs"], "Record the rootfs's SHA-256"),
                 _step(self.build["build-installer"], "Check the rootfs against the SHA-256 its job recorded"),
                 _step(self.build["build-installer"], "Record the installer's SHA-256"),
                 _step(self.publish, "Check the installer against the SHA-256 the build recorded")]
        for step in steps:
            with self.subTest(step=step["name"]):
                self.assertEqual(step["shell"], "bash")
                self.assertNotIn("${{", step["run"], "values come in through env")

    def test_the_artifacts_agree_on_both_sides(self):
        up = _step(self.build["build-rootfs"], "Upload rootfs artifact")["with"]
        down = _step(self.build["build-installer"], "Download rootfs artifact from previous job")["with"]
        self.assertEqual((up["name"], down["name"]), ("edubotics-rootfs", "edubotics-rootfs"))
        self.assertEqual(up["path"].split(), [ROOTFS, ROOTFS + ".sha256"])
        self.assertEqual(down["path"], "robotis_ai_setup/installer/assets/")
        up = _step(self.build["build-installer"], "Upload installer as CI artifact")["with"]
        down = _step(self.publish, "Download the installer the build uploaded")["with"]
        self.assertEqual((up["name"], down["name"]), ("EduBotics_Setup", "EduBotics_Setup"))
        self.assertEqual(up["path"], EXE)
        self.assertEqual(down["path"] + Path(EXE).name, EXE)
        for upload in (_step(self.build["build-rootfs"], "Upload rootfs artifact"),
                       _step(self.build["build-installer"], "Upload installer as CI artifact")):
            self.assertEqual(upload["with"]["retention-days"], 1)
            self.assertEqual(upload["with"]["if-no-files-found"], "error")
            self.assertNotIn("overwrite", upload["with"])


def run_step(script: str, tmp: Path, cwd: Path, **env) -> tuple[int, str, str]:
    """(exit code, log, what it wrote to GITHUB_OUTPUT): a `shell: bash` step as GitHub runs it
    (`bash --noprofile --norc -eo pipefail {0}`), in `cwd`, its script and output file in `tmp`."""
    (tmp / "step.sh").write_text(script, encoding="utf-8")
    output = tmp / "github_output"
    output.write_text("", encoding="utf-8")
    full = {"PATH": os.environ.get("PATH", ""), "GITHUB_OUTPUT": str(output), **env}
    r = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(tmp / "step.sh")],
                       cwd=cwd, env=full, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr, output.read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("bash") and shutil.which("sha256sum") and shutil.which("cut"),
                     "bash, sha256sum or cut is not installed")
class TheHandOffFailsClosed(unittest.TestCase):
    """The record and check steps, run under bash with real files the way the runners run them."""

    @classmethod
    def setUpClass(cls):
        build, publish = _load(BUILD)["jobs"], _load(RELEASE)["jobs"]["publish"]
        cls.record_rootfs = _step(build["build-rootfs"], "Record the rootfs's SHA-256")["run"]
        cls.check_rootfs = _step(build["build-installer"], "Check the rootfs against the SHA-256 its job recorded")["run"]
        cls.record_exe = _step(build["build-installer"], "Record the installer's SHA-256")["run"]
        cls.check_exe = _step(publish, "Check the installer against the SHA-256 the build recorded")["run"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.work = self.tmp / "workspace"
        self.work.mkdir()

    def _file(self, rel: str, data: bytes) -> str:
        path = self.work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def _sidecar(self, digest: str):
        (self.work / (ROOTFS + ".sha256")).write_text(f"{digest}  {Path(ROOTFS).name}\n", encoding="utf-8")

    def _run(self, script: str, **env) -> tuple[int, str, str]:
        return run_step(script, self.tmp, self.work, **env)

    def test_the_rootfs_is_recorded_only_when_its_sidecar_names_the_same_bytes(self):
        digest = self._file(ROOTFS, os.urandom(4096))
        self._sidecar(digest)
        code, log, out = self._run(self.record_rootfs)
        self.assertEqual((code, out), (0, f"sha256={digest}\n"), log)
        self._sidecar(hashlib.sha256(b"another tarball").hexdigest())
        code, log, out = self._run(self.record_rootfs)
        self.assertNotEqual(code, 0, log)
        self.assertEqual(out, "")
        (self.work / (ROOTFS + ".sha256")).unlink()
        self.assertNotEqual(self._run(self.record_rootfs)[0], 0)
        (self.work / ROOTFS).unlink()
        self._sidecar(digest)
        self.assertNotEqual(self._run(self.record_rootfs)[0], 0, "no tarball")

    def test_the_rootfs_is_taken_only_with_the_digest_its_job_recorded(self):
        digest = self._file(ROOTFS, os.urandom(4096))
        self._sidecar(digest)
        self.assertEqual(self._run(self.check_rootfs, EXPECTED_SHA256=digest)[0], 0)
        # The log tells an output that never crossed from bytes that differ.
        for label, expected, says in (("another digest", hashlib.sha256(b"x").hexdigest(), "the rootfs job built"),
                                      ("none", "", NO_DIGEST), ("upper case", digest.upper(), NO_DIGEST),
                                      ("one short", digest[:-1], NO_DIGEST),
                                      ("with a newline", digest + "\n", NO_DIGEST)):
            with self.subTest(expected=label):
                code, log, _ = self._run(self.check_rootfs, EXPECTED_SHA256=expected)
                self.assertNotEqual(code, 0, log)
                self.assertIn("::error::", log)
                self.assertIn(says, log)
        with self.subTest("a sidecar naming other bytes"):
            self._sidecar(hashlib.sha256(b"x").hexdigest())
            self.assertNotEqual(self._run(self.check_rootfs, EXPECTED_SHA256=digest)[0], 0)
        with self.subTest("no tarball"):
            self._sidecar(digest)
            (self.work / ROOTFS).unlink()
            self.assertNotEqual(self._run(self.check_rootfs, EXPECTED_SHA256=digest)[0], 0)
        with self.subTest("no variable"):
            self.assertNotEqual(self._run(self.check_rootfs)[0], 0)

    def test_the_installer_is_recorded_from_its_own_bytes(self):
        digest = self._file(EXE, os.urandom(4096))
        code, log, out = self._run(self.record_exe)
        self.assertEqual((code, out), (0, f"sha256={digest}\n"), log)
        (self.work / EXE).unlink()
        code, _, out = self._run(self.record_exe)
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")

    def test_nothing_is_attached_without_the_digest_the_build_recorded(self):
        digest = self._file(EXE, os.urandom(4096))
        rootfs = hashlib.sha256(b"rootfs").hexdigest()
        code, log, _ = self._run(self.check_exe, EXPECTED_SHA256=digest, ROOTFS_SHA256=rootfs)
        self.assertEqual(code, 0, log)
        self.assertIn(digest, log)
        for label, expected, says in (("another digest", hashlib.sha256(b"x").hexdigest(), "the build built"),
                                      ("none", "", NO_DIGEST), ("upper case", digest.upper(), NO_DIGEST),
                                      ("one short", digest[:-1], NO_DIGEST),
                                      ("two digests", f"{digest} {digest}", NO_DIGEST)):
            with self.subTest(expected=label):
                code, log, _ = self._run(self.check_exe, EXPECTED_SHA256=expected, ROOTFS_SHA256=rootfs)
                self.assertNotEqual(code, 0, log)
                self.assertIn("::error::", log)
                self.assertIn(says, log)
        with self.subTest("no installer"):
            (self.work / EXE).unlink()
            self.assertNotEqual(self._run(self.check_exe, EXPECTED_SHA256=digest, ROOTFS_SHA256=rootfs)[0], 0)

    def test_a_digest_shipped_inside_the_artifact_is_never_believed(self):
        # Whoever replaces an artifact can ship bytes of their own and a `.sha256` naming the digest the
        # build logged (RVB-1); only the bytes themselves count.
        built = os.urandom(4096)
        digest = hashlib.sha256(built).hexdigest()
        for label, check, rel in (("rootfs", self.check_rootfs, ROOTFS), ("installer", self.check_exe, EXE)):
            with self.subTest(hop=label):
                self._file(rel, built[::-1])
                (self.work / (rel + ".sha256")).write_text(f"{digest}  {Path(rel).name}\n", encoding="utf-8")
                code, log, _ = self._run(check, EXPECTED_SHA256=digest, ROOTFS_SHA256=digest)
                self.assertNotEqual(code, 0, log)
                self.assertIn("::error::", log)

    def test_a_byte_changed_between_the_jobs_stops_the_hand_off(self):
        # Each hop end to end: the producer's record step writes the output the consumer's check reads.
        for label, record, check, rel in (("rootfs", self.record_rootfs, self.check_rootfs, ROOTFS),
                                          ("installer", self.record_exe, self.check_exe, EXE)):
            with self.subTest(hop=label):
                data = bytearray(os.urandom(8192))
                digest = self._file(rel, bytes(data))
                self._sidecar(digest)
                code, log, out = self._run(record)
                self.assertEqual(code, 0, log)
                handed = dict(line.split("=", 1) for line in out.splitlines())["sha256"]
                env = {"EXPECTED_SHA256": handed, "ROOTFS_SHA256": digest}
                self.assertEqual(self._run(check, **env)[0], 0)
                data[4321] ^= 0x01
                (self.work / rel).write_bytes(bytes(data))
                self.assertNotEqual(self._run(check, **env)[0], 0, "a changed byte must stop it")


def _pin(step: dict) -> str:
    """The step's parsed content, its ``uses`` reduced to the action's name: the commit an action is pinned to is
    held by agreement with the other workflows instead, so an action bump made everywhere re-pins nothing
    (RV2C-3)."""
    if "uses" in step:
        step = dict(step, uses=str(step["uses"]).split("@", 1)[0])
    return hashlib.sha256(json.dumps(step, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


class TheWorkflowsAreHeldWhole(unittest.TestCase):
    """Every key of both files is the one expected, the hand-off steps are verbatim and every other step is
    pinned: an edit to the build or to `publish` fails here until it is made twice, on purpose (the tripwire
    the canary's copies were before the split)."""

    @classmethod
    def setUpClass(cls):
        cls.docs = {BUILD: _load(BUILD), RELEASE: _load(RELEASE)}

    def test_each_file_and_job_has_exactly_its_keys(self):
        for name, keys in TOP_KEYS.items():
            with self.subTest(workflow=name):
                self.assertEqual(set(self.docs[name]), keys)
        for (name, job_id), keys in JOB_KEYS.items():
            with self.subTest(job=f"{name}::{job_id}"):
                self.assertEqual(set(self.docs[name]["jobs"][job_id]), keys)

    def test_the_hand_off_steps_are_verbatim(self):
        for name, job_id, expected in HANDOFF_STEPS:
            with self.subTest(step=expected["name"]):
                self.assertEqual(_step(self.docs[name]["jobs"][job_id], expected["name"]), expected)

    def test_every_other_step_is_pinned(self):
        handoff = {(name, job_id, step["name"]) for name, job_id, step in HANDOFF_STEPS}
        jobs = [(BUILD, "build-rootfs"), (BUILD, "build-installer"), (RELEASE, "publish")]
        found = {(name, job_id, _key(step)): _pin(step) for name, job_id in jobs
                 for step in self.docs[name]["jobs"][job_id]["steps"] if (name, job_id, _key(step)) not in handoff}
        changed = {key: value for key, value in found.items() if STEP_PINS.get(key) != value}
        self.assertEqual(changed, {}, "a step changed: if on purpose, re-pin it in STEP_PINS with this value")
        self.assertEqual(set(found), set(STEP_PINS), "a pinned step is gone")

    def test_an_action_bump_across_the_workflows_needs_no_re_pin(self):
        """RV2C-3: a step is pinned with its action's NAME; the commit an action is pinned to is held by agreement
        with every other workflow (`test_every_action_is_pinned_to_the_commit_the_other_workflows_pin`), so a
        repository-wide bump (Dependabot's shape) keeps this pin green."""
        jobs = [(BUILD, "build-rootfs"), (BUILD, "build-installer"), (RELEASE, "publish")]
        handoff = {(name, job_id, step["name"]) for name, job_id, step in HANDOFF_STEPS}
        bumped = 0
        for name, job_id in jobs:
            for step in copy.deepcopy(self.docs[name]["jobs"][job_id]["steps"]):
                key = (name, job_id, _key(step))
                if key in handoff or "uses" not in step:
                    continue
                step["uses"] = step["uses"].split("@", 1)[0] + "@" + "f" * 40
                bumped += 1
                with self.subTest(step=key):
                    self.assertEqual(_pin(step), STEP_PINS[key])
        self.assertGreaterEqual(bumped, 7)

    def test_every_action_is_pinned_to_the_commit_the_other_workflows_pin(self):
        others = {}
        for path in sorted(WF.glob("*.yml")):
            if path.name in (BUILD, RELEASE):
                continue
            for action, ref in re.findall(r"uses: ([\w.-]+/[\w.-]+)@([0-9a-f]{40}  # v[\w.]+)",
                                          path.read_text(encoding="utf-8")):
                others.setdefault(action, set()).add(ref)
        found = [m for name in (BUILD, RELEASE)
                 for m in re.findall(r"uses: ([\w.-]+/[\w.-]+)@(\S+)(.*)", (WF / name).read_text(encoding="utf-8"))]
        self.assertGreaterEqual(len(found), 8)
        for action, ref, comment in found:
            with self.subTest(action=action):
                self.assertIn(action, others, "an action no other workflow pins")
                self.assertEqual(len(others[action]), 1, "the repository pins it to one commit")
                self.assertEqual(f"{ref}{comment}", next(iter(others[action])))

    def test_a_planted_edit_trips_it(self):
        build = copy.deepcopy(self.docs[BUILD])
        _step(build["jobs"]["build-installer"], "Install Inno Setup")["run"] += "echo extra\n"
        step = _step(build["jobs"]["build-installer"], "Install Inno Setup")
        self.assertNotEqual(_pin(step), STEP_PINS[(BUILD, "build-installer", "Install Inno Setup")])
        # A YAML comment is not in the parsed step, so rewording one re-pins nothing (a comment inside a
        # `run` script is part of the script, and does).
        emit = "Emit docker/versions.env for the installer payload"
        text = (WF / BUILD).read_text(encoding="utf-8")
        self.assertEqual(text.count("        # Pins the IMAGE_TAG that"), 1)
        text = text.replace("        # Pins the IMAGE_TAG that", "        # It pins the IMAGE_TAG that")
        step = _step(yaml.safe_load(text)["jobs"]["build-installer"], emit)
        self.assertEqual(_pin(step), STEP_PINS[(BUILD, "build-installer", emit)])


class TheBuildKeepsItsInvariants(unittest.TestCase):
    """What a re-pin must keep (RVB-2): the Inno Setup and Python pins, the 100 MB floors and the
    versions.env every installed PC pulls its images by."""

    @classmethod
    def setUpClass(cls):
        cls.job = _load(BUILD)["jobs"]["build-installer"]

    def test_inno_setup_6_7_0_wins_over_the_image(self):
        self.assertIn("choco install innosetup --version=6.7.0 -y --no-progress --allow-downgrade --force\n",
                      _step(self.job, "Install Inno Setup")["run"])

    def test_python_3_11(self):
        self.assertEqual(_step(self.job, "Set up Python 3.11")["with"], {"python-version": "3.11"})

    def test_both_size_floors_are_100_mb(self):
        for name in ("Verify rootfs artifact", "Build installer"):
            with self.subTest(step=name):
                self.assertEqual(re.findall(r"\$size -lt (\d+)\)", _step(self.job, name)["run"]), ["100000000"])

    @unittest.skipUnless(shutil.which("bash"), "bash is not installed")
    def test_versions_env_pins_the_release_and_both_registries(self):
        emit = _step(self.job, "Emit docker/versions.env for the installer payload")["run"]
        for label, input_tag, ref, tag in (("release.yml's call on a tag", "", "refs/tags/v2.41.13", "2.41.13"),
                                           ("a dispatch with a version", "v2.41.13", "refs/heads/release/2.41",
                                            "2.41.13"),
                                           ("the canary, no version", "", "refs/heads/main", "latest")):
            with self.subTest(label):
                with tempfile.TemporaryDirectory() as tmp:
                    work = Path(tmp) / "workspace"
                    work.mkdir()
                    code, log, _ = run_step(emit, Path(tmp), work, INPUT_TAG=input_tag, GITHUB_REF=ref)
                    self.assertEqual(code, 0, log)
                    lines = (work / "robotis_ai_setup" / "docker" / "versions.env").read_text(encoding="utf-8")
                    self.assertEqual([line for line in lines.splitlines() if not line.startswith("#")],
                                     [f"IMAGE_TAG={tag}", "REGISTRY=ghcr.io/svendanilborodun",
                                      "REGISTRY_FALLBACK=nettername"])


class TheCallGraph(unittest.TestCase):
    def test_who_calls_the_build_and_the_release_workflow(self):
        graph = calls()
        self.assertEqual(graph.get(BUILD), {(RELEASE, "build"), (CANARY, "installer-build")})
        self.assertEqual(graph.get(RELEASE), {("release.yml", "installer")})

    def test_no_workflow_but_the_build_builds_a_product(self):
        self.assertEqual(build_commands(), {
            (BUILD, "build-rootfs", "Build rootfs tarball via Docker"): ["bash build_rootfs.sh"],
            (BUILD, "build-installer", "Build GUI with PyInstaller"): ["pyinstaller build.spec"],
            (BUILD, "build-installer", "Install Inno Setup"): ["choco install innosetup"],
            (BUILD, "build-installer", "Build installer"): ["$env:iscc"],
        }, "a copy of the build")

    def test_a_copy_in_either_suffix_is_found(self):
        # GitHub runs .yml and .yaml alike (RVB-3).
        copy_job = ("jobs:\n  installer:\n    runs-on: windows-2025\n    steps:\n      - name: Build\n"
                    "        run: pyinstaller build.spec --clean\n")
        for suffix in (".yml", ".yaml"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / f"installer-copy{suffix}").write_text(copy_job, encoding="utf-8")
                self.assertEqual(build_commands(Path(tmp)),
                                 {(f"installer-copy{suffix}", "installer", "Build"): ["pyinstaller build.spec"]})

    def test_every_caller_grants_what_its_callee_asks_for(self):
        self.assertEqual(caller_problems(), [])

    def test_a_read_only_caller_of_the_writer_is_refused(self):
        # The reason the canary copied W5 before the split: release-installer.yml asks for contents: write.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (BUILD, RELEASE, CANARY, "native-proof.yml"):
                shutil.copy(WF / name, root / name)
            canary = yaml.safe_load((root / CANARY).read_text(encoding="utf-8"))
            self.assertEqual(caller_problems(root), [])
            canary["jobs"]["installer-build"]["uses"] = f"./.github/workflows/{RELEASE}"
            (root / CANARY).write_text(yaml.safe_dump(canary), encoding="utf-8")
            self.assertEqual(caller_problems(root),
                             [f"{CANARY}::installer-build grants contents: 1, {RELEASE} asks for 2"])
            release = yaml.safe_load((root / RELEASE).read_text(encoding="utf-8"))
            broad = copy.deepcopy(release)
            broad["jobs"]["build"]["permissions"] = {}
            (root / RELEASE).write_text(yaml.safe_dump(broad), encoding="utf-8")
            self.assertIn(f"{RELEASE}::build grants contents: 0, {BUILD} asks for 1", caller_problems(root))
            build = yaml.safe_load((WF / BUILD).read_text(encoding="utf-8"))
            build["jobs"]["build-installer"]["permissions"] = {"contents": "write"}
            (root / BUILD).write_text(yaml.safe_dump(build), encoding="utf-8")
            (root / RELEASE).write_text(yaml.safe_dump(release), encoding="utf-8")
            self.assertIn(f"{RELEASE}::build grants contents: 1, {BUILD} asks for 2", caller_problems(root))
            for form in ("write-all", "read-all"):
                with self.subTest(form=form):
                    build["permissions"] = form
                    (root / BUILD).write_text(yaml.safe_dump(build), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        caller_problems(root)


if __name__ == "__main__":
    unittest.main()
