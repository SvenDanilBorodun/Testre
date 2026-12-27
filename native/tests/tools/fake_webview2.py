# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A Windows with a WebView2 in it, in Python, for the host's window (spec C, C4-12a).

``Pc`` is the libraries ``app_window.py`` calls, through ctypes with the prototypes it declares (``fake_dll``): one window, its message
queue, the loader. ``Theirs`` is a COM object of the browser's, called by number out of its own table, exactly as the real one is, and
stricter: a call on another thread than the window's, any ``Release`` and any call of an object that was only lent and has gone back are
written into ``Pc.wrong``, where the real one would end the process; so are a handler that answers ``QueryInterface`` wrongly and a text
of the browser's nobody freed. Nothing here uses ``edubotics_host.webview2_com``. What the real browser does is ``test_host_on_windows.py``'s."""

from __future__ import annotations

import collections
import ctypes
from ctypes import c_int32, c_int64, c_void_p
import sys
import threading
import time
import uuid

import fake_dll
from edubotics_host import app_window as window
from edubotics_host.webview2_api import INTERFACES

TYPES = {"BOOL": c_int32, "INT32": c_int32, "int": c_int32, "UINT32": ctypes.c_uint32, "UINT": ctypes.c_uint32, "INT64": c_int64, "UINT64": ctypes.c_uint64,
         "double": ctypes.c_double, "HRESULT": c_int32, "HWND": c_void_p, "LPCWSTR": ctypes.c_wchar_p, "EventRegistrationToken": c_int64,
         "RECT": ctypes.c_int32 * 4, "COREWEBVIEW2_COLOR": c_int32}
CONVENTION = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)


class _Rect(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in ("left", "top", "right", "bottom")]


class _Color(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint8) for name in ("a", "r", "g", "b")]


TYPES.update({"RECT": _Rect, "COREWEBVIEW2_COLOR": _Color})
KNOWN = {name for functions in window.FUNCTIONS.values() for name in functions}
IUNKNOWN, AGILE = "00000000-0000-0000-c000-000000000046", "94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90"        # the second one nobody here is
UNKNOWN = (("QueryInterface", ("GUID*", "void**")), ("AddRef", ()), ("Release", ()))


def _type(name: str):
    return c_void_p if name.endswith("*") else TYPES.get(name, c_int32)


def _every(interface: str) -> tuple:
    return UNKNOWN if interface == "IUnknown" else _every(INTERFACES[interface][1]) + INTERFACES[interface][2]


class Theirs:
    """``does``: what each method does, ``{"get_Uri": "text", "Close": function(*given), …}``; a value is what a ``get_`` gives. Every call but
    the ones about itself is in ``calls``. ``not_there``: interfaces an old runtime has not."""

    def __init__(self, pc: "Pc", *interfaces, not_there=(), **does) -> None:
        self.pc, self.does, self.calls, self.handlers = pc, does, [], {}
        self._faces, self._keep = {}, []
        self.counted, self.gone = 0, False       # how often it is the host's; and it was only lent
        for interface in interfaces:
            thunks = [CONVENTION(c_int32, c_void_p, *map(_type, types))(self._method(name, types)) for name, types in _every(interface)]
            table = (c_void_p * len(thunks))(*[ctypes.cast(thunk, c_void_p).value for thunk in thunks])
            face = c_void_p(ctypes.addressof(table))
            self._keep.append((thunks, table, face))
            names = [interface]
            while INTERFACES[names[-1]][1] != "IUnknown":
                names.append(INTERFACES[names[-1]][1])
            for name in names:
                if name not in not_there:
                    self._faces.setdefault(INTERFACES[name][0], ctypes.addressof(face))
        self.pointer = ctypes.addressof(self._keep[0][2])
        pc.objects.append(self)

    def _method(self, name: str, types: tuple):
        def called(this, *given) -> int:
            if threading.get_ident() != self.pc.thread:
                self.pc.wrong.append(f"{name} on another thread")
            if self.gone:
                self.pc.wrong.append(f"{name} of something that was only lent")
            if name == "QueryInterface":
                address = self._faces.get(str(uuid.UUID(bytes_le=ctypes.string_at(given[0], 16))))
                ctypes.cast(given[1], ctypes.POINTER(c_void_p))[0] = address
                self.counted += bool(address)
                return 0 if address else -2147467262
            if name == "AddRef":
                self.counted += 1
                return self.counted + 1
            if name == "Release":
                self.pc.wrong.append("Release: it is somebody else's now")
                return 0
            given = tuple((value.left, value.top, value.right, value.bottom) if isinstance(value, _Rect) else
                          (value.a, value.r, value.g, value.b) if isinstance(value, _Color) else value for value in given)
            self.calls.append((name, *given))
            does = self.does.get(name)
            if name.startswith("add_"):
                self.handlers.setdefault(name[4:], []).append(given[0])
            if callable(does):
                return does(*given) or 0
            if isinstance(does, int) and does < 0:                      # it refuses
                return does
            if name.startswith("get_"):
                self._give(types[0][:-1], given[0], does)
            return 0
        return called

    def _give(self, kind: str, out: int, value) -> None:
        if kind == "LPWSTR":
            ctypes.cast(out, ctypes.POINTER(c_void_p))[0] = given = self.pc.text(value or "")
            self.pc.to_free.add(given)
        elif kind.endswith("*"):
            ctypes.cast(out, ctypes.POINTER(c_void_p))[0] = value.pointer if value is not None else None
            if value is not None:
                value.counted += 1
        else:
            ctypes.cast(out, ctypes.POINTER(_type(kind)))[0] = value or 0

    def happens(self, event: str, args: "Theirs" = None) -> None:
        """``event`` reaches everybody who asked for it, on the window's thread."""
        for handler in self.handlers[event]:
            kind = dict(_every(next(name for name in self._names() if "add_" + event in dict(_every(name)))))["add_" + event][0][:-1]
            call(self.pc, handler, kind, self.pointer, args.pointer if args else None)

    def _names(self) -> list:
        return [name for name, (iid, _, _) in INTERFACES.items() if iid in self._faces]

    def put(self, name: str):
        """The last value ``put_<name>`` was called with, or ``None``."""
        return next((call[1] for call in reversed(self.calls) if call[0] == "put_" + name), None)


def ask_for(address: int, iid: str) -> tuple:
    """``QueryInterface`` of an object of the host's: its answer, and what it wrote."""
    table, out = ctypes.cast(address, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0], c_void_p(1)
    wanted = (ctypes.c_uint8 * 16).from_buffer_copy(uuid.UUID(iid).bytes_le)
    return CONVENTION(c_int32, c_void_p, c_void_p, c_void_p)(table[0])(address, ctypes.addressof(wanted), ctypes.addressof(out)), out.value


def call(pc: "Pc", handler: int, kind: str, *given) -> int:
    """``Invoke`` of a handler of the host's, by its number, as the browser does it: it asks what the handler is first, and what it hands
    over is its own again afterwards."""
    for iid, wanted in ((IUNKNOWN, (0, handler)), (INTERFACES[kind][0], (0, handler)), (AGILE, (-2147467262, None))):
        if (said := ask_for(handler, iid)) != wanted:
            pc.wrong.append(f"{kind} is asked for {iid} and says {said}")
    (_, types), = INTERFACES[kind][2]
    table = ctypes.cast(handler, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0]
    code = CONVENTION(c_int32, c_void_p, *map(_type, types))(table[3])(handler, *given)
    for each in pc.objects:
        each.gone |= each.pointer in given and not each.counted
    return code


class Pc(fake_dll.FakeDll):
    """``answers``: what the loader's function returns at once, a negative number: it refuses. ``environment`` and ``controller``: the code
    their handlers get, ``None``: nobody is ever told. ``not_there``: interfaces this runtime has not."""

    PAGE_INTERFACES = ("ICoreWebView2_18", "ICoreWebView2_13", "ICoreWebView2_4")

    def __init__(self, answers: int = 0, environment=0, controller=0, not_there=(), **view) -> None:
        self.answers, self.codes, self.not_there, self.view_does = answers, (environment, controller), not_there, view
        self.forgets = 0                         # what a ``ClearBrowsingData`` is answered with
        self.thread, self.wrong, self.objects = None, [], []
        self.windows, self.front, self.boxes, self.reasons, self.quit = {}, [], [], [], False
        self.focused, self.iconic, self.dialog_keys, self.shutdown_level = None, 0, [], None
        self.made: list = []                     # the arguments of each order for an environment
        self.views, self.controllers, self.settings, self.profiles, self.environments = [], [], [], [], []
        self.scripts: list = []
        self.held: list = []                     # whom the window held to which priority class
        self.holds_nobody = False
        self._messages: collections.deque = collections.deque()
        self._there = threading.Condition()
        self._texts: dict = {}
        self.to_free: set = set()                # texts the host got, until it gives them back
        self._message = None
        self._procedure = None

    def install(self, monkeypatch) -> "Pc":
        """On Windows only the window's own calls are ours; the account, the locks and the processes stay real there. The browser is none, so
        nobody is held to a priority: another program has its number."""
        from edubotics_proc import jobs

        monkeypatch.setattr(jobs, "hold_to", lambda pid, priority: self._held(pid, priority))
        if sys.platform != "win32":
            return super().install(monkeypatch)
        real = ctypes.WinDLL

        class Either:
            def __init__(this, name, **how) -> None:
                this._load = lambda: real(name, **how)

            def __getattr__(this, name: str):
                if name == "_dll":               # once: the types somebody gives a function are the library object's
                    this._dll = this._load()
                    return this._dll
                return getattr(self if hasattr(type(self), "do_" + name) or name in KNOWN else this._dll, name)
        monkeypatch.setattr(ctypes, "WinDLL", Either)
        return self

    def _held(self, pid: int, priority: int) -> tuple:
        self.held.append((pid, priority))
        if self.holds_nobody:
            raise OSError("access is denied")
        return [pid], []

    # ── memory ─────────────────────────────────────────────────────────────
    def text(self, value: str) -> int:
        content = ctypes.create_unicode_buffer(value)
        self._texts[ctypes.addressof(content)] = content
        return ctypes.addressof(content)

    def do_CoTaskMemAlloc(self, size):
        memory = ctypes.create_string_buffer(size)
        self._texts[ctypes.addressof(memory)] = memory
        return ctypes.addressof(memory)

    def do_CoTaskMemFree(self, memory):
        self.to_free.discard(memory)
        if self._texts.pop(memory, None) is None:
            self.wrong.append("memory given back twice, or not its own")

    def do_CoInitializeEx(self, reserved, how):
        assert how == 2, "one apartment"
        self.thread = threading.get_ident()
        return 0

    # ── the window ─────────────────────────────────────────────────────────
    def do_RegisterClassExW(self, kind):
        assert kind.contents.cbSize == ctypes.sizeof(window.WNDCLASSEXW)
        self._procedure = window.WNDPROC(ctypes.cast(kind.contents.lpfnWndProc, c_void_p).value)        # the address, not the caller's memory
        return 1

    def do_CreateWindowExW(self, extended, name, text, style, x, y, width, height, parent, menu, module, more):
        assert name != "STATIC" or style & 0x80, "„&“ is a letter in a folder's name"
        handle = 0x7FFB_0000_1000 + len(self.windows)
        self.windows[handle] = {"class": name, "text": text, "id": menu, "parent": parent, "shown": 0, "place": (x, y, width, height), "font": None}
        return handle

    def child(self, text_or_id) -> dict:
        return next(each for each in self.windows.values() if each["parent"] and text_or_id in (each["text"], each["id"]))

    def panel(self) -> tuple:
        """What a student sees: the texts and the buttons, nothing where it is hidden or empty."""
        shown = [each for each in self.windows.values() if each["parent"] and each["shown"]]
        return tuple(each["text"] for each in shown if each["class"] == "STATIC" and each["text"]), tuple(each["text"] for each in shown if each["class"] == "BUTTON")

    def do_SetWindowTextW(self, handle, text):
        self.windows[handle]["text"] = text
        return 1

    def do_ShowWindow(self, handle, how):
        self.windows[handle]["shown"] = how
        if how == 9:
            self.iconic = 0
        return 1

    def do_MoveWindow(self, handle, x, y, width, height, again):
        assert width >= 0 and height >= 0
        self.windows[handle]["place"] = (x, y, width, height)
        return 1

    def do_GetClientRect(self, handle, area):
        area.contents.right, area.contents.bottom = 1400, 860
        return 1

    def do_DrawTextW(self, device, text, length, area, flags):
        assert flags & 0xC00 == 0xC00, "it only measures, and „&“ is a letter"
        area.contents.bottom = 20 * (1 + len(text) * 8 // max(1, area.contents.right))
        return area.contents.bottom

    def do_GetDpiForWindow(self, handle):
        return 96

    def do_SendMessageW(self, handle, message, wparam, lparam):
        self.windows[handle]["font"] = wparam
        return 0

    def do_SetFocus(self, handle):
        self.focused = self.windows[handle]["text"]
        return 0

    def do_IsIconic(self, handle):
        return self.iconic

    def do_SetForegroundWindow(self, handle):
        self.front.append(handle)
        return 1

    def do_MessageBoxW(self, owner, text, title, kind):
        self.boxes.append(text)
        return 1

    def do_ShutdownBlockReasonCreate(self, handle, why):
        self.reasons.append(why)
        return 1

    def do_ShutdownBlockReasonDestroy(self, handle):
        self.reasons.append(None)
        return 1

    def do_SetCurrentProcessExplicitAppUserModelID(self, name):
        self.app_id = name
        return 0

    def do_SetProcessShutdownParameters(self, level, flags):
        self.shutdown_level = level
        return 1

    def do_RegisterWindowMessageW(self, name):
        return 0xC123

    def do_DestroyWindow(self, handle):
        self._procedure(handle, window.WM_DESTROY, 0, 0)
        return 1

    def do_PostQuitMessage(self, code):
        with self._there:
            self.quit = True
            self._there.notify_all()

    def do_DefWindowProcW(self, handle, message, wparam, lparam):
        return -77                               # so a test sees what was left to Windows

    def do_PostMessageW(self, handle, message, wparam, lparam):
        return self.later(lambda: self.send(message, wparam, lparam))

    def later(self, does) -> int:
        """On the window's thread, in its order: a message, or what the browser does."""
        with self._there:
            self._messages.append(does)
            self._there.notify_all()
        return 1

    def do_GetMessageW(self, message, handle, least, most):
        with self._there:
            while not self._messages:
                if self.quit:
                    return 0
                self._there.wait()
            self._message = self._messages.popleft()
        return 1

    def do_IsDialogMessageW(self, handle, message):
        return 0

    def do_DispatchMessageW(self, message):
        self._message()
        return 0

    def send(self, message: int, wparam: int = 0, lparam: int = 0) -> int:
        """As Windows sends it: straight to the window, on its thread."""
        return self._procedure(next(iter(self.windows)), message, wparam, lparam)

    def __getattr__(self, name: str):
        if name.startswith("do_"):
            raise AttributeError(name)
        if name in KNOWN and not hasattr(type(self), "do_" + name):       # what only has to succeed
            setattr(type(self), "do_" + name, lambda self, *given: 1)
        return super().__getattr__(name)

    # ── the browser ────────────────────────────────────────────────────────
    def do_CreateCoreWebView2EnvironmentWithOptions(self, program, folder, options, handler):
        self.made.append((program, folder, self._read(options)))
        if self.answers >= 0 and self.codes[0] is not None:
            environment = Theirs(self, "ICoreWebView2Environment", get_BrowserVersionString="150.0.1.2",
                                 CreateCoreWebView2Controller=self._controller, CreateWebResourceResponse=self._response)
            self.environments.append(environment)
            self.later(lambda: call(self, handler, "ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler", self.codes[0],
                                    environment.pointer if self.codes[0] >= 0 else None))
        return self.answers

    def _read(self, options: int) -> dict:
        """The options as the loader reads them."""
        found = {}
        for interface in ("ICoreWebView2EnvironmentOptions", "ICoreWebView2EnvironmentOptions3"):
            table, out = ctypes.cast(options, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0], c_void_p()
            iid = (ctypes.c_uint8 * 16).from_buffer_copy(uuid.UUID(INTERFACES[interface][0]).bytes_le)
            if CONVENTION(c_int32, c_void_p, c_void_p, c_void_p)(table[0])(options, ctypes.addressof(iid), ctypes.addressof(out)) < 0:
                continue
            table = ctypes.cast(out.value, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0]
            for number, (name, types) in enumerate(_every(interface)):
                if name.startswith("get_"):
                    value = c_void_p()
                    code = CONVENTION(c_int32, c_void_p, c_void_p)(table[number])(out.value, ctypes.addressof(value))
                    assert code == 0, name
                    if types[0] == "LPWSTR*":
                        found[name[4:]] = ctypes.wstring_at(value.value)
                        self.do_CoTaskMemFree(value.value)
                    else:
                        found[name[4:]] = value.value or 0
        return found

    def _controller(self, parent: int, handler: int) -> None:
        assert parent == next(iter(self.windows))
        settings = Theirs(self, "ICoreWebView2Settings9", not_there=self.not_there)
        profile = Theirs(self, "ICoreWebView2Profile2", ClearBrowsingData=lambda kinds, done: self.later(
            lambda: call(self, done, "ICoreWebView2ClearBrowsingDataCompletedHandler", self.forgets)))
        view = Theirs(self, *self.PAGE_INTERFACES, not_there=self.not_there, **{
            "get_Settings": settings, "get_Profile": profile, "get_BrowserProcessId": 4711, "ExecuteScript": self._script, **self.view_does})
        controller = Theirs(self, "ICoreWebView2Controller4", get_CoreWebView2=view, not_there=self.not_there)
        self.views.append(view), self.controllers.append(controller), self.settings.append(settings), self.profiles.append(profile)
        if self.codes[1] is not None:
            self.later(lambda: call(self, handler, "ICoreWebView2CreateCoreWebView2ControllerCompletedHandler", self.codes[1],
                                    controller.pointer if self.codes[1] >= 0 else None))

    def _response(self, content, status, reason, headers, out) -> None:
        response = Theirs(self, "ICoreWebView2WebResourceResponse", status=status)
        ctypes.cast(out, ctypes.POINTER(c_void_p))[0] = response.pointer

    def _script(self, script: str, handler: int) -> None:
        self.scripts.append((script, lambda result, code=0: self.later(
            lambda: call(self, handler, "ICoreWebView2ExecuteScriptCompletedHandler", code, result))))

    def args(self, interface: str, **does) -> Theirs:
        return Theirs(self, interface, **{f"get_{name}": value for name, value in does.items()})


def until(so, within_s: float = 30.0) -> None:
    end = time.monotonic() + within_s
    while not so():
        assert time.monotonic() < end, "it never came"
        time.sleep(0.002)
