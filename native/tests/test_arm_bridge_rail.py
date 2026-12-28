# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a message of the command rail becomes, and how a cloud run ends (spec C, C4-09, acceptances 3, 4, 4b, 4d; SPEC-B
§8.3, §8.6, §8.10; owner M18, R18). Every name of a latch or an event is taken from spec B's tables: a case with a word the
board never says would prove nothing."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
REPO = TOOLS.parents[2]
FIXTURE = json.loads((TOOLS.parent / "fixtures" / "rail_messages_v1.json").read_text("utf-8"))
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
import reference_paths  # noqa: E402
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
NAMES = ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
NEXT = [0.03, 0.87, 0.96, 0.0, -0.03, 0.33]


@pytest.fixture
def rig():
    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink(START)) as rig:
        yield rig.free()


@pytest.fixture
def board():
    """The same bridge over spec B's client, arm link and board."""
    from board_rig import Board
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge.link_adapter import LinkAdapter

    made = Board(START)
    adapter = LinkAdapter.from_connection(made.connection)
    asked: list = []
    for what in ("trajectory", "mode", "energise", "clear_latch", "setpoint", "torque_off"):
        def noted(*given, what=what, does=getattr(adapter, what)):
            # as the fake: no ``stops``, and whether somebody has stopped it or let go meanwhile
            asked.append((what, given[:{"energise": 0, "trajectory": 3, "mode": 1, "clear_latch": 1}.get(what)]))
            return does(*given)
        setattr(adapter, what, noted)
    adapter.asked = lambda *out: [call for call in list(asked) if call[0] not in out]
    adapter.close = made.close
    with Rig(adapter) as rig:
        rig.board = made
        yield rig.free()


def say(rig, *points, names=NAMES) -> None:
    from bridge_rig import message

    rig.server.rail.publish(message(points, names))


def rows(rig) -> list:
    return [given for what, given in rig.asked() if what == "setpoint"]


def a_run(rig):
    """A cloud run whose first message has reached the board."""
    rig.server.start_a_run()
    say(rig, (0, START), (1 / 30, NEXT))
    rig.until(lambda: rows(rig))
    rig.until(lambda: rig.bridge.readings.newest.state == "setpoint")
    return rig


def nothing_more(rig, before: list, for_s: float = 0.4) -> None:
    time.sleep(for_s)
    assert rig.asked()[len(before):] == []


# ── outside a cloud run ──────────────────────────────────────────────────────────────────────────────────────

def test_every_message_of_the_fixture_is_one_trajectory_as_it_was_published(rig):
    for entry in FIXTURE:
        before = len(rig.asked())
        points = [((point["time_from_start"]["sec"], point["time_from_start"]["nanosec"]), point["positions"])
                  for point in entry["points"]]
        say(rig, *points, names=entry["joint_names"])
        rig.until(lambda: len(rig.asked()) > before)
        (what, (names, handed, purpose)), = rig.asked()[before:]
        assert (what, names, purpose) == ("trajectory", entry["joint_names"], "program"), entry["producer"]
        assert handed == [(sec + nanosec * 1e-9, positions) for (sec, nanosec), positions in points]


def test_messages_reach_the_link_one_after_the_other_in_their_order(rig):
    rig.link.delay("trajectory", 0.02)
    for number in range(8):
        say(rig, (0.5, [number / 100, *START[1:]]))
    rig.until(lambda: len(rig.asked("energise")) == 8)
    assert [given[1][0][1][0] for _, given in rig.asked("energise")] == [number / 100 for number in range(8)]


@pytest.mark.parametrize("code", ["non_finite", "unknown_joints", "time_range", "bus_fault", "latched", "bad_mode", "link_stale",
                                  "traj_too_large"])
def test_a_refused_message_is_one_notice_and_shuts_the_rail(rig, code):
    """What its motion does then: ``test_arm_bridge_interrupted.py``."""
    from fake_link import sentence

    rig.link.answer("trajectory", code)
    for _ in range(3):
        say(rig, (0.5, START))
    assert len(rig.asked("energise", "mode", "stop_on_path")) == 1, "the answer is there when it is sent, and the other two went nowhere"
    said = f"{ours.PIECE_LOST_DE if code == 'link_stale' else sentence(code)}"
    assert rig.notices() == [ours.over(said)] and rig.state("failed")["message"] == ours.over(said)
    assert rig.bridge.rail.shut_de == ours.over(said)


def test_an_empty_message_is_nothing(rig):
    rig.link.answer("trajectory", "empty_trajectory")
    say(rig, (0.5, START))
    assert rig.notices() == [] and not rig.bridge.rail.shut_de


# ── a cloud run's messages ───────────────────────────────────────────────────────────────────────────────────

def test_one_point_is_one_setpoint(rig):
    """A row without a next one, at 0 and at the 1.5 periods of ``EDUBOTICS_INFERENCE_NEXT_ROW=0``: today's driver applies
    both at once."""
    a_run(rig)
    before = len(rows(rig))
    say(rig, (0, NEXT))
    say(rig, (0.05, START))
    rig.until(lambda: len(rows(rig)) == before + 2)
    assert rows(rig)[before:] == [(NEXT, None, 0.0), (START, None, 0.0)]
    assert rig.asked("energise", "setpoint") == [("mode", ("setpoint",))]


def test_two_points_are_one_setpoint_with_its_slope(rig):
    a_run(rig)
    (position, velocity, span), = rows(rig)
    assert position == START and span == 33_333_333 * 1e-9
    assert velocity == [(b - a) / span for a, b in zip(START, NEXT)]


@pytest.mark.parametrize("next_row, fps", [("1", 30), ("0", 30), ("1", 5)])
def test_what_the_node_s_own_converter_sends_is_one_setpoint(rig, monkeypatch, next_row, fps):
    """The real converter, with the variable a rig may carry (brief point 8), at the end of the queue as well."""
    import numpy as np
    from trajectory_msgs.msg import JointTrajectory
    from physical_ai_server.data_processing.data_converter import DataConverter

    monkeypatch.setenv("EDUBOTICS_INFERENCE_NEXT_ROW", next_row)
    converter = DataConverter()
    converter.set_action_duration_from_fps(fps)
    rig.server.start_a_run()
    for following in (np.array(NEXT, dtype=np.float32), None):
        made = converter.tensor_array2joint_msgs(np.array(START, dtype=np.float32), {"leader": JointTrajectory},
                                                 {"joint_order.leader": NAMES}, next_action=following)
        rig.server.rail.publish(made["leader"])
    rig.until(lambda: len(rows(rig)) == 2)
    assert all(position == pytest.approx(START) for position, _, _ in rows(rig))
    assert (rows(rig)[0][1] is not None) == (next_row == "1") and rows(rig)[1][1] is None
    assert rig.server.ends == []


def test_a_setpoint_is_built_by_name(rig):
    a_run(rig)
    order = [5, 2, 0, 4, 1, 3]
    say(rig, (0, [NEXT[at] for at in order]), names=[NAMES[at] for at in order])
    rig.until(lambda: len(rows(rig)) == 2)
    assert rows(rig)[-1] == (NEXT, None, 0.0)


@pytest.mark.parametrize("names", [NAMES[:5], [*NAMES, "joint6"], [*NAMES[:5], "gripper_joint_1"], [*NAMES[:5], "joint1"]])
def test_an_action_for_another_robot_ends_the_run_once(rig, names):
    ends_with_a_bad_action(rig, lambda: say(rig, (0, [0.1] * len(names)), names=names))


@pytest.mark.parametrize("points", [
    [(0, START), (0.03, NEXT), (0.06, START)], [(0.01, START), (0.04, NEXT)], [(0, START), (0, NEXT)], [],
    [(0, [math.nan, *START[1:]])], [(0, START), (0.03, [math.inf, *NEXT[1:]])], [(0, START[:5])]])
def test_a_malformed_inference_message_ends_the_run_once(rig, points):
    ends_with_a_bad_action(rig, lambda: say(rig, *points))


def ends_with_a_bad_action(rig, publish) -> None:
    a_run(rig)
    sent = len(rows(rig))
    publish()
    publish()
    rig.until(lambda: rig.server.ends)
    rig.until(lambda: rig.asked()[-1] == ("mode", ("hold",)))
    time.sleep(0.2)
    assert [(reason, how) for _, _, reason, how in rig.server.ends] == [(ours.CLOUD_BAD_ACTION_DE, "robot_error")]
    assert len(rows(rig)) == sent and rig.states[-1]["state"] == "active", "the arm is well"


def test_a_late_tick_message_after_the_end_is_dropped(rig):
    """Also the rows that waited while the link took its time, whoever gets the lock first."""
    a_run(rig)
    before = rig.asked()
    with rig.bridge.rail._lock:
        for _ in range(4):
            say(rig, (0, NEXT))
        rig.server._end_inference()
        time.sleep(0.15)
    rig.until(lambda: len(rig.asked()) > len(before))
    time.sleep(0.2)
    assert rig.asked()[len(before):] == [("mode", ("hold",))]
    say(rig, (0.5, START))
    rig.until(lambda: rig.asked()[-1][0] == "trajectory")


def test_a_row_that_comes_while_the_board_is_told_to_hold_is_dropped(rig):
    a_run(rig)
    before = rig.asked()
    begun = threading.Event()
    rig.link.meanwhile("mode", lambda: (begun.set(), time.sleep(0.3)))
    rig.server._end_inference()                  # which sends a row too, before it is over
    assert begun.wait(5)
    rig.until(lambda: rig.asked()[-1] == ("mode", ("hold",)))
    time.sleep(0.6)
    assert [asked for asked in rig.asked()[len(before):] if asked[0] != "setpoint"] == [("mode", ("hold",))]


def test_a_program_right_behind_the_end_of_a_cloud_run_moves_the_arm(rig):
    """Sooner than the watch looks, 20 times a second: in its setpoint mode the board would refuse it, and its motion would be over."""
    for _ in range(5):
        a_run(rig)
        before = rig.asked()
        rig.server._end_inference()
        say(rig, (0.2, START))
        assert [asked for asked in rig.asked()[len(before):] if asked[0] != "setpoint"][:2] == [
            ("mode", ("hold",)), ("trajectory", (NAMES, [(0.2, START)], "program"))]
        assert not rig.bridge.rail.shut_de
        rig.until(lambda: rig.bridge.readings.newest.state == "hold")


def test_a_program_in_the_moment_a_cloud_run_enters_the_setpoint_mode_and_ends_moves_the_arm(rig):
    sends = threading.Thread(target=lambda: say(rig, (0.2, START)))

    def meanwhile() -> None:
        rig.server._end_inference()
        sends.start()
        time.sleep(0.2)
    rig.link.meanwhile("mode", meanwhile)
    rig.server.start_a_run()
    say(rig, (0, START), (1 / 30, NEXT))
    rig.until(lambda: sends.ident is not None and not sends.is_alive())
    assert [asked for asked in rig.asked() if asked[0] in ("mode", "trajectory")] == [
        ("mode", ("setpoint",)), ("mode", ("hold",)), ("trajectory", (NAMES, [(0.2, START)], "program"))]
    assert not rig.bridge.rail.shut_de


def test_no_torque_on_goes_out_while_a_piece_is_handed_over(rig):
    """The board would stop the piece for it and say nothing. Of a limp arm: one that is held gets none."""
    from std_srvs.srv import SetBool

    rig.ready()
    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    rig.until(lambda: rig.bridge.readings.newest.state == "limp")
    asked = lambda: [what for what, _ in rig.asked()].count("energise")      # noqa: E731
    before, asks = asked(), threading.Thread(target=lambda: rig.bridge.power.now(rig.bridge.rail.generation, 5.0))
    with rig.bridge.rail._lock:                  # as ``at_once`` has it, until the answer is there and the piece has its number
        asks.start()
        time.sleep(0.5)
        assert asked() == before
    asks.join(10)
    assert asked() == before + 1


def test_a_piece_takes_a_number_and_stops_nobody(rig):
    """By the first a torque-on sees that one went out since it set out; by the second a press gets past a program."""
    rig.ready()
    rail, before = rig.bridge.rail, rig.bridge.rail.generation
    say(rig, (0.2, START))
    assert rail.generation > before
    assert rail.interrupted(since=before) != before


def test_a_cloud_run_does_not_take_the_arm_from_an_activation(rig):
    rig.bridge.rail.claim(rig.bridge.rail.generation)
    rig.server.start_a_run()
    say(rig, (0, START), (1 / 30, NEXT))
    (_, _, reason, *_), = rig.until(lambda: rig.server.ends)
    assert reason == ours.NOT_WHILE_ACTIVATING_DE and ("mode", ("setpoint",)) not in rig.asked()
    rig.bridge.rail.release()


@pytest.mark.parametrize("says_de", [ours.LEADER_BEGINS_DE, ours.LEADER_LEADS_DE], ids=["on the way to it", "behind it"])
def test_a_cloud_run_reads_that_the_leader_has_the_arm(rig, monkeypatch, says_de):
    """Its next row ends it with the leader's sentence, and never reaches the arm link."""
    if says_de == ours.LEADER_LEADS_DE:
        monkeypatch.setattr(rig.bridge.rail, "_leads", lambda: True)
    else:
        rig.bridge.rail.claim(rig.bridge.rail.generation, why_de=says_de)
    rig.server.start_a_run()
    say(rig, (0, START), (1 / 30, NEXT))
    (_, _, reason, *_), = rig.until(lambda: rig.server.ends)
    assert reason == says_de and ("mode", ("setpoint",)) not in rig.asked()


@pytest.mark.parametrize("arm_link_stands_s", [0.0, 0.85])
def test_a_refused_press_costs_a_cloud_run_nothing(rig, arm_link_stands_s):
    """Whatever time the look at the arm takes: the arm link stood still at the press, and the claim behind it ended the run."""
    rig.server.start_a_run()
    over = threading.Event()

    def drives() -> None:
        while not over.wait(1 / 30):
            say(rig, (0, START), (1 / 30, NEXT))
    driver = threading.Thread(target=drives)
    driver.start()
    try:
        rig.until(lambda: rig.bridge.rail.in_setpoint)
        if arm_link_stands_s:
            rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
            time.sleep(0.6)                                  # the last reading is too old to press by
            threading.Timer(arm_link_stands_s, lambda: rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))).start()
        answer = rig.activate()
        assert (answer.success, answer.message) == (False, ours.RUN_IS_ON_DE)
        time.sleep(0.3)
        assert rig.server.ends == [] and rig.server.on_inference
    finally:
        over.set()
        driver.join(10)


def test_a_cloud_run_that_the_link_ended_is_told_what_leads_out():
    """A run that is started anew ends at its first row: the rail is shut until an activation."""
    assert ours.CLOUD_ARM_LINK_LOST_DE == ours.over(ours.CLOUD_ARM_LINK_LOST_DE)


def test_a_board_that_does_not_answer_the_hold_is_asked_again(rig):
    """In the setpoint mode it refuses every trajectory: the next program would find an arm that never moves."""
    a_run(rig)
    rig.link.answer("mode", "busy", "busy")
    rig.server._end_inference()
    rig.until(lambda: [given for what, given in rig.asked() if what == "mode"] == [("setpoint",), *[("hold",)] * 3])
    nothing_more(rig, rig.asked())


# ── the ends the board decides ───────────────────────────────────────────────────────────────────────────────

LATCHES = sorted(wire.BITS["latch"])
IN_A_RUN = sorted(set(LATCHES) - {"link_lost", "teleop_lost", "restart_hold"})   # the first two belong to other modes


def nothing_but_the_stop(rig, before: list) -> None:
    """The card says that the robot is not activated, and so does the board hear it (``Rail.take_back``)."""
    time.sleep(0.4)
    after = rig.asked()
    assert after[:len(before)] == before and set(after[len(before):]) == {("stop_on_path", ())}


def ended_once(rig, reason_de: str, begun: float, before: list) -> None:
    rig.until(lambda: rig.server.ends)
    at, thread, reason, how = rig.server.ends[0]
    assert at - begun < 1.0 and thread.startswith("ThreadPoolExecutor")
    assert (reason, how) == (reason_de, "robot_error")
    nothing_but_the_stop(rig, before)            # no setpoint, no mode, no clear_latch, and nothing of the tick's last row
    assert len(rig.server.ends) == 1 and reason_de in rig.notices()


def test_a_setpoint_lost_latch_ends_the_cloud_run_once_in_german(rig):
    a_run(rig)
    time.sleep(0.2)
    before, begun = rig.asked(), time.monotonic()
    rig.link.latch("setpoint_lost")
    ended_once(rig, ours.CLOUD_ARM_LINK_LOST_DE, begun, before)
    assert rig.state("failed")["message"] == ours.over(texts_de.sentence("setpoint_lost"))
    rig.link.latch("setpoint_lost")
    nothing_but_the_stop(rig, before)
    assert len(rig.server.ends) == 1


def test_an_arm_link_that_is_gone_ends_the_cloud_run_once(rig):
    a_run(rig)
    before, begun = rig.asked(), time.monotonic()
    rig.link.die()
    ended_once(rig, ours.CLOUD_ARM_LINK_LOST_DE, begun, before)
    assert rig.state("failed")["message"] == ours.over(texts_de.sentence("armlink_gone"))
    rig.row(follower_state="absent", follower_code="armlink_gone", follower_message=texts_de.sentence("armlink_gone"))


def test_a_board_that_is_gone_ends_the_cloud_run_once(rig):
    """Its cable is out: whatever it latched nobody hears before it is back, and until then the page would say „läuft“."""
    a_run(rig)
    before, begun = rig.asked(), time.monotonic()
    rig.link.link_state("lost", "absent", "no_board")
    ended_once(rig, ours.CLOUD_ARM_LINK_LOST_DE, begun, before)
    assert rig.state("failed")["message"] == ours.over(texts_de.sentence("no_board"))


@pytest.mark.parametrize("latch", IN_A_RUN)
@pytest.mark.parametrize("lost", ["nothing", "the event"])
def test_any_latch_in_setpoint_ends_the_cloud_run_once(rig, latch, lost):
    import fake_link

    event = fake_link.EVENT_OF.get(latch, latch)
    assert codes.BY_NAME[event].kind == "event"
    a_run(rig)
    before, begun = rig.asked(), time.monotonic()
    rig.link.latch(latch, event=lost != "the event")
    own = {"setpoint_lost": ours.CLOUD_ARM_LINK_LOST_DE}
    said = fake_link.sentence(event) if lost == "nothing" else rig.link.latch_sentence(latch)
    ended_once(rig, own.get(latch, ours.over(said)), begun, before)
    assert rig.state("failed")["message"] == ours.over(said)


@pytest.mark.parametrize("holding", [True, False])
def test_a_board_that_restarts_ends_the_cloud_run_once(rig, holding):
    a_run(rig)
    before, begun = rig.asked(), time.monotonic()
    rig.link.restart(holding)
    ended_once(rig, ours.ARM_BOARD_RESTARTED_DE, begun, before)
    rig.until(lambda: rig.states[-1]["message"] == (texts_de.sentence("restart_hold") if holding else ours.ARM_BOARD_RESTARTED_DE))


def test_a_latch_while_the_board_is_asked_for_its_mode_ends_the_run_and_nothing_hangs(rig):
    """The answer and the event come on one thread: whoever waits for the one must not hold up the other."""
    rig.link.meanwhile("mode", lambda: rig.link.latch("stop_key"))
    rig.server.start_a_run()
    begun = time.monotonic()
    say(rig, (0, START))
    rig.until(lambda: rig.server.ends)
    assert time.monotonic() - begun < 1.9, "a request is given up after two seconds, and this one was not"
    time.sleep(0.5)
    assert rows(rig) == [] and len(rig.server.ends) == 1


def test_a_latch_right_behind_the_board_s_yes_sends_no_row(rig):
    rig.link.meanwhile("mode", lambda: rig.link.latch("stop_key"))
    rig.link.answer("mode", "ok")
    rig.server.start_a_run()
    say(rig, (0, START))
    rig.until(lambda: rig.server.ends)
    time.sleep(0.5)
    assert rows(rig) == [] and len(rig.server.ends) == 1


def test_a_latch_after_the_tier_s_stop_ends_nothing(rig):
    """The heartbeats are over, so the board latches in the middle of a run; the node's own end is under way."""
    a_run(rig)
    rig.context.try_shutdown()
    rig.bridge.rail.interrupted("a reason")
    assert rig.server.ends == []


def test_a_run_that_starts_on_a_latched_board_ends_at_once_and_one_after_an_activation_works(rig):
    from bridge_rig import HOME

    rig.link.latch("stop_key")
    rig.state("failed")
    rig.server.start_a_run()
    say(rig, (0, START))
    rig.until(lambda: rig.server.ends)
    assert rig.server.ends[0][2:] == (texts_de.sentence("stop_key"), "robot_error") and rows(rig) == []
    begun = len(rig.asked())
    assert rig.activate().success
    rig.state("active")
    since = rig.asked()[begun:]
    assert [what for what, _ in since] == ["clear_latch", "trajectory"] and since[0][1] == (("stop_key",),)
    rig.server.start_a_run()
    say(rig, (0, HOME))
    rig.until(lambda: rows(rig) == [(HOME, None, 0.0)])


def test_the_end_belongs_to_its_run_and_not_to_the_next(rig):
    """The default group was busy, the student stopped and started again: the late timer finds another run."""
    a_run(rig)
    held = threading.Event()
    rig.server.create_timer(0.001, lambda: held.wait(5) and None)
    time.sleep(0.05)
    say(rig, (0, START[:5]))
    rig.until(lambda: rig.bridge.rail._over is not None)
    sent = len(rows(rig))
    say(rig, (0, NEXT))
    time.sleep(0.1)
    assert len(rows(rig)) == sent, "it is over, whether or not the node came to say so"
    rig.server._end_inference("", "robot_stop")
    rig.server.start_a_run()
    held.set()
    time.sleep(0.3)
    assert [how for *_, how in rig.server.ends] == ["robot_stop"] and rig.server._cloud_run is not None
    say(rig, (0, NEXT))
    rig.until(lambda: rows(rig)[-1] == (NEXT, None, 0.0))


# ── against spec B's own client, arm link and board ──────────────────────────────────────────────────────────

def test_the_arm_follows_the_rows_and_their_slope(board):
    a_run(board)
    before = board.board.writes()
    step = [0.01, 0.01, -0.01, 0.01, 0.01, 0.01]
    for number in range(1, 16):
        row = [a + number * b for a, b in zip(START, step)]
        say(board, (0, row), (1 / 30, [a + b for a, b in zip(row, step)]))
        time.sleep(1 / 30)
    last = [a + 16 * b for a, b in zip(START, step)]       # the last row runs along its slope to the next one
    board.until(lambda: board.board.goals() == pytest.approx(last, abs=0.004))
    assert board.board.writes() - before > 15 * 6 * 2, "the board goes from one row to the next in steps of its own"
    assert board.server.ends == []


def test_a_model_at_5_fps_still_moves_the_arm(board):
    """Spec B sends such a row as a rest frame; the bridge hands its slope over and drops nothing."""
    a_run(board)
    dropped = board.board.link.stats["sp_slope_dropped"]
    for number in range(1, 5):
        row = [a + number * 0.03 for a in START]
        say(board, (0, row), (0.2, [a + 0.03 for a in row]))
        begun = time.monotonic()                 # a simulated board on a loaded PC falls behind
        board.until(lambda: board.board.goals() == pytest.approx(row, abs=0.002))
        time.sleep(max(0.0, begun + 0.2 - time.monotonic()))
    assert board.board.link.stats["sp_slope_dropped"] == dropped + 4
    assert all(velocity is not None and span == pytest.approx(0.2) for _, velocity, span in rows(board)[1:])


def test_a_joint_beyond_its_limit_is_clamped(board):
    a_run(board)
    beyond = [1.5708 + 0.01, *NEXT[1:]]
    say(board, (0, beyond))
    board.until(lambda: board.board.goals() == pytest.approx([1.5708, *NEXT[1:]], abs=0.002))
    time.sleep(0.2)
    assert board.board.goals() == pytest.approx([1.5708, *NEXT[1:]], abs=0.002), "and there it stays"
    assert rows(board)[-1][0] == beyond and board.server.ends == []


def test_a_fifteen_second_gap_latches_nothing(board):
    a_run(board)
    time.sleep(0.3)
    goals, writes, before = board.board.goals(), board.board.writes(), board.asked()
    time.sleep(15.0)
    assert board.board.goals() == goals and board.asked() == before
    assert board.bridge.readings.newest.state == "setpoint" and not board.bridge.readings.newest.latches
    say(board, (0, NEXT))
    board.until(lambda: board.board.goals() == pytest.approx(NEXT, abs=0.002))
    assert board.board.writes() > writes
    board.server._end_inference()
    board.until(lambda: board.asked()[-1] == ("mode", ("hold",)))
    board.until(lambda: board.bridge.readings.newest.state == "hold")
    assert [given for what, given in board.asked() if what == "mode"] == [("setpoint",), ("hold",)]


def test_the_real_board_s_own_ends_end_the_run(board):
    a_run(board)
    board.board.press_the_key()
    time.sleep(0.2)
    board.board.press_the_key(False)
    board.until(lambda: board.server.ends)
    assert board.server.ends[0][2] == texts_de.sentence("stop_key")
    assert board.state("failed")["message"] == texts_de.sentence("stop_key")
    time.sleep(0.2)                              # the board counts the key's way up as well
    assert board.activate().success
    board.state("active")
    board.server.start_a_run()
    say(board, (0, [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]))
    board.until(lambda: board.bridge.readings.newest.state == "setpoint")
    board.board.restart()
    board.until(lambda: len(board.server.ends) == 2)
    assert board.server.ends[1][2] == ours.ARM_BOARD_RESTARTED_DE
    board.until(lambda: board.states[-1]["message"] == texts_de.sentence("restart_hold"))


def test_the_node_still_has_what_the_bridge_calls_and_reads():
    """Private names of the node's: a rename there would end no run and say nothing."""
    tree = ast.parse(Path(reference_paths.abspath(reference_paths.SERVER_NODE)).read_text("utf-8"))
    methods = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    end = methods["_end_inference"]
    assert [argument.arg for argument in end.args.args] == ["self", "reason_de", "end_reason", "publish"]
    text = ast.unparse(end)
    assert "self._cloud_run = None" in text and "self.on_inference = False" in text
    assert any(isinstance(node, ast.Assign) and ast.unparse(node) == "self.on_inference = True"
               for node in ast.walk(methods["start_cloud_inference_callback"]))
    status = ast.parse(Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE), "communication", "communicator.py")
                       .read_text("utf-8"))
    publish, = [node for node in ast.walk(status) if isinstance(node, ast.FunctionDef) and node.name == "publish_status"]
    assert [argument.arg for argument in publish.args.args] == ["self", "status"]
