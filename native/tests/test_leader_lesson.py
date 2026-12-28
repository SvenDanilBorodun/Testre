# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A lesson with the leader, from the page to the dataset (spec C, C5-02): the station with its own children, the capture process
with two cameras, the robot tier, spec B's arm link, and a leader and a follower at the ends of their cables
(``tools/robot_stand.py``). The page's own routes and rosbridge are all it is asked through.

What each frame holds is ``test_v1_records_end_to_end.py``'s; here the arms have to be the ones the student sees."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import bridge_rig  # noqa: E402,F401  (the node's packages, as the tier has them)
import capture_rig  # noqa: E402
import fake_pc  # noqa: E402
import family  # noqa: E402
import led_arm  # noqa: E402
from real_tier import Page  # noqa: E402
import robot_stand  # noqa: E402
from edubotics_boardproto import texts_de as spec_b  # noqa: E402
from edubotics_robot import texts_de  # noqa: E402
from edubotics_robot.arm_bridge import driver  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = pytest.mark.stack
HOLDER = (0.0, 0.64, 0.64, 0.0, 0.0, 0.9)
JOG = {"mode": "joint", "index": 0, "target_x": 0.0, "target_y": 0.0, "target_z": 0.0, "duration_s": 0.6}


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


class Hand:
    """The student's, on the leader: in its holder, or to and fro with three joints and the claw."""

    def __init__(self) -> None:
        self.since = math.inf

    def __call__(self, when: float) -> tuple:
        if when < self.since:
            return HOLDER
        turn = 2 * math.pi * (when - self.since) / 4.0
        return (0.5 * math.sin(turn), 0.64 + 0.2 * (1 - math.cos(turn)), 0.64 + 0.15 * (1 - math.cos(turn)), 0.0, 0.0,
                0.9 - 0.3 * (1 - math.cos(turn)))


class TheApp(Page):
    """The page in the app's window: rosbridge, and the station's routes with the window's cookie."""

    def __init__(self, station) -> None:
        super().__init__()
        self._station = station
        self.opens(f"ws://127.0.0.1:{station.port}/rosbridge", {"Cookie": station._cookie, "Origin": f"http://127.0.0.1:{station.port}"})
        self.subscribes("/joint_states", "sensor_msgs/msg/JointState")

    def leader(self, ask: str) -> dict:
        path = {"check": "/leader/check"}.get(ask, f"/roboter-studio/leader-{ask}")
        return self._station.asked("POST", path)

    def studio(self) -> dict:
        return self._station.asked("GET", "/roboter-studio/status")

    def activates(self) -> list:
        """What the card shows from the press on, each once."""
        heard = len(self.cards())
        said = self.call("/edubotics/activate")
        assert said["success"], said
        self.until(lambda: self.cards()[-1]["state"] in ("active", "failed") and len(self.cards()) > heard + 1, 60.0)
        return list(dict.fromkeys((card["state"], card["step"], card["message"], card["has_leader"]) for card in self.cards()[heard:]))

    def story(self, begun: int) -> str:
        """The session as the page heard it, and the ends of what the station's processes wrote. Why one ends early is said on the way:
        its last word speaks of the upload alone."""
        told, was = [], None
        for at, status in zip(self.heard_at["/task/status"][begun:], self.heard["/task/status"][begun:]):
            now = status["phase"], status["current_episode_number"], status["error"]
            if now != was:
                told.append(f"{at - self.heard_at['/task/status'][begun]:6.2f} s: phase {now[0]}, takes {now[1]} {now[2]}")
            was = now
        written = [f"--- {file.name}\n{file.read_text('utf-8', 'replace')[-3000:]}" for file in sorted(self._station.root.rglob("*.log"))]
        return "\n".join(["the session:", *told, *written])

    def records(self, takes: int) -> str:
        """A session of so many takes, with a reset between two; what its last word says."""
        begun = len(self.heard.get("/task/status", []))
        said = self.call("/task/command", command=led_arm.START_RECORD, task_info={
            "task_name": "stunde", "task_type": "record", "user_id": "anna", "task_instruction": ["Lege den Würfel in die Schale."],
            "fps": 30, "warmup_time_s": 1, "episode_time_s": 3, "reset_time_s": 2, "num_episodes": takes, "push_to_hub": False,
            "private_mode": True, "use_optimized_save_mode": True})
        assert said["success"], said
        last = self.until(lambda: [status for status in self.heard["/task/status"][begun:] if status["task_info"]["task_name"]
                                   and status["phase"] == led_arm.READY], 90.0)
        phases = {status["phase"] for status in self.heard["/task/status"][begun:]}
        assert {led_arm.WARMING_UP, led_arm.RECORDING, *([led_arm.RESETTING] if takes > 1 else [])} <= phases, self.story(begun)
        assert last[0]["current_episode_number"] == takes, self.story(begun)
        return last[0]["error"]

    def behind(self, hand) -> float:
        """How far the arm was, at its last reading, from where the hand had been in the half second before it: the servos follow a
        moment behind, and a page on a busy PC hears of it later still."""
        reading = self.heard["/joint_states"][-1]
        when = reading["header"]["stamp"]["sec"] + reading["header"]["stamp"]["nanosec"] / 1e9
        return min(led_arm.furthest(reading["position"], hand(when - n / 100)) for n in range(50))


def test_a_leader_with_a_loose_plug_is_named_by_the_look_and_keeps_nobody_from_the_robot(tmp_path, product_python):  # noqa: F811
    """One servo's plug is out: „Kein Leader“ would send the student to the USB cable, which is in."""
    says = spec_b.sentence("leader_silent", sid=13)
    with robot_stand.Robot() as robot, robot_stand.Leader(Hand()) as leader:
        leader.servos.set_silent(13)
        with robot_stand.Station(tmp_path / "anna", robot, product_python, shared=tmp_path / "kit", leader=leader) as station:
            end = time.monotonic() + 30.0                        # the first look at the arms
            while (arm := station.status()["arm"])["follower"]["state"] != "ok" and time.monotonic() < end:
                time.sleep(0.05)
            assert arm["leader"] == {"state": "absent", "code": "leader_fingerprint", "message": says}
            station.start()
            robot.until(powered=True, beaten=True)
            app = TheApp(station)
            try:
                app.until(lambda: app.cards())
                assert app.activates()[-1] == ("active", "", "Der Roboter ist aktiv.", False)
                assert station.status()["arm"]["leader"]["message"] == says and app.studio()["has_leader"] is False
                assert app.call("/workshop/jog", **JOG, delta=0.1)["success"]
                leader.servos.set_silent(13, False)              # the student pushes it in
                app.until(lambda: app.studio()["has_leader"], 20.0)
                assert app.leader("enable")["ok"]
                assert app.notices() == [], "the look had said it, before there was a page"
            finally:
                app.close()


@pytest.fixture
def lesson(tmp_path, product_python):  # noqa: F811
    hand = Hand()
    capture_rig.Stage(tmp_path / "pc", [{"name": "tower", "fps": 30.0}, {"name": "wrist", "kind": fake_pc.WRIST_KIND, "fps": 30.0}])
    with robot_stand.Robot() as robot, robot_stand.Leader(hand) as leader, robot_stand.Station(
            tmp_path / "anna", robot, product_python, shared=tmp_path / "kit", cameras=tmp_path / "pc", leader=leader) as station:
        tower, wrist = sorted(station.asked("GET", "/cameras/scan")["cameras"], key=lambda camera: "1080P" not in camera["name"])
        assert station.asked("POST", "/wrist-camera", enabled=True)["ok"]
        assert station.asked("POST", "/cameras/roles", cameras=[{**tower, "role": "scene"}, {**wrist, "role": "gripper"}])["ok"]
        station.start()
        robot.until(powered=True, beaten=True)
        app = TheApp(station)
        app.until(lambda: app.cards())
        app.hand, app.robot, app.station = hand, robot, station
        try:
            yield app
        finally:
            app.close()


def test_a_student_leads_the_arm_records_and_switches_the_leader_off_and_on(lesson, tmp_path):
    app = lesson
    assert app.studio() == {"follower_only": False, "ready": True, "busy": False, "has_leader": True, "message": ""}
    assert app.cards()[-1]["has_leader"] is True and app.leader("enable")["message"] == texts_de.ACTIVATE_FIRST_DE
    assert app.leader("check") == {"ok": True, "message": texts_de.LEADER_IS_RIGHT_DE, "follower_only": False}

    begun = time.monotonic()
    shown = app.activates()
    took = time.monotonic() - begun
    print(json.dumps({"from the press until the arm follows, s": round(took, 1), "the card": [message for _, _, message, _ in shown]},
                     ensure_ascii=True))
    assert shown[-1] == ("active", "", driver.agent.MSG_ACTIVE_TELEOP, True)
    assert [step for state, step, *_ in shown if state == "activating"] == ["home", "sync", "teleop"]

    app.hand.since = time.monotonic()
    app.until(lambda: app.behind(lambda _when: HOLDER) > 0.3)
    assert app.behind(app.hand) < 0.05, "the arm goes the hand's way, a moment behind"
    assert app.records(2) == ""

    assert not app.call("/workshop/jog", **JOG, delta=0.1)["success"], "the leader leads"
    app.hand.since = math.inf
    assert app.leader("disable")["ok"] and app.studio()["follower_only"] is True
    assert app.call("/workshop/jog", **JOG, delta=0.1)["success"], "at once"
    assert app.leader("enable") == {"ok": True, "message": driver.agent.MSG_ACTIVE_TELEOP, "follower_only": False}
    app.hand.since = time.monotonic()
    assert app.records(1) == ""
    assert [said for said in app.notices() if "dasselbe Bild" not in said] == [], "the simulated cameras look at a wall"

    data = led_arm.Dataset({**os.environ, "EDUBOTICS_DATA_ROOT": str(app.station.root / "datasets")}, "stunde")
    assert data.num_episodes == 3 and data.num_frames == 3 * 3 * 30
    for row in data.rows[5::7]:                  # the arm did what the hand did: the state is the action, some 0.1 s later
        assert led_arm.furthest(row["action"], row["observation.state"]) < 0.2
    app.station.stop()
    app.robot.until(beaten=False)
