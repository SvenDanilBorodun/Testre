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
import fnmatch
import gc
import os
from pathlib import Path
import re
import socket
import sys
import threading
import time
import types
import warnings

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "engine"))
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import school_proxy  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from school_network import Listener  # noqa: E402

pytestmark = pytest.mark.depsfree

NAMES = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")
PROXY = "proxy.schule.example:8080"
CAS, CDN = "cas-server.xethub.hf.co", "us.aws.cdn.hf.co"
HOSTS = (school_proxy.API, school_proxy.HUB, CAS, CDN, school_proxy.CLOUD)
WAIT_S = 10.0


class FakeWindows:
    """``settings`` as Windows' proxy page holds them; ``script`` answers a host as ``WinHttpGetProxyForUrl`` does:
    a list, ``""`` for DIRECT, either with a list of exceptions beside it, an error when no script answered."""

    def __init__(self, script=None, proxy="", bypass="", detect=False, url="") -> None:
        self.settings = school_proxy.Settings(detect, url or ("http://wpad/p.pac" if script else ""), proxy, bypass)
        self._script = script
        self.asked: list[str] = []

    def ask(self, url: str, settings):
        self.asked.append(url)
        said = self._script(url) if self._script else None
        if said is None:
            raise OSError(12167, "no script")
        return said if isinstance(said, tuple) else (said, "")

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
    """One look-up to its end, the check of the proxy included."""
    monkeypatch.setattr(school_proxy, "_windows", lambda: windows)
    proxy = proxy or school_proxy.SchoolProxy()
    assert proxy.look_up().wait(WAIT_S)
    _ended()
    return proxy


def _ended() -> None:
    for thread in [thread for thread in threading.enumerate() if thread.name == "school-proxy"]:
        thread.join(WAIT_S)
        assert not thread.is_alive()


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
    assert windows.asked == [f"https://{host}/" for host in HOSTS]
    assert asked == [(PROXY, host) for host in HOSTS]
    assert [line for line in lines] == [f"[INFO] [edubotics_station]: [INFO] "
                                        f"{school_proxy.PROXY_USED_DE.format(proxy=PROXY)}"]


@pytest.mark.parametrize("windows", [FakeWindows(lambda url: ""), FakeWindows(), FakeWindows(detect=True)],
                         ids=["the script says DIRECT", "nothing is set", "detection finds nothing"])
def test_a_direct_answer_sets_nothing(clean, lines, windows):
    """Acceptance 3, and what most PCs answer: no variable, no line, no proxy asked."""
    asked = _reaches(clean)
    _look_up(clean, windows)
    assert not [name for name in NAMES if name in os.environ] and asked == [] and lines == []


@pytest.mark.parametrize("own", [None, "intern.example"])
@pytest.mark.parametrize("windows", [
    lambda: FakeWindows(lambda url: "", proxy=PROXY), lambda: FakeWindows(proxy="socks=s.example:1080"),
    lambda: FakeWindows(proxy=PROXY, bypass="*.railway.app;*.hf.co huggingface.co;*.direct")],
    ids=["the script says DIRECT", "a proxy that is none for HTTPS", "all bypassed"])
def test_direct_stays_direct_beside_a_fixed_proxy(clean, lines, windows, own):
    """Without a variable the libraries take the fixed proxy from the registry themselves, whatever the script said
    (``test_network_trust.py`` runs them): NO_PROXY tells them. The home network's answer ends that too."""
    if own:
        clean.setenv("NO_PROXY", own)
    asked = _reaches(clean)
    proxy = _look_up(clean, windows())
    assert os.environ["NO_PROXY"] == "*" and "HTTPS_PROXY" not in os.environ and asked == [] and lines == []
    _look_up(clean, FakeWindows(), proxy)
    assert os.environ.get("NO_PROXY") == own


def test_the_first_proxy_wins_and_direct_hosts_stay_direct(clean, lines):
    """One HTTPS_PROXY for several addresses: the first one that needs a proxy decides, whose answer is DIRECT is named
    in NO_PROXY, and two different proxies are said once, in English, with both names."""
    answers = {school_proxy.API: "", school_proxy.HUB: "a.example:8080; b.example:8080",
               CAS: "c.example:3128", CDN: "c.example:3128", school_proxy.CLOUD: "c.example:3128"}
    asked = _reaches(clean)
    _look_up(clean, FakeWindows(lambda url: answers[url.split("/")[2]]))
    assert os.environ["HTTPS_PROXY"] == "http://a.example:8080"
    assert os.environ["NO_PROXY"].split(",")[3:] == [school_proxy.API]
    assert [host for _, host in asked] == [school_proxy.HUB, CAS, CDN, school_proxy.CLOUD]
    english = [line for line in lines if "c.example:3128" in line]
    assert len(english) == 1 and "a.example:8080" in english[0] and english[0].startswith("[WARN] ")


@pytest.mark.parametrize("direct, names", [([CAS, CDN], ["hf.co"]), ([CAS], [CAS]), ([CDN], [CDN])],
                         ids=["all of it", "one of two", "the other"])
def test_the_hubs_storage_is_one_name_when_all_of_it_is_direct(clean, lines, direct, names):
    """The host a download is sent to changes with the region: DIRECT for every storage address asked about is the
    suffix, which spares the ones nobody asked about; a script that tells them apart gets each by its name."""
    _reaches(clean)
    _look_up(clean, FakeWindows(lambda url: "" if url.split("/")[2] in direct else PROXY))
    assert os.environ["NO_PROXY"].split(",")[3:] == names


def test_no_proxy_is_there_before_the_proxy(clean):
    """Whoever reads the environment between the two writes sends nothing of loopback to the proxy; on the way back
    the proxy goes first."""
    log: list = []

    class Environment(dict):
        def __setitem__(self, name, value):
            log.append(("set", name))
            super().__setitem__(name, value)

        def pop(self, name, *default):
            log.append(("pop", name))
            return super().pop(name, *default)
    proxy = school_proxy.SchoolProxy()
    clean.setattr(school_proxy, "os", types.SimpleNamespace(environ=Environment()))
    _reaches(clean)
    _look_up(clean, FakeWindows(lambda url: PROXY), proxy)
    assert log == [("set", "NO_PROXY"), ("set", "HTTPS_PROXY")]
    log.clear()
    _look_up(clean, FakeWindows(), proxy)
    assert [name for _, name in log] == ["HTTPS_PROXY", "NO_PROXY"]


@pytest.mark.parametrize("name", ["HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"])
def test_a_variable_somebody_set_is_left_alone(clean, lines, name):
    """The IT's own word, or the user's, wins over Windows' settings, and what it holds is never logged."""
    clean.setenv(name, "http://user:" + "p" * 9 + "@it.example:1")
    windows = FakeWindows(lambda url: PROXY)
    before = dict(os.environ)
    _look_up(clean, windows)
    assert dict(os.environ) == before and windows.asked == []
    assert len(lines) == 1 and "it.example" not in lines[0] and "ppp" not in lines[0]


def test_never_a_proxy_is_somebodys_word_too(clean, lines):
    """``NO_PROXY=*`` in a longer list means nothing to urllib: it is left as it is."""
    clean.setenv("NO_PROXY", "*")
    windows = FakeWindows(lambda url: PROXY)
    _look_up(clean, windows)
    assert os.environ["NO_PROXY"] == "*" and "HTTPS_PROXY" not in os.environ and windows.asked == [] and len(lines) == 1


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
    assert school_proxy.windows_answers(hosts, windows) == {"a.example": [PROXY], "b.example": [],
                                                            "c.example": ["fixed.example:8080"]}
    unasked = FakeWindows(proxy="fixed.example:8080", bypass="b.example;<local>")
    assert school_proxy.windows_answers(hosts, unasked)["b.example"] == [] and unasked.asked == []


def test_an_answer_with_exceptions_of_its_own_keeps_to_them():
    """WinHTTP hands a list of exceptions out with a proxy it took from the settings instead of a script (.NET's
    ``HttpWindowsProxy``): they hold for that answer, and the settings' own list does not."""
    windows = FakeWindows(lambda url: (PROXY, "<local>; *.hf.co"), proxy="fixed.example:1", bypass="huggingface.co")
    assert school_proxy.windows_answers((CAS, "huggingface.co"), windows) == {CAS: [], "huggingface.co": [PROXY]}


@pytest.mark.parametrize("text, proxies", [
    ("p:8080", ["p:8080"]), ("http://p:8080/", ["p:8080"]), ("p1:1;p2:2", ["p1:1", "p2:2"]), ("p1:1 p2", ["p1:1", "p2:80"]),
    ("http=h:1;https=s:2;ftp=f:3", ["s:2"]), ("https=http://s:2", ["s:2"]), ("http=h:1", []), ("socks=s:1080", []),
    ("socks5://s:1080;p:1", ["p:1"]),
    ("p", ["p:80"]), ("[fd00::1]:3128", ["[fd00::1]:3128"]), ("", []), (" ; ", []),
    ("http://user:" + "p" * 8 + "@p:8080", ["p:8080"])])
def test_a_proxy_list_is_read_as_winhttp_writes_it(text, proxies):
    """``([<scheme>=][<scheme>"://"]<server>[":"<port>])``, by semicolons or blanks (Microsoft, WINHTTP_PROXY_INFO), in
    its order; for HTTPS; and never a password somebody wrote into the setting."""
    assert school_proxy.https_proxies(text) == proxies


@pytest.mark.parametrize("bypass, wanted", [
    ("huggingface.co", True), ("*.co", True), ("HuggingFace.co", True), ("https://huggingface.co", True),
    ("huggingface.co:443", True), ("*", True), ("a.example; huggingface.co", True), ("<local>", False), ("", False),
    ("ggingface.co", False), ("huggingface.com", False), ("*.huggingface.co", False)])
def test_the_bypass_list_is_windows_own(bypass, wanted):
    assert school_proxy.bypassed("huggingface.co", bypass) is wanted


def test_the_addresses_are_the_one_list_of_code_and_paper():
    """The cloud API, the Hub with its storage and the Modal edge, each as its own place in this repository and the
    network sheet for a school's IT name it. The storage's two hosts are where the Hub's client went when it was
    watched (downloads with and without ``hf_xet``); the sheet names the same two. Supabase is the page's alone."""
    protocol = Path(reference_paths.abspath(reference_paths.CLOUD_PROTOCOL))
    (edge,) = [ast.literal_eval(node.value) for node in ast.parse(protocol.read_text("utf-8")).body
               if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "CLOUD_BASE_URL"]
    assert edge == f"https://{school_proxy.CLOUD}"
    workflow = (REPO / ".github/workflows/publish-gui-version.yml").read_text("utf-8")
    assert f"https://{school_proxy.API}/version" in workflow
    assert school_proxy.ADDRESSES == {school_proxy.API: (school_proxy.API,), school_proxy.HUB: (school_proxy.HUB,),
                                      "*.hf.co": (CAS, CDN), school_proxy.CLOUD: (school_proxy.CLOUD,)}
    sheet = [set(re.findall(r"`([^`]+)`", line)) for line in
             (REPO / "docs/ORANGE_PI_IT_NETZWERK.md").read_text("utf-8").splitlines() if line.startswith("| ")]
    for name, hosts in school_proxy.ADDRESSES.items():
        assert any(name in row for row in sheet), name
        assert all(fnmatch.fnmatchcase(host, name) for host in hosts), name
    (hub,) = [row for row in sheet if "*.hf.co" in row]
    named = {name for name in hub if name.endswith(".hf.co")} - {"*.hf.co"}
    assert {name for name in named if any(fnmatch.fnmatchcase(host, name) for host in (CAS, CDN))} == named
    assert all(any(fnmatch.fnmatchcase(host, name) for name in named) for host in (CAS, CDN))


# ── never a silent failure ───────────────────────────────────────────────────────────────────────────────────

@contextlib.contextmanager
def _proxy_that_answers(answer: bytes):
    """A real proxy on 127.0.0.1 that gives every CONNECT this answer: its address and the requests it read."""
    heads: list[bytes] = []

    def serve(client):
        with client, contextlib.suppress(OSError):
            head = b""
            while b"\r\n\r\n" not in head and (chunk := client.recv(4096)):
                head += chunk
            heads.append(head)
            client.sendall(answer)
    with Listener(serve) as address:
        yield address, heads


def _http(status: str, *more: str) -> bytes:
    return "\r\n".join([f"HTTP/1.1 {status}", *more, "Content-Length: 0", "", ""]).encode()


@pytest.mark.parametrize("answer, text", [
    (b"HTTP/1.1 200 Connection established\r\n\r\n", None),
    (_http("407 Proxy Authentication Required", "Proxy-Authenticate: Negotiate", "Proxy-Authenticate: NTLM"),
     "PROXY_SIGN_IN_DE"),
    (_http("302 Found", "Location: https://portal.example/"), "PROXY_PAGE_DE"),
    (_http("511 Network Authentication Required"), "PROXY_PAGE_DE"),
    (_http("403 Forbidden"), "PROXY_REFUSES_DE"), (_http("400 Bad Request"), "PROXY_REFUSES_DE"),
    (_http("502 Bad Gateway"), "PROXY_ERROR_DE"), (_http("503 Service Unavailable"), "PROXY_ERROR_DE"),
    (_http("504 Gateway Timeout"), "PROXY_ERROR_DE"),
    (b"", "PROXY_SILENT_DE"), (b"nonsense\r\n\r\n", "PROXY_SILENT_DE")],
    ids=["lets through", "wants a sign-in", "sends a page", "sends a page (511)", "refuses", "refuses (400)", "502", "503",
         "504", "closes", "is no proxy"])
def test_a_proxy_that_does_not_let_us_through_is_said_in_german(clean, lines, answer, text):
    """One line that says what to do, with the addresses as the IT frees them: a block, a sign-in, a sign-in page and an
    error of the proxy itself are four different errands. The station signs in nowhere: no credentials are asked for,
    sent or logged; which sign-in the proxy wants is written for the IT."""
    with _proxy_that_answers(answer) as (proxy, heads):
        _look_up(clean, FakeWindows(lambda url: proxy))
    german = [line for line in lines if "[WARNUNG]" in line]
    if text is None:
        assert german == [] and len(heads) == len(HOSTS)
    else:
        hosts = ", ".join(school_proxy.ADDRESSES)
        assert "*.hf.co" in hosts and len(german) == 1 and german[0].endswith(
            "[WARNUNG] " + getattr(school_proxy, text).format(proxy=proxy, hosts=hosts)), german
    (head,) = [head for head in heads if head.startswith(f"CONNECT {school_proxy.API}:".encode())]      # asked all at once
    name, *headers = head.decode().split("\r\n")
    assert name == f"CONNECT {school_proxy.API}:443 HTTP/1.1"
    assert {header for header in headers if header} == {f"Host: {school_proxy.API}:443", "User-Agent: EduBotics",
                                                        "Accept-Encoding: identity"}          # http.client's own
    assert b"authorization" not in b"".join(heads).lower()
    if text == "PROXY_SIGN_IN_DE":
        assert any("Negotiate, NTLM" in line and line.startswith("[WARN]") and "[WARNUNG]" not in line for line in lines)
    assert os.environ["HTTPS_PROXY"] == f"http://{proxy}"         # still the school's only way out


def test_the_german_lines_name_the_port_and_what_does_not_work():
    """What the IT needs to free an address, and what the person at the PC cannot do until then."""
    for line in (school_proxy.PROXY_SIGN_IN_DE, school_proxy.PROXY_PAGE_DE, school_proxy.PROXY_REFUSES_DE,
                 school_proxy.PROXY_ERROR_DE):
        assert "(HTTPS, Port 443)" in line and "{proxy}" in line and "{hosts}" in line
        assert line.endswith(" Bis dahin funktioniert auf diesem PC nicht, was EduBotics dort braucht.")


def test_only_the_refused_addresses_are_named(clean, lines):
    """Each address in the line of what happened to it; the Hub's storage is one name, whichever of its hosts it was."""
    said = {school_proxy.API: 200, school_proxy.HUB: 403, CAS: 200, CDN: 403, school_proxy.CLOUD: 503}
    _reaches(clean, status=said.get)
    _look_up(clean, FakeWindows(lambda url: PROXY))
    assert [line.partition("[WARNUNG] ")[2] for line in lines if "[WARNUNG]" in line] == [
        school_proxy.PROXY_REFUSES_DE.format(proxy=PROXY, hosts=f"{school_proxy.HUB}, *.hf.co"),
        school_proxy.PROXY_ERROR_DE.format(proxy=PROXY, hosts=school_proxy.CLOUD)]


def test_a_proxy_that_answered_once_is_not_silent(clean, lines):
    """No answer for one address, after it answered for another: the proxy lives and does not reach that one."""
    def answer(proxy, host):
        if host == school_proxy.CLOUD:
            raise TimeoutError
        return 200, ""
    clean.setattr(school_proxy, "_answer_to_connect", answer)
    _look_up(clean, FakeWindows(lambda url: PROXY))
    assert [line.partition("[WARNUNG] ")[2] for line in lines if "[WARNUNG]" in line] == [
        school_proxy.PROXY_ERROR_DE.format(proxy=PROXY, hosts=school_proxy.CLOUD)]


@pytest.mark.parametrize("hangs", [[school_proxy.API], [school_proxy.API, school_proxy.HUB]], ids=["first", "first two"])
def test_an_address_without_an_answer_does_not_make_the_proxy_silent(clean, lines, hangs):
    """The filter drops what it blocks: the first address asked says nothing about the others, and no second proxy takes
    the place of one that lets them through."""
    def answer(proxy, host):
        if host in hangs:
            raise TimeoutError
        return 200, ""
    clean.setattr(school_proxy, "_answer_to_connect", answer)
    _look_up(clean, FakeWindows(lambda url: f"{PROXY};b.example:2"))
    assert os.environ["HTTPS_PROXY"] == f"http://{PROXY}"
    assert [line.partition("[WARNUNG] ")[2] for line in lines if "[WARNUNG]" in line] == [
        school_proxy.PROXY_ERROR_DE.format(proxy=PROXY, hosts=", ".join(hangs))]


@pytest.mark.parametrize("status, said", [(502, None), (None, None), (403, "PROXY_REFUSES_DE"), (511, "PROXY_PAGE_DE")])
def test_a_storage_host_the_hub_gave_up_is_no_errand_for_the_it(clean, lines, status, said):
    """The Hub's storage moves. An error for one of its hosts, while another one passes, is written for us in English only;
    a refusal is the filter's, whatever passes beside it."""
    def answer(proxy, host):
        if host == CDN and status is None:
            raise TimeoutError
        return (status if host == CDN else 200), ""
    clean.setattr(school_proxy, "_answer_to_connect", answer)
    _look_up(clean, FakeWindows(lambda url: PROXY))
    assert any(CDN in line and line.startswith("[WARN]") and "[WARNUNG]" not in line for line in lines)
    assert [line.partition("[WARNUNG] ")[2] for line in lines if "[WARNUNG]" in line] == (
        [getattr(school_proxy, said).format(proxy=PROXY, hosts="*.hf.co")] if said else [])


def test_the_station_keeps_one_school_proxy():
    """A second one would take our own two variables for somebody else's and never ask Windows again (C4-08a calls the
    same one before each child's start)."""
    made = [path.name for path in sorted((Path(__file__).resolve().parents[1] / "engine").rglob("*.py"))
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == "SchoolProxy"]
    assert made == ["school_proxy.py"]


def test_a_proxy_nobody_answers_at_is_said_once(clean, lines):
    _reaches(clean, status=ConnectionRefusedError(61, "refused"))
    _look_up(clean, FakeWindows(lambda url: PROXY))
    assert [line for line in lines if "gave no answer" in line and "ConnectionRefusedError" in line and all(
        host in line for host in HOSTS)], lines
    assert [line.partition("[WARNUNG] ")[2] for line in lines if "[WARNUNG]" in line] == [
        school_proxy.PROXY_SILENT_DE.format(proxy=PROXY)]


def test_the_proxy_that_answers_takes_the_place_of_a_silent_one(clean, lines):
    """A script's „PROXY a; PROXY b": the first one is handed on at once, and when it is dead and the second one
    answers, that one is. No German line says that anything fails. The next look-up, which a child's start waits for,
    begins with the one that answered: the child would keep the dead one."""
    with socket.create_server(("127.0.0.1", 0)) as gone:
        dead = "127.0.0.1:%d" % gone.getsockname()[1]
    with _proxy_that_answers(b"HTTP/1.1 200 Connection established\r\n\r\n") as (alive, heads):
        proxy = _look_up(clean, FakeWindows(lambda url: f"{dead};{alive}"))
    assert os.environ["HTTPS_PROXY"] == f"http://{alive}" and len(heads) == len(HOSTS)
    assert os.environ["NO_PROXY"].split(",") == ["localhost", "127.0.0.1", "::1"]
    used = [line.partition("]: [INFO] ")[2] for line in lines if "]: [INFO] " in line]
    assert used == [school_proxy.PROXY_USED_DE.format(proxy=dead), school_proxy.PROXY_CHANGED_DE.format(silent=dead, proxy=alive)]
    assert "neu starten" in school_proxy.PROXY_CHANGED_DE           # what runs already keeps the dead one
    assert any(dead in line and alive in line and line.startswith("[WARN] ") for line in lines)
    assert not [line for line in lines if "[WARNUNG]" in line]
    asked = _reaches(clean)
    _look_up(clean, FakeWindows(lambda url: f"{dead};{alive}"), proxy)
    assert os.environ["HTTPS_PROXY"] == f"http://{alive}" and {proxy for proxy, _ in asked} == {alive}
    _look_up(clean, FakeWindows(lambda url: PROXY), proxy)
    assert os.environ["HTTPS_PROXY"] == f"http://{PROXY}"           # another network, which does not know it


def test_a_second_proxy_that_is_silent_too_changes_nothing(clean, lines):
    asked = _reaches(clean, status=ConnectionRefusedError(61, "refused"))
    _look_up(clean, FakeWindows(lambda url: "a.example:1;b.example:2"))
    assert [proxy for proxy, _ in asked] == ["a.example:1"] * len(HOSTS) + ["b.example:2"] * len(HOSTS)
    assert os.environ["HTTPS_PROXY"] == "http://a.example:1"
    (german,) = [line for line in lines if "[WARNUNG]" in line]
    assert german.endswith(school_proxy.PROXY_SILENT_DE.format(proxy="a.example:1"))


def test_a_proxy_that_takes_the_call_and_says_nothing_is_given_up(clean, lines):
    """Within one ``CHECK_S`` for all addresses together, not when it pleases."""
    clean.setattr(school_proxy, "CHECK_S", 1.0)
    began = time.monotonic()
    ending = threading.Event()

    def serve(client):
        with client:
            ending.wait(WAIT_S * 2)
    try:
        with Listener(serve) as proxy:
            _look_up(clean, FakeWindows(lambda url: proxy))
            assert [line for line in lines if line.endswith(school_proxy.PROXY_SILENT_DE.format(proxy=proxy))]
            assert time.monotonic() - began < 3.0                   # one after the other they take five
    finally:
        ending.set()


def test_the_check_closes_its_connections():
    gc.collect()                                        # what another test left behind is not this one's
    with _proxy_that_answers(_http("403 Forbidden")) as (proxy, _), warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        assert school_proxy._answer_to_connect(proxy, school_proxy.HUB) == (403, "")
    assert [str(warning.message) for warning in said if warning.category is ResourceWarning] == []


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
    assert school_proxy.SchoolProxy().look_up().wait(WAIT_S)
    _ended()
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
    assert not second.wait(0.3)
    assert not first.is_set() and "HTTPS_PROXY" not in os.environ and len(windows.asked) == 1
    asking = [thread for thread in threading.enumerate() if thread.name == "school-proxy"]
    assert len(asking) == 2 and all(thread.daemon for thread in asking)       # a stop of the station waits for none
    answered.set()
    assert first.wait(WAIT_S) and second.wait(WAIT_S)
    assert os.environ["HTTPS_PROXY"] == f"http://{PROXY}"
    _ended()


def test_the_lines_of_the_last_look_up_stay_until_the_next(clean, lines):
    """The System page shows them (C4-08a): a student who asks why nothing downloads finds what to tell the IT, and one who
    took the laptop home does not."""
    proxy = school_proxy.SchoolProxy()
    assert proxy.lines == []
    _reaches(clean, status=lambda host: 200 if host == school_proxy.API else 403)
    _look_up(clean, FakeWindows(lambda url: PROXY), proxy)
    assert proxy.checked.wait(10), "„Netzwerk prüfen“ waits for the proxy's own answers, not only for Windows'"
    used, refused = proxy.lines
    assert used == school_proxy.PROXY_USED_DE.format(proxy=PROXY)
    assert refused.startswith(f"Der Proxy der Schule ({PROXY}) lässt diese Adressen") and "*.hf.co" in refused
    assert [f"[INFO] {used}", f"[WARNUNG] {refused}"] == [line.split("]: ", 1)[1] for line in lines if "[INFO] Proxy" in line
                                                        or "[WARNUNG]" in line]
    _look_up(clean, FakeWindows(lambda url: ""), proxy)
    assert proxy.lines == []


def test_a_copy_of_the_environment_is_never_made_in_the_middle_of_a_change(clean, lines):
    """A child that is started while a later look-up writes: ``os.environ`` copied by hand fails there with a KeyError, or
    has the proxy without the exceptions that keep the internal calls off it."""
    proxy = school_proxy.SchoolProxy()
    _reaches(clean)
    _look_up(clean, FakeWindows(lambda url: PROXY), proxy)
    writing, seen = threading.Event(), []
    pop = os.environ.pop

    def slowly(name, *default):
        value = pop(name, *default)
        writing.set()
        time.sleep(0.1)
        return value
    clean.setattr(os.environ, "pop", slowly)
    clean.setattr(school_proxy, "_windows", lambda: FakeWindows(lambda url: ""))
    known = proxy.look_up()
    assert writing.wait(WAIT_S)
    given = proxy.environment()
    seen.append((given.get("HTTPS_PROXY"), given.get("NO_PROXY")))
    assert known.wait(WAIT_S) and seen == [(None, None)]
    _ended()


def test_a_childs_start_waits_for_windows_only(clean, lines):
    """The variables are all a child needs: neither its start nor the next look-up waits for the proxy's own answers,
    and a check that a later look-up has overtaken - the laptop is at home by now - changes nothing and has no German
    line."""
    asked, go_on = threading.Event(), threading.Event()

    def answer(proxy, host):
        asked.set()
        assert go_on.wait(WAIT_S)
        raise ConnectionRefusedError
    clean.setattr(school_proxy, "_answer_to_connect", answer)
    try:
        clean.setattr(school_proxy, "_windows", lambda: FakeWindows(lambda url: "a.example:1;b.example:2"))
        proxy = school_proxy.SchoolProxy()
        assert proxy.look_up().wait(WAIT_S / 2) and asked.wait(WAIT_S / 2)         # the answer is held longer
        assert os.environ["HTTPS_PROXY"] == "http://a.example:1"
        clean.setattr(school_proxy, "_windows", FakeWindows)
        assert proxy.look_up().wait(WAIT_S / 2) and "HTTPS_PROXY" not in os.environ
        said = list(lines)
    finally:
        go_on.set()
        _ended()
    assert "HTTPS_PROXY" not in os.environ and [line for line in lines[len(said):] if "[WARNUNG]" in line] == []


# ── the calls WinHTTP gets ───────────────────────────────────────────────────────────────────────────────────

class _WinHttp:
    """``winhttp.dll`` and ``kernel32.dll`` in Python, called through ctypes with the prototypes the code declares, so
    its structures and its memory are real. ``proxies``: the answer of ``WinHttpGetProxyForUrl``, an error code or a
    list, ``bypass`` the exceptions beside it."""

    SESSION = 0x7FFB_0000_1234                       # a handle is a pointer: 64 bits

    def __init__(self, config=(0, None, None, None), proxies="", config_error=0, bypass=None) -> None:
        self.config, self.proxies, self.config_error, self.bypass = config, proxies, config_error, bypass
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
        return self.SESSION

    def _for_url(self, session, url, options, info) -> int:
        given = options.contents
        self.calls.append((session, url, given.flags, given.detect_flags, given.script, given.reserved,
                           given.reserved_too, given.auto_logon))
        if isinstance(self.proxies, int):
            self.last_error = self.proxies
            return 0
        info.contents.access_type = 3 if self.proxies else 1
        info.contents.proxy, info.contents.bypass = self._string(self.proxies or None), self._string(self.bypass)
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
    dll, windows = winhttp(config=(detect, script, "fixed.example:1", "*.intern"), proxies="p.example:8080;q.example:1",
                           bypass="*.hf.co")
    assert windows.settings == school_proxy.Settings(bool(detect), script or "", "fixed.example:1", "*.intern")
    assert school_proxy.windows_answers(("huggingface.co", CAS), windows) == {
        "huggingface.co": ["p.example:8080", "q.example:1"], CAS: []}
    windows.close()
    session = _WinHttp.SESSION
    assert dll.calls == [("open", 1, None, None, 0), *(
        (session, f"https://{host}/", flags, detect_flags, script, None, 0, 0) for host in ("huggingface.co", CAS)),
                         ("close", session)]
    assert dll.living == {}


def test_winhttps_other_answers(winhttp, lines):
    """DIRECT, a script nobody serves (12167), a PC nobody ever set a proxy on (ERROR_FILE_NOT_FOUND), and an error."""
    dll, windows = winhttp(config=(0, "http://wpad/p.pac", "fixed.example:1", None), proxies="")
    assert school_proxy.windows_answers(("a.example",), windows) == {"a.example": []} and dll.living == {}
    dll, windows = winhttp(config=(0, "http://wpad/p.pac", "fixed.example:1", None), proxies=12167)
    assert school_proxy.windows_answers(("a.example",), windows) == {"a.example": ["fixed.example:1"]}
    assert len(lines) == 1 and "12167" in lines[0] and dll.living == {}
    _, windows = winhttp(config_error=2)
    assert windows.settings == school_proxy.Settings(False, "", "", "")
    with pytest.raises(OSError):
        winhttp(config_error=12004)
