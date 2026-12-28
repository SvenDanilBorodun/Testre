# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board protocol and the arm-link IPC, as data: the ONE source of the wire.

``render.py`` turns this module into the C codec (``native/firmware/core/generated``),
the Python codec (``edubotics_boardproto/_generated.py``, ``codes.py``) and the shared
vectors (``vectors/codec_v0.json``). Nothing here is executed on the wire; every
consumer reads the rendered artefacts. Spec: ``SPEC-B-appendix-protocol.md`` §1–§4.

Layout rules the renderer enforces: little-endian; every field before a variable
element sits at a fixed offset; at most one variable element (``var`` or ``tail``)
and it is last; an extensible message (size kind ``E``) may carry one optional
trailing ``ext`` group; board-family messages carry no floating-point field.

Version: ``BP_PROTOCOL_VERSION`` is the version under development and stays unfrozen
until ``FROZEN-<v>.json`` exists (B18). It is 1, never 0, because HELLO_ACK's
``proto_accepted`` 0 means "refused": a version-0 session could not be told from a
refusal. The bootstrap layouts are frozen on their own (``FROZEN-BOOTSTRAP.json``).
"""

from __future__ import annotations

# ── versions ────────────────────────────────────────────────────────────────
BP_PROTOCOL_VERSION = 1
IPC_VERSION = 1

# ── framing (appendix protocol §1; frozen at B01) ───────────────────────────
FRAMING = {
    "fver": 1,
    "header_size": 6,             # fver u8, type u8, seq u16, len u16
    "crc_size": 4,                # CRC-32/ISO-HDLC over header ‖ payload, little-endian
    "crc_poly_reflected": 0xEDB88320,
    "crc_init": 0xFFFFFFFF,
    "crc_xorout": 0xFFFFFFFF,
    "delimiter": 0x00,
    "cobs": "shortest",           # a final 254-byte block ends the frame; no empty block after it
    "max_payload": 1024,          # BP_MAX_PAYLOAD (serial link only)
    "max_encoded": 1100,          # BP_MAX_ENCODED (stream decoder buffer)
}

IPC_FRAMING = {
    "fver": 1,
    "header_size": 8,             # fver u8, type u8, seq u16, len u32
    "crc_size": 4,
    "max_payload": 1048576,       # IPC_MAX_PAYLOAD (1 MiB)
}

# Why a frame or a payload is dropped. The numbers are shared by both codecs.
FRAME_REJECTS = {
    "cobs": 1,       # COBS error (a zero inside, a block past the end, a non-canonical end)
    "short": 2,      # decoded length < header + CRC
    "length": 3,     # len ≠ decoded − header − CRC
    "too_long": 4,   # len > the link's maximum payload
    "crc": 5,        # CRC mismatch
    "fver": 6,       # framing version ≠ 1
    "overflow": 7,   # the stream decoder's buffer overflowed before a delimiter
}

MESSAGE_REJECTS = {
    "unknown_type": 1,   # no message has this id
    "bad_length": 2,     # strict size, extensible minimum or a variable element's length
    "bad_value": 3,      # a constant, a count outside its bounds, an offset not on its grid
}


# ── field constructors ──────────────────────────────────────────────────────
def f(name, ctype, count=None, *, const=None, multiple_of=None, nonzero=False):
    """A scalar (``count`` None) or a fixed array of scalars; ``nonzero``: 0 is refused (bad_value)."""
    field = {"name": name, "kind": "scalar" if count is None else "array", "type": ctype}
    if count is not None:
        field["count"] = count
    if const is not None:
        field["const"] = const
    if multiple_of is not None:
        field["multiple_of"] = multiple_of
    if nonzero:
        field["nonzero"] = True
    return field


def chars(name, count=None, *, const=None):
    """Fixed ASCII text, NUL-padded on the wire, trailing NULs stripped on decode (no count: a var element)."""
    field = {"name": name, "kind": "char"}
    if count is not None:
        field["count"] = count
    if const is not None:
        field["const"] = const
    return field


def raw(name, count=None):
    """A fixed byte string (a MAC, a hash, a nonce, a signature; no count: a var element)."""
    field = {"name": name, "kind": "bytes"}
    if count is not None:
        field["count"] = count
    return field


def group(name, count, fields):
    """A fixed number of records (``count`` None: the record of a var element)."""
    field = {"name": name, "kind": "group", "fields": fields}
    if count is not None:
        field["count"] = count
    return field


def var(name, count_field, lo, hi, elem):
    """The variable element: ``count_field`` (an earlier field) holds its length in elements."""
    return {"name": name, "kind": "var", "count_field": count_field, "min": lo, "max": hi, "elem": elem}


def tail(name):
    """The rest of the payload, opaque to the codec (IPC only)."""
    return {"name": name, "kind": "tail"}


def ack(cls, deadline_ms, patience=2, plus_field=None):
    """How long a command's ACK is waited for (appendix protocol §3.4, FX-A3): after ``deadline_ms`` the command is sent again, each
    next wait is twice the last, and after ``patience`` times ``deadline_ms`` it is given up."""
    rule = {"class": cls, "deadline_ms": deadline_ms, "patience": patience}
    if plus_field is not None:
        rule["plus_field"] = plus_field
    return rule


# RAM-only commands: sent at 0, 100, 300 and 700 ms, given up after 1 s, T_LINK_US: a board that has heard nothing for that long
# has stopped the arm by itself. Ever more rarely, since on a line that stands still every copy waits and arrives at once.
RAM = ack("ram", 100, patience=10)
# The two commands that check a signature. Under QEMU 1.0 to 1.9 s for a whole image (2.6 s at load 60) and 0.5 to 0.7 s for
# the gate; nobody has timed the chip (native/bench/unmeasured.json).
END_DEADLINE_MS = 5000
UNLOCK_DEADLINE_MS = 3000


def msg(type_id, name, direction, size, fields, *, ext=None, ack_rule=None, frozen="B18"):
    message = {"id": type_id, "name": name, "dir": direction, "size": size, "fields": fields, "frozen": frozen}
    if ext is not None:
        message["ext"] = ext
    if ack_rule is not None:
        message["ack"] = ack_rule
    return message


def cmd_id():
    """The command id a board message echoes (ACK, EVENT, a reply): 0 where it answers no command."""
    return f("cmd_id", "u32")


def command_id():
    """The command id a host sends: never 0 (appendix protocol §2 "cmd_id u32 ≠ 0"; FW-5) — both codecs
    refuse 0 as bad_value, so no command is ACKed and never run."""
    return f("cmd_id", "u32", nonzero=True)


def stops():
    """The board's count of its own stops: every latch it sets moves it, also one that is set already, and a start begins at its
    random boot_id. STATE tells it, and whoever gives power or motion or clears a latch names the number of the reading it
    judged. Another number, and the board does nothing (`stopped_since`; appendix protocol §2). 0 is nobody's number."""
    return f("stops", "u32")


SIX = 6                           # servos per arm; joint order joint1..joint5, claw

# ── messages ────────────────────────────────────────────────────────────────
MESSAGES = [
    # §3.1 bootstrap (frozen at B01)
    msg(0x01, "PROBE", "H2B", "F", [chars("magic", 4, const="EDBP")], frozen="B01"),
    msg(0x41, "PROBE_ACK", "B2H", "F", [
        chars("magic", 4, const="EDBA"),
        f("board_kind", "u8"),
        f("proto_min", "u8"),
        f("proto_max", "u8"),
        f("variant", "u8"),
        f("build_number", "u32"),
        raw("mac", 6),
    ], frozen="B01"),
    msg(0x02, "HELLO", "H2B", "F", [
        f("proto", "u8"),
        f("host_kind", "u8"),
        f("session_nonce", "u32"),
    ], frozen="B01"),
    msg(0x42, "HELLO_ACK", "B2H", "E", [
        f("proto_accepted", "u8"),
        f("refuse_code", "u16"),
        f("session_nonce", "u32"),
        f("variant", "u8"),
        chars("fw_version", 16),
        raw("git_sha", 20),
        f("build_number", "u32"),
        f("chip_rev", "u16"),
        raw("mac", 6),
        f("reset_reason", "u8"),
        f("boot_count", "u32"),
        f("uptime_ms", "u32"),
        f("ota_state", "u8"),
        f("kernel_state", "u8"),
        f("torque_mask", "u8"),
        f("probe_code", "u16"),
        f("seen_ids", "u32"),
        f("n_servos", "u8"),
        group("servos", SIX, [
            f("id", "u8"),
            f("present", "u8"),
            f("model", "u16"),
            f("fw_major", "u8"),
            f("fw_minor", "u8"),
            f("angular_resolution", "u8"),
            f("fp_code", "u16"),
            f("fp_register", "u8"),
            f("fp_read", "u16"),
            f("fp_expected", "u16"),
        ]),
        f("boot_id", "u32"),
        raw("schema_hash", 8),
        f("features", "u32"),
    ], frozen="B01"),
    msg(0x03, "HEARTBEAT", "H2B", "F", [f("session_nonce", "u32")], frozen="B01"),
    msg(0x45, "ACK", "B2H", "F", [cmd_id(), f("result", "u16"), f("detail", "u16")], frozen="B01"),
    msg(0x4F, "ERROR", "B2H", "F", [
        f("code", "u16"),
        f("related_type", "u8"),
        f("reserved", "u8"),
        f("related_cmd_id", "u32"),
    ], frozen="B01"),

    # §3.2 torque and motion
    msg(0x04, "ENERGISE", "H2B", "F", [command_id(), stops()], ack_rule=RAM),
    msg(0x05, "TORQUE_OFF", "H2B", "F", [command_id(), f("mask", "u8"), f("reserved", "u8")], ack_rule=RAM),
    msg(0x07, "TRAJ", "H2B", "V", [
        command_id(),
        stops(),
        f("flags", "u8"),
        f("purpose", "u8"),
        f("start_at_us", "u64"),
        f("n", "u16"),
        var("points", "n", 1, 60, group("point", None, [f("t_us", "u32"), f("tick", "i16", SIX)])),
    ], ack_rule=RAM),
    msg(0x08, "SETPOINT", "H2B", "F", [
        f("seq", "u32"),
        f("tick", "i16", SIX),
        f("v_ff", "i16", SIX),
        f("span_us", "u32"),
    ]),
    msg(0x09, "MODE", "H2B", "F", [command_id(), stops(), f("mode", "u8"), f("reserved", "u8")], ack_rule=RAM),
    msg(0x0A, "STOP", "H2B", "F", [command_id(), f("kind", "u8"), f("reserved", "u8")], ack_rule=RAM),
    msg(0x0B, "CLEAR_LATCH", "H2B", "F", [command_id(), stops(), f("mask", "u16")], ack_rule=RAM),
    msg(0x0C, "CONFIG", "H2B", "F", [
        command_id(), f("key", "u8"), f("reserved", "u8"), f("value", "i32"),
    ], ack_rule=RAM),

    # §3.3 board → host stream
    msg(0x43, "STATE", "B2H", "E", [
        f("board_us", "u64"),
        f("cycle", "u32"),
        f("kernel_state", "u8"),
        f("mode", "u8"),
        f("torque_mask", "u8"),
        f("latch_mask", "u16"),
        stops(),
        f("flags", "u8"),
        f("missed_mask", "u8"),
        f("last_cmd_id", "u32"),
        f("queue_free", "u16"),
        f("horizon_us", "u32"),
        f("pos", "i16", SIX),
        f("vel", "i16", SIX),
        f("load", "i16", SIX),
        f("goal", "i16", SIX),
        f("status", "u8", SIX),
    ], ext={"name": "onboard", "fields": [          # only with BP_FEATURE_ONBOARD_TELEOP (O8)
        f("leader_ok_mask", "u8"),
        f("leader_pos", "i16", SIX),
        f("action_tick", "i16", SIX),
    ]}),
    msg(0x44, "HEALTH", "B2H", "E", [
        f("board_us", "u64"),
        group("servos", SIX, [
            f("voltage_dv", "u8"),
            f("temp_c", "u8"),
            f("current_raw", "u16"),
            f("status", "u8"),
            f("torque_enable", "u8"),
            f("age_cycles", "u16"),
        ]),
        f("rx_bad_frames", "u16"),
        f("bus_corrupt", "u16"),
        f("bus_missed", "u16"),
        f("cycle_overruns", "u16"),
        f("max_cycle_us", "u16"),
    ]),
    # EVENT collision (110, B16), protocol 1's layout (frozen with the rest at B18): joint_mask = the joints that
    # tripped; data[0] = r1 | r2 << 16, data[1] = r3 | r4 << 16, data[2] = r5 — the residual of each joint 1–5 in
    # load units, rounded half away from zero, held in a signed 16-bit half, 0 for a joint not judged —; data[3] =
    # the joints the overload status bit tripped (reference/collision.py: event_data, event_residuals).
    msg(0x46, "EVENT", "B2H", "E", [
        f("board_us", "u64"),
        f("code", "u16"),
        cmd_id(),
        f("joint_mask", "u8"),
        f("reserved", "u8"),
        f("data", "i32", 4),
    ]),
    # Owner decision D6: the arm spec this firmware was built with (render.py's arm_spec_hash), sent right
    # after every accepted HELLO_ACK of a session that is not update-only (after EVENT boot when that is
    # sent); the arm link refuses a board whose value is not its own. Not a bootstrap message.
    msg(0x48, "ARM_SPEC", "B2H", "F", [raw("arm_spec_hash", 8)]),
    msg(0x47, "LOG", "B2H", "V", [
        f("level", "u8"),
        f("len", "u8"),
        var("text", "len", 0, 200, chars("char")),
    ]),

    # §3.5 provisioning passthrough
    msg(0x10, "PROV_CHALLENGE", "H2B", "F", [command_id()], ack_rule=ack("flash", 1000)),
    msg(0x50, "PROV_CHALLENGE_ACK", "B2H", "F", [
        cmd_id(), raw("nonce", 32), raw("mac", 6), f("counter", "u32"), f("expires_in_ms", "u16"),
    ]),
    msg(0x11, "PROV_UNLOCK", "H2B", "F", [command_id(), raw("sig", 64)], ack_rule=ack("flash", UNLOCK_DEADLINE_MS)),
    msg(0x12, "PASSTHROUGH", "H2B", "V", [
        command_id(),
        f("timeout_ms", "u16"),
        f("expected_replies", "u8"),
        f("pkt_len", "u8"),
        var("pkt", "pkt_len", 0, 250, raw("byte")),
    ], ack_rule=ack("passthrough", 100, plus_field="timeout_ms")),
    msg(0x52, "PASSTHROUGH_REPLY", "B2H", "V", [
        cmd_id(),
        f("n_replies", "u8"),
        f("reserved", "u8"),
        f("total_len", "u16"),
        var("bytes", "total_len", 0, 600, raw("byte")),
    ]),
    msg(0x13, "PASSTHROUGH_END", "H2B", "F", [command_id()], ack_rule=RAM),

    # §3.6 update (frozen after the P7 bench, B10)
    msg(0x20, "DFU_BEGIN", "H2B", "F", [
        command_id(), f("size", "u32"), raw("sha256", 32), f("build_number", "u32"),
    ], ack_rule=ack("flash", 5000), frozen="P7"),
    msg(0x21, "DFU_DATA", "H2B", "V", [
        command_id(),
        f("offset", "u32", multiple_of=512),
        f("len", "u16"),
        var("data", "len", 1, 512, raw("byte")),
    ], ack_rule=ack("flash", 2000), frozen="P7"),     # the first chunk erases two sectors, 400 ms each by the datasheet
    msg(0x22, "DFU_END", "H2B", "F", [command_id()], ack_rule=ack("flash", END_DEADLINE_MS), frozen="P7"),
    # an image on trial is let go in the flash before the ACK (core/dfu.h, bp_dfu_let_go)
    msg(0x23, "REBOOT", "H2B", "F", [command_id()], ack_rule=ack("flash", 1000), frozen="P7"),
    msg(0x24, "DFU_CONFIRM", "H2B", "F", [command_id(), f("build_number", "u32")],
        ack_rule=ack("flash", 1000), frozen="P7"),

    # §3.7 diagnostics
    msg(0x30, "DIAG_BUS_TIMING", "H2B", "F", [
        command_id(), f("shape", "u8"), f("reserved", "u8"), f("cycles", "u16"), f("period_us", "u32"),
    ], ack_rule=RAM),
    msg(0x53, "DIAG_RESULT", "B2H", "F", [
        cmd_id(),
        f("shape", "u8"),
        f("reserved", "u8"),
        f("n", "u16"),
        f("hist", "u16", 32),
        f("p50_us", "u32"),
        f("p99_us", "u32"),
        f("max_us", "u32"),
        f("missed", "u32"),
        f("corrupt", "u32"),
        f("t_first_byte_median_us", "u16", SIX),
    ]),
    msg(0x31, "DIAG_ECHO", "H2B", "V", [
        command_id(), f("len", "u8"), var("data", "len", 0, 64, raw("byte")),
    ], ack_rule=RAM),
    msg(0x54, "DIAG_ECHO_REPLY", "B2H", "V", [
        cmd_id(), f("len", "u8"), var("data", "len", 0, 64, raw("byte")),
    ]),
    msg(0x33, "DIAG_STATE_RING", "H2B", "F", [
        command_id(), f("from_index", "u16"), f("count", "u16"),
    ], ack_rule=RAM),
    msg(0x55, "DIAG_STATE_RING_ITEM", "B2H", "F", [
        cmd_id(),
        f("index", "u16"),
        f("board_us", "u64"),
        f("kernel_state", "u8"),
        f("mode", "u8"),
        f("latch_mask", "u16"),
        f("torque_mask", "u8"),
        f("pos", "i16", SIX),
        f("goal", "i16", SIX),
    ]),
    # only the bench image sends it, one behind each cycle's STATE; current: register 69 with its sign, arm_spec.CURRENT_UNREAD
    # for a servo the read of all six lost
    msg(0x56, "DIAG_CURRENTS", "B2H", "F", [
        f("board_us", "u64"),
        f("cycle", "u32"),
        f("current", "i16", SIX),
    ]),

    # §3.8 IPC family (engine ⇄ arm link; never on the serial link)
    msg(0x80, "I_HELLO", "E2A", "F", [f("ipc_version", "u16"), f("engine_pid", "u32")]),
    msg(0x81, "I_HELLO_ACK", "A2E", "F", [f("ipc_version", "u16"), chars("armlink_version", 16)]),
    msg(0x82, "I_HEARTBEAT", "E2A", "F", [f("seq", "u32"), f("sensor_age_ms", "u16")]),
    msg(0x83, "I_REQUEST", "E2A", "V", [f("req", "u32"), f("op", "u8"), tail("op_payload")]),
    msg(0x84, "I_SETPOINT", "E2A", "F", [
        f("seq", "u32"), f("q", "f64", SIX), f("v_ff", "f64", SIX), f("span_us", "u32"),
    ]),
    msg(0x85, "I_REPLY", "A2E", "V", [
        f("req", "u32"), f("code", "u16"), f("detail", "u16"), tail("op_payload"),
    ]),
    msg(0x86, "I_FOLLOWER", "A2E", "F", [
        f("board_us", "u64"),
        f("arrival_mono_ns", "u64"),
        f("boot_id", "u32"),
        f("cycle", "u32"),
        f("kernel_state", "u8"),
        f("mode", "u8"),
        f("torque_mask", "u8"),
        f("latch_mask", "u16"),
        stops(),
        f("flags", "u8"),
        f("missed_mask", "u8"),
        f("last_cmd_id", "u32"),
        f("queue_free", "u16"),
        f("q", "f64", SIX),
        f("dq", "f64", SIX),
        f("load_frac", "f32", SIX),
        f("goal_tick", "i16", SIX),
        f("goal_q", "f64", SIX),
        f("status", "u8", SIX),
    ]),
    msg(0x87, "I_LEADER", "A2E", "F", [
        f("request_mono_ns", "u64"),
        f("arrival_mono_ns", "u64"),
        f("seq", "u32"),
        f("ok_mask", "u8"),
        f("leader_tick", "i16", SIX),
        f("action_q", "f64", SIX),
        f("status", "u8", SIX),
    ]),
    msg(0x88, "I_HEALTH", "A2E", "F", [
        f("board_us", "u64"),
        group("servos", SIX, [
            f("voltage_dv", "u8"),
            f("temp_c", "u8"),
            f("current_raw", "u16"),
            f("status", "u8"),
            f("torque_enable", "u8"),
            f("age_cycles", "u16"),
        ]),
        f("rx_bad_frames", "u16"),
        f("bus_corrupt", "u16"),
        f("bus_missed", "u16"),
        f("cycle_overruns", "u16"),
        f("max_cycle_us", "u16"),
        f("arrival_mono_ns", "u64"),
        f("partial_samples", "u16"),
        f("ipc_dropped", "u16"),
    ]),
    msg(0x89, "I_EVENT", "A2E", "F", [
        f("board_us", "u64"),
        f("arrival_mono_ns", "u64"),
        f("code", "u16"),
        f("source", "u8"),
        f("joint_mask", "u8"),
        cmd_id(),
        f("data", "i32", 4),
    ]),
    msg(0x8A, "I_LINK_STATE", "A2E", "F", [f("follower", "u8"), f("leader", "u8"), f("code", "u16")]),
    msg(0x8B, "I_TELEOP_STATE", "A2E", "F", [f("state", "u8"), f("code", "u16")]),
    msg(0x8C, "I_CURRENTS", "A2E", "F", [          # DIAG_CURRENTS, passed on
        f("board_us", "u64"),
        f("arrival_mono_ns", "u64"),
        f("cycle", "u32"),
        f("current", "i16", SIX),
    ]),
]

# Ids and codes that were used once and are never reused.
RETIRED_MESSAGES = {0x32: "DIAG_DAMP"}
RETIRED_CODES = {120: "idle_release", 214: "lock"}

# ── enumerations carried by message fields ─────────────────────────────────
ENUMS = {
    "board_kind": {"hat_a": 1},
    "variant": {"prod": 1, "bench": 2, "diag": 3},
    "host_kind": {"armlink": 1, "provisioning": 2, "bench": 3, "update_only": 4},
    "ota_state": {"valid": 0, "pending_verify": 1, "rolled_back": 2},
    "traj_purpose": {"program": 0, "sync_glide": 1, "recovery": 2, "jog": 3, "replay": 4, "home": 5, "rest": 6},
    "mode": {"hold": 0, "teleop": 1, "setpoint": 2, "teleop_onboard": 3},
    "stop_kind": {"path_decel": 0, "hold_commanded": 1, "hold_measured": 2},
    "config_key": {"collision_scope_add": 1, "link_timeout_ms": 2, "teleop_timeout_ms": 3, "tracker_scale_pct": 4},
    # HELLO_ACK / STATE / DIAG_STATE_RING_ITEM `kernel_state` (appendix protocol §5.1, in its order; B08).
    "kernel_state": {"boot_probing": 0, "bus_silent": 1, "provision_fault": 2, "limp": 3, "hold": 4,
                     "mixed_torque": 5, "moving": 6, "stopping": 7, "teleop": 8, "setpoint": 9,
                     "passthrough": 10, "update": 11},
    # EVENT setpoint_refused data[0]: the rule a refused SETPOINT failed (§5.4 R0–R4; 5 = outside mode
    # TELEOP/SETPOINT). data[1] = frames refused since the previous event; for rule 5, data[2] = the
    # refusal code (`latched` when a latch ended or blocks the mode, else `bad_mode`).
    "setpoint_rule": {"r0": 0, "r1": 1, "r2": 2, "r3": 3, "r4": 4, "outside_mode": 5},
    # EVENT health_warn data[0] (main spec §8.4); data[1] = the reading (°C, raw current, 0.1 V).
    "health_warn_kind": {"temperature": 1, "current": 2, "voltage": 3},
    "diag_shape": {"sr56x6": 1, "sr56x15": 2, "health_one": 3, "sr_sw": 4, "sr15_sw": 5},
    "link_state": {"absent": 0, "connecting": 1, "ok": 2, "lost": 3},
    "teleop_state": {"off": 0, "prepared": 1, "on": 2, "lost": 3},
    "event_source": {"board": 1, "armlink": 2},
    # I_REQUEST.op, in the order of appendix protocol §3.8 (defined here, frozen at B18).
    "ipc_op": {
        "energise": 1, "torque_off": 2, "traj": 3, "mode": 4, "stop": 5, "clear_latch": 6, "config": 7,
        "teleop_prepare": 8, "teleop_on": 9, "teleop_off": 10, "fw_info": 11, "fw_update_begin": 12,
        "fw_update_data": 13, "fw_update_end": 14, "fw_update_confirm": 15, "read_state_ring": 16,
        "shutdown": 17,
    },
}

# Bit numbers inside bit-field fields.
BITS = {
    "features": {"tracker": 0, "onboard_teleop": 1},                  # HELLO_ACK.features
    "traj_flags": {"from_current": 0, "append": 1},                    # TRAJ.flags (0 = JUMP)
    "state_flags": {"bus_fault": 0, "executing": 1, "detector_armed": 2, "link_ok": 3, "probe_ok": 4,
                    "stop_key_down": 5},                               # STATE.flags
    # STATE / DIAG_STATE_RING_ITEM `latch_mask`, CLEAR_LATCH `mask` (appendix protocol §5.1; B08).
    "latch": {"collision": 0, "link_lost": 1, "teleop_lost": 2, "setpoint_lost": 3, "tracking_stop": 4,
              "bus_fault": 5, "servo_torque_lost": 6, "runaway": 7, "restart_hold": 8, "stop_key": 9,
              "idle_torque_off": 10},
    # CONFIG key 1 COLLISION_SCOPE_ADD `value`: the modes added to the collision stop's scope (B16 arms it).
    "collision_scope": {"setpoint": 0, "program": 1},
}

# ── codes (appendix protocol §4.1; u16, the names are the stable contract) ─
CODE_KINDS = {
    "refusal": (1, 49),      # ACK result / I_REPLY code
    "armlink": (50, 99),     # arm-link refusals
    "event": (100, 199),     # EVENT / I_EVENT code
    "probe": (200, 219),     # probe sub-codes (fp_code, probe_code)
}

# Codes never shown to anybody: no sentence, the lint exempts exactly these (FX-G5).
NOT_DISPLAYED = frozenset({
    "empty_trajectory", "traj_done", "stop_done", "probe_result", "boot", "leader_ok", "ipc_overflow", "ok",
})

CODES = [
    # refusals 1–49
    (1, "torque_off"), (2, "bus_fault"), (3, "bad_mode"), (4, "out_of_window"), (5, "time_order"),
    (6, "queue_full"), (7, "collision_latched"), (8, "latched"), (9, "edge"), (10, "read"),
    (11, "wrongway"), (12, "read_after_energise"), (13, "provision_fault"), (14, "not_probed"),
    (15, "not_limp"), (16, "not_unlocked"), (17, "bad_signature"), (18, "downgrade"), (19, "busy"),
    (20, "session"), (21, "config_loosen"), (22, "bad_length"), (23, "unknown_type"), (24, "dfu_state"),
    (25, "dfu_sha_mismatch"), (26, "dfu_signature"), (27, "dfu_offset"), (28, "passthrough_forbidden"),
    (29, "not_in_variant"), (30, "executing"), (31, "app_too_old"), (32, "firmware_too_old"),
    (33, "torque_off_failed"), (34, "link_stale"), (35, "stop_key_held"), (36, "dfu_rejected"),
    (37, "wrong_variant"), (38, "update_only_session"), (39, "challenge_expired"), (40, "dfu_unconfirmed"),
    (41, "dfu_image"), (42, "dfu_flash"), (43, "stopped_since"),
    # arm-link refusals 50–99
    (50, "non_finite"), (51, "teleop_not_synced"), (52, "leader_absent"), (53, "leader_fingerprint"),
    (54, "leader_torqued"), (55, "engine_silent"), (56, "port_busy"), (57, "no_board"),
    (58, "multiple_followers"), (59, "follower_on_leader_port"), (60, "leader_on_follower_bus"),
    (61, "board_bus_silent"), (62, "unconverted_follower"), (63, "bench_firmware"), (64, "ipc_version"),
    (65, "teleop_prepare_stale"), (66, "unknown_joints"), (67, "empty_trajectory"), (68, "time_range"),
    (69, "armlink_gone"), (70, "schema_mismatch"), (71, "traj_too_large"), (72, "leader_out_of_range"),
    (73, "port_silent"), (74, "arm_spec_missing"), (75, "fw_silent"), (76, "fw_arm_silent"),
    # events 100–199
    (100, "boot"), (101, "traj_done"), (102, "stop_done"), (103, "link_lost"), (104, "teleop_lost"),
    (105, "setpoint_lost"), (106, "bus_fault_latched"), (107, "bus_ok"), (108, "servo_torque_lost"),
    (109, "servo_torque_unexpected"), (110, "collision"), (111, "runaway_torque_off"),
    (112, "tracking_stop"), (113, "status_bits"), (114, "health_warn"), (115, "probe_result"),
    (116, "fw_note"), (117, "setpoint_refused"), (118, "leader_lost"), (119, "leader_ok"),
    (121, "stop_key"), (122, "idle_torque_off"), (123, "restart_hold"), (124, "dfu_aborted"),
    (125, "ipc_overflow"), (126, "traj_aborted"),
    # probe sub-codes 200–219
    (200, "ok"), (201, "missing"), (202, "model"), (203, "read_failed"), (204, "mode"), (205, "phase"),
    (206, "window"), (207, "band"), (208, "edge_at_boot"), (209, "max_torque"),
    (210, "protection_current"), (211, "overload_torque"), (212, "return_delay"), (213, "response_level"),
    (215, "all_silent"), (216, "leader_ids_present"), (217, "extra_ids_present"), (218, "torque_limit_ram"),
]

# The ACK result of a command that was applied.
RESULT_OK = 0
