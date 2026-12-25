# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The first and the last moment of the app (spec C, C4-12; acceptance 1, 5, 13): ``edubotics_host/__main__.py``, its log and its exit
codes, which C7-01's launcher reads."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import types

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "tests" / "tools"), str(NATIVE / "host"), str(NATIVE / "engine")]
import product_path  # noqa: E402
from fake_webview2 import Pc, until  # noqa: E402
from edubotics_host import __main__ as start, app_window as window, host, single_instance, texts_de  # noqa: E402
from edubotics_proc import log_drain  # noqa: E402

pytestmark = pytest.mark.stack


@pytest.fixture
def account(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "stderr", sys.stderr)                       # ``main`` puts its own there
    monkeypatch.setattr(single_instance, "Mutex", lambda: types.SimpleNamespace(taken=False))             # one process, many starts
    monkeypatch.setattr(start.faulthandler, "enable", lambda file, all_threads: files.append(file))
    files: list = []
    yield tmp_path / "EduBoticsStation"
    log_drain.drain(getattr(sys.stderr, "pending", lambda: 0))
    for file in files:
        file.close()


def lines_of(root: Path) -> str:
    log_drain.drain(sys.stderr.pending)
    return (root / "logs" / "host.log").read_text("utf-8")


def test_a_start_shows_the_window_first_and_the_host_gets_what_it_needs(account, monkeypatch):
    pc, given = Pc().install(monkeypatch), {}
    monkeypatch.setenv("WEBVIEW2_USER_DATA_FOLDER", "/somewhere")
    monkeypatch.setenv("WebView2_Additional_Browser_Arguments", "--remote-debugging-port=9222")

    class Host(host.Host):
        def start(self, where, other_is_closing: bool) -> None:
            given.update(argv=self._argv(7), closing=other_is_closing, web=self._web, version=self._session._version, shown=pc.panel())
            self.log("before the folder is known")
            lock, run = where()
            given.update(run=run, lock=lock.take())
            self._lock = lock
            self.window.end()
    monkeypatch.setattr(host, "Host", Host)
    assert start.main(["--web", "/app/web"]) == 0
    assert given["argv"][-6:] == ["-m", "edubotics_station", "--control", "7", "--web", "/app/web"] and given["closing"] is False
    assert given["lock"] and given["run"] == account / "run" and given["version"] == (NATIVE.parent / "VERSION").read_text().strip()
    assert "before the folder is known" in lines_of(account)
    assert not [name for name in os.environ if name.upper().startswith("WEBVIEW2_")], "another program's wishes"
    assert (account / "run" / "host.lock").read_bytes() == b"", "it came to its own end"


@pytest.mark.parametrize("answer, goes_on", [(single_instance.SHOWN, False), (single_instance.CLOSING, True), (0, True)])
def test_a_second_start(account, monkeypatch, answer, goes_on):
    """Acceptance 1. The window that is there comes to the front; one that is closing is waited for; none that answers: the lock decides."""
    Pc().install(monkeypatch)
    told = []

    class Taken:
        taken = True

    class Host(host.Host):
        def start(self, where, other_is_closing: bool) -> None:
            told.append(other_is_closing)
            self.window.end()
    monkeypatch.setattr(single_instance, "Mutex", Taken)
    monkeypatch.setattr(single_instance, "show_the_other", lambda: answer)
    monkeypatch.setattr(host, "Host", Host)
    assert start.main([]) == 0 and told == ([answer == single_instance.CLOSING] if goes_on else [])
    if goes_on:
        sys.stderr._stream.nowhere()             # nobody has asked for the folder here


def test_a_pc_without_a_window_says_one_sentence_in_a_box(account, monkeypatch):
    pc = Pc().install(monkeypatch)
    monkeypatch.setattr(Pc, "do_CreateWindowExW", lambda self, *given: None)
    assert start.main([]) == start.EXIT_NO_WINDOW == 3 and pc.boxes == [texts_de.NO_WINDOW_DE]


@pytest.mark.skipif(sys.platform == "win32", reason="there it opens its window")
def test_the_real_command_ends_with_its_code_and_its_sentence(tmp_path):
    """Nothing else is said, and no thread of ours keeps the process."""
    code = product_path.CODE + "from edubotics_host.__main__ import entry\nentry([])"
    run = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, timeout=120,
                         env={**os.environ, "LOCALAPPDATA": str(tmp_path)})
    assert run.returncode == 3 and texts_de.NO_WINDOW_DE in run.stderr and "Traceback" not in run.stderr


def test_an_error_of_ours_is_an_end_nobody_spoke_of(monkeypatch):
    """Exit 1, and the launcher speaks; never 0, never 3."""
    ended = []
    monkeypatch.setattr(start, "main", lambda argv: 1 // 0)              # meant
    monkeypatch.setattr(log_drain, "end_now", ended.append)
    start.entry([])
    monkeypatch.setattr(start, "main", lambda argv: 3)
    start.entry([])
    assert ended == [1, 3]


def test_the_log_waits_for_its_folder_and_holds_nobody(tmp_path):
    log = start._Log(None)                       # ``pythonw`` has no console
    aside = log_drain.Aside(log)
    print("the first line", file=aside)
    until(lambda: aside.pending() > 0)
    log.goes_to(tmp_path)
    start.faulthandler.disable()
    log_drain.drain(aside.pending)
    assert "the first line" in (tmp_path / "host.log").read_text("utf-8")
    nowhere = start._Log(None)
    aside = log_drain.Aside(nowhere)
    print("x", file=aside)
    nowhere.nowhere()
    log_drain.drain(aside.pending)
    assert aside.pending() == 0


def test_where_the_last_window_crashed_is_in_the_next_one_s_log(account, tmp_path):
    """By a real crash inside a C function, as a mistake in the browser's interface would be one. Windows' ``ctypes`` makes an error of it that
    ends the process all the same (exit 1), and the report is written before (run 51699759560)."""
    logs = tmp_path / "logs"
    code = (product_path.CODE + "from pathlib import Path\nimport ctypes\n"
            "from edubotics_host.__main__ import _Log\n_Log(None).goes_to(Path(sys.argv[1]))\n"
            "def in_the_browser():\n    ctypes.CFUNCTYPE(None)(1)()\nin_the_browser()")
    run = subprocess.run([sys.executable, "-c", code, str(logs)], capture_output=True, timeout=120)
    assert run.returncode not in (0, start.EXIT_NO_WINDOW) and "in_the_browser" in (logs / "host-crash.txt").read_text(), "the launcher speaks"
    log = start._Log(None)
    log.goes_to(logs)
    said = (logs / "host.log").read_text("utf-8")
    assert "the last window's crash report: " in said and "in_the_browser" in said
    assert (logs / "host-crash.txt").read_text() == "", "said once"


def test_the_browser_s_folder_never_follows_the_data(account, monkeypatch):
    """Appendix 4 B6: a profile on a school's share is a sign-in on every PC."""
    Pc().install(monkeypatch)
    opened = []
    monkeypatch.setattr(window.Window, "open", lambda self: (opened.append(self.profile), 1 // 0))              # meant
    assert start.main([]) == 3 and opened == [account / "webview"]
