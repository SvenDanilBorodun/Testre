# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What comes later wins, and an answer that is lost is no „no“ (spec C, C4-09; the check's findings M1 and m1 to m9).

Chosen moments, which run on Windows too; ``test_arm_bridge_walk.py`` has the random ones on spec B's board."""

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
import reference_paths  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
KEY_DE = fake_link.sentence("stop_key")


@pytest.fixture(autouse=True)
def a_short_way_home(monkeypatch):
    import bridge_rig  # noqa: F401  (the shim, before a test names a message)
    from edubotics_robot.arm_bridge import driver, home

    monkeypatch.setattr(driver.node.build_boot_home, "__defaults__", (0.4, 50.0))
    monkeypatch.setattr(home, "CHECKED_AFTER_S", 0.6)


def rig_at(position=START, **how):
    from bridge_rig import Rig

    link = fake_link.FakeLink(position, **{key: how.pop(key) for key in ("state",) if key in how})
    return Rig(link, **how)


def limp(rig):
    """The arm is there, limp, and nothing by itself changes that."""
    rig.until(lambda: rig.bridge.readings.newest and rig.bridge.holds())
    return rig


def switch(rig, on: bool):
    from std_srvs.srv import SetBool

    return rig.call(SetBool, "/v1/set_torque", data=on)


def sends_home(rig):
    from std_srvs.srv import Trigger

    return rig.call(Trigger, "/v1/home")


def whats(rig) -> list:
    return [what for what, _ in rig.asked()]


def unwell(rig) -> str:
    return rig.state("failed")["message"]


# ── something newer, in every wait of a press ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("standing", [False, True])
@pytest.mark.parametrize("what", ["stop_key", "restart_hold", "link_lost"])
def test_a_stop_during_the_torque_on_is_not_wiped_out(what, standing):
    """It latched while the press waited for the arm's power: the press began before it and clears nothing. ``standing``: a
    latch of before that this press would have cleared."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        if standing:
            rig.link.on_its_thread(lambda: setattr(rig.link, "latches", frozenset({"tracking_stop"})))
            rig.until(lambda: rig.bridge.readings.newest.latches)
        rig.link.meanwhile("energise", lambda: rig.link.latch(what))
        answer = rig.activate()
        assert not answer.success and answer.message == ours.OVERTAKEN_DE or answer.success
        time.sleep(0.6)
        assert whats(rig) == ["energise"], "neither cleared nor moved"
        assert what in rig.bridge.readings.newest.latches and unwell(rig) == ours.over(fake_link.sentence(what))


def test_a_student_who_lets_go_while_a_press_waits_for_the_torque_has_a_limp_arm():
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.meanwhile("energise", lambda: switch(rig, False))
        rig.activate()
        time.sleep(0.6)
        assert whats(rig) == ["energise", "torque_off"], "the off was first at the board, so the torque-on is not sent any more"
        assert rig.bridge.readings.newest.state == "limp" and rig.state("idle")["message"] == ours.ARM_IS_LIMP_DE


def test_an_off_waits_for_no_torque_on_and_is_answered_while_the_node_listens():
    """The node gives its torque service 3.0 s. An „off“ behind a torque-on whose answer got lost came after its own error
    message; an „on“ took up to six seconds and was believed to have failed."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        answers: list = []

        def asks() -> None:
            for on in (False, True):             # and the „on“ has the press before it
                begun = time.monotonic()
                answers.append((switch(rig, on), time.monotonic() - begun))
        rig.link.meanwhile("energise", asks)
        rig.activate()                           # answered after both, or they would have waited for it
        (off, off_s), (on, on_s) = answers
        assert off.success and (on.success, on.message) == (False, ours.STATION_SILENT_DE) and max(off_s, on_s) < 3.0
        rig.until(lambda: rig.bridge.readings.newest.state == "limp")
        time.sleep(0.3)
        assert rig.bridge.readings.newest.state == "limp"


def test_an_overtaken_press_leaves_the_card_with_what_still_stands():
    """The board stopped for something before this press, and an „off“ came before the press had freed it."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.latch("tracking_stop")
        rig.link.meanwhile("energise", lambda: switch(rig, False))
        rig.activate()
        time.sleep(0.6)
        assert unwell(rig) == rig.link.latch_sentence("tracking_stop")


@pytest.mark.parametrize("asks", ["the press", "/v1/home", "the torque service"])
def test_who_lets_go_before_the_torque_is_asked_for_gets_no_torque(asks):
    """The one who asked still waits for a reading then."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        time.sleep(0.05)
        answers: list = []
        ask = {"the press": rig.activate, "/v1/home": lambda: sends_home(rig), "the torque service": lambda: switch(rig, True)}[asks]
        asking = threading.Thread(target=lambda: answers.append(ask()))
        asking.start()
        rig.until(rig.bridge.power._asking.locked)
        off = threading.Thread(target=switch, args=(rig, False))
        off.start()
        time.sleep(0.1)
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))
        asking.join(10)
        off.join(10)
        assert (answers[0].success, answers[0].message) == (False, ours.OVERTAKEN_DE)
        assert whats(rig) == ["torque_off"] and rig.bridge.readings.newest.state == "limp"
        assert rig.state("idle")["message"] == ours.ARM_IS_LIMP_DE, "nothing is wrong with the robot"
        assert not [row for row in rig.control.rows if row["follower_code"] == "overtaken"], "nor on the System page"


def test_the_way_home_of_a_service_that_something_overtook_says_so():
    with rig_at() as rig:
        rig.ready()
        rig.link.answer("trajectory", "overtaken")
        answer = sends_home(rig)
        assert (answer.success, answer.message) == (False, ours.OVERTAKEN_DE)


def test_a_reading_is_judged_before_it_wakes_who_waits_for_it():
    """Its event got lost, so the latch comes with the very reading a press waits for: that press must not clear it. And the
    first reading after a silent second says „look again“ before anybody goes by it."""
    from edubotics_robot.arm_bridge import driver

    with rig_at() as rig:
        rig.ready()
        for part in (rig.bridge.events, rig.bridge.power):
            slow = part.on_sample
            part.on_sample = lambda sample, slow=slow: (time.sleep(0.03), slow(sample))
        since, seen = rig.bridge.home.set_out(), []
        waits = threading.Thread(target=lambda: seen.append(
            (rig.bridge.readings.until_latched(), rig.bridge.rail.generation)))
        rig.bridge.readings.until_latched = lambda: next(
            sample for sample in iter(lambda: rig.bridge.readings.after(time.monotonic(), 2.0), None) if sample.latches)
        waits.start()
        time.sleep(0.1)
        rig.link.latch("tracking_stop", event=False)
        waits.join(10)
        assert seen and seen[0][1] != since
        assert switch(rig, False).success and rig.bridge.power.in_the_hand
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        time.sleep(1.2)
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))
        assert rig.bridge.readings.after(time.monotonic(), 2.0) and not rig.bridge.power.in_the_hand
        assert driver.look(START).code == "ok"


def test_a_late_refusal_leaves_the_newer_word_on_the_card():
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.meanwhile("energise", lambda: rig.link.latch("stop_key"))
        rig.link.answer("energise", "wrongway")
        assert not rig.activate().success
        time.sleep(0.3)
        assert unwell(rig) == KEY_DE


def test_a_refused_torque_on_says_nothing_about_an_activated_robot():
    """The student let go of it and the service refuses its „on“: the answer says so, and the card is not about that."""
    with rig_at() as rig:
        rig.ready()
        rig.activate()
        rig.state("active")
        assert switch(rig, False).success
        rig.link.answer("energise", "wrongway")
        answer = switch(rig, True)
        assert (answer.success, answer.message) == (False, fake_link.sentence("wrongway"))
        time.sleep(1.2)
        assert rig.states[-1]["state"] == "active"


# ── an answer that is lost ───────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("what", ["energise", "clear_latch", "trajectory"])
def test_a_press_goes_on_when_the_board_did_it_and_only_the_answer_is_lost(what):
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.latch("stop_key")
        rig.link.on_its_thread(lambda: setattr(rig.link, "state", "limp"))
        rig.until(lambda: rig.bridge.readings.newest.latches and not rig.bridge.readings.newest.powered)
        rig.link.lose(what)
        assert rig.activate().success
        rig.state("active")
        assert whats(rig) == ["energise", "clear_latch", "trajectory"]
        assert max(abs(a - b) for a, b in zip(rig.bridge.readings.newest.position, [0.0, 0.64, 0.64, 0.0, 0.0, 0.9])) < 0.02


def test_an_off_ends_what_a_torque_on_was_refused_for():
    """Whoever does without power has nothing to be told about it."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.answer("energise", "wrongway")
        assert not switch(rig, True).success
        rig.row(follower_code="wrongway")
        assert switch(rig, False).success
        rig.row(follower_code="ok", follower_message="")


def test_a_way_home_for_an_arm_nobody_ever_saw_says_so():
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge import driver

    link = fake_link.FakeLink(START)
    link.sampling = False
    with Rig(link, asked_for=False) as rig:
        answer = sends_home(rig)
        assert (answer.success, answer.message) == (False, driver.agent.MSG_NO_JOINTS) and "trajectory" not in whats(rig)


def test_a_glide_that_never_reached_the_board_is_seen_at_the_arrival():
    """Sent once more from where the arm stands, as the driver does with one that fell short."""
    with rig_at([0.6, *START[1:]]) as rig:
        rig.ready()
        rig.link.answer("trajectory", "busy")
        assert rig.activate().success and rig.state("active")
        assert whats(rig).count("trajectory") == 2 and abs(rig.bridge.readings.newest.position[0]) < 0.02


def test_what_a_lost_answer_did_is_read_from_a_new_reading(monkeypatch):
    """The last one is from before the request."""
    from edubotics_robot.arm_bridge import torque

    monkeypatch.setattr(torque, "SEEN_S", 5.0)
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.on_its_thread(lambda: (setattr(rig.link, "sampling", False), setattr(rig.link, "state", "hold")))
        assert not rig.bridge.readings.newest.torqued
        threading.Timer(0.03, lambda: setattr(rig.link, "sampling", True)).start()
        assert rig.bridge.power._seen(lambda sample: sample.torqued)


def test_an_off_whose_answer_is_lost_is_an_off():
    with rig_at() as rig:
        rig.ready()
        rig.link.lose("torque_off")
        assert switch(rig, False).success


def test_a_mode_whose_answer_is_lost_is_taken_back():
    """The board may stand in ``setpoint``, where every other motion is refused: it is told to hold until it answers."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        rig.link.lose("mode")
        rig.server.start_a_run()
        rig.server.rail.publish(message([(0.0, START)]))
        rig.until(lambda: rig.link.state == "hold" and ("mode", ("hold",)) in rig.asked())
        rig.until(lambda: not rig.bridge.rail.in_setpoint)
        assert [reason for _, _, reason, _ in rig.server.ends] == [fake_link.sentence("busy")]
        assert sends_home(rig).success, "the rail is free again"


def test_a_refusal_ends_with_the_first_reading_that_shows_the_arm_under_power():
    """The torque came on and the answer said otherwise; what stands on the System page must not."""
    with rig_at() as rig:
        rig.link.answer("energise", "wrongway")
        assert unwell(rig) == fake_link.sentence("wrongway")
        rig.row(follower_code="wrongway")
        rig.link.on_its_thread(lambda: setattr(rig.link, "state", "hold"))
        rig.row(follower_code="ok", follower_message="", torqued=True)
        assert rig.until(lambda: rig.states[-1]["message"] == ours.ARM_IS_STIFF_DE)


def test_a_request_the_board_never_heard_of_is_no_yes():
    """The answer is „busy“ as well, and only the arm tells the two apart."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        rig.link.latch("stop_key")
        rig.link.answer("energise", "busy")
        assert not rig.activate().success and unwell(rig) == fake_link.sentence("busy")
        rig.link.answer("clear_latch", "busy")
        assert rig.activate().success
        rig.until(lambda: "clear_latch" in whats(rig))
        assert unwell(rig) == fake_link.sentence("busy") and "trajectory" not in whats(rig)
        assert rig.bridge.readings.newest.latches == {"stop_key"}


def test_a_program_whose_answer_was_lost_may_have_the_arm_and_the_board_is_told_to_stop_it():
    """Whoever checks an arrival, or set out before it, is not the last one any more. And the motion is over: nobody knows whether the
    arm runs it."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        before = rig.bridge.rail.generation
        rig.link.lose("trajectory")
        rig.server.rail.publish(message([(2.0, [0.3, *START[1:]])]))
        assert "trajectory" in whats(rig) and rig.bridge.rail.generation != before
        rig.until(lambda: rig.asked()[-1] == ("stop_on_path", ()))
        rig.until(lambda: rig.bridge.readings.newest.state == "hold")


def test_a_row_of_a_run_that_is_not_the_node_s_any_more_goes_nowhere():
    """The board thought about its mode while one run ended and the next began (the first check's m2)."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        rig.link.meanwhile("mode", rig.server.start_a_run)
        rig.server.start_a_run()
        rig.server.rail.publish(message([(0.0, START)]))
        rig.until(lambda: "mode" in whats(rig))
        time.sleep(0.6)
        assert "setpoint" not in whats(rig)


# ── the rail has one user ────────────────────────────────────────────────────────────────────────────────────

def test_two_that_move_the_arm_wait_for_each_other():
    """A piece of a program's, in the program's own thread, while a glide is being sent from a service's."""
    from bridge_rig import message

    with rig_at() as rig:
        rig.ready()
        inside, most, send = [], [], rig.link.trajectory

        def watched(*given):
            inside.append(1)
            most.append(len(inside))
            try:
                return send(*given)
            finally:
                inside.pop()
        rig.link.trajectory = watched
        program = threading.Thread(target=lambda: rig.server.rail.publish(message([(0.5, START)])), daemon=True)
        rig.link.meanwhile("trajectory", lambda: (program.start(), time.sleep(0.4)))
        sends_home(rig)
        rig.until(lambda: len(most) == 2)
        assert most == [1, 1]


def test_a_program_s_piece_during_an_activation_goes_nowhere_and_ends_no_check(monkeypatch):
    from bridge_rig import message
    from edubotics_robot.arm_bridge import driver, home

    monkeypatch.setattr(home, "CHECKED_AFTER_S", 1.2)
    with rig_at() as rig:
        rig.ready()
        stuck = [0.0, 1.2, *START[2:]]
        rig.link._move = lambda now: (setattr(rig.link, "position", list(stuck)),
                                      setattr(rig.link, "state", "hold") if now - rig.link._begun > 0.4 else None)
        rig.activate()
        rig.until(lambda: whats(rig).count("trajectory") == 1)
        time.sleep(0.5)
        rig.server.rail.publish(message([(0.5, START)]))
        assert rig.state("active", 20)["message"] == driver.agent.MSG_HOME_INCOMPLETE
        assert {given[2] for what, given in rig.asked() if what == "trajectory"} == {"home"}
        assert rig.notices() == [ours.NOT_WHILE_ACTIVATING_DE]


def test_a_glide_the_board_dropped_for_a_newer_one_is_nobody_s_arrival():
    with rig_at() as rig:
        rig.ready()
        rig.link.answer("trajectory", "overtaken")
        assert rig.bridge.rail.glide([(0.0, START), (0.5, START)], rig.bridge.rail.generation, rig.bridge.readings.stops) == (None, None)


def test_a_limp_arm_is_not_sent_home_a_second_time():
    """It lost its power on the way and nobody said why: it lies where it fell, and the first look at it says so."""
    with rig_at() as rig:
        rig.ready()

        def falls(now) -> None:
            if rig.link._begun and now - rig.link._begun > 0.2:
                rig.link.position, rig.link.state = [0.0, 1.2, *START[2:]], "limp"
        rig.link._move = falls
        assert rig.activate().success
        rig.until(lambda: rig.bridge.readings.newest.state == "limp")
        time.sleep(1.5)
        assert whats(rig) == ["energise", "trajectory"]


# ── the arm's power by itself ────────────────────────────────────────────────────────────────────────────────

def test_one_servo_without_power_is_an_arm_that_wants_it():
    """Five hold and one hangs: a press brings all six back."""
    with rig_at() as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: setattr(rig.link, "one_lost_its_power", True))
        rig.until(lambda: not rig.bridge.readings.newest.torqued)
        assert rig.activate().success
        assert whats(rig).count("energise") == 2 and rig.until(lambda: rig.bridge.readings.newest.torqued)


def test_the_start_waits_for_the_board_and_for_the_engine_to_see_it():
    """A torque-on before the first heartbeat is one nobody watches. ``tick`` by hand: nothing else runs."""
    from edubotics_robot.arm_bridge.link_iface import LinkState

    with rig_at(spins=False) as rig:
        bridge = rig.bridge
        rig.until(lambda: bridge.readings.newest)
        bridge.power.tick()
        assert bridge.holds() is False and "energise" not in whats(rig), "nobody has beaten yet"
        rig.bridge.heartbeat.beat()
        rig.until(lambda: bridge.holds() and not bridge.readings.learns)
        for follower in ("connecting", "lost", "absent"):
            bridge.events.link_state = LinkState(follower, "absent", "ok")
            bridge.power.tick()
            assert "energise" not in whats(rig), follower
        bridge.events.link_state = LinkState("ok", "absent", "ok")
        bridge.power.tick()
        assert whats(rig) == ["energise"]


def test_nothing_of_the_bridge_goes_on_after_the_tier_s_stop():
    """What waits in a way home, or for the station, is told of the stop and ends within moments."""
    before = {thread.ident for thread in threading.enumerate()}
    with rig_at() as rig:
        rig.ready()
        rig.activate()
        rig.until(lambda: "trajectory" in whats(rig))
        time.sleep(0.1)                          # it waits for the arrival now
        ours_now = [thread for thread in threading.enumerate() if thread.ident not in before
                    and (thread.name == "activation" or "row" in thread.name)]
        assert ours_now
    assert rig.bridge._closing.is_set()
    end = time.monotonic() + 1.0
    while any(thread.is_alive() for thread in ours_now if thread.name == "activation"):
        assert time.monotonic() < end, ours_now
        time.sleep(0.01)


# ── a pair that came back by itself ──────────────────────────────────────────────────────────────────────────

def test_a_pair_that_came_back_by_itself_leaves_a_limp_arm_limp_and_says_so(capfd):
    """Whoever holds the arm would feel it stiffen: they made it limp before our own process crashed."""
    with rig_at(asked_for=False) as rig:
        limp(rig)
        assert rig.until(lambda: rig.states and rig.states[-1])["message"] == ours.ARM_IS_LIMP_DE
        time.sleep(1.5)
        for state in ("provision_fault", "limp"):            # not even when a servo is found again
            rig.link.on_its_thread(lambda state=state: setattr(rig.link, "state", state))
            time.sleep(0.3)
        assert "energise" not in whats(rig)
        assert rig.activate().success and rig.state("active")
        rig.row(torqued=True)
    said = capfd.readouterr().err
    assert said.count(f"[WARNUNG] {ours.CAME_BACK_DE} {ours.ARM_IS_LIMP_DE}") == 1


def test_a_pair_that_came_back_by_itself_leaves_a_held_arm_held(capfd):
    with rig_at(state="hold", asked_for=False) as rig:
        rig.until(lambda: rig.states and rig.states[-1]["message"] == ours.ARM_IS_STIFF_DE)
        time.sleep(1.0)
        assert whats(rig) == []
    assert f"[WARNUNG] {ours.CAME_BACK_DE} {ours.ARM_IS_STIFF_DE}" in capfd.readouterr().err


def test_the_start_switches_the_arm_on_once_and_never_by_itself_again():
    """Its power went and came back: whoever has the arm in the hand now asked for nothing."""
    with rig_at() as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        time.sleep(1.2)
        rig.link.on_its_thread(lambda: (setattr(rig.link, "state", "limp"), setattr(rig.link, "sampling", True)))
        time.sleep(1.5)
        assert whats(rig) == ["energise"] and rig.states[-1]["message"] == ours.ARM_IS_LIMP_DE


# ── what a student and the Protokoll read ────────────────────────────────────────────────────────────────────

def test_the_start_says_that_the_arm_is_stiff_as_today(capfd):
    with rig_at() as rig:
        rig.ready()
        assert rig.until(lambda: rig.states[-1]["message"] == ours.ARM_IS_STIFF_DE)
    said = capfd.readouterr().err
    assert said.count(f"[INFO] {ours.ARM_IS_STIFF_DE}") == 1 and ours.CAME_BACK_DE not in said
    today = Path(reference_paths.abspath(reference_paths.DRIVER_NODE)).read_text("utf-8")
    assert "Der Arm ist bestromt und steht still." in today.replace('"\n', "").replace('                "', "")


def test_what_the_board_noted_of_its_servos_is_said_once(capfd):
    """The driver's two warnings at every start: another firmware on one servo, and an angular resolution that is not 1."""
    from edubotics_boardproto import texts_de
    from edubotics_proc.board_finding import Finding

    notes = tuple(texts_de.sentence("fw_note", versions={11: (3, 10), 12: (3, 9)}, resolution=[(13, 3)]).splitlines())
    link = fake_link.FakeLink(START)
    link.found = Finding(notes_de=notes)
    from bridge_rig import Rig

    with Rig(link) as rig:
        rig.ready()
        time.sleep(0.5)
        rig.link.restart(holding=True)           # asked again, and not said again
        rig.until(lambda: sum(call.what == "finding" for call in rig.link.calls) == 2)
    said = capfd.readouterr().err
    assert len(notes) >= 2 and [said.count(note) for note in notes] == [1] * len(notes)


def test_the_station_hears_of_the_torque_before_it_comes():
    """A tier that dies in between left an arm that is held, and its last word is what the station goes by."""
    with rig_at() as rig:
        told: list = []
        energise = rig.link.energise

        def asked(*given):
            told.append([row["torqued"] for row in rig.control.rows])
            return energise(*given)
        rig.link.energise = asked
        rig.ready()
        if told:                                 # the start may have been quicker than this line
            assert told[0][-1] is True
        switch(rig, False)
        rig.row(torqued=False)
        switch(rig, True)
        assert told[-1][-2:] == [False, True]
        rig.link.answer("energise", "wrongway")
        switch(rig, False)
        rig.row(torqued=False)
        switch(rig, True)
        rig.row(torqued=False)
        assert told[-1][-2:] == [False, True], "said before, and taken back when nothing came of it"


def test_an_older_row_on_its_way_is_not_the_one_the_torque_waits_for():
    from edubotics_robot.arm_bridge import events

    sent, torqued = [], [False]

    class Slow:
        def send(self, _event, **fields):
            time.sleep(0.05)
            sent.append(fields["torqued"])

    def compose() -> dict:
        now = {"torqued": torqued[0], "number": len(sent)}
        time.sleep(0.05)
        return now
    rows = events.Rows(Slow(), compose)
    rows.start()
    try:
        for moment in (0.02, 0.07) * 3:          # an older one is being written, or being sent
            torqued[0] = False
            rows.changed()
            time.sleep(moment)
            torqued[0] = True
            assert rows.tell_now(1.0)["torqued"] is True and sent[-1] is True
    finally:
        rows.over = True


def test_a_press_with_a_silent_servo_keeps_its_name_on_the_card():
    """The bus fault named it; „keine Gelenkdaten“ would send the student looking for something else."""
    with rig_at() as rig:
        rig.ready()
        rig.link.latch("bus_fault", sample=False)
        named = fake_link.sentence("bus_fault_latched")
        rig.until(lambda: rig.states[-1]["message"] == ours.over(named))
        time.sleep(0.6)
        waits, waited = rig.bridge.readings.after, []
        rig.bridge.readings.after = lambda *given: (waited.append(given), waits(*given))[1]
        answer = rig.activate()
        assert (answer.success, answer.message) == (False, named), "it is known"
        assert [within_s for _, within_s, *_ in waited if within_s] == [], "so it is said at once"
        time.sleep(1.1)
        assert rig.states[-1]["message"] == named


def test_a_servo_that_answers_again_is_not_named_any_more():
    """The next silence has another reason, or none anybody knows."""
    from edubotics_robot.arm_bridge import driver

    with rig_at() as rig:
        rig.ready()
        rig.link.latch("bus_fault", sample=False)
        rig.until(lambda: rig.bridge.events.bus_fault_de)
        rig.link.on_its_thread(lambda: (setattr(rig.link, "latches", frozenset()), setattr(rig.link, "sampling", True)))
        rig.until(lambda: rig.bridge.readings.now(0.1))
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        time.sleep(0.6)
        assert rig.activate().message == driver.agent.MSG_NO_JOINTS


def test_an_arm_that_is_seen_a_moment_late_comes_on_at_once():
    """The first try found nobody to look at. The first reading is the reason to try again, not the end of five seconds."""
    from bridge_rig import Rig

    link = fake_link.FakeLink(START)
    link.sampling = False
    with Rig(link) as rig:
        rig.until(lambda: rig.bridge.power.refusal is not None)
        begun = time.monotonic()
        link.on_its_thread(lambda: setattr(link, "sampling", True))
        rig.ready()
        assert time.monotonic() - begun < 2.0


def test_no_torque_comes_on_that_the_station_has_not_heard_of():
    """It would believe in a limp arm when this tier dies, and tell nobody that one is held. Nothing is stuck by it: the next
    try is another one, and the refusal goes when the station listens again."""
    with rig_at() as rig:
        rig.ready()
        switch(rig, False)
        rig.row(torqued=False)
        listens, send = threading.Event(), rig.control.send
        rig.control.send = lambda *given, **fields: (listens.wait(30), send(*given, **fields))
        begun = time.monotonic()
        answer = switch(rig, True)
        assert (answer.success, answer.message) == (False, ours.STATION_SILENT_DE)
        assert time.monotonic() - begun < 1.5, "an honest no while the node still listens"
        assert whats(rig) == ["energise", "torque_off"] and not rig.bridge.readings.newest.powered
        said = len(rig.control.rows)
        listens.set()
        rig.until(lambda: len(rig.control.rows) > said and rig.control.rows[-1]["torqued"] is False)
        assert switch(rig, True).success and rig.row(torqued=True)


def test_a_start_waits_for_a_station_that_does_not_listen_yet(monkeypatch):
    from edubotics_robot.arm_bridge import torque

    monkeypatch.setattr(torque, "LOOK_AGAIN_S", 0.3)
    with rig_at(spins=False) as rig:
        listens, send = threading.Event(), rig.control.send
        rig.control.send = lambda *given, **fields: (listens.wait(30), send(*given, **fields))
        rig.until(lambda: rig.bridge.readings.newest)
        rig.bridge.heartbeat.beat()                 # nothing else beats here
        rig.until(rig.bridge.holds)
        for _ in range(4):                       # more often than the three tries a refusal of the board has
            rig.bridge.heartbeat.beat()
            time.sleep(0.35)
            rig.bridge.power.tick()
        assert "energise" not in whats(rig)
        listens.set()
        rig.bridge.heartbeat.beat()
        time.sleep(0.35)
        rig.bridge.power.tick()
        assert whats(rig) == ["energise"]
