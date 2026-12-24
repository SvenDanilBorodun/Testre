# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a station leaves of the arm, however it ends (spec C, C4-08b): the next account at the PC reads it out of the robot's
lock, and may stand beside an arm that its board alone holds for minutes.

Every way is walked by the real supervisor, kit and lock with real children. The rule: nobody knows means that it may fall. So
a way that forgets to say something leaves a word too many, never one too few; and an arm that is known to be limp frightens
nobody, whichever way it went.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import station_children  # noqa: E402
from test_system_api_contract import EVA, Station, disk  # noqa: E402,F401
from edubotics_station import arm_watch, kit_state, supervisor  # noqa: E402

pytestmark = pytest.mark.stack


def leaves(station, **how) -> None:
    station.supervisor.leave(**how)
    station.supervisor.done.result(60)
    station.kit.release()                        # ``__main__``, on every way out of ``_run``


def stop(station) -> None:
    station.ask("stop", within_s=60)
    station.let_go()


def logoff(station) -> None:
    leaves(station, session_end=True)


def window_closed(station) -> None:
    leaves(station)


def a_station_that_fails(station) -> None:
    """``_run`` raises: nobody tells the supervisor, and the children end with the process."""
    station.kit.release()


def killed(station) -> None:
    os.close(station.kit._held)
    station.kit._held = None


def crashes(station) -> None:
    for _ in range(supervisor.CRASHES):
        station.wait_for(supervisor.UP)
        station.kill("robot")
        station.wait_for(supervisor.WAITING, supervisor.DOWN)
    station.wait_for(supervisor.DOWN)
    station.let_go()


HANGS, DEAF = {"hangs": True}, {"ignores_shutdown": True}
WAYS = {
    "stop": (stop, {}, {}), "stop of a tier that hangs already": (stop, HANGS, {}), "stop of one that hangs on it": (stop, DEAF, {}),
    "stop beside an arm link that hangs": (stop, {}, {"ignores_the_end": True}),
    "logoff": (logoff, {}, {}), "logoff, the tier hangs already": (logoff, HANGS, {}), "logoff, it hangs on it": (logoff, DEAF, {}),
    "logoff beside an arm link that hangs": (logoff, {}, {"ignores_the_end": True}),
    "window closed": (window_closed, {}, {}), "window closed, the tier hangs already": (window_closed, HANGS, {}),
    "three crashes": (crashes, {}, {}), "the station fails": (a_station_that_fails, {}, {}),
    "the station fails beside a tier that hangs": (a_station_that_fails, HANGS, {}), "killed": (killed, {}, {}),
}


@pytest.fixture
def quick(monkeypatch):
    for name, seconds in (("ROBOT_TIER_STOP_BUDGET_S", 0.5), ("ARM_LINK_END_S", 0.5), ("SESSION_END_BUDGET_S", 0.5), ("RESPAWN_S", 0.05)):
        monkeypatch.setattr(supervisor, name, seconds)


def up(station, powered: bool, robot: dict) -> None:
    arm = {"arm": {"torqued": powered}}
    station.stage.order(robot=arm)
    assert station.ask("start").outcome == supervisor.STARTED
    until(station, lambda: station.supervisor.verdict.torqued is powered and not station.supervisor.arm_is_alone)
    station.the_pair_is_connected()
    station.stage.order(robot={**arm, **robot})


def until(station, there) -> None:
    end = time.monotonic() + 30
    while not there():
        assert time.monotonic() < end, station.supervisor.verdict
        time.sleep(0.01)


@pytest.mark.parametrize("way", WAYS)
def test_the_next_one_at_the_pc_knows_of_an_arm_under_power(tmp_path, quick, way):
    end, robot, arm_link = WAYS[way]
    with Station(tmp_path, robot={**robot, "arm": {"torqued": True}}, arm_link=arm_link) as station:
        up(station, True, robot)
        end(station)
        left_s = kit_state.KitState(station.kit.root, False, EVA).arm_left_s()
        assert arm_watch.LETS_GO_S - 60 < left_s <= arm_watch.LETS_GO_S, station.log()[-20:]


@pytest.mark.parametrize("way", [way for way in WAYS if way != "killed"])
def test_an_arm_that_is_known_to_be_limp_frightens_nobody(tmp_path, quick, way):
    """Killed is left out: nobody can write down what it knew."""
    end, robot, arm_link = WAYS[way]
    with Station(tmp_path, robot={**robot, "arm": {"torqued": False}}, arm_link=arm_link) as station:
        up(station, False, robot)
        end(station)
        assert kit_state.KitState(station.kit.root, False, EVA).arm_left_s() == 0.0


@pytest.mark.parametrize("end", [logoff, window_closed], ids=["logoff", "window closed"])
def test_a_tier_that_no_kill_ends_is_left_as_one_that_may_have_held_the_arm(tmp_path, quick, monkeypatch, end):
    monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
    with Station(tmp_path, robot={"arm": {"torqued": True}}) as station:
        up(station, True, DEAF)
        monkeypatch.setattr(supervisor._Child, "kill", lambda child: None)
        end(station)
        assert kit_state.KitState(station.kit.root, False, EVA).arm_left_s() > arm_watch.LETS_GO_S - 60


def test_a_logoff_before_the_tier_said_anything_goes_by_the_look(tmp_path, quick):
    """It is on its way, and nobody knows how the arm is: the look could not say either."""
    for torqued, left in ((None, True), (False, False)):
        folder = tmp_path / str(torqued)
        with Station(folder, robot={"mute": True, "ready": False},
                     arm_link={"verdict": {**station_children.FOUND, "torqued": torqued}}) as station:
            station.supervisor.ask("start")
            station.wait_for(supervisor.STARTING)
            logoff(station)
            assert (kit_state.KitState(station.kit.root, False, EVA).arm_left_s() > 0) is left
