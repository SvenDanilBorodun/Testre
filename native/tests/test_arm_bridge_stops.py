# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board counts its stops, and what the bridge asks for names the ones it knew of (spec B, B11; appendix protocol §2;
``D-20261225-an-order-names-the-stops-it-knew``). Between the bridge's look at the rail and the board's act lie milliseconds on a
quiet PC and a second on a stalled one, and what stops the arm in them only the board sees.

What must hold: nothing of before a stop is done; the student reads why the arm stopped, once, in the words of what stopped it;
a stop of which both the event and the latch were lost is one all the same; and a healthy lesson never hears of any of this."""

from __future__ import annotations

from pathlib import Path
import random
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import product_path  # noqa: E402,F401  (the app's roots)
import bridge_rig  # noqa: E402,F401  (the shim and today's files)
from edubotics_boardproto import codes, texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
import fake_link  # noqa: E402
import family  # noqa: E402
from test_arm_bridge_interrupted import a_lesson, begins, pieces, quick, swift  # noqa: E402,F401
from physical_ai_server.workflow import trajectory_builder  # noqa: E402

pytestmark = pytest.mark.stack
KEY_DE, SINCE_DE = texts_de.sentence("stop_key"), texts_de.sentence("stopped_since")
START = (0.0, 0.9, 0.9, 0.0, 0.0, 0.3)


def said_late(link, latch: str = "stop_key", late_s: float = 0.05) -> None:
    """The board stops the arm, and its word and its readings are ``late_s`` behind its answers."""
    link._latch(latch, event=False)
    link.sampling = False

    def says() -> None:
        link.say(fake_link.EVENT_OF.get(latch, latch), latch)
        link.sampling = True
    threading.Timer(late_s, says).start()


# ── the student reads one sentence, that of the stop ─────────────────────────────────────────────────────────

@pytest.fixture(params=["the program's next movement", "the next part of one of over 200 s"])
def goes_on(request, monkeypatch):
    """A program that hands the arm something while it moves already: a movement goes out whole, or in parts of 200 s."""
    if "part" in request.param:
        monkeypatch.setattr(trajectory_builder, "WHOLE_MOVEMENT_S", 1.0)
        return dict(seconds=20)
    return dict(seconds=1)


@pytest.mark.parametrize("late_s", [0.0, 0.05, 0.3])
def test_a_movement_that_crosses_a_stop_is_not_run_and_the_stop_says_why(swift, goes_on, late_s):  # noqa: F811
    swift.student.starts(("replay",), ("home",), **goes_on)
    swift.until(lambda: swift.link.state == "moving")
    swift.link.meanwhile("trajectory", lambda: swift.link.on_its_thread(lambda: said_late(swift.link, late_s=late_s)))
    (phase, sentence_de), = swift.until(swift.student.ends)
    assert (phase, sentence_de) == ("error", ours.plain(ours.over(KEY_DE)))
    time.sleep(1.5)
    assert swift.notices() == [ours.over(KEY_DE)], "one box, and not the answer's sentence"
    assert swift.link.state == "hold" and swift.bridge.rail.shut_de == ours.over(KEY_DE)
    assert swift.states[-1]["message"] == ours.over(KEY_DE)


@pytest.mark.parametrize("late_s", [0.0, 0.05, 0.3])
def test_a_cloud_run_that_begins_in_a_stop_ends_with_what_the_stop_says(quick, late_s):  # noqa: F811
    from test_arm_bridge_interrupted import row

    quick.link.meanwhile("mode", lambda: quick.link.on_its_thread(lambda: said_late(quick.link, late_s=late_s)))
    quick.server.start_a_run()
    quick.server.rail.publish(row())
    assert quick.until(lambda: quick.server.ends)[0][2] == ours.over(KEY_DE)
    time.sleep(0.4)
    assert quick.link.state == "hold" and not any(what == "setpoint" for what, _ in quick.asked()), "no row went out"
    assert SINCE_DE not in quick.notices()


@pytest.mark.parametrize("what", ["a piece", "a row", "a way home", "a torque-on"])
def test_a_stop_between_the_look_at_the_rail_and_the_request(quick, what):  # noqa: F811
    """It heals at once and leaves no latch, and its reading is there before the request goes out: whoever had looked at the rail before
    and at the number after it would send the piece with the number of now."""
    from test_arm_bridge_interrupted import row

    link, rail, stopped, before = quick.link, quick.bridge.rail, [], quick.link._path

    def stops_and_heals() -> None:
        if not stopped:
            stopped.append(1)
            link.on_its_thread(lambda: setattr(link, "stops", link.stops + 1))
            quick.until(lambda: quick.bridge.readings.stops == link.stops)
    if what == "a piece":
        new_movement = rail._new_movement        # it looks at the rail and counts in one step
        rail._new_movement = lambda: (new_movement(), stops_and_heals())[0]
        quick.student.starts(("replay",), ("home",))
        assert quick.until(quick.student.ends)[0][0] == "error"
    elif what == "a row":
        in_setpoint = type(rail).in_setpoint.fget                # what ``_set`` asks behind its look at the rail
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(type(rail), "in_setpoint", property(lambda self: (stops_and_heals(), in_setpoint(self))[1]))
            takes, answers = link.mode, []
            patch.setattr(link, "mode", lambda name, stops: (answers.append((name, (answer := takes(name, stops)).code)), answer)[1])
            quick.server.start_a_run()
            quick.server.rail.publish(row())
            quick.until(lambda: quick.server.ends)
            quick.until(lambda: ("setpoint", "stopped_since") in answers)
            assert ("setpoint", "ok") not in answers
    elif what == "a way home":
        new = rail._new
        rail._new = lambda *given, **how: (new(*given, **how), stops_and_heals())[0]
        since = quick.bridge.home.set_out()
        assert quick.bridge.home.glide(since) == (None, "")
        rail._new = new
    else:
        from std_srvs.srv import SetBool

        assert quick.call(SetBool, "/v1/set_torque", data=False).success
        numbered = quick.bridge.power._generation
        quick.bridge.power._generation = lambda: (numbered(), sys._getframe(1).f_code.co_name == "_look_and_ask" and stops_and_heals())[0]
        assert not quick.call(SetBool, "/v1/set_torque", data=True).success
        assert stopped and link.state == "limp"
        return
    assert stopped and link.state == "hold" and link._path in ([], before) and link._setpoint is None, "nothing of before the stop was begun"


def test_who_has_the_new_number_finds_the_rail_shut(quick):  # noqa: F811
    """What everybody leans on who takes the number first and looks at the rail then, however long the judging takes."""
    bridge, before = quick.bridge, quick.bridge.readings.stops
    judges = bridge.events.on_sample
    bridge.events.on_sample = lambda sample: (time.sleep(0.05 * (sample.stops != before)), judges(sample))
    quick.link.on_its_thread(lambda: setattr(quick.link, "stops", quick.link.stops + 1))
    while bridge.readings.stops == before:
        time.sleep(0.0005)
    assert bridge.rail.shut_de == SINCE_DE


def test_a_press_of_the_key_between_the_look_and_the_clear(swift):  # noqa: F811
    """The activation has read the first one and is about to clear it; the reading with the second is here before the request goes out."""
    link, home = swift.link, swift.bridge.home
    link.latch("stop_key")
    swift.state("failed")
    still, pressed = home._still, []

    def looked(since):
        as_it_was = still(since)
        if not pressed:
            pressed.append(1)
            link.on_its_thread(lambda: link._latch("stop_key", event=False))
            swift.until(lambda: swift.bridge.readings.stops == link.stops)
        return as_it_was
    home._still = looked
    swift.activate()
    swift.until(lambda: pressed and not swift.bridge.rail.claimed)
    time.sleep(0.3)
    assert link.latches == {"stop_key"} and link.state == "hold", "the second one stands"
    assert swift.states[-1]["state"] == "failed"
    assert swift.activate().success and swift.state("active")


def test_a_stop_that_was_explained_keeps_its_words(quick):  # noqa: F811
    """A servo that did not answer, and does again: the count has moved by one, and the card names the servo still."""
    quick.link.on_its_thread(lambda: (quick.link._latch("bus_fault", event=True), setattr(quick.link, "sampling", False)))
    said = quick.state("failed")["message"]
    assert said == ours.over(fake_link.sentence("bus_fault_latched"))
    quick.link.on_its_thread(lambda: (setattr(quick.link, "latches", frozenset()), setattr(quick.link, "sampling", True)))
    time.sleep(0.4)
    assert quick.states[-1]["message"] == said and quick.notices() == [said]


def test_nobody_says_why(swift, goes_on):  # noqa: F811
    """The answer is all that is left of the stop: no event, no latch, and no reading for a while."""
    swift.student.starts(("replay",), ("home",), **goes_on)
    swift.until(lambda: swift.link.state == "moving")
    swift.link.answer("trajectory", "stopped_since")
    (phase, sentence_de), = swift.until(swift.student.ends)
    assert (phase, sentence_de) == ("error", SINCE_DE)
    assert swift.notices() == [SINCE_DE] and swift.state("failed")["message"] == SINCE_DE


@pytest.mark.parametrize("doing", ["nothing", "a program that waits", "a cloud run"])
def test_a_stop_whose_word_and_latch_were_lost(quick, doing):  # noqa: F811
    """A bus fault that has healed between two readings: all that is left of it is the count."""
    if doing == "a program that waits":
        quick.student.starts(("wait", 30.0), ("home",))
        time.sleep(0.3)
    elif doing == "a cloud run":
        quick.server.start_a_run()
    quick.link.on_its_thread(lambda: setattr(quick.link, "stops", quick.link.stops + 1))
    assert quick.state("failed")["message"] == SINCE_DE
    quick.until(lambda: quick.notices())
    time.sleep(0.3)
    assert quick.bridge.rail.shut_de == SINCE_DE
    if doing == "a program that waits":
        assert quick.until(quick.student.ends) == [("error", SINCE_DE)]
    if doing == "a cloud run":
        assert quick.until(lambda: quick.server.ends)[0][2] == SINCE_DE
    assert set(quick.notices()) == {SINCE_DE}
    assert quick.activate().success and quick.state("active")


def test_a_second_press_of_the_key_says_nothing_new(quick):  # noqa: F811
    """… and closes the rail again behind an activation that is on its way."""
    quick.link.latch("stop_key")
    quick.state("failed")
    said = len(quick.notices())
    quick.link.on_its_thread(lambda: quick.link._latch("stop_key", event=False))
    time.sleep(0.3)
    assert quick.notices()[said:] == [] and quick.states[-1]["message"] == ours.over(KEY_DE)
    assert quick.activate().success and quick.state("active")


# ── an activation ───────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("where", ["clear_latch", "trajectory", "energise"])
@pytest.mark.parametrize("word", ["its event", "a late event", "no event"])
def test_a_stop_that_crosses_an_activation_wins(swift, where, word):  # noqa: F811
    """The second press of the key, while the clear of the first is on its way: the board stood free after it, and a program's next
    message turned joint 1 by 28.6 degrees."""
    from std_srvs.srv import SetBool

    swift.link.latch("stop_key")
    swift.state("failed")
    if where == "energise":
        assert swift.call(SetBool, "/v1/set_torque", data=False).success
    before = [what for what, _ in swift.asked()]
    stops = {"its event": lambda: swift.link._latch("stop_key", event=True), "a late event": lambda: said_late(swift.link),
             "no event": lambda: swift.link._latch("stop_key", event=False)}[word]
    swift.link.meanwhile(where, lambda: swift.link.on_its_thread(stops))
    swift.activate()
    swift.until(lambda: swift.states[-1]["state"] != "activating" and not swift.bridge.rail.claimed)
    time.sleep(0.3)
    assert (swift.states[-1]["state"], swift.states[-1]["message"]) == ("failed", ours.over(KEY_DE))
    assert swift.link.state == ("limp" if where == "energise" else "hold")
    assert "stop_key" in swift.link.latches or where == "trajectory", "nothing cleared the second one"
    assert SINCE_DE not in [*swift.notices(), *[state["message"] for state in swift.states]] and swift.bridge.rail.shut_de
    assert [what for what, _ in swift.asked()][len(before):].count("trajectory") <= 1
    swift.student.starts(("home",))
    assert swift.until(swift.student.ends)[0][0] == "error" and swift.link.state in ("hold", "limp")
    assert swift.activate().success and swift.state("active"), "and the next press is a good one"


# ── the arm's power ─────────────────────────────────────────────────────────────────────────────────────────

def started(monkeypatch, *orders, again_s: float = 0.3):
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge import torque

    monkeypatch.setattr(torque, "LOOK_AGAIN_S", again_s)
    link = fake_link.FakeLink(START)
    link.answer("energise", *orders)
    return Rig(link)


@pytest.mark.parametrize("code", ["stopped_since", "band", "edge"])
def test_the_start_s_own_torque_on_is_tried_again_by_itself(monkeypatch, code):
    """The board did nothing: something came between the look and the request, and the next look sees it."""
    with started(monkeypatch, code) as rig:
        rig.until(lambda: rig.link.state == "hold")
        assert rig.asked().count(("energise", ())) == 2
        rig.until(lambda: rig.states[-1]["state"] == "idle")
        assert SINCE_DE not in rig.notices()


@pytest.mark.parametrize("code", ["band", "edge"])
def test_what_the_board_itself_saw_of_a_joint_stands_on_the_card_until_it_is_right(monkeypatch, code):
    with started(monkeypatch, *[code] * 4, again_s=0.4) as rig:
        assert rig.state("failed")["message"] == fake_link.sentence(code)
        rig.until(lambda: rig.link.state == "hold")
        rig.until(lambda: rig.states[-1]["state"] == "idle")


def test_a_torque_on_from_before_a_restart_stiffens_nobody(monkeypatch):
    """The board restarts between the look and the request, beside an arm a hand may be at."""
    with started(monkeypatch, again_s=0.4) as rig:
        rig.link.meanwhile("energise", lambda: rig.link.restart(holding=False))
        rig.until(lambda: ("energise", ()) in rig.asked())
        time.sleep(0.2)
        assert rig.link.state == "limp"
        rig.until(lambda: rig.link.state == "hold")              # its own next look, at the board of now


# ── a healthy lesson ────────────────────────────────────────────────────────────────────────────────────────

def refused_as_old(lesson) -> list:
    number = codes.BY_NAME["stopped_since"].value
    with lesson.robot._wire.lock:
        return [fields for _t, name, fields, _s in lesson.robot.board.received() if name == "ACK" and fields["result"] == number]


@pytest.mark.parametrize("stalls", [False, True], ids=["a quiet PC", "the arm link stands still now and then"])
@a_lesson
def test_a_healthy_lesson_hears_of_no_stop(lesson, stalls):
    """Hand control, a playback, programs, „Stopp“ and START again, „weich“ and „fest“, a second activation, twice over; nobody stops
    the arm but the student. With stand-stills of 0.3 to 0.9 s at any moment, the arm in motion or not. One that a busy PC stretched
    beyond the board's own second stops a motion by right: then the lesson shows nothing and is begun again."""
    for attempt in (1, 2, 3):
        begun = time.monotonic()
        try:
            goes_through_a_lesson(lesson, stalls, f"{attempt}.")
            return
        except AssertionError:
            if not stalls or attempt == 3 or lesson.unheard_s(begun) < 1.0:
                raise
        lesson.rig.until(lambda: not lesson.rig.server.on_workflow and lesson.rig.server._manual_replay_thread is None, 60)
        lesson.activates(patience_s=60.0)
        lesson.rig.server.communicator.said.clear()


def goes_through_a_lesson(lesson, stalls: bool, called: str) -> None:
    rng, over = random.Random(11), threading.Event()

    def stands_still_now_and_then() -> None:
        while not over.wait(rng.uniform(0.5, 1.5)):
            with family.standing_still(lesson.wire.arm_link.pid):
                time.sleep(rng.uniform(0.3, 0.9))
    beside = threading.Thread(target=stands_still_now_and_then, daemon=True)
    if stalls:
        beside.start()
    counted, refused = lesson.rig.bridge.readings.stops, len(refused_as_old(lesson))
    student, went = lesson.student, []

    def begins_it(asks) -> None:
        """Two stand-stills may come close together, and what is limp waits for a reading only half a second: then a student presses again."""
        end = time.monotonic() + (60.0 if stalls else 0.0)
        while not (said := asks()).success:
            assert time.monotonic() < end, said
            time.sleep(1.0)
    try:
        for number in range(2):
            begins_it(lambda number=number: student.jogs(0.4 if number == 0 else -0.4, 1.4))
            begins_it(lambda: student.plays(2.5))
            lesson.rig.until(lambda: lesson.rig.server._manual_replay_thread is None)
            name = f"p{called}{number}"
            begins_it(lambda name=name: student.starts(("replay",), ("wait", 0.2), ("home",), seconds=2.5, name=name))
            went.append(("program", lesson.rig.until(lambda name=name: student.ends(name), 60)[0][0]))
            begins_it(lambda name=name: student.starts(("replay",), seconds=20, name=f"{name}s"))
            time.sleep(1.5)
            assert student.stops().success
            went.append(("stopped", lesson.rig.until(lambda name=name: student.ends(f"{name}s"), 60)[0][0]))
            lesson.rig.until(lambda: not lesson.rig.server.on_workflow)
            begins_it(lambda name=name: student.starts(("home",), name=f"{name}a"))
            went.append(("again", lesson.rig.until(lambda name=name: student.ends(f"{name}a"), 60)[0][0]))
            begins_it(lambda: student.guides(True))
            begins_it(lambda: student.guides(False))
            lesson.activates(patience_s=60.0 if stalls else 0.0)
    finally:
        over.set()
        if stalls:
            beside.join(5)                       # it goes on with the arm link before that is ended
    assert refused_as_old(lesson)[refused:] == []
    assert lesson.rig.bridge.readings.stops == counted, "the board has not stopped once"
    assert went == [("program", "finished"), ("stopped", "stopped"), ("again", "finished")] * 2
    assert lesson.rig.notices() == []


STARTS = ("an activation", "an activation of a limp arm", "a jog", "a playback", "a program", "weich", "fest")


@pytest.mark.parametrize("arm, age_s, success", [("stiff", 0.4, True), ("stiff", 1.0, False), ("limp", 0.4, False)])
def test_only_an_arm_that_was_read_under_power_just_now_needs_no_torque_on(quick, arm, age_s, success):  # noqa: F811
    """No reading comes when the node asks for the torque, and it is told so after half a second: the last one was ``age_s`` old then."""
    link = quick.link
    if arm == "limp":
        link.on_its_thread(lambda: setattr(link, "state", "limp"))
        quick.until(lambda: not quick.bridge.readings.newest.torqued)
    link.sampling = False
    time.sleep(age_s)
    asked = len(quick.asked())
    said = quick.server._set_follower_torque(True)
    link.sampling = True
    assert said is success and "energise" not in [what for what, _ in quick.asked()[asked:]]


def test_an_arm_in_the_hand_is_held_at_the_first_ask_though_no_reading_comes(quick):  # noqa: F811
    """The node asks twice, and so „fest“ went well although its first request was refused: the wait for a reading that nobody needed had
    left no time to tell the station."""
    assert quick.student.guides(True).success
    quick.link.sampling = False
    said = quick.server._set_follower_torque(True)
    quick.link.sampling = True
    assert said and quick.link.state == "hold"


def test_a_reading_from_before_the_off_says_nothing_of_the_arm_after_it(quick):  # noqa: F811
    """The last whole reading had the arm under power, and then the student let go of it. One servo is silent, so none comes any more; whoever
    asks for the torque gets the board's, and never a „yes“ for what was before."""
    from std_srvs.srv import SetBool

    link = quick.link
    link.sampling = False
    time.sleep(0.6)                              # an arm nobody sees is in nobody's hand, so the next torque-on wants to look
    assert quick.call(SetBool, "/v1/set_torque", data=False).success and link.state == "limp"
    assert not quick.bridge.power.in_the_hand
    assert not quick.server._set_follower_torque(True) and link.state == "limp", "nobody calls a limp arm locked"
    link.sampling = True


def test_a_reading_that_comes_at_the_last_moment_leaves_time_to_tell_the_station(quick):  # noqa: F811
    """Of a limp arm: one that is held needs no torque-on, and the station has nothing to hear."""
    assert quick.server._set_follower_torque(False)
    quick.until(lambda: quick.bridge.readings.newest.state == "limp")
    quick.bridge.power._let_go = None            # by a cable, and not by the student's hand: it is looked at first
    waits = quick.bridge.readings.after
    quick.bridge.readings.after = lambda moment, within_s, *so: (time.sleep(within_s), waits(moment, 0.05, *so))[1]
    asked = len(quick.asked())
    assert quick.server._set_follower_torque(True), quick.bridge.power.refusal
    assert "energise" in [what for what, _ in quick.asked()[asked:]]


@pytest.mark.parametrize("what", STARTS)
@a_lesson
def test_a_start_in_a_stand_still_of_under_a_second_needs_no_second_press(lesson, what):
    """The arm link stands still for 0.9 s, and the student presses a moment before it, as it begins, in the middle of it and at its end. What a busy PC
    stretches beyond the board's own second is no such stand-still: the board stops by right, and the press is tried once more."""
    from std_srvs.srv import SetBool

    student, rig = lesson.student, lesson.rig
    presses = {"an activation": rig.activate, "an activation of a limp arm": rig.activate, "a jog": lambda: student.jogs(0.3, 1.0),
               "a playback": lambda: student.plays(1.5), "a program": lambda: student.starts(("home",), name=f"p{time.monotonic()}"),
               "weich": lambda: student.guides(True), "fest": lambda: student.guides(False)}

    def presses_beside_a_stand_still(after_s: float) -> bool:
        """``False``: it was none, for the board was alone for a second."""
        if what == "an activation of a limp arm":
            assert rig.call(SetBool, "/v1/set_torque", data=False).success
            rig.bridge.power._let_go = None      # by a cable, and not by the student's hand: it is looked at first
        elif what == "fest":
            assert student.guides(True).success
        time.sleep(0.3)
        stands, begun = threading.Event(), time.monotonic()

        def stands_still() -> None:
            time.sleep(max(0.0, -after_s))
            with family.standing_still(lesson.wire.arm_link.pid):
                stands.set()
                time.sleep(0.9)
        beside = threading.Thread(target=stands_still, daemon=True)
        beside.start()
        assert after_s < 0 or stands.wait(10)
        time.sleep(max(0.0, after_s))
        answer = presses[what]()
        beside.join(10)
        went = answer.success
        if went and "activation" in what:
            went = rig.until(lambda: rig.states[-1]["state"] in ("active", "failed") and rig.states[-1], 40)["state"] == "active"
        counts = lesson.unheard_s(begun) < 1.0
        assert went or not counts, (after_s, f"the board was alone for {lesson.unheard_s(begun):.2f} s", answer, rig.states[-1])
        rig.until(lambda: not rig.server.on_workflow and rig.server._manual_replay_thread is None, 60)
        if what == "weich" or not counts:
            student.guides(False)
            lesson.activates(patience_s=60.0)
        said = student.starts(("home",), name=f"then{time.monotonic()}")
        assert said.success, ("nothing is left behind that the next press meets", said)
        rig.until(lambda: not rig.server.on_workflow, 60)
        return counts
    for after_s in (-0.01, 0.05, 0.45, 0.8):
        assert any(presses_beside_a_stand_still(after_s) for _ in range(6)), "this PC stretched each stand-still of 0.9 s beyond a second"

@a_lesson
def test_a_key_that_is_pressed_again_and_again_beside_activations_and_programs(lesson):
    """Whatever crosses whatever: when the key was the last word, the arm stands, and it moves only behind an activation of after it."""
    rng = random.Random(5)
    for _ in range(6):
        press = threading.Thread(target=lambda: lesson.rig.activate(), daemon=True)
        press.start()
        time.sleep(rng.uniform(0.0, 0.25))
        lesson.presses_the_key()
        press.join(20)
        lesson.rig.until(lambda: lesson.rig.states[-1]["state"] != "activating")
        pressed = lesson.goals.now()
        begins(lesson, "a playback")
        time.sleep(1.2)
        if lesson.rig.states[-1]["state"] != "active":
            with lesson.robot._wire.lock:
                assert lesson.robot.board.view()["latch"], "the board has forgotten the key"
            assert lesson.goals.moves(pressed) == []
        lesson.activates()
    lesson.stands_at_home()


@pytest.mark.parametrize("who", ["the arm link", "the whole PC"])
@a_lesson
def test_a_cloud_run_that_a_pause_has_ended_is_told_of_once(lesson, who):
    """The board has held the arm by itself after its second, and the rows that lay on their way meanwhile come then: it refuses them, and
    its word on that is about a motion that „goes on with the next command“. The run is over, and one sentence says what to press."""
    from bridge_rig import message

    server, over = lesson.rig.server, threading.Event()

    def sends_rows() -> None:
        q, began = list(lesson.goals.standing()), time.monotonic()
        while not over.wait(1 / 30) and server.on_inference:
            q[0] = 0.2 * (time.monotonic() - began) % 0.4
            server.rail.publish(message([(0, q)]))
    server.start_a_run()
    rows = threading.Thread(target=sends_rows, daemon=True)
    rows.start()
    lesson.rig.until(lambda: lesson.rig.bridge.readings.newest.state == "setpoint")
    time.sleep(0.5)
    try:
        if who == "the whole PC":
            server.sees = False                  # its sensor loop stands too, so no heartbeat goes out
        with family.standing_still(lesson.wire.arm_link.pid):
            time.sleep(1.5)
        server.sees = True
        lesson.rig.until(lambda: server.ends)
        time.sleep(1.5)                          # the board says it once a second
    finally:
        over.set()
        rows.join(5)
    assert [said for said in lesson.rig.notices() if said] == [ours.CLOUD_ARM_LINK_LOST_DE]
    assert lesson.rig.states[-1]["state"] == "failed" and "aktivier" in lesson.rig.states[-1]["message"]


@pytest.mark.parametrize("what", ["a jog", "a program"])
def test_a_stand_still_of_this_process_just_after_the_reading_has_come_costs_no_press(quick, monkeypatch, what):  # noqa: F811
    """Nothing is left of the node's half second for the word to the station. It would be told of a torque-on, and none is asked for: the
    arm is under power, and the station's row says so."""
    power, looks, stood = quick.bridge.power, quick.bridge.power._new_reading, []

    def and_then_stands(by):
        reading = looks(by)
        if not stood:
            stood.append(time.sleep(0.7))
        return reading
    monkeypatch.setattr(power, "_new_reading", and_then_stands)
    before = len(quick.asked())
    said = quick.student.jogs(0.1, 0.4) if what == "a jog" else quick.student.starts(("home",))
    assert stood and said.success, said
    if what == "a program":
        assert quick.until(lambda: quick.student.ends(), 40) == [("finished", "")]
    assert "energise" not in [asked for asked, _ in quick.asked()[before:]]
    quick.until(lambda: power.refusal is None and not power.coming)
    assert quick.bridge._row()["torqued"] is True


def test_a_way_home_does_not_end_a_run_that_is_on(quick):  # noqa: F811
    from std_srvs.srv import Trigger
    from test_arm_bridge_interrupted import row

    quick.server.start_a_run()
    quick.server.rail.publish(row())
    quick.until(lambda: quick.link.state == "setpoint" and quick.bridge.readings.newest.state == "setpoint")
    assert not quick.call(Trigger, "/v1/home").success
    assert quick.link.state == "setpoint" and ("mode", ("hold",)) not in quick.asked() and quick.server.ends == []


@pytest.mark.parametrize("what, seconds", [("the cable is out", 0.02), ("the cable is out", 0.3), ("the cable is out", 0.9), ("the cable is out", 1.5),
                                           ("no answer comes", 1.0), ("no answer comes", 1.7),
                                           ("no answer comes", 3.0), ("the board stands still", 1.0), ("the board stands still", 1.5)])
@a_lesson
def test_after_a_run_that_the_link_broke_off_one_press_is_enough(lesson, what, seconds):
    """The bridge gives a run up when the cable is out, and the board only when it had no heartbeat for a second. Back before that, it stood
    in its setpoint mode for good: each press was refused („in einer anderen Betriebsart“), and only a new environment helped."""
    from bridge_rig import message

    robot, server, over = lesson.robot, lesson.rig.server, threading.Event()

    def sends_rows() -> None:
        q, began = list(lesson.goals.standing()), time.monotonic()
        while not over.wait(1 / 30) and server.on_inference:
            q[0] = 0.2 * (time.monotonic() - began) % 0.4
            server.rail.publish(message([(0, q)]))
    server.start_a_run()
    rows = threading.Thread(target=sends_rows, daemon=True)
    rows.start()
    lesson.rig.until(lambda: lesson.rig.bridge.readings.newest.state == "setpoint")
    time.sleep(0.5)
    if what == "the cable is out":
        robot.unplug()
        time.sleep(seconds)
        robot.plug()
    elif what == "the board stands still":
        with robot._wire.lock:
            time.sleep(seconds)
    else:
        says = robot._wire.read
        robot._wire.read = lambda size=1: (says(size), b"")[1]
        time.sleep(seconds)
        robot._wire.read = says
    time.sleep(1.5)
    over.set()
    rows.join(5)
    server._end_inference()                      # a run that went on ends as any other
    time.sleep(0.3)
    lesson.rig.until(lambda: lesson.rig.bridge.events.link_state.follower == "ok" and lesson.rig.bridge.readings.now(0.1))
    assert lesson.rig.activate().success
    state = lesson.rig.until(lambda: lesson.rig.states[-1]["state"] in ("active", "failed") and lesson.rig.states[-1], 40)
    assert state["state"] == "active", state
    assert lesson.student.starts(("home",), name="then").success
    assert lesson.rig.until(lambda: lesson.student.ends("then"), 40)[0][0] == "finished"


def test_a_setpoint_that_is_refused_is_news_only_in_a_run(quick):  # noqa: F811
    """… where it holds the arm for a moment and the run goes on. Behind its end „die Bewegung läuft mit dem nächsten Befehl weiter“ is
    not so."""
    from test_arm_bridge_interrupted import row

    quick.link.say("setpoint_refused")
    time.sleep(0.1)
    assert quick.notices() == []
    quick.server.start_a_run()
    quick.server.rail.publish(row())
    quick.until(lambda: quick.link.state == "setpoint" and quick.bridge.rail.in_setpoint)
    quick.link.say("setpoint_refused")
    assert quick.until(lambda: quick.notices()) == [texts_de.sentence("setpoint_refused")]
    quick.link.latch("stop_key")
    quick.until(lambda: quick.server.ends)
    quick.bridge.events._said.clear()            # as if five seconds had gone by
    quick.link.say("setpoint_refused")
    time.sleep(0.3)
    assert quick.notices()[1:] == [ours.over(KEY_DE)], "one box for a run that a stop has ended"


# ── what STATE tells of a limp arm whose „off“ nobody confirmed ───────────────────────────────────────────────

def test_an_arm_whose_off_got_lost_is_stiff_for_a_hand_and_limp_for_a_motion():
    """The board has let go of all six and not read them as off yet: STATE is ``limp`` with a full mask, for a moment after every „off“ and
    for as long as the servos do not answer. An activation that took the mask for power sent a way home to a limp arm, „Drehmoment ist
    aus“: seen in the whole chain on a loaded Mac, behind a torque-on whose own read had failed."""
    from board_rig import Board
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge.link_adapter import LinkAdapter
    from std_srvs.srv import SetBool

    board = Board(START)
    adapter = LinkAdapter.from_connection(board.connection)
    adapter.close = board.close
    with Rig(adapter) as rig:
        rig.until(lambda: rig.bridge.readings.newest and rig.bridge.readings.newest.torqued and not rig.bridge.power.by_itself)
        with board.held():
            rules = [board.arm.drop_replies(servo.id, None, 40) for servo in board.arm.servos]
        rig.call(SetBool, "/v1/set_torque", data=False)
        limp = rig.until(lambda: (now := rig.bridge.readings.newest).state == "limp" and now)
        assert limp.powered and not limp.torqued and not board.stiff()
        with board.held():
            for rule in rules:
                board.arm.rules.remove(rule)
        assert rig.activate().success and rig.state("active")
