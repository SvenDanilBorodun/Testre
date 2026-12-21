"""Sweeps for the recommended executor: the servo Acceleration register under the tracker, and the tracker's
limit set.  Teleop (SO-100 leader) and inference (real ACT chunks, normal timing and far start).

Usage: python -I sweep_params.py <so100 parquet> <act_chunks.npz> <out.json> [--servo nominal]
"""
import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import pipelines as P  # noqa: E402
import run_compare as R  # noqa: E402
import world as W  # noqa: E402
from tracker import Limits  # noqa: E402

LIMSETS = {
    'L15': Limits(V=2840, A=15000, J=6.0e5),     # 23.0 rad/s^2, 920 rad/s^3
    'L20': Limits(V=2840, A=20000, J=1.0e6),     # 30.7 rad/s^2, 1534 rad/s^3
    'L30': Limits(V=2840, A=30000, J=2.0e6),     # 46.0 rad/s^2, 3068 rad/s^3
    'L10': Limits(V=2840, A=10000, J=4.0e5),     # 15.3 rad/s^2, 614 rad/s^3
}
KEYS = ['err_rms_mrad', 'lag_ms', 'tool_err_rms_mm', 'a_lp_p99', 'j_lp_p99', 'j_lp_peak', 'ripple_rms',
        'join_jerk_max', 'join_acc_max']


def agg(rows):
    out = {}
    for k in KEYS:
        xs = [r[k] for r in rows if k in r]
        if xs:
            out[k] = float(np.median(xs)) if k not in ('j_lp_peak', 'join_jerk_max', 'join_acc_max') else float(max(xs))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('so100'); ap.add_argument('act'); ap.add_argument('out')
    ap.add_argument('--servo', default='nominal'); ap.add_argument('--seed', type=int, default=11)
    a = ap.parse_args()
    skw = R.SERVOS[a.servo]
    eps = W.so100_episodes(a.so100, eps=[0, 1, 2, 3])
    acts, _ = W.act_streams(a.act)
    acts = [acts[i] for i in (0, 2, 4, 6)]
    res = {'servo': a.servo, 'acc_sweep': {}, 'lim_sweep': {}}
    for acc in (50, 100, 150, 200, 254, 0):
        rows_t, rows_i = [], []
        for i, ep in enumerate(eps):
            src = P.Leader(ep['action'])
            pp = P.Pipe('T', 'relay', 'track', acc, 2840, lim=LIMSETS['L20'], vff='diff')
            out = P.run(pp, src, P.Scenario('tele'), 'tele', a.seed + i, servo_kw=skw)
            rows_t.append(M.summarize(out, lambda ts, f=src.f, te=src.t_end: f(np.minimum(ts, te)), 0.2, src.t_end,
                                      tool=False))
        for i, s in enumerate(acts):
            for scn in ('normal', 'far-start'):
                pp = P.Pipe('I', 'direct30', 'track', acc, 2840, lim=LIMSETS['L20'])
                out = P.run(pp, P.ActPolicy(s), R.SCENARIOS[scn], 'infer', a.seed + 50 + i, servo_kw=skw)
                ref, ta, tb = M.intended_from_rows(out['executed'])
                r = M.summarize(out, ref, ta, tb, tool=False); r.update(M.join_spikes(out))
                rows_i.append(r)
        res['acc_sweep'][str(acc)] = {'teleop': agg(rows_t), 'infer': agg(rows_i)}
        print('acc', acc, json.dumps(res['acc_sweep'][str(acc)]), flush=True)
    for name, lim in LIMSETS.items():
        rows_t, rows_i = [], []
        for i, ep in enumerate(eps):
            src = P.Leader(ep['action'])
            pp = P.Pipe('T', 'relay', 'track', 254, 2840, lim=lim, vff='diff')
            out = P.run(pp, src, P.Scenario('tele'), 'tele', a.seed + i, servo_kw=skw)
            rows_t.append(M.summarize(out, lambda ts, f=src.f, te=src.t_end: f(np.minimum(ts, te)), 0.2, src.t_end,
                                      tool=False))
        for i, s in enumerate(acts):
            for scn in ('normal', 'far-start'):
                pp = P.Pipe('I', 'direct30', 'track', 254, 2840, lim=lim)
                out = P.run(pp, P.ActPolicy(s), R.SCENARIOS[scn], 'infer', a.seed + 50 + i, servo_kw=skw)
                ref, ta, tb = M.intended_from_rows(out['executed'])
                r = M.summarize(out, ref, ta, tb, tool=False); r.update(M.join_spikes(out))
                rows_i.append(r)
        res['lim_sweep'][name] = {'teleop': agg(rows_t), 'infer': agg(rows_i)}
        print('lim', name, json.dumps(res['lim_sweep'][name]), flush=True)
    json.dump(res, open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
