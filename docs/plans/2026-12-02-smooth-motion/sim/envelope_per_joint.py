"""Per-joint tracker limits from the demonstrated envelope (REVIEW-CRITIC M5).

For each joint: the teleop leader's |v|, |a|, |j| (GCV smoothing spline, as demo_envelope.py) per dataset; the
limit is max over the datasets of the p99.9, x 1.25, rounded UP to a value whose Q8-per-cycle integer is exact
(A: multiples of 39.0625 ticks/s^2 = Aq 1; J: multiples of 3906.25 ticks/s^3 = Jq 1), V capped at the Goal_Speed
cap 2840 ticks/s, A at least 2000 ticks/s^2 and J at least 1e5 ticks/s^3 (so slow joints are not frozen by a
quiet dataset).  Also the impact-speed trade-off (owner question 3): the joint speed reached after an
unexpected travel d from rest, v = min(V, reach under A and J), for today's Acc 50 servo planner, the uniform
revision-1 limits and these per-joint limits.

Usage: python -I envelope_per_joint.py <out.json> <parquet>...   (joint order: SO-100 j1..j5 = V1 j1..j5)
"""
import json
import math
import sys

import numpy as np
import pyarrow.parquet as pq
from scipy.interpolate import make_smoothing_spline

TICK = 2 * math.pi / 4096.0
MARGIN = 1.25


def envelope(path):
    t = pq.read_table(path).to_pydict()
    a = np.deg2rad(np.array(t['action'])[:, :5])
    ep = np.array(t['episode_index'])
    V, A, J = [[] for _ in range(5)], [[] for _ in range(5)], [[] for _ in range(5)]
    for e in np.unique(ep):
        q = a[ep == e]
        if len(q) < 30:
            continue
        ts = np.arange(len(q)) / 30.0
        tt = np.arange(0, ts[-1], 0.002)
        for j in range(5):
            sp = make_smoothing_spline(ts, q[:, j])
            V[j].append(np.abs(sp.derivative(1)(tt)))
            A[j].append(np.abs(sp.derivative(2)(tt)))
            J[j].append(np.abs(sp.derivative(3)(tt)))
    f = lambda L: [float(np.percentile(np.concatenate(x), 99.9)) for x in L]
    return {'v': f(V), 'a': f(A), 'j': f(J)}


def reach_speed(d, A, J, V):
    """Speed after travelling d from rest under a jerk-limited ramp (j = J until a = A, then a = A), capped at V."""
    t1 = A / J
    d1 = J * t1 ** 3 / 6.0
    if d <= d1:
        t = (6.0 * d / J) ** (1.0 / 3.0)
        v = 0.5 * J * t * t
    else:
        v1 = 0.5 * J * t1 * t1
        # d - d1 = v1 t + A t^2 / 2
        t = (-v1 + math.sqrt(v1 * v1 + 2.0 * A * (d - d1))) / A
        v = v1 + A * t
    return min(v, V)


def main():
    out_path = sys.argv[1]
    per = {p.split('/')[-2]: envelope(p) for p in sys.argv[2:]}
    vmax = [max(per[k]['v'][j] for k in per) for j in range(5)]
    amax = [max(per[k]['a'][j] for k in per) for j in range(5)]
    jmax = [max(per[k]['j'][j] for k in per) for j in range(5)]
    aq_unit, jq_unit = 1.0 / (0.01 * 0.01 * 256) , 1.0 / (0.01 ** 3 * 256)
    V = [min(2840.0, math.ceil(MARGIN * v / TICK)) for v in vmax]
    A = [max(2000.0, math.ceil(MARGIN * a / TICK / aq_unit) * aq_unit) for a in amax]
    J = [max(1.0e5, math.ceil(MARGIN * j / TICK / jq_unit) * jq_unit) for j in jmax]
    V += [2840.0]; A += [15000.0]; J += [6.0e5]          # claw (not in the SO-100 arm columns): a fixed set
    impact = []
    for j in range(5):
        for d_rad in (0.05, 0.1, 0.2, 0.4):
            row = {'joint': j + 1, 'travel_rad': d_rad}
            for name, (AA, JJ, VV) in {
                    'acc50_servo': (5000 * TICK, 1e9, 2840 * TICK),
                    'uniform_rev1': (20000 * TICK, 1e6 * TICK, 2840 * TICK),
                    'per_joint_rev2': (A[j] * TICK, J[j] * TICK, V[j] * TICK),
                    'acc254_direct': (25400 * TICK, 1e9, 2840 * TICK)}.items():
                row[name] = round(reach_speed(d_rad, AA, JJ, VV), 3)
            impact.append(row)
    res = {'datasets': per, 'p999_max': {'v_rad_s': vmax, 'a_rad_s2': amax, 'j_rad_s3': jmax}, 'margin': MARGIN,
           'V_ticks': V, 'A_ticks': A, 'J_ticks': J,
           'V_rad': [v * TICK for v in V], 'A_rad': [a * TICK for a in A], 'J_rad': [x * TICK for x in J],
           'Aq': [round(a * 0.01 * 0.01 * 256) for a in A], 'Jq': [round(x * 0.01 ** 3 * 256) for x in J],
           'impact_joint_speed_rad_s': impact}
    json.dump(res, open(out_path, 'w'), indent=1)
    print(json.dumps({k: res[k] for k in ('p999_max', 'V_rad', 'A_rad', 'J_rad', 'Aq', 'Jq')}, indent=1))
    for r in impact:
        if r['travel_rad'] in (0.1, 0.2):
            print(r)


if __name__ == '__main__':
    main()
