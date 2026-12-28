# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The ordinary lesson of a class that writes code, through the real page (spec C, C4-12b): a program that takes a cube and puts it down, „Stopp“ and
„Start“ again, two mistakes and the sentences that help, saving and opening. In Python and in Java. On Windows the programs run in the product's
sandbox, laid out for the test as the installer does it (C7-01); what that keeps a program from is C6-03's to show, and not asked here."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import lessons  # noqa: E402
import text_programs  # noqa: E402
from lessons import school  # noqa: E402,F401
from test_host_on_windows import parts  # noqa: E402,F401
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = pytest.mark.stack
LESSONS = ["takes a cube with a program in Python", "takes a cube with a program in Java"]


@pytest.mark.parametrize("lesson", [LESSONS[0], pytest.param(LESSONS[1], marks=text_programs.needs_java)])
def test_a_class_that_writes_code(lesson, school, tmp_path, product_python, record_property):  # noqa: F811
    lessons.held(lesson, school, tmp_path, product_python, record_property, code=True)
