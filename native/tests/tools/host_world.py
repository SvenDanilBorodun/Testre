# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What is so around the app's window, and EVERY sentence it can show, each with the condition under which it is true (spec C, C4-12a).

``World`` knows processes, a page, an arm and a student, and what each of them did. Nothing in it is read from the machine but the actions
it asks for and the screen it shows: a condition written in the machine's own variables would be wrong together with them.

**What nobody has told the window counts as the dangerous side.** So a sentence may not presuppose it: whose robot it is (the page may be
shown beside another account's), whether a station that lives still saves what it records, whether an arm is under power.

``SENTENCES`` is the whole list: the panels, the line about the robot, the buttons, and what the page itself says at the X
(``StationCloseGuard.jsx``). ``test_host_machine.py`` walks through every state and holds the whole screen to it. A sentence without a
row is a failure, and so is a row that no state shows."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Callable, NamedTuple, Optional

from edubotics_host import machine as m, texts_de

REACT = Path(__file__).resolve().parents[3] / "physical_ai_tools" / "physical_ai_manager" / "src" / "components"
BOARD_S = 330.0          # an arm nobody speaks for is limp by then (``arm_watch.LETS_GO_S``; a test holds the two together)
A_WHILE_S = 30.0         # so long one waits before it may be said that something takes long, or does not answer
MINUTES_S = 180.0        # „bis zu drei Minuten“
QUIET_S = 10.0           # the first look at the disk is no news before


class World:
    def __init__(self) -> None:
        self.looks_since: Optional[float] = 0.0  # somebody reads the account's folder
        # our station
        self.ours = self.ready = False
        self.is_new = False                      # Windows has not said yet that it cannot be started
        self.since = self.ready_at = 0.0
        self.port: Optional[int] = None
        self.refused: Optional[int] = None       # this port, since it was last asked for
        self.used = False                        # its page was on the screen: „Umgebung starten“ is a click on it
        self.told_at: Optional[float] = None     # to end
        self.killed_at: Optional[float] = None
        self.asked_at: Optional[float] = None    # for a new session, and has not answered
        self.wanted_anew = False                 # the student wants the next one
        self.ends, self.end = 0, ""              # that nobody asked for, one after the other; what the last one was
        # the station of the last start, and what an arm nobody speaks for may still do
        self.last_since: Optional[float] = None
        self.last_killed = False
        self.somebody = False                    # has the robot, and not through this window: another account's lesson, or a station that looks at it
        self.arm_until = BOARD_S                 # nobody has said yet that no earlier start left one
        # the page
        self.browser = True                      # one is being made or is there: ``prepare`` orders the first
        self.control = self.loaded = False
        self.trouble = ""                        # what Windows said of its browser since one was asked for
        self.broke = 0
        self.guard, self.guard_since = "", 0.0   # what the page itself shows at the X
        self.request = False                     # its „/host/close“ is at the station, which goes on with it whatever becomes of the page
        # the student
        self.x = False                           # and has not answered the window's question
        self.closes = self.over = False

    # ── what follows from it ───────────────────────────────────────────────
    @property
    def moves(self) -> bool:
        """A robot may move of itself: a station lives in which a student may have started one, or somebody else has it."""
        return self.ours and self.used or self.last_since is not None or self.somebody

    def may_fall(self, now: float) -> bool:
        return self.moves or now < self.arm_until

    def saves(self) -> bool:
        """A station lives that would still save a recording, if there is one."""
        return self.last_since is not None and not self.last_killed or self.ours and self.killed_at is None

    def ends_since(self) -> Optional[float]:
        return self.last_since if self.last_since is not None else self.told_at

    def hangs(self, now: float) -> bool:
        """It was asked, or ended, and has not answered."""
        return self.ours and (self.asked_at is not None and now - self.asked_at >= A_WHILE_S
                              or self.killed_at is not None and now - self.killed_at >= m.KILLED_S)

    def goes_on(self) -> bool:
        return self.looks_since is not None or self.ours or self.last_since is not None

    # ── what happens ───────────────────────────────────────────────────────
    def can(self) -> list:
        """What may happen next, in no better order than a real station, window and student can bring about."""
        events = [("x",), ("time",), ("session_ends",), *(("pressed", each) for each in (m.RETRY, m.NEW_PORT, m.STAY, m.RELOAD, m.CLOSE))]
        events += [("long ago",), ("it lets go",)]
        events += [("arm_left", said) for said in (0.0, 200.0, None, m.HELD)]    # the robot's own file has been read
        if self.looks_since is not None:
            return [*events, ("boot", False), ("boot", True)]
        if self.last_since is not None:
            events.append(("last_one_gone",))
        if self.ours:
            events += [("ended", 2, ""), ("ended", 4, "Ein Satz."), ("ended", 5, "")]
            if self.is_new:
                events.append(("not_started",))
            if not self.ready:
                if self.refused is None:
                    events += [("bind_failed", 29200), ("port_is", 29200), *([("ready",)] if self.port else [])]
            if self.asked_at is not None:
                events.append(("session_ready",))
            if self.request:
                events.append(("told_to_close",))
        if self.control:
            events += [("loaded",), ("page_broke",)]
        if self.browser:
            events.append(("no_browser", "webview2 missing"))
        if self.loaded and not self.guard:       # ``ArmWarning.jsx``: it has asked the station itself, and heard nothing
            events.append(("the page", "silent"))
        if self.guard == "asked":
            events += [("page_answered", False), *(("the page", phase) for phase in ("running", "rest", "tower", "closing"))]
        elif self.guard in ("running", "rest", "tower", "refused", "unanswered"):
            events += [("the page", ""), ("the page", "closing")]
        elif self.guard == "silent":
            events.append(("the page", ""))
        elif self.guard == "closing":            # and after ``CLOSING_MS`` of ``StationCloseGuard.jsx`` it says so by itself
            events += [("the page", "refused"), ("the page", "unanswered")]
        return events

    def happens(self, now: float, what: str, *given) -> None:
        self.is_new = False
        if what in ("ended", "not_started"):
            if self.used:
                self.arm_until = now + BOARD_S
            if self.ready and now - self.ready_at >= m.STABLE_S:
                self.ends = 0                    # it is none „hintereinander“ any more
            if not self.wanted_anew:
                self.ends += 1
                self.end = "blocked" if what == "not_started" else {2: "cannot", 4: given[1]}.get(given[0], "died")
            self._no_station()
        elif what == "arm_left":
            if given[0] is not None:             # ``None`` is no news: what was so may still be so
                self.somebody = given[0] == m.HELD
                self.arm_until = now if self.somebody else now + given[0]
        elif what == "boot":
            self.looks_since, self.last_since = None, now if given[0] else None
        elif what == "last_one_gone":
            self._last_is_gone(now)
        elif what == "port_is":
            self.port = given[0]
        elif what == "ready":
            self.ready, self.ready_at = True, now
        elif what == "bind_failed":
            self.port, self.refused = None, given[0]
        elif what == "session_ready":
            self.asked_at = None
        elif what == "loaded":
            self.loaded, self.trouble = True, ""
        elif what in ("page_broke", "no_browser"):
            self.browser = self.control = self.loaded = False
            self.broke, self.trouble = self.broke + (what == "page_broke"), given[0] if given else self.trouble
            self.guard = ""
        elif what == "the page":
            if self.guard != "silent" and given[0] != "silent":
                self.x = False                   # it has taken it
            self.guard, self.guard_since = given[0], now
            self.request = given[0] in ("closing", "unanswered")
        elif what == "page_answered":
            self.guard = ""
        elif what == "told_to_close":
            self.closes = True
        elif what == "x":
            self.closes |= not self.x and not self.loaded and not self.may_fall(now)              # there is nothing to ask about
            self.x = True

    def _no_station(self) -> None:
        self.ours = self.ready = self.used = self.wanted_anew = False
        self.port = self.refused = self.told_at = self.killed_at = self.asked_at = None
        self.guard, self.request, self.broke = "", False, 0

    def _last_is_gone(self, now: float) -> None:
        self.last_since, self.last_killed, self.arm_until = None, False, now + BOARD_S

    def pressed(self, button: str, screen: m.Screen) -> None:
        """One that is on ``screen``, by whoever has read it."""
        if button == m.CLOSE:
            self.closes = True
        elif button == m.RETRY:
            if screen.name in ("page keeps breaking", self.trouble):     # it is the page's: the station is what it was
                self.trouble, self.broke = "", 0
            elif self.refused is None:
                self.ends, self.end, self.wanted_anew = 0, "", self.ours
        self.x = False

    # ── what the machine asks for ──────────────────────────────────────────
    def judge(self, now: float, what: tuple, action: tuple) -> None:
        """What may never be done, and what it changes."""
        name, *given = action
        assert not self.over, "something is done after the end"
        may_save = self.ours and self.used
        if name is m.START_STATION:
            if self.last_since is not None:
                assert self.last_killed, "started beside the last one, which nobody tried to end"
                self._last_is_gone(now)
            assert not self.ours and not self.control, "a second station, or one beside the page of the last"
            self._no_station()
            self.ours, self.is_new, self.since = True, True, now
        elif name is m.OPEN_PAGE:
            assert self.ready and given == [self.port] and not self.control and self.asked_at is None, "opened too early, or elsewhere"
            self.browser, self.control, self.loaded, self.trouble = True, True, False, ""
        elif name is m.CLOSE_PAGE:
            self.broke += what[0] == "tick" and self.control and not self.loaded                 # it never came
            self.browser = self.control = self.loaded = False
            self.guard = ""
        elif name is m.NEW_SESSION:
            assert self.ready and not self.control
            self.asked_at = now
        elif name is m.ASK_PAGE:
            assert self.loaded and what[0] == "x"
            self.guard = "asked"
        elif name is m.KILL_LAST_ONE:
            assert now - self.last_since >= m.LAST_ONE_S > m.CLOSING_S + m.KILLED_S
            self.last_killed = True
        elif name is m.KILL_STATION:
            assert what == ("pressed", m.RETRY) or what[0] == "tick" and self.told_at is not None
            assert not may_save or self.told_at is not None and now - self.told_at >= m.CLOSING_S, "it may be saving a recording"
            self.killed_at = now
        elif name is m.TELL and given[0] == "rebind":
            assert self.ours and (not given[1]["new_port"] or what == ("pressed", m.NEW_PORT))
            self.refused = None
        elif name is m.TELL:
            assert given[0] == "shutdown" and self.ours
            assert what in (("pressed", m.CLOSE), ("pressed", m.RETRY)) or what[0] in ("told_to_close", "session_ends") or (
                what[0] in ("x", "boot") and not self.may_fall(now)), f"nobody asked for the end: {what}"
            self.told_at = now if self.told_at is None else self.told_at
        elif name is m.END:
            assert what[0] not in ("x", "boot") or not self.may_fall(now), "closed without a word of an arm that may be under power"
            self.closes |= self.x
            self.over = True


# ── what is on the screen ────────────────────────────────────────────────────────────────────────────────────

def sentences(text: str) -> list:
    return [each for each in re.split(r"(?<=[.!?…])\s+(?=[„A-ZÄÖÜ])", text) if each]


def js_text(source: str, name: str) -> str:
    """A text of the page, put together out of its pieces."""
    pieces = re.search(name + r"\s*[:=]\s*((?:\s*(?:\+\s*)?'[^']*')+)", source)
    assert pieces, name
    return "".join(re.findall(r"'([^']*)'", pieces[1]))


def _of_the_page() -> dict:
    guard = (REACT / "StationCloseGuard.jsx").read_text("utf-8")
    falls = (REACT / "ArmFalls" / "armFallsCopy.js").read_text("utf-8")
    tower = (REACT / "TowerHint" / "towerHintCopy.js").read_text("utf-8")
    station = (REACT / "System" / "stationModel.js").read_text("utf-8")
    title, anyway, refused = js_text(falls, "STATION_ARM_TITLE_DE"), js_text(guard, "anyway"), js_text(guard, "refusedTitle")
    return {"silent": sentences(js_text(falls, "STATION_SILENT_ARM_DE"))} | {phase: [above, *sentences(below), *buttons] for phase, above, below, buttons in (
        ("running", title, js_text(guard, "running"), [anyway]), ("rest", title, js_text(falls, "STATION_ARM_DE"), [anyway]),
        ("tower", js_text(tower, "TOWER_HINT_STOP_TITLE_DE"), js_text(tower, "TOWER_HINT_STOP_DE"), [js_text(tower, "TOWER_STOP_ANYWAY_DE")]),
        ("closing", js_text(guard, "title"), js_text(guard, "closing"), []),
        ("refused", refused, js_text(guard, "refused"), [anyway]), ("unanswered", refused, js_text(station, "unreachable"), [anyway]))}


PAGE = _of_the_page()    # its phase: every sentence of it, but „Abbrechen“, which is on every question


class Look(NamedTuple):
    """The world at a moment, for whoever reads the screen. ``does(button)``: the actions a press on it leads to."""

    w: World
    now: float
    buttons: tuple
    does: Callable
    of_the_page: bool = False

    @property
    def moves(self) -> bool:
        """The page has the station's word for it, that nothing runs."""
        return self.w.moves and not (self.of_the_page and self.w.guard == "rest")


def on_the_screen(world: World, screen: m.Screen) -> list:
    if screen.name == m.PAGE:
        return PAGE.get(world.guard, [])
    above, below = texts_de.PANELS_DE[screen.name]
    return [above, *sentences(below.replace("{}", screen.detail)), *sentences(texts_de.ROBOT_DE[screen.robot]),
            *(texts_de.BUTTONS_DE[each] for each in screen.buttons)]


def _trouble(name: str):
    return lambda look: look.w.trouble == name


def _the_tower(look: "Look") -> bool:
    return look.w.guard == "tower"


def _hopeless(look: Look) -> bool:
    return look.w.end == "cannot" or look.w.trouble in ("cannot start", "unlocked")


def _told(look: Look) -> bool:
    return any(each[0] in (m.TELL, m.KILL_STATION) for each in look.does(m.RETRY))


def _starts(look: Look) -> bool:
    w = look.w
    return w.looks_since is not None or w.last_since is not None or w.ours and (not w.used or w.wanted_anew) or 0 < w.ends < 3


NEEDS_RETRY = lambda look: m.RETRY in look.buttons       # noqa: E731
SENTENCES = {
    # ── a start ──
    "EduBotics wird gestartet …": _starts,
    "Der Start dauert ungewöhnlich lange: Der Ordner von EduBotics antwortet noch nicht.":
        lambda look: look.w.looks_since is not None and look.now - look.w.looks_since >= QUIET_S,
    "Bitte warten.": lambda look: look.w.goes_on(),
    "Hilft das nicht, bitte den PC neu starten.": lambda look: look.w.goes_on() or NEEDS_RETRY(look),
    "Der Start dauert ungewöhnlich lange.": lambda look: look.w.ours and not look.w.ready and look.now - look.w.since >= A_WHILE_S,
    "Er läuft weiter: Du kannst warten oder es noch einmal versuchen.":
        lambda look: look.w.ours and not look.w.ready and look.w.told_at is None and NEEDS_RETRY(look),
    "EduBotics wird gleich gestartet …": lambda look: look.w.last_since is not None,
    "EduBotics startet neu …": lambda look: 0 < look.w.ends < 3 and not look.w.loaded,
    "EduBotics hat sich unerwartet beendet.": lambda look: look.w.ends > 0,
    "EduBotics konnte nicht gestartet werden":
        lambda look: not (look.w.ours and look.w.used) and bool(look.w.refused or look.w.trouble or look.w.end and look.w.end != "died" or look.w.ends > 2),
    "EduBotics hat sich mehrmals hintereinander beendet.": lambda look: look.w.ends > 2,
    "Hilft „Erneut versuchen“ nicht, bitte den PC neu starten.": NEEDS_RETRY,
    "Der Anschluss 29200 dieser App ist belegt (von einem anderen Programm oder einem anderen Windows-Konto).": lambda look: look.w.refused == 29200,
    "Mit einem neuen Anschluss gehen die Anmeldung und lokale Entwürfe in diesem Fenster verloren.": lambda look: m.NEW_PORT in look.buttons,
    "Ein Teil von EduBotics fehlt oder ist beschädigt.": _hopeless,
    "Bitte EduBotics neu installieren oder die IT ansprechen.": _hopeless,
    "Windows hat ein Programm von EduBotics nicht gestartet.": lambda look: look.w.end == "blocked",
    "Vielleicht blockiert es eine Schutzsoftware.": lambda look: look.w.end == "blocked",
    "Bitte die IT ansprechen.": lambda look: look.w.end == "blocked",
    "Ein Satz.": lambda look: look.w.end == "Ein Satz.",                 # the station's own last line, word for word
    # ── one that does not answer, or is made to end ──
    "EduBotics antwortet nicht": lambda look: look.w.hangs(look.now),
    "„Erneut versuchen“ beendet EduBotics und startet es neu.": lambda look: look.w.ours and _told(look),
    "Ein Teil von EduBotics lässt sich nicht beenden.": lambda look: look.w.hangs(look.now) and look.w.killed_at is not None,
    "Bitte den PC neu starten.": lambda look: look.w.hangs(look.now) and look.w.killed_at is not None,
    "EduBotics wird neu gestartet …": lambda look: look.w.ours and look.w.wanted_anew,
    "Die letzte Sitzung wird noch beendet, eine laufende Aufnahme wird vorher noch gespeichert, wenn das noch geht.":
        lambda look: look.w.saves() and look.w.ends_since() is not None,
    "Eine laufende Aufnahme wird vorher noch gespeichert, wenn das noch geht.": lambda look: look.w.saves(),
    "Das kann bis zu drei Minuten dauern.":
        lambda look: (since := look.w.guard_since if look.of_the_page else look.w.ends_since()) is not None and look.now - since <= MINUTES_S,
    # ── the page ──
    "Das Fenster von EduBotics wird neu geöffnet …": lambda look: look.w.ours and look.w.ready and not look.w.loaded and not look.w.trouble,
    "Die Seite von EduBotics lässt sich nicht zeigen": lambda look: not look.w.loaded and bool(look.w.trouble or look.w.broke >= m.WINDOWS_MAX),
    "Bitte noch einmal versuchen.": lambda look: look.of_the_page or NEEDS_RETRY(look),
    # ── the X ──
    "EduBotics beenden?": lambda look: look.w.x,
    "Eine hier gestartete Roboter-Umgebung wird beim Schließen beendet, eine laufende Aufnahme wird vorher noch gespeichert, wenn das noch geht.":
        lambda look: look.w.ours and look.w.used,
    "Den Roboterarm hält danach niemand mehr.": lambda look: look.w.ours and look.w.used,
    "Fass ihn erst an, wenn EduBotics beendet ist: Halte ihn dann fest oder lege ihn ab, keine Hand darunter.": lambda look: look.moves,
    "EduBotics wird beendet": lambda look: look.w.ours and (look.w.closes or look.of_the_page),
    "Danach schließt sich dieses Fenster von selbst.": lambda look: look.w.closes or look.of_the_page,
    # ── the browser ──
    "EduBotics braucht die „Microsoft Edge WebView2 Runtime“.": _trouble("webview2 missing"),
    "Sie fehlt auf diesem PC oder ist gesperrt.": _trouble("webview2 missing"),
    "Bitte im Browser nach „WebView2 Runtime herunterladen“ suchen, auf der Seite von Microsoft den „Evergreen Bootstrapper“ herunterladen und öffnen "
    "und danach hier auf „Erneut versuchen“ klicken.": _trouble("webview2 missing"),
    "Wer auf diesem PC nichts installieren darf, bittet die IT darum.": _trouble("webview2 missing"),
    "Die „Microsoft Edge WebView2 Runtime“ auf diesem PC ist zu alt.": _trouble("webview2 too old"),
    "Bitte die IT bitten, sie zu aktualisieren.": _trouble("webview2 too old"),
    "Die „Microsoft Edge WebView2 Runtime“ auf diesem PC antwortet nicht.": _trouble("webview2 silent"),
    "Der Ordner für die Daten des Fensters lässt sich nicht benutzen.": _trouble("webview2 folder"),
    "Bitte prüfen, ob auf diesem PC noch Speicherplatz frei ist.": _trouble("webview2 folder"),
    "Hilft „Erneut versuchen“ nicht, bitte die IT ansprechen.": _trouble("webview2 folder"),
    "EduBotics kann das Fenster auf diesem PC nicht sicher öffnen.": _trouble("unlocked"),
    # ── the robot, below every panel ──
    "Der Roboter kann sich noch bewegen: Fass ihn nicht an.": lambda look: look.moves,
    "Steht der Arm unter Strom, kann er jederzeit weich werden: keine Hand darunter.": lambda look: look.w.may_fall(look.now),
    "Hast du ihn hier gestartet, hältst du ihn an, indem du dieses Fenster schließt.":
        lambda look: look.w.ours and look.w.used and look.w.told_at is None,
    "Steht der Roboterarm unter Strom, kann er jederzeit weich werden: Halte ihn fest oder lege ihn ab, keine Hand darunter.":
        lambda look: look.w.may_fall(look.now) and not look.moves,
    # ── what only the page says ──
    "Achtung: Der Arm kann weich werden": lambda look: look.w.may_fall(look.now),
    "Steht er unter Strom, können sich seine Motoren jederzeit abschalten, dann fällt er.": lambda look: look.w.may_fall(look.now),
    "Der Roboterarm steht vielleicht noch unter Strom.": lambda look: look.w.may_fall(look.now),
    "Seine Motoren können sich jederzeit abschalten, dann fällt er.": lambda look: look.w.may_fall(look.now),
    "Halte ihn fest oder lege ihn vorher ab, keine Hand darunter.": lambda look: look.w.may_fall(look.now) and not look.moves,
    "EduBotics konnte nicht beendet werden": lambda look: look.w.ours and look.w.guard in ("refused", "unanswered"),
    "Die Roboter-Umgebung ließ sich nicht beenden.": lambda look: look.w.guard == "refused",
    "EduBotics antwortet nicht mehr.": lambda look: look.w.guard == "silent",
    "EduBotics antwortet gerade nicht.": lambda look: look.w.guard == "unanswered",
    "Bitte kurz warten und noch einmal versuchen.": lambda look: look.w.guard == "unanswered",
    # „Stoppen“'s own question, whose verdict is the robot's (``stopNeedsTowerWarning``)
    "Achtung: Beim Stoppen wird der Arm weich": _the_tower, "Beim Stoppen wird der Arm weich.": _the_tower,
    "Aus dieser Lage würde er nach hinten zum Kameraturm fallen.": _the_tower,
    "Fahre ihn zuerst auf der Startseite mit „Grundstellung erneut anfahren“ in die Grundstellung oder halte ihn beim Stoppen fest.": _the_tower,
    "Trotzdem stoppen": _the_tower,
    # ── the buttons: one that is there does something anybody can see (the walk presses each of them) ──
    "Erneut versuchen": lambda look: True,
    "Mit neuem Anschluss starten": lambda look: look.w.refused is not None and any("new_port" in str(each) for each in look.does(m.NEW_PORT)),
    "Abbrechen": lambda look: look.w.x and not look.does(m.STAY),
    "Seite neu laden": lambda look: not look.w.loaded or any(each[0] is m.NEW_SESSION for each in look.does(m.RELOAD)),       # else one comes anyway
    "Trotzdem schließen": lambda look: look.of_the_page or look.w.told_at is not None or look.w.killed_at is not None or any(
        each[0] is m.END or each[:2] == (m.TELL, "shutdown") for each in look.does(m.CLOSE)),
}
WARNS = "keine Hand darunter"

# What Windows shows for us, outside of the machine: its boxes and its logoff screen. When it is true, and the test that shows it then.
BOXES = {
    "RUNS_HERE_DE": ("the name of this Windows session is taken, the lock is not ours, and no window answered for ``ELSEWHERE_S``", "test_a_second_start"),
    "RUNS_ELSEWHERE_DE": ("the name of this Windows session was free, and the lock is not ours", "test_a_second_host_of_the_account_says_so_and_goes"),
    "STILL_RUNS_DE": ("an earlier start's station lives, and without the lock nobody knows whose it is", "test_without_the_lock_a_station_that_runs_is_nobody_s_to_end"),
    "NO_WINDOW_DE": ("Windows gives no window", "test_a_pc_without_a_window_says_one_sentence_in_a_box"),
    "LINK_BLOCKED_DE": ("Windows opened nothing for it", "test_a_link_never_holds_the_window_and_a_failure_is_said"),
    "LOGOFF_DE": ("a station of ours is told to end; what it saves nobody knows", "test_a_logoff_is_let_through_and_waited_for_and_a_setup_program_is_not"),
    "SAC_BLOCKS_PILOT_DE": ("nobody signed this build, and Windows says that Smart App Control is on or may switch itself on",
                            "test_an_unsigned_app_starts_nothing_where_smart_app_control_would_stop_it"),
}
# What the window never says: the self-test's words, and the launcher's (C7-01). ``test_selftest.py`` and ``test_launcher.py`` hold them.
SELFTEST = {"IN_ORDER_DE", "WORKS_DE", "NOT_STARTED_DE", "APP_RUNS_DE", "NO_DESKTOP_DE", "PROGRAMS_SILENT_DE", "INSTALL_DAMAGED_DE", "POLICY_BLOCK_DE",
            "VANISHED_DE", "APP_GONE_DE", "CHECK_BEGINS_DE"}


def what_is_not_true(look: Look, screen: m.Screen) -> list:
    """Everything that is wrong with what a student reads at this moment."""
    says = on_the_screen(look.w, screen)
    wrong = [f"„{each}“ " + ("has no row" if each not in SENTENCES else "is not true") for each in says
             if each not in SENTENCES or not SENTENCES[each](look)]
    first_look = look.w.looks_since is not None and look.now - look.w.looks_since < QUIET_S and not look.w.x
    if not look.of_the_page and look.w.may_fall(look.now) and not first_look and not any(WARNS in each for each in says):
        wrong.append("nothing is said of an arm that may fall")
    return wrong
