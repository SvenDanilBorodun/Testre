# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the recording lessons borrow until there is the real thing (``tools/lesson_leader.py``; spec C, C4-12b). Each half of that double is
true only as long as the product cannot do it itself: these tests are red on the day it can, and whoever brings it takes the half out."""

from __future__ import annotations

import ast
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent / "tools"), str(REPO / "physical_ai_tools" / "physical_ai_server")]
pytestmark = pytest.mark.depsfree
DOUBLE = Path(__file__).resolve().parent / "tools" / "lesson_leader.py"


def _functions() -> set:
    return {each.name for each in ast.parse(DOUBLE.read_text("utf-8")).body if isinstance(each, ast.FunctionDef)} if DOUBLE.exists() else set()


def test_the_v1_cannot_record_by_itself_yet():
    from physical_ai_server import robot_profiles

    v1 = robot_profiles.ROBOT_PROFILES["v1_studio"]
    can = [name for name in ("recordable", "editable", "trainable", "has_leader") if getattr(v1.capabilities, name)]
    can += [] if v1.follower_only else ["not follower_only"]
    double = "_as_c5_01_has_it" in _functions()
    assert not (can and double), (
        f"The V1 has {', '.join(can)} now (C5-01): the lessons have to record with what ships. Take ``_as_c5_01_has_it`` out of "
        "lesson_leader.py; what it still sets and the product does not is a difference between the two, and C5-01's to answer for.")
    assert can or double, "neither the product nor the double lets the V1 record: what do the recording lessons prove?"


def test_nobody_leads_the_arm_from_the_page_yet():
    """The station's own word for it: „Leader-Arm“ answers that this version cannot use one (``system_api.py``)."""
    from edubotics_station import texts_de

    leads = not hasattr(texts_de, "TELEOP_MISSING_DE")
    double = "_leads" in _functions()
    assert not (leads and double), (
        "The leader arm can be used now (C5-02): the lessons have to lead the arm as a student does, with the simulated leader on its own "
        "cable (chain_rig.py) and the page's switch. ``_leads`` goes, and with it the rig's ``--leader`` and ``does_lead``.")
    assert leads or double, "neither the product nor the double leads the arm: what do the recording lessons prove?"
