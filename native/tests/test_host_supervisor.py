# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The host over the real station (spec C, C4-12; acceptance 1, 2, 4, 5, 12, 13): its process, its channel, its page on real
sockets, with stand-ins for the robot's children and for the window (``tools/fake_window.py``)."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import queue
import signal
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import station_children  # noqa: E402
from station_rig import STATION, WITHIN_S, StationProcess, a_port_of_its_own, is_alive  # noqa: E402
from fake_window import FakeWindow  # noqa: E402
from test_front_local_zone import write_web  # noqa: E402
from edubotics_host import host, machine as m, single_instance, texts_de  # noqa: E402
from edubotics_proc import identity, net, spawn  # noqa: E402

pytestmark = pytest.mark.stack


class App:
    """One account's app: ``start()`` is a click on its icon."""

    def __init__(self, folder: Path, values=None, **orders) -> None:
        self.folder, self.values = folder, values or {}
        self.stage = station_children.Stage(folder / "stage")
        self.stage.order(**orders)
        self.root = folder / "local" / "EduBoticsStation"
        self.root.mkdir(parents=True, exist_ok=True)
        self.port = a_port_of_its_own()
        (self.root / "settings.json").write_text(json.dumps({"port": self.port}))
        self.web = write_web(folder)
        self.log: list = []
        self.hosts: list = []
        self.argv_given: list = []
        self.arm_left_s = 0.0                    # what the robot's own file says; ``None``: nobody can say

    def argv(self, control: int) -> list:
        argv = spawn.python_argv("-c", STATION, str(Path(__file__).resolve().parent / "tools"), str(self.stage.folder),
                                 json.dumps(self.values), "--control", str(control), "--web", str(self.web))
        self.argv_given.append(argv)
        return argv

    def where(self) -> tuple:
        return single_instance.HostLock(self.root / "run" / "host.lock"), self.root / "run", lambda: self.arm_left_s

    def start(self, other_is_closing: bool = False, where=None, argv=None) -> FakeWindow:
        window = FakeWindow()
        window.listener = ours = host.Host(window, "9.8.7", self.web, argv or self.argv, self.log.append)
        self.hosts.append((window.start(), ours))
        window.soon(lambda: ours.start(where or self.where, other_is_closing))
        return window

    def station(self, window: FakeWindow) -> int:
        """The process id of the station this window has now."""
        return next(ours for shown, ours in self.hosts if shown is window)._station.process.pid

    def up(self) -> FakeWindow:
        window = self.start()
        window.wait_for(m.PAGE)
        return window

    def __enter__(self) -> "App":
        return self

    def __exit__(self, *exc) -> None:
        for window, ours in self.hosts:
            window.soon(lambda ours=ours: ours._station and host._end(ours._station.process.kill))
            window.soon(window.end)
        for window, ours in self.hosts:
            window.thread.join(WITHIN_S)
            ours._station and host._end(ours._station.process.kill)      # its window may have gone without it
            ours.over()
        for entry in self.stage.journal(None, "starts"):
            with contextlib.suppress(OSError):
                if os.name == "posix":
                    os.kill(entry["pid"], signal.SIGKILL)


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in [name for name in os.environ if name.startswith(("EDUBOTICS_", "HF_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    with App(tmp_path) as app:
        yield app


def until(is_so, what=lambda: "") -> None:
    end = time.monotonic() + WITHIN_S
    while not is_so():
        assert time.monotonic() < end, what()
        time.sleep(0.01)


def until_it_is(window: FakeWindow, screen: m.Screen) -> None:
    until(lambda: window.screens[-1] == screen, lambda: window.screens[-1])


def close_the_way_the_page_does(window: FakeWindow) -> None:
    """StationCloseGuard: it takes the X and asks the station for the end."""
    window.does("x")
    assert ("ask", None) in window.did
    answer = window.page.ask("POST", "/api/system/host/close")
    assert answer.status == 200, answer.said


def test_a_start_and_the_end_of_a_lesson(app):
    """Acceptance 1 and 5: the page opens at the port the station reported, with a key that is good once, and nothing is asked
    for before; the X stops the environment first, and the window stays until the station is gone."""
    window = app.up()
    assert [what for what, _ in window.did if what in ("prepare", "open")] == ["prepare", "open"]
    page, pid = window.page, app.station(window)
    assert page.origin == f"http://127.0.0.1:{app.port}" and [status for _, status in page.statuses] == [303, 200]
    assert page.ask("POST", "/api/system/environment/start").status == 200
    close_the_way_the_page_does(window)
    assert window.is_over() and window.screens[-1].name == "closing"
    assert not is_alive(pid) and [entry["what"] for entry in app.stage.journal("robot")][-1] == "exits"
    assert window.did[-1] == ("end", None)
    assert app.log and not [line for line in app.log if "__session" in line or "127.0.0.1" in line], "no address of the window"


def test_the_key_is_in_no_log_and_on_no_command_line_and_the_station_outlives_its_host(app, monkeypatch):
    """The key goes over the stdin. No job holds the station: when the host is killed, it has to save a recording first."""
    given, keys, spawned, made = [], [], spawn.spawn_child, host.session.Session.new_key
    monkeypatch.setattr(spawn, "spawn_child", lambda *a, **how: (given.append(how), spawned(*a, **how))[1])
    monkeypatch.setattr(host.session.Session, "new_key", lambda self: (keys.append(made(self)), keys[-1])[1])
    window = app.up()
    seen = len(window.screens)
    window.does("page_broke")
    window.wait_for(m.PAGE, since=seen)
    assert [how["kill_on_close"] for how in given] == [False] and given[0]["stdin_lines"] == (keys[0],)
    assert len(set(keys)) == 2 and keys[1] in window.did[-1][1] + str(window.did)
    ours = window.listener
    assert not [key for key in keys if key in "\n".join([*app.log, *ours._station.lines, *map(str, app.argv_given)])]


def test_a_second_x_and_the_page_s_own_end_are_one(app):
    window = app.up()
    close_the_way_the_page_does(window)
    for _ in range(3):
        window.soon(window.listener.x)
    assert window.is_over() and [what for what, _ in window.did].count("ask") == 1


def test_a_station_that_dies_comes_back_on_its_port(app):
    """Acceptance 2: „Task beenden“ on it. The page of the dead one is gone before the next starts, nobody is asked, and the next
    page has a key and a session of its own."""
    window = app.up()
    first, pid, seen = window.page, app.station(window), len(window.screens)
    os.kill(pid, signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL)
    window.wait_for(m.PAGE, since=seen)
    assert {screen.name for screen in window.screens[seen:]} == {"crashed", m.PAGE}
    assert window.page is not first and window.page.origin == first.origin and app.station(window) != pid
    assert window.page.ask("GET", "/api/system/status").status == 200 and first.ask("GET", "/api/system/status").status == 401
    order = [what for what, _ in window.did if what in ("open", "close")]
    assert order == ["open", "close", "open"]


def test_the_arm_of_a_station_that_died_is_spoken_of_until_the_board_has_let_go(app, monkeypatch):
    """And then the line goes by itself, though nothing else happens and nobody can say more: a disk that hangs is not asked again."""
    monkeypatch.setattr(m, "LEFT_S", 5.0)
    monkeypatch.setattr(host, "AGAIN_S", 1000.0)
    window = app.up()
    app.arm_left_s = None
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant: the next one does not come
    os.kill(app.station(window), signal.SIGTERM)
    window.wait_for("sentence")
    assert ("crashed", m.ALONE) in [(screen.name, screen.robot) for screen in window.screens]
    until_it_is(window, m.Screen("sentence", "Ein Satz.", (m.RETRY,)))


@pytest.mark.parametrize("says, word", [(0.0, m.NOTHING), (200.0, m.ALONE), (None, m.ALONE)])
def test_an_arm_that_an_earlier_start_left_is_spoken_of(app, says, word):
    """The checker's G5: closed with an arm under power, and opened again within five minutes, and no page comes."""
    app.arm_left_s = says
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant
    window = app.start()
    window.wait_for("sentence")
    assert {screen.robot for screen in window.screens if screen.name != "starting" or screen != window.screens[0]} == {word}
    window.does("x")
    assert window.is_over() if word == m.NOTHING else window.screens[-1].name == "arm question"


def test_what_the_robot_s_file_says_ends_the_worst(app, monkeypatch):
    """An environment nobody ever started leaves no arm: the word that follows the end of the station takes it back at once."""
    monkeypatch.setattr(host, "AGAIN_S", 1000.0)                         # it is not the next round that says so
    window = app.up()
    app.arm_left_s = 0.0
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant
    os.kill(app.station(window), signal.SIGTERM)
    window.wait_for("sentence")
    until_it_is(window, m.Screen("sentence", "Ein Satz.", (m.RETRY,)))


def test_an_answer_about_the_robot_gets_old(app, monkeypatch):
    """A class that switches users: another account takes the robot after this window has asked, and lets go of it again."""
    monkeypatch.setattr(host, "AGAIN_S", 0.2)
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant
    window = app.start()
    window.wait_for("sentence")
    for says, word in ((m.HELD, m.ENDS), (200.0, m.ALONE), (0.0, m.NOTHING), (m.HELD, m.ENDS)):
        app.arm_left_s = says
        until_it_is(window, m.Screen("sentence", "Ein Satz.", (m.RETRY,), word))


def test_nobody_asks_for_the_robot_while_the_page_is_there_or_an_answer_is_out(app, monkeypatch):
    monkeypatch.setattr(host, "AGAIN_S", 0.05)
    window = app.up()
    ours, before = window.listener, window.listener._asked
    time.sleep(0.5)
    assert ours._asked == before, "the page has the station's own word"
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant
    os.kill(app.station(window), signal.SIGTERM)
    window.wait_for("sentence")
    until(lambda: ours._asked > before + 4)
    gate, asked = threading.Event(), []
    ours._who_knows = lambda: (asked.append(1), gate.wait(WITHIN_S), 0.0)[2]                 # a disk that hangs
    until(lambda: asked)
    time.sleep(1.0)
    assert len(asked) == 1, "a thread for each time it is asked"
    gate.set()
    until(lambda: len(asked) > 3)


def test_the_second_click_of_a_double_click_presses_nothing_else(app):
    """„Abbrechen“ goes back to a panel with „Erneut versuchen“ at the same place: on one of a station that is silent it would end it."""
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant
    app.arm_left_s = 200.0
    window = app.start()
    window.wait_for("sentence")
    window.does("x")
    assert window.screens[-1].name == "arm question"
    window.does("pressed", m.STAY)
    assert window.screens[-1].name == "sentence"
    window.soon(lambda: window.listener.pressed(m.RETRY))
    window.does("tick")
    assert window.screens[-1].name == "sentence" and len(app.argv_given) == 1
    window.does("pressed", m.RETRY)
    window.wait_for("starting", since=len(window.screens) - 1)


def test_a_double_click_does_not_go_through_two_panels_with_the_same_button(app):
    """A browser that is missing stands over what the station has to say: the first click takes it away, and „Erneut versuchen“ is there again."""
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant
    window = app.start()
    window.wait_for("sentence")
    window.soon(lambda: window.listener.no_browser("webview2 silent"))
    window.does("tick")
    assert window.screens[-1].name == "webview2 silent" and window.screens[-1].buttons == window.screens[-2].buttons == (m.RETRY,)
    window.does("pressed", m.RETRY)
    assert window.screens[-1].name == "sentence"
    window.soon(lambda: window.listener.pressed(m.RETRY))
    window.does("tick")
    assert window.screens[-1].name == "sentence" and len(app.argv_given) == 1, "the second click was meant for the browser"


def test_a_folder_that_is_closed_to_us_is_said_once(app, monkeypatch):
    """Asked again every ten seconds, for as long as no page is there; and once more when it is something else, or came back meanwhile. No
    answer is none: what was so of the arm may still be so."""
    monkeypatch.setattr(host, "AGAIN_S", 0.05)
    app.arm_left_s = 200.0
    app.values["REFUSED"] = ["Ein Satz.", "planted"]                     # meant
    window = app.start()
    window.wait_for("sentence")
    ours, asked, trouble = window.listener, [], [PermissionError]

    def who_knows() -> float:
        asked.append(trouble[0])
        if trouble[0] is not None:
            raise trouble[0]("planted")          # meant
        return 0.0

    ours._who_knows = who_knows
    for what, robot in ((PermissionError, m.ALONE), (FileExistsError, m.ALONE), (None, m.NOTHING), (FileExistsError, m.NOTHING)):
        trouble[0], before = what, len(asked)
        until(lambda: len(asked) > before + 4)
        assert window.screens[-1].robot == robot
    said = [line.rpartition("(")[2] for line in app.log if "nobody can say what was left of the arm" in line]
    assert said == ["PermissionError)", "FileExistsError)", "FileExistsError)"]


def test_only_the_newest_word_of_the_arm_counts(app):
    """A disk that answers late speaks of a station before the last one."""
    ours, answers = app.up().listener, []

    def slow():
        answers.append(gate := threading.Event())
        said = len(answers)
        assert gate.wait(WITHIN_S)
        return {1: 0.0, 2: 100.0}[said]
    ours._who_knows = slow
    heard = []
    ours._machine.arm_left = heard.append
    ours._step = lambda event, *given: event(*given)
    for number in (1, 2):
        ours.window.does("tick")
        ours._ask_for_the_arm()
        while len(answers) < number:
            time.sleep(0.01)
    for gate in answers:
        gate.set()
    end = time.monotonic() + WITHIN_S
    while not heard and time.monotonic() < end:
        time.sleep(0.01)
    ours.window.does("tick")
    assert heard == [100.0]


def test_a_port_somebody_else_has_is_the_student_s_question(app):
    """Acceptance 4. Nothing is opened, whatever answers there; the same port again when it is free; another one on the word."""
    taken = net.listen_exclusive(port=app.port)
    try:
        window = app.start()
        window.wait_for("port taken")
        assert window.screens[-1] == m.Screen("port taken", str(app.port), (m.RETRY, m.NEW_PORT)) and window.pages == []
        seen = len(window.screens)
        window.does("pressed", m.RETRY)
        window.wait_for("port taken", since=seen)
        seen = len(window.screens)
        window.does("pressed", m.NEW_PORT)
        window.wait_for(m.PAGE, since=seen)
        assert window.page.origin != f"http://127.0.0.1:{app.port}"
    finally:
        taken.close()


def test_a_window_whose_browser_died_opens_again_on_the_same_station(app):
    """Acceptance 12: another key, another cookie, the environment untouched. The word that makes the page forget the last student
    goes along once: the second page is the same student's."""
    window = app.up()
    first, pid = window.page, app.station(window)
    assert first.ask("POST", "/api/system/environment/start").status == 200 and first.latch
    seen = len(window.screens)
    window.does("page_broke")
    window.wait_for(m.PAGE, since=seen)
    second = window.page
    assert second is not first and app.station(window) == pid and "fresh=" not in second.url and "_v=9.8.7" in second.url
    assert first.ask("GET", "/api/system/status").status == 401
    status = json.loads(second.ask("GET", "/api/system/status").said)
    assert status["robot_tier_up"] is True, "the robot was never gone"


def test_a_page_that_hangs_is_asked_about_in_the_window(app):
    """Acceptance 5's native way: the host's own line to the station ends it, with no page at all."""
    window = app.up()
    window.page.takes_the_x = None
    window.does("x")
    window.wait_for("close question", within_s=m.PAGE_ANSWER_S + WITHIN_S)
    window.does("pressed", m.CLOSE)
    assert window.is_over() and window.screens[-1].name == "closing"


def test_a_page_that_says_no_is_asked_about_at_once(app):
    """One that crashed has nobody who takes the event: no five seconds, and never taken for a yes."""
    window = app.up()
    for says in (False, 1, "true"):
        seen, window.page.takes_the_x = len(window.screens), says
        window.does("x")
        window.wait_for("close question", since=seen, within_s=m.PAGE_ANSWER_S / 2)
        window.does("pressed", m.STAY)
    assert window.screens[-1].name == m.PAGE


def test_a_logoff_tells_the_station_and_waits_for_it(app):
    """Appendix 4 B1.4: the call Windows waits for returns once the station is gone, within its five seconds."""
    window = app.up()
    assert window.page.ask("POST", "/api/system/environment/start").status == 200
    pid, begun = app.station(window), time.monotonic()
    window.does("session_ends")
    assert time.monotonic() - begun < host.LOGOFF_S + 1.0 and window.did[-1] == ("end", None) and not is_alive(pid)


# ── two starts, and a start after a bad end ──────────────────────────────────────────────────────────────────

def test_a_second_host_of_the_account_says_so_and_goes(app, monkeypatch):
    """Another Windows session of the same account: no window of this one can come to the front."""
    monkeypatch.setattr(host, "ELSEWHERE_S", 0.3)
    first = app.up()
    second = app.start()
    assert second.is_over() and second.boxes == [texts_de.RUNS_ELSEWHERE_DE] and second.pages == []
    assert first.page.ask("GET", "/api/system/status").status == 200 and len(app.argv_given) == 1, "one station"


def test_a_host_of_another_session_that_is_about_to_end_is_waited_for(app):
    """Its student closed it a moment ago: ``ELSEWHERE_S``."""
    first = app.up()
    second = app.start()
    time.sleep(1.0)
    assert second.boxes == [] and len(app.argv_given) == 1
    close_the_way_the_page_does(first)
    assert first.is_over()
    app.hosts[0][1].over()                       # the end of its process
    second.wait_for(m.PAGE)
    assert second.boxes == []


def test_a_window_that_never_finishes_closing_is_no_other_session(app, monkeypatch):
    monkeypatch.setattr(m, "LAST_ONE_S", 0.3)
    app.up()
    second = app.start(other_is_closing=True)
    assert second.is_over() and second.boxes == [texts_de.STILL_RUNS_DE] and len(app.argv_given) == 1


def test_a_start_that_was_told_to_go_starts_nothing_behind_its_box(app, monkeypatch):
    """Windows shows a box in a loop of its own: what comes meanwhile is still done."""
    monkeypatch.setattr(m, "LAST_ONE_S", 0.3)
    first = app.up()
    second, came = app.start(other_is_closing=True), []
    ours, has_it = second.listener, second.listener._have_the_lock
    ours._have_the_lock = lambda *given: (has_it(*given), came.append(given[1]))

    def box(text: str) -> None:
        first.does("session_ends")               # its station and it are gone: the lock is free now, and nothing else runs
        app.hosts[0][1].over()
        end = time.monotonic() + WITHIN_S
        while not came and time.monotonic() < end:
            with contextlib.suppress(queue.Empty):
                second._tasks.get(timeout=0.02)()
    second.box = box
    assert second.is_over() and came == [None] and len(app.argv_given) == 1


def test_a_click_while_the_window_closes_opens_the_app_again(app, monkeypatch):
    """D2: the first one is about to go and said so; the second waits for its end, however long, and then starts by itself."""
    monkeypatch.setattr(host, "ELSEWHERE_S", 0.2)
    first = app.up()
    second = app.start(other_is_closing=True)
    second.wait_for("last one")
    time.sleep(0.5)
    assert len(app.argv_given) == 1
    close_the_way_the_page_does(first)
    assert first.is_over()
    app.hosts[0][1].over()                       # the end of its process
    second.wait_for(m.PAGE)
    assert len(app.argv_given) == 2
    end = time.monotonic() + WITHIN_S
    while second.listener._machine.left is not None:
        assert time.monotonic() < end, "the robot's own file says that no arm is left, and nobody listened"
        time.sleep(0.01)


def test_a_station_whose_host_was_killed_is_waited_for(app):
    """D3: it is saving a recording. Never a second station beside it."""
    with StationProcess(app.folder) as left:     # it has the account's folder and its port
        window = app.start()
        window.wait_for("last one")
        assert window.pages == [] and app.argv_given == []
        left.channel.send("shutdown")            # it ends in order, as at the end of its channel
        assert left.ended() == 0
        window.wait_for(m.PAGE)
        assert "starting" in [screen.name for screen in window.screens]


def test_a_station_that_hangs_is_ended_after_its_own_last_resort(app, monkeypatch):
    monkeypatch.setattr(m, "LAST_ONE_S", 1.0)
    with StationProcess(app.folder) as left:
        window = app.start()
        window.wait_for(m.PAGE)
        assert left.process.wait(WITHIN_S) != 0
        assert [line for line in app.log if "did not end by itself: it is ended" in line]


def test_without_the_lock_a_station_that_runs_is_nobody_s_to_end(app, monkeypatch):
    """The checker's F7. Its host may live, in another Windows session, with a lesson: only whoever has the lock knows that it does not."""
    monkeypatch.setattr(m, "LAST_ONE_S", 0.5)
    first = app.up()
    pid = app.station(first)

    def where():
        lock, run, arm_left_s = app.where()

        def refused():
            raise PermissionError("planted")     # meant
        lock.take = refused
        return lock, run, arm_left_s
    second = app.start(where=where)
    second.wait_for("last one")
    assert second.is_over() and second.boxes == [texts_de.STILL_RUNS_DE] and second.pages == []
    assert is_alive(pid) and first.page.ask("GET", "/api/system/status").status == 200 and len(app.argv_given) == 1


def test_a_number_somebody_else_has_by_now_costs_nobody_anything(app):
    """The mark of a station that is long gone, with the number of a process that lives."""
    (app.root / "run").mkdir()
    said = identity.of(os.getpid()) | {"pid": os.getppid(), "image": "/somewhere/else"}
    (app.root / "run" / "station.lock").write_text(json.dumps(said))
    app.up()
    assert not [line for line in app.log if "last start" in line]


# ── a station that does not come ─────────────────────────────────────────────────────────────────────────────

def test_the_station_s_own_sentence_is_shown(app):
    """Acceptance 13: exit 4, the last line of its stderr. A second try is the student's."""
    app.values["REFUSED"] = ["Der Ordner für die Daten darf dort nicht liegen.", "the policy names a share"]
    window = app.start()
    window.wait_for("sentence")
    assert window.screens[-1] == m.Screen("sentence", "Der Ordner für die Daten darf dort nicht liegen.", (m.RETRY,))
    assert len(app.argv_given) == 1
    app.values.clear()
    window.does("pressed", m.RETRY)
    window.wait_for(m.PAGE)


def test_a_program_windows_does_not_start(app):
    window = app.start(argv=lambda control: [str(app.folder / "nothing.exe"), str(control)])
    window.wait_for("blocked")
    window.does("x")
    assert window.is_over()


def test_a_station_without_its_page_cannot_start(app):
    (app.web / "web-manifest.json").unlink()
    window = app.start()
    window.wait_for("cannot start")
    assert [line for line in app.log if "refusing to start" in line], "why is in the log"


def test_an_account_whose_folder_cannot_be_read_still_gets_its_answer(app):
    def refused():
        raise ValueError("the policy")
    window = app.start(where=refused)
    window.wait_for(m.PAGE)


SILENT = "import time; time.sleep(120)"          # a station that says nothing


def test_events_the_host_does_not_know_change_nothing(app):
    window = app.start(argv=lambda control: spawn.python_argv("-c", SILENT))
    ours = window.listener
    window.wait_for("starting")
    while ours._station is None:
        time.sleep(0.01)
    for event in ({"event": "update"}, {"event": "port"}, {"event": "port", "port": True}, {"event": "port", "port": 1.0},
                  {"event": "bind_failed", "port": "1"}, {"event": 7}, {"event": None}, {"event": "ready"}):
        window.soon(lambda event=event: ours.told(ours._station, event["event"], event))
    window.soon(lambda: ours.told(object(), "port", {"event": "port", "port": 1}))       # of a station that is no more
    window.does("tick")
    assert ours._machine.port is None and window.screens[-1].name == "starting"


def test_the_last_words_of_a_station_are_waited_for(app, monkeypatch):
    """Its end and its last line come on two ways, and the sentence is that line."""
    pump = host.Station._pump
    monkeypatch.setattr(host.Station, "_pump", lambda self, stream: (time.sleep(0.3), pump(self, stream)))
    says = "import sys; print('Ein Satz über den Ordner.', file=sys.stderr); sys.exit(4)"
    window = app.start(argv=lambda control: spawn.python_argv("-c", says))
    window.wait_for("sentence")
    assert window.screens[-1].detail == "Ein Satz über den Ordner."


def test_a_window_that_died_is_in_the_log_of_the_next(app):
    """The student reads nothing of it: what they need is the page, and that comes."""
    lock, *_ = app.where()
    assert lock.take() and not lock.last_ended_badly
    lock._file.close()                           # it was killed
    window = app.up()
    assert [line for line in app.log if "did not come to its own end" in line]
    window.soon(window.end)
    assert window.is_over()
    window.listener.over()
    lock, *_ = app.where()
    assert lock.take() and not lock.last_ended_badly
    lock.over()
