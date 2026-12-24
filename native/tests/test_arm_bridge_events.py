# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every sentence of spec B's reaches the student as spec B wrote it, and nothing else does (spec C, C4-09, acceptances 9 and
10; SPEC-B §8.4). The codes are read from spec B's list: one that is new tomorrow is asked for tomorrow."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path[:0] = [str(TOOLS), *(str(TOOLS.parents[1] / name) for name in ("protocol", "armlink", "engine"))]
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
NOT_SHOWN = {"empty_trajectory", "traj_done", "stop_done", "probe_result", "boot", "leader_ok", "ipc_overflow", "ok"}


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
    """As an event of the board, as a refused message of the rail and as the verdict on the link: one sentence, one way."""
    from edubotics_robot.arm_bridge.link_iface import Answer, Event, LinkState
    import fake_link

    events = rig.bridge.events
    for code in codes.CODES:
        sentence = fake_link.sentence(code.name)
        assert bool(sentence) == code.displayed
        for arrives in ("event", "refusal", "verdict"):
            events._said.clear()
            before = len(rig.notices())
            if arrives == "event" and code.name != "boot":
                events.on_event(Event(code.name, sentence))
            elif arrives == "refusal" and code.name != "torque_off":
                events.refused(Answer(False, code.name, sentence))
            elif arrives == "verdict" and code.name != "ok":
                events.on_link_state(LinkState("lost", "absent", code.name, sentence))
                assert events.verdicts["follower"] == (code.name, sentence)
                row = rig.bridge._row()
                assert (row["follower_code"], row["follower_message"]) == (code.name, sentence)
                if sentence:
                    assert rig.bridge.activation.message == sentence
                events.on_link_state(LinkState("ok", "absent", "ok"))
            else:
                continue
            assert rig.notices()[before:] == ([sentence] if code.displayed else []), (code.name, arrives)


def test_a_notice_is_a_message_and_no_phase(rig):
    """The page takes a status with an error and no task as a message, in every phase, and goes on with what it shows."""
    from physical_ai_interfaces.msg import TaskStatus

    rig.link.say("status_bits")
    rig.until(lambda: rig.notices())
    (_, phase, error), = rig.server.communicator.said
    assert (phase, error) == (TaskStatus.READY, texts_de.sentence("status_bits", sid=2, error=0x20))


def test_a_code_is_said_once_in_five_seconds_and_another_one_at_once(rig, monkeypatch):
    from edubotics_robot.arm_bridge import events

    for _ in range(3):
        rig.link.say("setpoint_refused")
    rig.link.say("traj_aborted")
    rig.until(lambda: len(rig.notices()) == 2)
    now = time.monotonic()
    monkeypatch.setattr(events.time, "monotonic", lambda: now + events.SAID_AGAIN_S + 0.1)
    rig.bridge.events.notice("setpoint_refused", texts_de.sentence("setpoint_refused"))
    monkeypatch.undo()
    assert rig.notices() == [texts_de.sentence(code) for code in ("setpoint_refused", "traj_aborted", "setpoint_refused")]


def test_before_the_node_can_speak_nothing_is_lost_but_the_notice(rig):
    rig.server.communicator = None               # its constructor has not come that far, or its end already has
    rig.link.latch("stop_key")
    assert rig.state("failed")["message"] == texts_de.sentence("stop_key")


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
    assert rig.state("failed")["message"] == sentence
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
    import fake_link

    assert rig.state("failed", 4)["message"] == fake_link.sentence("session")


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


# ── the rows' way to the station ─────────────────────────────────────────────────────────────────────────────

def test_a_station_that_reads_nothing_holds_nobody_up(rig):
    """The pipe is full: whoever writes into it waits. The heartbeats and the readings do not."""
    held = threading.Event()
    rig.control.send = lambda event, **fields: held.wait(10)
    rig.link.link_state("ok", "ok", "ok")
    time.sleep(0.6)
    begun, heard = time.monotonic(), len(rig.joints)
    time.sleep(1.0)
    sent = [call for call in rig.link.calls if call.what == "heartbeat" and call.at > begun]
    held.set()
    assert len(sent) >= 18 and len(rig.joints) - heard > 40


def test_a_row_goes_out_when_something_of_it_is_new_and_only_then(rig):
    time.sleep(0.6)
    rows = len(rig.control.rows)
    time.sleep(1.5)
    assert len(rig.control.rows) == rows
    assert all(a != b for a, b in zip(rig.control.rows, rig.control.rows[1:]))


def test_every_name_the_bridge_asks_for_is_one_the_board_knows():
    """``runaway`` is a latch and ``runaway_torque_off`` its event: a word that is neither would never come (brief point 2)."""
    import bridge_rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge import activation, events, link_adapter, link_iface, torque

    latches, states = set(wire.BITS["latch"]), set(wire.ENUMS["kernel_state"])
    assert set(events.RUN_ENDS_WITH) | activation.NOT_OURS | torque.EXPLAINED <= latches
    assert torque.FAULTS | link_iface.MOVING | {"limp", "hold", "setpoint"} <= states
    assert torque.MAY_PASS | {events.NO_LEADER, "torque_off", "boot"} <= set(codes.BY_NAME)
    assert set(link_adapter._LATCH_OF.values()) == latches and set(link_adapter._LATCH_OF) <= set(codes.BY_NAME)
