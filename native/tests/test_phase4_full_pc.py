# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A PC that has other things to do as well (spec C, C4-12b; ``e2e/phase4.spec.mjs``, ``tools/full_pc.py``): whole lessons beside an ordinary
load, and the arm and „Stopp“ beside a hard one. Windows alone has the priority classes this rests on (``test_priorities.py``)."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import lessons  # noqa: E402
from lessons import school  # noqa: E402,F401
from test_host_on_windows import parts  # noqa: E402,F401
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = pytest.mark.windows
LESSONS = ["lets the arm go on", "is stopped by a click"]
BESIDE_OTHER_PROGRAMS = ["a lesson", "is recorded, and the takes are in „Daten“"]


@pytest.mark.parametrize("lesson", LESSONS)
def test_a_full_pc(lesson, school, tmp_path, product_python, record_property):  # noqa: F811
    lessons.held(lesson, school, tmp_path, product_python, record_property)


@pytest.mark.parametrize("lesson", BESIDE_OTHER_PROGRAMS)
def test_a_whole_lesson_beside_other_programs(lesson, school, tmp_path, product_python, record_property):  # noqa: F811
    lessons.held(lesson, school, tmp_path, product_python, record_property, load="ordinary")
