# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What another collision stop would have done with the same records (spec B, B16). Reckoned and printed; nothing of it is armed.

The board's stop does not know what the claw holds, so it allows every joint the weight of ``COLLISION_PAYLOAD_G`` both ways, and a push has to be that much
harder. Three others, judged like it: a joint at rest, 15 cycles in a row, the same treatment of a missed reply.

- ``EMPTY``: the allowance of an empty claw, both ways. Tight, and wrong as soon as something is lifted.
- ``DOWN``: the weight is allowed where a weight can pull, and nowhere else. What the claw holds pulls it down, a hand under it pushes it up: on that side the
  empty claw's allowance holds whatever is carried. How much a joint may be asked for is reckoned at each pose, not over the whole reach.
- ``AS_ONE``: the joints together, as one force at the claw: a least-squares fit in which a joint that is noisy at rest counts less (Zhu et al., CoPRE,
  arXiv 2609.27381, eq. 5), the weight allowed downwards. Its bar comes as every θ does here: ``b6_fit.MAX_MARGIN`` above the largest run of 15 cycles with
  nothing touched. It supposes a contact at the claw and needs every joint at rest.
"""

from __future__ import annotations

import functools
import math

from . import announce, driver_ast, gravity

from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto.reference import collision as model

TODAY, EMPTY, DOWN, AS_ONE = "today's stop", "an empty claw's allowance", "the weight only downwards", "all joints as one force, the weight only downwards"
DAMPING = 1e-3                   # the paper's, relative to the fit's own size: near a stretched arm one direction is not to be seen
LEAST_NOISE = 1.0                # load units: a joint whose load never changed is not infinitely sure
STEP_RAD = 1e-4


def seen(m, rows, torqued):
    """[(row, the residual of joints 1 to 5 or None where the board judges none, the torqued joints)], by the reference of the board's detector."""
    det, out = model.Detector(m), []
    for row, on in zip(rows, torqued):
        step = det.step(*([row[f"{key}{j}"] for j in range(1, 7)] for key in ("pos", "vel", "load", "status")), on, row["missed"])
        out.append((row, [step.residual[j] if step.judged >> j & 1 else None for j in range(model.N)], on))
    return out


def trips(cycles, rule, channels=model.N):
    """The cycles at which ``rule(row, residuals)`` trips: a list of True, False or None (not judged) for each channel. Counted as the board counts: 15 in a row,
    a cycle that is not judged holds the count, more than ``STALE`` of them restart it, a servo's own overload trips at once; and a trip begins anew."""
    count, idle, out = [0] * channels, [0] * channels, []
    for k, (row, residuals, on) in enumerate(cycles):
        tripped = any(on >> j & 1 and not row["missed"] >> j & 1 and row[f"status{j + 1}"] & model.OVERLOAD_BIT for j in range(model.N))
        for c, beyond in enumerate(rule(row, residuals)):
            if channels == model.N and not on >> c & 1:
                count[c] = idle[c] = 0
            elif beyond is None:
                idle[c] = min(idle[c] + 1, model.AGE_UNKNOWN)
                count[c] = 0 if idle[c] > model.STALE else count[c]
            else:
                idle[c], count[c] = 0, count[c] + 1 if beyond else 0
            tripped = tripped or count[c] >= model.DEBOUNCE
        if tripped:
            out.append(k)
            count, idle = [0] * channels, [0] * channels
    return out


def rests(row, j):
    return abs(row[f"vel{j + 1}"]) <= model.GATE_STEPS


@functools.lru_cache(maxsize=1 << 16)
def _pulls(pos):
    """(what a kilogram in the claw asks of joints 1 to 5, N·m; how the claw's tip moves with each of them, m a rad: 5 times x, y, z) at these ticks."""
    q = list(model.joint_angles(pos))
    tau = gravity.holding_torques(driver_ast.load_geometry(), q, 1000.0, masses=())
    ways = []
    for j in range(model.N):
        there, back = list(q), list(q)
        there[j] += STEP_RAD
        back[j] -= STEP_RAD
        ways.append(tuple((a - b) / (2 * STEP_RAD) for a, b in zip(announce.fingertip(there), announce.fingertip(back))))
    return (0.0, *tau, 0.0), tuple(ways)


def pulls(row):
    return _pulls(tuple(row[f"pos{j}"] for j in range(1, 7)))


def either_way(allowed):
    """Today's rule, with these allowances (load units, joints 1 to 5)."""
    return lambda row, residuals: [None if r is None else rests(row, j) and abs(r) >= allowed[j] for j, r in enumerate(residuals)]


def only_downwards(m, room, grams):
    def beyond(row, j, r):
        if not rests(row, j) or abs(r) < room[j]:
            return False
        weighs = m.a[j] * spec.JOINT_SIGNS[j] * pulls(row)[0][j] * grams / 1000.0
        return not min(0.0, weighs) - room[j] < r < max(0.0, weighs) + room[j]
    return lambda row, residuals: [None if r is None else beyond(row, j, r) for j, r in enumerate(residuals)]


def solved(a, b):
    """x of the symmetric 3 x 3 system a·x = b."""
    (p, q, r), (_q, s, t), (_r, _t, u) = a
    det = p * (s * u - t * t) - q * (q * u - t * r) + r * (q * t - s * r)
    inverse = ((s * u - t * t, r * t - q * u, q * t - r * s), (r * t - q * u, p * u - r * r, q * r - p * t), (q * t - r * s, q * r - p * t, p * s - q * q))
    return tuple(sum(inverse[i][k] * b[k] for k in range(3)) / det for i in range(3))


def force(m, noise, row, residuals):
    """The one force at the claw (N: x, y, z) that explains the residuals best."""
    a, b, ways = [[0.0] * 3 for _ in range(3)], [0.0] * 3, pulls(row)[1]
    for j, r in enumerate(residuals):
        by = [m.a[j] * spec.JOINT_SIGNS[j] * way / max(noise[j], LEAST_NOISE) for way in ways[j]]        # what a newton each way asks of it, in its own noise
        for i in range(3):
            b[i] += by[i] * r / max(noise[j], LEAST_NOISE)
            for k in range(3):
                a[i][k] += by[i] * by[k]
    damping = max(DAMPING * (a[0][0] + a[1][1] + a[2][2]) / 3.0, 1e-12)
    for i in range(3):
        a[i][i] += damping
    return solved(a, b)


def beside_the_weight(f, grams):
    """How far a force lies from what a weight of up to ``grams`` can be: straight down, from nothing to all of it (N)."""
    down = min(max(-f[2], 0.0), grams / 1000.0 * gravity.GRAVITY_M_S2)
    return math.sqrt(f[0] ** 2 + f[1] ** 2 + (f[2] + down) ** 2)


def score(m, noise, grams):
    """``AS_ONE``'s number for a cycle: nothing while a joint moves, None where one is not judged."""
    def of(row, residuals):
        if any(r is None for r in residuals):
            return None
        if not all(rests(row, j) for j in range(model.N)):
            return 0.0
        return beside_the_weight(force(m, noise, row, residuals), grams)
    return of


def largest_run(values):
    """The most that 15 of ``values`` in a row all reach; what is not judged (None) is treated as in ``trips``."""
    best, last, idle = 0.0, [], 0
    for value in values:
        idle = idle + 1 if value is None else 0
        last = ([] if idle > model.STALE else last) if value is None else [*last[-model.DEBOUNCE + 1:], value]
        if len(last) == model.DEBOUNCE:
            best = max(best, min(last))
    return best


def rules(m, room, noise, grams, untouched, margin):
    """{name: (the rule, its channels)}; ``untouched``: ``seen`` of every record in which nothing touched the arm."""
    one = score(m, noise, grams)
    bar = margin * max((largest_run(one(row, residuals) for row, residuals, _on in cycles) for cycles in untouched), default=0.0)

    def as_one(row, residuals):
        value = one(row, residuals)
        return [None if value is None else value > bar]
    return {TODAY: (either_way(m.theta), model.N), EMPTY: (either_way(room), model.N), DOWN: (only_downwards(m, room, grams), model.N), AS_ONE: (as_one, 1)}, bar


def earlier(cycles, at, rule, channels):
    """(how many ms before the cycle ``at``, in which the board tripped, this rule would have; at which share of the force) or None: not before it. The force is
    reckoned from the residual of the joint that had the most when the board tripped: the gauge has only the peak."""
    first = next(iter(trips(cycles[:at + 1], rule, channels)), None)
    if first is None:
        return None
    then = next((residuals for _row, residuals, _on in reversed(cycles[:at + 1]) if any(r is not None for r in residuals)), None)
    j = max((j for j in range(model.N) if then[j] is not None), key=lambda j: abs(then[j]))
    now = cycles[first][1][j]
    return [round((cycles[at][0]["t_us"] - cycles[first][0]["t_us"]) / 1000.0), None if now is None or not then[j] else round(max(0.0, now / then[j]), 2)]


def compare(m, room, noise, grams, margin, untouched, lifts, contacts):
    """{rule: {"trips_untouched", "lifts", "lifts_that_trip", "contacts": {kind: {press: [ms earlier than the board, share of the force], or None: not before it}}}}.
    ``untouched``: {record: ``seen``}; ``lifts``: [``seen``] one by one; ``contacts``: {kind: {press: (its ``seen``, the cycle in which the board tripped)}}."""
    ways, bar = rules(m, room, noise, grams, untouched.values(), margin)
    out = {"one_force_bar_n": round(bar, 2)}
    for name, (rule, channels) in ways.items():
        found = {"trips_untouched": sum(len(trips(cycles, rule, channels)) for cycles in untouched.values()),
                 "lifts": len(lifts), "lifts_that_trip": sum(bool(trips(cycles, rule, channels)) for cycles in lifts)}
        found["contacts"] = {kind: {press: earlier(cycles, at, rule, channels) for press, (cycles, at) in those.items()} for kind, those in contacts.items()}
        out[name] = found
    return out


def lines(found):
    """For the screen."""
    out = ["What another stop would have done with the same records (reckoned only, nothing of it is armed):"]
    for name, one in found.items():
        if not isinstance(one, dict):
            continue
        said = [f"with nothing touched {one['trips_untouched']} trips", f"{one['lifts_that_trip']} of {one['lifts']} lifts tripped" if one["lifts"] else "no lift on record"]
        for kind, those in one["contacts"].items() if name != TODAY else ():
            before = [e for e in those.values() if e]
            if those:
                said.append(f"{kind}: {len(before)} of {len(those)} no later than the board" + from_to([ms for ms, _s in before], ", {} ms earlier")
                            + from_to([round(100 * share) for _ms, share in before if share is not None], ", at {} % of its force"))
        out.append(f"  {name}: {'; '.join(said)}")
    return out


def from_to(values, says):
    return says.format(f"{min(values)} to {max(values)}" if min(values) < max(values) else values[0]) if values else ""


__all__ = ["AS_ONE", "DOWN", "EMPTY", "TODAY", "compare", "earlier", "force", "lines", "rules", "seen", "trips"]
