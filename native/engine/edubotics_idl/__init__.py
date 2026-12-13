# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ROS interface classes built from the ``.msg`` / ``.srv`` text at import (spec C, C4-03).

``parser`` reads the definitions, ``build`` makes rclpy-shaped classes and the process-wide ``REGISTRY`` the
shim packages of ``native/engine/compat_ros`` export, ``convert`` turns JSON into messages and back with
rosbridge's rules and error texts. Nothing generated is checked in.
"""
