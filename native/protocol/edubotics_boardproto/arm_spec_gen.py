# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/arm_spec.py;
# change the arm spec and run render.py (render.py --check fails on any drift).
"""The arm spec for the app (generated from native/protocol/arm_spec.py; stdlib only).

The V1 follower and the interim leader: ids, names, limits, signs, the EEPROM windows, the
models, the provisioned safety EEPROM, the guard constants and the boot-fingerprint slots.
"""

ARM_PROFILE = "v1_studio"
SERVO_IDS = (1, 2, 3, 4, 5, 6)
JOINT_NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint")
JOINT_LIMITS_RAD = ((-1.5708, 1.5708), (0.0, 3.1416), (0.0, 3.1416), (-1.9198, 1.9198), (-1.5708, 1.5708), (0.0, 1.5708))
HOME_JOINTS_RAD = (0.0, 0.64, 0.64, 0.0, 0.0)
GRIPPER_OPEN_RAD = 0.9
JOINT_SIGNS = (1, 1, 1, 1, 1, 1)
TICKS_PER_REV = 4096
CENTER_TICK = 2048
RAD_PER_TICK = 0.0015339807878856412
LOOP_HZ = 100
WRITE_ACCELERATION = 50
GOAL_SPEED_CAP_STEPS = 2840
SEED_SPEED_STEPS = 200
BOOT_POSITION_TOLERANCE_TICKS = 400
EDGE_REFUSE_MARGIN_TICKS = 40
TORQUE_ABORT_ERROR_TICKS = 2048
GOAL_EDGE_MARGIN_TICKS = 128
GOAL_EDGE_MARGIN_MAX_TICKS = 130
POST_ENERGISE_READ_ATTEMPTS = 2
READ_FAIL_STOP_S = 1.0
BOOT_TORQUE_ON_ATTEMPTS = 3
BOOT_TORQUE_ON_RETRY_S = 1.0
PHYSICAL_TORQUE_REFUSALS = ("edge", "wrongway")
STS3215_MODEL_NUMBER = 777
STS3250_MODEL_NUMBER = 2825
STS_ACCEPTED_MODELS = (777, 2825)
ARM_MAX_TORQUE = 800
GRIPPER_MAX_TORQUE = 150
PROTECTION_CURRENT = 310
OVERLOAD_TORQUE = 80
RETURN_DELAY = 0
RESPONSE_STATUS_LEVEL = 1
ANGULAR_RESOLUTION_SINGLE_TURN = 1
LEADER_SERVO_IDS = (11, 12, 13, 14, 15, 16)
LEADER_ACCEPTED_MODELS = (777, 2825)
LEADER_JOINT_LIMITS_RAD = ((-1.5708, 1.5708), (0.0, 3.1416), (0.0, 3.1416), (-1.9198, 1.9198), (-1.5708, 1.5708), (0.0, 1.5708))
LEADER_MAX_TORQUE = 0
STS_REGISTERS = {"FIRMWARE_MAJOR": (0, 2), "MODEL_NUMBER": (3, 2), "ID": (5, 1), "BAUD_RATE": (6, 1), "RETURN_DELAY": (7, 1), "RESPONSE_STATUS_LEVEL": (8, 1), "MIN_POSITION_LIMIT": (9, 2), "MAX_POSITION_LIMIT": (11, 2), "MAX_TORQUE_LIMIT": (16, 2), "PHASE": (18, 1), "PROTECTION_CURRENT": (28, 2), "ANGULAR_RESOLUTION": (30, 1), "HOMING_OFFSET": (31, 2), "OPERATING_MODE": (33, 1), "OVERLOAD_TORQUE": (36, 1), "TORQUE_ENABLE": (40, 1), "ACCELERATION": (41, 1), "GOAL_POSITION": (42, 2), "GOAL_TIME": (44, 2), "GOAL_SPEED": (46, 2), "TORQUE_LIMIT": (48, 2), "LOCK": (55, 1), "PRESENT_POSITION": (56, 2), "PRESENT_SPEED": (58, 2), "PRESENT_LOAD": (60, 2), "PRESENT_VOLTAGE": (62, 1), "PRESENT_TEMPERATURE": (63, 1), "STATUS": (65, 1), "PRESENT_CURRENT": (69, 2)}
SIGN_BIT_POSITION = 15
SIGN_BIT_HOMING_OFFSET = 11
SIGN_BIT_LOAD = 10
SAFE_TORQUE_ENABLE_VALUES = (0, 1)
STATUS_BITS = ((1, "voltage"), (2, "angle_sensor"), (4, "overheat"), (8, "overcurrent"), (32, "overload"))
FP_WINDOW_TOLERANCE_TICKS = 1
PHASE_MULTITURN_BIT = 4
RETURN_DELAY_CHECKED = False
PHASE_EXPECTED = {}
FINGERPRINT_SLOTS = (("ping", 0, 0), ("model", 3, 2), ("mode", 33, 1), ("phase", 18, 1), ("min_limit", 9, 2), ("max_limit", 11, 2), ("present", 56, 2), ("firmware", 0, 2), ("angular_resolution", 30, 1), ("max_torque", 16, 2), ("protection_current", 28, 2), ("overload_torque", 36, 1), ("return_delay", 7, 1), ("response_level", 8, 1))
PASSTHROUGH_WRITE_REGISTERS = (7, 8, 9, 10, 11, 12, 16, 17, 18, 28, 29, 30, 31, 32, 33, 36, 40, 55)
PASSTHROUGH_REG40_VALUES = (0,)
WINDOWS = ((1024, 3072), (2048, 4095), (2048, 4095), (796, 3300), (1024, 3072), (2048, 3072))
LEADER_WINDOWS = ((1024, 3072), (2048, 4095), (2048, 4095), (796, 3300), (1024, 3072), (2048, 3072))
MAX_TORQUE_EXPECTED = (800, 800, 800, 800, 800, 150)
