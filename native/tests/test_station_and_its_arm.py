# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The whole station, its real robot tier and spec B's arm link beside one board that outlives them all (spec C, C4-08b meets
C4-09): what every tab shows of the arm, held against the servos and against what reached the board.

Each half has its own proof with a stand-in for the other: ``tools/arm_oracle.py`` walks the station beside a tier that keeps
the contract, ``test_station_children.py`` holds the tier to the contract alone. Here nobody stands in for anybody but the
servos and the cable."""

from __future__ import annotations

import concurrent.futures
import os
import signal
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import capture_rig  # noqa: E402
import fake_pc  # noqa: E402
import family  # noqa: E402
import robot_stand  # noqa: E402
from robot_stand import Station  # noqa: E402
from edubotics_station import arm_watch, supervisor, texts_de  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = [pytest.mark.stack, pytest.mark.skipif(sys.platform == "win32", reason="the soft board needs a C compiler")]
ALONE, CUT_OFF, SILENT = (texts_de.ARM_DE[why] for why in (arm_watch.ALONE, arm_watch.CUT_OFF, arm_watch.SILENT))


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


@pytest.fixture
def robot():
    with robot_stand.Robot() as robot:
        yield robot


SILENT_S = 8.0           # as ``arm_watch.SILENT_S`` in this file's stations; that it is thirty is ``test_arm_watch.py``'s


@pytest.fixture
def anna(robot, tmp_path, product_python):  # noqa: F811
    with Station(tmp_path / "anna", robot, product_python, shared=tmp_path / "kit", SILENT_S=SILENT_S) as station:
        assert station.status()["arm"]["warning"] == "" and not robot.now.powered
        station.start()
        robot.until(powered=True, beaten=True)
        station.says("")
        yield station


def test_a_lesson_a_cable_that_is_pulled_and_a_stop(robot, anna):
    robot.unplug()
    anna.says(CUT_OFF)
    assert robot.now.powered, "the board holds it, for minutes, and nobody holds the board"
    robot.plug()
    robot.until(beaten=True)
    anna.says("")
    anna.stop()
    anna.says(ALONE)
    assert robot.now.powered and anna.status()["last_end"] is None
    assert robot_stand.wrong(robot, anna, arm_watch.BLIP_S) == []


def test_a_tier_that_hangs_and_one_that_dies_three_times(robot, anna):
    hangs = anna.child("edubotics_robot")
    os.kill(hangs, signal.SIGSTOP)
    assert anna.says(SILENT) > SILENT_S - arm_watch.WORD_S
    os.kill(hangs, signal.SIGCONT)
    robot.until(beaten=True)
    anna.says("")
    for _ in range(supervisor.CRASHES):
        robot.until(beaten=True)                             # it came back by itself, and holds the arm again
        anna.says("")
        family.end(anna.child("edubotics_robot"))
        anna.says(ALONE)
        robot.until(beaten=False)
    assert anna.how_it_ended()["message"] == texts_de.TIER_KEEPS_ENDING_DE and robot.now.powered
    assert robot_stand.wrong(robot, anna, SILENT_S) == []


@pytest.mark.parametrize("ends", [Station.killed, Station.logged_off])
def test_whoever_comes_next_is_told_of_the_arm_that_stands_there(robot, anna, tmp_path, product_python, ends):  # noqa: F811
    """Another account of the PC, before it clicked anything; and once its own environment runs it is told nothing."""
    ends(anna)
    robot.until(beaten=False)
    assert robot.now.powered
    with Station(tmp_path / "bert", robot, product_python, account=("S-1-5-21-2", "Bert"), shared=tmp_path / "kit") as bert:
        assert bert.status()["arm"]["warning"] == ALONE
        bert.start()
        robot.until(beaten=True)
        bert.says("")
        assert robot.now.powered
        assert robot_stand.wrong(robot, anna, arm_watch.BLIP_S) == robot_stand.wrong(robot, bert, arm_watch.BLIP_S) == []


def test_an_arm_somebody_let_go_of_stays_limp_until_somebody_clicks(robot, anna, tmp_path, product_python):  # noqa: F811
    """Everything that comes by itself: a tier that dies and comes back, a cable, a click while it runs, a logoff, the next
    account's look. The arm hangs in somebody's hands meanwhile."""
    assert anna.call("/v1/set_torque", data=False)["success"]
    robot.until(powered=False)
    limp_since = time.monotonic()
    while anna.status()["arm"]["torqued"] is not False:      # once its servos were read; a tier that dies before leaves nobody who knows
        assert time.monotonic() - limp_since < 2.0
    for _ in range(supervisor.CRASHES - 1):
        family.end(anna.child("edubotics_robot"))
        robot.until(beaten=False)
        robot.until(beaten=True)
        time.sleep(3.0)                                      # its own try would come within one
    robot.unplug()
    robot.until(beaten=False)
    robot.plug()
    robot.until(beaten=True)
    assert anna.asked("POST", "/environment/start")["message"] == texts_de.ALREADY_UP_DE
    time.sleep(3.0)
    assert anna.status()["arm"]["torqued"] is False and anna.status()["arm"]["warning"] == ""
    anna.logged_off()
    with Station(tmp_path / "bert", robot, product_python, account=("S-1-5-21-2", "Bert"), shared=tmp_path / "kit") as bert:
        bert.asked("POST", "/scan-arms", force=True)
        assert bert.status()["arm"]["torqued"] is False and bert.status()["arm"]["warning"] == ""
        assert not robot_stand.comes_stiff(robot, limp_since), "nobody asked for it"
        bert.start()
        robot.until(powered=True, beaten=True)
        assert robot_stand.wrong(robot, anna, arm_watch.BLIP_S) == robot_stand.wrong(robot, bert, arm_watch.BLIP_S) == []


def test_three_cameras_take_nothing_from_the_heartbeat(robot, tmp_path, product_python, record_property):  # noqa: F811
    """The camera ingest is in the process of the arm: the wrist's pictures, the scene's and the tower's own, thirty a second
    each, from the real capture process to the page. The board waits a second for a heartbeat; half of it is what
    ``thread_budget.py`` allows (measured over a minute each on a Mac under load: 0.081 s without a camera, 0.093 with three)."""
    capture_rig.Stage(tmp_path / "pc", [{"name": "tower", "fps": 30.0}, {"name": "wrist", "kind": fake_pc.WRIST_KIND, "fps": 30.0}])
    with Station(tmp_path / "anna", robot, product_python, shared=tmp_path / "kit", cameras=tmp_path / "pc") as anna:
        tower, wrist = sorted(anna.asked("GET", "/cameras/scan")["cameras"], key=lambda camera: "1080P" not in camera["name"])
        assert anna.asked("POST", "/wrist-camera", enabled=True)["ok"]
        assert anna.asked("POST", "/cameras/roles", cameras=[{**tower, "role": "scene"}, {**wrist, "role": "gripper"}])["ok"]
        assert anna.asked("POST", "/scene-camera-profile", profile="tower_v1")["ok"]
        anna.start()
        robot.until(powered=True, beaten=True)
        for topic in ("/scene/image_raw", "/gripper/image_raw", "/studio/tower"):
            anna.pictures_of(topic, 3)
        since = len(robot.beats)
        with concurrent.futures.ThreadPoolExecutor() as tabs:
            list(tabs.map(lambda topic: anna.pictures_of(topic, 100), ("/scene/image_raw", "/gripper/image_raw", "/studio/tower")))
        beats = robot.beats[since:]
        gap = max(after - before for before, after in zip(beats, beats[1:]))
        record_property("largest_gap_s", round(gap, 3))
        assert gap <= 0.5 and len(beats) > 50
        assert anna.status()["capture"]["ok"] and robot_stand.wrong(robot, anna, arm_watch.BLIP_S) == []


def test_the_judge_sees_a_page_that_is_wrong():
    """What ``wrong`` holds against each other, planted."""
    held, limp, falls = (True, True), (False, False), (True, False)
    for before, after, said, faults in ((held, held, "", 0), (held, held, ALONE, 1), (limp, limp, "", 0), (limp, limp, ALONE, 1),
                                        (falls, falls, ALONE, 0), (falls, falls, "", 1), (held, falls, ALONE, 0)):
        page = type("Page", (), {"warnings": [(10.0, said)]})
        beside = type("Beside", (), {"truths": [robot_stand.Truth(at / 20, *(before if at < 220 else after)) for at in range(300)]})
        assert len(robot_stand.wrong(beside, page, arm_watch.BLIP_S)) == faults, (before, after, said)
        beside.truths = [truth for truth in beside.truths if not 9.0 < truth.at < 9.6]
        assert robot_stand.wrong(beside, page, arm_watch.BLIP_S) == [], "nobody looked for half a second"
