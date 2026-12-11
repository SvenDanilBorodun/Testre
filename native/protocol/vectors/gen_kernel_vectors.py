# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The kernel's vector families (spec B, B08; appendix protocol §6.3), written from the Python references
(``edubotics_boardproto/reference``) into ``vectors/executor/*.json``:

- ``stop``: PATH_DECEL on straight paths at every integer speed 0…2840 ticks/s, 5 000, 20 000 and a JUMP's
  step (204 800 ticks/s), v = 0, 1 tick/cycle and the first cycle included → cycles to HOLD, the path time
  advanced, the final goals.
- ``read_fail``: miss timelines (cycle-level, injected time) → the cycles BUS_FAULT latches and clears.
- ``setpoint_validate``: the research's 48 representative frames, each extended by the claw at tick 2635
  (GRIPPER_OPEN_RAD) with v_ff 0, ten claw-only refusals, rule 5, and a 200 000-frame fuzz (verdicts, and
  property P1: no accepted target leaves W_j at any age).
- ``generator``: row/rest/TELEOP goals (every exact half of both signs, the span's edges), op sequences
  (MODE entry, arrival order, rule 5), a 200 000-case goal fuzz and a closed-loop fuzz (tracker off).
- ``tracker``: the tracker law on four limit sets × five streams, generator+tracker op sequences, a
  closed-loop edge fuzz (goals in W_j, second difference ≤ A_s·h² + 2) and BrakeNoReturn from every speed.

The C runner (``native/firmware/host/kernel_vectors.c``) replays every explicit row and every fuzz block
(the same splitmix64 stream) and must give the same outputs and hashes, also with ``-funsigned-char``
and (B09) under the pinned image's QEMU. A file holds ``count`` (cases) and ``hash`` (FNV-1a over every
output word in order) in the form ``fwbuild.compare_vector_runs`` reads; each fuzz block also its own.

``render_all(fast=True)`` (what ``render.py --check`` runs) regenerates every explicit row and reuses a
fuzz block's stored hash while the block's parameters are unchanged; ``render_all(fast=False)`` (the
vector test, ``--write``) recomputes every hash. ``closed_loop_check`` blocks name a property only the C
runner checks at full size (2 000 sequences) — their size is beyond what the reference computes per run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROTOCOL = os.path.dirname(_HERE)
_REPO = os.path.dirname(os.path.dirname(_PROTOCOL))
if _PROTOCOL not in sys.path:
    sys.path.insert(0, _PROTOCOL)

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import executor as E  # noqa: E402
from edubotics_boardproto.reference import generator as Gn  # noqa: E402
from edubotics_boardproto.reference import tracker as T  # noqa: E402
from edubotics_boardproto.reference import watchdog as WD  # noqa: E402
from edubotics_boardproto.reference.rng import Fnv1a, SplitMix64  # noqa: E402

OUT_DIR = "native/protocol/vectors/executor"
FAMILIES = ("stop", "read_fail", "setpoint_validate", "generator", "tracker")
NOTICE = ("GENERATED — do not edit. Rendered by native/protocol/vectors/gen_kernel_vectors.py from the "
          "kernel references (native/protocol/edubotics_boardproto/reference) and native/protocol/arm_spec.py.")
N = 6
HOME = (2048, 2465, 2465, 2048, 2048, 2635)
W = spec.SETPOINT_WINDOWS
V = spec.SETPOINT_V_TICKS_S
CLAW_OPEN_TICK = 2635          # GRIPPER_OPEN_RAD 0.90 on the claw (revision 8)
CYCLE = 10_000
T0 = 1_000_000
ACCEPT = 255                   # a frame no rule refused (bp_setpoint_check's BP_SP_ACCEPT)
MODE_CODE = {"hold": 0, "teleop": 1, "setpoint": 2}


def out_path(family):
    return os.path.join(_REPO, OUT_DIR, f"{family}.json")


def _dump(family, meta, sections):
    """One vector file: a header, then each section as one row per line (the C scanner reads it). A file
    with fuzz blocks names the arm spec its stored hashes belong to (``_stored``)."""
    if any(key in BLOCK_PARAMS for key, _rows in sections):
        meta = {**meta, "arm_spec_digest": spec_digest()}
    lines = ["{", f'"notice": {json.dumps(NOTICE, ensure_ascii=False)},', f'"family": "{family}",']
    for key, value in meta.items():
        lines.append(f'"{key}": {json.dumps(value, ensure_ascii=False)},')
    for i, (key, rows) in enumerate(sections):
        lines.append(f'"{key}": [')
        lines += [json.dumps(list(r), separators=(",", ":")) + ("," if j + 1 < len(rows) else "")
                  for j, r in enumerate(rows)]
        lines.append("]" + ("," if i + 1 < len(sections) else ""))
    lines.append("}")
    return "\n".join(lines) + "\n"


# The parameter columns of each fuzz block (the rest of a block row are its outputs: the hash as an
# unsigned 32-bit integer, then the property counts).
BLOCK_PARAMS = {"fuzz": 2, "closed_loop": 3, "law": 4}


def spec_digest():
    """A digest of every arm-spec value the references read: a fuzz block's stored hash is reused only
    under the arm spec it was computed with (FW-8)."""
    values = {k: getattr(spec, k) for k in dir(spec) if k.isupper()}
    text = json.dumps(values, sort_keys=True, default=lambda v: sorted(v) if isinstance(v, (set, frozenset)) else str(v))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _stored(family):
    """The committed file's fuzz blocks {(section, params): row} (the fast render reuses them), none when
    the file was rendered under another arm spec."""
    try:
        with open(out_path(family), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    if doc.get("arm_spec_digest") != spec_digest():
        return {}
    out = {}
    for key, k in BLOCK_PARAMS.items():
        for row in doc.get(key, []):
            out[(key, tuple(row[:k]))] = row
    return out


# ── stop ───────────────────────────────────────────────────────────────────
def stop_case(hold0, hold1, n_known, a0, a1, b0, b1, span, k_stop, dt):
    """[cycles, tau_adv, g0..g5]: STOP(PATH_DECEL) k_stop cycles after a JUMP along a0→a1 (joint 1)
    and b0→b1 (joint 2), the executor holding (hold0, hold1, HOME…) with n_known goals noted before."""
    hold = [hold0, hold1] + list(HOME[2:])
    ex = E.Executor(hold)
    for i in range(n_known):
        ex.note(hold, T0 - (n_known - i) * dt)
    points = [(0, [a0, b0] + list(HOME[2:])), (span, [a1, b1] + list(HOME[2:]))]
    stop_tau = None
    for c in range(0, 1000):
        now = T0 + c * dt
        if c == 0:
            assert ex.apply(0, 0, points, now, hold) == E.OK
        if c == k_stop:
            if ex.start_stop(now):
                return [0, 0] + list(ex.goal)
            stop_tau = ex.tau_us
        goal, flags = ex.cycle(now)
        ex.note(goal, now)
        if stop_tau is not None and flags & E.STOP_DONE:
            return [c - k_stop + 1, ex.tau_us - stop_tau] + list(goal)
    raise AssertionError("the stop did not end within 1000 cycles")


def stop_rows():
    rows = []
    base = 600
    for v in range(0, 2841):                      # every integer speed, a 1 s path at that speed
        rows.append((base, HOME[1], 2, base, base + v, HOME[1], HOME[1] - v // 2, 1_000_000, 3, CYCLE))
    rows.append((base, HOME[1], 2, base, base + 2500, HOME[1], HOME[1] - 1250, 500_000, 3, CYCLE))   # 5 000/s
    rows.append((base, HOME[1], 2, base, base + 3000, HOME[1], HOME[1] - 1500, 150_000, 3, CYCLE))   # 20 000/s
    rows.append((base, HOME[1], 2, base + 2048, base + 2148, HOME[1], HOME[1], 1_000_000, 1, CYCLE))  # JUMP step
    rows.append((base, HOME[1], 2, base + 2048, base + 2048, HOME[1], HOME[1], 1_000_000, 1, CYCLE))  # step, dwell
    for v in (100, 1000, 2840):                   # the other direction
        rows.append((base + v, HOME[1], 2, base + v, base, HOME[1], HOME[1] + v // 2, 1_000_000, 3, CYCLE))
    for k_stop in (0, 1):                         # the first cycle(s): too few goals known
        for n_known in (0, 1):
            rows.append((base, HOME[1], n_known, base, base + 1000, HOME[1], HOME[1], 1_000_000, k_stop, CYCLE))
    rows.append((base, HOME[1], 2, base, base + 1000, HOME[1], HOME[1], 40_000, 2, CYCLE))   # the path ends first
    for dt in (9_990, 10_010, 20_000):            # a late or early cycle
        rows.append((base, HOME[1], 2, base, base + 2000, HOME[1], HOME[1], 1_000_000, 3, dt))
    out = []
    for r in rows:
        out.append(list(r) + stop_case(*r))
    return out


def render_stop():
    rows = stop_rows()
    h = Fnv1a()
    for r in rows:
        for w in r[10:]:
            h.mix(w)
    meta = {"columns": ["hold0", "hold1", "n_known", "a0", "a1", "b0", "b1", "span_us", "k_stop", "dt_us",
                        "cycles", "tau_adv", "g0", "g1", "g2", "g3", "g4", "g5"],
            "oracle": "reference/executor.py + reference/stop.py", "count": len(rows), "hash": h.hex()}
    return _dump("stop", meta, [("cases", rows)])


# ── read_fail ──────────────────────────────────────────────────────────────
def read_fail_case(dt, n_cycles, runs):
    missed = [0] * n_cycles
    for start, length in runs:
        for i in range(start, min(n_cycles, start + length)):
            missed[i] = 0x08
    times = [T0 + i * dt for i in range(n_cycles)]
    events = WD.read_fail_timeline(times, missed)
    latch = [i for i, kind in events if kind == "latch"]
    clear = [i for i, kind in events if kind == "clear"]
    pad = lambda xs: (xs + [-1, -1])[:2]  # noqa: E731
    return pad(latch) + pad(clear)


def read_fail_rows():
    cases = []
    for d in (1, 50, 99, 100, 101, 150, 400):          # one silence, around the 1.0 s boundary
        cases.append((CYCLE, 700, [(100, d)]))
    for dt in (9_990, 10_010, 9_999, 10_001):          # the boundary under cycle jitter
        cases.append((dt, 400, [(50, 120)]))
    cases.append((CYCLE, 600, [(10, 60), (71, 60)]))   # one full read in between restarts the window
    cases.append((CYCLE, 600, [(10, 99), (110, 101)]))
    cases.append((CYCLE, 800, [(10, 150), (300, 150)]))  # latch, clear, latch again, clear
    cases.append((CYCLE, 400, [(0, 400)]))             # silent from the first cycle, never back
    cases.append((20_000, 300, [(10, 50), (100, 51)]))  # a 50 Hz board (the driver's rate)
    rows = []
    for dt, n, runs in cases:
        flat = [x for r in runs for x in r]
        rows.append([dt, n, len(runs)] + flat + read_fail_case(dt, n, runs))
    return rows


def render_read_fail():
    rows = read_fail_rows()
    h = Fnv1a()
    for r in rows:
        for w in r[-4:]:
            h.mix(w)
    meta = {"columns": "dt_us, n_cycles, n_runs, (start, length) × n_runs, latch1, latch2, clear1, clear2",
            "oracle": "reference/watchdog.py read_fail_timeline", "count": len(rows), "hash": h.hex()}
    return _dump("read_fail", meta, [("cases", rows)])


# ── setpoint_validate ──────────────────────────────────────────────────────
# The table the research's 48 frames (and this file's claw and accepted rows below) were written against.
# Their marked verdicts are checked only while the arm spec still holds it; under another table (gate X3
# re-derives the speed limits from the first V1 recordings) every frame stays an input and its verdict
# is the reference's (FW-8).
PINNED_TABLE = {
    "windows": ((1024, 3072), (2048, 3967), (2048, 3967), (796, 3300), (1024, 3072), (2048, 3072)),
    "v_ticks_s": (1698, 2260, 1673, 1105, 1028, 2840),
    "span_us": (5_000, 100_000),
    "generator_grace_us": 10_000,
    "h_tele_us": 30_000,
}


def research_table_holds():
    """Does the arm spec hold every value the marked verdicts were written against?"""
    return (tuple(tuple(w) for w in W) == PINNED_TABLE["windows"] and tuple(V) == PINNED_TABLE["v_ticks_s"]
            and (spec.SPAN_MIN_US, spec.SPAN_MAX_US) == PINNED_TABLE["span_us"]
            and spec.GENERATOR_GRACE_US == PINNED_TABLE["generator_grace_us"]
            and spec.H_TELE_US == PINNED_TABLE["h_tele_us"])


# The research's 48 representative vectors (sim/out/setpoint_validate.json, revision 2 of
# docs/plans/2026-12-02-smooth-motion; five arm joints), copied verbatim so the family does not depend
# on a planning file. Each is extended by the claw (tick 2635, v_ff 0) and keeps its verdict under
# PINNED_TABLE.
RESEARCH_48 = (
    ("setpoint", (1024, 3967, 1121, 3301, 1862), (-1073, 2260, 0, -1106, -16), 0, "R0"),
    ("setpoint", (99, 3967, 3805, 1186, 1957), (-31382, 1986, 32767, -1105, -32768), 33333, "R0"),
    ("setpoint", (3966, 219, 1618, 3301, 3072), (0, 7621, 0, 2146, 0), 1, "R0"),
    ("setpoint", (1023, 2064, 4086, 2598, 2154), (-1698, 2261, -32768, 0, 0), 0, "R0"),
    ("setpoint", (2914, 3967, 3967, 796, 1700), (11129, 21802, 1607, 1106, 0), 4294967295, "R1"),
    ("setpoint", (2027, 3967, 3424, 3116, 2873), (-1786, 20228, 1673, 1317, 0), 100000, "R1"),
    ("setpoint", (2240, 2684, 3624, 796, 1311), (0, 0, -32768, -1106, 31139), 50000, "R1"),
    ("setpoint", (1912, 3967, 2301, 1581, 2991), (-31138, 0, -23570, 30555, 1430), 50000, "R1"),
    ("setpoint", (1678, 2590, 3498, 3127, 1511), (-510, 0, -1015, 1105, 10), 4999, "R2"),
    ("setpoint", (1024, 2097, 2048, 3300, 3072), (0, 0, -1212, 0, 0), 100001, "R2"),
    ("setpoint", (3072, 3967, 3082, 796, 2692), (-351, 1886, -588, 230, -1028), 100001, "R2"),
    ("setpoint", (2801, 2436, 3464, 1427, 2672), (784, 0, 0, -1105, 0), 4999, "R2"),
    ("setpoint", (2956, 2234, 2285, 1536, 2879), (1698, 2260, 1673, 0, 0), 0, "R3"),
    ("setpoint", (1024, 2516, 2048, 2860, 1024), (-1698, 261, -1673, 1105, 0), 0, "R3"),
    ("setpoint", (1024, 2937, 2048, 3006, 1024), (1229, 2260, 0, 0, -130), 0, "R3"),
    ("setpoint", (1864, 3723, 2228, 3014, 3072), (0, -2260, 0, 0, 0), 0, "R3"),
    ("setpoint", (1024, 2250, 2048, 2067, 1024), (-1698, 0, 1165, -720, -1028), 5000, "R4"),
    ("setpoint", (3072, 3949, 2240, 2110, 1024), (1303, -281, 0, 228, 0), 33333, "R4"),
    ("setpoint", (1265, 2323, 3938, 1655, 1483), (-1698, 2260, 603, -1105, 0), 100000, "R4"),
    ("setpoint", (1024, 2048, 3967, 3032, 2270), (0, -1826, 0, 0, 0), 50000, "R4"),
    ("setpoint", (1155, 2136, 2088, 814, 1168), (-1698, -2030, -923, -415, -1028), 33333, "ok"),
    ("setpoint", (3020, 3917, 2238, 3148, 1203), (1200, 1153, -1673, 1105, -1028), 33333, "ok"),
    ("setpoint", (3065, 2077, 3915, 873, 1214), (161, -669, 1200, -1105, -1028), 33333, "ok"),
    ("setpoint", (1648, 3221, 2838, 1341, 2507), (-490, 0, 0, 0, -1028), 50000, "ok"),
    ("teleop", (1024, 1826, 3548, 2162, 1023), (2150, 0, -2593, 32767, -817), 0, "R0"),
    ("teleop", (1197, 2127, 647, 1055, 3072), (486, 7370, 2752, -2156, -80), 0, "R0"),
    ("teleop", (3072, 1870, 712, 2598, 4261), (-2731, 2260, -32768, 0, 1028), 0, "R0"),
    ("teleop", (2759, 291, 2936, 795, 3704), (1699, -2261, 0, -1105, 32767), 0, "R0"),
    ("teleop", (1024, 3546, 2580, 1865, 1526), (1699, 0, 8829, 0, 1029), 4999, "R1"),
    ("teleop", (2554, 2497, 3967, 1598, 1024), (-1955, 32767, -1674, 1597, -19675), 0, "R1"),
    ("teleop", (3063, 3123, 3805, 796, 1024), (-2272, 0, 467, -24450, 24928), 0, "R1"),
    ("teleop", (1243, 2382, 3967, 2819, 2104), (-32768, -3520, 16996, -31381, -1029), 0, "R1"),
    ("teleop", (2335, 3769, 2567, 3164, 1024), (0, 0, 26, -1030, 88), 4999, "R2"),
    ("teleop", (2616, 3383, 2382, 2680, 3072), (-134, 2260, 0, 0, 0), 100001, "R2"),
    ("teleop", (1485, 3710, 3235, 2181, 1665), (0, 0, 0, -731, 0), 4999, "R2"),
    ("teleop", (1798, 2320, 2313, 1362, 1741), (0, -1653, -1130, 0, 0), 4999, "R2"),
    ("teleop", (1263, 3772, 2048, 3047, 1489), (0, 1251, 0, -1105, 0), 50000, "R3"),
    ("teleop", (2670, 3345, 2611, 1639, 3072), (0, 0, 0, 1105, 1028), 100000, "R3"),
    ("teleop", (3064, 3967, 3616, 2302, 1167), (-904, 338, 0, 1105, -93), 33333, "R3"),
    ("teleop", (1922, 2809, 3416, 2417, 3018), (0, -1457, -1673, 722, 0), 97736, "R3"),
    ("teleop", (3072, 3949, 2289, 1355, 1799), (1579, 225, 0, 0, 0), 0, "R4"),
    ("teleop", (1894, 2048, 3079, 1343, 2958), (0, -2260, -1195, 0, 46), 0, "R4"),
    ("teleop", (2728, 3908, 2687, 1580, 1144), (-270, 2260, 0, 0, -608), 0, "R4"),
    ("teleop", (3072, 2048, 2940, 796, 1547), (1336, 0, 1673, 0, 0), 0, "R4"),
    ("teleop", (2948, 2170, 3839, 3168, 1217), (1698, -2260, 1673, 1105, -1028), 0, "ok"),
    ("teleop", (2880, 3812, 2098, 3156, 2881), (1698, 2260, -1666, 1105, 1028), 0, "ok"),
    ("teleop", (3061, 2186, 3848, 3295, 2898), (366, -2260, 1673, 166, 1028), 0, "ok"),
    ("teleop", (3043, 2229, 2108, 3123, 1079), (966, -2260, -1673, 1105, -1028), 0, "ok"),
)


def claw_only_rows():
    """Ten frames whose ONLY failing joint is the claw (revision 8)."""
    out = []
    base_q = [2048, 2465, 2465, 2048, 2048]
    for mode, span in (("setpoint", 33333), ("teleop", 0)):
        s_us = span + spec.GENERATOR_GRACE_US if mode == "setpoint" else spec.H_TELE_US
        r4_v = (3072 - 3069) * 1_000_000 // s_us + 1      # 3 ticks from 3072, moving outward
        out += [
            (mode, base_q + [2047], [0] * 6, span, "R0"),
            (mode, base_q + [3073], [0] * 6, span, "R0"),
            (mode, base_q + [2635], [0] * 5 + [2841], span, "R1"),
            (mode, base_q + [2635], [0] * 5 + [-2841], span, "R1"),
            (mode, base_q + [3069], [0] * 5 + [r4_v], span, "R4"),
        ]
    return out


def _marked_rows():
    """(mode, q, v, span, marked verdict) of every explicit setpoint row."""
    rows = []
    for mode, q, v, span, verdict in RESEARCH_48:
        rows.append((mode, list(q) + [CLAW_OPEN_TICK], list(v) + [0], span, verdict))
    rows += claw_only_rows()
    # rule 5: a frame outside its mode (in HOLD)
    rows.append(("hold", list(HOME), [0] * 6, 0, "R5"))
    rows.append(("hold", list(HOME), [100] * 6, 33333, "R5"))
    # accepted: a rest frame, a row at the edge of R4, a TELEOP frame with a slope
    rows.append(("setpoint", list(HOME), [0] * 6, 0, "ok"))
    rows.append(("setpoint", [2048, 2465, 2465, 2048, 2048, 3069], [0] * 5 + [69], 33333, "ok"))
    rows.append(("teleop", list(HOME), [100, -100, 50, -50, 10, 0], 0, "ok"))
    return rows


def research_mismatches():
    """The rows whose reference verdict differs from the marked one under today's arm spec."""
    out = []
    for mode, q, v, span, verdict in _marked_rows():
        got, _mask = Gn.validate(q, v, span, MODE_CODE[mode])
        if got != verdict:
            out.append((mode, q, v, span, verdict, got))
    return out


def setpoint_rows():
    pinned = research_table_holds()
    out = []
    for mode, q, v, span, verdict in _marked_rows():
        got, mask = Gn.validate(q, v, span, MODE_CODE[mode])
        if pinned and got != verdict:
            raise AssertionError(f"reference verdict {got} for a vector marked {verdict}: {mode} {q} {v} {span}")
        rule = ACCEPT if got == Gn.OK else Gn.RULE_NUMBER[got]
        out.append([MODE_CODE[mode]] + list(q) + list(v) + [span, rule, mask])
    return out


def _choice(r, options):
    return options[r.below(len(options))]


def fuzz_frame(r, mode):
    """One frame of the research's fuzz (sim/setpoint_validate.py rand_frame / legal_adversarial,
    every random draw from the shared splitmix64 stream; the C runner draws in the same order)."""
    if r.below(5) == 0:
        s_us = 33_333 + spec.GENERATOR_GRACE_US if mode == Gn.SETPOINT else spec.H_TELE_US
        q, v = [], []
        for j in range(N):
            lo, hi = W[j]
            if r.below(2):
                qj = r.between(hi - 200, hi)
                vj = min(V[j], (hi - qj) * 1_000_000 // s_us)
            else:
                qj = r.between(lo, lo + 200)
                vj = -min(V[j], (qj - lo) * 1_000_000 // s_us)
            q.append(qj)
            v.append(vj)
        return q, v, (33_333 if mode == Gn.SETPOINT else 0)
    q, v = [], []
    for j in range(N):
        lo, hi = W[j]
        pick = r.below(3)
        if pick == 0:
            q.append(r.between(-200, 4300))
        elif pick == 1:
            q.append(r.between(lo, hi))
        else:
            q.append(_choice(r, (lo, hi, lo - 1, hi + 1)))
    for j in range(N):
        pick = r.below(4)
        if pick == 0:
            v.append(r.between(-32768, 32767))
        elif pick == 1:
            v.append(r.between(-3000, 3000))
        elif pick == 2:
            v.append(0)
        else:
            v.append(_choice(r, (V[j], -V[j], V[j] + 1, -V[j] - 1, 32767, -32768)))
    pick = r.below(11)
    span = (0, 0, 1, spec.SPAN_MIN_US - 1, spec.SPAN_MIN_US, 33_333, 50_000, spec.SPAN_MAX_US,
            spec.SPAN_MAX_US + 1, 4_294_967_295, None)[pick]
    if span is None:
        span = r.below(200_000)
    if mode == Gn.TELEOP and r.below(10) < 7:
        span = 0
    return q, v, span


def setpoint_fuzz(seed, frames):
    """(hash, P1 violations): every frame's verdict and mask, and no accepted target outside W_j."""
    r, h, violations = SplitMix64(seed), Fnv1a(), 0
    for i in range(frames):
        mode = Gn.SETPOINT if i % 2 == 0 else Gn.TELEOP
        q, v, span = fuzz_frame(r, mode)
        verdict, mask = Gn.validate(q, v, span, mode)
        h.mix(ACCEPT if verdict == Gn.OK else Gn.RULE_NUMBER[verdict])
        h.mix(mask)
        if verdict == Gn.OK:
            s = Gn.reach_us(span, mode)
            for j in range(N):
                for age in (0, s // 3, s // 2, s, s + 1, 10 * s + 7):
                    x = q[j] * 1_000_000 + v[j] * min(age, s)
                    if not W[j][0] * 1_000_000 <= x <= W[j][1] * 1_000_000:
                        violations += 1
    return h.value, violations


def render_setpoint_validate(fast=True):
    rows = setpoint_rows()
    stored = _stored("setpoint_validate") if fast else {}
    fuzz = []
    for seed, frames in ((0x5E7B01, 200_000),):
        key = ("fuzz", (seed, frames))
        if key in stored:
            fuzz.append(stored[key])
        else:
            digest, violations = setpoint_fuzz(seed, frames)
            fuzz.append([seed, frames, digest, violations])
    h = Fnv1a()
    for r in rows:
        h.mix(r[-2])
        h.mix(r[-1])
    for block in fuzz:
        h.mix(block[2])
    meta = {"columns": "mode, q0..q5, v0..v5, span_us, rule (255 accept, 5 outside mode), joint_mask",
            "fuzz_columns": "seed, frames, hash (u32), accepted targets outside W_j (P1)",
            "oracle": "reference/generator.py validate (sim/setpoint_validate.py, N = 6)",
            "windows": [list(w) for w in W], "v_ticks_s": list(V),
            "count": len(rows) + sum(b[1] for b in fuzz), "hash": h.hex()}
    return _dump("setpoint_validate", meta, [("cases", rows), ("fuzz", fuzz)])


# ── generator (tracker off) ────────────────────────────────────────────────
KIND_ROW, KIND_REST, KIND_TELEOP = 0, 1, 2


def goal_case(joint, kind, q, v, span, age):
    if kind == KIND_ROW:
        return Gn.clamp_w(joint, Gn.row_goal(q, v, span, age))
    return Gn.clamp_w(joint, q)


def generator_rows():
    rows = []
    for v in (1, -1, 7, -7, 1698, -1698, 999, -999, 2):   # every exact half: v·age ≡ 500 000 (mod 10⁶)
        for age in range(0, 50_001):
            if (abs(v) * age) % 1_000_000 == 500_000:
                rows.append((0, KIND_ROW, 2000, v, 50_000, age))
    for span in (spec.SPAN_MIN_US, 33_333, spec.SPAN_MAX_US):  # the span's edges: frozen after it
        for age in (-5, 0, 1, span - 1, span, span + 1, span + spec.GENERATOR_GRACE_US, 10 * span):
            rows.append((3, KIND_ROW, 2000, 1105, span, age))
            rows.append((3, KIND_ROW, 2000, -1105, span, age))
    for j in range(N):                                    # the clamp into W_j at both ends
        lo, hi = W[j]
        rows.append((j, KIND_ROW, hi - 1, V[j], 100_000, 100_000))
        rows.append((j, KIND_ROW, lo + 1, -V[j], 100_000, 100_000))
        rows.append((j, KIND_REST, lo, 0, 0, 12_345))
        rows.append((j, KIND_TELEOP, hi, 500, 0, 25_000))
    return [list(r) + [goal_case(*r)] for r in rows]


def generator_sequences(tracker):
    """Op rows replayed on one generator: [0, mode, held×6] enter, [1, arrival, q×6, v×6, span,
    verdict] offer, [2, now, goal×6] cycle, [3] leave."""
    g = Gn.Generator(tracker=tracker)
    ops = []

    def enter(mode, held):
        g.enter(mode, held)
        ops.append([0, mode] + list(held))

    def offer(arrival, q, v, span):
        verdict, _mask = g.offer(q, v, span, arrival)
        ops.append([1, arrival] + list(q) + list(v) + [span, ACCEPT if verdict == Gn.OK else Gn.RULE_NUMBER[verdict]])

    def cycle(now):
        ops.append([2, now] + g.cycle(now))

    def leave():
        g.leave()
        ops.append([3])

    held = [2100, 2500, 2400, 2000, 2100, 2600]
    q1 = [2200, 2600, 2500, 2100, 2200, 2700]
    v1 = [300, -200, 150, -100, 50, 0]
    t = T0
    # outside the mode: rule 5, never used
    offer(t, q1, [0] * 6, 0)
    enter(Gn.SETPOINT, held)
    cycle(t + 10_000)                                   # no frame yet: exactly the held goal
    offer(t + 12_000, q1, v1, 33_333)
    for k in range(2, 9):
        cycle(t + k * 10_000)
    offer(t + 11_000, held, [0] * 6, 0)                 # an older frame never replaces a newer one
    cycle(t + 90_000)
    offer(t + 95_000, q1, [0] * 6, 0)                   # a rest frame
    cycle(t + 100_000)
    leave()
    offer(t + 101_000, held, [0] * 6, 0)                # after leaving: rule 5
    enter(Gn.SETPOINT, q1)                              # re-entry: the old frame is gone
    cycle(t + 110_000)
    offer(t + 111_000, held, v1, 50_000)
    for k in range(12, 20):
        cycle(t + k * 10_000)
    enter(Gn.TELEOP, held)
    cycle(t + 200_000)
    offer(t + 201_000, q1, [0] * 6, 0)
    for k in range(21, 27):
        cycle(t + k * 10_000)
    offer(t + 262_000, held, v1, 0)                     # TELEOP with a slope (the tracker extrapolates)
    for k in range(27, 34):
        cycle(t + k * 10_000)
    # a SETPOINT row ending between span and span + G, then stale (the tracker brakes)
    enter(Gn.SETPOINT, held)
    offer(t + 400_000, held, [2000, -2000, 1500, -1000, 900, 2500], 20_000)
    for k in range(41, 48):
        cycle(t + k * 10_000 + 3_000)
    # TELEOP ages between 15 ms and 30 ms, then beyond H_TELE
    enter(Gn.TELEOP, held)
    offer(t + 500_000, held, [1500, -1500, 1200, -900, 800, 2000], 0)
    for ms in (5, 12, 16, 22, 29, 31, 40, 50, 60):
        cycle(t + 500_000 + ms * 1000)
    # a rest frame passed while moving (the tracker's rest latch), then a new frame
    enter(Gn.SETPOINT, held)
    offer(t + 600_000, [2400, 2800, 2700, 2300, 2400, 2900], [0] * 6, 0)
    for k in range(61, 90):
        cycle(t + k * 10_000)
    offer(t + 900_500, held, [0] * 6, 0)
    for k in range(91, 130):
        cycle(t + k * 10_000)
    return ops


def gen_fuzz(seed, count):
    """Row/rest/TELEOP goals at random arrival ages (tracker off)."""
    r, h = SplitMix64(seed), Fnv1a()
    for _ in range(count):
        joint = r.below(N)
        kind = r.below(3)
        q = r.between(W[joint][0], W[joint][1])
        v = r.between(-V[joint], V[joint])
        span = r.between(spec.SPAN_MIN_US, spec.SPAN_MAX_US) if kind == KIND_ROW else 0
        age = r.between(-20_000, 200_000)
        h.mix(goal_case(joint, kind, q, v, span, age))
    return h.value


def closed_loop(seed, sequences, frames, tracker):
    """2 000-style closed loop (sim/setpoint_validate.py closed_loop): frames (half the extreme legal
    slope toward an edge), late or missing, through the generator; every goal in W_j; with the tracker
    the goal's second difference ≤ A_s·h² + 2. (hash over every goal, violations, the largest second
    difference)."""
    r, h, violations, max_d2 = SplitMix64(seed), Fnv1a(), 0, 0
    for s in range(sequences):
        mode = Gn.SETPOINT if s % 2 == 0 else Gn.TELEOP
        p0 = [r.between(W[j][0], W[j][1]) for j in range(N)]
        g = Gn.Generator(tracker=tracker)
        g.enter(mode, p0)
        t = 0
        prev = prev2 = None
        for _f in range(frames):
            q, v, span = fuzz_frame(r, mode)
            g.offer(q, v, span, t + r.below(2001))
            gap = _choice(r, (10_000, 33_333, 33_333, 80_000, 300_000))
            for _c in range(max(1, gap // 10_000)):
                t += 10_000
                goal = g.cycle(t)
                for j in range(N):
                    h.mix(goal[j])
                    if not W[j][0] <= goal[j] <= W[j][1]:
                        violations += 1
                if tracker and prev2 is not None:
                    d2 = max(abs(goal[j] - 2 * prev[j] + prev2[j]) for j in range(N))
                    max_d2 = max(max_d2, d2)
                    if d2 * T.Q > spec.TRACKER_STOP_AQ + 2 * T.Q:  # d2 > A_s·h² + 2 ticks
                        violations += 1
                prev2, prev = prev, goal
    return h.value, violations, max_d2


def render_generator(fast=True):
    rows = generator_rows()
    seq = generator_sequences(False)
    stored = _stored("generator") if fast else {}
    fuzz, loop = [], []
    for seed, count in ((0x6E7A01, 200_000),):
        key = ("fuzz", (seed, count))
        fuzz.append(stored[key] if key in stored else [seed, count, gen_fuzz(seed, count), 0])
    for seed, seqs, frames in ((0xC10501, 120, 60),):
        key = ("closed_loop", (seed, seqs, frames))
        if key in stored:
            loop.append(stored[key])
        else:
            digest, violations, _d2 = closed_loop(seed, seqs, frames, False)
            loop.append([seed, seqs, frames, digest, violations])
    h = Fnv1a()
    for r in rows:
        h.mix(r[-1])
    for op in seq:
        if op[0] == 1:
            h.mix(op[-1])
        elif op[0] == 2:
            for x in op[2:]:
                h.mix(x)
    for key, blocks in (("fuzz", fuzz), ("closed_loop", loop)):
        for block in blocks:
            h.mix(block[BLOCK_PARAMS[key]])
    meta = {"columns": "cases: joint, kind (0 row, 1 rest, 2 teleop), q, v_ff, span_us, age_us, goal; "
                       "sequences: [0, mode, held×6] enter | [1, arrival, q×6, v×6, span, verdict] offer | "
                       "[2, now, goal×6] cycle | [3] leave",
            "fuzz_columns": "seed, count, hash (u32), 0",
            "closed_loop_columns": "seed, sequences, frames, hash (u32), goals outside W_j",
            "oracle": "reference/generator.py (tracker off)",
            "closed_loop_check": {"seed": 0xC10502, "sequences": 2000, "frames": 60},
            "count": len(rows) + len(seq) + sum(b[1] for b in fuzz) + sum(b[1] for b in loop), "hash": h.hex()}
    return _dump("generator", meta, [("cases", rows), ("sequences", seq), ("fuzz", fuzz), ("closed_loop", loop)])


# ── tracker (BP_TRACKER builds) ────────────────────────────────────────────
# Four limit sets (the research's check_c_port2.py LIMSETS: the arm's table and three adversarial
# ones), as Q8 integers per cycle: (Vq, Aq, Jq, stop Aq, stop Jq, nv, nlin), the band [128, 3967].
LIMSETS = (
    None,                                        # the arm spec's per-joint table and W_j
    (7270, 512, 256, 650, 512, 2, 8),            # V 2840, A 20000, J 1e6, A_s 25400, J_s 2e6
    (2560, 128, 26, 205, 51, 3, 12),             # V 1000, A 5000, J 1e5, A_s 8000, J_s 2e5, T_V 30 ms
    (7270, 1024, 768, 1024, 768, 1, 4),          # V 2840, A 40000, J 3e6, T_V 10 ms
)
STREAMS = ("smooth", "steps", "noise", "ramp", "edges")


def _limset_cfg(index):
    if LIMSETS[index] is None:
        return T.arm_config()
    vq, aq, jq, saq, sjq, nv, nlin = LIMSETS[index]
    return [T.custom_config(vq, aq, jq, saq, sjq, 128, 3967, nv, nlin) for _ in range(N)]


def law_stream(seed, limset, stream, cycles):
    """The tracker law alone on a PRNG stream: in-band targets per kind (the generator clamps every
    target into W_j, so that is the law's whole domain and ``isqrt32_ok``'s bound), random BRAKE cycles
    (the brake target is the position at brake entry, as the generator passes it) → hash over every goal."""
    r, h = SplitMix64(seed), Fnv1a()
    cfg = _limset_cfg(limset)
    p = [r.between(c.lo // T.Q, c.hi // T.Q) for c in cfg]
    st = [T.State(c, p0) for c, p0 in zip(cfg, p)]
    braking = [False] * N
    frozen = [0] * N
    target = [x * T.Q for x in p]
    for k in range(cycles):
        for j in range(N):
            c = cfg[j]
            span_q = c.hi - c.lo
            if stream == STREAMS.index("smooth"):
                target[j] += r.between(-3 * T.Q, 3 * T.Q)
            elif stream == STREAMS.index("steps"):
                if r.below(50) == 0:
                    target[j] = c.lo + r.below(span_q + 1)
            elif stream == STREAMS.index("noise"):
                target[j] += r.between(-12 * T.Q, 12 * T.Q)
            elif stream == STREAMS.index("ramp"):
                target[j] += (1 if (k // 50) % 2 == 0 else -1) * 45 * T.Q
            else:
                target[j] = c.lo if (k // 60) % 2 == 0 else c.hi
            target[j] = max(c.lo, min(c.hi, target[j]))   # the generator's clamp into W_j: the law's domain
            vt = r.between(-c.law.Vq, c.law.Vq) if stream != STREAMS.index("steps") else 0
            law = T.BRAKE if r.below(100) < 15 else T.TRACK
            if law == T.BRAKE:
                if not braking[j]:
                    frozen[j] = st[j].p
                braking[j] = True
                pt = frozen[j]
            else:
                braking[j] = False
                pt = target[j]
            h.mix(T.step(c, st[j], pt, vt, law))
    return h.value


def brake_no_return():
    """BrakeNoReturn: from every speed v ≤ V of every joint (every 64th Q8 step and V itself), TRACK a far
    target until v is reached, then BRAKE: the goal never moves back. (hash over each rest goal,
    violations)."""
    h, violations, cases = Fnv1a(), 0, 0
    cfg = T.arm_config()
    for j in range(N):
        c = cfg[j]
        speeds = sorted(set(list(range(64, c.law.Vq + 1, 64)) + [c.law.Vq]))
        for vq in speeds:
            for sign in (1, -1):
                start = (c.lo + c.hi) // 2 // T.Q
                s = T.State(c, start)
                far = c.hi if sign > 0 else c.lo
                for _ in range(400):                       # accelerate toward the far edge
                    if abs(s.v) >= vq:
                        break
                    T.step(c, s, far, sign * vq, T.TRACK)
                last = None
                for _ in range(400):
                    g = T.step(c, s, 0, 0, T.BRAKE)
                    if last is not None and (g - last) * sign < 0:
                        violations += 1
                    last = g
                h.mix(last)
                cases += 1
    return h.value, violations, cases


def render_tracker(fast=True):
    seq = generator_sequences(True)
    stored = _stored("tracker") if fast else {}
    law = []
    for limset in range(len(LIMSETS)):
        for stream in range(len(STREAMS)):
            seed = 0x7A0000 + limset * 16 + stream
            key = ("law", (seed, limset, stream, 600))
            law.append(stored[key] if key in stored
                       else [seed, limset, stream, 600, law_stream(seed, limset, stream, 600), 0])
    loop = []
    for seed, seqs, frames in ((0x7C1001, 60, 60),):
        key = ("closed_loop", (seed, seqs, frames))
        if key in stored:
            loop.append(stored[key])
        else:
            digest, violations, d2 = closed_loop(seed, seqs, frames, True)
            loop.append([seed, seqs, frames, digest, violations, d2])
    bdigest, bviol, bcases = brake_no_return()
    brake = [[bcases, bdigest, bviol]]
    h = Fnv1a()
    for op in seq:
        if op[0] == 1:
            h.mix(op[-1])
        elif op[0] == 2:
            for x in op[2:]:
                h.mix(x)
    for block in law:
        h.mix(block[4])
    for block in loop:
        h.mix(block[3])
    h.mix(bdigest)
    ok, worst = T.isqrt32_ok(T.arm_config())
    meta = {"columns": "sequences as the generator family's; law: [seed, limit set, stream, cycles, hash (u32), 0]; "
                       "closed_loop: [seed, sequences, frames, hash (u32), violations, max second difference]; "
                       "brake: [cases, hash (u32), swing-backs]",
            "oracle": "reference/tracker.py (sim/tracker2.py) + reference/generator.py (tracker on)",
            "limit_sets": [list(x) if x else "arm_spec" for x in LIMSETS], "streams": list(STREAMS),
            "isqrt32_radicand_max": worst,
            "closed_loop_check": {"seed": 0x7C1002, "sequences": 2000, "frames": 60},
            "count": len(seq) + sum(b[3] for b in law) + sum(b[1] for b in loop) + bcases, "hash": h.hex()}
    return _dump("tracker", meta, [("sequences", seq), ("law", law), ("closed_loop", loop), ("brake", brake)])


RENDERERS = {"stop": render_stop, "read_fail": render_read_fail, "setpoint_validate": render_setpoint_validate,
             "generator": render_generator, "tracker": render_tracker}


def render_all(fast=True):
    out = {}
    for family in FAMILIES:
        fn = RENDERERS[family]
        text = fn() if family in ("stop", "read_fail") else fn(fast=fast)
        out[os.path.join(OUT_DIR, f"{family}.json")] = text
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="recompute every hash and write the files")
    args = ap.parse_args(argv)
    for rel, text in render_all(fast=not args.write).items():
        path = os.path.join(_REPO, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
