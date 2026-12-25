# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How a station ends: a logoff, a host that is gone, a station that is killed (spec C, C4-08a acceptance 2, 9, 10;
Appendix 4 B1.3, B1.4). The whole station is a process of its own here, with stand-in children."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_dll  # noqa: E402
import station_children  # noqa: E402
from station_rig import StationProcess, is_alive, killed_host, order_of  # noqa: E402
from edubotics_proc import identity, log_drain, net  # noqa: E402
from edubotics_station import arm_watch, kit_state, policy, supervisor, texts_de  # noqa: E402

pytestmark = pytest.mark.stack


def test_a_logoff_gives_the_recorder_four_seconds_and_leaves_the_arm_alone(tmp_path, record_property):
    """Acceptance 10: ``session_end {budget_s: 4}``, nothing to the arm link, gone within 6 s. The tier of today knows no
    ``session_end``, so ``shutdown`` follows it at once: that is what makes it finalize."""
    with StationProcess(tmp_path, robot={"finalizes_s": 1.0}) as station:
        station.start_the_environment()
        station.stage.wait_for("arm-link", "asked", 2)                      # the look's „look" and the tier's „hello"
        asked = time.monotonic()
        station.channel.send("shutdown", reason="session_end")
        assert station.ended() == 0
        record_property("gone_s", round(time.monotonic() - asked, 3))
        assert time.monotonic() - asked < 6.0
        assert station.stage.journal("robot", "finalized"), "what fits is finalized"
        assert [entry["message"] for entry in station.stage.journal("arm-link", "asked")] == ["look", "hello"]


def fill_the_pipe(station) -> None:
    """More lines than the pipe to the host and what stands before it hold."""
    for _ in range(2500):                                                # each writes a line into the log
        with socket.create_connection(("127.0.0.1", station.port), timeout=10) as client:
            client.sendall(f"GET /x HTTP/1.1\r\nHost: 127.0.0.1:{station.port}\r\nConnection: close\r\n\r\n".encode())
            client.recv(100)


@pytest.mark.parametrize("reads", [True, False], ids=["the host reads", "the host reads nothing"])
def test_a_recorder_that_takes_longer_does_not_hold_the_logoff(tmp_path, record_property, reads):
    """Nor does a host that hangs in Windows' own logoff: the lines it does not take are in ``station.log``."""
    with StationProcess(tmp_path, reads=reads, robot={"finalizes_s": 60}) as station:
        station.start_the_environment()
        if not reads:
            fill_the_pipe(station)
        asked = time.monotonic()
        station.channel.send("shutdown", reason="session_end")
        assert station.ended() == 0
        record_property("gone_s", round(time.monotonic() - asked, 3))
        assert supervisor.SESSION_END_BUDGET_S <= time.monotonic() - asked < 6.0
        assert not station.stage.journal("robot", "finalized")


def test_the_tier_is_told_how_little_time_there_is_and_that_it_ends(tmp_path):
    """What the tier hears, read from the wire: in a rig, whose stand-in goes on listening after ``session_end``."""
    from station_rig import Rig

    with Rig(tmp_path) as rig:
        rig.up()
        rig.supervisor.leave(session_end=True)
        rig.supervisor.done.result(10)
        assert [entry["event"] for entry in rig.stage.wait_for("robot", "told", 2)] == [
            {"event": "session_end", "budget_s": supervisor.SESSION_END_BUDGET_S}, {"event": "shutdown"}]


def test_a_logoff_in_the_middle_of_a_stop(tmp_path):
    """The window was closed, the recorder still writes, and then the student logs off."""
    with StationProcess(tmp_path, robot={"finalizes_s": 60}) as station:
        station.start_the_environment()
        station.channel.send("shutdown", reason="window_closed")
        station.stage.wait_for("robot", "told")
        time.sleep(0.5)
        asked = time.monotonic()
        station.channel.send("shutdown", reason="session_end")
        assert station.ended() == 0 and time.monotonic() - asked < 6.0


@pytest.fixture
def left_behind():
    """The processes a killed host's station leaves are the test's to end, on every path."""
    pids: list = []
    yield pids
    for pid in pids:
        if is_alive(pid):
            os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)         # Windows: TerminateProcess


@pytest.mark.parametrize("values, orders", [({}, {}), ({"ROBOT_TIER_STOP_BUDGET_S": 60.0, "STATION_PARENT_GONE_BUDGET_S": 2.0},
                                                       {"robot": {"ignores_shutdown": True}})], ids=["orderly", "last resort"])
def test_a_killed_host_leaves_no_station(tmp_path, left_behind, values, orders):
    """Its death takes the ends of the station's stderr along: whoever says something there first and acts afterwards
    never acts, and an arm stays under power with nobody in charge."""
    pid, port = killed_host(tmp_path, values, **orders)
    stage = station_children.Stage(tmp_path / "stage")
    left_behind += [pid, *(entry["pid"] for entry in stage.journal(None, "starts"))]
    # a child that hears nothing is the job's to end, which Windows alone has
    ends = left_behind if os.name == "nt" or not orders else [pid]
    end = time.monotonic() + 15
    while alive := [one for one in ends if is_alive(one)]:
        assert time.monotonic() < end, f"{len(alive)} live on"
        time.sleep(0.02)
    net.listen_exclusive(port=port).close()


@pytest.mark.parametrize("overdue", [False, True])
def test_a_host_that_reads_nothing_holds_no_station(tmp_path, overdue):
    """It hangs, or stands in Windows' logoff handler: the pipe is full, and a process that ends the usual way waits for its
    last line to be taken."""
    values = {"ROBOT_TIER_STOP_BUDGET_S": 60.0, "STATION_PARENT_GONE_BUDGET_S": 2.0} if overdue else {}
    with StationProcess(tmp_path, values, reads=False, robot={"ignores_shutdown": True} if overdue else {}) as station:
        station.start_the_environment()
        fill_the_pipe(station)
        asked = time.monotonic()
        station.channel.close()
        assert station.process.wait(15) == (6 if overdue else 0)
        assert time.monotonic() - asked < 10
        end = time.monotonic() + 2.0                                    # the job ends what is left, at once and beside us
        while (os.name == "nt" or not overdue) and [pid for pid in station.pids() if is_alive(pid)]:
            assert time.monotonic() < end
            time.sleep(0.01)
    if not overdue:
        assert "the robot's environment: leaving -> gone" in (station.root / "logs" / "station.log").read_text("utf-8"), (
            "the log and the page's Protokoll go on although nobody takes the lines")


@pytest.mark.parametrize("fault, code, said", [
    (KeyError("planted"), 1, "KeyError: 'planted'"), (SystemExit(2), 2, ""), (SystemExit("a text"), 1, ""), (None, 5, "")])
def test_how_main_ended_is_the_process_s_code_and_a_crash_leaves_its_traceback(monkeypatch, capsys, fault, code, said):
    """The host (C4-12) decides by the code whether it starts the next one, and a crash nobody can read is not repaired."""
    from edubotics_station import __main__ as station

    ended: list = []

    def main(argv):
        if fault is not None:
            raise fault
        return 5
    monkeypatch.setattr(station, "main", main)
    monkeypatch.setattr(station.log_drain, "end_now", ended.append)
    monkeypatch.setattr(sys, "stderr", sys.stderr)                                          # put back afterwards
    station.entry([])
    assert ended == [code]
    text = capsys.readouterr().err
    assert (said in text and "Traceback" in text) if said else "Traceback" not in text


def test_the_end_of_the_process_runs_nothing_on_its_way(monkeypatch):
    """TerminateProcess; what it does beside a thread that hangs is ``test_kit_acl_two_accounts.py``'s, on Windows."""
    done: list = []
    monkeypatch.setattr(log_drain, "_terminate", lambda process, code: done.append((process, code)))
    monkeypatch.setattr(log_drain.os, "_exit", lambda code: done.append(code))
    log_drain.end_now(6)
    assert done == [(-1, 6), 6]


def test_a_stream_nobody_reads_costs_its_writer_nothing(monkeypatch):
    """What does not fit is gone; what was taken arrives whole and in order once somebody reads. The line in the thread's hands
    is not said yet either: a process that ended there would lose its last one, the German one."""
    monkeypatch.setattr(log_drain, "KEPT", 50)

    class Pipe:
        def __init__(self) -> None:
            self.taken, self.reads, self.offered = [], threading.Event(), threading.Event()

        def write(self, text: str) -> None:
            self.offered.set()
            self.reads.wait()
            self.taken.append(text)

        def flush(self) -> None:
            pass
    pipe = Pipe()
    stream = log_drain.Aside(pipe)
    stream.write("0\n")
    assert pipe.offered.wait(10) and stream.pending() == 1
    writer = threading.Thread(target=lambda: [stream.write(f"{number}\n") for number in range(1, 1000)], daemon=True)
    writer.start()
    writer.join(10)
    assert not writer.is_alive() and stream.pending() == 51
    pipe.reads.set()
    log_drain.drain(stream.pending)
    assert stream.pending() == 0 and pipe.taken == [f"{number}\n" for number in range(len(pipe.taken))]


@pytest.mark.parametrize("reason", ["session_end", "window_closed"])
def test_no_request_of_the_page_holds_the_end(tmp_path, reason):
    """A network check that a school's network swallows, a reset that empties a full disk, a stream nobody closes: the
    process does not wait for them."""
    with StationProcess(tmp_path, {"HANGS": True}) as station:
        reset = b'{"confirm": true, "confirm_again": true, "confirm_text": "ZUR\\u00dcCKSETZEN"}'
        pages = [station.click("GET", "/protokoll"), station.click("GET", "/netzwerk-check"),
                 station.click("POST", "/factory-reset", reset)]
        end = time.monotonic() + 30
        while not {"it checks", "it wipes"} <= set(station.output):
            assert time.monotonic() < end, station.output
            time.sleep(0.02)
        asked = time.monotonic()
        station.channel.send("shutdown", reason=reason)
        assert station.ended() == 0
        assert time.monotonic() - asked < 6.0
        for page in pages:
            page.close()


def test_a_host_that_is_gone_is_an_orderly_end_in_its_order(tmp_path, record_property):
    """Acceptance 9: a recording is finalized although nobody asked for it; and afterwards nothing is left of the app:
    no process, no port, no lock."""
    with StationProcess(tmp_path, robot={"finalizes_s": 3.0}) as station:
        station.start_the_environment()
        lock = station.root / "run" / "station.lock"
        assert json.loads(lock.read_text())["pid"] == station.process.pid
        gone = time.monotonic()
        station.channel.close()
        assert station.ended() == 0
        record_property("gone_s", round(time.monotonic() - gone, 3))
        assert 3.0 <= time.monotonic() - gone < supervisor.STATION_PARENT_GONE_BUDGET_S
        ends = [("robot", "told"), ("robot", "finalized"), ("capture", "bridge_stop"), ("capture", "shutdown")]
        assert order_of(station.stage.journal(), *ends) == ends
        assert not [pid for pid in station.pids() if is_alive(pid)] and not lock.exists()
        net.listen_exclusive(port=station.port).close()


def test_the_page_is_served_until_the_last_child_is_gone(tmp_path):
    """A recording is written to its end, and whoever looks sees that; a page that cannot be loaded looks like a crash."""
    with StationProcess(tmp_path, robot={"finalizes_s": 1.5}) as station:
        station.start_the_environment()
        station.channel.send("shutdown")
        station.stage.wait_for("robot", "told")
        page = station.click("GET", "/status", b"")
        assert json.loads(page.getresponse().read())["environment"] == "stopping"
        page.close()
        assert station.ended() == 0


def test_a_tier_that_never_ends_costs_its_budget_and_no_more(tmp_path, record_property):
    values = {"ROBOT_TIER_STOP_BUDGET_S": 2.0}
    with StationProcess(tmp_path, values, robot={"ignores_shutdown": True}, capture={"ignores_shutdown": True}) as station:
        station.start_the_environment()
        gone = time.monotonic()
        station.channel.close()
        assert station.ended() == 0
        record_property("gone_s", round(time.monotonic() - gone, 3))
        assert not [pid for pid in station.pids() if is_alive(pid)]


@pytest.mark.parametrize("host", ["is gone", "says shutdown and stays"])
def test_a_station_that_cannot_end_ends_itself(tmp_path, host):
    """Its supervisor hangs in a call Windows never answers: the host that comes next finds the port free all the same."""
    values = {"STATION_PARENT_GONE_BUDGET_S": 1.0, "ROBOT_TIER_STOP_BUDGET_S": 60.0}
    with StationProcess(tmp_path, values, robot={"ignores_shutdown": True}) as station:
        station.start_the_environment()
        station.channel.close() if host == "is gone" else station.channel.send("shutdown")
        assert station.ended() == 6
        assert [line for line in station.output if "not gone long after its stop" in line]
        net.listen_exclusive(port=station.port).close()


def test_the_last_resort_is_there_before_the_first_child(tmp_path, monkeypatch):
    """Windows starts a thread under the lock of its loader, which may be what hangs later: both threads run when the first
    child starts, and arming them starts nothing."""
    from edubotics_station import __main__ as station

    monkeypatch.setattr(station._LastResort, "_end", lambda self: self._armed.wait())
    monkeypatch.setattr(station._LastResort, "_speak", lambda self: self._armed.wait())
    resort = station._LastResort()
    monkeypatch.setattr(threading.Thread, "start", lambda self: pytest.fail("a thread of its own, too late"))
    resort.arm()
    monkeypatch.undo()
    with StationProcess(tmp_path, {"THREADS": True}) as running:
        first = next(line for line in running.output if line.startswith("threads:"))
    assert first.split().count("station-last-resort") == 2, first


def test_a_laptop_that_sleeps_in_the_middle_of_a_stop_has_all_its_time(monkeypatch):
    """The lid closes while a recording is written: the last resort counts the seconds the PC was awake, as the
    supervisor does."""
    from edubotics_station import __main__ as station

    wall, awake = [0.0], [0.0]

    def sleep(seconds: float) -> None:
        """The lid is closed from second 5 on for an hour; a wait whose end lies in it ends when it opens."""
        end = wall[0] + seconds
        dark = max(0.0, min(end, 3605.0) - max(wall[0], 5.0))
        awake[0] += seconds - dark
        wall[0] = max(end, 3605.0) if dark else end

    def gone(code: int) -> None:
        raise SystemExit(code)
    monkeypatch.setattr(station, "time", types.SimpleNamespace(sleep=sleep))
    monkeypatch.setattr(supervisor.AwakeClock.__init__, "__defaults__", (lambda: wall[0],))
    monkeypatch.setattr(station.log_drain, "end_now", gone)
    resort = object.__new__(station._LastResort)
    resort._armed, resort._speaking = threading.Event(), threading.Event()
    resort.arm()
    with pytest.raises(SystemExit) as ended:
        resort._end()
    assert ended.value.code == station.EXIT_OVERDUE
    assert abs(awake[0] - supervisor.STATION_PARENT_GONE_BUDGET_S) <= 3.0


def test_a_killed_station_leaves_nothing_running(tmp_path, record_property):
    """Acceptance 9, „Task beenden“, with the children there are: each sees the end of its channel and ends by itself, so
    nothing drives the arm any longer also where there is no job."""
    with StationProcess(tmp_path) as station:
        station.start_the_environment()
        killed = time.monotonic()
        station.process.kill()
        station.process.wait(30)
        while alive := [pid for pid in station.pids() if is_alive(pid)]:
            assert time.monotonic() - killed < 2.0, f"{alive} live on"
            time.sleep(0.01)
        record_property("gone_s", round(time.monotonic() - killed, 3))
        assert (station.root / "run" / "station.lock").exists(), "the next host reads whose it was"


def test_the_job_ends_what_would_never_end_by_itself(tmp_path, record_property):
    """Acceptance 9 on Windows: three children that sleep on when their channel is gone, as in a driver that hangs. Only the
    station's job can end them, within 2 s; where there is none they all live on, which is what makes them a proof."""
    with StationProcess(tmp_path, robot={"ignores_shutdown": True}, capture={"ignores_shutdown": True}) as station:
        station.stage.order(arm_link={"ignores_the_end": True})                            # the look's is gone by now
        station.start_the_environment()
        children = [station.stage.journal(who, "starts")[-1]["pid"] for who in ("arm-link", "robot", "capture")]
        killed = time.monotonic()
        station.process.kill()
        station.process.wait(30)
        while (alive := [pid for pid in children if is_alive(pid)]) and time.monotonic() - killed < 2.0:
            time.sleep(0.01)
        record_property("gone_s", round(time.monotonic() - killed, 3))
        assert alive == ([] if os.name == "nt" else children)


def test_a_refused_data_root_says_why_and_ends_with_the_german_sentence(tmp_path):
    """The host shows the last line; the one before it is for the IT."""
    station = StationProcess(tmp_path, {"REFUSED": ["Bitte die\nIT ansprechen.", "D:\\x: owner S-1-5-18; S-1-1-0 may 0x1f01ff"]})
    try:
        assert station.ended() == 4
        assert station.output == ["edubotics_station: D:\\x: owner S-1-5-18; S-1-1-0 may 0x1f01ff", "Bitte die IT ansprechen."]
        assert not (station.root / "run").exists() and not station.pids()
    finally:
        station.__exit__()


def test_an_account_s_data_lie_where_the_policy_says(tmp_path):
    """The settings, the log and the mark, not only the recordings; the station's own lines are in the log and the version
    is the app's."""
    root = tmp_path / "Daten" / "max"
    root.mkdir(parents=True)
    with StationProcess(tmp_path, {"DATA_ROOT": str(root)}) as station:
        station.start_the_environment()
        page = station.click("GET", "/status", b"")
        status = json.loads(page.getresponse().read())
        page.close()
        assert status["agent_version"] == (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip() != ""
        assert json.loads((root / "settings.json").read_text())["port"] == station.port
        assert (root / "run" / "station.lock").exists()
        lock = station.root / "kit" / "owner.lock"
        assert b'"sid"' in lock.read_bytes()
        station.channel.send("shutdown")
        assert station.ended() == 0
    assert "the robot's environment: down -> looking" in (root / "logs" / "station.log").read_text("utf-8")
    assert b'"sid"' not in lock.read_bytes(), "nobody's robot any more"
    assert sorted(os.listdir(station.root)) == ["kit"] and not (root / "run" / "station.lock").exists()


def test_the_mark_is_there_before_the_port_and_names_this_process(tmp_path, monkeypatch):
    """Acceptance 2: a host that finds a taken port has to find out whose it is."""
    from edubotics_station import __main__ as station

    source = Path(station.__file__).read_text("utf-8")
    assert source.index("mark.write()") < source.index("asyncio.run(_run(")
    mark = identity.OwnMark(tmp_path / "run" / "station.lock")
    mark.write()
    said = json.loads((tmp_path / "run" / "station.lock").read_text())
    assert said == identity.of(os.getpid()) and said["pid"] == os.getpid() and set(said) == {"pid", "created", "image"}
    assert os.path.samefile(said["image"], sys.executable) or sys.platform == "win32"
    (tmp_path / "run" / "station.lock").write_text('{"pid": 1}')
    mark.remove()
    assert (tmp_path / "run" / "station.lock").exists(), "somebody else's since"
    monkeypatch.setattr(identity.os, "replace", lambda *names: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        mark.write()
    assert (tmp_path / "run" / "station.lock").read_text() == '{"pid": 1}', "whole or not at all: a host reads it at any time"
    monkeypatch.undo()
    mark.write()
    mark.remove()
    assert os.listdir(tmp_path / "run") == []


@pytest.mark.parametrize("killed", [True, False])
def test_the_station_after_a_killed_one_warns_of_the_arm_it_left(tmp_path, killed):
    """Its look cannot say whether the arm is under power, and unknown counts as yes (R1-N2)."""
    if killed:                                                           # what one leaves that had the robot and died
        gone = kit_state.KitState(tmp_path / "local" / "EduBoticsStation" / "kit", False, policy.Account("S-1-5-21-9-9", "tot"))
        assert gone.take("environment") is None
        os.close(gone._held)
    with StationProcess(tmp_path, arm_link={"verdict": {**station_children.FOUND, "torqued": None}}) as station:
        page = station.click("GET", "/status", b"")
        warning = json.loads(page.getresponse().read())["arm"]["warning"]
        page.close()
        assert warning == (texts_de.ARM_DE[arm_watch.ALONE] if killed else "")


def test_a_station_and_its_robot_s_lock_know_the_same_of_the_arm(tmp_path):
    """What the supervisor learned of the arm stands in the lock once it let go: one watch for both, as the station is built."""
    def status() -> dict:
        page = station.click("GET", "/status", b"")
        try:
            return json.loads(page.getresponse().read())
        finally:
            page.close()
    with StationProcess(tmp_path, robot={"arm": {"torqued": True}}) as station:
        station.start_the_environment()
        assert status()["arm"]["warning"] == ""
        stop = station.click("POST", "/environment/stop")
        assert stop.getresponse().status == 200
        stop.close()
        end, lock = time.monotonic() + 30, station.root / "kit" / "owner.lock"
        while b'"until"' not in lock.read_bytes():
            assert time.monotonic() < end
            time.sleep(0.02)
        assert status()["arm"]["warning"] == texts_de.ARM_DE[arm_watch.ALONE]


def test_a_mark_that_cannot_be_written_costs_the_mark_alone(tmp_path):
    """A full disk, or something else in the folder's place: a lesson does not need it, only the host after a crash."""
    root = tmp_path / "local" / "EduBoticsStation"
    root.mkdir(parents=True)
    (root / "run").write_text("no folder")
    with StationProcess(tmp_path) as station:
        station.channel.send("shutdown")
        assert station.ended() == 0
    assert [line for line in station.output if "station.lock could not be written" in line]


class OneProcess(fake_dll.FakeDll):
    """Process 4711, by one handle; ``ended``: it has, and the number still names it, as long as anybody has a handle."""

    def __init__(self, access: int = 0x1000) -> None:
        self.closed: list = []
        self.access, self.ended, self.killed = access, False, []

    def do_OpenProcess(self, access, inherit, pid):
        assert (access, inherit) == (self.access, 0)
        return 0x7FFB_0000_4321 if pid == 4711 else None

    def do_WaitForSingleObject(self, process, milliseconds):
        assert process == 0x7FFB_0000_4321 and process not in self.closed
        return 0 if self.ended else 0x102

    def do_TerminateProcess(self, process, code):
        assert process == 0x7FFB_0000_4321 and process not in self.closed
        self.killed.append(code)
        self.ended = True
        return 1

    def do_GetProcessTimes(self, process, *times):
        for number, pointer in enumerate(times):
            ctypes.c_uint64.from_address(pointer).value = (133_000_000_000_000_001, 2, 3, 4)[number]
        return 1

    def do_QueryFullProcessImageNameW(self, process, flags, image, size):
        name = ctypes.create_unicode_buffer(r"C:\EduBotics\python.exe")
        ctypes.memmove(image, name, ctypes.sizeof(name))
        return 1

    def do_CloseHandle(self, process):
        self.closed.append(process)
        return 1


def test_a_process_is_named_by_its_start_and_its_whole_image(monkeypatch):
    """The next host ends the process a mark means: a kernel time or a bare ``python.exe`` would fit another one."""
    dll = OneProcess().install(monkeypatch)
    monkeypatch.setattr(identity.sys, "platform", "win32")
    assert identity.of(4711) == {"pid": 4711, "created": 133_000_000_000_000_001, "image": r"C:\EduBotics\python.exe"}
    assert dll.closed == [0x7FFB_0000_4321]
    with pytest.raises(OSError):
        identity.of(4712)


MARK = {"pid": 4711, "created": 133_000_000_000_000_001, "image": r"C:\EduBotics\python.exe"}


def test_the_next_host_finds_the_process_a_mark_means_and_holds_it(tmp_path, monkeypatch):
    """C4-12: waited for and ended through the handle it was compared by, so never whoever has its number later."""
    dll, path = OneProcess(access=0x101001).install(monkeypatch), tmp_path / "station.lock"
    monkeypatch.setattr(identity.sys, "platform", "win32")
    path.write_text(json.dumps(MARK))
    left = identity.named_in(path)
    assert left.pid == 4711 and dll.closed == [] and not left.ended_within(0.01)
    left.end()
    assert dll.killed == [1] and left.ended_within(0.01)
    left.close()
    assert dll.closed == [0x7FFB_0000_4321]


@pytest.mark.parametrize("said", [
    {**MARK, "created": MARK["created"] + 1}, {**MARK, "image": r"C:\Windows\notepad.exe"}, {**MARK, "pid": 4712}, {**MARK, "pid": "4711"},
    {**MARK, "pid": True}, {**MARK, "pid": -1}, {**MARK, "pid": 2 ** 40}, {**MARK, "more": 1}, {"pid": 4711}, {}, [], None, 4711])
def test_a_mark_that_names_nobody_is_nobody(tmp_path, monkeypatch, said):
    """Somebody else has the number by now, or the file is no mark: nobody is waited for, nobody is ended, no handle stays."""
    dll, path = OneProcess(access=0x101001).install(monkeypatch), tmp_path / "station.lock"
    monkeypatch.setattr(identity.sys, "platform", "win32")
    path.write_text(json.dumps(said))
    assert identity.named_in(path) is None and dll.killed == [] and len(dll.closed) <= 1


@pytest.mark.parametrize("content", [None, b"", b"{", b"\xff\xfe", b"[" * 100_000, b"0" * 5000])
def test_a_file_that_is_no_mark_is_nobody(tmp_path, content):
    path = tmp_path / "station.lock"
    if content is not None:
        path.write_bytes(content)
    assert identity.named_in(path) is None


def test_a_process_that_has_ended_is_nobody(tmp_path, monkeypatch):
    """Windows keeps its number and its name while anybody has a handle on it."""
    dll, path = OneProcess(access=0x101001).install(monkeypatch), tmp_path / "station.lock"
    monkeypatch.setattr(identity.sys, "platform", "win32")
    path.write_text(json.dumps(MARK))
    dll.ended = True
    assert identity.named_in(path) is None and dll.closed == [0x7FFB_0000_4321]


def test_a_real_process_is_found_waited_for_and_ended(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    try:
        path = tmp_path / "station.lock"
        path.write_text(json.dumps(identity.of(child.pid)))
        left = identity.named_in(path)
        assert left.pid == child.pid and not left.ended_within(0.05)
        left.end()
        assert child.wait(30) != 0 and left.ended_within(30)
        left.end()                                                       # it has ended: Windows may say so, and that is all
    except PermissionError:
        assert sys.platform == "win32"
    finally:
        left.close()
        child.kill()
        child.wait(30)
        child.stdin.close()
    assert identity.named_in(path) is None
    path.write_text(json.dumps(identity.of(os.getpid())))
    assert identity.named_in(path) is None, "nobody ends itself"


def test_a_station_never_ends_another_process():
    """Acceptance 2: the only processes it ends are the ones it started, through their own handles."""
    import ast

    package = Path(supervisor.__file__).parent
    killers = {"kill", "terminate", "TerminateProcess", "killpg", "taskkill", "NtTerminateProcess", "named_in", "Named"}
    found = [(path.name, ast.unparse(node)) for path in sorted(package.glob("*.py"))
             for node in ast.walk(ast.parse(path.read_text("utf-8")))
             if isinstance(node, ast.Attribute) and node.attr in killers]
    assert sorted(set(found)) == [("supervisor.py", "child.kill"), ("supervisor.py", "self.kill"),
                                  ("supervisor.py", "self.process.kill")]
