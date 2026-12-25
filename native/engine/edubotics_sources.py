# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The table of repo paths of the arm-container and old-GUI files the native packages import (spec C, C4-02).

Spec C keeps that logic where it is: a native package imports these files from the paths below until C7-06
moves them with ``git mv``, and then only this table changes. C4-02 lists the arm-container files whose ROS
names the wire inventory (``native/tests/test_wire_inventory.py``) derives, the names React uses that the arm
and camera side serve; C4-04's surface scan reads the same table, and C4-04, C4-05 and C4-10 extend it. C4-03
adds the interface definitions the engine builds its message classes from (``INTERFACES``). C4-05 adds the server
package the robot tier runs (``ROBOT_TIER_PATHS``, the directories ``edubotics_robot.bootstrap.install()`` puts on
``sys.path``) and the launch's parameter files (``SERVER_CONFIG``). The V1 driver node and the server package are
named by spec B's ``native/protocol/reference_paths.py``, the one module that may name today's files. Every path
is repo-relative with forward slashes; ``abspath`` resolves it against this checkout.
"""

from __future__ import annotations

import importlib.util
import os
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def abspath(rel: str) -> str:
    """The absolute path of a repo-relative path of this table."""
    return os.path.join(REPO_ROOT, *rel.split("/"))


def load(rel: str):
    """The module in one file that needs nothing but the standard library, loaded by its path: spec B's
    ``reference_paths`` (no package), and the five files the station reads, whose folders it never puts on its path."""
    name = "edubotics_sources." + rel.rpartition("/")[2].removesuffix(".py")
    spec = importlib.util.spec_from_file_location(name, abspath(rel))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module               # a dataclass looks up the module it is made in
    spec.loader.exec_module(module)
    return module


_REFERENCE = load("native/protocol/reference_paths.py")

ARM_CONTAINER = "robotis_ai_setup/docker/open_manipulator"
ACTIVATION_AGENT = ARM_CONTAINER + "/activation_agent.py"
CAMERA_INGEST = ARM_CONTAINER + "/camera_ingest_node.py"
SCENE_SPLIT = ARM_CONTAINER + "/scene_split.py"
DRIVER_NODE = _REFERENCE.DRIVER_NODE

# The arm-container files: the activation agent, the V1 driver node, the camera ingest node and the scene
# camera's split it imports.
ARM_CONTAINER_FILES = {
    "ACTIVATION_AGENT": ACTIVATION_AGENT,
    "DRIVER_NODE": DRIVER_NODE,
    "CAMERA_INGEST": CAMERA_INGEST,
    "SCENE_SPLIT": SCENE_SPLIT,
}

GUI_APP = _REFERENCE.GUI_APP

# The directory holding the interface package's msg/ and srv/ definitions (edubotics_idl builds from it).
INTERFACES = "physical_ai_tools/physical_ai_interfaces"

# Roboter Studio's text programs: the runner's tree (the container's until C7-06) and the pipes it is spoken to over. The
# sandbox's broker loads single files of both; the student process gets a copy of the tree (stage_sandbox.py).
CODE_RUNNER = _REFERENCE.CODE_RUNNER
CODE_TRANSPORT = _REFERENCE.SERVER_PACKAGE + "/workflow/code_transport.py"

# The server package's parent: ``import physical_ai_server`` resolves there. Its config/*.yaml, sorted, are the
# parameter files the launch hands the node (``physical_ai_server.launch.py``).
SERVER_PACKAGE_PARENT = _REFERENCE.SERVER_PACKAGE_PARENT
SERVER_CONFIG = SERVER_PACKAGE_PARENT + "/config"

# The directories the robot tier imports from, in import order: the server package, and the arm container's modules, whose
# camera ingest it runs (C4-10) and whose decisions the arm bridge calls as a library (C4-09; ``edubotics_robot.arm_bridge.driver``
# says how).
ROBOT_TIER_PATHS = (SERVER_PACKAGE_PARENT, ARM_CONTAINER)

# What the station reads of the server package and the arm container, one file of the standard library each: how a token is
# taken out of a line, how long the node waits for the end of a recording, what the robot type is called and which cameras
# it has, where a limp arm falls, and which camera tower a calibration was made for.
TOKEN_STORE = _REFERENCE.SERVER_PACKAGE + "/data_processing/hf_token_store.py"
RECORDING_SHUTDOWN = _REFERENCE.SERVER_PACKAGE + "/data_processing/recording_shutdown.py"
ROBOT_PROFILES = _REFERENCE.SERVER_PACKAGE + "/robot_profiles.py"
DRIVER_GEOMETRY = _REFERENCE.DRIVER_GEOMETRY
SCENE_FIXTURE = _REFERENCE.SERVER_PACKAGE + "/workflow/scene_fixture.py"
