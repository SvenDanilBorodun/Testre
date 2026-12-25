# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What leaves the app's window, and what never does (spec C, C4-12; acceptance 3): ``edubotics_host/external_links.py``."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import sys
import threading

import pytest

NATIVE = Path(__file__).resolve().parents[1]
REPO = NATIVE.parent
sys.path[:0] = [str(NATIVE / "host"), str(NATIVE / "engine")]
from edubotics_host import external_links, host, texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
ORIGIN = "http://127.0.0.1:29200"
WEB = Path("/app/web")
_SPEC = importlib.util.spec_from_file_location(
    "legal_links", REPO / "robotis_ai_setup" / "cloud_training_api" / "app" / "services" / "legal_links.py")
legal_links = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(legal_links)

GOES = ["https://www.example.org", "https://example.org/a/b?c=d&e=%C3%BC#f", "https://huggingface.co/datasets/x/y", "https://xn--mnchen-3ya.de/",
        "https://example.org:8443/", "HTTPS://EXAMPLE.ORG/", "https://example.org/" + "a" * (2048 - 20)]
REFUSED = [
    "", " ", "http://example.org/", "ftp://example.org/", "file:///C:/Windows/System32/calc.exe", "file://server/share/x.exe", "C:\\Windows\\System32\\calc.exe",
    "C:/Windows/System32/calc.exe", "calc.exe", "\\\\server\\share\\x.exe", "//example.org/", "ms-settings:", "ms-msdt:/id", "search-ms:query=x",
    "javascript:alert(1)", "data:text/html,x", "blob:http://127.0.0.1:29200/1", "about:blank", "mailto:a@example.org", "edubotics:x", "https:",
    "https://", "https:///x", "https:example.org", "https://a@example.org/", "https://a:b@example.org/", "https://@example.org/", "https://example.org:x/",
    "https://example.org:99999/", "https://example.org/\"&calc", "https://example.org/'", "https://example.org/<x>", "https://example.org/a b",
    "https://example.org/\n", "\nhttps://example.org/", "https://example.org/\t", "https://example.org/\\x", "https://example.org/`x`",
    "https://münchen.de/", "https://example.org/\u202egnp.exe", "https://example.org/" + "a" * 2048, "https://[::1", "https://example.org/\x00"]
OURS = {ORIGIN + "/kamera_tafel.pdf": str(WEB / "kamera_tafel.pdf"), ORIGIN + "/": None, ORIGIN + "/index.html": None,
        ORIGIN + "/kamera_tafel.pdf?x": None, ORIGIN + "/../kamera_tafel.pdf": None, ORIGIN + "/static/../kamera_tafel.pdf": None,
        ORIGIN + "/%6bamera_tafel.pdf": None, ORIGIN + "/api/system/status": None, "http://127.0.0.1:29201/kamera_tafel.pdf": None,
        "http://127.0.0.1:292000/kamera_tafel.pdf": None, "http://localhost:29200/kamera_tafel.pdf": None}


@pytest.mark.parametrize("url", GOES)
def test_a_web_address_goes_to_the_browser(url):
    assert external_links.target_of(url, ORIGIN, WEB) == url


@pytest.mark.parametrize("url", REFUSED, ids=lambda url: ascii(url)[:40])
def test_everything_else_is_refused(url):
    assert external_links.target_of(url, ORIGIN, WEB) is None


@pytest.mark.parametrize("url", OURS)
def test_of_our_own_only_the_tafel_and_never_by_its_address(url):
    assert external_links.target_of(url, ORIGIN, WEB) == OURS[url]
    assert external_links.target_of(url, "", WEB) is None, "no page, no file"


def test_the_rules_are_the_cloud_s():
    """A legal link the cloud serves opens, and what it would refuse at its boot does not."""
    for url in [*GOES, *REFUSED]:
        try:
            clouds = legal_links.check_url(url)
        except ValueError:
            clouds = None
        ours = external_links.target_of(url, ORIGIN, WEB)
        if clouds != url and clouds is not None:
            continue                             # it trims what an administrator typed; a page's link is taken as it is
        assert (ours == url) == (clouds == url), url


def test_the_one_file_is_the_one_the_page_links_to():
    page = REPO / "physical_ai_tools" / "physical_ai_manager"
    linked = {path for source in (page / "src").rglob("*.jsx") if "__tests__" not in source.parts
              for path in re.findall(r"""['"](/[\w./-]+\.pdf)['"]""", source.read_text("utf-8"))}
    assert linked == set(external_links.BUNDLED)
    assert all((page / "public" / name).is_file() for name in external_links.BUNDLED.values())


def test_every_link_of_the_page_that_wants_a_window_is_known():
    """Acceptance 11. Each leaves the window through ``external_links``: an address the cloud or the Hub gave (https, or it is refused),
    or the one file above. A new one with a path of ours would open nothing, so it is red here first."""
    source, found = REPO / "physical_ai_tools" / "physical_ai_manager" / "src", {}
    for path in sorted(each for kind in ("*.js", "*.jsx") for each in source.rglob(kind) if "__tests__" not in each.parts):
        text = path.read_text("utf-8")
        assert "window.open(" not in text, path.name
        for tag in re.findall(r"<a\b(?:[^>{]|\{[^}]*\}|=>)*>", text):
            if "_blank" in tag:
                found.setdefault(path.name, []).append(re.search(r"href=(\{[^}]*\}|\"[^\"]*\")", tag).group(1))
        assert text.count("_blank") == len(found.get(path.name, [])), f"{path.name}: one that was not read"
    hub = "{`https://huggingface.co/${job.model_name}"
    assert found == {"MyModels.js": [hub, hub], "TrainingLiveChart.js": [hub], "CardMenu.jsx": ["{it.href}"], "DetailsPanel.jsx": ["{link.href}"],
                     "LegalLinks.jsx": ["{link.href}"], "StudentTrainingHistoryDrawer.js": ["{t.log_url}"],
                     "KameraTafelLink.jsx": ["{KAMERA_TAFEL_PDF}"]}


class Window:
    def __init__(self) -> None:
        self.boxes, self.said = [], threading.Event()

    def box(self, text: str) -> None:
        self.boxes.append(text)
        self.said.set()


def test_a_link_never_holds_the_window_and_a_failure_is_said(monkeypatch):
    """„Browser gesperrt“: a school that lets nothing open says so to the student, and the log has no address."""
    window, log, opened, go = Window(), [], [], threading.Event()
    ours = host.Host(window, "1", WEB, None, log.append)

    def open_it(target: str) -> None:
        opened.append((target, threading.current_thread()))
        assert go.wait(30)
        raise OSError(5, "refused")
    monkeypatch.setattr(external_links, "open_it", open_it)
    ours.link("https://example.org/a")
    ours.link("ms-settings:")
    assert window.boxes == [] and len(log) == 1
    go.set()
    assert window.said.wait(30) and window.boxes == [texts_de.LINK_BLOCKED_DE.format("https://example.org/a")]
    assert [target for target, _ in opened] == ["https://example.org/a"] and opened[0][1] is not threading.current_thread()
    opened[0][1].join(30)
    assert not [line for line in log if "example.org" in line or "ms-settings" in line]
