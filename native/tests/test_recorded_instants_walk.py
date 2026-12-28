# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No kept take holds a reading that belongs to another moment (spec C, C5-01), whatever stands still on its way.

Takes at random on a clock of their own: the arm link's process stands still, between the question to the leader and the answer as
well; answers come late or never; the robot tier stands still as a whole, or its sensor thread alone, or its record tick alone, and
who wakes first is drawn. In between are the product's own parts: the bridge's ``LeaderAction`` and ``Readings``, the recorder's
``Communicator``, ``Patience``, ``GridSampler`` and ``TakeIntegrity``. Each reading's value is the moment it was true, which no
part looks at; the judge does. Two planted faults show that it sees what it is there for. And a PC that is only slow loses no
take: what comes late is waited for."""

from __future__ import annotations

import bisect
import math
from pathlib import Path
import random
import sys
import types

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)

pytestmark = pytest.mark.stack
FPS, TAKE_S = 30.0, 4.0
TAKES = 400
CLAIM_S = 0.0125                 # the board's own clock and the quickest way of a reading: how sure the state's time is
HOLE_S = 0.25


class Stalls:
    """When somebody stands still. ``after(t)``: when what was due at ``t`` is done."""

    def __init__(self, dice, begins, ends, rate, longest, quick=0.0002) -> None:
        self.spans, self._dice, self._quick = [], dice, quick
        at = begins + dice.expovariate(rate) if rate else math.inf
        while at < ends:
            length = dice.choice([dice.uniform(0.02, 0.15), dice.uniform(0.1, 0.5), dice.uniform(0.3, longest)])
            self.spans.append((at, at + length))
            at += length + 0.05 + dice.expovariate(rate)
        self._begins = [a for a, _ in self.spans]

    @classmethod
    def at(cls, dice, spans) -> "Stalls":
        found = cls(dice, 0.0, 0.0, 0.0, 0.0)
        found.spans, found._begins = spans, [a for a, _ in spans]
        return found

    def after(self, moment: float) -> float:
        n = bisect.bisect_right(self._begins, moment) - 1
        if n >= 0 and moment < self.spans[n][1]:
            return self.spans[n][1] + self._dice.uniform(0.0, 0.02)          # who wakes first is not said
        return moment + self._dice.uniform(0.0, self._quick)


@pytest.fixture(scope="module")
def parts():
    import bridge_rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge import leader_action, link_iface, readings
    from physical_ai_server.communication import capture_timeline, communicator, patience

    return types.SimpleNamespace(leader_action=leader_action, iface=link_iface, readings=readings, timeline=capture_timeline,
                                 communicator=communicator, Patience=patience.Patience)


class Way:
    """From the servos to the recorder's rings, for one take."""

    def __init__(self, parts, monkeypatch, dice) -> None:
        self.parts, self.dice, self.now = parts, dice, 0.0
        clock = types.SimpleNamespace(monotonic=lambda: self.now)
        monkeypatch.setattr(parts.communicator, "time", clock)
        monkeypatch.setattr(parts.communicator, "MultiSubscriber", lambda *_: types.SimpleNamespace(
            is_source_enabled=lambda _: True, add_subscriber=lambda **_: None))
        node = types.SimpleNamespace(
            get_logger=lambda: types.SimpleNamespace(info=lambda _: None, warning=lambda _: None),
            **{f"create_{what}": lambda *_, **__: None for what in ("publisher", "service", "subscription")})
        self.recorder = parts.communicator.Communicator(node, "collection", {
            "camera_topic_list": ["scene:/scene/image_raw/compressed"],
            "joint_topic_list": ["follower:/joint_states", "leader:/leader/joint_trajectory"],
            "leader_action_topic": ["/leader/action"], "engine_stamped_sources": ["follower", "leader"]})
        self.waiting: list = []                          # (callback, message) the sensor thread has not taken yet
        self.leader = parts.leader_action.LeaderAction()
        self.follower = parts.readings.Readings()
        self.leader.attach(types.SimpleNamespace(create_publisher=lambda _kind, topic, _qos: topic), self._publish)
        self.follower.attach(types.SimpleNamespace(create_publisher=lambda _kind, topic, _qos: topic), self._publish)
        self.leader.on_link_state(parts.iface.LinkState("ok", "ok", "ok"))
        self.leader.on_teleop_state(parts.iface.Teleop("on", "ok"))

    def _publish(self, topic, message) -> None:
        callback = {"/leader/action": lambda: self.recorder._leader_callback("leader", message),
                    "/joint_states": lambda: self.recorder._follower_callback("follower", message)}.get(topic)
        if callback is not None:
            self.waiting.append(callback)

    def the_sensor_thread_runs(self) -> None:
        for callback in self.waiting[-512:]:             # two subscriptions of 256
            callback()
        self.waiting.clear()

    def picture(self, taken: float) -> None:
        self.recorder._camera_callback("scene", types.SimpleNamespace(taken=taken, header=types.SimpleNamespace(
            stamp=types.SimpleNamespace(sec=int(taken + 1.7e9), nanosec=int((taken % 1.0) * 1e9)))))


def a_take(parts, monkeypatch, seed: int, slow=None):
    """``(verdict, [(instant, what the column claims, when the action was true, when the state was)], frames given up)``. ``slow``
    (who, shortest, longest): nothing is lost and nobody else stands still, and that one does in every second of the take."""
    dice = random.Random(seed)
    begins, ends = 1000.0, 1000.0 + 2.5 + TAKE_S + 2.5
    calm = dice.random() < 0.15 or slow is not None
    rate = 0.0 if calm else dice.choice([0.1, 0.3, 0.8])
    arm_link = Stalls(dice, begins, ends, rate, 3.0)
    tier = Stalls(dice, begins, ends, rate, 2.0)
    sensor, tick = (Stalls(dice, begins, ends, rate / 2, 1.5) for _ in range(2))
    if slow is not None:
        who, *how_long = slow
        slowed = Stalls.at(dice, [(at, at + dice.uniform(*how_long)) for at in (begins + 2.6 + n + dice.uniform(0.0, 0.4) for n in range(4))])
        tier, sensor = (slowed, sensor) if who == "tier" else (tier, slowed)
    lost, late = (0.0, 0.0) if calm else (dice.choice([0.0, 0.01, 0.1]), dice.choice([0.0, 0.02, 0.3]))
    way, iface = Way(parts, monkeypatch, dice), parts.iface
    events, came_last = [], {}

    def comes(at: float, what: str, thing) -> None:
        """A pipe and a socket keep the order, also in a backlog."""
        came_last[what] = max(at, came_last.get(what, 0.0))
        events.append((came_last[what], what, thing))

    # the leader: one question after the other, a grid whose missed slots are left out
    at = begins
    while at < ends:
        asked = arm_link.after(at)
        written = arm_link.after(asked)
        true = written + dice.uniform(0.0003, 0.001)
        there = true + dice.uniform(0.0004, 0.002) + (dice.uniform(0.0, 0.09) if dice.random() < late else 0.0)
        whole = dice.random() >= lost
        answered = arm_link.after(there if whole else written + 0.12)
        reading = iface.LeaderReading(asked, answered, whole, (true, 0.0, 0.0, 0.0, 0.0, 0.0 if whole else math.nan))
        comes(tier.after(arm_link.after(answered)), "leader", reading)
        at += 0.01 * max(1, math.ceil((answered - at) / 0.01))
    # the follower: the board looks every 10 ms, whoever listens
    for n in range(int((ends - begins) * 100)):
        true = begins + 0.0037 + n * 0.01
        came = arm_link.after(true + dice.uniform(0.0015, 0.003))
        sample = iface.Sample(came, true - 900.0, 7, "teleop", True, True, True, True, frozenset(), (true,) + (0.0,) * 5,
                              (0.0,) * 6, (0.0,) * 6, 1)
        comes(tier.after(arm_link.after(came)), "follower", sample)
    for n in range(int((ends - begins) * 29.8)):
        taken = begins + n / 29.8
        comes(tier.after(taken + dice.uniform(0.004, 0.012)), "picture", taken)
    for n in range(int((ends - begins) * 200)):
        comes(sensor.after(tier.after(begins + n * 0.005)), "sensors", None)
    for n in range(int((ends - begins) * FPS)):
        comes(tick.after(tier.after(begins + 1.0 + n / FPS)), "tick", None)

    sampler = parts.timeline.GridSampler(FPS, ["scene"], True)
    integrity = parts.timeline.TakeIntegrity(["scene"], FPS, leader_stamped=True)
    patience = parts.Patience(sampler)
    entered, frames, verdict, ticked = begins + 2.5, [], None, -math.inf
    integrity.reset(entered)
    for moment, what, thing in sorted(events, key=lambda event: event[0]):
        way.now = moment
        if what == "leader":
            way.leader.on_leader(thing)
        elif what == "follower":
            way.follower.on_sample(way.follower.dated(thing))
        elif what == "picture":
            way.picture(thing)
        elif what == "sensors":
            way.the_sensor_thread_runs()
        elif what == "tick" and moment - ticked > 0.02:
            ticked = moment
            for decision in sampler.decide_due(*patience.as_of(moment, *way.recorder.history_snapshots())):
                if decision["g"] < entered or len(frames) >= TAKE_S * FPS:
                    continue
                integrity.add(decision)
                verdict = integrity.gap_source()         # the last one counts (``DataManager.note_take_gap``)
                led = decision["lea"][3].points[0]
                frames.append((decision["g"], decision["lea"][2], led.time_from_start.sec + led.time_from_start.nanosec * 1e-9,
                               led.positions[0], decision["fol"][2], decision["fol"][3].position[0]))
    return verdict, frames, integrity.lost


def wrong(frames) -> list:
    """What no kept take may hold, in milliseconds: an arm value a quarter of a second or more away from its frame, on either side,
    or one that claims to be surer of its time than it is."""
    found = []
    for g, action_claimed, doubt, action, state_claimed, state in frames:
        for name, claimed, sure, true in (("action", action_claimed, doubt + 1e-3, action), ("state", state_claimed, CLAIM_S, state)):
            if abs(claimed - true) > sure:
                found.append((name, "is dated wrong by", round((claimed - true) * 1000, 1)))
            if abs(g - true) >= HOLE_S + (0.0 if name == "action" else CLAIM_S):
                found.append((name, "is away by", round((g - true) * 1000, 1)))
    return found


def walk(parts, monkeypatch, seeds, slow=None) -> tuple:
    kept, again, faults = 0, 0, {}
    for seed in seeds:
        with monkeypatch.context() as patched:
            verdict, frames, lost = a_take(parts, patched, seed, slow)
        if slow is not None:                     # then nothing at all may be missing or older than on a quick PC
            if lost:
                faults[seed] = (lost, "frames were given up")
            elif (oldest := max(g - true for g, _, _, action, _, state in frames for true in (action, state))) > 0.05:
                faults[seed] = (1, f"a reading is {oldest * 1000:.0f} ms old")
        if verdict is not None:
            again += 1
            continue
        kept += 1
        if faulty := wrong(frames):
            faults[seed] = (len(faulty), faulty[:3])
    return kept, again, faults


def test_no_take_that_is_kept_holds_another_moment(parts, monkeypatch):
    kept, again, faults = walk(parts, monkeypatch, range(TAKES))
    print(f"{kept} takes kept, {again} recorded again")
    assert faults == {}
    assert kept > TAKES // 5 and again > TAKES // 5, "a walk that keeps everything, or nothing, shows nothing"


def test_a_calm_take_is_kept(parts, monkeypatch):
    calm = [seed for seed in range(TAKES) if random.Random(seed).random() < 0.15]
    kept, again, faults = walk(parts, monkeypatch, calm)
    assert (kept, again, faults) == (len(calm), 0, {}) and len(calm) > 20


class Impatient:
    """What the recorder did before: it decides by the present."""

    def __init__(self, _sampler) -> None:
        pass

    def as_of(self, *due):
        return due


@pytest.mark.parametrize("who", ["tier", "the sensor thread"])
def test_a_pc_that_is_only_slow_loses_no_take(parts, monkeypatch, who):
    """GitHub's Windows with four processors let the robot tier stand still for 0.25 to 0.40 s several times in an ordinary lesson.
    Here it, or its sensor thread alone, does so in every second of every take."""
    assert walk(parts, monkeypatch, range(100), slow=(who, 0.25, 0.40)) == (100, 0, {})
    monkeypatch.setattr(parts, "Patience", Impatient)
    kept, again, faults = walk(parts, monkeypatch, range(100), slow=(who, 0.25, 0.40))
    given_up = sum("given up" in what for _, what in faults.values())
    print(f"{who}: without the wait {again} of 100 such takes are recorded again, {given_up} have frames given up, "
          f"{len(faults) - given_up} hold an arm more than 50 ms old")
    assert again + len(faults) > 50


def test_the_walk_sees_an_answer_that_took_long(parts, monkeypatch):
    monkeypatch.setattr(parts.timeline, "_doubt_s", lambda _message: 0.0)
    _, _, faults = walk(parts, monkeypatch, range(TAKES))
    assert any(name == "action" for _, first in faults.values() for name, *_ in first), faults


def test_the_walk_sees_readings_that_came_too_late(parts, monkeypatch):
    """Without the rule that a frame as old as a hole is one."""
    class AsBefore(parts.timeline.TakeIntegrity):
        def add(self, decision, late=None):
            self.leader_stamped = False
            super().add(decision, late)
            self.leader_stamped = True
    monkeypatch.setattr(parts.timeline, "TakeIntegrity", AsBefore)
    _, _, faults = walk(parts, monkeypatch, range(TAKES))
    assert any(how == "is away by" for _, first in faults.values() for _, how, _ in first), faults
