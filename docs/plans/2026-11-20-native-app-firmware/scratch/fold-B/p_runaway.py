"""fold-B probe (spec B rev 4, FX-C1): judge three continuous-runaway predicates and two tracking
errors against today's driver, every V1 joint window, legal motion and seam crossings.

Predicates (present/goal in ticks, window [lo, hi] from feetech_bus.position_limit_window, T = band):
  OLD   : wrong_way(goal, present, 2048)                                  (spec B rev 3, appendix §7.1)
  REV2  : wrong_way(goal, present, 2048) and present outside [lo-T, hi+T] (REVIEW-B2 FX-C1 wording)
  NEW   : armed and present outside [lo-T, hi+T]                           (rev 4: goal-free band test;
          armed := the joint's present has been inside [lo-T, hi+T] since its last torque-on)
Read-only: loads the driver through the suite's own AST loader; edits nothing."""
import math
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'robotis_ai_setup', 'tests'))
import test_feetech_bus as t  # noqa: E402

ns = t._load_node_functions()
fb = t.fb
ww = ns['wrong_way_joints']
lims = ns['JOINT_LIMITS_RAD']
signs = ns['JOINT_SIGNS']
ids = ns['SERVO_IDS']
BAND = ns['BOOT_POSITION_TOLERANCE_TICKS']
wins = [fb.position_limit_window(lo, hi, s) for (lo, hi), s in zip(lims, signs)]
print('windows', wins, 'widths', [hi - lo for lo, hi in wins], 'boot band', BAND)


def ww1(goal, present):
    return bool(ww({1: goal}, {1: present}, threshold=2048))


def outside(present, lo, hi, T):
    return not (lo - T <= present <= hi + T)


# (a) every legal in-window (goal, present) pair, stride 1, every joint
old_true = Counter()
rev2_true = Counter()
new_true = Counter()
pairs = 0
for j, (lo, hi) in enumerate(wins):
    sid = ids[j]
    for present in range(lo, hi + 1):
        o_present = outside(present, lo, hi, BAND)
        for goal in range(lo, hi + 1):
            pairs += 1
            n = abs(goal - present)
            w = 4096 - n
            wrong = n > 2048 and w < n          # identical to the driver's predicate (checked below)
            if wrong:
                old_true[sid] += 1
                if o_present:
                    rev2_true[sid] += 1
            if o_present:
                new_true[sid] += 1
# spot-check the inline predicate against the driver's own function on 200 000 pairs
import random
rng = random.Random(7)
mism = 0
for _ in range(200000):
    g, p = rng.randint(-200, 4300), rng.randint(-200, 4300)
    n = abs(g - p)
    if (n > 2048 and 4096 - n < n) != ww1(g, p):
        mism += 1
print(f'(a) in-window pairs {pairs}: OLD trips {sum(old_true.values())} {dict(old_true)}; '
      f'REV2 {sum(rev2_true.values())}; NEW {sum(new_true.values())}; inline-vs-driver mismatches {mism}')

# (b) legal post-energise pull-in: present inside the band but outside the window, any in-window goal
b_new = 0
b_old = 0
b_cases = 0
for j, (lo, hi) in enumerate(wins):
    for present in list(range(lo - BAND, lo)) + list(range(hi + 1, hi + BAND + 1)):
        for goal in range(lo, hi + 1, 7):
            b_cases += 1
            b_new += outside(present, lo, hi, BAND)
            b_old += ww1(goal, present)
print(f'(b) band pull-in states {b_cases}: NEW trips {b_new}; OLD trips {b_old}')

# (b2) a service-path energise far outside the band (the driver allows j2/j3 at tick 40): NEW is not
#      armed until the joint enters the band, so it never trips there; after entry it is armed.
print('(b2) j2 at tick 40 (driver edge guard allows it): outside band =', outside(40, *wins[1], BAND),
      '-> NEW unarmed until entry: no trip')


def unwrapped_to_register(u):
    return u % 4096


# (c) seam crossings: a torqued joint pushed outward through its window edge toward the seam and across
#     it, sampled every 10 ms; the guard judges each sample (armed: it started in-window).
speeds = [0.5, 2.0, 5.0, 10.0, 20.0, 44.5]   # rad/s; 44.5 = the driver's "nothing can produce" figure
tick_per_rad = 4096 / (2 * math.pi)
summary = []
for j, (lo, hi) in enumerate(wins):
    sid = ids[j]
    for side in ('hi', 'lo'):
        # seam position in unwrapped ticks on this side
        if side == 'hi':
            start, seam, step_sign = hi - 5, 4096, +1
        else:
            start, seam, step_sign = lo + 5, 0, -1
        for v in speeds:
            dt = 0.01
            step = v * tick_per_rad * dt * step_sign
            u = float(start)
            first_trip = None
            crossed_at = None
            k = 0
            rev2_trip_any_goal = {}
            while k < 400:
                k += 1
                u += step
                crossed = (u >= 4096) if side == 'hi' else (u < 0)
                if crossed and crossed_at is None:
                    crossed_at = k
                p = int(math.floor(unwrapped_to_register(u)))
                if first_trip is None and outside(p, lo, hi, BAND):
                    first_trip = k
                if crossed_at is not None and k >= crossed_at + 3:
                    break
            # REV2 at the first sample after the crossing, for every legal goal
            if crossed_at is not None:
                u_c = start + step * crossed_at
                p_c = int(math.floor(unwrapped_to_register(u_c)))
                missed = sum(1 for g in range(lo, hi + 1) if not (ww1(g, p_c) and outside(p_c, lo, hi, BAND)))
            else:
                missed = None
            summary.append((sid, side, v, first_trip, crossed_at, missed, hi - lo + 1))
print('(c) seam crossings: (sid, side, rad/s, NEW first trip sample, crossing sample, REV2 legal goals NOT '
      'tripped at the first sample past the seam, of window size)')
late = []
for row in summary:
    sid, side, v, ft, cr, missed, wsz = row
    if cr is None:
        continue
    ok = ft is not None and ft <= cr + 1
    if not ok:
        late.append(row)
    print('   ', row, 'NEW trips no later than one cycle after the crossing' if ok else 'NEW LATE')
print('(c) NEW late or missing on', len(late), 'crossings')

# (d) joint 4 legal far goal in TELEOP: goal 3300 while present moves 796 -> 3300 at the Acceleration-50 profile
lo4, hi4 = wins[3]
A = 5000.0
VMAX = 2840.0
p = float(lo4)
v = 0.0
g = hi4
old_trip = new_trip = False
old_e_wrong = 0
run_old = run_new = 0
max_run_old = max_run_new = 0
E, PMIN = 300, 50
cyc = 0
while p < g - 0.5 and cyc < 300:
    cyc += 1
    # trapezoid toward the goal (decelerate in time)
    dist = g - p
    if v * v / (2 * A) >= dist:
        v = max(0.0, v - A * 0.01)
    else:
        v = min(VMAX, v + A * 0.01)
    p = min(g, p + v * 0.01)
    pi = int(p)
    old_trip |= ww1(g, pi)
    new_trip |= outside(pi, lo4, hi4, BAND)
    e_old = ((g - pi + 2048) % 4096) - 2048
    e_new = g - pi
    prog_old = (1 if e_old > 0 else -1) * v
    prog_new = (1 if e_new > 0 else -1) * v
    if abs(e_old) > E and prog_old < PMIN:
        run_old += 1
        max_run_old = max(max_run_old, run_old)
    else:
        run_old = 0
    if abs(e_new) > E and prog_new < PMIN:
        run_new += 1
        max_run_new = max(max_run_new, run_new)
    else:
        run_new = 0
print(f'(d) j4 legal sweep 796->3300 in {cyc} cycles: OLD runaway trips {old_trip}; NEW trips {new_trip}; '
      f'tracking with the wrapped error e\' (rev 3): longest run of "no progress" cycles {max_run_old} '
      f'(N_TRACK 50); with the naive error e = goal - present (rev 4): {max_run_new}')

# (e) decoded values outside the register (sign-magnitude, multi-turn firmware): NEW trips when armed
odd = [-32767, -1, 4096, 32767]
print('(e) out-of-register presents', odd, '-> NEW trips',
      [all(outside(x, lo, hi, BAND) for lo, hi in wins) for x in odd])

# distance from each band edge to the seam (how far a torqued joint must jump in ONE 10 ms cycle to escape)
gaps = []
for (lo, hi) in wins:
    up = 4096 - (hi + BAND) if hi + BAND < 4096 else 0
    down = (lo - BAND) if lo - BAND > 0 else 0
    gaps.append((up, down))
print('band-to-seam gaps (above hi, below lo) in ticks:', gaps,
      '-> smallest non-zero gap', min(g for pair in gaps for g in pair if g > 0),
      'ticks =', round(min(g for pair in gaps for g in pair if g > 0) / tick_per_rad / 0.01, 1), 'rad/s in one cycle')
