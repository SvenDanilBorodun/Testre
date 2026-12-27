# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the machine asks for, done (spec C, C4-12). The standard library only.

``Host`` feeds ``machine.Machine`` on ONE thread, the window's: whatever happens elsewhere, in the station's process, on its
channel, on a disk that takes its time, comes there through ``Window.soon``. Nothing that can take long runs on that thread,
but for the one wait of a logoff (``LOGOFF_S``), which Windows counts itself.

``Window`` is the contract with the window (``app_window.py``'s is the real one, ``tests/tools/fake_window.py`` a stand-in, and
``test_host_window.py`` holds both to it):

    soon(task)                  from any thread: ``task()`` on the window's, in the order of the calls
    show(screen)                a ``machine.Screen``: the page, or one of the window's own panels
    prepare()                   begin what takes long before the first page can be shown
    open_page(url, origin)      a new control goes to ``url``; it can go nowhere but to ``origin`` from then on
    close_page()                and every connection of it is gone when this returns
    ask(script, answer)         ``answer(value)`` once with what the page's script came to, ``None`` where there is no page
    front()                     also out of the taskbar
    box(text)                   a box of Windows, for what has no panel; from any thread, and it waits for the click
    end()                       the message loop returns

and it tells its ``listener``, this class: ``x``, ``pressed(button)``, ``loaded``, ``page_broke``, ``no_browser(why)``,
``link(url)``, ``session_ends``, ``tick`` (a few times a second), and asks it ``closing``.
"""

from __future__ import annotations

import collections
import json
from pathlib import Path
import queue
from subprocess import TimeoutExpired
import threading
import time

from edubotics_host import external_links, machine as m, session, texts_de
from edubotics_proc import channel, identity, spawn
from edubotics_proc.awake_clock import AwakeClock

AGAIN_S = 10.0           # so long an answer of the robot's file counts, while no page is on the screen
DEAF_S = 1.0             # Windows takes two clicks for a double one within 0.9 s at the most
WORD_S = 2.0             # for the robot's file at the start: milliseconds, unless a disk hangs
LOGOFF_S = 5.0           # what Windows gives a program that says why it waits; the station takes 4 of it (SESSION_END_BUDGET_S)
ELSEWHERE_S = 5.0        # how long another host of the account may be about to end before it is one that lives
LOCK_POLL_S = 0.2
LAST_LINES = 40          # of a station that ended unasked, for the log
READ_ON_S = 2.0          # for what a dead process had still written
CLOSE_REQUESTED = """(() => { const asked = new CustomEvent('edubotics:close-requested', { cancelable: true });
window.dispatchEvent(asked); return asked.defaultPrevented; })()"""                                    # StationCloseGuard.jsx


class Station:
    """One started station, from its first moment to its last: its events and its end go to ``host``."""

    def __init__(self, host: "Host", argv, key: str) -> None:
        self._host = host
        self.channel, end = channel.pair()
        try:
            # No job: when the host is killed, the station has to live long enough to save a recording (Appendix 4 B1.3).
            # It goes with the page: every word between that and the arm passes here, and it empties the pipes of all its children.
            self.process = spawn.spawn_child(argv(end.number), inherit_handles=[end.number], stdin_lines=(key,), kill_on_close=False,
                                             priority=spawn.STUDENT_SEES)
        except BaseException:
            self.channel.close()
            raise
        finally:
            end.close()
        self.lines: collections.deque = collections.deque(maxlen=LAST_LINES)
        self._orders: queue.SimpleQueue = queue.SimpleQueue()
        self._readers = [threading.Thread(target=self._pump, args=(stream,), daemon=True, name="station-output")
                         for stream in (self.process.stdout, self.process.stderr)]
        self._readers.append(threading.Thread(target=self._listen, daemon=True, name="station-control"))
        for thread in (*self._readers, threading.Thread(target=self._write, daemon=True, name="station-orders"),
                       threading.Thread(target=self._watch, daemon=True, name="station-exit")):
            thread.start()

    def tell(self, event: str, **fields) -> None:
        """In the order of the calls, and nobody waits: a station that hangs reads nothing."""
        self._orders.put((event, fields))

    def _write(self) -> None:
        while (order := self._orders.get()) is not None:
            try:
                self.channel.send(order[0], **order[1])
            except OSError:
                return                           # it is gone: its exit says so

    def _pump(self, stream) -> None:
        for line in stream:
            self.lines.append(line.decode("utf-8", "replace").rstrip("\r\n"))

    def _listen(self) -> None:
        for line in self.channel.lines():
            try:
                event = json.loads(line)
                name = event["event"]
            except (ValueError, TypeError, KeyError):
                self._host.log("the station sent a line that is no event: it was skipped")
                continue
            self._host.window.soon(lambda event=event, name=name: self._host.told(self, name, event))

    def _watch(self) -> None:
        code = self.process.wait()
        self._orders.put(None)
        for reader in self._readers:             # its last words first
            reader.join(READ_ON_S)
        self._host.window.soon(lambda: self._host.station_ended(self, code))


class Host:
    """``run`` is the folder of the account's locks; ``web`` the page's files; ``argv(control)`` the station's command line;
    ``log(line)`` writes an English line, from any thread."""

    def __init__(self, window, version: str, web: Path, argv, log, clock=None) -> None:
        self.window, self.log = window, log
        self._web, self._argv = web, argv
        self._machine = m.Machine()
        self._clock = clock or AwakeClock()
        self._session = session.Session(version)
        self._station = None
        self._last_one = None                    # the station an earlier host left (``identity.Named``)
        self._lock = None                        # this account's, once it is ours
        self._who_knows = None                   # of the arm: ``Machine.arm_left`` says what it can answer
        self._asked, self._answered, self._ask_again = 0, 0, 0.0
        self._deaf_until = 0.0
        self._why_nobody_can_say = ""            # what was left of the arm; said once, and when it is another reason
        self._origin = ""
        self._logoff = self._gone = False
        self._shown = None

    # ── the start ──────────────────────────────────────────────────────────
    def start(self, where, other_is_closing: bool) -> None:
        """``where()`` answers ``(the lock, the folder of station.lock, who knows of the arm)`` or raises; it reads the disk and the
        school's policy, so it runs beside the window. ``other_is_closing``: another window of ours said that it is about to go."""
        self.window.prepare()
        if other_is_closing:
            self._step(self._machine.boot, True)
        else:
            self._step(self._machine.looks)
        threading.Thread(target=self._begin, args=(where, other_is_closing), daemon=True, name="host-start").start()

    def _begin(self, where, waits: bool) -> None:
        """This account's one host, then the end of the station an earlier one left. Beside the window."""
        try:
            lock, run, self._who_knows = where()
        except Exception as error:   # noqa: BLE001 - the station meets the same and has the sentence for it
            self.log(f"the account's folder could not be read ({type(error).__name__}): no lock is taken")
            self.window.soon(lambda: self._step(self._machine.last_one_gone if waits else self._machine.boot, *([] if waits else [False])))
            return
        clock = AwakeClock()
        end = clock.now() + ELSEWHERE_S          # for one that closes the machine has the patience (``LAST_ONE_S``)
        while True:
            try:
                ours = lock.take()
            except OSError as error:
                self.log(f"the account's lock can neither be opened nor made ({type(error).__name__}): nobody else is looked for")
                lock = None
                break
            if ours:
                break
            if not waits and clock.now() >= end:
                self.window.soon(self._runs_elsewhere)
                return
            time.sleep(LOCK_POLL_S)
        left = identity.named_in(run / "station.lock")
        if left is None and not waits:
            self._ask_for_the_arm(WORD_S)        # before the first panel says anything of it
        self.window.soon(lambda: self._have_the_lock(lock, left, waits))
        if left is not None:
            while not left.ended_within(1.0):
                pass
            self.log(f"the station of the last start (process {left.pid}) is gone")
            self.window.soon(self._last_one_gone)

    def _ask_for_the_arm(self, wait_s: float = 0.0) -> None:
        """The robot's own file says it, whoever has or had it (``KitState``). Beside the window: a disk may hang, and as long as nobody has
        answered the worst is so. Only the newest answer counts: another station may have ended since."""
        self._asked += 1
        number, done = self._asked, threading.Event()

        def heard(says) -> None:
            if number == self._asked:
                self._answered, self._ask_again = number, self._clock.now() + AGAIN_S
                self._step(self._machine.arm_left, says)

        def ask() -> None:
            says, why = None, ""
            try:
                says = self._who_knows and self._who_knows()
            except Exception as error:   # noqa: BLE001 - nobody can say, and the station meets the same
                why = type(error).__name__
            if why and why != self._why_nobody_can_say:
                self.log(f"nobody can say what was left of the arm ({why})")
            self._why_nobody_can_say = why
            self.window.soon(lambda: heard(says))
            done.set()
        threading.Thread(target=ask, daemon=True, name="host-arm").start()
        done.wait(wait_s)

    def _have_the_lock(self, lock, left, waits: bool) -> None:
        if self._gone:                           # it was told to go, and Windows shows its box meanwhile
            if lock is not None:
                lock.over()
            return
        self._lock, self._last_one = lock, left
        if lock is not None and lock.last_ended_badly:
            self.log("the last window of this account did not come to its own end")
        if left is not None:
            self.log(f"the station of the last start (process {left.pid}) still runs: it is waited for")
            if not waits:
                self._step(self._machine.boot, True)
        elif waits:                              # the other window's went with it
            self._step(self._machine.last_one_gone)
            self._ask_for_the_arm()
        else:
            self._step(self._machine.boot, False)

    def _last_one_gone(self) -> None:
        self._last_one.close()
        self._last_one = None
        self._step(self._machine.last_one_gone)
        self._ask_for_the_arm()

    def over(self) -> None:
        """The window is gone, and this was its own end."""
        if self._lock is not None:
            self._lock.over()
            self._lock = None

    def _runs_elsewhere(self) -> None:
        """In another Windows session: ``__main__`` has met one of this session."""
        self._gives_way("another host of this account runs", texts_de.RUNS_ELSEWHERE_DE)

    def _still_runs(self) -> None:
        """Without the lock nobody knows whose the station is: it may be a lesson in another session, and it is left alone."""
        self._gives_way("an earlier start still runs, and the lock is not ours", texts_de.STILL_RUNS_DE)

    def _gives_way(self, why: str, says: str) -> None:
        self._gone = True
        self.log(f"{why}: this one ends")
        self.window.box(says)
        self.window.end()

    # ── what the window tells ──────────────────────────────────────────────
    def x(self) -> None:
        self._step(self._machine.x)

    def pressed(self, button: str) -> None:
        """No click counts for a moment after another panel has come: the second one of a double click is meant for what stood there."""
        if self._clock.now() >= self._deaf_until:
            self._step(self._machine.pressed, button)

    def loaded(self) -> None:
        self.window.ask(session.LATCH, self._session.page_said)
        self._step(self._machine.loaded)

    def page_broke(self) -> None:
        self._step(self._machine.page_broke)

    def no_browser(self, why: str) -> None:
        self._step(self._machine.no_browser, why)

    def session_ends(self) -> None:
        """Windows waits for the answer to this very call."""
        self._logoff = True
        self._step(self._machine.session_ends)

    def tick(self) -> None:
        now = self._clock.now()
        machine = self._machine
        if any(at is not None and now >= at for at in (machine.deadline, machine.page_deadline, machine.asking, machine.left)):
            self._step(machine.tick)
        # An answer gets old: another account may have taken the robot since, or let go of it. A page has the station's own word.
        if self._answered == self._asked > 0 and now >= self._ask_again and machine.screen.name != m.PAGE:
            self._ask_for_the_arm()

    def closing(self) -> bool:
        return self._machine.closing

    def link(self, url: str) -> None:
        """The page wants a second window. Windows may take seconds to find a program for it."""
        target = external_links.target_of(url, self._origin, self._web)
        if target is None:
            self.log("a link of the page was refused: it is neither a web address nor a file of the app")
            return

        def go() -> None:
            try:
                external_links.open_it(target)
            except OSError as error:
                self.log(f"Windows opened nothing for a link ({type(error).__name__} {getattr(error, 'winerror', None)})")
                self.window.box(texts_de.LINK_BLOCKED_DE.format(url))
        threading.Thread(target=go, daemon=True, name="host-link").start()

    # ── what the station tells ─────────────────────────────────────────────
    def told(self, station: Station, name: str, event: dict) -> None:
        if station is not self._station:
            return
        does = {"port": (self._machine.port_is, "port"), "bind_failed": (self._machine.bind_failed, "port"), "ready": (self._machine.ready,),
                "session_ready": (self._machine.session_ready,), "close": (self._machine.told_to_close,)}.get(name)
        if does is None or any(type(event.get(field)) is not int for field in does[1:]):
            self.log(f"the station's event {name!r} changes nothing")               # ``update`` is C7-02's
            return
        self._step(does[0], *(event[field] for field in does[1:]))

    def station_ended(self, station: Station, code: int) -> None:
        if station is not self._station:
            return
        lines, self._station = [line for line in station.lines if line.strip()], None
        if code != 0 or not self._machine.closing:
            for line in lines:
                self.log(f"the station said: {line}")
            self.log(f"the station (process {station.process.pid}) ended with code {code}")
        self._step(self._machine.ended, code, lines[-1] if lines else "")
        if not self._machine.over:
            self._ask_for_the_arm()

    # ── the machine and its actions ────────────────────────────────────────
    def _step(self, event, *details) -> None:
        before = self._machine.screen
        for action, *given in self._machine.step(self._clock.now(), event, *details):
            self._DOES[action](self, *given)
        if self._machine.screen != before:
            self.log(f"the window: {before.name} -> {self._machine.screen.name}")
        self._show()

    def _show(self) -> None:
        if not self._machine.over and self._machine.screen != self._shown:
            if self._shown is None or not self._shown.is_the_panel_of(self._machine.screen):
                self._deaf_until = self._clock.now() + DEAF_S
            self._shown = self._machine.screen
            self.window.show(self._shown)

    def _start_station(self) -> None:
        try:
            self._station = Station(self, self._argv, self._session.new_key())
        except Exception as error:   # noqa: BLE001 - the kind alone: a message may quote the key
            self.log(f"the station could not be started ({type(error).__name__} {getattr(error, 'winerror', None)})")
            self.window.soon(lambda: self._step(self._machine.not_started))
        else:
            self.log(f"the station runs as process {self._station.process.pid}")

    def _kill_station(self) -> None:
        if self._station is not None:
            self.log(f"the station (process {self._station.process.pid}) is ended")
            _end(self._station.process.kill)

    def _kill_last_one(self) -> None:
        if self._last_one is not None and self._lock is not None:
            self.log(f"the station of the last start (process {self._last_one.pid}) did not end by itself: it is ended")
            _end(self._last_one.end)
        else:
            self._still_runs()

    def _tell(self, event: str, fields: dict) -> None:
        if self._station is not None:
            self._station.tell(event, **fields)

    def _new_session(self) -> None:
        self._tell("new_session", {"key": self._session.new_key()})

    def _open_page(self, port: int) -> None:
        self._origin = f"http://127.0.0.1:{port}"
        self.window.open_page(self._session.url(port), self._origin)

    def _ask_page(self) -> None:
        def answered(taken) -> None:
            self.log("the page takes the X" if taken is True else "the page does not take the X")        # selftest.py reads it: a white page takes none
            self._step(self._machine.page_answered, taken is True)
        self.window.ask(CLOSE_REQUESTED, answered)

    def _finish(self) -> None:
        if self._logoff and self._station is not None:
            try:
                self._station.process.wait(LOGOFF_S)
            except TimeoutExpired:
                self.log("the station did not end within the time of a logoff")
        self.window.end()

    _DOES = {m.START_STATION: _start_station, m.KILL_STATION: _kill_station, m.KILL_LAST_ONE: _kill_last_one, m.TELL: _tell,
             m.CLOSE_PAGE: lambda self: self.window.close_page(), m.NEW_SESSION: _new_session, m.OPEN_PAGE: _open_page,
             m.ASK_PAGE: _ask_page, m.FRONT: lambda self: self.window.front(), m.END: _finish}


def _end(kill) -> None:
    try:
        kill()
    except OSError:                              # it is ending already
        pass
