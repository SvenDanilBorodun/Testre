# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link as the app starts it, on serial ports it opens itself, with the simulated arm at the far end (spec B, B13a to
B14; both legs of the native proof).

Everywhere else the arm link is handed an object that looks like a port. Here its own process looks for the arm itself: its
discovery, its opener, pyserial and the system carry every byte, and a cable is pulled in the middle of it. Only the list
of the PC's USB ports is ours. ``serial_line`` says what carries the bytes on each system and what no line can show."""

from __future__ import annotations

import multiprocessing
import os
from pathlib import Path
import re
import sys
import threading
import time

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / part) for part in ("devboard", "armlink", "protocol", "firmware/host")]
sys.path.insert(0, str(NATIVE / "tests" / "tools"))
import product_path  # noqa: E402
from edubotics_armlink import client, transport  # noqa: E402
from edubotics_boardproto import codes, convert  # noqa: E402
from edubotics_devboard import armlink_child, children, feetech_sim, serial_line, softboard  # noqa: E402

POSE = (0.1, 0.95, 1.05, -0.4, 0.1, 0.6)
NAMES = ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]
WITHIN_S = 30.0
HOLDS = 0x3F


ARM_LINK = product_path.CODE.replace("{", "{{").replace("}", "}}") + serial_line.SETUP + """
import time
from types import SimpleNamespace
from edubotics_armlink import __main__, discovery
vid, pid = discovery.ARMLINK_USB_IDS[0]
discovery.list_usb_ports = lambda: [SimpleNamespace(device=port, vid=vid, pid=pid) for port in {ports!r}]
opens, tried = discovery.open_serial, []
def opened(device, *rest):
    tried.append(device)
    if device == {slow!r} and tried.count(device) > 1:      # not at the start, which the test waits for
        time.sleep({slow_s})
    return opens(device, *rest)
discovery.open_serial = opened
__main__.entry()
"""


WRITES_LATE = product_path.CODE + serial_line.SETUP + """
import os, sys, time
from types import SimpleNamespace
from edubotics_armlink import transport
if sys.platform != "win32":                # it stands still between the bytes' leaving and pyserial's look at its clock
    from serial import serialposix
    def writes(*what):
        sent = os.write(*what)
        time.sleep(0.7)
        return sent
    serialposix.os = SimpleNamespace(**{**vars(os), "write": writes})
line = transport.open_serial(sys.argv[1])
line.write(bytes(40))
print("the limit is", line.port.write_timeout)
"""


@pytest.mark.stack
def test_a_write_that_arrived_is_no_failure_where_only_the_clock_says_so():
    class Device:
        timeout, heard = serial_line.IDLE_S, b""

        def write(self, data):
            self.heard += data

        def read(self, _size):
            time.sleep(self.timeout)
            return b""
    line = serial_line.Line(device := Device())
    try:
        child = children.start_code(WRITES_LATE, line.port)
        assert child.wait(WITHIN_S) == 0, child.said
        end = time.monotonic() + WITHIN_S
        while (len(device.heard) < 40 or not child.said) and time.monotonic() < end:
            time.sleep(0.005)
    finally:
        line.close()
    assert device.heard == bytes(40)
    assert child.said == [f"the limit is {0.5 if sys.platform == 'win32' else None}"], "on Windows it is the product's"


READS = product_path.CODE + serial_line.SETUP + """
import sys, time
from edubotics_armlink import transport
line, stands_still_s, heard = transport.open_serial(sys.argv[1]), float(sys.argv[2]), b""
while heard.count(b"\\n") < 300:
    heard += line.read_chunk()[0]
    if stands_still_s and heard.count(b"\\n") > 50:
        time.sleep(stands_still_s)
        stands_still_s = 0.0
print(*[int(said) for said in heard.split(b"\\n")[1:-1]])
"""


class Counts:
    """Says a number of 110 bytes every 10 ms, as a board its STATE. Whatever it could not say in time it says at once."""

    def __init__(self, away_s=0.0):
        self.began, self.said, self.away_s = time.monotonic(), 0, away_s

    def write(self, data):
        pass

    def read(self, size):
        if self.away_s and self.said > 250:
            time.sleep(self.away_s)
            self.away_s = 0.0
        time.sleep(serial_line.IDLE_S)
        first, self.said = self.said, min(int((time.monotonic() - self.began) / 0.01), self.said + size // 110)
        return b"".join(b"%0109d\n" % number for number in range(first, self.said))


@pytest.mark.stack
@pytest.mark.parametrize("who, reader_s, device_s", [("the reader", 0.5, 0.0), ("the device", 0.0, 0.5)])
def test_who_stands_still_for_half_a_second_loses_nothing(who, reader_s, device_s):
    """A pseudo-terminal of macOS holds 1 KB, a tenth of a second of the board; the rest of its STATEs was thrown away, and an ordinary lesson on a
    busy Mac read a follower that was silent. What nobody reads is lost all the same: who opens the port hears nothing of before."""
    line = serial_line.Line(device := Counts(device_s))
    try:
        time.sleep(1.5)                                     # nobody reads
        before = device.said
        child = children.start_code(READS, line.port, reader_s)
        assert child.wait(WITHIN_S) == 0, child.said
        end = time.monotonic() + WITHIN_S
        while not child.said and time.monotonic() < end:
            time.sleep(0.005)
    finally:
        line.close()
    numbers = [int(number) for number in child.said[0].split()]
    assert {later - earlier for earlier, later in zip(numbers, numbers[1:])} == {1}, numbers
    assert numbers[0] >= before


@pytest.mark.stack
def test_a_device_that_was_away_says_so_and_who_waits_for_a_reader_was_not(capfd):
    """On Windows a line that nobody reads waits a second for its reader, and the other way waits for that one: no device was away then."""
    line = serial_line.Line(Counts(1.0))
    try:
        write, line._end.write = line._end.write, lambda data: (time.sleep(3.0), len(data))[1]
        time.sleep(1.0)
        line._end.write = write
        time.sleep(6.0)
    finally:
        line.close()
    away = [float(seconds) for seconds in re.findall(r"serial-line-back: the simulated Counts was away for ([\d.]+) s", capfd.readouterr().err)]
    assert any(seconds >= 1.0 for seconds in away) and not any(seconds >= 2.5 for seconds in away), away


@pytest.mark.stack
def test_who_waits_for_the_servos_holds_no_question_up(monkeypatch):
    """The line's two ways share the bus. The one that listened slept with the lock in its hand and took it again at once, so a question to the
    leader had to be lucky: 4.5 ms until its answer in the middle, 1.7 since."""
    bus = serial_line.FeetechBus(feetech_sim.leader_arm(clock=feetech_sim.RealClock()))
    held = []
    monkeypatch.setattr(time, "sleep", lambda _seconds: held.append(bus._bus.locked()))
    assert bus.read(4096) == b"" and held == [False]


class Station:
    """What the app has of the arm link: its process and the engine's client, whose heartbeats a thread sends."""

    def __init__(self, ports, slow=None, slow_s=0.0):
        """``slow``: one more adapter at the PC, which takes ``slow_s`` to open and is none of ours."""
        ours, theirs = multiprocessing.Pipe()
        code = ARM_LINK.format(ports=ports + [slow] * (slow is not None), slow=slow, slow_s=slow_s)
        self.child = children.start_code(code, "--ipc-handle", theirs.fileno(), ends=[theirs])
        theirs.close()
        self.followers, self.leaders, self.events, self.links = [], [], [], []
        self.client = client.ArmLinkClient.from_connection(
            ours, on_follower=self.followers.append, on_leader=self.leaders.append, on_event=self.events.append,
            on_link_state=lambda *state: self.links.append(state))
        self._beats = True
        threading.Thread(target=self._beat, daemon=True).start()

    def meets(self):
        """The handshake, and what the arm link found."""
        assert self.client.connect(WITHIN_S).ok, self.child.said
        self.until(lambda: self.links, "its first word on the ports")
        return self

    def _beat(self):
        while self._beats:
            self.client.heartbeat()
            time.sleep(0.05)

    def until(self, there, what, within_s=WITHIN_S):
        end = time.monotonic() + within_s
        while not (found := there()):
            assert time.monotonic() < end, (what, self.links[-3:], self.child.poll(), self.child.said[-20:])
            time.sleep(0.005)
        return found

    def energise(self):
        """By a reading: an order names the stops one told of."""
        self.reading()
        return self.client.energise()

    def reading(self):
        """The newest of the arm; the first comes a moment after the handshake."""
        self.until(lambda: self.followers, "a first reading of the arm")
        return self.followers[-1]

    def pose(self):
        return list(self.reading().q_rad)

    def move(self, joint, by, seconds):
        """A program's motion of one joint; its goal."""
        start = [float(q) for q in self.reading().goal_rad]
        goal = [q + (by if j == joint else 0.0) for j, q in enumerate(start)]
        sent = self.client.traj(NAMES, [(0.0, start), (seconds, goal)])
        assert sent.ok, sent
        return goal

    def ends(self):
        """„Umgebung beenden“; the arm link's exit code."""
        assert self.client.shutdown().ok
        return self.child.wait(WITHIN_S)

    def close(self):
        self._beats = False
        self.child.kill()
        self.client.close()


@pytest.fixture
def bench():
    """The simulated follower and leader, each at the far end of a line; ``bench.station()`` starts an arm link."""
    class Bench:
        def __init__(self):
            ticks = [convert.rad_to_tick(q, sign) for q, sign in zip(POSE, convert.JOINT_SIGNS)]
            self.arm = feetech_sim.v1_arm(present=ticks, clock=armlink_child.PacedClock())
            self.board = softboard.SoftBoard(self.arm)
            self.port = armlink_child.WallPort(self.board, timeout=serial_line.IDLE_S)
            self.leader = feetech_sim.leader_arm(state="provisioned", present=ticks, clock=feetech_sim.RealClock())
            self.follower_line = serial_line.Line(self.port)
            self.leader_line = serial_line.Line(serial_line.FeetechBus(self.leader))
            self.stations = []

        def station(self, leader=False, **slow):
            self.stations.append(Station([self.follower_line.port] + [self.leader_line.port] * leader, **slow))
            return self.stations[-1].meets()

        def kernel(self):
            with self.port.lock:
                return self.board.view()

        def twelve_volts(self, on):
            """The arm's own supply. Without it no servo answers, and with it back none has torque."""
            with self.port.lock:
                for servo in self.arm.servos:
                    self.arm.set_silent(servo.id, not on)
                if on:
                    self.arm.brown_out()

        def board_starts(self):
            """The USB plug or the 12 V alone is power enough for it."""
            with self.port.lock:
                self.board.reset()

        def heard(self, name):
            """Every ``name`` the board was told, its fields."""
            with self.port.lock:
                return [frame[2] for frame in self.board.host_frames if frame[1] == name]

        def told(self, name):
            """How often the board was told ``name``; HELLO: how often somebody opened its port and began a session."""
            return len(self.heard(name))

        def lead(self, joint, by):
            """Somebody turns a joint of the leader."""
            servo = self.leader.servos[joint]
            servo.p += by * convert.JOINT_SIGNS[joint] / convert.spec.RAD_PER_TICK

    made = Bench()
    yield made
    for station in made.stations:
        station.close()
    for line in (made.follower_line, made.leader_line):
        line.close()
    serial_line.none_broke([made.follower_line, made.leader_line])
    made.board.close()


@pytest.mark.stack
def test_a_program_moves_the_arm(bench):
    station = bench.station()
    assert station.links[-1] == ("ok", "absent", "ok")
    assert station.client.firmware_info().boot_id == bench.board.boot_ids[-1]
    assert station.energise().ok
    goal = station.move(0, 0.4, 1.0)
    station.until(lambda: abs(station.pose()[0] - goal[0]) < 0.02, "the arm at its goal")
    seen = len(station.followers)
    station.until(lambda: len(station.followers) - seen > 50, "fifty more readings")
    took_us = station.followers[seen + 50].board_us - station.followers[seen].board_us
    assert took_us <= 50 * 20_000, "a hundred readings a second by the board's own clock, whatever this computer does; half of them at least"
    assert station.ends() == 0
    assert bench.kernel()["torque_mask"] == HOLDS, "the arm link's end lets go of nothing"


@pytest.mark.stack
def test_a_simulation_that_falls_behind_is_no_silence(bench):
    """A busy PC runs the simulated board late. What is sent to it meanwhile comes at its moment, or a motion ends for a second without a
    heartbeat that nobody was silent for. A second that somebody was silent for ends it, as ever. Five tries: the arm link gives a board up
    that has not said a word for 1.5 s, and a PC may add what is missing to that."""
    station = bench.station()
    by = 0.8

    def goes_through(meanwhile) -> bool:
        nonlocal by
        if bench.kernel()["latch"]:
            station.until(lambda: station.links[-1][0] == "ok" and station.client.clear_latch({"link_lost"}).ok, "the latch cleared")
        station.until(lambda: station.energise().ok, "the arm under power")
        goal = station.move(0, by, 4.0)
        by = -by
        time.sleep(0.5)
        meanwhile()
        station.until(lambda: abs(station.pose()[0] - goal[0]) < 0.02 or bench.kernel()["latch"], "the end of the motion")
        return not bench.kernel()["latch"]

    def falls_behind():
        with bench.port.lock:
            time.sleep(1.1)

    def is_silent():
        bench.follower_line.held = True
        time.sleep(1.1)
        bench.follower_line.held = False
    assert any(goes_through(falls_behind) for _ in range(5))
    assert not goes_through(is_silent)


@pytest.mark.stack
def test_the_leader_leads(bench):
    station = bench.station(leader=True)
    station.until(lambda: "leader_ok" in [event.code for event in station.events] or station.links[-1][1] == "ok",
                  "the leader, looked for again every two seconds")
    assert station.energise().ok
    ready = station.client.teleop_prepare()
    assert ready.result.ok, ready
    assert station.client.teleop_on().ok
    before = station.pose()[0]
    for _ in range(20):
        bench.lead(0, 0.02)
        time.sleep(0.05)
    station.until(lambda: abs(station.pose()[0] - before - 0.4) < 0.03, "the follower where the leader is")
    stamps = [sample.request_mono_ns for sample in station.leaders]
    between = sorted((b - a) / 1e6 for a, b in zip(stamps, stamps[1:]))
    assert between[len(between) // 2] < 20.0, "one leader reading every 10 ms"
    assert bench.leader.write_log == [], "nobody writes to a leader"
    assert station.client.teleop_off().ok and station.ends() == 0


@pytest.mark.stack
def test_a_leader_that_is_elsewhere_when_the_arm_begins_to_follow(bench):
    """The arm link's process stands still a few milliseconds after the app asked for the teleoperation, and somebody turns the
    leader meanwhile: 39 of 40 starts followed with that step (the third look at this package). Wherever the moment falls, a
    start that is refused has sent nothing far from where the arm stands, and the arm holds."""
    import psutil

    station = bench.station(leader=True)
    station.until(lambda: station.links[-1][:2] == ("ok", "ok"), "both arms")
    assert station.energise().ok
    arm_link, by, answers = psutil.Process(station.child.process.pid), 0.8, []
    for delay_s in (0.001, 0.002, 0.003, 0.004, 0.005, 0.006, 0.008, 0.012) * 2:
        assert station.client.teleop_prepare().result.ok
        stands, asked, told = bench.kernel()["goal"], bench.told("MODE"), bench.told("SETPOINT")

        def meanwhile():
            time.sleep(delay_s)
            arm_link.suspend()
            time.sleep(0.02)
            bench.lead(0, by)
            time.sleep(0.4)
            arm_link.resume()

        somebody = threading.Thread(target=meanwhile)
        somebody.start()
        answer = station.client.teleop_on()
        somebody.join()
        time.sleep(0.1)
        first = bench.heard("SETPOINT")[told:][:1]
        if answer.ok:
            assert max(abs(a - b) for a, b in zip(first[0]["tick"], stands)) * convert.spec.RAD_PER_TICK <= 0.301
            time.sleep(0.6)                              # it follows, and what comes later is executed as it is
            assert station.client.teleop_off().ok
            by = -by
        else:
            # „busy“: the look that was slept over is thrown away, and its patience is over before a new reading is there. The arm link
            # says so itself, and what it means has to be the same: this start is over, and none comes later.
            assert answer.code in ("teleop_not_synced", "busy"), station.events[-3:]
            time.sleep(0.5)                                  # the leader still stands where it was turned to
            sent = [frame["tick"] for frame in bench.heard("SETPOINT")[told:]]
            far = max((abs(a - b) for ticks in sent for a, b in zip(ticks, stands)), default=0) * convert.spec.RAD_PER_TICK
            assert far <= 0.301 and len(sent) <= 1, (answer.code, far, len(sent))
            assert (bench.kernel()["state_name"], bench.kernel()["latch"]) == ("hold", 0), answer.code
            assert max(abs(a - b) for a, b in zip(bench.kernel()["goal"], stands)) * convert.spec.RAD_PER_TICK <= 0.301
            bench.lead(0, -by)
            station.until(lambda: station.links[-1][:2] == ("ok", "ok"), "both arms, if one was missed meanwhile", 5.0)
        answers.append("follows" if answer.ok else "refused before the board was asked" if bench.told("MODE") == asked else "taken back")
    assert answers.count("taken back") >= 3, f"the stand-still did fall between the two judgements: {answers}"
    assert station.client.teleop_prepare().result.ok and station.client.teleop_on().ok, "and it can begin at once"
    assert station.client.teleop_off().ok and station.ends() == 0


@pytest.mark.stack
def test_a_way_to_the_board_that_stands_still_while_the_arm_begins_to_follow(bench):
    """What the arm link sends waits on its way to the board, nobody here sees it, and somebody turns the leader. The setpoints
    queued up, and the board took the newest of them as its first: 13 of 19 starts followed with that step. Whatever the moment:
    the arm never takes a far one before it follows, and a start that gave up leaves nothing behind."""
    station = bench.station(leader=True)
    station.until(lambda: station.links[-1][:2] == ("ok", "ok"), "both arms")
    assert station.energise().ok
    by, answers = 0.8, []
    for delay_s in (0.0, 0.002, 0.004, 0.006, 0.008, 0.010, 0.012, 0.016):
        assert station.client.teleop_prepare().result.ok
        stands, asked, told, had = bench.kernel()["goal"], bench.told("MODE"), bench.told("SETPOINT"), []

        def meanwhile():
            time.sleep(delay_s)
            bench.follower_line.held = True
            time.sleep(0.02)
            had.append(bench.told("SETPOINT") > told)
            bench.lead(0, by)
            time.sleep(0.6)
            bench.follower_line.held = False

        somebody = threading.Thread(target=meanwhile)
        somebody.start()
        answer = station.client.teleop_on()
        somebody.join()
        time.sleep(1.4)                                  # longer than the board waits before it latches
        goal, kernel = bench.kernel()["goal"], bench.kernel()
        if answer.ok:
            assert had == [True], f"„ok“, and the board had no setpoint yet: what queues up now is its first ({delay_s} s)"
            station.client.teleop_off()
            if kernel["latch"]:                          # its setpoints stayed away for a second: the board's watchdog, as for any arm
                assert station.client.clear_latch({"teleop_lost"}).ok
            by = -by
        else:
            assert max(abs(a - b) for a, b in zip(goal, stands)) * convert.spec.RAD_PER_TICK <= 0.301, answer
            assert (kernel["state_name"], kernel["latch"]) == ("hold", 0), (answer, delay_s)
            bench.lead(0, -by)
            station.until(lambda: station.links[-1][0] == "ok", "the session, if it was lost", 5.0)
        answers.append("follows" if answer.ok else "refused" if bench.told("MODE") > asked else "before the board was asked")
    assert answers.count("refused") >= 3, answers
    assert station.client.teleop_prepare().result.ok and station.client.teleop_on().ok
    assert station.client.teleop_off().ok and station.ends() == 0


@pytest.mark.stack
def test_a_cable_pulled_in_a_motion_and_put_back(bench):
    station = bench.station()
    assert station.energise().ok
    goal = station.move(0, 0.8, 4.0)
    time.sleep(1.0)
    bench.follower_line.pull()
    station.until(lambda: station.links[-1] == ("lost", "absent", "no_board"), "the app hears it", 5.0)
    station.until(lambda: bench.kernel()["state_name"] == "hold", "the board stops the arm by itself", 5.0)
    stands = bench.kernel()
    assert (stands["latch"], stands["torque_mask"]) == (softboard.LATCH["link_lost"], HOLDS)
    assert not station.energise().ok and station.child.poll() is None
    bench.follower_line.plug()
    station.until(lambda: station.links[-1][0] == "ok", "found again within two searches", 8.0)
    seen = len(station.followers)
    station.until(lambda: len(station.followers) > seen + 20, "and read")
    assert bench.kernel()["goal"] == stands["goal"], "nothing moved meanwhile"
    assert station.client.clear_latch({"link_lost"}).ok
    station.move(0, goal[0] - station.reading().goal_rad[0], 1.0)
    station.until(lambda: abs(station.pose()[0] - goal[0]) < 0.02, "the rest of the way")
    assert station.ends() == 0


@pytest.mark.stack
@pytest.mark.parametrize("first", ["usb", "12 V"])
def test_both_plugs_out_and_in_again(bench, first):
    """Somebody carries the arm to another table. With the USB plug first the board runs and no servo answers. The arm link
    kept that board's port and forgot the board, so it was in the way of every later search, and the arm was gone until the
    environment was started again (the second look at this package, S2)."""
    station = bench.station()
    assert station.energise().ok and station.client.config_tighten("teleop_timeout_ms", 700).ok
    bench.follower_line.pull()
    bench.twelve_volts(False)
    station.until(lambda: station.links[-1] == ("lost", "absent", "no_board"), "the app hears it", 5.0)
    heard, tightened = len(station.links), bench.told("CONFIG")
    if first == "usb":
        bench.board_starts()
        bench.follower_line.plug()
        station.until(lambda: station.links[-1][0] == "ok", "the board, whatever its servos say", 8.0)
        whole, greeted = len(station.followers), bench.told("HELLO")     # once, or again when the first answer took longer
        time.sleep(6.0)                                 # three searches long
        assert len(station.links) == heard + 1, "one word, and no card that changes again and again"
        assert bench.told("HELLO") == greeted, "nor a port that is opened and closed"
        assert len(station.followers) == whole, "a reading with servos missing is none"
        assert station.client.firmware_info().probe_code == codes.PROBE_ALL_SILENT, "why, for the app to say"
        assert not station.energise().ok
        bench.twelve_volts(True)
    else:
        bench.twelve_volts(True)
        bench.board_starts()
        bench.follower_line.plug()
        whole = len(station.followers)
    station.until(lambda: len(station.followers) > whole + 20, "read again", 8.0)
    assert station.links[heard:] == [("ok", "absent", "ok")]
    assert bench.told("CONFIG") > tightened, "the app's own limit holds for the board that began anew"
    assert bench.kernel()["torque_mask"] == 0, "nobody switched it on"
    assert station.energise().ok and station.ends() == 0


@pytest.mark.stack
def test_a_start_without_the_12_volts_keeps_no_port(bench):
    """The app hears why there is no arm, and the next start finds one."""
    bench.twelve_volts(False)
    bench.board_starts()
    assert bench.station().links[-1] == ("absent", "absent", "board_bus_silent")
    bench.twelve_volts(True)
    bench.board_starts()
    assert bench.station().links[-1][0] == "ok"


@pytest.mark.stack
def test_the_leader_is_looked_after_while_the_board_is_searched_for(bench):
    """Both plugs out, and the search hangs in a port that opens slowly: the app went on showing a leader for as long, and sent
    the student to the wrong cable. And the end of the environment waits for no search."""
    station = bench.station(leader=True, slow="COM99", slow_s=8.0)
    station.until(lambda: station.links[-1][:2] == ("ok", "ok"), "both arms")
    bench.follower_line.pull()
    station.until(lambda: station.links[-1][0] == "lost", "the board is missed at once", 2.0)
    time.sleep(0.5)                                         # the search has begun
    bench.leader_line.pull()
    gone = time.monotonic()
    station.until(lambda: station.links[-1][1] != "ok", "the leader is missed, too", 20.0)
    assert time.monotonic() - gone < 4.4, "a look every two seconds, whoever searches"
    asked = time.monotonic()
    assert station.ends() == 0
    assert time.monotonic() - asked < 3.0, "the end waits for no search"


@pytest.mark.stack
def test_a_stop_waits_for_no_search(bench):
    """No leader, and the scan for one hangs in a port that opens slowly, while a program moves the arm."""
    station = bench.station(slow="COM99", slow_s=8.0)
    time.sleep(2.5)                                         # the second scan is there
    assert station.energise().ok
    station.move(0, 0.8, 4.0)
    time.sleep(0.5)
    asked = time.monotonic()
    assert station.client.stop("hold").ok
    assert time.monotonic() - asked < 0.5
    station.until(lambda: bench.kernel()["state_name"] == "hold", "the arm stands", 0.5)
    assert station.ends() == 0


@pytest.mark.stack
def test_two_cables_that_change_places(bench):
    """Both out, and each back in where the other was. Whoever searches passes over the port the other arm HAS, not the one
    it had when the environment began."""
    station = bench.station(leader=True)
    station.until(lambda: station.links[-1][:2] == ("ok", "ok"), "both arms")
    lines = bench.follower_line, bench.leader_line
    for line in lines:
        line.pull()
    station.until(lambda: "ok" not in station.links[-1][:2], "both gone", 8.0)
    lines[0]._device, lines[1]._device = lines[1]._device, lines[0]._device
    for line in lines:
        line.plug()
    station.until(lambda: station.links[-1][:2] == ("ok", "ok"), "both again", 12.0)
    seen = len(station.followers)
    station.until(lambda: len(station.followers) > seen + 20, "and read", 5.0)
    assert station.energise().ok and station.client.teleop_prepare().result.ok
    assert station.ends() == 0


@pytest.mark.windows
def test_a_wait_for_the_next_opener_that_ended_with_its_thread_is_no_opener():
    """Windows ends what a thread still waits for when the thread ends. At the end of a lesson the line's reader finds the arm link gone, waits
    for the next opener and ends; what the board said in that moment was written to nobody (error 536), and the line had „failed“."""
    from edubotics_devboard.protocol_pipe import FarEnd

    end = FarEnd()

    def serves(said):
        with open(end._path, "r+b", buffering=0) as opener:
            until = time.monotonic() + WITHIN_S
            while not end._somebody_there():
                assert time.monotonic() < until, "the opener was never seen"
            end.write(said)
            assert opener.read(1) == said
    try:
        serves(b"1")
        reader = threading.Thread(target=end.read)
        reader.start()
        reader.join()
        end.write(b"to nobody")
        serves(b"2")
    finally:
        end.close()


@pytest.mark.windows
def test_the_machine_s_own_port():
    """A serial driver of Windows itself: GitHub's runner has a port (a 16550 of its virtual machine, nobody at the other
    end). What the pipe above only claims is asked there: the opener's recipe, a port that is taken, a read that runs out of
    time, a rate the driver refuses. It writes to the port and pulses EN, which restarts an arm's board: so only as the proof's
    user on GitHub's machine, and on no USB port there either."""
    from serial.tools import list_ports

    if "EDUBOTICS_PROOF_USER" not in os.environ:
        pytest.skip("it writes to a serial port: on the proof's own machine alone")
    names = [port.device for port in list_ports.comports() if port.vid is None]
    if not names:
        pytest.skip("this machine has no serial port of its own")
    slow = 115_200                                  # a 16550's; it refuses the board's two million
    for name in names:
        first = transport.open_serial(name, slow)
        with pytest.raises(transport.PortBusy):
            transport.open_serial(name, slow)
        begun = time.monotonic()
        for _ in range(10):
            assert first.read_chunk()[0] == b""
        assert 0.09 <= time.monotonic() - begun < 1.0, "ten waits of READ_TIMEOUT_S, on Windows' tick"
        first.write(b"\0" * 16)
        first.en_pulse()
        first.close()
        with pytest.raises(OSError) as refused:
            transport.open_serial(name, transport.LINK_BAUD)
        assert not isinstance(refused.value, transport.PortBusy), refused.value
        transport.open_serial(name, slow).close()


@pytest.mark.stack
def test_a_port_that_is_open_is_busy(bench):
    """And free again as soon as its opener is gone, however that was."""
    station = bench.station()
    second = bench.station()
    assert second.links[-1] == ("absent", "absent", "port_busy")
    station.child.kill()
    begun = time.monotonic()
    while time.monotonic() - begun < WITHIN_S:
        third = bench.station()
        if third.links[-1][0] == "ok":
            print(f"the port was free again within {time.monotonic() - begun:.1f} s, an arm link's start included")
            return
        time.sleep(0.2)
    pytest.fail(f"{third.links[-1]} {third.child.said}")
