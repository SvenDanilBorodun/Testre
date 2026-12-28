# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6's evaluation: the collision stop's model of this arm, from its load maps (spec B, B16; appendix protocol §7.4; appendix proofs B6, X11). For the
desk: nothing moves, no port is opened.

    python native/bench/b6_fit.py --arm-serial V1-0001

It takes this arm's own records: the maps, the soaks (but one in which something touched the arm), and the contacts that tripped. Per joint 1–5, over the cycles in which it had torque, in the
servo's own direction (``load = a·τ + b·sign(ω)·[|vel| > ω0] + c·ω + d``, τ the gravity torque of the stop's model, ω the speed). A cycle with a missed reply or
a status bit is left out: an overload limits the servo's output, so its load is no longer the model's.

- **The fit, at rest first.** a and d by least squares over the cycles at rest (|vel| ≤ ω0: no friction term; a only where τ varies: joints 1 and 5 carry
  no torque in the model and keep the arm spec's a, which multiplies 0), the cycles the stop judges; then b and c over the moving cycles on what a and d
  leave, so the motion the stop never judges cannot pull a and d. ω0 is the arm spec's, or with ``--scan-omega0`` the value of ``OMEGA0_GRID_RAD_S`` with the
  smallest squared residual.
- **A holdout.** Every ``HOLDOUT_EVERY``-th block of ``HOLDOUT_BLOCK`` cycles stays out of the fit and is judged on its own.
- **θ = the room of an empty arm, max(K·σ_rest, FLOOR)** (6, and 100: 10 % of full scale, the threshold of Haddadin et al., IROS 2008;
  D-20261214-b16-fit-rule), **and on top of it what the heaviest object a school lifts asks of the joint** (``arm_spec.COLLISION_PAYLOAD_G``,
  ``lib/payload.py``; D-20261225-b16-payload): the model does not know what the claw carries, and weight and noise act on the servo at the same time. The
  room is checked against what trips: 15 candidates in a row, so the largest 15-cycle sliding minimum of |r| over the collision-free cycles at rest, on the
  fitted and on the held-out cycles; a room that does not clear it by ``MAX_MARGIN`` (Mamedov & Mikhel 2020: bounds 5–10 % beyond the maximum of
  collision-free validation data) is a failure. The two signs are reported apart, and the residuals at rest by the direction the joint last moved in before it rested (stiction).
- **The force.** Over the whole reach a push of 15 N at the claw has to trip the proposed model; more is a failure that says whether the weight or the
  noise costs it.
- **The hang.** Readings that lie so far beside goal − reading = k·load that the hold after a trip would move the claw by more than ``HANG_MISS_CM`` are a
  failure: the hold rests on that line. So is a joint that hangs farther than an image may be built with (``render.py::hangs_too_far``).
- **What other stops would have done** (``lib/other_stops.py``): printed for the owner and the build session, no bar and nothing armed.
- **The replay.** The board's own detector (the reference) with the proposed model over every record in which nothing touched the arm must never trip,
  a half hour with a false trip among them, and over every contact that tripped on the board it must trip.

**The numbers are taken over only when the weights are right** (D-20261224-b16-unfitted-arms-on-config): the model takes its masses from the driver's geometry,
and until the owner's scale (C0) has corrected them those are the URDF's, twice the arm. ``a`` would swallow the difference in one pose and not in another. Until
then this program shows what it found, prints no arm_spec.py block and says why. Nothing here changes arm_spec.py: the owner's sign-off does.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b6_collision  # noqa: E402
from lib import announce, bench_arm, bench_bus, gravity, hat_arm, other_stops, payload, record, records  # noqa: E402

import render  # noqa: E402 - the renderer of the firmware's constants: what it refuses is no pass here
from edubotics_boardproto import arm_spec_gen as spec, convert  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402

GATES = ("B6", "X11")
K = 6.0
FLOOR = 100.0
MAX_MARGIN = 1.10
HANG_MISS_CM = 1.0
MIN_CYCLES = 1000
HOLDOUT_BLOCK = 500                # cycles (5 s): a pose's glide and hold, about
HOLDOUT_EVERY = 5                  # every 5th block is held out: 20 %
OMEGA0_GRID_RAD_S = tuple(round(0.01 * i, 2) for i in range(11))
BANDS_RAD_S = (0.3, 1.0, 5.0)      # a joint's speed, for the question what a stop that judges moving joints would need: up to each of them
# What the moving links may weigh in the model, kg: the weight calculation says 0.71 to 0.86; the URDF's masses are 1.52.
MOVING_KG = (0.6, 1.0)


# ── the records ─────────────────────────────────────────────────────────────
def rows_of(doc, prefix):
    """The rows of a record's raw tables whose name begins with ``prefix``: b6_collision.py's columns, each a dict of ints, in order."""
    out = []
    for name in sorted(os.listdir(os.path.join(doc["folder"], "raw"))):
        if name.startswith(prefix):
            with gzip.open(os.path.join(doc["folder"], "raw", name), "rt", encoding="utf-8") as fh:
                reader = csv.reader(fh)
                header = next(reader)
                out += [dict(zip(header, map(int, line))) for line in reader]
    return out


def of_run(docs, arm_serial, run):
    """This arm's records of a run, of both gates, the oldest first."""
    return sorted((d for gate in GATES for d in records.of(docs, gate, arm_serial, run=run)), key=lambda d: d["started_at"])


def half_hour_rows(doc):
    """A soak keeps every other sample: each stands for the one after it too, so that 15 in a row are 150 ms here as on the board. Around a trip it kept them all."""
    whole = rows_of(doc, "soak_trips")
    return sorted([row for row in rows_of(doc, "soak_states") if not row["pose"] for _ in range(doc["summary"]["kept_every"])] + whole, key=lambda row: row["t_us"])


def was_touched(doc):
    """A half hour in which something touched the arm says nothing: no evaluation takes it in, and it proves nothing."""
    return bool(doc["summary"].get("touched_trips"))


def collected(docs, arm_serial):
    """({record id: rows} of what nothing touched, {record id: ([the presses that tripped], rows)}, the blocks of the maps that are missing)."""
    maps = of_run(docs, arm_serial, "maps")
    free = {d["record_id"]: rows_of(d, "states-") for d in maps}
    # one with a false trip counts like the others: its cycles are the very ones θ has to clear
    free.update({d["record_id"]: half_hour_rows(d) for d in of_run(docs, arm_serial, "soak") if not was_touched(d)})
    pressed = {d["record_id"]: ([case for case, numbers in d["summary"]["cases"].items() if numbers.get("touched")], rows_of(d, "states-contact"))
               for d in of_run(docs, arm_serial, "contact")}
    done = {case for d in maps for case, numbers in d["summary"]["cases"].items() if not numbers["failures"] and case not in d["summary"]["not_run"]}
    return free, pressed, [case for case in b6_collision.CASES if case not in done]


def other_arms(docs, arm_serial):
    """The other arms that have load maps, the first measured first."""
    return list(dict.fromkeys(d["rig"]["arm_serial"] for d in sorted(docs, key=lambda d: d["started_at"])
                              if d["gate"] == "B6" and d["parameters"].get("run") == "maps" and d["rig"]["arm_serial"] != arm_serial))


def ships(docs, arm_serial):
    """The arm whose numbers ship: the one that is pressed; before the first press the one that was measured first."""
    arms = other_arms(docs, None)
    return next((one for one in arms if of_run(docs, one, "contact")), arms[0] if arms else arm_serial)


def not_taken_over(docs, arm_serial):
    """Why the numbers of this fit are no model of the arm yet, or None."""
    if not records.of(docs, "C0", arm_serial):
        return "this arm has not been on the scale (sitting 1, step „weigh“): the masses of the stop's model come from there"
    kg = sum(mass for _frame, mass, _com in spec.GRAVITY_LINK_MASSES)
    if not MOVING_KG[0] <= kg <= MOVING_KG[1]:
        return (f"the stop's model takes {kg:.2f} kg for the links that move, the weight calculation says {sum(m[1] for m in gravity.CAD_MASSES):.2f} to "
                f"{sum(m[1] for m in gravity.CAD_MASSES_HIGH):.2f}: first the build session corrects the masses by the scale")
    return None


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


# ── how far a servo gives way ───────────────────────────────────────────────
def hangs(runs, joint):
    """{"hang" (ticks a load unit), "dead_ticks", "hang_miss_ticks" (95 of 100 readings lie nearer to hang · load), "hang_cycles"} of ``joint`` (1–5) over the
    cycles at rest: what the hold after a trip adds to the reading (``bp_collision_hold``). A servo also rests a few ticks short of its goal whatever it carries,
    its dead zone and its friction: goal − reading = hang · load + dead · sign(load). Counted as hang those ticks would lift the claw where the load is high; left
    out it sinks by them. Joints 1 and 5 carry nothing."""
    if joint not in (2, 3, 4):
        return {"hang": 0.0, "dead_ticks": None, "hang_miss_ticks": None, "hang_cycles": 0}
    pairs = [(row[f"load{joint}"], row[f"goal{joint}"] - row[f"pos{joint}"]) for rows in runs for row in rows
             if usable(row) and row["torque_mask"] >> (joint - 1) & 1 and row["phase"] == b6_collision.PHASES["hold"] and not row[f"vel{joint}"]]
    pairs = [(load, off) for load, off in pairs if load]
    n, size, carried = len(pairs), sum(abs(load) for load, _off in pairs), sum(load * load for load, _off in pairs)
    apart = n * carried - size * size                                    # 0: it always carried the same, and nothing tells the two apart
    if not apart:
        return {"hang": None, "dead_ticks": None, "hang_miss_ticks": None, "hang_cycles": n}
    along, ahead = sum(load * off for load, off in pairs), sum(math.copysign(off, load * off) for load, off in pairs)
    hang, dead = (n * along - size * ahead) / apart, (carried * ahead - size * along) / apart
    if hang * dead < 0.0:                                                # no dead zone pushes: then all of it is hang
        hang, dead = along / carried, 0.0
    misses = sorted(abs(off - hang * load) for load, off in pairs)
    return {"hang": round(hang, 4), "dead_ticks": round(dead, 1), "hang_miss_ticks": round(misses[int(0.95 * (len(misses) - 1))], 1), "hang_cycles": len(pairs)}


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


def moving_needs(m, j, entries):
    """{speed: the θ that joint ``j`` would need were it judged while it moves, too: the largest |r| that ``DEBOUNCE`` cycles in a row reach with nothing
    touched, up to that speed (rad/s), with ``MAX_MARGIN`` on it}. The stop of today looks away there (KNOWN-ISSUES, B16); this is what the maps say about
    changing that."""
    out = {}
    for low, high in zip((0.0, *BANDS_RAD_S), BANDS_RAD_S):
        runs = [[]]
        for t, v, l, _i, fresh in entries:
            speed = abs(v) * spec.RAD_PER_TICK
            if fresh or abs(v) <= model.GATE_STEPS or not low < speed <= high:
                runs.append([])
                if abs(v) <= model.GATE_STEPS or not low < speed <= high:
                    continue
            runs[-1].append((l - model.predicted_load(m, j, t, v), "?"))
        worst = sliding([run for run in runs if run])["window_min_abs"]
        out[f"{high:g}"] = None if worst is None else round(MAX_MARGIN * worst, 1)
    return out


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


def hang_miss_cm(joint, miss_ticks):
    """How far the claw at HOME goes up or down when the hold sets ``joint`` (2 to 4) so many ticks beside where it belongs."""
    begin = announce.fingertip(bench_arm.HOME_ARM_RAD)[2]
    q = list(bench_arm.HOME_ARM_RAD)
    q[joint - 1] += miss_ticks * spec.RAD_PER_TICK
    return 100 * abs(announce.fingertip(q)[2] - begin)


def force_failures(joints, grams):
    """What a contact would have to press before the proposed stop trips, held against the bar over the whole reach."""
    theta, a = ([joints[str(j)][key] for j in range(1, model.N + 1)] for key in ("theta", "a"))
    _at_home, most = payload.force_n(theta, a)
    if most <= b6_collision.BAR_FORCE_N:
        return []
    room = [t - w for t, w in zip(theta, payload.load(grams, a))]
    says = f"a contact would press with up to {most:.1f} N before the stop trips, {b6_collision.BAR_FORCE_N:g} is the most: "
    fits = next((g for g in range(grams - 50, -1, -50) if payload.force_n([r + w for r, w in zip(room, payload.load(g, a))], a)[1] <= b6_collision.BAR_FORCE_N), None)
    if fits is None:
        j = max((2, 3, 4), key=lambda j: room[j - 1])
        return [says + f"even an arm that lifts nothing would. The readings at rest scatter too much (joint {j} needs a room of {room[j - 1]:.0f}, {FLOOR:g} is usual): was the arm "
                       "touched, or its table? The load maps once more, with nobody near"]
    return [says + f"a smaller weight than {grams} g. With {fits} g it is under the bar"]


def fit(runs, k=K, floor=FLOOR, omega0_rad_s=None, scan=False, grams=spec.COLLISION_PAYLOAD_G):
    """The proposal from collision-free runs (each a list of STATE rows): per joint the fitted terms, ω0, θ and
    what the residual does on the fitted and the held-out cycles; and the failures."""
    data, left_out, offset = {j: [] for j in range(model.N)}, 0, 0
    for rows in runs:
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
        room = max(k * at_rest["sigma"], floor)
        theta = room + payload.load(grams, (a,) * 5)[j]
        row = {"a": round(a, 3), "a_fitted": with_tau, "b": round(b, 3), "c": round(c, 3), "d": round(d, 3),
               "omega0_rad_s": w0, "theta": round(theta, 1), "room": round(room, 1), "rest": at_rest,
               "moving": b6_collision.stats(moving), "rest_by_approach": by_approach(fitted),
               "sliding": sliding(fitted),
               **hangs(runs, j + 1), "moving_needs_theta": moving_needs(m, j, data[j]),
               "held_out": {"rest": b6_collision.stats([r for run in held for r, _a in run]),
                            "sliding": sliding(held)}}
        joints[str(j + 1)] = row
        if j in (1, 2, 3) and (row["hang"] is None or not row["hang"] * a < 0.0):
            failures.append(f"joint {j + 1}: its goal does not lie against what it carries (goal − reading = {row['hang']} ticks a load unit, a {a:.0f}): the hold after a "
                            "trip has nothing to go by")
        elif j in (1, 2, 3) and hang_miss_cm(j + 1, row["hang_miss_ticks"]) > HANG_MISS_CM:
            failures.append(f"joint {j + 1} does not hang by what it carries: its readings lie up to {row['hang_miss_ticks']:g} ticks beside it, and the hold after a trip would "
                            f"move the claw by {hang_miss_cm(j + 1, row['hang_miss_ticks']):.1f} cm")
        for name, window in (("fitted", row["sliding"]), ("held-out", row["held_out"]["sliding"])):
            worst = window["window_min_abs"]
            if worst is not None and room < MAX_MARGIN * worst:
                failures.append(f"joint {j + 1}: an empty arm's room of {room:.1f} does not clear the {name} cycles' largest "
                                f"{model.DEBOUNCE}-cycle run at rest (|r| ≥ {worst:.1f} throughout) by "
                                f"{round((MAX_MARGIN - 1) * 100)} %: it would trip with nothing touched")
    failures += force_failures(joints, grams)
    return {"joints": joints, "k": k, "floor": floor, "payload_g": grams, "left_out_cycles": left_out, "failures": failures}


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


def replay(proposal, free, pressed):
    """The proposed model on the board's detector: never a trip in ``free`` ({id: rows}), a trip in every press of ``pressed`` ({id: (the presses that tripped
    on the board, rows)}). Adds the outcome and its failures to ``proposal``."""
    m = proposed_model(proposal["joints"])
    out = {"collision_free": {}, "contact": {}}
    for record_id, rows in free.items():
        trips = replay_trips(m, rows)
        out["collision_free"][record_id] = len(trips)
        if trips:
            proposal["failures"].append(f"{record_id}: the proposed model trips {len(trips)} time(s) with nothing touched (first at cycle {trips[0][0]}, joints "
                                        f"{trips[0][1]:#04x})")
    for record_id, (cases, rows) in pressed.items():
        for case in cases:
            point, k = case.split(":")
            mine = [row for row in rows if (row["pose"], row["speed"]) == (list(b6_collision.POINTS).index(point), int(k) - 1)]
            tripped = bool(replay_trips(m, mine))
            out["contact"][f"{record_id} {case}"] = tripped
            if not tripped:
                proposal["failures"].append(f"{record_id}: the proposed model does not trip on {case}, where the board tripped")
    proposal["replay"] = out
    return proposal


# ── one stop for every arm ──────────────────────────────────────────────────
def hold_cm(numbers, own, q):
    """How far one hold after a trip moves the claw (cm, above zero: up) of an arm whose servos hang as ``own`` says, with ``numbers`` on its board."""
    ticks = convert.waypoint_ticks(q)
    tau = model.gravity_tau(model.joint_angles(ticks))
    adds, falls = ([joints[str(j + 1)]["hang"] * model.predicted_load(proposed_model(joints), j, tau[j], 0) for j in range(model.N)] for joints in (numbers, own))
    then = [angle + (a - b) * spec.RAD_PER_TICK * sign for angle, a, b, sign in zip(q, adds, falls, spec.JOINT_SIGNS)]
    return 100 * (announce.fingertip(then)[2] - announce.fingertip(q)[2])


def moves(numbers, own):
    """``hold_cm`` in words: at HOME, and the most either way over the maps' poses."""
    ways = [hold_cm(numbers, own, q) for q in [hat_arm.HOME, *(q for block in b6_collision.BLOCKS for q in block)]]
    return f"{ways[0]:+.1f} cm at HOME, {min(ways):+.1f} to {max(ways):+.1f} over the reach"


def smaller_hang(joints, others):
    """``joints`` with the smaller hang of all these arms at each joint, by torque: an arm that sinks a little lies down on what is under it, one that climbs pushes."""
    out = {}
    for name, mine in joints.items():
        least = min(abs(one[name]["hang"] * one[name]["a"]) for one in (joints, *others.values()))
        out[name] = dict(mine, hang=round(math.copysign(least / abs(mine["a"]), mine["hang"]), 4), hang_own=mine["hang"]) if mine["hang"] else dict(mine, hang_own=mine["hang"])
    return out


def compared(docs, arm_serial, proposal):
    """({arm: its fit's joints} of the others whose maps are whole, {record id: rows} of these maps, what to say of each that is left out)."""
    others, rows, out = {}, {}, []
    for serial in other_arms(docs, arm_serial):
        maps = {d["record_id"]: rows_of(d, "states-") for d in of_run(docs, serial, "maps")}
        missing = collected(docs, serial)[2]
        try:
            found = None if missing else fit(list(maps.values()), grams=proposal["payload_g"])
        except ValueError as exc:
            found, missing = None, str(exc)
        bad = [] if found is None else [f for f in found["failures"] if "hang" in f or "goal does not lie" in f]
        if found is None or bad:
            out.append(f"{serial} is not compared: " + ("; ".join(bad) or (missing if isinstance(missing, str) else f"{len(missing)} of {len(b6_collision.CASES)} blocks of its maps are missing")))
        else:
            others[serial] = found["joints"]
            rows.update(maps)
    return others, rows, out


ONE_ARM = "one arm alone: before the first school gets the stop, the load maps of a second arm (sitting 8). An arm that hangs less than this one would climb after every stop"


def arm_spec_block(proposal, record_ids):
    """The arm_spec.py lines of a proposal."""
    j = [proposal["joints"][str(i)] for i in range(1, model.N + 1)]

    def row(key):
        return "(" + ", ".join(repr(float(x[key])) for x in j) + ")"

    return "\n".join([f"COLLISION_FIT_RECORD = {json.dumps(','.join(record_ids))}",
                      f"COLLISION_A = {row('a')}", f"COLLISION_B = {row('b')}", f"COLLISION_C = {row('c')}",
                      f"COLLISION_D = {row('d')}", f"COLLISION_THETA = {row('theta')}",
                      f"COLLISION_OMEGA0_RAD_S = {row('omega0_rad_s')}", f"HANG_TICKS_PER_LOAD = {row('hang')}"])


def announcement(_args):
    return announce.Announcement("Nothing moves and no port is opened: this program only reckons, for a few minutes.", None, announce.LIMP)


def run(args, started_at, say=print, script=__file__):
    docs = records.load(args.records_dir)
    free, pressed, missing = collected(docs, args.arm_serial)
    say(f"{sum(map(len, free.values()))} cycles that nothing touched, {sum(len(cases) for cases, _rows in pressed.values())} presses. It reckons …")
    try:
        proposal = fit(list(free.values()), scan=args.scan_omega0)
    except ValueError as exc:
        say(f"STOPPED: {exc}. First the load maps: b6_collision.py maps")
        return "stopped"
    proposal["other_stops"] = of_other_stops(docs, args.arm_serial, proposal, free)
    own, arms = proposal["joints"], [args.arm_serial]
    others, theirs, left_out = compared(docs, args.arm_serial, proposal)
    if others and all(own[j]["hang"] for j in "234"):
        proposal["joints"], arms = smaller_hang(own, others), [args.arm_serial, *others]
        free.update(theirs)                      # the stop that ships must not trip on them either
    replay(proposal, free, pressed)
    proposal["failures"] += [wrong for j in (2, 3, 4) if (wrong := render.hangs_too_far(j, *(proposal["joints"][str(j)][key] or 0.0 for key in ("hang", "a"))))]
    proposal["arms"] = arms
    why = not_taken_over(docs, args.arm_serial) or (f"the maps are not whole, {len(missing)} of {len(b6_collision.CASES)} blocks are missing" if missing else None)
    first = ships(docs, args.arm_serial)
    block = None if why or proposal["failures"] or first != args.arm_serial else arm_spec_block(proposal, list(free))
    verdict = "fail" if proposal["failures"] else "no_bar" if why else "pass"
    folder = record.write_record(
        "B6", script, started_at=started_at, rig=record.rig(args), firmware=None,
        parameters={"run": "fit", "records": list(free), "contact_records": list(pressed), "scan_omega0": args.scan_omega0,
                    "other_maps": [d["record_id"] for serial in other_arms(docs, args.arm_serial) for d in of_run(docs, serial, "maps")],
                    "model_kg": round(sum(m[1] for m in spec.GRAVITY_LINK_MASSES), 4)},
        summary={**proposal, "arm_spec": block, "not_taken_over": why}, proposed_bar={"theta_clears_rest_runs_by": MAX_MARGIN}, verdict=verdict, notes=args.notes,
        records_dir=args.records_dir)
    for name, j in proposal["joints"].items():
        say(f"  joint {name}: a {j['a']:g}, d {j['d']:g}, σ at rest {j['rest']['sigma']:g}, θ {j['theta']:g} ({j['room']:g} for an empty arm, the rest for {proposal['payload_g']} g)"
            + (f"; {own[name]['hang']:g} ticks off its goal a load unit, 95 of 100 readings within {j['hang_miss_ticks']:g} ticks" if j["hang"] else ""))
    say("  Were it to judge joints that move, too (it does not), θ would have to be, up to " + ", ".join(f"{speed} rad/s" for speed in proposal["joints"]["1"]["moving_needs_theta"])
        + ": " + "; ".join(f"joint {name} {' / '.join('?' if v is None else f'{v:g}' for v in j['moving_needs_theta'].values())}" for name, j in proposal["joints"].items()))
    say("  What the weight costs, with this arm's own numbers. You sign one of them:")
    for line in weights(proposal["joints"], proposal["payload_g"]):
        say("    " + line)
    for line in other_stops.lines(proposal["other_stops"]):
        say("  " + line)
    for line in sunk(docs, args.arm_serial):
        say("  " + line)
    for line in left_out or ([] if others else [ONE_ARM]):
        say("  " + line)
    if len(arms) > 1:
        say("  How far the claw goes in each of the two holds after a trip (+ is up):")
        for whose, numbers in ((args.arm_serial, own), *others.items()):
            for on, its in ((args.arm_serial, own), *others.items()):
                if on != whose:
                    say(f"    {whose}'s numbers on {on}: {moves(numbers, its)}")
        for on, its in ((args.arm_serial, own), *others.items()):
            say(f"    what ships, the smaller hang at each joint, on {on}: {moves(proposal['joints'], its)}")
    say(f"B6 fit: verdict by script {verdict}" + "".join(f"\n  - {f}" for f in proposal["failures"]) + (f"\nTHESE NUMBERS ARE NOT TAKEN OVER: {why}" if why else "")
        + (f"\n{block}\nTell the build session: it moves this block into arm_spec.py and builds the images anew" if block else "")
        + (f"\nWhat ships is reckoned on {first}, the arm that is pressed: python native/bench/sitting.py 7 with that arm asks for „evaluate“ once more, and its block goes to the build "
           "session" if first != args.arm_serial else "") + f"\nrecord: {folder}")
    return verdict


def through(m, rows):
    return other_stops.seen(m, rows, b6_collision.torqued_through([row["torque_mask"] for row in rows]))


def of_other_stops(docs, arm_serial, proposal, untouched):
    """``other_stops.compare`` over this arm's records: what nothing touched, the lifts, the presses and the claw that came down on the gauge."""
    m = proposed_model(proposal["joints"])
    own = [proposal["joints"][str(j)] for j in range(1, model.N + 1)]
    room, noise = [one["room"] for one in own], [one["rest"]["sigma"] for one in own]

    def cases_of(run):
        for doc in of_run(docs, arm_serial, run):
            apart = {}
            for row in rows_of(doc, f"states-{run}"):
                apart.setdefault((row["pose"], row["speed"]), []).append(row)
            for (pose, k), rows in sorted(apart.items()):
                yield f"{doc['record_id']} {pose}:{k}", through(m, rows)

    def tripped(run):
        ends = ((name, cycles, next((k for k, (row, _r, _on) in enumerate(cycles) if row["latch"] & hat_arm.LATCH["collision"]), None)) for name, cycles in cases_of(run))
        return {name: (cycles, at) for name, cycles, at in ends if at}
    return other_stops.compare(m, room, noise, proposal["payload_g"], MAX_MARGIN, {k: through(m, rows) for k, rows in untouched.items()},
                               [cycles for _name, cycles in cases_of("lift")], {"the presses": tripped("contact"), "the claw coming down": tripped("touch")})


WEIGHTS_G = (100, 200, 300)


def weights(joints, now):
    """A line for each weight the owner may choose; ``now``: the one the numbers above are for."""
    a, room = ([joints[str(j)][key] for j in range(1, model.N + 1)] for key in ("a", "room"))
    return [payload.line(g, [r + w for r, w in zip(room, payload.load(g, a))], a) + (" - these numbers" if g == now else "") for g in sorted({*WEIGHTS_G, now})]


def sunk(docs, arm_serial):
    """What the presses say of the hold after a trip, a line a record."""
    out = []
    for doc in of_run(docs, arm_serial, "contact"):
        ways = [n["sank_cm"] for n in doc["summary"]["cases"].values() if n.get("sank_cm") is not None]
        if ways:
            out.append(f"{doc['record_id']}: after a trip the claw went down by {min(ways):g} to {max(ways):g} cm")
    return out


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    record.add_rig_arguments(ap)
    ap.add_argument("--scan-omega0", action="store_true", help="look for the speed at which the friction begins, instead of the arm spec's")
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    return {"pass": 0, "no_bar": 0, "fail": 1, "stopped": 2}[run(args, record.utc_now())]


if __name__ == "__main__":
    sys.exit(main())
