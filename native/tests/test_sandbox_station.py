# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The broker as the station starts it: a process of its own, the control channel, the two folders it can find itself in
(spec C, C6-03).

``Station`` is the contract. It does with the broker exactly what ``edubotics_station/supervisor.py`` does
(``_start_sandbox``), and nothing else is said between the two; the last test is that supervisor itself.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402
import station_rig  # noqa: E402
from sandbox_rig import RUN_S, WINDOWS, product  # noqa: E402
from test_sandbox_next_program import ALL_IS_WELL, shuts, what_it_shut, what_the_next_ones_meet  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401  (a fixture)

from edubotics_proc import channel, sandbox, spawn  # noqa: E402
from edubotics_sandbox import self_test, texts_de, win_acl, win_spawn  # noqa: E402
from edubotics_station import kit_state, policy, ports, robot_env, supervisor  # noqa: E402

# Two self-tests, each with a Python and a Java program, on a runner with two cores behind a scanner.
JUDGED_WITHIN_S = 4 * self_test.TRIAL_S


class Station:
    """One start of the broker."""

    def __init__(self, python, runtime, address: str) -> None:
        self.address = address
        self.control, theirs = channel.pair()
        environment = dict(os.environ, **{product.code_transport.CONTROL_PIPE_ENV: address})
        command = sandbox.broker_argv(theirs.number, runtime)
        command[0] = str(python)             # an interpreter that knows the app's import roots, as the station's own does
        self.process = spawn.spawn_child(command, inherit_handles=[theirs.number], env=environment)
        theirs.close()
        self.log: list = []
        for stream in (self.process.stdout, self.process.stderr):
            threading.Thread(target=self._pump, args=(stream,), daemon=True).start()

    def _pump(self, stream) -> None:
        self.log.extend(line.decode("utf-8", "replace").rstrip() for line in stream)

    def hears(self) -> dict:
        event = self.control.receive(JUDGED_WITHIN_S)
        assert event is not None, self.log
        return event

    def end(self) -> int:
        try:
            return self.process.wait(RUN_S)
        except subprocess.TimeoutExpired:
            self.process.kill()
            raise AssertionError(f"the broker does not end: {self.log}") from None


@pytest.fixture
def station(product_python):  # noqa: F811
    """Starts brokers and leaves none behind."""
    started = []

    def start(runtime, address=None) -> Station:
        if WINDOWS:
            sandbox_rig.granted_window_station()
        started.append(Station(product_python, runtime, address or "\\\\.\\pipe\\edubotics-test-" + secrets.token_hex(16)))
        return started[-1]
    yield start
    for one in started:
        with contextlib.suppress(OSError):
            one.process.kill()
        one.process.wait(RUN_S)
        with contextlib.suppress(OSError):
            one.control.close()


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="there it can run; the refusal is test_a_pc_that_lets_no_container_read_the_app's")
def test_a_broker_that_cannot_run_says_so_once_and_ends(station, tmp_path):
    broker = station(tmp_path)
    assert broker.hears() == {"event": "unavailable", "reason": "platform", "message": texts_de.NOT_SAFE_DE,
                              "detail": "the sandbox is Windows' own"}
    assert broker.end() == sandbox.EXIT_UNAVAILABLE
    with pytest.raises(EOFError):
        broker.control.receive(RUN_S)


@pytest.mark.depsfree
@pytest.mark.parametrize("error, named", [
    (OSError(5, "CreateAppContainerProfile failed"), "CreateAppContainerProfile"),
    (OSError(22, "embedded null character", "Mappings\\Children\\ein\0name"), "Children\\\\ein\\x00name")])
def test_a_pc_that_gives_no_container_is_said_and_the_broker_stood_behind_the_engine_before(monkeypatch, error, named):
    """``main`` on a Windows that refuses the container (a policy), or where a place of its registry does not close: the
    student is told to call the IT, and the log says why. What the broker does before is little, but it is the
    first thing it does: reading an endless output at the engine's own priority costs the arm its 30 Hz (spike S3)."""
    did: list = []

    def refuse():
        did.append("asks for the container")
        raise error
    said: list = []
    said_all = threading.Event()
    control = types.SimpleNamespace(send=lambda event, **fields: (said.append((event, fields)), said_all.set()))
    monkeypatch.setenv(product.code_transport.CONTROL_PIPE_ENV, "\\\\.\\pipe\\x")
    monkeypatch.setattr(product, "sys", types.SimpleNamespace(platform="win32", stderr=sys.stderr))
    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(
        SetErrorMode=lambda mode: did.append("shows no dialog"), SEM_FAILCRITICALERRORS=1, SEM_NOGPFAULTERRORBOX=2,
        SEM_NOOPENFILEERRORBOX=0x8000))
    monkeypatch.setattr(product.channel.Channel, "from_handle", lambda number: control)
    monkeypatch.setattr(win_spawn, "step_back", lambda: did.append("steps back"))
    monkeypatch.setattr(win_spawn, "open_container", refuse)
    monkeypatch.setattr(product.Broker, "bind", lambda self: did.append("takes its pipe"))
    refused: dict = {}
    monkeypatch.setattr(product.Broker, "serve_forever", lambda self: (self._stopping.wait(30.0), refused.update(self.off)))
    control.lines = lambda: [said_all.wait(30.0), b'{"event": "shutdown"}'][1:]
    assert product.main(["--control", "0", "--runtime", "x"]) == 0
    [(event, fields)] = said
    assert refused == {"python": texts_de.NOT_SAFE_DE, "java": texts_de.NOT_SAFE_DE}
    assert (event, fields["reason"]) == ("unavailable", "container") and named in fields["detail"]
    assert fields["message"] == texts_de.NOT_SAFE_DE
    assert did == ["shows no dialog", "steps back", "asks for the container", "takes its pipe"], "it stays and says so to each"


@pytest.mark.depsfree
def test_the_brokers_module_is_found_by_the_command_line_the_station_uses():
    assert sandbox.broker_argv(7, Path("C:/app/sandbox"))[1:] == [
        "-X", "utf8", "-I", "-m", "edubotics_sandbox.broker", "--control", "7", "--runtime", str(Path("C:/app/sandbox"))]


@pytest.mark.depsfree
def test_the_containers_sid_follows_from_its_name(monkeypatch):
    """The pair is Windows' own: what it gave the spike's container on GitHub's machine (sandbox run 48890633999). The
    robot tier gets the SID before any broker runs, so it is calculated; the escape matrix holds it to the token's."""
    monkeypatch.setattr(sandbox, "CONTAINER_NAME", "EduBotics.Spike.Sandbox")
    assert sandbox.package_sid() == (
        "S-1-15-2-989179720-97709072-3937194476-2192460978-738080927-753778374-1372690867")


# ── Windows ────────────────────────────────────────────────────────────────

def _run(*command) -> str:
    done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@pytest.fixture
def installed_for_all():
    """A copy of the sandbox's folder as the per-machine installer leaves it under Program Files, for an account that may
    read it and change nothing, its access list included (OWNER RIGHTS takes the maker's own right to that away). Without
    ALL APPLICATION PACKAGES, which a hardened PC takes off."""
    folders = []

    def make(granted: bool, parts=("python", "runner", "jdk")) -> Path:
        folder = Path(tempfile.mkdtemp(prefix="Program Files ", dir=os.environ["LOCALAPPDATA"]))
        folders.append(folder)
        for part in parts:
            shutil.copytree(sandbox_rig.windows_runtime() / part, folder / "sandbox" / part)
        if granted:
            _run(sys.executable, "-X", "utf8", "-I", "-m", "edubotics_sandbox.win_acl", "--grant-runtime",
                 str(folder / "sandbox"))
        entries = ["*S-1-5-32-544:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX", "*S-1-3-4:(OI)(CI)(RX,D,DC)"]
        if granted:
            entries.append(f"*{sandbox.package_sid()}:(OI)(CI)RX")
        _run("icacls", str(folder / "sandbox"), "/inheritance:r", "/grant:r", *entries, "/Q")
        with pytest.raises(PermissionError):
            win_acl.grant_runtime(sandbox.package_sid(), folder / "sandbox")
        return folder / "sandbox"
    yield make
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)


def _start(address: str, code: str):
    """A program over the control pipe of a broker in another process; the connection that is its life."""
    listener, pipe = product.code_transport.listen_for_run(sandbox.package_sid(), 5)
    listener.close()                         # nobody plays the robot: the program says so and goes on
    conn = product.code_transport.connect(address, 10.0)
    product.supervisor.write_frame(conn, {"ev": "start", "run_id": "w1", "token": "0" * 32, "language": "python", "files":
                                          {"main.py": code}, "breakpoints": {}, "rpc_pipe": pipe}, sandbox_rig.BYTES)
    return conn


def _lines(conn, count: int) -> list:
    said: list = []
    while len(said) < count:
        event = product.supervisor.read_frame(conn, sandbox_rig.BYTES, timeout_s=RUN_S)
        assert event is not None and event["ev"] in ("started", "stdout", "stderr"), event
        said += event["lines"] if event["ev"] == "stdout" else []
    return said


def _alive(pid: int) -> bool:
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(0x00100000, 0, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102
    finally:
        kernel32.CloseHandle(handle)


def _all_gone(pids: list, seconds: float = 10.0) -> bool:
    end = time.monotonic() + seconds
    while any(map(_alive, pids)) and time.monotonic() < end:
        time.sleep(0.02)
    return not any(map(_alive, pids))


STAYS = ("import os, subprocess, sys, time\nchild = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
         "print(os.getpid())\nprint(child.pid)\ntime.sleep(600)\n")


@pytest.mark.windows
def test_a_pc_that_lets_no_container_read_the_app_runs_no_program(station, installed_for_all, record_property):
    """The per-machine folder without the installer's entry: the container cannot read it, and this account may not change
    that. Nothing is tried instead; the broker stays and refuses each program with the same sentence, which Blockly never
    meets."""
    broker = station(installed_for_all(granted=False, parts=("python", "runner")))
    event = broker.hears()
    record_property("unavailable", json.dumps(event))
    assert event["event"] == "unavailable" and event["reason"] == "broken" and event["detail"].startswith("python: "), event
    assert event["message"] == texts_de.BROKEN_DE.format(broken="Python- und Java-Programme", works="Blöcke")
    conn = _start(broker.address, "print(1)\n")
    assert _lines(conn, 1) == [event["message"]]
    conn.close()


@pytest.mark.windows
def test_the_installers_entry_is_enough_for_every_account(station, installed_for_all, record_property):
    """The same folder with it. Then „shutdown" ends the broker, the program and what the program started."""
    began = time.monotonic()
    broker = station(installed_for_all(granted=True))
    assert broker.hears() == {"event": "ready", "message": ""}, broker.log
    record_property("seconds_until_ready", round(time.monotonic() - began, 2))
    conn = _start(broker.address, STAYS)
    pids = [int(line) for line in _lines(conn, 2)]
    assert all(map(_alive, pids))
    asked = time.monotonic()
    broker.control.send("shutdown")
    assert broker.end() == 0, broker.log
    record_property("seconds_until_ended", round(time.monotonic() - asked, 2))
    assert _all_gone(pids) and not [name for name in os.listdir(win_spawn.open_container().folder) if len(name) == 8]
    conn.close()


@pytest.mark.windows
def test_a_program_that_prints_without_end_leaves_the_robots_clock_alone(station, record_property):
    """The broker reads all of it and passes on a little. It is outside the program's job and its share of the processors."""
    import ctypes

    broker = station(sandbox_rig.windows_runtime())
    assert broker.hears() == {"event": "ready", "message": ""}, broker.log
    assert ctypes.WinDLL("kernel32").GetPriorityClass(ctypes.c_void_p(int(broker.process._handle))) == 0x4000
    conn = _start(broker.address, "print('da')\nwhile True:\n    print('x' * 200)\n")
    _lines(conn, 1)
    over, came = threading.Event(), []

    def listen() -> None:
        with contextlib.suppress(OSError, product.supervisor.FrameError):
            while not over.is_set() and (event := product.supervisor.read_frame(conn, sandbox_rig.BYTES, timeout_s=RUN_S)):
                came.append(event)
    threading.Thread(target=listen, daemon=True).start()
    late = sandbox_rig.lateness_ms(8.0)
    over.set()
    conn.close()
    lines = sum(len(event.get("lines", ())) for event in came)
    record_property("lines_passed_on_meanwhile", lines)
    assert lines > 100 and "exited" not in [event["ev"] for event in came], "it printed all the while"
    p99 = late[int(len(late) * 0.99)]
    record_property("clock_late_ms_beside_an_endless_output", f"p99 {p99:.2f}, max {late[-1]:.2f}, {len(late)} beats")
    assert p99 < sandbox_rig.CLOCK_BAR_MS


@pytest.mark.windows
def test_a_program_that_shuts_the_containers_folders_takes_nothing_from_the_next(station, record_property):
    """With the broker in a process of its own, as in the app (test_sandbox_next_program.py has the whole list)."""
    broker = station(sandbox_rig.windows_runtime())
    assert broker.hears() == {"event": "ready", "message": ""}, broker.log
    account = types.SimpleNamespace(container=win_spawn.Container(sandbox.package_sid(), ""),
                                    connect=lambda: product.code_transport.connect(broker.address, 10.0))

    def run(text: str, language: str = "python"):
        return sandbox_rig.Program(account, {"main.py" if language == "python" else "Main.java": text}, language).wait()
    record_property("what_windows_let_it_do", what_it_shut(run(shuts())))
    assert what_the_next_ones_meet(run) == ALL_IS_WELL, broker.log


@pytest.mark.windows
@pytest.mark.parametrize("place", ["installed for everybody", "one user's, Ayşe Łukasz Жанна", "the stage"])
def test_a_broker_serves_both_languages_however_often_it_starts(station, installed_for_all, place):
    """What the app does at every „Umgebung starten", from each place its folder can lie in."""
    odd = Path(os.environ["LOCALAPPDATA"], "Ayşe Łukasz Жанна")
    try:
        if place == "installed for everybody":
            runtime = installed_for_all(granted=True)
        elif place == "the stage":
            runtime = sandbox_rig.windows_runtime()
        else:
            runtime = shutil.copytree(sandbox_rig.windows_runtime(), odd)
        for _ in range(3):
            broker = station(runtime)
            assert broker.hears() == {"event": "ready", "message": ""}, broker.log
            broker.control.send("shutdown")
            assert broker.end() == 0, broker.log
    finally:
        shutil.rmtree(odd, ignore_errors=True)


@pytest.mark.windows
def test_a_broker_that_dies_takes_every_program_with_it(station, record_property):
    """Its end closes the one handle of the job. A broker that finds its pipe's name taken says so and ends; one with a name
    of its own runs."""
    runtime = sandbox_rig.windows_runtime()
    broker = station(runtime)
    assert broker.hears() == {"event": "ready", "message": ""}, broker.log
    conn = _start(broker.address, STAYS)
    pids = [int(line) for line in _lines(conn, 2)]
    killed = time.monotonic()
    broker.process.kill()
    assert _all_gone(pids)
    record_property("seconds_until_all_gone", round(time.monotonic() - killed, 3))
    conn.close()
    transport = product.code_transport
    descriptor = transport.CONTROL_PIPE_SDDL.format(user=transport.current_user_sid())
    with contextlib.closing(transport.PipeListener(broker.address, descriptor, 1)):
        same_name = station(runtime, broker.address)
        event = same_name.hears()
        assert (event["event"], event.get("reason")) == ("unavailable", "control_pipe"), event
        assert same_name.end() == sandbox.EXIT_UNAVAILABLE
    successor = station(runtime)
    assert successor.hears() == {"event": "ready", "message": ""}, successor.log
    successor.control.close()                # the station is gone
    assert successor.end() == 0, successor.log


@pytest.mark.windows
def test_the_stations_own_start_serves_every_program_and_its_stop_leaves_none(
        tmp_path, monkeypatch, product_python, record_property):  # noqa: F811
    """The app's own way, twice: its supervisor, the environment it makes for a start (``robot_env.Place``), the broker
    beside a tier that is a stand-in; the programs come over the pipe that environment names, as the tier's do. „Stoppen"
    in the middle of one leaves nothing of it, and the broker of the next start serves like the first."""
    monkeypatch.setattr(policy, "long_paths", lambda: True)             # a test's own folder has a long name
    monkeypatch.setattr(supervisor, "SANDBOX_FOLDER", sandbox_rig.windows_runtime())
    sandbox_rig.granted_window_station()
    environments, start, argv = [], supervisor.Supervisor._start_sandbox, sandbox.broker_argv
    monkeypatch.setattr(supervisor.Supervisor, "_start_sandbox",
                        lambda self, environment: (environments.append(environment), start(self, environment)))
    place = robot_env.Place(tmp_path / "root", tmp_path / "root" / "settings.json", kit_state.KitState(
        tmp_path / "kit", False, policy.Account(ports.user_sid(), ports.account_name())))
    with station_rig.Rig(tmp_path, place=place, broker=lambda *given: [str(product_python), *argv(*given)[1:]]) as rig:
        for number in range(2):
            began = time.monotonic()
            rig.up()
            while rig.supervisor.sandbox != {"event": "ready", "message": ""}:
                assert time.monotonic() - began < JUDGED_WITHIN_S, (rig.supervisor.sandbox, rig.files())
                time.sleep(0.05)
            record_property(f"seconds_until_ready_{number}", round(time.monotonic() - began, 2))
            address = environments[-1][product.code_transport.CONTROL_PIPE_ENV]
            account = types.SimpleNamespace(
                container=win_spawn.Container(environments[-1][product.code_transport.PACKAGE_SID_ENV], ""),
                connect=lambda address=address: product.code_transport.connect(address, 10.0))

            def run(text: str, language: str = "python", account=account):
                return sandbox_rig.Program(account, {"main.py" if language == "python" else "Main.java": text}, language).wait()
            assert what_the_next_ones_meet(run) == ALL_IS_WELL, rig.files()
            conn = _start(address, STAYS)
            pids = [int(line) for line in _lines(conn, 2)]
            assert all(map(_alive, pids))
            assert rig.ask("stop").outcome == supervisor.STOPPED
            assert _all_gone(pids), "a student's program outlived the environment"
            conn.close()
    assert len({one[product.code_transport.CONTROL_PIPE_ENV] for one in environments}) == 2, "a new name for every start"
