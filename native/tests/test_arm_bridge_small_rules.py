# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm bridge's rules that no other test would miss (spec C, C4-09; the second check's R2).

Every statement of the bridge was taken out and every condition turned, one at a time; what nothing noticed was taken out for
good or has its test here."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import time
import types

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
import fake_link  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
TURNED = (50 - 2048) * 0.0015339807878856412     # joint 2 past its end: today's driver refuses it
HIDDEN = next(code.name for code in codes.CODES if not code.displayed and code.name not in ("ok", "boot"))


@pytest.fixture(autouse=True)
def nobody_waits_for_the_glide(monkeypatch):
    from bridge_rig import hurries

    hurries(monkeypatch)


@pytest.fixture(autouse=True)
def the_shim():
    import bridge_rig  # noqa: F401  (before a test names a message)


def rig_at(position=START, link=None, **how):
    from bridge_rig import Rig

    return Rig(link or fake_link.FakeLink(position), **how)


def switch(rig, on: bool):
    from std_srvs.srv import SetBool

    return rig.call(SetBool, "/v1/set_torque", data=on)


def whats(rig) -> list:
    return [what for what, _ in rig.asked()]


def limp(rig):
    rig.until(lambda: rig.bridge.readings.newest and rig.bridge.holds())
    return rig


# ── the card ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_card_changes_at_once_and_not_with_the_next_second():
    with rig_at() as rig:
        rig.ready()
        for _ in range(5):
            assert rig.activate().success
            rig.state("activating", 0.4)
            rig.state("active")


def test_a_press_without_an_arm_is_a_failure_on_the_card_and_one_in_a_cloud_run_is_none():
    with rig_at() as rig:
        rig.ready()
        rig.server.start_a_run()
        assert rig.activate().message == ours.RUN_IS_ON_DE
        time.sleep(0.2)
        assert rig.states[-1]["state"] == "idle", "nothing is wrong with the arm"
        rig.server.on_inference = False
        rig.link.link_state("absent", "absent", "no_board")
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        assert rig.activate().message == rig.state("failed")["message"] == fake_link.sentence("no_board")
        rig.bridge.activation.power("")
        assert rig.states[-1]["state"] == "failed", "that failure is not about the arm's power, so its power ends nothing"


def test_a_press_while_the_board_still_leaves_the_cloud_run_is_refused():
    """The run is over for the node, the board has not answered ``hold`` yet, and there it would refuse every motion."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        rig.server.start_a_run()
        rig.server.rail.publish(message([(0.0, START)]))
        rig.until(lambda: rig.bridge.rail.in_setpoint and "setpoint" in whats(rig))
        rig.link.answer("mode", *["busy"] * 200)
        rig.server._end_inference()
        rig.until(lambda: not rig.server.on_inference)
        assert rig.activate().message == ours.RUN_IS_ON_DE


def test_a_press_for_an_arm_nobody_reads_is_a_failure_that_no_power_ends():
    """The readings stopped and nobody said why yet: the press is the first to know."""
    from edubotics_robot.arm_bridge import driver

    with rig_at() as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        time.sleep(0.6)
        assert rig.states[-1]["state"] == "idle"
        assert rig.activate().message == rig.state("failed", 0.5)["message"] == driver.agent.MSG_NO_JOINTS
        rig.bridge.activation.power("")
        time.sleep(0.1)
        assert rig.states[-1]["state"] == "failed"


@pytest.mark.parametrize("follower", ["connecting", "lost"])
def test_a_press_without_a_reason_of_the_link_has_one_of_ours(follower):
    """Some codes are never shown, and an empty refusal is no answer."""
    from edubotics_robot.arm_bridge import driver
    from edubotics_robot.arm_bridge.link_iface import LinkState

    with rig_at() as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: rig.link.on_link_state(LinkState(follower, "absent", HIDDEN, "")))
        answer = rig.activate()
        assert (answer.success, answer.message) == (False, driver.agent.MSG_NO_JOINTS)


@pytest.mark.parametrize("answer, says", [(HIDDEN, ours.ACTIVATION_FAILED_DE), ("busy", fake_link.sentence("busy"))])
def test_latches_that_stay_send_no_arm_home(answer, says):
    """Refused by a code nobody shows, or the answer lost and no reading after it: neither is „cleared“."""
    with rig_at() as rig:
        rig.ready()
        rig.link.latch("tracking_stop")
        rig.link.answer("clear_latch", answer)
        rig.link.meanwhile("clear_latch", lambda: rig.link.on_its_thread(
            lambda: setattr(rig.link, "sampling", answer != "busy")))
        assert rig.activate().success
        rig.until(lambda: rig.states[-1]["message"] == says)
        assert rig.states[-1]["state"] == "failed" and "trajectory" not in whats(rig)


def test_a_robot_that_starts_is_not_called_limp_a_moment_before_it_is_stiff():
    from edubotics_robot.arm_bridge import driver

    with rig_at() as rig:
        assert rig.until(lambda: rig.states)[0]["message"] == driver.agent.MSG_IDLE
        rig.until(lambda: rig.states[-1]["message"] == ours.ARM_IS_STIFF_DE)
        assert ours.ARM_IS_LIMP_DE not in {state["message"] for state in rig.states}


# ── the arm's power ──────────────────────────────────────────────────────────────────────────────────────────

def test_a_start_on_an_arm_that_is_held_says_so(capfd):
    with rig_at(link=fake_link.FakeLink(START, state="hold")) as rig:
        rig.until(lambda: not rig.bridge.power.by_itself)
        assert "energise" not in whats(rig)
    assert capfd.readouterr().err.count(f"[INFO] {ours.ARM_IS_STIFF_DE}") == 1


@pytest.mark.parametrize("latch", ["stop_key", "idle_torque_off"])
def test_the_start_leaves_an_arm_alone_that_somebody_or_the_board_let_go_of(latch):
    link = fake_link.FakeLink(START)
    link.latches = frozenset({latch})
    with rig_at(link=link) as rig:
        limp(rig)
        time.sleep(0.6)
        assert "energise" not in whats(rig) and rig.states[-1]["message"] == link.latch_sentence(latch)
        assert rig.activate().success and rig.state("active")


def test_a_joint_that_is_still_turned_is_looked_at_as_often_as_a_hand_needs(monkeypatch):
    """Its number stands in the sentence: twenty looks a second would be twenty cards a second."""
    from edubotics_robot.arm_bridge import torque

    with rig_at([0.0, TURNED, *START[2:]], asked_for=False) as rig:
        limp(rig)
        assert not rig.activate().success
        looks: list = []
        whole = torque.driver.look
        monkeypatch.setattr(torque.driver, "look", lambda position: looks.append(1) or whole(position))
        time.sleep(1.5)
        assert len(looks) <= 1


def test_a_later_refusal_of_the_board_is_not_taken_back_by_a_look():
    """The tick had begun for a turned joint; meanwhile a press was refused by the board for another reason."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.answer("energise", "wrongway")
        assert not switch(rig, True).success
        rig.bridge.power._look_again(time.monotonic())
        assert rig.bridge.power.refusal.code == "wrongway"


def test_an_arm_that_hangs_by_some_servos_gets_no_power_while_nobody_beats():
    """Its row says „under power“ already, by the reading; that is no word that somebody holds it."""
    with rig_at() as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: setattr(rig.link, "one_lost_its_power", True))
        rig.server.sees = False
        rig.row(held=False, torqued=True)
        assert switch(rig, True).message == ours.STATION_SILENT_DE and whats(rig).count("energise") == 1


def test_the_torque_that_is_on_its_way_is_not_taken_back_by_a_reading_from_before_it():
    """A hundred readings of a limp arm come while the board is asked; the station heard „it comes“ and must go on so."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.row(torqued=False)
        before = len(rig.control.rows)
        rig.link.meanwhile("energise", lambda: time.sleep(1.6))
        assert switch(rig, True).success
        assert len(rig.control.rows) > before and all(row["torqued"] for row in rig.control.rows[before:])


def test_a_torque_the_station_did_not_hear_of_is_not_on_its_way(monkeypatch):
    """Also when no reading comes that would say so."""
    with rig_at(asked_for=False) as rig:
        limp(rig)

        def deaf(_within) -> bool:
            rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
            return False
        monkeypatch.setattr(rig.bridge.power, "_tell", deaf)
        assert not switch(rig, True).success and rig.bridge.power.coming is False


@pytest.mark.parametrize("answer, sampling", [("bus_fault", True), ("busy", True), ("busy", False)])
def test_an_off_that_did_not_happen_is_none(answer, sampling):
    """Refused, lost with the arm still stiff, or lost with nobody to look: the student is told, and it is no hand guiding."""
    with rig_at() as rig:
        rig.ready()
        rig.link.answer("torque_off", answer)
        rig.link.meanwhile("torque_off", lambda: rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", sampling)))
        said = switch(rig, False)
        assert (said.success, said.message) == (False, fake_link.sentence(answer))
        assert not rig.bridge.power.in_the_hand


def test_an_off_for_an_arm_nobody_ever_saw_is_answered():
    link = fake_link.FakeLink(START)
    link.sampling = False
    with rig_at(link=link, asked_for=False) as rig:
        assert switch(rig, False).success and not rig.bridge.power.in_the_hand


@pytest.mark.parametrize("moment", ["before it", "once it is decided", "once it has its number", "after it"])
def test_an_off_is_the_last_word_whenever_the_start_s_own_try_reads(moment):
    """An „off“ ends „by itself“ and takes a new number, two steps; the start's own try reads the two, and then goes its way. Its
    reads stand in every gap of the „off“ here, and its way comes after it: the arm may never come stiff then, nor later."""
    from edubotics_robot.arm_bridge import torque

    with rig_at(spins=False) as rig:
        power, rail = rig.bridge.power, rig.bridge.rail
        rig.bridge.heartbeat.beat()
        rig.until(lambda: rig.bridge.readings.now(1.0) and rig.bridge.holds())
        has_read, goes_on = threading.Event(), threading.Event()
        holds, interrupted = power._held, rail.interrupted

        def tries() -> None:
            try:
                power.tick()
            finally:
                has_read.set()
        trying = threading.Thread(target=tries, daemon=True)

        def stops_there() -> bool:                       # the first thing it asks once it has read
            has_read.set()
            goes_on.wait(10)
            return holds()

        def reads(now: str) -> None:
            if now == moment:
                power._held = stops_there
                trying.start()
                assert has_read.wait(10)

        def takes_its_number(**since) -> int:
            reads("once it is decided")
            number = interrupted(**since)
            reads("once it has its number")
            return number
        rail.interrupted = takes_its_number
        reads("before it")
        answer = torque.Services(rail, power, rig.bridge.motions, rig.bridge.events.over).on_request(
            types.SimpleNamespace(data=False), types.SimpleNamespace())
        reads("after it")
        rig.bridge.heartbeat.beat()
        goes_on.set()
        trying.join(10)
        assert not trying.is_alive() and answer.success and rig.link.state == "limp", whats(rig)
        rig.bridge.heartbeat.beat()
        power.tick()
        assert rig.link.state == "limp", "nor by the next one"


@pytest.mark.parametrize("profile, waits", [("tower_v1", True), ("legacy", False)])
def test_only_a_tower_makes_the_way_home_wait_for_the_pull_in(monkeypatch, profile, waits):
    """The claw is squeezed shut, 0.25 rad outside: the servos take 0.8 s for it."""
    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", profile)
    with rig_at([0.0, 1.2, 1.2, 0.0, 0.0, -0.25], asked_for=False) as rig:
        limp(rig)
        assert rig.activate().success
        rig.until(lambda: "trajectory" in whats(rig))
        at = {call.what: call.at for call in rig.link.calls}
        assert (at["trajectory"] - at["energise"] > 0.6) is waits


def test_an_arm_that_falls_silent_in_the_pull_in_is_named_so(monkeypatch):
    from edubotics_robot.arm_bridge import driver

    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")
    with rig_at([0.0, 1.2, 1.2, 0.0, 0.0, -0.25], asked_for=False) as rig:
        limp(rig)
        assert rig.activate().success
        time.sleep(0.3)
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        assert rig.state("failed")["message"] == driver.node.TOWER_GLIDE_UNJUDGEABLE_DE


def test_an_arm_somebody_let_go_of_in_the_pull_in_is_no_fault_of_the_tower(monkeypatch):
    """A limp claw is not drawn in, so the tower cannot judge it. The reason is the student's „off“ all the same."""
    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")
    with rig_at([0.0, 1.2, 1.2, 0.0, 0.0, -0.25], asked_for=False) as rig:
        limp(rig)
        assert rig.activate().success
        time.sleep(0.2)
        assert switch(rig, False).success
        assert rig.state("idle")["message"] == ours.ARM_IS_LIMP_DE
        assert "failed" not in {state["state"] for state in rig.states}


# ── the rail ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_run_that_is_being_ended_asks_the_board_for_nothing_more():
    """The node is slow to end it: its tick goes on for a while, and each row would ask for the mode again."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        rig.server._end_inference = lambda *given, **more: True
        rig.server.start_a_run()
        rig.link.meanwhile("mode", lambda: rig.link.latch("stop_key"))
        rig.link.answer("mode", "ok")
        for _ in range(4):
            rig.server.rail.publish(message([(0.0, START)]))
            time.sleep(0.1)
        assert [asked for asked in rig.asked("energise")] == [("mode", ("setpoint",))]


def test_a_message_of_a_run_that_is_no_cloud_run_goes_nowhere():
    """The node says it infers and has no run yet: nothing to end, and nobody to move the arm for."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        rig.server.on_inference = True
        rig.server.rail.publish(message([(0.0, START)]))
        time.sleep(0.3)
        assert whats(rig) == ["energise"] and rig.server.ends == [] and not rig.bridge.rail.in_setpoint


def test_a_mode_that_a_stop_overtook_is_not_entered():
    """The board stands where it stood; the next row asks again."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        rig.link.answer("mode", "overtaken")
        rig.server.start_a_run()
        rig.server.rail.publish(message([(0.0, START)]))
        rig.until(lambda: "mode" in whats(rig))
        time.sleep(0.2)
        assert "setpoint" not in whats(rig) and not rig.bridge.rail.in_setpoint
        rig.server.rail.publish(message([(0.0, START)]))
        rig.until(lambda: "setpoint" in whats(rig))


def test_a_cloud_run_takes_the_arm_from_whoever_checks_an_arrival():
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        before = rig.bridge.rail.generation
        rig.server.start_a_run()
        rig.server.rail.publish(message([(0.0, START)]))
        rig.until(lambda: "setpoint" in whats(rig))
        assert rig.bridge.rail.generation != before


def test_an_arm_that_is_let_go_of_in_a_cloud_run_ends_the_run_by_the_board_s_word_alone():
    """What interrupts the arm without a word for the page is no reason the page could show."""
    with rig_at() as rig:
        rig.ready()
        rig.server.start_a_run()
        rig.bridge.rail.interrupted()
        time.sleep(0.3)
        assert rig.server.ends == []


# ── what is said ─────────────────────────────────────────────────────────────────────────────────────────────

def test_a_change_of_the_arm_s_power_is_said_at_once():
    """And not when the rows are looked at the next time, twice a second."""
    with rig_at() as rig:
        rig.ready()
        rig.row(torqued=True)
        took = []
        for on in (False, True) * 4:
            switch(rig, on)
            begun = time.monotonic()
            rig.until(lambda on=on: rig.control.rows[-1]["torqued"] is on)
            took.append(time.monotonic() - begun)
        assert sorted(took)[-2] < 0.3, took


def test_a_link_that_is_gone_is_the_reason_and_not_an_older_refusal():
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.answer("energise", "wrongway")
        switch(rig, True)
        rig.row(follower_code="wrongway")
        rig.link.link_state("absent", "absent", "no_board")
        rig.row(follower_code="no_board", follower_message=fake_link.sentence("no_board"))


def test_another_event_is_no_name_for_a_servo_that_falls_silent_later():
    from edubotics_robot.arm_bridge import driver

    with rig_at() as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        rig.link.say("traj_done")
        rig.link.latch("stop_key")
        time.sleep(0.6)
        assert rig.activate().message == driver.agent.MSG_NO_JOINTS


def test_an_error_nobody_foresaw_does_not_end_what_the_station_hears(monkeypatch):
    """Without that thread the station hears of the arm no more, beside an arm that is held. While it cannot say how the arm is,
    nobody is told that it is well, and no torque comes."""
    from edubotics_robot.arm_bridge import events

    said, lines, fails = [], [], threading.Event()
    monkeypatch.setattr(events, "ROWS_S", 0.01)
    monkeypatch.setattr(events._LOGGER, "error", lines.append)

    def composed() -> dict:
        if fails.is_set():
            raise KeyError("follower")
        return {"held": True}
    rows = events.Rows(types.SimpleNamespace(send=lambda event, **row: said.append(row)), composed)
    rows.start()
    try:
        assert rows.tell_now(5.0) == {"held": True}
        fails.set()
        assert rows.tell_now(0.5) is None
        fails.clear()
        assert rows.tell_now(5.0) == {"held": True}
        assert 1 <= len(lines) <= 3 and "KeyError" in lines[0], "said once and then every power of ten"
    finally:
        rows.over = True


def test_every_line_of_the_protokoll_has_one_marker(capfd):
    with rig_at() as rig:
        rig.ready()
        rig.link.latch("stop_key")
        rig.until(lambda: fake_link.sentence("stop_key") in rig.notices())
    said = capfd.readouterr().err
    assert fake_link.sentence("stop_key").startswith("[STOPP]") and "[WARNUNG] [" not in said


def test_a_link_that_stays_away_is_lost_once(monkeypatch):
    from edubotics_robot.arm_bridge import events

    monkeypatch.setattr(events, "MENDED_S", 0.3)
    with rig_at() as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        rig.link.link_state("connecting", "absent", "session")
        rig.state("failed")
        generation = rig.bridge.rail.generation
        time.sleep(0.5)
        assert rig.bridge.rail.generation == generation


def test_a_leader_on_the_follower_s_bus_is_the_follower_s_verdict():
    """Its code begins like a leader's. No arm can start with it."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.link_state("absent", "absent", "leader_on_follower_bus")
        rig.row(follower_code="leader_on_follower_bus", leader_code="leader_absent", leader_message="")


@pytest.mark.parametrize("first, second, news", [
    (("absent", "no_board"), ("absent", "no_board"), False), (("absent", "no_board"), ("lost", "no_board"), True),
    (("absent", "no_board"), ("absent", "firmware_too_old"), True)])
def test_a_link_that_says_the_same_twice_has_no_news(first, second, news):
    with rig_at() as rig:
        rig.ready()
        rig.link.link_state(first[0], "absent", first[1])
        generation = rig.bridge.rail.generation
        rig.link.link_state(second[0], "absent", second[1])
        assert (rig.bridge.rail.generation != generation) is news


def test_a_publisher_that_breaks_is_heard_while_the_node_lives():
    """After the stop nobody listens any more, and that is no fault."""
    from edubotics_runtime.errors import RCLError

    class Broken:
        def publish(self, _message) -> None:
            raise RCLError("no")
    with rig_at() as rig:
        rig.ready()
        with pytest.raises(RCLError):
            rig.bridge._publish(Broken(), None)
        rig.context.try_shutdown()
        rig.bridge._publish(Broken(), None)


def test_the_board_is_asked_for_its_servos_once_and_seldom_while_it_does_not_answer(monkeypatch):
    from edubotics_robot.arm_bridge import bridge

    with monkeypatch.context() as patch, rig_at() as rig:
        patch.setattr(bridge, "FIND_AGAIN_S", 0.05)
        rig.ready()
        time.sleep(0.5)
        assert sum(call.what == "finding" for call in rig.link.calls) == 1
    link = fake_link.FakeLink(START)
    link.found = None
    with rig_at(link=link) as rig:
        rig.ready()
        time.sleep(1.0)
        assert sum(call.what == "finding" for call in link.calls) == 1, "each may take two seconds of the tick"


def test_an_arm_without_a_gap_is_no_line_in_the_log(monkeypatch):
    from edubotics_robot.arm_bridge import bridge

    lines: list = []
    monkeypatch.setattr(bridge, "COUNTED_S", 0.1)
    monkeypatch.setattr(bridge._LOGGER, "warning", lines.append)
    with rig_at() as rig:
        rig.ready()
        time.sleep(0.6)
    assert not [line for line in lines if "missed a servo" in line]


# ── before there is a node, and without a link ───────────────────────────────────────────────────────────────

def test_a_latch_before_there_is_a_node_stops_nothing_on_the_link_s_thread():
    """The import of the node's file takes seconds, and the board speaks from the first one."""
    from bridge_rig import Control
    from edubotics_robot.arm_bridge.bridge import ArmBridge

    link = fake_link.FakeLink(START)
    bridge = ArmBridge(link, Control(), True)
    try:
        bridge.connect()
        link.latch("stop_key")
        seen = bridge.readings.newest
        time.sleep(0.2)
        assert bridge.readings.newest is not seen and link._thread.is_alive()
        assert bridge.activation.message == fake_link.sentence("stop_key")
    finally:
        bridge.rows.over = True
        link.close()


@pytest.mark.parametrize("code, state", [("busy", "connecting"), ("armlink_gone", "absent")])
def test_what_no_connection_means_is_said_unless_the_link_said_more(code, state):
    from bridge_rig import Control
    from edubotics_robot.arm_bridge.bridge import ArmBridge
    from edubotics_robot.arm_bridge.link_iface import LinkState

    link = fake_link.FakeLink(START, connects=code)
    bridge = ArmBridge(link, Control(), True)
    bridge.rows.over = True
    bridge.connect()
    link.close()
    assert bridge.events.link_state == LinkState(state, "absent", code, fake_link.sentence(code))
    more = LinkState("absent", "absent", "no_board", fake_link.sentence("no_board"))
    bridge.events.link_state = more
    bridge.connect = None
    link.connect = lambda within: link_iface_answer(code)
    type(bridge).connect(bridge)
    assert bridge.events.link_state == more


def link_iface_answer(code: str):
    from edubotics_robot.arm_bridge.link_iface import Answer

    return Answer(False, code, fake_link.sentence(code))


def test_the_board_s_clock_is_read_anew_after_the_link_was_away():
    """Its time went on or began again meanwhile: a reading must not be dated by the old one."""
    with rig_at() as rig:
        rig.ready()
        clock = rig.bridge.readings._map
        rig.link.link_state("lost", "absent", "no_board")
        rig.link.link_state("ok", "absent", "ok")
        assert rig.bridge.readings._map is not clock
