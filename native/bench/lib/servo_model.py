# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The research's servo (``docs/specs/2026-12-02-smooth-motion/sim/servo.py``) for the bench: run on the goals a board wrote,
and fitted to what an arm did (spec B, B17: X2; the bounds of X4, X5 and X6).

Ticks and seconds, a step a millisecond, many servos at once. Two stages: a planner (``vc``: the reference runs to the goal with
``acceleration`` ticks/s², able to stop there; ``none``: it is the goal, under the speed cap) and a position loop
``th'' = wn² (r − th + bias) + 2 zeta wn (kappa r' − th')`` whose motor has at most ``am`` and ``vm``, with a dead zone ``db``. The
loop is written as ``feetech_sim.INNER_LOOPS`` writes it, ``LOOP_KEYS``, so what ``fit`` returns goes into the simulator as it is.

``fit`` is a Levenberg-Marquardt of its own (numpy alone: the bench computer has no scipy). Gravity is a pull that changes with the
pose: each motion carries the design's sag along its way, and the fit finds how much of it this arm has. A motor limit the
motion never reached does not change the prediction, and is named as not identified instead of being given a number.
"""

from __future__ import annotations

import math
import os

# The fit solves thousands of systems of a dozen unknowns: handed out over a computer's cores each takes ten times as long. Read
# by numpy when it is loaded, which is here first.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402

TICK_RAD = 2.0 * math.pi / 4096.0
STEP_S = 1e-3
CYCLE_STEPS = 10                 # the board writes a goal every 10 ms
WRITE_STEPS = 1                  # and it reaches the servo about a millisecond after the positions were read
LOOP_KEYS = ("wn", "zeta", "kappa", "vm_rad_s", "am_rad_s2", "db")
# What the research ran as the V1 (feetech_sim.INNER_LOOPS["nominal"]) and its heavy joint, and the real servos it had data of:
# held equal to the simulator's by test_native_bench_loop.py.
NOMINAL = {"wn": 55.3, "zeta": 1.16, "kappa": 0.23, "vm_rad_s": 4.7, "am_rad_s2": 60.0, "db": 1.0}
SO100 = {"wn": 39.1, "zeta": 1.64, "kappa": 0.23, "vm_rad_s": 4.7, "am_rad_s2": 60.0, "db": 1.0}    # its fit of a real SO-100
SO100_HEAVY = {"wn": 39.1 * 0.7, "zeta": 1.64 / 0.7, "kappa": 0.23, "vm_rad_s": 4.7, "am_rad_s2": 15.0, "db": 1.0}
HEAVY = {"wn": 55.3 * 0.7, "zeta": 1.16 / 0.7, "kappa": 0.23, "vm_rad_s": 4.7, "am_rad_s2": 15.0, "db": 1.0}
GOAL_SPEED = 2840.0


def _column(loops, key):
    return np.array([loop[key] for loop in loops], float)


def _within(x, most):
    """``np.clip(x, -most, most)`` without its overhead, which was a third of a fit."""
    return np.minimum(np.maximum(x, -most), most)


def run(goals, begin, loops, acceleration, planner="vc", bias=0.0, goal_speed=GOAL_SPEED, fine=False):
    """The positions of ``len(loops)`` servos at every cycle, given ``goals`` (cycles × servos, the goal written in that cycle),
    resting at ``begin``: cycles × servos, read at the cycle's begin as the board reads them (``fine``: every millisecond).
    ``acceleration``: ticks/s², one or one a servo (inf: no planner). ``bias``: ticks that something outside pulls it by, one, one a
    servo, or cycles × servos."""
    goals = np.asarray(goals, float)
    cycles, n = goals.shape
    wn, zeta, kappa, db = (_column(loops, k) for k in ("wn", "zeta", "kappa", "db"))
    vm, am = _column(loops, "vm_rad_s") / TICK_RAD, _column(loops, "am_rad_s2") / TICK_RAD
    a = np.broadcast_to(np.asarray(acceleration, float), (n,))
    plans = (planner == "vc") & np.isfinite(a)
    a = np.where(plans, a, 1.0)
    th = np.array(np.broadcast_to(np.asarray(begin, float), (n,)))
    w, r, vr = np.zeros(n), th.copy(), np.zeros(n)
    stiff, damp = wn * wn, 2.0 * zeta * wn
    bias = np.broadcast_to(np.asarray(bias, float), (cycles, n))
    out = np.empty((cycles * CYCLE_STEPS if fine else cycles, n))
    g = th.copy()
    for k in range(cycles):
        if not fine:
            out[k] = th
        for step in range(CYCLE_STEPS):
            if fine:
                out[k * CYCLE_STEPS + step] = th
            if step == WRITE_STEPS:
                g = goals[k]
            d = g - r
            direct = _within(d, goal_speed * STEP_S)
            want = np.sign(d) * np.minimum(goal_speed, np.sqrt(2.0 * a * np.abs(d)))
            planned = vr + _within(want - vr, a * STEP_S)
            after = r + planned * STEP_S
            arrived = (np.sign(g - after) != np.sign(d)) & (np.abs(planned) <= 2 * a * STEP_S)
            before = r
            r = np.where(plans, np.where(arrived, g, after), r + direct)
            vr = np.where(plans, np.where(arrived, 0.0, planned), direct / STEP_S)
            e = r - th
            e = np.where(np.abs(e) <= db, 0.0, e - np.sign(e) * db)
            acc = _within(stiff * (e + bias[k]) + damp * (kappa * (r - before) / STEP_S - w), am)
            w = _within(w + acc * STEP_S, vm)
            th = th + w * STEP_S
    return out


def trails_s(loop, planner):
    """What the loop trails a ramp by, in seconds. A servo that plans its goals gives the loop a smooth one: 2ζ(1 − κ)/ωn. One that does not
    gives it a step every cycle, and where the motor is at its limit in the step the κ of the formula is never there: such a loop is run."""
    if planner != "none":
        return 2.0 * loop["zeta"] * (1.0 - loop["kappa"]) / loop["wn"]
    speed, cycles = 1.0 / TICK_RAD, 150
    goals = speed * CYCLE_STEPS * STEP_S * np.arange(1, cycles + 1)
    path = run(goals[:, None], 0.0, [loop], 25400.0, planner)[:, 0]
    return float(np.median((goals - path)[-20:])) / speed - (CYCLE_STEPS / 2 + WRITE_STEPS) * STEP_S       # a stair lies half a step beside its ramp


# ── the fit ─────────────────────────────────────────────────────────────────
# What is searched: the loop, and how much of the design's sag the arm has; beside them one offset a motion.
START = {"wn": 45.0, "zeta": 1.2, "kappa": 0.3, "vm_rad_s": 5.0, "am_rad_s2": 60.0, "sag_share": 0.5}
LOWER = {"wn": 8.0, "zeta": 0.2, "kappa": 0.0, "vm_rad_s": 0.8, "am_rad_s2": 5.0, "sag_share": -1.0}
UPPER = {"wn": 250.0, "zeta": 4.0, "kappa": 1.0, "vm_rad_s": 9.0, "am_rad_s2": 400.0, "sag_share": 5.0}
SEARCHED = tuple(START)
STARTS = ({}, {"sag_share": 0.0}, {"am_rad_s2": 30.0, "sag_share": 1.0}, {"am_rad_s2": 15.0, "sag_share": 1.0, "wn": 25.0})
OFFSET_MOST = 80.0
ONE_STEP_TICKS = 1.0             # the encoder's step, with its flicker 0.4 to 0.7 rms
ROUNDS = 25
STRIDE = 0.25                    # of its start: the most a value of the loop moves in one round
DB = 1.0                         # the factory's dead zone; X10 measures it, a fit of motions cannot tell it from friction


class Part:
    """One recorded motion of one joint: its goals and positions, cycle by cycle (ticks), at one ``Acceleration``; ``sag``: how far
    below its goal the design's arm would hang there (``hat_bars.sag_signed``), a cycle each (None: gravity does not pull it)."""

    def __init__(self, goals, positions, acceleration, planner, sag=None):
        self.goals, self.positions = np.asarray(goals, float), np.asarray(positions, float)
        self.acceleration, self.planner = acceleration, planner
        self.sag = np.zeros(len(self.goals)) if sag is None else np.asarray(sag, float)

    def offset(self, share):
        """Where it rests beside its goal, less what gravity explains."""
        return float(np.median(self.positions[-10:] - self.goals[-10:] + share * self.sag[-10:]))


def _loop(vector):
    return {**dict(zip(SEARCHED[:-1], (float(x) for x in vector))), "db": DB}


def _held(series, longest):
    return np.concatenate([series, np.full(longest - len(series), series[-1])])


def predict(parts, vectors, offsets):
    """Per part the predictions of ``vectors`` (the searched values each) with the parts' ``offsets`` (one list a vector): cycles ×
    vectors. All of them are one run of many servos, the shorter parts held at their last goal."""
    many, longest = len(vectors), max(len(p.goals) for p in parts)
    loops = [_loop(v) for v in vectors] * len(parts)
    goals = np.repeat(np.array([_held(p.goals, longest) for p in parts]).T, many, axis=1)
    begin = np.repeat([p.positions[0] for p in parts], many)
    acceleration = np.repeat([p.acceleration for p in parts], many)
    bias = np.concatenate([np.outer(-_held(p.sag, longest), [v[-1] for v in vectors]) + np.array([o[k] for o in offsets])
                           for k, p in enumerate(parts)], axis=1)
    path = run(goals, begin, loops, acceleration, parts[0].planner, bias)
    return [path[:len(p.goals), k * many:(k + 1) * many] for k, p in enumerate(parts)]


def _residuals(parts, vectors, offsets):
    return [p - part.positions[:, None] for p, part in zip(predict(parts, vectors, offsets), parts)]


def _slopes(parts, x, offsets, right):
    """The Jacobian: one run for all of it, since a motion's offset moves only that motion."""
    n = len(SEARCHED)
    steps = np.array([0.02 * START[k] for k in SEARCHED])
    side = np.where(x + steps > np.array([UPPER[k] for k in SEARCHED]), -steps, steps)
    vectors = [x + np.eye(n)[i] * side[i] for i in range(n)] + [x]
    moved = _residuals(parts, vectors, [offsets] * n + [[o + 0.5 for o in offsets]])
    jacobian = np.zeros((sum(len(p.goals) for p in parts), n + len(parts)))
    row = 0
    for k, part in enumerate(moved):
        end = row + len(part)
        jacobian[row:end, :n] = (part[:, :n] - right[row:end, None]) / side
        jacobian[row:end, n + k] = (part[:, n] - right[row:end]) / 0.5
        row = end
    return jacobian


def _step(normal, gradient, damping, most):
    """The damped step, no value moved by more than ``most``. A motor that only just reaches its limit answers a higher limit with
    nothing: its slope is next to none, and an unbounded step would throw that value, and the others with it, across the range."""
    step, held = np.zeros(len(gradient)), np.zeros(len(gradient), bool)
    damped = normal + damping * np.diag(np.maximum(np.diag(normal), 1e-9))
    while not held.all():
        free = ~held
        step[free] = np.linalg.solve(damped[np.ix_(free, free)], -gradient[free] - damped[np.ix_(free, held)] @ step[held])
        far = free & (np.abs(step) > most)
        if not far.any():
            break
        step[far] = np.sign(step[far]) * most[far]
        held |= far
    return step


def fit(parts):
    """The loop that explains ``parts`` best, from several starts: a motor that is at its limit in one motion and not in the next
    gives the misfit more than one valley. One that misses by no more than the encoder's own step is the right one: no other is looked for."""
    found = []
    for begin in STARTS:
        found.append(_fit_from(parts, begin))
        if found[-1]["rms_ticks"] <= ONE_STEP_TICKS:
            break
    return min(found, key=lambda one: one["rms_ticks"])


def _fit_from(parts, begin):
    """The loop that explains ``parts`` best: ``{"loop": in the simulator's form, "sag_share", "offsets": ticks a part, "rms_ticks",
    "identified": {name: does the data carry it}, "se": {name: standard error}}``."""
    n = len(SEARCHED)
    lower = np.array([LOWER[k] for k in SEARCHED] + [-OFFSET_MOST] * len(parts))
    upper = np.array([UPPER[k] for k in SEARCHED] + [OFFSET_MOST] * len(parts))
    first = dict(START, **begin)
    if not any(p.sag.any() for p in parts):
        lower[n - 1] = upper[n - 1] = first["sag_share"] = 0.0
    x = np.clip(np.array([first[k] for k in SEARCHED] + [p.offset(first["sag_share"]) for p in parts]), lower, upper)
    most = np.array([STRIDE * START[k] for k in SEARCHED[:-1]] + [np.inf] * (1 + len(parts)))
    damping = 1e-2

    def misses(at):
        return np.concatenate([r[:, 0] for r in _residuals(parts, [at[:n]], [list(at[n:])])])

    right = misses(x)
    cost = float(right @ right)
    for _ in range(ROUNDS):
        jacobian = _slopes(parts, x[:n], list(x[n:]), right)
        normal, gradient = jacobian.T @ jacobian, jacobian.T @ right
        better = False
        while damping < 1e8:
            trial = np.clip(x + _step(normal, gradient, damping, most), lower, upper)
            left = misses(trial)
            if float(left @ left) < cost:
                better = True
                break
            damping *= 5.0
        if not better:
            break
        gain, x, right, cost = cost - float(left @ left), trial, left, float(left @ left)
        damping = max(damping / 5.0, 1e-7)
        if gain < 1e-4 * cost and damping < 1.0:
            break
    jacobian = _slopes(parts, x[:n], list(x[n:]), right)
    sigma2 = max(cost / max(1, len(right) - len(x)), 1.0 / 12.0)          # no better than the encoder's own rounding
    covariance = np.linalg.pinv(jacobian.T @ jacobian + 1e-12 * np.eye(len(x))) * sigma2
    se = {k: math.sqrt(max(0.0, float(covariance[i, i]))) for i, k in enumerate(SEARCHED)}
    # „identified": a tenth of it moves the prediction somewhere by a tick at least, and it is known to a third
    known = {k: bool(float(np.abs(jacobian[:, i]).max()) * 0.1 * max(abs(x[i]), 0.1 * START[k]) >= 1.0 and se[k] <= abs(x[i]) / 3)
             for i, k in enumerate(SEARCHED[:-1])}
    return {"loop": {k: round(v, 4) for k, v in _loop(x[:n]).items()}, "sag_share": round(float(x[n - 1]), 2),
            "offsets": [round(float(b), 1) for b in x[n:]], "rms_ticks": round(math.sqrt(cost / len(right)), 2),
            "identified": known, "se": {k: round(v, 4) for k, v in se.items()}}


def validate(parts, found):
    """The rms (ticks) of a fit on motions it has not seen; each motion's own rest offset is taken from its last cycles."""
    vector = np.array([found["loop"][k] for k in SEARCHED[:-1]] + [found["sag_share"]])
    left = np.concatenate([r[:, 0] for r in _residuals(parts, [vector], [[p.offset(found["sag_share"]) for p in parts]])])
    return math.sqrt(float(left @ left) / len(left))


# ── what a joint of the research's servo does (the bounds of X4, X5, X6) ────
def travel_after(goals, begin, stop_cycle, acceleration, planner, loop, pull=0.0):
    """How far a servo still goes from where it was when cycle ``stop_cycle`` was written, to its rest (ticks), and how far it
    swings back from its farthest point; ``goals`` a list, held for a while after the stop; ``pull``: gravity's, in ticks, a cycle each."""
    bias = np.broadcast_to(np.asarray(pull, float), (len(goals),))[:, None]
    path = run(np.asarray(goals, float)[:, None], begin, [loop], acceleration, planner, bias, fine=True)[:, 0]
    at = path[stop_cycle * CYCLE_STEPS]
    after = path[stop_cycle * CYCLE_STEPS:]
    side = 1.0 if after[-1] >= at else -1.0
    return abs(after[-1] - at), max(0.0, float(((after - after[-1]) * side).max()))
