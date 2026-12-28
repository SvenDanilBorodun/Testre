# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``/api/system`` answers what the page reads (spec C, C4-08a acceptance 1, 2, 3, 12, 13; Appendix 4 B4).

The Pi agent's answers are recorded from the agent itself (``tools/record_system_contract.py``); the station's come from
its real front, supervisor, kit and settings, with stand-in children. Every outcome of every route has the same status,
keys and types, but for what ``system_contract_intentional.py`` names.
"""

from __future__ import annotations

import asyncio
import base64
import collections
from concurrent.futures import Future
import hashlib
import json
import os
from pathlib import Path
import random
import socket
import subprocess
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_ntfs  # noqa: E402
import hostile  # noqa: E402
import reads  # noqa: E402
import record_system_contract as recorder  # noqa: E402
import station_children  # noqa: E402
from station_rig import Rig  # noqa: E402
import system_contract_intentional as intentional  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_station import (  # noqa: E402
    arm_watch, calibration, kit_state, legacy_product, netcheck, policy, robot_env, settings, supervisor, system_api, texts_de)
from test_front_local_zone import RunningFront  # noqa: E402

pytestmark = pytest.mark.stack
CONTRACT = json.loads(recorder.FIXTURE.read_text("utf-8"))
MAX, EVA = policy.Account(fake_ntfs.A, "SCHULE\\max"), policy.Account(fake_ntfs.B, "eva")
NO_ARM = {"follower_code": "no_board", "follower_message": "Es wurde kein EduBotics-Roboterarm gefunden.",
          "leader_message": "Der Leader-Arm wurde nicht gefunden."}
NO_LEADER = {**station_children.FOUND, "leader_code": "leader_absent", "leader_state": "absent", "leader_port": None,
             "leader_message": "Der Leader-Arm wurde nicht gefunden."}


class Station(Rig):
    """The whole ``/api/system`` of one account on its real front, with stand-in children."""

    def __init__(self, folder: Path, *, account=MAX, kit_root=None, for_machine=False, **orders) -> None:
        self.kit = kit_state.KitState(kit_root or folder / "kit", for_machine, account)
        self.root = folder / "root"
        self.root.mkdir(parents=True, exist_ok=True)
        self.policy = policy.Policy(for_machine, False, "managed" if for_machine else "self", self.root, folder / "webview",
                                    self.kit.root)
        place = robot_env.Place(self.root, self.root / "settings.json", self.kit)
        self.front = RunningFront(folder)
        self.closed: list = []                                   # at each wish to end the app: the phase, and who still ran
        super().__init__(folder, place=place, arm=self.kit.arm, **orders)

    def __enter__(self) -> "Station":
        super().__enter__()
        try:
            self.front.__enter__()
            self.front.front.system_api = system_api.SystemApi(self.supervisor, self.kit, self.policy, self.protokoll, "3.0.1",
                                                                 lambda: self.closed.append((self.supervisor.phase, *filter(
                                                                     self.supervisor.runs, (supervisor.ARM_LINK, supervisor.ROBOT_TIER)))))
            self.wait_for(supervisor.DOWN)                       # the look at the start of the app
            self.let_go()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self.front.__exit__()
        super().__exit__(*exc)
        self.kit.release()

    def let_go(self) -> None:
        """Until this station holds the robot no more: a thread beside the supervisor lets go of it."""
        end = time.monotonic() + 10
        while self.kit.holds:
            assert time.monotonic() < end
            time.sleep(0.002)

    def ask(self, method: str, path: str = "", body=None, within_s: float = 60.0) -> tuple:
        if not path:                                             # the rig's own: the supervisor is asked itself
            return super().ask(method)
        data = b"" if body is None else json.dumps(body).encode() if not isinstance(body, bytes) else body
        head = self.front.head("/api/system" + path, method=method, origin="ours",
                               headers=["Connection: close", f"Content-Length: {len(data)}"])
        with socket.create_connection(("127.0.0.1", self.front.port), timeout=within_s) as client:
            client.sendall(head + data)
            got, end = b"", time.monotonic() + 2 * within_s
            while chunk := client.recv(65536):
                got += chunk
                assert time.monotonic() < end, got[-300:]
        head, _, content = got.partition(b"\r\n\r\n")
        return int(head.split()[1]), json.loads(content) if b"application/json" in head else content


@pytest.fixture(autouse=True)
def disk(monkeypatch):
    security = fake_ntfs.Security(MAX.sid)
    monkeypatch.setattr(kit_calib, "SYSTEM", security)
    monkeypatch.setattr(kit_state, "HELD_PATIENCE_S", 0.2)
    monkeypatch.setattr(system_api, "BUSY_WAIT_S", 0.3)
    monkeypatch.setattr(policy, "long_paths", lambda: True)             # a test's own folder has a long name
    return security


def test_the_fixture_is_what_the_agent_answers():
    """In a process of its own: the agent reads its environment and its files once."""
    run = subprocess.run([sys.executable, str(Path(recorder.__file__)), "--check"], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, "the agent's answers changed: record_system_contract.py --write, and look at the diff\n" + run.stderr


def test_every_route_of_the_agent_is_in_the_fixture_or_has_no_json():
    recorded = {(entry["method"], entry["path"]) for entry in CONTRACT}
    routes = recorder.routes_of_the_agent()
    assert len(routes) > 25 and routes - recorded == set(intentional.NO_JSON)


def test_a_route_only_the_station_has_is_named(tmp_path):
    with Station(tmp_path) as station:
        own = set(station.front.front.system_api._routes) - recorder.routes_of_the_agent()
        assert own == set(intentional.OWN_ROUTES)


def outcome(method: str, path: str, name: str) -> dict:
    (found,) = [entry for entry in CONTRACT if (entry["method"], entry["path"], entry["outcome"]) == (method, path, name)]
    return found


def same(expected, given, where) -> list:
    """What differs between two shapes; an empty list says nothing about its entries."""
    if isinstance(expected, dict) and isinstance(given, dict):
        return [difference for key in expected.keys() | given.keys()
                for difference in ([f"{where}.{key}: only one has it"] if key not in expected or key not in given
                                   else same(expected[key], given[key], f"{where}.{key}"))]
    if isinstance(expected, list) and isinstance(given, list):
        return same(expected[0], given[0], where + "[]") if expected and given else []
    return [] if expected == given else [f"{where}: {expected}, not {given}"]


def held_to_the_contract(answered: dict) -> None:
    """``{(method, path, outcome): (status, answer)}`` against the fixture and the intentional differences."""
    wrong, unused = [], {(key, name) for table in (intentional.MORE, intentional.FEWER) for key, names in table.items()
                         for name in names} | set(intentional.OTHER_TYPES)
    for (method, path, name), (status, answer) in answered.items():
        expected = outcome(method, path, name)
        elsewhere, _ = intentional.NOT_HERE.get((method, path, name), (None, ""))
        if status != (elsewhere or expected["status"]):
            wrong.append(f"{method} {path}, {name}: {status} {answer}")
            continue
        if elsewhere is not None:
            continue
        given, wanted = recorder.shape(answer), dict(expected["shape"])
        for key in intentional.MORE.get((method, path), {}):
            of_list, inside, last = key.rpartition("[].")
            more, less = (given[of_list][0], wanted[of_list][0]) if inside else (given, wanted)
            if last in more and last not in less:
                del more[last]
                unused.discard(((method, path), key))
        for key in intentional.FEWER.get((method, path), {}):
            if key in wanted and key not in given:
                del wanted[key]
                unused.discard(((method, path), key))
        for difference in same(wanted, given, f"{method} {path}, {name}"):
            key = next((key for key in intentional.OTHER_TYPES if key[:2] == (method, path) and f".{key[2]}:" in difference), None)
            unused.discard(key) if key else wrong.append(difference)
    assert wrong == [] and unused == set()


def key_file(root: Path) -> dict:
    point = b"\x04" + bytes(range(64))
    key = {"v": 1, "enc": "ecdh-p256", "kid": hashlib.sha256(point).hexdigest()[:16],
           "pub": base64.urlsafe_b64encode(point).decode().rstrip("=")}
    (root / "run" / "robot-key").mkdir(parents=True, exist_ok=True)
    (root / "run" / "robot-key" / robot_env.KEY_FILE).write_text(json.dumps(key))
    return key


def test_status_keys_and_types(tmp_path, monkeypatch):
    """Acceptance 1, for every route and outcome."""
    monkeypatch.setattr(netcheck, "run", lambda: netcheck._result([("cloud", "x", True, "")]))
    whole = {"confirm": True, "confirm_again": True, "confirm_text": " zurücksetzen "}
    scene = {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]}                         # the page's own body
    answered: dict = {}

    def note(name: str, method: str, path: str, body=None) -> None:
        answered[method, path.partition("?")[0], name] = station.ask(method, path, body)
    with Station(tmp_path, arm_link={"verdict": NO_ARM}) as station:
        note("up", "GET", "/health")
        note("nothing connected", "GET", "/status")
        note("no arm", "POST", "/scan-arms", {"force": True})
        note("not ready", "POST", "/environment/start", {})
        note("no leader", "POST", "/roboter-studio/leader-disable", {})
        note("no leader", "POST", "/roboter-studio/leader-enable", {})
        station.stage.order(arm_link={"verdict": {**NO_ARM, "follower_code": "board_bus_silent"}})
        note("the leader alone", "POST", "/scan-arms", {"force": True})
        station.stage.order(arm_link={}, robot={"ready": False})
        note("found", "POST", "/scan-arms", {"force": True})
        starting = threading.Thread(target=station.ask, args=("POST", "/environment/start", {}))
        starting.start()
        station.wait_for(supervisor.STARTING)
        note("busy", "POST", "/environment/start", {})
        note("stopped", "POST", "/environment/stop", {})
        starting.join(30)
        station.stage.order(robot={"ready": False, "exit_code": 1})
        note("failed", "POST", "/environment/start", {})
        station.stage.order(robot={})
        note("found", "GET", "/cameras/scan")
        note("no device named", "GET", "/cameras/preview")
        note("a device nobody found", "GET", "/cameras/preview?device=http://x")
        note("stopped", "POST", "/cameras/preview/stop", {})
        note("no list", "POST", "/cameras/roles", {"cameras": 7})
        note("no such role", "POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "x"}]})
        note("a role this robot has not", "POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "gripper"}]})
        note("the tower without a camera", "POST", "/scene-camera-profile", {"profile": "tower_v1"})
        note("set", "POST", "/cameras/roles", scene)
        note("an entry without a path", "POST", "/cameras/roles", {"cameras": [{"role": "scene"}]})
        note("two for one role", "POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"},
                                                                        {"path": "cam-b", "arrived": "12", "role": "scene"}]})
        note("no such profile", "POST", "/scene-camera-profile", {"profile": "x"})
        note("set", "POST", "/scene-camera-profile", {"profile": "legacy"})
        note("the robot it is", "POST", "/robot-type", {"robot_type": "v1_studio"})
        note("another robot", "POST", "/robot-type", {"robot_type": "omx_full"})
        note("none named", "POST", "/robot-type", {})
        note("cloud only", "POST", "/environment/start", {"cloud_only": True})
        note("none", "GET", "/robot-key")
        note("started", "POST", "/environment/start", {})
        note("runs already", "POST", "/environment/start", {})
        key = key_file(station.root)
        note("there", "GET", "/robot-key")
        assert answered["GET", "/robot-key", "there"][1]["key"] == {name: key[name] for name in ("enc", "kid", "pub")}
        note("everything connected", "GET", "/status")
        note("up", "GET", "/roboter-studio/status")
        note("nothing new", "GET", "/update/check")
        note("no such job", "GET", "/update/status/none")
        note("all fine", "GET", "/netzwerk-check")
        note("started", "POST", "/update", {})
        note("not confirmed", "POST", "/factory-reset", {})
        note("the word is missing", "POST", "/factory-reset", {"confirm": True, "confirm_again": True})
        note("confirmed by words", "POST", "/factory-reset", {**whole, "confirm": "true", "confirm_again": "true"})
        note("done", "POST", "/factory-reset", whole)
        note("an unknown path", "GET", "/nothing")
        note("an unknown path", "POST", "/nothing", {})
        for method, path, name in intentional.NOT_HERE:
            if intentional.NOT_HERE[method, path, name][0] == 404:
                note(name, method, path, {})
    monkeypatch.setattr(system_api.SystemApi, "_wipe", lambda self: (["videos"], False))
    with Station(tmp_path / "second") as station:
        note("failed", "POST", "/factory-reset", whole)
        station.supervisor._machine.phase = supervisor.STOPPING      # somebody else's stop runs, whoever asks what
        for path in ("/scan-arms", "/environment/start"):
            note("busy", "POST", path, {})
        station.supervisor._machine.phase = supervisor.DOWN
    held_to_the_contract(answered)
    recorded = {(entry["method"], entry["path"], entry["outcome"]) for entry in CONTRACT}
    nowhere = {key for key, (status, _) in intentional.NOT_HERE.items() if status is None}
    tested_beside = {("POST", "/environment/stop", "does not end"), ("POST", "/environment/stop", "busy"),
                     ("POST", "/cameras/roles", "busy"), ("POST", "/scene-camera-profile", "busy")}
    assert recorded - set(answered) == nowhere | tested_beside


def test_a_stop_is_never_told_to_wait_and_says_when_it_failed(tmp_path, monkeypatch):
    """On the Pi „Stoppen“ is refused while a start runs; here it ends the start. A child no kill ends is said as on the
    Pi: the arm may still be under power."""
    monkeypatch.setattr(supervisor, "ROBOT_TIER_STOP_BUDGET_S", 0.3)
    monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
    monkeypatch.setattr(supervisor._Child, "kill", lambda child: None)
    with Station(tmp_path, robot={"ignores_shutdown": True}) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        status, answer = station.ask("POST", "/environment/stop", {})
        assert (status, answer) == (500, {"ok": False, "message": texts_de.STUCK_DE})
        assert not same(outcome("POST", "/environment/stop", "does not end")["shape"], recorder.shape(answer), "stop")
        monkeypatch.undo()


# ── how it ended, for every page and every window ────────────────────────────────────────────────────────────

def just_now(noted: dict) -> dict:
    """Without its age, which is that of a moment ago (a busy runner's moment)."""
    assert noted["age_s"] in range(60)
    return {key: value for key, value in noted.items() if key != "age_s"}


def test_the_status_says_how_a_start_ended_and_how_old_that_is(tmp_path, monkeypatch):
    """The page that asked may be on another tab, reloaded or closed by then; and a crash is nobody's answer."""
    monkeypatch.setattr(supervisor, "RESPAWN_S", 0.05)

    def end_said():
        return station.ask("GET", "/status")[1]["last_end"]
    with Station(tmp_path, robot={"ready": False, "exit_code": 1}) as station:
        assert end_said() is None
        status, answer = station.ask("POST", "/environment/start", {})
        assert (status, just_now(end_said())) == (500, {"code": "crashed", "message": answer["message"]})
        assert answer["message"] == texts_de.TIER_KEEPS_ENDING_DE
        for path in ("/environment/stop", "/scan-arms", "/cameras/preview/stop"):
            station.ask("POST", path, {})
        ended, at = station.supervisor.last_end
        station.supervisor.last_end = ended, at - 3600                 # an hour later
        assert end_said()["age_s"] in range(3600, 3660)
        station.stage.order(robot={}, arm_link={"verdict": NO_ARM})
        monkeypatch.setattr(supervisor, "FRESH_S", 0.0)
        assert station.ask("POST", "/environment/start", {})[1]["message"] == NO_ARM["follower_message"]
        assert just_now(end_said()) == {"code": "not_ready", "message": NO_ARM["follower_message"]}
        station.stage.order(arm_link={})
        station.ask("POST", "/scan-arms", {"force": True})
        assert end_said() is None, "the arms are fine now"
        assert station.ask("POST", "/environment/start", {}) == (200, {"ok": True, "message": texts_de.STARTED_DE})
        assert end_said() is None
        station.ask("POST", "/environment/stop", {})
        assert end_said() is None


@pytest.mark.parametrize("outcome", [supervisor.NOT_READY, supervisor.NOT_PREPARED, supervisor.LOST, supervisor.CANCELLED,
                                     supervisor.CRASHED, supervisor.NO_READY, supervisor.STUCK, supervisor.BROKE,
                                     supervisor.LOOK_HUNG])
def test_every_end_has_its_sentence_in_the_status(tmp_path, outcome):
    with Station(tmp_path) as station:
        station.supervisor.last_end = (supervisor.Answer(outcome, "Weil es so ist."), time.monotonic())
        said = station.ask("GET", "/status")[1]["last_end"]
        assert said["code"] == outcome.replace(" ", "_") and said["message"] == {
            supervisor.NOT_READY: "Weil es so ist.", supervisor.NOT_PREPARED: "Weil es so ist.",
            supervisor.LOST: texts_de.NOT_BACK_DE.format(why="Weil es so ist."), supervisor.CANCELLED: texts_de.CANCELLED_DE,
            supervisor.CRASHED: texts_de.TIER_KEEPS_ENDING_DE, supervisor.NO_READY: texts_de.TIER_NOT_READY_DE,
            supervisor.STUCK: texts_de.START_FAILED_DE, supervisor.BROKE: texts_de.BROKE_DE,
            supervisor.LOOK_HUNG: texts_de.LOOK_FAILED_DE}[outcome]


def test_a_start_whose_look_hangs_speaks_of_the_look_alone(tmp_path, monkeypatch):
    """Nothing ran: no word of an arm under power, and one sentence for the click and for whoever comes later (R1-N3)."""
    kill = supervisor._Child.kill
    with Station(tmp_path) as station:
        station.wait_for(supervisor.DOWN)
        station.stage.order(arm_link={"look_hangs": True})
        monkeypatch.setattr(supervisor, "FRESH_S", 0.0)
        monkeypatch.setattr(supervisor, "LOOK_S", 0.3)
        monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
        monkeypatch.setattr(supervisor._Child, "kill", lambda child: None)
        assert station.ask("POST", "/environment/start", {}) == (500, {"ok": False, "message": texts_de.LOOK_FAILED_DE})
        status = station.ask("GET", "/status")[1]
        assert just_now(status["last_end"]) == {"code": "look_hung", "message": texts_de.LOOK_FAILED_DE}
        assert status["arm"]["warning"] == ""
        assert station.ask("POST", "/scan-arms", {"force": True}) == (500, {"ok": False, "message": texts_de.LOOK_FAILED_DE})
        monkeypatch.setattr(supervisor._Child, "kill", kill)
        station.wait_for(supervisor.DOWN)


def test_a_run_that_broke_is_no_start_that_failed(tmp_path, monkeypatch):
    """It ran, its tier died, and its arm link could not be ended (R1-N3)."""
    kill = supervisor._Child.kill
    monkeypatch.setattr(supervisor, "ARM_LINK_END_S", 0.3)
    monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
    with Station(tmp_path) as station:
        station.wait_for(supervisor.DOWN)
        station.stage.order(arm_link={"ignores_the_end": True})
        assert station.ask("POST", "/environment/start", {})[0] == 200
        station.the_pair_is_connected()
        monkeypatch.setattr(supervisor._Child, "kill", lambda child: None)
        station.kill("robot")
        end = time.monotonic() + 30
        while (said := station.ask("GET", "/status")[1])["last_end"] is None:
            assert time.monotonic() < end, station.log()[-40:]
            time.sleep(0.02)
        assert just_now(said["last_end"]) == {"code": "broke", "message": texts_de.BROKE_DE}
        assert said["arm"]["warning"] == texts_de.STUCK_DE
        monkeypatch.setattr(supervisor._Child, "kill", kill)
        station.wait_for(supervisor.DOWN)


def test_one_answer_holds_one_moment(tmp_path, monkeypatch):
    """The tier dies while the answer waits for this PC's address: whatever it says of the environment, the arm fits to it."""
    monkeypatch.setattr(supervisor, "RESPAWN_S", 60.0)
    with Station(tmp_path, robot={"arm": {"torqued": True}}) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        address = system_api._lan_ip

        def it_dies_meanwhile() -> str:
            station.kill("robot")
            station.wait_for(supervisor.WAITING)
            return address()
        monkeypatch.setattr(system_api, "_lan_ip", it_dies_meanwhile)
        said = station.ask("GET", "/status")[1]
        assert (said["environment"], said["robot_tier_up"], said["arm"]["torqued"]) == ("waiting", False, None)
        assert said["arm"]["warning"] == texts_de.ARM_DE[arm_watch.ALONE]


def test_whoever_sees_a_phase_sees_what_belongs_to_it(tmp_path, monkeypatch):
    """The answer reads the phase first and the supervisor sets it last, so nothing in it is older than its phase."""
    monkeypatch.setattr(supervisor, "RESPAWN_S", 60.0)
    seen = {}

    class Watched(supervisor.Supervisor):
        def __setattr__(self, name, value) -> None:
            if name == "phase" and value == supervisor.ENDING:
                seen.update(torqued=self.verdict.torqued, alone=self.arm_is_alone)
            super().__setattr__(name, value)
    monkeypatch.setattr(supervisor, "Supervisor", Watched)
    with Station(tmp_path, robot={"arm": {"torqued": True}}) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        station.kill("robot")
        station.wait_for(supervisor.WAITING)
    assert seen == {"torqued": None, "alone": arm_watch.ALONE}
    source = Path(system_api.__file__).read_text("utf-8")
    status = source[source.index("async def _status("):source.index("def _last_end(")]
    assert status.count("await") == 1, "and after what waits, nothing waits"
    phase = status.index("self._supervisor.phase")
    assert phase == status.index("self._supervisor") < status.index("self._last_end()") and status.count("self._supervisor.phase") == 1


SEEN = ("phase", "last_end", "stuck", "verdict", "robot", "capture_state", "takes_pictures", "sandbox", "arm_is_alone")


class Interrupted:
    """A supervisor whose reader is stopped once: so many ``reads`` of it at one moment, whatever comes after at a later one."""

    def __init__(self, first: dict, reads: int, then: dict) -> None:
        self._moments, self._reads = (first, then), reads

    def __getattr__(self, name: str):
        self._reads -= 1
        return self._moments[self._reads < 0][name]


@pytest.mark.parametrize("stuck, hung_s", [(False, 0.0), (True, 0.0), (True, arm_watch.LETS_GO_S)],
                         ids=["a crash", "a part that cannot be ended", "nor for longer than the board holds"])
def test_no_answer_tells_of_an_end_without_its_arm(tmp_path, monkeypatch, stuck, hung_s):
    """A tier dies with the arm under power. What the supervisor sets then is filmed, and the answer read off the film with every
    interruption there can be."""
    film, kill = [], supervisor._Child.kill

    def filmed(station) -> None:
        film.append({**{name: getattr(station, name) for name in SEEN}, "runs": lambda child: False})

    class Filmed(supervisor.Supervisor):
        def __setattr__(self, name, value) -> None:
            super().__setattr__(name, value)
            if name in SEEN and film:
                filmed(self)
    monkeypatch.setattr(supervisor, "Supervisor", Filmed)
    monkeypatch.setattr(supervisor, "CRASHES", 1)
    monkeypatch.setattr(supervisor, "ARM_LINK_END_S", 0.3)
    monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
    with Station(tmp_path, robot={"arm": {"torqued": True}}) as station:
        station.stage.order(arm_link={"ignores_the_end": stuck})
        assert station.ask("POST", "/environment/start", {})[0] == 200
        station.the_pair_is_connected()
        for name in ("tier_is_gone", "pair_is_gone"):
            def noted(done=getattr(station.supervisor.arm, name)) -> None:
                done()
                filmed(station.supervisor)
            monkeypatch.setattr(station.supervisor.arm, name, noted)
        end = time.monotonic() + 30
        while station.supervisor.arm_is_alone:
            assert time.monotonic() < end
            time.sleep(0.01)
        filmed(station.supervisor)                                   # from here on
        monkeypatch.setattr(supervisor._Child, "kill", (lambda child: None) if stuck else kill)
        station.kill("robot")
        station.wait_for(supervisor.ENDING if stuck else supervisor.DOWN)
        while station.supervisor.last_end is None:
            assert time.monotonic() < end
            time.sleep(0.01)
        if hung_s:
            station.supervisor.arm.until -= hung_s
            film.clear()                                             # no answer takes that long
            filmed(station.supervisor)
        monkeypatch.setattr(supervisor._Child, "kill", kill)
        station.wait_for(supervisor.DOWN)
        seen, robot = station.kit.last_read(), station.supervisor.robot
        api = system_api.SystemApi(None, types.SimpleNamespace(
            last_read=lambda: seen, holder=lambda: None, arm_left_s=lambda: None, robot=lambda: robot, holds=True, refused="",
            untrusted_folders=0, calibration_said=lambda robot: None), station.policy, station.protokoll, "3.0.1", None)

    async def at_once(ask):
        return ask()
    monkeypatch.setattr(system_api, "_beside", at_once)
    monkeypatch.setattr(system_api, "_lan_ip", lambda: "")
    moments = [now for now, before in zip(film, [None, *film]) if now != {**(before or {}), "runs": now["runs"]}]
    told, loop = collections.Counter(), asyncio.new_event_loop()
    for number, first in enumerate(moments):
        for then in moments[number:]:
            for reads in range(20):
                api._supervisor = Interrupted(first, reads, then)
                said = json.loads(loop.run_until_complete(api._status(None, "local")).body)
                code = said["last_end"] and said["last_end"]["code"]
                told[said["environment"], code] += 1
                if code is not None or said["environment"] in ("ending", "waiting", "down"):
                    assert said["arm"]["warning"], (said["environment"], code, reads, first, then)
                    assert said["arm"]["torqued"] is None, (said["environment"], code, reads, first, then)
    loop.close()
    how = "broke" if stuck else "crashed"
    assert {code for _, code in told} == ({how} if hung_s else {None, how}) and told["down", how] and bool(told["up", None]) is not bool(hung_s)


def test_the_status_warns_of_an_arm_while_it_is_true(tmp_path, monkeypatch):
    """What somebody beside the arm has to know, on every tab: first what cannot be ended, then the arm nobody holds."""
    monkeypatch.setattr(supervisor, "ROBOT_TIER_STOP_BUDGET_S", 0.3)
    monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
    kill = supervisor._Child.kill
    monkeypatch.setattr(supervisor._Child, "kill", lambda child: None)

    def warning():
        return station.ask("GET", "/status")[1]["arm"]["warning"]
    with Station(tmp_path, robot={"ignores_shutdown": True, "arm": {"torqued": True}}) as station:
        assert warning() == ""
        station.ask("POST", "/environment/start", {})
        assert warning() == ""
        for why, sentence in texts_de.ARM_DE.items():
            monkeypatch.setattr(station.supervisor.arm, "alone", lambda why=why: why)
            assert warning() == sentence
            station.supervisor.stuck = True
            assert warning() == texts_de.STUCK_DE, "both are so, and this one says what to do: the power supply"
            station.supervisor.stuck = False
        monkeypatch.delattr(station.supervisor.arm, "alone")
        assert station.ask("POST", "/environment/stop", {})[1]["message"] == warning() == texts_de.STUCK_DE
        monkeypatch.setattr(supervisor._Child, "kill", kill)
        station.wait_for(supervisor.DOWN)
        assert warning() == texts_de.ARM_DE[arm_watch.ALONE], "it is gone, and with it whoever held the arm"
        station.let_go()
        assert warning() == texts_de.ARM_DE[arm_watch.ALONE], "nor does it need the robot for that"
        monkeypatch.setattr(kit_state, "time", types.SimpleNamespace(
            sleep=time.sleep, time=time.time, monotonic=lambda: time.monotonic() + arm_watch.LETS_GO_S))
        assert warning() == "", "the board has let go: that sentence is untrue now"


def test_a_lock_nobody_can_read_makes_no_arm_limp(tmp_path, monkeypatch):
    """A look saw it limp. Whether another account had the robot since, nobody can say: so nobody says that it is."""
    with Station(tmp_path) as station:
        assert station.ask("GET", "/status")[1]["arm"]["torqued"] is False
        monkeypatch.setattr(station.kit, "robot", lambda: None)
        assert station.ask("GET", "/status")[1]["arm"]["torqued"] is None


def test_an_arm_another_account_left_is_warned_of_in_every_window(tmp_path):
    """Two accounts, two stations, one robot (R1-M1's sibling): the one that has it says so, and after it whoever looks."""
    def warning():
        return station.ask("GET", "/status")[1]["arm"]["warning"]
    left = texts_de.ARM_DE[arm_watch.ALONE]
    with Station(tmp_path, robot={"arm": {"torqued": True}}) as station:
        other = kit_state.KitState(station.kit.root, False, EVA)
        station.ask("POST", "/environment/start", {})
        station.ask("POST", "/environment/stop", {})
        station.let_go()
        assert warning() == left and other.arm_left_s() > 0
        assert other.take("environment") is None and warning() == "", "somebody has it: it is theirs to say"
        other.release()
        assert warning() == left, "and it was left again"
        other.take("a look")
        other.arm.looked(False)
        other.release()
        assert warning() == "", "another account's look found it limp"


def test_a_stop_at_rest_does_not_say_that_it_stopped_something(tmp_path):
    with Station(tmp_path) as station:
        assert station.ask("POST", "/environment/stop", {}) == (200, {"ok": True, "message": texts_de.NOTHING_RAN_DE})
        station.ask("POST", "/environment/start", {})
        assert station.ask("POST", "/environment/stop", {}) == (200, {"ok": True, "message": texts_de.STOPPED_DE})


@pytest.mark.parametrize("wipe, ok, message", [
    (lambda self: (["videos"], False), False, texts_de.RESET_LEFT_DE), (lambda self: ([], False), True, texts_de.RESET_DONE_DE),
    (lambda self: open("/nowhere/x"), False, texts_de.FILE_FAILED_DE), (lambda self: 1 / 0, False, texts_de.UNFORESEEN_DE)])
def test_how_a_reset_ended_is_there_for_whoever_comes_back(tmp_path, monkeypatch, wipe, ok, message):
    """Data that is still there on a shared PC, and a student who thinks that it is gone: that answer must not be lost."""
    monkeypatch.setattr(system_api.SystemApi, "_wipe", wipe)
    with Station(tmp_path) as station:
        assert station.ask("GET", "/status")[1]["last_reset"] is None
        assert station.ask("POST", "/factory-reset", {})[0] == 400
        assert station.ask("GET", "/status")[1]["last_reset"] is None, "one that was not confirmed is none"
        answer = station.ask("POST", "/factory-reset", {"confirm": True, "confirm_again": True,
                                                        "confirm_text": "ZURÜCKSETZEN"})[1]
        assert (answer["ok"], answer["message"]) == (ok, message)
        assert just_now(station.ask("GET", "/status")[1]["last_reset"]) == {"ok": ok, "message": message}
        said, at = station.front.front.system_api._last_reset
        for ago, there in ((3500, True), (3700, not ok)):                   # a success is no news to the next class
            station.front.front.system_api._last_reset = said, at - ago
            assert (station.ask("GET", "/status")[1]["last_reset"] is not None) is there


# ── the arms and the kit ─────────────────────────────────────────────────────────────────────────────────────

def test_hardware_ready_needs_no_leader(tmp_path):
    """Acceptance 3, owner R6."""
    says = {"leader": {"enable": {"ok": False, "message": NO_LEADER["leader_message"]}}}
    with Station(tmp_path, arm_link={"verdict": NO_LEADER}, robot=says) as station:
        _, status = station.ask("GET", "/status")
        assert status["hardware_ready"] is True
        assert status["arms_identified"] == {"follower": "COM7", "leader": None, "both": False}
        assert status["arm"]["leader"] == {"state": "absent", "code": "leader_absent", "message": ""}, "that is no fault"
        assert status["arm"]["follower"] == {"state": "ok", "code": "ok", "message": ""}
        assert station.ask("POST", "/environment/start", {})[0] == 200
        status, answer = station.ask("POST", "/roboter-studio/leader-enable", {})
        assert (status, answer["message"]) == (409, NO_LEADER["leader_message"]), "asked for it, the student is told"
        assert station.ask("GET", "/roboter-studio/status")[1] == {
            "follower_only": True, "ready": True, "busy": False, "has_leader": False, "message": ""}


# ── the leader (C5-02) ───────────────────────────────────────────────────────────────────────────────────────

LEADS = {"ok": True, "message": "Der Follower-Arm folgt.", "arm": {"follower_only": False, "leader_busy": False, "leader_says": ""}}
LEADS_NOT = {"ok": True, "message": "Abgeschaltet.", "arm": {"follower_only": True}}


def test_the_leader_s_switch_is_the_tier_s(tmp_path):
    """The answer comes when the arm does what it says, and by then the status says the same."""
    orders = {"leader": {"enable": LEADS, "disable": LEADS_NOT, "check": {"ok": False, "message": "Gelenk 2 weicht ab."}}}
    with Station(tmp_path, robot=orders) as station:
        for path in ("/roboter-studio/leader-enable", "/roboter-studio/leader-disable", "/leader/check"):
            assert station.ask("POST", path, {}) == (409, {"ok": False, "message": texts_de.START_FIRST_DE, "follower_only": True})
        assert station.ask("POST", "/environment/start", {})[0] == 200
        assert station.ask("POST", "/roboter-studio/leader-enable", {}) == (
            200, {"ok": True, "message": LEADS["message"], "follower_only": False})
        assert station.ask("GET", "/roboter-studio/status")[1] == {
            "follower_only": False, "ready": True, "busy": False, "has_leader": True, "message": ""}
        assert station.ask("GET", "/status")[1]["follower_only"] is False
        assert station.ask("POST", "/leader/check", {}) == (
            409, {"ok": False, "message": "Gelenk 2 weicht ab.", "follower_only": False})
        assert station.ask("POST", "/roboter-studio/leader-disable", {})[1]["follower_only"] is True


def test_stopp_comes_beside_the_start_it_ends_and_a_page_sees_the_way_meanwhile(tmp_path):
    slow = {"ok": False, "message": "Angehalten.", "after_s": 2.0}
    orders = {"leader": {"enable": slow, "disable": LEADS_NOT}, "arm": {"leader_busy": True, "leader_says": "Unterwegs …"}}
    with Station(tmp_path, robot=orders) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        begun, answers = time.monotonic(), []
        press = threading.Thread(target=lambda: answers.append(station.ask("POST", "/roboter-studio/leader-enable", {})))
        press.start()
        assert station.ask("GET", "/roboter-studio/status")[1] == {
            "follower_only": True, "ready": True, "busy": True, "has_leader": True, "message": "Unterwegs …"}
        assert station.ask("POST", "/roboter-studio/leader-disable", {})[0] == 200
        assert time.monotonic() - begun < 1.8, "it waited for nobody"
        press.join(30)
        assert answers == [(409, {"ok": False, "message": "Angehalten.", "follower_only": True})]


def test_a_tier_that_ends_answers_a_press_with_what_is_so_then(tmp_path):
    """And nothing is left of a leader that led."""
    with Station(tmp_path, robot={"arm": {"follower_only": False}}) as station:      # it never answers
        assert station.ask("POST", "/environment/start", {})[0] == 200
        answers: list = []
        press = threading.Thread(target=lambda: answers.append(station.ask("POST", "/roboter-studio/leader-enable", {})))
        press.start()
        station.stage.wait_for("robot", "told")
        assert station.ask("POST", "/environment/stop", {})[0] == 200
        press.join(30)
        assert answers == [(409, {"ok": False, "message": texts_de.START_FIRST_DE, "follower_only": True})]
        assert station.ask("GET", "/roboter-studio/status")[1]["follower_only"] is True


def test_a_leader_that_is_broken_can_be_switched_off(tmp_path):
    """The kit has one, and it is not all right: its switch stays, or no activation would ever go through."""
    arm = {"leader_state": "ok", "leader_code": "leader_torqued", "leader_message": "Ein Servo ist bestromt.", "follower_only": False}
    with Station(tmp_path, robot={"arm": arm}) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        assert station.ask("GET", "/roboter-studio/status")[1]["has_leader"] is True
        assert station.ask("GET", "/status")[1]["arm"]["leader"] == {
            "state": "ok", "code": "leader_torqued", "message": "Ein Servo ist bestromt."}


def test_a_search_says_which_arms_can_be_used(tmp_path):
    """A leader that is plugged in and wrong is neither „both arms“ nor „no leader“."""
    wrong = {**station_children.FOUND, "leader_code": "leader_fingerprint", "leader_message": "Dort steckt ein anderer Arm."}
    with Station(tmp_path) as station:
        for verdict, said in (({}, texts_de.ARMS_FOUND_DE), (NO_LEADER, texts_de.FOLLOWER_FOUND_DE),
                              (wrong, texts_de.LEADER_NOT_READY_DE.format(why=wrong["leader_message"]))):
            station.stage.order(arm_link={"verdict": verdict} if verdict else {})
            status, answer = station.ask("POST", "/scan-arms", {"force": True})
            assert (status, answer["ok"], answer["message"]) == (200, True, said)


@pytest.mark.parametrize("code", ["provision_fault", "app_too_old", "port_busy", "board_bus_silent"])
def test_a_follower_that_is_not_ready_says_why_in_german(tmp_path, code):
    sentence = f"Der Arm ist nicht bereit ({code})."
    refused = {"follower_code": code, "follower_message": sentence, "follower_port": "COM7", "follower_state": "absent"}
    with Station(tmp_path, arm_link={"verdict": refused}) as station:
        _, status = station.ask("GET", "/status")
        assert status["hardware_ready"] is False and status["arm"]["follower"]["message"] == sentence
        assert station.ask("POST", "/environment/start", {}) == (400, {"ok": False, "message": sentence})
        assert station.ask("POST", "/scan-arms", {}) == (409, {"ok": False, "message": sentence, "notice": "", "leader": None,
                                                               "follower": "COM7"})
        assert not station.stage.journal("robot")


def test_a_second_account_sees_the_kit_s_arm_check(tmp_path, disk):
    """Acceptance 7, up to C4-11's choice among the arm checks: two user roots, one kit root, two accounts. The second one
    reads the first one's cameras and hands ITS OWN folder to its robot tier."""
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    disk.account = MAX.sid
    with Station(tmp_path / "max", kit_root=root, for_machine=True) as first:
        first.ask("GET", "/cameras/scan")
        assert first.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]})[0] == 200
        assert first.ask("POST", "/environment/start", {})[0] == 200
        (started,) = first.stage.journal("robot", "starts")
        assert started["environment"]["EDUBOTICS_CALIB_DIR"] == str(root / "calib" / MAX.sid)
    disk.account = EVA.sid
    with Station(tmp_path / "eva", account=EVA, kit_root=root, for_machine=True) as second:
        _, status = second.ask("GET", "/status")
        assert status["cameras"] == [{"path": "cam-a", "name": "Turm-Kamera (USB 1)", "role": "scene"}]
        assert status["kit"]["scope"] == "machine" and status["update_mode"] == "managed"
        assert second.ask("POST", "/environment/start", {})[0] == 200
        (started,) = second.stage.journal("robot", "starts")
        assert started["environment"]["EDUBOTICS_CALIB_DIR"] == str(root / "calib" / EVA.sid)
        assert started["environment"]["EDUBOTICS_DATA_ROOT"] == str(tmp_path / "eva" / "root" / "datasets")


def test_a_second_account_is_told_who_holds_the_kit(tmp_path, disk):
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    disk.account = MAX.sid
    said = texts_de.KIT_IN_USE_DE.format(name="SCHULE\\max")
    holder = kit_state.KitState(root, True, MAX)
    assert holder.take("environment") is None
    try:
        disk.account = EVA.sid
        with Station(tmp_path / "eva", account=EVA, kit_root=root, for_machine=True) as station:
            code, status = station.ask("GET", "/status")
            assert code == 200 and status["hardware_ready"] is False and status["kit"]["holder"] == "SCHULE\\max"
            assert status["arm"]["follower"]["message"] == said + " Der Arm kann unter Strom stehen."
            assert station.ask("POST", "/environment/start", {}) == (400, {"ok": False, "message": said})
            assert station.ask("POST", "/scan-arms", {"force": True})[1]["message"] == said
            assert station.ask("POST", "/factory-reset", {"confirm": True, "confirm_again": True,
                                                          "confirm_text": "ZURÜCKSETZEN"}) == (409, {"ok": False, "message": said})
            assert not station.stage.journal("arm-link"), "nobody opens a port of a robot somebody else drives"
            holder.release()
            assert station.ask("POST", "/scan-arms", {})[0] == 200
            assert station.ask("GET", "/status")[1]["hardware_ready"] is True
    finally:
        holder.release()


RESET = {"confirm": True, "confirm_again": True, "confirm_text": "ZURÜCKSETZEN"}


def test_every_page_answers_whatever_lies_in_kit_json(tmp_path, disk):
    """Appendix 4 B6: what another account writes there reaches nothing the page does not. Every route that needs the kit
    answers, in German, never 500; what it calls kept is there at the next look; and a reset leads back to a new kit."""
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    disk.account = EVA.sid
    writer = kit_state.KitState(tmp_path / "written", False, MAX)
    kits = [{"camera_roles": [hostile.entry(f"cam-{number}", "scene", "Kamera für „Szene“")] * (number % 3 > 0),
             "scene_camera_profile": "legacy", "wrist_camera": number % 2 == 0, "station_id": f"{number:020}"} for number in range(9)]

    def change(values: dict) -> bytes:
        writer.change(**values)
        return (writer.root / "kit.json").read_bytes()
    written, dice = hostile.Written(change, kit_state.SLOT, kits), random.Random(26)
    with Station(tmp_path / "eva", account=EVA, kit_root=root, for_machine=True) as station:
        def asked(method: str, path: str, body=None) -> dict:
            status, answer = station.ask(method, path, body)
            assert status == 200, (what, path, status, answer)
            return answer

        def shown() -> tuple:
            status = asked("GET", "/status")
            return status["cameras"], status["scene_camera_profile"], status["wrist_camera"]
        for number in range(150):
            what, raw, good = hostile.kit_file(dice, written, kit_state.SLOT)
            if number % 3 == 0:
                what, good, raw = "anything", None, hostile.forged(
                    dice.choice(hostile.NUMBERS), json.dumps(hostile.junk(dice)), kit_state.SLOT) + dice.randbytes(kit_state.SLOT)
            with open(root / "kit.json", "r+b") as file:
                file.write(raw)
            good = good or {"camera_roles": [], "scene_camera_profile": "legacy", "wrist_camera": False}
            assert shown() == (kit_state.shown(good["camera_roles"]), good["scene_camera_profile"], good["wrist_camera"]), what
            assert [camera["path"] for camera in asked("GET", "/cameras/scan")["cameras"]] == ["cam-a", "cam-b"]
            path = dice.choice(["cam-a", "cam-b"])
            asked("POST", "/cameras/roles", {"cameras": [{"path": path, "arrived": {"cam-a": "11", "cam-b": "12"}[path], "role": "scene"}]})
            asked("POST", "/wrist-camera", {"enabled": not good["wrist_camera"]})
            asked("POST", "/scene-camera-profile", {"profile": "legacy"})
            cameras, _, wrist = shown()
            assert [camera["path"] for camera in cameras] == [path] and wrist is not good["wrist_camera"], what
            if number % 15 == 7:
                asked("POST", "/environment/start", {})
                starts = number // 15 + 1
                told = station.stage.wait_for("capture", "bridge_start", starts)
                assert len(told) == starts and kit_state.shown(told[-1]["roles"]) == cameras
                asked("POST", "/environment/stop", {})
            if number % 15 == 8:
                with open(root / "kit.json", "r+b") as file:
                    file.write(raw)
                assert asked("POST", "/factory-reset", RESET)["ok"] and shown() == ([], "legacy", False), what


def test_a_camera_whose_name_is_no_text_is_shown_all_the_same(tmp_path):
    """What Windows calls a camera is the device's word, half a letter among them: it ended the capture process that said it."""
    strange = [{"path": "cam-a", "name": "Turm\ud800\nKamera"}, {"path": "cam-\ud800", "name": "ohne Pfad"}, {"path": "", "name": "x"}]
    with Station(tmp_path, capture={"cameras": strange}) as station:
        assert station.ask("GET", "/cameras/scan") == (200, {"ok": True, "cameras": [{"path": "cam-a", "name": "TurmKamera", "arrived": "11"}]})
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]})[0] == 200
        assert len(station.stage.journal("capture", "starts")) == 1


def test_a_fault_nobody_foresaw_is_said_in_german(tmp_path, monkeypatch):
    with Station(tmp_path) as station:
        monkeypatch.setattr(station.kit, "last_read", lambda: {}["nobody"])
        assert station.ask("GET", "/status") == (500, {"ok": False, "message": texts_de.UNFORESEEN_DE})
        station.log()
        assert "GET /status failed (KeyError: 'nobody')" in station.files()["station.log"]
        assert station.ask("GET", "/cameras/scan")[0] == 200


def test_a_class_that_switches_users_shares_the_robot(tmp_path, disk):
    """Whoever locked the screen first keeps her app open. The robot is hers while something runs or looks for the arms, and
    nobody's in between; each page says what is so at that moment."""
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    disk.account = MAX.sid

    def at(station) -> tuple:
        status = station.ask("GET", "/status")[1]
        return status["hardware_ready"], status["kit"]["holder"], status["arm"]["follower"]["message"]
    with Station(tmp_path / "max", kit_root=root, for_machine=True) as first:
        assert at(first) == (True, None, ""), "her arms were looked at, and she runs nothing"
        disk.account = EVA.sid
        with Station(tmp_path / "eva", account=EVA, kit_root=root, for_machine=True) as second:
            assert at(second) == (True, None, "")
            assert second.ask("POST", "/environment/start", {})[0] == 200
            in_use = texts_de.KIT_IN_USE_DE.format(name="eva")
            assert at(second) == (True, "eva", "") and at(first) == (False, "eva", in_use + " Der Arm kann unter Strom stehen.")
            disk.account = MAX.sid
            assert first.ask("POST", "/environment/start", {})[1]["message"] == in_use
            assert first.ask("POST", "/scan-arms", {"force": True})[1]["message"] == in_use
            assert first.ask("GET", "/status")[1]["last_end"]["message"] == in_use, "read an hour later as well: no word of the arm"
            assert second.ask("POST", "/environment/stop", {})[0] == 200
            second.let_go()
            assert at(first) == (False, None, texts_de.ARMS_NOT_ASKED_DE), "her last look came to nothing"
            assert first.ask("POST", "/environment/start", {})[0] == 200
            assert at(second) == (False, "SCHULE\\max", texts_de.KIT_IN_USE_NOW_DE.format(name="SCHULE\\max"))


def test_a_start_that_goes_without_a_look_takes_the_robot_all_the_same(tmp_path, disk):
    """The arms were looked at a moment ago: somebody else can have taken it since."""
    with Station(tmp_path) as station:
        assert station.kit.holder() is None
        other = kit_state.KitState(station.kit.root, False, EVA)
        assert other.take("environment") is None
        try:
            assert station.ask("POST", "/environment/start", {}) == (
                409, {"ok": False, "message": texts_de.KIT_IN_USE_DE.format(name="eva")})
        finally:
            other.release()
        assert not station.stage.journal("robot")


def test_a_kit_root_that_a_user_made_is_never_written_and_the_page_says_why(tmp_path, disk):
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    (root / "calib").mkdir(parents=True)
    with Station(tmp_path / "max", kit_root=root, for_machine=True) as station:
        said = {"ok": False, "message": texts_de.KIT_ROOT_BLOCKED_DE}
        assert station.ask("POST", "/wrist-camera", {"enabled": True}) == (409, said)
        assert station.ask("POST", "/environment/start", {}) == (400, said)
        _, status = station.ask("GET", "/status")
        assert status["hardware_ready"] is False and status["arm"]["follower"]["message"] == said["message"]
        assert os.listdir(root) == ["calib"] and not station.stage.journal("arm-link")


def test_a_blocked_calibration_folder_is_a_409(tmp_path, disk):
    with Station(tmp_path) as station:
        disk.account = EVA.sid
        for name in [MAX.sid, *(f"{MAX.sid}.{number}" for number in range(2, 10))]:
            disk.make_folder(tmp_path / "kit" / "calib" / name, "")
        disk.account = MAX.sid
        assert station.ask("POST", "/environment/start", {}) == (
            409, {"ok": False, "message": texts_de.KIT_CALIB_FOLDER_BLOCKED_DE.format(
                path=tmp_path / "kit" / "calib" / MAX.sid)})
        assert not station.stage.journal("robot")


def test_a_scan_while_the_environment_runs_is_refused(tmp_path):
    """Acceptance 12: nothing but „Stoppen“ ends a running lesson; and what ``force`` means is the Pi's: look anew."""
    with Station(tmp_path) as station:
        looks = len(station.stage.journal("arm-link", "starts"))
        assert station.ask("POST", "/scan-arms", {})[0] == 200
        assert len(station.stage.journal("arm-link", "starts")) == looks, "the look a moment ago"
        assert station.ask("POST", "/scan-arms", {"force": True})[0] == 200
        assert len(station.stage.journal("arm-link", "starts")) == looks + 1
        station.ask("POST", "/environment/start", {})
        for body in ({}, {"force": True}):
            assert station.ask("POST", "/scan-arms", body) == (409, {"ok": False, "message": texts_de.SCAN_WHILE_RUNNING_DE})
        assert station.supervisor.phase == supervisor.UP


def test_nothing_but_the_start_starts_a_tier(tmp_path):
    """Acceptance 2: every other route, with bodies that look like it."""
    with Station(tmp_path) as station:
        routes = [route for route in station.front.front.system_api._routes if route != ("POST", "/environment/start")
                  and route[1] not in ("/protokoll", "/netzwerk-check")]
        assert len(routes) > 15
        for method, path in routes:
            station.ask(method, path, {"force": True, "cloud_only": False, "enabled": True, "profile": "legacy"})
        for method in ("GET", "PUT", "DELETE", "HEAD"):
            station.front.ask("/api/system/environment/start", method=method, origin="ours")
        assert station.ask("POST", "/environment/start", {"cloud_only": True}) == (
            200, {"ok": True, "cloud_only": True, "message": texts_de.CLOUD_ONLY_DE})
        time.sleep(0.5)
        assert not station.stage.journal("robot") and station.supervisor.phase in (supervisor.DOWN, supervisor.LOOKING)


def test_a_click_a_moment_too_early_waits_for_the_stop_and_starts(tmp_path, monkeypatch):
    """As on the Pi: „Stoppen“ and at once „Starten“ is one start, not a refusal."""
    monkeypatch.setattr(system_api, "BUSY_WAIT_S", 10.0)
    with Station(tmp_path, robot={"finalizes_s": 0.5}) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        stopping = threading.Thread(target=station.ask, args=("POST", "/environment/stop", {}))
        stopping.start()
        station.wait_for(supervisor.STOPPING)
        assert station.ask("POST", "/environment/start", {}) == (200, {"ok": True, "message": texts_de.STARTED_DE})
        stopping.join(30)
        assert len(station.stage.journal("robot", "starts")) == 2


def test_no_route_answers_whoever_has_no_session_and_no_other_page_starts_the_robot(tmp_path):
    """The front's rules come first, for the public routes too: any account of the PC reaches the port."""
    with Station(tmp_path) as station:
        for method, path in station.front.front.system_api._routes:
            assert station.front.ask("/api/system" + path, method=method, cookie=None, origin="ours").status == 401
        for origin in ("http://127.0.0.1:8888", "null", "https://example.org"):
            assert station.front.ask("/api/system/environment/start", method="POST", origin=origin).status == 403
        assert station.supervisor.phase == supervisor.DOWN and not station.stage.journal("robot")


def test_the_status_is_answered_while_everything_is_slow(tmp_path, record_property):
    """The page asks for it every few seconds, also while a start takes its minute."""
    with Station(tmp_path, robot={"ready_after_s": 1.5}) as station:
        starting = threading.Thread(target=station.ask, args=("POST", "/environment/start", {}))
        starting.start()
        station.wait_for(supervisor.STARTING)
        begun = time.monotonic()
        _, status = station.ask("GET", "/status")
        record_property("answered_s", round(time.monotonic() - begun, 3))
        assert time.monotonic() - begun < 1.0 and status["environment"] == "starting" and status["robot_tier_up"] is False
        starting.join(30)
        assert station.ask("GET", "/status")[1]["robot_tier_up"] is True


# ── the cameras ──────────────────────────────────────────────────────────────────────────────────────────────

def test_only_a_camera_of_the_last_scan_is_ever_named_to_the_capture_process(tmp_path):
    """The Pi's rule against a page that hands over a path or an address of its own."""
    with Station(tmp_path, capture={"previews": ["eins"]}) as station:
        one = {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]}
        assert station.ask("GET", "/cameras/preview?device=cam-a")[0] == 400
        assert station.ask("GET", "/cameras/scan")[1]["cameras"] == [
            {"path": "cam-a", "name": "Turm-Kamera (USB 1)", "arrived": "11"}, {"path": "cam-b", "name": "Kamera (USB 2)", "arrived": "12"}]
        for path, arrived, status in (("cam-a", None, 400), ("https://x", None, 400), ("https://x", "11", 409), ("cam-a", "12", 409),
                                      ("cam-a", "None", 409), ("https://x", "None", 409), ("cam-a", 11, 400), ("cam-a", ["11"], 400)):
            entry = {"path": path, "arrived": arrived, "role": "scene"}
            assert station.ask("POST", "/cameras/roles", {"cameras": [entry]})[0] == status, entry
        assert station.kit.read().camera_roles == []
        assert station.ask("POST", "/cameras/roles", one)[0] == 200
        assert not station.stage.journal("capture", "preview_start")
        assert station.ask("GET", "/cameras/preview?device=cam-a")[0] == 200
        both = [{"path": "cam-a", "arrived": "11", "role": "scene"}, {"path": "cam-b", "arrived": "12", "role": "scene"}]
        assert station.ask("POST", "/cameras/roles", {"cameras": both})[1]["message"] == texts_de.CAMERA_ROLES_TWICE_DE
        assert station.ask("GET", "/status")[1]["cameras"] == [
            {"path": "cam-a", "name": "Turm-Kamera (USB 1)", "role": "scene"}]
        assert station.ask("POST", "/cameras/roles", {"cameras": []})[0] == 200


def test_a_list_windows_did_not_give_is_said_and_changes_nothing(tmp_path):
    """„Keine Kamera gefunden“ would send a student to the cables."""
    with Station(tmp_path) as station:
        station.ask("GET", "/cameras/scan")
        station.stage.order(capture={"unlisted": "Windows nennt sie nicht."})
        station.kill("capture")
        station.stage.wait_for("capture", "starts", 2)
        said = (503, {"ok": False, "message": "Windows nennt sie nicht."})
        assert station.ask("GET", "/cameras/scan") == said
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]}) == said
        assert station.kit.read().camera_roles == []


def test_a_camera_nobody_is_sure_of_is_chosen_out_of_a_list_alone(tmp_path):
    """Its entry is still in the kit, and names a camera nobody has seen."""
    with Station(tmp_path) as station:
        station.kit.change(camera_roles=[hostile.entry("cam-a", "scene", "", 11, "nobody")])
        one = {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]}
        assert station.ask("GET", "/status")[1]["cameras"] == []
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "role": "scene"}]})[0] == 400
        assert station.ask("POST", "/scene-camera-profile", {"profile": "tower_v1"})[1]["message"] == texts_de.SCENE_CAMERA_FIRST_DE
        station.ask("GET", "/cameras/scan")
        assert station.ask("POST", "/cameras/roles", one)[0] == 200 and station.kit.read().camera_roles[0]["sure"] == "alone"


def test_the_status_says_what_the_arm_link_said(tmp_path, monkeypatch, disk):
    """Its values, not only their types: „Stoppen“ is built on ``torqued``, a school's IT on the rest."""
    monkeypatch.setattr(system_api, "_lan_ip", lambda: "10.1.2.3")
    verdict = {**station_children.FOUND, "leader_code": "leader_bus_silent", "leader_state": "fault", "leader_message": "Kein Strom.",
               "torqued": True, "partial_samples": 4, "firmware_version": "1.2.3", "firmware_protocol": 7}
    with Station(tmp_path, arm_link={"verdict": verdict}, robot={"arm": {"torqued": True}}) as station:
        disk.account = EVA.sid
        disk.make_folder(station.kit.root / "calib" / f"{MAX.sid}.2", "")
        disk.account = MAX.sid
        assert station.ask("POST", "/environment/start", {})[0] == 200
        _, status = station.ask("GET", "/status")
        assert status["arm"] == {"torqued": True, "partial_samples": 4, "warning": "", "follower": {"state": "ok", "code": "ok", "message": ""},
                                 "leader": {"state": "fault", "code": "leader_bus_silent", "message": "Kein Strom."}}
        for robot in (("another", 1, b"word"), None):
            monkeypatch.setattr(station.kit, "robot", lambda robot=robot: robot)
            assert station.ask("GET", "/status")[1]["arm"]["torqued"] is None, "another account had the robot since"
        assert status["firmware"]["version"] == "1.2.3" and status["firmware"]["protocol"] == 7
        assert status["kit"]["untrusted_folders"] == 1 and status["lan_ip"] == "10.1.2.3"
        assert station.ask("GET", "/roboter-studio/status")[1]["has_leader"] is False
        containers = {name: status["container_status"][name] for name in ("open_manipulator", "physical_ai_server")}
        assert containers == {"open_manipulator": "running", "physical_ai_server": "running"}
        monkeypatch.setattr(station.supervisor, "runs", lambda child: child == supervisor.ARM_LINK)
        status = station.ask("GET", "/status")[1]["container_status"]
        assert (status["open_manipulator"], status["physical_ai_server"]) == ("running", "exited"), "each its own"


def test_this_pc_s_address_is_the_way_out(monkeypatch):
    class Probe:
        def __init__(self, *kind) -> None:
            assert kind == (socket.AF_INET, socket.SOCK_DGRAM), "nothing is sent"

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            pass

        def connect(self, address) -> None:
            if refuses:
                raise OSError(101, "Network is unreachable")

        def getsockname(self):
            return ("10.1.2.3", 5)
    monkeypatch.setattr(system_api.socket, "socket", Probe)
    refuses = False
    assert system_api._lan_ip() == "10.1.2.3"
    refuses = True
    assert system_api._lan_ip() == ""


def test_the_next_scan_is_the_one_that_counts(tmp_path):
    """A camera that was unplugged is opened by nobody."""
    with Station(tmp_path) as station:
        station.ask("GET", "/cameras/scan")
        station.stage.order(capture={"cameras": [{"path": "cam-b", "name": "Kamera (USB 2)"}], "previews": ["eins"]})
        station.kill("capture")
        station.stage.wait_for("capture", "starts", 2)
        assert [camera["path"] for camera in station.ask("GET", "/cameras/scan")[1]["cameras"]] == ["cam-b"]
        assert station.ask("GET", "/cameras/preview?device=cam-a")[0] == 400
        assert station.ask("GET", "/cameras/preview?device=cam-b")[0] == 200


def test_a_start_that_takes_long_is_said_and_goes_on(tmp_path, monkeypatch):
    monkeypatch.setattr(system_api, "START_ANSWER_S", 0.3)
    with Station(tmp_path, robot={"ready_after_s": 1.0}) as station:
        assert station.ask("POST", "/environment/start", {}) == (500, {"ok": False, "message": texts_de.START_SLOW_DE})
        station.wait_for(supervisor.UP)


def test_a_file_that_fails_is_said_in_german(tmp_path, monkeypatch):
    with Station(tmp_path) as station:
        def fails(self):
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(system_api.SystemApi, "_wipe", fails)
        body = {"confirm": True, "confirm_again": True, "confirm_text": "ZURÜCKSETZEN"}
        assert station.ask("POST", "/factory-reset", body) == (500, {"ok": False, "message": texts_de.FILE_FAILED_DE})
        assert station.ask("POST", "/environment/start", {})[0] == 200, "and the next click works"


def test_a_body_that_never_ends_is_given_up(tmp_path, monkeypatch):
    monkeypatch.setattr(system_api, "BODY_S", 0.3)
    with Station(tmp_path, arm_link={"verdict": NO_ARM}) as station:
        head = station.front.head("/api/system/environment/start", method="POST", origin="ours",
                                  headers=["Connection: close", "Content-Length: 100"])
        with socket.create_connection(("127.0.0.1", station.front.port), timeout=5) as client:
            client.sendall(head + b'{"cloud_only"')
            assert client.recv(4096).startswith(b"HTTP/1.1 400 ")


def test_a_request_that_is_gone_breaks_nothing_beside_the_loop(monkeypatch):
    broken, went_on = [], threading.Event()
    monkeypatch.setattr(threading, "excepthook", broken.append)

    async def page() -> None:
        go_on = threading.Event()
        work = system_api._beside(lambda: (go_on.wait(5), went_on.set()))
        work.cancel()
        await asyncio.sleep(0.05)                                    # the cancelling reaches the thread's own answer
        go_on.set()
        await asyncio.sleep(0.2)
    asyncio.run(page())
    assert went_on.is_set() and broken == []


def test_no_number_of_clicks_stops_the_supervisor(tmp_path):
    """A capture process that hangs in a driver reads no channel, and a full one holds whoever writes into it: „Stoppen“
    has to work all the same."""
    with Station(tmp_path, capture={"hangs": True}) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        click = station.front.front.system_api._routes["POST", "/cameras/preview/stop"][1]     # without a socket for each
        for _ in range(6000):
            assert asyncio.run(click({})).status == 200
        assert station.ask("POST", "/environment/stop", {}, within_s=20)[0] == 200


def test_a_camera_keeps_the_name_the_scan_gave_it(tmp_path):
    """The page sends no name (``SystemPage.js::handleSaveRoles``); it is what finds a camera again that was plugged in
    elsewhere, and what the page shows. One the page has in no list is the kit's, by its path and role alone."""
    with Station(tmp_path) as station:
        station.ask("GET", "/cameras/scan")
        for one in ({"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]},
                    {"cameras": [{"path": "cam-a", "role": "scene", "name": "der Seite"}]}):
            assert station.ask("POST", "/cameras/roles", one)[0] == 200
            assert station.ask("GET", "/status")[1]["cameras"] == [
                {"path": "cam-a", "name": "Turm-Kamera (USB 1)", "role": "scene"}]
            station.front.front.system_api._cameras.clear()                    # a new app, before anybody scanned


def test_the_wrist_s_camera_is_a_role_once_the_kit_has_one(tmp_path):
    """F-25."""
    gripper = {"cameras": [{"path": "cam-b", "arrived": "12", "role": "gripper"}]}
    with Station(tmp_path) as station:
        station.ask("GET", "/cameras/scan")
        assert station.ask("GET", "/status")[1]["robot_profiles"][0]["camera_roles"] == ["scene"]
        assert station.ask("POST", "/cameras/roles", gripper)[0] == 400
        assert station.ask("POST", "/wrist-camera", {"enabled": "ja"})[0] == 400
        status, answer = station.ask("POST", "/wrist-camera", {"enabled": True})
        assert status == 200 and answer["wrist_camera"] is True
        assert station.ask("GET", "/status")[1]["robot_profiles"][0]["camera_roles"] == ["scene", "gripper"]
        assert station.ask("POST", "/cameras/roles", gripper)[0] == 200
        station.ask("POST", "/environment/start", {})
        assert station.stage.journal("robot", "starts")[-1]["environment"]["EDUBOTICS_WRIST_CAMERA"] == "1"
        assert station.ask("POST", "/wrist-camera", {"enabled": False}) == (409, {"ok": False, "message": texts_de.STOP_FIRST_DE})


def test_the_wrist_s_camera_is_not_forgotten_while_it_is_switched_off(tmp_path):
    """The page offers no role for it then and sends none (C5-01). Forgotten, it is one day taken for the scene's camera when that
    one is missing (``robot_env.cameras_of``)."""
    scene = {"path": "cam-a", "arrived": "11", "role": "scene"}
    with Station(tmp_path) as station:
        station.kit.change(camera_roles=[hostile.entry("cam-a", "scene", arrived=11), hostile.entry("cam-b", "gripper", arrived=12)],
                           wrist_camera=False)
        station.ask("GET", "/cameras/scan")
        status, answer = station.ask("POST", "/cameras/roles", {"cameras": [scene]})
        assert status == 200 and answer["cameras"] == [{"path": "cam-a", "role": "scene"}]
        assert answer["message"] == texts_de.CAMERAS_SET_DE.format(count=1)
        assert [(camera["path"], camera["role"]) for camera in station.kit.read().camera_roles] == [
            ("cam-a", "scene"), ("cam-b", "gripper")]
        # … unless the student says that this camera is the scene's
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-b", "arrived": "12", "role": "scene"}]})[0] == 200
        assert [(camera["path"], camera["role"]) for camera in station.kit.read().camera_roles] == [("cam-b", "scene")]


def test_the_page_offers_the_roles_the_robot_tier_reads(tmp_path):
    """One rule for both (``robot_profiles.of_this_kit``), asked as each of the two asks it."""
    from edubotics_station import robot_env, system_api

    with Station(tmp_path) as station:
        for enabled in (True, False):
            station.kit.change(wrist_camera=enabled)
            setting = robot_env.wrist_camera(station.kit.read())
            of_the_tier = system_api.ROBOT_PROFILES.of_this_kit(system_api.PROFILE, setting).camera_roles
            assert station.ask("GET", "/status")[1]["robot_profiles"][0]["camera_roles"] == list(of_the_tier)
            assert ("gripper" in of_the_tier) is enabled


def test_the_tower_s_profile_is_the_probe_s_to_decide(tmp_path):
    """Appendix 2 T3: a refusal stores ``legacy`` and is answered in the probe's own words; its report is in the Protokoll."""
    tower = {"profile": "tower_v1"}
    reason = "Die Kamera liefert nur 12 Bilder pro Sekunde."
    with Station(tmp_path, capture={"reason_de": reason, "log_de": "Turm-Kamera geprüft: 12 fps"}) as station:
        assert station.ask("POST", "/scene-camera-profile", tower)[1]["message"] == texts_de.SCENE_CAMERA_FIRST_DE
        station.ask("GET", "/cameras/scan")
        station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]})
        assert station.ask("POST", "/scene-camera-profile", tower) == (
            409, {"ok": False, "message": reason, "scene_camera_profile": "legacy"})
        assert station.stage.journal("capture", "probe")[-1]["device"] == "cam-a"
        assert station.kit.read().scene_camera_profile == "legacy" and "[INFO] Turm-Kamera geprüft: 12 fps" in station.log()
        station.stage.order(capture={})
        station.kill("capture")
        station.stage.wait_for("capture", "starts", 2)
        assert station.ask("POST", "/scene-camera-profile", tower)[0] == 200
        station.ask("POST", "/environment/start", {})
        assert station.stage.journal("robot", "starts")[-1]["environment"]["EDUBOTICS_SCENE_CAMERA_PROFILE"] == "tower_v1"
        assert station.stage.wait_for("capture", "bridge_start")[-1]["profile"] == "tower_v1"
        assert station.ask("POST", "/scene-camera-profile", tower)[1]["message"] == texts_de.STOP_FIRST_DE
        assert station.ask("POST", "/scene-camera-profile", {"profile": "legacy"})[0] == 200, "for the next start"


def test_another_scene_camera_under_the_tower_s_profile_is_tried_too(tmp_path):
    with Station(tmp_path) as station:
        station.ask("GET", "/cameras/scan")
        station.kit.change(camera_roles=[hostile.entry("cam-a", "scene")], scene_camera_profile="tower_v1")
        same_one = {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]}
        assert station.ask("POST", "/cameras/roles", same_one)[0] == 200 and not station.stage.journal("capture", "probe")
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-b", "arrived": "12", "role": "scene"}]})[0] == 200
        assert [entry["device"] for entry in station.stage.journal("capture", "probe")] == ["cam-b"]


def test_another_scene_camera_that_is_no_tower_s_is_kept_and_the_tower_is_not(tmp_path):
    """The student chose the camera; what the probe refuses is the profile."""
    reason = "Die Kamera liefert nur 12 Bilder pro Sekunde."
    with Station(tmp_path, capture={"reason_de": reason}) as station:
        station.ask("GET", "/cameras/scan")
        station.kit.change(camera_roles=[hostile.entry("cam-a", "scene")], scene_camera_profile="tower_v1")
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-b", "arrived": "12", "role": "scene"}]}) == (
            409, {"ok": False, "message": reason, "scene_camera_profile": "legacy"})
        _, status = station.ask("GET", "/status")
        assert status["scene_camera_profile"] == "legacy" and [camera["path"] for camera in status["cameras"]] == ["cam-b"]
        assert status["scene_camera_hint"] == reason, "why the switch is off, for whoever looked away meanwhile"
        station.ask("POST", "/environment/stop", {})
        assert station.ask("GET", "/status")[1]["scene_camera_hint"] == reason
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]})[0] == 200
        assert station.ask("GET", "/status")[1]["scene_camera_hint"] is None, "it was said of cam-b"
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-b", "arrived": "12", "role": "scene"}]})[0] == 200
        assert station.ask("GET", "/status")[1]["scene_camera_hint"] == reason
        assert station.ask("POST", "/scene-camera-profile", {"profile": "legacy"})[0] == 200
        assert station.ask("GET", "/status")[1]["scene_camera_hint"] is None


MEANWHILE = {
    "another window": lambda station: station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-b", "role": "gripper"}]}),
    "another account": lambda station: (200, station.kit.change(camera_roles=[hostile.entry("cam-c", "scene")])),
    "the wrist's switch": lambda station: station.ask("POST", "/wrist-camera", {"enabled": False}),
    "the capture process": lambda station: (200, station.kit.camera_is(
        "scene", ("cam-a", 11), kit_state.camera_of("cam-a", "Kamera cam-a", 11, "nobody"))),
    "a reset": lambda station: station.ask("POST", "/factory-reset", RESET)}


@pytest.mark.parametrize("meanwhile", MEANWHILE)
@pytest.mark.parametrize("asks, body, profile", [
    ("/scene-camera-profile", {"profile": "tower_v1"}, "legacy"),
    ("/cameras/roles", {"cameras": [{"path": "cam-b", "arrived": "12", "role": "scene"}]}, "tower_v1")], ids=["the tower's switch", "a choice"])
@pytest.mark.parametrize("reason", [None, "Die Kamera liefert nur 12 Bilder pro Sekunde."], ids=["it is one", "it is none"])
def test_what_changed_while_the_tower_was_tried_stays(tmp_path, meanwhile, asks, body, profile, reason):
    """The probe takes seconds, and what the question rested on is old by then: a choice of another window was written over, a
    doubt became certain again, and after a reset the cameras were back."""
    with Station(tmp_path, capture={"reason_de": reason, "works": 8}) as station:
        station.kit.change(camera_roles=[hostile.entry("cam-a", "scene", arrived=11), hostile.entry("cam-b", "gripper", arrived=12)],
                           wrist_camera=True, scene_camera_profile=profile)
        answers: list = []
        asking = threading.Thread(target=lambda: answers.append(station.ask("POST", asks, body)))
        asking.start()
        station.stage.wait_for("capture", "probe")
        assert MEANWHILE[meanwhile](station)[0] == 200
        now = station.kit.read()
        asking.join(30)
        assert answers == [(503, {"ok": False, "message": texts_de.BUSY_DE})]
        assert station.kit.read() == now and station.ask("GET", "/status")[1]["scene_camera_hint"] is None
        station.kit.change(camera_roles=[hostile.entry("cam-a", "scene"), hostile.entry("cam-b", "gripper")], wrist_camera=True,
                           scene_camera_profile=profile)
        assert station.ask("POST", asks, body)[0] == (409 if reason else 200), "asked again it is judged again"


def test_a_camera_only_the_kit_knows_is_not_said_to_be_chosen(tmp_path):
    """The page sends every role along. „Chosen“ is what the student had in the list, with its picture: for a camera whose time
    says nothing that word is proof (``Roles._is_proven``), and the kit's own is a lesson's of last week."""
    with Station(tmp_path, capture={"cameras": [{"path": "cam-b", "name": "Kamera cam-b", "arrived": 12}]}) as station:
        station.kit.change(camera_roles=[hostile.entry("cam-a", "scene")], wrist_camera=True)
        both = [{"path": "cam-a", "role": "scene"}, {"path": "cam-b", "arrived": "12", "role": "gripper"}]
        station.ask("GET", "/cameras/scan")
        assert station.ask("POST", "/cameras/roles", {"cameras": both})[0] == 200
        told = station.stage.wait_for("capture", "roles", 2)[-1]
        assert [(camera["path"], camera["role"]) for camera in told["roles"]] == [("cam-a", "scene"), ("cam-b", "gripper")]
        assert [(camera["path"], camera["role"]) for camera in told["chosen"]] == [("cam-b", "gripper")]


def test_a_window_that_does_not_show_a_camera_gives_it_no_role(tmp_path):
    """Its page knew the kit of before; another window has given the two each other's roles since."""
    with Station(tmp_path, capture={"cameras": [{"path": "cam-c", "name": "Kamera cam-c", "arrived": 13}]}) as station:
        station.kit.change(camera_roles=[hostile.entry("cam-a", "gripper"), hostile.entry("cam-b", "scene")], wrist_camera=True)
        now = station.kit.read()
        for old in ([("cam-a", "scene"), ("cam-b", "gripper")], [("cam-a", "scene")], [("cam-b", "gripper")]):
            body = {"cameras": [{"path": path, "role": role} for path, role in old]}
            assert station.ask("POST", "/cameras/roles", body) == (400, {"ok": False, "message": texts_de.UNKNOWN_CAMERA_DE})
        assert station.kit.read() == now
        kept_and_new = [{"path": "cam-a", "role": "gripper"}, {"path": "cam-c", "arrived": "13", "role": "scene"}]
        assert station.ask("POST", "/cameras/roles", {"cameras": kept_and_new})[0] == 200


def test_a_reset_takes_the_tower_s_refusal_along(tmp_path):
    """No camera is assigned any more, so „Diese Kamera …“ is about none (R1-N4)."""
    with Station(tmp_path, capture={"reason_de": "Diese Kamera kann es nicht."}) as station:
        station.ask("GET", "/cameras/scan")
        station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-a", "arrived": "11", "role": "scene"}]})
        assert station.ask("POST", "/scene-camera-profile", {"profile": "tower_v1"})[0] == 409
        assert station.ask("GET", "/status")[1]["scene_camera_hint"] == "Diese Kamera kann es nicht."
        assert station.ask("POST", "/factory-reset", {"confirm": True, "confirm_again": True, "confirm_text": "ZURÜCKSETZEN"})[0] == 200
        status = station.ask("GET", "/status")[1]
        assert (status["cameras"], status["scene_camera_hint"]) == ([], None)


def test_the_status_names_whose_calibration_the_robot_works_with(tmp_path, disk):
    """In the robot tier's words once one ran; of a robot another account has at this moment nobody knows it."""
    says = [{"event": "arm_check", "present": True, "kind": "camera_only", "created_utc": "2026-12-24T10:15:00Z", "folder": EVA.sid,
             "code": "replaced", "changed": True, "unread": []}]
    with Station(tmp_path / "max", robot={"says": says}) as station:
        assert station.ask("GET", "/status")[1]["kit"]["arm_check"]["code"] == "none"
        assert station.ask("POST", "/environment/start", {})[0] == 200
        end = time.monotonic() + 30
        while (said := station.ask("GET", "/status")[1]["kit"]["arm_check"])["code"] == "none":
            assert time.monotonic() < end
        assert said == {"present": True, "kind": "camera_only", "created_utc": "2026-12-24T10:15:00Z", "account": "eva",
                        "sid_tail": None, "own": False, "code": "replaced",
                        "message": texts_de.CALIBRATION_DE["replaced"].format(name="„eva“", day=" vom 24.12.2026 (Arm-Check übersprungen)")}
        assert station.ask("POST", "/environment/stop", {})[0] == 200
        station.let_go()
        assert station.ask("GET", "/status")[1]["kit"]["arm_check"] == said, "until something newer is known"
        other = kit_state.KitState(station.kit.root, False, EVA)
        assert other.take("environment") is None
        assert station.ask("GET", "/status")[1]["kit"]["arm_check"] is None
        other.release()
        assert station.ask("GET", "/status")[1]["kit"]["arm_check"] is None, "Eva may have measured: nobody knows until we look"
        assert station.kit.take("a look") is None
        assert station.ask("GET", "/status")[1]["kit"]["arm_check"]["code"] == "none", "and that is what lies there"
        station.kit.release("a look")
        assert station.ask("GET", "/status")[1]["kit"]["arm_check"]["code"] == "none", "it stays known while nobody else has it"


def test_a_reset_says_whose_arm_check_still_counts(tmp_path, disk):
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    for account in (EVA, MAX):
        disk.account = account.sid
        folder = kit_calib.ensure_own_folder(root, account.sid, True) / "calibration"
        folder.mkdir()
        (folder / "arm_check.json").write_text(json.dumps({"contract_hash": calibration._CONTRACT,
                                                           "created_utc": "2026-12-24T10:15:00Z"}))
        disk.facts_of[str(folder / "arm_check.json")] = disk.facts(folder / "arm_check.json")          # that account's
    with Station(tmp_path / "max", kit_root=root, for_machine=True) as station:
        status, answer = station.ask("POST", "/factory-reset", {"confirm": True, "confirm_again": True,
                                                                "confirm_text": "ZURÜCKSETZEN"})
        assert status == 200 and answer["kit_arm_check_remains"] is True
        assert answer["message"] == f"{texts_de.RESET_DONE_DE} {texts_de.RESET_REMAINS_DE}"
        assert not (root / "calib" / MAX.sid).exists() and (root / "calib" / EVA.sid / "calibration" / "arm_check.json").exists()


def test_a_pc_that_cannot_open_a_camera_says_what_is_missing(tmp_path):
    """In the capture process's words, whatever they are (Appendix 2 T3)."""
    said = {"ok": False, "code": "media_feature_pack", "message": "Windows fehlt etwas."}
    with Station(tmp_path, capture={**said, "silent": True}) as station:
        station.stage.wait_for("capture", "starts")
        end = time.monotonic() + 10
        while (capture := station.ask("GET", "/status")[1]["capture"])["ok"]:
            assert time.monotonic() < end
        assert capture == said


# ── maintenance ──────────────────────────────────────────────────────────────────────────────────────────────

def test_a_factory_reset_takes_what_is_this_account_s_and_nothing_else(tmp_path, disk):
    """Acceptance 13."""
    whole = {"confirm": True, "confirm_again": True, "confirm_text": "ZURÜCKSETZEN"}
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("x")
    with Station(tmp_path) as station:
        station.ask("POST", "/environment/start", {})
        root = station.root
        for name in ("datasets/max/omx/videos/a.mp4", "hf/hub/model.bin", "c/x.lock", "run/clips/x.mp4", "run/station.lock",
                     "run/host.lock", "logs/robot.log"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("x")
        fake_ntfs.link(root / "datasets" / "link", outside)
        fake_ntfs.link(root / "run" / "link", outside)
        settings.store(root / "settings.json", {"port": 29500, "arm_trim": False})
        calibration = station.kit.own_folder()
        (calibration / "calibration").mkdir()
        (calibration / "calibration" / "arm_check.json").write_text("{}")
        station.kit.change(wrist_camera=True)
        for body in ({}, {**whole, "confirm": 1}, {**whole, "confirm_text": "ja"}, {**whole, "confirm_text": 7}):
            assert station.ask("POST", "/factory-reset", body)[0] == 400
        assert (root / "datasets").exists() and station.supervisor.phase == supervisor.UP
        status, answer = station.ask("POST", "/factory-reset", whole)
        assert status == 200 and answer["kit_arm_check_remains"] is False and "setup_code" not in answer
        assert station.stage.journal("robot", "finalized"), "the environment was stopped first, in its order"
        assert sorted(os.listdir(root / "run")) == ["host.lock", "station.lock"], "the running app's own"
        assert not {"datasets", "hf", "c", "settings.json"} & set(os.listdir(root)) and (root / "logs" / "robot.log").exists()
        assert not calibration.exists() and station.kit.read().wrist_camera is False and (outside / "keep").exists()
        assert station.ask("POST", "/environment/start", {})[0] == 200


@pytest.mark.parametrize("name", ["datasets", "run"])
def test_a_reset_takes_a_link_away_and_nothing_behind_it(tmp_path, name):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("x")
    with Station(tmp_path) as station:
        fake_ntfs.link(station.root / name, outside)
        assert station.ask("POST", "/factory-reset", {"confirm": True, "confirm_again": True,
                                                      "confirm_text": "ZURÜCKSETZEN"})[0] == 200
        assert (outside / "keep").exists() and not os.path.lexists(station.root / name)


def test_nothing_starts_during_a_reset(tmp_path, monkeypatch):
    wipe = system_api.SystemApi._wipe

    def slowly(self):
        time.sleep(1.0)
        return wipe(self)
    monkeypatch.setattr(system_api.SystemApi, "_wipe", slowly)
    with Station(tmp_path) as station:
        answers = []
        resetting = threading.Thread(target=lambda: answers.append(station.ask("POST", "/factory-reset", {
            "confirm": True, "confirm_again": True, "confirm_text": "ZURÜCKSETZEN"})))
        resetting.start()
        time.sleep(0.3)
        assert station.ask("POST", "/environment/start", {}) == (503, {"ok": False, "message": texts_de.BUSY_DE})
        resetting.join(30)
        assert answers[0][0] == 200 and not station.stage.journal("robot")


def test_a_start_that_waited_for_the_stop_of_a_reset_waits_for_the_reset(tmp_path, monkeypatch):
    """Between the stop and the deleting nothing may start: its datasets would go under its hands."""
    monkeypatch.setattr(system_api, "BUSY_WAIT_S", 20.0)
    wipe, wiped = system_api.SystemApi._wipe, []

    def slowly(self):
        time.sleep(0.5)
        found = wipe(self)
        wiped.append(time.monotonic())
        return found
    monkeypatch.setattr(system_api.SystemApi, "_wipe", slowly)
    with Station(tmp_path, robot={"finalizes_s": 0.5}) as station:
        station.ask("POST", "/environment/start", {})
        body, answers = {"confirm": True, "confirm_again": True, "confirm_text": "ZURÜCKSETZEN"}, []
        resetting = threading.Thread(target=lambda: answers.append(station.ask("POST", "/factory-reset", body)))
        resetting.start()
        station.wait_for(supervisor.STOPPING)
        assert station.ask("POST", "/factory-reset", body)[0] == 503, "one reset at a time"
        assert station.ask("POST", "/environment/start", {})[0] == 200
        resetting.join(30)
        assert answers[0][0] == 200 and wiped[0] < station.stage.journal("robot", "starts")[-1]["at"]
        assert (station.root / "datasets").is_dir()
        assert station.ask("POST", "/environment/stop", {})[0] == 200
        station.let_go()
        assert station.kit.holder() is None


def test_a_page_that_is_closed_during_a_reset_opens_nothing(tmp_path, monkeypatch):
    """The front cancels the answer of a page that is gone; the deleting goes on, and so does what it keeps out."""
    wiping, go_on = threading.Event(), threading.Event()
    wipe = system_api.SystemApi._wipe

    def slowly(self):
        wiping.set()
        go_on.wait(20)
        return wipe(self)
    monkeypatch.setattr(system_api.SystemApi, "_wipe", slowly)
    with Station(tmp_path) as station:
        body = json.dumps({"confirm": True, "confirm_again": True, "confirm_text": "ZURÜCKSETZEN"}).encode()
        with socket.create_connection(("127.0.0.1", station.front.port), timeout=10) as page:
            page.sendall(station.front.head("/api/system/factory-reset", method="POST", origin="ours",
                                            headers=[f"Content-Length: {len(body)}"]) + body)
            assert wiping.wait(10)
        time.sleep(0.3)
        assert station.ask("POST", "/environment/start", {})[0] == 503 and not station.stage.journal("robot")
        go_on.set()
        end = time.monotonic() + 10
        while station.ask("POST", "/environment/start", {})[0] != 200:
            assert time.monotonic() < end, "and afterwards it is open again"


MAINTENANCE = [("POST", "/factory-reset"), ("POST", "/scene-camera-profile"), ("POST", "/wrist-camera"),
               ("POST", "/robot-type"), ("POST", "/update"), ("POST", "/host/close"), ("POST", "/legacy-product/ack")]


def test_the_x_of_the_window_stops_the_environment_and_only_then_ends_the_app(tmp_path):
    """C4-12, RC-8: as „Stoppen“ does, and the host is asked once nothing of the robot runs any more."""
    with Station(tmp_path) as station:
        station.up()
        assert station.ask("POST", "/host/close", {}) == (200, {"ok": True, "message": texts_de.CLOSING_DE})
        assert station.closed == [(supervisor.DOWN,)]
        assert station.ask("POST", "/environment/start", {}) == (503, {"ok": False, "message": texts_de.CLOSING_DE})
        assert station.ask("POST", "/host/close", {})[0] == 200, "the host's answer got lost: it is asked again"
        assert len(station.closed) == 2


def test_the_x_beside_an_environment_that_does_not_end_is_the_student_s_word(tmp_path, monkeypatch):
    monkeypatch.setattr(system_api, "BUSY_WAIT_S", 0.3)
    with Station(tmp_path) as station:
        monkeypatch.setattr(station.supervisor, "ask", lambda what: _answered(supervisor.STUCK))
        assert station.ask("POST", "/host/close", {}) == (500, {"ok": False, "message": texts_de.STUCK_DE})
        monkeypatch.setattr(station.supervisor, "ask", lambda what: _answered(supervisor.BUSY))
        assert station.ask("POST", "/host/close", {}) == (503, {"ok": False, "message": texts_de.BUSY_DE})
        assert station.closed == [], "nobody has said yet that it closes all the same"
        for body in ({"force": 1}, {"force": "true"}):
            assert station.ask("POST", "/host/close", body)[0] == 503, "a word is true and nothing like it"
        assert station.ask("POST", "/host/close", {"force": True})[0] == 200 and len(station.closed) == 1


def _answered(outcome: str) -> Future:
    future: Future = Future()
    future.set_result(supervisor.Answer(outcome))
    return future


def test_two_x_at_once_are_one_stop_and_a_page_that_goes_takes_nothing_back(tmp_path, monkeypatch):
    with Station(tmp_path) as station:
        asked, answer = [], Future()
        monkeypatch.setattr(station.supervisor, "ask", lambda what: (asked.append(what), answer)[1])
        head = station.front.head("/api/system/host/close", method="POST", origin="ours", headers=["Content-Length: 2"])
        with socket.create_connection(("127.0.0.1", station.front.port), timeout=30) as gone:
            gone.sendall(head + b"{}")
            _until(lambda: asked == ["stop"])
        answers: list = []
        others = [threading.Thread(target=lambda: answers.append(station.ask("POST", "/host/close", {}))) for _ in range(2)]
        for other in others:
            other.start()
        time.sleep(0.2)
        assert asked == ["stop"] and station.closed == []
        answer.set_result(supervisor.Answer(supervisor.STOPPED))
        for other in others:
            other.join(30)
        assert [status for status, _ in answers] == [200, 200] and len(station.closed) == 1


def _until(so, within_s: float = 30.0) -> None:
    end = time.monotonic() + within_s
    while not so():
        assert time.monotonic() < end
        time.sleep(0.005)


def test_what_sets_the_pc_up_is_done_at_the_pc(tmp_path, monkeypatch):
    """Owner R12: a page of another device is answered 403 ``local_only``, whatever it sends; what a lesson needs is not."""
    from edubotics_station import zones

    monkeypatch.setattr(zones.LocalZone, "name", "lan")
    with Station(tmp_path) as station:
        for method, path in MAINTENANCE:
            assert station.ask(method, path, {"confirm": True}) == (
                403, {"ok": False, "code": "local_only", "message": texts_de.MAINTENANCE_AT_PC_DE})
        assert station.ask("GET", "/status")[1]["zone"] == "lan"
        rules = {route: rule for route, (rule, _) in station.front.front.system_api._routes.items()}
        assert sorted(route for route, rule in rules.items() if rule == system_api.LOCAL) == sorted(MAINTENANCE)
        assert sorted(route[1] for route, rule in rules.items() if rule == system_api.PUBLIC) == [
            "/health", "/netzwerk-check", "/update/check"]


# ── the rest ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_protokoll_is_a_stream_of_german_lines(tmp_path):
    with Station(tmp_path) as station:
        for line in ("[FEHLER] eins", "english", "[WARNUNG] größer"):
            station.protokoll.add(line, "robot")
        with socket.create_connection(("127.0.0.1", station.front.port), timeout=10) as client:
            client.sendall(station.front.head("/api/system/protokoll"))
            got = reads.until(lambda: client.recv(4096), lambda got: "größer".encode() in got)
            assert b"Content-Type: text/event-stream" in got and b"english" not in got
            assert b"data: [FEHLER] eins\n\n" in got
            station.protokoll.add("[STOPP] danach", "robot")
            got = reads.until(lambda: client.recv(4096), lambda got: b"danach" in got)
            assert b"eins" not in got, "a line is sent once"


def test_a_quiet_protokoll_gives_a_sign_of_life(tmp_path, monkeypatch):
    """A page, or what lies between, takes a silent stream for a dead one."""
    monkeypatch.setattr(system_api, "PING_S", 0.6)
    with Station(tmp_path) as station:
        with socket.create_connection(("127.0.0.1", station.front.port), timeout=10) as client:
            client.sendall(station.front.head("/api/system/protokoll"))
            reads.until(lambda: client.recv(4096), lambda got: got.count(b": ping\n\n") >= 2)


def test_one_network_check_at_a_time_and_its_answer_for_a_while(tmp_path, monkeypatch):
    ran = []

    def run():
        ran.append(1)
        time.sleep(0.3)
        return netcheck._result([("cloud", "x", True, "")])
    monkeypatch.setattr(netcheck, "run", run)
    with Station(tmp_path) as station:
        answers = []
        asking = [threading.Thread(target=lambda: answers.append(station.ask("GET", "/netzwerk-check"))) for _ in range(5)]
        for one in asking:
            one.start()
        for one in asking:
            one.join(30)
        assert len(answers) == 5 and len({json.dumps(answer) for answer in answers}) == 1 and len(ran) == 1
        station.ask("GET", "/netzwerk-check")
        assert len(ran) == 1
        monkeypatch.setattr(system_api, "NET_CACHE_S", 0.0)
        station.ask("GET", "/netzwerk-check")
        assert len(ran) == 2


@pytest.mark.parametrize("body", [b"{", b"[]", b"\xff", b"null", b'{"cloud_only": 0}', b"[" * 50_000, b"x" * 300_000])
def test_a_body_that_is_no_object_is_none(tmp_path, body):
    with Station(tmp_path, arm_link={"verdict": NO_ARM}) as station:
        assert station.ask("POST", "/environment/start", body)[0] == 400


# ── the earlier product (C7-05) ──────────────────────────────────────────────────────────────────────────────

def _earlier(station) -> tuple:
    said = station.ask("GET", "/status")[1]["legacy_product"]
    return said["state"], said["message"], said["acknowledged"]


@pytest.fixture
def earlier(monkeypatch):
    """``earlier(notice)``: what the detector finds on this PC from now on."""
    def finds(notice: str) -> None:
        state = {"": legacy_product.ABSENT, legacy_product.MAYBE: legacy_product.UNKNOWN}.get(notice, legacy_product.PRESENT)
        monkeypatch.setattr(legacy_product, "now", lambda: (state, notice))
    return finds


def test_the_earlier_product_is_told_of_until_somebody_has_read_it(tmp_path, earlier):
    """„Verstanden“ is this account's and lasts; a reset of its data brings the word back, and only while there is one."""
    earlier(legacy_product.FOUND)
    there = legacy_product.PRESENT, texts_de.LEGACY_PRODUCT_DE[legacy_product.FOUND]
    with Station(tmp_path) as station:
        file = station.root / "settings.json"
        settings.store(file, {"port": 29500, "arm_trim": False})
        assert _earlier(station) == (*there, False)
        for _ in range(2):                                       # two windows, one after the other
            assert station.ask("POST", "/legacy-product/ack", {}) == (200, {"ok": True})
        assert _earlier(station) == (*there, True)
        assert settings.read(file) == {"schema": 1, "port": 29500, "arm_trim": False, "legacy_notice_ack": ["found"]}, "nothing else is lost"
    with Station(tmp_path) as station:                           # the next start of the app
        assert _earlier(station) == (*there, True)
        assert station.ask("POST", "/factory-reset", RESET)[0] == 200
        assert _earlier(station) == (*there, False)
        earlier("")
        assert _earlier(station) == (legacy_product.ABSENT, "", False), "it was uninstalled while the app ran"


def test_whoever_read_that_it_is_installed_still_hears_that_data_was_left_behind(tmp_path, earlier):
    """Clicked away in the first week, uninstalled too early in the second: only this sentence says how the recordings come back."""
    with Station(tmp_path) as station:
        for number, notice in enumerate(texts_de.LEGACY_PRODUCT_DE):
            earlier(notice)
            assert _earlier(station)[1:] == (texts_de.LEGACY_PRODUCT_DE[notice], False)
            station.ask("POST", "/legacy-product/ack", {})
            assert _earlier(station)[2] is True
            assert len(settings.read(station.root / "settings.json")["legacy_notice_ack"]) == number + 1
        earlier(legacy_product.FOUND)
        assert _earlier(station)[2] is True, "installed once more, and that was read"


@pytest.mark.parametrize("junk", [True, "found", {"found": 1}, [["found"], None, 7], None])
def test_what_somebody_else_wrote_there_is_no_word_of_this_account(tmp_path, earlier, junk):
    earlier(legacy_product.DATA_ONLY)
    with Station(tmp_path) as station:
        settings.store(station.root / "settings.json", {"legacy_notice_ack": junk})
        assert _earlier(station)[2] is False
        assert station.ask("POST", "/legacy-product/ack", {})[0] == 200 and _earlier(station)[2] is True


def test_the_word_waits_for_another_writer_of_the_settings(tmp_path, earlier):
    """Whoever reads, changes and stores the file meanwhile loses neither his own change nor this one."""
    earlier(legacy_product.FOUND)
    with Station(tmp_path) as station:
        file = station.root / "settings.json"
        with settings.locked(file):
            content = settings.read(file)
            pressed = threading.Thread(target=station.ask, args=("POST", "/legacy-product/ack", {}))
            pressed.start()
            time.sleep(0.5)
            settings.store(file, {**content, "arm_trim": True})
        pressed.join(30)
        assert settings.read(file) == {"schema": 1, "arm_trim": True, "legacy_notice_ack": ["found"]}


def test_a_word_that_could_not_be_kept_is_said_and_the_notice_stays(tmp_path, monkeypatch, earlier):
    earlier(legacy_product.FOUND)
    with Station(tmp_path) as station:
        with monkeypatch.context() as full:
            full.setattr(settings, "store", lambda path, content: (_ for _ in ()).throw(OSError(28, "No space left on device")))
            assert station.ask("POST", "/legacy-product/ack", {}) == (500, {"ok": False, "message": texts_de.FILE_FAILED_DE})
            assert _earlier(station)[2] is False
        with monkeypatch.context() as held:
            held.setattr(settings, "read", lambda path: (_ for _ in ()).throw(settings.Unreadable(path)))
            station.front.front.system_api._notices_read = None
            assert _earlier(station)[2] is False, "the page is answered all the same"
        assert station.ask("POST", "/legacy-product/ack", {})[0] == 200 and _earlier(station)[2] is True


def test_a_kit_file_nobody_can_read_costs_what_needs_it_and_not_the_page(tmp_path, monkeypatch):
    """A scanner has it, or an account made it anew and shut the others out: the page goes on with what was read last, and
    a start, which would send the wrong cameras, says so."""
    with Station(tmp_path) as station:
        station.kit.change(wrist_camera=True)
        assert station.ask("GET", "/status")[1]["wrist_camera"] is True
        opens = kit_state._open_as_it_is

        def held(path, *how, **more):
            if path.name == "kit.json":
                raise BlockingIOError(11, "in use")
            return opens(path, *how, **more)
        monkeypatch.setattr(kit_state, "_open_as_it_is", held)
        monkeypatch.setattr(settings, "PATIENCE_S", 0.1)
        status, answer = station.ask("GET", "/status")
        assert status == 200 and answer["wrist_camera"] is True and answer["hardware_ready"] is True
        assert station.ask("POST", "/wrist-camera", {"enabled": False}) == (500, {"ok": False, "message": texts_de.FILE_FAILED_DE})
        assert station.ask("POST", "/environment/start", {})[0] == 409 and not station.stage.journal("robot")
        monkeypatch.setattr(kit_state, "_open_as_it_is", opens)
        assert station.ask("POST", "/environment/start", {})[0] == 200


@pytest.mark.parametrize("damage", [None, b"{}", b"[]", b"\xff", b'{"enc": 1, "kid": 2, "pub": 3}', "other kid"])
def test_a_key_file_that_is_none_is_no_key(tmp_path, damage):
    with Station(tmp_path) as station:
        assert station.ask("POST", "/environment/start", {})[0] == 200
        key = key_file(station.root)
        assert station.ask("GET", "/robot-key")[1]["key"]["kid"] == key["kid"]
        path = station.root / "run" / "robot-key" / robot_env.KEY_FILE
        if damage is None:
            path.unlink()
        else:
            path.write_bytes(json.dumps({**key, "kid": "0" * 16}).encode() if damage == "other kid" else damage)
        assert station.ask("GET", "/robot-key") == (200, {"ok": True, "key": None})


def test_the_key_of_a_tier_that_is_gone_is_nobody_s(tmp_path):
    """A page of another device would encrypt the student's token for it."""
    with Station(tmp_path) as station:
        station.ask("POST", "/environment/start", {})
        key_file(station.root)
        assert station.ask("GET", "/robot-key")[1]["key"] is not None
        station.ask("POST", "/environment/stop", {})
        assert (station.root / "run" / "robot-key" / robot_env.KEY_FILE).exists()
        assert station.ask("GET", "/robot-key") == (200, {"ok": True, "key": None})


def test_the_page_reads_whether_own_programs_run_and_why_not(tmp_path):
    """C6-03: the last word of their broker as it is. A reason stays to be read when the environment is gone, until the
    next one begins; a „ready" does not."""
    def reads() -> tuple:
        status, said = station.ask("GET", "/status")
        assert status == 200
        return said["sandbox"]["ok"], said["sandbox"]["message"], said["container_status"]["code_runner"]

    def will_read(*wanted) -> None:
        end = time.monotonic() + 30
        while reads() != wanted:
            assert time.monotonic() < end, (reads(), wanted)
            time.sleep(0.02)
    with Station(tmp_path, sandbox={"says": {"event": "unavailable", "reason": "wall", "message": "Heute nicht."}}) as station:
        assert reads() == (False, "", "exited")
        station.up()
        will_read(False, "Heute nicht.", "running")
        assert station.ask("stop").outcome == supervisor.STOPPED
        will_read(False, "Heute nicht.", "exited")
        station.stage.order(sandbox={"hangs": True})
        station.up()
        assert reads() == (False, "", "running")
        station.kill("sandbox")
        will_read(False, "", "exited")
        assert station.ask("stop").outcome == supervisor.STOPPED
        station.stage.order(sandbox={"says": {"event": "ready", "message": "Java nicht."}})
        station.up()
        will_read(True, "Java nicht.", "running")
        assert station.ask("stop").outcome == supervisor.STOPPED
        will_read(False, "", "exited")
