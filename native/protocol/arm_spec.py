# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm spec of the native kit: the V1 follower and the interim leader, as data.

``render.py`` turns this module into ``native/firmware/core/generated/bp_arm_spec.h`` (the
firmware's integer constants) and ``edubotics_boardproto/arm_spec_gen.py`` (the app's copy;
this module itself is not shipped). Nothing reads it at run time.

Every value that today's V1 driver, its bus module or the provisioning tool also states is
held equal to them by ``test_native_arm_spec_lockstep.py`` (the files are named in
``reference_paths.py``); a value here moves only together with them. The deliberate
differences are listed there: ``LOOP_HZ`` (100 Hz on the board, 50 Hz in the driver) and
the env knobs of the driver, which are compiled constants here (spec B D-B9, D-B10: no
per-rig override and no wire switch disables a guard).

Stdlib only; plain literals wherever the value is a literal in the reference.
"""

from __future__ import annotations

import math

ARM_PROFILE = "v1_studio"

# ── the follower: ids, names, limits (the driver's literals) ────────────────
SERVO_IDS = (1, 2, 3, 4, 5, 6)
JOINT_NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint")
# URDF limits; the claw (RL_joint) is 0 = closed … 1.5708 = the full band. The EEPROM
# windows below are derived from them and are the provisioning fingerprint.
JOINT_LIMITS_RAD = (
    (-1.5708, 1.5708), (0.0, 3.1416), (0.0, 3.1416),
    (-1.9198, 1.9198), (-1.5708, 1.5708),
    (0.0, 1.5708),
)
HOME_JOINTS_RAD = (0.0, 0.64, 0.64, 0.0, 0.0)
GRIPPER_OPEN_RAD = 0.90
# The design's direction signs (all +1 until rig gate VR3 says otherwise). No per-rig
# override exists in the native stack (D-B9): another convention is a new arm spec plus
# re-provisioning. Equal to the driver's _DEFAULT_SIGNS.
JOINT_SIGNS = (1, 1, 1, 1, 1, 1)

TICKS_PER_REV = 4096
CENTER_TICK = 2048
RAD_PER_TICK = 2.0 * math.pi / TICKS_PER_REV

# The board's loop rate. The ONE deliberate difference from the driver (50 Hz there: a
# usbipd/WSL artefact; D-B5).
LOOP_HZ = 100

# ── the goal write (the driver's literals) ──────────────────────────────────
WRITE_ACCELERATION = 50
GOAL_SPEED_CAP_STEPS = 2840
SEED_SPEED_STEPS = 200

# ── guard constants: the driver's defaults, compiled in (D-B10) ─────────────
BOOT_POSITION_TOLERANCE_TICKS = 400       # _DEFAULT_BOOT_POSITION_TOLERANCE_TICKS
EDGE_REFUSE_MARGIN_TICKS = 40             # _DEFAULT_EDGE_REFUSE_MARGIN_TICKS
TORQUE_ABORT_ERROR_TICKS = 2048           # _DEFAULT_TORQUE_ABORT_ERROR_TICKS (TICKS_PER_REV // 2)
GOAL_EDGE_MARGIN_TICKS = 128              # _DEFAULT_GOAL_EDGE_MARGIN_TICKS
GOAL_EDGE_MARGIN_MAX_TICKS = 130          # _GOAL_EDGE_MARGIN_MAX_TICKS
POST_ENERGISE_READ_ATTEMPTS = 2
READ_FAIL_STOP_S = 1.0
BOOT_TORQUE_ON_ATTEMPTS = 3
BOOT_TORQUE_ON_RETRY_S = 1.0
PHYSICAL_TORQUE_REFUSALS = ("edge", "wrongway")

# ── servo models ────────────────────────────────────────────────────────────
# The V1 mixes models by design (STS3215 on ids 1/4/5/6, STS3250 on the shoulder and
# elbow 2/3); every identity check accepts the SET, never a per-id model.
STS3215_MODEL_NUMBER = 777
STS3250_MODEL_NUMBER = 2825
STS_ACCEPTED_MODELS = (STS3215_MODEL_NUMBER, STS3250_MODEL_NUMBER)

# ── the safety EEPROM a provisioned follower carries (the tool's literals) ──
ARM_MAX_TORQUE = 800            # ids 1–5
GRIPPER_MAX_TORQUE = 150        # the claw, the last id
PROTECTION_CURRENT = 310
OVERLOAD_TORQUE = 80
RETURN_DELAY = 0
# The tool normalises register 8 to 1 before its first awaited write (a 0 makes every
# awaited WRITE time out); a provisioned servo therefore reads 1.
RESPONSE_STATUS_LEVEL = 1
ANGULAR_RESOLUTION_SINGLE_TURN = 1

# ── the interim leader (owner Q-B2 = (a): structurally limp) ────────────────
LEADER_SERVO_IDS = (11, 12, 13, 14, 15, 16)
LEADER_ACCEPTED_MODELS = STS_ACCEPTED_MODELS          # interim (appendix protocol §6.5)
LEADER_JOINT_LIMITS_RAD = JOINT_LIMITS_RAD            # interim: the follower's windows
LEADER_MAX_TORQUE = 0                                 # a compile-time literal, never an option (D-B20)

# ── the servo register map the firmware reads or writes (STS, little-endian) ─
# name: (address, size in bytes); the addresses are held equal to the bus module's REG_*.
STS_REGISTERS = {
    "FIRMWARE_MAJOR": (0, 2),            # major at 0, minor at 1
    "MODEL_NUMBER": (3, 2),
    "ID": (5, 1),
    "BAUD_RATE": (6, 1),
    "RETURN_DELAY": (7, 1),
    "RESPONSE_STATUS_LEVEL": (8, 1),
    "MIN_POSITION_LIMIT": (9, 2),
    "MAX_POSITION_LIMIT": (11, 2),
    "MAX_TORQUE_LIMIT": (16, 2),
    "PHASE": (18, 1),
    "PROTECTION_CURRENT": (28, 2),
    "ANGULAR_RESOLUTION": (30, 1),
    "HOMING_OFFSET": (31, 2),
    "OPERATING_MODE": (33, 1),
    "OVERLOAD_TORQUE": (36, 1),
    "TORQUE_ENABLE": (40, 1),
    "ACCELERATION": (41, 1),
    "GOAL_POSITION": (42, 2),
    "GOAL_TIME": (44, 2),
    "GOAL_SPEED": (46, 2),
    "TORQUE_LIMIT": (48, 2),
    "LOCK": (55, 1),
    "PRESENT_POSITION": (56, 2),
    "PRESENT_SPEED": (58, 2),
    "PRESENT_LOAD": (60, 2),
    "PRESENT_VOLTAGE": (62, 1),
    "PRESENT_TEMPERATURE": (63, 1),
    "STATUS": (65, 1),
    "PRESENT_CURRENT": (69, 2),
}

# Sign-magnitude sign bits (not two's complement).
SIGN_BIT_POSITION = 15          # positions, speeds
SIGN_BIT_HOMING_OFFSET = 11
SIGN_BIT_LOAD = 10

# ── register 40 (Torque_Enable) is a command, not a boolean ─────────────────
# An allowlist of the two values the stack has semantics for, in EVERY build variant
# (owner R5 dropped the bench damping value). 128 re-datums the joint where it stands.
SAFE_TORQUE_ENABLE_VALUES = (0, 1)

# ── the status byte of every reply (the bus module's ERROR_BITS_DE order) ───
# 0x10 is deliberately unnamed (the vendor tables disagree); every bit outside these
# masks is reported by value.
STATUS_BITS = (
    (0x01, "voltage"),
    (0x02, "angle_sensor"),
    (0x04, "overheat"),
    (0x08, "overcurrent"),
    (0x20, "overload"),
)

# ── the boot fingerprint (appendix protocol §6.1 G1/G2, §6.2) ───────────────
# A window read back within ±1 tick of the designed one is accepted (the driver's rule).
FP_WINDOW_TOLERANCE_TICKS = 1
PHASE_MULTITURN_BIT = 4
# Register 7 is checked only once B9 has read it on both models (the vendor table calls
# it reserved; FX-C9). Until then the check, its read included, is compiled out.
RETURN_DELAY_CHECKED = False
# The whole Phase byte per model, once B9 recorded the provisioned value (FX-C9). Empty =
# only the bit-4 rule (G2) runs.
PHASE_EXPECTED = {}

# The registers of one servo the fingerprint judges, in the driver's read order (ping,
# model, then mode, phase, the two limits, present, firmware, resolution inside one try),
# followed by the extended set of §6.2. (slot name, register address, size); size 0 = the
# ping. A boot snapshot carries one value per slot, -1 for "no reply".
FINGERPRINT_SLOTS = (
    ("ping", 0, 0),
    ("model", 3, 2),
    ("mode", 33, 1),
    ("phase", 18, 1),
    ("min_limit", 9, 2),
    ("max_limit", 11, 2),
    ("present", 56, 2),
    ("firmware", 0, 2),
    ("angular_resolution", 30, 1),
    ("max_torque", 16, 2),
    ("protection_current", 28, 2),
    ("overload_torque", 36, 1),
    ("return_delay", 7, 1),
    ("response_level", 8, 1),
)

# ── the provisioning passthrough (appendix protocol §3.5, FX-C17) ───────────
# Exactly the register bytes tools/feetech_provision.provision writes; register 40 only
# with the value 0. B10's passthrough enforces it.
PASSTHROUGH_WRITE_REGISTERS = (7, 8, 9, 10, 11, 12, 16, 17, 18, 28, 29, 30, 31, 32, 33, 36, 40, 55)
PASSTHROUGH_REG40_VALUES = (0,)


# ── derived values ──────────────────────────────────────────────────────────
def position_limit_window(lo_rad, hi_rad, sign):
    """Designed limit pair → the EEPROM ``Min/Max_Position_Limit`` window around the designed
    zero, sign-aware and clamped to [0, 4095]: the bus module's formula, held equal to it on
    every limit/sign pair by the lockstep test."""
    a = CENTER_TICK + int(round(lo_rad * sign / RAD_PER_TICK))
    b = CENTER_TICK + int(round(hi_rad * sign / RAD_PER_TICK))
    lo, hi = (a, b) if a <= b else (b, a)
    return max(0, lo), min(TICKS_PER_REV - 1, hi)


def max_torque_expected(index):
    """``Max_Torque_Limit`` of the follower servo at joint ``index``: the claw (the last id)
    carries the pinch floor, every other joint the arm value (the tool's rule)."""
    return GRIPPER_MAX_TORQUE if index == len(SERVO_IDS) - 1 else ARM_MAX_TORQUE


WINDOWS = tuple(position_limit_window(*JOINT_LIMITS_RAD[i], JOINT_SIGNS[i]) for i in range(len(SERVO_IDS)))
LEADER_WINDOWS = tuple(position_limit_window(*LEADER_JOINT_LIMITS_RAD[i], JOINT_SIGNS[i])
                       for i in range(len(LEADER_SERVO_IDS)))
MAX_TORQUE_EXPECTED = tuple(max_torque_expected(i) for i in range(len(SERVO_IDS)))
