# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The ONE place that names today's reference files spec B's tests, generators and bench tools read.

Spec C's C7-06 moves the V1 driver (spec B §8.8); then only this module changes. Every path is
repo-relative with forward slashes; ``abspath`` resolves it against this checkout.
``test_native_reference_paths.py`` fails when a listed file is missing, and when any other module
under ``native/`` or any ``robotis_ai_setup/tests/test_native_*.py`` spells one of these file names.
"""

from __future__ import annotations

import os

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

DRIVER_NODE = "robotis_ai_setup/docker/open_manipulator/feetech_arm_node.py"
DRIVER_BUS = "robotis_ai_setup/docker/open_manipulator/feetech_bus.py"
DRIVER_GEOMETRY = "robotis_ai_setup/docker/open_manipulator/feetech_geometry.py"
PROVISION_TOOL = "tools/feetech_provision.py"
CAPTURE_TIMELINE = "physical_ai_tools/physical_ai_server/physical_ai_server/communication/capture_timeline.py"

PATHS = {
    "DRIVER_NODE": DRIVER_NODE,
    "DRIVER_BUS": DRIVER_BUS,
    "DRIVER_GEOMETRY": DRIVER_GEOMETRY,
    "PROVISION_TOOL": PROVISION_TOOL,
    "CAPTURE_TIMELINE": CAPTURE_TIMELINE,
}


def abspath(rel: str) -> str:
    """The absolute path of a repo-relative reference path."""
    return os.path.join(REPO_ROOT, *rel.split("/"))
