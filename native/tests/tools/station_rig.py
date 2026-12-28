# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The product's supervisor with stand-in children, for the tests of the station (spec C, C4-08a). Everything it starts
is ended when the ``with`` ends, on every way out."""

from __future__ import annotations

import collections
from concurrent.futures import Future
import contextlib
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import own_computer  # noqa: E402
import product_path  # noqa: E402
import station_children  # noqa: E402
from edubotics_proc import log_drain, sandbox  # noqa: E402  (station_children put native/engine on the path)
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import protokoll, school_proxy, supervisor  # noqa: E402

KINDS = {supervisor.ARM_LINK: "arm-link", supervisor.ROBOT_TIER: "robot", supervisor.CAPTURE: "capture",
         supervisor.SANDBOX: "sandbox"}
WITHIN_S = 30.0          # the stand-ins say their first word 0.1 s after their start on a workstation


class Hops:
    """What the supervisor tells the front's hops, in its order."""

    def __init__(self, stage: station_children.Stage) -> None:
        self._stage = stage
        self.secrets: list = []

    def open(self, secret: str) -> None:
        self.secrets.append(secret)
        self._stage.note("hops", "open")

    def tier_event(self, event: dict) -> None:
        self._stage.note("hops", event["event"], event=event)

    def close(self) -> None:
        self._stage.note("hops", "close")


class Place:
    """This PC, as a start needs it."""

    def __init__(self) -> None:
        self.in_use_by = None
        self.whose = "mine"                      # another word: somebody else had the robot
        self.refuses = None
        self.takes_s = 0.0
        self.prepared = 0
        self.uses: list = []
        self.known_cameras: list = []
        self.boards: list = []                   # which arm it was, at each look that had an answer
        self.kit = {"roles": [{"path": "cam-a", "name": "Kamera", "arrived": 11, "sure": "alone", "role": "scene"}],
                    "used": ["scene"], "profile": "legacy"}

    def cameras(self) -> dict:
        return self.kit

    def board_is(self, number) -> None:
        self.boards.append(number)

    def camera_is(self, role, was, camera) -> None:
        self.known_cameras.append((role, was, camera))

    def take(self, use):
        self.uses.append(("take", use))
        return self.in_use_by

    def let_go(self, use) -> None:
        self.uses.append(("let go", use))

    def robot(self):
        return self.whose

    def environment(self) -> dict:
        return {**os.environ, "EDUBOTICS_ROBOT_TYPE": "v1_studio"}

    def capture_environment(self) -> dict:
        return {**self.environment(), "EDUBOTICS_CAMERA_BACKEND": "dshow"}

    def prepare(self, use) -> supervisor.Prepared:
        time.sleep(self.takes_s)
        self.prepared += 1
        if self.refuses:
            raise supervisor.Refused(self.refuses)
        return supervisor.Prepared(self.environment(), self.kit)



class Rig:
    """One station's supervisor. ``orders`` as in ``station_children.Stage.order``: ``robot={…}`` says how that child
    behaves."""

    def __init__(self, folder: Path, *, has_arm_link=True, has_capture=True, place=None, hops=None, tier=None,
                 capture_process=None, broker=None, arm=None, **orders) -> None:
        self.stage = station_children.Stage(folder / "stage")
        self.stage.order(**orders)
        self.place = place or Place()
        self.logs = folder / "logs"
        self.protokoll = protokoll.Protokoll(self.logs)
        self.supervisor = supervisor.Supervisor(
            hops or Hops(self.stage), self.place, self.protokoll, arm=arm,
            arm_link=station_children.ArmLink(self.stage.folder) if has_arm_link else None,
            capture=capture_process or (station_children.Capture(self.stage.folder) if has_capture else None),
            tier=tier or station_children.tier_argv(self.stage.folder))

        def until_the_rig_is_over() -> None:                 # it answers for as long as the station lives, which here is no process
            with contextlib.suppress(SystemExit):
                self.supervisor._run()
        self.supervisor._thread = threading.Thread(target=until_the_rig_is_over, daemon=True, name=self.supervisor._thread.name)
        self.processes: dict = {}
        self._real_tier = tier is not None
        self._broker = broker or station_children.broker_argv(self.stage.folder)
        self._started: collections.Counter = collections.Counter()
        self._newest: dict = {}                  # of each kind, known when it is started: it writes its own line later
        spawned = self.supervisor._spawn

        def watched(name, *details, **more):
            child = spawned(name, *details, **more)
            self.processes[child.process.pid] = self._newest[KINDS[name]] = child.process
            self._started[KINDS[name]] += 1
            return child
        self.supervisor._spawn = watched

    def __enter__(self) -> "Rig":
        self._look_up = school_proxy.SCHOOL_PROXY.look_up
        self.looked_up = []

        def look_up():
            self.looked_up.append(time.monotonic())
            return self._look_up()
        school_proxy.SCHOOL_PROXY.look_up = look_up
        self._broker, sandbox.broker_argv = sandbox.broker_argv, self._broker
        self._stderr, sys.stderr = sys.stderr, self.protokoll.tee(sys.stderr, "station")          # as the station does
        self.supervisor.start()
        return self

    def __exit__(self, *exc) -> None:
        school_proxy.SCHOOL_PROXY.look_up = self._look_up
        sandbox.broker_argv = self._broker
        if exc[0] is not None and self._real_tier:                # killed, it leaves its worker behind where there is no job
            self.supervisor.leave()
            with contextlib.suppress(TimeoutError):
                self.supervisor.done.result(WITHIN_S)
        self.supervisor.leave(session_end=True)
        self.supervisor._events.put(sys.exit)
        self.supervisor._thread.join(WITHIN_S)   # before its children are killed: it may be starting one more right now
        for process in list(self.processes.values()):
            process.kill()
        for process in list(self.processes.values()):
            process.wait(WITHIN_S)
        self.processes.clear()                   # each has the ends of two pipes
        self._newest.clear()
        log_drain.drain(SINK.pending)
        sys.stderr = self._stderr

    def ask(self, what: str, within_s: float = WITHIN_S) -> supervisor.Answer:
        return self.supervisor.ask(what).result(within_s)

    def up(self) -> "Rig":
        answer = self.ask("start")
        assert answer.outcome == supervisor.STARTED, (answer, self.stage.journal(), self.log())
        self.stage.wait_for("arm-link", "starts", self._started["arm-link"])       # nobody waits for it: it writes when it can
        return self

    def the_pair_is_connected(self) -> None:
        """The arm link has heard its tier. A start does not wait for that, and one that is still loading ends by itself with a
        tier that dies, whatever it was ordered to do."""
        end = time.monotonic() + WITHIN_S
        while not [heard for heard in self.stage.journal("arm-link", "asked")
                   if heard["message"] == "hello" and heard["pid"] == self._newest["arm-link"].pid]:
            assert time.monotonic() < end, self.stage.journal()
            time.sleep(0.01)

    def wait_for(self, *phases, within_s: float = WITHIN_S) -> None:
        end = time.monotonic() + within_s
        while self.supervisor.phase not in phases:
            assert time.monotonic() < end, f"{self.supervisor.phase}, not {phases}: {self.stage.journal()}"
            time.sleep(0.005)

    def kill(self, who: str) -> None:
        """The newest process of a kind dies, as at a crash or „Task beenden“."""
        self._newest[who].kill()

    def freeze(self, who: str) -> None:
        import signal

        os.kill(self._newest[who].pid, signal.SIGSTOP)

    def alive(self) -> int:
        """Of an environment that is down. The broker of the programs is told to end and nobody waits for it, but this."""
        if (broker := self._newest.get("sandbox")) is not None:
            broker.wait(WITHIN_S)
        return sum(process.poll() is None for process in self.processes.values())

    def files(self) -> dict:
        """The end of each log file there is, for a failure's message."""
        return {path.name: path.read_text("utf-8")[-3000:] for path in self.logs.glob("*.log")}

    def log(self) -> list:
        """The ring, once the station's own last lines are in it."""
        log_drain.drain(SINK.pending)
        return [line for _, line in self.protokoll.since(0)]


def order_of(journal: list, *wanted) -> list:
    """The ``(who, what)`` of a journal that are in ``wanted``, by the clock."""
    return [(entry["who"], entry["what"]) for entry in sorted(journal, key=lambda entry: entry["at"])
            if (entry["who"], entry["what"]) in wanted]


STATION = product_path.CODE + """
import json, sys, threading, time
from pathlib import Path
tools, folder, values = sys.argv[1:4]
sys.argv[1:] = sys.argv[4:]
sys.path.insert(0, tools)
import station_children
from edubotics_station import __main__ as station, arm_watch, netcheck, policy, static, supervisor, system_api
values = json.loads(values)
if values.pop("HANGS", False):                       # what reads the network or empties a disk, for a minute
    netcheck.run = lambda: (print("it checks", file=sys.stderr, flush=True), time.sleep(60))
    system_api.SystemApi._wipe = lambda self: (print("it wipes", file=sys.stderr, flush=True), time.sleep(60))
if refused := values.pop("REFUSED", None):           # what the school's policy is told: the sentence and the log's line
    def read(*given):
        raise policy.Refused(*refused)
    policy.read = read
if data_root := values.pop("DATA_ROOT", None):       # the policy's own folder for this account's data
    decide = policy.read
    policy.read = lambda *given: decide(*given)._replace(user_root=Path(data_root))
if account := values.pop("ACCOUNT", None):           # one of this PC's: its number, its name, and the robot they share
    from edubotics_proc import kit_calib
    from edubotics_station import ports
    real, listens = ports.user_sid(), ports.listener_account
    ports.user_sid, ports.account_name = (lambda: account[0]), (lambda: account[1])
    # What this process' own account listens on is that account's, too: Windows names the real one, and the front passes no other.
    ports.listener_account = lambda port: account[0] if listens(port) in (real, account[0]) else None
    kit_calib.ensure_own_folder = lambda root, sid, _: ((own := Path(root, "calib", sid)).mkdir(parents=True, exist_ok=True), own)[1]
    alone = policy.read
    policy.read = lambda *given: alone(*given)._replace(kit_root=Path(account[2]))
board, own_arm_link, pc, tier = (values.pop(name, None) for name in ("BOARD", "ARM_LINK", "CAMERAS", "TIER"))
if not (board or own_arm_link):                      # stand-ins record nothing, and a test's own folder has a long name; the product's robot tier
    policy.long_paths = lambda: True                 # would lose a recording there after its first take, and the station refuses it (``home_of``)
if values.pop("THREADS", False):                     # which ones there are at the start of each child
    spawned = supervisor.spawn.spawn_child
    def noted(*given, **more):
        print("threads:", *(thread.name for thread in threading.enumerate()), file=sys.stderr, flush=True)
        return spawned(*given, **more)
    supervisor.spawn.spawn_child = noted
for name, value in values.items():
    setattr(next(module for module in (supervisor, arm_watch, static) if hasattr(module, name)), name, value)
the_products = supervisor.children
supervisor.children = lambda: {"arm_link": station_children.ArmLink(folder), "capture": station_children.Capture(folder),
                               "tier": station_children.tier_argv(folder)}
if board or own_arm_link:                            # the product's own children, and where its board is (``robot_stand``) …
    from edubotics_proc import spawn
    from edubotics_station.armlink_adapter import ArmLink
    class AtThatPort(ArmLink):
        def argv(self, ipc_handle):
            if own_arm_link:                         # … or how its arm link begins (``test_whole_chain``)
                return spawn.python_argv("-c", own_arm_link, "--ipc-handle", str(ipc_handle))
            return [*super().argv(ipc_handle), "--follower", board, "--leader", "none"]
    supervisor.children = lambda: {**the_products(), "arm_link": AtThatPort(), **cameras}
    cameras = {}
    if pc:                                           # its capture process with the cameras of a simulated PC
        import capture_rig, types
        cameras["capture"] = capture_rig.Adapter(types.SimpleNamespace(folder=Path(pc)))
    if tier:                                         # its robot tier, and what runs in it first (``lesson_rig``)
        import product_path
        code = product_path.CODE + f"sys.path.append({tools!r}); {tier}; from edubotics_robot.__main__ import main; sys.exit(main())"
        cameras["tier"] = lambda *given: spawn.python_argv("-c", code, *supervisor.tier_argv(*given)[-(4 + given[2]):])
station.entry(sys.argv[1:])
"""


class NoChildren:
    """A station's supervisor and its last resort, for a test of what serves the page alone."""

    def __init__(self) -> None:
        self.done: Future = Future()
        self.told: list = []

    def start(self) -> None:
        self.told.append("start")

    def arm(self) -> None:
        self.told.append("arm")

    def leave(self, session_end: bool) -> None:
        self.told.append(("leave", session_end))
        if not self.done.done():
            self.done.set_result(None)


HOST = """
import json, sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
from station_rig import StationProcess
station = StationProcess(Path(sys.argv[3]), json.loads(sys.argv[4]), **json.loads(sys.argv[5]))
station.__enter__()
station.start_the_environment()
print(station.process.pid, station.port, flush=True)
sys.stdin.read()
"""


def killed_host(folder: Path, values: dict, **orders) -> tuple:
    """``(pid, port)`` of a station whose environment runs and whose host, a process of its own, was killed just now: every
    end the host held of its pipes is gone, as Windows leaves them."""
    import json

    from edubotics_proc import spawn

    here = Path(__file__).resolve().parent
    argv = spawn.python_argv("-c", HOST, str(here), str(here.parent), str(folder), json.dumps(values), json.dumps(orders))
    host = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        said = host.stdout.readline().split()
        assert len(said) == 2, "the host could not start its station"
        return int(said[0]), int(said[1])
    finally:
        host.kill()
        host.wait(WITHIN_S)
        host.stdin.close()
        host.stdout.close()


def a_port_of_its_own() -> int:
    """One a station may have, that no other test's station looks for (they all derive the account's), and that no system
    hands to a connection on its way out: Linux from 32768 on, the others from 49152."""
    import secrets

    from edubotics_proc import net

    for _ in range(1000):
        port = 10_000 + secrets.randbelow(15_000)
        with contextlib.suppress(OSError):
            net.listen_exclusive(port=port).close()
            return port
    raise AssertionError("nothing may listen here at all")


def home_of(folder: Path) -> Path:
    """An account's ``LOCALAPPDATA``, always the same for a ``folder``. On Windows as short as a real one, for the product's own robot tier: below
    a longer one no recording fits (``robot_env.ROOT_MAX``)."""
    import atexit
    import hashlib
    import shutil

    if sys.platform != "win32":
        return folder / "local"
    home = Path(os.path.realpath(os.environ["LOCALAPPDATA"]), hashlib.blake2s(str(folder).encode(), digest_size=4).hexdigest())
    if not home.exists():
        home.mkdir()
        atexit.register(shutil.rmtree, home, ignore_errors=True)
    return home


class StationProcess:
    """The whole station as the host starts it, a process of its own, with stand-in children: what is left of them when it
    is stopped, killed or left alone. ``values`` replace constants of ``supervisor`` or ``arm_watch``; ``HANGS``, ``REFUSED``
    and ``THREADS`` are ``STATION``'s, like ``DATA_ROOT``, ``ACCOUNT``, ``BOARD``, ``ARM_LINK``, ``CAMERAS`` and ``TIER``; without ``reads`` the
    host lives and reads nothing the station says. ``python``: the interpreter it and its children run on. ``web``: a build of the page.
    ``home``: the account's ``LOCALAPPDATA``."""

    def __init__(self, folder: Path, values=None, reads: bool = True, python=None, web=None, home=None, **orders) -> None:
        import json
        import secrets
        import threading

        from edubotics_proc import channel, spawn
        from test_front_local_zone import write_web

        self.stage = station_children.Stage(folder / "stage")
        self.stage.order(**orders)
        home = home or folder / "local"
        self.root = home / "EduBoticsStation"
        port = a_port_of_its_own()
        settings_file = Path((values or {}).get("DATA_ROOT", self.root), "settings.json")
        settings_file.parent.mkdir(parents=True, exist_ok=True)
        settings_file.write_text(json.dumps({"port": port}))
        self._given = port
        self.channel, end = channel.pair()
        argv = spawn.python_argv("-c", STATION, str(Path(__file__).resolve().parent), str(self.stage.folder), json.dumps(values or {}),
                                 "--control", str(end.number), "--web", str(web or write_web(folder)))
        argv[0] = str(python or argv[0])
        environment = {name: value for name, value in os.environ.items() if not name.startswith(("EDUBOTICS_", "HF_"))}
        self.key = secrets.token_urlsafe(32)
        self.process = spawn.spawn_child(argv, inherit_handles=[end.number], stdin_lines=(self.key,), kill_on_close=False,
                                         env={**environment, "LOCALAPPDATA": str(home)})
        end.close()
        self._cookie = ""
        self.output: list = []
        self._pumps = [threading.Thread(target=self._pump, args=(stream,), daemon=True)
                       for stream in (self.process.stdout, self.process.stderr) if reads]
        for pump in self._pumps:
            pump.start()

    def _pump(self, stream) -> None:
        for raw in stream:
            if own_computer.STATION_SAYS not in (line := raw.decode("utf-8", "replace").rstrip("\r\n")):
                self.output.append(line)

    def __enter__(self) -> "StationProcess":
        try:
            self.port = self._event("port")["port"]
            assert self.port == self._given, "it is where another test's station may be, and is mistaken for it"
            self._event("ready")
            self.stage.wait_for("arm-link", "exits")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        import signal

        self.process.kill()
        self.process.wait(WITHIN_S)
        for entry in self.stage.journal(None, "starts"):          # on Windows the station's job ended them with it
            if os.name == "posix":
                try:
                    os.kill(entry["pid"], signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self.channel.close()

    def _event(self, name: str) -> dict:
        end = time.monotonic() + WITHIN_S
        while time.monotonic() < end:
            event = self.channel.receive(1.0)
            if event is not None:
                assert event["event"] == name, (event, self.output)
                return event
        raise AssertionError(f"no {name}: {self.output}")

    def click(self, method: str, path: str, body: bytes = b"{}", under: str = "/api/system"):
        """The window's request, sent; its connection, whose answer is not waited for."""
        import http.client

        page = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        if not self._cookie:
            page.request("GET", f"/__session?k={self.key}&next=%2F")
            self._cookie = page.getresponse().getheader("Set-Cookie").split(";")[0]
            page.close()
        page.request(method, under + path, body,
                     {"Cookie": self._cookie, "Origin": f"http://127.0.0.1:{self.port}"})
        return page

    def start_the_environment(self) -> None:
        page = self.click("POST", "/environment/start")
        answer = page.getresponse()
        said = answer.read()
        page.close()
        assert answer.status == 200, (said, self.output)
        self.stage.wait_for("capture", "bridge_start")
        self.stage.wait_for("arm-link", "starts", 2)                               # the look's was the first

    def ended(self, within_s: float = WITHIN_S) -> int:
        code = self.process.wait(within_s)
        for pump in self._pumps:
            pump.join(WITHIN_S)
        return code

    def pids(self) -> list:
        return [entry["pid"] for entry in self.stage.journal(None, "starts")]


def is_alive(pid: int) -> bool:
    if os.name == "posix":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    handle = kernel32.OpenProcess(0x00100000, False, pid)              # SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102        # WAIT_TIMEOUT: it runs
    finally:
        kernel32.CloseHandle(handle)
