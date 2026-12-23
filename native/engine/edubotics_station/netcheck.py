# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„Netzwerk prüfen“ on the System page (spec C, C4-08a; Appendix 4 B4). The Pi agent's shape, the station's own list.

What EduBotics needs of the internet is asked for the way the engine's own calls go: over the proxy Windows names just
now (``school_proxy``), judged by Windows' certificate store beside certifi's list. An answer of the server itself, also a
refusal, is a way that works. The Hub is asked for one real file, because its storage moves: a school that frees the names
of the network sheet blocks one outside them, and nothing else would say so.

A school that opens TLS breaks nothing here, since the engine trusts what Windows trusts; the check says that it does.
It is seen by asking once more with Python's own judgement and certifi's list alone, which knows no school.
"""

from __future__ import annotations

from email.utils import parsedate_to_datetime
import fnmatch
import http.client
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from edubotics_proc import net_trust
from edubotics_station import texts_de
from edubotics_station.school_proxy import ADDRESSES, API, CHECK_S, CLOUD, HUB, SCHOOL_PROXY

SUPABASE = "fnnbysrjkfugsqzwcksd.supabase.co"           # the page's sign-in and database; the engine never calls it
# A public file of 540 kB in the Hub's own test account; its first kilobyte goes the way of every dataset.
SMALL_FILE = f"https://{HUB}/hf-internal-testing/tiny-random-bert/resolve/main/pytorch_model.bin"
PROXY_S = 20.0           # as for a start of the robot's environment (supervisor.PROXY_S)
ASK_S = 8.0              # one answer; the Hub's file takes two
ALL_ASKED_S = 20.0       # all of them: a name is looked up beside every timeout. With the proxy's own check 50 s at most
SKEW_S = 120.0           # past it a sign-in and every certificate fail


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _ask(url: str, certifi_alone: bool = False) -> tuple:
    """``(status, headers)`` of the first answer to ``url``; ``OSError`` when there is none."""
    import certifi

    if certifi_alone:
        context = net_trust.PythonsOwnContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(certifi.where())
    else:
        context = ssl.create_default_context(cafile=certifi.where())
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "EduBotics", "Range": "bytes=0-1023"})
    try:
        with opener.open(request, timeout=ASK_S) as answer:
            answer.read(1024)
            return answer.status, dict(answer.headers)
    except urllib.error.HTTPError as answer:            # an answer too
        with answer:
            return answer.code, dict(answer.headers)
    except urllib.error.URLError as error:
        raise error.reason if isinstance(error.reason, OSError) else OSError(str(error.reason)) from None


def run() -> dict:
    """The whole check, ``{ok, checks: [{key, label, ok, hint}]}``."""
    SCHOOL_PROXY.look_up().wait(PROXY_S)
    said: dict = {}

    def ask(key: str, url: str, **how) -> None:
        try:
            said[key] = _ask(url, **how)
        except OSError as error:
            said[key] = error
        except (ValueError, http.client.HTTPException) as error:                # no address, or no HTTP: a filter's page
            said[key] = OSError(f"{type(error).__name__}: {error}")

    def ask_the_hub() -> None:
        ask("huggingface", SMALL_FILE)
        if not isinstance(said["huggingface"], OSError) and (there := said["huggingface"][1].get("Location")):
            try:
                address = urllib.parse.urlsplit(urllib.parse.urljoin(SMALL_FILE, there))     # a small file's is a path alone
            except ValueError:
                address = None
            if address is None or address.scheme != "https" or not address.hostname:
                said["storage host"], said["storage"] = HUB, OSError("the Hub points to no address")
            else:
                said["storage host"] = address.hostname
                ask("storage", address.geturl())
    asking = [threading.Thread(target=ask, args=("cloud", f"https://{API}/version"), daemon=True),
              threading.Thread(target=ask, args=("supabase", f"https://{SUPABASE}/auth/v1/health"), daemon=True),
              threading.Thread(target=ask, args=("inference", f"https://{CLOUD}/"), daemon=True),
              threading.Thread(target=ask, args=("certifi", f"https://{HUB}/"), kwargs={"certifi_alone": True}, daemon=True),
              threading.Thread(target=ask_the_hub, daemon=True)]
    for thread in asking:
        thread.start()
    end = time.monotonic() + ALL_ASKED_S
    for thread in asking:
        thread.join(max(0.0, end - time.monotonic()))
    said = {**dict.fromkeys(("cloud", "supabase", "huggingface", "storage", "inference", "certifi"), TimeoutError()), **said}
    SCHOOL_PROXY.checked.wait(CHECK_S)
    proxy_says = " ".join(SCHOOL_PROXY.lines[1:])       # the first line says which one is used

    def way(key: str, *names: str) -> tuple:
        found = said[key]
        ok = not isinstance(found, OSError) and found[0] < 500
        return ok, "" if ok else proxy_says or texts_de.NET_BLOCKED_DE.format(hosts=" und ".join(names))
    hub = way("huggingface", *[name for name in ADDRESSES if name in (HUB, "*.hf.co")])
    if hub[0] and "storage host" in said and not (storage := way("storage", HUB, "*.hf.co"))[0]:
        host = said["storage host"]
        hub = storage if host == HUB or fnmatch.fnmatch(host, "*.hf.co") else (False, texts_de.NET_BLOCKED_DE.format(hosts=host))
    return _result([("cloud", texts_de.NET_CLOUD_DE, *way("cloud", API)),
                    ("supabase", texts_de.NET_SUPABASE_DE, *way("supabase", SUPABASE)),
                    ("huggingface", texts_de.NET_HUB_DE, *hub),
                    ("inference", texts_de.NET_INFERENCE_DE, *way("inference", CLOUD)),
                    _tls(said), _clock(said["cloud"])])


def _tls(said: dict) -> tuple:
    refused = any(isinstance(answer, ssl.SSLCertVerificationError) for key, answer in said.items() if key != "certifi")
    inspected = not refused and isinstance(said["certifi"], ssl.SSLCertVerificationError)
    return ("tls", texts_de.NET_TLS_INSPECTED_DE if inspected else texts_de.NET_TLS_DE, not refused,
            texts_de.NET_TLS_REFUSED_DE if refused else "")


def _clock(cloud) -> tuple:
    """This PC's clock against the cloud's; without its answer there is nothing to compare."""
    try:
        off = 0.0 if isinstance(cloud, OSError) else time.time() - parsedate_to_datetime(cloud[1]["Date"]).timestamp()
    except (KeyError, TypeError, ValueError, OverflowError):
        off = 0.0
    ok = abs(off) <= SKEW_S
    return "clock", texts_de.NET_CLOCK_DE, ok, "" if ok else texts_de.NET_CLOCK_OFF_DE.format(minutes=round(abs(off) / 60))


def _result(checks: list) -> dict:
    return {"ok": all(ok for _, _, ok, _ in checks),
            "checks": [{"key": key, "label": label, "ok": ok, "hint": hint} for key, label, ok, hint in checks]}
