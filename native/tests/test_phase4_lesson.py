# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Lessons with a kit that was measured before, and with an arm that lies toward the tower (spec C, C4-12, acceptance 8; tower kit T16, T17;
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
LESSONS = ["a lesson",
           "is over when the robot tier stood still in a program",
           "is brought to the front first, and nobody lets it fall"]


@pytest.mark.parametrize("lesson", LESSONS)
def test_a_lesson(lesson, school, tmp_path, product_python, record_property):  # noqa: F811
    lessons.held(lesson, school, tmp_path, product_python, record_property)


def test_every_lesson_is_some_file_s(school):  # noqa: F811
    assert sorted(lessons.named_in(Path(__file__).parent)) == sorted(lessons.all_of_them(school))
