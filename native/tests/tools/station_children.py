# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Stand-ins for the station's children (spec C, C4-08a): real processes on the real pipes, started by the product's
own supervisor, that do what a test tells them and write down what happens to them.

``Stage`` is one folder: ``orders.json`` says how a child behaves (read at its start, so the next one can behave
otherwise), ``journal`` gets one JSON line per thing that happened, in the order of the machine's one clock. A child notes a
thing before it says anything about it, so whoever has the station's answer to that finds the note. What a child is only
TOLD (``bridge_start``, ``bridge_stop``, the arm link's ``hello``) no answer waits for: read it with ``wait_for`` and the
count it has to have. ``ArmLink`` and ``Capture`` have the interface ``Supervisor`` names and the real ones will have (C4-09,
C4-10): ``test_station_children.py`` holds both to one contract.

    python station_children.py <arm-link|robot|capture|sandbox> <engine> <folder> [the child's own arguments]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import threading
import time

READ_WITHIN_S = 30.0

if __name__ == "__main__":
    sys.path.insert(0, sys.argv[2])
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_proc import channel, spawn  # noqa: E402

FOUND = {"follower_code": "ok", "follower_port": "COM7", "follower_state": "ok", "leader_code": "ok",
         "leader_port": "COM9", "leader_state": "ok", "torqued": False, "firmware_version": "1.0.0", "firmware_protocol": 1}
CAMERAS = [{"path": "cam-a", "name": "Turm-Kamera (USB 1)", "arrived": 11, "sure": "alone"},
           {"path": "cam-b", "name": "Kamera (USB 2)", "arrived": 12, "sure": "alone"}]


_NOTING = threading.Lock()


def in_turn(call, within_s: float = READ_WITHIN_S):
    """Windows replaces no file that somebody reads in that moment, and opens none that is being replaced. Test and child
    each wait for the other; elsewhere, and past ``within_s``, the refusal is one."""
    end = time.monotonic() + within_s
    while True:
        try:
            return call()
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= end:
                raise
            time.sleep(0.005)


class Stage:
    """What the children are told, and what they wrote."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def order(self, **orders) -> None:
        """``child={key: value}``: how the next one of that kind behaves; whole kinds are replaced."""
        path = self.folder / "orders.json"
        new = path.with_suffix(".new")
        new.write_text(json.dumps({**self.orders(), **{who.replace("_", "-"): how for who, how in orders.items()}}), "utf-8")
        in_turn(lambda: os.replace(new, path))

    def orders(self) -> dict:
        path = self.folder / "orders.json"
        return json.loads(in_turn(lambda: path.read_text("utf-8"))) if path.exists() else {}

    def note(self, who: str, what: str, **fields) -> None:
        """One file per process: Windows appends in two steps, and two writers of one file write over each other."""
        entry = {"at": time.monotonic(), "who": who, "pid": os.getpid(), "what": what, **fields}
        with _NOTING, open(self.folder / f"journal-{os.getpid()}", "ab") as file:
            file.write(json.dumps(entry).encode() + b"\n")

    def journal(self, who=None, what=None) -> list:
        entries = []
        for path in self.folder.glob("journal-*"):
            *whole, _ = path.read_bytes().split(b"\n")              # what follows the last end is still being written
            entries += map(json.loads, whole)
        return [entry for entry in sorted(entries, key=lambda entry: entry["at"])
                if who in (None, entry["who"]) and what in (None, entry["what"])]

    def wait_for(self, who: str, what: str, count: int = 1, within_s: float = READ_WITHIN_S) -> list:
        end = time.monotonic() + within_s
        while len(entries := self.journal(who, what)) < count:
            assert time.monotonic() < end, f"no {count}. {what!r} of the {who}: {self.journal()}"
            time.sleep(0.01)
        return entries


def _argv(who: str, folder: Path, *own: str) -> list[str]:
    return spawn.python_argv(__file__, who, str(Path(__file__).resolve().parents[2] / "engine"), str(folder), *own)


class ArmLink:
    """The adapter of the fake arm link."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def argv(self, ipc_handle: int) -> list[str]:
        return _argv("arm-link", self._folder, "--ipc-handle", str(ipc_handle))

    def look(self, connection):
        from edubotics_station.supervisor import Verdict

        connection.send_bytes(b"look")
        return Verdict(**json.loads(connection.recv_bytes()))


class Capture:
    """The adapter of the fake capture process."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def argv(self, control: int, pictures: int) -> list[str]:
        return _argv("capture", self._folder, "--control", str(control), "--pictures", str(pictures))


def tier_argv(folder: Path):
    """A stand-in for ``supervisor.tier_argv``."""
    return lambda control, arm_link, asked_for: _argv("robot", folder, "--control", str(control), "--arm-link", str(arm_link),
                                                      *(["--asked-for"] if asked_for else []))


def broker_argv(folder: Path):
    """A stand-in for ``edubotics_proc.sandbox.broker_argv``."""
    return lambda control, runtime: _argv("sandbox", folder, "--control", str(control))


# ── the children ─────────────────────────────────────────────────────────────────────────────────────────────

def _hang() -> None:
    while True:
        time.sleep(60)


def _arm_link(stage: Stage, orders: dict, arguments) -> int:
    """Lives as long as its one client, as spec B's does: 0 after a session, 4 without one, 3 when that was gone before."""
    try:
        connection = channel.Channel.from_handle(arguments.ipc_handle)._connection
    except channel.ChannelError:
        return 3
    served = False
    while True:
        try:
            message = connection.recv_bytes()
        except (EOFError, OSError):
            stage.note("arm-link", "client gone", served=served)
            if orders.get("ignores_the_end"):
                _hang()
            time.sleep(orders.get("lingers_s", 0.0))
            return 0 if served else 4
        served = True
        stage.note("arm-link", "asked", message=message.decode("utf-8", "replace"))
        if message == b"look":
            if orders.get("look_hangs"):
                _hang()
            connection.send_bytes(json.dumps(orders.get("verdict", FOUND)).encode())


def _robot(stage: Stage, orders: dict, arguments) -> int:
    from edubotics_proc import internal_zone

    secret = internal_zone.read_secret(sys.stdin.buffer)
    preamble = sys.stdin.readline().strip()
    control = channel.Channel.from_handle(arguments.control)
    link = channel.Channel.from_handle(arguments.arm_link)._connection
    link.send_bytes(b"hello")
    if orders.get("babbles"):                    # what no event is, before the first one
        for line in (b"{", b"[]", b"\xff", b'{"port": 1}'):
            control._connection.send_bytes(line)
    word = _speaks(stage, control, orders)
    if orders.get("sidecar_first", True):
        control.send("port", name="daten", port=orders.get("daten_port", 40001), code=None)
    if "exit_code" in orders and not orders.get("ready", True):
        return orders["exit_code"]
    if orders.get("ready", True):
        time.sleep(orders.get("ready_after_s", 0.0))
        port = orders.get("ingest_port", 41000 + len(stage.journal("robot", "starts")))      # never the last tier's
        stage.note("robot", "ready", ingest_port=port, preamble=preamble, secret=secret)     # first: what follows from it lies after it
        word(held=True)
        control.send("ready", internal_port=orders.get("internal_port", 40000), ingest_port=port)
    for event in orders.get("says", ()):
        control.send(**event)
    if "exit_after_s" in orders:
        time.sleep(orders["exit_after_s"])
        stage.note("robot", "dies")
        return orders.get("exit_code", 1)
    for line in control.lines():
        event = json.loads(line)
        stage.note("robot", "told", event=event)
        if stage.orders().get("robot", {}).get("hangs"):
            _hang()
        if event["event"] == "leader":
            _answers_for_the_leader(stage, control, word, event)
        if event["event"] == "shutdown":
            word(held=False)
            break
    else:
        stage.note("robot", "station gone")
    if orders.get("ignores_shutdown"):
        _hang()
    try:
        link_gone = link.poll(0)
    except BrokenPipeError:              # Windows says the end of a pipe so (edubotics_proc.channel)
        link_gone = True
    time.sleep(orders.get("finalizes_s", 0.0))
    if orders.get("lays_down"):
        word(at_last={"torqued": False})
    stage.note("robot", "finalized", link_gone=link_gone)
    return 0


def _answers_for_the_leader(stage: Stage, control, word, event: dict) -> None:
    """``leader`` in the robot's orders: ``{ask: {"ok", "message", "arm": what it says of the arm behind that, "after_s"}}``; the
    word on the arm first, as the real one. A press without an order gets no answer. In a thread each, for „Stopp“ comes meanwhile."""
    ordered = stage.orders().get("robot", {}).get("leader", {}).get(event["ask"])
    if ordered is None:
        return

    def answers() -> None:
        time.sleep(ordered.get("after_s", 0.0))
        word(**ordered.get("arm", {}))
        control.send("leader_answer", id=event["id"], ok=ordered["ok"], message=ordered["message"])
    threading.Thread(target=answers, daemon=True, name="leader-answers").start()


def _speaks(stage: Stage, control, orders: dict):
    """``edubotics_station/arm_watch.py``: a word at once when something changes, and one every ``orders["word_s"]`` (half a
    second) although nothing did, until the process ends. ``arm`` in the robot's orders stands over what it says, also when
    it is ordered later: a cable that is pulled. ``orders["mute"]``: it says nothing of its arm. ``hangs``, also ordered later:
    it says and does nothing any more, whatever it is told."""
    now, last, speaking = {"held": False, "torqued": None, "follower_state": "ok"}, {}, threading.Lock()

    def word(at_last=None, **new) -> None:
        with speaking:
            now.update(new)
            last.update(at_last or {})
            ordered = stage.orders().get("robot", {})
            if not ordered.get("hangs"):
                control.send("arm_state", **(now | ordered.get("arm", {}) | last))

    def often() -> None:
        try:
            while True:
                word()
                time.sleep(orders.get("word_s", 0.5))
        except OSError:                          # the station is gone
            return
    if orders.get("mute"):
        return lambda at_last=None, **new: None
    threading.Thread(target=often, daemon=True, name="arm-words").start()
    return word


def _watch_the_peer(stage: Stage, orders: dict, arguments) -> int:
    """A tier that only says when its arm link is gone (acceptance 6)."""
    sys.stdin.readline()
    link = channel.Channel.from_handle(arguments.arm_link)._connection
    link.send_bytes(b"hello")
    stage.note("robot", "watches")
    try:
        link.recv_bytes()
    except (EOFError, OSError):
        stage.note("robot", "peer gone")
    _hang()
    return 0


def _capture(stage: Stage, orders: dict, arguments) -> int:
    from multiprocessing import connection

    control = channel.Channel.from_handle(arguments.control)
    end = connection.PipeConnection if sys.platform == "win32" else connection.Connection
    pictures = end(arguments.pictures, readable=False)
    control.send("state", opens=orders.get("opens", True), ok=orders.get("ok", True), code=orders.get("code", ""), message=orders.get("message", ""), cameras=[])
    for line in control.lines():
        event = json.loads(line)
        stage.note("capture", event["event"], **{key: value for key, value in event.items() if key != "event"})
        if orders.get("silent"):
            continue
        if event["event"] == "scan":
            if "finds" in orders:
                control.send("camera_is", **orders["finds"])
            found = [{"arrived": 11, "sure": "alone", **camera} for camera in orders.get("cameras", CAMERAS)]
            control.send("scan_result", cameras=found, message=orders.get("unlisted", ""))
        elif event["event"] == "probe":
            for _ in range(orders.get("works", 0)):
                control.send("working")
                time.sleep(orders.get("works_s", 0.2))
            control.send("probe_result", reason_de=orders.get("reason_de"), log_de=orders.get("log_de"),
                         stopped=orders.get("stopped", False))
        elif event["event"] == "preview_start" and "previews" in orders:
            for jpeg in orders["previews"]:                       # letters in a picture's place
                pictures.send_bytes(event["number"].to_bytes(4, "big") + jpeg.encode())
                time.sleep(orders.get("every_s", 0.0))
            if orders.get("previews_end", True):
                pictures.send_bytes(event["number"].to_bytes(4, "big"))
        elif event["event"] == "bridge_start":
            for change in orders.get("cameras_change", ()):
                control.send(**change)
        elif event["event"] == "dies":
            return 1
        elif event["event"] == "shutdown":
            if orders.get("ignores_shutdown"):
                _hang()
            return 0
    stage.note("capture", "station gone")
    if orders.get("ignores_shutdown"):
        _hang()
    return 0


def _sandbox(stage: Stage, orders: dict, arguments) -> int:
    """The broker of the students' programs (C6-03): its last word, and another one once the test lays ``later`` there."""
    control = channel.Channel.from_handle(arguments.control)
    control.send(**orders.get("says", {"event": "ready", "message": ""}))
    if "says_later" in orders:
        while not (stage.folder / "later").exists():
            time.sleep(0.01)
        control.send(**orders["says_later"])
    for line in control.lines():
        if json.loads(line)["event"] == "shutdown":
            if orders.get("ignores_shutdown"):
                _hang()
            return 0
    return 0


def main() -> int:
    who, _, folder, *own = sys.argv[1:]
    parser = argparse.ArgumentParser()
    for name in ("--ipc-handle", "--control", "--arm-link", "--pictures"):
        parser.add_argument(name, type=int)
    parser.add_argument("--asked-for", action="store_true")
    arguments = parser.parse_args(own)
    stage = Stage(Path(folder))
    orders = stage.orders().get(who, {})
    stage.note(who, "starts", environment={name: value for name, value in os.environ.items()
                                           if name.startswith(("EDUBOTICS_", "HF_", "HUGGING", "CODE_"))}, argv=sys.argv[1:])
    for line in orders.get("prints", ()):
        print(line, file=sys.stderr, flush=True)
    for number in range(orders.get("prints_out", 0)):
        print(f"{number}: " + "x" * 1000, flush=True)
    if orders.get("hangs"):
        _hang()
    child = {"arm-link": _arm_link, "robot": _watch_the_peer if orders.get("only_watches") else _robot, "capture": _capture,
             "sandbox": _sandbox}
    code = child[who](stage, orders, arguments)
    stage.note(who, "exits", code=code)
    return code


if __name__ == "__main__":
    sys.exit(main())
