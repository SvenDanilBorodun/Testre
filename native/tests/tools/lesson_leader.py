# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A leader arm for the V1, until there is one: C5-01 lets a V1 record, C5-02 lets somebody lead it (spec C, C4-12b).

Loaded in the robot tier's own process, before its boot. Two things, and both are what those packages will make so: the profile's
switches (C5-01's list), and somebody's hand, who publishes on the topic ``config/v1_studio_config.yaml`` names for a leader, as
often as today's leader does. The arm follows over the bridge's rail, and the recorder records what it always records. Nothing of the
recorder, the node, the station or the page is replaced: with C5-02 this file goes, and the lesson has to pass without it."""

from __future__ import annotations

import json
import math
import socket
import threading
import time

EVERY_S = 0.02
SWING_RAD, SWING_S = 0.3, 6.0            # joint 1, there and back; the others stay at HOME


def takes_the_lead(port: int, hub: str) -> None:
    """``port``: the lesson's ``kit_camera.Truth``, which says when somebody leads. ``hub``: the Hugging Face Hub of this lesson; the station
    hands no such name on, or a school's variable would get the students' tokens."""
    import os

    os.environ["HF_ENDPOINT"], os.environ["HF_HUB_DISABLE_XET"] = hub, "1"
    from edubotics_robot import bootstrap
    from edubotics_runtime import cospin

    installs = bootstrap.install

    def install(*given, **more) -> None:
        installs(*given, **more)
        _as_c5_01_has_it()
    bootstrap.install = install
    cospin.at_init(lambda: _leads(port))


def _as_c5_01_has_it() -> None:
    import dataclasses

    from physical_ai_server import robot_profiles

    v1 = robot_profiles.ROBOT_PROFILES["v1_studio"]
    robot_profiles.ROBOT_PROFILES["v1_studio"] = dataclasses.replace(
        v1, follower_only=False, capabilities=dataclasses.replace(v1.capabilities, recordable=True, editable=True, trainable=True, has_leader=True))


def _leads(port: int) -> None:
    from rclpy.node import Node
    from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

    from physical_ai_server import robot_profiles

    v1 = robot_profiles.ROBOT_PROFILES["v1_studio"]
    publisher = Node("lesson_leader").create_publisher(JointTrajectory, "/leader/joint_trajectory", 10)
    asks = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    asks.settimeout(5.0)
    asks.connect(("127.0.0.1", port))

    def leads() -> None:
        began = None
        while True:
            asks.send(b"0")
            if not json.loads(asks.recv(1000))["leads"]:
                began = None
                time.sleep(0.05)
                continue
            began = began or time.monotonic()
            pose = [*v1.home_joints_rad, v1.gripper_closed_rad]
            pose[0] += SWING_RAD * (1.0 - math.cos(2.0 * math.pi * (time.monotonic() - began) / SWING_S)) / 2.0
            publisher.publish(JointTrajectory(joint_names=list(v1.joint_names), points=[JointTrajectoryPoint(positions=pose)]))
            time.sleep(EVERY_S)
    threading.Thread(target=leads, daemon=True, name="lesson-leader").start()
