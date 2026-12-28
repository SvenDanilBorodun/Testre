# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every sentence of spec B's reaches the student as spec B wrote it, with the way on beside it where the robot needs a new
activation (``texts_de.over``), and nothing else does (spec C, C4-09, acceptances 9 and 10; SPEC-B §8.4). The codes are read from spec B's list: one that is new tomorrow is asked for tomorrow."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
NOT_SHOWN = {"empty_trajectory", "traj_done", "stop_done", "probe_result", "boot", "leader_ok", "ipc_overflow", "ok"}


@pytest.fixture(autouse=True)
def nobody_waits_for_the_glide(monkeypatch):
    from bridge_rig import hurries

    hurries(monkeypatch)


@pytest.fixture
def rig():
    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink(START)) as rig:
        yield rig.ready()


def test_the_codes_nobody_shows_are_the_ones_the_plan_names():
    assert {code.name for code in codes.CODES if not code.displayed} >= NOT_SHOWN
    assert {"torque_limit_ram", "band", "edge_at_boot"} <= {code.name for code in codes.CODES if code.displayed}


def test_every_code_reaches_the_page_in_spec_b_s_words(rig):
    """As an event of the board, as the refusal of a piece of a motion and as the verdict on the link: one sentence, one way."""
    from edubotics_robot.arm_bridge.events import LOST_ON_THE_WAY
    from edubotics_robot.arm_bridge.link_iface import Answer, Event, LinkState
    import fake_link

    events = rig.bridge.events
    for code in codes.CODES:
        sentence = fake_link.sentence(code.name)
        assert bool(sentence) == code.displayed
        for arrives in ("event", "refusal", "verdict"):
            events._said.clear()
            rig.bridge.rail.open(rig.bridge.rail.generation)
            before, said = len(rig.notices()), [sentence] if code.displayed else []
            if arrives == "event" and code.name != "boot":
                events.on_event(Event(code.name, sentence))
                said = {"traj_aborted": [ours.over(sentence)], "bus_ok": [ours.SERVOS_ANSWER_AGAIN_DE],
                        "setpoint_refused": []}.get(code.name, said)             # news in a cloud run alone (test_arm_bridge_stops.py)
            elif arrives == "refusal" and code.name not in ("torque_off", "link_lost"):
                events.broken(Answer(False, code.name, sentence))
                said = [ours.over(ours.PIECE_LOST_DE if code.name in LOST_ON_THE_WAY else sentence or ours.PIECE_LOST_DE)]
            elif arrives == "verdict" and code.name != "ok":
                said = [ours.over(texts_de.sentence("link_lost") if code.name in LOST_ON_THE_WAY else sentence)]
                events.on_link_state(LinkState("lost", "absent", code.name, sentence))
                assert events.verdicts["follower"] == (code.name, sentence)
                row = rig.bridge._row()
                assert (row["follower_code"], row["follower_message"]) == (code.name, sentence)
                assert [rig.bridge.activation.message] == said
                events.on_link_state(LinkState("ok", "absent", "ok"))
            else:
                continue
            assert rig.notices()[before:] == said, (code.name, arrives)


def test_a_notice_is_a_message_and_no_phase(rig):
    """The page takes a status with an error and no task as a message, in every phase, and goes on with what it shows."""
    from physical_ai_interfaces.msg import TaskStatus

    rig.link.say("status_bits")
    rig.until(lambda: rig.notices())
    (_, phase, error), = rig.server.communicator.said
    assert (phase, error) == (TaskStatus.READY, texts_de.sentence("status_bits", sid=2, error=0x20))


def test_a_notice_stands_in_the_protokoll_of_the_page(rig, monkeypatch):
    from edubotics_robot.arm_bridge import events
    from edubotics_station import protokoll

    lines: list = []
    monkeypatch.setattr(events._LOGGER, "warning", lines.append)
    for code in ("status_bits", "restart_hold", "leader_lost"):
        rig.link.say(code)
    assert not all(texts_de.sentence(code).startswith("[") for code in ("restart_hold", "leader_lost"))
    assert len(lines) == 3 and all(line.startswith(protokoll.MARKERS) for line in lines), lines


def test_a_code_is_said_once_in_five_seconds_and_another_one_at_once(rig, monkeypatch):
    from edubotics_robot.arm_bridge import events

    for _ in range(3):
        rig.link.say("servo_torque_unexpected")
    rig.link.say("traj_aborted")
    rig.until(lambda: len(rig.notices()) == 2)
    now = time.monotonic()
    monkeypatch.setattr(events.time, "monotonic", lambda: now + events.SAID_AGAIN_S + 0.1)
    rig.bridge.events.notice("servo_torque_unexpected", texts_de.sentence("servo_torque_unexpected", ids=[2]))
    monkeypatch.undo()
    refused, aborted = texts_de.sentence("servo_torque_unexpected", ids=[2]), ours.over(texts_de.sentence("traj_aborted"))
    assert rig.notices() == [refused, aborted, refused]


def test_before_the_node_can_speak_nothing_is_lost_but_the_notice(rig):
    from edubotics_robot.arm_bridge.link_iface import Event

    rig.server.communicator = None               # its constructor has not come that far
    rig.link.latch("stop_key")
    assert rig.state("failed")["message"] == texts_de.sentence("stop_key")
    rig.server.communicator = object()           # its end already has: whatever is asked of it raises
    with pytest.raises(AttributeError):
        rig.bridge.events.on_event(Event("tracking_stop", "a sentence", "tracking_stop"))
    rig.until(lambda: rig.states[-1]["message"] == ours.over("a sentence"))


# ── a board that restarts ────────────────────────────────────────────────────────────────────────────────────

def test_boot_before_the_first_sample_is_an_attach():
    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink(START), node_after_s=0.5) as rig:
        rig.ready()
        time.sleep(0.5)
        assert {state["state"] for state in rig.states} == {"idle"} and rig.notices() == []


def test_boot_alone_shows_only_our_sentence(rig):
    rig.activate()
    rig.state("active")
    heard = len(rig.states)
    rig.link.restart(holding=False)
    rig.until(lambda: rig.states[-1]["state"] == "failed")
    time.sleep(0.3)
    assert {state["message"] for state in rig.states[heard:] if state["state"] == "failed"} == {ours.ARM_BOARD_RESTARTED_DE}
    assert rig.bridge.readings.newest.state == "limp", "after the first activation the arm's power is the student's to say"
    heard = len(rig.states)
    rig.link.restart(holding=True)
    rig.until(lambda: rig.states[-1]["message"] == texts_de.sentence("restart_hold"))
    assert [state["message"] for state in rig.states[heard:] if state["state"] == "failed"][-1] == texts_de.sentence("restart_hold")


# ── the link ─────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("follower, code", [("lost", "no_board"), ("absent", "leader_on_follower_bus"), ("absent", "armlink_gone")])
def test_a_link_that_is_gone_needs_a_new_activation(rig, follower, code):
    import fake_link

    rig.activate()
    rig.state("active")
    if code == "armlink_gone":
        rig.link.die()
    else:
        rig.link.link_state(follower, "absent", code)
    sentence = fake_link.sentence(code)
    assert rig.state("failed")["message"] == ours.over(sentence)
    rig.row(follower_state=follower, follower_code=code, follower_message=sentence)
    if code != "armlink_gone":
        rig.link.link_state("ok", "absent", "ok")
        rig.row(follower_state="ok", follower_code="ok", follower_message="")
        time.sleep(0.2)
        assert rig.states[-1]["state"] == "failed", "the arm is back, and nobody activated it"
        assert rig.activate().success


def test_a_link_that_is_mended_in_time_fails_nothing_and_one_that_is_not_does(rig):
    rig.activate()
    rig.state("active")
    rig.link.link_state("connecting", "absent", "session")
    time.sleep(1.0)
    rig.link.link_state("ok", "absent", "ok")
    time.sleep(1.5)
    assert rig.states[-1]["state"] == "active"
    rig.link.link_state("connecting", "absent", "session")
    assert rig.state("failed", 4)["message"] == ours.over(texts_de.sentence("link_lost"))


def test_a_link_that_goes_from_one_try_to_the_next_is_not_mended(rig):
    for _ in range(4):
        rig.link.link_state("connecting", "absent", "session")
        time.sleep(0.7)
    assert rig.states[-1] == {**rig.states[-1], "state": "failed", "message": ours.over(texts_de.sentence("link_lost"))}


def test_a_start_that_takes_its_time_is_no_failure():
    """The arm link looks at every port before it answers: on a slow PC the first word comes after the bridge's."""
    from bridge_rig import Rig
    import fake_link

    link = fake_link.FakeLink(START, connects="busy")
    with Rig(link) as rig:
        row = rig.row(follower_state="connecting")
        assert row["follower_message"] == texts_de.sentence("busy")
        time.sleep(2.5)
        assert {state["state"] for state in rig.states} == {"idle"} and rig.notices() == []
        answer = rig.activate()
        assert (answer.success, answer.message) == (False, texts_de.sentence("busy"))
        link._begin()
        rig.row(follower_state="ok", follower_code="ok")
        rig.ready()
        assert rig.activate().success


def test_a_leader_s_verdict_is_a_row_and_a_leader_that_is_not_there_no_fault(rig):
    import fake_link

    rig.link.link_state("ok", "lost", "leader_lost")
    sentence = fake_link.sentence("leader_lost")
    rig.row(follower_code="ok", follower_message="", leader_state="lost", leader_code="leader_lost", leader_message=sentence)
    rig.until(lambda: rig.notices() == [sentence])
    rig.link.link_state("ok", "absent", "leader_absent")
    rig.row(leader_state="absent", leader_code="leader_absent", leader_message="")
    time.sleep(0.2)
    assert rig.notices() == [sentence] and rig.states[-1]["state"] == "idle"


def test_a_leader_the_arm_link_found_in_part_is_named_in_its_row(rig):
    """A plug of one servo that is loose. No leader that could lead, so the robot is as good as one without."""
    import fake_link
    from edubotics_robot.arm_bridge.link_iface import Event

    sentence = "Servo 13 des Leader-Arms antwortet nicht."

    def scanned() -> None:
        rig.link.on_link_state(fake_link.LinkState("ok", "absent", "ok"))
        rig.link.on_event(Event("leader_fingerprint", sentence))
    rig.link.on_its_thread(scanned)
    rig.row(follower_code="ok", leader_state="absent", leader_code="leader_fingerprint", leader_message=sentence)
    rig.until(lambda: rig.notices() == [sentence])
    assert rig.activate().success and rig.state("active")["has_leader"] is False
    rig.link.on_its_thread(scanned)              # behind every link state, for whoever connects later
    rig.link.link_state("ok", "absent", "ok")
    rig.row(leader_state="absent", leader_code="leader_absent", leader_message="")
    assert rig.notices() == [sentence]


# ── the rows' way to the station ─────────────────────────────────────────────────────────────────────────────

def test_a_station_that_reads_nothing_holds_nobody_up(rig):
    """The pipe is full: whoever writes into it waits. The heartbeats and the readings do not."""
    held = threading.Event()
    rig.control.send = lambda event, **fields: held.wait(60)     # longer than anything here is waited for
    rig.link.link_state("ok", "ok", "ok")
    time.sleep(0.6)
    begun, heard = time.monotonic(), len(rig.joints)
    try:                                         # however long a busy PC takes for them: who waits behind the pipe sends none
        rig.until(lambda: sum(call.what == "heartbeat" and call.at > begun for call in list(rig.link.calls)) >= 18
                  and len(rig.joints) - heard > 40)
    finally:
        held.set()


def test_a_row_goes_out_when_something_of_it_is_new_or_nothing_was_for_two_seconds(rig):
    """The station takes a tier that is silent for one that holds nothing; and it need not read the same thing all the time."""
    from edubotics_robot.arm_bridge import events

    time.sleep(0.6)
    rows, begun = len(rig.control.rows), time.monotonic()
    time.sleep(5.5)
    again = rig.control.rows[rows:]
    assert 2 <= len(again) <= (time.monotonic() - begun) / events.SAID_S + 1 and all(row == again[0] for row in again)


def test_what_the_bridge_serves_has_the_arm_side_s_names_and_types(monkeypatch):
    """The wire manifest's ``arm_side`` is what the page was written against (C4-02); the cameras' part is C4-10's."""
    from bridge_rig import Rig
    import fake_link

    manifest = json.loads((TOOLS.parent / "fixtures" / "wire_manifest.json").read_text("utf-8"))["arm_side"]
    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")
    with Rig(fake_link.FakeLink(START)) as rig:
        node, served = rig.bridge.node, {}
        for entity in (*node.publishers, *node.subscriptions, *node.services):
            kind = getattr(entity, "msg_type", None) or entity.srv_type
            package, group = kind.__module__.split(".")[:2]
            served[getattr(entity, "srv_name", None) or entity.topic_name] = f"{package}/{group}/{kind.__name__}"
    not_the_page_s = {"/leader/joint_trajectory": "trajectory_msgs/msg/JointTrajectory", "/v1/home": "std_srvs/srv/Trigger",
                      "/edubotics/home_arm": "std_srvs/srv/Trigger", "/v1/set_torque": "std_srvs/srv/SetBool",
                      "/dynamixel_hardware_interface/set_dxl_torque": "std_srvs/srv/SetBool",
                      "/leader/action": "trajectory_msgs/msg/JointTrajectory",            # the recorder's (C5-01)
                      "/edubotics/teleop_state": "std_msgs/msg/String"}
    assert served == {name: kind for name, kind in manifest.items() if "/image_raw/" not in name} | not_the_page_s


def test_only_the_adapter_knows_spec_b_s_client():
    engine = TOOLS.parents[1] / "engine"
    who = {path.relative_to(engine).as_posix() for path in engine.rglob("*.py")
           for node in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(node, (ast.Import, ast.ImportFrom))
           if "edubotics_armlink" in ast.unparse(node)}
    assert who == {"edubotics_proc/board_finding.py", "edubotics_robot/arm_bridge/link_adapter.py", "edubotics_station/arm_fallback.py",
                   "edubotics_station/armlink_adapter.py"}


def test_every_name_the_bridge_asks_for_is_one_the_board_knows():
    """``runaway`` is a latch and ``runaway_torque_off`` its event: a word that is neither would never come (brief point 2)."""
    import bridge_rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge import activation, events, link_adapter, link_iface, torque

    latches, states = set(wire.BITS["latch"]), set(wire.ENUMS["kernel_state"])
    assert set(events.RUN_ENDS_WITH) | activation.CLEARS_ITSELF | torque.LEFT_ALONE <= latches
    assert torque.FAULTS | link_iface.MOVING | {"limp", "hold", "setpoint"} <= states
    assert torque.MAY_PASS | {events.NO_LEADER, "torque_off", "boot"} <= set(codes.BY_NAME)
    assert set(link_adapter._LATCH_OF.values()) == latches and set(link_adapter._LATCH_OF) <= set(codes.BY_NAME)
