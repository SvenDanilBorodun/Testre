# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A class unpacks a new kit: from the login over „noch nicht eingemessen“ to a measured one, through the page (spec C, C4-12, acceptance 8;
``e2e/phase4.spec.mjs``). A file of its own: the arm check takes three minutes."""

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
LESSONS = ["a first lesson with a new kit",
           "is over when the robot tier stood still between two poses"]


@pytest.mark.parametrize("lesson", LESSONS)
def test_a_new_kit_is_measured(lesson, school, tmp_path, product_python, record_property):  # noqa: F811
    lessons.held(lesson, school, tmp_path, product_python, record_property)
