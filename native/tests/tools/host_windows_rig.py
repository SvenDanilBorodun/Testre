# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The app on a real Windows with a real WebView2 (spec C, C4-12a): its host as a process, its window looked at and handled from
outside, a page that does what a test orders and says what it saw, and a second server that hears whatever leaves the window.

It needs no desktop anybody sees: a window is found by its class and its process, and what is on it is read by style, because Windows
calls nothing visible in a session without one (run 51690425697)."""

from __future__ import annotations

import contextlib
import ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.parse

import product_path
import station_children
from station_rig import STATION, a_port_of_its_own
from test_front_local_zone import WEB_FILES, write_web
from edubotics_host.host import DEAF_S
from edubotics_station.static import PAGE_POLICY

WITHIN_S = 120.0         # a browser's first start on a machine took 8.3 s
QUIET_S = 1.0            # so long nothing more is heard of an order; what one leads to takes milliseconds

# The host's own ``__main__`` with what a test has to see or to replace: the station with stand-ins for the robot's children, the
# programs a link would open, the boxes nobody would click away.
HOST = product_path.CODE + """
import json, sys
given = json.loads(sys.argv[1])
sys.argv[1:] = sys.argv[2:]
from edubotics_proc import spawn
made = spawn.python_argv
if given["station"]:
    spawn.python_argv = lambda *rest: made("-c", given["station"], *given["before"], *rest[2:]) if rest[:2] == ("-m", "edubotics_station") else made(*rest)
from edubotics_host import __main__ as start, app_window as window, external_links, host, machine, single_instance
def note(what, text):
    with open(given["notes"], "a", encoding="utf-8") as file:
        file.write(json.dumps([what, text]) + "\\n")
external_links.open_it = lambda target: note("link", target)
window.Window.box = lambda self, text: note("box", text)
window.box_without_a_window = lambda text: note("box", text)
exec(given["more"])
start.entry(sys.argv[1:])
"""

# The page's script is a file, as in the product, so that ``PAGE_POLICY`` lets it run. What it tells the ear and what it is ordered to do
# the policy refuses: ``App.start`` takes it away, or says what else is allowed (``EAR_TOO``).
PAGE = """<!doctype html><html><head><link rel="manifest" href="/manifest.json"><title>EduBotics</title></head><body><p>Seite</p>
<script src="/static/js/page.js"></script></body></html>"""
EAR_TOO = PAGE_POLICY.replace("connect-src 'self'", "connect-src 'self' http://127.0.0.1:%d/said/") + "; script-src 'self' 'unsafe-eval'"
PAGE_JS = """
const EAR = 'http://127.0.0.1:%(ear)d', id = Math.random().toString(36).slice(2), evil = EAR + '/evil/';
const say = (what, more = {}) => fetch(EAR + '/said/' + what + '?' + new URLSearchParams({id, ...more}), {mode: 'no-cors', cache: 'no-store'}).catch(() => {});
const post = (path) => fetch('/api/system' + path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'})
  .then(async (answer) => say('answer', {path, status: answer.status, body: await answer.text()}));
let mind = 'takes the x', done = 0;
window.addEventListener('edubotics:close-requested', (event) => {
  say('x', {mind});
  if (mind === 'leaves the x') return;
  event.preventDefault();
  if (mind === 'takes the x') post('/host/close');
});
const fresh = new URLSearchParams(location.search).get('fresh') || '';
if (fresh) sessionStorage.setItem('edubotics_boot_scrub', fresh);
say('hello', {url: location.href, fresh, kept: localStorage.getItem('kept') || '', language: navigator.language, bridge: typeof window.pywebview,
  post: typeof (window.chrome && chrome.webview && chrome.webview.postMessage), host: (document.getElementById('edubotics-host') || {}).textContent || ''});
setInterval(async () => {
  const order = await (await fetch('/version.json', {cache: 'no-store'})).json();
  if (order.n > done) {
    done = order.n;
    await say('takes', {n: order.n});
    try { eval(order.js); } catch (error) { say('error', {error}); }
  }
}, 50);
document.addEventListener('securitypolicyviolation', (event) => event.blockedURI.includes('/said/')     // or it tells of its own telling, for ever
  || say('refused', {by: event.effectiveDirective, uri: event.blockedURI}));
"""


class Ear:
    """Everything that is sent to it: ``(path, what, headers)``."""

    def __init__(self) -> None:
        self.heard: list = []
        ear = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                split = urllib.parse.urlsplit(self.path)
                ear.heard.append((split.path, dict(urllib.parse.parse_qsl(split.query, keep_blank_values=True)), dict(self.headers)))
                body = b"<!doctype html><title>elsewhere</title><script>fetch('/evil/ran')</script>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                with contextlib.suppress(OSError):
                    self.wfile.write(body)
            do_POST = do_GET

            def log_message(self, *args) -> None:
                pass

            def handle(self) -> None:
                with contextlib.suppress(OSError):               # a page that is gone leaves in the middle
                    super().handle()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(30)

    def said(self, what: str, **more) -> list:
        return [given for path, given, _ in list(self.heard) if path == "/said/" + what and all(given.get(k) == str(v) for k, v in more.items())]

    def evil(self) -> list:
        """What got out: ``(path, headers)``."""
        return [(path, headers) for path, _, headers in list(self.heard) if not path.startswith("/said/") and path != "/favicon.ico"]

    def wait(self, what: str, since: int = 0, within_s: float = WITHIN_S, **more) -> dict:
        end = time.monotonic() + within_s
        while len(found := self.said(what, **more)) <= since:
            assert time.monotonic() < end, (what, more, [path for path, _, _ in self.heard[-10:]])
            time.sleep(0.01)
        return found[since]


class App:
    """One account on this PC. ``start`` is a click on the icon."""

    def __init__(self, folder: Path, parts: Path, **orders) -> None:
        self.folder, self.parts = folder, parts
        self.ear = Ear()
        self.stage = station_children.Stage(folder / "stage")
        self.stage.order(**orders)
        self.root = folder / "local" / "EduBoticsStation"
        self.root.mkdir(parents=True)
        self.port = a_port_of_its_own()
        (self.root / "settings.json").write_text(json.dumps({"port": self.port}))
        self.web = write_web(folder, {**WEB_FILES, "index.html": PAGE.encode(), "version.json": b'{"n": 0}', "manifest.json": b"{}",
                                      "static/js/page.js": (PAGE_JS % {"ear": self.ear.port}).encode()})
        self.notes = folder / "notes.txt"
        self.processes: list = []
        self._ordered = 0

    def __enter__(self) -> "App":
        return self

    def __exit__(self, *exc) -> None:
        import psutil

        family = []
        for process in self.processes:
            with contextlib.suppress(psutil.Error):
                family += [psutil.Process(process.pid), *psutil.Process(process.pid).children(recursive=True)]
        family += [psutil.Process(entry["pid"]) for entry in self.stage.journal(None, "starts") if psutil.pid_exists(entry["pid"])]
        for each in [*family, *self.stations()]:
            with contextlib.suppress(psutil.Error):
                each.kill()
        psutil.wait_procs(family, 30)
        for process in self.processes:
            process.wait(30)
            for reader in process.readers:
                reader.join(30)
            process.stdout.close()
        self.ear.close()

    def start(self, more: str = "", profile_is=None, station: str = STATION, pythonw: bool = False, values=None) -> subprocess.Popen:
        before = [str(Path(__file__).resolve().parent), str(self.stage.folder), json.dumps({"PAGE_POLICY": "", **(values or {})})]
        given = {"station": station, "before": before, "notes": str(self.notes), "more": more}
        python = Path(sys.executable).with_name("pythonw.exe" if pythonw else "python.exe")
        own = ["-m", "edubotics_host"] if pythonw else ["-c", HOST, json.dumps(given)]
        environment = {name: value for name, value in os.environ.items() if not name.startswith(("EDUBOTICS_", "HF_"))}
        process = subprocess.Popen([str(python), "-X", "utf8", "-I", *own, "--web", str(self.web), "--parts", str(self.parts)],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=0x08000000,
                                   env={**environment, "LOCALAPPDATA": str(self.folder / "local")})
        process.said = []
        process.readers = [threading.Thread(target=lambda: process.said.extend(
            line.decode("utf-8", "replace").rstrip() for line in process.stdout), daemon=True)]
        process.readers[0].start()
        self.processes.append(process)
        return process

    def up(self, **how) -> subprocess.Popen:
        before = len(self.ear.said("hello"))
        process = self.start(**how)
        try:
            self.ear.wait("hello", before)
        except AssertionError as error:
            raise AssertionError(f"{error}\n" + "\n".join([*process.said, self.log()])) from None
        until(lambda: self.window(process).panel() == ((), ()), "the page is not shown")
        return process

    def order(self, js: str) -> None:
        """The page does it; back once it has begun."""
        self._ordered += 1
        (self.web / "version.json").write_text(json.dumps({"n": self._ordered, "js": js}))
        self.ear.wait("takes", n=self._ordered)
        (self.web / "version.json").write_text('{"n": 0}')

    def alive(self) -> str:
        """The page that lives now, by its name."""
        before = len(self.ear.said("alive"))
        self.order("say('alive')")
        return self.ear.wait("alive", before)["id"]

    def noted(self, what: str) -> list:
        if not self.notes.exists():
            return []
        return [text for kind, text in map(json.loads, self.notes.read_text("utf-8").splitlines()) if kind == what]

    def log(self) -> str:
        path = self.root / "logs" / "host.log"
        return path.read_text("utf-8", "replace") if path.exists() else ""

    def story(self) -> str:
        """What there is to know of a test that went wrong: the logs, what the page said, what stood on the window."""
        told = [f"host {process.pid}: exit {process.poll()}; {process.said[-20:]}" for process in self.processes]
        for process in self.processes:
            if process.poll() is None:
                told += [f"on the window: {Shown(window).panel()}" for window in windows_of(process.pid, "EduBoticsStationWindow")]
        for path in sorted((self.root / "logs").glob("*")) if (self.root / "logs").exists() else ():
            told.append(f"--- {path.name}\n" + path.read_text("utf-8", "replace")[-6000:])
        return "\n".join([*told, "--- the page and what got out", *[f"{path} {given}" for path, given, _ in self.ear.heard[-40:]]])

    def stations(self) -> list:
        """Every station of this account that runs."""
        import psutil

        found = []
        for process in psutil.process_iter():
            with contextlib.suppress(psutil.Error):
                line = process.cmdline()
                if "--control" in line and str(self.web) in line:
                    found.append(process)
        return found

    def browser(self, process: subprocess.Popen, kind: str = "") -> list:
        """Its browser's processes; ``kind``: ``renderer``, ``gpu-process``; without one the browser itself."""
        import psutil

        found = []
        for each in psutil.Process(process.pid).children(recursive=True):
            with contextlib.suppress(psutil.Error):
                if each.name() == "msedgewebview2.exe":
                    types = [part.removeprefix("--type=") for part in each.cmdline() if part.startswith("--type=")]
                    if types == ([kind] if kind else []):
                        found.append(each)
        return found

    def window(self, process: subprocess.Popen) -> "Shown":
        found: list = []
        until(lambda: found.extend(windows_of(process.pid, "EduBoticsStationWindow")) or found, "no window: " + "\n".join(process.said))
        return Shown(found[0])


def until(so, why: str, within_s: float = WITHIN_S):
    end = time.monotonic() + within_s
    while not (found := so()):
        assert time.monotonic() < end, why
        time.sleep(0.02)
    return found


# ── a window from outside ────────────────────────────────────────────────────────────────────────────────────

def _user32():
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    for name, restype, *argtypes in (
            ("EnumWindows", wintypes.BOOL, ctypes.c_void_p, wintypes.LPARAM), ("EnumChildWindows", wintypes.BOOL, wintypes.HWND, ctypes.c_void_p, wintypes.LPARAM),
            ("GetClassNameW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int), ("GetWindowLongW", wintypes.LONG, wintypes.HWND, ctypes.c_int),
            ("GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.c_void_p), ("GetDlgCtrlID", ctypes.c_int, wintypes.HWND),
            ("GetParent", wintypes.HWND, wintypes.HWND), ("PostMessageW", wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM),
            ("SendMessageTimeoutW", ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
             ctypes.c_void_p)):
        getattr(user32, name).restype, getattr(user32, name).argtypes = restype, argtypes
    return user32


def _each(how) -> list:
    found: list = []
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)(lambda window, _: (found.append(window), 1)[1])
    how(callback)
    return found


def _class_of(user32, window: int) -> str:
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, name, 256)
    return name.value


def windows_of(pid: int, kind: str = "") -> list:
    """The top windows of a process, by class."""
    user32, found = _user32(), []
    for window in _each(lambda callback: user32.EnumWindows(callback, 0)):
        owner = ctypes.c_uint32()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid and (not kind or _class_of(user32, window) == kind):
            found.append(window)
    return found


def has_a_console_on_the_screen(pid: int) -> bool:
    user32 = _user32()
    return any(user32.GetWindowLongW(window, -16) & 0x10000000 for window in windows_of(pid, "ConsoleWindowClass"))


class Shown:
    def __init__(self, handle: int) -> None:
        self.handle, self._user32 = handle, _user32()

    def panel(self) -> tuple:
        """What a student sees on it: its texts and its buttons, or nothing of both under a page. A text without a word is none."""
        texts, buttons = [], []
        for child in _each(lambda callback: self._user32.EnumChildWindows(self.handle, callback, 0)):
            kind = _class_of(self._user32, child).upper()
            if kind in ("STATIC", "BUTTON") and self._user32.GetParent(child) == self.handle and self._user32.GetWindowLongW(child, -16) & 0x10000000:
                text = ctypes.create_unicode_buffer(4000)
                self._user32.SendMessageTimeoutW(child, 0x0D, 4000, ctypes.cast(text, ctypes.c_void_p), 2, 10000, None)          # WM_GETTEXT
                (texts if kind == "STATIC" else buttons).append((text.value, self._user32.GetDlgCtrlID(child)))
        return tuple(text for text, _ in texts if text), tuple(text for text, _ in buttons)

    def wait_for(self, above: str, within_s: float = WITHIN_S) -> tuple:
        return until(lambda: (panel := self.panel()) and panel[0][:1] == (above,) and panel, f"no „{above}“ but {self.panel()}", within_s)

    def press(self, number: int) -> None:
        time.sleep(DEAF_S + 0.5)                 # a student reads before a click
        self._user32.PostMessageW(self.handle, 0x111, number, 0)

    def x(self) -> None:
        self._user32.PostMessageW(self.handle, 0x10, 0, 0)

    def send(self, message: int, wparam: int, lparam: int, within_ms: int = 30000) -> tuple:
        """``(answered, the answer, seconds)``, as Windows sends it."""
        answer, begun = ctypes.c_size_t(77), time.monotonic()
        came = self._user32.SendMessageTimeoutW(self.handle, message, wparam, ctypes.c_void_p(lparam & (2 ** 64 - 1)), 0, within_ms, ctypes.byref(answer))
        return bool(came), answer.value, time.monotonic() - begun


def restart_manager(pid: int) -> dict:
    """What a setup program does to an app whose files it wants to replace."""
    from ctypes import wintypes

    class Unique(ctypes.Structure):
        _fields_ = [("pid", wintypes.DWORD), ("started", wintypes.FILETIME)]
    manager, kernel32 = ctypes.WinDLL("rstrtmgr"), ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.c_void_p] * 4)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    one, more = Unique(pid), [wintypes.FILETIME() for _ in range(3)]
    process = kernel32.OpenProcess(0x1000, False, pid)
    kernel32.GetProcessTimes(process, ctypes.byref(one.started), *map(ctypes.byref, more))
    kernel32.CloseHandle(process)
    session, key, begun = wintypes.DWORD(), ctypes.create_unicode_buffer(64), time.monotonic()
    codes = {"start": manager.RmStartSession(ctypes.byref(session), 0, key),
             "register": manager.RmRegisterResources(session, 0, None, 1, ctypes.byref(one), 0, None),
             "shutdown": manager.RmShutdown(session, 0, None), "end": manager.RmEndSession(session)}
    return {**codes, "seconds": time.monotonic() - begun}
