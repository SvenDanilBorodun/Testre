# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""SPIKE, never merged: how long a pupil waits for his program, from the real page (``e2e/phase4.spec.mjs``)."""

from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import lessons  # noqa: E402
from lessons import school  # noqa: E402,F401
from test_host_on_windows import parts  # noqa: E402,F401
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = pytest.mark.stack


@pytest.mark.parametrize("load", os.environ.get("EB_LOADS", "calm ordinary").split())
@pytest.mark.parametrize("language", ["Python", "Java"])
def test_how_long_a_pupil_waits(load, language, school, tmp_path, product_python, record_property):  # noqa: F811
    said: list = []
    try:
        lessons.held(f"waits for a program in {language}", school, tmp_path, product_python, lambda *note: (said.append(note), record_property(*note)), load=load, code=True)
    finally:
        print(f"\n== {load}, {language}", *(f"  {what}: {how}" for what, how in said), sep="\n", flush=True)
