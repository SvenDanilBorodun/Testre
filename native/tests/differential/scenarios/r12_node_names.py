# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r12_node_names (Appendix 1 R12): ``rclpy.create_node(name, use_global_arguments=False)`` keeps its name.

The three node names of the robot tier, created the way the package creates its extra nodes. Compared: each
``get_name()``.
"""

NAMES = ("physical_ai_server", "physical_ai_server_sensors", "physical_ai_server_studio")


def run(side):
    import rclpy
    from rclpy.node import Node

    rclpy.init()
    main = Node(NAMES[0])
    extra = [rclpy.create_node(name, use_global_arguments=False) for name in NAMES[1:]]
    names = [node.get_name() for node in (main, *extra)]
    namespaces = [node.get_namespace() for node in (main, *extra)]
    for node in (main, *extra):
        node.destroy_node()
    rclpy.try_shutdown()
    return {"names": names, "namespaces": namespaces}
