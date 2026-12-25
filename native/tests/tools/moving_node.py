# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The node's own ways to move the arm, on the bridge's rig (spec C, C4-09): its hand control, its playback, its torque switch
and its programs. Every method and the manager are the node's, borrowed as they are; only what surrounds them is a stand-in: no
camera, no calibration, no tower. A rename in the node breaks the import here."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_rig  # noqa: E402
from physical_ai_server import robot_profiles  # noqa: E402
from physical_ai_server.physical_ai_server import PhysicalAIServer  # noqa: E402
from physical_ai_server.workflow import workflow_manager  # noqa: E402
from physical_ai_interfaces.srv import StartWorkflow, StopWorkflow, WorkshopHandGuide, WorkshopJog, WorkshopReplay  # noqa: E402
from rclpy.callback_groups import ReentrantCallbackGroup  # noqa: E402
from sensor_msgs.msg import JointState  # noqa: E402

BORROWED = (
    "_active_workflow_manager", "_assert_no_other_active", "_build_ik_solver", "_build_profile_ik", "_build_replay_lead_floor_check",
    "_compute_jog_target", "_follower_joints_stale", "_follower_rail_is_ros2_control", "_hold_follower_at_measured_pose",
    "_last_torque_reason", "_launch_workflow", "_manual_home_joints_off", "_on_workflow_finished", "_plan_manual_home_legs",
    "_profile_n", "_publish_manual_notice", "_recompute_on_manual_locked", "_retorque_follower_or_keep_locked", "_run_manual_home_glide",
    "_run_replay", "_set_follower_torque", "_trajectory_publisher", "_wait_for_command_rail_subscriber",
    "_cancel_manual_record_cap_timer", "workflow_start_callback", "workflow_stop_callback", "workshop_hand_guide_callback",
    "workshop_jog_callback", "workshop_replay_callback")
SWEEP_RAD_S = 0.3


class Communicator(bridge_rig.Communicator):
    """What the arm says, as the node's own keeps it."""

    joints, heard = None, 0.0

    def on_joints(self, said) -> None:
        self.joints = [said.position[said.name.index(name)] for name in bridge_rig.NAMES]
        self.heard = time.monotonic()

    def get_latest_follower_joints(self):
        return self.joints

    def get_follower_joints_age_s(self):
        return None if self.joints is None else time.monotonic() - self.heard


class MovingServer(bridge_rig.Server):
    def __init__(self, context) -> None:
        super().__init__(context)
        self.communicator = Communicator()
        self._arm_profile = robot_profiles.resolve("v1_studio")
        self.total_joint_order = list(bridge_rig.NAMES)
        self._mode_lock, self._manual_lock, self._dxl_torque_lock = threading.Lock(), threading.Lock(), threading.Lock()
        self._manual_stop_event = threading.Event()
        self._manual_transient_ops = self._manual_exit_gen = self._manual_torque_fail_count = 0
        self._manual_persistent = self._manual_record_active = self._manual_record_cap_reached = False
        self._manual_record_timer = self._manual_record_cap_timer = self._manual_replay_thread = self._follower_torque_on = None
        self._manual_last_activity_mono = 0.0
        self.on_workflow = self.on_manual = self.on_recording = self.on_calibration = self.is_training = self.on_leader_teach = False
        self.workflow_manager = self.sim_workflow_manager = None
        self.statuses: list = []                 # of the programs, as a page hears them
        self._get_or_create_workflow_manager()
        group = ReentrantCallbackGroup()
        self.create_subscription(JointState, "/joint_states", self.communicator.on_joints, 10, callback_group=group)
        for kind, name, answers in ((WorkshopJog, "/workshop/jog", self.workshop_jog_callback),
                                    (WorkshopReplay, "/workshop/replay", self.workshop_replay_callback),
                                    (WorkshopHandGuide, "/workshop/hand_guide", self.workshop_hand_guide_callback),
                                    (StartWorkflow, "/workflow/start", self.workflow_start_callback),
                                    (StopWorkflow, "/workflow/stop", self.workflow_stop_callback)):
            self.create_service(kind, name, answers, callback_group=group)

    def _get_or_create_workflow_manager(self):
        if self.workflow_manager is None:
            self.workflow_manager = self._manager(self._trajectory_publisher, simulated=False)
        return self.workflow_manager

    def _get_or_create_sim_workflow_manager(self):
        if self.sim_workflow_manager is None:
            self.sim_workflow_manager = self._manager(lambda points: None, simulated=True)
        return self.sim_workflow_manager

    def _manager(self, publisher, simulated: bool):
        return workflow_manager.WorkflowManager(
            publisher=publisher, ik_factory=self._build_ik_solver, emit_status=self._emit_workflow_status,
            on_finished=self._on_workflow_finished, get_follower_joints=self.communicator.get_latest_follower_joints,
            arm_profile=self._arm_profile, simulated=simulated)

    def _emit_workflow_status(self, payload: dict) -> None:
        self.statuses.append((time.monotonic(), payload))

    # what a rig without a camera, a leader or a calibration answers
    _sim_arm = _sim_world = None
    _manual_leader_blocks = staticmethod(lambda: (False, ""))
    _fixture_guard = staticmethod(lambda simulated=False: None)
    _load_workflow_calibration = staticmethod(dict)
    _reset_sim_scene = staticmethod(lambda: None)
    _publish_sim_objects = staticmethod(lambda force=False: None)
    _warn_sim_objects_beyond_tag_capacity = staticmethod(lambda objects: None)


for _name in BORROWED:
    setattr(MovingServer, _name, PhysicalAIServer.__dict__[_name])


def sweep(seconds: float, begins: float = 0.0, rad_s: float = SWEEP_RAD_S) -> dict:
    """A recording of the base swinging to and fro in front of the arm at one speed: a piece that is missing is a way that is."""
    base, way, points = begins, 1 if begins <= 0 else -1, []
    for frame in range(round(25 * seconds) + 1):
        points.append([base, *bridge_rig.HOME[1:], frame / 25])
        if abs(base + way * rad_s / 25) > 0.9:
            way = -way
        base += way * rad_s / 25
    return {"fps": 25, "points": points}


class Student:
    """What a page can ask for: ``Student(rig).plays()``."""

    def __init__(self, rig) -> None:
        self.rig, self.node = rig, rig.server

    def plays(self, seconds: float = 20.0):
        begins = self.node.communicator.get_latest_follower_joints()[0]
        return self.rig.call(WorkshopReplay, "/workshop/replay", name="", speed=1.0, points_json=json.dumps(sweep(seconds, begins)))

    def jogs(self, delta: float = 0.6, seconds: float = 3.0):
        """Waits for its end, as the page does."""
        return self.rig.call(WorkshopJog, "/workshop/jog", mode="joint", index=0, delta=delta, duration_s=seconds)

    def goes_home(self):
        return self.rig.call(WorkshopJog, "/workshop/jog", mode="home")

    def guides(self, on: bool):
        return self.rig.call(WorkshopHandGuide, "/workshop/hand_guide", enabled=on)

    def starts(self, *blocks, simulated: bool = False, seconds: float = 20.0, name: str = "p"):
        """A program of ``("replay",)``, ``("wait", seconds)`` and ``("home",)``, one after the other."""
        program = None
        for number, (kind, *given) in reversed(list(enumerate(blocks))):
            block = {"id": f"{name}{number}", "type": {"replay": "edubotics_replay_trajectory", "wait": "edubotics_wait_seconds",
                                                       "home": "edubotics_home"}[kind]}
            if kind == "replay":
                block["fields"] = {"NAME": "sweep", "SPEED": 1}
            elif kind == "wait":
                block["fields"] = {"SECONDS": given[0]}
            if program is not None:
                block["next"] = {"block": program}
            program = block
        whole = {"blocks": {"languageVersion": 0, "blocks": [program]},
                 "trajectories": {"sweep": sweep(seconds, self.node.communicator.get_latest_follower_joints()[0])}}
        if simulated:
            whole["sim"] = {"enabled": True, "objects": []}
        return self.rig.call(StartWorkflow, "/workflow/start", workflow_json=json.dumps(whole), workflow_id=name)

    def stops(self):
        return self.rig.call(StopWorkflow, "/workflow/stop", workflow_id="")

    def ends(self, name: str = "p") -> list:
        """How that program ended: ``[(phase, sentence)]``."""
        return [(said["phase"], said.get("error", "")) for _, said in list(self.node.statuses)
                if said.get("workflow_id") == name and said.get("phase") in ("finished", "stopped", "error")]
