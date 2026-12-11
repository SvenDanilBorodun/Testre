#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Generate the guard vectors of the firmware core from today's driver (spec B, B07a; B07 extends).

    python3 native/protocol/vectors/gen_guard_vectors.py            # write vectors/guards/*.json
    python3 native/protocol/vectors/gen_guard_vectors.py --check    # exit 1 on drift

``render.py`` (and so ``render.py --check``) writes and checks these files too.

Families (appendix protocol §6.3):
  reg40_span   (addr 0..60, len 1..8, byte at 40 ∈ {0, 1, 2, 127, 128, 255}) → allowed; the oracle is
               the bus module's ``assert_safe_torque_enable``.
  probe        register snapshots of the six follower servos — a provisioned arm and every single-field
               deviation, missing replies at each position, wrong models, whole factory and leader
               servos, cross-servo pairs → (ok, first failing servo, code, register, read, expected);
               the oracle is the driver's own ``probe_bus`` (its verdict order), extended by §6.2's
               EEPROM checks after it: a firmware verdict differs from the driver's only on a snapshot
               the driver accepts.
  status_bits  0..255 → the named bits in the bus module's table order and the unnamed remainder; the
               oracle is ``describe_error_bits``, which the decomposition must reproduce word for word.
  fbus         the servo-bus codec: every packet the firmware builds and every status reply it parses,
               byte for byte against ``FeetechBus`` (its ``write``/``sync_write`` refuse a bad register-40
               byte before anything is framed).

B07 (the torque-on guards, appendix protocol §6.1 G3–G7, over the decoded domain −32767…32767, FX-C8):
  edge         tick −32767..32767 × margin {0, 1, 39, 40, 41, 2046, 2047} → parked; the oracle is the
               driver's ``edge_parked_joints``.
  edge_gate    torque belief mask × bus-fault latch × present sets → the joints a torque-on refuses
               ``edge``; the oracle is the driver's own ``_seed_goal_from_present_locked`` (the transition
               gate ``_torque_on and not _bus_fault`` around ``edge_parked_joints``) on a stand-in node.
  wrong_way    error −36862..36862 (goal = clamp(error, 0, 4095), present = goal − error) × threshold
               {0, 1, 401, 2047, 2048, 2049, 3000, 4094, 4095} → bool; the oracle is ``wrong_way_joints``.
  clamp        tick −32767..32767 (the register range 0..4095 and beyond it) × margin {0, 1, 127, 128, 129,
               130} → the written tick; the oracle is ``rad_to_command_tick`` of the tick's own radian.
  seed         present −32767..32767 × the six joints → (written Goal_Position, effective goal); the oracle
               is the driver's ``_seed_goal_from_present_locked``.
  band         present −32767..32767 × the six joints' windows × tolerance {0, 400, 4096} → ok; the oracle
               is the band test of the driver's ``probe_bus`` (proven against ``probe_bus`` itself).

Every case of reg40_span, probe, status_bits, fbus and edge_gate is one line of integers, so the C
runner reads it with a small scanner. The full-domain families (edge, wrong_way, clamp, seed, band)
would not fit the board's flash that way, so their expected outputs are written as RUNS — per
parameter set, contiguous stretches of the swept value on which every output is ``v0 + slope·(x −
start)`` — a lossless encoding: the runner still computes and compares every single case. Each file
carries the FNV-1a (32 bit, one round per output word, the review-B harness's convention) hash of
the driver's outputs in domain order; the C runner prints the hash of its own outputs, which is what
the QEMU run of ``build.sh --qemu-vectors`` compares (FX-B4). Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROTOCOL = os.path.dirname(_HERE)
_REPO = os.path.dirname(os.path.dirname(_PROTOCOL))
for _p in (_PROTOCOL, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import driver_ref  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402

OUT_DIR = "native/protocol/vectors/guards"
FAMILIES = ("reg40_span", "probe", "status_bits", "fbus", "edge", "edge_gate", "wrong_way", "clamp", "seed", "band")
NOTICE = ("GENERATED — do not edit. Rendered by native/protocol/vectors/gen_guard_vectors.py from today's "
          "driver (native/protocol/reference_paths.py) and native/protocol/arm_spec.py.")

FNV_OFFSET = 2166136261
FNV_PRIME = 16777619


def fnv1a(words):
    """FNV-1a over 32-bit words (one xor and one multiply per word); negative words as two's complement."""
    h = FNV_OFFSET
    for w in words:
        h ^= w & 0xFFFFFFFF
        h = (h * FNV_PRIME) & 0xFFFFFFFF
    return h


def out_path(family):
    return f"{OUT_DIR}/{family}.json"


def _header(family, meta):
    """The opening lines of a vector file: the notice, the family, then its meta keys."""
    lines = ["{", f'"notice": {json.dumps(NOTICE, ensure_ascii=False)},', f'"family": "{family}",']
    for key, value in meta.items():
        lines.append(f'"{key}": {json.dumps(value, ensure_ascii=False)},')
    return lines


def _file(family, meta, rows, outputs, extra=None):
    """One vector file: a header, optional extra arrays, then one case per line."""
    lines = _header(family, meta)
    lines.append(f'"count": {len(rows)},')
    lines.append(f'"hash": "{fnv1a(w for out in outputs for w in out):08x}",')
    for key, arr in (extra or {}).items():
        lines.append(f'"{key}": [')
        lines.append(",\n".join(json.dumps(r, separators=(",", ":")) for r in arr))
        lines.append("],")
    lines.append('"cases": [')
    lines.append(",\n".join(json.dumps(r, separators=(",", ":")) for r in rows))
    lines.append("]")
    lines.append("}")
    return "\n".join(lines) + "\n"


# ════════════════════════════════════════════════════════════════════════════
# reg40_span
# ════════════════════════════════════════════════════════════════════════════
REG40_ADDRS = range(0, 61)
REG40_LENS = range(1, 9)
REG40_BYTES = (0, 1, 2, 127, 128, 255)
# Every byte of the payload but the one landing in register 40 carries this value, and the buffer
# the C runner hands over is 16 bytes long with the register-40 byte placed even where the
# payload does not reach it: an implementation that reads the wrong index or one past the end
# (mutant 7) then reads a forbidden value instead of a harmless one.
REG40_FILLER = 0x80
REG40_BUFFER = 16


def reg40_buffer(addr, byte):
    buf = [REG40_FILLER] * REG40_BUFFER
    index = arm_spec.STS_REGISTERS["TORQUE_ENABLE"][0] - addr
    if 0 <= index < REG40_BUFFER:
        buf[index] = byte
    return buf


def reg40_rows():
    fb = driver_ref.load_bus()
    rows, outputs = [], []
    for addr in REG40_ADDRS:
        for length in REG40_LENS:
            for byte in REG40_BYTES:
                data = bytes(reg40_buffer(addr, byte)[:length])
                try:
                    fb.assert_safe_torque_enable(addr, data)
                    allowed = 1
                except ValueError:
                    allowed = 0
                rows.append([addr, length, byte, allowed])
                outputs.append([allowed])
    return rows, outputs


def render_reg40():
    rows, outputs = reg40_rows()
    meta = {"columns": ["addr", "len", "byte_at_40", "allowed"], "filler": REG40_FILLER, "buffer": REG40_BUFFER,
            "oracle": "bus module assert_safe_torque_enable"}
    return _file("reg40_span", meta, rows, outputs)


# ════════════════════════════════════════════════════════════════════════════
# probe
# ════════════════════════════════════════════════════════════════════════════
SLOTS = arm_spec.FINGERPRINT_SLOTS
SLOT_INDEX = {name: i for i, (name, _a, _s) in enumerate(SLOTS)}
SLOT_REGISTER = {name: addr for name, addr, _s in SLOTS}
SLOT_SIZE = {name: size for name, _a, size in SLOTS}
DRIVER_READ_SLOTS = ("mode", "phase", "min_limit", "max_limit", "present", "firmware", "angular_resolution")
N = len(arm_spec.SERVO_IDS)


def extended_slots(return_delay_checked):
    """The §6.2 registers judged after the driver's verdict, in the order of §6.2's list."""
    names = ["max_torque", "protection_current", "overload_torque"]
    if return_delay_checked:
        names.append("return_delay")
    names.append("response_level")
    return tuple(names)


EXTENDED_CODE = {
    "max_torque": codes.PROBE_MAX_TORQUE, "protection_current": codes.PROBE_PROTECTION_CURRENT,
    "overload_torque": codes.PROBE_OVERLOAD_TORQUE, "return_delay": codes.PROBE_RETURN_DELAY,
    "response_level": codes.PROBE_RESPONSE_LEVEL,
}


def extended_expected(name, index):
    return {
        "max_torque": arm_spec.MAX_TORQUE_EXPECTED[index], "protection_current": arm_spec.PROTECTION_CURRENT,
        "overload_torque": arm_spec.OVERLOAD_TORQUE, "return_delay": arm_spec.RETURN_DELAY,
        "response_level": arm_spec.RESPONSE_STATUS_LEVEL,
    }[name]


def sm_decode(raw, sign_bit):
    """The bus module's sign-magnitude decode (the reference for ``present``)."""
    return driver_ref.load_bus().decode_sign_magnitude(raw, sign_bit)


def sm_encode(value, sign_bit=arm_spec.SIGN_BIT_POSITION):
    return driver_ref.load_bus().encode_sign_magnitude(value, sign_bit)


def home_ticks():
    """Present positions of the provisioned base arm: HOME with the claw open (the driver's rounding)."""
    q = list(arm_spec.HOME_JOINTS_RAD) + [arm_spec.GRIPPER_OPEN_RAD]
    return [arm_spec.CENTER_TICK + int(round(q[i] * arm_spec.JOINT_SIGNS[i] / arm_spec.RAD_PER_TICK)) for i in range(N)]


def base_arm():
    """A provisioned V1 at HOME: one dict of slot values per servo (the design's model mix)."""
    present = home_ticks()
    models = (777, 2825, 2825, 777, 777, 777)
    arm = []
    for i in range(N):
        lo, hi = arm_spec.WINDOWS[i]
        arm.append({
            "ping": 1, "model": models[i], "mode": 0, "phase": 0, "min_limit": lo, "max_limit": hi,
            "present": sm_encode(present[i]), "firmware": 3 | (10 << 8),
            "angular_resolution": arm_spec.ANGULAR_RESOLUTION_SINGLE_TURN,
            "max_torque": arm_spec.MAX_TORQUE_EXPECTED[i], "protection_current": arm_spec.PROTECTION_CURRENT,
            "overload_torque": arm_spec.OVERLOAD_TORQUE, "return_delay": arm_spec.RETURN_DELAY,
            "response_level": arm_spec.RESPONSE_STATUS_LEVEL,
        })
    return arm


# The factory register set of appendix protocol §9.1 (ASSUMPTION until B9): an unprovisioned servo.
FACTORY = {"mode": 0, "phase": 0, "min_limit": 0, "max_limit": 4095, "angular_resolution": 1, "max_torque": 1000,
           "protection_current": 511, "overload_torque": 80, "return_delay": 250, "response_level": 1}


def apply(base, deviations):
    arm = [dict(s) for s in base]
    for index, name, value in deviations:
        arm[index][name] = value
    return arm


def _identity_finding(i, s):
    """Ping and model of one servo (steps 2–3); None when there is no finding."""
    sid = arm_spec.SERVO_IDS[i]
    if s["ping"] != 1:
        return (0, sid, codes.PROBE_MISSING, 0, 0, 0)
    if s["model"] < 0 or s["model"] not in arm_spec.STS_ACCEPTED_MODELS:
        return (0, sid, codes.PROBE_MODEL, SLOT_REGISTER["model"], max(s["model"], 0), 0)
    return None


def _driver_finding(i, s):
    """Step 4 for one servo: the driver's provisioning fingerprint and boot plausibility."""
    sid = arm_spec.SERVO_IDS[i]
    tol, margin = arm_spec.BOOT_POSITION_TOLERANCE_TICKS, arm_spec.EDGE_REFUSE_MARGIN_TICKS
    for name in DRIVER_READ_SLOTS:
        if s[name] < 0:
            return (0, sid, codes.PROBE_READ_FAILED, SLOT_REGISTER[name], 0, 0)
    if s["mode"] != 0:
        return (0, sid, codes.PROBE_MODE, SLOT_REGISTER["mode"], s["mode"], 0)
    bit = 1 << arm_spec.PHASE_MULTITURN_BIT
    if s["phase"] & bit:
        return (0, sid, codes.PROBE_PHASE, SLOT_REGISTER["phase"], s["phase"], s["phase"] & ~bit)
    lo_exp, hi_exp = arm_spec.WINDOWS[i]
    if abs(s["min_limit"] - lo_exp) > arm_spec.FP_WINDOW_TOLERANCE_TICKS:
        return (0, sid, codes.PROBE_WINDOW, SLOT_REGISTER["min_limit"], s["min_limit"], lo_exp)
    if abs(s["max_limit"] - hi_exp) > arm_spec.FP_WINDOW_TOLERANCE_TICKS:
        return (0, sid, codes.PROBE_WINDOW, SLOT_REGISTER["max_limit"], s["max_limit"], hi_exp)
    present = sm_decode(s["present"], arm_spec.SIGN_BIT_POSITION)
    if not (lo_exp - tol <= present <= hi_exp + tol):
        return (0, sid, codes.PROBE_BAND, SLOT_REGISTER["present"], s["present"], 0)
    if margin > 0 and min(present, arm_spec.TICKS_PER_REV - 1 - present) < margin:
        return (0, sid, codes.PROBE_EDGE_AT_BOOT, SLOT_REGISTER["present"], s["present"], 0)
    return None


def _extended_finding(i, s, return_delay_checked):
    """Step 5 for one servo: the extended EEPROM set of §6.2, its reads first."""
    sid = arm_spec.SERVO_IDS[i]
    names = extended_slots(return_delay_checked)
    for name in names:
        if s[name] < 0:
            return (0, sid, codes.PROBE_READ_FAILED, SLOT_REGISTER[name], 0, 0)
    for name in names:
        expected = extended_expected(name, i)
        if s[name] != expected:
            return (0, sid, EXTENDED_CODE[name], SLOT_REGISTER[name], s[name], expected)
    return None


def reference_verdict(arm, return_delay_checked=arm_spec.RETURN_DELAY_CHECKED):
    """The firmware's rule in Python: the driver's order, then §6.2's checks. (ok, servo, code, reg, read, expected)."""
    if not any(s["ping"] == 1 for s in arm):
        return (0, 0, codes.PROBE_ALL_SILENT, 0, 0, 0)
    for i, s in enumerate(arm):
        if s["ping"] != 1:
            return (0, arm_spec.SERVO_IDS[i], codes.PROBE_MISSING, 0, 0, 0)
    for step in (_identity_finding, _driver_finding,
                 lambda i, s: _extended_finding(i, s, return_delay_checked)):
        for i, s in enumerate(arm):
            found = step(i, s)
            if found:
                return found
    return (1, 0, codes.PROBE_OK, 0, 0, 0)


def reference_servo_verdict(i, s, return_delay_checked=arm_spec.RETURN_DELAY_CHECKED):
    """One servo's own verdict (HELLO_ACK's per-servo fp fields): servo = its id in every case."""
    return (_identity_finding(i, s) or _driver_finding(i, s) or _extended_finding(i, s, return_delay_checked)
            or (1, arm_spec.SERVO_IDS[i], codes.PROBE_OK, 0, 0, 0))


# The driver's refusal sentences, classified. Exactly one pattern must match every refusal; a
# sentence the driver starts to word differently fails the generator instead of being misfiled.
_DRIVER_VERDICTS = (
    (re.compile(r"^\[FEHLER\] Kein Servo antwortet\."), codes.PROBE_ALL_SILENT),
    (re.compile(r"^\[FEHLER\] Servo\(s\) \[(\d+)[,\]]"), codes.PROBE_MISSING),
    (re.compile(r"^\[FEHLER\] Unerwartetes Servomodell am Bus: \[\((\d+), (None|\d+)\)"), codes.PROBE_MODEL),
    (re.compile(r"^\[FEHLER\] Servo (\d+): EEPROM-Kontrolle fehlgeschlagen \(no reply to READ of register (\d+)\)"),
     codes.PROBE_READ_FAILED),
    (re.compile(r"^\[FEHLER\] Servo (\d+): Betriebsmodus (\d+) statt Positionsmodus"), codes.PROBE_MODE),
    (re.compile(r"^\[FEHLER\] Servo (\d+): Multi-Turn-Modus aktiv \(Phase-Bit 4\)"), codes.PROBE_PHASE),
    (re.compile(r"^\[FEHLER\] Servo (\d+): EEPROM-Positionsgrenzen \[(\d+), (\d+)\] passen nicht zur erwarteten "
                r"Provisionierung \[(\d+), (\d+)\]"), codes.PROBE_WINDOW),
    (re.compile(r"^\[FEHLER\] Servo (\d+): Gelenk steht bei (-?\d+) statt im erwarteten Bereich \[(\d+), (\d+)\]"),
     codes.PROBE_BAND),
    (re.compile(r"^\[FEHLER\] Gelenk (\d+) \(Tick (-?\d+)\) steht genau am Rand des Positionsbereichs"),
     codes.PROBE_EDGE_AT_BOOT),
)


def classify_driver(message):
    """``(code, servo, groups)`` of a driver refusal sentence; raises when no pattern or several match."""
    hits = [(code, m) for pattern, code in _DRIVER_VERDICTS for m in [pattern.match(message)] if m]
    if len(hits) != 1:
        raise ValueError(f"cannot classify the driver's probe verdict ({len(hits)} matches): {message!r}")
    code, m = hits[0]
    servo = 0 if code == codes.PROBE_ALL_SILENT else int(m.group(1))
    return code, servo, m.groups()


def driver_verdict(arm):
    """The driver's ``probe_bus`` on the snapshot: (ok, servo, code, groups)."""
    servos = {arm_spec.SERVO_IDS[i]: s for i, s in enumerate(arm)}
    ok, message, _notes = driver_ref.run_probe(servos, SLOTS)
    if ok:
        return 1, 0, codes.PROBE_OK, ()
    code, servo, groups = classify_driver(message)
    return 0, servo, code, groups


def detail_agrees(ref, groups):
    """The reference's (register, read) of a driver refusal equals what the driver's sentence says."""
    _ok, _servo, code, reg, read, expected = ref
    if code == codes.PROBE_MODEL:
        return read == (0 if groups[1] == "None" else int(groups[1]))
    if code == codes.PROBE_READ_FAILED:
        return reg == int(groups[1])
    if code == codes.PROBE_MODE:
        return read == int(groups[1])
    if code == codes.PROBE_WINDOW:
        lo, hi, lo_exp, hi_exp = (int(g) for g in groups[1:5])
        return (reg, read, expected) in ((9, lo, lo_exp), (11, hi, hi_exp))
    if code in (codes.PROBE_BAND, codes.PROBE_EDGE_AT_BOOT):
        return sm_decode(read, arm_spec.SIGN_BIT_POSITION) == int(groups[1])
    return True


def _present_values(index):
    lo, hi = arm_spec.WINDOWS[index]
    tol = arm_spec.BOOT_POSITION_TOLERANCE_TICKS
    ticks = {lo - tol - 1, lo - tol, lo - tol + 1, hi + tol - 1, hi + tol, hi + tol + 1, lo, hi,
             0, 1, 38, 39, 40, 41, 4054, 4055, 4056, 4057, 4094, 4095, 4096, 8191, 32767, -1, -40, -400, -32767}
    raws = {sm_encode(t) for t in ticks if -32767 <= t <= 32767}
    raws |= {0x8000, 0xFFFF, 0x7FFF}       # −0, −32767, +32767 as raw words
    return sorted(raws)


def _single_values(index):
    """name → the values one field takes in the single-deviation set (the base value excluded later)."""
    lo, hi = arm_spec.WINDOWS[index]
    return {
        "ping": [0],
        "model": [0, 1, 776, 778, 2824, 2826, 1000, 0xFFFF] + list(arm_spec.STS_ACCEPTED_MODELS),
        "mode": [1, 2, 3, 4, 0x80, 0xFF],
        "phase": [0x01, 0x02, 0x04, 0x08, 0x10, 0x11, 0x1F, 0x20, 0x40, 0x80, 0xEF, 0xFF],
        "min_limit": sorted({max(0, lo + d) for d in (-3, -2, -1, 1, 2, 3)} | {0, 4095, 0x8000, 0xFFFF}),
        "max_limit": sorted({max(0, hi + d) for d in (-3, -2, -1, 1, 2, 3)} | {0, 4095, 0x8000, 0xFFFF}),
        "present": _present_values(index),
        "firmware": [3 | (9 << 8), 0, 0xFFFF],
        "angular_resolution": [0, 2, 3, 0xFF],
        "max_torque": [0, 1, 149, 150, 151, 799, 800, 801, 1000, 0xFFFF],
        "protection_current": [0, 309, 310, 311, 511, 0xFFFF],
        "overload_torque": [0, 79, 80, 81, 0xFF],
        "return_delay": [0, 1, 250, 0xFF],
        "response_level": [0, 1, 2, 0xFF],
    }


# Deviation kinds used in the cross-servo pairs: one representative per verdict.
def _pair_kinds(index):
    lo, hi = arm_spec.WINDOWS[index]
    tol = arm_spec.BOOT_POSITION_TOLERANCE_TICKS
    return [
        ("ping", 0), ("model", 0), ("mode", 1), ("phase", 0x10), ("min_limit", lo + 2), ("max_limit", hi - 2),
        ("present", sm_encode(hi + tol + 1)), ("present", sm_encode(0)), ("firmware", -1), ("max_torque", 0),
        ("protection_current", 0), ("overload_torque", 0), ("response_level", 0), ("max_torque", -1),
        ("response_level", -1),
    ]


def probe_cases():
    """``(base arm, cases)``: every case a list of deviations (servo index, slot name, value) from the base."""
    base = base_arm()
    cases = [[]]
    for i in range(N):
        for name, values in _single_values(i).items():
            for value in values:
                if value != base[i][name]:
                    cases.append([(i, name, value)])
        for name, _a, size in SLOTS:
            if size:
                cases.append([(i, name, -1)])                       # no reply to that read
        cases.append([(i, k, v) for k, v in FACTORY.items()])  # a factory servo at index i
        cases.append([(i, "max_torque", arm_spec.LEADER_MAX_TORQUE)])    # a servo provisioned as a leader
    cases.append([(i, "ping", 0) for i in range(N)])                      # nothing answers
    for i in range(N):
        cases.append([(j, "ping", 0) for j in range(N) if j != i])        # only servo i answers
    cases.append([(i, k, v) for i in range(N) for k, v in FACTORY.items()])  # a factory arm
    cases.append([(i, "max_torque", arm_spec.LEADER_MAX_TORQUE) for i in range(N)])    # a whole leader arm
    for a in range(N):
        for b in range(N):
            if a == b:
                continue
            for ka in _pair_kinds(a):
                for kb in _pair_kinds(b):
                    cases.append([(a, ka[0], ka[1]), (b, kb[0], kb[1])])
    rng = random.Random(0xB07A)
    for _ in range(400):                                                  # seeded multi-field mixes
        devs = []
        for _k in range(rng.randint(2, 5)):
            i = rng.randrange(N)
            name, values = rng.choice(list(_single_values(i).items()))
            devs.append((i, name, rng.choice(values + [-1]) if SLOT_SIZE[name] else rng.choice(values)))
        cases.append(devs)
    seen, unique = set(), []
    for devs in cases:
        key = tuple(devs)
        if key not in seen:
            seen.add(key)
            unique.append(devs)
    return base, unique


def probe_rows(return_delay_checked=arm_spec.RETURN_DELAY_CHECKED):
    """The probe family: (base rows, case rows, arm outputs, per-servo outputs). Raises when the reference
    and the driver differ, or when the arm's finding is not its servo's own verdict."""
    base, cases = probe_cases()
    extended = {EXTENDED_CODE[n] for n in extended_slots(return_delay_checked)} | {codes.PROBE_READ_FAILED}
    rows, outputs, servo_outputs = [], [], []
    for devs in cases:
        arm = apply(base, devs)
        ref = reference_verdict(arm, return_delay_checked)
        d_ok, d_servo, d_code, groups = driver_verdict(arm)
        if d_ok:
            if not (ref[0] == 1 or ref[2] in extended):
                raise AssertionError(f"driver accepts, reference refuses with a driver code: {devs} → {ref}")
        elif (ref[0], ref[1], ref[2]) != (d_ok, d_servo, d_code) or not detail_agrees(ref, groups):
            raise AssertionError(f"reference {ref} differs from the driver {(d_ok, d_servo, d_code, groups)}: {devs}")
        per_servo = [reference_servo_verdict(i, s, return_delay_checked) for i, s in enumerate(arm)]
        if ref[0] == 1:
            if not all(v[0] == 1 for v in per_servo):
                raise AssertionError(f"arm accepted but a servo refused: {devs}")
        elif ref[2] != codes.PROBE_ALL_SILENT and per_servo[arm_spec.SERVO_IDS.index(ref[1])] != ref:
            raise AssertionError(f"the arm's finding {ref} is not its servo's own verdict: {devs}")
        flat = []
        for i, name, value in devs:
            flat += [i, SLOT_INDEX[name], value]
        rows.append(list(ref) + [len(devs)] + flat)
        outputs.append(list(ref))
        servo_outputs.append([w for v in per_servo for w in v])
    base_rows = [[s[name] for name, _a, _s in SLOTS] for s in base]
    return base_rows, rows, outputs, servo_outputs


def render_probe(return_delay_checked=arm_spec.RETURN_DELAY_CHECKED):
    base_rows, rows, outputs, servo_outputs = probe_rows(return_delay_checked)
    meta = {
        "columns": ["ok", "servo", "code", "register", "read", "expected", "n", "(servo_index, slot, value)*n"],
        "slots": [name for name, _a, _s in SLOTS], "servo_ids": list(arm_spec.SERVO_IDS),
        "return_delay_checked": bool(return_delay_checked),
        "oracle": "the driver's probe_bus (verdict order), then appendix protocol §6.2's checks",
        # FNV-1a over every case's six per-servo verdicts (ok, servo, code, register, read, expected)
        "servo_hash": f"{fnv1a(w for out in servo_outputs for w in out):08x}",
    }
    return _file("probe", meta, rows, outputs, extra={"base": base_rows})


# ════════════════════════════════════════════════════════════════════════════
# status_bits
# ════════════════════════════════════════════════════════════════════════════
def status_rows():
    fb = driver_ref.load_bus()
    german = dict(fb.ERROR_BITS_DE)
    known = 0
    for mask, _name in arm_spec.STATUS_BITS:
        known |= mask
    rows, outputs = [], []
    for status in range(256):
        named = [mask for mask, _name in arm_spec.STATUS_BITS if status & mask]
        unnamed = status & ~known & 0xFF
        words = [german[m] for m in named] + ([f"unbekanntes Statusbit {unnamed:#04x}"] if unnamed else [])
        if ", ".join(words) != fb.describe_error_bits(status):
            raise AssertionError(f"status {status:#04x}: the decomposition does not reproduce describe_error_bits")
        out = [len(named)] + named + [0] * (len(arm_spec.STATUS_BITS) - len(named)) + [unnamed]
        rows.append([status] + out)
        outputs.append(out)
    return rows, outputs


def render_status_bits():
    rows, outputs = status_rows()
    meta = {"columns": ["status", "n_named", "named masks (table order, 0-padded)", "unnamed"],
            "oracle": "bus module describe_error_bits"}
    return _file("status_bits", meta, rows, outputs)


# ════════════════════════════════════════════════════════════════════════════
# fbus (the servo-bus codec)
# ════════════════════════════════════════════════════════════════════════════
OP_PING, OP_READ, OP_WRITE, OP_SYNC_WRITE, OP_SYNC_READ, OP_PARSE, OP_SYNC_PARSE = 1, 2, 3, 4, 5, 10, 11
RES_OK, RES_TORQUE_ENABLE, RES_ARG = 0, 1, 2
PARSE_OK, PARSE_NEED_MORE, PARSE_BAD_LENGTH, PARSE_BAD_CHECKSUM = 0, 1, 2, 3


class _Capture:
    """A serial port that records what is written and hands out a fixed byte string to read.

    Reading past the end raises the bus module's own error (what a timeout raises in the driver)
    and sets ``exhausted``, so the oracle tells "needs more bytes" from a framing refusal."""

    def __init__(self, data=b""):
        self.written = b""
        self.data = data
        self.pos = 0
        self.exhausted = False

    def write(self, pkt):
        self.written += pkt

    def reset_input_buffer(self):
        pass

    def read(self, n):
        if self.pos >= len(self.data):
            self.exhausted = True
            raise driver_ref.load_bus().FeetechBusError("exhausted")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += len(chunk)
        return chunk

    def close(self):
        pass


def _bus(data=b""):
    fb = driver_ref.load_bus()
    capture = _Capture(data)
    return fb.FeetechBus("capture", timeout_s=3600.0, serial_factory=lambda *_a: capture), capture


def _sent(call):
    """(result, bytes written) of a FeetechBus send; the reply read that follows is cut short."""
    fb = driver_ref.load_bus()
    bus, capture = _bus()
    try:
        call(bus)
    except ValueError as exc:
        return (RES_TORQUE_ENABLE if "Torque_Enable" in str(exc) else RES_ARG), b""
    except fb.FeetechBusError:
        pass
    return RES_OK, capture.written


def _packet(sid, error, params):
    fb = driver_ref.load_bus()
    body = bytes([sid, len(params) + 2, error]) + bytes(params)
    return b"\xff\xff" + body + bytes([fb.checksum(body)])


def fbus_rows():
    fb = driver_ref.load_bus()
    rng = random.Random(0xFB05)
    rows, outputs = [], []

    def add(inputs, out):
        rows.append(inputs + out)
        outputs.append(out)

    def sent_out(result, written):
        return [result, len(written)] + list(written)

    for sid in (0, 1, 6, 0x7F, fb.BROADCAST_ID, 0xFF):
        add([OP_PING, sid], sent_out(*_sent(lambda b, s=sid: b.ping(s))))
    for sid, addr, length in ((1, 56, 2), (6, 0, 2), (3, 40, 1), (0xFE, 3, 2), (1, 0, 0), (1, 255, 255),
                              (2, 62, 9), (5, 9, 2)):
        add([OP_READ, sid, addr, length], sent_out(*_sent(lambda b, s=sid, a=addr, n=length: b.read(s, a, n))))
    writes = []
    for addr in (33, 34, 36, 39, 40, 41, 42):
        for dlen in range(0, 9):
            for te in (0, 1, 2, 128, 255):
                data = [rng.randrange(256) for _ in range(dlen)]
                if 0 <= 40 - addr < dlen:
                    data[40 - addr] = te
                writes.append((rng.choice((1, 3, 6, fb.BROADCAST_ID)), addr, data))
    writes += [(1, 5, [rng.randrange(256) for _ in range(252)]), (1, 5, [0] * 253), (1, 30, [0] * 253),
               (2, 41, [50, 0, 8, 0, 0, 0x18, 0x0B]), (4, 40, [0]), (4, 40, [1]), (4, 40, [128])]
    for sid, addr, data in writes:
        result, written = _sent(lambda b, s=sid, a=addr, d=bytes(data): b.write(s, a, d, await_status=False))
        add([OP_WRITE, sid, addr, len(data)] + data, sent_out(result, written))
    syncs = [(41, 7, {sid: [50, rng.randrange(256), rng.randrange(16), 0, 0, 0x18, 0x0B] for sid in range(1, 7)}),
             (40, 1, {sid: [1] for sid in range(1, 7)}), (40, 1, {sid: [0] for sid in range(1, 7)}),
             (40, 1, {1: [1], 2: [1], 3: [1], 4: [128], 5: [1], 6: [1]}),
             (40, 1, {1: [2], 3: [0]}), (39, 2, {1: [0, 1], 2: [0, 0], 6: [9, 1]}),
             (39, 2, {1: [0, 1], 2: [0, 255]}), (33, 8, {5: [0] * 7 + [1]}), (33, 8, {5: [0] * 7 + [127]}),
             (40, 1, {}), (41, 0, {1: [], 2: []}), (56, 2, {7: [1, 2]})]
    for _ in range(40):
        addr = rng.choice((33, 36, 38, 39, 40, 41))
        dlen = rng.randint(1, 8)
        ids = sorted(rng.sample(range(1, 20), rng.randint(1, 6)))
        blocks = {}
        for sid in ids:
            data = [rng.randrange(256) for _ in range(dlen)]
            if 0 <= 40 - addr < dlen:
                data[40 - addr] = rng.choice((0, 1, 0, 1, 2, 128))
            blocks[sid] = data
        syncs.append((addr, dlen, blocks))
    syncs.append((41, 7, {sid: [0] * 7 for sid in range(1, 32)}))        # 250 parameter bytes: still one packet
    syncs.append((41, 7, {sid: [0] * 7 for sid in range(1, 33)}))        # 258 parameter bytes: refused
    for addr, dlen, blocks in syncs:
        shuffled = dict(sorted(blocks.items(), key=lambda kv: rng.random()))  # the driver sorts the ids itself
        result, written = _sent(lambda b, a=addr, pb={k: bytes(v) for k, v in shuffled.items()}: b.sync_write(a, pb))
        flat = []
        for sid in sorted(blocks):
            flat += [sid] + blocks[sid]
        add([OP_SYNC_WRITE, addr, dlen, len(blocks)] + flat, sent_out(result, written))
    for addr, length, ids in ((56, 6, [1, 2, 3, 4, 5, 6]), (56, 2, [1, 2, 3, 4, 5, 6]), (40, 1, [4]),
                              (62, 9, [1, 3]), (56, 6, list(range(1, 252))), (56, 6, list(range(0, 252)))):
        result, written = _sent(lambda b, a=addr, n=length, i=ids: b.sync_read(a, n, i))
        add([OP_SYNC_READ, addr, length, len(ids)] + ids, sent_out(result, written))

    # ── status parsing ──
    streams = []
    for sid in (1, 6, 0xFE):
        for error in (0, 0x20, 0xFF):
            for n in (0, 1, 2, 6, 9):
                streams.append(_packet(sid, error, [rng.randrange(256) for _ in range(n)]))
    streams.append(_packet(1, 0, [rng.randrange(256) for _ in range(248)]))
    good = _packet(3, 0, [0x18, 0x0B, 0, 0, 0, 0])
    streams += [b"", b"\x00\x12" + good, b"\xff" + good, b"\xff\xff\xff" + good[2:], b"\xfe\xff" + good,
                good[:2] + b"\x03\x00\x00", good[:2] + b"\x03\x01\x00\x00", good[:2] + b"\x03\xfb\x00" + good[5:],
                good[:2] + b"\x03\xff\x00" + good[5:], good[:-1] + bytes([good[-1] ^ 1]), good + good]
    for cut in range(len(good)):
        streams.append(good[:cut])
    for _ in range(120):
        streams.append(bytes(rng.choice((0x00, 0x01, 0x02, 0xFF, 0xFE, rng.randrange(256)))
                             for _ in range(rng.randint(0, 24))))
    for stream in streams:
        bus, capture = _bus(stream)
        try:
            sid, error, params = bus._read_status(float("inf"))
            out = [PARSE_OK, capture.pos, sid, error, len(params)] + list(params)
        except fb.FeetechBusError as exc:
            if capture.exhausted:
                result = PARSE_NEED_MORE
            elif "length" in str(exc):
                result = PARSE_BAD_LENGTH
            elif "checksum" in str(exc):
                result = PARSE_BAD_CHECKSUM
            else:
                raise
            out = [result, capture.pos, 0, 0, 0]
        add([OP_PARSE, len(stream)] + list(stream), out)

    # ── SYNC_READ replies (the driver's tail-break and its keep-by-length rule) ──
    def reply(sid, n):
        return _packet(sid, rng.choice((0, 0, 0x20)), [rng.randrange(256) for _ in range(n)])

    sync_streams = [
        (6, [1, 2, 3, 4, 5, 6], b"".join(reply(s, 6) for s in range(1, 7))),
        (6, [1, 2, 3, 4, 5, 6], b"".join(reply(s, 6) for s in (1, 2, 3))),               # servo 4 silent: tail break
        (6, [1, 2, 3, 4, 5, 6], b"".join(reply(s, 6) for s in (1, 2, 3, 5, 6))),         # a hole: 5 and 6 still read
        (6, [1, 2, 3], reply(1, 6) + reply(2, 2) + reply(3, 6)),                          # a reply of another length
        (6, [1, 2, 3], reply(1, 6) + b"\x00\x00" + reply(2, 6) + reply(3, 6)),            # garbage in between
        (6, [1, 2, 3], reply(1, 6) + reply(2, 6)[:-1] + bytes([0]) + reply(3, 6)),       # a bad checksum ends it
        (6, [1, 2], reply(1, 6) + reply(1, 6)),                                           # a repeated id replaces
        (6, [1, 2], reply(9, 6) + reply(2, 6)),                                           # an unlisted id is kept
        (6, [1], reply(1, 6) + reply(2, 6)),                                              # one id: one reply read
        (2, [1, 2, 3, 4, 5, 6], b""),
        (0, [1, 2], reply(1, 0) + reply(2, 0)),
    ]
    for _ in range(40):
        ids = list(range(1, rng.randint(2, 7)))
        stream = b""
        for sid in ids:
            kind = rng.random()
            if kind < 0.7:
                stream += reply(sid, 6)
            elif kind < 0.8:
                stream += reply(sid, rng.randint(0, 8))
            elif kind < 0.9:
                stream += reply(sid, 6)[:rng.randint(0, 11)]
            else:
                stream += bytes(rng.randrange(256) for _ in range(rng.randint(1, 4)))
        sync_streams.append((6, ids, stream))
    for length, ids, stream in sync_streams:
        bus, capture = _bus(stream)
        capture.written = b""
        result = bus.sync_read(56, length, ids)
        consumed = capture.pos
        out = [consumed, len(result)]
        for sid, (error, data) in result.items():
            out += [sid, error, len(data)] + list(data)
        add([OP_SYNC_PARSE, length, len(ids), len(stream)] + list(stream), out)
    return rows, outputs


def render_fbus():
    rows, outputs = fbus_rows()
    meta = {
        "ops": {"ping": OP_PING, "read": OP_READ, "write": OP_WRITE, "sync_write": OP_SYNC_WRITE,
                "sync_read": OP_SYNC_READ, "parse": OP_PARSE, "sync_parse": OP_SYNC_PARSE},
        "build_results": {"ok": RES_OK, "torque_enable": RES_TORQUE_ENABLE, "argument": RES_ARG},
        "parse_results": {"ok": PARSE_OK, "need_more": PARSE_NEED_MORE, "bad_length": PARSE_BAD_LENGTH,
                          "bad_checksum": PARSE_BAD_CHECKSUM},
        "oracle": "FeetechBus (bus module): what ping/read/write/sync_write/sync_read send, _read_status, sync_read",
    }
    return _file("fbus", meta, rows, outputs)


# ════════════════════════════════════════════════════════════════════════════
# B07: the torque-on guards over their full domains (run-encoded files)
# ════════════════════════════════════════════════════════════════════════════
DECODED_LO, DECODED_HI = -32767, 32767          # every value a sign-magnitude u16 decodes to (FX-C8)
EDGE_MARGINS = (0, 1, 39, 40, 41, 2046, 2047)
WRONG_WAY_ERRORS = (-36862, 36862)              # goal 0..4095 minus a decoded present, both signs
WRONG_WAY_THRESHOLDS = (0, 1, 401, 2047, 2048, 2049, 3000, 4094, 4095)
CLAMP_MARGINS = (0, 1, 127, 128, 129, 130)
BAND_TOLERANCES = (0, 400, 4096)
WRONG_WAY_MAPPING = "goal = clamp(error, 0, 4095), present = goal - error"


def wrong_way_pair(error):
    """The (goal, present) a wrong_way case judges: the goal a register value, the present what is left."""
    goal = min(max(error, 0), arm_spec.TICKS_PER_REV - 1)
    return goal, goal - error


def encode_runs(params, lo, hi, values):
    """The run rows of one parameter set: ``values[x - lo]`` (a tuple of outputs) for x in lo..hi as maximal
    stretches on which every output is ``v0 + slope·(x − start)`` (the slope taken from the first two values).
    Row: params…, start, end, then (v0, slope) per output. Lossless: ``expand_runs`` gives ``values`` back."""
    rows = []
    n = len(values)
    i = 0
    while i < n:
        v0 = values[i]
        slope = tuple(b - a for a, b in zip(v0, values[i + 1])) if i + 1 < n else (0,) * len(v0)
        j = i + 1
        while j < n and all(values[j][k] == v0[k] + slope[k] * (j - i) for k in range(len(v0))):
            j += 1
        rows.append(list(params) + [lo + i, lo + j - 1] + [w for k in range(len(v0)) for w in (v0[k], slope[k])])
        i = j
    return rows


def expand_runs(doc):
    """Every case of a run-encoded file in order: (params, x, outputs). Raises on a run set that does not
    cover the swept range of each parameter set exactly once, in order (what the C runner also refuses)."""
    n_params, n_out, lo, hi = doc["n_params"], doc["n_outputs"], doc["sweep_lo"], doc["sweep_hi"]
    expect = None
    for row in doc["runs"]:
        if len(row) != n_params + 2 + 2 * n_out:
            raise ValueError(f"run row of length {len(row)}: {row}")
        params, start, end = tuple(row[:n_params]), row[n_params], row[n_params + 1]
        if expect is None or expect[0] != params:
            if expect is not None and expect[1] != hi + 1:
                raise ValueError(f"parameters {expect[0]} stop at {expect[1] - 1}, not {hi}")
            if start != lo:
                raise ValueError(f"parameters {params} start at {start}, not {lo}")
        elif start != expect[1]:
            raise ValueError(f"a gap or overlap at {start} for {params}")
        if end < start:
            raise ValueError(f"an empty run {row}")
        pairs = row[n_params + 2:]
        for x in range(start, end + 1):
            yield params, x, tuple(pairs[2 * k] + pairs[2 * k + 1] * (x - start) for k in range(n_out))
        expect = (params, end + 1)
    if expect is not None and expect[1] != hi + 1:
        raise ValueError(f"parameters {expect[0]} stop at {expect[1] - 1}, not {hi}")


def _sweep_file(family, meta, param_sets, lo, hi, outputs_of):
    """A run-encoded vector file: ``outputs_of(params)`` returns the output tuples for x in lo..hi."""
    rows, count, n_out = [], 0, None
    digest = FNV_OFFSET
    for params in param_sets:
        values = outputs_of(params)
        if len(values) != hi - lo + 1:
            raise AssertionError(f"{family}: {len(values)} outputs for {params}")
        n_out = len(values[0])
        for out in values:
            for w in out:
                digest ^= w & 0xFFFFFFFF
                digest = (digest * FNV_PRIME) & 0xFFFFFFFF
        count += len(values)
        rows += encode_runs(params, lo, hi, values)
    lines = _header(family, meta)
    lines += [f'"sweep_lo": {lo},', f'"sweep_hi": {hi},', f'"n_params": {len(param_sets[0])},',
              f'"n_outputs": {n_out},', f'"count": {count},', f'"hash": "{digest:08x}",', '"runs": [',
              ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows), "]", "}"]
    return "\n".join(lines) + "\n"


def _driver():
    return driver_ref.load_driver()


def _windows():
    """The six joints' designed windows as the driver computes them (the bus module's position_limit_window)."""
    ns, fb = _driver(), driver_ref.load_bus()
    return [fb.position_limit_window(*ns["JOINT_LIMITS_RAD"][i], ns["JOINT_SIGNS"][i]) for i in range(N)]


# ── edge (G4) ──
def edge_outputs(margin):
    parked = _driver()["edge_parked_joints"]
    sid = arm_spec.SERVO_IDS[0]
    return [(1 if parked({sid: t}, margin=margin) else 0,) for t in range(DECODED_LO, DECODED_HI + 1)]


def render_edge():
    meta = {"columns": ["margin", "start", "end", "parked", "slope"], "sweep": "decoded present tick",
            "oracle": "the driver's edge_parked_joints"}
    return _sweep_file("edge", meta, [(m,) for m in EDGE_MARGINS], DECODED_LO, DECODED_HI, lambda p: edge_outputs(p[0]))


# ── edge_gate (G4's transition gate, appendix protocol §5.3(3)) ──
GATE_VALUES = (0, 39, 40, 4055, 4056, 4095, -1, 4096, DECODED_LO, DECODED_HI)
GATE_FAULTS = (0, 1, 255)
GATE_FEW_MASKS = (0x00, 0x01, 0x1F, 0x3E, 0x3F, 0x7F, 0xBF, 0xFF)


def gate_sets():
    """The present sets of the gate family: HOME, one joint at each edge-relevant reading, all parked."""
    sets = [home_ticks()]
    for i in range(N):
        for v in GATE_VALUES:
            s = home_ticks()
            s[i] = v
            sets.append(s)
    sets.append([0] * N)
    sets.append([4095, 4056, 0, 39, 4095, DECODED_LO])
    return sets


def gate_driver(present, mask, fault):
    """The joints (bit k = joint k) the driver's seed refuses ``edge`` for. The driver keeps ONE torque belief
    for the arm; the firmware keeps six, and "every joint believed on" (§5.3(3)) is the driver's ``_torque_on``."""
    all_on = (mask & ((1 << N) - 1)) == (1 << N) - 1
    goals, refusal, written, offenders = driver_ref.run_seed(
        {arm_spec.SERVO_IDS[i]: present[i] for i in range(N)}, all_on, fault)
    refused = 0
    for sid, _tick in offenders or []:
        refused |= 1 << arm_spec.SERVO_IDS.index(sid)
    consistent = refusal in (None, "edge") and (refusal == "edge") == bool(refused)
    if not consistent or (refusal is None) != (goals is not None):
        raise AssertionError(f"the driver's seed is inconsistent: {present} {mask} {fault} → {refusal} {offenders}")
    if refused and written:
        raise AssertionError("the driver wrote a seed for a refused torque-on")
    return refused


def gate_set_index(joint, value):
    """The index in gate_sets() of the set with ``joint`` at ``value`` and the rest at HOME."""
    return 1 + joint * len(GATE_VALUES) + GATE_VALUES.index(value)


def gate_rows():
    sets = gate_sets()
    rows, outputs, seen = [], [], set()
    # Every mask byte and fault value on four sets (none parked, one low, one high, all parked) …
    full = (0, gate_set_index(0, 0), gate_set_index(2, 4056), len(sets) - 2)
    cases = [(m, f, k) for k in full for m in range(256) for f in GATE_FAULTS]
    # … and every set under the masks that matter (none on, one on, all but one, all six, bits above the arm).
    cases += [(m, f, k) for k in range(len(sets)) for m in GATE_FEW_MASKS for f in GATE_FAULTS]
    for mask, fault, k in cases:
        if (mask, fault, k) in seen:
            continue
        seen.add((mask, fault, k))
        refused = gate_driver(sets[k], mask, fault)
        rows.append([mask, fault, k, refused])
        outputs.append([refused])
    return sets, rows, outputs


def render_edge_gate():
    sets, rows, outputs = gate_rows()
    meta = {"columns": ["torque_mask", "bus_fault", "set", "refused_mask"],
            "margin": _driver()["EDGE_REFUSE_MARGIN_TICKS"],
            "belief": "the driver's _torque_on = every joint believed on ((mask & 0x3F) == 0x3F)",
            "oracle": "the driver's _seed_goal_from_present_locked on a stand-in node"}
    return _file("edge_gate", meta, rows, outputs, extra={"sets": sets})


# ── wrong_way (G6) ──
def wrong_way_outputs(threshold):
    ww = _driver()["wrong_way_joints"]
    sid = arm_spec.SERVO_IDS[0]
    out = []
    for error in range(WRONG_WAY_ERRORS[0], WRONG_WAY_ERRORS[1] + 1):
        goal, present = wrong_way_pair(error)
        out.append((1 if ww({sid: goal}, {sid: present}, threshold=threshold) else 0,))
    return out


def render_wrong_way():
    meta = {"columns": ["threshold", "start", "end", "wrong_way", "slope"], "sweep": "error = goal - present",
            "mapping": WRONG_WAY_MAPPING, "oracle": "the driver's wrong_way_joints"}
    return _sweep_file("wrong_way", meta, [(t,) for t in WRONG_WAY_THRESHOLDS], *WRONG_WAY_ERRORS,
                       lambda p: wrong_way_outputs(p[0]))


# ── clamp (G7) ──
def clamp_outputs(margin):
    """The driver's command tick for every tick: ``rad_to_command_tick`` of the radian ``tick_to_rad`` gives the
    tick, for both signs (which must agree), after proving that radian maps back onto the tick (register-clamped)."""
    ns = _driver()
    to_rad, to_tick, command = ns["tick_to_rad"], ns["rad_to_tick"], ns["rad_to_command_tick"]
    top = arm_spec.TICKS_PER_REV - 1
    out = []
    for t in range(DECODED_LO, DECODED_HI + 1):
        got = set()
        for sign in (1, -1):
            rad = to_rad(t, sign)
            if to_tick(rad, sign) != max(0, min(top, t)):
                raise AssertionError(f"tick {t} sign {sign}: the radian does not map back")
            got.add(command(rad, sign, margin=margin))
        if len(got) != 1:
            raise AssertionError(f"tick {t}: the two signs clamp differently {got}")
        out.append((got.pop(),))
    return out


def render_clamp():
    meta = {"columns": ["margin", "start", "end", "tick", "slope"], "sweep": "commanded tick",
            "oracle": "the driver's rad_to_command_tick(tick_to_rad(tick, sign), sign, margin), sign ±1"}
    return _sweep_file("clamp", meta, [(m,) for m in CLAMP_MARGINS], DECODED_LO, DECODED_HI,
                       lambda p: clamp_outputs(p[0]))


# ── seed (G5) ──
def seed_table():
    """{joint index: [(written, effective) for every decoded present]}: the driver's seed on an arm whose
    six servos all read the present, the transition gate open (torque believed on, no bus fault)."""
    table = {i: [] for i in range(N)}
    for p in range(DECODED_LO, DECODED_HI + 1):
        goals, refusal, written, offenders = driver_ref.run_seed({sid: p for sid in arm_spec.SERVO_IDS}, True, False)
        if refusal is not None or offenders is not None or goals is None:
            raise AssertionError(f"present {p}: the seed refused ({refusal}) or asked the edge guard")
        for i, sid in enumerate(arm_spec.SERVO_IDS):
            table[i].append((written[sid], goals[sid]))
    return table


def render_seed():
    table = seed_table()
    meta = {"columns": ["joint", "start", "end", "written", "slope", "effective", "slope"],
            "sweep": "decoded present tick",
            "oracle": "the driver's _seed_goal_from_present_locked (written Goal_Position, returned effective goal)"}
    return _sweep_file("seed", meta, [(i,) for i in range(N)], DECODED_LO, DECODED_HI, lambda p: table[p[0]])


# ── band (G3) ──
def band_outputs(joint, tolerance):
    refuses = driver_ref.band_refuses()
    lo, hi = _windows()[joint]
    return [(0 if refuses(p, lo, hi, tolerance) else 1,) for p in range(DECODED_LO, DECODED_HI + 1)]


def band_probe_samples(joint, tolerance):
    """The presents at which the extracted band test is checked against probe_bus itself."""
    lo, hi = _windows()[joint]
    near = {lo - tolerance - 1, lo - tolerance, lo - tolerance + 1, hi + tolerance - 1, hi + tolerance,
            hi + tolerance + 1, lo, hi, 0, 4095, DECODED_LO, DECODED_HI}
    return sorted(p for p in near if DECODED_LO <= p <= DECODED_HI)


def check_band_against_probe():
    """The extracted test is the one probe_bus applies: at every sample, probe_bus itself — on a provisioned
    arm at HOME whose one servo reads the sample, at that tolerance — refuses with its band sentence exactly
    when the extracted test refuses (an edge refusal after the band counts as the band passing)."""
    refuses = driver_ref.band_refuses()
    base = base_arm()
    checked = 0
    for joint in range(N):
        lo, hi = _windows()[joint]
        sid = arm_spec.SERVO_IDS[joint]
        for tolerance in BAND_TOLERANCES:
            for p in band_probe_samples(joint, tolerance):
                arm = apply(base, [(joint, "present", sm_encode(p))])
                servos = {arm_spec.SERVO_IDS[i]: s for i, s in enumerate(arm)}
                ok, message, _notes = driver_ref.run_probe(servos, SLOTS, boot_tolerance=tolerance)
                by_probe = not ok and classify_driver(message)[:2] == (codes.PROBE_BAND, sid)
                if refuses(p, lo, hi, tolerance) != by_probe:
                    raise AssertionError(f"band: the extracted test and probe_bus differ at {joint} {p} {tolerance}")
                checked += 1
    return checked


def render_band():
    check_band_against_probe()
    meta = {"columns": ["joint", "tolerance", "start", "end", "ok", "slope"], "sweep": "decoded present tick",
            "windows": [list(w) for w in _windows()],
            "oracle": "the band test of the driver's probe_bus (checked against probe_bus at every boundary)"}
    params = [(j, t) for j in range(N) for t in BAND_TOLERANCES]
    return _sweep_file("band", meta, params, DECODED_LO, DECODED_HI, lambda p: band_outputs(p[0], p[1]))


# ════════════════════════════════════════════════════════════════════════════
# driver
# ════════════════════════════════════════════════════════════════════════════
RENDERERS = {"reg40_span": render_reg40, "probe": render_probe, "status_bits": render_status_bits,
             "fbus": render_fbus, "edge": render_edge, "edge_gate": render_edge_gate, "wrong_way": render_wrong_way,
             "clamp": render_clamp, "seed": render_seed, "band": render_band}


def render_all():
    """Every guard-vector file: {repo-relative path: text}."""
    return {out_path(f): RENDERERS[f]() for f in FAMILIES}


def _read(rel):
    path = os.path.join(_REPO, rel)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a vector file drifted")
    args = parser.parse_args(argv)
    rendered = render_all()
    bad = [rel for rel, text in rendered.items() if _read(rel) != text]
    if args.check:
        for rel in bad:
            print(f"drift: {rel}", file=sys.stderr)
        return 1 if bad else 0
    for rel in bad:
        path = os.path.join(_REPO, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(rendered[rel])
        print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
