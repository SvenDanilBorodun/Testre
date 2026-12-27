# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The app's window (spec C, C4-12a; acceptance 5, 7, 12): ``edubotics_host/app_window.py`` and its glue ``webview2_com.py``, against a Windows and a
WebView2 in Python (``tools/fake_webview2.py``). The real ones are ``test_host_on_windows.py``'s."""

from __future__ import annotations

import ast
import ctypes
import inspect
import os
from pathlib import Path
import re
import sys
import threading
import time

import pytest

NATIVE = Path(__file__).resolve().parents[1]
REPO = NATIVE.parent
sys.path[:0] = [str(NATIVE / "tests" / "tools"), str(NATIVE / "host"), str(NATIVE / "engine")]
from fake_webview2 import Pc, call, until  # noqa: E402
from fake_window import FakeWindow  # noqa: E402
from edubotics_host import app_window as window  # noqa: E402
from edubotics_host import host, machine as m, single_instance, texts_de, webview2_api  # noqa: E402
from edubotics_host import webview2_com as com  # noqa: E402

pytestmark = pytest.mark.depsfree
ORIGIN = "http://127.0.0.1:29200"
URL = ORIGIN + "/__session?k=x&next=%2F"


class Listener:
    """What the window tells, in its order, and the thread it told it on."""

    def __init__(self) -> None:
        self.heard, self.threads, self.closes, self.ends = [], set(), False, lambda: None

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        def hears(*details) -> None:
            self.threads.add(threading.get_ident())
            if name != "tick":
                self.heard.append((name, *details))
            if name == "session_ends":
                self.ends()
        return hears

    def closing(self) -> bool:
        return self.closes


class Shown:
    """A window on a stand-in PC, with its message loop on a thread of its own."""

    def __init__(self, monkeypatch, folder: Path, **pc) -> None:
        self.pc = Pc(**pc).install(monkeypatch)
        self.log: list = []
        self.listener = Listener()
        self.profile = folder / "webview"
        self.window = window.Window(self.profile, folder / "host", self.log.append)
        self.window.listener = self.listener
        ready = threading.Event()

        def live() -> None:
            self.window.open()
            ready.set()
            self.window.run()
        self.thread = threading.Thread(target=live, daemon=True, name="host-window")
        self.thread.start()
        assert ready.wait(30), "no window"

    def do(self, what, *given):
        """On the window's thread, and its answer."""
        done, answers = threading.Event(), []
        self.pc.later(lambda: (answers.append(what(*given)), done.set()))
        assert done.wait(30), what
        return answers[0]

    def page(self, url: str = URL, origin: str = ORIGIN):
        """The browser's view once the page is on its way."""
        def on_their_way() -> int:
            return sum(call[0] == "Navigate" for view in list(self.pc.views) for call in list(view.calls))
        before = on_their_way()                  # not a new view: the one ``prepare`` ordered may be there already
        self.do(self.window.open_page, url, origin)
        until(lambda: on_their_way() > before)
        return self.view

    @property
    def view(self):
        return self.pc.views[-1]

    def loaded(self) -> None:
        self.happens("NavigationCompleted", "ICoreWebView2NavigationCompletedEventArgs", IsSuccess=1)
        until(lambda: ("loaded",) in self.listener.heard)

    def happens(self, event: str, interface: str, **does):
        args = self.pc.args(interface, **does)
        self.do(self.view.happens, event, args)
        self.do(lambda: None)                    # what it led to was put behind it
        return args

    def end(self) -> None:
        if self.thread.is_alive():
            self.do(self.window.end)
        self.thread.join(30)
        assert not self.thread.is_alive()
        assert self.pc.wrong == [], "the real one ends the process for it"
        assert not self.pc.to_free, "a text of the browser's is still allocated"


@pytest.fixture
def shows(monkeypatch, tmp_path):
    opened = []

    def show(**pc) -> Shown:
        opened.append(Shown(monkeypatch, tmp_path, **pc))
        return opened[-1]
    yield show
    for each in opened:
        each.end()


# ── what the student sees ────────────────────────────────────────────────────────────────────────────────────

def test_the_window_is_there_before_anything_is_asked_of_the_browser(shows):
    ours = shows()
    assert ours.pc.made == [] and next(iter(ours.pc.windows.values()))["shown"] == 3 and ours.pc.app_id == window.APP_ID
    ours.do(ours.window.show, m.Screen("starting"))
    assert ours.pc.panel() == ((texts_de.PANELS_DE["starting"][0],), ())


@pytest.mark.parametrize("name", texts_de.PANELS_DE)
@pytest.mark.parametrize("robot", texts_de.ROBOT_DE)
def test_every_panel_shows_its_words_and_its_buttons_and_nothing_else(shows, name, robot):
    """By Windows' own controls: a missing browser takes none of it away. The first button has the keyboard. What is so of the robot stands
    between the words and the buttons."""
    ours = shows()
    ours.do(ours.window.show, m.Screen("port taken", "1", (m.RETRY, m.NEW_PORT), m.ALONE))
    ours.do(ours.window.show, m.Screen(name, "{Ein} Satz.", (m.STAY, m.CLOSE), robot))
    above, below = texts_de.PANELS_DE[name]
    texts = above, below.replace("{}", "{Ein} Satz."), texts_de.ROBOT_DE[robot]
    assert ours.pc.panel() == (tuple(filter(None, texts)), (texts_de.BUTTONS_DE[m.STAY], texts_de.BUTTONS_DE[m.CLOSE]))
    assert ours.pc.focused == texts_de.BUTTONS_DE[m.STAY]
    places = [each["place"] for each in ours.pc.windows.values() if each["parent"] and each["shown"]]
    assert all(x >= 0 and y >= 0 and x + width <= 1400 and y + height <= 860 for x, y, width, height in places)
    assert all(one[1] + one[3] <= next_one[1] for one, next_one in zip(places[:3], places[1:4])), "nothing lies on another"
    assert places[3][0] + places[3][2] <= places[4][0]


def test_the_keyboard_stays_where_the_student_has_put_it_while_only_the_arm_s_line_changes(shows):
    ours = shows()
    ours.do(ours.window.show, m.Screen("arm question", "", (m.STAY, m.CLOSE), m.ENDS))
    assert ours.pc.focused == texts_de.BUTTONS_DE[m.STAY]
    ours.pc.focused = texts_de.BUTTONS_DE[m.CLOSE]                       # Tab
    ours.do(ours.window.show, m.Screen("arm question", "", (m.STAY, m.CLOSE), m.ALONE))
    assert ours.pc.focused == texts_de.BUTTONS_DE[m.CLOSE] and texts_de.ROBOT_DE[m.ALONE] in ours.pc.panel()[0]
    ours.do(ours.window.show, m.Screen("sentence", "x", (m.RETRY,), m.ALONE))
    assert ours.pc.focused == texts_de.BUTTONS_DE[m.RETRY]


@pytest.mark.parametrize("button", texts_de.BUTTONS_DE)
def test_a_button_and_the_escape_key(shows, button):
    ours = shows()
    ours.do(ours.window.show, m.Screen("close question", "", tuple(window.BUTTON_IDS)))
    ours.do(ours.pc.send, window.WM_COMMAND, ours.pc.child(texts_de.BUTTONS_DE[button])["id"])
    assert ours.listener.heard == [("pressed", button)] and window.BUTTON_IDS[m.STAY] == 2, "Escape is „Abbrechen“"


def test_the_page_covers_the_panel_and_the_panel_the_page(shows):
    ours = shows()
    ours.page()
    ours.loaded()
    controller = ours.pc.controllers[-1]
    assert controller.put("IsVisible") == 0, "nothing of the browser before the host says so"
    ours.do(ours.window.show, m.Screen(m.PAGE))
    assert controller.put("IsVisible") == 1 and ours.pc.panel() == ((), ()) and controller.put("Bounds") == (0, 0, 1400, 860)
    assert controller.calls[-1][0] == "MoveFocus"
    ours.do(ours.window.show, m.Screen("close question", "", (m.STAY, m.CLOSE)))
    assert controller.put("IsVisible") == 0 and ours.pc.panel()[1] != ()


# ── the browser: from the order to the page ──────────────────────────────────────────────────────────────────

def test_the_page_is_locked_before_it_gets_its_address(shows):
    """Acceptance 5. Every rule is set and every event asked for, and only then the one navigation there ever is."""
    ours = shows()
    ours.do(ours.window.prepare)
    view = ours.page()
    names = [each[0] for each in view.calls]
    navigates = names.index("Navigate")
    wanted = {"add_NavigationStarting", "add_FrameNavigationStarting", "add_NewWindowRequested", "add_WebResourceRequested", "add_PermissionRequested",
              "add_DownloadStarting", "add_LaunchingExternalUriScheme", "add_ProcessFailed", "add_NavigationCompleted", "AddWebResourceRequestedFilter"}
    assert wanted <= set(names[:navigates]) and names.count("Navigate") == 1 and view.calls[navigates][1] == URL
    settings = {name[4:]: value for name, value in ours.pc.settings[-1].calls if name.startswith("put_")}
    assert settings == window.SETTINGS and settings["IsWebMessageEnabled"] == settings["AreHostObjectsAllowed"] == 0, "nothing calls the host"
    assert settings["AreDevToolsEnabled"] == settings["IsPasswordAutosaveEnabled"] == settings["IsGeneralAutofillEnabled"] == 0
    assert settings["IsReputationCheckingRequired"] == 0 and settings["IsScriptEnabled"] == 1
    assert ours.pc.controllers[-1].put("AllowExternalDrop") == 0
    assert ours.pc.controllers[-1].put("DefaultBackgroundColor") == (255, 0xF5, 0xF3, 0xEF), "no white flash"
    assert len(ours.pc.made) == 1, "what was prepared is used"


@pytest.mark.parametrize("refused", [False, True])
def test_the_browser_is_never_before_the_robot_s_programs(shows, refused):
    """Its graphics process puts itself above normal. A Windows that refuses to hold it costs a line in the log, not the page."""
    shown = shows()
    shown.pc.holds_nobody = refused
    shown.page()
    assert shown.pc.held == [(4711, 0x8000)], "behind the arm (0x80), before every other program (0x20)"
    assert any(("keeps its own priorities" if refused else "before other programs: [4711]") in line for line in shown.log)
    shown.loaded()


def test_what_the_browser_is_told_of_itself(shows):
    ours = shows()
    ours.page()
    program, folder, options = ours.pc.made[0]
    assert (program, folder) == (None, str(ours.profile)) and options["AdditionalBrowserArguments"] == ""
    assert options["IsCustomCrashReportingEnabled"] == 1 and options["Language"] == "de-DE", "no picture of a class goes to anybody"
    assert options["AllowSingleSignOnUsingOSPrimaryAccount"] == 0 and re.fullmatch(r"\d+(\.\d+){3}", options["TargetCompatibleBrowserVersion"])


def test_the_last_student_is_forgotten_once_a_start(shows):
    ours = shows()
    ours.page()
    until(lambda: not ours.window._forgets)
    kinds = [each[1] for each in ours.pc.profiles[-1].calls if each[0] == "ClearBrowsingData"]
    assert kinds == [512 + 1024 + 2048 + 4096], "downloads, forms, passwords, history; never the page's own storage"
    ours.do(ours.window.close_page)
    ours.page()
    assert ours.pc.profiles[-1].calls == [], "the same student goes on working"


def test_a_forgetting_that_failed_is_tried_again_with_the_next_page(shows):
    ours = shows()
    ours.pc.forgets = -2147467259
    ours.page()
    until(lambda: any("did not forget" in line for line in ours.log))
    ours.do(ours.window.close_page)
    ours.pc.forgets = 0
    ours.page()
    assert [each[0] for each in ours.pc.profiles[-1].calls] == ["ClearBrowsingData"]
    until(lambda: not ours.window._forgets)


@pytest.mark.parametrize("pc, panel", [
    ({"answers": -2147024894}, "webview2 missing"), ({"environment": -2147024894}, "webview2 missing"), ({"environment": -2147023282}, "webview2 missing"),
    ({"answers": -2147024891}, "webview2 folder"), ({"environment": -2147024816}, "webview2 folder"), ({"controller": -2147024726}, "webview2 folder"),
    ({"environment": -2147467259}, "webview2 silent"), ({"controller": -2147467260}, "webview2 silent"),
    ({"not_there": ("ICoreWebView2Settings9",)}, "webview2 too old"), ({"not_there": ("ICoreWebView2_18",)}, "webview2 too old"),
    ({"add_NavigationStarting": -2147467259}, "unlocked"), ({"add_NewWindowRequested": -2147467259}, "unlocked"),
    ({"AddWebResourceRequestedFilter": -2147467259}, "unlocked"), ({"add_ProcessFailed": -2147467259}, "unlocked")])
def test_a_browser_that_does_not_come_is_one_sentence_and_no_page(shows, pc, panel):
    """Acceptance 5: fail closed. A rule that cannot be set costs the page, never the rule."""
    ours = shows(**pc)
    ours.do(ours.window.open_page, URL, ORIGIN)
    until(lambda: ours.listener.heard)
    ours.do(lambda: None)
    assert ours.listener.heard == [("no_browser", panel)] and panel in texts_de.PANELS_DE
    assert not [each for view in ours.pc.views for each in view.calls if each[0] == "Navigate"]
    assert all(controller.calls[-1][0] == "Close" for controller in ours.pc.controllers if pc.get("controller", 0) >= 0)
    assert len([line for line in ours.log if line.startswith("no browser")]) == 1, "why is in the log"
    ours.pc.answers, ours.pc.codes, ours.pc.not_there, ours.pc.view_does = 0, (0, 0), (), {}
    assert ours.page(), "„Erneut versuchen“ begins with a new one"


@pytest.mark.parametrize("trouble", ["a file", "nothing may be written"])
def test_a_folder_it_cannot_use_is_seen_by_us(shows, monkeypatch, trouble):
    """WebView2 says nothing at all of it: 40 seconds of silence (run 51690425697)."""
    ours = shows()
    if trouble == "a file":
        ours.profile.write_text("x")
    else:
        monkeypatch.setattr(Path, "write_bytes", lambda self, content: (_ for _ in ()).throw(OSError(28, "full")))
    ours.do(ours.window.prepare)
    until(lambda: ours.listener.heard)
    assert ours.listener.heard == [("no_browser", "webview2 folder")] and ours.pc.made == []


@pytest.mark.parametrize("pc", [{"environment": None}, {"controller": None}])
def test_a_browser_that_says_nothing_is_not_waited_for_for_good(shows, monkeypatch, pc):
    ours = shows(**pc)
    ours.do(ours.window.prepare)
    until(lambda: ours.pc.made)
    ours.do(ours.pc.send, window.WM_TIMER)
    assert ours.listener.heard == []
    ours.window.control._deadline = time.monotonic()
    ours.do(ours.pc.send, window.WM_TIMER)
    ours.do(ours.pc.send, window.WM_TIMER)
    until(lambda: ours.listener.heard)
    assert ours.listener.heard == [("no_browser", "webview2 silent")] and window.BROWSER_S < m.PAGE_S


def test_a_browser_that_comes_after_its_page_was_given_up_is_closed(shows):
    ours = shows(controller=None)
    ours.do(ours.window.open_page, URL, ORIGIN)
    until(lambda: ours.pc.controllers)
    given = next(each for each in ours.pc.environments[-1].calls if each[0] == "CreateCoreWebView2Controller")[2]
    ours.do(ours.window.close_page)
    late = ours.pc.controllers[-1]
    ours.do(call, ours.pc, given, "ICoreWebView2CreateCoreWebView2ControllerCompletedHandler", 0, late.pointer)
    assert [each[0] for each in late.calls] == ["Close"] and ours.listener.heard == []


# ── what the page does ───────────────────────────────────────────────────────────────────────────────────────

ELSEWHERE = ["https://example.org/", "http://127.0.0.1:29201/", "http://127.0.0.1:292000/", "http://localhost:29200/", "http://127.0.0.1:29200",
             "http://127.0.0.1:29200@example.org/", "file:///C:/x", "ms-settings:", "about:blank", "data:text/html,x", "blob:http://127.0.0.1:29200/1",
             "javascript:alert(1)", ""]


@pytest.mark.parametrize("url", [*ELSEWHERE, ORIGIN + "/", ORIGIN + "/__session?k=1"])
def test_the_page_goes_nowhere_else(shows, url):
    """And what it asks for is answered here: a navigation that is only cancelled has already sent its request (run 51690425697)."""
    ours = shows()
    ours.page()
    stays = url in ELSEWHERE
    args = ours.happens("NavigationStarting", "ICoreWebView2NavigationStartingEventArgs", Uri=url)
    assert args.put("Cancel") == (1 if stays else 0)
    frame = ours.happens("FrameNavigationStarting", "ICoreWebView2NavigationStartingEventArgs", Uri=url)
    assert frame.put("Cancel") == (1 if stays and url != "about:blank" else 0)
    request = ours.pc.args("ICoreWebView2WebResourceRequest", Uri=url)
    asked = ours.happens("WebResourceRequested", "ICoreWebView2WebResourceRequestedEventArgs", Request=request)
    answer = asked.put("Response")
    assert (answer is not None) == stays
    if stays:
        made = next(each for each in ours.pc.environments[-1].calls if each[0] == "CreateWebResourceResponse")
        assert made[1:3] == (None, 403) and answer in [each.pointer for each in ours.pc.objects]
    assert ours.view.calls[[each[0] for each in ours.view.calls].index("AddWebResourceRequestedFilter")][1:] == ("*", 1), "documents and frames"
    assert ours.listener.heard == [] and not [line for line in ours.log if url and url in line and url != ORIGIN], "no address in the log"


def test_what_cannot_be_judged_is_refused(shows, capfd):
    """The checker's F4: the browser takes no notice of what a handler answers. One of ours that fails before it has decided would let
    everything through."""
    ours, nothing = shows(), {"get_Uri": -2147467259}
    ours.page()
    for event, kind in (("NavigationStarting", "NavigationStarting"), ("FrameNavigationStarting", "NavigationStarting"),
                        ("DownloadStarting", "DownloadStarting"), ("LaunchingExternalUriScheme", "LaunchingExternalUriScheme")):
        args = ours.pc.args(f"ICoreWebView2{kind}EventArgs", DownloadOperation=-2147467259)
        args.does |= nothing
        ours.do(ours.view.happens, event, args)
        assert args.put("Cancel") == 1, event
    args = ours.pc.args("ICoreWebView2NewWindowRequestedEventArgs")
    args.does |= nothing
    ours.do(ours.view.happens, "NewWindowRequested", args)
    assert args.put("Handled") == 1 and ours.listener.heard == []
    for request in (ours.pc.args("ICoreWebView2WebResourceRequest"), None):
        args = ours.pc.args("ICoreWebView2WebResourceRequestedEventArgs", Request=request)
        if request is None:
            args.does["get_Request"] = -2147467259
        else:
            request.does |= nothing
        ours.do(ours.view.happens, "WebResourceRequested", args)
        assert args.put("Response") in [each.pointer for each in ours.pc.objects]
    assert "ComError" in capfd.readouterr().err, "and each is written down"


def test_a_new_window_is_a_link_and_no_window(shows):
    ours = shows()
    ours.page()
    args = ours.happens("NewWindowRequested", "ICoreWebView2NewWindowRequestedEventArgs", Uri="https://example.org/")
    assert args.put("Handled") == 1 and ours.listener.heard == [("link", "https://example.org/")]


def test_nothing_is_permitted_and_no_program_is_started(shows):
    ours = shows()
    ours.page()
    assert ours.happens("PermissionRequested", "ICoreWebView2PermissionRequestedEventArgs", PermissionKind=2).put("State") == 2
    assert ours.happens("LaunchingExternalUriScheme", "ICoreWebView2LaunchingExternalUriSchemeEventArgs", Uri="ms-settings:").put("Cancel") == 1


@pytest.mark.parametrize("url, allowed", [("blob:" + ORIGIN + "/1", True), (ORIGIN + "/x.json", True), ("https://example.org/x.exe", False),
                                          ("blob:http://127.0.0.1:29201/1", False), ("data:text/plain,x", False), ("blob:null/1", False),
                                          ("data:text/plain," + ORIGIN + "/x", False)])
def test_only_the_page_s_own_files_are_saved(shows, url, allowed):
    ours = shows()
    ours.page()
    operation = ours.pc.args("ICoreWebView2DownloadOperation", Uri=url)
    args = ours.happens("DownloadStarting", "ICoreWebView2DownloadStartingEventArgs", DownloadOperation=operation)
    assert args.put("Cancel") == (0 if allowed else 1)


def test_the_page_answers_a_question_once_and_nobody_answers_for_a_page_that_is_none(shows):
    ours, answers = shows(), []
    ours.do(ours.window.ask, "1", answers.append)
    until(lambda: answers == [None])
    ours.page()
    ours.do(ours.window.ask, host.CLOSE_REQUESTED, answers.append)
    script, answer = ours.pc.scripts[-1]
    assert script == host.CLOSE_REQUESTED
    for result, code in (("true", 0), ("null", 0), ('"a\\u00e4"', 0), ("", 0), ("true", -2147467259)):
        answer(result, code)
    until(lambda: len(answers) == 6)
    assert answers[1:] == [True, None, "aä", None, None]


# ── how it breaks ────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("kind, breaks", [(0, True), (1, True), (2, False), (3, False), (6, False)])
def test_a_dead_process_is_told_and_the_next_page_gets_a_browser_of_its_own(shows, kind, breaks):
    """Acceptance 12. Kinds: the browser, the page, a page that hangs (the X asks about that one), a frame, the graphics."""
    ours = shows()
    ours.page()
    ours.loaded()
    dead = ours.pc.controllers[-1]
    for _ in range(2):
        ours.happens("ProcessFailed", "ICoreWebView2ProcessFailedEventArgs", ProcessFailedKind=kind)
    assert ours.listener.heard[1:] == ([("page_broke",)] if breaks else [])
    if breaks:
        assert dead.calls[-1][0] == "Close"
        ours.do(ours.window.close_page)
        ours.page()
        assert len(ours.pc.made) == 2 and ours.pc.controllers[-1] is not dead


def test_a_browser_that_dies_twice_in_one_moment_is_told_once(shows):
    """Its page's process and its own: both are heard of before the window comes to the first."""
    ours = shows()
    ours.page()
    ours.loaded()
    ours.listener.heard.clear()

    def both() -> None:
        for kind in (1, 0):
            ours.view.happens("ProcessFailed", ours.pc.args("ICoreWebView2ProcessFailedEventArgs", ProcessFailedKind=kind))
    ours.do(both)
    ours.do(lambda: None)
    assert ours.listener.heard == [("page_broke",)]


def test_a_page_that_dies_in_the_moment_it_is_there_was_never_there(shows):
    """What waits to be said of it is over with it: the window would show a page nobody has."""
    ours = shows()
    ours.page()
    ours.listener.heard.clear()

    def both() -> None:
        ours.view.happens("NavigationCompleted", ours.pc.args("ICoreWebView2NavigationCompletedEventArgs", IsSuccess=1))
        ours.view.happens("ProcessFailed", ours.pc.args("ICoreWebView2ProcessFailedEventArgs", ProcessFailedKind=1))
    ours.do(both)
    ours.do(lambda: None)
    assert ours.listener.heard == [("page_broke",)]


def test_nothing_is_heard_of_a_browser_the_host_has_given_up_meanwhile(shows):
    """What it had to say was behind the order to close it: the next page would be told of the last one's end."""
    ours = shows()
    ours.page()
    ours.loaded()
    ours.listener.heard.clear()
    control = ours.window.control

    def at_once() -> None:
        ours.view.happens("ProcessFailed", ours.pc.args("ICoreWebView2ProcessFailedEventArgs", ProcessFailedKind=0))
        control.close()
    ours.do(at_once)
    ours.do(lambda: None)
    assert ours.listener.heard == []


def test_a_browser_that_dies_before_there_is_a_page_is_made_anew(shows):
    ours = shows()
    ours.do(ours.window.prepare)
    until(lambda: ours.pc.views and "ProcessFailed" in ours.view.handlers)
    ours.do(lambda: None)
    ours.happens("ProcessFailed", "ICoreWebView2ProcessFailedEventArgs", ProcessFailedKind=0)
    assert ours.page() and len(ours.pc.made) == 2


def test_a_page_that_does_not_load_breaks_and_a_later_failure_asks_the_page(shows):
    """A navigation that was held fails as well, and so does one that became a download: the page is still there then."""
    ours = shows()
    ours.page()
    ours.happens("NavigationCompleted", "ICoreWebView2NavigationCompletedEventArgs", IsSuccess=0, WebErrorStatus=12)
    assert ours.listener.heard == [("page_broke",)]
    ours.listener.heard.clear()
    ours.page()
    ours.loaded()
    ours.happens("NavigationCompleted", "ICoreWebView2NavigationCompletedEventArgs", IsSuccess=1)
    assert ours.listener.heard == [("loaded",)], "once: a reload is the page's own"
    for where, still in ((f'"{ORIGIN}"', True), ('"null"', False)):
        ours.happens("NavigationCompleted", "ICoreWebView2NavigationCompletedEventArgs", IsSuccess=0, WebErrorStatus=14)
        script, answer = ours.pc.scripts[-1]
        assert script == window.WHERE_IT_IS
        answer(where)
        ours.do(lambda: None), ours.do(lambda: None)
        assert (("page_broke",) not in ours.listener.heard) == still


def test_a_browser_that_refuses_everything_stops_nobody(shows):
    """Between its death and the event that says so, every call fails: the window goes on."""
    ours = shows(Navigate=-2147023537)
    ours.do(ours.window.open_page, URL, ORIGIN)
    until(lambda: ours.listener.heard)
    assert ours.listener.heard == [("page_broke",)]
    ours.pc.view_does = {}
    ours.page()
    controller = ours.pc.controllers[-1]
    controller.does.update(put_IsVisible=-2147023537, put_Bounds=-2147023537, MoveFocus=-2147023537, Close=-2147023537)
    ours.do(ours.window.show, m.Screen(m.PAGE))
    ours.do(ours.window.close_page)
    assert ours.window.control is None


# ── what Windows does ────────────────────────────────────────────────────────────────────────────────────────

def test_a_logoff_is_let_through_and_waited_for_and_a_setup_program_is_not(shows):
    """Appendix 4 B1.4. Windows waits for the second answer; the first one is a yes at once, with a reason to read."""
    ours = shows()
    assert ours.pc.shutdown_level > 0x280, "asked before the station, which lives until then"
    logoff = ctypes.c_ssize_t(0x80000000).value
    assert ours.do(ours.pc.send, window.WM_QUERYENDSESSION, 0, logoff) == 1 and ours.pc.reasons == [texts_de.LOGOFF_DE]
    ours.do(ours.pc.send, window.WM_ENDSESSION, 0, logoff)
    assert ours.pc.reasons[-1] is None and ours.listener.heard == [], "somebody else stopped it"
    assert ours.do(ours.pc.send, window.WM_QUERYENDSESSION, 0, 1) == 0
    ours.do(ours.pc.send, window.WM_ENDSESSION, 1, 1)
    assert ours.listener.heard == [], "a lesson is not ended by a setup program"
    waited = []
    ours.listener.ends = lambda: waited.append(time.sleep(0.05))
    ours.do(ours.pc.send, window.WM_ENDSESSION, 1, logoff)
    assert ours.listener.heard == [("session_ends",)] and waited == [None]


def test_the_x_ends_nothing_by_itself(shows):
    ours = shows()
    for _ in range(2):
        assert ours.do(ours.pc.send, window.WM_CLOSE) == 0, "Windows destroys it otherwise"
    assert ours.listener.heard == [("x",), ("x",)] and ours.thread.is_alive()


@pytest.mark.parametrize("closes, answer", [(False, single_instance.SHOWN), (True, single_instance.CLOSING)])
def test_a_second_start_gets_the_window_and_the_truth(shows, closes, answer):
    ours = shows()
    ours.listener.closes, ours.pc.iconic = closes, 1
    assert ours.do(ours.pc.send, 0xC123) == answer and ours.pc.front and ours.pc.iconic == 0


def test_an_error_of_ours_is_written_down_once_and_the_window_lives(shows, capfd):
    ours = shows()

    def breaks() -> None:
        raise ZeroDivisionError("planted")       # meant
    ours.listener.tick = breaks
    for _ in range(3):
        assert ours.do(ours.pc.send, window.WM_TIMER) == -77
    assert capfd.readouterr().err.count("ZeroDivisionError: planted") == 1 and ours.do(lambda: 7) == 7


def test_everything_is_told_on_the_window_s_thread(shows):
    ours = shows()
    ours.page()
    ours.loaded()
    ours.window.soon(lambda: ours.window.listener.x())
    until(lambda: ("x",) in ours.listener.heard)
    assert ours.listener.threads == {ours.thread.ident}


def test_both_windows_can_do_what_the_host_asks():
    """The contract stands in ``host.py``: the real one and the stand-in of the host's own tests have the same functions."""
    asked = {node.attr for node in ast.walk(ast.parse(Path(host.__file__).read_text("utf-8"))) if isinstance(node, ast.Attribute)
             and ast.unparse(node.value) in ("self.window", "self._host.window")}
    said = set(re.findall(r"^    (\w+)\(", host.__doc__, re.M))
    assert asked == said and len(said) == 9
    for name in said:
        real, stand_in = (list(inspect.signature(getattr(each, name)).parameters) for each in (window.Window, FakeWindow))
        assert real == stand_in, name


def test_on_windows_the_stand_in_leaves_to_windows_what_is_not_the_window_s(monkeypatch):
    """Six tests were red there and green here, twice: seen on every platform now."""
    import fake_webview2

    class Real:
        """A library: what it is asked for, and the types it was given, stay with it."""
        def __init__(self, name, **how) -> None:
            self.name = name

        def __getattr__(self, name: str):
            setattr(self, name, type("Function", (), {"restype": "int", "argtypes": None})())
            return getattr(self, name)
    monkeypatch.setattr(fake_webview2.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", Real, raising=False)
    pc = Pc().install(monkeypatch)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = "handle"
    assert kernel32.OpenProcess.restype == "handle", "a pointer would be cut to 32 bits"
    assert kernel32.WerSetFlags.argtypes is None and kernel32.GetModuleHandleW is pc.GetModuleHandleW
    assert ctypes.WinDLL("user32").MessageBoxW is pc.MessageBoxW and ctypes.WinDLL("advapi32").OpenProcessToken.restype == "int"


# ── the glue ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_only_the_window_knows_the_glue():
    """The way back to another window (D-20261225-window-through-com): its nine calls are all the rest of the host has."""
    package = Path(host.__file__).parent
    knows = {path.name for path in package.glob("*.py") for node in ast.walk(ast.parse(path.read_text("utf-8")))
             if isinstance(node, ast.ImportFrom) and node.module.startswith("edubotics_host")
             and {"webview2_com", "webview2_api"} & {*(name.name for name in node.names), node.module.rpartition(".")[2]}}
    assert knows == {"webview2_com.py", "app_window.py"}


def test_the_glue_gives_nothing_back():
    source = ast.parse(Path(com.__file__).read_text("utf-8"))
    assert not [node for node in ast.walk(source) if isinstance(node, ast.FunctionDef) and node.name in ("__del__", "release", "close")]
    assert not [node for node in ast.walk(source) if isinstance(node, ast.Delete) or isinstance(node, ast.Attribute) and node.attr in ("pop", "clear")]


def test_another_thread_is_refused(shows):
    """WebView2 belongs to one thread; from another one it works by luck."""
    ours = shows()
    ours.page()
    with pytest.raises(RuntimeError):
        ours.window.control._view.call("Reload")
    assert not [each for each in ours.view.calls if each[0] == "Reload"]


def test_an_error_in_a_function_the_browser_calls_is_an_answer(capfd):
    def breaks(*given) -> None:
        raise ZeroDivisionError("planted")       # meant
    kind = "ICoreWebView2ClearBrowsingDataCompletedHandler"
    assert call(Pc(), com.handler(kind, breaks), kind, 0) == com.E_FAIL and "planted" in capfd.readouterr().err


@pytest.mark.parametrize("does", [lambda each: each.get("IsSuccess"), lambda each: each.keep(),
                                  lambda each: each.put("IsSuccess", each)])
def test_what_was_only_lent_is_refused_after_the_call(does):
    """The browser has given its memory to something else by then: a crash without an exception, on some days."""
    pc, handed = Pc(), []
    pc.thread = threading.get_ident()
    kind = "ICoreWebView2NavigationCompletedEventHandler"
    args = pc.args("ICoreWebView2NavigationCompletedEventArgs", IsSuccess=1)
    handler = com.handler(kind, lambda sender, args: handed.append((args, args.get("IsSuccess"))))
    assert call(pc, handler, kind, None, args.pointer) == 0 and handed[0][1] is True and args.gone
    with pytest.raises(RuntimeError, match="only lent"):
        does(handed[0][0])
    assert pc.wrong == []
    kept = com.handler(kind, lambda sender, args: handed.append((args.keep(), None)))
    args = pc.args("ICoreWebView2NavigationCompletedEventArgs", IsSuccess=1)
    assert call(pc, kept, kind, None, args.pointer) == 0 and handed[1][0].get("IsSuccess") is True and not args.gone


def test_the_stand_in_sees_the_mistakes_that_kill():
    """It has to be as hard as the real one, or the tests above prove nothing."""
    pc = Pc()
    pc.thread = threading.get_ident()
    args = pc.args("ICoreWebView2NavigationCompletedEventArgs", IsSuccess=1)
    kind = "ICoreWebView2NavigationCompletedEventHandler"
    addresses = []
    call(pc, com.handler(kind, lambda sender, args: addresses.append(args.pointer)), kind, None, args.pointer)
    com.Object(addresses[0], "ICoreWebView2NavigationCompletedEventArgs").get("IsSuccess")
    assert pc.wrong == ["get_IsSuccess of something that was only lent"]
    call(pc, com.handler("ICoreWebView2ExecuteScriptCompletedHandler", print), kind, None, None)
    assert "is asked for" in pc.wrong[1], "a handler of another kind"


def test_the_table_of_numbers_says_which_package_it_is_from():
    import json

    pin = json.loads((NATIVE / "packaging" / "webview2.pin").read_text("utf-8"))
    assert f"(Microsoft.Web.WebView2 {pin['version']})" in Path(webview2_api.__file__).read_text("utf-8")
    assert pin["version"] in pin["url"] and re.fullmatch("[0-9a-f]{64}", pin["sha256"])


# ── crash dumps ──────────────────────────────────────────────────────────────────────────────────────────────

def test_crash_dumps_are_few_and_young(tmp_path):
    """They may hold a picture of a camera, and nobody but us takes them away."""
    reports = tmp_path / "EBWebView" / "Crashpad" / "reports"
    reports.mkdir(parents=True)
    now = time.time()
    for name, days in (("new", 0), ("young", 5), ("third", 6), ("fourth", 7), ("old", 40)):
        (reports / f"{name}.dmp").write_bytes(b"x")
        os.utime(reports / f"{name}.dmp", (now - days * 86400,) * 2)
    (reports / "metadata").write_bytes(b"x")
    window.crash_dumps(tmp_path)
    assert sorted(path.name for path in reports.iterdir()) == ["metadata", "new.dmp", "third.dmp", "young.dmp"]
    os.utime(reports / "third.dmp", (now - 15 * 86400,) * 2)
    window.crash_dumps(tmp_path)
    assert sorted(path.stem for path in reports.glob("*.dmp")) == ["new", "young"]
    window.crash_dumps(tmp_path / "nothing")
