# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One robot for every process of the app (spec C, C4-09 beside C4-08b): spec B's board with the arm on it, on the wall
clock, at the end of a cable that can be pulled.

``board_rig.Board`` lives and dies with one arm link. A real board does not: it holds the arm when the tier, the arm link or
the whole station is gone, and the next look finds it so. The arm link reaches this one with its own command line,
``--follower <url>`` (a serial port that is a socket, ``transport.open_serial``), so its discovery, its reconnection and its
end are the product's. ``Truth`` is read off the servos and off what arrived at the board, never off what anybody says of
them. Needs a C compiler, on Windows MinGW-w64's (``hostbuild``).

``Station`` is the whole station beside it, with the product's own children, and its page, which reads the sentence about the
arm four times a second as every tab does. ``wrong`` holds the two against each other."""

from __future__ import annotations

import collections
import contextlib
import json
from pathlib import Path
import socket
import sys
import threading
import time
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import family  # noqa: E402
import product_path  # noqa: E402
import station_rig  # noqa: E402

DEVBOARD = str(product_path.REPO / "native" / "devboard")
sys.path.append(DEVBOARD)

SAMPLED_S = 0.05
HELD_S = 1.0                             # the board's own ``T_LINK``
SEEN_S, REMEMBERED_S = 0.02, 120.0       # ``Apart``: how often it says how the arm stands, and how long that is known


class Truth(NamedTuple):
    at: float
    powered: bool                        # one servo at least holds, so the arm falls when it lets go
    beaten: bool                         # a heartbeat reached the board within ``HELD_S``
    latch: int = 0                       # what the board has stopped for (``softboard.LATCH``)


class Robot:
    """``with Robot() as robot``; ``robot.truths``: how it was, twenty times a second."""

    def __init__(self, pose=(0.1, 0.95, 1.05, -0.4, 0.1, 0.6)) -> None:
        from edubotics_boardproto import convert
        from edubotics_devboard import armlink_child, feetech_sim, softboard

        self._ticks = ticks = [convert.rad_to_tick(q, sign) for q, sign in zip(pose, convert.JOINT_SIGNS)]
        self._next = None
        self.arm = feetech_sim.v1_arm(present=ticks, clock=armlink_child.PacedClock())
        self.board = softboard.SoftBoard(self.arm)
        self._wire = armlink_child.WallPort(self.board, timeout=0.0)
        self._beaten_at = 0.0
        self._over, self._plugged = threading.Event(), threading.Event()
        self._plugged.set()
        self._server = socket.create_server(("127.0.0.1", 0))
        self._server.settimeout(0.002)
        self._port = self._server.getsockname()[1]
        self.url = f"socket://127.0.0.1:{self._port}"
        self.truths: list = []
        self.beats: list = []                                # when each heartbeat arrived, to a few milliseconds
        self._thread = threading.Thread(target=self._run, daemon=True, name="robot-stand")

    def __enter__(self) -> "Robot":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._over.set()
        self._thread.join(10)
        self._server.close()
        self.board.close()

    def _run(self) -> None:
        from edubotics_devboard import armlink_child

        client = None
        while not self._over.is_set():
            if self._plugged.is_set() and client is None:
                with contextlib.suppress(TimeoutError):
                    client = self._server.accept()[0]
                    client.settimeout(0.002)
                    self._wire.reset_input_buffer()          # what it said to nobody is gone
            elif client is None:
                time.sleep(0.002)
            if client is not None and not self._carry(client):
                client.close()
                client = None
            if self._next is not None and client is None:
                self.board.close()
                self.board, self.arm = self._next, self._next.bus
                self._wire, self._next = armlink_child.WallPort(self.board, timeout=0.0), None
            self._wire.read(0)                               # the board runs, whoever listens
            self._look()
        if client is not None:
            client.close()

    def _carry(self, client) -> bool:
        """Once both ways; no longer when the cable is out or the other end is gone."""
        try:
            with contextlib.suppress(TimeoutError):
                if not (data := client.recv(4096)):
                    return False
                self._wire.write(data)
            if said := self._wire.read(4096):
                client.sendall(said)
        except OSError:
            return False
        return self._plugged.is_set()

    def _look(self) -> None:
        now = time.monotonic()
        if any(name == "HEARTBEAT" for _, name, _, _ in self.board.host_frames):
            self._beaten_at = now
            self.beats.append(now)
        self.board.host_frames.clear()
        self.board._chunks.clear()                           # noqa: SLF001 - what it sent, kept for the tests of its own
        if not self.truths or now - self.truths[-1].at >= SAMPLED_S:
            powered = any(self.arm.torque(servo.id) for servo in self.arm.servos)
            self.truths.append(Truth(now, powered, now - self._beaten_at < HELD_S, self.board.view()["latch"]))

    def exchange(self, chip: int) -> None:
        """Another arm on the same cable: another board, on servos of its own. The old one is switched off."""
        from edubotics_devboard import armlink_child, feetech_sim, softboard

        self.unplug()
        arm = feetech_sim.v1_arm(present=self._ticks, clock=armlink_child.PacedClock())
        self._next = softboard.SoftBoard(arm, chip=chip)
        end = time.monotonic() + station_rig.WITHIN_S
        while self._next is not None:                        # its own thread carries the one that is there
            assert time.monotonic() < end
            time.sleep(0.005)
        self.plug()

    def unplug(self) -> None:
        self._plugged.clear()

    def plug(self) -> None:
        self._plugged.set()

    @property
    def now(self) -> Truth:
        return self.truths[-1]

    def until(self, within_s: float = station_rig.WITHIN_S, **wanted) -> None:
        end = time.monotonic() + within_s
        while any(getattr(self.now, name) != value for name, value in wanted.items()):
            assert time.monotonic() < end, (self.now, wanted)
            time.sleep(0.02)


class _OnALine(Robot):
    """At the end of a serial line, not of a network's (``serial_line.Line``): the arm link reads and writes it with the port of its own system,
    as an adapter's, and nothing that looks into a PC's network stands between them."""

    def __enter__(self) -> "Robot":
        from edubotics_devboard import serial_line

        self._server.close()
        self._wire.timeout = serial_line.IDLE_S
        self.line = serial_line.Line(self)
        self.url = self.line.port
        return self

    def __exit__(self, *exc) -> None:
        self.line.close()
        self.board.close()

    # ── the device at its far end ──────────────────────────────────────────
    def write(self, data: bytes) -> None:
        self._wire.write(data)

    def read(self, size: int) -> bytes:
        said = self._wire.read(size)
        self._look()
        return said


def arm_link_at(port: str) -> str:
    """``STATION``'s ``ARM_LINK``: the product's own, told where the board of an ``Apart`` is.

    On Linux and macOS its writes have no time limit. pyserial's port there hands the system every byte and looks at its clock afterwards, so
    a process that stood still in between reads „Write timeout“, a port that failed, although all has arrived (tried: a pause of 0.7 s, 40 of
    40 bytes). The port on Windows, the product's, leaves the time to the driver: there the product's limit stays."""
    from edubotics_devboard import serial_line

    no_limit = "" if sys.platform == "win32" else "import edubotics_armlink.transport as port; port.WRITE_TIMEOUT_S = None\n"
    return (f"{product_path.CODE}sys.path.append({DEVBOARD!r})\n{serial_line.SETUP}\n{no_limit}sys.argv += ['--follower', {port!r}, '--leader', 'none']\n"
            "import edubotics_armlink.__main__ as arm_link; arm_link.entry()")


class Apart:
    """``Robot`` in a process of its own, above every program: a real board hears whatever the PC does, and one that is a thread of a busy process
    does not. ``poses``: when, and how the arm stood; ``truths`` and ``beats`` as there."""

    def __init__(self, *pose) -> None:
        import full_pc

        self.process = full_pc.starts(str(Path(__file__).resolve()), json.dumps(pose), place="HIGH", talks=True)
        self.truths, self.beats, self._laid = [], [], threading.Event()
        self.poses: collections.deque = collections.deque(maxlen=int(REMEMBERED_S / SEEN_S))
        self.state = None
        said = json.loads(self.process.stdout.readline())
        self.url, self.chip = said["url"], said["chip"]
        self._hears(self.process.stdout.readline())
        self._thread = threading.Thread(target=lambda: [self._hears(line) for line in self.process.stdout], daemon=True, name="robot-apart")
        self._thread.start()

    def _hears(self, line: str) -> None:
        at, pose, powered, beaten, latch, self.state, beats, laid = json.loads(line)
        self.beats += beats
        self.poses.append((at, pose))
        self.truths.append(Truth(at, powered, beaten, latch))
        if laid:
            self._laid.set()

    @property
    def now(self) -> Truth:
        return self.truths[-1]

    def lay(self, joints: list) -> None:
        """Somebody turns the limp arm there, within a second."""
        self._laid.clear()
        self.process.stdin.write(json.dumps(joints) + "\n")
        self.process.stdin.flush()
        assert self._laid.wait(station_rig.WITHIN_S)

    def close(self) -> None:
        self.process.stdin.close()
        self.process.wait(station_rig.WITHIN_S)
        self._thread.join(station_rig.WITHIN_S)
        self.process.stdout.close()


def _apart(pose: list) -> None:
    """``Apart``'s process: a line on how it stands every ``SEEN_S``, until nobody asks any more."""
    import kit_camera
    from edubotics_boardproto import convert

    over, told, laid = threading.Event(), 0, [0]

    def lays() -> None:
        for line in sys.stdin:
            begins = kit_camera.where_the_arm_stands(robot.arm)
            for step in range(1, 51):
                for servo, sign, a, b in zip(robot.arm.servos, convert.JOINT_SIGNS, begins, json.loads(line)):
                    servo.p = convert.CENTER_TICK + (a + (b - a) * step / 50) * sign / convert.RAD_PER_TICK
                time.sleep(0.02)
            laid[0] = 1
        over.set()
    with _OnALine(*[pose] if pose else []) as robot:
        while not robot.truths:
            time.sleep(0.001)
        print(json.dumps({"url": robot.url, "chip": robot.board.chip}), flush=True)
        threading.Thread(target=lays, daemon=True, name="somebodys-hand").start()
        while not over.wait(SEEN_S):
            assert robot.line.failed is None, robot.line.failed
            count, view, now, done = len(robot.beats), robot.board.view(), robot.now, laid[0]
            print(json.dumps([time.monotonic(), kit_camera.where_the_arm_stands(robot.arm), now.powered, now.beaten, view["latch"],
                              view["state_name"], robot.beats[told:count], done]), flush=True)
            told = count
            laid[0] -= done


class Station(station_rig.StationProcess):
    """``account``: its number and its name; ``shared``: the folder of the robot's lock, the same for every account;
    ``cameras``: the folder of a ``capture_rig.Stage``, the PC whose cameras its capture process has; ``web``: a build of the page."""

    def __init__(self, folder: Path, robot: Robot, python: Path, *, account=("S-1-5-21-1", "Anna"), shared: Path,
                 cameras=None, web=None, **values) -> None:
        folder.mkdir(exist_ok=True)
        super().__init__(folder, {"BOARD": robot.url, "ACCOUNT": [*account, str(shared)],
                                  "CAMERAS": cameras and str(cameras), **values}, python=python, web=web)
        self.warnings: list = []                 # (when it was asked, what the page showed)
        self._closed = threading.Event()
        self._tab = threading.Thread(target=self._watches, daemon=True, name="tab")

    def __enter__(self) -> "Station":
        try:
            self.port = self._event("port")["port"]
            self._event("ready")
            self.status()                        # the cookie, before the second thread asks
            self._tab.start()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self._closed.set()
        if self._tab.is_alive():
            self._tab.join(station_rig.WITHIN_S)
        started = family.started_by(self.process.pid)
        super().__exit__(*exc)
        family.end_these(started)

    def child(self, module: str) -> int:
        """The station's own child that runs ``-m module``. What that one starts bears its command line for a moment as well."""
        (pid,) = [process.pid for process in family.started_by(self.process.pid, itself=True)
                  if f"-m {module} " in family.command_of(process)]
        return pid

    def how_it_ended(self) -> dict:
        """The status' ``last_end``, which is there once the last of the pair is gone."""
        end = time.monotonic() + station_rig.WITHIN_S
        while (said := self.status()["last_end"]) is None:
            assert time.monotonic() < end, self.output[-20:]
            time.sleep(0.05)
        return said

    def killed(self) -> None:
        family.end(self.process.pid)
        self.process.wait(station_rig.WITHIN_S)

    def logged_off(self) -> None:
        """What it had started goes with it, as Windows sees to."""
        started = family.started_by(self.process.pid)
        self.channel.send("shutdown", reason="session_end")
        assert self.process.wait(station_rig.WITHIN_S) == 0, self.output[-20:]
        family.end_these(started)

    def asked(self, method: str, path: str, **body) -> dict:
        page = self.click(method, path, b"" if method == "GET" else json.dumps(body).encode())
        try:
            return json.loads(page.getresponse().read())
        finally:
            page.close()

    def status(self) -> dict:
        return self.asked("GET", "/status")

    def start(self) -> None:
        said = self.asked("POST", "/environment/start")
        assert said.get("ok"), (said, self.output[-40:])

    def stop(self) -> None:
        said = self.asked("POST", "/environment/stop")
        assert said.get("ok"), (said, self.output[-40:])

    def pictures_of(self, topic: str, count: int) -> None:
        """That many pictures of a camera, as an ``<img>`` of the page gets them. None is kept: this process is the board's too."""
        begins, last = b"\xff\xd8\xff", b""
        page = self.click("GET", f"/video/stream?type=ros_compressed&topic={topic}", b"", under="")
        try:
            answer = page.getresponse()
            assert answer.status == 200, (topic, answer.status)
            while count > 0:
                assert (more := answer.read1(1 << 20)), topic
                count -= (last + more).count(begins)
                last = (last + more)[1 - len(begins):]
        finally:
            page.close()

    def call(self, service: str, **args) -> dict:
        """A service of the robot's, over the page's own way."""
        import asyncio

        import aiohttp

        async def asks() -> dict:
            async with aiohttp.ClientSession(headers={"Cookie": self._cookie, "Origin": f"http://127.0.0.1:{self.port}"}) as page:
                async with page.ws_connect(f"ws://127.0.0.1:{self.port}/rosbridge") as socket_:
                    await socket_.send_json({"op": "call_service", "service": service, "args": args, "id": "1"})
                    async for message in socket_:
                        if (said := message.json()).get("id") == "1":
                            return said["values"]
            raise AssertionError(f"{service}: the page's connection ended")
        return asyncio.run(asyncio.wait_for(asks(), station_rig.WITHIN_S))

    def _watches(self) -> None:
        with contextlib.suppress(OSError, ValueError):       # the station is gone, and its page with it
            while not self._closed.wait(0.25):
                at = time.monotonic()
                self.warnings.append((at, self.status()["arm"]["warning"]))

    def says(self, warning: str, within_s: float = station_rig.WITHIN_S) -> float:
        """Waits for that sentence on the page; ``""``: none. How long it took."""
        asked = time.monotonic()
        while not (now := [said for at, said in list(self.warnings) if at >= asked]) or now[-1] != warning:
            assert time.monotonic() - asked < within_s, (now[-1:], self.output[-20:])
            time.sleep(0.02)
        return time.monotonic() - asked


def comes_stiff(robot: Robot, since: float) -> bool:
    """Whether a servo had power at any moment from then on; the page's sentences say nothing of that."""
    return any(truth.powered for truth in robot.truths if truth.at >= since)


def wrong(robot: Robot, station: Station, silent_s: float) -> list:
    """What the page showed that was not so: a sentence beside an arm that somebody held or that lay limp, and none for longer
    than ``silent_s`` beside one that can fall. ``late``: the sentence may outlive its reason by one row and one question. It
    is there at once when a tier is gone, and ``beaten`` knows of that ``HELD_S`` later: so what comes after it counts as well."""
    late, found = 2.5, []
    for at, said in station.warnings:
        def always(of, since: float, until: float) -> bool:
            seen = [truth for truth in robot.truths if since <= truth.at <= until]
            moments = [since, *(truth.at for truth in seen), until]
            blind_s = max(after - before for before, after in zip(moments, moments[1:]))      # a busy PC: nobody knows
            return blind_s < 0.5 and all(map(of, seen))
        if said and always(lambda truth: truth.beaten or not truth.powered, at - late, at + 1.5 * HELD_S):
            found.append((round(at, 1), "nothing can fall", said))
        if not said and always(lambda truth: truth.powered and not truth.beaten, at - silent_s - late, at):
            found.append((round(at, 1), "nobody says that it can fall"))
    return found


if __name__ == "__main__":
    _apart(*json.loads(sys.argv[1]) or [None])
