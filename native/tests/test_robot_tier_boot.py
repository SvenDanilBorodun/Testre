# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier boots: today's node on the compatibility runtime, no arm, no camera (spec C, C4-05).

Every case starts the tier as the station will, through ``spawn_child`` with a control channel and the environment
``tier_environment`` hands it. The production command line (``python -X utf8 -I -m edubotics_robot --control <n>``)
runs through ``runpy`` exactly as ``-m`` does, because the test interpreter's path does not name ``native/engine``
(a child gets its import path in its own code); the other cases run the same ``edubotics_robot.__main__.main`` under
a test driver that adds an observer node to the tier's in-process bus, records any thread that dies, and counts the
calls of the node's ``_finalize_recording_on_shutdown`` - the second step of ``main()``'s ``finally``. Each tier gets
the internal secret on its stdin, as the station hands it (C4-06).

Acceptance (1) ``ready`` within the start budget with the internal port (C4-06) and the ingest port ``null``, and
the three node names of R12;
(2) ``/heartbeat`` at 1 Hz +- 0.15 s for 10 s, an idle ``/task/status`` tick with the V1's identity, a latched
``/edubotics/signal_status``; (3) a parameter file ``init_ros_params`` cannot use leaves the node alive and degraded
as today; (4) ``shutdown`` and the channel's end both end ``spin()``, run the ``finally`` block once and exit 0
within 5 s. Also: the refusals, a parameter file rcl refuses ending the start at ``rclpy.init``, every log line
written before the exit, no environment variable set by the tier, and the Cloud-Inferenz start shape C4-04's
verifier found (MAJOR-A).
"""

from __future__ import annotations

import ast
import contextlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import textwrap
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(ENGINE))
TOOLS = str(Path(__file__).resolve().parent / "tools")
sys.path.insert(0, TOOLS)
import asked_to_wait  # noqa: E402
from edubotics_proc import channel, spawn  # noqa: E402
import family  # noqa: E402
import product_path  # noqa: E402
import sink_report  # noqa: E402

CHILD_TIMEOUT_S = 300   # a child that imports the server package took 2.0 s on a workstation
# The tier's start to its ``ready``: 2.0-2.6 s on a workstation (macOS arm64). PROVISIONAL until the Windows leg has
# measured it (each case records ``start_s``): the product's start budget is C4-08a's supervisor's, set from the
# slowest runner at 2x its worst case.
START_BUDGET_S = 120.0
STOP_BUDGET_S = 5.0     # acceptance (4): exit 0 within 5 s after the stop when no recording is open
STOPS = asked_to_wait.tries(3)               # the worst of GitHub's 1 112 stops took 1.37 s (2026-12-24)
# A refusal came within 0.1 s: a tier that does not refuse fails at this bound instead of running on.
QUICK_BOUND_S = 60
WATCHER_BOUND_S = 10    # the fake-context watcher returned within milliseconds
HEARTBEAT_WINDOW_S = 10.0
HEARTBEAT_TOLERANCE_S = 0.15
MARK = "@@tier@@ "
V1 = "v1_studio"
R12_NAMES = ["physical_ai_server", "physical_ai_server_sensors", "physical_ai_server_studio"]
SECRET = secrets.token_urlsafe(32)      # the internal secret the station mints per start (C4-06)

IMPORT_ROOTS = REPO / "native" / "packaging" / "import_roots.py"

# The tier's ``main()`` with an observer on its bus (see the module docstring); options as JSON in argv.
DRIVER = product_path.CODE + """
import json, os, sys, threading, time
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
options = json.loads(sys.argv.pop(1))
MARK = %(mark)r
def say(**fields):
    sys.stdout.write(MARK + json.dumps(fields) + "\\n")
    sys.stdout.flush()
deaths = []
threading.excepthook = lambda args: deaths.append(f"{args.thread.name}: {args.exc_type.__name__}: {args.exc_value}")
from edubotics_robot import __main__ as tier, bootstrap
if options.get("params"):
    bootstrap.parameter_files = lambda: [options["params"]]
bootstrap.install()
from physical_ai_server import physical_ai_server as node_file
calls = {"finalize": 0}
real_finalize = node_file.PhysicalAIServer._finalize_recording_on_shutdown
def counting_finalize(self, *args, **kwargs):
    calls["finalize"] += 1
    return real_finalize(self, *args, **kwargs)
node_file.PhysicalAIServer._finalize_recording_on_shutdown = counting_finalize

asked = None                                 # what this thread asked to wait for since the stop
def held_until_the_stop(point):              # say where the boot stands, then wait for the station's stop
    global asked
    from edubotics_runtime.context import get_default_context
    say(building=point)
    end = time.monotonic() + 60
    while get_default_context().ok() and time.monotonic() < end:
        time.sleep(0.01)
    sys.path.append(options["tools"])
    from asked_to_wait import AskedToWait
    asked = AskedToWait().__enter__()

if options.get("stop_at") == "node":         # before the node's own Node.__init__: the context is down there
    real_init = node_file.PhysicalAIServer.__init__
    def held_init(self, *args, **kwargs):
        held_until_the_stop("node")
        real_init(self, *args, **kwargs)
    node_file.PhysicalAIServer.__init__ = held_init
if options.get("finally_raises"):              # the node's finally fails after the stop (the verifier's probe)
    from edubotics_runtime.errors import RCLError
    real_cleanup = node_file.PhysicalAIServer._cleanup_hf_api_worker
    def failing_cleanup(self, *args, **kwargs):
        real_cleanup(self, *args, **kwargs)
        raise (RCLError if options["finally_raises"] == "rcl" else ValueError)("a failure in the node's finally")
    node_file.PhysicalAIServer._cleanup_hf_api_worker = failing_cleanup
if options.get("stop_at") == "timer":        # the sensor snapshot timer, after the HF worker's process started
    real_create_timer = node_file.PhysicalAIServer.create_timer
    def held_create_timer(self, period, callback, *args, **kwargs):
        if getattr(callback, "__name__", "") == "_sensor_snapshot_timer_callback":
            held_until_the_stop("timer")
        return real_create_timer(self, period, callback, *args, **kwargs)
    node_file.PhysicalAIServer.create_timer = held_create_timer

def close(loop, listener):                    # closed under the server, as asyncio does it on Windows
    if sys.platform != "win32":
        loop.remove_reader(listener.fileno())
    listener.close()

def lose_the_listener_once_ready():
    from edubotics_runtime.context import get_default_context
    while not (get_default_context().ok() and (
            node := get_default_context().find_node("physical_ai_server")) is not None and node.executor is not None):
        time.sleep(0.01)
    loop, listener = servers[0]
    loop.call_soon_threadsafe(close, loop, listener)

if options.get("lose_the_listener"):
    from edubotics_robot import internal_http
    servers = []
    real_setup = internal_http.InternalServer._setup
    async def setup(self, listener):
        await real_setup(self, listener)
        servers.append((self.loop, listener))
        if options["lose_the_listener"] == "at once":        # before start() has answered the port
            close(self.loop, listener)
    internal_http.InternalServer._setup = setup
    if options["lose_the_listener"] == "ready":
        threading.Thread(target=lose_the_listener_once_ready, daemon=True).start()

def observe():
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import Empty, String
    from physical_ai_interfaces.msg import TaskStatus
    from physical_ai_server import robot_profiles
    from edubotics_runtime.context import get_default_context
    while True:
        context = get_default_context()
        node = context.find_node("physical_ai_server") if context.ok() else None
        if node is not None and node.executor is not None:
            break
        time.sleep(0.01)
    observer = rclpy.create_node("edubotics_test_observer")
    beats, ticks = [], []
    observer.create_subscription(Empty, "/heartbeat", lambda m: beats.append(time.monotonic()),
                                 QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
    observer.create_subscription(TaskStatus, "/task/status", lambda m: ticks.append(
        {"robot_type": m.robot_type, "robot_profile": m.robot_profile, "capabilities_json": m.capabilities_json,
         "phase": m.phase}), 10)
    executor = SingleThreadedExecutor()
    executor.add_node(observer)
    end = time.monotonic() + options["observe_s"]
    while time.monotonic() < end:
        executor.spin_once(timeout_sec=0.05)
    latched = []
    observer.create_subscription(String, "/edubotics/signal_status", lambda m: latched.append(m.data), QoSProfile(
        depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
        history=HistoryPolicy.KEEP_LAST))
    executor.spin_once(timeout_sec=0)
    signal = [p.qos_profile.durability.name for p in node.publishers if p.topic_name == "/edubotics/signal_status"]
    retries = []
    if options.get("retry"):
        reinit = node._reinit_timer
        retries.append(reinit.timer_period_ns if reinit is not None else None)
        for _ in range(3):
            node._reinit_retry_cb()
        retries.append(node._reinit_timer is None)
    names = sorted(name for name, ref in context.handle._nodes.items() if ref() is not None)
    say(observed={"beats": beats, "ticks": ticks, "latched_at_once": latched[:1], "signal_durability": signal,
                  "nodes": [name for name in names if name != "edubotics_test_observer"],
                  "communicator": node.communicator is not None, "retries": retries, "deaths": list(deaths),
                  "v1_capabilities": robot_profiles.capabilities_json(
                      robot_profiles.of_this_kit(robot_profiles.resolve(%(v1)r), None))})
    executor.remove_node(observer)
    observer.destroy_node()

if options.get("observe_s"):
    threading.Thread(target=observe, daemon=True, name="test-observer").start()
code = tier.main(sys.argv[1:])
import multiprocessing
say(exit=code, finalize_calls=calls["finalize"], deaths=deaths, children=len(multiprocessing.active_children()),
    **({} if asked is None else {"waits": asked.waits, "in_vain_s": round(asked.in_vain_s(), 2)}))
sys.exit(code)
""" % {"mark": MARK, "v1": V1}


def is_daten_port(event: dict) -> bool:
    """The Daten sidecar's ``port`` event (C4-05c): its supervisor reports every start and every end of it."""
    return event["event"] == "port" and event.get("name") == "daten"


def tier_environment(tmp_path: Path, **changes) -> dict:
    """What the station hands the tier (``robot_env``): what a child gets of this environment, with the V1 and the
    account's folders, its home and its user root under ``tmp_path``. A ``None`` value drops a name."""
    from edubotics_station import robot_env

    home = tmp_path / "home"
    env = robot_env.handed_on(os.environ)
    env.update({"EDUBOTICS_ROBOT_TYPE": V1, "EDUBOTICS_CALIB_DIR": str(tmp_path / "calib"),
                "EDUBOTICS_DATA_ROOT": str(tmp_path / "datasets"), "EDUBOTICS_WRIST_CAMERA": "0", "HF_HOME": str(tmp_path / "hf"),
                "HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "HOME": str(home),
                "USERPROFILE": str(home)})
    for name, value in changes.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    for directory in ("home", "calib", "hf"):
        (tmp_path / directory).mkdir(exist_ok=True)
    return env


@pytest.fixture(scope="module")
def product_python(tmp_path_factory) -> Path:
    """The interpreter the tier's real command line runs on, its import path made exactly as the product makes it.
    On the Windows leg, and on any base that runs on a ``._pth``: that base itself, whose ``._pth`` lists the
    import roots (``stage_base.ps1``'s ``python313._pth``). Elsewhere: a fresh venv whose ``.pth``
    ``make_dev_venv.sh``'s own call writes (``import_roots.py --write-pth``); the stack's packages, which
    ``make_dev_venv.sh`` installs into the venv itself, come from this interpreter's directories of installed
    packages through a ``.pth`` that ``site`` reads first; their own ``.pth`` files are not read."""
    if any(Path(sys.executable).parent.glob("*._pth")):     # a venv made from it would be inert (test_import_roots)
        return Path(sys.executable)
    return a_venv_with(tmp_path_factory.mktemp("product") / "venv", [path for path in sys.path if any(Path(path).glob("*.dist-info"))])


def a_venv_with(venv: Path, stack: list) -> Path:
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True, timeout=CHILD_TIMEOUT_S)
    python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    subprocess.run([str(python), "-I", str(IMPORT_ROOTS), "--write-pth"], check=True, timeout=CHILD_TIMEOUT_S)
    purelib = subprocess.run([str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                             check=True, capture_output=True, text=True, timeout=CHILD_TIMEOUT_S).stdout.strip()
    (Path(purelib) / "0_test_stack.pth").write_text(
        "".join(f"{path}\n" for path in stack), encoding="utf-8")
    return python


@pytest.mark.depsfree
@pytest.mark.skipif(sys.platform == "win32", reason="the product's own interpreter runs the tests there")
def test_a_copy_runs_its_own_code_whoever_s_interpreter_starts_it(tmp_path):
    """A developer's venv names its own checkout in a ``.pth``. A clean copy of another commit that ran on it had its children run
    that checkout's engine: a whole file was red, and might as well have been green (2026-12-24)."""
    for made in ("site/elsewhere_package.py", "another checkout/edubotics_robot/__init__.py"):
        (tmp_path / made).parent.mkdir(parents=True)
        (tmp_path / made).write_text("", encoding="utf-8")
    (tmp_path / "site" / "edubotics_native.pth").write_text(f"{tmp_path / 'another checkout'}\n", encoding="utf-8")
    python = a_venv_with(tmp_path / "venv", [str(tmp_path / "site")])
    said = subprocess.run([str(python), "-I", "-c", "import elsewhere_package, edubotics_robot; print(edubotics_robot.__file__)"],
                          check=True, capture_output=True, text=True, timeout=CHILD_TIMEOUT_S).stdout.strip()
    assert Path(said).resolve() == REPO / "native" / "engine" / "edubotics_robot" / "__init__.py"


# The real command line's own way out, with a thread that says one line after the other, each longer than a pipe holds.
SAYS_LINES_AS_IT_LEAVES = product_path.CODE + """
import runpy, threading, time
from edubotics_proc import log_drain
from edubotics_runtime.logger import SINK
waits = log_drain.drain
def works_on():
    time.sleep(0.5)
    print("the thread that is no daemon is done")
def says():
    while True:
        SINK.emit("x" * (1 << 18))
        time.sleep(0.0001)
def and_goes_on(*given):
    waits(*given)
    from multiprocessing import util
    util.Finalize(None, print, ("tidied up",), exitpriority=0)
    threading.Thread(target=works_on).start()
    threading.Thread(target=says, daemon=True).start()
log_drain.drain = and_goes_on
runpy.run_module("edubotics_robot", run_name="__main__", alter_sys=True)
"""


class Tier:
    """A started robot tier: its process, the station's end of its channel, its output as it arrives. Without
    ``driver_options`` it is the real command line, ``<python> -X utf8 -I -m edubotics_robot --control <n>``. Its
    stdin carries ``secret`` (C4-06: the internal secret, as the station hands it; ``None`` hands none)."""

    def __init__(self, tmp_path: Path, *, driver_options=None, env=None, control=None, python=None,
                 secret=SECRET, code=None) -> None:
        """``code``: instead of the driver."""
        self.events = []
        self.parent, child_end = channel.pair()
        number = child_end.number if control is None else control
        if code is not None:
            argv = spawn.python_argv("-c", code, "--control", str(number))
        elif driver_options is None:
            argv = spawn.python_argv("-m", "edubotics_robot", "--control", str(number))
            argv[0] = str(python)
        else:
            argv = spawn.python_argv("-c", DRIVER, json.dumps({**driver_options, "tools": TOOLS}), "--control",
                                     str(number))
        self.started = time.monotonic()
        self.process = spawn.spawn_child(argv, inherit_handles=[child_end.number],
                                         stdin_lines=() if secret is None else (secret,),
                                         env=tier_environment(tmp_path) if env is None else env)
        child_end.close()
        self.stdout, self.stderr = [], []
        self._readers = [threading.Thread(target=self._pump, args=(stream, lines), daemon=True)
                         for stream, lines in ((self.process.stdout, self.stdout), (self.process.stderr, self.stderr))]
        for reader in self._readers:
            reader.start()

    @staticmethod
    def _pump(stream, lines) -> None:
        """Each line without its end: ``\\n``, or the ``\\r\\n`` of a Windows text-mode stream."""
        for raw in iter(stream.readline, b""):
            lines.append(raw.decode("utf-8", "replace").removesuffix("\n").removesuffix("\r"))

    def wait_ready(self) -> float:
        """Seconds from the start to the ``ready`` event. Only the Daten sidecar's ``port`` events may come before
        it: the sidecar starts before the node file's import (C4-05c), so its first ``port`` can arrive first
        (measured 0.33 s against ``ready``'s 2.31 s; C4-08a accepts that order, the conductor's decision of
        2026-12-14). Any other event before ``ready`` fails."""
        end = self.started + START_BUDGET_S
        while time.monotonic() < end:
            try:
                event = self.parent.receive(min(1.0, max(0.0, end - time.monotonic())))
            except EOFError:
                break
            if event is not None:
                self.events.append(event)
                if event["event"] == "ready":
                    return time.monotonic() - self.started
                if not is_daten_port(event):
                    self.kill()
                    pytest.fail(f"{event} came before ready; stderr:\n" + self.tail())
            if self.process.poll() is not None:
                break
        self.kill()
        pytest.fail(f"no ready within {START_BUDGET_S} s; events {self.events}; stderr:\n" + self.tail())

    def marked(self, key: str, timeout_s: float = CHILD_TIMEOUT_S) -> dict:
        """The driver's report carrying ``key``."""
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            for line in list(self.stdout):
                if line.startswith(MARK):
                    report = json.loads(line[len(MARK):])
                    if key in report:
                        return report
            if self.process.poll() is not None and not any(r.is_alive() for r in self._readers):
                break
            time.sleep(0.05)
        self.kill()
        pytest.fail(f"no report {key!r}; stderr:\n" + self.tail())

    def stop(self, how: str) -> float:
        """``shutdown`` on the channel, or close it (the parent is gone); seconds from then to the exit."""
        since = time.monotonic()
        if how == "shutdown":
            self.parent.send("shutdown")
        else:
            self.parent.close()
        try:
            self.process.wait(CHILD_TIMEOUT_S)
        finally:
            self.kill()
        return time.monotonic() - since

    def kill(self) -> None:
        if self.process.poll() is None:              # a test went red
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                self.parent.send("shutdown")
                self.process.wait(10)
            if self.process.poll() is None:
                family.end(self.process.pid)
            self.process.wait(CHILD_TIMEOUT_S)
        for reader in self._readers:
            reader.join(CHILD_TIMEOUT_S)
        self.process.stdout.close()
        self.process.stderr.close()
        self.parent.close()

    def tail(self) -> str:
        return "\n".join(self.stderr[-60:])


@pytest.fixture(scope="module")
def idle_boot(tmp_path_factory):
    """One boot, observed for ``HEARTBEAT_WINDOW_S`` after ``ready``, then stopped with ``shutdown``."""
    tier = Tier(tmp_path_factory.mktemp("idle"), driver_options={"observe_s": HEARTBEAT_WINDOW_S})
    start_s = tier.wait_ready()
    observed = tier.marked("observed")["observed"]
    stop_s = tier.stop("shutdown")
    final = tier.marked("exit")
    return {"tier": tier, "start_s": start_s, "observed": observed, "stop_s": stop_s, "final": final}


@pytest.mark.stack
def test_heartbeat_and_identity(idle_boot, record_property):
    """(1) ``ready`` within the start budget, with the internal HTTP server's port (C4-06) and the ingest port
    ``null`` (C4-10); (2) ``/heartbeat`` at 1 Hz +- 0.15 s for 10 s, an idle ``/task/status`` tick carrying
    ``robot_type 'v1_studio'``, ``robot_profile`` and ``capabilities_json``, and ``/edubotics/signal_status``
    latched (TRANSIENT_LOCAL, a late latched reader holds its value at once)."""
    record_property("start_s", round(idle_boot["start_s"], 3))
    tier, observed = idle_boot["tier"], idle_boot["observed"]
    (ready,) = [event for event in tier.events if event["event"] == "ready"]
    assert sorted(ready) == ["event", "ingest_port", "internal_port"] and ready["event"] == "ready"
    assert type(ready["internal_port"]) is int and 0 < ready["internal_port"] < 65536 and ready["ingest_port"] is None
    assert idle_boot["start_s"] <= START_BUDGET_S
    beats = observed["beats"]
    gaps = [round(b - a, 3) for a, b in zip(beats, beats[1:])]
    record_property("heartbeat_gaps_s", json.dumps(gaps))
    assert len(beats) >= HEARTBEAT_WINDOW_S - 1, beats
    assert all(abs(gap - 1.0) <= HEARTBEAT_TOLERANCE_S for gap in gaps), gaps
    idle = [tick for tick in observed["ticks"] if tick["phase"] == 0]
    assert idle, observed["ticks"]
    assert all(tick["robot_type"] == V1 and tick["robot_profile"] == V1
               and tick["capabilities_json"] == observed["v1_capabilities"] for tick in idle), idle
    assert observed["signal_durability"] == ["TRANSIENT_LOCAL"]
    assert len(observed["latched_at_once"]) == 1 and json.loads(observed["latched_at_once"][0])["v"] == 1
    assert observed["deaths"] == [] and observed["communicator"] is True


@pytest.mark.stack
def test_three_nodes(idle_boot):
    """R12: the tier's bus holds exactly the server's three nodes (beside the test's observer)."""
    assert idle_boot["observed"]["nodes"] == R12_NAMES


@pytest.mark.stack
@pytest.mark.parametrize("how", ["shutdown", "parent_gone"])
def test_the_stop_ends_spin_runs_the_finally_once_and_exits_0(tmp_path, idle_boot, how, record_property):
    """(4) ``shutdown`` on the control channel, and its end (the parent is gone), both make ``spin()`` return and
    the ``finally`` block run once; the process exits 0 within 5 s (no recording is open)."""
    if how == "shutdown":
        stop_s, final, tier = idle_boot["stop_s"], idle_boot["final"], idle_boot["tier"]
    else:
        tier = Tier(tmp_path, driver_options={})
        tier.wait_ready()
        stop_s = tier.stop("parent_gone")
        final = tier.marked("exit")
    record_property("stop_s", round(stop_s, 3))
    assert tier.process.returncode == 0, tier.tail()
    assert final == {"exit": 0, "finalize_calls": 1, "deaths": [], "children": 0}
    assert stop_s <= STOP_BUDGET_S, stop_s
    assert not any("Traceback" in line for line in tier.stderr), tier.tail()


@pytest.mark.stack
def test_the_production_command_line_boots_and_writes_every_line_before_it_exits(tmp_path, product_python,
                                                                                 record_property):
    """``python -X utf8 -I -m edubotics_robot --control <n>`` on an interpreter whose path the product made
    (``product_python``): ``ready``, then ``shutdown``; the node's ``finally`` lines and the tier's last line reach
    the parent although the runtime's log sink writes from a daemon thread (``__main__`` drains it), and the tier
    exits 0 within 5 s. The Daten service starts on every platform: its link-token secret is the one the tier made in
    memory (E2E-14), never a file in ``/run``, which is absent on macOS and Windows and root's on Linux."""
    tier = Tier(tmp_path, python=product_python)
    record_property("start_s", round(tier.wait_ready(), 3))
    stop_s = tier.stop("shutdown")
    record_property("stop_s", round(stop_s, 3))
    assert tier.process.returncode == 0, tier.tail()
    assert stop_s <= STOP_BUDGET_S, stop_s
    assert tier.stderr[-1] == "[INFO] [edubotics_robot]: the node's main() returned", tier.tail()
    assert "[INFO] [physical_ai_server]: HF API Worker cleaned up successfully" in tier.stderr
    daten = [line for line in tier.stderr if "Daten service not started" in line]
    assert daten == [], tier.tail()


@pytest.mark.stack
def test_a_thread_that_logs_as_the_tier_leaves_does_not_turn_its_end_into_an_abort(tmp_path):
    """A thread of the tier may log at any moment, and while its line is on its way it holds ``stderr``. Python's own end takes
    that lock too, from a thread it has just cut off, and gives up after a second: „Fatal Python error: _enter_buffered_busy",
    the exit code of an abort. What the tier's libraries have to tidy up is done all the same."""
    tier = Tier(tmp_path, code=SAYS_LINES_AS_IT_LEAVES)
    tier.wait_ready()
    stop_s = tier.stop("shutdown")
    assert tier.process.returncode == 0, [line[:300] for line in tier.stderr[-3:]]
    assert tier.stdout == ["the thread that is no daemon is done", "tidied up"]
    assert stop_s <= STOP_BUDGET_S, stop_s


@pytest.mark.stack
@pytest.mark.parametrize("point, how", [("node", "shutdown"), ("node", "parent_gone"), ("timer", "shutdown"),
                                        ("timer", "parent_gone")])
def test_a_stop_while_the_node_is_built_ends_the_tier_with_exit_0(tmp_path, point, how, record_property):
    """The station's stop can land before the node's ``spin()`` (measured with the real command line: a close
    0.2-1.3 s after the start). The node's ``main()`` judges a stop during ``spin()`` itself; here the
    constructor raises instead - rclpy's ``NotInitializedException`` for a node built on a context that is down,
    ``RCLError`` for a timer - and the tier maps exactly that, the station having asked for it, to exit 0 without
    a traceback. The HF worker the half-built node started is ended (its spawned child once printed a
    ``FileNotFoundError`` traceback: the dying parent had unlinked the semaphore it was unpickling). Forced: the
    driver holds the boot at that point until the stop has shut the context down. No stop asks to wait that long for
    nothing; a workstation that is busy may be slow all the same, so there the fastest of up to three has the 5 s."""
    raised = "NotInitializedException" if point == "node" else "RCLError"
    took = []
    while not took or min(took) > STOP_BUDGET_S and len(took) < STOPS:
        home = tmp_path / str(len(took))
        home.mkdir()
        tier = Tier(home, driver_options={"stop_at": point})
        assert tier.marked("building", START_BUDGET_S)["building"] == point
        took.append(tier.stop(how))
        final = tier.marked("exit")
        assert tier.process.returncode == 0, tier.tail()
        waits, in_vain_s = final.pop("waits"), final.pop("in_vain_s")
        assert final == {"exit": 0, "finalize_calls": 0, "deaths": [], "children": 0}, final
        assert in_vain_s <= STOP_BUDGET_S, waits
        assert ("[INFO] [edubotics_robot]: the station stopped the tier while the node was being built "
                f"({raised})") in tier.stderr, tier.tail()
        assert not any("Traceback" in line for line in tier.stderr), tier.tail()
    record_property("stop_s", round(took[0], 3))
    record_property("every_stop_s", str([round(seconds, 3) for seconds in took]))
    assert min(took) <= STOP_BUDGET_S, took


@pytest.mark.stack
@pytest.mark.parametrize("when, at, finalized", [("ready", None, 1), ("at once", "node", 0)])
def test_a_tier_nobody_can_reach_ends_by_itself(tmp_path, when, at, finalized, record_property):
    """Its internal HTTP server's listener is gone, so no page sees or drives the robot any more, and the station would
    believe the tier healthy: it ends the way ``shutdown`` ends it - the node's ``finally`` once - with exit code 5 and
    one line that says why. Lost before ``rclpy.init()``, the tier ends as soon as there is a context to shut down,
    here while the node is being built, as at the station's stop."""
    tier = Tier(tmp_path, driver_options={"lose_the_listener": when, "stop_at": at})
    if when == "ready":
        tier.wait_ready()
    since = time.monotonic()
    try:
        assert tier.process.wait(START_BUDGET_S) == 5, tier.tail()
    finally:
        tier.kill()
    record_property("ended_s", round(time.monotonic() - since, 3))
    report = tier.marked("exit")
    assert report["exit"] == 5 and report["deaths"] == [] and report["children"] == 0
    assert report["finalize_calls"] == finalized
    assert sum("the internal HTTP server's listener ended" in line for line in tier.stderr) == 1, tier.tail()
    assert not [line for line in tier.stderr if "Traceback" in line], tier.tail()


@pytest.mark.stack
@pytest.mark.parametrize("raised", ["rcl", "value"])
def test_a_failure_after_the_node_was_up_is_never_the_stop(tmp_path, raised):
    """Only a stop that lands while the node is being built is mapped to exit 0. Once the node had its executor
    (``ready`` arrived), a failure in its ``finally`` after the stop is a failure: exit 1 with its traceback, also
    for an ``RCLError`` on the dead context (the verifier's ``finally_probe.py``, which exited 0)."""
    tier = Tier(tmp_path, driver_options={"finally_raises": raised})
    tier.wait_ready()
    tier.stop("shutdown")
    assert tier.process.returncode == 1, tier.tail()
    assert not any("while the node was being built" in line for line in tier.stderr), tier.tail()
    assert any("a failure in the node's finally" in line for line in tier.stderr), tier.tail()


FAKE_NODE_FILE = """
class Executor:
    def __init__(self, where):
        self.where = where

    def add_node(self, node):
        if self.where == "add_node":
            raise RuntimeError("add_node")

    def spin(self):
        if self.where == "spin":
            raise RuntimeError("spin")


def main(where):
    if where == "before":
        raise RuntimeError("before")
    executor = Executor(where)
    executor.add_node(None)
    try:
        executor.spin()
    finally:
        if where == "finally":
            raise RuntimeError("finally")
"""
NO_TEARDOWN_FILE = """
def main(where):
    raise RuntimeError(where)
"""
NO_FINALLY_FILE = """
class Executor:
    def __init__(self, where):
        self.where = where

    def spin(self):
        pass


def main(where):
    executor = Executor(where)
    if where == "before":
        raise RuntimeError("before")
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
"""


@pytest.mark.depsfree
def test_left_main_before_its_teardown_reads_where_the_exception_left_main(tmp_path, monkeypatch):
    """``__main__._left_main_before_its_teardown``, on node files written here: True only for an exception that
    left ``main()`` before the ``try`` around ``spin()`` (raised there or in ``add_node``), False from ``spin()``
    and from the ``finally``, and False for a ``main()`` without such a ``try`` or whose ``try`` around ``spin()``
    tears nothing down (no ``finally``): the failure stands."""
    import importlib.util
    import types
    from edubotics_robot import __main__ as tier

    def load(name, text):
        path = tmp_path / f"{name}.py"
        path.write_text(text, encoding="utf-8")
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def judged(module, where):
        package = types.ModuleType("physical_ai_server")
        package.physical_ai_server = module
        monkeypatch.setitem(sys.modules, "physical_ai_server", package)
        monkeypatch.setitem(sys.modules, "physical_ai_server.physical_ai_server", module)
        with pytest.raises(RuntimeError) as raised:
            module.main(where)
        return tier._left_main_before_its_teardown(raised.value)
    node_file = load("fake_node_file", FAKE_NODE_FILE)
    assert {where: judged(node_file, where) for where in ("before", "add_node", "spin", "finally")} == {
        "before": True, "add_node": True, "spin": False, "finally": False}
    assert judged(load("no_teardown", NO_TEARDOWN_FILE), "before") is False
    assert judged(load("no_finally", NO_FINALLY_FILE), "before") is False


# A child's lines as Windows' text-mode streams write them (``\\n`` becomes ``\\r\\n``), on every platform.
WINDOWS_LINE_ENDS = ('for _stream in (sys.stdout, sys.stderr):    # Windows\' line ends on every platform '
                     '(CPython\'s create_stdio)\n    _stream.reconfigure(newline="\\r\\n")\n')
CRLF_CHILD = """
import sys
%s
print("first line")
sys.stderr.write("[INFO] [edubotics_robot]: a log line\\n")
print("Grüße, ohne Zeilenende-Rest")
""" % WINDOWS_LINE_ENDS


@pytest.mark.depsfree
def test_every_reader_of_a_child_takes_a_windows_line_end():
    """The line-end rule (native-engine.md): a writer writes ``\\n``, and on Windows CPython's text-mode stdout and
    stderr turn it into ``\\r\\n`` (``create_stdio``), so every reader of a child's output takes both ends. The
    child here writes Windows' ends on every platform; each kind of reader the tests use - the harness's pump,
    ``str.splitlines()`` of the bytes, ``text=True`` - gives the same lines, none with a ``\\r``."""
    raw = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", CRLF_CHILD], capture_output=True,
                         timeout=CHILD_TIMEOUT_S, stdin=subprocess.DEVNULL)
    assert raw.returncode == 0, raw.stderr
    assert raw.stdout.endswith(b"\r\n") and raw.stderr.endswith(b"\r\n"), "the child wrote no Windows line ends"
    child = spawn.spawn_child(spawn.python_argv("-c", CRLF_CHILD))
    pumped = {"stdout": [], "stderr": []}
    readers = [threading.Thread(target=Tier._pump, args=(getattr(child, name), lines), daemon=True)
               for name, lines in pumped.items()]
    for reader in readers:
        reader.start()
    child.wait(CHILD_TIMEOUT_S)
    for reader in readers:
        reader.join(CHILD_TIMEOUT_S)
    child.stdout.close()
    child.stderr.close()
    text = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", CRLF_CHILD], capture_output=True, text=True,
                          encoding="utf-8", timeout=CHILD_TIMEOUT_S, stdin=subprocess.DEVNULL)
    expected = {"stdout": ["first line", "Grüße, ohne Zeilenende-Rest"],
                "stderr": ["[INFO] [edubotics_robot]: a log line"]}
    assert pumped == expected
    assert {"stdout": raw.stdout.decode("utf-8").splitlines(), "stderr": raw.stderr.decode("utf-8").splitlines()} \
        == expected
    assert {"stdout": text.stdout.splitlines(), "stderr": text.stderr.splitlines()} == expected


@pytest.mark.depsfree
def test_the_test_children_write_windows_line_ends_and_no_engine_module_writes_a_cr():
    """The two halves of the line-end rule, held on every platform. The children whose output the harness reads
    write Windows' ends wherever the suite runs, so a reader that keeps a ``\\r`` fails everywhere, not only on the
    Windows leg (its first run failed 8 tests that way). And no module of ``native/engine`` writes a ``\\r``
    itself: on Windows its ``\\r\\n`` would become ``\\r\\r\\n``. The one exception is a network wire whose protocol
    requires CRLF (``SOCKET_CRLF``), written to a socket: such a module may not touch ``print``, ``sys.stdout`` or
    ``sys.stderr``, and an entry it no longer needs fails."""
    here = Path(__file__).resolve().parent
    for path, name in ((here / "test_robot_tier_boot.py", "DRIVER"), (here / "test_spawn_child.py", "CHILD"),
                       (here / "test_bootstrap_order.py", "ORDER_CHILD")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        (value,) = [node.value for node in tree.body if isinstance(node, ast.Assign)
                    and [getattr(t, "id", None) for t in node.targets] == [name]]
        script = "".join(node.value for node in ast.walk(value) if isinstance(node, ast.Constant) and isinstance(node.value, str))
        assert WINDOWS_LINE_ENDS in script, f"{path.name}::{name} does not write Windows' line ends"
    used = set()
    for path in sorted(ENGINE.rglob("*.py")):
        relative = path.relative_to(ENGINE).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                      and isinstance(n.body[0], ast.Expr)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) and id(node) not in docstrings \
                    and ("\r" if isinstance(node.value, str) else b"\r") in node.value:
                assert relative in SOCKET_CRLF, f"{path.relative_to(REPO)}:{node.lineno} writes a carriage return"
                used.add(relative)
        if relative in SOCKET_CRLF:
            streams = [ast.unparse(n) for n in ast.walk(tree) if (isinstance(n, ast.Name) and n.id == "print")
                       or (isinstance(n, ast.Attribute) and n.attr in ("stdout", "stderr"))]
            assert not streams, f"{relative} writes CRLF and touches a text stream: {streams}"
    assert used == set(SOCKET_CRLF), f"unused SOCKET_CRLF entries: {sorted(set(SOCKET_CRLF) - used)}"


# The modules of native/engine that write CRLF on a network wire (never to a text stream), with the protocol's rule.
SOCKET_CRLF = {
    "edubotics_robot/mjpeg.py": "the multipart MJPEG response: CRLF ends each part header and the boundary "
                                "(RFC 2046 section 5.1.1; web_video_server 2.1.1's bytes, C4-06)",
    "edubotics_station/camera_pictures.py": "the same of a camera's preview (C4-10)",
}


DEGRADED_PARAMS = "physical_ai_server:\n  ros__parameters:\n    v1_studio:\n      camera_topic_list: 5\n"


@pytest.mark.stack
def test_a_parameter_file_init_ros_params_cannot_use_leaves_the_node_degraded(tmp_path):
    """(3) ``init_ros_params`` raises (the parameter file gives ``v1_studio.camera_topic_list`` an integer where the
    node declares a string list: rclpy's and the runtime's ``InvalidParameterTypeException``, scenario r16): the
    node lives on degraded exactly as today - ``communicator is None``, the German ``[FEHLER]``, the retry timer of
    30 s, which gives up after its third attempt with one final ``[FEHLER]`` - and the heartbeat still ticks.
    (A file rcl itself cannot read ends the start at ``rclpy.init``: the next test.)"""
    params = tmp_path / "degraded.yaml"
    params.write_text(DEGRADED_PARAMS, encoding="utf-8")
    tier = Tier(tmp_path, driver_options={"observe_s": 4.0, "params": str(params), "retry": True})
    tier.wait_ready()
    observed = tier.marked("observed")["observed"]
    tier.stop("shutdown")
    assert observed["communicator"] is False
    assert observed["retries"] == [30_000_000_000, True]
    assert len(observed["beats"]) >= 3 and observed["deaths"] == []
    log = tier.stderr
    assert any(line.startswith("[ERROR] [physical_ai_server]: [FEHLER] Roboterprofil-Initialisierung "
                               "fehlgeschlagen:") for line in log)
    for attempt in (1, 2, 3):
        assert f"[WARN] [physical_ai_server]: [WARNUNG] Roboter-Initialisierung wird erneut versucht " \
               f"(Versuch {attempt}/3) …" in log
    assert log.count("[ERROR] [physical_ai_server]: [FEHLER] Roboter-Initialisierung endgültig fehlgeschlagen "
                     "— bitte die Umgebung neu starten (Details im Protokoll).") == 1
    assert tier.process.returncode == 0


@pytest.mark.stack
def test_a_parameter_file_rcl_refuses_ends_the_start_at_rclpy_init(tmp_path):
    """A parameter file rcl's YAML parser refuses makes ``rclpy.init`` raise (``RCLError``, as ``rcl_init`` does on
    ROS, where the launch then respawns the node): the tier exits non-zero before any ``ready``."""
    params = tmp_path / "refused.yaml"
    params.write_text("physical_ai_server:\n  ros__parameters:\n    mixed: [1, 'a']\n", encoding="utf-8")
    tier = Tier(tmp_path, driver_options={"params": str(params)})
    assert tier.process.wait(CHILD_TIMEOUT_S) != 0
    events = []
    with pytest.raises(EOFError):            # the channel ended with no ``ready`` in it: none was ever sent
        while True:
            event = tier.parent.receive(CHILD_TIMEOUT_S)
            assert event is not None, "the channel of an ended tier did not end"
            events.append(event)
    tier.kill()
    assert [event for event in events if not is_daten_port(event)] == [], events      # a Daten ``port`` may come
    assert any("RCLError" in line and "Couldn't parse params file" in line for line in tier.stderr), tier.tail()


@pytest.mark.stack
def test_a_missing_environment_name_is_refused_in_english(tmp_path, product_python):
    """The tier sets none of the names its parent must hand it, and refuses to start without them (exit 2)."""
    env = tier_environment(tmp_path, HF_HOME=None, HF_HUB_DISABLE_TELEMETRY="0", HF_HUB_DISABLE_IMPLICIT_TOKEN=None)
    tier = Tier(tmp_path, env=env, python=product_python)
    try:
        assert tier.process.wait(QUICK_BOUND_S) == 2
    except subprocess.TimeoutExpired:
        tier.kill()
        pytest.fail("the tier did not refuse: it started without HF_HOME")
    tier.kill()
    assert tier.stderr == ["edubotics_robot: refusing to start: the parent did not hand over HF_HOME (the Hugging "
                           "Face cache of this account (without it the cache is the user profile's)); "
                           "HF_HUB_DISABLE_TELEMETRY (must be 1, set before any import (huggingface_hub reads it "
                           "once, at its import)); HF_HUB_DISABLE_IMPLICIT_TOKEN (must be 1: the student's Hugging "
                           "Face token then lives in memory, not in a file)"]


@pytest.mark.stack
def test_a_control_number_that_is_no_channel_end_is_refused(tmp_path, product_python):
    read, write = os.pipe()
    try:
        number = read
        if sys.platform == "win32":
            import msvcrt
            number = msvcrt.get_osfhandle(read)
        tier = Tier(tmp_path, control=number, python=product_python)
        assert tier.process.wait(CHILD_TIMEOUT_S) == 3
        tier.kill()
    finally:
        os.close(read)
        os.close(write)
    assert len(tier.stderr) == 1
    assert tier.stderr[0].startswith(f"edubotics_robot: refusing to start: --control {number}:")


@pytest.mark.stack
@pytest.mark.parametrize("secret", [None, "", "short", "x" * 42, "x" * 43 + "!", "x" * 129])
def test_a_missing_or_malformed_internal_secret_is_refused(tmp_path, product_python, secret):
    """C4-06: the tier serves its internal HTTP server only with the station's internal secret, the first line of
    its stdin (43 to 128 characters of base64url); without one, or with another line, it refuses (exit 2)."""
    tier = Tier(tmp_path, python=product_python, secret=secret)
    try:
        assert tier.process.wait(QUICK_BOUND_S) == 2
    except subprocess.TimeoutExpired:
        tier.kill()
        pytest.fail(f"the tier did not refuse the secret {secret!r}: it started")
    tier.kill()
    assert tier.stderr == ["edubotics_robot: refusing to start: the parent did not hand over the internal secret on "
                           "stdin (no internal secret (43 to 128 characters of base64url) as the first line of "
                           "stdin)"], tier.stderr


@pytest.mark.depsfree
def test_the_environment_check_names_every_absent_blank_or_wrong_value():
    from edubotics_robot import bootstrap

    complete = {"EDUBOTICS_ROBOT_TYPE": V1, "EDUBOTICS_CALIB_DIR": "/c", "EDUBOTICS_DATA_ROOT": "/d",
                "EDUBOTICS_WRIST_CAMERA": "0", "HF_HOME": "/h", "HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1"}
    assert bootstrap.missing_environment(complete) == []
    assert bootstrap.missing_environment({**complete, "HF_HOME": "  ", "HF_HUB_DISABLE_TELEMETRY": "true"}) == [
        "HF_HOME", "HF_HUB_DISABLE_TELEMETRY"]
    assert bootstrap.missing_environment({}) == list(bootstrap.REQUIRED_ENVIRONMENT)
    # huggingface_hub 1.23.0 switches telemetry off only for ``value.upper() in {"1", "ON", "YES", "TRUE"}``
    # (``constants._is_true``, no strip): " 1" keeps it on. A required value is held exactly.
    for padded in (" 1", "1 ", "\t1", "1\n", "01"):
        for name in ("HF_HUB_DISABLE_TELEMETRY", "HF_HUB_DISABLE_IMPLICIT_TOKEN"):
            assert bootstrap.missing_environment({**complete, name: padded}) == [name], repr(padded)


INSTALL_CHILD = """
import json, sys, types
sys.path.insert(0, sys.argv[1])
from edubotics_robot import bootstrap
import edubotics_sources
out = {}
if sys.argv[2] == "foreign":
    sys.modules["rclpy"] = types.ModuleType("rclpy")
    sys.modules["rclpy"].__file__ = "/opt/ros/jazzy/lib/python3/site-packages/rclpy/__init__.py"
    try:
        bootstrap.install()
        out["installed"] = True
    except RuntimeError as error:
        out["refused"] = str(error)
else:
    bootstrap.install()
    bootstrap.install()
    wanted = [bootstrap.COMPAT_ROS, *(edubotics_sources.abspath(p) for p in edubotics_sources.ROBOT_TIER_PATHS)]
    import rclpy
    out = {"first": sys.path[:len(wanted)] == wanted, "once": all(sys.path.count(p) == 1 for p in wanted),
           "rclpy_is_the_shim": rclpy.__file__.startswith(bootstrap.COMPAT_ROS)}
print(json.dumps(out))
"""


@pytest.mark.depsfree
def test_install_puts_the_shim_first_once_and_refuses_a_foreign_rclpy():
    """``install()`` puts the shim and the tier's source directories first on ``sys.path``, once however often it
    runs; an ``rclpy`` imported from elsewhere before it is refused (the process would run on two rclpys)."""
    for mode in ("plain", "foreign"):
        result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", INSTALL_CHILD, str(ENGINE), mode],
                                capture_output=True, text=True, timeout=CHILD_TIMEOUT_S, stdin=subprocess.DEVNULL)
        assert result.returncode == 0, result.stderr
        out = json.loads(result.stdout)
        if mode == "plain":
            assert out == {"first": True, "once": True, "rclpy_is_the_shim": True}
        else:
            assert out == {"refused": "rclpy was imported from /opt/ros/jazzy/lib/python3/site-packages/rclpy/"
                                      "__init__.py before the robot tier's bootstrap: the shim cannot serve it"}


class _Sent:
    def __init__(self):
        self.events = []

    def send(self, event, **fields):
        self.events.append({"event": event, **fields})


class _Context:
    """A default context whose ``ok`` and node table follow a script, one step per ``ok()``."""

    def __init__(self, script):
        self.script, self.step = list(script), None

    def ok(self):
        self.step = self.script.pop(0) if self.script else self.step
        return self.step[0]

    def find_node(self, name):
        return self.step[1] if name == "physical_ai_server" else None


@pytest.mark.depsfree
def test_ready_waits_for_the_nodes_executor_and_never_follows_a_shutdown(monkeypatch):
    from edubotics_robot import control
    from edubotics_runtime import context as runtime_context

    monkeypatch.setattr(control, "READY_POLL_S", 0.001)
    constructing, added = type("N", (), {"executor": None})(), type("N", (), {"executor": object()})()
    for script, events in (
            ([(False, None), (True, None), (True, constructing), (True, constructing), (True, added)],
             [{"event": "ready", "internal_port": None, "ingest_port": None}]),
            ([(False, None), (True, None), (True, constructing), (False, None)], [])):
        fake = _Context(script)
        monkeypatch.setattr(runtime_context, "get_default_context", lambda fake=fake: fake)
        sent = _Sent()
        tier = control.Control(sent)
        watcher = threading.Thread(target=tier._announce_ready, args=("physical_ai_server", lambda: None), daemon=True)
        watcher.start()
        watcher.join(WATCHER_BOUND_S)
        assert not watcher.is_alive() and sent.events == events and fake.script == []


EVENT_CHILD = """
import sys, time
sys.path.insert(0, sys.argv[1])
from edubotics_robot.control import Control
from edubotics_runtime.logger import SINK
Control(None)._on_event({"event": "orderly_end", "force": False})
while SINK.pending():
    time.sleep(0.01)
"""


DRAIN_CHILD = product_path.CODE + """
from edubotics_robot import __main__ as tier
from edubotics_runtime.logger import Logger
log = Logger("drain")
for number in range(3000):
    log.info(f"{number:04d} " + "x" * 200)
tier._drain_log()
"""


@pytest.mark.depsfree
def test_the_tier_writes_every_log_line_before_its_exit():
    """``__main__`` drains the runtime's log sink before the interpreter ends: 3 000 lines logged just before a
    normal exit reach ``stderr`` in order or are counted in an overflow line at its place (``sink_report.py``), and
    the exit is 0. Without the drain the daemon writer lost them and, caught inside ``stderr``'s lock, aborted the
    process (exit 134)."""
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", DRAIN_CHILD, str(ENGINE)], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr[-2000:]
    assert sink_report.violations(result.stderr.splitlines(), 3000, "drain") == []


@pytest.mark.depsfree
def test_an_event_this_tier_does_not_handle_is_logged():
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", EVENT_CHILD, str(ENGINE)], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S, stdin=subprocess.DEVNULL)
    assert result.returncode == 0
    assert result.stderr.splitlines() == ["[WARN] [edubotics_robot]: control channel: the event 'orderly_end' is not "
                                          "handled by this robot tier"]


@pytest.mark.depsfree
def test_the_tier_sets_no_environment_variable():
    """F-20: the parent hands the environment over; nothing in ``edubotics_robot`` writes ``os.environ``."""
    writes = []
    for path in sorted((ENGINE / "edubotics_robot").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            target = None
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("putenv", "unsetenv") or (
                        node.func.attr in ("setdefault", "update", "pop", "popitem", "clear", "__setitem__")
                        and ast.unparse(node.func.value) in ("os.environ", "environ")):
                    target = node
            elif isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete)):
                targets = node.targets if isinstance(node, (ast.Assign, ast.Delete)) else [node.target]
                if any(isinstance(t, ast.Subscript) and ast.unparse(t.value) in ("os.environ", "environ")
                       for t in targets):
                    target = node
            if target is not None:
                writes.append(f"{path.name}:{target.lineno}")
    assert writes == []


CLOUD_START_CHILD = """
    import json, sys, tempfile
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    from edubotics_robot import bootstrap
    bootstrap.install()
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from physical_ai_interfaces.msg import TaskInfo, TaskStatus
    from physical_ai_server.data_processing.data_manager import DataManager
    rclpy.init()
    node = rclpy.create_node("cloud_start_shape")
    received = []
    node.create_subscription(TaskStatus, "/task/status", received.append, 10)
    publisher = node.create_publisher(TaskStatus, "/task/status", 10)
    executor = SingleThreadedExecutor()
    executor.add_node(node)

    def page_start(episodes, episode_s):
        # What features/cloudInference/taskInfoWire.js sends for a start whose instruction is blank.
        info = TaskInfo()
        info.task_name = "Würfel"
        info.task_type = "inference"
        info.user_id = "schule-A"
        info.task_instruction = []          # a blank instruction is dropped
        info.policy_path = "user/act_model"
        info.fps = 30
        info.tags = ["v1_studio"]
        info.warmup_time_s, info.reset_time_s = 5, 5
        info.num_episodes, info.episode_time_s = episodes, episode_s
        return info

    def fields(message):
        return {name: (value if isinstance(value, (str, int, float, bool)) else list(value))
                for name, value in ((name, getattr(message, name)) for name in message.get_fields_and_field_types())}

    out = {"starts": []}
    for episodes, episode_s in ((5, 20), (0, 0)):     # the form's defaults; what the page sends for an empty field
        request = page_start(episodes, episode_s)
        manager = DataManager(save_root_path=Path(tempfile.mkdtemp()), robot_type="v1_studio", task_info=request,
                              upload_callback=lambda *a, **k: None)
        status = manager.get_current_record_status()
        start = {"single_task": manager._single_task, "sent": fields(page_start(episodes, episode_s)),
                 "request_after": fields(request), "status_is_request": status.task_info is request}
        received.clear()
        try:
            publisher.publish(status)
        except Exception as error:
            start["publish"] = f"{type(error).__name__}: {error}"
        else:
            executor.spin_once(timeout_sec=5.0)
            start["publish"] = "delivered"
            start["received"] = [fields(m.task_info) for m in received]
        out["starts"].append(start)
    one = TaskInfo()
    one.task_instruction = ["Greife den Würfel"]
    one.num_episodes, one.episode_time_s, one.fps = 7, 40, 30
    single = DataManager(save_root_path=Path(tempfile.mkdtemp()), robot_type="v1_studio", task_info=one,
                         upload_callback=lambda *a, **k: None).get_task_info()
    out["one_instruction"] = {"num_episodes": single.num_episodes, "episode_time_s": single.episode_time_s}
    print(json.dumps(out), flush=True)
"""


@pytest.mark.stack
def test_a_cloud_start_without_an_instruction_publishes_its_status():
    """Decided before the node boots on the runtime (C4-04's verifier, MAJOR-A; C4-05d): a Cloud-Inferenz start
    whose instruction is blank sends ``task_instruction: []``, so ``DataManager._single_task`` is False and the
    recorder runs such a task without a limit. That limit is the recorder's own (``_init_task_limits``): it once
    wrote ``1_000_000`` into the uint16 ``num_episodes`` and ``episode_time_s`` of the page's TaskInfo, which the
    fleet's rclpy cut to 16960 and the runtime refused (an ``OverflowError`` that ended the start with
    ``robot_error``), and C4-05's 65535 the page adopted into the student's Aufnahme form. The start's
    ``/task/status`` is delivered and carries exactly the TaskInfo the page sent, in a copy: the request object,
    which the cloud run keeps, is never written. A task with exactly one instruction keeps the limits it sent."""
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", textwrap.dedent(CLOUD_START_CHILD),
                             str(ENGINE)], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S,
                            stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr[-4000:]
    out = json.loads(result.stdout.strip().splitlines()[-1])
    assert len(out["starts"]) == 2
    for start in out["starts"]:
        assert start["single_task"] is False
        assert start["publish"] == "delivered", start["publish"]
        assert start["received"] == [start["sent"]]
        assert start["request_after"] == start["sent"]
        assert start["status_is_request"] is False
    assert [s["sent"]["num_episodes"] for s in out["starts"]] == [5, 0]
    assert out["one_instruction"] == {"num_episodes": 7, "episode_time_s": 40}
