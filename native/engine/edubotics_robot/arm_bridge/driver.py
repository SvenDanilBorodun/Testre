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

It also puts its own folder first on the path; ``install()`` puts the shim there again.

``look`` is today's guard before the first torque-on of a start: ``probe_bus``, which today runs milliseconds before it at
every „Umgebung starten“. The board probes its servos itself, but when IT starts, and a hand has had the limp arm since."""

from __future__ import annotations

import os

from edubotics_proc.board_finding import Finding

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


class _ArmAsItStands:
    """A servo bus for ``probe_bus``: six servos as they were provisioned, which is the board's own finding, each joint where
    the reading says."""

    def __init__(self, ticks: dict) -> None:
        self._ticks = ticks

    def ping(self, _servo) -> bool:
        return True

    def read_u16(self, servo, register) -> int:
        bus = node.fb
        if register == bus.REG_PRESENT_POSITION:
            tick = self._ticks[servo]
            return tick if tick >= 0 else 0x8000 | -tick
        joint = node.SERVO_IDS.index(servo)
        low, high = bus.position_limit_window(*node.JOINT_LIMITS_RAD[joint], node.JOINT_SIGNS[joint])
        return {bus.REG_MODEL_NUMBER: min(bus.STS_ACCEPTED_MODELS), bus.REG_MIN_POSITION_LIMIT: low,
                bus.REG_MAX_POSITION_LIMIT: high}[register]

    def read(self, _servo, register, _count):
        bus = node.fb
        return 0, {bus.REG_OPERATING_MODE: b"\0", bus.REG_PHASE: b"\0", bus.REG_FIRMWARE_MAJOR: b"\0\0",
                   bus.REG_ANGULAR_RESOLUTION: bytes([bus.ANGULAR_RESOLUTION_SINGLE_TURN])}[register]


def look(position) -> Finding:
    """Whether a limp arm in this pose may come under power, by today's driver: no joint further outside its window than
    ``BOOT_POSITION_TOLERANCE_TICKS`` (the servo would turn it back through up to half a circle) and none on the edge of the
    position map (it would start the wrong way)."""
    ticks = {servo: node.CENTER_TICK + round(angle * sign / node.RAD_PER_TICK)
             for servo, angle, sign in zip(node.SERVO_IDS, position, node.JOINT_SIGNS)}
    may, refused_de = node.FeetechArmNode.probe_bus(_ArmAsItStands(ticks))
    if may:
        return Finding()
    on_the_edge = any(refused_de == node.edge_refusal_message(offenders, self_healing=True)
                      for servo, tick in ticks.items() if (offenders := node.edge_parked_joints({servo: tick})))
    return Finding("edge_at_boot" if on_the_edge else "band", refused_de)
