# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which arm is at the cable (spec C, C4-11; owner, D-20261224-notice-another-arm): the board says its number when a session
begins, and whoever wants to know hears of it, now and after every exchange. What an answer says is true of the board that was
there when it was asked, and of no other. And the whole station with two boards on one cable (``robot_stand.Robot.exchange``)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import product_path  # noqa: E402,F401  (the app's roots)
import fake_link  # noqa: E402
import robot_stand  # noqa: E402
import calibrations  # noqa: E402
from bridge_rig import Rig  # noqa: E402
from edubotics_proc import board_finding, kit_calib  # noqa: E402
from edubotics_proc.board_finding import Finding  # noqa: E402
from edubotics_station import ports, texts_de  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = pytest.mark.stack
ONE, TWO = "020000000001", "020000000002"


def another(link, number) -> None:
    """The cable is moved to another arm: its board begins a session of its own."""
    link.found = Finding(board=number)
    link.restart(holding=False)


def asked(link) -> int:
    return sum(call.what == "finding" for call in link.calls)


def test_whoever_asks_hears_it_at_once_and_after_every_exchange(monkeypatch):
    """Also when one follows the other at once (FAILS FIRST, checker's a4): until then the numbers of the arm before would hold."""
    from edubotics_robot.arm_bridge import bridge

    monkeypatch.setattr(bridge, "FIND_AGAIN_S", 3600.0)
    link, told = fake_link.FakeLink(), []
    with Rig(link) as rig:
        rig.bridge.tell_the_board_to(told.append)
        rig.until(lambda: told == [ONE])
        rig.until(lambda: rig.bridge.holds())
        another(link, TWO)
        rig.until(lambda: told[1:] == [TWO])
        another(link, None)                      # a chip without a number
        rig.until(lambda: told[2:] == [None])
        another(link, ONE)
        rig.until(lambda: told[3:] == [ONE])


def test_the_start_waits_for_a_board_that_is_on_its_way_and_for_no_other(monkeypatch):
    """There is no node yet and no heartbeat; the session with the board begins a moment after ours with the arm link."""
    from edubotics_robot.arm_bridge.bridge import ArmBridge
    from bridge_rig import Control

    def bridge(link) -> tuple:
        link.found, told, made = None, [], ArmBridge(link, Control(), True)
        made.connect()
        made.tell_the_board_to(told.append)
        return made, told
    link = fake_link.FakeLink()
    made, told = bridge(link)
    threading.Timer(0.5, lambda: setattr(link, "found", Finding(board=TWO))).start()
    began = time.monotonic()
    made.wait_for_the_board(30.0)
    assert told == [TWO] and time.monotonic() - began < 10
    link.found = None
    made.wait_for_the_board(30.0)
    assert time.monotonic() - began < 10, "it is known"
    silent, told = bridge(fake_link.FakeLink())
    began = time.monotonic()
    silent.wait_for_the_board(0.3)
    assert told == [] and 0.3 <= time.monotonic() - began < 5
    link = fake_link.FakeLink()
    absent, told = bridge(link)
    link.link_state("absent", "absent", "no_board")
    began = time.monotonic()
    absent.wait_for_the_board(30.0)
    assert told == [] and time.monotonic() - began < 5
    for one in (made, silent, absent):
        one.rows.over = True
        one._link.close()


def test_an_answer_of_the_board_that_was_there_before_says_nothing_of_this_one():
    """The question is on its way, and the cable is moved: the answer is still the old board's. It is asked again, at once."""
    link, told = fake_link.FakeLink(), []
    with Rig(link) as rig:
        rig.bridge.tell_the_board_to(told.append)
        rig.until(lambda: told == [ONE])
        says, late = link.finding, []

        def finding():
            answer = says()
            if not late and answer.board == TWO:
                late.append(time.monotonic())
                another(link, ONE)
            return answer
        link.finding = finding
        another(link, TWO)
        rig.until(lambda: len(told) == 2)
        assert late and told == [ONE, ONE] and time.monotonic() - late[0] < 4.0, "TWO was never said"


def test_a_question_without_an_answer_claims_nothing_and_is_asked_again(monkeypatch):
    from edubotics_robot.arm_bridge import bridge

    monkeypatch.setattr(bridge, "FIND_AGAIN_S", 0.2)
    link, told = fake_link.FakeLink(), []
    link.found = None
    with Rig(link) as rig:
        rig.bridge.tell_the_board_to(told.append)
        rig.until(lambda: asked(link) >= 3)
        assert told == []
        link.found = Finding(board=TWO)
        rig.until(lambda: told == [TWO])


def test_a_cable_that_is_pulled_says_nothing_about_which_arm_comes_next():
    link, told = fake_link.FakeLink(), []
    with Rig(link) as rig:
        rig.bridge.tell_the_board_to(told.append)
        rig.until(lambda: told == [ONE])
        link.link_state("absent", "absent", "no_board")
        time.sleep(0.3)
        link.link_state("ok", "absent", "ok")
        time.sleep(0.3)
        assert told == [ONE]


@pytest.mark.parametrize("mac, number", [(bytes.fromhex("a0b1c2d3e4f5"), "a0b1c2d3e4f5"), (bytes(6), None), (b"", None), (None, None)])
def test_the_number_as_text(mac, number):
    assert board_finding.number_of(mac) == number


@pytest.mark.skipif(sys.platform == "win32", reason="spec B's soft board needs a C compiler")
def test_the_whole_station_with_two_arms_on_one_cable(tmp_path, product_python):  # noqa: F811
    """The real tier, the real arm link, the real files. The first arm was calibrated; the second is plugged in in the middle of a
    lesson; then the environment is started with each of them."""
    from physical_ai_server.workflow.autocal import store

    me, kit = ports.user_sid(), tmp_path / "kit"
    folder = kit / "calib" / me
    folder.mkdir(parents=True)
    store.Store(str(folder)).write({**calibrations.an_arm_check(), "board": ONE})

    def says(station, code: str) -> dict:
        end = time.monotonic() + 30
        while (said := station.status()["kit"]["arm_check"] or {}).get("code") != code:
            assert time.monotonic() < end, "\n".join([str(said), *station.output[-40:]])
            time.sleep(0.05)
        return said

    def measured(station) -> bool:
        return station.call("/calibration/status")["intrinsic_gripper_done"] is True
    with robot_stand.Robot() as robot, robot_stand.Station(
            tmp_path / "anna", robot, product_python, account=(me, "Anna"), shared=kit) as station:
        assert says(station, "own")["present"], "before the tier runs the station knows it"
        station.start()
        robot.until(powered=True, beaten=True)
        assert says(station, "own")["present"]
        robot.exchange(2)
        said = says(station, "arm_changed")
        assert (said["present"], said["message"]) == (False, texts_de.CALIBRATION_DE["arm_changed"])
        station.stop()
        station.start()
        assert says(station, "other_arm")["message"] == texts_de.CALIBRATION_DE["other_arm"]
        robot.exchange(1)
        says(station, "arm_changed")
        station.stop()
        station.start()
        assert says(station, "own")["present"]
        assert json.loads((folder / kit_calib.CALIBRATION / "arm_check.json").read_text("utf-8"))["board"] == ONE
        station.stop()
