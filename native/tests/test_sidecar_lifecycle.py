# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Daten sidecar under the robot tier (spec C, C4-05c; Appendix 4 B1.1).

``edubotics_robot.sidecar.SidecarSupervisor`` starts the sidecar from ``bootstrap.boot`` before the node file is
imported, reports ``port {name: "daten", port, code}`` to the station, respawns it ``RESPAWN_DELAY_S`` after an exit
(``UNAVAILABLE_RETRY_S`` after one before ``READY``; the third exit inside ``BURST_WINDOW_S`` pauses ``PAUSE_S`` with
one German ``[FEHLER]`` line) and ends it before the tier exits.

Two halves. The supervisor's rules run against stand-in children (``FAKE_CHILD``: standard library only, so they run
everywhere). The lifecycle runs on the REAL robot tier, started as the station starts it - its control channel, the
environment ``tier_environment`` hands it, the internal secret on its stdin - with the real sidecar (``child_main``,
today's ``http_server.main``), which takes the tier's link-token secret as its second stdin line (E2E-14: in memory,
never ``/run/edubotics-daten``, which is root's on Linux and absent on macOS).
"""

from __future__ import annotations

import ast
import contextlib
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
SERVER_PARENT = REPO / "physical_ai_tools" / "physical_ai_server"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(SERVER_PARENT))      # the supervisor reads its German sentence from the server package
from edubotics_proc import channel, spawn  # noqa: E402
from edubotics_robot import bootstrap, sidecar  # noqa: E402
from physical_ai_server.daten import http_server, link_tokens, texts_de  # noqa: E402
from test_robot_tier_boot import product_python, tier_environment  # noqa: E402,F401  (a fixture and a helper)
import family  # noqa: E402
import product_path  # noqa: E402  (test_robot_tier_boot put the tools on the path)

INTERNAL = "aB3_" + "x" * 39 + "-Z9"        # an internal secret of the station's shape (46 URL-safe characters)
LINK = bytes(range(32))                     # a link-token secret of the tier's shape (32 bytes)
LINK_LINE = link_tokens.secret_line(LINK)
CHILD_TIMEOUT_S = 300                       # a tier boot took 2.5 s on a workstation
START_BUDGET_S = 120.0                      # the tier's start to its ready (test_robot_tier_boot.START_BUDGET_S)
STOP_BUDGET_S = 5.0                         # C4-05 acceptance (4): the tier exits within 5 s of the stop
FAKE_START_BOUND_S = 10.0                   # a stand-in child started within 0.1 s on a workstation
EVENT_BOUND_S = 10.0                        # an exit reached the station within 0.05 s on a workstation
# The real sidecar's own start, its spawn to its READY: 0.20-0.24 s on a workstation, 0.38-0.55 s with its CPUs
# oversubscribed twice. PROVISIONAL until both legs have measured it (each run records ``start_s``).
SIDECAR_START_BOUND_S = 10.0
SPAWN_SLACK_S = 2.0                         # an exit to the next spawn, beyond the delay: measured below 0.05 s
# A tier's hard end to its sidecar's: 0.24-0.70 s measured (the watch's 0.5 s and the server's own stop). The stand-in
# child of the watch's own tests, measured 2026-12-20 on an 18-core workstation, idle, with 36 busy loops and beside a
# native-suite run (up to 36 children at once): the graceful one ended 0.53-0.62 s after its start (1500 runs; from
# the interrupt to its end at most 0.061 s, the main loop's 0.05 s sleep), the stuck one with ORPHAN_EXIT_S at 0.5 s
# within 1.02-1.07 s (300 runs). Once, under a full native-suite run (-n 8), the graceful child answered (3, '')
# instead of (0, "interrupted"). Reproduced exactly (VERIFY-RV2-CI, RV2C-1) by a child that inherits an ignored SIGINT,
# as a `cmd &` job of a non-interactive shell does: the stand-in lacked the real child's reset to Python's own handler
# (`sidecar.child_main`), so the watch's interrupt did nothing and only its forced exit ended the child. CPU stress
# never reproduced it (3000 of 3000 runs with 54 and 216 busy loops, worst start to exit 0.811 s). The stand-in now
# resets SIGINT as the real child does, and a child that ends by itself keeps the product's 10 s (the bound below).
ORPHAN_BOUND_S = 10.0
MARK = "@@lifecycle@@ "


# ── the supervisor's rules, against stand-in children ────────────────────────────────────────────────────────

FAKE_CHILD = """
import hashlib, json, os, signal, sys, time
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
mode = sys.argv[1]
secret = sys.stdin.readline().rstrip()
link = sys.stdin.readline().rstrip()
print("@@fake@@ " + json.dumps({"pid": os.getpid(), "secret": hashlib.sha256(secret.encode()).hexdigest(),
                                "link": hashlib.sha256(link.encode()).hexdigest(),
                                "nice": os.getpriority(os.PRIO_PROCESS, 0) if hasattr(os, "getpriority") else None,
                                "in_argv": any(s and any(s in a for a in sys.argv) for s in (secret, link)),
                                "in_environment": any(s and any(s in v for v in os.environ.values())
                                                      for s in (secret, link))}),
      file=sys.stderr, flush=True)
if mode == "import_error":
    raise ModuleNotFoundError("No module named 'fcntl'")
if mode == "silent":
    time.sleep(600)
if mode == "mute":                          # its stdout ends, the process lives on
    sys.stdout.close()
    os.close(1)
    time.sleep(600)
if mode == "stubborn" and sys.platform != "win32":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
print(mode[len("first="):] if mode.startswith("first=") else "hello, no READY" if mode == "junk" else "READY 4242",
      flush=True)
print("a line after READY", flush=True)
print("Grüße auf stderr", file=sys.stderr, flush=True)
if mode == "crash":
    sys.exit(3)
time.sleep(600)
"""


class _Station:
    """The station's end, as the supervisor sees it: every event with the moment it arrived."""

    def __init__(self) -> None:
        self.events: list = []
        self._changed = threading.Condition()

    def send(self, event: str, **fields) -> None:
        with self._changed:
            self.events.append((time.monotonic(), {"event": event, **fields}))
            self._changed.notify_all()

    def ports(self) -> list:
        return [(at, e) for at, e in list(self.events) if e["event"] == "port"]

    def wait_ports(self, count: int, timeout_s: float) -> list:
        with self._changed:
            self._changed.wait_for(lambda: len(self.ports()) >= count, timeout_s)
        ports = self.ports()
        assert len(ports) >= count, f"{len(ports)} port events, wanted {count}: {self.events}"
        return ports


class _Log:
    """A stand-in for a runtime logger: each record with its level and the moment it was made."""

    def __init__(self) -> None:
        self.records: list = []

    def _record(self, level: str, message) -> bool:
        self.records.append((time.monotonic(), level, str(message)))
        return True

    def info(self, message):
        return self._record("INFO", message)

    def warning(self, message):
        return self._record("WARN", message)

    warn = warning

    def error(self, message):
        return self._record("ERROR", message)

    def texts(self, level=None) -> list:
        return [text for _, lvl, text in list(self.records) if level is None or lvl == level]


def _served(station: _Station, log: _Log) -> None:
    """The first child is up. A start that failed is a port event too, and the next one is ``UNAVAILABLE_RETRY_S`` away: whoever took
    it for a child that is up waited past it, and a red said nothing of the start (2026-12-25)."""
    (_, first), *_ = station.wait_ports(1, FAKE_START_BOUND_S)
    assert first["port"] == 4242, (first, log.texts())


def _fake_reports(child_log: _Log) -> list:
    return [json.loads(t[len("@@fake@@ "):]) for t in child_log.texts() if t.startswith("@@fake@@ ")]


def _wait(predicate, timeout_s: float, poll_s: float = 0.01) -> bool:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(poll_s)
    return predicate()


def _alive(pid: int) -> bool:
    """Whether ``pid`` names a running process. Never ``os.kill(pid, 0)`` on Windows: signal 0 is CTRL_C_EVENT there,
    so that call does not ask, it sends."""
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
            return code.value == 259                                     # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _kill(pid: int) -> None:
    """Kill ``pid`` at once (``TerminateProcess`` on Windows: any signal there but the two console events)."""
    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))


@contextlib.contextmanager
def supervised(monkeypatch, mode: str, secret=INTERNAL, prefix=(), **constants):
    """A started ``SidecarSupervisor`` whose child is ``FAKE_CHILD`` in ``mode`` (behind ``prefix``), its station and
    its two logs; ``constants`` replace the module's (``PAUSE_S=1.0``). Stopped on the way out."""
    for name, value in constants.items():
        assert hasattr(sidecar, name), name
        monkeypatch.setattr(sidecar, name, value)
    log, child_log = _Log(), _Log()
    monkeypatch.setattr(sidecar, "_LOGGER", log)
    monkeypatch.setattr(sidecar, "_CHILD_LOGGER", child_log)
    station = _Station()
    supervisor = sidecar.SidecarSupervisor(station, secret,
                                           argv=[*prefix, *spawn.python_argv("-c", FAKE_CHILD, mode)],
                                           link_secret=LINK)
    try:
        supervisor.start()
        yield supervisor, station, log, child_log
    finally:
        supervisor.stop()


@pytest.mark.depsfree
def test_ready_is_reported_and_an_exit_respawns_after_the_delay(monkeypatch):
    """The first stdout line ``READY <port>`` reaches the station as ``port {daten, <port>, code: null}``; after an
    exit the station hears ``port {daten, null, code: null}`` at once and the next child starts ``RESPAWN_DELAY_S``
    after the exit (the launch's 2.0 s), never earlier."""
    with supervised(monkeypatch, "serve") as (_, station, log, child_log):
        ports = station.wait_ports(1, FAKE_START_BOUND_S)
        assert ports[0][1] == {"event": "port", "name": "daten", "port": 4242, "code": None}
        assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
        first = _fake_reports(child_log)[0]["pid"]
        killed = time.monotonic()
        _kill(first)
        ports = station.wait_ports(3, sidecar.RESPAWN_DELAY_S + FAKE_START_BOUND_S)
        (null_at, null), (back_at, back) = ports[1], ports[2]
        assert null == {"event": "port", "name": "daten", "port": None, "code": None}
        assert null_at - killed <= EVENT_BOUND_S
        assert back == {"event": "port", "name": "daten", "port": 4242, "code": None}
        assert sidecar.RESPAWN_DELAY_S <= back_at - killed <= sidecar.RESPAWN_DELAY_S + FAKE_START_BOUND_S
        assert back_at - null_at >= sidecar.RESPAWN_DELAY_S
        assert _wait(lambda: len(_fake_reports(child_log)) == 2, EVENT_BOUND_S)
        assert not _alive(first)
        assert "the Daten sidecar listens on 127.0.0.1:4242" in log.texts("INFO")


@pytest.mark.depsfree
def test_a_child_that_ends_before_ready_is_unavailable_and_retried_slowly(monkeypatch):
    """A sidecar that cannot import exits before ``READY`` (as every one did on Windows before C5-05). The station
    hears ``port {daten, null, code: "sidecar_unavailable"}`` for each try, and the tries are
    ``UNAVAILABLE_RETRY_S`` apart, not ``RESPAWN_DELAY_S``; the child's traceback reaches the
    log; no German line is written."""
    with supervised(monkeypatch, "import_error", UNAVAILABLE_RETRY_S=1.5, RESPAWN_DELAY_S=0.05) \
            as (_, station, log, child_log):
        ports = station.wait_ports(2, 2 * (1.5 + FAKE_START_BOUND_S))
    assert [e for _, e in ports] == [{"event": "port", "name": "daten", "port": None,
                                      "code": "sidecar_unavailable"}] * len(ports)
    assert ports[1][0] - ports[0][0] >= 1.5
    assert "ModuleNotFoundError: No module named 'fcntl'" in child_log.texts("WARN")
    assert not [t for t in log.texts() if "[FEHLER]" in t]


@pytest.mark.depsfree
def test_three_exits_inside_the_window_pause_with_one_fehler_line(monkeypatch):
    """The ``BURST_EXITS``-th exit inside ``BURST_WINDOW_S`` waits ``PAUSE_S`` instead of ``RESPAWN_DELAY_S`` and
    writes exactly one ``[FEHLER]`` line with the German sentence; the count starts again after the pause, so the
    exit after it is followed by the short delay again."""
    with supervised(monkeypatch, "crash", RESPAWN_DELAY_S=0.05, PAUSE_S=2.0) as (_, station, log, child_log):
        ports = station.wait_ports(10, 4 * FAKE_START_BOUND_S + 2.0)
        fehler = [(at, t) for at, lvl, t in log.records if "[FEHLER]" in t]
    assert [e["port"] for _, e in ports[:10]] == [4242, None] * 5
    third_exit, fourth_start = ports[5][0], ports[6][0]
    assert fourth_start - third_exit >= 2.0                              # the pause
    assert ports[2][0] - ports[1][0] < 2.0 and ports[4][0] - ports[3][0] < 2.0   # the first two: the short delay
    assert ports[8][0] - ports[7][0] < 2.0                               # after the pause the count starts again
    assert [t for at, t in fehler if at < ports[8][0]] == [f"[FEHLER] {texts_de.SIDECAR_PAUSED_DE}"]


@pytest.mark.depsfree
def test_exits_further_apart_than_the_window_never_pause(monkeypatch):
    """Three exits that never fall inside one ``BURST_WINDOW_S`` respawn after ``RESPAWN_DELAY_S`` every time."""
    with supervised(monkeypatch, "crash", RESPAWN_DELAY_S=0.3, BURST_WINDOW_S=0.5, PAUSE_S=60.0) \
            as (_, station, log, _child_log):
        station.wait_ports(12, 6 * (0.3 + FAKE_START_BOUND_S))
    assert not [t for t in log.texts() if "[FEHLER]" in t]


@pytest.mark.depsfree
@pytest.mark.parametrize("mode, constants, said", [
    ("junk", {}, "the Daten sidecar's first line is not READY <port>: 'hello, no READY'; it is ended"),
    ("silent", {"READY_TIMEOUT_S": 0.5}, "the Daten sidecar said no READY <port> within 0.5 s; it is ended"),
])
def test_a_child_that_says_no_ready_first_is_ended_as_unavailable(monkeypatch, mode, constants, said):
    """A first stdout line that is not ``READY <port>``, or none within ``READY_TIMEOUT_S``: the child is ended,
    the station hears ``sidecar_unavailable`` and the next try waits ``UNAVAILABLE_RETRY_S``."""
    with supervised(monkeypatch, mode, **constants) as (_, station, log, child_log):
        ports = station.wait_ports(1, FAKE_START_BOUND_S + constants.get("READY_TIMEOUT_S", 0))
        assert ports[0][1] == {"event": "port", "name": "daten", "port": None, "code": "sidecar_unavailable"}
        assert said in log.texts("ERROR")
        assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
        assert _wait(lambda: not _alive(_fake_reports(child_log)[0]["pid"]), EVENT_BOUND_S)
        time.sleep(0.5)
        assert len(station.ports()) == 1                                 # UNAVAILABLE_RETRY_S (30 s) is not over


@pytest.mark.depsfree
@pytest.mark.parametrize("first", ["READY 0", "READY 65536", "READY 08095", "READY 8095 ", "READY  8095", "READY",
                                   "ready 8095", "READY 8095 x"])
def test_a_ready_line_naming_no_port_is_no_ready(monkeypatch, first):
    """Only ``READY <1..65535>``, written as the sidecar writes it, is a ``READY``; any other first line ends the
    child."""
    with supervised(monkeypatch, "first=" + first) as (_, station, log, _child_log):
        ports = station.wait_ports(1, FAKE_START_BOUND_S)
    assert ports[0][1] == {"event": "port", "name": "daten", "port": None, "code": "sidecar_unavailable"}
    assert f"the Daten sidecar's first line is not READY <port>: {first!r}; it is ended" in log.texts("ERROR")


def ten_behind() -> int:
    """This process's ``nice`` and the launch's 10, at most the last there is. Read, never by ``os.nice(0)``: macOS refuses that to a process
    that is at its last one, 20, where a run that was itself put behind (``nice -n 12``) has the sidecar."""
    return min(20 if sys.platform == "darwin" else 19, os.getpriority(os.PRIO_PROCESS, 0) + 10)


@pytest.mark.depsfree
def test_the_sidecar_runs_behind_the_tier_and_beside_other_programs(monkeypatch):
    """On POSIX the child starts behind the launch's ``nice -n 10``, so it runs 10 below the tier from
    its first instruction, every thread of it; on Windows ``spawn_child`` creates it in the normal class, whatever the tier's is, and
    the command line has no prefix."""
    if sys.platform == "win32":
        import psutil

        assert sidecar.child_argv()[0] == spawn.python_argv()[0]
        with supervised(monkeypatch, "serve") as (_, station, log, child_log):
            _served(station, log)
            assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
            assert psutil.Process(_fake_reports(child_log)[0]["pid"]).nice() == psutil.NORMAL_PRIORITY_CLASS
        return
    assert sidecar.child_argv()[:3] == list(sidecar.LOW_PRIORITY) == ["nice", "-n", "10"]
    with supervised(monkeypatch, "serve", prefix=sidecar.LOW_PRIORITY) as (_, station, log, child_log):
        _served(station, log)
        assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
    assert _fake_reports(child_log)[0]["nice"] == ten_behind()


@pytest.mark.depsfree
def test_a_child_whose_stdout_ends_without_ready_is_ended(monkeypatch):
    """A child that closes its stdout without a first line and lives on is ended at once, never waited for."""
    with supervised(monkeypatch, "mute") as (_, station, _log, child_log):
        ports = station.wait_ports(1, FAKE_START_BOUND_S)
        assert ports[0][1] == {"event": "port", "name": "daten", "port": None, "code": "sidecar_unavailable"}
        assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
        assert not _alive(_fake_reports(child_log)[0]["pid"])


@pytest.mark.depsfree
def test_a_start_that_raises_never_reaches_the_tier(monkeypatch):
    """However the start fails (here a Job Object that cannot take the child), ``start`` returns, the station hears
    ``sidecar_unavailable`` and the next try waits ``UNAVAILABLE_RETRY_S``: Daten never takes the robot tier down."""
    tries = []

    def failing(*args, **kwargs):
        tries.append(time.monotonic())
        raise RuntimeError("the kill-on-close Job could not take the child")
    monkeypatch.setattr(spawn, "spawn_child", failing)
    with supervised(monkeypatch, "serve", UNAVAILABLE_RETRY_S=0.5) as (_, station, log, _child_log):
        ports = station.wait_ports(2, 2 * (0.5 + FAKE_START_BOUND_S))
    assert [e for _, e in ports[:2]] == [{"event": "port", "name": "daten", "port": None,
                                          "code": "sidecar_unavailable"}] * 2
    assert tries[1] - tries[0] >= 0.5
    assert "the Daten sidecar could not be started: RuntimeError" in log.texts("ERROR")         # its type alone


@pytest.mark.depsfree
def test_the_stop_terminates_then_kills_and_starts_nothing_more(monkeypatch):
    """``stop``: terminate, ``STOP_GRACE_S``, then kill (a child that ignores SIGTERM; on Windows terminate is
    already ``TerminateProcess``); afterwards no child is alive and no other starts, and the station hears nothing
    more (the tier's own end ends every port it reported)."""
    with supervised(monkeypatch, "stubborn", STOP_GRACE_S=0.5, RESPAWN_DELAY_S=0.05) as (supervisor, station, log,
                                                                                          child_log):
        _served(station, log)
        assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
        pid = _fake_reports(child_log)[0]["pid"]
        before = len(station.events)
        stopping = time.monotonic()
        supervisor.stop()
        took = time.monotonic() - stopping
        assert not _alive(pid)
        assert took <= 0.5 + sidecar.KILL_WAIT_S
        if sys.platform != "win32":
            assert took >= 0.5                                           # it ignored the terminate
        time.sleep(0.5)
        assert station.events[before:] == [] and len(_fake_reports(child_log)) == 1
        supervisor.stop()                                                # a second stop changes nothing


@pytest.mark.depsfree
def test_a_stop_during_the_pause_returns_at_once(monkeypatch):
    with supervised(monkeypatch, "crash", RESPAWN_DELAY_S=0.05, PAUSE_S=60.0) as (supervisor, station, log, _):
        assert _wait(lambda: [t for t in log.texts() if "[FEHLER]" in t], 3 * FAKE_START_BOUND_S)
        stopping = time.monotonic()
        supervisor.stop()
        assert time.monotonic() - stopping < 5.0                         # not the stop's own bound, JOIN_S
        events = len(station.events)
        time.sleep(0.3)
        assert len(station.events) == events


@pytest.mark.depsfree
@pytest.mark.parametrize("secret", [None, ""], ids=["none", "empty"])
def test_the_supervisor_is_never_built_without_a_secret(monkeypatch, secret):
    """The tier is fail-closed (the conductor's decision of 2026-12-14, built with C4-06): ``__main__`` exits 2
    before the boot without a well-formed secret, so the supervisor only ever gets one; built without one it refuses
    at once - no child, no log line, no event - rather than run a Daten tab that never comes up."""
    def refused(*args, **kwargs):
        raise AssertionError("a child was started")
    monkeypatch.setattr(spawn, "spawn_child", refused)
    log, station = _Log(), _Station()
    monkeypatch.setattr(sidecar, "_LOGGER", log)
    with pytest.raises(ValueError, match="needs the internal secret"):
        sidecar.SidecarSupervisor(station, secret, link_secret=LINK)
    assert station.events == [] and log.texts() == []


@pytest.mark.depsfree
@pytest.mark.parametrize("link", [None, b"", bytes(31), bytes(33), LINK_LINE, bytearray(32)],
                         ids=["none", "empty", "31", "33", "line", "bytearray"])
def test_the_supervisor_is_never_built_without_the_link_secret(monkeypatch, link):
    """E2E-14: the tier makes the link-token secret at its boot and hands it over; a supervisor without 32 bytes of
    it refuses at once, so no sidecar ever falls back to a ``/run`` file the node does not read."""
    def refused(*args, **kwargs):
        raise AssertionError("a child was started")
    monkeypatch.setattr(spawn, "spawn_child", refused)
    log, station = _Log(), _Station()
    monkeypatch.setattr(sidecar, "_LOGGER", log)
    with pytest.raises(ValueError, match="needs the link-token secret"):
        sidecar.SidecarSupervisor(station, INTERNAL, link_secret=link)
    assert station.events == [] and log.texts() == []


@pytest.mark.depsfree
def test_the_secret_goes_on_stdin_never_into_argv_or_the_environment(monkeypatch):
    with supervised(monkeypatch, "serve") as (supervisor, station, log, child_log):
        _served(station, log)
        assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
    (report,) = _fake_reports(child_log)
    assert report["secret"] == hashlib.sha256(INTERNAL.encode()).hexdigest()
    assert report["link"] == hashlib.sha256(LINK_LINE.encode()).hexdigest()       # the second stdin line
    assert report["in_argv"] is False and report["in_environment"] is False


@pytest.mark.depsfree
def test_the_childs_lines_reach_the_log_without_their_end(monkeypatch):
    """The stand-in writes Windows' line ends on every platform: ``READY`` is read through them, and every other
    line reaches the log whole and without an end (stdout as INFO, stderr as WARN); ``READY`` itself is not logged."""
    with supervised(monkeypatch, "serve") as (_, station, log, child_log):
        _served(station, log)
        assert _wait(lambda: "Grüße auf stderr" in child_log.texts("WARN")
                     and "a line after READY" in child_log.texts("INFO"), EVENT_BOUND_S)
    assert not [t for t in child_log.texts() if t.endswith(("\n", "\r")) or "READY 4242" == t]


@pytest.mark.depsfree
def test_the_rules_are_the_specs_and_the_sentence_says_them():
    """Appendix 4 B1.1's numbers; the German sentence names them (change one, change both)."""
    assert sidecar.RESPAWN_DELAY_S == 2.0 and sidecar.STOP_GRACE_S == 3.0
    assert (sidecar.BURST_EXITS, sidecar.BURST_WINDOW_S, sidecar.PAUSE_S) == (3, 60.0, 30.0)
    assert sidecar.UNAVAILABLE_RETRY_S == 30.0 and sidecar.UNAVAILABLE == "sidecar_unavailable"
    assert texts_de.SIDECAR_PAUSED_DE == (
        "Der Hintergrunddienst für den Tab Daten ist dreimal innerhalb einer Minute abgestürzt und startet in 30 "
        "Sekunden neu. Bis dahin kann der Tab Daten keine Datensätze anzeigen. Das Aufnehmen läuft normal weiter.")


@pytest.mark.depsfree
def test_the_child_is_the_sidecar_on_loopback_in_the_tiers_environment_and_job():
    """The command line is this module as the child, the tier's own pid (``--parent-pid``, its parent watch) and
    ``--host 127.0.0.1 --port 0 --native``; the start passes no ``env`` (the child inherits the tier's: the ``HF_*``
    names the station handed down, F-20) and keeps ``spawn_child``'s ``kill_on_close`` (the tier's kill-on-close
    Job ends it with the tier on Windows) and names its class."""
    prefix = [] if sys.platform == "win32" else ["nice", "-n", "10"]
    assert sidecar.child_argv() == prefix + spawn.python_argv(
        "-m", "edubotics_robot.sidecar", "--parent-pid", str(os.getpid()), "--host", "127.0.0.1", "--port", "0",
        "--native")
    tree = ast.parse((ENGINE / "edubotics_robot" / "sidecar.py").read_text(encoding="utf-8"))
    starts = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
              and ast.unparse(node.func) == "spawn.spawn_child"]
    assert len(starts) == 1
    assert [(k.arg, ast.unparse(k.value)) for k in starts[0].keywords][1:] == [("priority", "spawn.NORMAL"),
                                                                                 ("keep_stdin", "True")]
    assert starts[0].keywords[0].arg == "stdin_lines"


# ── the C4-05c review: the secret, the race guards, one [FEHLER] per crash loop, the parent watch ────────────

@pytest.mark.stack
@pytest.mark.parametrize("raw, expected", [
    (INTERNAL.encode() + b"\n", INTERNAL), (INTERNAL.encode(), INTERNAL), (INTERNAL.encode() + b"\r\n", INTERNAL),
    (b"x" * 128 + b"\n", "x" * 128), (b"", None), (b"\n", None), (b"short\n", None),
    (b"aB3_" + b"x" * 38 + b"\xff-Z9\n", None), (INTERNAL.encode() + b" \n", None), (INTERNAL.encode() + b"=\n", None),
    (b"x" * 129 + b"\n", None), (INTERNAL.encode() + b"\rjunk\n", None), (b"\r" + INTERNAL.encode() + b"\n", None)],
    ids=["line", "eof", "crlf", "longest", "empty", "blank", "short", "not_ascii", "space", "padding", "too_long",
         "cr_inside", "cr_before"])
def test_the_tier_reads_one_well_formed_line(raw, expected):
    """The tier's one read of its stdin (``internal_http.read_secret``, ``__main__`` before the boot): the first
    line, ended by ``\\n`` or Windows' ``\\r\\n``, is the secret only when it is exactly one well-formed line; any
    other is none (``ValueError``, a fixed text that never quotes the line). A ``\\r`` inside the line is no line
    end: the first part of ``<secret>\\rjunk`` is no secret the station sent."""
    from edubotics_robot import internal_http

    if expected is None:
        with pytest.raises(ValueError) as refused:
            internal_http.read_secret(io.BytesIO(raw))
        assert str(refused.value) == ("no internal secret (43 to 128 characters of base64url) as the first line of "
                                      "stdin")
    else:
        assert internal_http.read_secret(io.BytesIO(raw)) == expected


def _secret_rule(path: Path, name: str) -> str:
    """``<name> = re.compile(...)`` of a module, read without importing it."""
    (value,) = [node.value for node in ast.parse(path.read_text(encoding="utf-8")).body
                if isinstance(node, ast.Assign) and [ast.unparse(t) for t in node.targets] == [name]]
    return ast.unparse(value)


@pytest.mark.depsfree
def test_the_tier_and_the_sidecar_hold_the_secret_to_one_rule():
    """One rule: the tier's read and its internal HTTP server (``internal_zone.SECRET_PATTERN``) and the sidecar
    child's own read (``http_server.INTERNAL_SECRET_RE``), each the same ``re.compile`` without flags."""
    rule = "re.compile('[A-Za-z0-9_-]{43,128}')"
    assert _secret_rule(ENGINE / "edubotics_proc" / "internal_zone.py", "SECRET_PATTERN") == rule
    assert _secret_rule(SERVER_PARENT / "physical_ai_server" / "daten" / "http_server.py",
                        "INTERNAL_SECRET_RE") == rule
    assert http_server.INTERNAL_SECRET_RE.pattern == "[A-Za-z0-9_-]{43,128}"


@pytest.mark.depsfree
def test_the_secret_is_read_once_and_handed_to_the_sidecar():
    """One place reads a process's stdin: the station's ``__main__`` (its one-time key, C4-07) and the tier's, whose first
    line is the secret ``bootstrap.boot`` takes as a required keyword and hands to ``SidecarSupervisor`` - a second read
    of it would find stdin consumed and start no sidecar - and whose second is the cameras' preamble (C4-10). Both read before
    they start a thread, so nobody stands in a read of a standard handle while Windows loads a library for another thread."""
    reads = []
    for root in (ENGINE, ENGINE.parent / "capture", ENGINE.parent / "sandbox"):
        for path in sorted(root.rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Attribute) and ast.unparse(node) == "sys.stdin":
                    reads.append(path.relative_to(root).as_posix())
    assert reads == ["edubotics_robot/__main__.py"] * 2 + ["edubotics_station/__main__.py"]
    main = [node for node in ast.walk(ast.parse((ENGINE / "edubotics_robot" / "__main__.py").read_text("utf-8")))
            if isinstance(node, ast.FunctionDef) and node.name == "main"][0]
    calls = {ast.unparse(node) for node in ast.walk(main) if isinstance(node, ast.Call)}
    assert "internal_http.read_secret(sys.stdin.buffer)" in calls
    assert ("bootstrap.boot(control, internal_secret=secret, arm_link=args.arm_link, asked_for=args.asked_for, preamble=preamble)"
            in calls)
    boot = [node for node in ast.parse((ENGINE / "edubotics_robot" / "bootstrap.py").read_text("utf-8")).body
            if isinstance(node, ast.FunctionDef) and node.name == "boot"][0]
    assert [a.arg for a in boot.args.kwonlyargs] == ["internal_secret", "arm_link", "asked_for", "preamble"]
    assert boot.args.kw_defaults[0] is None, "the secret has no default"
    made = [ast.unparse(node) for node in ast.walk(boot) if isinstance(node, ast.Call)
            and ast.unparse(node.func) == "sidecar.SidecarSupervisor"]
    assert made == ["sidecar.SidecarSupervisor(control, internal_secret, link_secret=link_secret)"]


@pytest.mark.depsfree
def test_no_log_line_ever_holds_the_secret(monkeypatch):
    """A start that fails logs the error's type and nothing of it (its message may quote the secret: a
    ``UnicodeEncodeError`` holds the whole line), and a served and respawned sidecar logs no secret either (the
    tier's refusal of a malformed line: ``test_a_missing_or_malformed_secret_starts_no_sidecar``)."""
    def leaking(argv, **kwargs):
        raise UnicodeEncodeError("utf-8", kwargs["stdin_lines"][0], 0, 1, "surrogates not allowed")
    with monkeypatch.context() as patched:
        patched.setattr(spawn, "spawn_child", leaking)
        with supervised(monkeypatch, "serve", UNAVAILABLE_RETRY_S=60.0) as (_, station, log, _child_log):
            station.wait_ports(1, FAKE_START_BOUND_S)
    assert "the Daten sidecar could not be started: UnicodeEncodeError" in log.texts("ERROR")
    assert not [t for t in log.texts() if INTERNAL in t or LINK_LINE in t]
    with supervised(monkeypatch, "serve", RESPAWN_DELAY_S=0.05) as (_, station, log, child_log):
        _served(station, log)
        assert _wait(lambda: _fake_reports(child_log), EVENT_BOUND_S)
        _kill(_fake_reports(child_log)[0]["pid"])
        station.wait_ports(3, FAKE_START_BOUND_S)
    assert not [t for t in log.texts() + child_log.texts() if INTERNAL in t or LINK_LINE in t]


# A child that says the hash of every line after the two secrets: the tokens it was handed.
TOKEN_CHILD = """
import hashlib, sys
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
sys.stdin.readline(), sys.stdin.readline()
print("READY 4242", flush=True)
for line in sys.stdin:
    print("token " + hashlib.sha256(line.strip().encode()).hexdigest()[:12], flush=True)
"""


def _said(token) -> str:
    return "token " + hashlib.sha256((token or "").encode()).hexdigest()[:12]


@pytest.mark.depsfree
def test_the_token_is_the_third_line_and_every_change_the_next(monkeypatch):
    """C5-06, acceptance 8: the child hears the student's token at its start and after every change, within a second.
    One changed while no child lives, or in the very moment one starts, is the one the next child holds; the change
    itself never fails on a dead child. No line of the tier's log holds one."""
    from physical_ai_server.data_processing import hf_token_store as store

    monkeypatch.setenv(store.MEMORY_ENV, "1")
    monkeypatch.setattr(store, "_followers", [])
    lena, maximilian, rosa = ("hf_" + letter * 34 for letter in "abc")
    monkeypatch.setattr(sidecar, "RESPAWN_DELAY_S", 0.3)
    log, child_log, station = _Log(), _Log(), _Station()
    monkeypatch.setattr(sidecar, "_LOGGER", log)
    monkeypatch.setattr(sidecar, "_CHILD_LOGGER", child_log)
    children, meanwhile = [], []
    real = spawn.spawn_child

    def spawn_child(*args, **options):
        child = real(*args, **options)
        children.append(child)
        for change in meanwhile:                          # the student's page, while the tier starts the child
            thread = threading.Thread(target=store.write, args=(change,), daemon=True)
            thread.start()
            thread.join(0.2)
        meanwhile.clear()
        return child
    monkeypatch.setattr(spawn, "spawn_child", spawn_child)
    supervisor = sidecar.SidecarSupervisor(station, INTERNAL, argv=spawn.python_argv("-c", TOKEN_CHILD),
                                           link_secret=LINK)

    def heard(count) -> list:
        assert _wait(lambda: len(child_log.texts("INFO")) >= count, FAKE_START_BOUND_S), child_log.texts()
        return child_log.texts("INFO")
    try:
        supervisor.start()
        assert heard(1) == [_said(None)]
        changed = time.monotonic()
        store.write(lena)
        assert heard(2)[1:] == [_said(lena)] and time.monotonic() - changed < 1.0
        store.clear()
        assert heard(3)[2:] == [_said(None)]
        children[0].kill()
        station.wait_ports(2, EVENT_BOUND_S)
        store.write(maximilian)                           # nobody listens
        assert heard(4)[3:] == [_said(maximilian)]
        meanwhile.append(rosa)
        children[1].kill()
        assert heard(6)[4:] == [_said(maximilian), _said(rosa)]
    finally:
        supervisor.stop()
        store.take("")
    assert all(child.stdin.closed for child in children)
    assert not [t for t in log.texts() for token in (lena, maximilian, rosa) if token[-12:] in t]


SEQUENCE_CHILD = """
import os, sys, time
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
counter, plan = sys.argv[1], sys.argv[2].split(",")
started = int(open(counter).read()) if os.path.exists(counter) else 0
open(counter, "w").write(str(started + 1))
sys.stdin.readline()
step = plan[min(started, len(plan) - 1)]
if step == "fail":
    sys.exit(1)                             # ends before READY
print("READY 4242", flush=True)
if step.startswith("live"):
    time.sleep(float(step[len("live"):]))   # stays up that long after READY
sys.exit(3)
"""


@contextlib.contextmanager
def sequenced(monkeypatch, tmp_path, plan: str, **constants):
    """``supervised`` with ``SEQUENCE_CHILD``: start number k does ``plan``'s k-th step (the last one repeats)."""
    for name, value in constants.items():
        monkeypatch.setattr(sidecar, name, value)
    log, child_log = _Log(), _Log()
    monkeypatch.setattr(sidecar, "_LOGGER", log)
    monkeypatch.setattr(sidecar, "_CHILD_LOGGER", child_log)
    station = _Station()
    supervisor = sidecar.SidecarSupervisor(station, INTERNAL, argv=spawn.python_argv(
        "-c", SEQUENCE_CHILD, str(tmp_path / "started"), plan), link_secret=LINK)
    try:
        supervisor.start()
        yield station, log
    finally:
        supervisor.stop()


@pytest.mark.depsfree
def test_a_failed_start_is_an_exit_of_the_burst(monkeypatch, tmp_path):
    """C4-05c review, finding 2 (the verifier's mutant M6b): an exit before READY counts toward the three exits inside
    the window like any other, so two crashes and a failed start pause with the [FEHLER] line, not with the
    failed start's ``UNAVAILABLE_RETRY_S``."""
    with sequenced(monkeypatch, tmp_path, "crash,crash,fail,crash", RESPAWN_DELAY_S=0.05, PAUSE_S=0.5,
                   UNAVAILABLE_RETRY_S=60.0) as (station, log):
        ports = station.wait_ports(6, 4 * FAKE_START_BOUND_S + 0.5)
        fehler = [t for t in log.texts() if "[FEHLER]" in t]
    assert [e["port"] for _, e in ports[:6]] == [4242, None, 4242, None, None, 4242]
    assert ports[4][1]["code"] == "sidecar_unavailable"
    assert 0.5 <= ports[5][0] - ports[4][0] < 60.0                         # the pause, not the failed start's wait
    assert fehler == [f"[FEHLER] {texts_de.SIDECAR_PAUSED_DE}"]


@pytest.mark.depsfree
def test_the_first_start_happens_inside_start_on_the_callers_thread(monkeypatch):
    """``start`` spawns the first child itself, on the thread that calls it, before it returns: ``bootstrap.boot``
    calls it before the node file's import, so the sidecar's start precedes that import on every platform, never by
    the luck of a thread (the order test's audit sees it there)."""
    starts = []
    real_spawn_child = spawn.spawn_child
    monkeypatch.setattr(spawn, "spawn_child",
                        lambda *a, **k: starts.append(threading.get_ident()) or real_spawn_child(*a, **k))
    with supervised(monkeypatch, "serve") as (_, station, log, _child_log):
        assert starts == [threading.get_ident()]
        _served(station, log)


class _EarlyWait(threading.Event):
    """Windows' timed waits, simulated: each returns a clock tick (15.6 ms) before its timeout by the monotonic
    clock (``Event.wait`` measured 0.4995 s for 0.5 s there)."""

    TICK_S = 0.0156

    def wait(self, timeout=None):
        return super().wait(None if timeout is None else max(0.0, timeout - self.TICK_S))


@pytest.mark.depsfree
def test_the_delay_before_the_next_start_is_never_shorter_than_promised(monkeypatch):
    """The supervisor waits until the monotonic deadline, so a timed wait that returns a tick early (Windows) never
    shortens the delay before the next start."""
    tries = []

    def failing(*args, **kwargs):
        tries.append(time.monotonic())
        raise RuntimeError("the kill-on-close Job could not take the child")
    monkeypatch.setattr(spawn, "spawn_child", failing)
    monkeypatch.setattr(sidecar, "UNAVAILABLE_RETRY_S", 0.2)
    monkeypatch.setattr(sidecar, "_LOGGER", _Log())
    station = _Station()
    supervisor = sidecar.SidecarSupervisor(station, INTERNAL, argv=spawn.python_argv("-c", FAKE_CHILD, "serve"),
                                           link_secret=LINK)
    supervisor._stopping.__class__ = _EarlyWait
    try:
        supervisor.start()
        station.wait_ports(3, 3 * (0.2 + FAKE_START_BOUND_S))
    finally:
        supervisor.stop()
    assert min(later - earlier for earlier, later in zip(tries, tries[1:3])) >= 0.2, tries


MISSING_MODULE_CHILD = """
import importlib.abc, sys
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
class NoPyAV(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "av":
            raise ModuleNotFoundError("No module named 'av'", name="av")
        return None
sys.meta_path.insert(0, NoPyAV())
sys.path.insert(0, sys.argv.pop(1))
from edubotics_robot import sidecar
sys.exit(sidecar.child_main(sys.argv[1:]))
"""


@pytest.mark.stack
def test_a_sidecar_that_cannot_load_its_modules_says_so_in_one_line():
    """The conductor's decision (2026-12-15): a sidecar whose modules cannot be loaded writes ONE plain English line
    and exits ``EXIT_UNLOADABLE``, no traceback - its supervisor retries every 30 s, and each try's traceback went
    into the tier's log. Simulated by a finder that refuses PyAV (stack: the server package's own imports run
    first)."""
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", MISSING_MODULE_CHILD, str(ENGINE),
                             *sidecar.CHILD_ARGS], input=INTERNAL + "\n" + LINK_LINE + "\n", capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S)
    assert (result.returncode, result.stdout) == (sidecar.EXIT_UNLOADABLE, ""), result.stderr
    assert result.stderr.splitlines() == [
        "[daten-sidecar] refusing to start: a module it needs cannot be loaded (ModuleNotFoundError: No module "
        "named 'av')"]


class _StopInTheDelay(threading.Event):
    """The supervisor's stop flag, scheduled: the first timed wait (the delay after an exit) starts ``stop`` in
    another thread, waits until the stop has set the flag and the delay has run out, then answers that it did."""

    supervisor = None
    stopper = None

    def wait(self, timeout=None):
        if timeout and timeout > 0 and type(self).stopper is None:
            stopper = threading.Thread(target=type(self).supervisor.stop)
            stopper.start()
            type(self).stopper = stopper        # published once started: the test joins it
            end = time.monotonic() + timeout
            while not self.is_set() or time.monotonic() < end:
                time.sleep(0.001)
            return False
        return super().wait(timeout)


@pytest.mark.depsfree
def test_a_stop_between_the_delay_and_the_next_start_starts_nothing(monkeypatch):
    """C4-05c review, finding 2 (mutant M11): the next start checks the stop under the lock the stop takes, so a stop
    that lands the instant the respawn delay ran out never leaves a child behind."""
    starts = []
    real_spawn_child = spawn.spawn_child
    monkeypatch.setattr(spawn, "spawn_child",
                        lambda *a, **k: starts.append(time.monotonic()) or real_spawn_child(*a, **k))
    monkeypatch.setattr(sidecar, "RESPAWN_DELAY_S", 0.2)
    monkeypatch.setattr(sidecar, "_LOGGER", _Log())
    monkeypatch.setattr(sidecar, "_CHILD_LOGGER", _Log())
    supervisor = sidecar.SidecarSupervisor(_Station(), INTERNAL, argv=spawn.python_argv("-c", FAKE_CHILD, "crash"),
                                           link_secret=LINK)
    monkeypatch.setattr(_StopInTheDelay, "supervisor", supervisor)
    monkeypatch.setattr(_StopInTheDelay, "stopper", None)
    supervisor._stopping.__class__ = _StopInTheDelay
    try:
        supervisor.start()
        assert _wait(lambda: _StopInTheDelay.stopper is not None, 3 * FAKE_START_BOUND_S)
        _StopInTheDelay.stopper.join(3 * FAKE_START_BOUND_S)
        time.sleep(0.5)
        assert len(starts) == 1, f"{len(starts)} starts: a child was started after the stop"
    finally:
        supervisor.stop()


LATE_READY_CHILD = """
import os, sys, time
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
trigger = sys.argv[1]
sys.stdin.readline()
while not os.path.exists(trigger):
    time.sleep(0.01)
print("READY 4242", flush=True)
print("after READY", flush=True)
time.sleep(600)
"""


@pytest.mark.depsfree
def test_a_ready_that_arrives_after_the_stop_began_is_not_reported(monkeypatch, tmp_path):
    """C4-05c review, finding 2 (mutant M16): a READY read once the stop has begun reaches no station. Scheduled on
    every platform: the stop's end of the child first lets it say READY and waits until that line was read (the
    line after it reached the log), then ends it."""
    trigger = tmp_path / "say-ready"
    child_log = _Log()
    monkeypatch.setattr(sidecar, "_LOGGER", _Log())
    monkeypatch.setattr(sidecar, "_CHILD_LOGGER", child_log)
    real_end = sidecar._end

    def end_after_a_late_ready(process):
        trigger.write_text("")
        try:
            said = _wait(lambda: "after READY" in child_log.texts(), EVENT_BOUND_S)
        finally:
            real_end(process)
        assert said
    monkeypatch.setattr(sidecar, "_end", end_after_a_late_ready)
    station = _Station()
    supervisor = sidecar.SidecarSupervisor(station, INTERNAL,
                                           argv=spawn.python_argv("-c", LATE_READY_CHILD, str(trigger)),
                                           link_secret=LINK)
    supervisor.start()
    time.sleep(0.5)
    supervisor.stop()
    time.sleep(0.3)
    assert "after READY" in child_log.texts() and station.events == []


@pytest.mark.depsfree
def test_a_crash_loop_writes_one_fehler_line(monkeypatch, tmp_path):
    """The conductor's decision (2026-12-14): one German [FEHLER] line per crash-loop episode, however many pauses
    it takes, and one English line per exit."""
    with sequenced(monkeypatch, tmp_path, "crash", RESPAWN_DELAY_S=0.05, PAUSE_S=0.3) as (station, log):
        ports = station.wait_ports(24, 12 * FAKE_START_BOUND_S + 4 * 0.3)
    # counted once the stop has returned: an exit between two reads would count in one and not the other
    fehler = [t for t in log.texts() if "[FEHLER]" in t]
    exits = [t for t in log.texts("WARN") if t.startswith("the Daten sidecar ended")]
    nulls = len([1 for _, e in station.ports() if e["port"] is None])
    assert [e["port"] for _, e in ports[:24]] == [4242, None] * 12               # four pauses
    assert fehler == [f"[FEHLER] {texts_de.SIDECAR_PAUSED_DE}"]
    assert len(exits) == nulls


@pytest.mark.depsfree
def test_a_stable_child_ends_the_episode_so_the_next_loop_writes_one_more_line(monkeypatch, tmp_path):
    """The episode ends when a child said READY and stayed up ``STABLE_S``: three crashes (one line), a child that
    stays up, then a crash loop again (one more line, and no third however long it runs)."""
    # the fourth child lives 2 s after its READY against a STABLE_S of 1 s: a READY read late (a loaded runner)
    # shortens what the supervisor measures, by far less than that margin
    with sequenced(monkeypatch, tmp_path, "crash,crash,crash,live2,crash", RESPAWN_DELAY_S=0.05, PAUSE_S=0.3,
                   STABLE_S=1.0) as (station, log):
        ports = station.wait_ports(18, 9 * FAKE_START_BOUND_S + 3 * 0.3 + 2)
        fehler = [t for t in log.texts() if "[FEHLER]" in t]
    assert [e["port"] for _, e in ports[:18]] == [4242, None] * 9                # pauses after exits 3, 6 and 9
    assert ports[7][0] - ports[6][0] >= 1.0                                       # the fourth child stayed up
    assert fehler == [f"[FEHLER] {texts_de.SIDECAR_PAUSED_DE}"] * 2


ORPHAN_CHILD = """
import os, sys, threading, time
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
sys.path.insert(0, sys.argv[1])
from edubotics_robot import sidecar
mode = sys.argv[2]
if os.name == "posix":                  # as sidecar.child_main: Python's own handler, also over an inherited SIG_IGN
    import signal
    signal.signal(signal.SIGINT, signal.default_int_handler)
if mode == "stuck":                     # never ends by itself: the watch ends it, after a deadline short for a test
    sidecar.ORPHAN_EXIT_S = 0.5
parent = os.getppid() if mode == "parent_alive" else os.getppid() + 1      # another pid: the tier is gone
watch = threading.Thread(target=sidecar._watch_parent, args=(parent,), daemon=True)
while True:
    try:
        if watch.ident is None:                 # started inside the try: the interrupt always lands in it
            watch.start()
        while True:
            time.sleep(0.05)
    except KeyboardInterrupt:
        if mode == "stuck":                 # a main thread that swallows the interrupt
            continue
        if mode == "slow":                  # a main thread the system does not run for a second
            time.sleep(1.0)
        print("interrupted", flush=True)
        sys.exit(0)
"""


@pytest.mark.depsfree
@pytest.mark.parametrize("mode, expected", [("graceful", (0, "interrupted")), ("slow", (0, "interrupted")),
                                            ("stuck", (3, ""))])
def test_the_sidecar_ends_itself_when_its_tier_is_gone(mode, expected):
    """The conductor's decision (2026-12-14), the parent watch (``download_worker``'s pattern): once the process's
    parent is no longer the tier, the watch interrupts the main thread - ``http_server.main``'s own stop:
    ``serve_forever`` ends, the socket closes - and a main thread that does not end within ``ORPHAN_EXIT_S`` is ended
    with exit 3. A main thread that ends by itself has the product's ``ORPHAN_EXIT_S`` for it, a slow one too (it
    stands for a main thread the system did not run for a second); only the stuck one waits for the shortened
    deadline."""
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", ORPHAN_CHILD, str(ENGINE), mode],
                            capture_output=True, text=True, timeout=ORPHAN_BOUND_S, stdin=subprocess.DEVNULL)
    assert (result.returncode, result.stdout.strip()) == expected, result.stderr


@pytest.mark.depsfree
@pytest.mark.skipif(os.name != "posix", reason="a POSIX child inherits an ignored SIGINT; the watch is POSIX-only")
@pytest.mark.parametrize("mode", ["graceful", "slow"])
def test_a_child_that_inherits_an_ignored_sigint_still_ends_by_the_interrupt(mode):
    """RV2C-1: a tier started as a background job of a non-interactive shell (``cmd &``) hands its children an
    ignored SIGINT, under which ``interrupt_main`` does nothing. The sidecar child resets it to Python's own handler
    (``sidecar.child_main``), and so does the stand-in: the main thread still ends by the interrupt, not by the
    watch's forced exit."""
    # a shell's, not a preexec_fn's: that one copies this whole process first, and late in a run there was no memory for it
    result = subprocess.run(["/bin/sh", "-c", 'trap "" INT; exec "$@"', "sh",
                             sys.executable, "-X", "utf8", "-I", "-c", ORPHAN_CHILD, str(ENGINE), mode],
                            capture_output=True, text=True, timeout=ORPHAN_BOUND_S, stdin=subprocess.DEVNULL)
    assert (result.returncode, result.stdout.strip()) == (0, "interrupted"), result.stderr


@pytest.mark.depsfree
def test_the_sidecar_lives_while_its_tier_does():
    child = subprocess.Popen([sys.executable, "-X", "utf8", "-I", "-c", ORPHAN_CHILD, str(ENGINE), "parent_alive"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    try:
        time.sleep(3 * sidecar.PARENT_POLL_S)
        assert child.poll() is None
    finally:
        child.kill()
        child.wait(CHILD_TIMEOUT_S)
        child.stdout.close()
        child.stderr.close()


CHILD_PATH = """
import importlib.util, json, sys
sys.path.insert(0, sys.argv[1])
from edubotics_robot import bootstrap
bootstrap.install(with_shim=False)
print(json.dumps({"shim": any("compat_ros" in p for p in sys.path),
                  "rclpy": importlib.util.find_spec("rclpy") is not None,
                  "server": importlib.util.find_spec("physical_ai_server.daten.http_server").origin}))
"""


@pytest.mark.depsfree
def test_the_child_gets_the_server_package_and_no_ros_name():
    """``install(with_shim=False)``, the sidecar's: the server package on the path, the shim not, so ``rclpy`` cannot
    be imported."""
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", CHILD_PATH, str(ENGINE)], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["shim"] is False and report["rclpy"] is False
    assert Path(report["server"]) == SERVER_PARENT / "physical_ai_server" / "daten" / "http_server.py"


@pytest.mark.depsfree
def test_the_child_watches_the_tier_it_was_given(monkeypatch):
    """``child_main`` takes ``--parent-pid <n>`` off its command line, watches that pid on POSIX (a child that read its
    parent only once it ran would take the re-parented one for its tier, had the tier died in the meantime) and hands
    the rest to ``http_server.main``; on Windows it starts no watch (the Job ends the child there). On POSIX it
    restores Python's own SIGINT handler first: a SIGINT the tier ignored (a job a non-interactive shell put in the
    background) is ignored in the child too, and the watch's interrupt would then do nothing. Before all of it, the
    certificate store of its calls to the Hub."""
    watched, served = [], []
    monkeypatch.setattr(sidecar.net_trust, "trust_the_system_store", lambda: served.append("the store"))
    monkeypatch.setattr(sidecar, "_watch_parent", watched.append)
    monkeypatch.setattr(bootstrap, "install", lambda with_shim=True: None)
    monkeypatch.setattr(http_server, "main", lambda argv: served.append(argv) or 0)
    inherited = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        assert sidecar.child_main(["--parent-pid", "424242", *sidecar.CHILD_ARGS]) == 0
        handler = signal.getsignal(signal.SIGINT)
    finally:
        signal.signal(signal.SIGINT, inherited)
    assert served == ["the store", list(sidecar.CHILD_ARGS)]
    if os.name == "posix":
        assert _wait(lambda: watched == [424242], EVENT_BOUND_S), watched
        assert handler is signal.default_int_handler
    else:
        time.sleep(0.2)
        assert watched == [] and handler is signal.SIG_IGN


@pytest.mark.stack
def test_the_product_command_line_reaches_the_sidecars_main(product_python):
    """``python -X utf8 -I -m edubotics_robot.sidecar …`` on an interpreter whose path the product made resolves
    the module, puts the server package on the path and runs ``http_server.main``: given no usable secret it
    refuses in English with exit 2, before any heavy import."""
    argv = sidecar.child_argv()
    argv[argv.index(spawn.python_argv()[0])] = str(product_python)
    result = subprocess.run(argv, input="no secret\n", capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        "[daten-sidecar] refusing to start: --native needs the internal secret as the first line of stdin (43 to 128 "
        "characters of A-Z, a-z, 0-9, - and _)"]


# ── the lifecycle on the real robot tier ─────────────────────────────────────────────────────────────────────

# The sidecar child: today's ``child_main`` after one redirection (the link-token secret's directory, to a temp path
# native mode never uses: the tier hands the secret on stdin, E2E-14) and one report on stderr, which the supervisor
# puts into the tier's log.
SIDECAR_CHILD = """
import importlib.util, json, os, sys
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
engine = sys.argv.pop(1)
secret_dir = sys.argv.pop(1)
sys.path.insert(0, engine)
from edubotics_robot import bootstrap, sidecar
bootstrap.install(with_shim=False)
from physical_ai_server.daten import link_tokens
link_tokens.load_or_create_secret.__defaults__ = (secret_dir,)
import huggingface_hub.constants as constants
report = {"telemetry_off": constants.HF_HUB_DISABLE_TELEMETRY, "hf_home": constants.HF_HOME,
          "no_implicit_token": constants.HF_HUB_DISABLE_IMPLICIT_TOKEN,
          "rclpy": importlib.util.find_spec("rclpy") is not None, "nice": os.getpriority(os.PRIO_PROCESS, 0) if hasattr(os, "getpriority") else None}
print("@@sidecar@@ " + json.dumps(report), file=sys.stderr, flush=True)
sys.exit(sidecar.child_main(sys.argv[1:]))
"""

# The tier's ``main()`` with that child and a report of every sidecar start (its pid).
LIFECYCLE_DRIVER = product_path.CODE + """
import json, sys
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
engine = sys.argv.pop(1)
secret_dir = sys.argv.pop(1)
if sys.argv.pop(1) == "ignore_sigint":    # as a non-interactive shell starts a job in the background
    import signal
    signal.signal(signal.SIGINT, signal.SIG_IGN)
from edubotics_proc import spawn
from edubotics_robot import __main__ as tier, sidecar
SIDECAR_CHILD = %(child)r
real_child_argv = sidecar.child_argv
def child_argv():                         # the real command line, the test child in place of ``-m <module>``
    argv = real_child_argv()
    at = argv.index("-m")
    return argv[:at] + ["-c", SIDECAR_CHILD, engine, secret_dir] + argv[at + 2:]
sidecar.child_argv = child_argv
real_spawn_child = spawn.spawn_child
def reporting_spawn_child(argv, **kwargs):
    child = real_spawn_child(argv, **kwargs)
    if SIDECAR_CHILD in argv:
        sys.stdout.write(%(mark)r + json.dumps({"spawned": child.pid}) + "\\n")
        sys.stdout.flush()
    return child
spawn.spawn_child = reporting_spawn_child
sys.exit(tier.main(sys.argv[1:]))
""" % {"child": SIDECAR_CHILD, "mark": MARK}


class LiveTier:
    """The real robot tier with the real sidecar, started as the station will: its events, its output and the pid
    of every sidecar it started, as they arrive."""

    def __init__(self, tmp_path: Path, sigint: str = "keep_sigint", secret=INTERNAL) -> None:
        self.parent, child_end = channel.pair()
        argv = spawn.python_argv("-c", LIFECYCLE_DRIVER, str(ENGINE), str(tmp_path / "daten-secret"), sigint,
                                 "--control", str(child_end.number))
        self.started = time.monotonic()
        self.env = tier_environment(tmp_path)
        self.process = spawn.spawn_child(argv, inherit_handles=[child_end.number], env=self.env,
                                         stdin_lines=() if secret is None else [secret])
        child_end.close()
        self.events, self.stdout, self.stderr = [], [], []
        self._changed = threading.Condition()
        self._threads = [threading.Thread(target=self._receive, daemon=True)]
        self._threads += [threading.Thread(target=self._pump, args=(stream, lines), daemon=True)
                          for stream, lines in ((self.process.stdout, self.stdout), (self.process.stderr, self.stderr))]
        for thread in self._threads:
            thread.start()

    def _receive(self) -> None:
        while True:
            try:
                event = self.parent.receive(0.5)
            except (EOFError, OSError):
                return
            if event is not None:
                with self._changed:
                    self.events.append((time.monotonic(), event))
                    self._changed.notify_all()

    def _pump(self, stream, lines) -> None:
        """Each line without its end: ``\\n``, or the ``\\r\\n`` of a Windows text-mode stream."""
        for raw in iter(stream.readline, b""):
            with self._changed:
                lines.append(raw.decode("utf-8", "replace").removesuffix("\n").removesuffix("\r"))
                self._changed.notify_all()

    def wait(self, predicate, timeout_s: float) -> bool:
        with self._changed:
            return self._changed.wait_for(predicate, timeout_s)

    def ports(self) -> list:
        return [(at, e) for at, e in self.events if e["event"] == "port"]

    def spawned(self) -> list:
        return [json.loads(line[len(MARK):])["spawned"] for line in self.stdout if line.startswith(MARK)]

    def wait_ports(self, count: int, timeout_s: float) -> list:
        assert self.wait(lambda: len(self.ports()) >= count, timeout_s), \
            f"{len(self.ports())} port events, wanted {count}: {self.events}\n" + self.tail()
        return self.ports()

    def stop(self) -> float:
        since = time.monotonic()
        self.parent.send("shutdown")
        try:
            self.process.wait(CHILD_TIMEOUT_S)
        finally:
            self.kill()
        return time.monotonic() - since

    def kill(self) -> None:
        if self.process.poll() is None:
            family.end(self.process.pid)         # with the node's own worker, which outlives it on POSIX
            self.process.wait(CHILD_TIMEOUT_S)
        for thread in self._threads[1:]:
            thread.join(CHILD_TIMEOUT_S)
        self.process.stdout.close()
        self.process.stderr.close()
        self.parent.close()

    def tail(self) -> str:
        return "\n".join(self.stderr[-60:])


def _sidecar_report(tier: LiveTier) -> dict:
    found = [line for line in tier.stderr if "@@sidecar@@ " in line]
    return json.loads(found[0].split("@@sidecar@@ ", 1)[1]) if found else {}


def _health(port: int, header: bool) -> int:
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("GET", "/daten-api/v1/health", headers={"X-EduBotics-Internal": INTERNAL} if header else {})
        return conn.getresponse().status
    finally:
        conn.close()


@pytest.fixture(scope="module")
def respawned(tmp_path_factory):
    """A boot (``ready`` and ``port {daten, n}``), the listeners, one kill and its respawn, then ``shutdown`` with a
    sidecar running."""
    import psutil

    tier = LiveTier(tmp_path_factory.mktemp("respawned"))
    try:
        assert tier.wait(lambda: any(e["event"] == "ready" for _, e in tier.events) and tier.ports(), START_BUDGET_S), \
            tier.tail()
        record = {"first": tier.ports()[0][1], "hf_home": tier.env["HF_HOME"],
                  "internal_port": [e for _, e in tier.events if e["event"] == "ready"][0]["internal_port"]}
        port = record["first"]["port"]
        record["health"] = (_health(port, True), _health(port, False))
        pids = [tier.process.pid, tier.spawned()[-1]]
        record["listening"] = sorted({f"{c.laddr.ip}:{c.laddr.port}" for pid in pids
                                      for c in psutil.Process(pid).net_connections(kind="inet")
                                      if c.status == psutil.CONN_LISTEN})
        record["lan"] = []
        for name, addresses in psutil.net_if_addrs().items():
            for address in addresses:
                if address.family in (socket.AF_INET, socket.AF_INET6) and address.address.split("%")[0] \
                        not in ("127.0.0.1", "::1") and not address.address.startswith("fe80"):
                    for listener in (port, record["internal_port"]):
                        try:
                            socket.create_connection((address.address.split("%")[0], listener), timeout=5).close()
                            record["lan"].append((address.address, listener, "connected"))
                        except OSError:
                            record["lan"].append((address.address, listener, "refused"))
        assert tier.wait(lambda: len(tier.spawned()) == 1, CHILD_TIMEOUT_S), tier.tail()
        killed_pid = tier.spawned()[-1]
        killed = time.monotonic()
        psutil.Process(killed_pid).kill()
        assert tier.wait(lambda: len(tier.spawned()) == 2, CHILD_TIMEOUT_S), tier.tail()
        record["spawn_s"] = time.monotonic() - killed
        ports = tier.wait_ports(3, CHILD_TIMEOUT_S)
        record.update(null=ports[1][1], null_s=ports[1][0] - killed, back=ports[2][1], back_s=ports[2][0] - killed,
                      killed_alive=psutil.pid_exists(killed_pid) and
                      psutil.Process(killed_pid).status() != psutil.STATUS_ZOMBIE)
        record["health_back"] = _health(ports[2][1]["port"], True)
        record["running_at_stop"] = [pid for pid in tier.spawned() if psutil.pid_exists(pid)]
        record["stop_s"] = tier.stop()
        record["returncode"] = tier.process.returncode
        record["alive_after"] = [pid for pid in tier.spawned() if psutil.pid_exists(pid)
                                 and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE]
        try:
            socket.create_connection(("127.0.0.1", record["back"]["port"]), timeout=5).close()
            record["port_after"] = "connected"
        except OSError:
            record["port_after"] = "refused"
        record["report"] = _sidecar_report(tier)
        record["stderr"] = list(tier.stderr)
        return record
    finally:
        tier.kill()


@pytest.mark.stack
def test_a_killed_sidecar_is_back_after_the_respawn_delay(respawned, record_property):
    """Acceptance (5): the station's stand-in receives ``port {daten, n}``; killing the sidecar gives
    ``port {daten, null}`` at once, the next sidecar starts ``RESPAWN_DELAY_S`` after the exit, never earlier, and
    its new port follows its own start and serves ``/health`` behind the header. The spec's „within 3 s" is that
    delay plus the start (2.23-2.29 s here); a start runs longer on a slower machine, so the two are held apart, each to
    its own bound."""
    first = respawned["first"]
    record_property("null_s", round(respawned["null_s"], 3))
    record_property("back_s", round(respawned["back_s"], 3))
    record_property("start_s", round(respawned["back_s"] - respawned["spawn_s"], 3))
    assert first["name"] == "daten" and first["code"] is None and first["port"] not in (None, 0, 8095)
    assert respawned["health"] == (200, 404)
    assert respawned["null"] == {"event": "port", "name": "daten", "port": None, "code": None}
    assert respawned["null_s"] <= EVENT_BOUND_S
    assert respawned["back"]["port"] not in (None, 0, 8095) and respawned["back"]["code"] is None
    assert sidecar.RESPAWN_DELAY_S <= respawned["spawn_s"] <= sidecar.RESPAWN_DELAY_S + SPAWN_SLACK_S
    assert respawned["back_s"] - respawned["spawn_s"] <= SIDECAR_START_BOUND_S
    assert respawned["health_back"] == 200 and respawned["killed_alive"] is False


@pytest.mark.stack
def test_the_tiers_shutdown_leaves_no_sidecar_process(respawned):
    """Acceptance (5): ``shutdown`` of the tier, with a sidecar running, ends it: no sidecar process is left and its
    port is refused; the tier exits 0 within its stop budget."""
    assert respawned["returncode"] == 0, "\n".join(respawned["stderr"][-60:])
    assert respawned["stop_s"] <= STOP_BUDGET_S
    assert len(respawned["running_at_stop"]) == 1
    assert respawned["port_after"] == "refused"
    assert respawned["alive_after"] == []


@pytest.mark.stack
def test_the_sidecar_inherits_the_hf_variables(respawned):
    """Acceptance (6): the sidecar runs in the environment the station handed the tier, so huggingface_hub reads
    its three variables from it (it reads them once, at its import); no ROS name is
    importable there."""
    report = respawned["report"]
    assert report["telemetry_off"] is True and report["no_implicit_token"] is True
    assert report["hf_home"] == respawned["hf_home"]
    assert report["rclpy"] is False
    assert report["nice"] == (None if sys.platform == "win32" else ten_behind())


@pytest.mark.stack
def test_no_listener_is_bound_beyond_loopback(respawned):
    """Acceptance (7): the tier listens exactly on its internal HTTP server's port (C4-06) and the sidecar on its
    own, both on 127.0.0.1, and both ports are refused at every other address of this machine."""
    ports = {respawned["first"]["port"], respawned["internal_port"]}
    assert len(ports) == 2 and None not in ports
    assert respawned["listening"] == sorted(f"127.0.0.1:{port}" for port in ports)
    assert all(outcome == "refused" for *_, outcome in respawned["lan"]), respawned["lan"]


@pytest.fixture(scope="module")
def paused(tmp_path_factory):
    """Three kills inside a minute, the pause, ``shutdown`` during it. The kills wait for the tier's ``ready``: a stop
    sent before it lands only at the node's ``rclpy.init()`` and so measured the boot (5.5 s on Windows)."""
    import psutil

    tier = LiveTier(tmp_path_factory.mktemp("paused"))
    try:
        record = {"spawned": [], "ports": []}
        assert tier.wait(lambda: any(e["event"] == "ready" for _, e in tier.events) and tier.ports(), START_BUDGET_S), \
            tier.tail()
        for kill in range(3):
            ports = tier.wait_ports(1 + 2 * kill, CHILD_TIMEOUT_S)
            assert ports[-1][1]["port"] is not None, tier.tail()
            assert tier.wait(lambda: len(tier.spawned()) == kill + 1, CHILD_TIMEOUT_S), tier.tail()
            psutil.Process(tier.spawned()[-1]).kill()
            tier.wait_ports(2 + 2 * kill, CHILD_TIMEOUT_S)
        third_exit = time.monotonic()
        tier.wait(lambda: False, 3 * 2.6)                                 # three respawns' worth (2.6 s each)
        record["ports"] = [e for _, e in tier.ports()]
        record["observed_s"] = time.monotonic() - third_exit
        record["spawned"] = tier.spawned()
        record["stop_s"] = tier.stop()
        record["returncode"] = tier.process.returncode
        record["alive_after"] = [pid for pid in tier.spawned() if psutil.pid_exists(pid)
                                 and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE]
        record["stderr"] = list(tier.stderr)
        return record
    finally:
        tier.kill()


@pytest.mark.stack
def test_three_kills_inside_a_minute_pause_with_one_fehler_line(paused):
    """Acceptance (5): three kills inside 60 s give the pause - no new port while it lasts (watched for three
    respawns' worth of time) - and exactly one ``[FEHLER]`` line, the German sentence; ``shutdown`` during the pause
    ends the tier at once and leaves no sidecar."""
    assert paused["returncode"] == 0, "\n".join(paused["stderr"][-60:])
    assert paused["stop_s"] <= STOP_BUDGET_S
    assert paused["alive_after"] == []
    fehler = [line for line in paused["stderr"] if "[FEHLER]" in line]
    assert [e["port"] is None for e in paused["ports"]] == [False, True, False, True, False, True]
    assert len(paused["spawned"]) == 3
    assert fehler == [f"[ERROR] [edubotics_robot]: [FEHLER] {texts_de.SIDECAR_PAUSED_DE}"]


@pytest.fixture(scope="module")
def orphaned(tmp_path_factory):
    """The tier killed hard (SIGKILL; ``TerminateProcess`` on Windows) while its sidecar serves: how long the
    sidecar outlives it. The tier ignores SIGINT, as a job a non-interactive shell put in the background does, and
    its sidecar inherits that: the harder case for the watch. The tier's other children - the node's HF worker and
    its resource tracker - outlive it on POSIX and hold its output pipes open: they are ended by pid afterwards, and
    how many outlived it is recorded. On Windows the HF worker is in the tier's Job and ends with it."""
    import psutil

    def running(pid):
        try:
            return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False

    tier = LiveTier(tmp_path_factory.mktemp("orphaned"), sigint="ignore_sigint")
    others = []
    try:
        assert tier.wait(lambda: any(e["event"] == "ready" for _, e in tier.events) and tier.ports(), START_BUDGET_S), \
            tier.tail()
        assert tier.wait(lambda: tier.spawned(), CHILD_TIMEOUT_S), tier.tail()
        pids = tier.spawned()
        others = [c.pid for c in psutil.Process(tier.process.pid).children(recursive=True) if c.pid not in pids]
        killed = time.monotonic()
        psutil.Process(tier.process.pid).kill()
        tier.process.wait(CHILD_TIMEOUT_S)
        assert _wait(lambda: not [pid for pid in pids if running(pid)], ORPHAN_BOUND_S, poll_s=0.05), \
            [(pid, running(pid)) for pid in pids]
        return {"gone_s": time.monotonic() - killed, "first": tier.ports()[0][1],
                "others_alive": len([pid for pid in others if running(pid)])}
    finally:
        for pid in tier.spawned() + others:
            if running(pid):
                psutil.Process(pid).kill()
        tier.kill()


@pytest.mark.stack
def test_a_tier_killed_hard_takes_its_sidecar_along(orphaned, record_property):
    """The conductor's decision (2026-12-14): on POSIX the sidecar's parent watch ends it once its tier is gone (no
    stop ran); on Windows the tier's kill-on-close Job does. Before the bound ``ORPHAN_BOUND_S`` (the fixture fails
    past it)."""
    record_property("gone_s", round(orphaned["gone_s"], 3))
    record_property("others_alive", orphaned["others_alive"])
    assert orphaned["gone_s"] <= ORPHAN_BOUND_S
    assert orphaned["first"]["port"] is not None                         # it really served when the tier died
    if sys.platform == "win32":
        assert orphaned["others_alive"] == 0


@pytest.mark.stack
def test_the_secret_appears_in_no_line_of_the_tier(respawned, paused):
    """Finding 3 on the real tier: neither the tier's lines nor the sidecar's (forwarded into them) hold the
    internal secret, through a respawn and a crash loop."""
    assert not [line for line in respawned["stderr"] + paused["stderr"] if INTERNAL in line]


REFUSAL = ("edubotics_robot: refusing to start: the parent did not hand over the internal secret on stdin (no internal "
           "secret (43 to 128 characters of base64url) as the first line of stdin)")


@pytest.mark.stack
@pytest.mark.parametrize("secret", [None, INTERNAL + "!", INTERNAL + "\rjunk", "\u00e9" + INTERNAL[1:]],
                         ids=["none", "one_more_character", "cr_inside", "not_ascii"])
def test_a_missing_or_malformed_secret_starts_no_sidecar(tmp_path, secret):
    """The tier is fail-closed (the conductor's decision of 2026-12-14, built with C4-06): without one well-formed
    line of secret on its stdin it exits 2 before its boot - no sidecar started, no port reported - and its one line
    of refusal quotes nothing of what it read."""
    tier = LiveTier(tmp_path, secret=secret)
    try:
        assert tier.process.wait(START_BUDGET_S) == 2, tier.tail()
    finally:
        tier.kill()
    assert tier.spawned() == [] and tier.ports() == []
    assert tier.stderr == [REFUSAL], tier.tail()
    assert not [line for line in tier.stdout + tier.stderr if INTERNAL[4:] in line]


@pytest.mark.depsfree
def test_the_test_children_write_windows_line_ends():
    """The line-end rule for this file's children whose output a reader takes (``test_robot_tier_boot.py``'s
    ``WINDOWS_LINE_ENDS``)."""
    from test_robot_tier_boot import WINDOWS_LINE_ENDS

    for script in (FAKE_CHILD, SIDECAR_CHILD, LIFECYCLE_DRIVER, SEQUENCE_CHILD, LATE_READY_CHILD, ORPHAN_CHILD,
                   MISSING_MODULE_CHILD):
        assert WINDOWS_LINE_ENDS in script
