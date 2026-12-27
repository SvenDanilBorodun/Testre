# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py;
# change the schema and run render.py (render.py --check fails on any drift).
"""Every board and arm-link code (generated from bp_schema.py; appendix protocol §4.1).

Probe sub-codes (``fp_code``, ``probe_code``) are their own field space: their constants
carry the ``PROBE_`` prefix (``PROBE_OK`` is 200 and never an ACK result; ``RESULT_OK`` is 0).
"""

from __future__ import annotations

from typing import NamedTuple, Optional


class Code(NamedTuple):
    value: int
    name: str
    kind: str
    displayed: bool
    sentence_key: Optional[str]


RESULT_OK = 0

KINDS = {"refusal": [1, 49], "armlink": [50, 99], "event": [100, 199], "probe": [200, 219]}

CODES = (
    Code(1, "torque_off", "refusal", True, "torque_off"),
    Code(2, "bus_fault", "refusal", True, "bus_fault"),
    Code(3, "bad_mode", "refusal", True, "bad_mode"),
    Code(4, "out_of_window", "refusal", True, "out_of_window"),
    Code(5, "time_order", "refusal", True, "time_order"),
    Code(6, "queue_full", "refusal", True, "queue_full"),
    Code(7, "collision_latched", "refusal", True, "collision_latched"),
    Code(8, "latched", "refusal", True, "latched"),
    Code(9, "edge", "refusal", True, "edge"),
    Code(10, "read", "refusal", True, "read"),
    Code(11, "wrongway", "refusal", True, "wrongway"),
    Code(12, "read_after_energise", "refusal", True, "read_after_energise"),
    Code(13, "provision_fault", "refusal", True, "provision_fault"),
    Code(14, "not_probed", "refusal", True, "not_probed"),
    Code(15, "not_limp", "refusal", True, "not_limp"),
    Code(16, "not_unlocked", "refusal", True, "not_unlocked"),
    Code(17, "bad_signature", "refusal", True, "bad_signature"),
    Code(18, "downgrade", "refusal", True, "downgrade"),
    Code(19, "busy", "refusal", True, "busy"),
    Code(20, "session", "refusal", True, "session"),
    Code(21, "config_loosen", "refusal", True, "config_loosen"),
    Code(22, "bad_length", "refusal", True, "bad_length"),
    Code(23, "unknown_type", "refusal", True, "unknown_type"),
    Code(24, "dfu_state", "refusal", True, "dfu_state"),
    Code(25, "dfu_sha_mismatch", "refusal", True, "dfu_sha_mismatch"),
    Code(26, "dfu_signature", "refusal", True, "dfu_signature"),
    Code(27, "dfu_offset", "refusal", True, "dfu_offset"),
    Code(28, "passthrough_forbidden", "refusal", True, "passthrough_forbidden"),
    Code(29, "not_in_variant", "refusal", True, "not_in_variant"),
    Code(30, "executing", "refusal", True, "executing"),
    Code(31, "app_too_old", "refusal", True, "app_too_old"),
    Code(32, "firmware_too_old", "refusal", True, "firmware_too_old"),
    Code(33, "torque_off_failed", "refusal", True, "torque_off_failed"),
    Code(34, "link_stale", "refusal", True, "link_stale"),
    Code(35, "stop_key_held", "refusal", True, "stop_key_held"),
    Code(36, "dfu_rejected", "refusal", True, "dfu_rejected"),
    Code(37, "wrong_variant", "refusal", True, "wrong_variant"),
    Code(38, "update_only_session", "refusal", True, "update_only_session"),
    Code(39, "challenge_expired", "refusal", True, "challenge_expired"),
    Code(40, "dfu_unconfirmed", "refusal", True, "dfu_unconfirmed"),
    Code(41, "dfu_image", "refusal", True, "dfu_image"),
    Code(42, "dfu_flash", "refusal", True, "dfu_flash"),
    Code(43, "stopped_since", "refusal", True, "stopped_since"),
    Code(50, "non_finite", "armlink", True, "non_finite"),
    Code(51, "teleop_not_synced", "armlink", True, "teleop_not_synced"),
    Code(52, "leader_absent", "armlink", True, "leader_absent"),
    Code(53, "leader_fingerprint", "armlink", True, "leader_fingerprint"),
    Code(54, "leader_torqued", "armlink", True, "leader_torqued"),
    Code(55, "engine_silent", "armlink", True, "engine_silent"),
    Code(56, "port_busy", "armlink", True, "port_busy"),
    Code(57, "no_board", "armlink", True, "no_board"),
    Code(58, "multiple_followers", "armlink", True, "multiple_followers"),
    Code(59, "follower_on_leader_port", "armlink", True, "follower_on_leader_port"),
    Code(60, "leader_on_follower_bus", "armlink", True, "leader_on_follower_bus"),
    Code(61, "board_bus_silent", "armlink", True, "board_bus_silent"),
    Code(62, "unconverted_follower", "armlink", True, "unconverted_follower"),
    Code(63, "bench_firmware", "armlink", True, "bench_firmware"),
    Code(64, "ipc_version", "armlink", True, "ipc_version"),
    Code(65, "teleop_prepare_stale", "armlink", True, "teleop_prepare_stale"),
    Code(66, "unknown_joints", "armlink", True, "unknown_joints"),
    Code(67, "empty_trajectory", "armlink", False, None),
    Code(68, "time_range", "armlink", True, "time_range"),
    Code(69, "armlink_gone", "armlink", True, "armlink_gone"),
    Code(70, "schema_mismatch", "armlink", True, "schema_mismatch"),
    Code(71, "traj_too_large", "armlink", True, "traj_too_large"),
    Code(72, "leader_out_of_range", "armlink", True, "leader_out_of_range"),
    Code(73, "port_silent", "armlink", True, "port_silent"),
    Code(74, "arm_spec_missing", "armlink", True, "arm_spec_missing"),
    Code(75, "fw_silent", "armlink", True, "fw_silent"),
    Code(76, "fw_arm_silent", "armlink", True, "fw_arm_silent"),
    Code(100, "boot", "event", False, None),
    Code(101, "traj_done", "event", False, None),
    Code(102, "stop_done", "event", False, None),
    Code(103, "link_lost", "event", True, "link_lost"),
    Code(104, "teleop_lost", "event", True, "teleop_lost"),
    Code(105, "setpoint_lost", "event", True, "setpoint_lost"),
    Code(106, "bus_fault_latched", "event", True, "bus_fault_latched"),
    Code(107, "bus_ok", "event", True, "bus_ok"),
    Code(108, "servo_torque_lost", "event", True, "servo_torque_lost"),
    Code(109, "servo_torque_unexpected", "event", True, "servo_torque_unexpected"),
    Code(110, "collision", "event", True, "collision"),
    Code(111, "runaway_torque_off", "event", True, "runaway_torque_off"),
    Code(112, "tracking_stop", "event", True, "tracking_stop"),
    Code(113, "status_bits", "event", True, "status_bits"),
    Code(114, "health_warn", "event", True, "health_warn"),
    Code(115, "probe_result", "event", False, None),
    Code(116, "fw_note", "event", True, "fw_note"),
    Code(117, "setpoint_refused", "event", True, "setpoint_refused"),
    Code(118, "leader_lost", "event", True, "leader_lost"),
    Code(119, "leader_ok", "event", False, None),
    Code(121, "stop_key", "event", True, "stop_key"),
    Code(122, "idle_torque_off", "event", True, "idle_torque_off"),
    Code(123, "restart_hold", "event", True, "restart_hold"),
    Code(124, "dfu_aborted", "event", True, "dfu_aborted"),
    Code(125, "ipc_overflow", "event", False, None),
    Code(126, "traj_aborted", "event", True, "traj_aborted"),
    Code(200, "ok", "probe", False, None),
    Code(201, "missing", "probe", True, "missing"),
    Code(202, "model", "probe", True, "model"),
    Code(203, "read_failed", "probe", True, "read_failed"),
    Code(204, "mode", "probe", True, "mode"),
    Code(205, "phase", "probe", True, "phase"),
    Code(206, "window", "probe", True, "window"),
    Code(207, "band", "probe", True, "band"),
    Code(208, "edge_at_boot", "probe", True, "edge_at_boot"),
    Code(209, "max_torque", "probe", True, "max_torque"),
    Code(210, "protection_current", "probe", True, "protection_current"),
    Code(211, "overload_torque", "probe", True, "overload_torque"),
    Code(212, "return_delay", "probe", True, "return_delay"),
    Code(213, "response_level", "probe", True, "response_level"),
    Code(215, "all_silent", "probe", True, "all_silent"),
    Code(216, "leader_ids_present", "probe", True, "leader_ids_present"),
    Code(217, "extra_ids_present", "probe", True, "extra_ids_present"),
    Code(218, "torque_limit_ram", "probe", True, "torque_limit_ram"),
)

RETIRED = {120: "idle_release", 214: "lock"}

TORQUE_OFF = 1
BUS_FAULT = 2
BAD_MODE = 3
OUT_OF_WINDOW = 4
TIME_ORDER = 5
QUEUE_FULL = 6
COLLISION_LATCHED = 7
LATCHED = 8
EDGE = 9
READ = 10
WRONGWAY = 11
READ_AFTER_ENERGISE = 12
PROVISION_FAULT = 13
NOT_PROBED = 14
NOT_LIMP = 15
NOT_UNLOCKED = 16
BAD_SIGNATURE = 17
DOWNGRADE = 18
BUSY = 19
SESSION = 20
CONFIG_LOOSEN = 21
BAD_LENGTH = 22
UNKNOWN_TYPE = 23
DFU_STATE = 24
DFU_SHA_MISMATCH = 25
DFU_SIGNATURE = 26
DFU_OFFSET = 27
PASSTHROUGH_FORBIDDEN = 28
NOT_IN_VARIANT = 29
EXECUTING = 30
APP_TOO_OLD = 31
FIRMWARE_TOO_OLD = 32
TORQUE_OFF_FAILED = 33
LINK_STALE = 34
STOP_KEY_HELD = 35
DFU_REJECTED = 36
WRONG_VARIANT = 37
UPDATE_ONLY_SESSION = 38
CHALLENGE_EXPIRED = 39
DFU_UNCONFIRMED = 40
DFU_IMAGE = 41
DFU_FLASH = 42
STOPPED_SINCE = 43
NON_FINITE = 50
TELEOP_NOT_SYNCED = 51
LEADER_ABSENT = 52
LEADER_FINGERPRINT = 53
LEADER_TORQUED = 54
ENGINE_SILENT = 55
PORT_BUSY = 56
NO_BOARD = 57
MULTIPLE_FOLLOWERS = 58
FOLLOWER_ON_LEADER_PORT = 59
LEADER_ON_FOLLOWER_BUS = 60
BOARD_BUS_SILENT = 61
UNCONVERTED_FOLLOWER = 62
BENCH_FIRMWARE = 63
IPC_VERSION = 64
TELEOP_PREPARE_STALE = 65
UNKNOWN_JOINTS = 66
EMPTY_TRAJECTORY = 67
TIME_RANGE = 68
ARMLINK_GONE = 69
SCHEMA_MISMATCH = 70
TRAJ_TOO_LARGE = 71
LEADER_OUT_OF_RANGE = 72
PORT_SILENT = 73
ARM_SPEC_MISSING = 74
FW_SILENT = 75
FW_ARM_SILENT = 76
BOOT = 100
TRAJ_DONE = 101
STOP_DONE = 102
LINK_LOST = 103
TELEOP_LOST = 104
SETPOINT_LOST = 105
BUS_FAULT_LATCHED = 106
BUS_OK = 107
SERVO_TORQUE_LOST = 108
SERVO_TORQUE_UNEXPECTED = 109
COLLISION = 110
RUNAWAY_TORQUE_OFF = 111
TRACKING_STOP = 112
STATUS_BITS = 113
HEALTH_WARN = 114
PROBE_RESULT = 115
FW_NOTE = 116
SETPOINT_REFUSED = 117
LEADER_LOST = 118
LEADER_OK = 119
STOP_KEY = 121
IDLE_TORQUE_OFF = 122
RESTART_HOLD = 123
DFU_ABORTED = 124
IPC_OVERFLOW = 125
TRAJ_ABORTED = 126
PROBE_OK = 200
PROBE_MISSING = 201
PROBE_MODEL = 202
PROBE_READ_FAILED = 203
PROBE_MODE = 204
PROBE_PHASE = 205
PROBE_WINDOW = 206
PROBE_BAND = 207
PROBE_EDGE_AT_BOOT = 208
PROBE_MAX_TORQUE = 209
PROBE_PROTECTION_CURRENT = 210
PROBE_OVERLOAD_TORQUE = 211
PROBE_RETURN_DELAY = 212
PROBE_RESPONSE_LEVEL = 213
PROBE_ALL_SILENT = 215
PROBE_LEADER_IDS_PRESENT = 216
PROBE_EXTRA_IDS_PRESENT = 217
PROBE_TORQUE_LIMIT_RAM = 218

BY_NAME = {c.name: c for c in CODES}
BY_VALUE = {c.value: c for c in CODES}


def displayed(code):
    """Whether a code (number or name) is ever shown to anybody (FX-G5)."""
    entry = BY_NAME.get(code) if isinstance(code, str) else BY_VALUE.get(code)
    if entry is None:
        raise KeyError(code)
    return entry.displayed
