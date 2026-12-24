# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The way out of the school's network for the engine's own HTTPS calls (spec C, C4-07's scope, P17; E2E-09). The
standard library only.

The page's calls leave through WebView2, which follows Windows' proxy settings. The engine's leave from Python, whose
libraries know ``HTTPS_PROXY`` and ``NO_PROXY`` and no script (PAC, WPAD). So the station asks Windows for each address
the engine calls, in Microsoft's order - detection, the script, the fixed proxy, directly - and writes the answer into
its own environment, which every child it starts inherits. One variable names one proxy: the first address that needs one
decides, those that go directly are named in ``NO_PROXY``. Where neither variable is set the libraries take the fixed
proxy from the registry themselves, whatever the script said: „all directly" beside a fixed proxy is ``NO_PROXY=*``. A
variable somebody set is left alone.

A child keeps what it was started with. Whoever starts one (C4-08a, „Umgebung starten") calls ``look_up`` before it, so a
laptop that went home is right again with the next start of the robot's environment.

The proxy is then asked for each address. One that answers for none gives way to the next one Windows names that does, and
the next look-up begins with that one. One that wants a sign-in, refuses, fails or does not answer is said in German, with
what is to be done: every later call would only fail. The engine signs in nowhere.
"""

from __future__ import annotations

import contextlib
import fnmatch
import http.client
import os
import re
import sys
import threading
from typing import NamedTuple
import urllib.request

from edubotics_runtime.logger import Logger

API = "scintillating-empathy-production-1068.up.railway.app"
HUB = "huggingface.co"
CLOUD = "svendanilborodun--edubotics-inference-cloudinference.eu-west.modal.direct"       # cloud_protocol.CLOUD_BASE_URL
# What a school's IT frees (docs/ORANGE_PI_IT_NETZWERK.md), and the addresses of it that are asked about: the Hub's
# storage moves with the region and the year, so its two of today speak for the whole name.
ADDRESSES = {API: (API,), HUB: (HUB,), "*.hf.co": ("cas-server.xethub.hf.co", "us.aws.cdn.hf.co"), CLOUD: (CLOUD,)}
HOSTS = tuple(host for hosts in ADDRESSES.values() for host in hosts)
LOOPBACK = ("localhost", "127.0.0.1", "::1")
CHECK_S = 10.0           # the proxy's answer to one CONNECT
PROXY_USED_DE = "Proxy der Schule wird verwendet: {proxy}"
PROXY_CHANGED_DE = ("Der Proxy der Schule ({silent}) antwortet nicht, deshalb wird jetzt {proxy} verwendet. Läuft die "
                    "Umgebung schon, bitte neu starten.")
_UNTIL_THEN_DE = " Bis dahin funktioniert auf diesem PC nicht, was EduBotics dort braucht."
PROXY_SIGN_IN_DE = ("Der Proxy der Schule ({proxy}) verlangt eine Anmeldung, die EduBotics nicht leisten kann. Bitte die IT "
                    "bitten, diese Adressen (HTTPS, Port 443) ohne Anmeldung freizugeben: {hosts}." + _UNTIL_THEN_DE)
PROXY_PAGE_DE = ("Der Proxy der Schule ({proxy}) antwortet für diese Adressen (HTTPS, Port 443) mit einer Webseite, meist "
                 "einer Anmeldung: {hosts}. Bitte zuerst im Browser auf diesem PC anmelden. Hilft das nicht, die IT "
                 "bitten, die Adressen ohne Anmeldung freizugeben." + _UNTIL_THEN_DE)
PROXY_REFUSES_DE = ("Der Proxy der Schule ({proxy}) lässt diese Adressen (HTTPS, Port 443) nicht durch: {hosts}. Bitte die "
                    "IT bitten, sie freizugeben." + _UNTIL_THEN_DE)
PROXY_ERROR_DE = ("Der Proxy der Schule ({proxy}) erreicht diese Adressen (HTTPS, Port 443) nicht: {hosts}. Bitte die IT "
                  "bitten, den Proxy und seine Verbindung ins Internet zu prüfen." + _UNTIL_THEN_DE)
PROXY_SILENT_DE = ("Der Proxy der Schule ({proxy}) antwortet nicht. Hugging Face und die Cloud-Inferenz sind deshalb von "
                   "diesem PC aus nicht erreichbar. Nach einem Wechsel des Netzwerks bitte zuerst die Umgebung neu starten, "
                   "sonst die IT ansprechen.")
_LOGGER = Logger("edubotics_station")


class Settings(NamedTuple):
    """Windows' proxy settings of this account: detect automatically, the script's address, the fixed proxy, its
    exceptions."""

    detect: bool
    script: str
    proxy: str
    bypass: str


class SchoolProxy:
    """The two variables of this process, kept as Windows answers; made once, before anything changes them."""

    def __init__(self) -> None:
        given = urllib.request.getproxies_environment()
        self._somebody_set_one = bool({"https", "all"} & set(given)) or given.get("no") == "*"
        self._no_proxy = given.get("no", "")
        self._one_at_a_time = threading.Lock()
        self._variables = threading.Lock()                        # held while the two change, and for a copy of them
        self.lines: list = []                                     # what the last look-up said in German, for the System page
        self.checked = threading.Event()                          # the last look-up is over, the proxy's own answers included
        self._latest: list = []                                   # the proxies of the last look-up, the one in use first
        self._answered = None                                     # the proxy that last did

    def look_up(self) -> threading.Event:
        """Ask Windows, beside whatever else runs. The event is set once the two variables are what a child is to
        inherit; the proxy itself is asked after that."""
        known, self.checked = threading.Event(), threading.Event()
        threading.Thread(target=self._look_up, args=(known, self.checked), daemon=True, name="school-proxy").start()
        return known

    def environment(self) -> dict:
        """This process's environment, whole: with the two variables of one look-up."""
        with self._variables:
            return dict(os.environ)

    def _look_up(self, known: threading.Event, checked: threading.Event) -> None:
        try:
            with self._one_at_a_time:
                hosts, proxies = self._follow_windows()
                self._latest = proxies
            known.set()
            if proxies:
                self._check(hosts, proxies)
        except Exception as error:   # noqa: BLE001 - the engine's calls go on as they are, and the log says why
            _LOGGER.error(f"the school's proxy could not be looked up ({type(error).__name__}: {error})")
        finally:
            known.set()
            checked.set()

    def _follow_windows(self) -> tuple:
        """Set the two variables; the addresses that take a proxy, and the proxies, the one in use first."""
        if self._somebody_set_one:
            _LOGGER.info("a proxy variable is already set: Windows' proxy settings are not asked")
            return [], []
        windows = _windows()
        if windows is None:                                       # development: the environment is all there is
            return [], []
        with contextlib.closing(windows):
            answers, fixed = windows_answers(HOSTS, windows), windows.settings.proxy
        proxies = list(dict.fromkeys(proxy for answer in answers.values() for proxy in answer))
        self.lines = []
        if not proxies:
            with self._variables:
                os.environ.pop("HTTPS_PROXY", None)
                os.environ.pop("NO_PROXY", None)
                if fixed or self._no_proxy:
                    os.environ["NO_PROXY"] = "*" if fixed else self._no_proxy
            return [], []
        proxies.sort(key=lambda proxy: proxy != self._answered)
        direct: list = []
        for name, hosts in ADDRESSES.items():
            spared = [host for host in hosts if not answers[host]]
            direct += [name.removeprefix("*.")] if len(spared) == len(hosts) else spared
        with self._variables:
            os.environ["NO_PROXY"] = ",".join([*filter(None, [self._no_proxy]), *LOOPBACK, *direct])  # before the proxy
            os.environ["HTTPS_PROXY"] = f"http://{proxies[0]}"
        first = dict.fromkeys(answer[0] for answer in answers.values() if answer)
        if len(first) > 1:
            _LOGGER.warning(f"Windows names several proxies, only {proxies[0]} is used: {', '.join(first)}")
        self._say(PROXY_USED_DE.format(proxy=proxies[0]))
        return [host for host in HOSTS if answers[host]], proxies

    def _check(self, hosts: list, proxies: list) -> None:
        """Ask the proxy for each address, the next one where it is silent, and say what is not let through."""
        for proxy in proxies:
            said = _what_it_says(proxy, hosts)
            if said:
                break
        with self._one_at_a_time:
            if self._latest is not proxies:                       # a later look-up says its own
                return
            if not said:
                self._say(PROXY_SILENT_DE.format(proxy=proxies[0]), warn=True)
                return
            self._answered = proxy
            if proxy != proxies[0]:
                with self._variables:
                    os.environ["HTTPS_PROXY"] = f"http://{proxy}"
                _LOGGER.warning(f"the proxy {proxies[0]} gave no answer and {proxy} does: it is used from now on")
                self._say(PROXY_CHANGED_DE.format(silent=proxies[0], proxy=proxy))
            for line, names in _german_lines(said).items():
                self._say(line.format(proxy=proxy, hosts=", ".join(names)), warn=True)

    def _say(self, sentence: str, warn: bool = False) -> None:
        self.lines = [*self.lines, sentence]                      # replaced whole: the page reads it at any moment
        (_LOGGER.warning if warn else _LOGGER.info)(("[WARNUNG] " if warn else "[INFO] ") + sentence)


def _what_it_says(proxy: str, hosts: list) -> dict:
    """The proxy's status per host, ``None`` for no answer; nothing at all when it answers for none. All are asked at once:
    a proxy that takes the call and says nothing costs one wait."""
    said, silent = {}, {}

    def ask(host: str) -> None:
        try:
            said[host], sign_ins = _answer_to_connect(proxy, host)
        except (OSError, http.client.HTTPException) as error:
            said[host] = None
            silent.setdefault(type(error).__name__, []).append(host)
        else:
            if said[host] != 200:
                _LOGGER.warning(f"the proxy {proxy} answered {said[host]} for {host}"
                                + (sign_ins and f", it wants {sign_ins}"))
    asking = [threading.Thread(target=ask, args=(host,), daemon=True) for host in hosts]
    for thread in asking:
        thread.start()
    for thread in asking:
        thread.join()
    for why, unanswered in silent.items():
        _LOGGER.warning(f"the proxy {proxy} gave no answer for {', '.join(sorted(unanswered, key=hosts.index))} ({why})")
    return said if any(said.values()) else {}


def _german_lines(said: dict) -> dict:
    """``{the German line: the names it is about}``, for what a proxy did not let through. An error for one host of a name
    of which another one passes is the host's, not the proxy's: the Hub gives storage hosts up."""
    lines: dict = {}
    for name, hosts in ADDRESSES.items():
        statuses = dict.fromkeys(said[host] for host in hosts if host in said)
        for status in statuses:
            failed = status is None or (status >= 500 and status != 511)
            if status == 200 or (failed and 200 in statuses):
                continue
            if status == 407:
                line = PROXY_SIGN_IN_DE
            elif failed:
                line = PROXY_ERROR_DE
            elif status == 511 or status < 400:                   # a page, or the way to one: a sign-in portal's answer
                line = PROXY_PAGE_DE
            else:
                line = PROXY_REFUSES_DE
            lines.setdefault(line, {})[name] = None
    return lines


def _answer_to_connect(proxy: str, host: str) -> tuple:
    """The status a ``CONNECT`` for ``host`` gets from the proxy, and the sign-ins it offers."""
    connection = http.client.HTTPConnection(proxy, timeout=CHECK_S)
    try:
        connection.request("CONNECT", f"{host}:443", headers={"Host": f"{host}:443", "User-Agent": "EduBotics"})
        answer = connection.getresponse()
        kinds = [value.split(" ")[0] for value in answer.headers.get_all("Proxy-Authenticate", [])]
        return answer.status, ", ".join(kinds)
    finally:
        connection.close()


# ── Windows' answer ──────────────────────────────────────────────────────────────────────────────────────────

def windows_answers(hosts, windows) -> dict:
    """``{host: ["<proxy>:<port>", …], nothing for a direct call}``, as Windows' own programs would go."""
    answers, settings, unanswered = {}, windows.settings, None
    for host in hosts:
        found = None
        if (settings.detect or settings.script) and unanswered is None:      # seconds each time where nothing answers
            try:
                found = windows.ask(f"https://{host}/", settings)
            except OSError as error:
                unanswered = error
        proxies, bypass = found or (settings.proxy, settings.bypass)
        answers[host] = [] if bypassed(host, bypass) else https_proxies(proxies)
    if unanswered is not None and settings.script:                # detection alone finds nothing in most networks
        _LOGGER.warning(f"the school's proxy script gave no answer ({unanswered})")
    return answers


def https_proxies(proxies: str) -> list:
    """The proxies for HTTPS of a WinHTTP list, ``([<scheme>=][<scheme>"://"]<server>[":"<port>])`` by semicolons or
    blanks, each as ``<server>:<port>``, in its order. A password in it is left out."""
    found = []
    for entry in re.split(r"[;\s]+", proxies):
        kind, _, rest = entry.rpartition("=")
        scheme, _, address = rest.rpartition("://")
        server = address.rpartition("@")[2].rstrip("/")
        if server and kind.lower() in ("", "https") and not scheme.lower().startswith("socks"):
            found.append(server if re.search(r":\d+$", server) else f"{server}:80")
    return found


def bypassed(host: str, bypass: str) -> bool:
    """Whether a proxy's exceptions name ``host`` (``<local>`` means names without a dot: none of ours)."""
    patterns = (re.sub(r":\d+$", "", entry.rpartition("://")[2]) for entry in re.split(r"[;,\s]+", bypass.lower()))
    return any(fnmatch.fnmatchcase(host, pattern) for pattern in patterns if pattern)


def _windows():
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    winhttp = ctypes.WinDLL("winhttp", use_last_error=True)
    free = ctypes.WinDLL("kernel32").GlobalFree
    free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p

    class IeProxyConfig(ctypes.Structure):
        _fields_ = [("detect", wintypes.BOOL), ("script", ctypes.c_void_p), ("proxy", ctypes.c_void_p),
                    ("bypass", ctypes.c_void_p)]

    class AutoProxyOptions(ctypes.Structure):
        _fields_ = [("flags", wintypes.DWORD), ("detect_flags", wintypes.DWORD), ("script", wintypes.LPCWSTR),
                    ("reserved", ctypes.c_void_p), ("reserved_too", wintypes.DWORD), ("auto_logon", wintypes.BOOL)]

    class ProxyInfo(ctypes.Structure):
        _fields_ = [("access_type", wintypes.DWORD), ("proxy", ctypes.c_void_p), ("bypass", ctypes.c_void_p)]

    winhttp.WinHttpGetIEProxyConfigForCurrentUser.argtypes = [ctypes.POINTER(IeProxyConfig)]
    winhttp.WinHttpOpen.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    winhttp.WinHttpOpen.restype = ctypes.c_void_p
    winhttp.WinHttpCloseHandle.argtypes = [ctypes.c_void_p]
    winhttp.WinHttpGetProxyForUrl.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(AutoProxyOptions),
                                              ctypes.POINTER(ProxyInfo)]

    def text(pointer) -> str:
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer)
        finally:
            free(pointer)

    class Windows:
        """WinHTTP on this account's settings, as Microsoft's „Setting WinINet Proxy Configurations in WinHTTP" says;
        one session, which keeps the script between the addresses."""

        def __init__(self) -> None:
            config = IeProxyConfig()
            if winhttp.WinHttpGetIEProxyConfigForCurrentUser(ctypes.byref(config)):
                self.settings = Settings(bool(config.detect), text(config.script), text(config.proxy), text(config.bypass))
            elif ctypes.get_last_error() == 2:                    # ERROR_FILE_NOT_FOUND: nobody ever set any
                self.settings = Settings(False, "", "", "")
            else:
                raise ctypes.WinError(ctypes.get_last_error())
            self._session = winhttp.WinHttpOpen(None, 1, None, None, 0)      # WINHTTP_ACCESS_TYPE_NO_PROXY
            if not self._session:
                raise ctypes.WinError(ctypes.get_last_error())

        def ask(self, url: str, settings: Settings) -> tuple:
            """What detection or the script says for ``url``: a list, ``""`` for a direct call, and its exceptions, which
            WinHTTP applies to a request as well (WINHTTP_OPTION_PROXY); ``OSError`` for nothing."""
            options = AutoProxyOptions(
                flags=(1 if settings.detect else 0) | (2 if settings.script else 0),         # AUTO_DETECT, CONFIG_URL
                detect_flags=3 if settings.detect else 0,                                    # by DHCP, then by DNS
                script=settings.script or None, auto_logon=False)                            # no sign-in for the script
            info = ProxyInfo()
            if not winhttp.WinHttpGetProxyForUrl(self._session, url, ctypes.byref(options), ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            return text(info.proxy), text(info.bypass)

        def close(self) -> None:
            winhttp.WinHttpCloseHandle(self._session)
    return Windows()


SCHOOL_PROXY = SchoolProxy()         # this process's: the station's start asks it, and whoever starts a child (C4-08a)
