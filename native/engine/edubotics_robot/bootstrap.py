# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's import path, its environment and its one boot order (spec C, C4-05; Appendix 1 A1 rule 1).

``install()`` is the ONE function that puts ``native/engine/compat_ros`` (the ROS import names: ``rclpy`` and the
message packages) on ``sys.path`` - no ``.pth``, no PYTHONPATH, no other module (``test_compat_isolated.py``) -
together with the source table's ``ROBOT_TIER_PATHS`` (``edubotics_sources.py``), first and in that order; the
Daten sidecar, a child of the tier that imports no ROS name, takes only those (``install(with_shim=False)``).

``REQUIRED_ENVIRONMENT`` is what the parent must hand the tier: today's node falls back to a default that is wrong
on the native app for each of these (the parent computes them, C4-08a's ``robot_env.py``). The tier sets none of
them itself (F-20: a variable set after an import may come too late for a module that read it at its import).

``boot(control)`` is the one bootstrap order (revision 7): ``install()`` → the arm-link ``connect()`` (C4-09, before
the node's imports: the arm link waits 120 s for its first hello) → the Daten sidecar (C4-05c) →
``admit_arm_check()`` (C4-11) → the node file's import → its UNCHANGED ``main()``. ``test_bootstrap_order.py``
holds that order, and each later package adds its step at its place. ``main()`` calls ``rclpy.init(args=None)``,
which reads ``sys.argv``: the launch's parameter files go there first (``ros_arguments``). The sidecar starts before
the node file is imported and is stopped in the ``finally`` around everything after it, so no way out of ``boot``
leaves it running; it takes the station's internal secret (Appendix 4 B2), which ``boot`` requires: ``__main__`` read
it from the tier's stdin before the boot, the one read (``internal_http.read_secret``), and refused to start without
it. The camera ingest (C4-10) is made when the node is up, right before ``ready`` names its port (``control``), with the
station's ``preamble``; without one (a tier somebody started by hand) there is no ingest. ``boot`` also makes the Daten
link-token secret (32 random bytes, E2E-14): the node's ``DatenService`` mints the media links with it and the sidecar verifies them, and in the container the two share it through ``/run``, which
the native app does not have. It lives in memory only: ``link_tokens.use_process_secret`` before the node file is
imported, and the sidecar's second stdin line; never argv, the environment or a file.
"""

from __future__ import annotations

import functools
import os
import secrets
import sys

import edubotics_sources
from edubotics_robot import arm_bridge, kit_state, sidecar

COMPAT_ROS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "compat_ros")
NODE_NAME = "physical_ai_server"

REQUIRED_ENVIRONMENT = {
    "EDUBOTICS_ROBOT_TYPE": "without it the node resolves the OMX default profile",
    "EDUBOTICS_CALIB_DIR": "without it the calibration is read from the container path /root/.cache/edubotics",
    "EDUBOTICS_DATA_ROOT": "without it the datasets lie in the user profile's cache, not under the user root",
    "EDUBOTICS_WRIST_CAMERA": "1 or 0: without it the node leaves out the camera on the wrist, whether this kit has one or not",
    "HF_HOME": "the Hugging Face cache of this account (without it the cache is the user profile's)",
    "HF_HUB_DISABLE_TELEMETRY": "must be 1, set before any import (huggingface_hub reads it once, at its import)",
    "HF_HUB_DISABLE_IMPLICIT_TOKEN": "must be 1: the student's Hugging Face token then lives in memory, not in a file",
}
REQUIRED_VALUES = {"HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1"}


def missing_environment(environ) -> list[str]:
    """The names of ``REQUIRED_ENVIRONMENT`` that ``environ`` lacks, holds blank or holds with another value than
    ``REQUIRED_VALUES`` names, compared exactly: huggingface_hub 1.23.0 keeps its telemetry on for ``" 1"``
    (``constants._is_true`` upper-cases the value and strips nothing)."""
    missing = []
    for name in REQUIRED_ENVIRONMENT:
        value = environ.get(name, "")
        if not value.strip() or (name in REQUIRED_VALUES and value != REQUIRED_VALUES[name]):
            missing.append(name)
    return missing


def install(with_shim: bool = True) -> None:
    """Put the shim packages and the robot tier's source directories first on ``sys.path`` (idempotent). Refuses
    when a ROS name the shim serves was already imported from elsewhere: the process would run on two rclpys.
    ``with_shim=False`` (the Daten sidecar) puts the source directories there and not the shim."""
    shim = os.path.realpath(COMPAT_ROS) + os.sep
    for name in sorted(os.listdir(COMPAT_ROS)):
        module = sys.modules.get(name) if name.isidentifier() else None
        origin = getattr(module, "__file__", None) or ""
        if module is not None and not os.path.realpath(origin).startswith(shim):
            raise RuntimeError(f"{name} was imported from {origin or 'elsewhere'} before the robot tier's "
                               "bootstrap: the shim cannot serve it")
    wanted = ([COMPAT_ROS] if with_shim else []) + [edubotics_sources.abspath(rel)
                                                    for rel in edubotics_sources.ROBOT_TIER_PATHS]
    sys.path[:] = wanted + [path for path in sys.path if path not in wanted]


def parameter_files() -> list[str]:
    """The launch's parameter files: every ``config/*.yaml`` of the server package, sorted."""
    config = edubotics_sources.abspath(edubotics_sources.SERVER_CONFIG)
    return sorted(os.path.join(config, name) for name in os.listdir(config) if name.endswith(".yaml"))


def ros_arguments(files) -> list[str]:
    """``--ros-args --params-file <file> …``, as the launch passes ``parameters=`` to the node."""
    arguments = ["--ros-args"]
    for path in files:
        arguments += ["--params-file", path]
    return arguments


def _take_pictures(control, preamble) -> None:
    """The camera ingest, for whoever knows ``preamble``."""
    if preamble is not None:
        from edubotics_robot.capture_ingest import NativeCameraIngest

        control.ready_fields["ingest_port"] = NativeCameraIngest(preamble).port


def boot(control, files=None, *, internal_secret, arm_link=None, asked_for=False, preamble=None) -> None:
    """The one bootstrap order (module docstring), the Daten sidecar with ``internal_secret`` and the arm bridge over
    ``arm_link``, the inherited end of its pipe (``asked_for``: a student's click brought this tier up); returns when the
    node's ``main()`` returned and the sidecar is stopped."""
    install()
    sys.argv = [sys.argv[0], *ros_arguments(parameter_files() if files is None else files)]
    control.attach(NODE_NAME, functools.partial(_take_pictures, control, preamble))
    arm = None                               # a tier without one is a developer's: no arm, and no arm's topics
    if arm_link is not None:
        arm = arm_bridge.connect(arm_link, control, asked_for)
    from physical_ai_server.daten import link_tokens       # stdlib only; the shim is on the path, imported by nothing
    link_secret = secrets.token_bytes(link_tokens.SECRET_BYTES)
    link_tokens.use_process_secret(link_secret)
    daten = sidecar.SidecarSupervisor(control, internal_secret, link_secret=link_secret)
    try:
        daten.start()
        kit_state.admit_arm_check(control, arm)
        from physical_ai_server import physical_ai_server as node_file
        node_file.main()
    finally:
        daten.stop()
