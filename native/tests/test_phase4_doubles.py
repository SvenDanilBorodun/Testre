# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the recording lessons borrow until there is the real thing (``tools/lesson_leader.py``; spec C, C4-12b): the switch of the
teleoperation. That is true only as long as the page has none: this test is red on the day it has, and whoever brings it takes the double
out. And what a full PC is judged by."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "engine")]
pytestmark = pytest.mark.depsfree
DOUBLE = Path(__file__).resolve().parent / "tools" / "lesson_leader.py"


def test_the_page_has_no_switch_for_the_leader_yet():
    """The station's own word for it: „Leader-Arm“ answers that this version cannot use one (``system_api.py``)."""
    from edubotics_station import texts_de

    has_one = not hasattr(texts_de, "TELEOP_MISSING_DE")
    assert not (has_one and DOUBLE.exists()), (
        "The page can switch the teleoperation on now (C5-02): the recording lessons have to press that. lesson_leader.py goes, and with it "
        "``leads`` of the rig's truth; the leader itself stays (``robot_stand``, the rig's ``--leader``).")
    assert has_one or DOUBLE.exists(), "neither the page nor the double switches it on: what do the recording lessons prove?"


def _phase(beats: list, *, truths=None, bare=None, moved=None, latch=0) -> dict:
    sys.path.insert(0, str(DOUBLE.parent))
    import full_pc
    from robot_stand import Truth

    every = [at / 20 for at in range(-40, 800)]
    truths = truths or [Truth(at, True, True, latch) for at in every]
    moved = moved or [(at, [at / 10]) for at in every]
    used = [(at, {"robot tier": at / 2}) for at in every]
    return full_pc.told("ordinary", -2.0, 0.0, 30.0, [], beats, truths, every if bare is None else bare, moved, used)


def test_what_a_full_pc_is_judged_by_sees_a_gap_and_whose_it_is():
    every = [at / 20 for at in range(-40, 800)]
    fine = _phase(every)
    assert (fine["longest_s"], fine["bare_s"], fine["blind_s"], fine["gaps"], fine["stopped_for"]) == (0.05, 0.05, 0.05, [], [])
    assert fine["moved_s"] == 30.0
    late = _phase([at for at in every if not 10.0 < at < 12.0])
    assert late["longest_s"] == 2.0 and [(gap["at_s"], gap["s"], gap["had"]) for gap in late["gaps"]] == [(10.0, 2.0, {"robot tier": 0.5})]
    assert _phase([at for at in every if at <= 20.0])["longest_s"] >= 10.0, "one that never ends is no small one"
    assert _phase([])["longest_s"] == 30.0
    begins = _phase([at for at in every if not -1.5 < at < -0.4])
    assert (begins["longest_s"], begins["beginning_s"]) == (0.05, 1.1), "the load's own beginning is told, and is not the phase's"
    assert _phase(every, bare=[at for at in every if not 5.0 < at < 6.0])["bare_s"] == 1.0
    assert _phase(every, latch=2)["stopped_for"] == [2]
    assert _phase(every, moved=[(at, [0.0]) for at in every])["moved_s"] == 0
    assert fine["took"] == {"robot tier": 0.5}


def test_an_arm_that_rests_at_a_pose_has_not_stopped():
    """The arm check rests up to 4 s at each and goes on by itself: a „Stopp“ nobody heard must not count from there."""
    sys.path.insert(0, str(DOUBLE.parent))
    import full_pc

    def was(moves_until: float, again_at: float, until: float) -> list:
        return [(at / 20, [min(at / 20, moves_until) + max(0.0, at / 20 - again_at)]) for at in range(int(until * 20))]
    with pytest.raises(ValueError):
        full_pc.stood(was(3.0, 99.0, 7.0), 2.0)                # 4 s of rest: who knows
    with pytest.raises(ValueError):
        full_pc.stood(was(3.0, 7.0, 7.5), 2.0)
    assert full_pc.stood(was(3.0, 99.0, 9.0), 2.0) == pytest.approx(1.0, abs=0.06)
