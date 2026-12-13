# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""`main` builds no WSL product any more; a tag on main is a cloud-only release
(spec C, C4-00; owner decisions Q-C1 and Q-C13 = b).

Since the branch cut (`release/2.41` from `v2.41.9`) the WSL product ships only
from `release/2.41`, whose tags run that branch's release.yml in maintenance
mode. On `main`:

* `docker-publish.yml` (W4) no longer runs on a push, so no merge rebuilds the
  robot images or moves `:latest`; release.yml and a hand dispatch still call it;
* the committed marker `.github/release-mode` says what a release from main
  builds, and it holds exactly `cloud-only` (C7-01 changes it to `native`);
* VERSION and its three fallback literals are 3.0.0 or higher, so a tag on
  main can never be a `v2.41.x` of `release/2.41`;
* only the installer (W5) and the Pi tarball (W5b) create or fill a GitHub
  Release, both client jobs a cloud-only release skips, so W6 finds nothing to
  advertise for a cloud-only tag;
* the runbook says W6 is not run for such a tag and that a trainer handler or
  training-lock edit still ships with one.

The job graph is proven by test_deploy_approval_gate.py (the simulation and
`ReleaseProductIsDecidedByTheMarker`).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WF = REPO / ".github" / "workflows"
MARKER = REPO / ".github" / "release-mode"
SOFTPROPS = "softprops/action-gh-release@"


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _triggers(doc: dict) -> dict:
    # PyYAML reads the bare key `on` as the boolean True.
    return doc.get(True) or doc.get("on") or {}


def _version_sites() -> dict[str, str]:
    """The four version sites (CLAUDE.md „Bumping product VERSION")."""
    iss = (REPO / "robotis_ai_setup" / "installer" / "robotis_ai_setup.iss").read_text(encoding="utf-8")
    sites = {"VERSION": (REPO / "VERSION").read_text(encoding="utf-8").strip()}
    sites["robotis_ai_setup.iss AppVersion"] = re.search(r"(?m)^AppVersion=(\S+)\s*$", iss).group(1)
    for rel in ("robotis_ai_setup/gui/app/constants.py", "robotis_ai_setup/pi_agent/constants.py"):
        literals = re.findall(r'return "([0-9]+\.[0-9]+\.[0-9]+)"', (REPO / rel).read_text(encoding="utf-8"))
        sites[rel] = literals[0] if literals else ""
    return sites


class MainBuildsNoWslProduct(unittest.TestCase):
    def test_docker_publish_has_no_push_trigger(self):
        on = _triggers(_load(WF / "docker-publish.yml"))
        self.assertNotIn("push", on, "a merge to main must not rebuild the robot images or move :latest")
        self.assertIn("workflow_call", on, "release.yml's W4 still calls it (a maintenance release)")
        self.assertIn("workflow_dispatch", on)

    def test_the_marker_holds_exactly_cloud_only(self):
        self.assertEqual(MARKER.read_text(encoding="utf-8"), "cloud-only\n")

    def test_the_version_sites_agree_on_the_cloud_line(self):
        sites = _version_sites()
        self.assertEqual(len(set(sites.values())), 1, sites)
        version = sites["VERSION"]
        self.assertRegex(version, r"^[0-9]+\.[0-9]+\.[0-9]+$")
        self.assertGreaterEqual(int(version.split(".")[0]), 3,
                                "main's VERSION must never meet release/2.41's 2.41.x tags")

    def test_only_the_client_jobs_create_a_github_release(self):
        """No job a cloud-only release runs uploads to a GitHub Release, so W6
        (which first proves the release v<version> with both assets) can never
        advertise a cloud-only tag."""
        uploads = set()
        for path in sorted(WF.glob("*.yml")):
            for job_id, job in (_load(path).get("jobs") or {}).items():
                for step in job.get("steps") or []:
                    if str(step.get("uses", "")).startswith(SOFTPROPS):
                        uploads.add((path.name, job_id))
        self.assertEqual(uploads, {("release-installer.yml", "build-installer"),
                                   ("release.yml", "pi-agent-tarball")})
        jobs = _load(WF / "release.yml")["jobs"]
        self.assertEqual(jobs["installer"].get("uses"), "./.github/workflows/release-installer.yml")
        callers = {name for name, job in jobs.items()
                   if job.get("uses") == "./.github/workflows/release-installer.yml"}
        self.assertEqual(callers, {"installer"})

    def test_the_runbook_says_what_a_cloud_only_tag_is(self):
        doc = (REPO / "docs" / "deploy" / "DEPLOY.md").read_text(encoding="utf-8")
        head = "## 0c. A cloud-only release from main"
        self.assertIn(head, doc)
        section = doc.split(head, 1)[1].split("\n## ", 1)[0]
        self.assertIn("W6 (`publish-gui-version.yml`) is never run for a cloud-only tag", section)
        self.assertIn("an edit to `training_handler.py` or to the training lock ships only with such a tag", section)

    def test_no_doc_still_says_a_main_push_builds_the_images(self):
        """Verification round R1, CI-12: the sentences that described a `main`
        that builds images are gone, and release.yml's header says a release
        from main is cloud-only (in a paragraph of its own: WP-A8's lines stay)."""
        # The whole project memory: the root CLAUDE.md and every path-scoped rule file.
        claude = "\n".join(p.read_text(encoding="utf-8") for p in
                            [REPO / "CLAUDE.md", *sorted((REPO / ".claude" / "rules").glob("*.md"))])
        self.assertGreater(len(claude), len((REPO / "CLAUDE.md").read_text(encoding="utf-8")))
        for stale in ("Push to `main` with changes under the docker paths and `docker-publish.yml` builds",
                      "until the next `main` push", "Tag set: `:latest` (main)", "one shared `main` lane",
                      # O7 (2026-12-10): the rest of CI-12
                      "CI does those on a push"):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, claude)
        header = (WF / "release.yml").read_text(encoding="utf-8").split("\non:\n", 1)[0]
        self.assertIn("# SINCE 3.0.0 (spec C, C4-00) a release from main is CLOUD-ONLY", header)
        publish = (WF / "docker-publish.yml").read_text(encoding="utf-8")
        self.assertIn("# Since 3.0.0 (spec C, C4-00) no push builds here", publish)


if __name__ == "__main__":
    unittest.main()
