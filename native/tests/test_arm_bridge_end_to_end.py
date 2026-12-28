# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The whole way: a page, the real robot tier in its own process, spec B's client and arm link, spec B's firmware core on a
simulated arm (spec C, C4-09, acceptance 13). Here is what no part shows alone: a tier that freezes, dies or hangs."""

from __future__ import annotations

import json
import multiprocessing
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import family  # noqa: E402
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
from real_tier import RealTier  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402

pytestmark = pytest.mark.stack
START = (0.9, 1.3, 1.3, 0.5, 0.5, 0.3)
HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


@pytest.fixture
def arm(tmp_path):
    """``arm.tier``, ready and with its arm under power, on ``arm.board``; ``arm(before)`` starts it."""
    from board_rig import Board

    class Arm:
        board = tier = None

        def __call__(self, before: str = "", first=lambda: None, waits: bool = True) -> "Arm":
            self.board = Board(START)
            first()
            self.tier = RealTier(self.board.connection, tier_environment(tmp_path), before=before).__enter__()
            if waits:
                self.tier.until(lambda: self.kernel()["torque_mask"] == 0x3F)
            return self

        def kernel(self) -> dict:
            with self.board.held():
                self.board.port._run_due()       # it lives on when nobody reads from it any more
                return self.board.softboard.view()

        def heartbeats(self) -> int:
            with self.board.held():
                return sum(frame[1] == "HEARTBEAT" for frame in self.board.softboard.host_frames)

        def activated(self) -> "Arm":
            assert self.tier.call("/edubotics/activate")["success"]
            self.tier.state("active")
            return self

        def on_its_way(self) -> "Arm":
            """In the first third of a glide of three seconds."""
            assert self.tier.call("/edubotics/activate")["success"]
            self.tier.until(lambda: self.kernel()["state_name"] == "moving")
            time.sleep(0.3)
            return self

        def freezes(self, seconds: float) -> None:
            with family.standing_still(self.tier.process.pid):
                time.sleep(seconds)
    made = Arm()
    yield made
    if made.tier is not None:
        made.tier.__exit__()
    if made.board is not None:
        made.board.close()


def test_a_student_s_press_brings_the_real_arm_home(arm):
    arm()
    tier, board = arm.tier, arm.board
    assert tier.state("idle")["required"] is True
    assert board.goals() == pytest.approx(START, abs=0.01), "under power, and where it lay"
    numbers = [tier.ask("/edubotics/activate") for _ in range(3)]
    answers = [tier.answered(number) for number in numbers]
    assert sorted(answer["success"] for answer in answers) == [False, False, True]
    assert tier.state("active")["message"] == "Der Roboter ist aktiv."
    assert board.goals() == pytest.approx(HOME, abs=0.002)
    tier.until(lambda: tier.said("arm_state")[-1]["torqued"])     # its servos are read apart, and on a full PC a little later
    row = tier.said("arm_state")[-1]
    assert (row["follower_state"], row["follower_code"], row["leader_state"], row["torqued"]) == ("ok", "ok", "absent", True)
    assert tier.call("/v1/set_torque", data=False)["success"]
    tier.until(lambda: arm.kernel()["torque_mask"] == 0)
    assert not any("Traceback" in line for line in tier.log), tier.log[-40:]


def test_a_tier_that_stalls_for_less_than_a_second_stops_nothing(arm):
    arm().on_its_way().freezes(0.5)
    time.sleep(0.3)
    assert (arm.kernel()["latch"], arm.kernel()["state_name"]) == (0, "moving")
    assert arm.tier.state("active")["message"] == "Der Roboter ist aktiv."
    assert arm.board.goals() == pytest.approx(HOME, abs=0.002)


def test_a_tier_that_stalls_for_longer_stops_the_arm_and_needs_a_new_activation(arm):
    arm().on_its_way().freezes(1.6)
    assert arm.tier.state("failed")["message"] == ours.over(texts_de.sentence("link_lost"))
    arm.tier.until(lambda: ours.over(texts_de.sentence("link_lost")) in arm.tier.notices())
    stands = arm.board.goals()
    time.sleep(0.5)
    assert arm.board.goals() == stands != pytest.approx(HOME, abs=0.1) and arm.kernel()["torque_mask"] == 0x3F
    arm.activated()
    assert arm.kernel()["latch"] == 0 and arm.board.goals() == pytest.approx(HOME, abs=0.002)


@pytest.mark.parametrize("moment_s, stood_s", [(0.3, 1.4), (0.9, 3.0)])
def test_a_playback_does_not_go_on_by_itself_when_the_tier_or_the_whole_pc_had_stood_still(arm, moment_s, stood_s):
    """As a PC that sleeps. The board ends the piece it has and holds: it latches only what still moves after a second."""
    from goals import Goals, sweep

    arm().activated()
    goals = Goals(arm.board.arm, arm.board.port.lock)
    since = goals.now()
    assert arm.tier.call("/workshop/replay", name="", speed=1.0, points_json=json.dumps(sweep(20)))["success"]
    arm.tier.until(lambda: goals.moves(since))
    time.sleep(1.0 + moment_s)
    since = goals.now()
    arm.freezes(stood_s)
    begun = goals.now()
    assert ours.over(texts_de.sentence("link_lost")) == arm.tier.state("failed")["message"]
    time.sleep(3.0)
    assert goals.moves(begun) == [] and goals.largest_step(since) < 0.03, "it went on by itself"
    arm.activated()
    assert arm.board.goals() == pytest.approx(HOME, abs=0.002)


def test_a_tier_that_stalls_while_the_arm_stands_latches_nothing(arm):
    arm().activated()
    arm.freezes(2.5)
    time.sleep(0.5)
    assert arm.kernel()["latch"] == 0 and arm.tier.state("active")


def test_a_tier_that_dies_in_a_motion_leaves_an_arm_that_stops_and_holds(arm):
    arm().on_its_way().tier.dies()
    died = time.monotonic()
    while arm.kernel()["state_name"] != "hold":
        assert time.monotonic() - died < 3.5
        time.sleep(0.01)
    assert arm.kernel()["torque_mask"] == 0x3F, "it holds: nobody is told to catch it yet"
    end = time.monotonic() + 10
    while arm.board.ended is None:
        assert time.monotonic() < end
        time.sleep(0.01)
    assert arm.board.ended == 0, "its arm link goes with it"


def test_the_heartbeats_end_with_the_stop_although_the_node_hangs(arm):
    """``Supervisor``'s docstring asked for this: the host is dead, the tier was told to end, and its node hangs in what it
    does last. The board's five minutes begin at the stop."""
    arm(before="from edubotics_runtime.node import Node\nimport time\nhangs = [6]\nNode.destroy_node = lambda self: hangs and time.sleep(hangs.pop())")
    arm.activated()
    arm.tier.parent.send("shutdown")
    time.sleep(0.5)
    sent = arm.heartbeats()
    time.sleep(2.0)
    assert arm.tier.process.poll() is None, "it hangs"
    assert arm.heartbeats() == sent and arm.kernel()["torque_mask"] == 0x3F
    assert arm.tier.process.wait(60) == 0


@pytest.mark.parametrize("what", ["a playback", "the way home"])
def test_the_end_of_the_environment_in_a_movement_stops_the_arm_and_leaves_no_latch(arm, what):
    """A stop, and no lost connection: that is what the next start would tell the student of a board that had to stop by itself."""
    from goals import Goals, sweep

    arm().activated()
    goals = Goals(arm.board.arm, arm.board.port.lock)
    since = goals.now()
    if what == "a playback":
        assert arm.tier.call("/workshop/replay", name="", speed=1.0, points_json=json.dumps(sweep(20)))["success"]
    else:
        assert arm.tier.call("/workshop/jog", mode="joint", index=0, delta=1.2, duration_s=2.0)["success"]
        since = goals.now()
        assert arm.tier.call("/edubotics/activate")["success"]
    arm.tier.until(lambda: goals.moves(since))
    time.sleep(0.5)
    since, asked = goals.now(), arm.board.arm.clock.now_us / 1e6
    arm.tier.parent.send("shutdown")
    end = time.monotonic() + 3.0
    while time.monotonic() < end:
        arm.kernel()
        time.sleep(0.01)
    assert arm.tier.process.wait(60) == 0
    assert (arm.kernel()["state_name"], arm.kernel()["latch"]) == ("hold", 0)
    assert all(moved - asked < 0.5 for moved in goals.moves(since))


def test_a_board_that_restarts_under_the_real_tier_is_said_and_activated_again(arm):
    arm().activated()
    arm.board.restart()
    arm.tier.until(lambda: arm.tier.state("failed")["message"] == texts_de.sentence("restart_hold"))
    assert ours.ARM_BOARD_RESTARTED_DE not in arm.tier.notices()
    arm.activated()
    assert arm.kernel()["latch"] == 0


def test_a_servo_without_its_cable_is_named_and_heals_by_itself(arm):
    def unplugged() -> None:
        arm.board.silence(3)
        arm.board.restart()
    arm(first=unplugged, waits=False)
    tier = arm.tier
    sentence = tier.until(lambda: (now := tier.state("failed"))["message"].startswith("[FEHLER] Servo") and now)["message"]
    assert "[3]" in sentence
    row = tier.until(lambda: (now := tier.said("arm_state")[-1])["follower_message"] and now)
    assert (row["follower_state"], row["follower_message"], row["torqued"]) == ("ok", sentence, None)
    refused = tier.call("/edubotics/activate")
    assert (refused["success"], refused["message"]) == (False, sentence)
    arm.board.silence(3, False)
    tier.until(lambda: arm.kernel()["torque_mask"] == 0x3F, 20)
    assert tier.state("idle")
    arm.activated()


def test_without_an_arm_the_tier_is_up_and_says_why(tmp_path):
    """On Windows as well: spec B's own process, on a PC no arm is plugged into."""
    from test_station_children import WithoutABoard, started_arm_link

    started, ours_ = started_arm_link(WithoutABoard(tmp_path))
    with started, RealTier(ours_, tier_environment(tmp_path)) as tier:
        sentence = texts_de.sentence("no_board")
        row = tier.until(lambda: tier.said("arm_state") and tier.said("arm_state")[-1])
        assert (row["follower_state"], row["follower_code"], row["follower_message"]) == ("absent", "no_board", sentence)
        answer = tier.call("/edubotics/activate")
        assert (answer["success"], answer["message"]) == (False, sentence)
        started.process.kill()
        gone = texts_de.sentence("armlink_gone")
        tier.until(lambda: tier.said("arm_state")[-1]["follower_message"] == gone)
