# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The teleoperation's switch, until the page has one (C5-02): loaded in the robot tier's own process, before its boot.

``/test/teleop`` (``std_srvs/SetBool``) asks spec B's client, through the bridge the tier made, for a PREPARE and an ``on``, or
for an ``off``. Nothing else of the tier is another one: who leads, what is recorded and when it was true are the product's. With
C5-02 this file goes, and its users press the page's own switch."""

from __future__ import annotations

SERVICE = "/test/teleop"


def serve() -> None:
    from edubotics_robot import arm_bridge
    from edubotics_runtime import cospin

    connects = arm_bridge.connect

    def connect(*given):
        bridge = connects(*given)
        cospin.at_init(lambda: _serve(bridge))
        return bridge
    arm_bridge.connect = connect


def _serve(bridge) -> None:
    from rclpy.callback_groups import ReentrantCallbackGroup
    from std_srvs.srv import SetBool

    from edubotics_runtime import cospin
    from edubotics_runtime.node import Node

    client = bridge._link._client
    node = Node("a_teleoperation_s_switch")
    cospin.register(node, with_node="physical_ai_server")

    def switch(request, response):
        code = turn(client, request.data)
        response.success, response.message = code == "ok", code
        return response
    node.create_service(SetBool, SERVICE, switch, callback_group=ReentrantCallbackGroup())


def turn(client, on: bool) -> str:
    """The arm link's own word for how it went."""
    if not on:
        return client.teleop_off().code
    code = client.teleop_prepare().code
    return client.teleop_on().code if code == "ok" else code
