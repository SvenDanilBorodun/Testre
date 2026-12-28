# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The characterisation transcripts t01 to t07: today's node through its rosbridge (spec C, C4-06, C4-11, C5-01, C5-05, C5-06,
C6-01; Appendix 1 A7).

    python native/tests/characterisation/transcripts.py --record [--out DIR]

The REFERENCE is the A6 image's real node under the bringup launch (``physical_ai_server_bringup.launch.py``:
the node, rosbridge 2.4.2, web_video_server, the Daten sidecar), started without s6 and without hardware with
``EDUBOTICS_ROBOT_TYPE=v1_studio`` and the compose file's ``HF_TOKEN_PATH``; rosbridge's port is published on ``127.0.0.1``. The ROBOT TIER is the real
``edubotics_robot.__main__.main`` started as the station starts it (``spawn_child``, a control channel, the
environment, the internal secret on stdin); the client connects to the ``internal_port`` of its ``ready``. Neither
side has an arm or a camera: t01 sees an idle node, t02 runs a program in the simulator (``sim`` sibling), which
drives no arm on either side, t03 hands over a Hugging Face token that is nobody's (the image keeps it in its file,
the tier in memory), t04 starts a recording nobody can make, t05 asks the Daten service, which has no dataset on either
side, t06 asks for the tower kit's calibration on a robot nobody said has a tower, t07 moves by hand an arm that is not there.
The client is ``rosbridge_transcript``'s (one aiohttp client for both).

A case's observation is reduced by ``properties`` to what may be compared: identities, JSON keys, phase
sequences, monotonic stamps and timing CLASSES, never values that differ per run (Appendix 1 A4). A property that
differs must name an entry of ``INTENTIONAL.py`` in ``INTENTIONAL_CASES``. Into ``fixtures/`` the recorder writes
only from committed code (the tree may differ from its commit in ``native/tests/fixtures/`` and this ``fixtures/``
alone); ``--out`` skips that check.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
ENGINE = REPO / "native" / "engine"
FIXTURES = HERE / "fixtures"
sys.path[:0] = [str(REPO / "native" / "tests" / name) for name in ("differential", "tools")]
import product_path  # noqa: E402
import rosbridge_transcript as transcript  # noqa: E402

START_S = 240.0          # the reference node was up 21 s after its container started (emulated on arm64)
TIER_START_S = 120.0     # the robot tier's ready came after 2.0-2.6 s on a workstation (test_robot_tier_boot.py)
STOP_S = 60.0            # the tier exits within 5 s of its stop (test_robot_tier_boot.py)
IDLE_OBSERVE_S = 9.0
RUN_S = 40.0             # the simulator program ran within 4 s on both sides on a workstation
V1 = "v1_studio"
LATCHED = ("/edubotics/signal_status", "/edubotics/hf_token_state", "/edubotics/cloud_inference_state",
           "/edubotics/calibration_state", "/edubotics/daten_state")
REFERENCE_COMMAND = (
    "source /opt/ros/jazzy/setup.bash && source \"$COLCON_WS/install/setup.bash\" && mkdir -p /tmp/calib /tmp/hf && "
    f"export EDUBOTICS_ROBOT_TYPE={V1} EDUBOTICS_CALIB_DIR=/tmp/calib HF_HOME=/tmp/hf HF_HUB_DISABLE_TELEMETRY=1 "
    "HF_HUB_OFFLINE=1 HF_TOKEN_PATH=/run/edubotics-hf/token && "
    "dpkg-query -W -f '${Package} ${Version}\\n' " + " ".join(transcript.ROS_PACKAGES) + " | sed 's/^/PACKAGE /' && "
    "cd /tmp && exec ros2 launch physical_ai_server physical_ai_server_bringup.launch.py")
TIER_DRIVER = product_path.CODE + """
from edubotics_robot import __main__ as tier
sys.exit(tier.main(sys.argv[1:]))
"""
# A program the simulator runs on both sides: pin a destination in reach, then move to it.
PROGRAM = {"blocks": {"languageVersion": 0, "blocks": [{
    "type": "edubotics_destination_pin", "fields": {"NAME": "P", "X": "0.20", "Y": "0.0", "Z": "0.05"},
    "next": {"block": {"type": "edubotics_move_to", "inputs": {"DESTINATION": {"block": {
        "type": "edubotics_destination_ref", "fields": {"NAME": "P"}}}}}}}]},
    "sim": {"enabled": True, "objects": []}}


class ReferenceNode:
    """The reference image's node under its bringup launch, rosbridge on a published loopback port."""

    def __enter__(self) -> "ReferenceNode":
        self.image = transcript.reference_image()
        inspected = subprocess.run(["docker", "image", "inspect", self.image], capture_output=True, text=True)
        if inspected.returncode != 0:
            raise SystemExit(f"{self.image} is not a local image: this recorder never pulls")
        self.meta = json.loads(inspected.stdout)[0]
        self.container = subprocess.run(
            ["docker", "run", "-d", "--rm", "--pull", "never", "--platform", "linux/amd64", "-p", "127.0.0.1::9090",
             "--entrypoint", "/bin/bash", self.image, "-c", REFERENCE_COMMAND],
            capture_output=True, text=True, check=True).stdout.strip()
        mapped = subprocess.run(["docker", "port", self.container, "9090/tcp"], capture_output=True, text=True,
                                check=True).stdout.split()[0]
        self.target = transcript.Target.reference(int(mapped.rpartition(":")[2]), 0)
        return self

    def packages(self) -> list[str]:
        logs = subprocess.run(["docker", "logs", self.container], capture_output=True, text=True).stdout
        return [line[len("PACKAGE "):] for line in logs.splitlines() if line.startswith("PACKAGE ")]

    def __exit__(self, *exc) -> None:
        subprocess.run(["docker", "rm", "-f", self.container], capture_output=True, check=False)


class RobotTier:
    """The real robot tier as the station starts it; ``target`` is its internal port with the secret."""

    def __init__(self, workdir: Path) -> None:
        self.workdir = workdir
        self.lines: list[str] = []

    def __enter__(self) -> "RobotTier":
        import secrets
        import threading
        sys.path.insert(0, str(ENGINE))
        from edubotics_proc import channel, spawn
        self.secret = secrets.token_urlsafe(32)
        env = dict(os.environ, EDUBOTICS_ROBOT_TYPE=V1, EDUBOTICS_CALIB_DIR=str(self.workdir / "calib"),
                   EDUBOTICS_DATA_ROOT=str(self.workdir / "datasets"), EDUBOTICS_WRIST_CAMERA="0",
                   HF_HOME=str(self.workdir / "hf"),
                   HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1", HF_HUB_OFFLINE="1",
                   HOME=str(self.workdir), USERPROFILE=str(self.workdir))
        (self.workdir / "calib").mkdir(parents=True, exist_ok=True)
        self.parent, end = channel.pair()
        self.process = spawn.spawn_child(spawn.python_argv("-c", TIER_DRIVER, "--control", str(end.number)),
                                         inherit_handles=[end.number], stdin_lines=[self.secret], env=env)
        end.close()
        for stream in (self.process.stdout, self.process.stderr):
            threading.Thread(target=self._pump, args=(stream,), daemon=True).start()
        ready = self.parent.receive(TIER_START_S)
        while ready and ready.get("event") == "port" and ready.get("name") == "daten":
            ready = self.parent.receive(TIER_START_S)      # the Daten sidecar's port may come first (C4-05c)
        if not ready or ready.get("event") != "ready":
            self.__exit__()
            raise RuntimeError(f"the robot tier sent no ready ({ready}):\n" + "\n".join(self.lines[-40:]))
        self.target = transcript.Target.subset(ready["internal_port"], self.secret)
        return self

    def _pump(self, stream) -> None:
        for raw in iter(stream.readline, b""):
            self.lines.append(raw.decode("utf-8", "replace").rstrip("\r\n"))

    def __exit__(self, *exc) -> None:
        try:
            self.parent.send("shutdown")
        except OSError:
            pass
        try:
            self.process.wait(STOP_S)
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(STOP_S)
            self.parent.close()


async def node_up(target, deadline_s: float) -> None:
    """Wait until the node's ``/heartbeat`` reaches a client through ``target``."""
    import aiohttp
    end, last = time.monotonic() + deadline_s, None
    while time.monotonic() < end:
        try:
            async with aiohttp.ClientSession() as session:
                link = await transcript.Link.open(session, target)
                await link.send({"op": "subscribe", "topic": "/heartbeat", "type": "std_msgs/msg/Empty"})
                beat = await link.until(lambda f: f.get("op") == "publish", 3.0)
                await link.close()
                if beat is not None:
                    return
        except Exception as error:   # noqa: BLE001 - still starting
            last = error
        await asyncio.sleep(1.0)
    raise RuntimeError(f"the node never answered through {target.bridge_url}: {last!r}")


def _payload(entry) -> dict:
    """The JSON object a ``std_msgs/String`` frame carries."""
    try:
        value = json.loads(entry["frame"]["msg"]["data"])
    except (KeyError, TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


async def t01_idle_connect(case: transcript.Case) -> dict:
    """Connect to an idle node: heartbeat cadence, the idle identity tick, the latched topics replayed at once with
    their JSON keys, ``/task/status`` not replayed."""
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "/heartbeat", "type": "std_msgs/msg/Empty", "id": "h"})
    await link.send({"op": "subscribe", "topic": "/task/status", "type": "physical_ai_interfaces/msg/TaskStatus",
                     "id": "s"})
    latched = {}
    for topic in LATCHED:
        probe = await case.link()
        await probe.send({"op": "subscribe", "topic": topic, "type": "std_msgs/msg/String", "id": "l"})
        first = await probe.until(lambda f: f.get("op") == "publish", 5.0)
        latched[topic] = None if first is None else {"after": first["t"], "keys": sorted(_payload(first))}
        await probe.close()
    await link.quiet(IDLE_OBSERVE_S)
    beats = [e["t"] for e in link.publishes(topic="/heartbeat")]
    ticks = [{"t": e["t"], "robot_type": e["frame"]["msg"]["robot_type"],
              "robot_profile": e["frame"]["msg"]["robot_profile"], "phase": e["frame"]["msg"]["phase"],
              "capabilities": sorted(json.loads(e["frame"]["msg"]["capabilities_json"] or "{}"))}
             for e in link.publishes(topic="/task/status")]
    late = await case.link()
    await asyncio.sleep(1.0)
    await late.send({"op": "subscribe", "topic": "/task/status", "type": "physical_ai_interfaces/msg/TaskStatus"})
    replayed = late.publishes(await late.quiet(0.5))
    return {"beats": beats, "ticks": ticks, "latched": latched, "late_task_status_within_0_5s": len(replayed)}


async def t02_sim_program(case: transcript.Case) -> dict:
    """``/workflow/start`` with a ``sim`` sibling: the start's answer, the ``/workflow/status`` phases, the
    ``/sim/joint_states`` stamps; then ``/workflow/stop`` and what follows it."""
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "/workflow/status",
                     "type": "physical_ai_interfaces/msg/WorkflowStatus", "id": "w"})
    await link.send({"op": "subscribe", "topic": "/sim/joint_states", "type": "sensor_msgs/msg/JointState",
                     "id": "j"})
    await asyncio.sleep(1.0)
    start = await link.call("/workflow/start", {"workflow_json": json.dumps(PROGRAM), "workflow_id": "t02"})
    ended = await link.until(lambda f: f.get("topic") == "/workflow/status"
                             and f["msg"]["phase"] in ("finished", "error", "stopped"), RUN_S)
    stop = await link.call("/workflow/stop", {})
    await link.quiet(2.0)
    statuses = [{"phase": e["frame"]["msg"]["phase"], "workflow_id": e["frame"]["msg"]["workflow_id"],
                 "error": e["frame"]["msg"]["error"]} for e in link.publishes(topic="/workflow/status")]
    stamps = [(e["frame"]["msg"]["header"]["stamp"]["sec"], e["frame"]["msg"]["header"]["stamp"]["nanosec"])
              for e in link.publishes(topic="/sim/joint_states")]
    names = sorted({tuple(e["frame"]["msg"]["name"]) for e in link.publishes(topic="/sim/joint_states")})
    return {"start": start, "ended": ended is not None, "stop": stop, "statuses": statuses, "stamps": stamps,
            "joint_names": [list(n) for n in names]}


NOBODYS_TOKEN = "hf_" + "a" * 34


async def t03_hf_token(case: transcript.Case) -> dict:
    """``/register_hf_user``: a token set, set again, a malformed one, cleared, cleared again, then sealed for the key
    of ``/edubotics/hf_token_state`` as the page does it, and that same envelope once more. After each: the state."""
    sys.path.insert(0, str(REPO / "physical_ai_tools" / "physical_ai_server"))
    from physical_ai_server.data_processing import hf_token_crypto
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "/edubotics/hf_token_state", "type": "std_msgs/msg/String", "id": "t"})
    await link.quiet(2.5)
    states = [_payload(link.publishes(topic="/edubotics/hf_token_state")[-1])]
    sealed = hf_token_crypto.encrypt_for_tests(states[0]["pub"], states[0]["kid"], NOBODYS_TOKEN)
    answers = []
    for token in (NOBODYS_TOKEN, NOBODYS_TOKEN, "hf_short", "", "", sealed, sealed, ""):
        reply = await link.call("/register_hf_user", {"token": token})
        answers.append(None if reply is None else reply["frame"])
        await link.quiet(1.5)
        states.append(_payload(link.publishes(topic="/edubotics/hf_token_state")[-1]))
    for state in states:                                           # the key is new at every start
        state["key"] = [len(state.pop("kid")), len(state.pop("pub"))]
    return {"answers": answers, "states": states}


START_RECORD, FINISH = 1, 6
RECORDING_TASK = {
    "task_name": "t04", "task_type": "record", "user_id": "lena-schmidt", "task_instruction": ["Greife den Würfel."], "fps": 30,
    "warmup_time_s": 1, "episode_time_s": 5, "reset_time_s": 1, "num_episodes": 1, "push_to_hub": False, "private_mode": True,
    "use_optimized_save_mode": True}


async def t04_record_refusals(case: transcript.Case) -> dict:
    """``/task/command`` with no camera and no arm: a FINISH while nothing is recorded, a START and a FINISH before there is a
    dataset, and a START that is left to itself, with what the status says then."""
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "/task/status", "type": "physical_ai_interfaces/msg/TaskStatus", "id": "s"})
    answers, said = [], []
    for command, wait_s in ((FINISH, 1.0), (START_RECORD, 1.0), (FINISH, 3.0), (START_RECORD, 9.0), (FINISH, 1.0)):
        reply = await link.call("/task/command", {"command": command, "task_info": RECORDING_TASK})
        answers.append(None if reply is None else reply["frame"])
        before = len(link.publishes(topic="/task/status"))
        await link.quiet(wait_s)
        said.append([e["frame"]["msg"]["error"] for e in link.publishes(topic="/task/status")[before:]
                     if e["frame"]["msg"]["error"]])
    return {"answers": answers, "said": said}


DATEN_COMMANDS = (("state", {}), ("link", {"library": True, "datasets": ["lena-schmidt/omx_f_none"]}),
                  ("link", {"library": True, "datasets": ["../omx_f_none"]}),
                  ("delete_dataset", {"dataset": "lena-schmidt/omx_f_none", "meta_digest": "0"}), ("format_disk", {}))


async def t05_daten_commands(case: transcript.Case) -> dict:
    """``/daten/command``: its state, a link for a dataset that is not there and one with a path in its id, a delete
    of a dataset that is not there, an unknown action; and the latched ``/edubotics/daten_state``."""
    link = await case.link()
    answers = []
    for action, args in DATEN_COMMANDS:
        reply = await link.call("/daten/command", {"action": action, "args_json": json.dumps(args)})
        if reply is not None:                                      # a link token is no fixture's business
            values = reply["frame"]["values"]
            values["result_json"] = re.sub(r'(?<="library_token": ")[^"]+', "TOKEN", values["result_json"])
        answers.append(None if reply is None else reply["frame"])
    await link.send({"op": "subscribe", "topic": "/edubotics/daten_state", "type": "std_msgs/msg/String", "id": "d"})
    await link.quiet(3.5)
    return {"answers": answers, "states": [_payload(e) for e in link.publishes(topic="/edubotics/daten_state")]}


CALIBRATION_STEPS = ("mat_check", "handheld_skip_spot", "skip_arm_check", "arm_check", "nonsense")


async def t06_calibration_legacy(case: transcript.Case) -> dict:
    """The tower kit's calibration where no tower was ever stated: the status, a step of each kind, a cancel with nothing to
    cancel, and what ``/edubotics/calibration_state`` says before and after."""
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "/edubotics/calibration_state", "type": "std_msgs/msg/String", "id": "c"})
    await link.quiet(1.0)
    answers = [("status", await link.call("/calibration/status", {}))]
    for step in CALIBRATION_STEPS:
        answers.append((step, await link.call("/calibration/start", {"step": step})))
        await link.quiet(0.5)
    answers.append(("cancel", await link.call("/calibration/cancel", {})))
    await link.quiet(1.0)
    return {"answers": [[what, None if reply is None else reply["frame"]] for what, reply in answers],
            "states": [_payload(entry) for entry in link.publishes(topic="/edubotics/calibration_state")]}


JOG = {"mode": "joint", "index": 0, "delta": 0.0, "target_x": 0.0, "target_y": 0.0, "target_z": 0.0, "duration_s": 0.0}
BY_HAND = (("a leader's take", "/workshop/record", {"action": "start_leader"}),
           ("an unknown action", "/workshop/record", {"action": "nonsense"}),
           ("a pose nobody knows", "/workshop/capture_pose", {"name": "Position 1"}),
           ("a playback of nothing", "/workshop/replay", {"name": "", "points_json": "", "speed": 1.0}),
           ("a playback of a ruin", "/workshop/replay", {"name": "", "points_json": "{", "speed": 1.0}),
           ("the arm let go", "/workshop/hand_guide", {"enabled": True}),
           ("a jog out of range", "/workshop/jog", {**JOG, "delta": 99.0}),
           ("the way home", "/workshop/jog", {**JOG, "mode": "home"}))


async def t07_manual_refusals(case: transcript.Case) -> dict:
    """The manual modes without an arm: each is refused with its German reason, and nothing hangs."""
    link = await case.link()
    answers = [(what, await link.call(service, args)) for what, service, args in BY_HAND]
    return {"answers": [[what, None if reply is None else reply["frame"]] for what, reply in answers]}


CASES = {
    "t01_idle_connect": t01_idle_connect,
    "t02_sim_program": t02_sim_program,
    "t03_hf_token": t03_hf_token,
    "t04_record_refusals": t04_record_refusals,
    "t05_daten_commands": t05_daten_commands,
    "t06_calibration_legacy": t06_calibration_legacy,
    "t07_manual_refusals": t07_manual_refusals,
}
# A case whose properties differ from the reference names its INTENTIONAL.py entry here.
INTENTIONAL_CASES: dict = {}
# One property of a case that differs on purpose: (case, property, key) -> (the robot tier's value, its INTENTIONAL.py
# entry). It must still occur with that value (else the entry fails: remove it).
_NOBODY_LEADS = {"success": False, "message": "Zum Aufnehmen muss der Leader-Arm den Roboterarm führen, und er ist gerade "
                 "ausgeschaltet. Schalte ihn im Roboter Studio ein, dann kannst du aufnehmen."}
_NOTHING_RUNS = {"success": False, "message": "Gerade läuft keine Aufnahme."}
NO_LEADER_SENDS = ("Der Leader-Arm sendet keine Daten — bitte den Leader-Arm verbinden und den Roboter auf der Startseite "
                   "aktivieren.")
INTENTIONAL_PROPERTIES: dict = {
    ("t04_record_refusals", "answers", "START"): (_NOBODY_LEADS, "v1_start_needs_a_leader"),
    ("t04_record_refusals", "answers", "FINISH before a dataset"): (_NOTHING_RUNS, "v1_start_needs_a_leader"),
    ("t04_record_refusals", "answers", "START, left alone"): (_NOBODY_LEADS, "v1_start_needs_a_leader"),
    ("t04_record_refusals", "said", "START, left alone"): ([], "v1_start_needs_a_leader"),
    ("t07_manual_refusals", "answers", "a leader's take"): (
        {"result": True, "success": False, "sample_count": 0, "duration_s": 0.0, "points_json": "", "message": NO_LEADER_SENDS},
        "v1_may_have_a_leader"),
}


def _phases(statuses) -> list:
    phases = []
    for status in statuses:
        if not phases or phases[-1] != status["phase"]:
            phases.append(status["phase"])
    return phases


def properties(case: str, o: dict) -> dict:
    if case == "t01_idle_connect":
        gaps = [b - a for a, b in zip(o["beats"], o["beats"][1:])]
        idle = [t for t in o["ticks"] if t["phase"] == 0]
        return {
            "heartbeat_1hz": len(o["beats"]) >= IDLE_OBSERVE_S - 2 and all(0.7 <= g <= 1.3 for g in gaps),
            "idle_tick_identity": sorted({(t["robot_type"], t["robot_profile"]) for t in idle}),
            "idle_tick_capability_keys": sorted({tuple(t["capabilities"]) for t in idle}),
            "idle_tick_every_2_to_5s": all(1.5 <= b - a <= 5.5 for a, b in zip(
                [t["t"] for t in idle], [t["t"] for t in idle][1:])) and len(idle) >= 1,
            "latched_replayed_at_once": {topic: value is not None and value["after"] < 0.5
                                         for topic, value in o["latched"].items()},
            "latched_keys": {topic: None if value is None else value["keys"] for topic, value in o["latched"].items()},
            "task_status_not_replayed": o["late_task_status_within_0_5s"] == 0,
        }
    if case == "t02_sim_program":
        stamps = [sec * 10**9 + nanosec for sec, nanosec in o["stamps"]]
        return {
            "start": None if o["start"] is None else {"result": o["start"]["frame"]["result"],
                                                      "success": o["start"]["frame"]["values"]["success"],
                                                      "unreachable": o["start"]["frame"]["values"][
                                                          "unreachable_block_ids"]},
            "ended": o["ended"],
            "phases": _phases(o["statuses"]),
            "workflow_ids": sorted({s["workflow_id"] for s in o["statuses"]}),
            "sim_joint_states": len(stamps) > 0,
            "sim_stamps_increasing": all(b > a for a, b in zip(stamps, stamps[1:])),
            "joint_names": o["joint_names"],
            "stop": None if o["stop"] is None else {"result": o["stop"]["frame"]["result"],
                                                    "keys": sorted(o["stop"]["frame"]["values"])},
        }
    if case == "t03_hf_token":
        seqs = [state["seq"] for state in o["states"]]
        return {
            "answers": [None if frame is None else {"result": frame["result"], **frame["values"]}
                        for frame in o["answers"]],
            "states": [{k: v for k, v in state.items() if k != "seq"} for state in o["states"]],
            "state_every_second": all(b > a for a, b in zip(seqs, seqs[1:])),
            "says_no_token": NOBODYS_TOKEN not in json.dumps(o),
        }
    if case == "t04_record_refusals":
        steps = ("FINISH, nothing runs", "START", "FINISH before a dataset", "START, left alone", "FINISH after it")
        return {"answers": {step: None if frame is None else frame["values"] for step, frame in zip(steps, o["answers"])},
                "said": {step: sorted(set(errors)) for step, errors in zip(steps, o["said"])}}
    if case == "t05_daten_commands":
        answers = []
        for (action, _), frame in zip(DATEN_COMMANDS, o["answers"]):
            values = (frame or {}).get("values") or {}
            result = json.loads(values.get("result_json") or "{}")
            answers.append({"action": action, "result": (frame or {}).get("result"), "success": values.get("success"),
                            "code": values.get("code"), "message": values.get("message"), "keys": sorted(result),
                            "missing": result.get("missing"), "ttl_s": result.get("ttl_s")})
        seqs = [state.get("seq") for state in o["states"]]
        return {
            "answers": answers,
            "states": sorted({json.dumps({k: v for k, v in state.items() if k != "seq"}, sort_keys=True)
                              for state in o["states"]}),
            "state_every_second": len(seqs) >= 3 and all(b > a for a, b in zip(seqs, seqs[1:])),
        }
    if case == "t06_calibration_legacy":
        told = []
        for state in o["states"]:                                  # the state is told again whenever anything of it moved
            (state["mat_check"] or {}).pop("stamp", None)
            if state not in told[-1:]:
                told.append(state)
        return {"answers": {what: None if frame is None else {"result": frame["result"], **frame["values"]}
                            for what, frame in o["answers"]},
                "states": told}
    if case == "t07_manual_refusals":
        return {"answers": {what: None if frame is None else {"result": frame["result"], **frame["values"]}
                            for what, frame in o["answers"]}}
    raise KeyError(case)


async def observe(target) -> tuple[dict, dict]:
    import aiohttp
    import traceback
    observations, failures = {}, {}
    for name, function in CASES.items():
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, target)
            try:
                observations[name] = await function(case)
            except Exception:   # noqa: BLE001 - every case runs; the caller judges the failures
                failures[name] = traceback.format_exc()
            finally:
                await case.close()
    return observations, failures


def record(out: Path, require_clean: bool = True) -> None:
    own = FIXTURES.relative_to(REPO).as_posix() + "/"
    dirty = [path for path in transcript.dirty_outside_fixtures() if not path.startswith(own)] if require_clean else []
    if dirty:
        raise SystemExit("commit first: the tree differs outside the fixtures in " + ", ".join(dirty))
    with ReferenceNode() as reference:
        asyncio.run(node_up(reference.target, START_S))
        observations, failures = asyncio.run(observe(reference.target))
        head = {"image": {"ref": reference.image, "id": reference.meta["Id"],
                          "repo_digests": reference.meta.get("RepoDigests", [])},
                "recorded_by": "native/tests/characterisation/transcripts.py --record",
                "ros_packages": reference.packages(), "recorded_on": transcript.recorded_on()}
    if failures:
        raise SystemExit("cases failed, nothing written:\n" + "\n".join(failures.values()))
    out.mkdir(parents=True, exist_ok=True)
    for name, observation in observations.items():
        (out / f"{name}.json").write_text(json.dumps({"case": name, **head, "observation": observation}, indent=1)
                                          + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--record", action="store_true", required=True)
    parser.add_argument("--out", type=Path, help="write here instead of the fixtures (no clean-tree check)")
    args = parser.parse_args()
    record(args.out or FIXTURES, require_clean=args.out is None)


if __name__ == "__main__":
    main()
