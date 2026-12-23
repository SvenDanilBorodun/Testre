# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the Pi agent answers on ``/api/system``, recorded from the agent itself (spec C, C4-08a; Appendix 4 B4).

The page was written against ``robotis_ai_setup/pi_agent/agent.py``; the station answers the same page. So the agent's own
router and handlers run here on a loopback socket, on a V1 rig (the station's robot), with the fakes of
``pi_agent/tests/test_agent_api.py`` for Docker, the serial ports, the cameras and the network, and every outcome of
every route is written down as its status and the shape of its JSON: each key with the type of its value.

    python native/tests/tools/record_system_contract.py --write     the fixture anew
    python native/tests/tools/record_system_contract.py --check     exit 1 when the agent answers otherwise
"""

from __future__ import annotations

import contextlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch
import urllib.error
import urllib.request

REPO = Path(__file__).resolve().parents[3]
FIXTURE = REPO / "native" / "tests" / "fixtures" / "system_api_contract.json"
LEADER, FOLLOWER = "/dev/serial/by-id/usb-1a86_L-if00", "/dev/serial/by-id/usb-1a86_F-if00"
CAMERA, OTHER_CAMERA = (f"/dev/v4l/by-id/usb-{name}-video-index0" for name in ("Turm", "Andere"))
UP = {"physical_ai_manager": "running", "open_manipulator": "running", "physical_ai_server": "running",
      "code_runner": "running"}
DOWN = {**UP, "open_manipulator": "exited", "physical_ai_server": "exited", "code_runner": "exited"}


def shape(value):
    """The JSON type of a value; of an object every key's, of a list its first entry's."""
    if isinstance(value, dict):
        return {key: shape(inner) for key, inner in sorted(value.items())}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    return {bool: "boolean", int: "number", float: "number", str: "string", type(None): "null"}[type(value)]


class Pi:
    """One agent on a loopback port, whose peer is trusted as a process on the Pi is."""

    def __init__(self, folder: Path) -> None:
        os.environ["EDUBOTICS_PI_AUTH_FILE"] = str(folder / "pi_auth.json")
        os.environ["EDUBOTICS_PI_CONSOLE"] = ""
        sys.path.insert(0, str(REPO / "robotis_ai_setup"))
        from pi_agent import agent

        self.agent, self.env_file = agent, folder / ".env"
        self.env_file.write_text("EDUBOTICS_ROBOT_TYPE=v1_studio\n", "utf-8")
        self.app = agent.AgentApp(env_file=str(self.env_file), compose_file=str(folder / "none.yml"))
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self.app._make_handler())
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def ask(self, method: str, path: str, body=None) -> tuple:
        request = urllib.request.Request(f"http://127.0.0.1:{self._server.server_address[1]}{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return answer.status, json.loads(answer.read() or b"null")
        except urllib.error.HTTPError as answer:
            with answer:
                return answer.code, json.loads(answer.read() or b"null")


def record(folder: Path) -> list:
    """``[{method, path, outcome, status, shape}, …]``."""
    pi = Pi(folder)
    agent, app, found = pi.agent, pi.app, []
    docker, arms = agent.docker_manager, agent.identify_arm

    def note(outcome: str, method: str, path: str, body=None, **fakes) -> None:
        targets = {"containers": (docker, "get_container_status"), "started": (docker, "start_robot_tier"),
                   "stopped": (docker, "stop_robot_tier"), "reset": (docker, "factory_reset"),
                   "login": (app, "_manager_login_state"), "scan": (arms, "scan_and_identify_arms"),
                   "cameras": (agent.camera_enum, "list_video_devices"), "formats": (agent.camera_enum, "list_formats"),
                   "key": (agent.robot_key, "read_key"), "update": (agent.update_checker, "check_for_agent_update"),
                   "job": (app, "_run_update_job"), "cloud": (app, "_probe_cloud")}
        fakes = {"containers": DOWN, "login": "enforced", **fakes}
        with contextlib.ExitStack() as stack:
            for name, value in fakes.items():
                stack.enter_context(patch.object(*targets[name], return_value=value))
            stack.enter_context(patch.object(docker, "ensure_environment_stopped", return_value=None))
            stack.enter_context(patch.object(app, "_tcp_reachable", return_value=True))
            stack.enter_context(patch.object(app, "_tls_genuine", return_value=(True, "")))
            stack.enter_context(patch.object(agent, "detect_lan_ip", return_value="192.168.1.5"))
            status, answer = pi.ask(method, path, body)
        found.append({"method": method, "path": path.partition("?")[0], "outcome": outcome, "status": status,
                      "shape": shape(answer)})

    @contextlib.contextmanager
    def held():
        with app._lifecycle_lock, patch.object(agent, "_LIFECYCLE_LOCK_WAIT_S", 0.05):
            yield

    def arm(path):
        return agent.ArmDevice(serial_path=path)
    try:
        note("up", "GET", "/health")
        note("nothing connected", "GET", "/status")
        note("no arm", "POST", "/scan-arms", {}, scan=(None, None))
        note("the leader alone", "POST", "/scan-arms", {}, scan=(arm(LEADER), None))
        note("not ready", "POST", "/environment/start", {})
        note("found", "POST", "/scan-arms", {"force": True}, scan=(arm(LEADER), arm(FOLLOWER)))
        with held():
            for path in ("/scan-arms", "/cameras/roles", "/scene-camera-profile", "/environment/start", "/environment/stop"):
                note("busy", "POST", path, {"cameras": [], "profile": "legacy"})
        note("found", "GET", "/cameras/scan", cameras=[{"path": CAMERA, "name": "Turm"}])
        note("no device named", "GET", "/cameras/preview")
        note("a device nobody found", "GET", "/cameras/preview?device=http://x")
        note("stopped", "POST", "/cameras/preview/stop", {})
        note("no list", "POST", "/cameras/roles", {"cameras": 7})
        note("no such role", "POST", "/cameras/roles", {"cameras": [{"path": CAMERA, "role": "x"}]})
        note("a role this robot has not", "POST", "/cameras/roles", {"cameras": [{"path": CAMERA, "role": "gripper"}]})
        note("the tower without a camera", "POST", "/scene-camera-profile", {"profile": "tower_v1"})
        note("set", "POST", "/cameras/roles", {"cameras": [{"path": CAMERA, "role": "scene"}]})
        note("an entry without a path", "POST", "/cameras/roles", {"cameras": [{"role": "scene"}]})
        note("two for one role", "POST", "/cameras/roles", {"cameras": [{"path": CAMERA, "role": "scene"},
                                                                        {"path": OTHER_CAMERA, "role": "scene"}]})
        note("no such profile", "POST", "/scene-camera-profile", {"profile": "x"})
        note("set", "POST", "/scene-camera-profile", {"profile": "legacy"})
        note("the robot it is", "POST", "/robot-type", {"robot_type": "v1_studio"})
        note("another robot", "POST", "/robot-type", {"robot_type": "x"})
        note("none named", "POST", "/robot-type", {})
        note("cloud only", "POST", "/environment/start", {"cloud_only": True})
        note("started", "POST", "/environment/start", {}, started=True)
        note("runs already", "POST", "/environment/start", {}, containers=UP)
        note("failed", "POST", "/environment/start", {}, started=False)
        note("everything connected", "GET", "/status", containers=UP)
        note("stopped", "POST", "/environment/stop", {}, stopped=True)
        note("does not end", "POST", "/environment/stop", {}, stopped=False)
        note("nothing new", "GET", "/update/check", update=None)
        note("no such job", "GET", "/update/status/none")
        note("all fine", "GET", "/netzwerk-check", cloud=(True, None))
        note("up", "GET", "/roboter-studio/status", containers=UP)
        note("no leader", "POST", "/roboter-studio/leader-disable", {})
        note("no leader", "POST", "/roboter-studio/leader-enable", {})
        note("none", "GET", "/robot-key", key=None)
        note("there", "GET", "/robot-key", key={"enc": "e", "kid": "k", "pub": "p"})
        note("not confirmed", "POST", "/factory-reset", {})
        note("the word is missing", "POST", "/factory-reset", {"confirm": True, "confirm_again": True})
        whole = {"confirm": True, "confirm_again": True, "confirm_text": "zurücksetzen"}
        note("confirmed by words", "POST", "/factory-reset", {**whole, "confirm": "true", "confirm_again": "true"},
             reset=(True, "x"))
        note("failed", "POST", "/factory-reset", whole, reset=(False, "x"))
        note("done", "POST", "/factory-reset", whole, reset=(True, "x"))
        note("started", "POST", "/update", {}, job=None)
        note("an unknown path", "GET", "/nothing")
        note("an unknown path", "POST", "/nothing", {})
        # what only the Pi has: its outcomes stay in the fixture, so that a change of theirs is seen
        note("claimed or not", "GET", "/auth/state")
        note("no ticket", "POST", "/auth/session", {})
        note("no ticket", "POST", "/auth/claim", {})
        note("signed out", "POST", "/auth/logout", {})
        note("switched off", "POST", "/phone/toggle", {"enable": False})
        app._update_busy = False
        app._hardware.follower = arm(FOLLOWER)
        note("an older page server", "POST", "/environment/start", {}, login="open")
        note("a page server that does not answer", "POST", "/environment/start", {}, login="unknown")
        note("the arm runs alone", "POST", "/environment/start", {}, containers={**DOWN, "open_manipulator": "running"})
        note("the state cannot be read", "POST", "/environment/start", {}, containers={**DOWN, "code_runner": "error"})
    finally:
        pi.close()
    return found


def routes_of_the_agent() -> set:
    """``{(method, path)}`` the agent's router compares a request's path with, read from its source."""
    import ast

    tree = ast.parse((REPO / "robotis_ai_setup" / "pi_agent" / "agent.py").read_text("utf-8"))
    routes = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in ("do_GET", "do_POST"):
            method = node.name.removeprefix("do_")
            for compared in ast.walk(node):
                if isinstance(compared, ast.Compare) and ast.unparse(compared.left) == "path":
                    routes |= {(method, constant.value) for part in compared.comparators for constant in ast.walk(part)
                               if isinstance(constant, ast.Constant) and constant.value.startswith("/")}
    return routes


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="system-contract-") as folder:
        found = record(Path(folder))
    text = json.dumps(found, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    if sys.argv[1:] == ["--write"]:
        FIXTURE.write_text(text, "utf-8")
    elif sys.argv[1:] != ["--check"]:
        sys.exit(__doc__)
    return 0 if FIXTURE.read_text("utf-8") == text else 1


if __name__ == "__main__":
    sys.exit(main())
