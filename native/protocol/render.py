#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Render every generated artefact of the board protocol from ``bp_schema.py``.

    python3 native/protocol/render.py            # write the generated files
    python3 native/protocol/render.py --check    # exit 1 on any drift (and on a frozen-layout change)
    python3 native/protocol/render.py --freeze-bootstrap   # write FROZEN-BOOTSTRAP.json once

Outputs (each with a "GENERATED — do not edit" notice):
  native/firmware/core/generated/{bp_msgs.h, bp_msgs.c, bp_codes.h}   the C codec
  native/firmware/host/generated/{bp_flat.h, bp_flat.c}             host-only dump of a decoded message
  native/protocol/edubotics_boardproto/{_generated.py, codes.py}    the Python codec
  native/protocol/vectors/codec_v0.json                             the shared vectors
  native/firmware/core/generated/bp_arm_spec.h                      the arm spec for the firmware (B07a)
  native/protocol/edubotics_boardproto/arm_spec_gen.py              the arm spec for the app (B07a)
  native/protocol/vectors/guards/*.json                             the guard vectors (gen_guard_vectors.py)
  native/protocol/vectors/executor/*.json                           the kernel vectors (gen_kernel_vectors.py, B08)
  native/protocol/vectors/collision/*.json                          the collision stop's (gen_collision_vectors.py, B16)

The arm spec comes from ``arm_spec.py`` and the guard vectors from today's driver through
``vectors/gen_guard_vectors.py``; ``render_all`` keeps returning the protocol's own artefacts and
``generated_files`` returns these, so ``--check`` (``drift``) covers both.

The vectors' bytes come from this file's own straightforward encoder (``_oracle_*``),
never from the generated codecs, so the codec tests compare two implementations.
Stdlib only.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import struct
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))

OUT_BP_MSGS_H = "native/firmware/core/generated/bp_msgs.h"
OUT_BP_MSGS_C = "native/firmware/core/generated/bp_msgs.c"
OUT_BP_CODES_H = "native/firmware/core/generated/bp_codes.h"
OUT_FLAT_H = "native/firmware/host/generated/bp_flat.h"
OUT_FLAT_C = "native/firmware/host/generated/bp_flat.c"
OUT_PY_CODEC = "native/protocol/edubotics_boardproto/_generated.py"
OUT_PY_CODES = "native/protocol/edubotics_boardproto/codes.py"
OUT_VECTORS = "native/protocol/vectors/codec_v0.json"
FROZEN_BOOTSTRAP = "native/protocol/FROZEN-BOOTSTRAP.json"
OUT_ARM_SPEC_H = "native/firmware/core/generated/bp_arm_spec.h"
OUT_ARM_SPEC_PY = "native/protocol/edubotics_boardproto/arm_spec_gen.py"

HEADER_LINES = [
    "Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.",
    "",
    "Proprietary and confidential. Licensed under the EduBotics End-User",
    "Licence Agreement; see LICENSE at the repository root.",
    "",
    "GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py;",
    "change the schema and run render.py (render.py --check fails on any drift).",
]

# type: (struct code, size, min, max, C type)
SCALARS = {
    "u8": ("B", 1, 0, 0xFF, "uint8_t"),
    "i8": ("b", 1, -0x80, 0x7F, "int8_t"),
    "u16": ("H", 2, 0, 0xFFFF, "uint16_t"),
    "i16": ("h", 2, -0x8000, 0x7FFF, "int16_t"),
    "u32": ("I", 4, 0, 0xFFFFFFFF, "uint32_t"),
    "i32": ("i", 4, -0x80000000, 0x7FFFFFFF, "int32_t"),
    "u64": ("Q", 8, 0, 0xFFFFFFFFFFFFFFFF, "uint64_t"),
    "i64": ("q", 8, -0x8000000000000000, 0x7FFFFFFFFFFFFFFF, "int64_t"),
    "f32": ("f", 4, None, None, "float"),
    "f64": ("d", 8, None, None, "double"),
}
FLOATS = ("f32", "f64")


# ════════════════════════════════════════════════════════════════════════════
# schema loading and validation
# ════════════════════════════════════════════════════════════════════════════
def load_module(path=None):
    """Import ``bp_schema.py`` (or another file of the same shape) as a fresh module."""
    path = path or os.path.join(HERE, "bp_schema.py")
    spec = importlib.util.spec_from_file_location("_bp_schema_render", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def schema_data(module):
    """The schema as plain data: what the hash covers and every renderer reads."""
    codes = []
    for value, name in module.CODES:
        kind = next(k for k, (lo, hi) in module.CODE_KINDS.items() if lo <= value <= hi)
        displayed = name not in module.NOT_DISPLAYED
        codes.append({"value": value, "name": name, "kind": kind, "displayed": displayed,
                      "sentence_key": name if displayed else None})
    return {
        "bp_protocol_version": module.BP_PROTOCOL_VERSION,
        "ipc_version": module.IPC_VERSION,
        "framing": copy.deepcopy(module.FRAMING),
        "ipc_framing": copy.deepcopy(module.IPC_FRAMING),
        "frame_rejects": copy.deepcopy(module.FRAME_REJECTS),
        "message_rejects": copy.deepcopy(module.MESSAGE_REJECTS),
        "messages": sorted(copy.deepcopy(module.MESSAGES), key=lambda m: m["id"]),
        "retired_messages": {str(k): v for k, v in sorted(module.RETIRED_MESSAGES.items())},
        "retired_codes": {str(k): v for k, v in sorted(module.RETIRED_CODES.items())},
        "enums": copy.deepcopy(module.ENUMS),
        "bits": copy.deepcopy(module.BITS),
        "code_kinds": {k: list(v) for k, v in module.CODE_KINDS.items()},
        "codes": codes,
        "result_ok": module.RESULT_OK,
    }


def canonical(data) -> bytes:
    """The canonical rendering of the schema: independent of the source text's layout."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def frozen_path(version):
    return os.path.join(REPO, "native", "protocol", f"FROZEN-{version}.json")


def is_frozen(data) -> bool:
    """A protocol version is frozen once its ``FROZEN-<version>.json`` exists (B18)."""
    return os.path.exists(frozen_path(data["bp_protocol_version"]))


def schema_hash(data) -> bytes:
    """``schema_hash u8[8]``: a frozen version hashes its FROZEN file, the dev version the canonical schema."""
    path = frozen_path(data["bp_protocol_version"])
    if os.path.exists(path):
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).digest()[:8]
    return hashlib.sha256(canonical(data)).digest()[:8]


def field_size(field):
    kind = field["kind"]
    if kind == "scalar":
        return SCALARS[field["type"]][1]
    if kind == "array":
        return SCALARS[field["type"]][1] * field["count"]
    if kind in ("char", "bytes"):
        return field["count"]
    if kind == "group":
        return field["count"] * record_size(field["fields"])
    raise ValueError(f"no fixed size for {kind}")


def record_size(fields):
    return sum(field_size(f) for f in fields)


def elem_size(var_field):
    elem = var_field["elem"]
    if elem["kind"] in ("char", "bytes"):
        return 1
    return record_size(elem["fields"])


def split(message):
    """(prefix fields, the variable element or None)."""
    fields = message["fields"]
    if fields and fields[-1]["kind"] in ("var", "tail"):
        return fields[:-1], fields[-1]
    return fields, None


def family(message):
    return "board" if message["id"] < 0x80 else "ipc"


def _check_field(field, board, where):
    kind = field["kind"]
    if kind in ("scalar", "array"):
        if field["type"] not in SCALARS:
            raise ValueError(f"{where}: unknown type {field['type']}")
        if board and field["type"] in FLOATS:
            raise ValueError(f"{where}: a board-family message carries no float")
        if kind == "array" and field["count"] < 1:
            raise ValueError(f"{where}: empty array")
    elif kind == "group":
        for sub in field["fields"]:
            if sub["kind"] not in ("scalar", "array", "char", "bytes"):
                raise ValueError(f"{where}.{field['name']}: a record holds fixed fields only")
            _check_field(sub, board, f"{where}.{field['name']}")
    elif kind in ("char", "bytes"):
        if field["count"] < 1:
            raise ValueError(f"{where}: empty text")
    else:
        raise ValueError(f"{where}: {kind} is not a prefix field")
    if "multiple_of" in field and field["type"] not in ("u16", "u32", "u64"):
        raise ValueError(f"{where}: multiple_of on a non-unsigned field")
    if field.get("nonzero") and (kind != "scalar" or field["type"] not in ("u8", "u16", "u32", "u64")):
        raise ValueError(f"{where}: nonzero on a field that is not an unsigned scalar")


def validate(data):
    """Refuse a schema the codecs could not render faithfully."""
    ids, names = set(), set()
    retired = {int(k) for k in data["retired_messages"]}
    for m in data["messages"]:
        tid, name, direction, size = m["id"], m["name"], m["dir"], m["size"]
        if tid in ids or name in names:
            raise ValueError(f"duplicate message {name} / {tid:#x}")
        ids.add(tid)
        names.add(name)
        if tid in retired:
            raise ValueError(f"{name}: id {tid:#x} is retired")
        board = family(m) == "board"
        expected_dirs = (("H2B",) if tid < 0x40 else ("B2H",)) if board else ("E2A", "A2E")
        if not 0x01 <= tid <= 0xBF or direction not in expected_dirs:
            raise ValueError(f"{name}: id {tid:#x} does not fit direction {direction}")
        prefix, last = split(m)
        seen = []
        for field in prefix:
            _check_field(field, board, name)
            seen.append(field)
        if any(f["kind"] in ("var", "tail") for f in prefix):
            raise ValueError(f"{name}: the variable element must be the last field")
        if last is not None:
            if size != "V":
                raise ValueError(f"{name}: a variable element needs size kind V")
            if last["kind"] == "tail" and board:
                raise ValueError(f"{name}: a board-family message has no opaque tail")
            if last["kind"] == "var":
                counter = next((f for f in seen if f["name"] == last["count_field"]), None)
                if counter is None or counter["kind"] != "scalar" or counter["type"] not in ("u8", "u16"):
                    raise ValueError(f"{name}: the count field must be an earlier u8/u16 scalar")
                if last["max"] > SCALARS[counter["type"]][3] or last["min"] < 0 or last["min"] > last["max"]:
                    raise ValueError(f"{name}: count bounds do not fit the count field")
                elem = last["elem"]
                if elem["kind"] == "group":
                    _check_field(dict(elem, count=1), board, name)
                elif elem["kind"] not in ("char", "bytes"):
                    raise ValueError(f"{name}: unknown element kind")
        elif size not in ("F", "E"):
            raise ValueError(f"{name}: no variable element, so F or E")
        if "ext" in m:
            if size != "E":
                raise ValueError(f"{name}: an extension needs size kind E")
            for field in m["ext"]["fields"]:
                _check_field(field, board, name)
        if board:
            base = record_size(prefix)
            top = base + (last["max"] * elem_size(last) if last is not None else 0)
            top += record_size(m["ext"]["fields"]) if "ext" in m else 0
            if top > data["framing"]["max_payload"]:
                raise ValueError(f"{name}: payload can reach {top} > BP_MAX_PAYLOAD")
        has_cmd = any(f["name"] == "cmd_id" for f in prefix)
        if direction == "H2B" and has_cmd and "ack" not in m:
            raise ValueError(f"{name}: a command without an ACK deadline")
        if "ack" in m and not (direction == "H2B" and has_cmd):
            raise ValueError(f"{name}: an ACK rule on a type without cmd_id")
    seen_values, seen_names = set(), set()
    retired_codes = {int(k) for k in data["retired_codes"]}
    for code in data["codes"]:
        if code["value"] in seen_values or code["name"] in seen_names:
            raise ValueError(f"duplicate code {code}")
        if code["value"] in retired_codes:
            raise ValueError(f"code {code['value']} is retired")
        seen_values.add(code["value"])
        seen_names.add(code["name"])
    return data


def load(module=None):
    module = module or load_module()
    data = validate(schema_data(module))
    missing = set(module.NOT_DISPLAYED) - {c["name"] for c in data["codes"]}
    if missing:
        raise ValueError(f"NOT_DISPLAYED names unknown codes: {sorted(missing)}")
    return data


def size_info(message):
    """(kind, fixed/min/base size, element size or None, ext size or 0)."""
    prefix, last = split(message)
    base = record_size(prefix)
    esize = elem_size(last) if last is not None and last["kind"] == "var" else None
    ext = record_size(message["ext"]["fields"]) if "ext" in message else 0
    return message["size"], base, esize, ext


# ════════════════════════════════════════════════════════════════════════════
# the oracle: a plain serialiser for the vectors (independent of the codecs)
# ════════════════════════════════════════════════════════════════════════════
def _oracle_scalar(ctype, value):
    return struct.pack("<" + SCALARS[ctype][0], value)


def _oracle_field(field, value, out, flat):
    kind = field["kind"]
    if kind == "scalar":
        out += _oracle_scalar(field["type"], value)
        flat.append(_flat_number(field["type"], value))
    elif kind == "array":
        for v in value:
            out += _oracle_scalar(field["type"], v)
            flat.append(_flat_number(field["type"], v))
    elif kind == "char":
        raw = value.encode("latin-1").ljust(field["count"], b"\0")
        out += raw
        flat.extend(str(b) for b in raw)
    elif kind == "bytes":
        out += value
        flat.extend(str(b) for b in value)
    elif kind == "group":
        for record in value:
            for sub in field["fields"]:
                _oracle_field(sub, record[sub["name"]], out, flat)


def _flat_number(ctype, value):
    if ctype == "f32":
        return str(struct.unpack("<I", struct.pack("<f", value))[0])
    if ctype == "f64":
        return str(struct.unpack("<Q", struct.pack("<d", value))[0])
    return str(value)


def oracle_encode(message, fields):
    """(payload bytes, flat text) of a complete field dict (count fields derived)."""
    prefix, last = split(message)
    out, flat = bytearray(), []
    counts = {}
    if last is not None and last["kind"] == "var":
        counts[last["count_field"]] = len(fields[last["name"]])
    for field in prefix:
        value = counts.get(field["name"], fields.get(field["name"]))
        _oracle_field(field, value, out, flat)
    if "ext" in message:
        ext = fields.get(message["ext"]["name"])
        flat.append("1" if ext is not None else "0")
        if ext is not None:
            for field in message["ext"]["fields"]:
                _oracle_field(field, ext[field["name"]], out, flat)
    if last is not None:
        value = fields[last["name"]]
        if last["kind"] == "tail":
            out += value
            flat.extend(str(b) for b in value)
        elif last["elem"]["kind"] == "char":
            raw = value.encode("latin-1")
            out += raw
            flat.extend(str(b) for b in raw)
        elif last["elem"]["kind"] == "bytes":
            out += value
            flat.extend(str(b) for b in value)
        else:
            for record in value:
                for sub in last["elem"]["fields"]:
                    _oracle_field(sub, record[sub["name"]], out, flat)
    return bytes(out), " ".join(flat)


def oracle_cobs(data: bytes) -> bytes:
    """COBS, shortest form: a final full 254-byte block ends the encoding."""
    out = bytearray()
    segments = data.split(b"\0")
    for index, segment in enumerate(segments):
        pos = 0
        while len(segment) - pos >= 254:
            out.append(0xFF)
            out += segment[pos:pos + 254]
            pos += 254
        rest = segment[pos:]
        if index == len(segments) - 1 and not rest and pos > 0:
            break
        out.append(len(rest) + 1)
        out += rest
    return bytes(out)


def oracle_body(type_id, seq, payload, fver=1):
    head = struct.pack("<BBHH", fver, type_id, seq, len(payload)) + payload
    return head + struct.pack("<I", zlib.crc32(head) & 0xFFFFFFFF)


def oracle_frame(type_id, seq, payload):
    return oracle_cobs(oracle_body(type_id, seq, payload)) + b"\0"


def oracle_ipc_body(type_id, seq, payload, fver=1):
    head = struct.pack("<BBHI", fver, type_id, seq, len(payload)) + payload
    return head + struct.pack("<I", zlib.crc32(head) & 0xFFFFFFFF)


# ════════════════════════════════════════════════════════════════════════════
# deterministic values for the vectors
# ════════════════════════════════════════════════════════════════════════════
class SplitMix64:
    def __init__(self, seed):
        self.state = seed & 0xFFFFFFFFFFFFFFFF

    def next(self):
        self.state = (self.state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
        return z ^ (z >> 31)


LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.:"


def _value_scalar(ctype, variant, rng, field):
    _, _, lo, hi, _ = SCALARS[ctype]
    if ctype in FLOATS:
        if variant == "min":
            return 0.0
        if variant == "max":
            return -1.5 if ctype == "f32" else 3.141592653589793
        raw = (rng.next() % 2000001) - 1000000
        value = raw / 1024.0      # exact in both widths
        return value
    if "multiple_of" in field:
        step = field["multiple_of"]
        top = hi - hi % step
        return {"min": 0, "max": top}.get(variant, (rng.next() % (top // step + 1)) * step)
    value = {"min": lo, "max": hi}.get(variant, lo + rng.next() % (hi - lo + 1))
    return 1 if value == 0 and field.get("nonzero") else value  # a command id is never 0 (FW-5)


def _value(field, variant, rng):
    kind = field["kind"]
    if "const" in field:
        return field["const"]
    if kind == "scalar":
        return _value_scalar(field["type"], variant, rng, field)
    if kind == "array":
        return [_value_scalar(field["type"], variant, rng, field) for _ in range(field["count"])]
    if kind == "char":
        n = {"min": 0, "max": field["count"]}.get(variant, rng.next() % (field["count"] + 1))
        return "".join(LETTERS[rng.next() % len(LETTERS)] for _ in range(n))
    if kind == "bytes":
        if variant == "min":
            return bytes(field["count"])
        if variant == "max":
            return b"\xff" * field["count"]
        return bytes(rng.next() & 0xFF for _ in range(field["count"]))
    if kind == "group":
        return [{sub["name"]: _value(sub, variant, rng) for sub in field["fields"]} for _ in range(field["count"])]
    raise ValueError(kind)


def message_values(message, variant, rng, *, var_count=None):
    """A complete field dict of one message for ``variant`` in min / max / mixed."""
    prefix, last = split(message)
    counter = last["count_field"] if last is not None and last["kind"] == "var" else None
    fields = {}
    for field in prefix:
        if field["name"] != counter:
            fields[field["name"]] = _value(field, variant, rng)
    if "ext" in message and variant != "min":
        fields[message["ext"]["name"]] = {f["name"]: _value(f, variant, rng) for f in message["ext"]["fields"]}
    if last is not None:
        if last["kind"] == "tail":
            n = {"min": 0, "max": 64}.get(variant, rng.next() % 33)
            fields[last["name"]] = bytes(((rng.next() & 0xFF) if variant == "mixed" else 0xFF) for _ in range(n))
        else:
            if var_count is None:
                var_count = {"min": last["min"], "max": last["max"]}.get(
                    variant, last["min"] + rng.next() % (last["max"] - last["min"] + 1))
            elem = last["elem"]
            if elem["kind"] == "char":
                fields[last["name"]] = "".join(
                    (LETTERS[rng.next() % len(LETTERS)] if variant == "mixed" else "Z") for _ in range(var_count))
            elif elem["kind"] == "bytes":
                fields[last["name"]] = bytes(
                    ((rng.next() & 0xFF) if variant == "mixed" else (0 if variant == "min" else 0xFF))
                    for _ in range(var_count))
            else:
                fields[last["name"]] = [
                    {sub["name"]: _value(sub, variant, rng) for sub in elem["fields"]} for _ in range(var_count)]
    return fields


def fields_to_json(message, fields):
    """bytes → lowercase hex; everything else as it is."""
    def conv(field_kind, value):
        if field_kind in ("bytes", "tail"):
            return value.hex()
        return value

    def walk(defs, values):
        out = {}
        for field in defs:
            if field["name"] not in values:
                continue
            value = values[field["name"]]
            kind = field["kind"]
            if kind == "group":
                out[field["name"]] = [walk(field["fields"], record) for record in value]
            elif kind == "var":
                elem = field["elem"]
                if elem["kind"] == "group":
                    out[field["name"]] = [walk(elem["fields"], record) for record in value]
                else:
                    out[field["name"]] = conv(elem["kind"], value)
            else:
                out[field["name"]] = conv(kind, value)
        return out

    result = walk(message["fields"], fields)
    if "ext" in message and message["ext"]["name"] in fields:
        result[message["ext"]["name"]] = walk(message["ext"]["fields"], fields[message["ext"]["name"]])
    return result


# ════════════════════════════════════════════════════════════════════════════
# vectors
# ════════════════════════════════════════════════════════════════════════════
CRC_CASES = [
    ("check", b"123456789"),
    ("empty", b""),
    ("one_zero", b"\x00"),
    ("one_ff", b"\xff"),
    ("run_254", bytes((i % 255) + 1 for i in range(254))),
    ("run_255", bytes((i % 255) + 1 for i in range(255))),
    ("run_256", bytes((i % 255) + 1 for i in range(256))),
    ("zeros_600", bytes(600)),
]

COBS_CASES = [
    ("empty", b""),
    ("one_zero", b"\x00"),
    ("two_zeros", b"\x00\x00"),
    ("one_byte", b"\x11"),
    ("byte_then_zero", b"\x11\x00"),
    ("mixed_short", b"\x11\x22\x00\x33"),
    ("run_253", bytes((i % 255) + 1 for i in range(253))),
    ("run_254", bytes((i % 255) + 1 for i in range(254))),
    ("run_255", bytes((i % 255) + 1 for i in range(255))),
    ("run_256", bytes((i % 255) + 1 for i in range(256))),
    ("run_508", bytes((i % 255) + 1 for i in range(508))),
    ("run_254_then_zero", bytes((i % 255) + 1 for i in range(254)) + b"\x00"),
    ("zeros_254", bytes(254)),
    ("zeros_600", bytes(600)),
]

COBS_REJECTS = [
    ("empty", b""),
    ("zero_inside", b"\x02\x11\x00"),
    ("code_zero", b"\x00"),
    ("block_past_end", b"\x03\x11"),
    ("full_block_truncated", b"\xff" + b"\x01" * 253),
    ("empty_block_after_final_full_block", b"\xff" + b"\x01" * 254 + b"\x01"),
]


def _case(**items):
    return json.dumps(items, ensure_ascii=True)


def vector_cases(data):
    rejects = data["frame_rejects"]
    mrejects = data["message_rejects"]
    by_name = {m["name"]: m for m in data["messages"]}
    rng = SplitMix64(0x5EED_B01)
    lines = []
    for name, raw in CRC_CASES:
        lines.append(_case(kind="crc", name=name, data=raw.hex(), crc=f"{zlib.crc32(raw) & 0xFFFFFFFF:08x}"))
    for name, raw in COBS_CASES:
        lines.append(_case(kind="cobs", name=name, data=raw.hex(), enc=oracle_cobs(raw).hex()))
    for name, enc in COBS_REJECTS:
        lines.append(_case(kind="cobs_reject", name=name, enc=enc.hex()))

    good = oracle_body(0x03, 5, b"\x01\x02\x03\x04")
    frame_rejects = [
        ("cobs", rejects["cobs"], b"\x03\x11"),
        ("short", rejects["short"], oracle_cobs(good[:9])),
        ("length", rejects["length"], oracle_cobs(good[:4] + b"\x03\x00" + good[6:])),
        ("too_long", rejects["too_long"], oracle_cobs(oracle_body(0x07, 1, bytes((i % 255) + 1 for i in range(1025))))),
        ("crc", rejects["crc"], oracle_cobs(good[:-4] + b"\x00\x00\x00\x00")),
        ("fver", rejects["fver"], oracle_cobs(oracle_body(0x03, 5, b"\x01\x02\x03\x04", fver=2))),
    ]
    for name, reason, enc in frame_rejects:
        lines.append(_case(kind="frame_reject", name=name, reason=reason, enc=enc.hex()))

    seq = 0
    for message in data["messages"]:
        variants = [("min", None), ("max", None), ("mixed", None)]
        if message["name"] == "PROBE":
            variants = [("golden", None)]
        if message["name"] == "DFU_DATA":
            variants = [("min", None), ("chunk_512", 512), ("last_chunk", 300), ("mixed", None)]
        for label, count in variants:
            variant = {"golden": "min", "chunk_512": "max", "last_chunk": "mixed"}.get(label, label)
            fields = message_values(message, variant, rng, var_count=count)
            if label == "last_chunk":
                fields["offset"] = 512 * 7
            payload, flat = oracle_encode(message, fields)
            this_seq = 0 if label == "golden" else seq
            seq = (seq + 257) & 0xFFFF
            case = {"kind": "msg", "name": message["name"], "label": label, "type": message["id"],
                    "seq": this_seq, "payload": payload.hex()}
            if family(message) == "board":
                case["frame"] = oracle_frame(message["id"], this_seq, payload).hex()
            else:
                case["body"] = oracle_ipc_body(message["id"], this_seq, payload).hex()
            case["flat"] = flat
            case["fields"] = fields_to_json(message, fields)
            lines.append(json.dumps(case, ensure_ascii=True))

    def payload_of(name, fields):
        return oracle_encode(by_name[name], fields)[0]

    dfu = message_values(by_name["DFU_DATA"], "mixed", SplitMix64(7), var_count=512)
    dfu["offset"] = 512
    dfu_513 = payload_of("DFU_DATA", dfu)
    dfu_513 = dfu_513[:8] + struct.pack("<H", 513) + dfu_513[10:] + b"\x5a"
    off_bad_payload = bytearray(payload_of("DFU_DATA", dfu))
    off_bad_payload[4:8] = struct.pack("<I", 100)
    short_dfu = payload_of("DFU_DATA", dfu)[:-1]
    traj = message_values(by_name["TRAJ"], "mixed", SplitMix64(9), var_count=2)
    traj_payload = payload_of("TRAJ", traj)
    log = {"level": 1, "text": "abcd"}
    log_payload = payload_of("LOG", log)
    state = payload_of("STATE", message_values(by_name["STATE"], "min", SplitMix64(3)))
    hello_ack = payload_of("HELLO_ACK", message_values(by_name["HELLO_ACK"], "mixed", SplitMix64(4)))
    TRAJ_N = 18                          # where the count of a TRAJ's points stands
    msg_rejects = [
        ("dfu_data_513_bytes", "DFU_DATA", mrejects["bad_value"], dfu_513),
        ("dfu_data_offset_not_on_512", "DFU_DATA", mrejects["bad_value"], bytes(off_bad_payload)),
        ("dfu_data_one_byte_short", "DFU_DATA", mrejects["bad_length"], short_dfu),
        ("traj_no_point", "TRAJ", mrejects["bad_value"], traj_payload[:TRAJ_N] + b"\x00\x00"),
        ("traj_61_points", "TRAJ", mrejects["bad_value"],
         traj_payload[:TRAJ_N] + struct.pack("<H", 61) + traj_payload[TRAJ_N + 2:TRAJ_N + 10] * 61 * 2),
        ("traj_count_disagrees", "TRAJ", mrejects["bad_length"], traj_payload[:TRAJ_N] + b"\x03\x00" + traj_payload[TRAJ_N + 2:]),
        ("energise_cmd_id_0", "ENERGISE", mrejects["bad_value"], b"\x00\x00\x00\x00" + b"\x01\x02\x03\x04"),
        ("traj_cmd_id_0", "TRAJ", mrejects["bad_value"], b"\x00\x00\x00\x00" + traj_payload[4:]),
        ("log_201_chars", "LOG", mrejects["bad_value"], b"\x01\xc9" + b"a" * 201),
        ("log_count_disagrees", "LOG", mrejects["bad_length"], log_payload[:1] + b"\x05" + log_payload[2:]),
        ("probe_wrong_magic", "PROBE", mrejects["bad_value"], b"EDBQ"),
        ("probe_five_bytes", "PROBE", mrejects["bad_length"], b"EDBP\x00"),
        ("hello_ack_one_short", "HELLO_ACK", mrejects["bad_length"], hello_ack[:-1]),
        ("state_one_short", "STATE", mrejects["bad_length"], state[:-1]),
        ("heartbeat_five_bytes", "HEARTBEAT", mrejects["bad_length"], b"\x01\x02\x03\x04\x05"),
        ("unused_id_06", 0x06, mrejects["unknown_type"], b"\x01\x02\x03\x04"),
        ("retired_id_32", 0x32, mrejects["unknown_type"], b"\x01\x02\x03\x04"),
    ]
    for label, name, reason, payload in msg_rejects:
        type_id = by_name[name]["id"] if isinstance(name, str) else name
        lines.append(_case(kind="msg_reject", name=label, type=type_id, reason=reason, payload=payload.hex()))

    ipc_good = oracle_ipc_body(0x80, 3, b"\x01\x00\x10\x20\x30\x40")
    ipc_rejects = [
        ("short", rejects["short"], ipc_good[:11]),
        ("length", rejects["length"], ipc_good[:4] + struct.pack("<I", 7) + ipc_good[8:]),
        ("crc", rejects["crc"], ipc_good[:-4] + b"\x00\x00\x00\x00"),
        ("fver", rejects["fver"], oracle_ipc_body(0x80, 3, b"\x01\x00\x10\x20\x30\x40", fver=2)),
    ]
    for label, reason, body in ipc_rejects:
        lines.append(_case(kind="ipc_reject", name=label, reason=reason, body=body.hex()))

    ack = by_name["ACK"]
    dfu_offset = next(c["value"] for c in data["codes"] if c["name"] == "dfu_offset")
    for drop in range(1, 4000):          # every drop point 1…3 999 (appendix protocol §3.6, P39)
        payload, _ = oracle_encode(ack, {"cmd_id": drop, "result": dfu_offset, "detail": drop})
        lines.append(_case(kind="dfu_resume", drop=drop, payload=payload.hex()))
    return lines


def render_vectors(data):
    notice = "GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py."
    head = [
        "{",
        f'"notice": {json.dumps(notice, ensure_ascii=False)},',
        f'"protocol_version": {data["bp_protocol_version"]},',
        f'"schema_hash": "{schema_hash(data).hex()}",',
        '"cases": [',
    ]
    return "\n".join(head) + "\n" + ",\n".join(vector_cases(data)) + "\n]\n}\n"


# ════════════════════════════════════════════════════════════════════════════
# frozen layouts
# ════════════════════════════════════════════════════════════════════════════
def _layout_fields(fields, offset=0):
    out = []
    for field in fields:
        entry = {k: v for k, v in field.items() if k != "fields"}
        entry["offset"] = offset
        if field["kind"] == "group":
            entry["record"] = _layout_fields(field["fields"])
        entry["size"] = field_size(field)
        offset += entry["size"]
        out.append(entry)
    return out


def message_layout(message):
    kind, base, esize, ext = size_info(message)
    prefix, last = split(message)
    layout = {"id": message["id"], "name": message["name"], "dir": message["dir"], "family": family(message),
              "size_kind": kind, "size": base, "fields": _layout_fields(prefix)}
    if last is not None:
        entry = {k: v for k, v in last.items() if k != "elem"}
        entry["offset"] = base
        if last["kind"] == "var":
            entry["elem_kind"] = last["elem"]["kind"]
            entry["elem_size"] = esize
            if last["elem"]["kind"] == "group":
                entry["record"] = _layout_fields(last["elem"]["fields"])
        layout["fields"].append(entry)
    if "ext" in message:
        layout["ext"] = {"name": message["ext"]["name"], "size": ext,
                         "fields": _layout_fields(message["ext"]["fields"], base)}
    if "ack" in message:
        layout["ack"] = message["ack"]
    return layout


# The codes the bootstrap messages carry in the bootstrap and update-only paths (FW-7): HELLO_ACK's
# refuse_code, ERROR's code and the update-only session's ACK result (core/board.c). The DFU results
# join at P7 with FROZEN-DFU.json.
BOOTSTRAP_REFUSAL_CODES = ("session", "bad_length", "unknown_type", "not_in_variant", "app_too_old",
                           "firmware_too_old", "update_only_session")


def bootstrap_layout(data=None):
    """What B01 freezes (FX-A4): the framing and the seven bootstrap layouts, with the enums they carry
    and the code numbers they carry (FW-7: HELLO_ACK's kernel_state, refuse_code, probe_code and fp_code,
    ERROR's code, the update-only ACK result) — an update-only host two versions old reads them too."""
    data = data or load()
    probe = next(m for m in data["messages"] if m["name"] == "PROBE")
    golden = b"\0" + oracle_frame(probe["id"], 0, oracle_encode(probe, {"magic": "EDBP"})[0])
    codes = {c["name"]: c for c in data["codes"]}
    return {
        "framing": data["framing"],
        "golden_probe_wire": golden.hex(),
        "messages": [message_layout(m) for m in data["messages"] if m["frozen"] == "B01"],
        "enums": {k: data["enums"][k] for k in ("board_kind", "variant", "host_kind", "ota_state", "kernel_state")},
        "bits": {"features": data["bits"]["features"]},
        "codes": {
            "refusal": {name: codes[name]["value"] for name in BOOTSTRAP_REFUSAL_CODES},
            "probe": {c["name"]: c["value"] for c in data["codes"] if c["kind"] == "probe"},
            "result_ok": data["result_ok"],
        },
    }


def render_frozen(layout) -> str:
    return json.dumps(layout, indent=1, sort_keys=True, ensure_ascii=True) + "\n"


# ════════════════════════════════════════════════════════════════════════════
# Python codec
# ════════════════════════════════════════════════════════════════════════════
def _py_header():
    return "\n".join(("# " + line).rstrip() for line in HEADER_LINES) + "\n"


def py_literal(obj):
    """A deterministic Python literal of plain data (dict order kept)."""
    if isinstance(obj, dict):
        return "{" + ", ".join(f"{py_literal(k)}: {py_literal(v)}" for k, v in obj.items()) + "}"
    if isinstance(obj, (list, tuple)):
        return "[" + ", ".join(py_literal(v) for v in obj) + "]"
    if isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=True)
    if obj is None or isinstance(obj, (bool, int)):
        return repr(obj)
    raise TypeError(type(obj))


def _upper(*parts):
    return "_".join(p.upper() for p in parts)


def render_py_codec(data):
    h = schema_hash(data).hex()
    out = [_py_header(), '"""The board-protocol and IPC codec (generated from bp_schema.py; stdlib only).\n\n'
           "``encode(name, fields)`` → ``(type_id, payload)``, ``decode(type_id, payload)`` →\n"
           "``(name, fields)``; a refused payload raises :class:`MessageError` with one of the\n"
           "``MSG_REJECT_*`` reasons. Count fields of a variable element are not in ``fields``:\n"
           "the encoder derives them from the element's length.\n"
           '"""\n\nfrom __future__ import annotations\n\nimport struct\n\n']
    out.append(f"BP_PROTOCOL_VERSION = {data['bp_protocol_version']}\n")
    out.append(f"BP_PROTOCOL_FROZEN = {is_frozen(data)}          # True once FROZEN-<version>.json exists (B18)\n")
    out.append(f"IPC_VERSION = {data['ipc_version']}\n")
    out.append(f'SCHEMA_HASH = bytes.fromhex("{h}")\n')
    out.append(f'SCHEMA_HASHES = {{{data["bp_protocol_version"]}: bytes.fromhex("{h}")}}\n\n')
    fr, ipc = data["framing"], data["ipc_framing"]
    out.append(f"FVER = {fr['fver']}\nHEADER_SIZE = {fr['header_size']}\nCRC_SIZE = {fr['crc_size']}\n")
    out.append(f"FRAME_OVERHEAD = {fr['header_size'] + fr['crc_size']}\n")
    out.append(f"BP_MAX_PAYLOAD = {fr['max_payload']}\nBP_MAX_ENCODED = {fr['max_encoded']}\n")
    out.append(f"IPC_FVER = {ipc['fver']}\nIPC_HEADER_SIZE = {ipc['header_size']}\n")
    out.append(f"IPC_MAX_PAYLOAD = {ipc['max_payload']}\n\n")
    for name, value in data["frame_rejects"].items():
        out.append(f"FRAME_REJECT_{name.upper()} = {value}\n")
    out.append(f"FRAME_REJECTS = {py_literal(data['frame_rejects'])}\n\n")
    for name, value in data["message_rejects"].items():
        out.append(f"MSG_REJECT_{name.upper()} = {value}\n")
    out.append(f"MSG_REJECTS = {py_literal(data['message_rejects'])}\n\n")
    out.append("# enumerations carried by fields\n")
    for enum, values in data["enums"].items():
        for key, value in values.items():
            out.append(f"{_upper(enum, key)} = {value}\n")
    out.append(f"ENUMS = {py_literal(data['enums'])}\n\n")
    for field, bits in data["bits"].items():
        for key, value in bits.items():
            out.append(f"{_upper(field, 'bit', key)} = {value}\n")
    out.append(f"BITS = {py_literal(data['bits'])}\n\n")
    out.append(f"RETIRED_MESSAGES = {{{', '.join(f'{int(k):#04x}: {json.dumps(v)}' for k, v in data['retired_messages'].items())}}}\n\n")
    out.append("# one message per line: id, name, direction, size kind, fields (bp_schema.py's data)\n")
    out.append("MESSAGES = (\n")
    for message in data["messages"]:
        out.append("    " + py_literal(message) + ",\n")
    out.append(")\n\n")
    for message in data["messages"]:
        out.append(f"TYPE_{message['name']} = {message['id']:#04x}\n")
    out.append("\n")
    out.append(PY_ENGINE)
    return "".join(out)


PY_ENGINE = r'''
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
'''


def render_py_codes(data):
    out = [_py_header(), '"""Every board and arm-link code (generated from bp_schema.py; appendix protocol §4.1).\n\n'
           "Probe sub-codes (``fp_code``, ``probe_code``) are their own field space: their constants\n"
           "carry the ``PROBE_`` prefix (``PROBE_OK`` is 200 and never an ACK result; ``RESULT_OK`` is 0).\n"
           '"""\n\nfrom __future__ import annotations\n\nfrom typing import NamedTuple, Optional\n\n\n'
           "class Code(NamedTuple):\n    value: int\n    name: str\n    kind: str\n    displayed: bool\n"
           "    sentence_key: Optional[str]\n\n\n"]
    out.append(f"RESULT_OK = {data['result_ok']}\n\n")
    out.append(f"KINDS = {py_literal(data['code_kinds'])}\n\n")
    out.append("CODES = (\n")
    for c in data["codes"]:
        out.append(f"    Code({c['value']}, {json.dumps(c['name'])}, {json.dumps(c['kind'])}, {c['displayed']}, "
                   f"{json.dumps(c['sentence_key']) if c['sentence_key'] else 'None'}),\n")
    out.append(")\n\n")
    retired = ", ".join(f"{k}: {json.dumps(v)}" for k, v in data["retired_codes"].items())
    out.append(f"RETIRED = {{{retired}}}\n\n")
    for c in data["codes"]:
        prefix = "PROBE_" if c["kind"] == "probe" else ""
        out.append(f"{prefix}{c['name'].upper()} = {c['value']}\n")
    out.append("\nBY_NAME = {c.name: c for c in CODES}\nBY_VALUE = {c.value: c for c in CODES}\n\n\n")
    out.append("def displayed(code):\n    \"\"\"Whether a code (number or name) is ever shown to anybody (FX-G5).\"\"\"\n"
               "    entry = BY_NAME.get(code) if isinstance(code, str) else BY_VALUE.get(code)\n"
               "    if entry is None:\n        raise KeyError(code)\n    return entry.displayed\n")
    return "".join(out)


# ════════════════════════════════════════════════════════════════════════════
# C codec
# ════════════════════════════════════════════════════════════════════════════
def _c_header():
    lines = ["/*"] + [(" * " + line).rstrip() for line in HEADER_LINES] + [" */"]
    return "\n".join(lines) + "\n"


def board_messages(data):
    return [m for m in data["messages"] if family(m) == "board"]


def _lower(name):
    return name.lower()


def _c_struct_name(*parts):
    return "bp_" + "_".join(p.lower() for p in parts) + "_t"


def _c_member(field, owner, defs):
    kind = field["kind"]
    name = field["name"]
    if kind == "scalar":
        return f"    {SCALARS[field['type']][4]} {name};"
    if kind == "array":
        return f"    {SCALARS[field['type']][4]} {name}[{field['count']}];"
    if kind in ("char", "bytes"):
        return f"    uint8_t {name}[{field['count']}];"
    if kind == "group":
        sname = _c_struct_name(owner, name)
        _c_record(sname, field["fields"], owner, defs)
        return f"    {sname} {name}[{field['count']}];"
    raise AssertionError(kind)


def _c_record(sname, fields, owner, defs):
    members = [_c_member(f, owner, defs) for f in fields]
    defs.append("typedef struct {\n" + "\n".join(members) + f"\n}} {sname};\n")


def _c_message_struct(message, defs):
    owner = message["name"]
    prefix, last = split(message)
    members = [_c_member(f, owner, defs) for f in prefix]
    if last is not None and last["kind"] == "var":
        elem = last["elem"]
        if elem["kind"] == "group":
            sname = _c_struct_name(owner, elem["name"])
            _c_record(sname, elem["fields"], owner, defs)
            members.append(f"    {sname} {last['name']}[{last['max']}];")
        else:
            members.append(f"    uint8_t {last['name']}[{last['max']}];")
    if "ext" in message:
        ext = message["ext"]
        sname = _c_struct_name(owner, ext["name"])
        _c_record(sname, ext["fields"], owner, defs)
        members.append(f"    uint8_t has_{ext['name']};")
        members.append(f"    {sname} {ext['name']};")
    defs.append("typedef struct {\n" + "\n".join(members) + f"\n}} {_c_struct_name(owner)};\n")


def _used_types(data):
    used = set()

    def walk(fields):
        for f in fields:
            if f["kind"] in ("scalar", "array"):
                used.add(f["type"])
            elif f["kind"] == "group":
                walk(f["fields"])
            elif f["kind"] == "var" and f["elem"]["kind"] == "group":
                walk(f["elem"]["fields"])

    for m in board_messages(data):
        walk(m["fields"])
        if "ext" in m:
            walk(m["ext"]["fields"])
    return [t for t in SCALARS if t in used]


def render_c_codes(data):
    out = [_c_header(), "#ifndef BP_CODES_H\n#define BP_CODES_H\n\n",
           "/* Every board and arm-link code (appendix protocol §4.1). Probe sub-codes (fp_code,\n"
           " * probe_code) carry the BP_PROBE_ prefix: BP_PROBE_OK is 200, never an ACK result. */\n\n",
           f"#define BP_RESULT_OK {data['result_ok']}\n\n"]
    for c in data["codes"]:
        prefix = "BP_PROBE_" if c["kind"] == "probe" else "BP_CODE_"
        out.append(f"#define {prefix}{c['name'].upper()} {c['value']}\n")
    out.append("\n/* X(name, value, kind, displayed) for every code, in value order. */\n#define BP_CODES(X) \\\n")
    rows = [f"    X({c['name'].upper()}, {c['value']}, {c['kind'].upper()}, {1 if c['displayed'] else 0})"
            for c in data["codes"]]
    out.append(" \\\n".join(rows) + "\n\n#endif /* BP_CODES_H */\n")
    return "".join(out)


def render_c_header(data):
    fr, ipc = data["framing"], data["ipc_framing"]
    h = schema_hash(data)
    out = [_c_header(), "#ifndef BP_MSGS_H\n#define BP_MSGS_H\n\n#include <stddef.h>\n#include <stdint.h>\n\n",
           "/* The board protocol's message codec (appendix protocol §3). Little-endian, no\n"
           " * alignment assumptions; every decoder checks the length before it reads. */\n\n",
           f"#define BP_PROTOCOL_VERSION {data['bp_protocol_version']}\n",
           f"#define BP_PROTOCOL_FROZEN {1 if is_frozen(data) else 0}\n",
           f"#define BP_IPC_VERSION {data['ipc_version']}\n",
           "#define BP_SCHEMA_HASH_INIT {" + ", ".join(f"0x{b:02x}u" for b in h) + "}\n\n",
           f"#define BP_FVER {fr['fver']}\n#define BP_HEADER_SIZE {fr['header_size']}\n",
           f"#define BP_CRC_SIZE {fr['crc_size']}\n#define BP_FRAME_OVERHEAD {fr['header_size'] + fr['crc_size']}\n",
           f"#define BP_MAX_PAYLOAD {fr['max_payload']}\n#define BP_MAX_ENCODED {fr['max_encoded']}\n",
           f"#define BP_IPC_FVER {ipc['fver']}\n#define BP_IPC_HEADER_SIZE {ipc['header_size']}\n",
           f"#define BP_IPC_MAX_PAYLOAD {ipc['max_payload']}UL\n\n"]
    for name, value in data["frame_rejects"].items():
        out.append(f"#define BP_FRAME_REJECT_{name.upper()} {value}\n")
    out.append("\n#define BP_MSG_OK 0\n")
    for name, value in data["message_rejects"].items():
        out.append(f"#define BP_MSG_{name.upper()} {value}\n")
    out.append(f"#define BP_MSG_NO_SPACE {max(data['message_rejects'].values()) + 1}  /* encode only */\n\n")
    for enum, values in data["enums"].items():
        for key, value in values.items():
            out.append(f"#define BP_{_upper(enum, key)} {value}\n")
    out.append("\n")
    for field, bits in data["bits"].items():
        for key, value in bits.items():
            out.append(f"#define BP_{_upper(field, 'bit', key)} {value}\n")
    out.append("\n")
    for m in data["messages"]:
        out.append(f"#define BP_TYPE_{m['name']} 0x{m['id']:02X}\n")
    out.append("\n")
    for m in board_messages(data):
        kind, base, esize, ext = size_info(m)
        label = {"F": "SIZE", "E": "MIN_SIZE", "V": "BASE_SIZE"}[kind]
        out.append(f"#define BP_{label}_{m['name']} {base}\n")
        _, last = split(m)
        if last is not None:
            out.append(f"#define BP_{m['name']}_{last['name'].upper()}_MIN {last['min']}\n")
            out.append(f"#define BP_{m['name']}_{last['name'].upper()}_MAX {last['max']}\n")
            out.append(f"#define BP_{m['name']}_{last['name'].upper()}_ELEM_SIZE {esize}\n")
        if ext:
            out.append(f"#define BP_{m['name']}_{m['ext']['name'].upper()}_SIZE {ext}\n")
    out.append("\n")
    defs = []
    for m in board_messages(data):
        _c_message_struct(m, defs)
    out.append("\n".join(defs) + "\n")
    out.append("/* One decoded board-family message. */\ntypedef struct {\n    uint8_t type;\n    union {\n")
    for m in board_messages(data):
        out.append(f"        {_c_struct_name(m['name'])} {_lower(m['name'])};\n")
    out.append("    } u;\n} bp_msg_t;\n\n")
    out.append("/* ACK deadline and re-send budget of every command (appendix protocol §3.4, FX-A3). */\n"
               "typedef struct {\n    uint8_t type;\n    uint8_t patience;  /* given up after this many deadlines */\n    uint8_t plus_timeout_ms;"
               "  /* 1: add the message's timeout_ms */\n    uint32_t deadline_ms;\n} bp_ack_rule_t;\n\n")
    out.append("extern const uint8_t bp_schema_hash[8];\nextern const bp_ack_rule_t bp_ack_rules[];\n"
               "extern const size_t bp_ack_rules_count;\nextern const uint8_t bp_msg_types[];   "
               "/* every board-family id, ascending */\nextern const size_t bp_msg_types_count;\n\n")
    for m in board_messages(data):
        lower, sname = _lower(m["name"]), _c_struct_name(m["name"])
        out.append(f"int bp_decode_{lower}(const uint8_t *p, size_t n, {sname} *m);\n")
        out.append(f"int bp_encode_{lower}(const {sname} *m, uint8_t *out, size_t cap, size_t *len);\n")
    out.append("\n/* Generic forms: BP_MSG_OK or a BP_MSG_* reason. */\n"
               "int bp_msg_decode(uint8_t type, const uint8_t *p, size_t n, bp_msg_t *m);\n"
               "int bp_msg_encode(const bp_msg_t *m, uint8_t *out, size_t cap, size_t *len);\n"
               "const char *bp_msg_name(uint8_t type);   /* NULL for an unknown type */\n"
               "size_t bp_msg_min_size(uint8_t type);    /* F size, E minimum or V base; 0 if unknown */\n"
               "uint32_t bp_ack_deadline_ms(const bp_msg_t *m);  /* 0: no ACK */\n"
               "\n#endif /* BP_MSGS_H */\n")
    return "".join(out)


class _CEmit:
    """Generates the read, write and flat statements of one message."""

    def __init__(self):
        self.lines = []
        self.max_depth = -1

    def var(self, depth):
        self.max_depth = max(self.max_depth, depth)
        return f"i{depth}"

    def add(self, indent, text):
        self.lines.append("    " * indent + text)


def _off(base, extra):
    if isinstance(base, int) and isinstance(extra, int):
        return base + extra
    if extra == 0:
        return base
    if base == 0:
        return extra
    return f"{base} + {extra}"


def _c_read(field, dst, off, emit, indent, depth):
    kind = field["kind"]
    if kind == "scalar":
        emit.add(indent, f"{dst} = bp_rd_{field['type']}(p + {off});")
    elif kind == "array":
        v = emit.var(depth)
        size = SCALARS[field["type"]][1]
        emit.add(indent, f"for ({v} = 0; {v} < {field['count']}u; {v}++) "
                         f"{dst}[{v}] = bp_rd_{field['type']}(p + {_off(off, f'{size}u * {v}')});")
    elif kind in ("char", "bytes"):
        emit.add(indent, f"memcpy({dst}, p + {off}, {field['count']}u);")
    elif kind == "group":
        v = emit.var(depth)
        rec = record_size(field["fields"])
        emit.add(indent, f"for ({v} = 0; {v} < {field['count']}u; {v}++) {{")
        sub_off = 0
        for sub in field["fields"]:
            _c_read(sub, f"{dst}[{v}].{sub['name']}", _off(off, _off(f"{rec}u * {v}", sub_off)), emit, indent + 1,
                    depth + 1)
            sub_off += field_size(sub)
        emit.add(indent, "}")


def _c_write(field, src, off, emit, indent, depth):
    kind = field["kind"]
    if kind == "scalar":
        emit.add(indent, f"bp_wr_{field['type']}(out + {off}, {src});")
    elif kind == "array":
        v = emit.var(depth)
        size = SCALARS[field["type"]][1]
        emit.add(indent, f"for ({v} = 0; {v} < {field['count']}u; {v}++) "
                         f"bp_wr_{field['type']}(out + {_off(off, f'{size}u * {v}')}, {src}[{v}]);")
    elif kind in ("char", "bytes"):
        emit.add(indent, f"memcpy(out + {off}, {src}, {field['count']}u);")
    elif kind == "group":
        v = emit.var(depth)
        rec = record_size(field["fields"])
        emit.add(indent, f"for ({v} = 0; {v} < {field['count']}u; {v}++) {{")
        sub_off = 0
        for sub in field["fields"]:
            _c_write(sub, f"{src}[{v}].{sub['name']}", _off(off, _off(f"{rec}u * {v}", sub_off)), emit, indent + 1,
                     depth + 1)
            sub_off += field_size(sub)
        emit.add(indent, "}")


def _c_flat(field, src, emit, indent, depth):
    kind = field["kind"]
    if kind == "scalar":
        signed = field["type"].startswith("i")
        emit.add(indent, f"bp_flat_{'i' if signed else 'u'}(b, {src});")
    elif kind == "array":
        v = emit.var(depth)
        signed = field["type"].startswith("i")
        emit.add(indent, f"for ({v} = 0; {v} < {field['count']}u; {v}++) bp_flat_{'i' if signed else 'u'}(b, {src}[{v}]);")
    elif kind in ("char", "bytes"):
        v = emit.var(depth)
        emit.add(indent, f"for ({v} = 0; {v} < {field['count']}u; {v}++) bp_flat_u(b, {src}[{v}]);")
    elif kind == "group":
        v = emit.var(depth)
        emit.add(indent, f"for ({v} = 0; {v} < {field['count']}u; {v}++) {{")
        for sub in field["fields"]:
            _c_flat(sub, f"{src}[{v}].{sub['name']}", emit, indent + 1, depth + 1)
        emit.add(indent, "}")


def _c_checks(message, var_name, emit, indent):
    """Constants, grids and non-zero values of the prefix (BP_MSG_BAD_VALUE), in field order."""
    prefix, _ = split(message)
    for field in prefix:
        if "const" in field:
            if field["kind"] == "char":
                raw = field["const"].encode("latin-1").ljust(field["count"], b"\0")
                lit = ", ".join(f"0x{b:02x}u" for b in raw)
                emit.add(indent, "{")
                emit.add(indent + 1, f"static const uint8_t want[{field['count']}] = {{{lit}}};")
                emit.add(indent + 1, f"if (memcmp({var_name}->{field['name']}, want, {field['count']}u) != 0) "
                                     "return BP_MSG_BAD_VALUE;")
                emit.add(indent, "}")
            else:
                emit.add(indent, f"if ({var_name}->{field['name']} != {field['const']}) return BP_MSG_BAD_VALUE;")
        if "multiple_of" in field:
            emit.add(indent, f"if (({var_name}->{field['name']} % {field['multiple_of']}u) != 0u) "
                             "return BP_MSG_BAD_VALUE;")
        if field.get("nonzero"):
            emit.add(indent, f"if ({var_name}->{field['name']} == 0u) return BP_MSG_BAD_VALUE;")


def _c_count_check(count, last):
    if last["min"] > 0:
        return f"if ({count} < {last['min']}u || {count} > {last['max']}u) return BP_MSG_BAD_VALUE;"
    return f"if ({count} > {last['max']}u) return BP_MSG_BAD_VALUE;"


def _c_decoder(message):
    lower, sname = _lower(message["name"]), _c_struct_name(message["name"])
    kind, base, esize, ext = size_info(message)
    prefix, last = split(message)
    e = _CEmit()
    e.add(1, "memset(m, 0, sizeof *m);")
    if kind == "F":
        e.add(1, f"if (n != {base}u) return BP_MSG_BAD_LENGTH;")
    else:
        e.add(1, f"if (n < {base}u) return BP_MSG_BAD_LENGTH;")
    off = 0
    for field in prefix:
        _c_read(field, f"m->{field['name']}", off, e, 1, 0)
        off += field_size(field)
    if last is not None:
        count = f"m->{last['count_field']}"
        e.add(1, _c_count_check(count, last))
        e.add(1, f"if (n != {base}u + (size_t){count} * {esize}u) return BP_MSG_BAD_LENGTH;")
        elem = last["elem"]
        if elem["kind"] in ("char", "bytes"):
            e.add(1, f"if ({count} > 0u) memcpy(m->{last['name']}, p + {base}, {count});")
        else:
            v = e.var(0)
            e.add(1, f"for ({v} = 0; {v} < {count}; {v}++) {{")
            sub_off = 0
            for sub in elem["fields"]:
                _c_read(sub, f"m->{last['name']}[{v}].{sub['name']}", _off(base, _off(f"{esize}u * {v}", sub_off)),
                        e, 2, 1)
                sub_off += field_size(sub)
            e.add(1, "}")
    if ext:
        name = message["ext"]["name"]
        e.add(1, f"if (n >= {base + ext}u) {{")
        e.add(2, f"m->has_{name} = 1;")
        sub_off = base
        for field in message["ext"]["fields"]:
            _c_read(field, f"m->{name}.{field['name']}", sub_off, e, 2, 0)
            sub_off += field_size(field)
        e.add(1, "}")
    _c_checks(message, "m", e, 1)
    e.add(1, "return BP_MSG_OK;")
    decl = [f"    size_t i{d};" for d in range(e.max_depth + 1)]
    return (f"int bp_decode_{lower}(const uint8_t *p, size_t n, {sname} *m)\n{{\n" + "\n".join(decl + e.lines)
            + "\n}\n")


def _c_encoder(message):
    lower, sname = _lower(message["name"]), _c_struct_name(message["name"])
    kind, base, esize, ext = size_info(message)
    prefix, last = split(message)
    e = _CEmit()
    if last is not None:
        count = f"m->{last['count_field']}"
        e.add(1, _c_count_check(count, last))
        e.add(1, f"need = {base}u + (size_t){count} * {esize}u;")
    elif ext:
        e.add(1, f"need = m->has_{message['ext']['name']} ? {base + ext}u : {base}u;")
    else:
        e.add(1, f"need = {base}u;")
    _c_checks(message, "m", e, 1)
    e.add(1, "if (cap < need) return BP_MSG_NO_SPACE;")
    off = 0
    for field in prefix:
        _c_write(field, f"m->{field['name']}", off, e, 1, 0)
        off += field_size(field)
    if last is not None:
        count = f"m->{last['count_field']}"
        elem = last["elem"]
        if elem["kind"] in ("char", "bytes"):
            e.add(1, f"if ({count} > 0u) memcpy(out + {base}, m->{last['name']}, {count});")
        else:
            v = e.var(0)
            e.add(1, f"for ({v} = 0; {v} < {count}; {v}++) {{")
            sub_off = 0
            for sub in elem["fields"]:
                _c_write(sub, f"m->{last['name']}[{v}].{sub['name']}", _off(base, _off(f"{esize}u * {v}", sub_off)),
                         e, 2, 1)
                sub_off += field_size(sub)
            e.add(1, "}")
    if ext:
        name = message["ext"]["name"]
        e.add(1, f"if (m->has_{name}) {{")
        sub_off = base
        for field in message["ext"]["fields"]:
            _c_write(field, f"m->{name}.{field['name']}", sub_off, e, 2, 0)
            sub_off += field_size(field)
        e.add(1, "}")
    e.add(1, "*len = need;")
    e.add(1, "return BP_MSG_OK;")
    decl = ["    size_t need;"] + [f"    size_t i{d};" for d in range(e.max_depth + 1)]
    return (f"int bp_encode_{lower}(const {sname} *m, uint8_t *out, size_t cap, size_t *len)\n{{\n"
            + "\n".join(decl + e.lines) + "\n}\n")


C_RW = {
    "u8": ("static uint8_t bp_rd_u8(const uint8_t *p) { return p[0]; }",
           "static void bp_wr_u8(uint8_t *p, uint8_t v) { p[0] = v; }"),
    "i8": ("static int8_t bp_rd_i8(const uint8_t *p) { return (int8_t)(p[0] >= 0x80u ? (int)p[0] - 0x100 : (int)p[0]); }",
           "static void bp_wr_i8(uint8_t *p, int8_t v) { p[0] = (uint8_t)v; }"),
    "u16": ("static uint16_t bp_rd_u16(const uint8_t *p) { return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8)); }",
            "static void bp_wr_u16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v & 0xFFu); p[1] = (uint8_t)(v >> 8); }"),
    "i16": ("static int16_t bp_rd_i16(const uint8_t *p)\n{\n    int32_t v = (int32_t)bp_rd_u16(p);\n"
            "    return (int16_t)(v >= 0x8000 ? v - 0x10000 : v);\n}",
            "static void bp_wr_i16(uint8_t *p, int16_t v) { bp_wr_u16(p, (uint16_t)v); }"),
    "u32": ("static uint32_t bp_rd_u32(const uint8_t *p)\n{\n    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | "
            "((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);\n}",
            "static void bp_wr_u32(uint8_t *p, uint32_t v)\n{\n    p[0] = (uint8_t)(v & 0xFFu);\n"
            "    p[1] = (uint8_t)((v >> 8) & 0xFFu);\n    p[2] = (uint8_t)((v >> 16) & 0xFFu);\n"
            "    p[3] = (uint8_t)(v >> 24);\n}"),
    "i32": ("static int32_t bp_rd_i32(const uint8_t *p)\n{\n    uint32_t u = bp_rd_u32(p);\n"
            "    return u <= 0x7FFFFFFFu ? (int32_t)u : (int32_t)(u - 0x80000000u) - 0x7FFFFFFF - 1;\n}",
            "static void bp_wr_i32(uint8_t *p, int32_t v) { bp_wr_u32(p, (uint32_t)v); }"),
    "u64": ("static uint64_t bp_rd_u64(const uint8_t *p)\n{\n    return (uint64_t)bp_rd_u32(p) | "
            "((uint64_t)bp_rd_u32(p + 4) << 32);\n}",
            "static void bp_wr_u64(uint8_t *p, uint64_t v)\n{\n    bp_wr_u32(p, (uint32_t)(v & 0xFFFFFFFFu));\n"
            "    bp_wr_u32(p + 4, (uint32_t)(v >> 32));\n}"),
    "i64": ("static int64_t bp_rd_i64(const uint8_t *p)\n{\n    uint64_t u = bp_rd_u64(p);\n"
            "    return u <= 0x7FFFFFFFFFFFFFFFu ? (int64_t)u : (int64_t)(u - 0x8000000000000000u) - "
            "0x7FFFFFFFFFFFFFFF - 1;\n}",
            "static void bp_wr_i64(uint8_t *p, int64_t v) { bp_wr_u64(p, (uint64_t)v); }"),
}


def render_c_source(data):
    used = _used_types(data)
    needed = set(used)
    if "i16" in needed:
        needed.add("u16")
    if "i32" in needed or "u64" in needed:
        needed.add("u32")
    if "i64" in needed:
        needed.add("u64")
        needed.add("u32")
    out = [_c_header(), '#include "bp_msgs.h"\n\n#include <string.h>\n\n']
    for t in SCALARS:
        if t in needed:
            out.append(C_RW[t][0] + "\n")
    for t in SCALARS:
        if t in needed:
            out.append(C_RW[t][1] + "\n")
    out.append("\nconst uint8_t bp_schema_hash[8] = BP_SCHEMA_HASH_INIT;\n\n")
    rules = [m for m in board_messages(data) if "ack" in m]
    out.append("const bp_ack_rule_t bp_ack_rules[] = {\n")
    for m in rules:
        a = m["ack"]
        out.append(f"    {{BP_TYPE_{m['name']}, {a['patience']}u, {1 if 'plus_field' in a else 0}u, {a['deadline_ms']}u}},\n")
    out.append("};\nconst size_t bp_ack_rules_count = sizeof bp_ack_rules / sizeof bp_ack_rules[0];\n\n")
    out.append("const uint8_t bp_msg_types[] = {\n")
    out.append("".join(f"    BP_TYPE_{m['name']},\n" for m in board_messages(data)))
    out.append("};\nconst size_t bp_msg_types_count = sizeof bp_msg_types / sizeof bp_msg_types[0];\n\n")
    for m in board_messages(data):
        out.append(_c_decoder(m) + "\n" + _c_encoder(m) + "\n")
    out.append("int bp_msg_decode(uint8_t type, const uint8_t *p, size_t n, bp_msg_t *m)\n{\n"
               "    m->type = type;\n    switch (type) {\n")
    for m in board_messages(data):
        lower = _lower(m["name"])
        out.append(f"    case BP_TYPE_{m['name']}: return bp_decode_{lower}(p, n, &m->u.{lower});\n")
    out.append("    default: return BP_MSG_UNKNOWN_TYPE;\n    }\n}\n\n")
    out.append("int bp_msg_encode(const bp_msg_t *m, uint8_t *out, size_t cap, size_t *len)\n{\n"
               "    switch (m->type) {\n")
    for m in board_messages(data):
        lower = _lower(m["name"])
        out.append(f"    case BP_TYPE_{m['name']}: return bp_encode_{lower}(&m->u.{lower}, out, cap, len);\n")
    out.append("    default: return BP_MSG_UNKNOWN_TYPE;\n    }\n}\n\n")
    out.append("const char *bp_msg_name(uint8_t type)\n{\n    switch (type) {\n")
    for m in board_messages(data):
        out.append(f"    case BP_TYPE_{m['name']}: return \"{m['name']}\";\n")
    out.append("    default: return NULL;\n    }\n}\n\n")
    out.append("size_t bp_msg_min_size(uint8_t type)\n{\n    switch (type) {\n")
    for m in board_messages(data):
        kind, base, _, _ = size_info(m)
        out.append(f"    case BP_TYPE_{m['name']}: return {base}u;\n")
    out.append("    default: return 0u;\n    }\n}\n\n")
    out.append("uint32_t bp_ack_deadline_ms(const bp_msg_t *m)\n{\n    switch (m->type) {\n")
    for m in rules:
        a = m["ack"]
        lower = _lower(m["name"])
        extra = f" + (uint32_t)m->u.{lower}.{a['plus_field']}" if "plus_field" in a else ""
        out.append(f"    case BP_TYPE_{m['name']}: return {a['deadline_ms']}u{extra};\n")
    out.append("    default: return 0u;\n    }\n}\n")
    return "".join(out)


def render_flat_header(data):
    return (_c_header() + "#ifndef BP_FLAT_H\n#define BP_FLAT_H\n\n#include <stddef.h>\n\n"
            '#include "generated/bp_msgs.h"\n\n'
            "/* Host-only: the values of a decoded message in wire order as decimal text, separated\n"
            " * by one space (the same text edubotics_boardproto._generated.flat writes). Returns the\n"
            " * length written, or -1 when cap is too small. */\n"
            "int bp_msg_flat(const bp_msg_t *m, char *buf, size_t cap);\n\n#endif /* BP_FLAT_H */\n")


def render_flat_source(data):
    out = [_c_header(), '#include "bp_flat.h"\n\n#include <inttypes.h>\n#include <stdio.h>\n#include <string.h>\n\n',
           "typedef struct {\n    char *buf;\n    size_t cap;\n    size_t len;\n    int err;\n} bp_flatbuf_t;\n\n",
           "static void bp_flat_put(bp_flatbuf_t *b, const char *text, int n)\n{\n"
           "    size_t sep = b->len ? 1u : 0u;\n    if (b->err || n < 0 || b->len + sep + (size_t)n + 1u > b->cap) {\n"
           "        b->err = 1;\n        return;\n    }\n    if (sep) b->buf[b->len++] = ' ';\n"
           "    memcpy(b->buf + b->len, text, (size_t)n);\n    b->len += (size_t)n;\n    b->buf[b->len] = '\\0';\n}\n\n",
           "static void bp_flat_u(bp_flatbuf_t *b, uint64_t v)\n{\n    char t[24];\n"
           "    bp_flat_put(b, t, snprintf(t, sizeof t, \"%\" PRIu64, v));\n}\n\n",
           "static void bp_flat_i(bp_flatbuf_t *b, int64_t v)\n{\n    char t[24];\n"
           "    bp_flat_put(b, t, snprintf(t, sizeof t, \"%\" PRId64, v));\n}\n\n"]
    for m in board_messages(data):
        lower, sname = _lower(m["name"]), _c_struct_name(m["name"])
        prefix, last = split(m)
        e = _CEmit()
        for field in prefix:
            _c_flat(field, f"m->{field['name']}", e, 1, 0)
        if "ext" in m:
            name = m["ext"]["name"]
            e.add(1, f"bp_flat_u(b, m->has_{name});")
            e.add(1, f"if (m->has_{name}) {{")
            for field in m["ext"]["fields"]:
                _c_flat(field, f"m->{name}.{field['name']}", e, 2, 0)
            e.add(1, "}")
        if last is not None:
            count = f"m->{last['count_field']}"
            v = e.var(0)
            elem = last["elem"]
            if elem["kind"] in ("char", "bytes"):
                e.add(1, f"for ({v} = 0; {v} < {count}; {v}++) bp_flat_u(b, m->{last['name']}[{v}]);")
            else:
                e.add(1, f"for ({v} = 0; {v} < {count}; {v}++) {{")
                for sub in elem["fields"]:
                    _c_flat(sub, f"m->{last['name']}[{v}].{sub['name']}", e, 2, 1)
                e.add(1, "}")
        decl = [f"    size_t i{d};" for d in range(e.max_depth + 1)]
        out.append(f"static void bp_flat_{lower}(bp_flatbuf_t *b, const {sname} *m)\n{{\n"
                   + "\n".join(decl + e.lines) + "\n}\n\n")
    out.append("int bp_msg_flat(const bp_msg_t *m, char *buf, size_t cap)\n{\n"
               "    bp_flatbuf_t b;\n    b.buf = buf;\n    b.cap = cap;\n    b.len = 0;\n    b.err = 0;\n"
               "    if (cap == 0u) return -1;\n    buf[0] = '\\0';\n    switch (m->type) {\n")
    for m in board_messages(data):
        lower = _lower(m["name"])
        out.append(f"    case BP_TYPE_{m['name']}: bp_flat_{lower}(&b, &m->u.{lower}); break;\n")
    out.append("    default: return -1;\n    }\n    return b.err ? -1 : (int)b.len;\n}\n")
    return "".join(out)


# ════════════════════════════════════════════════════════════════════════════
# the arm spec (B07a): arm_spec.py → bp_arm_spec.h and arm_spec_gen.py
# ════════════════════════════════════════════════════════════════════════════
def load_arm_spec(path=None):
    """Import ``arm_spec.py`` as a fresh module."""
    path = path or os.path.join(HERE, "arm_spec.py")
    spec = importlib.util.spec_from_file_location("_arm_spec_render", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm_spec_constants(module):
    """The public data constants of the arm spec, in definition order (functions and modules left out)."""
    out = {}
    for name, value in vars(module).items():
        if name.isupper() and not callable(value) and not isinstance(value, type(os)):
            out[name] = value
    return out


def arm_spec_hash(module):
    """``arm_spec_hash u8[8]`` (owner decision D6): the first 8 bytes of a sha256 over every constant of the
    arm spec as the app's copy writes it, sorted by name. A firmware and an app built from two different
    ``arm_spec.py`` files disagree here; ARM_SPEC carries the board's value after every HELLO_ACK."""
    text = "".join(f"{name} = {_arm_literal(value)}\n" for name, value in sorted(arm_spec_constants(module).items()))
    return hashlib.sha256(text.encode("ascii")).digest()[:8]


def _us(seconds, name):
    us = round(seconds * 1_000_000)
    if us / 1_000_000 != seconds:
        raise ValueError(f"{name} = {seconds} s is not a whole number of microseconds")
    return us


def validate_arm_spec(a):
    """The structural rules the renderer relies on; a violation stops the render."""
    n = len(a.SERVO_IDS)
    for name in ("JOINT_NAMES", "JOINT_LIMITS_RAD", "JOINT_SIGNS", "WINDOWS", "MAX_TORQUE_EXPECTED"):
        if len(getattr(a, name)) != n:
            raise ValueError(f"arm_spec.{name} does not have one entry per servo")
    if len(a.LEADER_SERVO_IDS) != len(a.LEADER_WINDOWS):
        raise ValueError("arm_spec.LEADER_WINDOWS does not have one entry per leader servo")
    for lo, hi in tuple(a.WINDOWS) + tuple(a.LEADER_WINDOWS):
        if not 0 <= lo <= hi <= a.TICKS_PER_REV - 1:
            raise ValueError(f"window {(lo, hi)} outside the register")
    if any(s not in (-1, 1) for s in a.JOINT_SIGNS):
        raise ValueError("arm_spec.JOINT_SIGNS takes -1 or 1 only")
    regs = {addr: name for name, (addr, _size) in a.STS_REGISTERS.items()}
    sizes = dict(a.STS_REGISTERS.values())
    for slot, addr, size in a.FINGERPRINT_SLOTS:
        if size and (addr not in regs or sizes[addr] != size):
            raise ValueError(f"fingerprint slot {slot}: register {addr} ({size} B) is not in STS_REGISTERS")
    if a.FINGERPRINT_SLOTS[0][0] != "ping":
        raise ValueError("the first fingerprint slot is the ping")
    if any(not 0 <= r < 64 for r in a.PASSTHROUGH_WRITE_REGISTERS):
        raise ValueError("a passthrough register outside 0..63")
    if tuple(a.SAFE_TORQUE_ENABLE_VALUES) != (0, 1):
        raise ValueError("register 40 takes {0, 1} in every variant (owner R5)")
    if a.PHASE_EXPECTED:
        raise ValueError("the per-model Phase byte check has no firmware code yet: B9's record brings it")
    validate_kernel_spec(a)


def tracker_laws(a, scale_pct=100):
    """The tracker's integer laws per joint (sim/tracker2.py ``_Law``): ``(law, stop)``, each a dict of
    Vq, Aq, Jq, Ac, Ae, Ac2, Ae2. ``scale_pct`` scales Vq and Aq as CONFIG key 4 does (never the stop)."""
    nv = a.TRACKER_NV

    def law(vq, aq, jq):
        ac = (aq * aq) // (2 * jq) + aq * nv
        ae = (aq * aq) // jq + aq * nv
        return {"Vq": vq, "Aq": aq, "Jq": jq, "Ac": ac, "Ae": ae, "Ac2": ac * ac, "Ae2": ae * ae}

    out = []
    for j in range(len(a.SERVO_IDS)):
        vq = max(1, a.TRACKER_VQ[j] * scale_pct // 100)
        aq = max(1, a.TRACKER_AQ[j] * scale_pct // 100)
        out.append((law(vq, aq, a.TRACKER_JQ[j]), law(a.TRACKER_VQ[j], a.TRACKER_STOP_AQ, a.TRACKER_STOP_JQ)))
    return out


def tracker_isqrt32_ok(a, scale_pct=100):
    """``(ok, worst)``: every radicand the tracker can form stays below 2³¹ for these limits and the bands
    ``SETPOINT_WINDOWS`` (sim/tracker2.py ``isqrt32_ok``), so the firmware's 32-bit square root is exact."""
    worst = 0
    for j, (law, stop) in enumerate(tracker_laws(a, scale_pct)):
        lo, hi = a.SETPOINT_WINDOWS[j]
        d = (hi - lo) * a.TRACKER_Q
        for L in (law, stop):
            worst = max(worst, L["Ac2"] + 2 * d * L["Aq"], L["Ae2"] + 2 * d * L["Aq"])
    return worst < (1 << 31), worst


def validate_kernel_spec(a):
    """The kernel constants the C core relies on (B08); a violation stops the render."""
    n = len(a.SERVO_IDS)
    for name in ("SETPOINT_V_TICKS_S", "TRACKER_VQ", "TRACKER_AQ", "TRACKER_JQ", "SETPOINT_WINDOWS"):
        if len(getattr(a, name)) != n:
            raise ValueError(f"arm_spec.{name} does not have one entry per servo")
    if a.A_STOP_TICKS_S2 != a.ACCELERATION_MOVING * 100:
        raise ValueError("A_STOP is MOVING's Acceleration × 100 (appendix protocol §5.4): re-derive both together")
    for name in ("ACCELERATION_MOVING", "ACCELERATION_TELEOP", "ACCELERATION_SETPOINT"):
        if not 1 <= getattr(a, name) <= 254:
            raise ValueError(f"arm_spec.{name} outside the Acceleration register")
    if any(not 0 < v <= a.GOAL_SPEED_CAP_STEPS for v in a.SETPOINT_V_TICKS_S):
        raise ValueError("R1's V_j must lie in 1 … Goal_Speed")
    for lo, hi in a.SETPOINT_WINDOWS:
        if not a.GOAL_EDGE_MARGIN_TICKS <= lo < hi <= a.TICKS_PER_REV - 1 - a.GOAL_EDGE_MARGIN_TICKS:
            raise ValueError(f"setpoint window {(lo, hi)} outside the command band")
    if not 0 < a.SPAN_MIN_US < a.SPAN_MAX_US or a.GENERATOR_GRACE_US <= 0 or a.H_TELE_US <= 0:
        raise ValueError("the generator's spans")
    for name, (lo, hi), default_us in (("LINK_TIMEOUT_MS_RANGE", a.LINK_TIMEOUT_MS_RANGE, a.T_LINK_US),
                                       ("TELEOP_TIMEOUT_MS_RANGE", a.TELEOP_TIMEOUT_MS_RANGE, a.T_STREAM_US)):
        if not 0 < lo <= hi or hi * 1000 != default_us:
            raise ValueError(f"arm_spec.{name}: the default is the range's upper end (tighten only)")
    if tuple(a.TRACKER_SCALE_PCT_RANGE) != (20, 100):
        raise ValueError("TRACKER_SCALE_PCT runs 20 … 100 (appendix protocol §3.2)")
    if a.STOP_KEY_DEBOUNCE_CYCLES < 1 or a.EXECUTOR_QUEUE_POINTS < 60:
        raise ValueError("the debounce and the executor queue")
    ok, worst = tracker_isqrt32_ok(a)
    if not ok:
        raise ValueError(f"isqrt32_ok: the tracker's largest radicand {worst} is not below 2^31 "
                         "(the firmware's 32-bit square root would be wrong for these limits)")
    validate_collision_spec(a)


COLLISION_SCOPE_NAMES = ("teleop", "setpoint", "program")
# What stands in arm_spec.py until B6 has measured: load units a N·m, and ticks off the goal a load unit, joints 2 to 4.
COLLISION_DESIGN_A = (204.0, 204.0, 340.0)
HANG_DESIGN = (-0.068, -0.082, -0.164)
# Times that hang, joints 2 to 4: the 2.6 the tower guard counts on (hat_bars.SAG_FACTOR). It reckons them with heavier links than the arm has by the weight
# calculation, so a torque that is really there may let the joint hang 1.11, 1.18 and 1.29 times as far (test_native_collision_bench.py::Fit).
HANG_MOST = (2.88, 3.08, 3.34)
FIT_RECORD = re.compile(r"(B6|X11)-\d{8}-\d+(,(B6|X11)-\d{8}-\d+)*")


def hangs_too_far(joint, hang, load):
    """What forbids an image with these two terms of joint 2, 3 or 4 (``hang`` ticks a load unit, ``load`` load units a N·m); None: nothing. The bench's
    evaluation asks it too (``b6_fit.py``)."""
    times, most = hang * load / HANG_DESIGN[joint - 2] / COLLISION_DESIGN_A[joint - 2], HANG_MOST[joint - 2]
    return f"joint {joint} hangs {times:.1f} times as far as designed, {most} is the most: a hold that adds so much would lift the arm" if times > most else None


def speed_steps(rad_s, a, name):
    """``⌊rad_s / RAD_PER_TICK⌋``: for an integer speed v (steps/s), |v|·RAD_PER_TICK ≤ rad_s ⇔ |v| ≤ it and
    |v|·RAD_PER_TICK > rad_s ⇔ |v| > it. Refused where the quotient lies too close to an integer to floor it
    safely in float64."""
    x = rad_s / a.RAD_PER_TICK
    if abs(x - round(x)) < 1e-6 and round(x) != 0:
        raise ValueError(f"{name} = {rad_s} rad/s lies on a whole number of steps/s; choose another value")
    return math.floor(x)


def validate_collision_spec(a):
    """The collision stop's constants (B16; appendix protocol §7.4) the C core relies on."""
    n = a.COLLISION_JOINTS
    if n != len(a.SERVO_IDS) - 1:
        raise ValueError("the collision stop judges every joint but the claw, the last servo")
    for name in ("COLLISION_A", "COLLISION_B", "COLLISION_C", "COLLISION_D", "COLLISION_THETA",
                 "COLLISION_OMEGA0_RAD_S", "HANG_TICKS_PER_LOAD"):
        values = getattr(a, name)
        if len(values) != n or not all(isinstance(v, float) and math.isfinite(v) for v in values):
            raise ValueError(f"arm_spec.{name}: one finite float per joint 1–{n}")
    if any(t <= 0.0 for t in a.COLLISION_THETA) or any(w < 0.0 for w in a.COLLISION_OMEGA0_RAD_S):
        raise ValueError("θ is positive and ω0 is not negative")
    for j, (k, load) in enumerate(zip(a.HANG_TICKS_PER_LOAD, a.COLLISION_A)):
        if j in (0, n - 1):
            if k != 0.0:
                raise ValueError("HANG_TICKS_PER_LOAD: joints 1 and 5 carry nothing")
        elif not k * load < 0.0:
            raise ValueError(f"HANG_TICKS_PER_LOAD: the goal of joint {j + 1} lies against what it carries")
        elif hangs_too_far(j + 1, k, load):
            raise ValueError(f"HANG_TICKS_PER_LOAD: {hangs_too_far(j + 1, k, load)}")
    scope = tuple(a.COLLISION_SCOPE_COMPILED)
    if "teleop" not in scope or len(set(scope)) != len(scope) or set(scope) - set(COLLISION_SCOPE_NAMES):
        raise ValueError("the compiled collision scope holds 'teleop' and may add 'setpoint', 'program' (§7.4)")
    if not 0.0 < a.COLLISION_VELOCITY_GATE_RAD_S or not 1 <= a.COLLISION_DEBOUNCE_CYCLES <= 255:
        raise ValueError("the collision gate and debounce")
    if not 0 <= a.COLLISION_STALE_CYCLES <= 254:
        raise ValueError("COLLISION_STALE_CYCLES: 0–254 (a joint's age saturates at 255, never seen)")
    rest_us = _us(a.COLLISION_TAIL_REST_S, "COLLISION_TAIL_REST_S")
    if rest_us <= a.COLLISION_DEBOUNCE_CYCLES * 1_000_000 // a.LOOP_HZ:
        raise ValueError("COLLISION_TAIL_REST_S outlasts the debounce: a count that starts at rest must complete")
    if _us(a.COLLISION_TAIL_MAX_S, "COLLISION_TAIL_MAX_S") < rest_us:
        raise ValueError("COLLISION_TAIL_MAX_S is at least COLLISION_TAIL_REST_S")
    if a.COLLISION_RELAX_SENDS < 1 or a.COLLISION_RELAX_RESEND_EVERY_S <= 0.0:
        raise ValueError("the relax sends")
    if not isinstance(a.COLLISION_PAYLOAD_G, int) or not 0 <= a.COLLISION_PAYLOAD_G <= 1000:
        raise ValueError("COLLISION_PAYLOAD_G: whole grams, a kilogram at the most")
    if a.COLLISION_FIT_RECORD is not None:
        if not isinstance(a.COLLISION_FIT_RECORD, str) or not FIT_RECORD.fullmatch(a.COLLISION_FIT_RECORD):
            raise ValueError("COLLISION_FIT_RECORD names the bench records of the fit (B6-20270101-1,…) or is None")
        if tuple(a.COLLISION_A[1:4]) == COLLISION_DESIGN_A or tuple(a.HANG_TICKS_PER_LOAD[1:4]) == HANG_DESIGN:
            raise ValueError("COLLISION_FIT_RECORD names a fit, and the model still has design values: the whole block of b6_fit.py goes in")
    if a.COLLISION_FIT_RECORD is None and tuple(a.COLLISION_SCOPE_COMPILED) != ("teleop",):
        raise ValueError("COLLISION_SCOPE_COMPILED: a model nobody has fitted is armed in no motion by itself")
    for name in ("GRAVITY_JOINT_XYZ", "GRAVITY_JOINT_RPY", "GRAVITY_JOINT_AXES", "GRAVITY_FIXED_ROT"):
        if len(getattr(a, name)) != n:
            raise ValueError(f"arm_spec.{name}: one entry per joint 1–{n}")
    if sorted(f for f, _m, _c in a.GRAVITY_LINK_MASSES) != list(range(1, n + 1)):
        raise ValueError("arm_spec.GRAVITY_LINK_MASSES: one mass per frame 1–5")
    speed_steps(a.COLLISION_VELOCITY_GATE_RAD_S, a, "COLLISION_VELOCITY_GATE_RAD_S")
    for w in a.COLLISION_OMEGA0_RAD_S:
        speed_steps(w, a, "COLLISION_OMEGA0_RAD_S")
    _us(a.COLLISION_SETTLE_WINDOW_S, "COLLISION_SETTLE_WINDOW_S")
    _us(a.COLLISION_RELAX_RESEND_EVERY_S, "COLLISION_RELAX_RESEND_EVERY_S")


def _for_arm_spec(header):
    """A generated-file header that names arm_spec.py as the source."""
    return header.replace("from native/protocol/bp_schema.py;", "from native/protocol/arm_spec.py;").replace(
        "change the schema and run", "change the arm spec and run")


def _c_init(values):
    return "{" + ", ".join(str(v) for v in values) + "}"


def render_arm_spec_h(a):
    validate_arm_spec(a)
    lo = [w[0] for w in a.WINDOWS]
    hi = [w[1] for w in a.WINDOWS]
    llo = [w[0] for w in a.LEADER_WINDOWS]
    lhi = [w[1] for w in a.LEADER_WINDOWS]
    known = 0
    for mask, _name in a.STATUS_BITS:
        known |= mask
    pass_lo = sum(1 << r for r in a.PASSTHROUGH_WRITE_REGISTERS if r < 32)
    pass_hi = sum(1 << (r - 32) for r in a.PASSTHROUGH_WRITE_REGISTERS if r >= 32)
    out = [_for_arm_spec(_c_header()), "#ifndef BP_ARM_SPEC_H\n#define BP_ARM_SPEC_H\n\n",
           "/* The arm spec of native/protocol/arm_spec.py: the V1 follower and its leader, as the\n"
           " * firmware's integer constants (spec B, B07a). Arrays are initialisers (..._INIT) in joint order. */\n\n"]

    def define(name, value, comment=None):
        out.append(f"#define {name} {value}" + (f" /* {comment} */" if comment else "") + "\n")

    define("BP_ARM_PROFILE", json.dumps(a.ARM_PROFILE))
    define("BP_ARM_SPEC_HASH_INIT", "{" + ", ".join(f"0x{x:02x}u" for x in arm_spec_hash(a)) + "}",
           "every constant of this arm spec (D6): sent in ARM_SPEC after every HELLO_ACK")
    define("BP_ARM_N_SERVOS", len(a.SERVO_IDS))
    define("BP_ARM_SERVO_IDS_INIT", _c_init(a.SERVO_IDS))
    define("BP_ARM_JOINT_SIGNS_INIT", _c_init(a.JOINT_SIGNS))
    define("BP_ARM_WINDOW_LO_INIT", _c_init(lo), "Min_Position_Limit, the provisioning fingerprint")
    define("BP_ARM_WINDOW_HI_INIT", _c_init(hi), "Max_Position_Limit")
    define("BP_TICKS_PER_REV", a.TICKS_PER_REV)
    define("BP_CENTER_TICK", a.CENTER_TICK)
    define("BP_LOOP_HZ", a.LOOP_HZ, "the driver runs 50 Hz (D-B5)")
    out.append("\n/* the goal write and the guard constants (the driver's defaults, compiled in: D-B10) */\n")
    for name in ("WRITE_ACCELERATION", "GOAL_SPEED_CAP_STEPS", "SEED_SPEED_STEPS", "BOOT_POSITION_TOLERANCE_TICKS",
                 "EDGE_REFUSE_MARGIN_TICKS", "TORQUE_ABORT_ERROR_TICKS", "GOAL_EDGE_MARGIN_TICKS",
                 "GOAL_EDGE_MARGIN_MAX_TICKS", "POST_ENERGISE_READ_ATTEMPTS", "BOOT_TORQUE_ON_ATTEMPTS"):
        define(f"BP_{name}", getattr(a, name))
    define("BP_READ_FAIL_STOP_US", _us(a.READ_FAIL_STOP_S, "READ_FAIL_STOP_S"))
    define("BP_BOOT_TORQUE_ON_RETRY_US", _us(a.BOOT_TORQUE_ON_RETRY_S, "BOOT_TORQUE_ON_RETRY_S"))
    out.append("\n/* servo models: every identity check accepts the set */\n")
    define("BP_STS3215_MODEL_NUMBER", a.STS3215_MODEL_NUMBER)
    define("BP_STS3250_MODEL_NUMBER", a.STS3250_MODEL_NUMBER)
    define("BP_STS_N_ACCEPTED_MODELS", len(a.STS_ACCEPTED_MODELS))
    define("BP_STS_ACCEPTED_MODELS_INIT", _c_init(a.STS_ACCEPTED_MODELS))
    out.append("\n/* the safety EEPROM of a provisioned follower (the provisioning tool's values) */\n")
    for name in ("ARM_MAX_TORQUE", "GRIPPER_MAX_TORQUE", "PROTECTION_CURRENT", "OVERLOAD_TORQUE", "RETURN_DELAY",
                 "RESPONSE_STATUS_LEVEL", "ANGULAR_RESOLUTION_SINGLE_TURN"):
        define(f"BP_{name}", getattr(a, name))
    define("BP_FP_MAX_TORQUE_INIT", _c_init(a.MAX_TORQUE_EXPECTED), "Max_Torque_Limit per joint")
    out.append("\n/* the leader (structurally limp, owner Q-B2) */\n")
    define("BP_LEADER_N_SERVOS", len(a.LEADER_SERVO_IDS))
    define("BP_LEADER_SERVO_IDS_INIT", _c_init(a.LEADER_SERVO_IDS))
    define("BP_LEADER_N_ACCEPTED_MODELS", len(a.LEADER_ACCEPTED_MODELS))
    define("BP_LEADER_ACCEPTED_MODELS_INIT", _c_init(a.LEADER_ACCEPTED_MODELS))
    define("BP_LEADER_WINDOW_LO_INIT", _c_init(llo))
    define("BP_LEADER_WINDOW_HI_INIT", _c_init(lhi))
    define("BP_LEADER_MAX_TORQUE", a.LEADER_MAX_TORQUE)
    out.append("\n/* the STS register map (address and size in bytes; little-endian words) */\n")
    for name, (addr, size) in a.STS_REGISTERS.items():
        define(f"BP_REG_{name}", addr)
        define(f"BP_REG_{name}_SIZE", size)
    define("BP_SIGN_BIT_POSITION", a.SIGN_BIT_POSITION)
    define("BP_SIGN_BIT_HOMING_OFFSET", a.SIGN_BIT_HOMING_OFFSET)
    define("BP_SIGN_BIT_LOAD", a.SIGN_BIT_LOAD)
    define("BP_CURRENT_UNREAD", f"({a.CURRENT_UNREAD})")
    out.append("\n/* register 40 (Torque_Enable) takes only these values, in every build variant */\n")
    define("BP_SAFE_TORQUE_ENABLE_N", len(a.SAFE_TORQUE_ENABLE_VALUES))
    define("BP_SAFE_TORQUE_ENABLE_INIT", _c_init(a.SAFE_TORQUE_ENABLE_VALUES))
    out.append("\n/* the status byte: the named bits in the bus module's table order; every other bit by value */\n")
    define("BP_STATUS_BITS_N", len(a.STATUS_BITS))
    define("BP_STATUS_BITS_INIT", _c_init(f"0x{m:02X}u" for m, _n in a.STATUS_BITS))
    for mask, name in a.STATUS_BITS:
        define(f"BP_STATUS_BIT_{name.upper()}", f"0x{mask:02X}u")
    define("BP_STATUS_KNOWN_MASK", f"0x{known:02X}u")
    out.append("\n/* the boot fingerprint (appendix protocol §6.1 G1/G2, §6.2) */\n")
    define("BP_FP_WINDOW_TOLERANCE_TICKS", a.FP_WINDOW_TOLERANCE_TICKS)
    define("BP_PHASE_MULTITURN_BIT", a.PHASE_MULTITURN_BIT)
    define("BP_FP_CHECK_RETURN_DELAY", 1 if a.RETURN_DELAY_CHECKED else 0, "B9 decides (FX-C9)")
    define("BP_FP_CHECK_PHASE_BYTE", 1 if a.PHASE_EXPECTED else 0, "B9's record brings it (FX-C9)")
    for index, (slot, _addr, _size) in enumerate(a.FINGERPRINT_SLOTS):
        define(f"BP_FP_SLOT_{slot.upper()}", index)
    define("BP_FP_SLOTS", len(a.FINGERPRINT_SLOTS))
    define("BP_FP_SLOT_REG_INIT", _c_init(addr for _s, addr, _z in a.FINGERPRINT_SLOTS))
    define("BP_FP_SLOT_SIZE_INIT", _c_init(size for _s, _a, size in a.FINGERPRINT_SLOTS), "0 = the ping")
    out.append("\n/* the provisioning passthrough's WRITE allowlist (appendix protocol §3.5; B10 enforces it) */\n")
    define("BP_PASSTHROUGH_WRITE_MASK_LO", f"0x{pass_lo:08X}u", "registers 0..31")
    define("BP_PASSTHROUGH_WRITE_MASK_HI", f"0x{pass_hi:08X}u", "registers 32..63")
    define("BP_PASSTHROUGH_REG40_N", len(a.PASSTHROUGH_REG40_VALUES))
    define("BP_PASSTHROUGH_REG40_INIT", _c_init(a.PASSTHROUGH_REG40_VALUES))
    out.append("\n/* the kernel (B08; appendix protocol §5): the per-mode Acceleration, the stop generator, the\n"
               " * watchdogs, the BOOT key, the event rates (compiled in, no wire switch: D-B10) */\n")
    for name in ("ACCELERATION_MOVING", "ACCELERATION_TELEOP", "ACCELERATION_SETPOINT", "A_STOP_TICKS_S2",
                 "T_STOP_CAP_US", "EXECUTOR_QUEUE_POINTS", "T_LINK_US", "T_STREAM_US", "T_IDLE_TORQUE_OFF_US",
                 "T_IDLE_RETRY_US", "SILENT_GOAL_TICKS", "STOP_KEY_DEBOUNCE_CYCLES", "PROBE_RETRY_US", "SETPOINT_REFUSED_EVENT_US",
                 "STATUS_BITS_EVENT_US", "HEALTH_WARN_TEMP_C", "HEALTH_WARN_CURRENT_RAW", "HEALTH_WARN_CURRENT_US",
                 "HEALTH_WARN_VOLTAGE_DV", "HEALTH_WARN_EVENT_US"):
        define(f"BP_{name}", getattr(a, name))
    define("BP_LINK_TIMEOUT_MS_MIN", a.LINK_TIMEOUT_MS_RANGE[0])
    define("BP_LINK_TIMEOUT_MS_MAX", a.LINK_TIMEOUT_MS_RANGE[1])
    define("BP_TELEOP_TIMEOUT_MS_MIN", a.TELEOP_TIMEOUT_MS_RANGE[0])
    define("BP_TELEOP_TIMEOUT_MS_MAX", a.TELEOP_TIMEOUT_MS_RANGE[1])
    out.append("\n/* the target generator and SETPOINT's acceptance R0–R4 (§5.4; owner MD1/MD2) */\n")
    for name in ("GENERATOR_GRACE_US", "H_TELE_US", "SPAN_MIN_US", "SPAN_MAX_US"):
        define(f"BP_{name}", getattr(a, name))
    define("BP_SETPOINT_V_INIT", _c_init(a.SETPOINT_V_TICKS_S), "R1's V_j, ticks/s")
    define("BP_SETPOINT_LO_INIT", _c_init(w[0] for w in a.SETPOINT_WINDOWS), "W_j = the window ∩ the command band")
    define("BP_SETPOINT_HI_INIT", _c_init(w[1] for w in a.SETPOINT_WINDOWS))
    out.append("\n/* the tracker (§5.4 „Tracker\"; owner MD6/MD8; compiled only with BP_TRACKER): Q8 per 10 ms cycle.\n"
               " * The render asserted isqrt32_ok for this table (largest radicand "
               f"{tracker_isqrt32_ok(a)[1]} < 2^31). */\n")
    define("BP_TRACKER_VQ_INIT", _c_init(a.TRACKER_VQ))
    define("BP_TRACKER_AQ_INIT", _c_init(a.TRACKER_AQ))
    define("BP_TRACKER_JQ_INIT", _c_init(a.TRACKER_JQ))
    for name in ("TRACKER_STOP_AQ", "TRACKER_STOP_JQ", "TRACKER_NV", "TRACKER_NLIN", "TRACKER_Q"):
        define(f"BP_{name}", getattr(a, name))
    define("BP_TRACKER_SCALE_PCT_MIN", a.TRACKER_SCALE_PCT_RANGE[0])
    define("BP_TRACKER_SCALE_PCT_MAX", a.TRACKER_SCALE_PCT_RANGE[1])
    out.append("\n/* the collision stop (B16; appendix protocol §7.4). The detector's constants and the per-joint\n"
               " * model of joints 1–5 (float32 literals; its B6 record: "
               f"{a.COLLISION_FIT_RECORD or 'none, design values'}). Scope: TELEOP once a B6 record\n"
               " * names the model (until then only what CONFIG key 1 asks for), plus CONFIG key 1's bits compiled in.\n"
               " * Speeds compare as integers: |ω| ≤ g ⇔ |vel| ≤ ⌊g / RAD_PER_TICK⌋. */\n")
    scope_bits = load()["bits"]["collision_scope"]
    compiled_add = sum(1 << scope_bits[name] for name in a.COLLISION_SCOPE_COMPILED if name != "teleop")
    define("BP_COLLISION_JOINTS", a.COLLISION_JOINTS)
    define("BP_COLLISION_FITTED", 0 if a.COLLISION_FIT_RECORD is None else 1,
           "0: armed only where CONFIG key 1 asks; a production build refuses it (collision.c)")
    define("BP_COLLISION_SCOPE_COMPILED_ADD", f"0x{compiled_add:X}u",
           "COLLISION_SCOPE_COMPILED " + " ".join(a.COLLISION_SCOPE_COMPILED))
    define("BP_COLLISION_GATE_STEPS", speed_steps(a.COLLISION_VELOCITY_GATE_RAD_S, a, "gate"),
           f"{a.COLLISION_VELOCITY_GATE_RAD_S} rad/s")
    define("BP_COLLISION_DEBOUNCE_CYCLES", a.COLLISION_DEBOUNCE_CYCLES)
    define("BP_COLLISION_STALE_CYCLES", a.COLLISION_STALE_CYCLES,
           "a position at most this many cycles old feeds the model; more missed in a row restart a count")
    define("BP_COLLISION_TAIL_REST_US", _us(a.COLLISION_TAIL_REST_S, "COLLISION_TAIL_REST_S"),
           "a path's end is judged until the arm has rested this long")
    define("BP_COLLISION_TAIL_MAX_US", _us(a.COLLISION_TAIL_MAX_S, "COLLISION_TAIL_MAX_S"),
           "and at most this long after its last point")
    define("BP_COLLISION_SETTLE_US", _us(a.COLLISION_SETTLE_WINDOW_S, "COLLISION_SETTLE_WINDOW_S"))
    define("BP_COLLISION_RELAX_EVERY_US", _us(a.COLLISION_RELAX_RESEND_EVERY_S, "COLLISION_RELAX_RESEND_EVERY_S"))
    define("BP_COLLISION_RELAX_SENDS", a.COLLISION_RELAX_SENDS)
    for name in ("A", "B", "C", "D", "THETA"):
        define(f"BP_COLLISION_{name}_INIT", _c_floats(getattr(a, f"COLLISION_{name}")))
    define("BP_COLLISION_OMEGA0_STEPS_INIT", _c_init(speed_steps(w, a, "omega0") for w in a.COLLISION_OMEGA0_RAD_S))
    define("BP_HANG_TICKS_PER_LOAD_INIT", _c_floats(a.HANG_TICKS_PER_LOAD),
           "goal - reading = k * load: what a hold at the measured position adds (bp_collision_hold)")
    define("BP_RAD_PER_TICK_F", _c_float(a.RAD_PER_TICK))
    out.append("\n/* the gravity model: the driver geometry's chain and link masses (arm_spec.py reads them from its\n"
               " * source), the fixed rotations as arm_spec computes them, the joint axes normalised */\n")
    define("BP_GRAVITY_M_S2", _c_float(a.GRAVITY_M_S2))
    define("BP_GRAVITY_JOINT_XYZ_INIT", "{" + ", ".join(_c_floats(v) for v in a.GRAVITY_JOINT_XYZ) + "}")
    define("BP_GRAVITY_FIXED_ROT_INIT",
           "{" + ", ".join("{" + ", ".join(_c_floats(row) for row in m) + "}" for m in a.GRAVITY_FIXED_ROT) + "}")
    define("BP_GRAVITY_JOINT_AXES_INIT", "{" + ", ".join(_c_floats(_unit(v)) for v in a.GRAVITY_JOINT_AXES) + "}")
    define("BP_GRAVITY_TORQUE_AXIS_INIT", _c_floats(_unit(a.GRAVITY_TORQUE_AXIS)))
    masses = sorted(a.GRAVITY_LINK_MASSES)
    define("BP_GRAVITY_MASS_FRAME_INIT", _c_init(f for f, _m, _c in masses))
    define("BP_GRAVITY_MASS_KG_INIT", _c_floats(m for _f, m, _c in masses))
    define("BP_GRAVITY_MASS_COM_INIT", "{" + ", ".join(_c_floats(c) for _f, _m, c in masses) + "}")
    out.append("\n#endif /* BP_ARM_SPEC_H */\n")
    return "".join(out)


def _c_float(value):
    """A float32 C literal of a float64 value: its shortest round-trip decimal, rounded to float by the compiler."""
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{value} is not a finite float")
    return repr(value) + "f"


def _c_floats(values):
    return "{" + ", ".join(_c_float(v) for v in values) + "}"


def _unit(axis):
    """An axis normalised the way the driver's ``_axis_rot`` does it (float64)."""
    norm = math.sqrt(sum(float(v) ** 2 for v in axis))
    return tuple(float(v) / norm for v in axis)


def _arm_literal(value):
    """A deterministic Python literal that keeps tuples tuples and floats exact."""
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, int):
        return repr(value)
    if isinstance(value, float):
        text = repr(value)
        if float(text) != value:
            raise ValueError(value)
        return text
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=True)
    if isinstance(value, tuple):
        items = [_arm_literal(v) for v in value]
        return "(" + items[0] + ",)" if len(items) == 1 else "(" + ", ".join(items) + ")"
    if isinstance(value, list):
        return "[" + ", ".join(_arm_literal(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_arm_literal(k)}: {_arm_literal(v)}" for k, v in value.items()) + "}"
    raise TypeError(type(value))


def render_arm_spec_py(a):
    validate_arm_spec(a)
    out = [_for_arm_spec(_py_header()),
           '"""The arm spec for the app (generated from native/protocol/arm_spec.py; stdlib only).\n\n'
           "The V1 follower and its leader: ids, names, limits, signs, the EEPROM windows, the\n"
           "models, the provisioned safety EEPROM, the guard constants and the boot-fingerprint slots.\n"
           '"""\n\n']
    for name, value in arm_spec_constants(a).items():
        out.append(f"{name} = {_arm_literal(value)}\n")
    out.append("\n# The hash of every constant above (owner decision D6): the board sends its own in ARM_SPEC after\n"
               "# every HELLO_ACK of an arm-link session; the arm link refuses a board whose value differs.\n"
               f'ARM_SPEC_HASH = bytes.fromhex("{arm_spec_hash(a).hex()}")\n\n\n'
               "def arm_spec_matches(arm_spec_hash) -> bool:\n"
               '    """True when a board\'s ``ARM_SPEC.arm_spec_hash`` is this build\'s arm spec (8 bytes, equal)."""\n'
               "    return isinstance(arm_spec_hash, (bytes, bytearray)) and bytes(arm_spec_hash) == ARM_SPEC_HASH\n")
    return "".join(out)


def render_arm_spec_all(module=None):
    """The arm spec's generated files: {repo-relative path: text}."""
    a = module or load_arm_spec()
    return {OUT_ARM_SPEC_H: render_arm_spec_h(a), OUT_ARM_SPEC_PY: render_arm_spec_py(a)}


def _guard_vectors():
    """The guard-vector generator (``vectors/gen_guard_vectors.py``), imported on first use."""
    vectors = os.path.join(HERE, "vectors")
    for path in (HERE, vectors):
        if path not in sys.path:
            sys.path.insert(0, path)
    import gen_guard_vectors  # noqa: PLC0415 (loads today's driver read-only; only render and check need it)
    return gen_guard_vectors


def _kernel_vectors():
    """The kernel-vector generator (``vectors/gen_kernel_vectors.py``, B08), imported on first use."""
    vectors = os.path.join(HERE, "vectors")
    for path in (HERE, vectors):
        if path not in sys.path:
            sys.path.insert(0, path)
    import gen_kernel_vectors  # noqa: PLC0415
    return gen_kernel_vectors


def _collision_vectors():
    """The collision stop's vector generator (``vectors/gen_collision_vectors.py``, B16), imported on first use."""
    _kernel_vectors()
    import gen_collision_vectors  # noqa: PLC0415
    return gen_collision_vectors


# A child interpreter that renders the kernel and collision vectors from a fresh ``arm_spec_gen.py`` text
# (stdin), put in place of the package's module before any reference imports it (FW-8).
_KERNEL_VECTORS_CHILD = r"""
import json, sys, types
protocol, vectors, fast = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
sys.path[:0] = [protocol, vectors]
import edubotics_boardproto
module = types.ModuleType("edubotics_boardproto.arm_spec_gen")
module.__file__ = "<arm_spec_gen.py as render.py renders it>"
exec(compile(sys.stdin.read(), module.__file__, "exec"), module.__dict__)
sys.modules[module.__name__] = module
edubotics_boardproto.arm_spec_gen = module
import gen_collision_vectors, gen_kernel_vectors
json.dump({**gen_kernel_vectors.render_all(fast=fast), **gen_collision_vectors.render_all()}, sys.stdout)
"""


def _kernel_vectors_from(arm_spec_gen_text, fast):
    """The kernel vectors the references compute from ``arm_spec_gen_text`` (not the file on disk)."""
    done = subprocess.run([sys.executable, "-c", _KERNEL_VECTORS_CHILD, HERE, os.path.join(HERE, "vectors"),
                           "1" if fast else "0"], input=arm_spec_gen_text, capture_output=True, text=True,
                          check=False)
    if done.returncode != 0:
        raise RuntimeError("the kernel vectors could not be rendered from the new arm spec:\n" + done.stderr)
    return json.loads(done.stdout)


def generated_files(fast=True):
    """Every generated file beside the protocol codec: the arm spec, the guard vectors and the kernel and
    collision vectors, in ONE pass (FW-8): the kernel vectors are computed by the references from the
    ``arm_spec_gen.py`` this run renders — in process while the file on disk already holds it, else in a
    child interpreter that is handed the new text. ``fast`` reuses a fuzz block's stored hash while its
    parameters and the arm spec's values are unchanged (``gen_kernel_vectors.render_all``)."""
    out = render_arm_spec_all()
    out.update(_guard_vectors().render_all())
    if _read(OUT_ARM_SPEC_PY) == out[OUT_ARM_SPEC_PY]:
        out.update(_kernel_vectors().render_all(fast=fast))
        out.update(_collision_vectors().render_all())
    else:
        out.update(_kernel_vectors_from(out[OUT_ARM_SPEC_PY], fast))
    return out


# ════════════════════════════════════════════════════════════════════════════
# driver
# ════════════════════════════════════════════════════════════════════════════
def render_all(data=None):
    """Every generated file: {repo-relative path: text}."""
    data = data or load()
    return {
        OUT_BP_MSGS_H: render_c_header(data),
        OUT_BP_MSGS_C: render_c_source(data),
        OUT_BP_CODES_H: render_c_codes(data),
        OUT_FLAT_H: render_flat_header(data),
        OUT_FLAT_C: render_flat_source(data),
        OUT_PY_CODEC: render_py_codec(data),
        OUT_PY_CODES: render_py_codes(data),
        OUT_VECTORS: render_vectors(data),
    }


def _read(rel):
    path = os.path.join(REPO, rel)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def drift(rendered=None, generated=None):
    """Repo-relative paths whose content differs from the rendering (plus a changed frozen layout).

    ``rendered`` stands in for ``render_all()`` and ``generated`` for ``generated_files()``."""
    data = load()
    rendered = rendered or render_all(data)
    bad = [rel for rel, text in rendered.items() if _read(rel) != text]
    frozen = _read(FROZEN_BOOTSTRAP)
    if frozen is None or frozen != render_frozen(bootstrap_layout(data)):
        bad.append(FROZEN_BOOTSTRAP)
    bad += [rel for rel, text in (generated or generated_files()).items() if _read(rel) != text]
    return bad


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a generated file or a frozen layout drifted")
    parser.add_argument("--freeze-bootstrap", action="store_true",
                        help="write FROZEN-BOOTSTRAP.json (refuses to overwrite an existing one)")
    args = parser.parse_args(argv)
    if args.freeze_bootstrap:
        path = os.path.join(REPO, FROZEN_BOOTSTRAP)
        if os.path.exists(path):
            print(f"{FROZEN_BOOTSTRAP} exists; a frozen layout is never rewritten", file=sys.stderr)
            return 2
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(render_frozen(bootstrap_layout()))
        print(f"wrote {FROZEN_BOOTSTRAP}")
        return 0
    rendered = render_all()
    generated = generated_files()
    if args.check:
        bad = drift(rendered, generated)
        for rel in bad:
            print(f"drift: {rel}", file=sys.stderr)
        if bad:
            print("run: python3 native/protocol/render.py (a frozen layout changes only with a new protocol "
                  "version)", file=sys.stderr)
            return 1
        print(f"render.py --check: {len(rendered) + len(generated)} generated files current, "
              "bootstrap layouts frozen")
        return 0
    rendered.update(generated)
    for rel, text in rendered.items():
        path = os.path.join(REPO, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if _read(rel) != text:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
