# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ci.yml's ``env-forwarding-guard``, here: its own script over this tree, and over copies in which something is wrong.

A variable the server package reads reaches a container only through a compose file, or it is the native app's alone: then the
robot tier must require it and no compose file may carry it. The job runs on GitHub only, so a variable that was in neither list
(``EDUBOTICS_WRIST_CAMERA``, 2026-12-27) was green on every computer and red in the pull request."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]
CI = REPO / ".github" / "workflows" / "ci.yml"
SERVER = "physical_ai_tools/physical_ai_server/physical_ai_server"
COMPOSE = "robotis_ai_setup/docker/docker-compose.yml"
BOOTSTRAP = "native/engine/edubotics_robot/bootstrap.py"
READ_BY_THE_JOB = (SERVER, "robotis_ai_setup/docker", "robotis_ai_setup/wsl_rootfs/start-dockerd.sh", BOOTSTRAP)


def script() -> str:
    """The job's one ``run: |`` block, without its indentation."""
    job = re.search(r"(?ms)^  env-forwarding-guard:\n(.*?)(?=^  \S)", CI.read_text("utf-8")).group(1)
    block, = re.findall(r"(?ms)^        run: \|\n((?:          .*\n|\n)+)", job)
    return re.sub(r"(?m)^          ", "", block)


def native_only() -> list:
    return re.search(r'(?m)^NATIVE_ONLY="([^"]*)"$', script()).group(1).split()


@unittest.skipIf(os.name == "nt", "the job is a script for Linux' bash")
class TheGuard(unittest.TestCase):
    def runs(self, root):
        return subprocess.run(["bash", "-c", script()], cwd=root, capture_output=True, text=True, timeout=120)

    def copy(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in READ_BY_THE_JOB:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            if (REPO / name).is_file():
                shutil.copy(REPO / name, root / name)
            else:
                shutil.copytree(REPO / name, root / name, ignore=lambda at, names: [
                    n for n in names if not (Path(at) / n).is_dir() and not n.endswith((".py", ".sh", ".yml"))])
        self.assertEqual(self.runs(root).returncode, 0, "the copy holds everything the job reads")
        return root

    def test_every_variable_reaches_whoever_reads_it(self):
        done = self.runs(REPO)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("  OK EDUBOTICS_ROBOT_TYPE", done.stdout)

    def test_a_variable_nobody_hands_on_is_refused(self):
        root = self.copy()
        with open(root / SERVER / "signal_status.py", "a", encoding="utf-8") as file:
            file.write("\nos.environ.get('EDUBOTICS_OF_NOBODY')\n")
        done = self.runs(root)
        self.assertEqual((done.returncode, "- EDUBOTICS_OF_NOBODY" in done.stdout), (1, True), done.stdout)

    def test_a_name_of_the_native_app_s_alone_is_one_its_tier_demands_and_no_compose_carries(self):
        for name in native_only():
            with self.subTest(name=name):
                root = self.copy()
                bootstrap, compose = root / BOOTSTRAP, root / COMPOSE
                demands = bootstrap.read_text("utf-8")
                bootstrap.write_text(demands.replace(f'    "{name}": ', '    "SOMETHING_ELSE": '), "utf-8")
                done = self.runs(root)
                self.assertEqual((done.returncode, "does not require it" in done.stdout), (1, True), done.stdout)
                bootstrap.write_text(demands, "utf-8")
                compose.write_text(compose.read_text("utf-8") + f"      - {name}=1\n", "utf-8")
                done = self.runs(root)
                self.assertEqual((done.returncode, "no compose file may carry it" in done.stdout), (1, True), done.stdout)


class TheList(unittest.TestCase):
    def test_it_is_what_the_tier_demands_and_no_compose_hands_on(self):
        demanded = set(re.findall(r'(?m)^    "(EDUBOTICS_[A-Z0-9_]+)": ', (REPO / BOOTSTRAP).read_text("utf-8")))
        handed_on = {name for file in (REPO / "robotis_ai_setup/docker").glob("docker-compose*.yml")
                     for name in re.findall(r"(?m)^\s*-\s*(EDUBOTICS_[A-Z0-9_]+)=", file.read_text("utf-8"))}
        self.assertTrue(demanded and handed_on)
        self.assertEqual(sorted(native_only()), sorted(demanded - handed_on))


if __name__ == "__main__":
    unittest.main()
