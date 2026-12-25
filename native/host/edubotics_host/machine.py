# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the window does next (spec C, C4-12; Appendix 4 B1.3, B1.4). A table of states and events without a process, a window
or a clock in it: ``test_host_machine.py`` walks through every state it can reach. ``host.Host`` feeds it on ONE thread, so a
click, a crash and a logoff are always one after the other, and does what it answers.

Three things live beside each other, and each is known by itself:

    station   BEFORE      the account's folder and lock are looked for; nothing is started yet
              LAST_ONE    the station of the last start is still ending; nothing is started beside it
              COMING      a process was started and has not said ``ready``
              PORT_TAKEN  somebody else has the account's port: the student's question
              READY       it serves
              PAUSE       it died, and the next one is started in a moment
              FAILED      there is none, and only the student's click brings one
    page      NONE        nothing was opened yet
              ASKED_FOR   the station was asked for a new session, the old page is gone
              OPEN        the window has its address; ``shown`` once it has loaded
              BROKEN      no page can be shown, and only the student's click tries again
    robot     NOTHING     nobody can have started anything of it, or its own file says that no arm is left
              RUNS        a station whose page was on the screen lives: the robot may move, and closing this window halts it
              ENDS        such a one is made to end, or the last start's still lives, or somebody else has the robot: it may move
              ALONE       nobody has it: until ``left`` an arm may be under power, and nobody holds it

``screen`` is a function of the first two, ``robot`` of what became of the stations, and **no panel says anything of the robot
itself**: the window puts the sentence of ``robot`` under every panel there is. So nothing one of them says can outlive a change of
another. The end of a station is the end of all that was known of its page.

**What nobody has told the window counts as the dangerous side**: an arm may be under power until the robot's own file says since
when it is not, or who has the robot (``arm_left``), and what a station does with a recording is never promised. Every sentence there is has the condition
under which it is true in ``tests/tools/host_world.py``, and the walk holds the whole screen to it.

**A station is started again only after the page of the last one is closed** (``CLOSE_PAGE`` comes first): Windows may refuse
the port while a connection of its last owner is open. A port that stays refused after such an end is asked for again for
``REBIND_S`` before it is anybody's question. The page of a robot that runs on is closed and opened anew the same way,
whatever became of it, with a key of its own (``NEW_SESSION``): a dead browser process takes the session with it.

**The X asks the page first** (``ASK_PAGE``): it knows whether the arm can fall, and it ends the environment with one request.
A page that does not take the question, or says nothing for ``PAGE_ANSWER_S``, is asked about in the window's own words, and so is an
arm that may be alone. On that question another X is no answer, and its buttons stay what and where they are until it has one. Closing means ``shutdown`` and the end of the process, and the window
stays until then: who clicks the icon meanwhile finds it.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

from edubotics_station.arm_watch import LETS_GO_S

START_S = 60.0           # to ``ready``. The station waits up to 25 s for files (settings.PATIENCE_S five times); a school PC's
#                          first start, with a scanner that reads every file, is unmeasured. Past it the student is asked, never the
#                          station ended: one that is only slow still opens its page.
LOOK_S = 10.0            # for the account's folder and the school's policy: milliseconds, unless a disk hangs
REBIND_S = 15.0          # (C4-07) the next station had the port at the first try on Windows; a precaution
PAUSES_S = (0.5, 5.0)    # between an end nobody asked for and the next start; after the last one it is the student's click
STABLE_S = 60.0          # of serving begins that count anew
SESSION_S = 30.0         # for the answer to ``new_session``: milliseconds, unless the station hangs
PAGE_S = 60.0            # until the page has loaded; unmeasured on a school PC
WINDOWS_WITHIN_S, WINDOWS_MAX = 600.0, 3                 # so many pages that broke in ten minutes: the student's click
PAGE_ANSWER_S = 5.0      # what the X waits for the page: a script that runs answers in milliseconds
CLOSING_S = 145.0        # above the station's own last resort (STATION_PARENT_GONE_BUDGET_S and its last words)
NEVER_USED_S = 15.0      # the same for a station whose page nobody has seen: nothing of a robot can run there
LEFT_S = LETS_GO_S       # so long the board holds an arm nobody speaks for any more, as long as nobody says more
KILLED_S = 10.0          # a killed process is gone within milliseconds unless a driver holds it
LAST_ONE_S = CLOSING_S + 2 * KILLED_S                    # what an earlier window may take, its station's end included

BEFORE, LAST_ONE, COMING, PORT_TAKEN, READY, PAUSE, FAILED = "before", "last one", "coming", "port taken", "ready", "pause", "failed"
NONE, ASKED_FOR, OPEN, BROKEN = "none", "asked for", "open", "broken"
NOTHING, RUNS, ENDS, ALONE = "nothing", "runs", "ends", "alone"
HELD = "held"            # what the robot's own file says while somebody has the robot

# The buttons of the window's own panels.
RETRY, NEW_PORT, STAY, RELOAD, CLOSE = "retry", "new port", "stay", "reload", "close"

# What the machine asks for.
START_STATION, KILL_STATION, KILL_LAST_ONE, TELL, CLOSE_PAGE, NEW_SESSION, OPEN_PAGE, ASK_PAGE, FRONT, END = (
    "start the station", "kill the station", "kill the last one", "tell the station", "close the page",
    "ask for a new session", "open the page", "ask the page", "come to the front", "end")


class Screen(NamedTuple):
    """What the window shows: ``PAGE``, or one of its own panels (``texts_de.PANELS_DE``) with its buttons, and below it what is so of
    the robot (``texts_de.ROBOT_DE``)."""

    name: str
    detail: str = ""
    buttons: tuple = ()
    robot: str = NOTHING

    def is_the_panel_of(self, other: "Screen") -> bool:
        """Only the line about the robot is another one, or the detail: whoever reads and presses is where they were."""
        return (self.name, self.buttons) == (other.name, other.buttons)


PAGE = "page"
SILENT = Screen("station silent", "", (RETRY,))
SAID_NOTHING = Screen("")


class Machine:
    """``step`` takes one event, a method of this class, and answers the actions it asks for, in their order."""

    def __init__(self) -> None:
        self.station, self.page = BEFORE, NONE
        self.port: Optional[int] = None
        self.alive = False                       # a station of ours lives, as far as anybody told
        self.used = False                        # its page was on the screen: only a student who sees it starts the robot's environment
        self.left: Optional[float] = None        # until when an arm that nobody has may be under power
        self.held = False                        # somebody has the robot, and not through this window
        self.deadline: Optional[float] = None    # the station's
        self.page_deadline: Optional[float] = None
        self.late = False                        # ``START_S`` went by
        self.again = False                       # this one is told to end, and the student wants the next one
        self.killed = self.stuck = False         # it was killed, and was still there ``KILLED_S`` later
        self.crashes = 0
        self.refused_since: Optional[float] = None       # the port, after an end nobody asked for
        self.patient = False                     # a refused port is no question yet
        self.why = SAID_NOTHING                  # of FAILED
        self.trouble = SAID_NOTHING              # of BROKEN
        self.shown = False
        self.anew = False                        # this station had a page before
        self.broke: tuple = ()                   # when the last pages broke
        self.asking: Optional[float] = None      # until when the page may take the X
        self.question: tuple = ()                # the window's own is on the screen: its buttons
        self.closing = self.over = False
        self._now = 0.0
        self._actions: list = []

    def step(self, now: float, event, *details) -> list:
        self._now, self._actions = now, []
        if self.left is not None and now >= self.left:
            self.left = None
        if not self.over and (not self.closing or event.__name__ in ("ended", "not_started", "session_ends", "tick", "x", "arm_left")):
            event(*details)                      # nothing else matters to a window that closes
            self.used |= self.alive and self._panel.name == PAGE
        return self._actions

    @property
    def robot(self) -> str:
        if self.used and self.alive:
            return ENDS if self.again or self.closing else RUNS
        if self.station is LAST_ONE or self.held:
            return ENDS
        return NOTHING if self.left is None else ALONE

    @property
    def screen(self) -> Screen:
        panel = self._panel
        first_look = self.station is BEFORE and not self.late and not self.question     # nobody is frightened for the blink it takes
        return panel if panel.name == PAGE or first_look else panel._replace(robot=self.robot)                # a page has the station's own word

    @property
    def _panel(self) -> Screen:
        saves = self.used and not self.killed    # a killed one saves nothing any more
        if self.closing:
            return Screen("closing" if saves else "closing soon")
        if self.question:
            # Without a station a student has used there is only the arm to ask about, and a page that comes meanwhile stays under it.
            return Screen("close question" if self.used and self.alive else "arm question", "", self.question)
        if self.stuck:
            return Screen("stuck", "", (RETRY,))
        if self.again:
            return Screen("ending" if saves else "starting")
        if self.page is BROKEN:
            return self.trouble                  # without a page no state of the station is worth a sentence
        if self.shown:
            return Screen(PAGE)
        if self.late:
            return Screen("late", "", (RETRY,)) if self.station is COMING else Screen("still looking")
        if self.station in (BEFORE, COMING, PAUSE, READY):
            return Screen("reopening" if self.anew else "crashed" if self.crashes else "starting")
        if self.station is PORT_TAKEN:
            return Screen("port taken", str(self.port), (RETRY, NEW_PORT))
        if self.station is FAILED:
            return self.why
        return Screen("starting" if self.killed else "last one")

    # ── the start ──────────────────────────────────────────────────────────
    def looks(self) -> None:
        """The window is there, and somebody reads the disk and the school's policy. Either can hang."""
        self.deadline, self.left = self._now + LOOK_S, self._now + LEFT_S

    def arm_left(self, says) -> None:
        """What the robot's own file says: for how many seconds yet an arm that nobody has may be under power, or ``HELD``. ``None``: it cannot
        be read, and what was so may still be so."""
        if says is not None:
            self.held = says == HELD
            self.left = None if self.held or not says else self._now + says

    def boot(self, last_one: bool) -> None:
        """``last_one``: the station of an earlier start still runs. It may be saving a recording, so it is waited for."""
        self.late = False
        if last_one:
            self.station, self.deadline = LAST_ONE, self._now + LAST_ONE_S
        elif self.question and self.robot is NOTHING:            # the X came before anybody could say so
            self._end()
        else:
            self._start()

    def last_one_gone(self) -> None:
        if self.station is LAST_ONE:
            self.patient, self.left = True, self._now + LEFT_S           # its port may still be closing
            self._start()

    def port_is(self, port: int) -> None:
        if self.station is COMING:
            self.port = port

    def ready(self) -> None:
        if self.station is COMING and self.port is not None and not self.again:                # its last word else
            self.station, self.late = READY, False
            self.deadline = self._now + STABLE_S if self.crashes else None               # only a count waits for it
            if self.page is not BROKEN:
                self._open()

    def bind_failed(self, port: int) -> None:
        if self.station is not COMING or self.again:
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
        if self.used:
            self.left = self._now + LEFT_S
        self.alive = self.used = self.anew = self.late = False
        if self.closing:
            self._end()
            return
        self.page_answered(False)                # whoever was asked is gone; the student's X is not
        self._close_page()                       # and all that was said of it: the next one is tried anew
        self.port, self.patient, self.refused_since, self.broke = None, True, None, ()
        if self.again:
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
            self.shown = self.anew = True
            self.page_deadline = None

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
        """Windows shows no page at all: ``why`` names the panel. In the middle of a lesson that is another one: nothing „could not be
        started“ then."""
        self.page_answered(False)
        self._no_page(Screen("page keeps breaking" if self.used else why, "", (RETRY,)))

    def session_ready(self) -> None:
        """However late it comes: it was slow, and does not hang."""
        if self.station is READY and (self.page is ASKED_FOR or self.trouble == SILENT):
            self._open()

    # ── what the student does ──────────────────────────────────────────────
    def x(self) -> None:
        self._do(FRONT)                          # a window that is minimised asks nobody
        if self.closing or self.question or self.asking is not None:
            return                               # it is no answer to the question that is there
        if self.station is READY and self.page is OPEN and self.shown:
            self.asking = self._now + PAGE_ANSWER_S
            self._do(ASK_PAGE)
        elif self.robot is not NOTHING:
            self.question = (STAY, CLOSE)
        else:
            self._close()

    def page_answered(self, taken: bool) -> None:
        if self.asking is not None:
            self.asking, self.question = None, () if taken else (STAY, RELOAD, CLOSE)

    def pressed(self, button: str) -> None:
        """A button of the panel that is on the screen now; one of an older panel is none."""
        if button not in self.screen.buttons:
            return
        if button == CLOSE:
            self._close()
        elif button == STAY:
            self.question = ()
        elif button == RELOAD:                   # one that has gone meanwhile comes by itself, or its panel says why not
            self.question = ()
            if self.page is OPEN:
                self._reopen()
        elif self.stuck:
            self._kill()
        elif self.page is BROKEN and self.trouble != SILENT:     # it is about the page, whatever the station does meanwhile
            self.page, self.trouble, self.broke = NONE, SAID_NOTHING, ()          # and what is so of the station can be read now
            if self.station is READY:
                self._reopen()
        elif self.station is PORT_TAKEN:
            self.station, self.port = COMING, None
            self.deadline, self.patient = self._now + START_S, False
            self._do(TELL, "rebind", {"new_port": button == NEW_PORT})
        elif self.station is FAILED:
            self.crashes = 0
            self._start()
        else:                                    # it is late or silent, and the student has waited long enough for this one
            self.page, self.trouble, self.crashes, self.again = NONE, SAID_NOTHING, 0, True
            if self.used:                        # it may be saving a recording: as at the X
                self.deadline = self._now + CLOSING_S
                self._do(TELL, "shutdown", {"reason": "window_closed"})
            else:
                self._kill()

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
            if self.killed:                      # and still there: a driver holds it. Nobody waits for that
                self._end()
            else:
                self._kill()
        elif self.station is LAST_ONE:
            if self.killed:
                self.last_one_gone()
            else:
                self.killed, self.deadline = True, self._now + KILLED_S
                self._do(KILL_LAST_ONE)
        elif self.again:
            if self.killed:
                self.stuck = True
            else:
                self._kill()
        elif self.station in (BEFORE, COMING):
            self.late = True
        elif self.station is READY:
            self.crashes = 0
        elif self.station is PAUSE:
            self._start()

    # ── how ────────────────────────────────────────────────────────────────
    def _do(self, action: str, *details) -> None:
        self._actions.append((action, *details))

    def _start(self) -> None:
        self.station, self.deadline, self.why = COMING, self._now + START_S, SAID_NOTHING
        self.alive = True
        self.again = self.killed = self.stuck = False
        self._do(START_STATION)

    def _kill(self) -> None:
        self.killed, self.stuck, self.deadline = True, False, self._now + KILLED_S
        self._do(KILL_STATION)

    def _fail(self, why: Screen) -> None:
        self.station, self.deadline, self.why = FAILED, None, why
        self.again = self.killed = self.stuck = self.late = False

    def _open(self) -> None:
        self.page, self.trouble, self.shown, self.page_deadline = OPEN, SAID_NOTHING, False, self._now + PAGE_S
        self._do(OPEN_PAGE, self.port)

    def _close_page(self) -> None:
        if self.page is not NONE:
            self._do(CLOSE_PAGE)
        self.page, self.trouble, self.shown, self.page_deadline = NONE, SAID_NOTHING, False, None

    def _reopen(self) -> None:
        self._close_page()
        self.page, self.page_deadline = ASKED_FOR, self._now + SESSION_S
        self._do(NEW_SESSION)

    def _no_page(self, why: Screen) -> None:
        self._close_page()
        self.page, self.trouble = BROKEN, why

    def _close(self) -> None:
        self.question, self.asking = (), None
        if not self.alive:
            self._end()
            return
        self.closing = True
        self.page_deadline = self.refused_since = None                   # nobody opens a page or asks for a port any more
        self.crashes, self.patient, self.broke = 0, False, ()
        if self.stuck:
            self.deadline = self._now + KILLED_S
        elif not self.again:                     # else it was told already, and its time runs
            self.deadline = self._now + (CLOSING_S if self.used else NEVER_USED_S)
            self._do(TELL, "shutdown", {"reason": "window_closed"})

    def _end(self) -> None:
        self.over = True
        self._do(END)
