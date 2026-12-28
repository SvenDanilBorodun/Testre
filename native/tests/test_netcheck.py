# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„Netzwerk prüfen“ (spec C, C4-08a; Appendix 4 B4's row): what a student or the school's IT reads there.

The rules on stand-in answers; the two ways a certificate is judged against a real handshake with a school's filter
(``tools/school_network.py``), in a child, since trusting a store changes a whole interpreter.
"""

from __future__ import annotations

from email.utils import formatdate
import http.client
import json
from pathlib import Path
import re
import ssl
import sys
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from edubotics_station import netcheck, school_proxy, texts_de  # noqa: E402
from school_network import SchoolNetwork, engine_child  # noqa: E402

pytestmark = pytest.mark.stack
KEYS = ["cloud", "supabase", "huggingface", "inference", "tls", "clock"]


class Net:
    """The internet: ``answers[host]`` is a status, or an error to raise; every call is in ``asked``."""

    def __init__(self, monkeypatch, **answers) -> None:
        self.answers = {name.replace("_", "."): answer for name, answer in answers.items()}
        self.asked: list = []
        self.date = formatdate(usegmt=True)
        self.location = f"https://{school_proxy.ADDRESSES['*.hf.co'][1]}/xet-bridge-us/x?sig=1"
        self.inspected = False
        monkeypatch.setattr(netcheck, "_ask", self.ask)
        monkeypatch.setattr(netcheck.SCHOOL_PROXY, "look_up", self.look_up)
        monkeypatch.setattr(netcheck.SCHOOL_PROXY, "lines", [])
        monkeypatch.setattr(netcheck.SCHOOL_PROXY, "checked", self.look_up())
        self.asked.clear()                                       # that one was the test's own

    def look_up(self):
        known = threading.Event()
        known.set()
        self.asked.append("windows")
        return known

    def ask(self, url: str, certifi_alone: bool = False):
        if not url.startswith(("https://", "http://")):
            raise ValueError(f"unknown url type: {url!r}")                     # urllib's own
        host = url.split("/")[2]
        self.asked.append(host)
        if certifi_alone and self.inspected:
            raise ssl.SSLCertVerificationError("self-signed certificate in certificate chain")
        answer = self.answers.get(host, 200)
        if isinstance(answer, Exception):
            raise answer
        headers = {"Date": self.date} if self.date else {}
        if host == school_proxy.HUB and answer == 200:
            answer, headers["Location"] = 302, self.location
        return answer, headers


def by_key(result: dict) -> dict:
    return {check["key"]: check for check in result["checks"]}


def test_everything_works(monkeypatch):
    net = Net(monkeypatch)
    result = netcheck.run()
    assert result["ok"] is True and [check["key"] for check in result["checks"]] == KEYS
    assert all(check["ok"] and check["hint"] == "" and check["label"] for check in result["checks"])
    assert all(set(check) == {"key", "label", "ok", "hint"} for check in result["checks"]), "the Pi's shape"
    assert net.asked[0] == "windows", "first the way out, as the engine's own calls take it"
    assert {school_proxy.API, netcheck.SUPABASE, school_proxy.HUB, school_proxy.CLOUD} <= set(net.asked)
    assert school_proxy.ADDRESSES["*.hf.co"][1] in net.asked, "one real download, over the Hub's storage"


@pytest.mark.parametrize("host, key", [(school_proxy.API, "cloud"), (netcheck.SUPABASE, "supabase"),
                                       (school_proxy.HUB, "huggingface"), (school_proxy.CLOUD, "inference")])
@pytest.mark.parametrize("answer", [ConnectionRefusedError(), TimeoutError(), OSError("Tunnel connection failed: 403"), 502])
def test_an_address_that_is_blocked_is_named_with_what_the_it_frees(monkeypatch, host, key, answer):
    net = Net(monkeypatch)
    net.answers[host] = answer
    result = netcheck.run()
    checks = by_key(result)
    assert not result["ok"] and [name for name in KEYS if not checks[name]["ok"]] == [key]
    names = {"huggingface": ("huggingface.co", "*.hf.co")}.get(key, (host,))
    assert all(name in checks[key]["hint"] for name in names) and "443" in checks[key]["hint"]


@pytest.mark.parametrize("status", [401, 403, 404, 429])
def test_a_refusal_of_the_server_itself_is_a_way_that_works(monkeypatch, status):
    """Supabase answers 401 without the app's key, the cloud's GPU 401 without a run's."""
    net = Net(monkeypatch)
    net.answers = dict.fromkeys((school_proxy.API, netcheck.SUPABASE, school_proxy.HUB, school_proxy.CLOUD), status)
    assert netcheck.run()["ok"] is True


def test_an_answer_that_points_elsewhere_is_the_answer(monkeypatch):
    """The storage is asked by itself: followed here, a storage that is blocked would look like a Hub that is."""
    import http.server

    class Hub(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            seen.append((self.path, self.headers["Range"], self.headers["Authorization"]))
            self.send_response(302)
            self.send_header("Location", "/storage")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass
    seen: list = []
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    with http.server.HTTPServer(("127.0.0.1", 0), Hub) as hub:
        threading.Thread(target=hub.serve_forever, daemon=True).start()
        try:
            status, headers = netcheck._ask(f"http://127.0.0.1:{hub.server_address[1]}/file")
        finally:
            hub.shutdown()
    assert (status, headers["Location"]) == (302, "/storage") and seen == [("/file", "bytes=0-1023", None)], "as nobody"


@pytest.mark.parametrize("answer, ok", [
    ("/api/resolve-cache/models/x/y", True), ("//us.aws.cdn.hf.co/x", True), ("http://us.aws.cdn.hf.co/x", False),
    ("https://[half/x", False), ("", True)])
def test_a_hub_that_points_somewhere_in_another_way(monkeypatch, answer, ok):
    """A small file is answered with a path of the Hub's own (seen live); what is no address of the Hub's kind is said with a
    name an IT can work with, never as an empty one."""
    net = Net(monkeypatch)
    net.location = answer
    checks = by_key(netcheck.run())
    assert checks["huggingface"]["ok"] is ok and checks["cloud"]["ok"]
    if not ok:
        assert re.search(r"443 zu \S+", checks["huggingface"]["hint"]), checks["huggingface"]["hint"]


@pytest.mark.parametrize("error", [http.client.BadStatusLine("<html>"), http.client.IncompleteRead(b""), ValueError("x")])
def test_an_answer_that_is_no_http_is_an_address_that_is_blocked(monkeypatch, error):
    """A filter that puts a page of its own in the way."""
    broken: list = []
    monkeypatch.setattr(threading, "excepthook", broken.append)
    for host, key in ((school_proxy.HUB, "huggingface"), (school_proxy.API, "cloud")):
        Net(monkeypatch).answers[host] = error
        checks = by_key(netcheck.run())
        assert not checks[key]["ok"] and school_proxy.ADDRESSES and "443" in checks[key]["hint"]
    assert broken == [], "a thread that dies says nothing to anybody"


def test_a_blocked_storage_is_the_hub_s_errand(monkeypatch):
    net = Net(monkeypatch)
    net.answers[school_proxy.ADDRESSES["*.hf.co"][1]] = ConnectionResetError()
    checks = by_key(netcheck.run())
    assert not checks["huggingface"]["ok"] and "*.hf.co" in checks["huggingface"]["hint"]


def test_a_hub_that_moved_its_storage_is_seen(monkeypatch):
    """KNOWN-ISSUES, P17 (6): the sheet of the IT names ``*.hf.co``; a storage elsewhere is blocked in a school that frees
    exactly the sheet, and only a real download shows it."""
    net = Net(monkeypatch)
    net.location = "https://bucket.example.com/file?sig=geheim"
    net.answers["bucket.example.com"] = ConnectionResetError()
    hint = by_key(netcheck.run())["huggingface"]["hint"]
    assert "bucket.example.com" in hint and "geheim" not in hint


def test_a_proxy_s_own_words_are_the_hint(monkeypatch):
    """One wording for one fact: what the look-up found out is not found out a second time."""
    net = Net(monkeypatch)
    said = school_proxy.PROXY_SIGN_IN_DE.format(proxy="p:80", hosts="huggingface.co")
    monkeypatch.setattr(netcheck.SCHOOL_PROXY, "lines", [school_proxy.PROXY_USED_DE.format(proxy="p:80"), said])
    net.answers[school_proxy.HUB] = OSError("Tunnel connection failed: 407")
    checks = by_key(netcheck.run())
    assert checks["huggingface"]["hint"] == said and checks["cloud"]["hint"] == ""


def test_a_school_that_inspects_is_no_failure(monkeypatch):
    net = Net(monkeypatch)
    net.inspected = True
    result = netcheck.run()
    assert result["ok"] is True and by_key(result)["tls"]["label"] == texts_de.NET_TLS_INSPECTED_DE


def test_a_certificate_windows_does_not_know_is_one(monkeypatch):
    net = Net(monkeypatch)
    net.answers = dict.fromkeys((school_proxy.API, netcheck.SUPABASE, school_proxy.HUB, school_proxy.CLOUD),
                                ssl.SSLCertVerificationError("not in this store"))
    checks = by_key(netcheck.run())
    assert not checks["tls"]["ok"] and "Zertifikat" in checks["tls"]["hint"]


def test_without_a_network_the_certificate_is_not_blamed(monkeypatch):
    net = Net(monkeypatch)
    net.answers = dict.fromkeys((school_proxy.API, netcheck.SUPABASE, school_proxy.HUB, school_proxy.CLOUD), OSError("no route"))
    checks = by_key(netcheck.run())
    assert checks["tls"]["ok"] and checks["clock"]["ok"] and not checks["cloud"]["ok"]


@pytest.mark.parametrize("off_s, ok", [(0, True), (100, True), (-100, True), (200, False), (-4000, False)])
def test_a_clock_that_is_wrong_is_said_with_how_much(monkeypatch, off_s, ok):
    """A sign-in and every certificate fail then, with words that name neither."""
    net = Net(monkeypatch)
    net.date = formatdate(time.time() + off_s, usegmt=True)
    check = by_key(netcheck.run())["clock"]
    assert check["ok"] is ok and (ok or str(round(abs(off_s) / 60)) in check["hint"])


def test_a_date_that_is_none_says_nothing(monkeypatch):
    net = Net(monkeypatch)
    for date in (None, "yesterday"):
        net.date = date
        assert by_key(netcheck.run())["clock"]["ok"]


def test_a_network_that_swallows_every_call_costs_a_known_time(monkeypatch, record_property):
    net = Net(monkeypatch)
    monkeypatch.setattr(netcheck, "_ask", lambda url, certifi_alone=False: time.sleep(0.4) or net.ask(url, certifi_alone))
    begun = time.monotonic()
    netcheck.run()
    took = time.monotonic() - begun
    record_property("took_s", round(took, 3))
    assert took < 1.5, "side by side: the longest way is the Hub's, two calls"


def test_the_addresses_stand_in_the_sheet_for_the_it():
    sheet = (REPO / "docs" / "ORANGE_PI_IT_NETZWERK.md").read_text("utf-8")
    assert f"`{netcheck.SUPABASE}`" in sheet
    assert re.fullmatch(r"https://huggingface\.co/[\w.-]+/[\w.-]+/resolve/main/[\w.-]+", netcheck.SMALL_FILE)


@pytest.mark.parametrize("trusted, inspected", [(True, True), (False, None)])
def test_the_two_ways_a_certificate_is_judged_in_a_school_with_a_filter(tmp_path, trusted, inspected):
    """The engine's way passes where Windows knows the school's authority, Python's own with certifi's list never does:
    that is what tells an inspected network from an open one (measured 2026-12-22)."""
    import school_network

    code = ("from edubotics_proc import net_trust\nnet_trust.trust_the_system_store()\n"
            "from edubotics_station import netcheck\n"
            f"url = 'https://{school_proxy.HUB}/'\n"
            "def kind(**how):\n"
            "    try:\n        return netcheck._ask(url, **how)[0]\n"
            "    except Exception as error:\n        return type(error).__name__\n"
            "say(engine=kind(), certifi=kind(certifi_alone=True))\n")
    with SchoolNetwork(tmp_path) as network:
        if not trusted:
            _, stranger = school_network._authority_and_certificate(tmp_path, authority="Irgendwer")
            network._tls.load_cert_chain(stranger)
        said = engine_child(sys.executable, [ENGINE], code, env={"HTTPS_PROXY": f"http://{network.address}"})
    assert said["certifi"] == "SSLCertVerificationError"
    assert said["engine"] == (200 if trusted else "SSLCertVerificationError")


def test_the_result_is_json():
    assert json.loads(json.dumps(netcheck._result([("a", "b", True, "")]))) == {
        "ok": True, "checks": [{"key": "a", "label": "b", "ok": True, "hint": ""}]}


@pytest.mark.parametrize("silent", ["the Hub", "its storage", "every address"])
def test_a_name_that_is_looked_up_for_ever_does_not_hold_the_answer(monkeypatch, silent):
    """No timeout of a socket covers the look-up of its name, and Windows takes its time for one nobody answers."""
    over, net, before = threading.Event(), Net(monkeypatch), threading.enumerate()

    def ask(url, certifi_alone=False):
        if silent == "every address" or url == (netcheck.SMALL_FILE if silent == "the Hub" else net.location):
            over.wait(30)
        return net.ask(url, certifi_alone)
    monkeypatch.setattr(netcheck, "_ask", ask)
    monkeypatch.setattr(netcheck, "ALL_ASKED_S", 0.3)
    started = time.monotonic()
    try:
        answer = netcheck.run()
        assert time.monotonic() - started < 5
        checks = {check["key"]: check["ok"] for check in answer["checks"]}
        assert not answer["ok"] and not checks["huggingface"] and checks["cloud"] is (silent != "every address")
        assert checks["tls"] and checks["clock"], "nothing is known against them"
    finally:
        over.set()
        for thread in threading.enumerate():                     # or one of them asks its next address in earnest, once this test is over
            if thread not in before:
                thread.join(30)
