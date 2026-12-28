# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``/leader/action`` and ``/edubotics/teleop_state``: what the hand did and whether the arm follows it (spec C, C5-01;
SPEC-B §8.7), from the arm link's callbacks to the recorder's rings, over the engine's own runtime."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
import sys
import threading
import time
import types

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)

pytestmark = pytest.mark.stack
START = (0.0, 0.9, 0.9, 0.0, 0.0, 0.3)
NAMES = ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]
V1 = {"camera_topic_list": [], "joint_topic_list": ["follower:/joint_states", "leader:/leader/joint_trajectory"],
      "leader_action_topic": ["/leader/action"], "engine_stamped_sources": ["follower", "leader"]}


@pytest.fixture
def said():
    """The bridge's part alone; what it publishes, by topic."""
    import bridge_rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge import leader_action
    from edubotics_robot.arm_bridge.link_iface import LeaderReading, LinkState, Teleop

    class Said(leader_action.LeaderAction):
        def __init__(self) -> None:
            super().__init__()
            self.out: dict = {leader_action.TOPIC: [], leader_action.STATE_TOPIC: []}
            self.attach(types.SimpleNamespace(create_publisher=lambda _kind, topic, _qos: topic),
                        lambda topic, message: self.out[topic].append(message))

        def link(self, leader: str, follower: str = "ok", code: str = "ok") -> None:
            self.on_link_state(LinkState(follower, leader, code))

        def teleop(self, state: str, code: str = "ok") -> None:
            self.on_teleop_state(Teleop(state, code))

        def reads(self, asked: float = 100.0, took: float = 0.002, whole: bool = True, position=START) -> list:
            self.on_leader(LeaderReading(asked, asked + took, whole, position))
            return self.out[leader_action.TOPIC]

        def state(self) -> dict:
            return json.loads(self.out[leader_action.STATE_TOPIC][-1].data)
    return Said()


def follows(said):
    said.link("ok")
    said.teleop("on")
    return said


def test_the_action_is_the_reading_and_its_time_the_middle(said):
    message, = follows(said).reads(asked=123456.001, took=0.003, position=(9.0, 0.9, 0.9, 0.0, 0.0, 0.3))
    assert message.joint_names == NAMES
    assert [list(point.positions) for point in message.points] == [[9.0, 0.9, 0.9, 0.0, 0.0, 0.3]], "no clamp"
    assert message.header.stamp.sec + message.header.stamp.nanosec * 1e-9 == pytest.approx(123456.0025, abs=1e-6)


@pytest.mark.parametrize("state", ["off", "prepared", "lost"])
def test_a_hand_that_moves_no_arm_leads_nobody(said, state):
    said.link("ok")
    said.teleop(state)
    assert said.reads() == []


def test_a_reading_with_a_servo_missing_goes_nowhere(said):
    """``action_rad`` has NaN there; one in the action column spoils the statistics of the whole dataset."""
    assert follows(said).reads(whole=False, position=(0.0, math.nan, 0.9, 0.0, 0.0, 0.3)) == []
    assert said.left_out == 1


@pytest.mark.parametrize("took", [0.002, 0.128, 2.5])
def test_every_reading_says_how_sure_its_time_is(said, took):
    """Half of what the answer took, also after a stand-still of the arm link: the recorder judges by it."""
    message, = follows(said).reads(took=took)
    half = message.points[0].time_from_start
    assert half.sec + half.nanosec * 1e-9 == pytest.approx(took / 2, abs=1e-6)
    assert said.left_out == 0


def test_a_slow_answer_is_worth_more_than_the_one_before_it():
    """Why none is left out for it. Two readings, one question after the other; the second took long and was true at any moment
    between its question and its answer. For no frame that would get it is it further away than the first one is."""
    dice = random.Random(20261225)
    for _ in range(20_000):
        first_answered = dice.uniform(0.0, 1.0)
        asked = first_answered + dice.uniform(0.0, 0.02)
        answered = asked + dice.choice([dice.uniform(0.0, 0.15), dice.uniform(0.0, 3.0)])
        frame = (asked + answered) / 2 + dice.uniform(0.0, 0.3)
        true = dice.uniform(asked, answered)
        assert abs(frame - true) <= frame - first_answered + 1e-12


def test_the_state_tells_who_leads(said):
    assert said.state() == {"v": 1, "teleop": False, "leader": "absent", "reason": "", "seq": 1}
    said.link("ok")
    assert (said.state()["leader"], said.state()["teleop"]) == ("ok", False)
    said.teleop("prepared")
    assert said.state()["teleop"] is False
    said.teleop("on")
    assert said.state()["teleop"] is True
    said.teleop("lost", "collision")
    assert (said.state()["teleop"], said.state()["reason"], said.state()["leader"]) == (False, "collision", "ok")
    said.link("absent", code="leader_absent")
    assert said.state()["leader"] == "absent"
    numbers = [json.loads(message.data)["seq"] for message in said.out["/edubotics/teleop_state"]]
    assert numbers == sorted(set(numbers))


def test_an_arm_link_that_is_gone_ends_it(said):
    """It says no word about the teleoperation any more."""
    follows(said).link("absent", "absent", "armlink_gone")
    assert said.state()["teleop"] is False and said.reads() == []


def test_what_was_left_out_is_told_once(said, monkeypatch):
    from edubotics_robot.arm_bridge import leader_action

    lines: list = []
    monkeypatch.setattr(leader_action, "_LOGGER", types.SimpleNamespace(info=lambda _: None, warning=lines.append))
    follows(said)
    for _ in range(3):
        said.reads(whole=False)
    said.tell()
    said.tell()
    assert lines == ["3 readings of the leader were left out: a servo was missing"]


# ── over the runtime, into the recorder's rings ───────────────────────────────────────────────

class Recorder:
    """The server's ``Communicator`` with the V1's config, its subscriptions on a node of their own with an executor that can
    stand still (``holds``), as the sensor thread of the product."""

    def __init__(self, context, name: str = "recorder") -> None:
        from rclpy.executors import SingleThreadedExecutor
        from edubotics_runtime.node import Node
        from physical_ai_server.communication.communicator import Communicator

        self.holds, self._context = threading.Event(), context
        self._node, self._sensor = Node(name, context=context), Node(f"{name}_sensors", context=context)
        self.communicator = Communicator(node=self._node, operation_mode="collection", params=dict(V1),
                                         follower_joint_order=tuple(NAMES), sensor_node=self._sensor)
        self._executor = SingleThreadedExecutor(context=context)
        self._executor.add_node(self._sensor)
        self._thread = threading.Thread(target=self._spin, daemon=True, name="recorder-sensors")
        self._thread.start()

    def _spin(self) -> None:
        while self._context.ok():
            if self.holds.is_set():
                time.sleep(0.002)
                continue
            try:
                self._executor.spin_once(timeout_sec=0.05)
            except Exception:   # noqa: BLE001 - the context went down
                if self._context.ok():
                    raise

    def ring(self, which: int) -> list:
        return self.communicator.history_snapshots()[which]


@pytest.fixture
def rig():
    from bridge_rig import Rig
    from fake_link import FakeLink

    link = FakeLink(START, leader=True)
    link.hand = lambda now: (math.sin(now), *START[1:])
    with Rig(link) as rig:
        rig.ready()
        rig.recorder = Recorder(rig.context)
        yield rig


def sent_by(link) -> dict:
    """The times of what the link reads from now on, by the ring it belongs in: 1 the arm, 2 the leader. On a busy PC its thread has few turns, and
    then it sends less: how much there must be in a ring only this can say."""
    sent, on_sample, on_leader = {1: [], 2: []}, link.on_sample, link.on_leader
    link.on_sample = lambda sample: (sent[1].append(sample.arrival_s), on_sample(sample))
    link.on_leader = lambda reading: (sent[2].append((reading.asked_s + reading.answered_s) / 2), on_leader(reading))
    return sent


def test_the_recorder_hears_who_leads_however_late_it_comes(rig):
    communicator = rig.recorder.communicator
    rig.until(lambda: communicator.teleop_state() is not None)
    assert communicator.nobody_leads() == "teleop_off"
    rig.link.teleop("on")
    rig.until(lambda: communicator.nobody_leads() == "")
    late = Recorder(rig.context, "a_later_recorder").communicator
    rig.until(lambda: late.nobody_leads() == "" and late.teleop_state())
    rig.link.link_state("ok", "absent", "leader_absent")
    rig.until(lambda: communicator.nobody_leads() == "leader_missing")


def test_a_kit_without_a_leader_is_told_so():
    from bridge_rig import Rig
    from fake_link import FakeLink

    with Rig(FakeLink(START)) as rig:
        communicator = Recorder(rig.context).communicator
        rig.until(lambda: communicator.teleop_state() is not None)
        assert communicator.nobody_leads() == "leader_missing"
        rig.ready()                              # and its arm comes under power like any other


@pytest.mark.parametrize("stall", [0.3, 0.8, 1.5, 3.0])
def test_a_stall_of_the_engine_keeps_the_spacing_and_the_values(rig, stall):
    """The sensor thread stands still, the bridge goes on publishing. What is in the ring then lies where it was true, each reading of the stall at
    its own time and none missing: the link knows when it read them, and the hand's own movement says so."""
    from physical_ai_server.communication.capture_timeline import JOINT_HISTORY_LEN

    recorder, sent = rig.recorder, sent_by(rig.link)
    rig.link.teleop("on")
    rig.until(lambda: len(recorder.ring(2)) > 60)
    recorder.holds.set()
    begun = time.monotonic()
    # The link goes on for as long as the engine stands. Not by the clock alone: Python's own collector stops every thread for a quarter of a second.
    rig.until(lambda: sum(at > begun + stall for at in sent[2]) > 9)
    recorder.holds.clear()
    newest = time.monotonic()
    rig.until(lambda: recorder.ring(2)[-1][2] > newest and recorder.ring(1)[-1][2] > newest)
    leads, follower = recorder.ring(2), recorder.ring(1)
    for _, arrival, at, message in leads:
        assert arrival == at and message.points[0].positions[0] == pytest.approx(math.sin(at), abs=1e-6)
    for items, told in ((leads, sent[2]), (follower, sent[1])):
        told = [at for at in told if begun < at < newest][-(JOINT_HISTORY_LEN // 2):]      # more than the ring holds may have come since
        assert [at for _, _, at, _ in items if told[0] - 0.002 < at < told[-1] + 0.002] == pytest.approx(told, abs=0.002)
    assert recorder.communicator.untrusted_stamps() == {}


def test_a_leader_that_is_lost_is_heard_no_more(rig):
    recorder, sent = rig.recorder, sent_by(rig.link)
    rig.link.teleop("on")
    rig.until(lambda: recorder.ring(2))
    rig.link.teleop("lost", "leader_lost")
    rig.until(lambda: recorder.ring(2)[-1][2] > sent[2][-1] - 0.002)             # what was on its way is there
    last = recorder.ring(2)[-1][0]
    time.sleep(0.2)
    assert recorder.ring(2)[-1][0] == last
    assert recorder.communicator.teleop_state()["reason"] == "leader_lost"
