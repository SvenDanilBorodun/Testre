# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The capture process with the cameras of a simulated PC, and the other end of its pictures (spec C, C4-10, C4-10b).

``Ingest`` is a listener as the robot tier's: it proves itself, and keeps every picture. ``CaptureProcess`` is the product's
process on its real pipes, with ``fake_pc`` in the place of Windows; the test moves its cameras by ``do``. ``Adapter`` gives
the same process to the station's supervisor.

    python capture_rig.py <folder> --control <n> --pictures <n>
"""

from __future__ import annotations

import contextlib
import json
import multiprocessing
from pathlib import Path
import struct
import sys
import threading
import time
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_pc  # noqa: E402
from edubotics_capture import cameras as camera_owner  # noqa: E402  (fake_pc put native/capture on the path)
from edubotics_proc import channel, ingest_handshake, net, spawn  # noqa: E402

HEADER = struct.Struct(">BIQ")
WITHIN_S = 30.0
PREAMBLE = "p" * 43


def read_exactly(connection, length: int) -> bytes:
    got = b""
    while len(got) < length and (more := connection.recv(length - len(got))):
        got += more
    return got


def admit(connection, preamble: str) -> None:
    """The ingest's side for one connection that is waited for. ``OSError``: it is not ours."""
    admission = ingest_handshake.Admission(preamble)
    connection.settimeout(ingest_handshake.WITHIN_S)
    while not admission.is_admitted:
        said = connection.recv(admission.wants)
        if not said:
            raise ingest_handshake.NotOurs("gone")
        if answer := admission.hears(said):
            connection.sendall(answer)
    connection.settimeout(None)


def wait_until(what, within_s: float = WITHIN_S, why=lambda: ""):
    end = time.monotonic() + within_s
    while not (found := what()):
        assert time.monotonic() < end, why()
        time.sleep(0.01)
    return found


class Frame(NamedTuple):
    cam_id: int
    capture_ns: int
    jpeg: bytes
    connection: int                              # its number, in the order they were admitted
    at: float


class Ingest:
    """``preamble`` may be a function: a tier's is known once it runs."""

    def __init__(self, preamble=PREAMBLE, port: int = 0) -> None:
        self._preamble = preamble if callable(preamble) else lambda: preamble
        self._listener = net.listen_exclusive(port=port)
        self.port = self._listener.getsockname()[1]
        self.frames: list = []
        self.connections: list = []
        self.refused = 0
        self.takes = threading.Event()           # cleared: the pictures are left in the socket
        self.takes.set()
        self._listener.settimeout(0.1)           # a close wakes no accept on Linux, which would keep the port
        self._closed = threading.Event()
        self._accepts = threading.Thread(target=self._accept, daemon=True)
        self._accepts.start()

    def __enter__(self) -> "Ingest":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self.takes.set()
        self._closed.set()
        self._accepts.join(WITHIN_S)
        self._listener.close()
        self.cut()

    def cut(self) -> None:
        for connection in list(self.connections):
            with contextlib.suppress(OSError):
                connection.shutdown(2)

    def _accept(self) -> None:
        while not self._closed.is_set():
            try:
                connection, _ = self._listener.accept()
            except TimeoutError:
                continue
            connection.settimeout(None)
            threading.Thread(target=self._take, args=(connection,), daemon=True).start()

    def _take(self, connection) -> None:
        try:
            admit(connection, self._preamble())
        except OSError:
            self.refused += 1
            connection.close()
            return
        number = len(self.connections)
        self.connections.append(connection)
        with contextlib.suppress(OSError, struct.error), connection.makefile("rb") as stream, connection:
            while True:
                self.takes.wait()
                cam_id, length, capture_ns = HEADER.unpack(stream.read(HEADER.size))
                payload = stream.read(length)
                if len(payload) < length:
                    return
                if cam_id == 255:
                    connection.sendall(b"\x01")
                self.frames.append(Frame(cam_id, capture_ns, payload, number, time.monotonic()))

    def of(self, cam_id: int) -> list:
        return [frame for frame in list(self.frames) if frame.cam_id == cam_id]

    def wait_for(self, cam_id: int, count: int = 1, within_s: float = WITHIN_S) -> list:
        return wait_until(lambda: self.of(cam_id) if len(self.of(cam_id)) >= count else None, within_s,
                          lambda: f"{len(self.of(cam_id))} of {count} pictures of {cam_id}; {self.refused} refused")


# ── the process ──────────────────────────────────────────────────────────────────────────────────────────────

class Stage:
    """The simulated PC of a process, from outside: ``cameras`` are ``Camera``'s arguments, in their sockets 1, 2, …"""

    def __init__(self, folder: Path, cameras: list, verdict=("", ""), **values) -> None:
        """``values``: constants of the package's modules and of today's, as the process has them. A camera with ``kit``, the port of
        a ``kit_camera.Truth``, looks at that kit."""
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "pc.json").write_text(json.dumps({"cameras": cameras, "verdict": verdict, "values": values}), "utf-8")
        self._orders = self.folder / "orders"
        self._orders.touch()
        self._done = 0

    def do(self, what: str, *given) -> None:
        """``pull name``, ``plug name socket``, ``set name {…}``; it is done when this returns."""
        with open(self._orders, "a", encoding="utf-8") as file:
            file.write(json.dumps([what, *given]) + "\n")
        self._done += 1
        wait_until(lambda: self.seen("done", 0) >= self._done, why=lambda: f"{what} {given} was not done")

    def seen(self, what: str, otherwise=None):
        """What the PC of the living process writes down from now on, not what it wrote a moment ago; a dead one's last word."""
        asked, found = time.monotonic(), {}
        while found.get("at", 0.0) < asked and time.monotonic() - asked < 2.0:
            with contextlib.suppress(OSError, ValueError):
                found = json.loads((self.folder / "seen.json").read_text("utf-8"))
            time.sleep(0.005)
        return found.get(what, otherwise)


class Adapter:
    """As ``capture_adapter.Capture``."""

    def __init__(self, stage: Stage) -> None:
        self.stage = stage

    def argv(self, control: int, pictures: int) -> list:
        return spawn.python_argv(__file__, str(self.stage.folder), "--control", str(control), "--pictures", str(pictures))


class CaptureProcess:
    """The process without a station: the test is its station."""

    def __init__(self, folder: Path, cameras: list, verdict=("", ""), **values) -> None:
        self.stage = Stage(folder, cameras, verdict, **values)
        self.control, theirs = channel.pair()
        self.pictures, sink = multiprocessing.Pipe(duplex=False)
        sink = channel.ChildEnd(sink)
        self.process = spawn.spawn_child(Adapter(self.stage).argv(theirs.number, sink.number), inherit_handles=[theirs.number, sink.number])
        theirs.close(), sink.close()
        self.said: list = []
        self.shown: list = []                    # (preview's number, picture)
        self.log = b""
        for read in (self._events, self._pictures, lambda: self._output(self.process.stdout), lambda: self._output(self.process.stderr)):
            threading.Thread(target=read, daemon=True).start()

    def _events(self) -> None:
        with contextlib.suppress(OSError, TypeError):        # a test closes this end under it: then it has no handle any more
            for line in self.control.lines():
                self.said.append({**json.loads(line), "at": time.monotonic()})

    def _pictures(self) -> None:
        with contextlib.suppress(EOFError, OSError):
            while True:
                message = self.pictures.recv_bytes()
                number = int.from_bytes(message[:4], "big")
                if len(message) == 4:
                    self.said.append({"event": "preview_end", "number": number, "at": time.monotonic()})
                else:
                    self.shown.append((number, message[4:]))

    def _output(self, stream) -> None:
        for line in stream:
            self.log += line

    def __enter__(self) -> "CaptureProcess":
        try:
            self.wait_for("state")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self.process.kill()
        self.process.wait(WITHIN_S)

    def of(self, event: str) -> list:
        return [said for said in list(self.said) if said["event"] == event]

    def wait_for(self, event: str, count: int = 1, within_s: float = WITHIN_S, **fields) -> list:
        """The ``count`` first events of that name whose ``fields`` are so."""
        def found():
            these = [said for said in self.of(event) if all(said.get(name) == value for name, value in fields.items())]
            return these if len(these) >= count else None
        return wait_until(found, within_s, lambda: f"no {count}. {event} {fields}: {self.said[-12:]} {self.log[-3000:].decode()}")

    def wait_for_line(self, sentence: str) -> None:
        wait_until(lambda: sentence.encode() in self.log, why=lambda: f"{sentence!r} is not in: {self.log[-3000:].decode()}")

    def state_of(self, role: str) -> dict:
        states = self.of("state")
        return next((camera for camera in (states[-1]["cameras"] if states else []) if camera["role"] == role), {})

    def wait_for_state(self, role: str, state: str, within_s: float = WITHIN_S) -> dict:
        return wait_until(lambda: self.state_of(role) if self.state_of(role).get("state") == state else None, within_s,
                          lambda: f"{role} is {self.state_of(role)}, not {state}: {self.log[-3000:].decode()}")


def _main() -> None:
    from edubotics_capture import __main__ as program
    from edubotics_capture import opencv

    folder = Path(sys.argv[1])
    given = json.loads((folder / "pc.json").read_text("utf-8"))
    from edubotics_capture import bridge, ops, today, watch

    for name, value in given["values"].items():
        having = [module for module in (bridge, camera_owner, ops, watch, today.camera_bridge, today.scene_split) if hasattr(module, name)]
        assert having, name
        for module in having:
            setattr(module, name, value)
    for how in given["cameras"]:
        if kit := how.pop("kit", None):
            import kit_camera

            how["eye"] = kit_camera.Eye(kit)
    drawer = {how["name"]: fake_pc.Camera(**{**how, "kind": tuple(how.get("kind", fake_pc.TOWER_KIND))}) for how in given["cameras"]}
    pc = fake_pc.PC(*drawer.values())
    done = 0

    def write() -> None:
        new = folder / "seen.new"
        new.write_text(json.dumps({"at": time.monotonic(), "done": done, "opens": pc.opens, "opened_twice": pc.opened_twice,
                                   "open": [camera.name for camera in list(pc.open)]}), "utf-8")
        with contextlib.suppress(PermissionError):           # Windows, while the test reads it
            new.replace(folder / "seen.json")

    def obey() -> None:
        nonlocal done
        while True:
            for line in (folder / "orders").read_text("utf-8").splitlines()[done:]:
                what, name, *more = json.loads(line)
                if what == "set":
                    drawer[name].__dict__.update(more[0])
                    if not drawer[name].hangs:
                        drawer[name].let_go.set()
                else:
                    getattr(pc, what)(drawer[name], *more)
                done += 1
            write()
            time.sleep(0.02)
    threading.Thread(target=obey, daemon=True).start()
    cameras = camera_owner.Cameras(pc.open_source, pc.plugged, pc.why_not, lambda: False)
    program.main(sys.argv[2:], cameras=cameras, verdict=opencv.Verdict(*given["verdict"]))


if __name__ == "__main__":
    _main()
