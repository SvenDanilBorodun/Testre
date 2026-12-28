# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the robot tier says of its arm to the station: ``held``, ``torqued``, ``follower_state``, and that it never falls silent
(spec C, C4-09 and C4-08b; the table is ``edubotics_station/arm_watch.py``'s). The station counts an arm as held only while a
tier has said so lately, so a word too many hides a falling arm and a word too few warns beside a sound one."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
import fake_link  # noqa: E402
from edubotics_station.arm_watch import WORD_S  # noqa: E402

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]


@pytest.fixture
def rig():
    from bridge_rig import Rig

    with Rig(fake_link.FakeLink(START)) as rig:
        rig.said = []                            # (when, the row), for every line
        send = rig.control.send
        rig.control.send = lambda event, **fields: (rig.said.append((time.monotonic(), fields)), send(event, **fields))
        rig.ready()
        rig.row(held=True, torqued=True, follower_state="ok")
        rig.said.clear()                         # until its first reading a start says, rightly, that nobody knows
        yield rig


def changes(rig, within_s: float, **wanted) -> dict:
    begun = time.monotonic()
    row = rig.row(**wanted)
    assert time.monotonic() - begun < within_s, wanted
    return row


def test_an_arm_that_stands_is_held_for_as_long_as_it_stands(rig):
    """And said so, although nothing is new."""
    time.sleep(6.0)
    moments = [at for at, _ in rig.said]
    assert [(at - moments[0], row["held"], row["torqued"]) for at, row in rig.said if not (row["held"] is True and row["torqued"] is True)] == []
    assert max(b - a for a, b in zip(moments, [*moments[1:], time.monotonic()])) < WORD_S / 2


def test_an_arm_is_held_while_a_program_moves_it_and_while_a_student_guides_it(rig):
    from std_srvs.srv import SetBool

    from bridge_rig import message

    rig.free().server.rail.publish(message([(1.5, [0.5, *START[1:]])]))
    rig.until(lambda: rig.bridge.readings.newest.state == "moving")
    time.sleep(1.2)
    rig.call(SetBool, "/v1/set_torque", data=False)
    changes(rig, 1.0, torqued=False)
    assert all(row["held"] is True for _, row in rig.said), "a limp arm is held as well: nobody lets go of it"


def test_the_board_s_own_word_counts_and_not_what_was_sent(rig):
    """The node's sensor loop stands still, so no heartbeat goes out: the board says it after a second, and so does the row."""
    rig.server.sees = False
    row = changes(rig, 2.5, held=False)
    assert row["follower_state"] == "ok" and row["torqued"] is True, "it stands, and nobody holds it"
    rig.server.sees = True
    changes(rig, 1.5, held=True)


def test_the_row_is_no_older_than_the_board_s_second(rig):
    """Neither half may be: the last heartbeat that was sent, and the last thing that came."""
    from edubotics_robot.arm_bridge import bridge

    held = rig.bridge.holds
    assert held() and bridge.HELD_S == 1.0
    now = time.monotonic()
    for sent, came, holds in ((0.9, 0.0, True), (1.1, 0.0, False), (0.0, 1.1, False), (0.0, 0.9, True)):
        real, heard = rig.bridge.heartbeat, rig.link.heard_at
        rig.bridge.heartbeat = type("Beat", (), {"last": time.monotonic() - sent})()
        rig.link.heard_at = lambda came=came: time.monotonic() - came
        try:
            assert held() is holds, (sent, came)
        finally:
            rig.bridge.heartbeat, rig.link.heard_at = real, heard
    assert time.monotonic() - now < 0.9, "all of it within one second, or the numbers above say nothing"


def test_heartbeats_that_do_not_arrive_hold_nothing(rig):
    """The arm link takes them and the board gets none: a word that went by what was handed over would be a wish."""
    beat = rig.link.heartbeat
    rig.link.heartbeat = lambda age: True
    changes(rig, 2.5, held=False)
    assert rig.bridge.heartbeat.last is not None and time.monotonic() - rig.bridge.heartbeat.last < 0.5
    rig.link.heartbeat = beat
    changes(rig, 1.5, held=True)


def test_an_arm_with_a_silent_servo_is_still_held(rig):
    """No whole reading comes, so no word of the board's either; it lives, its health line comes and the heartbeats go."""
    rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
    changes(rig, 2.5, torqued=None)
    time.sleep(2.0)
    assert rig.control.rows[-1]["held"] is True and rig.control.rows[-1]["follower_state"] == "ok"
    rig.server.sees = False
    changes(rig, 2.5, held=False)


def test_an_arm_link_that_stands_still_holds_nothing(rig, monkeypatch):
    """The process lives, its pipe takes the heartbeats, and nothing comes from it any more: neither a reading nor a word that
    the link is gone."""
    stuck = threading.Event()
    rig.link._todo.put(lambda: stuck.wait(20))
    try:
        row = changes(rig, 2.5, held=False, torqued=None)
        assert row["follower_state"] == "ok"
    finally:
        stuck.set()
    changes(rig, 2.5, held=True, torqued=True)


@pytest.mark.parametrize("follower, code", [("connecting", "session"), ("lost", "board_gone_silent"), ("absent", "no_board")])
def test_a_board_that_is_gone_is_said_at_once(rig, follower, code):
    from edubotics_boardproto import codes

    rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
    rig.link.link_state(follower, "absent", code if code in codes.BY_NAME else "no_board")
    changes(rig, 0.4, held=False, follower_state=follower)
    rig.link.link_state("ok", "absent", "ok")
    rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))
    changes(rig, 1.5, held=True, follower_state="ok")


def test_it_speaks_from_the_connection_until_its_process_ends():
    """Before there is a node, for the import of the node's file takes seconds; and after the stop, while a recording is
    finalized: then that nobody holds the arm any more."""
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge import events

    said: list = []
    rig = Rig(fake_link.FakeLink(START, state="hold"), node_after_s=events.SAID_S + 0.7)
    rig.control.send = lambda event, **fields: said.append((time.monotonic(), fields))
    connected = time.monotonic()
    with rig:
        before = [row for at, row in said if at < rig.node_at]
        assert said[0][0] - connected < 0.5 and len(before) >= 3 and not any(row["held"] for row in before)
        assert before[-1]["torqued"] is True, "held since the environment before, and nobody beats yet"
        rig.until(lambda: said[-1][1]["held"])
        rig.context.try_shutdown()
        stopped = time.monotonic()
        while said[-1][1]["held"]:
            assert time.monotonic() - stopped < 2.5
            time.sleep(0.01)
        rows = len(said)
        time.sleep(events.SAID_S + 0.7)
        assert len(said) > rows and not any(row["held"] for _, row in said[rows:])


def test_what_was_announced_and_did_not_come_is_taken_back(rig):
    from std_srvs.srv import SetBool

    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    changes(rig, 1.0, torqued=False)
    before = len(rig.said)
    rig.link.answer("energise", "wrongway")
    assert not rig.call(SetBool, "/v1/set_torque", data=True).success
    changes(rig, 1.0, torqued=False)
    assert [row["torqued"] for _, row in rig.said[before:]][0] is True


def test_no_torque_comes_on_that_nobody_holds(rig):
    """The board lets go of an arm nobody beats for: it would come stiff and fall five minutes later."""
    from edubotics_robot import texts_de as ours
    from std_srvs.srv import SetBool

    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    changes(rig, 1.0, torqued=False)
    rig.server.sees = False
    changes(rig, 2.5, held=False)
    before = len(rig.said)
    answer = rig.call(SetBool, "/v1/set_torque", data=True)
    assert (answer.success, answer.message) == (False, ours.STATION_SILENT_DE)
    assert sum(call.what == "energise" for call in rig.link.calls) == 1
    time.sleep(1.2)
    assert not [row for _, row in rig.said[before:] if row["torqued"]], "nor is it announced"


def test_the_real_board_says_it_and_takes_an_off_beside_a_lost_torque_on():
    from board_rig import Board
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge.link_adapter import LinkAdapter
    from std_srvs.srv import SetBool

    board = Board(START)
    adapter = LinkAdapter.from_connection(board.connection)
    adapter.close = board.close
    with Rig(adapter) as rig:
        rig.row(held=True, torqued=True)
        rig.server.sees = False
        changes(rig, 3.0, held=False)
        rig.server.sees = True
        changes(rig, 2.0, held=True)
        board.silence(3)
        changes(rig, 3.0, torqued=None)
        time.sleep(2.0)
        assert rig.control.rows[-1]["held"] is True, "the board's health line comes without a whole reading"
        board.silence(3, False)
        changes(rig, 4.0, torqued=True, held=True)
        assert rig.call(SetBool, "/v1/set_torque", data=False).success
        board.lose("energise")
        asks = threading.Thread(target=rig.call, args=(SetBool, "/v1/set_torque"), kwargs={"data": True})
        asks.start()
        rig.until(lambda: rig.bridge.power._asking.locked())
        time.sleep(0.2)
        begun = time.monotonic()
        assert rig.call(SetBool, "/v1/set_torque", data=False).success and time.monotonic() - begun < 1.0
        asks.join(10)
        time.sleep(0.5)
        with board.held():
            assert [servo.output() for servo in board.arm.servos] == [False] * 6
