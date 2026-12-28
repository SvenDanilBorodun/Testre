# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The host's table of states (spec C, C4-12; ``edubotics_host/machine.py``). Named stories first, then a walk through every state
it can reach, beside a small world (``tools/host_world.py``) that holds what may never be done and when each sentence is true."""

from __future__ import annotations

import collections
import copy
from pathlib import Path
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "host"), str(NATIVE / "engine")]
sys.path.insert(0, str(NATIVE / "tests" / "tools"))
from edubotics_host import machine as m, texts_de  # noqa: E402
from host_world import (  # noqa: E402
    A_WHILE_S, BOARD_S, BOXES, MINUTES_S, PAGE, QUIET_S, SELFTEST, SENTENCES, Look, World, on_the_screen, sentences, what_is_not_true)

pytestmark = pytest.mark.depsfree


class Story:
    """A machine with a clock; ``did`` is what the last event asked for."""

    def __init__(self, last_one: bool = False) -> None:
        self.machine, self.now, self.did = m.Machine(), 100.0, []
        self(self.machine.boot, last_one)

    def __call__(self, event, *details) -> list:
        self.did = self.machine.step(self.now, event, *details)
        return self.did

    def after(self, seconds: float) -> list:
        self.now += seconds
        return self(self.machine.tick)

    @property
    def robot(self) -> str:
        """What stands below the panel of the robot."""
        return self.machine.screen.robot

    @property
    def panel(self) -> m.Screen:
        return self.machine.screen._replace(robot=m.NOTHING)

    @property
    def shows(self) -> str:
        return self.machine.screen.name

    @property
    def buttons(self) -> tuple:
        return self.machine.screen.buttons

    def serving(self, port: int = 29200) -> "Story":
        self(self.machine.port_is, port)
        assert self.did == []
        assert self(self.machine.ready) == [(m.OPEN_PAGE, port)]
        self(self.machine.loaded)
        assert self.shows == m.PAGE
        return self


REBIND, SAME = {"new_port": True}, {"new_port": False}
CLOSED = [(m.TELL, "shutdown", {"reason": "window_closed"})]


def test_a_start():
    story = Story()
    assert story.did == [(m.START_STATION,)] and story.shows == "starting" and story.buttons == ()
    story(story.machine.port_is, 29200)
    story(story.machine.ready)
    assert story.did == [(m.OPEN_PAGE, 29200)] and story.shows == "starting", "nothing white before the page has loaded"
    story(story.machine.loaded)
    assert story.shows == m.PAGE


def test_a_slow_start_is_no_dead_station():
    """Acceptance 13, and a station that needs longer than anybody measured: the student is asked, and it is not ended."""
    story = Story()
    assert story.after(25.0) == [] and story.shows == "starting"
    assert story.after(m.START_S) == [] and (story.shows, story.buttons) == ("late", (m.RETRY,))
    story.serving()
    story = Story()
    story.after(m.START_S)
    assert story(story.machine.pressed, m.RETRY) == [(m.KILL_STATION,)] and story.shows == "starting"
    held = copy.deepcopy(story)
    assert story(story.machine.ended, -9, "") == [(m.START_STATION,)] and story.shows == "starting"
    assert held.after(m.KILLED_S) == [] and held.panel == m.Screen("stuck", "", (m.RETRY,)), "a driver holds it"
    assert held(held.machine.pressed, m.RETRY) == [(m.KILL_STATION,)]
    assert held(held.machine.ended, -9, "") == [(m.START_STATION,)]


def test_a_dead_station_comes_back_without_a_question():
    """Acceptance 2 and 13: the page of the dead one is closed before the next is started; its port, refused for a moment, is
    nobody's question; and the student reads what happens."""
    story = Story().serving()
    assert story(story.machine.ended, 5, "") == [(m.CLOSE_PAGE,)] and story.shows == "crashed" and story.buttons == ()
    assert story.after(m.PAUSES_S[0]) == [(m.START_STATION,)] and story.shows == "crashed"
    for _ in range(2):
        assert story(story.machine.bind_failed, 29200) == [(m.TELL, "rebind", SAME)] and story.shows == "crashed"
        story.now += 3.0
    story.serving()


def test_a_port_that_stays_refused_is_the_question():
    story = Story().serving()
    story(story.machine.ended, 5, "")
    story.after(m.PAUSES_S[0])
    story(story.machine.bind_failed, 29200)
    story.now += m.REBIND_S
    assert story(story.machine.bind_failed, 29200) == []
    assert story.panel == m.Screen("port taken", "29200", (m.RETRY, m.NEW_PORT)) and story.robot == m.ALONE, "the arm of the one that died"


@pytest.mark.parametrize("button, told", [(m.RETRY, SAME), (m.NEW_PORT, REBIND)])
def test_only_the_students_word_moves_to_another_port(button, told):
    """Acceptance 4: at a first start the question comes at once, nothing is opened, and each button says its own."""
    story = Story()
    assert story(story.machine.bind_failed, 29200) == [] and story.shows == "port taken"
    assert story.after(3600.0) == [] and story.shows == "port taken"
    assert story(story.machine.pressed, button) == [(m.TELL, "rebind", told)] and story.shows == "starting"
    assert story(story.machine.pressed, button) == [], "ten clicks are one"
    assert story(story.machine.bind_failed, 29200) == [] and story.shows == "port taken"
    story(story.machine.pressed, button)
    story.serving(29201)


def test_a_station_that_keeps_dying_waits_for_the_student():
    story = Story()
    for pause in m.PAUSES_S:
        story(story.machine.ended, 1, "")
        assert story.shows == "crashed" and story.after(pause / 2) == [] and story.after(pause) == [(m.START_STATION,)]
    assert story(story.machine.ended, 1, "") == [] and (story.shows, story.buttons) == ("keeps ending", (m.RETRY,))
    assert story.after(3600.0) == []
    assert story(story.machine.pressed, m.RETRY) == [(m.START_STATION,)] and story.shows == "starting"
    assert story(story.machine.pressed, m.RETRY) == []


def test_a_station_that_served_for_a_while_begins_the_count_anew():
    story = Story()
    for _ in range(6):
        story.serving()
        story.after(m.STABLE_S)
        assert story(story.machine.ended, 5, "") == [(m.CLOSE_PAGE,)] and story.shows == "crashed"
        assert story.after(m.PAUSES_S[0]) == [(m.START_STATION,)]


@pytest.mark.parametrize("code, sentence, shows", [(4, "Ein Satz.", m.Screen("sentence", "Ein Satz.", (m.RETRY,))),
                                                   (2, "refusing", m.Screen("cannot start", "", (m.RETRY,))), (3, "", m.Screen("cannot start", "", (m.RETRY,)))])
def test_exit_4_shows_the_stations_own_sentence(code, sentence, shows):
    """Acceptance 13. Nothing is started by itself: it would end the same way."""
    story = Story()
    assert story(story.machine.ended, code, sentence) == [] and story.machine.screen == shows
    assert story.after(3600.0) == []
    assert story(story.machine.pressed, m.RETRY) == [(m.START_STATION,)]


# ── the page alone ───────────────────────────────────────────────────────────────────────────────────────────

def test_a_page_that_breaks_comes_back_and_the_station_stays():
    """Acceptance 12: the old control is closed, the station is asked for a session, and only its answer opens the next page. The
    third within ten minutes is the student's click, and that opens the window again: the robot is never restarted for it."""
    story = Story().serving()
    for _ in range(m.WINDOWS_MAX - 1):
        story.now += 60.0
        assert story(story.machine.page_broke) == [(m.CLOSE_PAGE,), (m.NEW_SESSION,)] and story.shows == "reopening"
        assert story(story.machine.session_ready) == [(m.OPEN_PAGE, 29200)] and story.shows == "reopening"
        story(story.machine.loaded)
    assert story(story.machine.page_broke) == [(m.CLOSE_PAGE,)] and (story.shows, story.buttons) == ("page keeps breaking", (m.RETRY,))
    assert story(story.machine.pressed, m.RETRY) == [(m.NEW_SESSION,)] and story.shows == "reopening"
    story(story.machine.session_ready)
    for _ in range(m.WINDOWS_MAX):
        story.now += m.WINDOWS_WITHIN_S / 2
        assert story(story.machine.page_broke) == [(m.CLOSE_PAGE,), (m.NEW_SESSION,)], "never three within ten minutes"
        story(story.machine.session_ready)


def test_a_browser_that_does_not_come_back_in_a_lesson():
    """The panel is the lesson's, and closing asks about the arm: there is no „Stoppen“ on the screen any more."""
    story = Story().serving()
    story(story.machine.page_broke)
    story(story.machine.session_ready)
    story(story.machine.no_browser, "webview2 silent")
    assert (story.shows, story.buttons) == ("page keeps breaking", (m.RETRY,))
    story(story.machine.x)
    assert story.shows == "close question"
    assert story(story.machine.pressed, m.CLOSE) == CLOSED


def test_a_page_that_is_gone_says_nothing_of_a_robot_that_is_gone_too():
    """The checker's F1: memory that runs out takes the browser and then the station. What was said of the page ends with the station it was
    a page of, the arm it left is spoken of under every panel, and the X asks about it until the board has let go for certain."""
    for prepare in ("for good", "for a moment"):
        story = Story().serving()
        for _ in range(m.WINDOWS_MAX if prepare == "for good" else 1):
            story(story.machine.page_broke)
            if story.shows == "reopening" and prepare == "for good":
                story(story.machine.session_ready)
                story(story.machine.loaded)
        assert story.shows == ("page keeps breaking" if prepare == "for good" else "reopening") and story.robot == m.RUNS
        story(story.machine.ended, 5, "")
        assert (story.shows, story.robot) == ("crashed", m.ALONE)
        story.after(m.PAUSES_S[0])
        story(story.machine.port_is, 29200)
        assert story(story.machine.ready) == [(m.OPEN_PAGE, 29200)], "the next one gets its page by itself"
        assert story.robot == m.ALONE and not story.machine.used
        asked = copy.deepcopy(story)
        assert asked(asked.machine.x) == [(m.FRONT,)] and (asked.shows, asked.buttons) == ("arm question", (m.STAY, m.CLOSE))
        assert asked(asked.machine.pressed, m.CLOSE) == CLOSED
        story.after(m.LEFT_S - m.PAUSES_S[0])
        assert story.robot == m.NOTHING, "the board has let go"


def test_a_browser_that_is_missing_and_a_port_that_is_taken_are_two_questions():
    """The checker's F2: „Erneut versuchen“ on the browser's panel is the browser's; the port's question comes behind it."""
    story = Story()
    story(story.machine.bind_failed, 29200)
    story(story.machine.no_browser, "webview2 silent")
    assert story.shows == "webview2 silent"
    assert story(story.machine.pressed, m.RETRY) == [] and story.panel == m.Screen("port taken", "29200", (m.RETRY, m.NEW_PORT))
    assert story(story.machine.pressed, m.NEW_PORT) == [(m.TELL, "rebind", REBIND)]
    story.serving(29201)


def test_a_browser_that_is_missing_and_a_station_that_failed_are_two_sentences():
    """What the station has to say was never read: the browser's panel stood over it."""
    story = Story()
    story(story.machine.no_browser, "webview2 silent")
    story(story.machine.ended, 4, "Ein Satz.")
    assert story.shows == "sentence", "its end is the end of what was said of the page"
    story(story.machine.no_browser, "webview2 silent")
    assert story.shows == "webview2 silent" and story(story.machine.pressed, m.RETRY) == [] and story.shows == "sentence"
    assert story(story.machine.pressed, m.RETRY) == [(m.START_STATION,)]


def test_the_arm_is_spoken_of_as_long_as_the_station_does():
    from edubotics_station import arm_watch

    assert m.LEFT_S == arm_watch.LETS_GO_S >= 300, "the board's lease"


def test_a_folder_that_does_not_answer_is_said():
    """The checker's N3: reading the disk and the policy has no bound of its own, and there is nothing a button could do about it."""
    machine = m.Machine()
    machine.step(0.0, machine.looks)
    assert machine.screen == m.Screen("starting")
    machine.step(m.LOOK_S, machine.tick)
    assert machine.screen == m.Screen("still looking", robot=m.ALONE), "nobody knows what an earlier start left"
    machine.step(m.LOOK_S + 1, machine.arm_left, 0.0)
    assert machine.step(m.LOOK_S + 1, machine.boot, False) == [(m.START_STATION,)] and machine.screen == m.Screen("starting")


@pytest.mark.parametrize("left_s, word", [(0.0, None), (200.0, 200.0), (None, m.LEFT_S)])
def test_an_arm_that_an_earlier_start_left_is_spoken_of(left_s, word):
    """The checker's G5. The robot's own file knows; where it cannot be read, the worst is so."""
    machine = m.Machine()
    machine.step(0.0, machine.looks)
    asked = copy.deepcopy(machine)
    asked.step(0.0, asked.x)
    assert asked.screen == m.Screen("arm question", "", (m.STAY, m.CLOSE), m.ALONE), "nobody has looked yet"
    for each in (machine, asked):
        each.step(0.1, each.arm_left, left_s)
        did = each.step(0.1, each.boot, False)
    assert did == ([(m.END,)] if word is None else [(m.START_STATION,)]), "the X is answered by itself where there is nothing to ask"
    machine.step(0.1, machine.ended, 4, "Ein Satz.")
    assert machine.screen.robot == (m.NOTHING if word is None else m.ALONE)
    if word is not None:
        machine.step(word - 1.0, machine.tick)
        assert machine.screen.robot == m.ALONE
        machine.step(word + 0.1, machine.tick)
        assert machine.screen.robot == m.NOTHING


def test_the_time_of_an_arm_begins_with_the_last_station_that_may_have_left_one():
    """The checker's G1: two that die, 200 s apart."""
    story = Story().serving()
    story(story.machine.ended, 5, "")
    story.after(m.PAUSES_S[0])
    story.serving()
    story.after(200.0)
    story(story.machine.ended, 5, "")
    story(story.machine.no_browser, "webview2 missing")
    story.after(m.LEFT_S - 1.0)
    assert story.robot == m.ALONE
    story.after(1.0)
    assert story.robot == m.NOTHING


def test_a_station_that_was_only_slow_is_not_ended():
    """The checker's G2: it answers in the 31st second, with a recording in it."""
    story = Story().serving()
    story(story.machine.page_broke)
    story.after(m.SESSION_S)
    assert story.shows == "station silent"
    story.now += 1.0
    assert story(story.machine.session_ready) == [(m.OPEN_PAGE, 29200)] and story.shows == "reopening"
    story(story.machine.loaded)
    assert story.shows == m.PAGE


def test_a_page_that_comes_under_the_question_changes_nothing_of_it():
    """The checker's G4. Nobody has seen it either, so nobody can have started anything there."""
    story = Story(last_one=True)
    story(story.machine.x)
    before = story.panel
    for event, *given in ((story.machine.last_one_gone,), (story.machine.port_is, 29200), (story.machine.ready,), (story.machine.loaded,)):
        story(event, *given)
    assert story.panel == before == m.Screen("arm question", "", (m.STAY, m.CLOSE)) and not story.machine.used
    story(story.machine.pressed, m.STAY)
    assert story.shows == m.PAGE and story.machine.used


def test_the_buttons_of_the_question_stay_where_they_are():
    """The checker's H2: a page that hangs dies under the question, and the next one comes. A click meant for a new page ended the lesson."""
    story = Story().serving()
    story(story.machine.x)
    story(story.machine.page_answered, False)
    asked = story.buttons
    for event, *given in ((story.machine.page_broke,), (story.machine.session_ready,), (story.machine.loaded,), (story.machine.ended, 5, "")):
        gone = copy.deepcopy(story)
        assert gone(gone.machine.pressed, m.RELOAD) in ([], [(m.CLOSE_PAGE,), (m.NEW_SESSION,)]), "one page is asked for, never two"
        assert gone.shows != "close question"
        story(event, *given)
        assert story.buttons == asked == (m.STAY, m.RELOAD, m.CLOSE)


@pytest.mark.parametrize("then, word", [(0.0, m.NOTHING), (100.0, m.ALONE), (None, m.ENDS)])
def test_a_robot_that_somebody_else_has_may_move(then, word):
    """The checker's H1: another account's lesson behind this window, and no page here that could say so."""
    story = Story()
    story(story.machine.arm_left, m.HELD)
    story(story.machine.no_browser, "webview2 missing")
    assert story.robot == m.ENDS
    asked = copy.deepcopy(story)
    assert asked(asked.machine.x) == [(m.FRONT,)] and asked.shows == "arm question"
    story.after(3600.0)
    assert story.robot == m.ENDS, "a lesson has no end the window knows of"
    story(story.machine.arm_left, then)
    assert story.robot == word


def test_an_answer_that_comes_twice_opens_one_page():
    story = Story().serving()
    story(story.machine.page_broke)
    story.after(m.SESSION_S)
    assert story(story.machine.session_ready) == [(m.OPEN_PAGE, 29200)] and story(story.machine.session_ready) == []


def test_the_x_is_not_lost_when_the_station_ends_under_the_question():
    story = Story().serving()
    story(story.machine.x)
    story(story.machine.page_answered, False)
    story(story.machine.ended, 5, "")
    assert (story.shows, story.robot) == ("arm question", m.ALONE)
    story.after(m.PAUSES_S[0])
    assert story(story.machine.pressed, m.CLOSE) == CLOSED


def test_the_x_in_the_last_second_of_an_end_does_not_begin_it_anew():
    story = Story().serving()
    story(story.machine.page_broke)
    story.after(m.SESSION_S)
    story(story.machine.pressed, m.RETRY)
    story.after(m.CLOSING_S - 1.0)
    story(story.machine.x)
    assert story(story.machine.pressed, m.CLOSE) == [] and story.shows == "closing"
    assert story.after(1.0) == [(m.KILL_STATION,)] and story.after(m.KILLED_S) == [(m.END,)]


def test_a_window_that_closes_asks_for_no_page_any_more():
    story = Story().serving()
    story(story.machine.page_broke)
    story(story.machine.x)
    assert story(story.machine.pressed, m.CLOSE) == CLOSED
    assert [action for _ in range(28) for action in story.after(5.0)] == []


def test_a_station_that_gives_no_session_is_restarted_on_the_students_word():
    story = Story().serving()
    story(story.machine.page_broke)
    assert story.after(m.SESSION_S) == [(m.CLOSE_PAGE,)] and story.panel == m.SILENT and story.robot == m.RUNS, "it may go on, and closing halts it"
    # It may be saving a recording: told to end first, as at the X, and killed only after its own last resort.
    assert story(story.machine.pressed, m.RETRY) == CLOSED and story.shows == "ending" and story.robot == m.ENDS
    assert story(story.machine.session_ready) == [], "it is too late"
    slow, asked = copy.deepcopy(story), copy.deepcopy(story)
    asked(asked.machine.x)
    assert asked.shows == "close question"
    assert asked(asked.machine.pressed, m.CLOSE) == [] and asked.shows == "closing", "it was told already"
    assert story(story.machine.ended, 6, "") == [(m.START_STATION,)]
    story.serving()
    assert slow.after(m.CLOSING_S - 1) == [] and slow.after(1) == [(m.KILL_STATION,)] and slow.shows == "starting", "it saves nothing any more"
    assert slow.after(m.KILLED_S) == [] and slow.shows == "stuck"
    given_up = copy.deepcopy(slow)
    given_up(given_up.machine.x)
    assert given_up(given_up.machine.pressed, m.CLOSE) == [] and given_up.after(m.KILLED_S) == [(m.END,)], "it was ended already"
    assert slow(slow.machine.pressed, m.RETRY) == [(m.KILL_STATION,)]
    slow(slow.machine.x)
    assert slow(slow.machine.pressed, m.CLOSE) == [] and slow.shows == "closing soon", "it saves nothing"
    assert slow.after(m.KILLED_S) == [(m.END,)], "and nobody waits two minutes for it"


def test_a_page_that_never_loads_is_opened_again():
    story = Story()
    story(story.machine.port_is, 29200)
    story(story.machine.ready)
    assert story.after(m.PAGE_S) == [(m.CLOSE_PAGE,), (m.NEW_SESSION,)] and story.shows == "starting", "no student has seen one yet"


@pytest.mark.parametrize("when", ["before the station is ready", "after it"])
def test_no_browser_at_all(when):
    """The panel says so whatever the station does meanwhile, and a click tries again."""
    story = Story()
    if when == "after it":
        story.serving()
    story(story.machine.no_browser, "webview2 missing")
    if when != "after it":
        story(story.machine.port_is, 29200)
        assert story(story.machine.ready) == []
    # In a lesson nothing „could not be started“: the robot goes on, and the panel says so and how it is halted.
    assert story.panel == m.Screen("page keeps breaking" if when == "after it" else "webview2 missing", "", (m.RETRY,))
    assert story.robot == (m.RUNS if when == "after it" else m.NOTHING)
    gone = copy.deepcopy(story)
    gone(gone.machine.x)
    assert gone.shows == ("close question" if when == "after it" else "closing soon"), "no word of an arm where no page ever started one"
    assert story(story.machine.pressed, m.RETRY) == [(m.NEW_SESSION,)]
    assert story(story.machine.session_ready) == [(m.OPEN_PAGE, 29200)]


# ── the X ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_x_asks_the_page_and_the_station_ends_it():
    story = Story().serving()
    assert story(story.machine.x) == [(m.FRONT,), (m.ASK_PAGE,)]
    assert story(story.machine.x) == [(m.FRONT,)], "a second X while the page is asked"
    story(story.machine.page_answered, True)
    assert story.after(m.PAGE_ANSWER_S) == [] and story.shows == m.PAGE
    assert story(story.machine.told_to_close) == CLOSED and story.shows == "closing"
    assert story(story.machine.told_to_close) == [] and story(story.machine.x) == [(m.FRONT,)]
    assert story(story.machine.ended, 0, "") == [(m.END,)]


@pytest.mark.parametrize("nobody", ["says so", "says nothing", "is there any more"])
def test_a_page_that_does_not_take_the_x(nobody):
    """The window's own question. Another X on it, or Alt+F4, is no answer; „Abbrechen“ goes back to the page."""
    story = Story().serving()
    story(story.machine.x)
    if nobody == "says so":
        story(story.machine.page_answered, False)
    elif nobody == "says nothing":
        story.after(m.PAGE_ANSWER_S)
    else:
        assert story(story.machine.page_broke) == [(m.CLOSE_PAGE,), (m.NEW_SESSION,)]
    assert story.shows == "close question" and story.buttons == (m.STAY, m.RELOAD, m.CLOSE)
    for _ in range(2):
        assert story(story.machine.x) == [(m.FRONT,)] and story.shows == "close question"
    story(story.machine.page_answered, True)
    assert story.shows == "close question", "too late"
    kept = copy.deepcopy(story)
    kept(kept.machine.pressed, m.STAY)
    assert kept.shows == (m.PAGE if nobody != "is there any more" else "reopening")
    assert story(story.machine.pressed, m.CLOSE) == CLOSED and story.shows == "closing"


def test_a_page_that_hangs_can_be_loaded_anew_from_that_question():
    story = Story().serving()
    story(story.machine.x)
    story.after(m.PAGE_ANSWER_S)
    assert story(story.machine.pressed, m.RELOAD) == [(m.CLOSE_PAGE,), (m.NEW_SESSION,)] and story.shows == "reopening"
    for _ in range(m.WINDOWS_MAX):
        story(story.machine.session_ready)
        story(story.machine.loaded)
        story(story.machine.x)
        story.after(m.PAGE_ANSWER_S)
        assert story(story.machine.pressed, m.RELOAD)[-1] == (m.NEW_SESSION,), "asked for: no page that keeps breaking"


@pytest.mark.parametrize("state", ["the start", "a page that is on its way", "the port's question", "a start that is late", "a pause", "after three deaths", "the last one"])
def test_where_no_robot_can_run_the_x_closes_at_once(state):
    story = Story(last_one=state == "the last one")
    machine = story.machine
    if state == "the port's question":
        story(machine.bind_failed, 29200)
    elif state == "a page that is on its way":
        story(machine.port_is, 29200)
        story(machine.ready)
    elif state == "a start that is late":
        story.after(m.START_S)
    elif state in ("a pause", "after three deaths"):
        for _ in range(1 if state == "a pause" else 3):
            story(machine.ended, 1, "")
            if state != "a pause":
                story.after(m.PAUSES_S[-1])
    story(machine.x)
    if state == "the last one":                  # nobody here knows what it leaves of the arm
        assert story.did == [(m.FRONT,)] and story.shows == "arm question"
        assert story(machine.pressed, m.CLOSE) == [(m.END,)]
        return
    if state in ("a pause", "after three deaths"):
        assert story.did == [(m.FRONT,), (m.END,)]
        return
    assert story.did == [(m.FRONT,), *CLOSED] and story.shows == "closing soon"
    assert story.after(m.NEVER_USED_S) == [(m.KILL_STATION,)], "nothing of a robot runs there: no two minutes"


def test_a_station_that_does_not_end_is_ended_in_the_end():
    story = Story().serving()
    story(story.machine.x)
    story(story.machine.page_answered, False)
    story(story.machine.pressed, m.CLOSE)
    assert story.after(m.CLOSING_S - 1) == []
    assert story.after(1) == [(m.KILL_STATION,)]
    killed = copy.deepcopy(story)
    assert killed(killed.machine.ended, -9, "") == [(m.END,)]
    assert story.after(m.KILLED_S) == [(m.END,)], "a driver holds it: nobody waits for that"


# ── the station of the last start ────────────────────────────────────────────────────────────────────────────

def test_the_last_station_is_waited_for():
    """A student closes, thinks better of it and clicks again, or the host was killed: the old one may be saving a recording."""
    story = Story(last_one=True)
    assert story.did == [] and story.shows == "last one" and story.robot == m.ENDS and story.after(m.LAST_ONE_S - 1) == []
    assert story(story.machine.last_one_gone) == [(m.START_STATION,)] and story.shows == "starting"
    assert story(story.machine.bind_failed, 29200) == [(m.TELL, "rebind", SAME)], "its port may still be closing"


def test_the_last_station_is_ended_only_after_its_own_last_resort():
    story = Story(last_one=True)
    assert story.after(m.LAST_ONE_S) == [(m.KILL_LAST_ONE,)]
    assert story(story.machine.last_one_gone) == [(m.START_STATION,)]
    story = Story(last_one=True)
    story.after(m.LAST_ONE_S)
    assert story.after(m.KILLED_S) == [(m.START_STATION,)], "it cannot be ended: the port says the rest"


def test_a_logoff_in_every_moment():
    for prepare in (lambda s: s, lambda s: s.serving(), lambda s: (s.serving(), s(s.machine.x)), lambda s: (s.serving(), s(s.machine.told_to_close))):
        story = Story()
        prepare(story)
        assert story(story.machine.session_ends) == [(m.TELL, "shutdown", {"reason": "session_end"}), (m.END,)]
        assert story(story.machine.session_ends) == [] and story(story.machine.x) == []


# ── every state ──────────────────────────────────────────────────────────────────────────────────────────────

TIMES = ("deadline", "page_deadline", "asking")
QUESTIONS = ("close question", "arm question")
STEPS = {"looks_since": (QUIET_S, 1), "since": (A_WHILE_S, 1), "asked_at": (A_WHILE_S, 1), "killed_at": (m.KILLED_S, 1), "ready_at": (m.STABLE_S, 1), "told_at": (5.0, 36),
         "last_since": (5.0, 36), "guard_since": (MINUTES_S, 1)}          # how fine the world's moments are told apart, and up to how many steps


def key_of(machine: m.Machine, world: World, now: float) -> tuple:
    """A state: every wait by what is left of it, and the world's moments as finely as a sentence or a rule asks for them. What need not be told
    apart, and why nothing is lost by it: for how long yet an arm may be under power, as long as the machine means the same moment as the world
    (by how much it does not is told apart, and the last second and the end come in every state, whatever else waits: ``long ago``, ``it lets
    go``); when the pages broke (one that is long ago counts as none, which is the state with one less); since when the port is refused, but
    while one is asked for."""
    own = {name: value for name, value in vars(machine).items() if name not in ("_now", "_actions", "broke", "refused_since")}
    for name in TIMES:
        own[name] = None if own[name] is None else round(max(0.0, own[name] - now), 1)
    own["left"] = None if machine.left is None else round(machine.left - world.arm_until, 1), world.arm_until > now + 1.0
    theirs = dict(vars(world))
    for name, (step, most) in STEPS.items():
        theirs[name] = None if theirs[name] is None else min(most, int((now - theirs[name]) / step))
    if not world.ours or world.ready:
        theirs["since"] = None                   # nobody asks for it any more
    if not world.ready:
        theirs["ready_at"] = None
    if machine.closing:                          # its one panel says nothing of these, and there is no other any more
        theirs |= dict.fromkeys(("port", "refused", "ends", "end", "trouble", "broke", "asked_at", "ready_at", "wanted_anew", "request", "x"))
    if world.guard != "closing":
        theirs["guard_since"] = None
    theirs["arm_until"] = world.arm_until > now
    theirs["ends"], theirs["broke"] = min(3, world.ends), min(m.WINDOWS_MAX, world.broke)
    refused = machine.station is m.COMING and machine.refused_since is not None and min(round(now - machine.refused_since), m.REBIND_S)
    return (*own.values(), len(machine.broke), refused, *theirs.values())


def after(machine: m.Machine, world: World, now: float, what: str, *given):
    """``(machine, world, now)`` once ``what`` has happened, judged; ``None`` where it cannot be."""
    ours, w = copy.copy(machine), copy.copy(world)
    was = ours.screen
    if what in ("long ago", "it lets go"):       # so was the end of the station that left the arm: a second yet, and none, in every state
        rest = {"long ago": 1.0, "it lets go": 0.0}[what]
        if world.arm_until <= now + rest or what == "it lets go" and world.arm_until > now + 1.0:
            return None
        ours.left = None if ours.left is None else now + rest + (ours.left - w.arm_until)
        w.arm_until, what = now + rest, "tick"
    if what == "time":
        due = [each for name in TIMES if (each := getattr(ours, name)) is not None]
        due += [each for each in (w.looks_since is not None and w.looks_since + QUIET_S, w.guard == "closing" and w.guard_since + MINUTES_S)
                if each and each > now]
        if not due:
            return None
        now, what = max(now, min(due)), "tick"
        if w.guard == "closing" and now >= w.guard_since + MINUTES_S:
            w.happens(now, "the page", "unanswered")                     # ``CLOSING_MS``
    if what == "pressed" and given[0] in was.buttons:
        w.pressed(given[0], was)
    w.happens(now, what, *given)
    if what == "the page":                       # nobody tells the window more than that it took the X
        if world.guard != "asked":
            return ours, w, now
        what, given = "page_answered", (True,)
    for action in ours.step(now, getattr(ours, what), *given):
        w.judge(now, (what, *given), action)
    if w.guard == "asked" and ours.asking is None:                       # it has said nothing for ``PAGE_ANSWER_S``
        w.guard = ""
    if ours.screen.name == m.PAGE and w.ours and not w.over:
        w.used, w.end = True, ""
    if not w.over:
        if was.name in QUESTIONS and ours.screen.name in QUESTIONS and what not in ("pressed", "x"):
            assert ours.screen.buttons == was.buttons, f"the buttons change under the student: {was.buttons} -> {ours.screen.buttons}"
        wrong = what_is_not_true(look_at(ours, w, now), ours.screen)
        assert not wrong, "; ".join(wrong) + f"  [{ours.screen.name}]"
    return ours, w, now


def look_at(machine: m.Machine, world: World, now: float) -> Look:
    def does(button: str) -> list:
        trial = copy.copy(machine)
        return trial.step(now, trial.pressed, button)
    return Look(world, now, machine.screen.buttons, does, machine.screen.name == m.PAGE)


STATES = 135_004          # how many there are, all of them: 8 s and 50 MB on a workstation


def told(path) -> str:
    """How a state was reached, by the shortest way."""
    steps = []
    while path is not None:
        path, step = path
        steps.append(step)
    return "\n" + "\n".join(reversed(steps))


def walk():
    """Every state there is, the nearest first, each with how it was reached: ``(machine, world, now, path)``. A new variable of the machine that
    grows without an end (a list of times that nobody empties) makes a new state of every step: that is a failure with words, long before the
    memory of the PC is gone. Twice as many states as there were is one as well: either ``STATES`` is told the new number, or the variable is
    one that need not be told apart (``key_of``)."""
    machine, world = m.Machine(), World()
    machine.step(0.0, machine.looks)
    queue, seen = collections.deque([(machine, world, 0.0, (None, "looks"))]), set()
    while queue:
        machine, world, now, path = queue.popleft()
        yield machine, world, now, path
        if world.over:
            continue
        for what, *given in world.can():
            step = path, " ".join(map(str, (what, *given)))
            try:
                following = after(machine, world, now, what, *given)
            except AssertionError as error:
                raise AssertionError(f"{error}{told(step)}") from None
            if following is not None and (key := hash(key_of(*following))) not in seen:          # a hash of 64 bits: the state itself is not kept
                seen.add(key)
                assert len(seen) <= 2 * STATES, f"more than twice the states there were: what grows?\n{vars(following[0])}{told(step)}"
                queue.append((*following, step))


def leads_somewhere(machine: m.Machine, world: World, now: float, port_is_free: bool) -> bool:
    """From here on everything works, and the student presses the first button there is: a page, or the question of a port that stays taken, or
    the end that an earlier X has asked for."""
    presses = 0
    for _ in range(60):
        name = machine.screen.name
        if name == m.PAGE or name == "port taken" and not port_is_free:
            return presses <= 3
        if world.looks_since is not None:
            event = "boot", False
        elif world.last_since is not None:
            event = ("last_one_gone",)
        elif machine.screen.buttons:             # a button that changes nothing is pressed for ever
            event, presses = ("pressed", machine.screen.buttons[0]), presses + 1
        elif world.ours and (world.told_at is not None or world.killed_at is not None):
            event = "ended", 0, ""
        elif world.asked_at is not None:
            event = ("session_ready",)
        elif world.control:
            event = ("loaded",)
        elif world.ours and not world.ready:
            event = ("ready",) if world.port else ("port_is", 29200) if port_is_free else ("bind_failed", 29200)
        else:
            event = ("time",)
        following = after(machine, world, now + 1.0, *event)
        if following is None:                    # nothing waits for time either
            return False
        machine, world, now = following
        if world.over:
            return world.closes
    return False


def test_every_state_there_is(record_property):
    """What may never be done is the world's (``World.judge``), and so is what is true (``SENTENCES``); here is what is true at rest, in each state."""
    count, ways, met, always = 0, {}, set(), set(SENTENCES) - ALWAYS
    for machine, world, now, path in walk():
        count += 1
        if world.over:
            continue
        screen = machine.screen
        met.update(on_the_screen(world, screen))
        look = look_at(machine, world, now)
        always -= {each for each in always if not SENTENCES[each](look)}
        assert (screen.name == m.PAGE) == (world.loaded and not machine.question and not machine.closing), told(path)
        waits = [each for each in (machine.deadline, machine.page_deadline) if each is not None]
        assert screen.name in (m.PAGE, "still looking") or screen.buttons or waits, "a panel that nothing ends and no button leads out of" + told(path)
        assert machine.alive == world.ours, told(path)
        for button in screen.buttons:            # one that changes nothing the student sees is pressed again and again
            pressed = copy.copy(machine)
            pressed.step(now, pressed.pressed, button)
            assert pressed.over or pressed.screen.name != screen.name, f"„{button}“ does nothing anybody can see" + told(path)
        # Whoever wants to go can: the X, the word where one is asked for, and a station that ends or one that never does.
        for it_ends in (True, False):
            leaving, at = copy.copy(machine), now
            did = list(leaving.step(at, leaving.x))
            if leaving.asking is not None:
                did += leaving.step(at, leaving.page_answered, False)
            did += leaving.step(at, leaving.pressed, m.CLOSE)
            for _ in range(3):
                if not leaving.over and it_ends:
                    did += leaving.step(at, leaving.ended, 0, "")
                elif not leaving.over:
                    at = max(at, leaving.deadline)
                    did += leaving.step(at, leaving.tick)
            assert leaving.over and did[-1] == (m.END,), "the app does not close" + told(path)
            assert it_ends or at - now <= MINUTES_S, "it takes longer than the window says" + told(path)
        if not machine.closing:                  # one of each kind is enough: how much of a wait is left leads nowhere else
            kind = tuple(value is not None if name in (*TIMES, "left") else value for name, value in vars(machine).items()
                         if name not in ("_now", "_actions", "broke", "refused_since")) + (world.port, world.ready, world.asked_at is not None)
            ways.setdefault(kind, (machine, world, now, path))
    for machine, world, now, path in ways.values():
        for port_is_free in (True, False):
            assert leads_somewhere(copy.copy(machine), copy.copy(world), now, port_is_free), f"it leads nowhere (port free: {port_is_free})" + told(path)
    record_property("states", count)
    record_property("kinds", len(ways))
    print(f"{count} states of {len(ways)} kinds, and there is none more")
    assert not (nobody := set(SENTENCES) - met - ONE_OF_A_KIND), f"no state shows it: {nobody}"
    assert not always, f"a condition that is true in every state holds nothing: {always}"
    assert count >= STATES // 2 and len(ways) > 100, f"only {count} states: what is not reached any more? (or tell STATES the new number)"


# „Erneut versuchen“ promises no more than that something happens, which the walk presses each button for.
ALWAYS = {"Erneut versuchen"}
# A browser gives one of these reasons, and the walk takes the first for all: they differ in nothing but their words.
ONE_OF_A_KIND = {each for name in ("webview2 too old", "webview2 silent", "webview2 folder", "unlocked") for each in
                 (texts_de.PANELS_DE[name][0], *sentences(texts_de.PANELS_DE[name][1]))}


@pytest.mark.parametrize("name", [name for name in texts_de.PANELS_DE if name.startswith("webview2") or name in ("unlocked", "cannot start")])
def test_every_reason_of_a_browser_is_true_where_it_is_shown(name):
    machine, world = m.Machine(), World()
    machine.step(0.0, machine.looks)
    for what, *given in (("arm_left", 0.0), ("boot", False), ("no_browser", name)):
        machine, world, _ = after(machine, world, 1.0, what, *given)
    assert machine.screen == m.Screen(name, "", (m.RETRY,)) and set(on_the_screen(world, machine.screen)) <= set(SENTENCES)


def test_every_sentence_there_is_has_its_condition():
    """Also one that no state shows: the list is the texts' own."""
    texts = [text for pair in texts_de.PANELS_DE.values() for text in pair] + [*texts_de.ROBOT_DE.values(), *texts_de.BUTTONS_DE.values()]
    there = {each.replace("Der Anschluss {} ", "Der Anschluss 29200 ").replace("{}", "Ein Satz.") for text in texts for each in sentences(text)}
    there |= {each for phase in PAGE.values() for each in phase}
    assert there == set(SENTENCES), sorted(there ^ set(SENTENCES))
    assert BOARD_S == m.LEFT_S
    boxes = {name for name, text in vars(texts_de).items() if name.endswith("_DE") and isinstance(text, str) and name != "APP_DE"} - SELFTEST
    tests = "".join(path.read_text("utf-8") for path in Path(__file__).parent.glob("test_host_*.py"))
    assert boxes == set(BOXES) and all(f"def {test}(" in tests for _, test in BOXES.values())
