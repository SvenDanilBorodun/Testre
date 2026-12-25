# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the window does next (spec C, C4-12; Appendix 4 B1.3, B1.4). A table of states and events without a process, a window
or a clock in it: ``test_host_machine.py`` walks through every state it can reach. ``host.Host`` feeds it on ONE thread, so a
click, a crash and a logoff are always one after the other, and does what it answers.

Two things live beside each other, the station and the page:

    station   LAST_ONE    the station of the last start is still ending; nothing is started beside it
              COMING      a process was started and has not said ``ready``
              PORT_TAKEN  somebody else has the account's port: the student's question
              READY       it serves
              PAUSE       it died, and the next one is started in a moment
              FAILED      there is none, and only the student's click brings one
    page      NONE        nothing was opened yet
              ASKED_FOR   the station was asked for a new session, the old page is gone
              OPEN        the window has its address; ``shown`` once it has loaded
              BROKEN      no page can be shown, and only the student's click tries again

``screen`` is a function of both: what the student sees is never remembered, so no way through the table can leave a sentence
standing that is not true any more.

**A station is started again only after the page of the last one is closed** (``CLOSE_PAGE`` comes first): Windows may refuse
the port while a connection of its last owner is open. A port that stays refused after such an end is asked for again for
``REBIND_S`` before it is anybody's question. The page of a robot that runs on is closed and opened anew the same way,
whatever became of it, with a key of its own (``NEW_SESSION``): a dead browser process takes the session with it.

**The X asks the page first** (``ASK_PAGE``): it knows whether the arm can fall, and it ends the environment with one request.
A page that does not take the question, or says nothing for ``PAGE_ANSWER_S``, is asked about in the window's own words. On
that question another X is no answer. Closing means ``shutdown`` and the end of the process, and the window stays until then:
who clicks the icon meanwhile finds it.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

START_S = 60.0           # to ``ready``. The station waits up to 25 s for files (settings.PATIENCE_S five times); a school PC's
#                          first start, with a scanner that reads every file, is unmeasured. Past it the student is asked, never the
#                          station ended: one that is only slow still opens its page.
REBIND_S = 15.0          # (C4-07) the next station had the port at the first try on Windows; a precaution
PAUSES_S = (0.5, 5.0)    # between an end nobody asked for and the next start; after the last one it is the student's click
STABLE_S = 60.0          # of serving begins that count anew
SESSION_S = 30.0         # for the answer to ``new_session``: milliseconds, unless the station hangs
PAGE_S = 60.0            # until the page has loaded; unmeasured on a school PC
WINDOWS_WITHIN_S, WINDOWS_MAX = 600.0, 3                 # so many pages that broke in ten minutes: the student's click
PAGE_ANSWER_S = 5.0      # what the X waits for the page: a script that runs answers in milliseconds
CLOSING_S = 145.0        # above the station's own last resort (STATION_PARENT_GONE_BUDGET_S and its last words)
NEVER_USED_S = 15.0      # the same for a station whose page nobody has seen: nothing of a robot can run there
KILLED_S = 10.0          # a killed process is gone within milliseconds unless a driver holds it
LAST_ONE_S = CLOSING_S + 2 * KILLED_S                    # what an earlier window may take, its station's end included

LAST_ONE, COMING, PORT_TAKEN, READY, PAUSE, FAILED = "last one", "coming", "port taken", "ready", "pause", "failed"
NONE, ASKED_FOR, OPEN, BROKEN = "none", "asked for", "open", "broken"

# The buttons of the window's own panels.
RETRY, NEW_PORT, STAY, RELOAD, CLOSE = "retry", "new port", "stay", "reload", "close"

# What the machine asks for.
START_STATION, KILL_STATION, KILL_LAST_ONE, TELL, CLOSE_PAGE, NEW_SESSION, OPEN_PAGE, ASK_PAGE, FRONT, END = (
    "start the station", "kill the station", "kill the last one", "tell the station", "close the page",
    "ask for a new session", "open the page", "ask the page", "come to the front", "end")


class Screen(NamedTuple):
    """What the window shows: ``PAGE``, or one of its own panels (``texts_de.PANELS``) with its buttons."""

    name: str
    detail: str = ""
    buttons: tuple = ()


PAGE = "page"
SILENT = Screen("station silent", "", (RETRY,))


class Machine:
    """``step`` takes one event, a method of this class, and answers the actions it asks for, in their order."""

    def __init__(self) -> None:
        self.station, self.page = COMING, NONE
        self.port: Optional[int] = None
        self.alive = False                       # a station of ours lives, as far as anybody told
        self.used = False                        # its page was shown: only a student on a page starts the robot's environment
        self.deadline: Optional[float] = None    # the station's
        self.page_deadline: Optional[float] = None
        self.late = False                        # ``START_S`` went by
        self.again = False                       # this one is killed, on the student's word or because it does not end
        self.stuck = False                       # and was still there ``KILLED_S`` later
        self.crashes = 0
        self.refused_since: Optional[float] = None       # the port, after an end nobody asked for
        self.patient = False                     # a refused port is no question yet
        self.why = Screen("")                    # of FAILED
        self.trouble = Screen("")                # of BROKEN
        self.shown = False
        self.anew = False                        # the page alone comes back; the robot was never gone
        self.broke: tuple = ()                   # when the last pages broke
        self.asking: Optional[float] = None      # until when the page may take the X
        self.question = False                    # the window's own is on the screen
        self.closing = self.over = False
        self._now = 0.0
        self._actions: list = []

    def step(self, now: float, event, *details) -> list:
        self._now, self._actions = now, []
        if not self.over and (not self.closing or event.__name__ in ("ended", "not_started", "session_ends", "tick", "x")):
            event(*details)                      # nothing else matters to a window that closes
        return self._actions

    @property
    def screen(self) -> Screen:
        if self.closing:
            return Screen("closing" if self.used else "closing soon")
        if self.question:
            return Screen("close question", "", (STAY, RELOAD, CLOSE) if self.page is OPEN else (STAY, CLOSE))
        if self.stuck:
            return Screen("stuck", "", (RETRY,))
        if self.again:
            return Screen("starting")
        if self.page is BROKEN:
            return self.trouble                  # without a page no state of the station is worth a sentence
        if self.shown:
            return Screen(PAGE)
        if self.station is COMING and self.late:
            return Screen("late", "", (RETRY,))
        if self.station in (COMING, PAUSE, READY):
            return Screen("reopening" if self.anew else "crashed" if self.crashes else "starting")
        if self.station is PORT_TAKEN:
            return Screen("port taken", str(self.port), (RETRY, NEW_PORT))
        return self.why if self.station is FAILED else Screen("last one")

    # ── the start ──────────────────────────────────────────────────────────
    def boot(self, last_one: bool) -> None:
        """``last_one``: the station of an earlier start still runs. It may be saving a recording, so it is waited for."""
        if last_one:
            self.station, self.deadline = LAST_ONE, self._now + LAST_ONE_S
        else:
            self._start()

    def last_one_gone(self) -> None:
        if self.station is LAST_ONE:
            self.patient = True                  # its port may still be closing
            self._start()

    def port_is(self, port: int) -> None:
        if self.station is COMING:
            self.port = port

    def ready(self) -> None:
        if self.station is COMING and self.port is not None and not (self.again or self.stuck):      # its last word else
            self.station, self.late, self.refused_since = READY, False, None
            self.deadline = self._now + STABLE_S
            if self.page is not BROKEN:
                self._open()

    def bind_failed(self, port: int) -> None:
        if self.station is not COMING or self.again or self.stuck:
            return
        if self.patient:
            if self.refused_since is None:
                self.refused_since = self._now
            if self._now - self.refused_since < REBIND_S:
                self._do(TELL, "rebind", {"new_port": False})
                return
        self.station, self.port, self.deadline, self.late = PORT_TAKEN, port, None, False

    def ended(self, code: int, sentence: str) -> None:
        """The station's process is gone. ``sentence``: its last line, where the code says that it is for the user."""
        self.alive = False
        if self.closing:
            self._end()
            return
        self.question, self.asking = False, None
        if self.page is not BROKEN:
            self._close_page()
        self.port, self.patient = None, True
        if self.again or self.stuck:
            self._start()
        elif code == 4 and sentence:
            self._fail(Screen("sentence", sentence, (RETRY,)))
        elif code in (2, 3):
            self._fail(Screen("cannot start", "", (RETRY,)))
        elif self.crashes < len(PAUSES_S):
            self.station, self.deadline = PAUSE, self._now + PAUSES_S[self.crashes]
            self.crashes += 1
        else:
            self._fail(Screen("keeps ending", "", (RETRY,)))

    def not_started(self) -> None:
        """Windows started no process."""
        self.alive = False
        if self.closing:
            self._end()
        else:
            self._fail(Screen("blocked", "", (RETRY,)))

    # ── the page ───────────────────────────────────────────────────────────
    def loaded(self) -> None:
        if self.page is OPEN:
            self.shown, self.used, self.page_deadline = True, True, None

    def page_broke(self) -> None:
        """It did not load, its process died, or the whole browser did: every connection of it is gone."""
        if self.page is OPEN:
            self.page_answered(False)            # whoever was asked is gone
            self.broke = (*(at for at in self.broke if self._now - at < WINDOWS_WITHIN_S), self._now)
            if len(self.broke) < WINDOWS_MAX:
                self._reopen()
            else:
                self._no_page(Screen("page keeps breaking", "", (RETRY,)))

    def no_browser(self, why: str) -> None:
        """Windows shows no page at all: ``why`` names the panel. In the middle of a lesson that is another sentence: nothing „could not be
        started“ then, and the robot goes on."""
        self.question, self.asking = False, None
        self._no_page(Screen("page keeps breaking" if self.used else why, "", (RETRY,)))

    def session_ready(self) -> None:
        if self.page is ASKED_FOR and self.station is READY:
            self._open()

    # ── what the student does ──────────────────────────────────────────────
    def x(self) -> None:
        self._do(FRONT)                          # a window that is minimised asks nobody
        if self.closing or self.question or self.asking is not None:
            return                               # it is no answer to the question that is there
        if self.station is READY and self.page is OPEN and self.shown:
            self.asking = self._now + PAGE_ANSWER_S
            self._do(ASK_PAGE)
        elif self.used and self.alive:
            self.question = True
        else:
            self._close()

    def page_answered(self, taken: bool) -> None:
        if self.asking is not None:
            self.asking, self.question = None, not taken

    def pressed(self, button: str) -> None:
        """A button of the panel that is on the screen now; one of an older panel is none."""
        if button not in self.screen.buttons:
            return
        if button == CLOSE:
            self._close()
        elif button == STAY:
            self.question = False
        elif button == RELOAD:
            self.question = False
            self._reopen()
        elif button == NEW_PORT or self.station is PORT_TAKEN:
            self.station, self.port = COMING, None
            self.deadline, self.patient = self._now + START_S, False
            self._do(TELL, "rebind", {"new_port": button == NEW_PORT})
        else:
            silent = self.stuck or self.page is BROKEN and self.trouble == SILENT
            self.page, self.broke, self.crashes = NONE, (), 0
            if self.station is FAILED:
                self._start()
            elif self.station is READY and not silent:
                self._reopen()
            elif self.late or silent:            # the student has waited long enough for this one
                self.again, self.stuck, self.deadline = True, False, self._now + KILLED_S
                self._do(KILL_STATION)

    def told_to_close(self) -> None:
        """The station has ended the environment on the page's word."""
        if self.alive:
            self._close()

    def session_ends(self) -> None:
        """Windows logs off, and gives seconds. ``END`` waits for the station's process, bounded (``host.LOGOFF_S``)."""
        if self.alive:
            self._do(TELL, "shutdown", {"reason": "session_end"})
        self._end()

    def tick(self) -> None:
        if self.asking is not None and self._now >= self.asking:
            self.page_answered(False)
        if self.page_deadline is not None and self._now >= self.page_deadline:
            self.page_deadline = None
            if self.page is ASKED_FOR:
                self._no_page(SILENT)
            else:
                self.page_broke()
        if self.deadline is None or self._now < self.deadline:
            return
        self.deadline = None
        if self.closing:
            if self.again:                       # killed, and still there: a driver holds it. Nobody waits for that
                self._end()
            else:
                self.again, self.deadline = True, self._now + KILLED_S
                self._do(KILL_STATION)
        elif self.station is LAST_ONE:
            if self.again:
                self.last_one_gone()
            else:
                self.again, self.deadline = True, self._now + KILLED_S
                self._do(KILL_LAST_ONE)
        elif self.again:
            self.again, self.stuck = False, True
        elif self.station is COMING:
            self.late = True
        elif self.station is READY:
            self.crashes = 0
        elif self.station is PAUSE:
            self._start()

    # ── how ────────────────────────────────────────────────────────────────
    def _do(self, action: str, *details) -> None:
        self._actions.append((action, *details))

    def _start(self) -> None:
        self.station, self.deadline = COMING, self._now + START_S
        self.alive, self.used, self.refused_since = True, False, None
        self.again = self.stuck = self.late = self.anew = False
        self._do(START_STATION)

    def _fail(self, why: Screen) -> None:
        self.station, self.deadline, self.again, self.stuck = FAILED, None, False, False
        self.why = why

    def _open(self) -> None:
        self.page, self.shown, self.page_deadline = OPEN, False, self._now + PAGE_S
        self._do(OPEN_PAGE, self.port)

    def _close_page(self) -> None:
        if self.page is not NONE:
            self._do(CLOSE_PAGE)
        self.page, self.shown, self.page_deadline = NONE, False, None

    def _reopen(self) -> None:
        self._close_page()
        self.page, self.page_deadline, self.anew = ASKED_FOR, self._now + SESSION_S, True
        self._do(NEW_SESSION)

    def _no_page(self, why: Screen) -> None:
        self._close_page()
        self.page, self.trouble = BROKEN, why

    def _close(self) -> None:
        self.question, self.asking = False, None
        if not self.alive:
            self._end()
            return
        self.closing, self.again = True, False
        self.deadline = self._now + (CLOSING_S if self.used else NEVER_USED_S)
        self._do(TELL, "shutdown", {"reason": "window_closed"})

    def _end(self) -> None:
        self.over = True
        self._do(END)
