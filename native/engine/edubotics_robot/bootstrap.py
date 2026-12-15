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
leaves it running; it takes the station's internal secret, the first line of the tier's stdin
(``read_internal_secret``, Appendix 4 B2).
"""

from __future__ import annotations

import os
import re
import sys

import edubotics_sources
from edubotics_robot import sidecar

COMPAT_ROS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "compat_ros")
NODE_NAME = "physical_ai_server"

REQUIRED_ENVIRONMENT = {
    "EDUBOTICS_ROBOT_TYPE": "without it the node resolves the OMX default profile",
    "EDUBOTICS_CALIB_DIR": "without it the calibration is read from the container path /root/.cache/edubotics",
    "HF_HOME": "the Hugging Face cache of this account (without it the cache is the user profile's)",
    "HF_HUB_DISABLE_TELEMETRY": "must be 1, set before any import (huggingface_hub reads it once, at its import)",
}
REQUIRED_VALUES = {"HF_HUB_DISABLE_TELEMETRY": "1"}
# The station's internal secret: 256 bits, one line of the URL-safe alphabet - the sidecar's own rule
# (``daten/http_server.py::INTERNAL_SECRET_RE``; a test holds the two equal).
INTERNAL_SECRET_RE = re.compile(r"[A-Za-z0-9_-]{43,128}")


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


def read_internal_secret(stream):
    """The station's internal secret: the first line of the tier's stdin (``spawn_child`` writes it, ended by a
    newline, and closes the pipe), or ``None`` when there is none or it breaks ``INTERNAL_SECRET_RE`` - a malformed
    line is never handed on, so nothing can echo it."""
    line = stream.readline() if stream is not None else ""
    secret = line.removesuffix("\n")
    return secret if INTERNAL_SECRET_RE.fullmatch(secret) else None


def boot(control, files=None) -> None:
    """The one bootstrap order (module docstring); returns when the node's ``main()`` returned and the Daten
    sidecar is stopped."""
    install()
    sys.argv = [sys.argv[0], *ros_arguments(parameter_files() if files is None else files)]
    control.attach(NODE_NAME)
    daten = sidecar.SidecarSupervisor(control, read_internal_secret(sys.stdin))
    try:
        daten.start()
        from physical_ai_server import physical_ai_server as node_file
        node_file.main()
    finally:
        daten.stop()
