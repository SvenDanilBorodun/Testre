# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The school's proxy for the engine's own HTTPS calls (spec C, C4-07's scope, P17; E2E-09).

Windows is a stand-in here (``FakeWindows``: its settings, and what the school's script answers per address), the
proxies are real ones on 127.0.0.1. What the libraries make of the two variables, and the engine's calls through such a
proxy, is ``test_network_trust.py``, which also asks the real WinHTTP on Windows. A real school's network is nobody's to
test before the bench (KNOWN-ISSUES CI-2).
"""

from __future__ import annotations

import ast
import contextlib
import os
from pathlib import Path
import socket
import sys
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "engine"))
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import school_proxy  # noqa: E402

pytestmark = pytest.mark.depsfree

NAMES = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")
PROXY = "proxy.schule.example:8080"
WAIT_S = 10.0


class FakeWindows:
    """``settings`` as Windows' proxy page holds them; ``script`` answers a host as ``WinHttpGetProxyForUrl`` does:
    a list, ``""`` for DIRECT, an error when no script answered."""

    def __init__(self, script=None, proxy="", bypass="", detect=False, url="") -> None:
        self.settings = school_proxy.Settings(detect, url or ("http://wpad/p.pac" if script else ""), proxy, bypass)
        self._script = script
        self.asked: list[str] = []

    def ask(self, url: str, settings):
        self.asked.append(url)
        said = self._script(url) if self._script else None
        if said is None:
            raise OSError(12167, "no script")
        return said

    def close(self) -> None:
        self.settings = None


@pytest.fixture
def clean(monkeypatch):
    """No proxy variable of this machine, and none of ours after the test."""
    for name in NAMES:
        monkeypatch.setenv(name, "x")           # so that the end of the test puts back what was there
        monkeypatch.delenv(name)
    yield monkeypatch
    for name in NAMES:
        os.environ.pop(name, None)


@pytest.fixture
def lines(monkeypatch):
    said: list[str] = []
    monkeypatch.setattr(SINK, "emit", said.append)
    return said


def _look_up(monkeypatch, windows, proxy=None) -> "school_proxy.SchoolProxy":
    monkeypatch.setattr(school_proxy, "_windows", lambda: windows)
    proxy = proxy or school_proxy.SchoolProxy()
    thread = proxy.look_up()
    thread.join(WAIT_S)
    assert not thread.is_alive()
    return proxy


def _reaches(monkeypatch, status=200, wants="") -> list:
    """Every proxy answers a CONNECT like this; the hosts it was asked for."""
    asked: list = []

    def answer(proxy, host):
        asked.append((proxy, host))
        if isinstance(status, OSError):
            raise status
        return (status(host) if callable(status) else status), wants
    monkeypatch.setattr(school_proxy, "_answer_to_connect", answer, raising=False)
    return asked


# ── what the children are handed ─────────────────────────────────────────────────────────────────────────────

def test_the_schools_proxy_goes_into_the_environment(clean, lines):
    """Acceptance 2: Windows names a proxy for the API's address: every child the station starts is handed it, and no
    loopback address ever goes there."""
    windows = FakeWindows(lambda url: PROXY)
    asked = _reaches(clean)
    _look_up(clean, windows)
    assert os.environ["HTTPS_PROXY"] == f"http://{PROXY}"
    assert os.environ["NO_PROXY"].split(",") == ["localhost", "127.0.0.1", "::1"]
    assert not {"HTTP_PROXY", "ALL_PROXY"} & set(os.environ)
    assert windows.asked == [f"https://{host}/" for host in school_proxy.HOSTS] and school_proxy.API in school_proxy.HOSTS
    assert asked == [(PROXY, host) for host in school_proxy.HOSTS]
    assert [line for line in lines] == [f"[INFO] [edubotics_station]: [INFO] "
                                        f"{school_proxy.PROXY_USED_DE.format(proxy=PROXY)}"]


@pytest.mark.parametrize("windows", [FakeWindows(lambda url: ""), FakeWindows(), FakeWindows(detect=True),
                                     FakeWindows(proxy=PROXY, bypass="*.railway.app;*.hf.co huggingface.co;*.direct")],
                         ids=["the script says DIRECT", "nothing is set", "detection finds nothing", "all bypassed"])
def test_a_direct_answer_sets_nothing(clean, lines, windows):
    """Acceptance 3, and what most PCs answer: no variable, no line, no proxy asked."""
    asked = _reaches(clean)
    _look_up(clean, windows)
    assert not [name for name in NAMES if name in os.environ] and asked == [] and lines == []


def test_the_first_proxy_wins_and_direct_hosts_stay_direct(clean, lines):
    """One HTTPS_PROXY for several addresses: the first one that needs a proxy decides, whose answer is DIRECT is named
    in NO_PROXY, and two different proxies are said once, in English, with both names."""
    answers = {school_proxy.API: "", school_proxy.HUB: "a.example:8080; b.example:8080",
               school_proxy.HUB_STORAGE: "c.example:3128", school_proxy.CLOUD: "c.example:3128"}
    asked = _reaches(clean)
    _look_up(clean, FakeWindows(lambda url: answers[url.split("/")[2]]))
    assert os.environ["HTTPS_PROXY"] == "http://a.example:8080"
    assert os.environ["NO_PROXY"].split(",")[3:] == [school_proxy.API]
    assert [host for _, host in asked] == [school_proxy.HUB, school_proxy.HUB_STORAGE, school_proxy.CLOUD]
    english = [line for line in lines if "c.example:3128" in line]
    assert len(english) == 1 and "a.example:8080" in english[0] and english[0].startswith("[WARN] ")


@pytest.mark.parametrize("name", ["HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"])
def test_a_variable_somebody_set_is_left_alone(clean, lines, name):
    """The IT's own word, or the user's, wins over Windows' settings, and what it holds is never logged."""
    clean.setenv(name, "http://user:" + "p" * 9 + "@it.example:1")
    windows = FakeWindows(lambda url: PROXY)
    before = dict(os.environ)
    _look_up(clean, windows)
    assert dict(os.environ) == before and windows.asked == []
    assert len(lines) == 1 and "it.example" not in lines[0] and "ppp" not in lines[0]


@pytest.mark.parametrize("own", [[], ["intern.example"]])
def test_a_laptop_that_goes_home_is_asked_again(clean, lines, own):
    """Every look-up starts from what was there before the first one: the next start of the robot's environment gets the
    home network's answer, and nothing of the school's stays."""
    if own:
        clean.setenv("NO_PROXY", *own)
    _reaches(clean)
    proxy = _look_up(clean, FakeWindows(lambda url: PROXY))
    assert os.environ["NO_PROXY"].split(",") == [*own, "localhost", "127.0.0.1", "::1"]
    _look_up(clean, FakeWindows(), proxy)
    assert "HTTPS_PROXY" not in os.environ and os.environ.get("NO_PROXY") == (own[0] if own else None)
    _look_up(clean, FakeWindows(proxy="other.example:80"), proxy)
    assert os.environ["HTTPS_PROXY"] == "http://other.example:80"
    assert os.environ["NO_PROXY"].split(",") == [*own, "localhost", "127.0.0.1", "::1"]


# ── in Microsoft's order, in Microsoft's syntax ──────────────────────────────────────────────────────────────

def test_the_script_comes_before_the_fixed_proxy(clean):
    """Detection and the script first; the fixed proxy only where neither answered, and never against a DIRECT."""
    hosts = ("a.example", "b.example", "c.example")
    said = {"a.example": PROXY, "b.example": "", "c.example": None}
    windows = FakeWindows(lambda url: said[url.split("/")[2]], proxy="fixed.example:8080", bypass="")
    assert school_proxy.windows_answers(hosts, windows) == {"a.example": PROXY, "b.example": None,
                                                            "c.example": "fixed.example:8080"}
    unasked = FakeWindows(proxy="fixed.example:8080", bypass="b.example;<local>")
    assert school_proxy.windows_answers(hosts, unasked)["b.example"] is None and unasked.asked == []


@pytest.mark.parametrize("text, proxy", [
    ("p:8080", "p:8080"), ("http://p:8080/", "p:8080"), ("p1:1;p2:2", "p1:1"), ("p1:1 p2:2", "p1:1"),
    ("http=h:1;https=s:2;ftp=f:3", "s:2"), ("https=http://s:2", "s:2"), ("http=h:1", None), ("socks=s:1080", None),
    ("p", "p:80"), ("[fd00::1]:3128", "[fd00::1]:3128"), ("", None), (" ; ", None),
    ("http://user:" + "p" * 8 + "@p:8080", "p:8080")])
def test_a_proxy_list_is_read_as_winhttp_writes_it(text, proxy):
    """``([<scheme>=][<scheme>"://"]<server>[":"<port>])``, by semicolons or blanks (Microsoft, WINHTTP_PROXY_INFO); the
    first one, as WinHTTP itself takes; for HTTPS; and never a password somebody wrote into the setting."""
    assert school_proxy.first_proxy(text) == proxy


@pytest.mark.parametrize("bypass, wanted", [
    ("huggingface.co", True), ("*.co", True), ("HuggingFace.co", True), ("https://huggingface.co", True),
    ("huggingface.co:443", True), ("*", True), ("a.example; huggingface.co", True), ("<local>", False), ("", False),
    ("ggingface.co", False), ("huggingface.com", False), ("*.huggingface.co", False)])
def test_the_bypass_list_is_windows_own(bypass, wanted):
    assert school_proxy.bypassed("huggingface.co", bypass) is wanted


def test_the_addresses_are_the_engines_own():
    """The cloud API, the Hub with its storage and the Modal edge, each at its one place in this repository. Supabase is
    the page's: no process of the engine calls it."""
    protocol = REPO / "physical_ai_tools/physical_ai_server/physical_ai_server/inference/cloud_protocol.py"
    (edge,) = [ast.literal_eval(node.value) for node in ast.parse(protocol.read_text("utf-8")).body
               if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "CLOUD_BASE_URL"]
    assert edge == f"https://{school_proxy.CLOUD}"
    workflow = (REPO / ".github/workflows/publish-gui-version.yml").read_text("utf-8")
    assert f"https://{school_proxy.API}/version" in workflow
    assert school_proxy.HOSTS == (school_proxy.API, school_proxy.HUB, school_proxy.HUB_STORAGE, school_proxy.CLOUD)
    assert (school_proxy.HUB, school_proxy.HUB_STORAGE) == ("huggingface.co", "cas-bridge.xethub.hf.co")


# ── never a silent failure ───────────────────────────────────────────────────────────────────────────────────

@contextlib.contextmanager
def _proxy_that_answers(answer: bytes):
    """A real proxy on 127.0.0.1 that gives every CONNECT this answer: its address and the requests it read."""
    heads: list[bytes] = []
    with socket.create_server(("127.0.0.1", 0)) as listener:
        def serve():
            with contextlib.suppress(OSError):
                while True:
                    client, _ = listener.accept()
                    with client:
                        head = b""
                        while b"\r\n\r\n" not in head and (chunk := client.recv(4096)):
                            head += chunk
                        heads.append(head)
                        client.sendall(answer)
        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            yield f"127.0.0.1:{listener.getsockname()[1]}", heads
        finally:
            listener.close()
            thread.join(WAIT_S)


@pytest.mark.parametrize("answer, text", [
    (b"HTTP/1.1 200 Connection established\r\n\r\n", None),
    (b"HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Negotiate\r\nProxy-Authenticate: NTLM\r\n"
     b"Content-Length: 0\r\n\r\n", "PROXY_SIGN_IN_DE"),
    (b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n", "PROXY_REFUSES_DE"),
    (b"", "PROXY_SILENT_DE"), (b"nonsense\r\n\r\n", "PROXY_SILENT_DE")],
    ids=["lets through", "wants a sign-in", "refuses", "closes", "is no proxy"])
def test_a_proxy_that_does_not_let_us_through_is_said_in_german(clean, lines, answer, text):
    """One line that says what the IT must do, with the addresses. The station signs in nowhere: no credentials are
    asked for, sent or logged; which sign-in the proxy wants is written for the IT."""
    with _proxy_that_answers(answer) as (proxy, heads):
        _look_up(clean, FakeWindows(lambda url: proxy))
    german = [line for line in lines if "[WARNUNG]" in line]
    if text is None:
        assert german == [] and len(heads) == len(school_proxy.HOSTS)
    else:
        hosts = ", ".join(school_proxy.HOSTS)
        assert len(german) == 1 and german[0].endswith(
            "[WARNUNG] " + getattr(school_proxy, text).format(proxy=proxy, hosts=hosts)), german
    assert heads[0].startswith(f"CONNECT {school_proxy.API}:443 HTTP/1.1\r\n".encode())
    assert f"\r\nHost: {school_proxy.API}:443\r\n".encode() in heads[0]
    assert b"authorization" not in b"".join(heads).lower()
    if text == "PROXY_SIGN_IN_DE":
        assert any("Negotiate, NTLM" in line and line.startswith("[WARN]") and "[WARNUNG]" not in line for line in lines)
    assert os.environ["HTTPS_PROXY"] == f"http://{proxy}"         # still the school's only way out


def test_only_the_refused_addresses_are_named(clean, lines):
    _reaches(clean, status=lambda host: 200 if host == school_proxy.API else 403)
    _look_up(clean, FakeWindows(lambda url: PROXY))
    (german,) = [line for line in lines if "[WARNUNG]" in line]
    assert school_proxy.HUB in german and school_proxy.API not in german


def test_a_proxy_nobody_answers_at_is_said_once(clean, lines):
    asked = _reaches(clean, status=ConnectionRefusedError(61, "refused"))
    _look_up(clean, FakeWindows(lambda url: PROXY))
    assert len(asked) == 1 and sum("[WARNUNG]" in line for line in lines) == 1


def test_a_script_that_cannot_be_asked_is_logged(clean, lines):
    """The IT named a script and it gives no answer: English, for whoever reads the log; the calls go out directly, as
    the browser's do."""
    windows = FakeWindows(url="http://wpad.schule.example/p.pac")
    _look_up(clean, windows)
    assert not [name for name in NAMES if name in os.environ]
    assert len(lines) == 1 and lines[0].startswith("[WARN] ") and "script" in lines[0]
    assert len(windows.asked) == 1                 # seconds each time, and the next address would fare no better


def test_a_windows_that_fails_is_logged_and_changes_nothing(clean, lines):
    def broken():
        raise OSError(12, "WinHTTP is gone")
    clean.setattr(school_proxy, "_windows", broken)
    thread = school_proxy.SchoolProxy().look_up()
    thread.join(WAIT_S)
    assert not [name for name in NAMES if name in os.environ]
    assert len(lines) == 1 and lines[0].startswith("[ERROR] ") and "OSError" in lines[0]


# ── never on the station's time ──────────────────────────────────────────────────────────────────────────────

def test_windows_may_take_its_time(clean, lines):
    """Detection takes seconds and a script up to a minute (Microsoft): nobody waits for it but who asks to, a second
    look-up waits for its turn, and the answer is taken when it comes."""
    _reaches(clean)
    answered, windows = threading.Event(), FakeWindows(lambda url: answered.wait(WAIT_S) and PROXY)
    clean.setattr(school_proxy, "_windows", lambda: windows)
    proxy = school_proxy.SchoolProxy()
    started = time.monotonic()
    first, second = proxy.look_up(), proxy.look_up()
    assert time.monotonic() - started < 1.0
    second.join(0.3)
    assert first.is_alive() and second.is_alive() and "HTTPS_PROXY" not in os.environ and len(windows.asked) == 1
    assert first.daemon and second.daemon                     # a stop of the station does not wait for it either
    answered.set()
    first.join(WAIT_S), second.join(WAIT_S)
    assert os.environ["HTTPS_PROXY"] == f"http://{PROXY}"


# ── the calls WinHTTP gets ───────────────────────────────────────────────────────────────────────────────────

class _WinHttp:
    """``winhttp.dll`` and ``kernel32.dll`` in Python, called through ctypes with the prototypes the code declares, so
    its structures and its memory are real. ``proxies``: the answer of ``WinHttpGetProxyForUrl``, an error code or a
    list."""

    def __init__(self, config=(0, None, None, None), proxies="", config_error=0) -> None:
        self.config, self.proxies, self.config_error = config, proxies, config_error
        self.calls: list = []
        self.living: dict = {}                       # the strings handed out and not freed yet, by address
        self.last_error = 0

    def _string(self, text):
        import ctypes
        if text is None:
            return None
        memory = ctypes.create_unicode_buffer(text)
        self.living[ctypes.addressof(memory)] = memory
        return ctypes.addressof(memory)

    def __getattr__(self, name):
        import ctypes
        import types

        implementation = {"WinHttpGetIEProxyConfigForCurrentUser": self._config, "WinHttpOpen": self._open,
                          "WinHttpGetProxyForUrl": self._for_url, "WinHttpCloseHandle": self._close,
                          "GlobalFree": self._free}[name]
        function = types.SimpleNamespace(argtypes=None, restype=ctypes.c_int)

        class Function:
            def __setattr__(self, key, value) -> None:
                setattr(function, key, value)

            def __call__(self, *args):
                return ctypes.CFUNCTYPE(function.restype, *function.argtypes)(implementation)(*args)
        self.__dict__[name] = Function()
        return self.__dict__[name]

    def _config(self, pointer) -> int:
        self.last_error = self.config_error
        if self.config_error:
            return 0
        to, (detect, *strings) = pointer.contents, self.config
        to.detect = detect
        to.script, to.proxy, to.bypass = [self._string(text) for text in strings]
        return 1

    def _open(self, agent, access_type, proxy, bypass, flags):
        self.calls.append(("open", access_type, proxy, bypass, flags))
        return 0x1234

    def _for_url(self, session, url, options, info) -> int:
        given = options.contents
        self.calls.append((session, url, given.flags, given.detect_flags, given.script, given.reserved,
                           given.reserved_too, given.auto_logon))
        if isinstance(self.proxies, int):
            self.last_error = self.proxies
            return 0
        info.contents.access_type = 3 if self.proxies else 1
        info.contents.proxy, info.contents.bypass = self._string(self.proxies or None), self._string("<local>")
        return 1

    def _close(self, session) -> int:
        self.calls.append(("close", session))
        return 1

    def _free(self, pointer):
        if self.living.pop(pointer, None) is None:
            self.calls.append("freed twice, or not ours")
        return None


@pytest.fixture
def winhttp(monkeypatch):
    """``_windows()`` as on Windows over a ``_WinHttp``."""
    import ctypes

    def made(**how):
        dll = _WinHttp(**how)
        monkeypatch.setattr(ctypes, "WinDLL", lambda name, **kw: dll, raising=False)
        monkeypatch.setattr(ctypes, "get_last_error", lambda: dll.last_error, raising=False)
        monkeypatch.setattr(ctypes, "WinError", lambda code: OSError(code, f"error {code}"), raising=False)
        monkeypatch.setattr(sys, "platform", "win32")
        return dll, school_proxy._windows()
    return made


@pytest.mark.parametrize("detect, script, flags, detect_flags", [
    (1, None, 1, 3), (0, "http://wpad/p.pac", 2, 0), (1, "http://wpad/p.pac", 3, 3)])
def test_winhttp_is_asked_as_microsoft_describes_it(winhttp, detect, script, flags, detect_flags):
    """The settings of this account, a session without a proxy of its own, the flags of what is set, no sign-in for the
    script; every string is freed once and the session closed."""
    dll, windows = winhttp(config=(detect, script, "fixed.example:1", "*.intern"), proxies="p.example:8080;q.example:1")
    assert windows.settings == school_proxy.Settings(bool(detect), script or "", "fixed.example:1", "*.intern")
    assert school_proxy.windows_answers(("huggingface.co",), windows) == {"huggingface.co": "p.example:8080"}
    windows.close()
    assert dll.calls == [("open", 1, None, None, 0),
                         (0x1234, "https://huggingface.co/", flags, detect_flags, script, None, 0, 0), ("close", 0x1234)]
    assert dll.living == {}


def test_winhttps_other_answers(winhttp, lines):
    """DIRECT, a script nobody serves (12167), a PC nobody ever set a proxy on (ERROR_FILE_NOT_FOUND), and an error."""
    dll, windows = winhttp(config=(0, "http://wpad/p.pac", "fixed.example:1", None), proxies="")
    assert school_proxy.windows_answers(("a.example",), windows) == {"a.example": None} and dll.living == {}
    dll, windows = winhttp(config=(0, "http://wpad/p.pac", "fixed.example:1", None), proxies=12167)
    assert school_proxy.windows_answers(("a.example",), windows) == {"a.example": "fixed.example:1"}
    assert len(lines) == 1 and "12167" in lines[0] and dll.living == {}
    _, windows = winhttp(config_error=2)
    assert windows.settings == school_proxy.Settings(False, "", "", "")
    with pytest.raises(OSError):
        winhttp(config_error=12004)
