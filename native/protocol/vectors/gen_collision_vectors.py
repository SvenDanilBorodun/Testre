# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The collision stop's vector families (spec B, B16; appendix protocol §7.4), written from the Python reference
(``edubotics_boardproto/reference/collision.py``) into ``vectors/collision/*.json``:

- ``gravity``: HOME, the camera tower's observation pose, the 32 corners of the joint box and 256 seeded poses over
  the whole joint range → τ1..τ5, the driver's ``limp_gravity_torques`` (which the reference equals bit for bit).
  q in µrad, τ in nN·m. The C core (float32) must match within 1·10⁻⁴ N·m: compared by value; the file's ``hash``
  is FNV-1a over each pose's verdict (0: within the tolerance), the form B09's comparison reads.
- ``hold``: this cycle's readings, the goals, the torque and missed masks, whether the model is fitted → HOLD_MEASURED's six goals
  (``hold_goals``), exact. A row whose hang lies within ``TIE`` ticks of a half is left out, so float32 can never turn a rounding.
- ``detector``: models (a, b, c, d, θ ×10⁶, ω0 in steps/s), sequences of cycles (the readings of all six servos,
  the torque and missed masks; a servo that did not answer carries ``UNREAD`` values, which the detector must never
  read) → each cycle's candidate, trip and overload masks (exact; the file's ``hash`` is FNV-1a over them) and
  residuals of joints 1–5 (in 10⁻³ load units, compared within the runner's tolerance), and the scope table (kernel
  state, scope bits → armed). Every judged residual whose joint has a gravity torque lies at least ``MARGIN`` from
  its θ, so float32 can never turn a decision; the boundary itself (|r| = θ exactly) is probed on joints 1 and 5,
  whose torque is exactly 0.

The C runner (``native/firmware/host/kernel_vectors.c``, families ``gravity``, ``hold`` and ``collision``) replays the
files; B09's QEMU run compares the same within the same tolerance.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROTOCOL = os.path.dirname(_HERE)
_REPO = os.path.dirname(os.path.dirname(_PROTOCOL))
if _PROTOCOL not in sys.path:
    sys.path.insert(0, _PROTOCOL)

from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision as C  # noqa: E402
from edubotics_boardproto.reference.rng import Fnv1a, SplitMix64  # noqa: E402

OUT_DIR = "native/protocol/vectors/collision"
NOTICE = ("GENERATED — do not edit. Rendered by native/protocol/vectors/gen_collision_vectors.py from the collision "
          "reference (native/protocol/edubotics_boardproto/reference/collision.py) and native/protocol/arm_spec.py.")
HOME_Q = (0.0, 0.64, 0.64, 0.0, 0.0)
OBSERVATION_Q = (0.0, 0.10, 2.20, -1.61, 0.0)     # the camera tower's observation pose (the contract's)
HOME_TICKS = (2048, 2465, 2465, 2048, 2048, 2635)
SEED_POSES = 0xB16_6A71
SEED_FUZZ = 0xB16_D37C
SEED_HOLD = 0xB16_401D
MARGIN = 1.0                                       # load units between a judged residual and its θ
TIE = 0.02                                         # ticks between a hang and the half it is rounded at
UNREAD = {"pos": 1531, "vel": 3001, "load": -977}  # added to / standing in for a missed servo's reading
SCALE = 1_000_000                                  # model parameters in the file
OVERLOAD = C.OVERLOAD_BIT
ALL = 0x3F
LIMITS = tuple(spec.JOINT_LIMITS_RAD[:5])
# Model 0 is the arm spec's; model 1 a fitted-looking one with every term live: a of both signs, friction b with ω0
# inside the gate (0 steps/s: any motion), viscous c, offsets d, a θ per joint.
FITTED = C.Model(a=(300.0, -210.5, 190.25, -330.0, 350.0), b=(12.5, -20.0, 30.0, 8.0, -15.0),
                 c=(4.0, -6.5, 10.0, 2.0, -3.0), d=(-5.0, 25.0, -18.0, 7.5, 3.0),
                 theta=(150.5, 220.25, 180.75, 120.5, 100.25), omega0_steps=(13, 6, 20, 0, 32),
                 hang=(0.0, 0.081, -0.197, 0.093, 0.0))
MODELS = (C.COMPILED, FITTED)


def out_path(name):
    return os.path.join(_REPO, OUT_DIR, f"{name}.json")


def _dump(family, meta, sections):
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


# ── gravity ─────────────────────────────────────────────────────────────────
def urad(q) -> int:
    return round(q * 1_000_000)


def gravity_row(q_urad):
    tau = C.gravity_tau(tuple(v / 1_000_000 for v in q_urad))
    return list(q_urad) + [round(t * 1e9) for t in tau]


def seeded_poses(seed, count):
    """``count`` poses in µrad, uniform over the joint box of joints 1–5."""
    r = SplitMix64(seed)
    return [tuple(r.between(urad(lo), urad(hi)) for lo, hi in LIMITS) for _ in range(count)]


def gravity_poses(seeded=256):
    poses = [tuple(urad(v) for v in HOME_Q), tuple(urad(v) for v in OBSERVATION_Q)]
    for corner in range(32):
        poses.append(tuple(urad(LIMITS[j][corner >> j & 1]) for j in range(5)))
    return poses + seeded_poses(SEED_POSES, seeded)


def render_gravity():
    rows = [gravity_row(q) for q in gravity_poses()]
    verdicts = Fnv1a()
    for _row in rows:
        verdicts.mix(0)
    meta = {"columns": "q1..q5 (µrad), tau1..tau5 (nN·m, the driver's limp_gravity_torques; tau1 = tau5 = 0)",
            "oracle": "reference/collision.py gravity_tau (the driver's, bit for bit)", "count": len(rows),
            "hash": verdicts.hex()}
    return _dump("gravity", meta, [("poses", rows)])


# ── detector ────────────────────────────────────────────────────────────────
def model_row(index, m):
    def scaled(values):
        return [round(v * SCALE) for v in values]
    return [index] + scaled(m.a) + scaled(m.b) + scaled(m.c) + scaled(m.d) + scaled(m.theta) + list(m.omega0_steps) + scaled(m.hang)


def _file_model(row):
    """A model as the C runner builds it from a row (every parameter through its integer)."""
    k = C.N
    vals = [v / SCALE for v in row[1:1 + 5 * k]]
    return C.Model(*(vals[i * k:(i + 1) * k] for i in range(5)), omega0_steps=row[1 + 5 * k:1 + 6 * k], hang=[v / SCALE for v in row[1 + 6 * k:1 + 7 * k]])


def pred(model, pos, vel, j):
    return C.predicted_load(model, j, C.gravity_tau(C.joint_angles(pos))[j], vel[j])


class Seq:
    """One sequence's cycles: each a dict of the six-servo reading and the two masks."""

    def __init__(self, model_index):
        self.model_index = model_index
        self.cycles = []

    def add(self, pos=HOME_TICKS, vel=(0,) * 6, load=None, status=(0,) * 6, torqued=ALL, missed=0, extra=None,
            count=1):
        """``extra`` {joint index: load units added to the model's prediction} (rounded); joints without one read
        their prediction (rounded), the claw 0 unless ``load`` names it. A servo in ``missed`` carries the
        ``UNREAD`` values instead (its status as given)."""
        model = MODELS[self.model_index]
        for _ in range(count):
            row_pos, row_vel, row_load = list(pos), list(vel), [0] * 6
            for j in range(C.N):
                row_load[j] = round(pred(model, pos, vel, j) + (extra or {}).get(j, 0.0))
            if load is not None:
                for j, v in load.items():
                    row_load[j] = v
            for j in range(6):
                if missed >> j & 1:
                    row_pos[j] = (row_pos[j] + UNREAD["pos"]) % spec.TICKS_PER_REV
                    row_vel[j], row_load[j] = UNREAD["vel"], UNREAD["load"]
            self.cycles.append({"pos": row_pos, "vel": row_vel, "load": row_load, "status": list(status),
                                "torqued": torqued, "missed": missed})
        return self


def _contact(j, model_index=0, size=None):
    theta = MODELS[model_index].theta[j]
    return {j: theta + (size if size is not None else 100.0)}


def scenario_sequences():
    """The named scenarios of B16's edge cases (every list a sequence)."""
    seqs = []

    def new(model=0):
        s = Seq(model)
        seqs.append(s)
        return s

    new().add(count=20)                                                        # rest: nothing
    for j in range(C.N):                                                       # contact on each joint: trip at 15
        new().add(count=3).add(extra=_contact(j), count=18)
    new().add(extra=_contact(2), count=14).add(count=1).add(extra=_contact(2), count=16)   # a debounce reset
    for v in (32, -32, 33, -33):                                               # the gate, both signs, both sides
        new().add(vel=(0, v, 0, 0, 0, 0), extra=_contact(1), count=17)
    new().add(vel=(0, 32, 0, 0, 0, 0), extra=_contact(1), count=7).add(vel=(0, 33, 0, 0, 0, 0), extra=_contact(1)) \
        .add(vel=(0, 32, 0, 0, 0, 0), extra=_contact(1), count=16)             # one cycle past the gate restarts
    # ω changes sign inside the gate under friction (model 1, joint 1: b 12.5, ω0 13 steps/s, θ 150.5, no torque):
    # at ±20 steps/s the prediction is +7.6 / −17.6, so a load of −200 stays beyond θ on both signs (a trip at 15)
    # and −155 only at +20 (162.6 against 137.4): each sign change restarts the count, nothing trips.
    for load in (-200, -155):
        s = new(1)
        for i in range(17):
            s.add(vel=(20 if i % 2 else -20, 0, 0, 0, 0, 0), load={0: load})
    new(1).add(vel=(0, 0, 0, 13, 0, 0), extra=_contact(3, 1), count=16)    # ω0 = 0: friction at any speed
    # θ exactly (joint 1 and joint 5 carry no gravity torque: |r| = θ is exact in float32 too)
    for j, value in ((0, 300), (0, -300), (0, 299), (4, 300), (4, -299)):
        new().add(load={j: value}, count=16)
    # the overload bit: at once on an answering arm joint, never on the claw, a limp or an unanswered joint
    new().add(count=2).add(status=(0, 0, 0, OVERLOAD, 0, 0)).add(count=2)
    new().add(status=(0, 0, 0, 0, 0, OVERLOAD), load={5: 1000}, count=3)
    new().add(status=(0, 0, 0, OVERLOAD, 0, 0), torqued=ALL & ~0x08, count=2)
    new().add(status=(0, 0, 0, OVERLOAD, 0, 0), missed=0x08, count=2)
    new().add(status=(0, 0, 0, OVERLOAD, 0, 0), missed=0x02, count=2)      # another joint missing: still trips
    # the claw: never judged, its dropouts restart nothing
    new().add(load={5: 1000}, count=16)
    s = new()
    for i in range(16):
        s.add(extra=_contact(1), missed=0x20 if i % 2 else 0)
    # another arm joint that did not answer: joint 2 is judged on its last position and keeps counting
    new().add(extra=_contact(1), count=10).add(extra=_contact(1), missed=0x08).add(extra=_contact(1), count=16)
    # a limp joint is not judged; another limp joint does not disturb the rest
    new().add(extra=_contact(1), torqued=ALL & ~0x02, count=16)
    new().add(extra=_contact(1), torqued=ALL & ~0x04, count=16)
    new().add(extra=_contact(2), count=40)                                    # the count saturates, the trip stays
    new().add(extra={1: -(300.0 + 100.0)}, count=16)                          # a negative residual trips too
    new(1).add(vel=(0, 32, -32, 0, 0, 0), extra={1: 220.25 + 5.0, 2: -(180.75 + 5.0)}, count=16)
    new(1).add(count=20)                                                      # model 1 at rest: nothing
    # a missed reply (owner decision 2026-12-14), a contact on joint 2 throughout: its own reply missed STALE
    # cycles pauses the count, one more restarts it; joint 4's position STALE cycles old still feeds the model,
    # older pauses joint 2 (held); joints 1 and 5 have no gravity torque and stay judged; after a reset a joint
    # not yet seen is older than any
    c2 = _contact(1)
    new().add(extra=c2, count=10).add(extra=c2, missed=0x02, count=C.STALE).add(extra=c2, count=8)
    new().add(extra=c2, count=10).add(extra=c2, missed=0x02, count=C.STALE + 1).add(extra=c2, count=16)
    new().add(extra=c2, count=6).add(extra=c2, missed=0x08, count=C.STALE).add(extra=c2, count=8)
    new().add(extra=c2, count=6).add(extra=c2, missed=0x08, count=C.STALE + 2).add(extra=c2, count=10)
    new().add(extra={**_contact(0), **_contact(4)}, missed=0x04, count=20)
    new().add(extra=c2, missed=0x08, count=2).add(extra=c2, count=16)
    # a stale position feeds the model only when its joint was last read within the gate (coordinator 2026-12-14):
    # joint 4 last read at 32 steps/s feeds it, at 33 joint 2 pauses while joint 4 is stale
    for v in (32, 33):
        new().add(vel=(0, 0, 0, v, 0, 0), extra=c2, count=6).add(extra=c2, missed=0x08, count=2) \
            .add(extra=c2, count=10)
    # a pause is bounded like a joint's own missed replies (coordinator 2026-12-14): more than STALE paused cycles in
    # a row restart the count. Joint 3 last read at 652 steps/s, then silent: two contacts 0.9 s apart stay two
    fast = (0, 0, 652, 0, 0, 0)
    new().add(vel=fast, extra=c2, count=10).add(missed=0x04, count=90).add(extra=c2, count=5)
    for paused in (C.STALE, C.STALE + 1):
        new().add(vel=fast, extra=c2, count=10).add(extra=c2, missed=0x04, count=paused).add(extra=c2, count=16)
    return seqs


def fuzz_sequences(seed, sequences, cycles):
    """Seeded sequences over the whole joint range: random speeds about the gate, contacts that come and go,
    status bits, dropouts (single and bursts up to STALE + 3 cycles of one servo) and limp joints; every judged
    residual of a joint with torque ≥ MARGIN from θ."""
    r = SplitMix64(seed)
    out = []
    for _ in range(sequences):
        s = Seq(r.below(len(MODELS)))
        model = MODELS[s.model_index]
        pos = [r.between(lo, hi) for lo, hi in spec.WINDOWS]
        contact, burst, burst_left = 0, 0, 0
        for _c in range(cycles):
            if not burst_left and r.below(8) == 0:
                burst, burst_left = r.below(6), 1 + r.below(C.STALE + 3)
            missed = (1 << burst) if burst_left else 0
            burst_left = max(0, burst_left - 1)
            if r.below(15) == 0:
                missed |= 1 << r.below(6)
            for j in range(5):
                if not missed >> j & 1:           # a missed joint holds still: its last answer is its position
                    pos[j] = max(spec.WINDOWS[j][0], min(spec.WINDOWS[j][1], pos[j] + r.between(-6, 6)))
            vel = [r.between(-45, 45) for _ in range(6)]
            if r.below(6) == 0:
                contact ^= 1 << r.below(5)
            status = [OVERLOAD if r.below(80) == 0 else (0x04 if r.below(60) == 0 else 0) for _ in range(6)]
            torqued = ALL if r.below(10) else ALL & ~(1 << r.below(6))
            extra = {}
            for j in range(5):
                theta = model.theta[j]
                if contact >> j & 1:
                    extra[j] = (1 if r.below(2) else -1) * (theta + r.between(2, 150))
                else:
                    extra[j] = r.between(-int(theta) + 2, int(theta) - 2)
            s.add(pos=pos, vel=vel, status=status, torqued=torqued, missed=missed, extra=extra)
        out.append(s)
    return out


def detector_rows(seqs):
    """The rows of every sequence (seq, model, torqued, missed, pos×6, vel×6, load×6, status×6, candidate, trip,
    overload, r1..r5 in 10⁻³ load units) and the FNV-1a hash of the decisions."""
    rows, h = [], Fnv1a()
    for index, s in enumerate(seqs):
        det = C.Detector(_file_model(model_row(s.model_index, MODELS[s.model_index])))
        for cy in s.cycles:
            out = det.step(cy["pos"], cy["vel"], cy["load"], cy["status"], cy["torqued"], cy["missed"])
            _check_margin(det.model, out)
            for word in (out.candidate, out.trip, out.overload):
                h.mix(word)
            rows.append([index, s.model_index, cy["torqued"], cy["missed"]] + cy["pos"] + cy["vel"] + cy["load"]
                        + cy["status"] + [out.candidate, out.trip, out.overload]
                        + [round(v * 1000) for v in out.residual])
    return rows, h.hex()


def _check_margin(model, out):
    """A judged residual of a joint with a gravity torque lies at least MARGIN from θ (else float32 could turn it)."""
    for j in range(C.N):
        judged = out.judged >> j & 1 and C.GRAVITY_JOINTS >> j & 1
        if judged and abs(abs(out.residual[j]) - model.theta[j]) < MARGIN:
            raise ValueError(f"a residual {out.residual[j]} within {MARGIN} of θ {model.theta[j]} (joint {j + 1})")


def scope_rows():
    rows = []
    for state in sorted(G.ENUMS["kernel_state"].values()):
        for bits in range(4):
            for fitted in (False, True):
                rows.append([state, bits, int(fitted), int(C.in_scope(state, bits, compiled=("teleop",), fitted=fitted))])
    return rows


def render_detector():
    seqs = scenario_sequences() + fuzz_sequences(SEED_FUZZ, 48, 20)
    rows, digest = detector_rows(seqs)
    scope = scope_rows()
    meta = {"columns": "seq, model, torqued, missed, pos×6, vel×6, load×6, status×6, candidate, trip, overload, "
                       "r1..r5 (10⁻³ load units)",
            "oracle": "reference/collision.py Detector", "margin": MARGIN, "count": len(rows) + len(scope),
            "hash": digest}
    return _dump("collision", meta, [("models", [model_row(i, m) for i, m in enumerate(MODELS)]),
                                      ("cycles", rows), ("scope", scope)])


# ── the hold at the measured position ───────────────────────────────────────
def _ties(model, pos):
    """Whether a hang of this pose lies within TIE of the half at which it is rounded."""
    tau = C.gravity_tau(C.joint_angles(pos))
    hangs = [model.hang[j] * C.predicted_load(model, j, tau[j], 0) for j in range(C.N)]
    return any(abs(abs(h) % 1.0 - 0.5) < TIE for h in hangs)


def hold_rows():
    """model, fitted, torqued, missed, pos×6, goal×6, held×6: HOME and the observation pose under every mask that matters, each joint's reading at, on
    and beyond both ends of its window, and seeded poses with seeded masks."""
    r, cases = SplitMix64(SEED_HOLD), []
    observation = tuple(round(q / spec.RAD_PER_TICK) * s + spec.CENTER_TICK for q, s in zip(OBSERVATION_Q, spec.JOINT_SIGNS)) + (HOME_TICKS[5],)
    away = tuple(p + 60 for p in HOME_TICKS)
    for pose in (HOME_TICKS, observation):
        for fitted in (1, 0):
            for torqued, missed in [(ALL, 0)] + [(ALL, 1 << j) for j in range(6)] + [(ALL ^ (1 << j), m) for j in range(6) for m in (0, 1 << j)] + [(0, 0), (ALL, ALL)]:
                cases.append((fitted, torqued, missed, pose, away))
    for j, (lo, hi) in enumerate(spec.SETPOINT_WINDOWS):
        for at in (0, lo - 40, lo - 1, lo, lo + 1, lo + 9, hi - 9, hi - 1, hi, hi + 1, hi + 40, spec.TICKS_PER_REV - 1):
            cases.append((1, ALL, 0, HOME_TICKS[:j] + (at,) + HOME_TICKS[j + 1:], away))
    for _ in range(400):
        pose = tuple(r.between(0, spec.TICKS_PER_REV - 1) if r.below(8) == 0 else r.between(lo, hi) for lo, hi in spec.WINDOWS)
        goal = tuple(p + r.between(-300, 300) for p in pose)
        cases.append((int(r.below(5) > 0), ALL if r.below(4) else r.below(64), 0 if r.below(3) else r.below(64), pose, goal))
    rows, h = [], Fnv1a()
    for index, model in enumerate(MODELS):
        used = _file_model(model_row(index, model))
        for fitted, torqued, missed, pos, goal in cases:
            if _ties(used, pos):
                continue
            held = C.hold_goals(pos, goal, torqued, missed, used, bool(fitted))
            for word in held:
                h.mix(word & 0xFFFFFFFF)
            rows.append([index, fitted, torqued, missed, *pos, *goal, *held])
    return rows, h.hex()


def render_hold():
    rows, digest = hold_rows()
    meta = {"columns": "model, fitted, torqued, missed, pos×6, goal×6, held×6", "oracle": "reference/collision.py hold_goals", "count": len(rows), "hash": digest}
    return _dump("hold", meta, [("models", [model_row(i, m) for i, m in enumerate(MODELS)]), ("holds", rows)])


def render_all():
    """{repo-relative path: text} of the three files."""
    return {f"{OUT_DIR}/gravity.json": render_gravity(), f"{OUT_DIR}/detector.json": render_detector(), f"{OUT_DIR}/hold.json": render_hold()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when a file differs")
    args = parser.parse_args(argv)
    bad = []
    for rel, text in render_all().items():
        path = os.path.join(_REPO, rel)
        current = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        if current != text:
            bad.append(rel)
            if not args.check:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8", newline="") as fh:
                    fh.write(text)
    for rel in bad:
        print(("stale: " if args.check else "wrote ") + rel)
    return 1 if (args.check and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
