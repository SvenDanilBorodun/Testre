# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6's fit: the collision stop's residual model per joint from B6 records (spec B, B16; appendix protocol
§7.4; appendix proofs B6, X11).

    python native/bench/b6_fit.py native/bench/records/phase3/B6-20270115-1 [more maps or soak record folders]
                                  [--contact <contact record folders>] [--k 6] [--floor 100]
                                  [--omega0 0.05 | --scan-omega0]

The fit reads the raw STATE tables of b6_collision.py's maps and soak records, the collision-free data; a contact
record is refused there (its pressed cycles are contacts) and goes to ``--contact``, the replay's. A cycle in which a
joint 1–5 missed its reply or reported a status bit is left out (an overload limits the servo's output, so its load
is no longer the model's). Per joint 1–5, over the cycles where it is torqued, in the servo's own direction
(``load = a·τ + b·sign(ω)·[|vel| > ω0] + c·ω + d``, τ the gravity torque of the driver's model, which the firmware
equals; ω the speed):

- **The fit, at rest first.** a and d by least squares over the cycles at rest (|vel| ≤ ω0: no friction term; a only
  where τ varies — joints 1 and 5 carry no torque in the model and keep the arm spec's a, which multiplies 0), the
  cycles the stop judges; then b and c over the moving cycles on what a and d leave, so the motion the stop never
  judges cannot pull a and d. ω0 is the arm spec's, ``--omega0``, or with ``--scan-omega0`` the value of
  ``OMEGA0_GRID_RAD_S`` with the smallest squared residual.
- **A holdout.** Every ``HOLDOUT_EVERY``-th block of ``HOLDOUT_BLOCK`` cycles stays out of the fit and is judged on its
  own (out of sample).
- **θ = max(k·σ_rest, floor)** (k 6, floor 100: 10 % of full scale, the threshold of Haddadin et al., IROS 2008;
  owner-approved), checked against what trips: 15 consecutive candidates, so the largest 15-cycle sliding minimum of
  |r| over the collision-free cycles at rest, on the fitted and on the held-out cycles; a θ that does not clear it by
  ``MAX_MARGIN`` (Mamedov & Mikhel 2020: bounds 5–10 % beyond the maximum of collision-free validation data) is a
  failure. The positive and negative sides are reported apart (r's sliding minimum and maximum), and the rest
  residuals by the direction the joint last moved in before it rested (stiction).
- **The replay.** The board's own detector (the reference) with the proposed model over every collision-free record
  (every cycle judged, as if the stop were armed throughout) must never trip, and over each ``--contact`` trial that
  tripped on the board must trip.

The proposal is written as its own record (gate B6 or X11) and printed as the arm_spec.py block, with
COLLISION_FIT_RECORD naming the fitted records. Nothing changes arm_spec.py: the owner's sign-off does.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b6_collision  # noqa: E402
from lib import hat_link, record  # noqa: E402

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402

K = 6.0
FLOOR = 100.0
MAX_MARGIN = 1.10
MIN_CYCLES = 1000
HOLDOUT_BLOCK = 500                # cycles (5 s): a pose's glide and hold, about
HOLDOUT_EVERY = 5                  # every 5th block is held out: 20 %
OMEGA0_GRID_RAD_S = tuple(round(0.01 * i, 2) for i in range(11))
RAW_TABLES = ("states.csv.gz", "soak_states.csv.gz")
FIT_RUNS = ("maps", "soak")


# ── the records ─────────────────────────────────────────────────────────────
def read_record(folder):
    """(the record id, its document, the STATE rows of its raw tables — b6_collision.py's columns, each a dict of
    ints, in order); the folder verified first (``record.read_record``: named after its record id, every raw file
    listed with its hash)."""
    doc = record.read_record(folder)
    rows = []
    for name in sorted(os.listdir(os.path.join(folder, "raw"))):
        if name not in RAW_TABLES:
            continue
        with open(os.path.join(folder, "raw", name), "rb") as fh:
            text = gzip.decompress(fh.read()).decode("utf-8")
        reader = csv.reader(io.StringIO(text))
        header = next(reader)
        for line in reader:
            rows.append(dict(zip(header, (int(v) for v in line))))
    return doc["record_id"], doc, rows


def fit_rows(folder):
    """A maps or soak record's id and rows; any other run is refused (a contact record's pressed cycles are not
    collision-free: it is the replay's, ``--contact``)."""
    record_id, doc, rows = read_record(folder)
    run = doc["parameters"].get("run")
    if run not in FIT_RUNS:
        raise ValueError(f"{folder}: a {run} record is no fit data (maps and soak only; a contact record goes to "
                         "--contact)")
    return record_id, rows


def contact_rows(folder):
    """A contact record's id, its trials and its rows."""
    record_id, doc, rows = read_record(folder)
    if doc["parameters"].get("run") != "contact":
        raise ValueError(f"{folder}: --contact takes contact records")
    return record_id, doc["summary"]["trials"], rows


# ── the cycles ──────────────────────────────────────────────────────────────
def usable(row):
    """A cycle every arm joint answered without a status bit (an overload limits the output: not the model's load)."""
    return not row["missed"] & model.ARM_MASK and not any(row[f"status{j}"] for j in range(1, model.N + 1))


def cycles(rows, offset=0):
    """Per joint 1–5: (its gravity torque, joint frame; vel; load; the cycle's index + ``offset``; whether a new run
    starts there) of every usable cycle it was judged in (torqued at its reading and after it:
    ``b6_collision.torqued_through``), and the count of cycles left out. A cycle with a missed reply or a status bit
    is left out and pauses the run, as on the board; a limp cycle and the record's start begin a new one."""
    out = {j: [] for j in range(model.N)}
    fresh = [True] * model.N
    left_out = 0
    for k, (row, torqued) in enumerate(zip(rows, b6_collision.torqued_through([row["torque_mask"] for row in rows]))):
        if not usable(row):
            left_out += 1
            continue
        pos = [row[f"pos{j}"] for j in range(1, 7)]
        tau = model.gravity_tau(model.joint_angles(pos))
        for j in range(model.N):
            if torqued >> j & 1:
                out[j].append((tau[j], row[f"vel{j + 1}"], row[f"load{j + 1}"], k + offset, fresh[j]))
                fresh[j] = False
            else:
                fresh[j] = True
    return out, left_out


def held_out(index):
    """Whether cycle ``index`` lies in a held-out block."""
    return (index // HOLDOUT_BLOCK) % HOLDOUT_EVERY == HOLDOUT_EVERY - 1


# ── the fit ─────────────────────────────────────────────────────────────────
def _solve(a, b):
    """Gaussian elimination with partial pivoting: x of a·x = b (a small dense system)."""
    n = len(b)
    m = [list(a[i]) + [b[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            raise ValueError("the fit is singular: the data does not tell these terms apart")
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col])]
    return [m[i][n] / m[i][i] for i in range(n)]


def least_squares(samples):
    """β of y ≈ x·β over (x, y) samples (the normal equations)."""
    n = len(samples[0][0])
    ata = [[0.0] * n for _ in range(n)]
    aty = [0.0] * n
    for x, y in samples:
        for p in range(n):
            aty[p] += x[p] * y
            for q in range(n):
                ata[p][q] += x[p] * x[q]
    return _solve(ata, aty)


def fit_joint(j, data, omega0_steps):
    """(a, b, c, d, the squared residual, whether a was fitted) of joint ``j`` (0–4) at ``omega0_steps``: a and d
    over the cycles at rest (|vel| ≤ ω0: no friction term), then b and c over the moving ones on what a and d
    leave."""
    with_tau = max(abs(x[0]) for x in data) > 1e-9
    sign = spec.JOINT_SIGNS[j]
    rest = [(t, l) for t, v, l, *_rest in data if abs(v) <= omega0_steps]
    moving = [(t, v, l) for t, v, l, *_rest in data if abs(v) > omega0_steps]
    if with_tau:
        a, d = least_squares([([sign * t, 1.0], l) for t, l in rest])
    else:
        a, d = spec.COLLISION_A[j], least_squares([([1.0], l) for _t, l in rest])[0]
    b, c = least_squares([([1.0 if v > 0 else -1.0, v * spec.RAD_PER_TICK], l - a * sign * t - d)
                          for t, v, l in moving])
    m = model.Model((a,) * 5, (b,) * 5, (c,) * 5, (d,) * 5, (1.0,) * 5, (omega0_steps,) * 5)
    sse = sum((l - model.predicted_load(m, j, t, v)) ** 2 for t, v, l, *_rest in data)
    return a, b, c, d, sse, with_tau


# ── what the stop sees of a residual ────────────────────────────────────────
def residual_runs(m, j, entries):
    """Joint ``j``'s residuals under model ``m``: the runs at rest of the fitted and of the held-out cycles, each a
    list of (r, the direction the joint last moved in before it rested: +, − or ? before any), and the fitted moving
    residuals. A run ends where the joint moves, a new run starts (``cycles``) or the cycles change part."""
    series = {False: [[]], True: [[]]}
    moving, approach, last = [], "?", None
    for t, v, l, i, fresh in entries:
        part = held_out(i)
        if fresh:
            approach = "?"
        if fresh or part != last or abs(v) > model.GATE_STEPS:
            series[part].append([])
        last = part
        r = l - model.predicted_load(m, j, t, v)
        if abs(v) > model.GATE_STEPS:
            approach = "+" if v > 0 else "-"
            if not part:
                moving.append(r)
            continue
        series[part][-1].append((r, approach))
    return ([run for run in series[False] if run], [run for run in series[True] if run]), moving


def sliding(runs, n=model.DEBOUNCE):
    """What ``n`` candidates in a row see, over every window of n consecutive residuals at rest: the largest window
    minimum of |r| (a θ at or below it trips), the largest window minimum of r (the positive side) and the smallest
    window maximum of r (the negative side); None where no run reaches n."""
    worst_abs = upper = lower = None
    for run in runs:
        r = [x for x, _a in run]
        for i in range(len(r) - n + 1):
            window = r[i:i + n]
            low_abs, low, high = min(abs(x) for x in window), min(window), max(window)
            worst_abs = low_abs if worst_abs is None else max(worst_abs, low_abs)
            upper = low if upper is None else max(upper, low)
            lower = high if lower is None else min(lower, high)
    return {"window_min_abs": worst_abs, "upper": upper, "lower": lower}


def by_approach(runs):
    """The residuals at rest by the direction the joint last moved in before it rested (+, −; ? before any), each
    with its mean (stiction shifts it with the direction)."""
    out = {"+": [], "-": [], "?": []}
    for run in runs:
        for r, approach in run:
            out[approach].append(r)
    return {key: dict(b6_collision.stats(values), mean=round(sum(values) / len(values), 3) if values else 0.0)
            for key, values in out.items()}


def proposed_model(joints):
    """The detector's model of a proposal's joints."""
    j = [joints[str(i)] for i in range(1, model.N + 1)]
    return model.Model(*([x[key] for x in j] for key in ("a", "b", "c", "d", "theta")),
                       omega0_steps=[math.floor(x["omega0_rad_s"] / spec.RAD_PER_TICK) for x in j])


def fit(records, k=K, floor=FLOOR, omega0_rad_s=None, scan=False):
    """The proposal from collision-free records (each a list of STATE rows): per joint the fitted terms, ω0, θ and
    what the residual does on the fitted and the held-out cycles; and the failures."""
    data, left_out, offset = {j: [] for j in range(model.N)}, 0, 0
    for rows in records:
        got, dropped = cycles(rows, offset)
        left_out += dropped
        offset += len(rows)
        for j in range(model.N):
            data[j] += got[j]
    joints, failures = {}, []
    for j in range(model.N):
        train = [x for x in data[j] if not held_out(x[3])]
        rest = [x for x in train if abs(x[1]) <= model.GATE_STEPS]
        if len(rest) < MIN_CYCLES or len(train) - len(rest) < MIN_CYCLES:
            raise ValueError(f"joint {j + 1}: {len(rest)} cycles at rest and {len(train) - len(rest)} moving to fit; "
                             f"at least {MIN_CYCLES} of each are needed")
        grid = OMEGA0_GRID_RAD_S if scan else (
            spec.COLLISION_OMEGA0_RAD_S[j] if omega0_rad_s is None else omega0_rad_s,)
        best = None
        for w0 in grid:
            result = fit_joint(j, train, math.floor(w0 / spec.RAD_PER_TICK))
            if best is None or result[4] < best[1][4]:
                best = (w0, result)
        w0, (a, b, c, d, _sse, with_tau) = best
        m = model.Model((a,) * 5, (b,) * 5, (c,) * 5, (d,) * 5, (1.0,) * 5,
                        (math.floor(w0 / spec.RAD_PER_TICK),) * 5)
        (fitted, held), moving = residual_runs(m, j, data[j])
        at_rest = b6_collision.stats([r for run in fitted for r, _a in run])
        theta = max(k * at_rest["sigma"], floor)
        row = {"a": round(a, 3), "a_fitted": with_tau, "b": round(b, 3), "c": round(c, 3), "d": round(d, 3),
               "omega0_rad_s": w0, "theta": round(theta, 1), "rest": at_rest,
               "moving": b6_collision.stats(moving), "rest_by_approach": by_approach(fitted),
               "sliding": sliding(fitted),
               "held_out": {"rest": b6_collision.stats([r for run in held for r, _a in run]),
                            "sliding": sliding(held)}}
        joints[str(j + 1)] = row
        for name, window in (("fitted", row["sliding"]), ("held-out", row["held_out"]["sliding"])):
            worst = window["window_min_abs"]
            if worst is not None and theta < MAX_MARGIN * worst:
                failures.append(f"joint {j + 1}: θ {theta:.1f} does not clear the {name} cycles' largest "
                                f"{model.DEBOUNCE}-cycle run at rest (|r| ≥ {worst:.1f} throughout) by "
                                f"{round((MAX_MARGIN - 1) * 100)} %: it would trip with nothing touched")
    return {"joints": joints, "k": k, "floor": floor, "left_out_cycles": left_out, "failures": failures}


# ── the replay: the board's detector on the records ─────────────────────────
def replay_trips(m, rows):
    """The cycles at which the board's detector (the reference) with model ``m`` trips over ``rows``, every cycle
    judged as if the stop were armed throughout (a trip resets it, as the next mode entry would)."""
    det, trips = model.Detector(m), []
    for k, (row, torqued) in enumerate(zip(rows, b6_collision.torqued_through([row["torque_mask"] for row in rows]))):
        step = det.step([row[f"pos{j}"] for j in range(1, 7)], [row[f"vel{j}"] for j in range(1, 7)],
                        [row[f"load{j}"] for j in range(1, 7)], [row[f"status{j}"] for j in range(1, 7)], torqued,
                        row["missed"])
        if step.trip:
            trips.append((k, step.trip))
            det.reset()
    return trips


def replay(proposal, free, contacts):
    """The proposed model on the board's detector: its trips over each collision-free record ({id: rows}), which
    must be none, and over each contact trial that tripped on the board (``contacts``: {id: (trials, rows)}), which
    must each trip. Adds the outcome and its failures to ``proposal``."""
    m = proposed_model(proposal["joints"])
    out = {"collision_free": {}, "contact": {}}
    for record_id, rows in free.items():
        trips = replay_trips(m, rows)
        out["collision_free"][record_id] = len(trips)
        if trips:
            proposal["failures"].append(f"{record_id}: the proposed model trips {len(trips)} time(s) with nothing "
                                        f"touched (first at cycle {trips[0][0]}, joints {trips[0][1]:#04x})")
    for record_id, (trials, rows) in contacts.items():
        for trial in trials:
            if not trial["tripped"]:
                continue
            point = b6_collision.CONTACT_POINTS.index(trial["point"])
            mine = [row for row in rows if (row["pose"], row["speed"], row["phase"]) ==
                    (point, trial["repeat"] - 1, b6_collision.PHASES["contact"])]
            tripped = bool(replay_trips(m, mine))
            out["contact"][f"{record_id} {trial['point']} #{trial['repeat']}"] = tripped
            if not tripped:
                proposal["failures"].append(f"{record_id}: the proposed model does not trip on {trial['point']} "
                                            f"#{trial['repeat']}, where the board tripped")
    proposal["replay"] = out
    return proposal


def arm_spec_block(proposal, record_ids):
    """The arm_spec.py lines of a proposal."""
    j = [proposal["joints"][str(i)] for i in range(1, model.N + 1)]

    def row(key):
        return "(" + ", ".join(repr(float(x[key])) for x in j) + ")"

    return "\n".join([f"COLLISION_FIT_RECORD = {json.dumps(','.join(record_ids))}",
                      f"COLLISION_A = {row('a')}", f"COLLISION_B = {row('b')}", f"COLLISION_C = {row('c')}",
                      f"COLLISION_D = {row('d')}", f"COLLISION_THETA = {row('theta')}",
                      f"COLLISION_OMEGA0_RAD_S = {row('omega0_rad_s')}"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("records", nargs="+", help="B6 (or X11) record folders of b6_collision.py's maps and soak runs")
    ap.add_argument("--contact", nargs="*", default=[], help="contact record folders: each trip replayed")
    ap.add_argument("--k", type=float, default=K)
    ap.add_argument("--floor", type=float, default=FLOOR)
    ap.add_argument("--omega0", type=float, default=None, help="rad/s, every joint (default: the arm spec's)")
    ap.add_argument("--scan-omega0", action="store_true")
    ap.add_argument("--gate", choices=("B6", "X11"), default="B6")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    started_at = record.utc_now()
    try:
        free = dict(fit_rows(folder) for folder in args.records)
        contacts = {}
        for folder in args.contact:
            record_id, trials, rows = contact_rows(folder)
            contacts[record_id] = (trials, rows)
        proposal = replay(fit(list(free.values()), args.k, args.floor, args.omega0, args.scan_omega0), free,
                          contacts)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    ids = list(free)
    block = arm_spec_block(proposal, ids)
    print(block)
    for failure in proposal["failures"]:
        print(f"  - {failure}")
    folder = hat_link.write_record(
        args.gate, __file__, started_at=started_at, rig=record.rig(args, board="hat_a"), firmware=None,
        parameters={"records": ids, "contact_records": list(contacts), "k": args.k, "floor": args.floor,
                    "omega0": args.omega0, "scan_omega0": args.scan_omega0},
        summary={**proposal, "arm_spec": block}, proposed_bar={"theta_clears_rest_runs_by": MAX_MARGIN},
        verdict="pass" if not proposal["failures"] else "fail", notes=args.notes, records_dir=args.records_dir,
        phase="phase3")
    print(f"record: {folder}")
    return 0 if not proposal["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
