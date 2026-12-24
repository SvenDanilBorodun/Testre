"""CI supply-chain pins and the public release channel (2026-11-05).

Pinned here, across every workflow:

* **Railway CLI.** Installed only by the pinned, SHA-256-checked release-binary
  step, all copies identical; never ``npm install -g @railway/cli``.
  ``RAILWAY_TOKEN`` lives on the steps that run ``railway``, never at workflow
  or job level, so no install step runs with the token in scope (security
  review 2026-10-25, P0-2).
* **Supabase CLI.** ``supabase/setup-cli`` gets one exact version everywhere,
  never ``latest``, and Dependabot never proposes its next major (owner
  decision Q2, review CI-R3: v3 installs the CLI from npm with floating
  dependencies in the job that holds the production database credentials);
  that ignore names the major only, so a security update still arrives.
* **PyInstaller.** The installer build pins it exactly (in
  gui/requirements-build.txt, installed only through the hash-locked
  gui/requirements.lock since E1, 2026-11-11).
* **Release channel.** Both asset uploads (the installer and the Pi tarball)
  and W6's ``GIT_REPO`` (publish-gui-version.yml, run by hand since launch
  item E6) resolve the target repository from ``vars.RELEASES_REPO`` with this
  repository as the fallback, so the downloads can leave this repository
  before it goes private (docs/deploy/PRIVATE-REPOSITORY.md).
* **The cloud API stack and Dependabot (2026-11-09).** Dependabot proposes
  patch releases and security fixes for the internet-facing cloud API's
  libraries: their ``ignore`` entries name only minor updates, never a bare
  name (which would block security updates too). ci.yml installs the same
  versions by hand, and must install exactly what requirements.txt ships, so a
  Dependabot patch PR is red until ci.yml's pins move with it.
* **Dependabot serves both products (spec C, C4-00; owner R15).** Dependabot
  reads its file from the default branch only, so main's file holds both: the
  WSL product's directories target ``release/2.41`` and no entry that targets
  main names them; the split entries keep their ``ignore`` lists.
* **The real AprilTag detector (WP-18, 2026-11-20).** ``server-tests`` installs
  the server image's ``pupil-apriltags`` and runs the server tests with
  ``EDUBOTICS_REQUIRE_PUPIL=1``, so a lost detector fails its tests instead of
  skipping them.
* **The native tests' own job (2026-12-11).** ``native-tests`` pins every
  package it installs with ``==`` too, each at python-unit-tests' version, so the
  two halves of the deps-free suite run against one stack.
* **The native app's packages (spec C, C4-01).** ``native/packaging`` joins the
  cloud API's pip entry on main and shares its ignore list (Rule §5's LeRobot,
  PyTorch and numpy, the OpenCV wheels, PyAV and pyarrow move by hand); the
  proof workflow ``native-proof.yml`` installs only its hash locks
  (tests/test_python_hash_locks.py). Its directory carries a ``.python-version``
  naming python.pin's minor, because Dependabot otherwise resolves it with the
  newest CPython it carries, where the pinned torch has no wheel (2026-12-13).
"""

from __future__ import annotations

import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WF = REPO / ".github" / "workflows"

RAILWAY_STEP_NAME = "Install Railway CLI (pinned release binary, SHA-256 checked)"
DEPENDABOT = REPO / ".github" / "dependabot.yml"
API_REQUIREMENTS = REPO / "robotis_ai_setup" / "cloud_training_api" / "requirements.txt"
# The internet-facing cloud API's libraries (owner decision 2026-11-09: patch
# releases and security fixes, never a minor or major version update). aiohttp
# is in no manifest Dependabot reads today; its entry is there for when it is.
API_STACK = ("fastapi", "httpx", "uvicorn", "cryptography", "boto3", "botocore", "huggingface-hub", "aiohttp",
             # 2026-11-10: the API verifies access tokens locally (services/jwt_auth.py).
             "pyjwt")
# The ci.yml jobs that pip-install cloud API libraries by version.
API_CI_JOBS = ("python-unit-tests", "server-tests", "modal-import-validate")
_PIN = re.compile(r"(?<![\w.-])'?([A-Za-z][A-Za-z0-9_.-]*)(?:\[[^\]]*\])?==([0-9][0-9A-Za-z.+!-]*)")
RELEASES_REPO_EXPR = "${{ vars.RELEASES_REPO || github.repository }}"
RELEASES_TOKEN_EXPR = "${{ vars.RELEASES_REPO && secrets.RELEASES_REPO_TOKEN || secrets.GITHUB_TOKEN }}"
SOFTPROPS = "softprops/action-gh-release@"


# A step that RUNS the Railway CLI: `railway <subcommand>` in command position,
# or the teacher-web script executed with bash. A step that only names
# railway-deploy.sh (shellcheck's file list) does not count.
_RAILWAY_CALL = re.compile(r"(^|[\s;&|(])railway\s+[a-z]", re.M)
_RAILWAY_SCRIPT = re.compile(r"\bbash\s+\S*railway-deploy\.sh\b")


def _calls_railway(step: dict) -> bool:
    if step.get("name") == RAILWAY_STEP_NAME:
        return False
    run = step.get("run", "")
    return bool(_RAILWAY_CALL.search(run) or _RAILWAY_SCRIPT.search(run))


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _workflows():
    return sorted(WF.glob("*.yml"))


def _steps(doc: dict):
    for job_id, job in (doc.get("jobs") or {}).items():
        for step in job.get("steps") or []:
            yield job_id, job, step


def _norm(name: str) -> str:
    """PEP 503: huggingface_hub and huggingface-hub are one project."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirement_pins(path: Path) -> dict[str, str]:
    pins = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        match = _PIN.fullmatch(line)
        if match:
            pins[_norm(match[1])] = match[2]
    return pins


def _ci_pins(job_id: str) -> dict[str, set[str]]:
    job = _load(WF / "ci.yml")["jobs"][job_id]
    runs = "\n".join(step.get("run", "") for step in job.get("steps") or [])
    pins: dict[str, set[str]] = {}
    for name, version in _PIN.findall(runs):
        pins.setdefault(_norm(name), set()).add(version)
    return pins


class RailwayCliPin(unittest.TestCase):
    def test_no_npm_install_of_the_cli_anywhere(self):
        for path in _workflows():
            with self.subTest(workflow=path.name):
                self.assertNotIn("@railway/cli", path.read_text(encoding="utf-8"))

    def test_every_job_that_runs_railway_installs_the_one_pinned_binary(self):
        install_steps = []
        for path in _workflows():
            doc = _load(path)
            for job_id, job in (doc.get("jobs") or {}).items():
                steps = job.get("steps") or []
                runs_railway = any(_calls_railway(s) for s in steps)
                installs = [s for s in steps if s.get("name") == RAILWAY_STEP_NAME]
                if runs_railway:
                    with self.subTest(job=f"{path.name}::{job_id}"):
                        self.assertEqual(len(installs), 1, "a job that runs railway installs it exactly once")
                        first_railway = next(i for i, s in enumerate(steps) if _calls_railway(s))
                        self.assertLess(steps.index(installs[0]), first_railway, "install before first use")
                install_steps.extend((path.name, job_id, s) for s in installs)
        self.assertGreaterEqual(len(install_steps), 4, "the four Railway jobs")
        canon = install_steps[0][2]
        for name, job_id, step in install_steps:
            with self.subTest(job=f"{name}::{job_id}"):
                self.assertEqual(step, canon, "every copy of the install step is identical")
        env = canon["env"]
        self.assertRegex(env["RAILWAY_CLI_VERSION"], r"^\d+\.\d+\.\d+$")
        self.assertRegex(env["RAILWAY_CLI_SHA256"], r"^[0-9a-f]{64}$")
        self.assertIn("sha256sum -c -", canon["run"])
        self.assertNotIn("RAILWAY_TOKEN", canon["run"])
        self.assertNotIn("RAILWAY_TOKEN", env)

    def test_the_token_is_never_workflow_or_job_scoped(self):
        for path in _workflows():
            doc = _load(path)
            with self.subTest(workflow=path.name):
                self.assertNotIn("RAILWAY_TOKEN", (doc.get("env") or {}))
                for job_id, job in (doc.get("jobs") or {}).items():
                    self.assertNotIn("RAILWAY_TOKEN", (job.get("env") or {}), job_id)

    def test_every_step_that_runs_railway_gets_the_token_itself(self):
        for path in _workflows():
            for job_id, _, step in _steps(_load(path)):
                if not _calls_railway(step):
                    continue
                with self.subTest(step=f"{path.name}::{job_id}::{step.get('name')}"):
                    self.assertEqual(
                        (step.get("env") or {}).get("RAILWAY_TOKEN"),
                        "${{ secrets.RAILWAY_TOKEN }}",
                    )


class SupabaseCliPin(unittest.TestCase):
    def test_one_exact_version_everywhere(self):
        versions = []
        for path in _workflows():
            for job_id, _, step in _steps(_load(path)):
                if str(step.get("uses", "")).startswith("supabase/setup-cli@"):
                    versions.append((path.name, job_id, str((step.get("with") or {}).get("version"))))
        self.assertTrue(versions, "supabase/setup-cli is used")
        for name, job_id, version in versions:
            with self.subTest(job=f"{name}::{job_id}"):
                self.assertRegex(version, r"^\d+\.\d+\.\d+$", "an exact version, never latest")
        self.assertEqual(len({v for _, _, v in versions}), 1, "the same version in every job")

    def test_dependabot_never_proposes_its_next_major(self):
        """Q2 (CI-R3): setup-cli v3 installs the CLI with `npm install supabase@…`
        (floating `jose`/`eciesjs` ranges) in the jobs that hold the production
        access token and database password. The ignore names the major ONLY: an
        `update-types` ignore never blocks a security update, a bare name would."""
        (actions,) = _dependabot_entries("github-actions")
        self.assertNotIn("target-branch", actions)
        entries = [e for e in actions.get("ignore") or [] if e.get("dependency-name") == "supabase/setup-cli"]
        self.assertEqual(entries, [{"dependency-name": "supabase/setup-cli",
                                    "update-types": ["version-update:semver-major"]}])
        self.assertEqual(actions["groups"]["github-actions"]["patterns"], ["*"],
                         "every other action keeps its majors in the grouped PR")


class PyInstallerPin(unittest.TestCase):
    # E1 (2026-11-11): the build installs PyInstaller from gui/requirements.lock
    # (hash-checked, tests/test_python_hash_locks.py); its exact pins are
    # declared in gui/requirements-build.txt, the lock's input.
    def test_the_installer_build_pins_pyinstaller(self):
        pins = _requirement_pins(REPO / "robotis_ai_setup" / "gui" / "requirements-build.txt")
        self.assertRegex(pins.get("pyinstaller", ""), r"^\d+\.\d+\.\d+$")
        self.assertRegex(pins.get("pyinstaller-hooks-contrib", ""), r"^[\d.]+$")
        # P19b: the build is installer-build.yml, which release-installer.yml and the canary call.
        text = (WF / "installer-build.yml").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"pip install[^\n]*\bpyinstaller\b", "only through the lock")


def _dependabot_entries(ecosystem: str) -> list[dict]:
    return [u for u in _load(DEPENDABOT)["updates"] if u["package-ecosystem"] == ecosystem]


def _directories(entry: dict) -> list[str]:
    return list(entry.get("directories") or [entry["directory"]])


def _main_pip_entry() -> dict:
    """The pip entry that serves the cloud API on main (C4-00 split pip in two)."""
    (entry,) = [u for u in _dependabot_entries("pip")
                if "target-branch" not in u and "/robotis_ai_setup/cloud_training_api" in _directories(u)]
    return entry


class TheNativePackagesShareTheCloudApisEntry(unittest.TestCase):
    def test_native_packaging_is_proposed_on_main_with_the_lockstep_ignores(self):
        entry = _main_pip_entry()
        self.assertEqual(_directories(entry), ["/robotis_ai_setup/cloud_training_api", "/native/packaging"])
        bare = {_norm(e["dependency-name"]) for e in entry["ignore"] if set(e) == {"dependency-name"}}
        # Rule §5 and the locksteps the native locks keep: never a lone bump.
        self.assertTrue({"lerobot", "torch", "torchvision", "numpy", "opencv-python", "opencv-python-headless",
                         "av", "pyarrow"} <= bare, bare)

    def test_dependabot_resolves_the_native_inputs_with_the_pinned_python(self):
        """dependabot-core reads ``.python-version`` in an entry's directory (first line, comments
        dropped) and resolves with its own CPython of that minor; without the file it resolves with
        the newest it carries (3.15.2 on 2026-12-13), where torch 2.7.0 has no wheel, and the monthly
        pip job failed for both directories of this entry. A minor it does not carry falls back to the
        newest without a word, so the file names python.pin's minor exactly, alone on one line."""
        native = REPO / "native" / "packaging"
        self.assertIn("/native/packaging", _directories(_main_pip_entry()))
        pin = json.loads((native / "python.pin").read_text(encoding="utf-8"))
        major_minor = ".".join(pin["version"].split(".")[:2])
        self.assertRegex(major_minor, r"\A3\.\d+\Z")
        self.assertEqual((native / ".python-version").read_bytes(), (major_minor + "\n").encode("ascii"))


class CloudApiPinsFollowRequirements(unittest.TestCase):
    def test_the_api_stack_gets_patch_and_security_updates(self):
        pip = _main_pip_entry()
        entries: dict[str, list[dict]] = {}
        for entry in pip.get("ignore") or []:
            entries.setdefault(_norm(entry["dependency-name"]), []).append(entry)
        self.assertIn({"dependency-name": "*", "update-types": ["version-update:semver-major"]}, pip["ignore"])
        for name in API_STACK:
            with self.subTest(dependency=name):
                self.assertTrue(entries.get(name), "listed, so a minor update is never proposed")
                for entry in entries[name]:
                    # A bare name (or a `versions` range) also blocks security updates.
                    self.assertEqual(set(entry), {"dependency-name", "update-types"})
                    self.assertEqual(entry["update-types"], ["version-update:semver-minor"])

    def test_ci_installs_exactly_the_api_versions_dependabot_may_move(self):
        shipped = _requirement_pins(API_REQUIREMENTS)
        moved = [n for n in API_STACK if n in shipped]
        self.assertGreaterEqual(len(moved), 8, "requirements.txt pins the stack with ==")
        jobs = {job_id: _ci_pins(job_id) for job_id in API_CI_JOBS}
        for name in moved:
            with self.subTest(dependency=name):
                for job_id in ("python-unit-tests", "server-tests"):
                    self.assertIn(name, jobs[job_id], "the test suites run against the shipped version")
                for job_id, pins in jobs.items():
                    if name in pins:
                        self.assertEqual(pins[name], {shipped[name]},
                                         f"ci.yml::{job_id} installs what requirements.txt ships")


SERVER_DOCKERFILE = REPO / "robotis_ai_setup" / "docker" / "physical_ai_server" / "Dockerfile"
# ci.yml::server-tests pins its server-side test deps to the server image's
# versions (2026-11-10: unpinned, numpy and opencv had floated to 2.5.4 and
# 5.0.0.93). CI package -> the server Dockerfile's package of the same release.
SERVER_LOCKSTEP = {"numpy": "numpy", "opencv-contrib-python-headless": "opencv-contrib-python"}


def _python_tests_installs(job_id: str) -> list[list[str]]:
    """The package arguments of every `pip install` in ci.yml::<job_id>."""
    job = _load(WF / "ci.yml")["jobs"][job_id]
    runs = "\n".join(step.get("run", "") for step in job.get("steps") or [])
    installs = []
    for line in runs.replace("\\\n", " ").splitlines():
        line = line.split("#", 1)[0].strip()
        if re.search(r"\bpip install\b", line):
            args = shlex.split(line.split("pip install", 1)[1])
            installs.append([a for a in args if not a.startswith("-")])
    return installs


class PythonTestsPinsEveryPackage(unittest.TestCase):
    def test_every_package_the_jobs_install_is_pinned_exactly(self):
        for job_id in ("python-unit-tests", "server-tests"):
            installs = _python_tests_installs(job_id)
            self.assertGreaterEqual(len(installs), 2, "pip itself, then the test stack")
            packages = [a for args in installs for a in args]
            pinned = {_norm(m[1]) for m in map(_PIN.fullmatch, packages) if m}
            self.assertTrue({"pip", "pytest", "pyyaml", "numpy", "opencv-contrib-python-headless"} <= pinned, pinned)
            for arg in packages:
                with self.subTest(job=job_id, package=arg):
                    self.assertIsNotNone(_PIN.fullmatch(arg), "an exact name==version, never a bare name or a range")

    def test_the_server_side_test_deps_equal_the_server_image(self):
        server = {}
        for name, version in _PIN.findall(SERVER_DOCKERFILE.read_text(encoding="utf-8")):
            server.setdefault(_norm(name), set()).add(version)
        for job_id in ("python-unit-tests", "server-tests"):
            ci = _ci_pins(job_id)
            for ci_name, image_name in SERVER_LOCKSTEP.items():
                with self.subTest(job=job_id, package=ci_name):
                    self.assertEqual(len(server.get(image_name, set())), 1, f"the image pins {image_name} once")
                    self.assertEqual(ci.get(ci_name), server[image_name])

    def test_the_native_job_pins_every_package_at_python_unit_tests_version(self):
        """native-tests runs the other half of the deps-free suite (2026-12-11):
        the same rule, and the same versions, so neither half floats away."""
        installs = _python_tests_installs("native-tests")
        self.assertGreaterEqual(len(installs), 2, "pip itself, then the test stack")
        packages = [a for args in installs for a in args]
        for arg in packages:
            with self.subTest(package=arg):
                self.assertIsNotNone(_PIN.fullmatch(arg), "an exact name==version, never a bare name or a range")
        native, python = _ci_pins("native-tests"), _ci_pins("python-unit-tests")
        # pyyaml: the CI-shape tests; numpy: the rail fixture's producers; cryptography:
        # the firmware signing test; av + pyarrow: the spike probes.
        self.assertEqual(set(native), {"pip", "pyyaml", "numpy", "cryptography", "av", "pyarrow"})
        for name, versions in native.items():
            with self.subTest(package=name):
                self.assertEqual(versions, python.get(name), "python-unit-tests' version")

    def test_dependabot_never_moves_the_lockstep_pins_alone(self):
        entries = _dependabot_entries("pip")
        self.assertGreaterEqual(len(entries), 1)
        for pip in entries:
            bare = {_norm(e["dependency-name"]) for e in pip.get("ignore") or [] if set(e) == {"dependency-name"}}
            for name in (*SERVER_LOCKSTEP, "pyarrow", "av"):
                with self.subTest(target=pip.get("target-branch", "main"), dependency=name):
                    # a bare "*" (D9's frozen entry) ignores every dependency, these included
                    self.assertTrue(name in bare or "*" in bare, bare)


# Spec C, C4-00 (owner R15): Dependabot reads its file from the default branch
# only, so main's file serves both products. (ecosystem, directory) -> the
# branches it targets. The WSL product's directories target release/2.41; the
# npm and Docker manager directory is shared with the teacher web (owner D8,
# review CI-5), so it targets both; the frozen GUI and Pi folders keep a main
# entry that proposes nothing (owner D9, review CI-6) until spec C's C7-06
# deletes them.
RELEASE_BRANCH = "release/2.41"
MANAGER = "/physical_ai_tools/physical_ai_manager"
DEPENDABOT_TARGETS = {
    ("github-actions", "/"): {"main"},
    ("npm", MANAGER): {"main", RELEASE_BRANCH},
    ("pip", "/robotis_ai_setup/cloud_training_api"): {"main"},
    # The native app's package inputs (spec C, C4-01; owner R15): main only, the cloud API's entry.
    ("pip", "/native/packaging"): {"main"},
    ("pip", "/robotis_ai_setup/gui"): {"main", RELEASE_BRANCH},
    ("pip", "/robotis_ai_setup/pi_agent"): {"main", RELEASE_BRANCH},
    ("docker", "/robotis_ai_setup/cloud_training_api"): {"main"},
    ("docker", "/robotis_ai_setup/runpod_training"): {"main"},
    ("docker", MANAGER): {"main", RELEASE_BRANCH},
    ("docker", "/physical_ai_tools/physical_ai_server"): {RELEASE_BRANCH},
    ("docker", "/robotis_ai_setup/docker/code_runner"): {RELEASE_BRANCH},
    ("docker", "/robotis_ai_setup/docker/open_manipulator"): {RELEASE_BRANCH},
    ("docker", "/robotis_ai_setup/docker/physical_ai_server"): {RELEASE_BRANCH},
    ("docker", "/robotis_ai_setup/wsl_rootfs"): {RELEASE_BRANCH},
}
WSL_ONLY = {key for key, branches in DEPENDABOT_TARGETS.items() if branches == {RELEASE_BRANCH}}
# Frozen on main until C7-06 (D9): a main entry that opens no pull request.
FROZEN_ON_MAIN = {("pip", "/robotis_ai_setup/gui"), ("pip", "/robotis_ai_setup/pi_agent")}
# The manager's Dockerfiles: only the teacher web's still builds from main (D8).
MANAGER_DOCKERFILES = {"Dockerfile": "student", "Dockerfile.opi": "pi", "Dockerfile.web": "teacher web"}
# GitHub's documented rule for a `groups` IDENTIFIER (dependabot options reference).
GROUP_NAME_RE = r"^[A-Za-z](?:[A-Za-z|_-]*[A-Za-z])?$"


class DependabotServesBothProducts(unittest.TestCase):
    def test_every_directory_targets_exactly_its_branches(self):
        found: dict[tuple[str, str], set[str]] = {}
        for entry in _load(DEPENDABOT)["updates"]:
            branch = entry.get("target-branch", "main")
            self.assertIn(branch, ("main", RELEASE_BRANCH), entry)
            for directory in _directories(entry):
                key = (entry["package-ecosystem"], directory)
                self.assertNotIn(branch, found.get(key, set()), f"{key} twice for {branch}")
                found.setdefault(key, set()).add(branch)
        self.assertEqual(found, DEPENDABOT_TARGETS)

    def test_the_wsl_directories_target_release_2_41_and_main_never_names_them(self):
        self.assertEqual(len(WSL_ONLY), 5)
        for entry in _load(DEPENDABOT)["updates"]:
            names = {(entry["package-ecosystem"], d) for d in _directories(entry)}
            with self.subTest(entry=sorted(names)):
                if names & WSL_ONLY:
                    self.assertEqual(entry.get("target-branch"), RELEASE_BRANCH)
                if "target-branch" not in entry:
                    self.assertFalse(names & WSL_ONLY, "an entry that targets main names a WSL directory")
                if "target-branch" not in entry and names & FROZEN_ON_MAIN:
                    self.assertEqual(names, names & FROZEN_ON_MAIN, "a frozen folder's main entry names only them")

    def test_the_frozen_python_folders_get_no_pull_request_on_main(self):
        """D9 (CI-6): limit 0 stops version updates; it is documented as version-
        updates-only (security updates have their own fixed limit of 10). The
        bare „*" ignore is the option GitHub also applies to security updates on
        the default branch, so a main security pull request on these frozen
        files is not expected either; their Dependabot ALERTS still show
        (docs/KNOWN-ISSUES.md: the fix goes into release/2.41 by hand)."""
        mains = [u for u in _load(DEPENDABOT)["updates"] if "target-branch" not in u
                 and {(u["package-ecosystem"], d) for d in _directories(u)} & FROZEN_ON_MAIN]
        self.assertEqual(len(mains), 1)
        (entry,) = mains
        self.assertEqual({(entry["package-ecosystem"], d) for d in _directories(entry)}, FROZEN_ON_MAIN)
        self.assertEqual(entry.get("open-pull-requests-limit"), 0)
        self.assertEqual(entry.get("ignore"), [{"dependency-name": "*"}], "every dependency, every version")
        self.assertNotIn("groups", entry)

    def test_main_scans_only_the_teacher_webs_dockerfile(self):
        """D8 (CI-5): the teacher web's base images get proposals on main; the
        student and Pi Dockerfiles in the same folder are frozen copies there
        (they ship from release/2.41), so main's entry excludes them by path.
        A new Dockerfile in the folder fails here until it is decided."""
        on_disk = {p.name for p in (REPO / MANAGER.lstrip("/")).iterdir() if "dockerfile" in p.name.lower()}
        self.assertEqual(on_disk, set(MANAGER_DOCKERFILES))
        (main,) = [u for u in _dependabot_entries("docker") if "target-branch" not in u
                   and MANAGER in _directories(u)]
        self.assertEqual(_directories(main), [MANAGER], "exclude-paths is relative to each directory: one only")
        excluded = set(main.get("exclude-paths") or [])
        self.assertEqual(excluded, {n for n, use in MANAGER_DOCKERFILES.items() if use != "teacher web"})
        (release,) = [u for u in _dependabot_entries("docker") if u.get("target-branch") == RELEASE_BRANCH]
        self.assertIn(MANAGER, _directories(release))
        self.assertNotIn("exclude-paths", release, "the branch builds the student and the Pi images")

    def test_every_group_name_follows_githubs_identifier_rule(self):
        """GitHub's options reference, `groups`: the IDENTIFIER „must start and end
        with a letter, and can contain letters, pipes |, underscores _, or hyphens -"
        (verification round R1, CI-4: a name with a digit risks the whole file)."""
        names = [name for entry in _load(DEPENDABOT)["updates"] for name in entry.get("groups") or {}]
        self.assertGreaterEqual(len(names), 7)
        for name in names:
            with self.subTest(group=name):
                self.assertRegex(name, GROUP_NAME_RE)
        self.assertEqual(len(names), len(set(names)), "every group name once")

    def test_the_split_entries_keep_their_ignore_lists(self):
        """Every entry that proposes something (all but D9's frozen one) shares its
        ecosystem's ignore list, schedule, cooldown and limit, on both branches."""
        counts = {"npm": 2, "pip": 2, "docker": 3}
        for ecosystem, count in counts.items():
            entries = [u for u in _dependabot_entries(ecosystem)
                       if "target-branch" in u or not {(ecosystem, d) for d in _directories(u)} <= FROZEN_ON_MAIN]
            with self.subTest(ecosystem=ecosystem):
                self.assertEqual(len(entries), count)
                self.assertEqual(sum(u.get("target-branch") == RELEASE_BRANCH for u in entries), 1)
                first = entries[0]
                self.assertTrue(first.get("ignore"))
                for other in entries[1:]:
                    self.assertEqual(other.get("ignore"), first.get("ignore"))
                    for key in ("schedule", "cooldown", "open-pull-requests-limit"):
                        self.assertEqual(other.get(key), first.get(key), key)


PUPIL_REQUIRED = REPO / "physical_ai_tools" / "physical_ai_server" / "test" / "pupil_required.py"
# The step that runs the server suite (pytest over physical_ai_server/test/).
_SERVER_TESTS_RUN = re.compile(r"cd physical_ai_tools/physical_ai_server\s*\n\s*(?:[A-Z_]+=\S+ )*python -m pytest test/")


def _require_env_name() -> str:
    """``pupil_required.REQUIRE_ENV``, read from the gate's own source."""
    for node in ast.parse(PUPIL_REQUIRED.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == ["REQUIRE_ENV"]:
            return ast.literal_eval(node.value)
    raise AssertionError("pupil_required.py assigns no REQUIRE_ENV")


class ServerTestsRunTheRealDetector(unittest.TestCase):
    """WP-18: the server suite's real-detector tests (``pupil_required.require_pupil``)
    run in CI. Without the module they skip; ``EDUBOTICS_REQUIRE_PUPIL=1`` turns
    that skip into a failure (the ``EDUBOTICS_REQUIRE_JAVAC`` rule)."""

    def test_the_job_installs_the_server_images_detector(self):
        dockerfile = SERVER_DOCKERFILE.read_text(encoding="utf-8")
        image = {v for n, v in _PIN.findall(dockerfile) if _norm(n) == "pupil-apriltags"}
        self.assertEqual(len(image), 1, "the image pins pupil-apriltags once")
        self.assertEqual(_ci_pins("server-tests").get("pupil-apriltags"), image)
        # 1.0.4 has no wheel for Python 3.12: pip builds the sdist, whose CMakeLists asks
        # for CMake 3.1, which the CMake 4 of the isolated build refuses without the
        # image's policy floor.
        policy = re.findall(r"^ENV CMAKE_POLICY_VERSION_MINIMUM=(\S+)$", dockerfile, re.M)
        self.assertEqual(len(policy), 1, "the image sets the CMake policy floor once")
        job = _load(WF / "ci.yml")["jobs"]["server-tests"]
        runs = "\n".join(step.get("run", "") for step in job.get("steps") or [])
        lines = [line.split("#", 1)[0].strip() for line in runs.replace("\\\n", " ").splitlines()]
        installs = [line for line in lines if re.search(r"\bpip install\b", line) and "pupil-apriltags==" in line]
        self.assertEqual(len(installs), 1, "one install of the detector")
        self.assertRegex(installs[0], rf"^CMAKE_POLICY_VERSION_MINIMUM={re.escape(policy[0])} python -m pip install ")

    def test_the_server_tests_fail_on_a_lost_detector(self):
        name = _require_env_name()
        self.assertEqual(name, "EDUBOTICS_REQUIRE_PUPIL")
        job = _load(WF / "ci.yml")["jobs"]["server-tests"]
        steps = [s for s in job.get("steps") or [] if _SERVER_TESTS_RUN.search(s.get("run", ""))]
        self.assertEqual(len(steps), 1, "one step runs the server tests")
        env = {**(job.get("env") or {}), **(steps[0].get("env") or {})}
        self.assertEqual(str(env.get(name)), "1", "the gate fails only on exactly 1")


class TheGuardBudgetIsMeasuredAlone(unittest.TestCase):
    """The tower guard's two budgets of process time are measured on an otherwise
    idle runner: the parallel server run (D92) leaves them out and a serial run of
    exactly each test follows in the same step. D72's runtime budget (p99 <= 75 ms
    per leg, D98) failed under ``-n auto`` at p99 61.5 ms with the guard unchanged
    (d212c6ff); the wiring's 1.5 s per 120 s take at 1.54 s (release/2.41, run
    48978299539). The id of the wiring test carries no parameter, so both arms go
    (``--deselect`` matches a node id prefix)."""

    BUDGETS = (
        "test/test_tower_guard.py::test_runtime_budget_here",
        "test/test_tower_guard.py::test_wiring_a_replay_is_one_polyline_with_the_rules_own_verdict_within_the_budget",
    )

    def _server_lines(self):
        job = _load(WF / "ci.yml")["jobs"]["server-tests"]
        steps = [s for s in job.get("steps") or [] if _SERVER_TESTS_RUN.search(s.get("run", ""))]
        self.assertEqual(len(steps), 1, "one step runs the server tests")
        return [line.strip() for line in steps[0]["run"].splitlines() if "pytest" in line]

    def test_the_parallel_run_leaves_the_budget_out(self):
        parallel = [line for line in self._server_lines() if " -n " in f" {line} "]
        self.assertEqual(len(parallel), 1, "one parallel server run")
        for budget in self.BUDGETS:
            with self.subTest(budget=budget):
                self.assertIn(f"--deselect {budget} ", f"{parallel[0]} ")

    def test_the_budget_runs_alone_after_it(self):
        lines = self._server_lines()
        start = next(i for i, l in enumerate(lines) if " -n " in f" {l} ")
        for budget in self.BUDGETS:
            with self.subTest(budget=budget):
                alone = [line for line in lines if line.split()[3:4] == [budget]]
                self.assertEqual(alone, [f"python -m pytest {budget} -q"], "exactly the budget test, serially")
                self.assertGreater(lines.index(alone[0]), start)


class ReleaseChannel(unittest.TestCase):
    def _uploads(self):
        found = []
        for path in (WF / "release-installer.yml", WF / "release.yml"):
            for job_id, job, step in _steps(_load(path)):
                if str(step.get("uses", "")).startswith(SOFTPROPS):
                    found.append((path.name, job_id, job, step))
        return found

    def test_both_uploads_use_the_channel_and_its_token(self):
        uploads = self._uploads()
        self.assertEqual(
            sorted((n, j) for n, j, _, _ in uploads),
            [("release-installer.yml", "publish"), ("release.yml", "pi-agent-tarball")],
            "exactly two uploads: the installer and the Pi tarball",
        )
        for name, job_id, _, step in uploads:
            with self.subTest(job=f"{name}::{job_id}"):
                w = step.get("with") or {}
                self.assertEqual(w.get("repository"), RELEASES_REPO_EXPR)
                self.assertEqual(w.get("token"), RELEASES_TOKEN_EXPR)

    def test_each_upload_is_preceded_by_the_channel_check(self):
        for name, job_id, job, step in self._uploads():
            steps = job["steps"]
            checks = [
                s for s in steps[: steps.index(step)]
                if (s.get("env") or {}).get("RELEASES_REPO") == "${{ vars.RELEASES_REPO }}"
            ]
            with self.subTest(job=f"{name}::{job_id}"):
                self.assertEqual(len(checks), 1)
                check = checks[0]
                self.assertEqual(check["env"].get("RELEASES_REPO_TOKEN"), "${{ secrets.RELEASES_REPO_TOKEN }}")
                self.assertEqual(check.get("if"), "startsWith(github.ref, 'refs/tags/v')")
                self.assertIn("exit 1", check["run"])

    def test_w6_advertises_the_same_repository(self):
        # W6 resolves the channel once, in the step that checks the release
        # there, and advertises exactly that checked value.
        job = _load(WF / "publish-gui-version.yml")["jobs"]["publish-gui-version"]
        envs = [(s.get("id"), s.get("env") or {}) for s in job["steps"]]
        repos = [(sid, e["GIT_REPO"]) for sid, e in envs if "GIT_REPO" in e]
        self.assertEqual(repos, [
            ("release", RELEASES_REPO_EXPR),
            (None, "${{ steps.release.outputs.git_repo }}"),
        ])

    def test_a_broken_channel_stops_the_release_before_w1(self):
        jobs = _load(WF / "release.yml")["jobs"]
        steps = [
            s for s in jobs["version-preflight"]["steps"]
            if (s.get("env") or {}).get("REPO_PRIVATE") == "${{ github.event.repository.private }}"
        ]
        self.assertEqual(len(steps), 1, "version-preflight checks the channel exactly once")
        step = steps[0]
        # Only for a release that uploads (owner decision D10b, review CI-13): a
        # tag push that builds the clients. A cloud-only release uploads nothing.
        self.assertEqual(step.get("if"),
                         "startsWith(github.ref, 'refs/tags/v') && steps.product.outputs.client_build == 'true'")
        self.assertEqual(step["env"].get("RELEASES_REPO"), "${{ vars.RELEASES_REPO }}")
        self.assertEqual(step["env"].get("RELEASES_REPO_TOKEN"), "${{ secrets.RELEASES_REPO_TOKEN }}")
        run = step["run"]
        # private repo + no channel refuses; fails CLOSED on an unknown visibility
        self.assertIn('if [ "${REPO_PRIVATE}" != "false" ]; then', run)
        # the token is proven live against the channel, which must be public
        self.assertIn("https://api.github.com/repos/${RELEASES_REPO}", run)
        self.assertIn('if [ "$private" != "false" ]; then', run)
        # and that it can WRITE there: a draft release created and deleted
        self.assertIn('"draft\\":true', run)
        self.assertIn('if [ "$code" != "201" ]; then', run)
        self.assertGreaterEqual(run.count("exit 1"), 5)
        # W1 (and so every deploy) waits for the preflight
        self.assertIn("version-preflight", jobs["supabase"]["needs"])


@unittest.skipUnless(shutil.which("bash"), "bash is not installed")
class ReleaseChannelScripts(unittest.TestCase):
    """The channel checks, executed under bash with a stand-in curl."""

    FAKE_CURL = r"""#!/usr/bin/env bash
out=""; method=GET
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift 2 ;; -X) method="$2"; shift 2 ;; *) shift ;; esac
done
case "$method" in
  POST)   [ -n "$out" ] && printf '{"id": 4242}' > "$out"; printf '%s' "${FAKE_POST_CODE:-201}" ;;
  DELETE) printf '%s' "${FAKE_DELETE_CODE:-204}" ;;
  *)      [ -n "$out" ] && printf '{"private": %s}' "${FAKE_PRIVATE:-false}" > "$out"; printf '%s' "${FAKE_CODE:-200}" ;;
esac
"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        curl = self.tmp / "curl"
        curl.write_text(self.FAKE_CURL, encoding="utf-8")
        curl.chmod(0o755)

    def _run(self, script, **env):
        full = {"PATH": f"{self.tmp}:{os.environ.get('PATH', '')}", "RELEASES_REPO": "", "RELEASES_REPO_TOKEN": "",
                "GITHUB_RUN_ID": "123"}
        full.update(env)
        r = subprocess.run(["bash", "-c", script], env=full, capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout + r.stderr

    def test_the_preflight(self):
        jobs = _load(WF / "release.yml")["jobs"]
        (step,) = [s for s in jobs["version-preflight"]["steps"] if "REPO_PRIVATE" in (s.get("env") or {})]
        script = step["run"]
        TOKEN = "SECRET-TOKEN-VALUE-7f3a"
        ok, bad = 0, 1
        cases = [
            ("public repo, no channel", ok, dict(REPO_PRIVATE="false")),
            ("private repo, no channel", bad, dict(REPO_PRIVATE="true")),
            ("unknown visibility, no channel", bad, dict(REPO_PRIVATE="")),
            ("malformed channel", bad, dict(REPO_PRIVATE="true", RELEASES_REPO="not a repo", RELEASES_REPO_TOKEN=TOKEN)),
            ("channel without token", bad, dict(REPO_PRIVATE="true", RELEASES_REPO="o/r")),
            ("expired token", bad, dict(REPO_PRIVATE="true", RELEASES_REPO="o/r", RELEASES_REPO_TOKEN=TOKEN, FAKE_CODE="401")),
            ("private channel", bad, dict(REPO_PRIVATE="true", RELEASES_REPO="o/r", RELEASES_REPO_TOKEN=TOKEN, FAKE_PRIVATE="true")),
            ("read-only token", bad, dict(REPO_PRIVATE="true", RELEASES_REPO="o/r", RELEASES_REPO_TOKEN=TOKEN, FAKE_POST_CODE="403")),
            ("public channel, token can write", ok, dict(REPO_PRIVATE="true", RELEASES_REPO="o/r", RELEASES_REPO_TOKEN=TOKEN)),
            ("probe draft not deleted: warn, go on", ok, dict(REPO_PRIVATE="true", RELEASES_REPO="o/r", RELEASES_REPO_TOKEN=TOKEN, FAKE_DELETE_CODE="500")),
        ]
        for label, want, env in cases:
            with self.subTest(case=label):
                code, out = self._run(script, **env)
                self.assertEqual(code == 0, want == ok, out)
                self.assertNotIn(TOKEN, out, "a check never prints the token")

    def test_the_per_upload_checks(self):
        for path, job_id in ((WF / "release-installer.yml", "publish"), (WF / "release.yml", "pi-agent-tarball")):
            steps = _load(path)["jobs"][job_id]["steps"]
            (step,) = [s for s in steps if (s.get("env") or {}).get("RELEASES_REPO") == "${{ vars.RELEASES_REPO }}"]
            with self.subTest(job=job_id):
                self.assertEqual(self._run(step["run"])[0], 0, "no channel: upload to this repository")
                self.assertNotEqual(self._run(step["run"], RELEASES_REPO="o/r")[0], 0, "channel without token")
                self.assertNotEqual(self._run(step["run"], RELEASES_REPO="bad repo", RELEASES_REPO_TOKEN="t")[0], 0)
                self.assertEqual(self._run(step["run"], RELEASES_REPO="o/r", RELEASES_REPO_TOKEN="t")[0], 0)


if __name__ == "__main__":
    unittest.main()
