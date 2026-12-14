# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The thin layer beneath rclpy's own scheduler (spec C, C4-04; Appendix 1; main file §15 IDEA-C1).

The executors, the callback groups, the futures and the waitable base are rclpy 7.1.4's own files, vendored
byte for byte into ``native/engine/compat_ros/rclpy/``. This package is what they run on, in place of rcl, rmw
and rclpy's C extension: the context and its shutdown (``context``, ``shutdown``), the destroyable handles
(``handle``), rcl's timer rules (``timer``), guard conditions (``guard_condition``), the ``_rclpy``-shaped wait
set that blocks untimed (``wait_set``) woken by the context's deadline threads, which pace with ``time.sleep``
alone (``deadline``), the in-process bus with rmw's queue and latching rules (``bus``) that hands every
subscriber a typed copy (``wire``), the node and its entities (``node``, ``entities``), QoS, clocks,
parameters, name resolution and the logger. ``compat_ros/rclpy`` serves it under rclpy's import names.

Runtime-only, never on the shim surface (Appendix 1 A1 rule 4): ``cospin.register``,
``Context.find_node`` and ``cospin.busy_workers``.
"""
