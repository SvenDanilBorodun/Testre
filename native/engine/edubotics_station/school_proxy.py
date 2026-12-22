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
decides, those that go directly are named in ``NO_PROXY``. A variable somebody set is left alone.

A child keeps what it was started with. Whoever starts one (C4-08a, „Umgebung starten") calls ``look_up`` before it, so a
laptop that went home is right again with the next start of the robot's environment.

The proxy is then asked for each address. One that wants a sign-in, refuses or does not answer is said in German, with
what the IT has to do: every later call would only fail. The engine signs in nowhere.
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
HUB, HUB_STORAGE = "huggingface.co", "cas-bridge.xethub.hf.co"
CLOUD = "svendanilborodun--edubotics-inference-cloudinference.eu-west.modal.direct"       # cloud_protocol.CLOUD_BASE_URL
HOSTS = (API, HUB, HUB_STORAGE, CLOUD)
LOOPBACK = ("localhost", "127.0.0.1", "::1")
LOOK_UP_S = 20.0         # how long a child's start waits for the answer; detection takes seconds, a script up to 60 s
CHECK_S = 10.0           # the proxy's answer to one CONNECT
PROXY_USED_DE = "Proxy der Schule wird verwendet: {proxy}"
PROXY_SIGN_IN_DE = ("Der Proxy der Schule ({proxy}) verlangt eine Anmeldung, die EduBotics nicht leisten kann. Bitte die IT "
                    "bitten, diese Adressen ohne Anmeldung freizugeben: {hosts}. Bis dahin erreicht EduBotics sie von diesem "
                    "PC aus nicht.")
PROXY_REFUSES_DE = ("Der Proxy der Schule ({proxy}) lässt diese Adressen nicht durch: {hosts}. Bitte die IT bitten, sie "
                    "freizugeben. Bis dahin erreicht EduBotics sie von diesem PC aus nicht.")
PROXY_SILENT_DE = ("Der Proxy der Schule ({proxy}) antwortet nicht. Bis dahin erreicht EduBotics Hugging Face und die Cloud "
                   "von diesem PC aus nicht. Bitte die IT ansprechen; nach einem Wechsel des Netzwerks zuerst die Umgebung "
                   "neu starten.")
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
        self._somebody_set_one = bool({"https", "all"} & set(given))
        self._no_proxy = given.get("no", "")
        self._one_at_a_time = threading.Lock()

    def look_up(self) -> threading.Thread:
        """Ask Windows, beside whatever else runs; ``join`` the thread for at most ``LOOK_UP_S`` before a child's start."""
        thread = threading.Thread(target=self._look_up, daemon=True, name="school-proxy")
        thread.start()
        return thread

    def _look_up(self) -> None:
        with self._one_at_a_time:
            try:
                if self._somebody_set_one:
                    _LOGGER.info("a proxy variable is already set: Windows' proxy settings are not asked")
                else:
                    with contextlib.closing(_windows()) as windows:
                        answers = windows_answers(HOSTS, windows)
                    self._follow(answers)
            except Exception as error:   # noqa: BLE001 - the engine's calls go on as they are, and the log says why
                _LOGGER.error(f"the school's proxy could not be looked up ({type(error).__name__}: {error})")

    def _follow(self, answers: dict) -> None:
        proxies = list(dict.fromkeys(proxy for proxy in answers.values() if proxy))
        if not proxies:
            os.environ.pop("HTTPS_PROXY", None)
            os.environ.pop("NO_PROXY", None)
            if self._no_proxy:
                os.environ["NO_PROXY"] = self._no_proxy
            return
        proxy = proxies[0]
        direct = [host for host, answer in answers.items() if answer is None]
        os.environ["NO_PROXY"] = ",".join([*filter(None, [self._no_proxy]), *LOOPBACK, *direct])      # before the proxy
        os.environ["HTTPS_PROXY"] = f"http://{proxy}"
        if len(proxies) > 1:
            _LOGGER.warning(f"Windows names several proxies, only the first one is used: {', '.join(proxies)}")
        _LOGGER.info("[INFO] " + PROXY_USED_DE.format(proxy=proxy))
        _say_what_it_refuses(proxy, [host for host, answer in answers.items() if answer])


def _say_what_it_refuses(proxy: str, hosts: list) -> None:
    sign_in, refused, wanted = [], [], ""
    for host in hosts:
        try:
            status, wants = _answer_to_connect(proxy, host)
        except (OSError, http.client.HTTPException) as error:
            _LOGGER.warning(f"the proxy {proxy} gave no answer ({type(error).__name__})")
            _LOGGER.warning("[WARNUNG] " + PROXY_SILENT_DE.format(proxy=proxy))
            return
        if status == 407:
            sign_in.append(host)
            wanted = wants
        elif status != 200:
            refused.append(host)
            _LOGGER.warning(f"the proxy {proxy} answered {status} for {host}")
    if sign_in:
        _LOGGER.warning(f"the proxy {proxy} wants a sign-in: {wanted}")
        _LOGGER.warning("[WARNUNG] " + PROXY_SIGN_IN_DE.format(proxy=proxy, hosts=", ".join(sign_in)))
    if refused:
        _LOGGER.warning("[WARNUNG] " + PROXY_REFUSES_DE.format(proxy=proxy, hosts=", ".join(refused)))


def _answer_to_connect(proxy: str, host: str) -> tuple:
    """The status a ``CONNECT`` for ``host`` gets from the proxy, and the sign-ins it offers."""
    connection = http.client.HTTPConnection(proxy, timeout=CHECK_S)
    try:
        connection.request("CONNECT", f"{host}:443", headers={"Host": f"{host}:443"})
        answer = connection.getresponse()
        kinds = [value.split(" ")[0] for value in answer.headers.get_all("Proxy-Authenticate", [])]
        return answer.status, ", ".join(kinds)
    finally:
        connection.close()


# ── Windows' answer ──────────────────────────────────────────────────────────────────────────────────────────

def windows_answers(hosts, windows) -> dict:
    """``{host: "<proxy>:<port>", or None for a direct call}``, as Windows' own programs would go."""
    answers, settings, unanswered = {}, windows.settings, None
    for host in hosts:
        found = None
        if (settings.detect or settings.script) and unanswered is None:      # seconds each time where nothing answers
            try:
                found = windows.ask(f"https://{host}/", settings)
            except OSError as error:
                unanswered = error
        if found is None:
            found = "" if bypassed(host, settings.bypass) else settings.proxy
        answers[host] = first_proxy(found)
    if unanswered is not None and settings.script:                # detection alone finds nothing in most networks
        _LOGGER.warning(f"the school's proxy script gave no answer ({unanswered})")
    return answers


def first_proxy(proxies: str):
    """The first proxy for HTTPS of a WinHTTP list, ``([<scheme>=][<scheme>"://"]<server>[":"<port>])`` by semicolons or
    blanks, as ``<server>:<port>``: WinHTTP takes the first one too. A password in it is left out."""
    for entry in re.split(r"[;\s]+", proxies):
        kind, _, rest = entry.rpartition("=")
        server = rest.rpartition("://")[2].rpartition("@")[2].rstrip("/")
        if server and kind.lower() in ("", "https"):
            return server if re.search(r":\d+$", server) else f"{server}:80"
    return None


def bypassed(host: str, bypass: str) -> bool:
    """Whether the fixed proxy's exceptions name ``host`` (``<local>`` means names without a dot: none of ours)."""
    patterns = (re.sub(r":\d+$", "", entry.rpartition("://")[2]) for entry in re.split(r"[;,\s]+", bypass.lower()))
    return any(fnmatch.fnmatchcase(host, pattern) for pattern in patterns if pattern)


class _NoWindows:
    """Development: the environment is all there is."""

    settings = Settings(False, "", "", "")

    def close(self) -> None:
        pass


def _windows():
    if sys.platform != "win32":
        return _NoWindows()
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

        def ask(self, url: str, settings: Settings):
            """What detection or the script says for ``url``: a list, ``""`` for a direct call; ``OSError`` for nothing."""
            options = AutoProxyOptions(
                flags=(1 if settings.detect else 0) | (2 if settings.script else 0),         # AUTO_DETECT, CONFIG_URL
                detect_flags=3 if settings.detect else 0,                                    # by DHCP, then by DNS
                script=settings.script or None, auto_logon=False)                            # no sign-in for the script
            info = ProxyInfo()
            if not winhttp.WinHttpGetProxyForUrl(self._session, url, ctypes.byref(options), ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            text(info.bypass)
            return text(info.proxy)

        def close(self) -> None:
            winhttp.WinHttpCloseHandle(self._session)
    return Windows()
