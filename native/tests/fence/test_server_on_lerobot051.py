# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The server package's LeRobot tests on LeRobot 0.5.1 (spec C, C5-00 acceptance 2).

The recorder and Daten run on two LeRobots: 0.6.1 in the native engine, whose proof runs these files with the rest of
the server suite, and 0.5.1 in the robot images, which ``main`` no longer builds. Here the same files run on 0.5.1, in
the fence's environment. ``test_chunk_engine_parity.py`` runs nowhere else for ``main``: it holds the cloud's
whole-chunk postprocessing to the LeRobot the Modal inference app runs, which is 0.5.1 (C4-01 acceptance 3).
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

SERVER = Path(__file__).resolve().parents[3] / "physical_ai_tools" / "physical_ai_server"
FILES = ["test_v3_surgery_compat_verify.py", "test_v3_surgery_layout.py", "test_v3_surgery_salvage.py",
         "test_dataset_card.py", "test_chunk_engine_parity.py", "test_merge_across_profiles.py",
         "test_record_profiles.py", "test_lerobot_never_asks_the_hub.py", "test_failed_save_lerobot.py"]
# What 0.5.1 cannot do is the one reason to skip here; those tests run on the native stack.
SKIPS = "needs LeRobot >= 0.6 (0.5.1 takes the codec alone)"
# Measured: 38 s on a workstation (Apple M5 Pro), 80 s in the trainer's base image, amd64 emulated there on 4 CPUs.
BOUND_S = 600


@pytest.mark.reference
def test_the_servers_lerobot_tests_pass_on_051(tmp_path):
    report = tmp_path / "server.xml"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EDUBOTICS_", "PYTEST_"))}
    # From the package's parent, like every run of that suite: `-m` puts it on the child's path.
    result = subprocess.run([sys.executable, "-m", "pytest", *(f"test/{name}" for name in FILES), "-q", "-rfEs",
                             "-p", "no:cacheprovider", f"--junitxml={report}"], cwd=SERVER, capture_output=True,
                            text=True, env=dict(env, HF_HUB_OFFLINE="1"), timeout=BOUND_S)
    assert result.returncode == 0, result.stdout[-6000:] + result.stderr[-2000:]
    ran, skipped = set(), []
    for case in ET.parse(report).getroot().iter("testcase"):
        skip = case.find("skipped")
        if skip is None:
            ran.add(case.get("classname").split(".")[-1] + ".py")
        else:
            skipped.append((case.get("name"), skip.get("message")))
    assert ran == set(FILES), f"no test of {sorted(set(FILES) - ran)} ran"
    assert [s for s in skipped if s[1] != SKIPS] == []
