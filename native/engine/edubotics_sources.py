# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The table of repo paths of the arm-container and old-GUI files the native packages import (spec C, C4-02).

Spec C keeps that logic where it is: a native package imports these files from the paths below until C7-06
moves them with ``git mv``, and then only this table changes. C4-02 lists the arm-container files whose ROS
names the wire inventory (``native/tests/test_wire_inventory.py``) derives, the names React uses that the arm
and camera side serve; C4-04's surface scan reads the same table, and C4-04, C4-05 and C4-10 extend it. C4-03
adds the interface definitions the engine builds its message classes from (``INTERFACES``). The V1 driver node
is spec B's reference file: it comes from ``native/protocol/reference_paths.py``, the one module that may name
it. Every path is repo-relative with forward slashes; ``abspath`` resolves it against this checkout.
"""

from __future__ import annotations

import importlib.util
import os

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def _reference_paths():
    """Spec B's one module naming today's reference files, loaded by path (it is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "reference_paths", os.path.join(REPO_ROOT, "native", "protocol", "reference_paths.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_REFERENCE = _reference_paths()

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

# The directory holding the interface package's msg/ and srv/ definitions (edubotics_idl builds from it).
INTERFACES = "physical_ai_tools/physical_ai_interfaces"


def abspath(rel: str) -> str:
    """The absolute path of a repo-relative path of this table."""
    return os.path.join(REPO_ROOT, *rel.split("/"))
