# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/arm_spec.py;
# change the arm spec and run render.py (render.py --check fails on any drift).
"""The arm spec for the app (generated from native/protocol/arm_spec.py; stdlib only).

The V1 follower and its leader: ids, names, limits, signs, the EEPROM windows, the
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
LEADER_ACCEPTED_MODELS = (777,)
LEADER_JOINT_LIMITS_RAD = ((-1.5708, 1.5708), (0.0, 3.1416), (0.0, 3.1416), (-1.9198, 1.9198), (-1.5708, 1.5708), (0.0, 1.5708))
LEADER_MAX_TORQUE = 0
LEADER_VOLTAGE_RANGE_DV = (50, 84)
STS_REGISTERS = {"FIRMWARE_MAJOR": (0, 2), "MODEL_NUMBER": (3, 2), "ID": (5, 1), "BAUD_RATE": (6, 1), "RETURN_DELAY": (7, 1), "RESPONSE_STATUS_LEVEL": (8, 1), "MIN_POSITION_LIMIT": (9, 2), "MAX_POSITION_LIMIT": (11, 2), "MAX_TORQUE_LIMIT": (16, 2), "PHASE": (18, 1), "PROTECTION_CURRENT": (28, 2), "ANGULAR_RESOLUTION": (30, 1), "HOMING_OFFSET": (31, 2), "OPERATING_MODE": (33, 1), "OVERLOAD_TORQUE": (36, 1), "TORQUE_ENABLE": (40, 1), "ACCELERATION": (41, 1), "GOAL_POSITION": (42, 2), "GOAL_TIME": (44, 2), "GOAL_SPEED": (46, 2), "TORQUE_LIMIT": (48, 2), "LOCK": (55, 1), "PRESENT_POSITION": (56, 2), "PRESENT_SPEED": (58, 2), "PRESENT_LOAD": (60, 2), "PRESENT_VOLTAGE": (62, 1), "PRESENT_TEMPERATURE": (63, 1), "STATUS": (65, 1), "PRESENT_CURRENT": (69, 2)}
SIGN_BIT_POSITION = 15
SIGN_BIT_HOMING_OFFSET = 11
SIGN_BIT_LOAD = 10
CURRENT_UNREAD = -32768
SAFE_TORQUE_ENABLE_VALUES = (0, 1)
STATUS_BITS = ((1, "voltage"), (2, "angle_sensor"), (4, "overheat"), (8, "overcurrent"), (32, "overload"))
FP_WINDOW_TOLERANCE_TICKS = 1
PHASE_MULTITURN_BIT = 4
RETURN_DELAY_CHECKED = False
PHASE_EXPECTED = {}
FINGERPRINT_SLOTS = (("ping", 0, 0), ("model", 3, 2), ("mode", 33, 1), ("phase", 18, 1), ("min_limit", 9, 2), ("max_limit", 11, 2), ("present", 56, 2), ("firmware", 0, 2), ("angular_resolution", 30, 1), ("max_torque", 16, 2), ("protection_current", 28, 2), ("overload_torque", 36, 1), ("return_delay", 7, 1), ("response_level", 8, 1))
PASSTHROUGH_WRITE_REGISTERS = (7, 8, 9, 10, 11, 12, 16, 17, 18, 28, 29, 30, 31, 32, 33, 36, 40, 55)
PASSTHROUGH_REG40_VALUES = (0,)
ACCELERATION_MOVING = 50
ACCELERATION_TELEOP = 50
ACCELERATION_SETPOINT = 50
A_STOP_TICKS_S2 = 5000
T_STOP_CAP_US = 2000000
EXECUTOR_QUEUE_POINTS = 512
T_LINK_US = 1000000
T_STREAM_US = 1000000
LINK_TIMEOUT_MS_RANGE = (200, 1000)
TELEOP_TIMEOUT_MS_RANGE = (200, 1000)
T_IDLE_TORQUE_OFF_US = 300000000
T_IDLE_RETRY_US = 1000000
SILENT_GOAL_TICKS = 100
STOP_KEY_DEBOUNCE_CYCLES = 3
PROBE_RETRY_US = 1000000
SETPOINT_REFUSED_EVENT_US = 1000000
STATUS_BITS_EVENT_US = 5000000
HEALTH_WARN_TEMP_C = 60
HEALTH_WARN_CURRENT_RAW = 231
HEALTH_WARN_CURRENT_US = 10000000
HEALTH_WARN_VOLTAGE_DV = 108
HEALTH_WARN_EVENT_US = 5000000
GENERATOR_GRACE_US = 10000
H_TELE_US = 30000
SPAN_MIN_US = 5000
SPAN_MAX_US = 100000
SETPOINT_V_TICKS_S = (1698, 2260, 1673, 1105, 1028, 2840)
TRACKER_VQ = (4347, 5786, 4283, 2829, 2632, 7270)
TRACKER_AQ = (216, 608, 339, 404, 475, 384)
TRACKER_JQ = (88, 203, 113, 179, 263, 154)
TRACKER_STOP_AQ = 650
TRACKER_STOP_JQ = 512
TRACKER_NV = 2
TRACKER_NLIN = 8
TRACKER_Q = 256
TRACKER_SCALE_PCT_RANGE = (20, 100)
WINDOWS = ((1024, 3072), (2048, 4095), (2048, 4095), (796, 3300), (1024, 3072), (2048, 3072))
LEADER_WINDOWS = ((1024, 3072), (2048, 4095), (2048, 4095), (796, 3300), (1024, 3072), (2048, 3072))
MAX_TORQUE_EXPECTED = (800, 800, 800, 800, 800, 150)
SETPOINT_WINDOWS = ((1024, 3072), (2048, 3967), (2048, 3967), (796, 3300), (1024, 3072), (2048, 3072))

# The hash of every constant above (owner decision D6): the board sends its own in ARM_SPEC after
# every HELLO_ACK of an arm-link session; the arm link refuses a board whose value differs.
ARM_SPEC_HASH = bytes.fromhex("a69d9f79e320653c")


def arm_spec_matches(arm_spec_hash) -> bool:
    """True when a board's ``ARM_SPEC.arm_spec_hash`` is this build's arm spec (8 bytes, equal)."""
    return isinstance(arm_spec_hash, (bytes, bytearray)) and bytes(arm_spec_hash) == ARM_SPEC_HASH
