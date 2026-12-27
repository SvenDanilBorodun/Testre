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

sys.path.append(str(product_path.REPO / "native" / "devboard"))

SAMPLED_S = 0.05
HELD_S = 1.0                             # the board's own ``T_LINK``


class Truth(NamedTuple):
    at: float
    powered: bool                        # one servo at least holds, so the arm falls when it lets go
    beaten: bool                         # a heartbeat reached the board within ``HELD_S``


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
        self._client, self._cable = None, threading.Lock()   # whoever is at the other end
        self._server = socket.create_server(("127.0.0.1", 0))
        self._server.settimeout(0.002)
        self._port = self._server.getsockname()[1]
        self.url = f"socket://127.0.0.1:{self._port}"
        self.truths: list = []
        self.beats: list = []                                # when the board heard each heartbeat
        self._threads = [threading.Thread(target=does, daemon=True, name=name)
                         for name, does in (("robot-stand", self._run), ("robot-cable", self._listen))]

    def __enter__(self) -> "Robot":
        for thread in self._threads:
            thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._over.set()
        for thread in self._threads:
            thread.join(10)
        self._server.close()
        self.board.close()

    def _run(self) -> None:
        """The board runs, whoever listens; what it says to nobody is gone."""
        from edubotics_devboard import armlink_child

        while not self._over.is_set():
            if self._next is not None and self._client is None:
                self.board.close()
                self.board, self.arm = self._next, self._next.bus
                self._wire, self._next = armlink_child.WallPort(self.board, timeout=0.0), None
            said = self._wire.read(4096)
            with self._cable, contextlib.suppress(OSError):  # the other end is gone: whoever listens finds out
                if said and self._client is not None:
                    self._client.sendall(said)
            self._look()
            time.sleep(0.001)

    def _listen(self) -> None:
        """What comes lies on the board's wire at once, however far behind the board is: it hears it at its moment. No longer when
        the cable is out or the other end is gone."""
        while not self._over.is_set():
            if not self._plugged.wait(0.002):
                continue
            with contextlib.suppress(TimeoutError):
                client = self._server.accept()[0]
                client.settimeout(0.002)
                self._client = client
                while self._plugged.is_set() and not self._over.is_set():
                    with contextlib.suppress(TimeoutError):
                        try:
                            data = client.recv(4096)
                        except ConnectionError:
                            break
                        if not data:
                            break
                        self._wire.write(data)
                with self._cable:
                    self._client = None
                    client.close()

    def _look(self) -> None:
        clock = self.arm.clock
        began = clock._t0 / 1e9                              # noqa: SLF001 - the board's time on this PC's clock
        heard = [began + at / 1e6 for _, name, _, at in self.board.host_frames if name == "HEARTBEAT"]
        if heard:
            self._beaten_at = heard[-1]
            self.beats += heard
        self.board.host_frames.clear()
        self.board._chunks.clear()                           # noqa: SLF001 - what it sent, kept for the tests of its own
        now = time.monotonic()
        if not self.truths or now - self.truths[-1].at >= SAMPLED_S:
            powered = any(self.arm.torque(servo.id) for servo in self.arm.servos)
            self.truths.append(Truth(now, powered, began + clock.now_us / 1e6 - self._beaten_at < HELD_S))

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


class Leader:
    """``with Leader(hand) as leader``: a leader arm's servos behind a serial port that is a socket. ``hand(when)``: the six joints."""

    def __init__(self, hand) -> None:
        import math

        from edubotics_boardproto import convert
        from edubotics_devboard import feetech_sim, serial_line

        self.hand = hand
        servos = feetech_sim.leader_arm(state="provisioned", clock=feetech_sim.RealClock())
        for joint, servo in enumerate(servos.servos):
            servo.reading = lambda joint=joint: 2048 + self.hand(time.monotonic())[joint] * convert.JOINT_SIGNS[joint] * 2048 / math.pi
        self.servos, self._bus = servos, serial_line.FeetechBus(servos)
        self._server = socket.create_server(("127.0.0.1", 0))
        self._server.settimeout(0.05)
        self.url = f"socket://127.0.0.1:{self._server.getsockname()[1]}"
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="leader-stand")

    def __enter__(self) -> "Leader":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._over.set()
        self._thread.join(10)
        self._server.close()

    def _run(self) -> None:
        while not self._over.is_set():
            with contextlib.suppress(TimeoutError, OSError):
                connection = self._server.accept()[0]
                with connection:
                    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    connection.settimeout(0.001)
                    while not self._over.is_set():
                        with contextlib.suppress(TimeoutError):
                            if not (asked := connection.recv(4096)):
                                break
                            self._bus.write(asked)
                        if said := self._bus.read(4096):
                            connection.sendall(said)


class Station(station_rig.StationProcess):
    """``account``: its number and its name; ``shared``: the folder of the robot's lock, the same for every account; ``leader``: a
    ``Leader``, the kit's;
    ``cameras``: the folder of a ``capture_rig.Stage``, the PC whose cameras its capture process has."""

    def __init__(self, folder: Path, robot: Robot, python: Path, *, account=("S-1-5-21-1", "Anna"), shared: Path,
                 cameras=None, leader=None, **values) -> None:
        folder.mkdir(exist_ok=True)
        super().__init__(folder, {"BOARD": robot.url, "ACCOUNT": [*account, str(shared)],
                                  "CAMERAS": cameras and str(cameras), "LEADER": leader and leader.url, **values}, python=python)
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
