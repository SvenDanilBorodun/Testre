# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The host's table of states (spec C, C4-12; ``edubotics_host/machine.py``). Named stories first, then a walk through every state
it can reach, beside a small world that knows only what a station and a window are: what may never happen is written there, and
nothing in it comes from the machine."""

from __future__ import annotations

import collections
import copy
from pathlib import Path
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "host"), str(NATIVE / "engine")]
from edubotics_host import machine as m, texts_de  # noqa: E402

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
    machine.step(m.START_S, machine.tick)
    assert machine.screen == m.Screen("still looking")
    assert machine.step(m.START_S + 1, machine.boot, False) == [(m.START_STATION,)] and machine.screen == m.Screen("starting")
    assert m.Machine().step(0.0, m.Machine().x) in ([], [(m.FRONT,), (m.END,)])


def test_a_station_that_gives_no_session_is_restarted_on_the_students_word():
    story = Story().serving()
    story(story.machine.page_broke)
    assert story.after(m.SESSION_S) == [(m.CLOSE_PAGE,)] and story.panel == m.SILENT and story.robot == m.ALONE
    # It may be saving a recording: told to end first, as at the X, and killed only after its own last resort.
    assert story(story.machine.pressed, m.RETRY) == CLOSED and story.shows == "ending" and story.robot == m.ALONE
    slow, asked = copy.deepcopy(story), copy.deepcopy(story)
    asked(asked.machine.x)
    assert asked.shows == "arm question", "nobody can promise what becomes of a recording"
    assert asked(asked.machine.pressed, m.CLOSE) == CLOSED and asked.shows == "closing silent"
    assert story(story.machine.ended, 6, "") == [(m.START_STATION,)]
    story.serving()
    assert slow.after(m.CLOSING_S - 1) == [] and slow.after(1) == [(m.KILL_STATION,)] and slow.shows == "starting", "it saves nothing any more"
    assert slow.after(m.KILLED_S) == [] and slow.shows == "stuck" and slow(slow.machine.pressed, m.RETRY) == [(m.KILL_STATION,)]
    slow(slow.machine.x)
    assert slow(slow.machine.pressed, m.CLOSE) == CLOSED and slow.shows == "closing soon", "it saves nothing"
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
    assert story.shows == "close question" and story.buttons[0] == m.STAY and story.buttons[-1] == m.CLOSE
    assert (m.RELOAD in story.buttons) == (nobody != "is there any more")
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
    assert story.did == [] and story.shows == "last one" and story.robot == m.ALONE and story.after(m.LAST_ONE_S - 1) == []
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

class World:
    """What a station, a window and an arm are. ``judge`` holds each action of the machine to it, ``truth`` each sentence."""

    def __init__(self) -> None:
        self.stations = 0
        self.said_port = self.is_ready = self.has_page = self.asked_session = False
        self.robot_may_run = False               # its page was on the screen: „Umgebung starten“ is a click on it
        self.killed = False
        self.silent = False                      # it did not answer once: what it still does, nobody knows
        self.told_to_end = False                 # and by whom does not matter: what it does with its arm then, nobody knows
        self.last_lives = False                  # the station of the last start, and nobody knows what it holds
        self.arm_left_at = None                  # when a station that may have had an arm under power was gone
        self.waited = 0.0                        # for the station of the last start
        self.over = False

    def judge(self, what: str, detail, actions: list, before: m.Screen, now: float) -> None:
        assert before.name != "close question" or self.robot_may_run or what == "ended", "it is asked about an environment nobody started"
        for action, *given in actions:
            assert not self.over, "something is done after the end"
            if action is m.START_STATION:
                assert self.stations == 0 and not self.has_page, "a second station, or one beside the page of the last"
                self.stations, self.said_port, self.is_ready, self.robot_may_run = 1, False, False, False
                self.told_to_end = self.killed = self.silent = False
            elif action is m.OPEN_PAGE:
                assert self.is_ready and given == [self.said_port] and not self.has_page
                assert not self.asked_session, "opened with a key the station has not taken yet"
                self.has_page = True
            elif action is m.CLOSE_PAGE:
                self.has_page = False
            elif action is m.NEW_SESSION:
                assert self.is_ready and not self.has_page
                self.asked_session = True
            elif action is m.ASK_PAGE:
                assert self.has_page and what == "x"
            elif action is m.KILL_LAST_ONE:
                assert self.waited >= m.LAST_ONE_S > m.CLOSING_S + m.KILLED_S
                self.last_lives, self.arm_left_at = False, now + m.KILLED_S
            elif action is m.KILL_STATION:
                assert what == "tick" and self.told_to_end or (what, detail) == ("pressed", m.RETRY)
                assert self.told_to_end or not self.robot_may_run, "it may be saving a recording, and nobody has told it to"
                self.killed = True
            elif action is m.TELL and given[0] == "rebind":
                assert self.stations == 1 and (not given[1]["new_port"] or (what, detail) == ("pressed", m.NEW_PORT))
            elif action is m.TELL:
                assert given[0] == "shutdown" and self.stations == 1
                wanted = (what, detail) in (("pressed", m.CLOSE), ("pressed", m.RETRY)) or what in ("told_to_close", "session_ends")
                assert wanted or what == "x" and not self.may_be_held(now), f"nobody asked for the end: {what}"
                self.told_to_end = True
            elif action is m.END:
                assert what != "x" or not self.may_be_held(now), "closed without a word of an arm that may be under power"
                self.over = True

    def may_be_held(self, now: float) -> bool:
        """An arm may be under power: a page was there and an environment may run, or one that may have had one is gone, and the board has
        not let go for certain. Unknown counts as yes."""
        return bool(self.stations and self.robot_may_run) or self.may_be_alone(now)

    def may_be_alone(self, now: float) -> bool:
        """An earlier station's arm, whatever the one of now does: it starts nothing by itself."""
        return self.last_lives or self.arm_left_at is not None and now < self.arm_left_at + m.LEFT_S

    def truth(self, screen: m.Screen, now: float, silent: bool) -> None:
        """Every sentence on the screen is true of the station and of the arm, whichever way it came there."""
        self.silent |= silent
        says = "".join(texts_de.PANELS_DE.get(screen.name, ()))
        if "Aufnahme" in says:
            lives = self.last_lives if screen.name == "last one" else self.stations and (self.robot_may_run or silent) and not self.killed
            assert lives, "nobody saves a recording any more"
            assert "wenn das noch geht" in says or not self.silent, "nobody knows whether a station that does not answer saves anything"
        if screen.name == m.PAGE or screen.name.startswith("clos") or screen.name == "arm question":
            assert screen.robot == m.NOTHING, "the page and the questions have their own word"
            return
        lives = bool(self.stations and self.robot_may_run)
        if lives and not self.told_to_end and not silent and not self.may_be_alone(now):
            assert screen.robot == m.RUNS
        elif self.may_be_held(now):
            assert screen.robot == m.ALONE, "nobody holds the arm, and the screen does not say so"
        else:
            assert screen.robot == m.NOTHING, "a word of an arm where there is none"
        assert screen.name != "reopening" or self.stations and self.is_ready, "it is not only the window that is gone"
        assert not screen.name.startswith("webview2") or not lives, "„could not be started“ beside a robot that may run"
        assert screen.name not in ("station silent", "ending", "stuck") or self.stations, "it does answer nobody: it is gone"
        assert screen.name != "crashed" or not self.told_to_end

    def can(self, machine: m.Machine) -> list:
        """What may happen next: what a real station, window and student can bring about, in no better order than that."""
        events = [("x", ()), ("session_ends", ()), ("no_browser", ("webview2 missing",)), ("time", ())]
        if self.arm_left_at is not None and machine.left is not None:
            events.append(("let_go", ()))
        if machine.station is m.BEFORE:
            return [*events, ("boot", (False,)), ("boot", (True,))]
        if machine.station is m.LAST_ONE:
            events.append(("last_one_gone", ()))
        if self.stations:
            events += [("ended", (code, "Ein Satz." if code == 4 else "")) for code in (0, 2, 4, 5)] + [("told_to_close", ())]
            if not self.is_ready:
                events += [("bind_failed", (29200,)), ("port_is", (29200,)), ("not_started", ())]
                if self.said_port:
                    events.append(("ready", ()))
            if self.asked_session:
                events.append(("session_ready", ()))
        if self.has_page:
            events += [("loaded", ()), ("page_broke", ())]
        events += [("page_answered", (taken,)) for taken in (True, False)]
        return events + [("pressed", (button,)) for button in (m.RETRY, m.NEW_PORT, m.STAY, m.RELOAD, m.CLOSE)]

    def happens(self, what: str, details: tuple, now: float) -> None:
        if what in ("ended", "not_started"):
            if self.robot_may_run:
                self.arm_left_at = now
            self.stations, self.said_port, self.is_ready, self.asked_session, self.robot_may_run = 0, False, False, False, False
        elif what == "boot" and details[0]:
            self.last_lives = True
        elif what == "last_one_gone":
            self.last_lives, self.arm_left_at = False, now
        elif what == "port_is":
            self.said_port = details[0]
        elif what == "ready":
            self.is_ready = True
        elif what == "loaded":
            self.robot_may_run = True
        elif what == "session_ready":
            self.asked_session = False


TIMES = ("deadline", "page_deadline", "asking", "left")


def key_of(machine: m.Machine, world: World, now: float) -> tuple:
    """A state: every wait by what is left of it. What need not be told apart, and why nothing is lost by it: how long the arm may still be under
    power (its end comes as an event of its own, ``let_go``, in every state); when the pages broke (one that is long ago counts as none, which
    is the state with one less); what was said of a station that failed or of a page that broke, once neither is so (nobody reads it)."""
    own = {name: value for name, value in vars(machine).items() if name not in ("_now", "_actions", "broke", "refused_since")}
    own["why"], own["trouble"] = machine.station is m.FAILED and machine.why, machine.page is m.BROKEN and machine.trouble
    for name in TIMES:
        own[name] = None if own[name] is None else name if name == "left" else round(max(0.0, own[name] - now), 1)
    theirs = {**vars(world), "arm_left_at": world.arm_left_at is not None and now < world.arm_left_at + m.LEFT_S}
    return (*own.values(), len(machine.broke), machine.refused_since is not None and round(now - machine.refused_since), *theirs.values())


def after(machine: m.Machine, world: World, now: float, what: str, details: tuple):
    """``(machine, world, now)`` once ``what`` has happened, judged; ``None`` where nothing waits for time."""
    ours, beside = copy.copy(machine), copy.copy(world)
    before = ours.screen
    if what == "let_go":                         # so long ago was the end of the station that held it
        if beside.arm_left_at > now:             # it has not ended yet
            return None
        ours.left, beside.arm_left_at, what = now, None, "tick"
    if what == "time":
        due = [each for each in (getattr(ours, name) for name in TIMES) if each is not None]
        if beside.arm_left_at is not None:
            due.append(beside.arm_left_at + m.LEFT_S)                    # when it has let go for certain, whatever the machine thinks
        due = [each for each in due if each > now] or due
        if not due:
            return None
        at, what = max(now, min(due)), "tick"
        beside.waited += at - now if ours.station is m.LAST_ONE else 0.0
        now = at
    beside.happens(what, details, now)
    beside.judge(what, details[0] if details else None, ours.step(now, getattr(ours, what), *details), before, now)
    if not beside.over:
        beside.truth(ours.screen, now, ours.page is m.BROKEN and ours.trouble == m.SILENT)
    return ours, beside, now


STATES = 39_807          # how many there are, all of them: 3 s and 50 MB on a workstation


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
        for what, details in world.can(machine):
            step = path, f"{what} {details}"
            try:
                following = after(machine, world, now, what, details)
            except AssertionError as error:
                raise AssertionError(f"{error}{told(step)}") from None
            if following is not None and (key := hash(key_of(*following))) not in seen:          # a hash of 64 bits: the state itself is not kept
                seen.add(key)
                assert len(seen) <= 2 * STATES, f"more than twice the states there were: what grows?\n{vars(following[0])}{told(step)}"
                queue.append((*following, step))


def leads_somewhere(machine: m.Machine, world: World, now: float, port_is_free: bool) -> bool:
    """From here on everything works, and the student presses the first button there is: a page, or the question of a port that stays taken."""
    presses = 0
    for _ in range(60):
        name = machine.screen.name
        if name == m.PAGE or name == "port taken" and not port_is_free:
            return presses <= 3
        if machine.station is m.BEFORE:
            event = "boot", (False,)
        elif machine.station is m.LAST_ONE:
            event = "last_one_gone", ()
        elif machine.screen.buttons:             # a button that changes nothing is pressed for ever
            event, presses = ("pressed", machine.screen.buttons[:1]), presses + 1
        elif world.stations and (world.told_to_end or world.killed):
            event = "ended", (0, "")
        elif world.asked_session:
            event = "session_ready", ()
        elif world.has_page:
            event = "loaded", ()
        elif world.stations and not world.is_ready:
            event = ("ready", ()) if world.said_port else ("port_is", (29200,)) if port_is_free else ("bind_failed", (29200,))
        else:
            event = "time", ()
        following = after(machine, world, now + 1.0, *event)
        if following is None:                    # nothing waits for time either
            return False
        machine, world, now = following
    return False


def test_every_state_there_is(record_property):
    """What may never happen is the world's (``World.judge``), and so is what is true (``World.truth``); here is what is true at rest, in each
    of them."""
    count, ways = 0, {}
    for machine, world, now, path in walk():
        count += 1
        if world.over:
            continue
        screen = machine.screen
        assert (screen.name == m.PAGE) == (world.has_page and machine.shown and not machine.question and not machine.closing), told(path)
        waits = [each for each in (machine.deadline, machine.page_deadline) if each is not None]
        assert screen.name in (m.PAGE, "still looking") or screen.buttons or waits, "a panel that nothing ends and no button leads out of" + told(path)
        assert machine.alive == bool(world.stations), told(path)
        for button in screen.buttons:            # one that changes nothing the student sees is pressed again and again
            pressed = copy.copy(machine)
            pressed.step(now, pressed.pressed, button)
            assert pressed.screen.name != screen.name, f"„{button}“ does nothing anybody can see" + told(path)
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
        if not machine.closing:                  # one of each kind is enough: how much of a wait is left leads nowhere else
            kind = tuple(value is not None if name in TIMES else value for name, value in vars(machine).items()
                         if name not in ("_now", "_actions", "broke", "refused_since")) + (world.said_port, world.is_ready, world.asked_session)
            ways.setdefault(kind, (machine, world, now, path))
    for machine, world, now, path in ways.values():
        for port_is_free in (True, False):
            assert leads_somewhere(copy.copy(machine), copy.copy(world), now, port_is_free), f"it leads nowhere (port free: {port_is_free})" + told(path)
    record_property("states", count)
    record_property("kinds", len(ways))
    print(f"{count} states of {len(ways)} kinds, and there is none more")
    assert count >= STATES // 2 and len(ways) > 100, f"only {count} states: what is not reached any more? (or tell STATES the new number)"
