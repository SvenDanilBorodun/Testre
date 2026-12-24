# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Today's V1 driver and activation agent as libraries: ``node``, ``geometry`` and ``agent`` (spec C, C4-09; Appendix 2
T6, T13, T14). The one place that imports them, once ``bootstrap.install()`` ran.

The driver reads its rig's knobs from the environment while it is imported. The board has those numbers built in (its arm
spec, whose hash the arm link holds it to), and a variable of a school's account must not shift the floor's or the tower's
verdict away from them. So the driver sees an environment without ``SETTINGS``, all of them, also the one a rig may carry
for the server's own floor. ``os.environ`` itself is not changed: a child started meanwhile gets what the parent handed over.
What the driver reads when it is asked, the scene camera's profile, is the station's to say.

It also puts its own folder first on the path; ``install()`` puts the shim there again."""

from __future__ import annotations

import os

SETTINGS = ("EDUBOTICS_FEETECH_JOINT_SIGNS", "EDUBOTICS_FEETECH_BOOT_POS_TOL_TICKS", "EDUBOTICS_FEETECH_EDGE_MARGIN_TICKS",
            "EDUBOTICS_FEETECH_TORQUE_ABORT_TICKS", "EDUBOTICS_FEETECH_GOAL_EDGE_MARGIN_TICKS", "EDUBOTICS_HOME_FLOOR_TOL_M")


def _import_the_driver():
    environment = os.environ
    os.environ = {name: value for name, value in environment.items() if name not in SETTINGS}
    try:
        import feetech_arm_node
    finally:
        os.environ = environment
    from edubotics_robot import bootstrap

    bootstrap.install()
    return feetech_arm_node


node = _import_the_driver()
geometry = node.fg

import activation_agent as agent  # noqa: E402,F401  (it reads no variable when it is imported)
