# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The host's table of states (spec C, C4-12; ``edubotics_host/machine.py``). Named stories first, then a walk through every state
it can reach, beside a small world that knows only what a station and a window are: what may never happen is written there, and
nothing in it comes from the machine."""

from __future__ import annotations

import copy
from pathlib import Path
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "host"), str(NATIVE / "engine")]
from edubotics_host import machine as m  # noqa: E402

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
    assert held.after(m.KILLED_S) == [] and held.machine.screen == m.Screen("stuck", "", (m.RETRY,)), "a driver holds it"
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
    assert story.machine.screen == m.Screen("port taken", "29200", (m.RETRY, m.NEW_PORT))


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


def test_a_station_that_gives_no_session_is_restarted_on_the_students_word():
    story = Story().serving()
    story(story.machine.page_broke)
    assert story.after(m.SESSION_S) == [(m.CLOSE_PAGE,)] and story.machine.screen == m.SILENT
    assert story(story.machine.pressed, m.RETRY) == [(m.KILL_STATION,)]
    assert story(story.machine.ended, -9, "") == [(m.START_STATION,)]
    story.serving()


def test_a_page_that_never_loads_is_opened_again():
    story = Story()
    story(story.machine.port_is, 29200)
    story(story.machine.ready)
    assert story.after(m.PAGE_S) == [(m.CLOSE_PAGE,), (m.NEW_SESSION,)] and story.shows == "reopening"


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
    assert story.machine.screen == m.Screen("page keeps breaking" if when == "after it" else "webview2 missing", "", (m.RETRY,))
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
    if state in ("a pause", "after three deaths", "the last one"):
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
    assert story.did == [] and story.shows == "last one" and story.after(m.LAST_ONE_S - 1) == []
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
    """What a station and a window are. ``judge`` holds each action of the machine to it."""

    def __init__(self) -> None:
        self.stations = 0
        self.said_port = self.is_ready = self.has_page = self.asked_session = False
        self.robot_may_run = False               # its page was on the screen: „Umgebung starten“ is a click on it
        self.waited = 0.0                        # for the station of the last start
        self.over = False

    def judge(self, what: str, detail, actions: list, before: m.Screen) -> None:
        assert before.name != "close question" or self.robot_may_run, "it is asked about an arm nobody can have started"
        for action, *given in actions:
            assert not self.over, "something is done after the end"
            if action is m.START_STATION:
                assert self.stations == 0 and not self.has_page, "a second station, or one beside the page of the last"
                self.stations, self.said_port, self.is_ready, self.robot_may_run = 1, False, False, False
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
            elif action is m.KILL_STATION:
                assert what == "tick" and before.name.startswith("closing") or (what, detail) == ("pressed", m.RETRY)
            elif action is m.TELL and given[0] == "rebind":
                assert self.stations == 1 and (not given[1]["new_port"] or (what, detail) == ("pressed", m.NEW_PORT))
            elif action is m.TELL:
                assert given[0] == "shutdown" and self.stations == 1
                wanted = (what, detail) == ("pressed", m.CLOSE) or what in ("told_to_close", "session_ends") or what == "x" and not self.robot_may_run
                assert wanted, f"nobody asked for the end: {what}"
            elif action is m.END:
                self.over = True

    def can(self, machine: m.Machine) -> list:
        """What may happen next: what a real station, window and student can bring about, in no better order than that."""
        events = [("x", ()), ("session_ends", ()), ("no_browser", ("webview2 missing",)), ("time", ())]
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

    def happens(self, what: str, details: tuple) -> None:
        if what in ("ended", "not_started"):
            self.stations, self.said_port, self.is_ready, self.asked_session = 0, False, False, False
        elif what == "port_is":
            self.said_port = details[0]
        elif what == "ready":
            self.is_ready = True
        elif what == "loaded":
            self.robot_may_run = True
        elif what == "session_ready":
            self.asked_session = False


def key_of(machine: m.Machine, world: World, now: float) -> tuple:
    def left(at):
        return None if at is None else round(max(0.0, at - now), 1)
    own = {name: value for name, value in vars(machine).items() if name not in ("_now", "_actions", "broke", "refused_since")}
    for name in ("deadline", "page_deadline", "asking"):
        own[name] = left(own[name])
    return (*own.values(), len(machine.broke), machine.refused_since is not None and round(now - machine.refused_since),
            *vars(world).values())


def walk(states: int = 400_000):
    """Every state there is, each with how it was reached: ``(machine, world, now, path)``."""
    queue, seen = [], set()
    for last_one in (False, True):
        machine, world = m.Machine(), World()
        world.judge("boot", last_one, machine.step(0.0, machine.boot, last_one), m.Screen(""))
        queue.append((machine, world, 0.0, (f"boot {last_one}",)))
    while queue:
        machine, world, now, path = queue.pop()
        if (key := key_of(machine, world, now)) in seen:
            continue
        seen.add(key)
        assert len(seen) < states, "the table never ends"
        yield machine, world, now, path
        if world.over:
            continue
        for what, details in world.can(machine):
            ours, beside, at = copy.copy(machine), copy.copy(world), now
            before = ours.screen
            beside.happens(what, details)
            if what == "time":
                due = [each for each in (ours.deadline, ours.page_deadline, ours.asking) if each is not None]
                if not due:
                    continue
                at, what = max(now, min(due)), "tick"
                beside.waited += at - now if ours.station is m.LAST_ONE else 0.0
            step = (*path, f"{what} {details}")
            try:
                beside.judge(what, details[0] if details else None, ours.step(at, getattr(ours, what), *details), before)
            except AssertionError as error:
                raise AssertionError(f"{error}\n" + "\n".join(step)) from None
            queue.append((ours, beside, at, step))


def test_every_state_there_is(record_property):
    """What may never happen is the world's (``World.judge``); here is what is true at rest, in each of them."""
    count = 0
    for machine, world, now, path in walk():
        count += 1
        if world.over:
            continue
        screen, story = machine.screen, "\n".join((*path, repr(machine.screen)))
        assert (screen.name == m.PAGE) == (world.has_page and machine.shown and not machine.question and not machine.closing), story
        waits = [each for each in (machine.deadline, machine.page_deadline) if each is not None]
        assert screen.name == m.PAGE or screen.buttons or waits, "a panel that nothing ends and no button leads out of\n" + story
        assert machine.alive == bool(world.stations), story
        assert not (world.robot_may_run and screen.name.startswith("webview2")), "„could not be started“ beside a robot that runs\n" + story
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
            assert leaving.over and did[-1] == (m.END,), "the app does not close\n" + story
    record_property("states", count)
    assert count > 1000
