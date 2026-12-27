# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An arm that is led and recorded, and three ways in which the app goes in the middle of the next take (spec C, C4-12, acceptance 6 and 9;
``e2e/phase4.spec.mjs``)."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import lessons  # noqa: E402
from lessons import school  # noqa: E402,F401
from test_host_on_windows import parts  # noqa: E402,F401
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = pytest.mark.stack
LESSONS = ["is recorded, and the takes are in „Daten“",
           "keeps its take when the window is closed in the middle of the next",
           "keeps its take when Windows logs off in the middle of the next",
           "keeps its take when the window is killed in the middle of the next"]


@pytest.mark.parametrize("lesson", LESSONS)
def test_a_recording(lesson, school, tmp_path, product_python, record_property):  # noqa: F811
    lessons.held(lesson, school, tmp_path, product_python, record_property)
