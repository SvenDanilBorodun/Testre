# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The first and the last moment of the app (spec C, C4-12; acceptance 1, 5, 13): ``edubotics_host/__main__.py``, its log and its exit
codes, which C7-01's launcher reads."""

from __future__ import annotations

import io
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
from edubotics_host import __main__ as start, app_window as window, host, single_instance, smart_app_control, texts_de  # noqa: E402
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

    def goes(priority: int) -> None:
        given["place"] = priority
        raise OSError("5: access denied")                    # it costs a line, not the window
    monkeypatch.setattr(start.spawn, "this_process_goes", goes)
    monkeypatch.setenv("WEBVIEW2_USER_DATA_FOLDER", "/somewhere")
    monkeypatch.setenv("WebView2_Additional_Browser_Arguments", "--remote-debugging-port=9222")

    class Host(host.Host):
        def start(self, where, other_is_closing: bool) -> None:
            given.update(argv=self._argv(7), closing=other_is_closing, web=self._web, version=self._session._version, shown=pc.panel())
            self.log("before the folder is known")
            lock, run, arm_left_s = where()
            given.update(run=run, lock=lock.take(), arm=arm_left_s())
            self._lock = lock
            self.window.end()
    monkeypatch.setattr(host, "Host", Host)
    assert start.main(["--web", "/app/web"]) == 0
    assert given["argv"][-6:] == ["-m", "edubotics_station", "--control", "7", "--web", str(Path("/app/web"))] and given["closing"] is False
    assert given["arm"] == 0.0 and not (account / "kit").exists(), "nobody has had the robot, and nothing is written to say so"
    assert given["lock"] and given["run"] == account / "run" and given["version"] == (NATIVE.parent / "VERSION").read_text().strip()
    assert "before the folder is known" in lines_of(account)
    assert given["place"] == start.spawn.STUDENT_SEES and "the window keeps its priority" in lines_of(account)
    assert (account / "logs" / "host-crash.txt").exists(), "a crash of this one would be written there"
    assert not [name for name in os.environ if name.upper().startswith("WEBVIEW2_")], "another program's wishes"
    assert (account / "run" / "host.lock").read_bytes() == b"", "it came to its own end"


@pytest.fixture
def the_first(account):
    """The app of this account that is there already, with a crash report of its own."""
    lock = single_instance.HostLock(account / "run" / "host.lock")
    assert lock.take()
    (account / "logs").mkdir()
    (account / "logs" / "host-crash.txt").write_text("the first one's")
    yield lock
    lock.over()


@pytest.mark.parametrize("answers, goes_on, box", [
    ([single_instance.SHOWN], False, []), ([0, single_instance.CLOSING], True, []), ([0], False, [texts_de.RUNS_HERE_DE])])
def test_a_second_start(account, the_first, monkeypatch, answers, goes_on, box):
    """Acceptance 1. The window that is there comes to the front; one that is closing is waited for; one that does not answer is in this very
    Windows session, and is looked for until ``ELSEWHERE_S`` is over (the checker's F3)."""
    pc = Pc().install(monkeypatch)
    monkeypatch.setattr(host, "ELSEWHERE_S", 0.5)
    answers, told = [*answers], []
    told = []

    class Taken:
        taken = True

    class Host(host.Host):
        def start(self, where, other_is_closing: bool) -> None:
            told.append(other_is_closing)
            self.window.end()
    monkeypatch.setattr(single_instance, "Mutex", Taken)
    monkeypatch.setattr(single_instance, "show_the_other", lambda *within_s: answers.pop(0) if len(answers) > 1 else answers[0])
    monkeypatch.setattr(host, "Host", Host)
    assert start.main([]) == 0 and told == [True] * goes_on and pc.boxes == box
    assert (account / "logs" / "host-crash.txt").read_text() == "the first one's", "it belongs to a host that lives"
    if hasattr(sys.stderr, "_stream"):
        sys.stderr._stream.nowhere()             # nobody may have asked for the folder here


def test_a_name_that_is_somebody_else_s_stops_nobody(account, monkeypatch):
    """Another program has it, or one of ours that has just died: the lock is free, and this one is the app."""
    Pc().install(monkeypatch)
    told = []

    class Host(host.Host):
        def start(self, where, other_is_closing: bool) -> None:
            told.append((other_is_closing, where()[0].take()))
            self.window.end()
    monkeypatch.setattr(single_instance, "Mutex", lambda: types.SimpleNamespace(taken=True))
    monkeypatch.setattr(single_instance, "show_the_other", lambda *within_s: 0)
    monkeypatch.setattr(host, "Host", Host)
    assert start.main([]) == 0 and told == [(False, True)]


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


def test_a_log_without_a_folder_still_says_why(account, monkeypatch):
    """Whatever fails on the way there, the policy or the folder itself: nobody waits for it any more, and the console has the lines."""
    from edubotics_station import protokoll

    monkeypatch.setattr(protokoll, "Protokoll", lambda logs: 1 // 0)     # meant
    log = start._Log(console := io.StringIO())
    with pytest.raises(ZeroDivisionError):
        start._where(log)
    assert log._known.is_set()
    log.write("why")
    assert console.getvalue() == "why"


def test_who_had_the_robot_last_has_written_what_is_left_of_the_arm(account):
    """By the station's own class, as the station leaves it: with the arm under power, with it limp, and as one that was killed."""
    from edubotics_station import kit_state, policy, ports

    log = start._Log(io.StringIO())
    lock, _, arm_left_s = start._where(log)
    station = kit_state.KitState(account / "kit", False, policy.Account(ports.user_sid(), ports.account_name()))
    for seconds in (120.0, 0.0):
        assert station.take("a test") is None
        station.arm.was_left(seconds)
        station.release()
        before = (account / "kit" / "owner.lock").read_bytes()
        assert seconds - 5.0 <= arm_left_s() <= seconds
        assert (account / "kit" / "owner.lock").read_bytes() == before, "it is only read"
    station.arm.was_left(120.0)
    assert station.take("a test") is None and arm_left_s() == host.m.HELD, "the checker's H1: it is none of „no arm is left“"
    os.close(station._held)                      # it was killed, and nobody knows when
    station._held = None
    assert host.m.LEFT_S - 5.0 <= arm_left_s() <= host.m.LEFT_S
    del lock


def test_a_robot_that_was_let_go_of_between_two_questions_is_nobody_s(tmp_path):
    """Its 0.0 was „somebody has it“, and a moment later nobody has: what they left is asked for once more."""
    says = [0.0, 200.0]
    kit = types.SimpleNamespace(root=tmp_path, arm_left_s=lambda: says.pop(0), holder=lambda: None)
    assert start._what_is_said_of_the_arm(kit) == 0.0 and len(says) == 2, "there is no file: nobody ever had the robot"
    (tmp_path / "owner.lock").write_bytes(b"")
    assert start._what_is_said_of_the_arm(kit) == 200.0


def test_where_the_last_window_crashed_is_in_the_next_one_s_log(account, tmp_path):
    """By a real crash inside a C function, as a mistake in the browser's interface would be one. Windows' ``ctypes`` makes an error of it that
    ends the process all the same (exit 1), and the report is written before (run 51699759560)."""
    logs = tmp_path / "logs"
    code = (product_path.CODE + "from pathlib import Path\nimport ctypes\n"
            "from edubotics_host.__main__ import _Log, _last_crash\nlogs = Path(sys.argv[1])\n_last_crash(logs, _Log(None).goes_to(logs))\n"
            "def in_the_browser():\n    ctypes.CFUNCTYPE(None)(1)()\nin_the_browser()")
    run = subprocess.run([sys.executable, "-c", code, str(logs)], capture_output=True, timeout=120)
    assert run.returncode not in (0, start.EXIT_NO_WINDOW) and "in_the_browser" in (logs / "host-crash.txt").read_text(), "the launcher speaks"
    start._last_crash(logs, start._Log(None).goes_to(logs))
    said = (logs / "host.log").read_text("utf-8")
    assert "the last window's crash report: " in said and "in_the_browser" in said
    assert (logs / "host-crash.txt").read_text() == "", "said once"


def test_the_browser_s_folder_never_follows_the_data(account, monkeypatch):
    """Appendix 4 B6: a profile on a school's share is a sign-in on every PC."""
    Pc().install(monkeypatch)
    opened = []
    monkeypatch.setattr(window.Window, "open", lambda self: (opened.append(self.profile), 1 // 0))              # meant
    assert start.main([]) == 3 and opened == [account / "webview"]


def test_an_unsigned_app_starts_nothing_where_smart_app_control_would_stop_it(monkeypatch):
    """C7-01. What decides is ``test_selftest.py``'s."""
    said: list = []
    monkeypatch.setattr(smart_app_control, "forbids", lambda home: home == start.HOME)
    monkeypatch.setattr(window, "box_without_a_window", said.append)
    monkeypatch.setattr(single_instance, "Mutex", lambda: pytest.fail("it went on"))
    monkeypatch.setattr(start.crash_report, "keep_memory_out", lambda: None)
    assert start.main([]) == 0 and said == [texts_de.SAC_BLOCKS_PILOT_DE]
