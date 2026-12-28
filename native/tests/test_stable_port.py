# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station's port and its start (spec C, C4-07 acceptance 6, 8, 12; Appendix 4 B2).

The page's browser storage lives under its origin, so an account's port must be the same at every start: derived from
its SID, stored, and never left silently. The rules run on real sockets, a foreign one holding the port; the process
tests start the station as the host will, ``python -X utf8 -I -m edubotics_station --control <n> --web <dir>``, with
the one-time key on its stdin, and read its control events.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import logging
import os
from pathlib import Path
import random
import re
import secrets
import socket
import struct
import sys
import threading
import time
import types

import pytest

from test_front_local_zone import ANSWER_S, Answer, exchange, write_web
from test_robot_tier_boot import product_python  # noqa: F401  (a fixture)
from edubotics_proc import channel, net, spawn
from edubotics_station import ports, settings
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import own_computer  # noqa: E402
from station_rig import NoChildren  # noqa: E402

SID = "S-1-5-21-1004336348-1177238915-682003330-1001"
START_S = 60.0           # ``ready`` came 0.4 s after the start on a workstation
EXIT_S = 10.0            # the station ended 0.05 s after its stop on a workstation


@contextlib.contextmanager
def held(*taken):
    """``taken`` ports of 127.0.0.1 held by a foreign listener."""
    sockets = [net.listen_exclusive(port=port) for port in taken]
    try:
        yield
    finally:
        for sock in sockets:
            sock.close()


@pytest.fixture
def impatient(monkeypatch):
    """The waits for a port that is being released and for a file that is held, cut short where they stay so."""
    monkeypatch.setattr(ports, "PORT_RELEASE_S", 0.1)
    monkeypatch.setattr(settings, "PATIENCE_S", 0.2)


@pytest.fixture
def quiet_ports(monkeypatch):
    """A range of ports nothing on this machine holds, another one for each test run that shares the machine."""
    span = 8
    for base in random.sample(range(20011, 28000, span), 200):
        try:
            with held(*range(base, base + span)):
                pass
        except OSError:
            continue
        monkeypatch.setattr(ports, "PORT_BASE", base)
        monkeypatch.setattr(ports, "PORT_SPAN", span)
        return range(base, base + span)
    pytest.fail("no run of free ports")


def _bound(listener) -> int:
    try:
        host, port = listener.getsockname()
        assert host == "127.0.0.1"
        return port
    finally:
        listener.close()


# ── the rules ────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.depsfree
def test_the_range_keeps_clear_of_what_a_school_pc_uses():
    """Below the dynamic range of Windows (49152) and of Linux (32768), away from every port the Windows product or
    WinRM holds, and the one machine-wide LAN port outside it, so no account's port is ever that one."""
    chosen = range(ports.PORT_BASE, ports.PORT_BASE + ports.PORT_SPAN)
    assert 1024 <= chosen[0] and chosen[-1] < 32768
    assert 1024 <= ports.LAN_PORT < 32768 and ports.LAN_PORT not in chosen
    for used in (80, 5557, 8080, 8095, 8444, 8769, 9090, 47001):
        assert used not in chosen and used != ports.LAN_PORT


@pytest.mark.depsfree
def test_an_account_has_one_port_and_accounts_spread():
    assert ports.stable_port(SID) == ports.stable_port(SID)
    # Appendix 4 B2: PORT_BASE + (sha256(SID)[:2] mod PORT_SPAN); a changed derivation would move every origin.
    import hashlib
    first_two = int.from_bytes(hashlib.sha256(SID.encode()).digest()[:2], "big")
    assert ports.stable_port(SID) == ports.PORT_BASE + first_two % ports.PORT_SPAN
    spread = {ports.stable_port(f"{SID[:-4]}{rid}") for rid in range(1000, 1200)}
    assert len(spread) > 150
    assert spread <= set(range(ports.PORT_BASE, ports.PORT_BASE + ports.PORT_SPAN))


@pytest.mark.depsfree
def test_the_first_start_skips_a_taken_port_upwards_and_stores_the_result(tmp_path, quiet_ports):
    path = tmp_path / "EduBoticsStation" / "settings.json"
    derived = ports.stable_port(SID)
    after = [quiet_ports[(derived - quiet_ports[0] + step) % len(quiet_ports)] for step in range(3)]
    with held(*after[:2]):
        assert _bound(ports.open_listener(SID, path)) == after[2]
    assert json.loads(path.read_text(encoding="utf-8"))["port"] == after[2]
    assert _bound(ports.open_listener(SID, path)) == after[2], "the derived port is free again"


@pytest.mark.depsfree
def test_the_search_stays_inside_the_range(tmp_path, quiet_ports, monkeypatch):
    """Upwards from the last port it goes on at the first one; with every port taken nothing is stored."""
    monkeypatch.setattr(ports, "stable_port", lambda account: quiet_ports[-1])
    with held(quiet_ports[-1]):
        assert _bound(ports.open_listener(SID, tmp_path / "a.json")) == quiet_ports[0]
    with held(*quiet_ports), pytest.raises(ports.PortTaken) as taken:
        ports.open_listener(SID, tmp_path / "b.json")
    assert taken.value.port == quiet_ports[-1] and not (tmp_path / "b.json").exists()


@pytest.mark.depsfree
def test_a_stored_port_is_never_left_silently(tmp_path, quiet_ports, impatient):
    """A foreign socket holds it: refused, nothing stored, nothing bound; only the asked-for new port moves on."""
    path = tmp_path / "settings.json"
    stored = _bound(ports.open_listener(SID, path))
    before = path.read_bytes()
    with held(stored):
        for _ in range(2):
            with pytest.raises(ports.PortTaken) as taken:
                ports.open_listener(SID, path)
            assert taken.value.port == stored and path.read_bytes() == before
        moved = _bound(ports.open_listener(SID, path, new_port=True))
    after = [quiet_ports[(stored - quiet_ports[0] + step) % len(quiet_ports)] for step in (1, 2)]
    assert moved == after[0] and _bound(ports.open_listener(SID, path)) == moved
    assert _bound(ports.open_listener(SID, path, new_port=True)) == after[1], "asked for, also from a free one"


@pytest.mark.depsfree
def test_a_port_that_is_being_released_is_waited_for(tmp_path, quiet_ports, monkeypatch):
    """A station that was killed leaves its connections closing, and Windows refuses an exclusive listener until they
    are (Microsoft, "Using SO_REUSEADDR and SO_EXCLUSIVEADDRUSE"): its successor waits, it does not say „belegt“."""
    path = tmp_path / "settings.json"
    stored = _bound(ports.open_listener(SID, path))
    old = net.listen_exclusive(port=stored)
    monkeypatch.setattr(ports, "PORT_RELEASE_S", ANSWER_S)
    threading.Timer(0.5, old.close).start()
    started = time.monotonic()
    assert _bound(ports.open_listener(SID, path)) == stored
    assert 0.4 < time.monotonic() - started < ANSWER_S


@pytest.mark.depsfree
def test_the_other_settings_stay(tmp_path, quiet_ports):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"schema": 1, "arm_trim": {"x": 1.5}, "legacy_notice_ack": "Ü"}), "utf-8")
    port = _bound(ports.open_listener(SID, path))
    assert json.loads(path.read_text("utf-8")) == {"schema": 1, "arm_trim": {"x": 1.5}, "legacy_notice_ack": "Ü",
                                                   "port": port}
    assert sorted(path.name for path in tmp_path.iterdir()) == ["settings.json", "settings.json.lock"]


@pytest.mark.depsfree
@pytest.mark.parametrize("text", ["", "{", "[]", "null", '{"port": "29200"}', '{"port": true}', '{"port": 80}',
                                  '{"port": 49152}', '{"port": 29200.0}', '{"port": null}', "\udcff"])
def test_settings_that_name_no_port_are_a_first_start(tmp_path, quiet_ports, text):
    """The derived port, which is what a damaged file held unless it was taken then; never a port outside
    [1024, 49152)."""
    path = tmp_path / "settings.json"
    path.write_bytes(text.encode("utf-8", "surrogateescape"))
    assert _bound(ports.open_listener(SID, path)) == ports.stable_port(SID)
    assert json.loads(path.read_bytes())["port"] == ports.stable_port(SID)


@pytest.mark.depsfree
def test_a_port_stored_by_another_range_is_kept(tmp_path, quiet_ports):
    """A later release may choose another range: the account's origin, and what the page stored under it, stays."""
    path = tmp_path / "settings.json"
    other = _bound(net.listen_exclusive(port=quiet_ports[-1] + 1))
    path.write_text(json.dumps({"port": other}), "utf-8")
    assert _bound(ports.open_listener(SID, path)) == other
    with held(other):
        assert _bound(ports.open_listener(SID, path, new_port=True)) in quiet_ports


@pytest.mark.depsfree
def test_settings_that_cannot_be_written_do_not_stop_the_start(tmp_path, quiet_ports, impatient, monkeypatch):
    def refused(*args):
        raise PermissionError("held by a scanner")
    monkeypatch.setattr(settings.os, "replace", refused)
    assert _bound(ports.open_listener(SID, tmp_path / "settings.json")) == ports.stable_port(SID)
    assert [path.name for path in tmp_path.iterdir()] == ["settings.json.lock"]


@pytest.mark.depsfree
def test_the_account_is_its_sid():
    account = ports.user_sid()
    assert account == ports.user_sid()
    if sys.platform == "win32":
        assert account.startswith("S-1-5-21-") or account.startswith("S-1-12-1-"), account
    else:
        assert account == str(os.getuid())


@pytest.mark.depsfree
def test_the_account_that_listens_on_a_port(record_property):
    """Our own listener is this account's (on Windows by its process's token), and a port nobody listens on has none."""
    listener = net.listen_exclusive()
    port = listener.getsockname()[1]
    started = time.perf_counter()
    assert ports.listener_account(port) == ports.user_sid()
    record_property("lookup_ms", round((time.perf_counter() - started) * 1000, 3))
    listener.close()
    if sys.platform == "win32":
        assert ports.listener_account(port) is None


@pytest.mark.depsfree
def test_the_listener_is_read_from_windows_table():
    """``MIB_TCPTABLE_OWNER_PID`` as ``GetExtendedTcpTable`` fills it, on every platform: the row of exactly
    127.0.0.1 and the port, never a wildcard listener's beside it, which gets none of our connections (spike S12)."""
    def row(address: str, port: int, pid: int) -> bytes:
        return (struct.pack("<I", 2) + socket.inet_aton(address) + struct.pack(">HH", port, 0xBEEF) + bytes(8)
                + struct.pack("<I", pid))
    rows = [row("0.0.0.0", 29200, 11), row("127.0.0.1", 29201, 12), row("127.0.0.1", 29200, 4_000_000_001),
            row("192.168.1.2", 29200, 14)]
    table = struct.pack("<I", len(rows)) + b"".join(rows)
    assert ports._listening_pid(table + bytes(64), 29200) == 4_000_000_001
    assert ports._listening_pid(table, 29201) == 12
    assert ports._listening_pid(table, 0xD071) is None                     # 29137 with its bytes swapped
    assert ports._listening_pid(struct.pack("<I", 1) + rows[0], 29200) is None
    assert ports._listening_pid(struct.pack("<I", 0), 29200) is None


# ── the process ──────────────────────────────────────────────────────────────────────────────────────────────

class Station:
    """A started station: the host's end of its channel and its output."""

    def __init__(self, python: Path, root: Path, *, key="fresh", web=None, env=(), control=None) -> None:
        self.key = secrets.token_urlsafe(32) if key == "fresh" else key
        web = write_web(root) if web is None else web
        self.channel, end = channel.pair()
        argv = spawn.python_argv("-m", "edubotics_station", "--control", str(end.number if control is None else
                                                                             control), "--web", str(web))
        argv[0] = str(python)
        environment = {**os.environ, "LOCALAPPDATA": str(root / "local")}
        for name, value in dict(env).items():
            environment.pop(name, None) if value is None else environment.__setitem__(name, value)
        self.settings = root / "local" / "EduBoticsStation" / "settings.json"
        self.started = time.monotonic()
        self.process = spawn.spawn_child(argv, inherit_handles=[end.number], env=environment,
                                         stdin_lines=() if self.key is None else (self.key,))
        end.close()
        self.output: list[str] = []
        self._pumps = [threading.Thread(target=self._pump, args=(stream,), daemon=True)
                       for stream in (self.process.stdout, self.process.stderr)]
        for pump in self._pumps:
            pump.start()

    def _pump(self, stream) -> None:
        for raw in iter(stream.readline, b""):
            if own_computer.STATION_SAYS not in (line := raw.decode("utf-8", "replace").rstrip("\r\n")):
                self.output.append(line)

    def event(self) -> dict:
        event = self.channel.receive(START_S)
        assert event is not None, self.output
        return event

    def ended(self) -> int:
        """The exit code of a station that ends by itself, its output complete."""
        code = self.process.wait(START_S)
        for pump in self._pumps:
            pump.join(EXIT_S)
        return code

    def __enter__(self) -> "Station":
        return self

    def __exit__(self, *exc) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(EXIT_S)
        for pump in self._pumps:
            pump.join(EXIT_S)
        for closing in (self.process.stdout, self.process.stderr, self.channel):
            closing.close()


@pytest.mark.stack
def test_the_station_reports_the_port_it_is_bound_to_first(product_python, tmp_path, record_property):  # noqa: F811
    """Acceptance 8: ``port`` first, then ``ready``; the port answers, is the stored one and nobody else can bind it,
    with ``SO_REUSEADDR`` or without (the exclusive listener; on Windows only that option refuses the second). The key
    the host handed over opens the session; ``shutdown`` ends the station with exit 0."""
    with Station(product_python, tmp_path) as station:
        first, second = station.event(), station.event()
        record_property("ready_s", round(time.monotonic() - station.started, 3))
        assert first == {"event": "port", "port": first["port"]} and second == {"event": "ready"}
        port = first["port"]
        assert json.loads(station.settings.read_text("utf-8"))["port"] == port
        for reuse in (0, 1):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other, pytest.raises(OSError):
                other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, reuse)
                other.bind(("127.0.0.1", port))
        opened = Answer(exchange(port, f"GET /__session?k={station.key}&next=%2F HTTP/1.1\r\nHost: 127.0.0.1:{port}"
                                       "\r\nConnection: close\r\n\r\n".encode()))
        assert opened.status == 303
        stopping = time.monotonic()
        station.channel.send("shutdown", reason="window_closed")
        assert station.ended() == 0
        record_property("stop_s", round(time.monotonic() - stopping, 3))
        assert time.monotonic() - stopping < EXIT_S
        assert not [line for line in station.output if station.key in line]


def without_the_supervisor(output: list) -> list:
    """The lines but the ones about the robot's environment, the look at the arms and the capture process, which runs with the app
    (C4-08a, C4-09, C4-10): this station's end may cut them short."""
    return [line for line in output if not re.match(
        r"\[INFO\] \[edubotics_station\]: (the robot's environment: |the arms: |the arm link runs as process |the capture process )"
        r"|\[WARN\] \[edubotics_station\]: edubotics_armlink\.client: "
        r"|\[ERROR\] \[edubotics_station\]: the arm link that looks for the arms is killed$", line)]


@pytest.mark.stack
def test_the_hosts_end_is_the_stations_end_also_with_clients(product_python, tmp_path):  # noqa: F811
    """The end of the channel is a stop; neither a kept-alive connection nor a head that never ends delays it."""
    with Station(product_python, tmp_path) as station:
        port = station.event()["port"]
        station.event()
        with socket.create_connection(("127.0.0.1", port), timeout=ANSWER_S) as idle, \
                socket.create_connection(("127.0.0.1", port), timeout=ANSWER_S) as kept:
            idle.sendall(b"GET / HTTP/1.1\r\n")
            kept.sendall(f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            assert kept.recv(1024).startswith(b"HTTP/1.1 401")
            stopping = time.monotonic()
            station.channel.close()
            assert station.ended() == 0
            assert time.monotonic() - stopping < EXIT_S
            assert not [line for line in without_the_supervisor(station.output) if "without the window's session" not in line]


@pytest.mark.stack
def test_a_message_that_is_no_event_changes_nothing(product_python, tmp_path):  # noqa: F811
    """As in the robot tier (``ControlChannel``): it is skipped, and the log says so without quoting it. A station that
    ended there would take the running robot with it. An event of a later release is skipped as well, and only its name is
    logged: it may carry a key, as ``new_session`` does."""
    key = secrets.token_urlsafe(32)
    with Station(product_python, tmp_path) as station:
        port = station.event()["port"]
        station.event()
        for message in (b"{", b"\xff", b"[]", b"1", b'"shutdown"', b"null", b"{}", b'{"event": null}',
                        b'{"event": ["shutdown"]}', json.dumps({"new_port": True, "key": key}).encode()):
            station.channel._connection.send_bytes(message)
        station.channel.send("of_a_later_release", key=key)
        station.channel.send("rebind")                                       # it serves: also nothing
        with pytest.raises(OSError):
            net.listen_exclusive(port=port).close()
        assert station.channel.receive(0.5) is None and station.process.poll() is None
        station.channel.send("shutdown", reason="window_closed")
        assert station.ended() == 0
        assert len(without_the_supervisor(station.output)) == 12, station.output
        assert not [line for line in station.output if key in line]
        assert sum("no event" in line for line in station.output) == 10
        assert sum("'of_a_later_release'" in line for line in station.output) == 1


@pytest.mark.stack
def test_the_host_asks_for_a_new_session_over_the_channel(product_python, tmp_path):  # noqa: F811
    """C4-12, a dead browser process: ``new_session {key}`` is answered by ``session_ready`` once that key, and only that one,
    opens a session. The port and the process stay; a key of another shape changes nothing and is answered by nothing; no key
    is in a log line."""
    def exchanged(key: str) -> Answer:
        return Answer(exchange(port, f"GET /__session?k={key}&next=%2F HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                                     "Connection: close\r\n\r\n".encode()))
    new, wrong = secrets.token_urlsafe(32), "wrong-" + secrets.token_urlsafe(8)
    with Station(product_python, tmp_path) as station:
        port = station.event()["port"]
        station.event()
        assert exchanged(station.key).status == 303
        for key in (wrong, None, 5):
            station.channel.send("new_session", key=key)
        assert station.channel.receive(0.5) is None
        station.channel.send("new_session", key=new)
        assert station.event() == {"event": "session_ready"}
        assert [exchanged(station.key).status, exchanged(new).status, exchanged(new).status] == [403, 303, 403]
        assert station.process.poll() is None
        station.channel.send("shutdown", reason="window_closed")
        assert station.ended() == 0
        assert not [line for line in station.output if new in line or wrong in line or station.key in line]


@pytest.mark.stack
def test_a_new_session_before_there_is_a_page_changes_nothing(product_python, tmp_path):  # noqa: F811
    """While the port is the user's question nothing is served: the key of the start still opens the first session."""
    foreign = next(_free_listeners())
    path = tmp_path / "local" / "EduBoticsStation" / "settings.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"port": foreign.getsockname()[1]}), "utf-8")
    with foreign, Station(product_python, tmp_path) as station:
        assert station.event()["event"] == "bind_failed"
        station.channel.send("new_session", key="n" * 43)
        station.channel.send("rebind", new_port=True)
        assert [station.event()["event"], station.event()["event"]] == ["port", "ready"]


@pytest.mark.stack
def test_the_hosts_shutdown_stops_the_front(tmp_path, monkeypatch):
    """The process could simply end: then a page would hear of it as a broken line, and what the front holds would end
    in the middle of its work. ``shutdown`` waits for ``Front.stop``."""
    from edubotics_station import __main__ as station
    from edubotics_station import front

    stopped = []

    async def stop(self):
        await asyncio.sleep(0.2)
        stopped.append(True)
        await real(self)
    real = front.Front.stop
    monkeypatch.setattr(front.Front, "stop", stop)
    host, end = channel.pair()
    host.send("shutdown", reason="window_closed")
    running = front.Front(write_web(tmp_path), "k" * 43)
    asyncio.run(asyncio.wait_for(station._run(channel.Channel(end._connection), running, SID,
                                              tmp_path / "settings.json", NoChildren(), NoChildren()), ANSWER_S))
    assert stopped == [True] and [host.receive(1.0)["event"], host.receive(1.0)["event"]] == ["port", "ready"]
    host.close()


@pytest.mark.windows
def test_a_killed_station_leaves_its_port_to_the_next(product_python, tmp_path, record_property):  # noqa: F811
    """The host starts a station again when it died (C4-12), here while a connection of the window is still open and
    nobody has read its end. Windows may refuse the port for such a connection (``ports.PORT_RELEASE_S``); measured as
    ``held_open``. Either way the station never moves to another port by itself, and once the window has let go, the next
    try has the account's port: no question to the user. Windows only: Linux keeps such a port for a minute."""
    with Station(product_python, tmp_path) as station:
        port = station.event()["port"]
        station.event()
        with socket.create_connection(("127.0.0.1", port), timeout=ANSWER_S) as window:
            window.sendall(f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            assert window.recv(1024)
            station.process.kill()
            station.process.wait(EXIT_S)
            with Station(product_python, tmp_path, web=tmp_path / "web") as following:
                first = following.event()
                record_property("held_open", first["event"])
                record_property("answered_s", round(time.monotonic() - following.started, 3))
                if first["event"] == "bind_failed":
                    window.close()
                    following.channel.send("rebind", new_port=False)
                    first = following.event()
                    record_property("back_s", round(time.monotonic() - following.started, 3))
                assert first == {"event": "port", "port": port} and following.event() == {"event": "ready"}


@pytest.mark.stack
def test_a_taken_stored_port_is_the_hosts_question(product_python, tmp_path):  # noqa: F811
    """Acceptance 6: ``bind_failed {port}``, nothing bound, stored or served; a ``rebind`` without a new port tries the
    same one again; ``rebind {new_port: true}`` takes the next free one, stores it and writes one German line."""
    foreign = next(_free_listeners())
    port = foreign.getsockname()[1]
    path = tmp_path / "local" / "EduBoticsStation" / "settings.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"schema": 1, "port": port}), "utf-8")
    before = path.read_bytes()
    with foreign, Station(product_python, tmp_path) as station:
        assert station.event() == {"event": "bind_failed", "port": port}
        station.channel.send("rebind", new_port=False)
        assert station.event() == {"event": "bind_failed", "port": port}
        station.channel.send("something_else")
        assert station.channel.receive(0.5) is None and path.read_bytes() == before
        station.channel.send("rebind", new_port=True)
        moved = station.event()
        assert moved["event"] == "port" and moved["port"] != port and station.event() == {"event": "ready"}
        assert json.loads(path.read_text("utf-8")) == {"schema": 1, "port": moved["port"]}
        station.channel.send("rebind", new_port=True)      # it serves: nothing moves it any more
        assert station.channel.receive(0.5) is None
        station.channel.send("shutdown", reason="window_closed")
        assert station.ended() == 0
        german = [line for line in station.output if "[WARNUNG]" in line]
        assert len(german) == 1 and german[0].endswith(
            f"[WARNUNG] EduBotics benutzt ab jetzt den Anschluss {moved['port']}. Dabei gingen die Anmeldung und "
            "lokale Entwürfe in diesem Fenster verloren.")


@pytest.mark.stack
def test_the_retry_takes_the_stored_port_once_it_is_free(product_python, tmp_path):  # noqa: F811
    foreign = next(_free_listeners())
    port = foreign.getsockname()[1]
    path = tmp_path / "local" / "EduBoticsStation" / "settings.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"port": port}), "utf-8")
    with foreign, Station(product_python, tmp_path) as station:
        assert station.event() == {"event": "bind_failed", "port": port}
        foreign.close()
        station.channel.send("rebind", new_port=False)
        assert [station.event(), station.event()] == [{"event": "port", "port": port}, {"event": "ready"}]
        assert not [line for line in station.output if "[WARNUNG]" in line]


def _free_listeners():
    """Listeners on free ports inside [1024, 49152)."""
    for candidate in random.sample(range(28011, 29000), 200):
        try:
            yield net.listen_exclusive(port=candidate)
        except OSError:
            continue


@pytest.mark.stack
@pytest.mark.parametrize("code", [0, 5])
def test_the_last_lines_are_written_before_the_exit(tmp_path, monkeypatch, code):
    """The log's writer is a daemon thread, slow here: the process ends when it has nothing left to write, and with
    what the run ended with (5: its listener ended)."""
    from edubotics_runtime.logger import SINK
    from edubotics_station import __main__ as station, school_proxy

    monkeypatch.setattr(station.net_trust, "trust_the_system_store", lambda: None)        # this process keeps its own
    monkeypatch.setattr(school_proxy.SCHOOL_PROXY, "look_up", lambda: None)
    written: list[str] = []

    def slowly(line):
        time.sleep(0.005)
        written.append(line)

    def forty_lines(coroutine, **how):
        coroutine.close()
        for number in range(40):
            station._LOGGER.info(number)
        return code
    monkeypatch.setattr(station.Channel, "from_handle", lambda number: None)
    monkeypatch.setattr(SINK, "_put", slowly)
    monkeypatch.setattr(station.asyncio, "run", forty_lines)
    monkeypatch.setattr(station.sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(b"k" * 43)))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "stderr", sys.stderr)                                        # put back afterwards

    class Gone(Exception):
        """Not ``SystemExit``: the interpreter's own end waits for every thread and for whoever reads the last line."""

    def gone(code):
        raise Gone(code)
    monkeypatch.setattr(station.log_drain, "end_now", gone)
    handlers = list(logging.getLogger().handlers)
    try:
        with pytest.raises(Gone) as ended:
            station.entry(["--control", "0", "--web", str(write_web(tmp_path))])
        assert ended.value.args == (code,)
    finally:
        logging.getLogger().handlers = handlers
        logging.captureWarnings(False)
    assert [line.rsplit(" ", 1)[1] for line in written] == [str(number) for number in range(40)]


@pytest.mark.stack
@pytest.mark.parametrize("change, code, said", [
    ({"key": None}, 2, "the one-time key"), ({"key": "short"}, 2, "the one-time key"),
    ({"env": {"LOCALAPPDATA": None}}, 2, "LOCALAPPDATA"), ({"env": {"LOCALAPPDATA": ""}}, 2, "LOCALAPPDATA"),
    ({"web": Path("/nowhere/at/all")}, 2, "web-manifest.json"), ({"control": 9999}, 3, "--control 9999")])
def test_a_start_that_cannot_serve_is_refused_in_one_line(product_python, tmp_path, change, code, said):  # noqa: F811
    with Station(product_python, tmp_path, **change) as station:
        assert station.ended() == code
        assert len(station.output) == 1 and said in station.output[0], station.output
        assert station.output[0].startswith("edubotics_station: refusing to start: ")
        assert "short" not in station.output[0]
        with pytest.raises(EOFError):
            station.channel.receive(EXIT_S)
