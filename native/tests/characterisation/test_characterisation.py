# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""t01, t02, t03, t05, t06 and t07 against the real robot tier, held to the reference image's node (spec C, C4-06 acceptance 8,
C4-11, C5-05, C5-06, C6-01; Appendix 1 A7).

The robot tier boots as the station starts it (``transcripts.RobotTier``); every property of each case equals the
recorded reference's (``fixtures/``), but a difference ``INTENTIONAL_CASES`` names for a whole case or
``INTENTIONAL_PROPERTIES`` for one property (each an entry of ``INTENTIONAL.py``), whose difference must still occur
with the value it names. With ``EDUBOTICS_REFERENCE_CHECK=1`` the reference is recorded again and must still answer
the fixtures.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE))
import reference_pull  # noqa: E402
import transcripts  # noqa: E402
from INTENTIONAL import INTENTIONAL  # noqa: E402


def _reference(directory: Path = transcripts.FIXTURES) -> dict:
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*.json"))}


@pytest.fixture(scope="module")
def observed(tmp_path_factory):
    with transcripts.RobotTier(tmp_path_factory.mktemp("tier")) as tier:
        asyncio.run(transcripts.node_up(tier.target, transcripts.TIER_START_S))
        observations, failures = asyncio.run(transcripts.observe(tier.target))
    assert not failures, "\n".join(failures.values())
    return observations


def _differences(mine: dict, theirs: dict) -> list:
    """``(property, key)`` of every difference (``key`` None for a property that is no dict)."""
    found = []
    for name in sorted(set(mine) | set(theirs)):
        a, b = mine.get(name), theirs.get(name)
        if isinstance(a, dict) and isinstance(b, dict):
            found += [(name, key) for key in sorted(set(a) | set(b)) if a.get(key) != b.get(key)]
        elif a != b:
            found.append((name, None))
    return found


@pytest.mark.stack
def test_every_case_differs_from_the_reference_only_by_intentional_entries(observed):
    reference = _reference()
    assert set(reference) == set(transcripts.CASES), "record the cases (transcripts.py --record)"
    unexplained, seen = [], set()
    for case in sorted(reference):
        mine = transcripts.properties(case, observed[case])
        theirs = transcripts.properties(case, reference[case]["observation"])
        for name, key in _differences(mine, theirs):
            intended = transcripts.INTENTIONAL_PROPERTIES.get((case, name, key))
            if intended is not None and (mine[name] if key is None else mine[name][key]) == intended[0]:
                seen.add((case, name, key))
            elif case not in transcripts.INTENTIONAL_CASES:
                unexplained.append(f"{case}.{name}[{key}]: tier {mine.get(name)} != reference {theirs.get(name)}")
    assert not unexplained, "differences without an INTENTIONAL entry:\n" + "\n".join(unexplained)
    gone = set(transcripts.INTENTIONAL_PROPERTIES) - seen
    assert not gone, f"intentional differences that no longer occur (remove them): {sorted(gone)}"


@pytest.mark.depsfree
def test_every_intentional_difference_names_an_entry():
    """Acceptance 8: a difference is an INTENTIONAL.py entry, never an inline reason."""
    names = set(transcripts.INTENTIONAL_CASES.values()) | {entry for _, entry in
                                                           transcripts.INTENTIONAL_PROPERTIES.values()}
    assert names <= set(INTENTIONAL), names - set(INTENTIONAL)


@pytest.mark.stack
def test_the_tier_answers_today_s_identity_and_runs_a_simulator_program(observed):
    """The properties that matter on their own: the V1's identity on the idle tick, every latched topic of the node
    replayed at once, ``/task/status`` never replayed, and a simulator program that starts, publishes increasing
    ``/sim/joint_states`` stamps and finishes."""
    t01 = transcripts.properties("t01_idle_connect", observed["t01_idle_connect"])
    assert t01["heartbeat_1hz"] and t01["idle_tick_every_2_to_5s"] and t01["task_status_not_replayed"]
    assert t01["idle_tick_identity"] == [(transcripts.V1, transcripts.V1)]
    late = {topic for topic, at_once in t01["latched_replayed_at_once"].items() if not at_once}
    assert late == set(), late
    t02 = transcripts.properties("t02_sim_program", observed["t02_sim_program"])
    assert t02["start"] == {"result": True, "success": True, "unreachable": []} and t02["ended"]
    assert t02["phases"][-1] == "finished" and t02["sim_joint_states"] and t02["sim_stamps_increasing"]


@pytest.mark.stack
def test_the_tier_refuses_the_tower_kit_where_no_tower_was_stated(observed):
    """C4-11: each step of the calibration has its German reason, and what the page draws says the same."""
    sys.path.insert(0, str(transcripts.REPO / "physical_ai_tools" / "physical_ai_server"))
    from physical_ai_server.workflow.autocal import texts_de
    t06 = transcripts.properties("t06_calibration_legacy", observed["t06_calibration_legacy"])
    said = {what: (answer["success"], answer["message"]) for what, answer in t06["answers"].items()}
    assert said == {
        "status": (True, "Bitte zuerst die Kalibrierung abschließen (Roboter Studio → Kalibrierung)."),
        **dict.fromkeys(("mat_check", "skip_arm_check", "arm_check"), (False, texts_de.PROFILE_UNKNOWN_DE)),
        "handheld_skip_spot": (False, texts_de.HANDHELD_NOT_RUNNING_DE),
        "nonsense": (False, "Diesen Kalibrier-Schritt gibt es für diesen Roboter nicht."),
        "cancel": (True, "Kalibrierung abgebrochen.")}
    assert [(state["state"], state["code"], state["message_de"]) for state in t06["states"]] == [
        ("unknown", "unknown", ""), ("blocked", "profile_unknown", texts_de.PROFILE_UNKNOWN_DE)]


@pytest.mark.stack
def test_the_tier_refuses_every_manual_mode_without_an_arm(observed):
    """C6-01: in German, with the reason where there is one. A V1 has no leader, so nobody teaches with one (owner R6)."""
    t07 = transcripts.properties("t07_manual_refusals", observed["t07_manual_refusals"])["answers"]
    assert set(t07) == {what for what, *_ in transcripts.BY_HAND}
    assert all(answer["result"] is True and answer["success"] is False and answer["message"] for answer in t07.values()), t07
    assert t07["a leader's take"]["message"] == "Dieser Roboter hat keinen Leader-Arm."


@pytest.mark.depsfree
def test_the_fixtures_come_from_the_pinned_image():
    pinned = transcripts.transcript.reference_image()
    for case, fixture in _reference().items():
        assert fixture["image"]["ref"] == pinned and pinned in fixture["image"]["repo_digests"], case
        assert any(p.startswith("ros-jazzy-rosbridge-server 2.4.2-") for p in fixture["ros_packages"]), case
        assert fixture["recorded_by"] == "native/tests/characterisation/transcripts.py --record"


@pytest.mark.stack
@pytest.mark.skipif(os.environ.get("EDUBOTICS_REFERENCE_CHECK") != "1",
                    reason="the reference re-check runs only with EDUBOTICS_REFERENCE_CHECK=1 (Appendix 1 A6)")
def test_the_reference_still_answers_its_fixtures(tmp_path):
    image = transcripts.transcript.reference_image()
    reference_pull.have(image)
    transcripts.record(tmp_path, require_clean=False)
    fresh, recorded = _reference(tmp_path), _reference()
    drift = [case for case in recorded
             if transcripts.properties(case, fresh[case]["observation"])
             != transcripts.properties(case, recorded[case]["observation"])]
    assert not drift, drift
