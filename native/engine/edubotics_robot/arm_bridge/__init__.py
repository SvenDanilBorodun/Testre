# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm bridge: between today's node, which knows topics and services, and spec B's arm link, which moves the board (spec
C, C4-09). It takes the place of the arm container, and to the node nothing changed.

``connect`` is the boot's step before the node file is imported: the arm link waits for its first word, and that import takes
seconds. One word and one only: the arm link looks at the ports before it reads its pipe, so its answer may come later than
``CONNECT_S``, and then it comes all the same; a second try would be refused as a second client. What counts from then on is
what the link says by itself.

The node ``edubotics_arm_bridge`` is made inside the ``rclpy.init()`` of ``main()``, before the server node is, so the rail has
its reader before anybody writes to it (R9d), and it spins with the server node on that node's eight workers. Its callback
groups: ``hb`` the heartbeat alone; ``rail`` the rows of a cloud run one after the other (any other movement is taken in
its sender's thread); ``svc`` the services; ``tick`` 20 times a second the board's mode and the arm's power, once a second what is
latched. How long each may hold a worker is ``thread_budget``'s.

Nothing here is a safety stop. The board stops the arm, the floor and the tower are today's driver's, and the bridge asks
before it sends."""

from __future__ import annotations


ROW_WITHIN_S = 1.0               # the station takes a line in milliseconds; one that hangs is not waited for longer


def connect(number: int, control, asked_for: bool):
    """The bridge over the inherited end ``number``; its node follows with ``rclpy.init()``. Once ``bootstrap.install()`` ran.
    ``asked_for``: a student's click brought this tier up, so its arm comes under power by itself (``torque.Power``)."""
    from edubotics_robot.arm_bridge.bridge import ArmBridge
    from edubotics_robot.arm_bridge.link_adapter import LinkAdapter
    from edubotics_runtime import cospin
    from physical_ai_server import may_move

    bridge = ArmBridge(LinkAdapter.from_handle(number), control, asked_for)
    control.on("leader", bridge.teleop.asked_by(control, lambda: bridge.rows.tell_now(ROW_WITHIN_S)))
    may_move.answered_by(lambda: bridge.rail.refusal_de)
    cospin.at_init(bridge.create_node)
    bridge.connect()
    return bridge
