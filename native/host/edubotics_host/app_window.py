# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The app's window on Windows: Win32, and one WebView2 control in it (spec C, C4-12a). ``host.py`` says what it has to be able to.

It is on the screen before anything else is begun, with the panel in the student's language, and every panel is Windows' own
(texts and buttons), so none of them needs the browser that may be missing. The page is a control (``Control``) that is made
for one address and closed for good: it is never sent anywhere else, and a dead one is never revived.

**What a page may do is locked before it gets its address, or it gets none** (``unlocked``): it goes nowhere but to its own origin,
and a page it wants from elsewhere is answered here, before the request leaves (a navigation that is only cancelled has already sent
it); every new window is a link for ``external_links``; no program of Windows is started, no permission given, nothing is
downloaded from elsewhere. The page has no way to call the host. What it LOADS while it stays, a picture, a script, a socket, nobody
asks us about: that wall is the station's (``static.PAGE_POLICY``), and frames have both.

**What stays of a student** (many schools have one Windows account for a class): no password and no form is ever kept, and the
history, the list of downloads and what older versions kept are emptied at the start of the app. The page's own storage is the
page's (``bootScrub.js``). SmartScreen is off: it sends addresses to Microsoft, asks for a notice to every user, and there is one
address, our own. Crash dumps stay on the PC (``crash_dumps``): they may hold a picture of a camera.
"""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_int32, c_ssize_t, c_uint32, c_void_p, c_wchar_p
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
import traceback

from edubotics_host import machine as m, single_instance, texts_de
from edubotics_host import webview2_com as com
from edubotics_host.webview2_api import VALUES
from edubotics_proc import jobs, spawn

APP_ID = "EduBotics.Station"                     # C7-01's launcher has it too: one button in the taskbar, and not Python's
BROWSER_S = 45.0         # from the order to a control. Measured: 0.4 s, 8.3 s at a machine's first start; less than machine.PAGE_S
TICK_MS = 250
DUMPS_KEPT, DUMPS_DAYS = 3, 14
LEAST_VERSION = "114.0.1823.32"                  # the first runtime with every interface below; an older one says so itself
E_FILE_NOT_FOUND, E_UNINSTALLED = 0x80070002, 0x8007064E
OF_THE_FOLDER = (0x80070005, 0x80070050, 0x80070070, 0x800700AA, 0x80070003)       # denied, a file is there, full, in use, no path
INK, PAPER = 0x1A1D1F, 0xEFF3F5                  # BGR
SETTINGS = {"IsScriptEnabled": 1, "IsWebMessageEnabled": 0, "AreHostObjectsAllowed": 0, "AreDevToolsEnabled": 0,
            "AreBrowserAcceleratorKeysEnabled": 0, "AreDefaultContextMenusEnabled": 0, "IsStatusBarEnabled": 0, "IsBuiltInErrorPageEnabled": 0,
            "IsPasswordAutosaveEnabled": 0, "IsGeneralAutofillEnabled": 0, "IsSwipeNavigationEnabled": 0, "IsReputationCheckingRequired": 0,
            "IsPinchZoomEnabled": 0}
FORGOTTEN = sum(VALUES["BROWSING_DATA_KINDS_" + kind] for kind in ("DOWNLOAD_HISTORY", "GENERAL_AUTOFILL", "PASSWORD_AUTOSAVE",
                                                                   "BROWSING_HISTORY"))
WHERE_IT_IS = "location.origin"

LRESULT = c_ssize_t
WNDPROC = com.PROTOTYPE(LRESULT, c_void_p, c_uint32, ctypes.c_size_t, c_ssize_t)
(WM_DESTROY, WM_MOVE, WM_SIZE, WM_SETFOCUS, WM_CLOSE, WM_QUERYENDSESSION, WM_ENDSESSION, WM_SETFONT, WM_COMMAND, WM_TIMER,
 WM_CTLCOLORSTATIC, WM_DPICHANGED, WM_APP) = 0x02, 0x03, 0x05, 0x07, 0x10, 0x11, 0x16, 0x30, 0x111, 0x113, 0x138, 0x2E0, 0x8000
ENDSESSION_CLOSEAPP = 0x1
IDCANCEL = 2             # what Escape sends
BUTTON_IDS = {m.STAY: IDCANCEL, m.RETRY: 101, m.NEW_PORT: 102, m.RELOAD: 103, m.CLOSE: 104}


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", c_uint32), ("style", c_uint32), ("lpfnWndProc", WNDPROC), ("cbClsExtra", c_int32), ("cbWndExtra", c_int32),
                ("hInstance", c_void_p), ("hIcon", c_void_p), ("hCursor", c_void_p), ("hbrBackground", c_void_p), ("lpszMenuName", c_wchar_p),
                ("lpszClassName", c_wchar_p), ("hIconSm", c_void_p)]


FUNCTIONS = {            # library: {function: (result, arguments)}
    "user32": {
        "RegisterClassExW": (ctypes.c_uint16, POINTER(WNDCLASSEXW)),
        "CreateWindowExW": (c_void_p, c_uint32, c_wchar_p, c_wchar_p, c_uint32, c_int32, c_int32, c_int32, c_int32, c_void_p, c_void_p, c_void_p,
                            c_void_p),
        "DefWindowProcW": (LRESULT, c_void_p, c_uint32, ctypes.c_size_t, c_ssize_t), "DestroyWindow": (c_int32, c_void_p),
        "GetMessageW": (c_int32, c_void_p, c_void_p, c_uint32, c_uint32), "TranslateMessage": (c_int32, c_void_p),
        "DispatchMessageW": (LRESULT, c_void_p), "IsDialogMessageW": (c_int32, c_void_p, c_void_p),
        "PostMessageW": (c_int32, c_void_p, c_uint32, ctypes.c_size_t, c_ssize_t), "PostQuitMessage": (None, c_int32),
        "SendMessageW": (LRESULT, c_void_p, c_uint32, ctypes.c_size_t, c_ssize_t), "SetTimer": (ctypes.c_size_t, c_void_p, ctypes.c_size_t, c_uint32, c_void_p),
        "ShowWindow": (c_int32, c_void_p, c_int32), "UpdateWindow": (c_int32, c_void_p), "IsIconic": (c_int32, c_void_p),
        "SetForegroundWindow": (c_int32, c_void_p), "SetFocus": (c_void_p, c_void_p), "SetWindowTextW": (c_int32, c_void_p, c_wchar_p),
        "MoveWindow": (c_int32, c_void_p, c_int32, c_int32, c_int32, c_int32, c_int32), "GetClientRect": (c_int32, c_void_p, POINTER(com.RECT)),
        "GetDpiForWindow": (c_uint32, c_void_p), "GetDC": (c_void_p, c_void_p), "ReleaseDC": (c_int32, c_void_p, c_void_p),
        "DrawTextW": (c_int32, c_void_p, c_wchar_p, c_int32, POINTER(com.RECT), c_uint32), "LoadCursorW": (c_void_p, c_void_p, c_void_p),
        "LoadImageW": (c_void_p, c_void_p, c_wchar_p, c_uint32, c_int32, c_int32, c_uint32), "RegisterWindowMessageW": (c_uint32, c_wchar_p),
        "ShutdownBlockReasonCreate": (c_int32, c_void_p, c_wchar_p), "ShutdownBlockReasonDestroy": (c_int32, c_void_p),
        "MessageBoxW": (c_int32, c_void_p, c_wchar_p, c_wchar_p, c_uint32), "SetProcessDpiAwarenessContext": (c_int32, c_void_p),
        "InvalidateRect": (c_int32, c_void_p, c_void_p, c_int32)},
    "gdi32": {"CreateFontW": (c_void_p, *[c_int32] * 5, *[c_uint32] * 8, c_wchar_p), "DeleteObject": (c_int32, c_void_p),
              "SelectObject": (c_void_p, c_void_p, c_void_p), "CreateSolidBrush": (c_void_p, c_uint32), "SetTextColor": (c_uint32, c_void_p, c_uint32),
              "SetBkColor": (c_uint32, c_void_p, c_uint32)},
    "kernel32": {"GetModuleHandleW": (c_void_p, c_wchar_p), "SetProcessShutdownParameters": (c_int32, c_uint32, c_uint32)},
    "ole32": {"CoInitializeEx": (c_int32, c_void_p, c_uint32)},
    "shell32": {"SetCurrentProcessExplicitAppUserModelID": (c_int32, c_wchar_p)},
}


def windows():
    """The libraries, each function with its types: a pointer without one is cut to 32 bits."""
    found = type("Windows", (), {})()
    for library, functions in FUNCTIONS.items():
        dll = ctypes.WinDLL(library, use_last_error=True)
        for name, (result, *arguments) in functions.items():
            function = getattr(dll, name)
            function.restype, function.argtypes = result, tuple(arguments)
            setattr(found, name, function)
    return found


class Window:
    """``host.Host``'s window. ``profile``: the browser's folder of this account; ``parts``: what ``stage_host.py`` staged."""

    def __init__(self, profile: Path, parts: Path, log) -> None:
        self.listener = None
        self.profile, self.parts, self.log = profile, parts, log
        self.api = None                          # windows(); its thread is the one of ``open``
        self.handle = None
        self.control = None
        self._tasks: queue.SimpleQueue = queue.SimpleQueue()
        self._screen = None
        self._forgets = True                     # the profile is emptied of the last student once, by the first control
        self._children: dict = {}
        self._fonts: tuple = ()
        self._said: set = set()

    # ── the contract with host.py ──────────────────────────────────────────
    def soon(self, task) -> None:
        self._tasks.put(task)
        self.api.PostMessageW(self.handle, WM_APP, 0, 0)

    def show(self, screen) -> None:
        was, self._screen = self._screen, screen
        if screen.name == m.PAGE:
            for child in self._children.values():
                self.api.ShowWindow(child, 0)
        else:
            above, below = texts_de.PANELS_DE[screen.name]
            self.api.SetWindowTextW(self._children["above"], above)
            self.api.SetWindowTextW(self._children["below"], below.replace("{}", screen.detail))
            self.api.SetWindowTextW(self._children["robot"], texts_de.ROBOT_DE[screen.robot])
            for name, child in self._children.items():
                self.api.ShowWindow(child, 5 if name in ("above", "below", "robot", *screen.buttons) else 0)
            self._arrange()
        if self.control is not None:
            self.control.visible(screen.name == m.PAGE)
        if was is None or not was.is_the_panel_of(screen):               # else the keyboard is where the student has put it
            self._focus()

    def prepare(self) -> None:
        self.control = Control(self)

    def open_page(self, url: str, origin: str) -> None:
        if self.control is None:
            self.control = Control(self)
        self.control.go(url, origin)

    def close_page(self) -> None:
        control, self.control = self.control, None
        if control is not None:
            control.close()

    def ask(self, script: str, answer) -> None:
        if self.control is None or not self.control.ask(script, answer):
            self.soon(lambda: answer(None))

    def front(self) -> None:
        if self.api.IsIconic(self.handle):
            self.api.ShowWindow(self.handle, 9)                          # SW_RESTORE
        self.api.SetForegroundWindow(self.handle)

    def box(self, text: str) -> None:
        self.api.MessageBoxW(None, text, texts_de.APP_DE, 0x10030)       # a warning, in front

    def end(self) -> None:
        self.close_page()
        self.api.DestroyWindow(self.handle)

    # ── the window ─────────────────────────────────────────────────────────
    def open(self) -> None:
        """On the screen, with nothing in it yet. ``OSError`` where Windows gives none."""
        self.api = api = windows()
        api.SetProcessDpiAwarenessContext(c_void_p(-4))                  # each screen's own, version 2
        api.CoInitializeEx(None, 2)                                      # one apartment, this thread: WebView2 wants it
        self._procedure = WNDPROC(self._on_message)                      # as long as the window
        api.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        api.SetProcessShutdownParameters(0x300, 0)                       # a logoff: us first, the station still runs
        self._show_message = api.RegisterWindowMessageW(single_instance.SHOW_MESSAGE)
        self._paper = api.CreateSolidBrush(PAPER)
        module, icon = api.GetModuleHandleW(None), api.LoadImageW(None, str(self.parts / "EduBotics.ico"), 1, 0, 0, 0x50)
        kind = WNDCLASSEXW(ctypes.sizeof(WNDCLASSEXW), 0, self._procedure, 0, 0, module, icon, api.LoadCursorW(None, c_void_p(32512)),
                           self._paper, None, single_instance.WINDOW_CLASS, None)
        _must(api.RegisterClassExW(byref(kind)))
        self.handle = _must(api.CreateWindowExW(0, single_instance.WINDOW_CLASS, texts_de.APP_DE, 0x02CF0000, -2 ** 31, -2 ** 31, 1400, 900,
                                                None, None, module, None))   # WS_OVERLAPPEDWINDOW, WS_CLIPCHILDREN
        for name, control, style, text in (
                *((name, "STATIC", 0x81, "") for name in ("above", "below", "robot")),               # SS_CENTER, SS_NOPREFIX: „&“ is one
                *((name, "BUTTON", 0x10000, texts_de.BUTTONS_DE[name]) for name in BUTTON_IDS)):     # WS_TABSTOP
            self._children[name] = _must(api.CreateWindowExW(0, control, text, 0x40000000 | style, 0, 0, 0, 0, self.handle,
                                                             c_void_p(BUTTON_IDS.get(name, 0)), module, None))
        self._make_fonts()
        api.SetTimer(self.handle, 1, TICK_MS, None)
        api.ShowWindow(self.handle, 3)                                   # SW_MAXIMIZE, as today's window
        api.UpdateWindow(self.handle)

    def run(self) -> None:
        """Until ``end``."""
        message = ctypes.create_string_buffer(64)                        # a MSG
        while self.api.GetMessageW(message, None, 0, 0) > 0:
            if self._screen is None or self._screen.name == m.PAGE or not self.api.IsDialogMessageW(self.handle, message):
                self.api.TranslateMessage(message)
                self.api.DispatchMessageW(message)

    def _on_message(self, handle, message, wparam, lparam) -> int:
        try:
            answer = self._answer(message, wparam, lparam)
        except BaseException as error:   # noqa: BLE001 - nothing of Python's crosses into Windows; each kind is said once
            answer = None
            if (what := (message, type(error))) not in self._said:
                self._said.add(what)
                traceback.print_exc(file=sys.stderr)
        return self.api.DefWindowProcW(handle, message, wparam, lparam) if answer is None else answer

    def _answer(self, message: int, wparam: int, lparam: int):
        if message == WM_APP:
            while True:
                try:
                    task = self._tasks.get_nowait()
                except queue.Empty:
                    return 0
                task()
        elif message == WM_TIMER:
            if self.control is not None:
                self.control.tick()
            self.listener.tick()
        elif message == WM_CLOSE:
            self.listener.x()
        elif message == WM_COMMAND:
            for button, number in BUTTON_IDS.items():
                if number == wparam & 0xFFFF:
                    self.listener.pressed(button)
        elif message == WM_QUERYENDSESSION:
            if lparam & ENDSESSION_CLOSEAPP:                             # a setup program that wants our files, not a logoff
                self.log("a setup program asked the app to end: no")
                return 0
            self.api.ShutdownBlockReasonCreate(self.handle, texts_de.LOGOFF_DE)
            return 1
        elif message == WM_ENDSESSION:
            if wparam and not lparam & ENDSESSION_CLOSEAPP:
                self.listener.session_ends()
            self.api.ShutdownBlockReasonDestroy(self.handle)
        elif message == self._show_message:
            self.front()
            return single_instance.CLOSING if self.listener.closing() else single_instance.SHOWN
        elif message == WM_SIZE:
            self._arrange()
        elif message == WM_MOVE:
            if self.control is not None:
                self.control.moved()
        elif message == WM_SETFOCUS:
            self._focus()
        elif message == WM_DPICHANGED:
            place = com.RECT.from_address(lparam)
            self._make_fonts()
            self.api.MoveWindow(self.handle, place.left, place.top, place.right - place.left, place.bottom - place.top, 1)
        elif message == WM_CTLCOLORSTATIC:
            self.api.SetTextColor(wparam, INK)
            self.api.SetBkColor(wparam, PAPER)
            return self._paper
        elif message == WM_DESTROY:
            self.api.PostQuitMessage(0)
        else:
            return None
        return 0

    def _focus(self) -> None:
        if self._screen is None:
            return
        if self._screen.name == m.PAGE:
            if self.control is not None:
                self.control.focus()
        elif self._screen.buttons:
            self.api.SetFocus(self._children[self._screen.buttons[0]])

    # ── its own panel ──────────────────────────────────────────────────────
    def _make_fonts(self) -> None:
        old, scale = self._fonts, (self.api.GetDpiForWindow(self.handle) or 96) / 96
        self._scale = scale
        self._fonts = tuple(self.api.CreateFontW(-round(size * scale), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
                            for size, weight in ((28, 600), (16, 400)))
        for name, child in self._children.items():
            self.api.SendMessageW(child, WM_SETFONT, self._fonts[name != "above"], 1)
        for font in old:
            self.api.DeleteObject(font)

    def _arrange(self) -> None:
        area = com.RECT()
        self.api.GetClientRect(self.handle, byref(area))
        if self.control is not None:
            self.control.fit(area)
        if self._screen is None or self._screen.name == m.PAGE:
            return

        def px(size: int) -> int:
            return round(size * self._scale)
        width = min(px(560), area.right - 2 * px(24))
        left = (area.right - width) // 2
        above, below = texts_de.PANELS_DE[self._screen.name]
        heights = [self._height(text, font, width) for text, font in (
            (above, self._fonts[0]), (below.replace("{}", self._screen.detail), self._fonts[1]), (texts_de.ROBOT_DE[self._screen.robot], self._fonts[1]))]
        button, gap = px(40), px(16)
        top = max(px(24), (area.bottom - sum(heights) - (len(self._screen.buttons) and button) - 3 * gap) // 2)
        for name, height in zip(("above", "below", "robot"), heights):
            self.api.MoveWindow(self._children[name], left, top, width, height, 1)
            top += height + gap
        each = min(px(240), (width - gap * (len(self._screen.buttons) - 1)) // max(1, len(self._screen.buttons)))
        left = (area.right - each * len(self._screen.buttons) - gap * (len(self._screen.buttons) - 1)) // 2
        for name in self._screen.buttons:
            self.api.MoveWindow(self._children[name], left, top, each, button, 1)
            left += each + gap
        self.api.InvalidateRect(self.handle, None, 1)

    def _height(self, text: str, font, width: int) -> int:
        if not text:
            return 0
        device, area = self.api.GetDC(self.handle), com.RECT(0, 0, width, 0)
        before = self.api.SelectObject(device, font)
        self.api.DrawTextW(device, text, -1, byref(area), 0xC11)         # DT_CALCRECT, DT_WORDBREAK, DT_CENTER, DT_NOPREFIX
        self.api.SelectObject(device, before)
        self.api.ReleaseDC(self.handle, device)
        return area.bottom


class Control:
    """One browser in the window, from the order for it to its end. What it hears after ``close`` is nobody's any more."""

    def __init__(self, window: Window) -> None:
        self._window = window
        self._deadline = time.monotonic() + BROWSER_S                    # of its first answer; a PC that sleeps meanwhile tries again
        self._environment = self._controller = self._view = None
        self._goal = None                        # (url, origin), until it is on its way
        self._origin = None
        self._is_there = False                   # its page has loaded
        self._over = self._closed = False
        threading.Thread(target=self._look_at_the_folder, daemon=True, name="webview-profile").start()

    # ── what the window asks ───────────────────────────────────────────────
    def go(self, url: str, origin: str) -> None:
        self._goal = url, origin
        self._leave()

    def close(self) -> None:
        self._over = self._closed = True
        self._tells("Close")
        self._controller = self._view = None

    def visible(self, yes: bool) -> None:
        self._tells("put_IsVisible", int(yes))

    def fit(self, area) -> None:
        self._tells("put_Bounds", area)

    def moved(self) -> None:
        self._tells("NotifyParentWindowPositionChanged")

    def focus(self) -> None:
        self._tells("MoveFocus", VALUES["MOVE_FOCUS_REASON_PROGRAMMATIC"])

    def _tells(self, method: str, *given) -> None:
        """One whose browser has just died refuses everything: how that goes on is ``ProcessFailed``'s to say."""
        if self._controller is not None:
            try:
                self._controller.call(method, *given)
            except OSError as error:
                self._window.log(f"the browser refused: {error}")

    def ask(self, script: str, answer) -> bool:
        """``False``: there is nobody to ask."""
        def said(code: int, result: str) -> None:
            value = json.loads(result) if code >= 0 and result else None
            self._window.soon(lambda: answer(value))
        try:
            self._view.call("ExecuteScript", script, com.handler("ICoreWebView2ExecuteScriptCompletedHandler", said))
        except (AttributeError, OSError):        # there is no page, or it has just died
            return False
        return True

    def tick(self) -> None:
        if self._view is None and not self._over and time.monotonic() >= self._deadline:
            self._fail("webview2 silent", "nothing was heard of it")

    # ── from the order to the page ─────────────────────────────────────────
    def _look_at_the_folder(self) -> None:
        """Beside the window: a disk may take its time. A folder it cannot use, WebView2 says nothing of at all (run 51690425697: 40 s)."""
        why = None
        try:
            crash_dumps(self._window.profile)
            self._window.profile.mkdir(parents=True, exist_ok=True)
            trial = self._window.profile / f"write-{os.getpid()}.tmp"
            trial.write_bytes(b"EduBotics" * 1000)
            trial.unlink()
        except OSError as error:
            why = f"{type(error).__name__} {getattr(error, 'winerror', None)}"
        self._window.soon(lambda: self._over or (self._make() if why is None else self._fail("webview2 folder", why)))

    def _make(self) -> None:
        options = com.implement({
            "ICoreWebView2EnvironmentOptions": {
                "get_AdditionalBrowserArguments": lambda out: com.give_text("", out), "get_Language": lambda out: com.give_text("de-DE", out),
                "get_TargetCompatibleBrowserVersion": lambda out: com.give_text(LEAST_VERSION, out),
                "get_AllowSingleSignOnUsingOSPrimaryAccount": lambda out: _give_number(0, out)},
            "ICoreWebView2EnvironmentOptions3": {"get_IsCustomCrashReportingEnabled": lambda out: _give_number(1, out)}})
        try:
            make = ctypes.WinDLL(str(self._window.parts / "WebView2Loader.dll")).CreateCoreWebView2EnvironmentWithOptions
        except OSError as error:
            self._fail("cannot start", f"its loader: {type(error).__name__} {getattr(error, 'winerror', None)}")
            return
        make.restype, make.argtypes = c_int32, (c_wchar_p, c_wchar_p, c_void_p, c_void_p)
        code = make(None, str(self._window.profile), options, com.handler(
            "ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler", self._on_environment))
        if code < 0:
            self._refused(code)

    def _on_environment(self, code: int, environment) -> None:
        if self._over:
            return
        if code < 0 or environment is None:
            self._refused(code)
            return
        self._environment = environment.keep()
        self._environment.call("CreateCoreWebView2Controller", self._window.handle, com.handler(
            "ICoreWebView2CreateCoreWebView2ControllerCompletedHandler", self._on_controller))

    def _on_controller(self, code: int, controller) -> None:
        if controller is not None and self._over:
            controller.keep().call("Close")
            return
        if self._over:
            return
        if code < 0 or controller is None:
            self._refused(code)
            return
        self._controller = controller.keep()
        try:
            view = self._controller.get("CoreWebView2")
            self._lock(view)
            area = com.RECT()
            self._window.api.GetClientRect(self._window.handle, byref(area))
            self.fit(area)
            self.visible(False)
        except (OSError, AttributeError, TypeError, RuntimeError) as error:
            self._fail("webview2 too old" if getattr(error, "code", None) == com.E_NOINTERFACE else "unlocked", str(error))
            return
        self._view = view
        browser = view.get("BrowserProcessId")
        self._window.log(f"the browser is there: WebView2 {self._environment.get('BrowserVersionString')}, process {browser}")
        try:
            held, others = jobs.hold_to(browser, spawn.STUDENT_SEES)
            self._window.log(f"behind the arm and before other programs: {held}{'; not ' + ', '.join(others) if others else ''}")
        except OSError as error:                 # the page comes all the same
            self._window.log(f"the browser keeps its own priorities ({error})")
        self._leave()

    def _lock(self, view) -> None:
        """Every rule of the page, before it has an address. One that cannot be set is the end of this control."""
        settings = view.get("Settings").query("ICoreWebView2Settings9")
        for name, value in SETTINGS.items():
            settings.put(name, value)
        view.on("NavigationStarting", self._on_navigation)
        view.on("FrameNavigationStarting", self._on_frame)
        view.call("AddWebResourceRequestedFilter", "*", VALUES["WEB_RESOURCE_CONTEXT_DOCUMENT"])
        view.on("WebResourceRequested", self._on_request)
        view.on("NewWindowRequested", self._on_new_window)
        view.on("PermissionRequested", lambda args: args.put("State", VALUES["PERMISSION_STATE_DENY"]))
        view.query("ICoreWebView2_4").on("DownloadStarting", self._on_download)
        view.query("ICoreWebView2_18").on("LaunchingExternalUriScheme", lambda args: args.put("Cancel", 1))
        view.on("NavigationCompleted", self._on_navigated)
        view.on("ProcessFailed", self._on_failed)
        self._controller.query("ICoreWebView2Controller4").put("AllowExternalDrop", 0)
        self._controller.query("ICoreWebView2Controller2").put("DefaultBackgroundColor", com.COLOR(255, PAPER & 255, PAPER >> 8 & 255, PAPER >> 16))
        if self._window._forgets:
            profile = view.query("ICoreWebView2_13").get("Profile").query("ICoreWebView2Profile2")
            profile.call("ClearBrowsingData", FORGOTTEN, com.handler("ICoreWebView2ClearBrowsingDataCompletedHandler", self._on_forgotten))

    def _on_forgotten(self, code: int) -> None:
        self._window._forgets = code < 0
        if code < 0:
            self._window.log(f"the browser did not forget the last session: 0x{code & 0xFFFFFFFF:08x}")

    def _leave(self) -> None:
        if self._goal is not None and self._view is not None:
            (url, self._origin), self._goal = self._goal, None
            try:
                self._view.call("Navigate", url)
            except OSError as error:
                self._breaks(str(error))

    # ── what the page does ─────────────────────────────────────────────────
    # A handler that fails has decided nothing, and the browser goes on: so each one refuses first, and takes it back for what is ours.
    def _is_ours(self, url: str) -> bool:
        return self._origin is not None and url.startswith(self._origin + "/")

    def _on_navigation(self, args) -> None:
        args.put("Cancel", 1)
        if self._is_ours(args.get("Uri")):
            args.put("Cancel", 0)
        else:
            self._window.log("the page wanted to go somewhere else: it stays")

    def _on_frame(self, args) -> None:
        args.put("Cancel", 1)
        if self._is_ours(url := args.get("Uri")) or url == "about:blank":
            args.put("Cancel", 0)

    def _on_request(self, args) -> None:
        try:
            ours = self._is_ours(args.get("Request").get("Uri"))
        except OSError as error:
            self._window.log(f"a request without an address is refused: {error}")
            ours = False
        if not ours:
            answer = c_void_p()
            self._environment.call("CreateWebResourceResponse", None, 403, "Forbidden", "", byref(answer))
            args.put("Response", answer)

    def _on_new_window(self, args) -> None:
        args.put("Handled", 1)
        url = args.get("Uri")
        self._tell(lambda: self._window.listener.link(url))

    def _on_download(self, args) -> None:
        args.put("Cancel", 1)
        if self._is_ours(args.get("DownloadOperation").get("Uri").removeprefix("blob:")):
            args.put("Cancel", 0)
        else:
            self._window.log("a download from somewhere else was refused")

    def _on_navigated(self, args) -> None:
        if args.get("IsSuccess"):
            if not self._is_there:
                self._is_there = True
                self._tell(lambda: self._window.listener.loaded())
        elif not self._is_there:
            self._breaks(f"its page did not load ({args.get('WebErrorStatus')})")
        else:                                    # it was held, became a download, or the page is gone: the page itself knows
            self.ask(WHERE_IT_IS, lambda where: where == self._origin or self._over or self._breaks("its page is gone"))

    def _on_failed(self, args) -> None:
        kind = args.get("ProcessFailedKind")
        if kind == VALUES["PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED"]:
            self._breaks("the browser's process ended")
        elif kind == VALUES["PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED"]:
            self._breaks("the page's process ended")
        else:                                    # one that hangs is asked about at the X; the others come back by themselves
            self._window.log(f"a process of the browser failed (kind {kind})")

    # ── how it is said ─────────────────────────────────────────────────────
    def _tell(self, says) -> None:
        """After the browser's call has returned: what follows may close it."""
        self._window.soon(lambda: self._over or says())

    def _breaks(self, why: str) -> None:
        self._ends(f"the window's page broke: {why}", lambda: self._window.listener.page_broke())

    def _ends(self, line: str, says) -> None:
        """It is of no use any more, said once: the next page gets a control of its own."""
        self._window.log(line)
        if not self._over:
            if self._window.control is self:
                self._window.control = None
            self._window.soon(lambda: self._closed or (self.close(), says()))                # the host may have given it up meanwhile
            self._over = True

    def _refused(self, code: int) -> None:
        code &= 0xFFFFFFFF
        self._fail("webview2 missing" if code in (E_FILE_NOT_FOUND, E_UNINSTALLED) else
                   "webview2 folder" if code in OF_THE_FOLDER else "webview2 silent", f"0x{code:08x}")

    def _fail(self, panel: str, why: str) -> None:
        self._ends(f"no browser: {panel} ({why})", lambda: self._window.listener.no_browser(panel))


def box_without_a_window(text: str) -> None:
    """One sentence where there is no window of ours: a box needs nothing of what may be missing."""
    try:
        box = ctypes.WinDLL("user32").MessageBoxW
        box.restype, *box_types = FUNCTIONS["user32"]["MessageBoxW"]
        box.argtypes = tuple(box_types)
        box(None, text, texts_de.APP_DE, 0x10030)
    except (AttributeError, OSError):            # no Windows either
        print(text, file=sys.stderr)


def crash_dumps(profile: Path) -> None:
    """The browser's own (``IsCustomCrashReportingEnabled``: none is sent to anybody) stay for whoever looks for a fault: the newest
    ``DUMPS_KEPT``, for ``DUMPS_DAYS``."""
    found = []
    for path in (profile / "EBWebView" / "Crashpad").rglob("*.dmp"):
        try:
            found.append((path.stat().st_mtime, path))
        except OSError:
            pass
    for place, (at, path) in enumerate(sorted(found, reverse=True)):
        if place >= DUMPS_KEPT or time.time() - at > DUMPS_DAYS * 86400:
            path.unlink(missing_ok=True)


def _give_number(number: int, out) -> int:
    ctypes.cast(out, POINTER(c_int32))[0] = number
    return com.S_OK


def _must(done):
    if not done:
        raise ctypes.WinError(ctypes.get_last_error())
    return done
