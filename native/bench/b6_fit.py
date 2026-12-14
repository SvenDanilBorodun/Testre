# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6's fit: the collision stop's residual model per joint from B6 records (spec B, B16; appendix protocol
§7.4; appendix proofs B6, X11).

    python native/bench/b6_fit.py native/bench/records/phase3/B6-20270115-1 [more record folders]
                                  [--k 6] [--floor 100] [--omega0 0.05 | --scan-omega0]

Reads every record's raw STATE table (b6_collision.py's ``maps`` and ``soak`` runs). Per joint 1–5, over the cycles
where it is torqued and every arm joint answered, the board's model in the servo's own direction —
``load = a·τ + b·sign(ω)·[|vel| > ω0] + c·ω + d`` with τ the gravity torque (the driver's model, which the firmware
equals) and ω the speed — is fitted by least squares (a only where τ varies: joints 1 and 5 carry no torque in the
model, and their a stays the arm spec's, where it multiplies 0). ω0 is the arm spec's, ``--omega0``, or with
``--scan-omega0`` the value of ``OMEGA0_GRID_RAD_S`` with the smallest squared residual. Then the residual
``r = load − pred`` over the same cycles: σ and max |r| at rest (|vel| ≤ the gate: the cycles the stop judges) and
moving. The proposal is the spec's θ_j = max(k·σ_rest, floor), k and the floor proposed here (defaults ``K``: a
debounced trip needs 15 consecutive cycles beyond θ, so θ answers the model's systematic error, which σ over the whole
map contains; ``FLOOR``: 10 % of full scale, the threshold of Haddadin et al., IROS 2008); a θ that does not clear the
largest collision-free residual at rest by ``MAX_MARGIN`` (Mamedov & Mikhel 2020: bounds 5–10 % beyond the maximum
of collision-free validation data) is a failure: it would trip with nothing touched.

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
OMEGA0_GRID_RAD_S = tuple(round(0.01 * i, 2) for i in range(11))
RAW_TABLES = ("states.csv.gz", "soak_states.csv.gz")


def read_states(folder):
    """The record id and the STATE rows of a record folder's raw tables (b6_collision.py's columns), each a dict of
    ints; the folder verified first (``record.verify_record_folder``: named after its record id, every raw file
    listed with its hash)."""
    problems = record.verify_record_folder(folder)
    if problems:
        raise ValueError(f"{folder}: " + "; ".join(problems))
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
    return os.path.basename(os.path.normpath(folder)), rows


def cycles(rows):
    """Per joint 1–5: (its gravity torque, joint frame; vel; load) of every cycle it was judged in (torqued at its
    reading and after it: ``b6_collision.torqued_through``)."""
    out = {j: [] for j in range(model.N)}
    for row, torqued in zip(rows, b6_collision.torqued_through([row["torque_mask"] for row in rows])):
        if row["missed"] & model.ARM_MASK:
            continue
        pos = [row[f"pos{j}"] for j in range(1, 7)]
        tau = model.gravity_tau(model.joint_angles(pos))
        for j in range(model.N):
            if torqued >> j & 1:
                out[j].append((tau[j], row[f"vel{j + 1}"], row[f"load{j + 1}"]))
    return out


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


def regressors(j, tau, vel, omega0_steps, with_tau):
    """The model's terms for joint ``j`` (0–4), in the servo's direction (the sign turns the joint-frame torque)."""
    friction = (1.0 if vel > 0 else -1.0) if abs(vel) > omega0_steps else 0.0
    row = [friction, vel * spec.RAD_PER_TICK, 1.0]
    return ([spec.JOINT_SIGNS[j] * tau] + row) if with_tau else row


def fit_joint(j, data, omega0_steps):
    """(a, b, c, d, sum of squared residuals) of joint ``j`` (0–4) at ``omega0_steps``."""
    with_tau = max(abs(t) for t, _v, _l in data) > 1e-9
    n = 4 if with_tau else 3
    ata = [[0.0] * n for _ in range(n)]
    aty = [0.0] * n
    for tau, vel, load in data:
        x = regressors(j, tau, vel, omega0_steps, with_tau)
        for p in range(n):
            aty[p] += x[p] * load
            for q in range(n):
                ata[p][q] += x[p] * x[q]
    beta = _solve(ata, aty)
    a, (b, c, d) = (beta[0], beta[1:]) if with_tau else (spec.COLLISION_A[j], beta)
    m = model.Model((a,) * 5, (b,) * 5, (c,) * 5, (d,) * 5, (1.0,) * 5, (omega0_steps,) * 5)
    sse = sum((load - model.predicted_load(m, j, tau, vel)) ** 2 for tau, vel, load in data)
    return a, b, c, d, sse, with_tau


def fit(rows, k=K, floor=FLOOR, omega0_rad_s=None, scan=False):
    """The proposal: per joint the fitted terms, ω0, the residual statistics, θ; and the failures."""
    by_joint = cycles(rows)
    joints, failures = {}, []
    for j in range(model.N):
        data = by_joint[j]
        rest = [x for x in data if abs(x[1]) <= model.GATE_STEPS]
        if len(rest) < MIN_CYCLES or len(data) - len(rest) < MIN_CYCLES:
            raise ValueError(f"joint {j + 1}: {len(rest)} cycles at rest and {len(data) - len(rest)} moving; at "
                             f"least {MIN_CYCLES} of each are needed")
        if scan:
            grid = OMEGA0_GRID_RAD_S
        else:
            grid = (spec.COLLISION_OMEGA0_RAD_S[j] if omega0_rad_s is None else omega0_rad_s,)
        best = None
        for w0 in grid:
            steps = math.floor(w0 / spec.RAD_PER_TICK)
            result = fit_joint(j, data, steps)
            if best is None or result[4] < best[1][4]:
                best = (w0, result)
        w0, (a, b, c, d, _sse, with_tau) = best
        m = model.Model((a,) * 5, (b,) * 5, (c,) * 5, (d,) * 5, (1.0,) * 5, (math.floor(w0 / spec.RAD_PER_TICK),) * 5)
        res_rest, res_moving = [], []
        for tau, vel, load in data:
            r = load - model.predicted_load(m, j, tau, vel)
            (res_rest if abs(vel) <= model.GATE_STEPS else res_moving).append(r)
        at_rest, moving = b6_collision.stats(res_rest), b6_collision.stats(res_moving)
        theta = max(k * at_rest["sigma"], floor)
        joints[str(j + 1)] = {"a": round(a, 3), "a_fitted": with_tau, "b": round(b, 3), "c": round(c, 3),
                              "d": round(d, 3), "omega0_rad_s": w0, "rest": at_rest, "moving": moving,
                              "theta": round(theta, 1)}
        if theta < MAX_MARGIN * at_rest["max_abs"]:
            failures.append(f"joint {j + 1}: θ {theta:.1f} does not clear the largest collision-free residual at rest "
                            f"({at_rest['max_abs']:.1f}) by {round((MAX_MARGIN - 1) * 100)} %: it would trip with "
                            "nothing touched")
    return {"joints": joints, "k": k, "floor": floor, "failures": failures}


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
    ap.add_argument("--k", type=float, default=K)
    ap.add_argument("--floor", type=float, default=FLOOR)
    ap.add_argument("--omega0", type=float, default=None, help="rad/s, every joint (default: the arm spec's)")
    ap.add_argument("--scan-omega0", action="store_true")
    ap.add_argument("--gate", choices=("B6", "X11"), default="B6")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    started_at = record.utc_now()
    ids, rows = [], []
    for folder in args.records:
        try:
            record_id, got = read_states(folder)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        ids.append(record_id)
        rows += got
    proposal = fit(rows, args.k, args.floor, args.omega0, args.scan_omega0)
    block = arm_spec_block(proposal, ids)
    print(block)
    for failure in proposal["failures"]:
        print(f"  - {failure}")
    folder = hat_link.write_record(
        args.gate, __file__, started_at=started_at, rig=record.rig(args, board="hat_a"), firmware=None,
        parameters={"records": ids, "k": args.k, "floor": args.floor, "omega0": args.omega0,
                    "scan_omega0": args.scan_omega0},
        summary={**proposal, "arm_spec": block}, proposed_bar={"theta_clears_rest_max_by": MAX_MARGIN},
        verdict="pass" if not proposal["failures"] else "fail", notes=args.notes, records_dir=args.records_dir,
        phase="phase3")
    print(f"record: {folder}")
    return 0 if not proposal["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
