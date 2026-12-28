# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py;
# change the schema and run render.py (render.py --check fails on any drift).
"""The board-protocol and IPC codec (generated from bp_schema.py; stdlib only).

``encode(name, fields)`` → ``(type_id, payload)``, ``decode(type_id, payload)`` →
``(name, fields)``; a refused payload raises :class:`MessageError` with one of the
``MSG_REJECT_*`` reasons. Count fields of a variable element are not in ``fields``:
the encoder derives them from the element's length.
"""

from __future__ import annotations

import struct

BP_PROTOCOL_VERSION = 1
BP_PROTOCOL_FROZEN = False          # True once FROZEN-<version>.json exists (B18)
IPC_VERSION = 1
SCHEMA_HASH = bytes.fromhex("cccff8e75b7887cb")
SCHEMA_HASHES = {1: bytes.fromhex("cccff8e75b7887cb")}

FVER = 1
HEADER_SIZE = 6
CRC_SIZE = 4
FRAME_OVERHEAD = 10
BP_MAX_PAYLOAD = 1024
BP_MAX_ENCODED = 1100
IPC_FVER = 1
IPC_HEADER_SIZE = 8
IPC_MAX_PAYLOAD = 1048576

FRAME_REJECT_COBS = 1
FRAME_REJECT_SHORT = 2
FRAME_REJECT_LENGTH = 3
FRAME_REJECT_TOO_LONG = 4
FRAME_REJECT_CRC = 5
FRAME_REJECT_FVER = 6
FRAME_REJECT_OVERFLOW = 7
FRAME_REJECTS = {"cobs": 1, "short": 2, "length": 3, "too_long": 4, "crc": 5, "fver": 6, "overflow": 7}

MSG_REJECT_UNKNOWN_TYPE = 1
MSG_REJECT_BAD_LENGTH = 2
MSG_REJECT_BAD_VALUE = 3
MSG_REJECTS = {"unknown_type": 1, "bad_length": 2, "bad_value": 3}

# enumerations carried by fields
BOARD_KIND_HAT_A = 1
VARIANT_PROD = 1
VARIANT_BENCH = 2
VARIANT_DIAG = 3
HOST_KIND_ARMLINK = 1
HOST_KIND_PROVISIONING = 2
HOST_KIND_BENCH = 3
HOST_KIND_UPDATE_ONLY = 4
OTA_STATE_VALID = 0
OTA_STATE_PENDING_VERIFY = 1
OTA_STATE_ROLLED_BACK = 2
TRAJ_PURPOSE_PROGRAM = 0
TRAJ_PURPOSE_SYNC_GLIDE = 1
TRAJ_PURPOSE_RECOVERY = 2
TRAJ_PURPOSE_JOG = 3
TRAJ_PURPOSE_REPLAY = 4
TRAJ_PURPOSE_HOME = 5
TRAJ_PURPOSE_REST = 6
MODE_HOLD = 0
MODE_TELEOP = 1
MODE_SETPOINT = 2
MODE_TELEOP_ONBOARD = 3
STOP_KIND_PATH_DECEL = 0
STOP_KIND_HOLD_COMMANDED = 1
STOP_KIND_HOLD_MEASURED = 2
CONFIG_KEY_COLLISION_SCOPE_ADD = 1
CONFIG_KEY_LINK_TIMEOUT_MS = 2
CONFIG_KEY_TELEOP_TIMEOUT_MS = 3
CONFIG_KEY_TRACKER_SCALE_PCT = 4
KERNEL_STATE_BOOT_PROBING = 0
KERNEL_STATE_BUS_SILENT = 1
KERNEL_STATE_PROVISION_FAULT = 2
KERNEL_STATE_LIMP = 3
KERNEL_STATE_HOLD = 4
KERNEL_STATE_MIXED_TORQUE = 5
KERNEL_STATE_MOVING = 6
KERNEL_STATE_STOPPING = 7
KERNEL_STATE_TELEOP = 8
KERNEL_STATE_SETPOINT = 9
KERNEL_STATE_PASSTHROUGH = 10
KERNEL_STATE_UPDATE = 11
SETPOINT_RULE_R0 = 0
SETPOINT_RULE_R1 = 1
SETPOINT_RULE_R2 = 2
SETPOINT_RULE_R3 = 3
SETPOINT_RULE_R4 = 4
SETPOINT_RULE_OUTSIDE_MODE = 5
HEALTH_WARN_KIND_TEMPERATURE = 1
HEALTH_WARN_KIND_CURRENT = 2
HEALTH_WARN_KIND_VOLTAGE = 3
DIAG_SHAPE_SR56X6 = 1
DIAG_SHAPE_SR56X15 = 2
DIAG_SHAPE_HEALTH_ONE = 3
DIAG_SHAPE_SR_SW = 4
DIAG_SHAPE_SR15_SW = 5
LINK_STATE_ABSENT = 0
LINK_STATE_CONNECTING = 1
LINK_STATE_OK = 2
LINK_STATE_LOST = 3
TELEOP_STATE_OFF = 0
TELEOP_STATE_PREPARED = 1
TELEOP_STATE_ON = 2
TELEOP_STATE_LOST = 3
EVENT_SOURCE_BOARD = 1
EVENT_SOURCE_ARMLINK = 2
IPC_OP_ENERGISE = 1
IPC_OP_TORQUE_OFF = 2
IPC_OP_TRAJ = 3
IPC_OP_MODE = 4
IPC_OP_STOP = 5
IPC_OP_CLEAR_LATCH = 6
IPC_OP_CONFIG = 7
IPC_OP_TELEOP_PREPARE = 8
IPC_OP_TELEOP_ON = 9
IPC_OP_TELEOP_OFF = 10
IPC_OP_FW_INFO = 11
IPC_OP_FW_UPDATE_BEGIN = 12
IPC_OP_FW_UPDATE_DATA = 13
IPC_OP_FW_UPDATE_END = 14
IPC_OP_FW_UPDATE_CONFIRM = 15
IPC_OP_READ_STATE_RING = 16
IPC_OP_SHUTDOWN = 17
ENUMS = {"board_kind": {"hat_a": 1}, "variant": {"prod": 1, "bench": 2, "diag": 3}, "host_kind": {"armlink": 1, "provisioning": 2, "bench": 3, "update_only": 4}, "ota_state": {"valid": 0, "pending_verify": 1, "rolled_back": 2}, "traj_purpose": {"program": 0, "sync_glide": 1, "recovery": 2, "jog": 3, "replay": 4, "home": 5, "rest": 6}, "mode": {"hold": 0, "teleop": 1, "setpoint": 2, "teleop_onboard": 3}, "stop_kind": {"path_decel": 0, "hold_commanded": 1, "hold_measured": 2}, "config_key": {"collision_scope_add": 1, "link_timeout_ms": 2, "teleop_timeout_ms": 3, "tracker_scale_pct": 4}, "kernel_state": {"boot_probing": 0, "bus_silent": 1, "provision_fault": 2, "limp": 3, "hold": 4, "mixed_torque": 5, "moving": 6, "stopping": 7, "teleop": 8, "setpoint": 9, "passthrough": 10, "update": 11}, "setpoint_rule": {"r0": 0, "r1": 1, "r2": 2, "r3": 3, "r4": 4, "outside_mode": 5}, "health_warn_kind": {"temperature": 1, "current": 2, "voltage": 3}, "diag_shape": {"sr56x6": 1, "sr56x15": 2, "health_one": 3, "sr_sw": 4, "sr15_sw": 5}, "link_state": {"absent": 0, "connecting": 1, "ok": 2, "lost": 3}, "teleop_state": {"off": 0, "prepared": 1, "on": 2, "lost": 3}, "event_source": {"board": 1, "armlink": 2}, "ipc_op": {"energise": 1, "torque_off": 2, "traj": 3, "mode": 4, "stop": 5, "clear_latch": 6, "config": 7, "teleop_prepare": 8, "teleop_on": 9, "teleop_off": 10, "fw_info": 11, "fw_update_begin": 12, "fw_update_data": 13, "fw_update_end": 14, "fw_update_confirm": 15, "read_state_ring": 16, "shutdown": 17}}

FEATURES_BIT_TRACKER = 0
FEATURES_BIT_ONBOARD_TELEOP = 1
TRAJ_FLAGS_BIT_FROM_CURRENT = 0
TRAJ_FLAGS_BIT_APPEND = 1
STATE_FLAGS_BIT_BUS_FAULT = 0
STATE_FLAGS_BIT_EXECUTING = 1
STATE_FLAGS_BIT_DETECTOR_ARMED = 2
STATE_FLAGS_BIT_LINK_OK = 3
STATE_FLAGS_BIT_PROBE_OK = 4
STATE_FLAGS_BIT_STOP_KEY_DOWN = 5
LATCH_BIT_COLLISION = 0
LATCH_BIT_LINK_LOST = 1
LATCH_BIT_TELEOP_LOST = 2
LATCH_BIT_SETPOINT_LOST = 3
LATCH_BIT_TRACKING_STOP = 4
LATCH_BIT_BUS_FAULT = 5
LATCH_BIT_SERVO_TORQUE_LOST = 6
LATCH_BIT_RUNAWAY = 7
LATCH_BIT_RESTART_HOLD = 8
LATCH_BIT_STOP_KEY = 9
LATCH_BIT_IDLE_TORQUE_OFF = 10
COLLISION_SCOPE_BIT_SETPOINT = 0
COLLISION_SCOPE_BIT_PROGRAM = 1
BITS = {"features": {"tracker": 0, "onboard_teleop": 1}, "traj_flags": {"from_current": 0, "append": 1}, "state_flags": {"bus_fault": 0, "executing": 1, "detector_armed": 2, "link_ok": 3, "probe_ok": 4, "stop_key_down": 5}, "latch": {"collision": 0, "link_lost": 1, "teleop_lost": 2, "setpoint_lost": 3, "tracking_stop": 4, "bus_fault": 5, "servo_torque_lost": 6, "runaway": 7, "restart_hold": 8, "stop_key": 9, "idle_torque_off": 10}, "collision_scope": {"setpoint": 0, "program": 1}}

RETIRED_MESSAGES = {0x32: "DIAG_DAMP"}

# one message per line: id, name, direction, size kind, fields (bp_schema.py's data)
MESSAGES = (
    {"id": 1, "name": "PROBE", "dir": "H2B", "size": "F", "fields": [{"name": "magic", "kind": "char", "count": 4, "const": "EDBP"}], "frozen": "B01"},
    {"id": 2, "name": "HELLO", "dir": "H2B", "size": "F", "fields": [{"name": "proto", "kind": "scalar", "type": "u8"}, {"name": "host_kind", "kind": "scalar", "type": "u8"}, {"name": "session_nonce", "kind": "scalar", "type": "u32"}], "frozen": "B01"},
    {"id": 3, "name": "HEARTBEAT", "dir": "H2B", "size": "F", "fields": [{"name": "session_nonce", "kind": "scalar", "type": "u32"}], "frozen": "B01"},
    {"id": 4, "name": "ENERGISE", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "stops", "kind": "scalar", "type": "u32"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 5, "name": "TORQUE_OFF", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "mask", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 7, "name": "TRAJ", "dir": "H2B", "size": "V", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "stops", "kind": "scalar", "type": "u32"}, {"name": "flags", "kind": "scalar", "type": "u8"}, {"name": "purpose", "kind": "scalar", "type": "u8"}, {"name": "start_at_us", "kind": "scalar", "type": "u64"}, {"name": "n", "kind": "scalar", "type": "u16"}, {"name": "points", "kind": "var", "count_field": "n", "min": 1, "max": 60, "elem": {"name": "point", "kind": "group", "fields": [{"name": "t_us", "kind": "scalar", "type": "u32"}, {"name": "tick", "kind": "array", "type": "i16", "count": 6}]}}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 8, "name": "SETPOINT", "dir": "H2B", "size": "F", "fields": [{"name": "seq", "kind": "scalar", "type": "u32"}, {"name": "tick", "kind": "array", "type": "i16", "count": 6}, {"name": "v_ff", "kind": "array", "type": "i16", "count": 6}, {"name": "span_us", "kind": "scalar", "type": "u32"}], "frozen": "B18"},
    {"id": 9, "name": "MODE", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "stops", "kind": "scalar", "type": "u32"}, {"name": "mode", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 10, "name": "STOP", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "kind", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 11, "name": "CLEAR_LATCH", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "stops", "kind": "scalar", "type": "u32"}, {"name": "mask", "kind": "scalar", "type": "u16"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 12, "name": "CONFIG", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "key", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}, {"name": "value", "kind": "scalar", "type": "i32"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 16, "name": "PROV_CHALLENGE", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}], "frozen": "B18", "ack": {"class": "flash", "deadline_ms": 1000, "patience": 2}},
    {"id": 17, "name": "PROV_UNLOCK", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "sig", "kind": "bytes", "count": 64}], "frozen": "B18", "ack": {"class": "flash", "deadline_ms": 3000, "patience": 2}},
    {"id": 18, "name": "PASSTHROUGH", "dir": "H2B", "size": "V", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "timeout_ms", "kind": "scalar", "type": "u16"}, {"name": "expected_replies", "kind": "scalar", "type": "u8"}, {"name": "pkt_len", "kind": "scalar", "type": "u8"}, {"name": "pkt", "kind": "var", "count_field": "pkt_len", "min": 0, "max": 250, "elem": {"name": "byte", "kind": "bytes"}}], "frozen": "B18", "ack": {"class": "passthrough", "deadline_ms": 100, "patience": 2, "plus_field": "timeout_ms"}},
    {"id": 19, "name": "PASSTHROUGH_END", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 32, "name": "DFU_BEGIN", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "size", "kind": "scalar", "type": "u32"}, {"name": "sha256", "kind": "bytes", "count": 32}, {"name": "build_number", "kind": "scalar", "type": "u32"}], "frozen": "P7", "ack": {"class": "flash", "deadline_ms": 5000, "patience": 2}},
    {"id": 33, "name": "DFU_DATA", "dir": "H2B", "size": "V", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "offset", "kind": "scalar", "type": "u32", "multiple_of": 512}, {"name": "len", "kind": "scalar", "type": "u16"}, {"name": "data", "kind": "var", "count_field": "len", "min": 1, "max": 512, "elem": {"name": "byte", "kind": "bytes"}}], "frozen": "P7", "ack": {"class": "flash", "deadline_ms": 2000, "patience": 2}},
    {"id": 34, "name": "DFU_END", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}], "frozen": "P7", "ack": {"class": "flash", "deadline_ms": 5000, "patience": 2}},
    {"id": 35, "name": "REBOOT", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}], "frozen": "P7", "ack": {"class": "flash", "deadline_ms": 1000, "patience": 2}},
    {"id": 36, "name": "DFU_CONFIRM", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "build_number", "kind": "scalar", "type": "u32"}], "frozen": "P7", "ack": {"class": "flash", "deadline_ms": 1000, "patience": 2}},
    {"id": 48, "name": "DIAG_BUS_TIMING", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "shape", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}, {"name": "cycles", "kind": "scalar", "type": "u16"}, {"name": "period_us", "kind": "scalar", "type": "u32"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 49, "name": "DIAG_ECHO", "dir": "H2B", "size": "V", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "len", "kind": "scalar", "type": "u8"}, {"name": "data", "kind": "var", "count_field": "len", "min": 0, "max": 64, "elem": {"name": "byte", "kind": "bytes"}}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 51, "name": "DIAG_STATE_RING", "dir": "H2B", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32", "nonzero": True}, {"name": "from_index", "kind": "scalar", "type": "u16"}, {"name": "count", "kind": "scalar", "type": "u16"}], "frozen": "B18", "ack": {"class": "ram", "deadline_ms": 100, "patience": 10}},
    {"id": 65, "name": "PROBE_ACK", "dir": "B2H", "size": "F", "fields": [{"name": "magic", "kind": "char", "count": 4, "const": "EDBA"}, {"name": "board_kind", "kind": "scalar", "type": "u8"}, {"name": "proto_min", "kind": "scalar", "type": "u8"}, {"name": "proto_max", "kind": "scalar", "type": "u8"}, {"name": "variant", "kind": "scalar", "type": "u8"}, {"name": "build_number", "kind": "scalar", "type": "u32"}, {"name": "mac", "kind": "bytes", "count": 6}], "frozen": "B01"},
    {"id": 66, "name": "HELLO_ACK", "dir": "B2H", "size": "E", "fields": [{"name": "proto_accepted", "kind": "scalar", "type": "u8"}, {"name": "refuse_code", "kind": "scalar", "type": "u16"}, {"name": "session_nonce", "kind": "scalar", "type": "u32"}, {"name": "variant", "kind": "scalar", "type": "u8"}, {"name": "fw_version", "kind": "char", "count": 16}, {"name": "git_sha", "kind": "bytes", "count": 20}, {"name": "build_number", "kind": "scalar", "type": "u32"}, {"name": "chip_rev", "kind": "scalar", "type": "u16"}, {"name": "mac", "kind": "bytes", "count": 6}, {"name": "reset_reason", "kind": "scalar", "type": "u8"}, {"name": "boot_count", "kind": "scalar", "type": "u32"}, {"name": "uptime_ms", "kind": "scalar", "type": "u32"}, {"name": "ota_state", "kind": "scalar", "type": "u8"}, {"name": "kernel_state", "kind": "scalar", "type": "u8"}, {"name": "torque_mask", "kind": "scalar", "type": "u8"}, {"name": "probe_code", "kind": "scalar", "type": "u16"}, {"name": "seen_ids", "kind": "scalar", "type": "u32"}, {"name": "n_servos", "kind": "scalar", "type": "u8"}, {"name": "servos", "kind": "group", "fields": [{"name": "id", "kind": "scalar", "type": "u8"}, {"name": "present", "kind": "scalar", "type": "u8"}, {"name": "model", "kind": "scalar", "type": "u16"}, {"name": "fw_major", "kind": "scalar", "type": "u8"}, {"name": "fw_minor", "kind": "scalar", "type": "u8"}, {"name": "angular_resolution", "kind": "scalar", "type": "u8"}, {"name": "fp_code", "kind": "scalar", "type": "u16"}, {"name": "fp_register", "kind": "scalar", "type": "u8"}, {"name": "fp_read", "kind": "scalar", "type": "u16"}, {"name": "fp_expected", "kind": "scalar", "type": "u16"}], "count": 6}, {"name": "boot_id", "kind": "scalar", "type": "u32"}, {"name": "schema_hash", "kind": "bytes", "count": 8}, {"name": "features", "kind": "scalar", "type": "u32"}], "frozen": "B01"},
    {"id": 67, "name": "STATE", "dir": "B2H", "size": "E", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "cycle", "kind": "scalar", "type": "u32"}, {"name": "kernel_state", "kind": "scalar", "type": "u8"}, {"name": "mode", "kind": "scalar", "type": "u8"}, {"name": "torque_mask", "kind": "scalar", "type": "u8"}, {"name": "latch_mask", "kind": "scalar", "type": "u16"}, {"name": "stops", "kind": "scalar", "type": "u32"}, {"name": "flags", "kind": "scalar", "type": "u8"}, {"name": "missed_mask", "kind": "scalar", "type": "u8"}, {"name": "last_cmd_id", "kind": "scalar", "type": "u32"}, {"name": "queue_free", "kind": "scalar", "type": "u16"}, {"name": "horizon_us", "kind": "scalar", "type": "u32"}, {"name": "pos", "kind": "array", "type": "i16", "count": 6}, {"name": "vel", "kind": "array", "type": "i16", "count": 6}, {"name": "load", "kind": "array", "type": "i16", "count": 6}, {"name": "goal", "kind": "array", "type": "i16", "count": 6}, {"name": "status", "kind": "array", "type": "u8", "count": 6}], "frozen": "B18", "ext": {"name": "onboard", "fields": [{"name": "leader_ok_mask", "kind": "scalar", "type": "u8"}, {"name": "leader_pos", "kind": "array", "type": "i16", "count": 6}, {"name": "action_tick", "kind": "array", "type": "i16", "count": 6}]}},
    {"id": 68, "name": "HEALTH", "dir": "B2H", "size": "E", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "servos", "kind": "group", "fields": [{"name": "voltage_dv", "kind": "scalar", "type": "u8"}, {"name": "temp_c", "kind": "scalar", "type": "u8"}, {"name": "current_raw", "kind": "scalar", "type": "u16"}, {"name": "status", "kind": "scalar", "type": "u8"}, {"name": "torque_enable", "kind": "scalar", "type": "u8"}, {"name": "age_cycles", "kind": "scalar", "type": "u16"}], "count": 6}, {"name": "rx_bad_frames", "kind": "scalar", "type": "u16"}, {"name": "bus_corrupt", "kind": "scalar", "type": "u16"}, {"name": "bus_missed", "kind": "scalar", "type": "u16"}, {"name": "cycle_overruns", "kind": "scalar", "type": "u16"}, {"name": "max_cycle_us", "kind": "scalar", "type": "u16"}], "frozen": "B18"},
    {"id": 69, "name": "ACK", "dir": "B2H", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "result", "kind": "scalar", "type": "u16"}, {"name": "detail", "kind": "scalar", "type": "u16"}], "frozen": "B01"},
    {"id": 70, "name": "EVENT", "dir": "B2H", "size": "E", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "code", "kind": "scalar", "type": "u16"}, {"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "joint_mask", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}, {"name": "data", "kind": "array", "type": "i32", "count": 4}], "frozen": "B18"},
    {"id": 71, "name": "LOG", "dir": "B2H", "size": "V", "fields": [{"name": "level", "kind": "scalar", "type": "u8"}, {"name": "len", "kind": "scalar", "type": "u8"}, {"name": "text", "kind": "var", "count_field": "len", "min": 0, "max": 200, "elem": {"name": "char", "kind": "char"}}], "frozen": "B18"},
    {"id": 72, "name": "ARM_SPEC", "dir": "B2H", "size": "F", "fields": [{"name": "arm_spec_hash", "kind": "bytes", "count": 8}], "frozen": "B18"},
    {"id": 79, "name": "ERROR", "dir": "B2H", "size": "F", "fields": [{"name": "code", "kind": "scalar", "type": "u16"}, {"name": "related_type", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}, {"name": "related_cmd_id", "kind": "scalar", "type": "u32"}], "frozen": "B01"},
    {"id": 80, "name": "PROV_CHALLENGE_ACK", "dir": "B2H", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "nonce", "kind": "bytes", "count": 32}, {"name": "mac", "kind": "bytes", "count": 6}, {"name": "counter", "kind": "scalar", "type": "u32"}, {"name": "expires_in_ms", "kind": "scalar", "type": "u16"}], "frozen": "B18"},
    {"id": 82, "name": "PASSTHROUGH_REPLY", "dir": "B2H", "size": "V", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "n_replies", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}, {"name": "total_len", "kind": "scalar", "type": "u16"}, {"name": "bytes", "kind": "var", "count_field": "total_len", "min": 0, "max": 600, "elem": {"name": "byte", "kind": "bytes"}}], "frozen": "B18"},
    {"id": 83, "name": "DIAG_RESULT", "dir": "B2H", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "shape", "kind": "scalar", "type": "u8"}, {"name": "reserved", "kind": "scalar", "type": "u8"}, {"name": "n", "kind": "scalar", "type": "u16"}, {"name": "hist", "kind": "array", "type": "u16", "count": 32}, {"name": "p50_us", "kind": "scalar", "type": "u32"}, {"name": "p99_us", "kind": "scalar", "type": "u32"}, {"name": "max_us", "kind": "scalar", "type": "u32"}, {"name": "missed", "kind": "scalar", "type": "u32"}, {"name": "corrupt", "kind": "scalar", "type": "u32"}, {"name": "t_first_byte_median_us", "kind": "array", "type": "u16", "count": 6}], "frozen": "B18"},
    {"id": 84, "name": "DIAG_ECHO_REPLY", "dir": "B2H", "size": "V", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "len", "kind": "scalar", "type": "u8"}, {"name": "data", "kind": "var", "count_field": "len", "min": 0, "max": 64, "elem": {"name": "byte", "kind": "bytes"}}], "frozen": "B18"},
    {"id": 85, "name": "DIAG_STATE_RING_ITEM", "dir": "B2H", "size": "F", "fields": [{"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "index", "kind": "scalar", "type": "u16"}, {"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "kernel_state", "kind": "scalar", "type": "u8"}, {"name": "mode", "kind": "scalar", "type": "u8"}, {"name": "latch_mask", "kind": "scalar", "type": "u16"}, {"name": "torque_mask", "kind": "scalar", "type": "u8"}, {"name": "pos", "kind": "array", "type": "i16", "count": 6}, {"name": "goal", "kind": "array", "type": "i16", "count": 6}], "frozen": "B18"},
    {"id": 86, "name": "DIAG_CURRENTS", "dir": "B2H", "size": "F", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "cycle", "kind": "scalar", "type": "u32"}, {"name": "current", "kind": "array", "type": "i16", "count": 6}], "frozen": "B18"},
    {"id": 128, "name": "I_HELLO", "dir": "E2A", "size": "F", "fields": [{"name": "ipc_version", "kind": "scalar", "type": "u16"}, {"name": "engine_pid", "kind": "scalar", "type": "u32"}], "frozen": "B18"},
    {"id": 129, "name": "I_HELLO_ACK", "dir": "A2E", "size": "F", "fields": [{"name": "ipc_version", "kind": "scalar", "type": "u16"}, {"name": "armlink_version", "kind": "char", "count": 16}], "frozen": "B18"},
    {"id": 130, "name": "I_HEARTBEAT", "dir": "E2A", "size": "F", "fields": [{"name": "seq", "kind": "scalar", "type": "u32"}, {"name": "sensor_age_ms", "kind": "scalar", "type": "u16"}], "frozen": "B18"},
    {"id": 131, "name": "I_REQUEST", "dir": "E2A", "size": "V", "fields": [{"name": "req", "kind": "scalar", "type": "u32"}, {"name": "op", "kind": "scalar", "type": "u8"}, {"name": "op_payload", "kind": "tail"}], "frozen": "B18"},
    {"id": 132, "name": "I_SETPOINT", "dir": "E2A", "size": "F", "fields": [{"name": "seq", "kind": "scalar", "type": "u32"}, {"name": "q", "kind": "array", "type": "f64", "count": 6}, {"name": "v_ff", "kind": "array", "type": "f64", "count": 6}, {"name": "span_us", "kind": "scalar", "type": "u32"}], "frozen": "B18"},
    {"id": 133, "name": "I_REPLY", "dir": "A2E", "size": "V", "fields": [{"name": "req", "kind": "scalar", "type": "u32"}, {"name": "code", "kind": "scalar", "type": "u16"}, {"name": "detail", "kind": "scalar", "type": "u16"}, {"name": "op_payload", "kind": "tail"}], "frozen": "B18"},
    {"id": 134, "name": "I_FOLLOWER", "dir": "A2E", "size": "F", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "arrival_mono_ns", "kind": "scalar", "type": "u64"}, {"name": "boot_id", "kind": "scalar", "type": "u32"}, {"name": "cycle", "kind": "scalar", "type": "u32"}, {"name": "kernel_state", "kind": "scalar", "type": "u8"}, {"name": "mode", "kind": "scalar", "type": "u8"}, {"name": "torque_mask", "kind": "scalar", "type": "u8"}, {"name": "latch_mask", "kind": "scalar", "type": "u16"}, {"name": "stops", "kind": "scalar", "type": "u32"}, {"name": "flags", "kind": "scalar", "type": "u8"}, {"name": "missed_mask", "kind": "scalar", "type": "u8"}, {"name": "last_cmd_id", "kind": "scalar", "type": "u32"}, {"name": "queue_free", "kind": "scalar", "type": "u16"}, {"name": "q", "kind": "array", "type": "f64", "count": 6}, {"name": "dq", "kind": "array", "type": "f64", "count": 6}, {"name": "load_frac", "kind": "array", "type": "f32", "count": 6}, {"name": "goal_tick", "kind": "array", "type": "i16", "count": 6}, {"name": "goal_q", "kind": "array", "type": "f64", "count": 6}, {"name": "status", "kind": "array", "type": "u8", "count": 6}], "frozen": "B18"},
    {"id": 135, "name": "I_LEADER", "dir": "A2E", "size": "F", "fields": [{"name": "request_mono_ns", "kind": "scalar", "type": "u64"}, {"name": "arrival_mono_ns", "kind": "scalar", "type": "u64"}, {"name": "seq", "kind": "scalar", "type": "u32"}, {"name": "ok_mask", "kind": "scalar", "type": "u8"}, {"name": "leader_tick", "kind": "array", "type": "i16", "count": 6}, {"name": "action_q", "kind": "array", "type": "f64", "count": 6}, {"name": "status", "kind": "array", "type": "u8", "count": 6}], "frozen": "B18"},
    {"id": 136, "name": "I_HEALTH", "dir": "A2E", "size": "F", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "servos", "kind": "group", "fields": [{"name": "voltage_dv", "kind": "scalar", "type": "u8"}, {"name": "temp_c", "kind": "scalar", "type": "u8"}, {"name": "current_raw", "kind": "scalar", "type": "u16"}, {"name": "status", "kind": "scalar", "type": "u8"}, {"name": "torque_enable", "kind": "scalar", "type": "u8"}, {"name": "age_cycles", "kind": "scalar", "type": "u16"}], "count": 6}, {"name": "rx_bad_frames", "kind": "scalar", "type": "u16"}, {"name": "bus_corrupt", "kind": "scalar", "type": "u16"}, {"name": "bus_missed", "kind": "scalar", "type": "u16"}, {"name": "cycle_overruns", "kind": "scalar", "type": "u16"}, {"name": "max_cycle_us", "kind": "scalar", "type": "u16"}, {"name": "arrival_mono_ns", "kind": "scalar", "type": "u64"}, {"name": "partial_samples", "kind": "scalar", "type": "u16"}, {"name": "ipc_dropped", "kind": "scalar", "type": "u16"}], "frozen": "B18"},
    {"id": 137, "name": "I_EVENT", "dir": "A2E", "size": "F", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "arrival_mono_ns", "kind": "scalar", "type": "u64"}, {"name": "code", "kind": "scalar", "type": "u16"}, {"name": "source", "kind": "scalar", "type": "u8"}, {"name": "joint_mask", "kind": "scalar", "type": "u8"}, {"name": "cmd_id", "kind": "scalar", "type": "u32"}, {"name": "data", "kind": "array", "type": "i32", "count": 4}], "frozen": "B18"},
    {"id": 138, "name": "I_LINK_STATE", "dir": "A2E", "size": "F", "fields": [{"name": "follower", "kind": "scalar", "type": "u8"}, {"name": "leader", "kind": "scalar", "type": "u8"}, {"name": "code", "kind": "scalar", "type": "u16"}], "frozen": "B18"},
    {"id": 139, "name": "I_TELEOP_STATE", "dir": "A2E", "size": "F", "fields": [{"name": "state", "kind": "scalar", "type": "u8"}, {"name": "code", "kind": "scalar", "type": "u16"}], "frozen": "B18"},
    {"id": 140, "name": "I_CURRENTS", "dir": "A2E", "size": "F", "fields": [{"name": "board_us", "kind": "scalar", "type": "u64"}, {"name": "arrival_mono_ns", "kind": "scalar", "type": "u64"}, {"name": "cycle", "kind": "scalar", "type": "u32"}, {"name": "current", "kind": "array", "type": "i16", "count": 6}], "frozen": "B18"},
)

TYPE_PROBE = 0x01
TYPE_HELLO = 0x02
TYPE_HEARTBEAT = 0x03
TYPE_ENERGISE = 0x04
TYPE_TORQUE_OFF = 0x05
TYPE_TRAJ = 0x07
TYPE_SETPOINT = 0x08
TYPE_MODE = 0x09
TYPE_STOP = 0x0a
TYPE_CLEAR_LATCH = 0x0b
TYPE_CONFIG = 0x0c
TYPE_PROV_CHALLENGE = 0x10
TYPE_PROV_UNLOCK = 0x11
TYPE_PASSTHROUGH = 0x12
TYPE_PASSTHROUGH_END = 0x13
TYPE_DFU_BEGIN = 0x20
TYPE_DFU_DATA = 0x21
TYPE_DFU_END = 0x22
TYPE_REBOOT = 0x23
TYPE_DFU_CONFIRM = 0x24
TYPE_DIAG_BUS_TIMING = 0x30
TYPE_DIAG_ECHO = 0x31
TYPE_DIAG_STATE_RING = 0x33
TYPE_PROBE_ACK = 0x41
TYPE_HELLO_ACK = 0x42
TYPE_STATE = 0x43
TYPE_HEALTH = 0x44
TYPE_ACK = 0x45
TYPE_EVENT = 0x46
TYPE_LOG = 0x47
TYPE_ARM_SPEC = 0x48
TYPE_ERROR = 0x4f
TYPE_PROV_CHALLENGE_ACK = 0x50
TYPE_PASSTHROUGH_REPLY = 0x52
TYPE_DIAG_RESULT = 0x53
TYPE_DIAG_ECHO_REPLY = 0x54
TYPE_DIAG_STATE_RING_ITEM = 0x55
TYPE_DIAG_CURRENTS = 0x56
TYPE_I_HELLO = 0x80
TYPE_I_HELLO_ACK = 0x81
TYPE_I_HEARTBEAT = 0x82
TYPE_I_REQUEST = 0x83
TYPE_I_SETPOINT = 0x84
TYPE_I_REPLY = 0x85
TYPE_I_FOLLOWER = 0x86
TYPE_I_LEADER = 0x87
TYPE_I_HEALTH = 0x88
TYPE_I_EVENT = 0x89
TYPE_I_LINK_STATE = 0x8a
TYPE_I_TELEOP_STATE = 0x8b
TYPE_I_CURRENTS = 0x8c


# ── the codec engine (rendered verbatim) ───────────────────────────────────
_SCALARS = {
    "u8": ("B", 0, 0xFF), "i8": ("b", -0x80, 0x7F), "u16": ("H", 0, 0xFFFF), "i16": ("h", -0x8000, 0x7FFF),
    "u32": ("I", 0, 0xFFFFFFFF), "i32": ("i", -0x80000000, 0x7FFFFFFF),
    "u64": ("Q", 0, 0xFFFFFFFFFFFFFFFF), "i64": ("q", -0x8000000000000000, 0x7FFFFFFFFFFFFFFF),
    "f32": ("f", None, None), "f64": ("d", None, None),
}


class MessageError(ValueError):
    """A payload the codec refuses; ``reason`` is one of the MSG_REJECT_* numbers."""

    def __init__(self, reason, text):
        super().__init__(text)
        self.reason = reason


class EncodeError(ValueError):
    """Fields that cannot be encoded (a missing, unknown or out-of-range value)."""


def _fmt(field):
    kind = field["kind"]
    if kind == "scalar":
        return _SCALARS[field["type"]][0]
    if kind == "array":
        return _SCALARS[field["type"]][0] * field["count"]
    if kind in ("char", "bytes"):
        return f"{field['count']}s"
    if kind == "group":
        return "".join(_fmt(sub) for sub in field["fields"]) * field["count"]
    raise AssertionError(kind)


class _Layout:
    __slots__ = ("message", "name", "id", "kind", "prefix", "prefix_struct", "base", "var", "count_field",
                 "elem_struct", "elem_size", "tail", "ext", "ext_struct", "ext_size", "checks")

    def __init__(self, message):
        self.message = message
        self.name = message["name"]
        self.id = message["id"]
        self.kind = message["size"]
        fields = message["fields"]
        last = fields[-1] if fields and fields[-1]["kind"] in ("var", "tail") else None
        self.prefix = fields[:-1] if last is not None else fields
        self.prefix_struct = struct.Struct("<" + "".join(_fmt(f) for f in self.prefix))
        self.base = self.prefix_struct.size
        self.var = last if last is not None and last["kind"] == "var" else None
        self.tail = last if last is not None and last["kind"] == "tail" else None
        self.count_field = self.var["count_field"] if self.var else None
        self.elem_struct = None
        self.elem_size = 0
        if self.var is not None:
            elem = self.var["elem"]
            if elem["kind"] == "group":
                self.elem_struct = struct.Struct("<" + "".join(_fmt(f) for f in elem["fields"]))
                self.elem_size = self.elem_struct.size
            else:
                self.elem_size = 1
        self.ext = message.get("ext")
        self.ext_struct = struct.Struct("<" + "".join(_fmt(f) for f in self.ext["fields"])) if self.ext else None
        self.ext_size = self.ext_struct.size if self.ext else 0
        self.checks = [f for f in self.prefix if "const" in f or "multiple_of" in f or f.get("nonzero")]


def _take(fields, values, i, out, counter=None):
    for field in fields:
        kind = field["kind"]
        if kind == "scalar":
            if field["name"] != counter:
                out[field["name"]] = values[i]
            i += 1
        elif kind == "array":
            n = field["count"]
            out[field["name"]] = list(values[i:i + n])
            i += n
        elif kind == "char":
            out[field["name"]] = values[i].rstrip(b"\0").decode("latin-1")
            i += 1
        elif kind == "bytes":
            out[field["name"]] = values[i]
            i += 1
        else:
            records = []
            for _ in range(field["count"]):
                record = {}
                i = _take(field["fields"], values, i, record)
                records.append(record)
            out[field["name"]] = records
    return i


def _put(fields, source, vals, where, counter=None, count=None):
    for field in fields:
        name = field["name"]
        kind = field["kind"]
        if name == counter:
            vals.append(count)
            continue
        if name in source:
            value = source[name]
        elif "const" in field:
            value = field["const"]
        elif name == "reserved":
            value = 0
        else:
            raise EncodeError(f"{where}: field {name!r} is missing")
        if "const" in field and value != field["const"]:
            raise EncodeError(f"{where}.{name} must be {field['const']!r}")
        if kind == "scalar":
            vals.append(_number(field, value, f"{where}.{name}"))
        elif kind == "array":
            if not isinstance(value, (list, tuple)) or len(value) != field["count"]:
                raise EncodeError(f"{where}.{name} needs {field['count']} values")
            vals.extend(_number(field, v, f"{where}.{name}") for v in value)
        elif kind == "char":
            vals.append(_text(value, field["count"], f"{where}.{name}", fixed=True))
        elif kind == "bytes":
            if not isinstance(value, (bytes, bytearray)) or len(value) != field["count"]:
                raise EncodeError(f"{where}.{name} needs {field['count']} bytes")
            vals.append(bytes(value))
        else:
            if not isinstance(value, (list, tuple)) or len(value) != field["count"]:
                raise EncodeError(f"{where}.{name} needs {field['count']} records")
            for k, record in enumerate(value):
                _check_keys(field["fields"], record, f"{where}.{name}[{k}]")
                _put(field["fields"], record, vals, f"{where}.{name}[{k}]")


def _number(field, value, where):
    code, lo, hi = _SCALARS[field["type"]]
    if lo is None:
        if type(value) not in (int, float):
            raise EncodeError(f"{where} must be a number")
        return float(value)
    if type(value) is not int:
        raise EncodeError(f"{where} must be an int")
    if not lo <= value <= hi:
        raise EncodeError(f"{where}={value} is outside {field['type']}")
    if "multiple_of" in field and value % field["multiple_of"]:
        raise EncodeError(f"{where}={value} is not a multiple of {field['multiple_of']}")
    if field.get("nonzero") and value == 0:
        raise EncodeError(f"{where} must not be 0")
    return value


def _text(value, limit, where, fixed):
    if not isinstance(value, str):
        raise EncodeError(f"{where} must be a str")
    try:
        raw = value.encode("latin-1")
    except UnicodeEncodeError:
        raise EncodeError(f"{where} holds a character outside one byte") from None
    if len(raw) > limit:
        raise EncodeError(f"{where} is longer than {limit}")
    if fixed and raw.endswith(b"\0"):
        raise EncodeError(f"{where} must not end with NUL (the padding)")
    return raw


def _check_keys(fields, source, where):
    if not isinstance(source, dict):
        raise EncodeError(f"{where} must be a dict")
    known = {f["name"] for f in fields}
    extra = set(source) - known
    if extra:
        raise EncodeError(f"{where}: unknown field(s) {sorted(extra)}")


def _nvalues(field):
    """How many struct values one prefix field unpacks to."""
    kind = field["kind"]
    if kind == "array":
        return field["count"]
    if kind == "group":
        return field["count"] * sum(_nvalues(sub) for sub in field["fields"])
    return 1


def _count_index(layout):
    index = 0
    for field in layout.prefix:
        if field["name"] == layout.count_field:
            return index
        index += _nvalues(field)
    raise AssertionError(layout.name)


_BY_ID = {}
_BY_NAME = {}
for _m in MESSAGES:
    _layout = _Layout(_m)
    _BY_ID[_m["id"]] = _layout
    _BY_NAME[_m["name"]] = _layout
del _m, _layout

_COUNT_AT = {layout.id: _count_index(layout) for layout in _BY_ID.values() if layout.var is not None}
MESSAGE_BY_NAME = {m["name"]: m for m in MESSAGES}


def min_size(name_or_id):
    """The fixed size (F), the minimum (E) or the size without the variable element (V)."""
    layout = _BY_NAME[name_or_id] if isinstance(name_or_id, str) else _BY_ID[name_or_id]
    return layout.base


def encode(name, fields=None):
    """``(type_id, payload)`` of message ``name``."""
    layout = _BY_NAME.get(name)
    if layout is None:
        raise EncodeError(f"no message named {name!r}")
    fields = {} if fields is None else fields
    known = [f["name"] for f in layout.message["fields"] if f["name"] != layout.count_field]
    if layout.ext:
        known.append(layout.ext["name"])
    extra = set(fields) - set(known)
    if extra:
        raise EncodeError(f"{name}: unknown field(s) {sorted(extra)}")
    elements = None
    if layout.var is not None:
        if layout.var["name"] not in fields:
            raise EncodeError(f"{name}: field {layout.var['name']!r} is missing")
        elements = fields[layout.var["name"]]
        kind = layout.var["elem"]["kind"]
        if kind == "char":
            elements = _text(elements, layout.var["max"], f"{name}.{layout.var['name']}", fixed=False)
        elif kind == "bytes":
            if not isinstance(elements, (bytes, bytearray)):
                raise EncodeError(f"{name}.{layout.var['name']} must be bytes")
            elements = bytes(elements)
        elif not isinstance(elements, (list, tuple)):
            raise EncodeError(f"{name}.{layout.var['name']} must be a list")
        if not layout.var["min"] <= len(elements) <= layout.var["max"]:
            raise EncodeError(f"{name}.{layout.var['name']}: {len(elements)} elements outside "
                              f"{layout.var['min']}..{layout.var['max']}")
    vals = []
    _put(layout.prefix, fields, vals, name, layout.count_field, None if elements is None else len(elements))
    try:
        out = bytearray(layout.prefix_struct.pack(*vals))
    except struct.error as exc:
        raise EncodeError(f"{name}: {exc}") from None
    if layout.ext and fields.get(layout.ext["name"]) is not None:
        ext = fields[layout.ext["name"]]
        _check_keys(layout.ext["fields"], ext, f"{name}.{layout.ext['name']}")
        ext_vals = []
        _put(layout.ext["fields"], ext, ext_vals, f"{name}.{layout.ext['name']}")
        out += layout.ext_struct.pack(*ext_vals)
    if layout.var is not None:
        if layout.elem_struct is None:
            out += elements
        else:
            for k, record in enumerate(elements):
                where = f"{name}.{layout.var['name']}[{k}]"
                _check_keys(layout.var["elem"]["fields"], record, where)
                rec_vals = []
                _put(layout.var["elem"]["fields"], record, rec_vals, where)
                out += layout.elem_struct.pack(*rec_vals)
    if layout.tail is not None:
        value = fields.get(layout.tail["name"], b"")
        if not isinstance(value, (bytes, bytearray)):
            raise EncodeError(f"{name}.{layout.tail['name']} must be bytes")
        out += value
    return layout.id, bytes(out)


FAMILY_IDS = {"board": range(0x01, 0x80), "ipc": range(0x80, 0xC0)}


def decode(type_id, payload, family=None):
    """``(name, fields)`` of one payload; raises :class:`MessageError` on a refusal.

    ``family`` "board" (the serial link) or "ipc" refuses the other family's ids as unknown,
    exactly as the C codec, which knows the board family only."""
    layout = _BY_ID.get(type_id)
    if layout is None or (family is not None and type_id not in FAMILY_IDS[family]):
        raise MessageError(MSG_REJECT_UNKNOWN_TYPE, f"unknown type {type_id:#04x}")
    n = len(payload)
    if layout.kind == "F":
        if n != layout.base:
            raise MessageError(MSG_REJECT_BAD_LENGTH, f"{layout.name}: {n} bytes, needs {layout.base}")
    elif n < layout.base:
        raise MessageError(MSG_REJECT_BAD_LENGTH, f"{layout.name}: {n} bytes, needs at least {layout.base}")
    values = layout.prefix_struct.unpack_from(payload, 0)
    out = {}
    _take(layout.prefix, values, 0, out, layout.count_field)
    if layout.var is not None:
        count = values[_COUNT_AT[layout.id]]
        if not layout.var["min"] <= count <= layout.var["max"]:
            raise MessageError(MSG_REJECT_BAD_VALUE, f"{layout.name}: count {count} outside "
                                                     f"{layout.var['min']}..{layout.var['max']}")
        if n != layout.base + count * layout.elem_size:
            raise MessageError(MSG_REJECT_BAD_LENGTH, f"{layout.name}: count {count} disagrees with {n} bytes")
        body = payload[layout.base:]
        kind = layout.var["elem"]["kind"]
        if kind == "char":
            out[layout.var["name"]] = bytes(body).decode("latin-1")
        elif kind == "bytes":
            out[layout.var["name"]] = bytes(body)
        else:
            records = []
            for k in range(count):
                record = {}
                _take(layout.var["elem"]["fields"], layout.elem_struct.unpack_from(body, k * layout.elem_size), 0,
                      record)
                records.append(record)
            out[layout.var["name"]] = records
    if layout.ext and n >= layout.base + layout.ext_size:
        record = {}
        _take(layout.ext["fields"], layout.ext_struct.unpack_from(payload, layout.base), 0, record)
        out[layout.ext["name"]] = record
    if layout.tail is not None:
        out[layout.tail["name"]] = bytes(payload[layout.base:])
    for field in layout.checks:
        value = out[field["name"]]
        if "const" in field and value != field["const"]:
            raise MessageError(MSG_REJECT_BAD_VALUE, f"{layout.name}.{field['name']} is not {field['const']!r}")
        if "multiple_of" in field and value % field["multiple_of"]:
            raise MessageError(MSG_REJECT_BAD_VALUE,
                               f"{layout.name}.{field['name']} is not a multiple of {field['multiple_of']}")
        if field.get("nonzero") and value == 0:
            raise MessageError(MSG_REJECT_BAD_VALUE, f"{layout.name}.{field['name']} is 0")
    return layout.name, out


def _flat_value(ctype, value, out):
    if ctype == "f32":
        out.append(str(struct.unpack("<I", struct.pack("<f", value))[0]))
    elif ctype == "f64":
        out.append(str(struct.unpack("<Q", struct.pack("<d", value))[0]))
    else:
        out.append(str(value))


def _flat_fields(fields, source, out, counter=None, count=None):
    for field in fields:
        kind = field["kind"]
        if field["name"] == counter:
            out.append(str(count))
            continue
        value = source[field["name"]]
        if kind == "scalar":
            _flat_value(field["type"], value, out)
        elif kind == "array":
            for v in value:
                _flat_value(field["type"], v, out)
        elif kind == "char":
            out.extend(str(b) for b in value.encode("latin-1").ljust(field["count"], b"\0"))
        elif kind == "bytes":
            out.extend(str(b) for b in value)
        else:
            for record in value:
                _flat_fields(field["fields"], record, out)


def flat(name, fields):
    """The values of a decoded message in wire order as decimal text (floats as their IEEE bits).

    The C host dump (``bp_msg_flat``) writes the same text for the same message, so the two
    codecs are compared field by field, not only byte by byte."""
    layout = _BY_NAME[name]
    out = []
    elements = None
    if layout.var is not None:
        elements = fields[layout.var["name"]]
        if isinstance(elements, str):
            elements = elements.encode("latin-1")
    _flat_fields(layout.prefix, fields, out, layout.count_field, None if elements is None else len(elements))
    if layout.ext:
        ext = fields.get(layout.ext["name"])
        out.append("1" if ext is not None else "0")
        if ext is not None:
            _flat_fields(layout.ext["fields"], ext, out)
    if layout.var is not None:
        if layout.var["elem"]["kind"] in ("char", "bytes"):
            out.extend(str(b) for b in elements)
        else:
            for record in elements:
                _flat_fields(layout.var["elem"]["fields"], record, out)
    if layout.tail is not None:
        out.extend(str(b) for b in fields[layout.tail["name"]])
    return " ".join(out)


def _json_walk(fields, values, to_json):
    out = {}
    for field in fields:
        if field["name"] not in values:
            continue
        value = values[field["name"]]
        kind = field["kind"]
        if kind == "group":
            out[field["name"]] = [_json_walk(field["fields"], r, to_json) for r in value]
        elif kind == "var":
            elem = field["elem"]
            if elem["kind"] == "group":
                out[field["name"]] = [_json_walk(elem["fields"], r, to_json) for r in value]
            elif elem["kind"] == "bytes":
                out[field["name"]] = value.hex() if to_json else bytes.fromhex(value)
            else:
                out[field["name"]] = value
        elif kind in ("bytes", "tail"):
            out[field["name"]] = value.hex() if to_json else bytes.fromhex(value)
        else:
            out[field["name"]] = value
    return out


def to_json(name, fields):
    """A field dict as JSON-able data: bytes become lowercase hex."""
    message = MESSAGE_BY_NAME[name]
    out = _json_walk(message["fields"], fields, True)
    ext = message.get("ext")
    if ext and ext["name"] in fields:
        out[ext["name"]] = _json_walk(ext["fields"], fields[ext["name"]], True)
    return out


def from_json(name, obj):
    """The inverse of :func:`to_json`."""
    message = MESSAGE_BY_NAME[name]
    out = _json_walk(message["fields"], obj, False)
    ext = message.get("ext")
    if ext and ext["name"] in obj:
        out[ext["name"]] = _json_walk(ext["fields"], obj[ext["name"]], False)
    return out


# ACK deadlines and re-send budgets of every command (appendix protocol §3.4, FX-A3).
ACK_RULES = {m["name"]: m["ack"] for m in MESSAGES if "ack" in m}


def ack_deadline_ms(name, fields=None):
    """The ACK deadline of command ``name`` in ms (PASSTHROUGH: its own ``timeout_ms`` + 100)."""
    rule = ACK_RULES.get(name)
    if rule is None:
        return None
    deadline = rule["deadline_ms"]
    if "plus_field" in rule:
        deadline += (fields or {})[rule["plus_field"]]
    return deadline
