# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The host's window without Windows (spec C, C4-12): ``edubotics_host.host``'s contract with a page that really asks the station.

``open_page`` does what a browser does with that address: the one-time key for a cookie, then the page behind the 303, on real
sockets. What a page of the app would answer to a script is what ``bootScrub.js`` and ``StationCloseGuard.jsx`` do, in a line
each. Everything the window was told is in ``did``; ``tests/test_host_window.py`` holds this one and the real one to one test."""

from __future__ import annotations

import http.client
from pathlib import Path
import queue
import sys
import threading
import time
import urllib.parse

NATIVE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(NATIVE / "host"), str(NATIVE / "engine")]
from edubotics_host import host as the_host  # noqa: E402
from edubotics_host import session  # noqa: E402

TICK_S = 0.02
WITHIN_S = 30.0


class Page:
    """One control of the browser: its cookie and its ``sessionStorage`` live as long as it does."""

    def __init__(self, url: str, origin: str) -> None:
        self.url, self.origin, self.cookie, self.latch = url, origin, "", None
        self.statuses: list = []
        self.takes_the_x = True                  # None: it hangs

    def load(self) -> bool:
        parts = urllib.parse.urlsplit(self.url)
        answer = self.ask("GET", f"{parts.path}?{parts.query}", at=parts.netloc)
        if answer.status != 303:
            return False
        self.cookie = answer.getheader("Set-Cookie").split(";")[0]
        after = answer.getheader("Location")
        assert after.startswith(self.origin + "/"), after
        self.url = after
        fresh = urllib.parse.parse_qs(urllib.parse.urlsplit(after).query).get("fresh")
        ok = self.ask("GET", after[len(self.origin):]).status == 200
        if ok and fresh:
            self.latch = fresh[0]                # bootScrub.js has forgotten the last student
        return ok

    def ask(self, method: str, path: str, body: bytes = b"{}", at: str = ""):
        connection = http.client.HTTPConnection(at or self.origin.removeprefix("http://"), timeout=WITHIN_S)
        try:
            connection.request(method, path, body if method == "POST" else None, {"Cookie": self.cookie, "Origin": self.origin})
            answer = connection.getresponse()
            answer.said = answer.read()
        finally:
            connection.close()
        self.statuses.append((path.partition("?")[0], answer.status))
        return answer


class FakeWindow:
    """``listener`` is the host; ``run`` is the message loop, on the thread that calls it."""

    def __init__(self) -> None:
        self.listener = None
        self.did: list = []                      # (what, how), in its order
        self.screens: list = []
        self.boxes: list = []
        self.pages: list = []
        self.loads = True                        # false: nothing is ever heard of a page
        self._tasks: queue.SimpleQueue = queue.SimpleQueue()
        self._over = threading.Event()
        self.thread = None

    # ── the contract ───────────────────────────────────────────────────────
    def soon(self, task) -> None:
        self._tasks.put(task)

    def show(self, screen) -> None:
        self.screens.append(screen)
        self.did.append(("show", screen.name))

    def prepare(self) -> None:
        self.did.append(("prepare", None))

    def open_page(self, url: str, origin: str) -> None:
        assert threading.current_thread() is self.thread and self.page is None, "a page beside another one"
        self.did.append(("open", url))
        page = Page(url, origin)
        self.pages.append(page)
        if self.loads:
            threading.Thread(target=self._load, args=(page,), daemon=True).start()

    def _load(self, page: Page) -> None:
        try:
            loaded = page.load()
        except OSError:
            loaded = False
        self.soon(lambda: page is self.page and (self.listener.loaded() if loaded else self.listener.page_broke()))

    def close_page(self) -> None:
        assert threading.current_thread() is self.thread
        self.did.append(("close", None))
        if self.pages:
            self.pages.append(None)

    def ask(self, script: str, answer) -> None:
        page = self.page
        if page is None:
            self.soon(lambda: answer(None))
        elif script == session.LATCH:
            self.soon(lambda: answer(page.latch))
        else:
            assert script == the_host.CLOSE_REQUESTED
            self.did.append(("ask", None))
            if page.takes_the_x is not None:
                self.soon(lambda: answer(page.takes_the_x))

    def front(self) -> None:
        self.did.append(("front", None))

    def box(self, text: str) -> None:
        self.boxes.append(text)

    def end(self) -> None:
        self.did.append(("end", None))
        self._over.set()

    # ── the test's side ────────────────────────────────────────────────────
    @property
    def page(self):
        return self.pages[-1] if self.pages else None

    def run(self) -> None:
        self.thread, ticked = threading.current_thread(), 0.0
        while not self._over.is_set():
            try:
                self._tasks.get(timeout=TICK_S)()
            except queue.Empty:
                pass
            if time.monotonic() - ticked >= TICK_S:
                ticked = time.monotonic()
                self.listener.tick()

    def start(self) -> "FakeWindow":
        self.thread = threading.Thread(target=self.run, daemon=True, name="fake-window")
        self.thread.start()
        return self

    def does(self, what: str, *details) -> None:
        """The student or Windows does something to the window: ``what`` is a method of the listener. A student reads before a click."""
        if what == "pressed":
            time.sleep(the_host.DEAF_S + 0.1)
        done = threading.Event()
        self.soon(lambda: (getattr(self.listener, what)(*details), done.set()))
        assert done.wait(WITHIN_S), what

    def wait_for(self, *screens, since: int = 0, within_s: float = WITHIN_S) -> str:
        end = time.monotonic() + within_s
        while time.monotonic() < end:
            for screen in self.screens[since:]:
                if screen.name in screens:
                    return screen.name
            time.sleep(0.01)
        raise AssertionError(f"no {screens}: {[screen.name for screen in self.screens]}, {self.did[-8:]}")

    def is_over(self, within_s: float = WITHIN_S) -> bool:
        return self._over.wait(within_s)
