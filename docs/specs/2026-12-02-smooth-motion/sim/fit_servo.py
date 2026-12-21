"""Fit the servo model's inner loop to real STS3215 data.

Data: lerobot/svla_so100_pickplace (v3.0 tag f641879e…? see RUN.md), SO-100 = six Feetech STS3215, recorded by
LeRobot at 30 fps with Acceleration 254, Maximum_Acceleration 254, P 16, I 0, D 32 (LeRobot's SO preset; the old
`so100` preset wrote the same values).  The action column is the Goal_Position written each frame (the leader
reading, degrees); observation.state is the follower's Present_Position (degrees).  So the dataset is a 30 Hz
step-response record of the real servo under a known register set.

Usage: python -I fit_servo.py <parquet> <out.json> [--episodes-fit 0-19] [--episodes-val 20-49]
"""
import json
import sys
import time

import numpy as np
import pyarrow.parquet as pq
from scipy.optimize import least_squares

sys.path.insert(0, __import__('os').path.dirname(__file__))
from servo import Servo, TICK  # noqa: E402

DEG2TICK = 4096.0 / 360.0
FPS = 30.0


def load(parquet, eps):
    t = pq.read_table(parquet).to_pydict()
    a = np.array(t['action'])[:, :5] * DEG2TICK
    s = np.array(t['observation.state'])[:, :5] * DEG2TICK
    ep = np.array(t['episode_index'])
    A, S, L = [], [], []
    for e in eps:
        m = ep == e
        A.append(a[m]); S.append(s[m]); L.append(int(m.sum()))
    n = max(L)
    Ap = np.stack([np.vstack([x, np.repeat(x[-1:], n - len(x), 0)]) for x in A])   # (E, n, 5)
    Sp = np.stack([np.vstack([x, np.repeat(x[-1:], n - len(x), 0)]) for x in S])
    mask = np.stack([np.arange(n) < l for l in L])
    return Ap, Sp, mask


def simulate(A, S, params, planner, shift_ms):
    """Goal A[:,k] written at k/FPS; return the model's angle sampled at k/FPS + shift_ms."""
    wn, zeta, kappa, vm, am = params[:5]
    bias = np.tile(params[5:10], A.shape[0])
    E, n, J = A.shape
    goals = A.transpose(0, 2, 1).reshape(E * J, n)
    th0 = S[:, 0, :].reshape(E * J)
    sv = Servo(E * J, th0, acc_reg=254, goal_speed=0, planner=planner, wn=wn, zeta=zeta, kappa=kappa,
               vm=vm, am=am, db=1.0, bias=bias)
    period_ms = 1000.0 / FPS
    out = np.zeros((E * J, n))
    # sample times in ms; goal k active from round(k*period) ms
    t_goal = np.round(np.arange(n) * period_ms).astype(int)
    t_samp = t_goal + shift_ms
    ms_total = int(t_samp[-1]) + 2
    k = 0
    gi = 0
    samp_idx = 0
    for ms in range(ms_total):
        while gi + 1 < n and t_goal[gi + 1] <= ms:
            gi += 1
        if ms == 0 or t_goal[gi] == ms:
            g = np.round(goals[:, gi])
        while samp_idx < n and t_samp[samp_idx] <= ms:
            out[:, samp_idx] = sv.th
            samp_idx += 1
        sv.step(g, 1)
    while samp_idx < n:
        out[:, samp_idx] = sv.th
        samp_idx += 1
    return out.reshape(E, J, n).transpose(0, 2, 1)


def resid(p, A, S, mask, planner, shift):
    y = simulate(A, S, p, planner, shift)
    r = (y - S)[mask]
    return r.ravel()


def fit(A, S, mask, planner, shift):
    p0 = np.array([50.0, 1.2, 0.3, 3.0 / TICK, 100.0 / TICK, 1, 1, 1, 1, 1])
    lo = np.array([5.0, 0.2, 0.0, 0.5 / TICK, 10.0 / TICK, -60, -60, -60, -60, -60])
    hi = np.array([400.0, 3.0, 1.0, 8.0 / TICK, 3000.0 / TICK, 60, 60, 60, 60, 60])
    res = least_squares(resid, p0, bounds=(lo, hi), args=(A, S, mask, planner, shift), x_scale='jac',
                        diff_step=1e-2, max_nfev=30)
    return res


def main():
    parquet, out = sys.argv[1], sys.argv[2]
    fit_eps = list(range(0, 12))
    val_eps = list(range(12, 50))
    Af, Sf, Mf = load(parquet, fit_eps)
    Av, Sv, Mv = load(parquet, val_eps)
    report = {'data': parquet, 'fit_episodes': fit_eps, 'val_episodes': val_eps, 'runs': []}
    for planner, shifts in (('vc', (-25, -15, -5, 5)), ('none', (-15, -5)), ('restart', (-15,))):
        for shift in shifts:
            t0 = time.time()
            res = fit(Af, Sf, Mf, planner, shift)
            rv = resid(res.x, Av, Sv, Mv, planner, shift)
            rf = res.fun
            row = {'planner': planner, 'shift_ms': shift,
                   'wn': res.x[0], 'zeta': res.x[1], 'kappa': res.x[2],
                   'vm_rad_s': res.x[3] * TICK, 'am_rad_s2': res.x[4] * TICK,
                   'bias_ticks': list(map(float, res.x[5:10])),
                   'fit_rms_ticks': float(np.sqrt(np.mean(rf ** 2))),
                   'val_rms_ticks': float(np.sqrt(np.mean(rv ** 2))),
                   'val_rms_mrad': float(np.sqrt(np.mean(rv ** 2)) * TICK * 1000),
                   'secs': round(time.time() - t0, 1)}
            print(json.dumps(row), flush=True)
            report['runs'].append(row)
    # baseline: "state = previous action" (pure one-frame delay) and "state = action"
    for name, pred in (('state=action[k]', Av), ('state=action[k-1]', np.concatenate([Av[:, :1], Av[:, :-1]], 1))):
        r = (pred - Sv)[Mv]
        report['runs'].append({'baseline': name, 'val_rms_ticks': float(np.sqrt(np.mean(r ** 2)))})
        print(name, float(np.sqrt(np.mean(r ** 2))))
    json.dump(report, open(out, 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
