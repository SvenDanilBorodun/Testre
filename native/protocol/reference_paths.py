# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The ONE place that names today's reference files spec B's tests, generators, spikes and bench tools read.

Spec C's C7-06 moves the V1 driver (spec B §8.8); then only this module changes. Every path is
repo-relative with forward slashes; ``abspath`` resolves it against this checkout. Two groups:
``PATHS``, the driver files the arm spec and the vectors derive from (render.py reads them, so a scratch
tree that re-renders copies exactly these), and ``PRODUCT_PATHS``, the server package, Daten, GUI and
code-runner files the Windows spikes, the rail fixture, bench X7 and the collision stop's lockstep test read,
never write (``DIRECTORIES`` names its directories).
``test_native_reference_paths.py`` fails when a listed path is missing, when any other module under
``native/`` or any ``robotis_ai_setup/tests/test_native_*.py`` spells a driver file name, or a product
file name or a path into the server package or the GUI app in its code, and when the school-PC spike kit
(``native/spikes/windows/schoolpc/make_kit.sh``) lacks this module or a path a spike reads.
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


# Today's product, read by the Windows spikes (spike_common.reference) and the rail fixture
# (native/tests/tools/make_rail_fixture.py).
SERVER_PACKAGE_PARENT = "physical_ai_tools/physical_ai_server"         # the spikes' PYTHONPATH
SERVER_PACKAGE = SERVER_PACKAGE_PARENT + "/physical_ai_server"
SERVER_NODE = SERVER_PACKAGE + "/physical_ai_server.py"
DATA_CONVERTER = SERVER_PACKAGE + "/data_processing/data_converter.py"
V1_SERVER_CONFIG = SERVER_PACKAGE_PARENT + "/config/v1_studio_config.yaml"
DATASET_PATHS = SERVER_PACKAGE + "/data_processing/dataset_paths.py"
HUB_SYNC = SERVER_PACKAGE + "/data_processing/hub_sync.py"
CLOUD_CLIENT = SERVER_PACKAGE + "/inference/cloud_client.py"
CLOUD_PROTOCOL = SERVER_PACKAGE + "/inference/cloud_protocol.py"
DATEN_SMOKE = ".github/scripts/daten_smoke.py"
RECORD_FSM_SMOKE = ".github/scripts/record_fsm_smoke.py"
# The old GUI's modules: the capture process runs its camera modules as a package (``edubotics_capture.today``, C4-10).
GUI_APP = "robotis_ai_setup/gui/app"
WIN_CAMERA = GUI_APP + "/win_camera.py"
# The camera tower's guard, whose margin function bench X7 evaluates (B02; its sha256 goes into X7's record).
FIXTURE_GUARD = SERVER_PACKAGE + "/workflow/fixture_guard.py"
# Today's OMX teleop e-stop, whose gate, debounce, settle window and relax re-captures the board's collision stop
# equals (B16; its lockstep test reads them).
COLLISION_DETECTOR = SERVER_PACKAGE + "/safety/collision_detector.py"
COLLISION_MONITOR = SERVER_PACKAGE + "/safety/collision_monitor.py"
# The runner of the students' Python and Java: the native sandbox's broker runs on its files (C6-03); its Java tree (S-J).
CODE_RUNNER = "robotis_ai_setup/docker/code_runner/runner"
CODE_RUNNER_JAVA = CODE_RUNNER + "/java"
# The WSL product's installer script, whose id the native app looks for (C7-05).
WSL_INSTALLER = "robotis_ai_setup/installer/robotis_ai_setup.iss"

PRODUCT_PATHS = {
    "SERVER_PACKAGE_PARENT": SERVER_PACKAGE_PARENT,
    "SERVER_PACKAGE": SERVER_PACKAGE,
    "SERVER_NODE": SERVER_NODE,
    "DATA_CONVERTER": DATA_CONVERTER,
    "V1_SERVER_CONFIG": V1_SERVER_CONFIG,
    "DATASET_PATHS": DATASET_PATHS,
    "HUB_SYNC": HUB_SYNC,
    "CLOUD_CLIENT": CLOUD_CLIENT,
    "CLOUD_PROTOCOL": CLOUD_PROTOCOL,
    "DATEN_SMOKE": DATEN_SMOKE,
    "RECORD_FSM_SMOKE": RECORD_FSM_SMOKE,
    "GUI_APP": GUI_APP,
    "WIN_CAMERA": WIN_CAMERA,
    "FIXTURE_GUARD": FIXTURE_GUARD,
    "COLLISION_DETECTOR": COLLISION_DETECTOR,
    "COLLISION_MONITOR": COLLISION_MONITOR,
    "CODE_RUNNER": CODE_RUNNER,
    "CODE_RUNNER_JAVA": CODE_RUNNER_JAVA,
    "WSL_INSTALLER": WSL_INSTALLER,
}
DIRECTORIES = frozenset({"SERVER_PACKAGE_PARENT", "SERVER_PACKAGE", "GUI_APP", "CODE_RUNNER", "CODE_RUNNER_JAVA"})


def abspath(rel: str) -> str:
    """The absolute path of a repo-relative reference path."""
    return os.path.join(REPO_ROOT, *rel.split("/"))
