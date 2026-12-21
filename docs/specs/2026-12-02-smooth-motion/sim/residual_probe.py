"""REVIEW-CRITIC M8(a): what the collision residual (spec B B16: no inertial term, armed only at |omega| <= 0.05
rad/s) would see under each executor.  The residual reads acceleration torque as unexplained effort, so the quantity
that matters is the joint acceleration WHILE the joint is slow enough for the detector to be armed.

Per pipeline and planner model: the largest |acceleration| (motion band, rad/s^2) at samples with |omega| <= 0.05
rad/s, over a far first action and normal ACT operation (12 streams each) and the 6-episode teleop; and the share of
armed samples above 5 rad/s^2.  Usage: python -I residual_probe.py <so100 parquet> <act npz> <out.json>
"""
import json
import os
import sys

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import pipelines as P1  # noqa: E402
import pipelines2 as P2  # noqa: E402
import run_compare as R  # noqa: E402
import world as W  # noqa: E402
from servo import TICK  # noqa: E402

SKW = R.SERVOS['nominal']
ARMED_RAD_S = 0.05


def armed_stats(out):
    v, a, _, _ = M.motion_band(out['w'])
    n = min(len(v), len(a))
    v, a = np.abs(v[:n]), np.abs(a[:n])
    armed = v <= ARMED_RAD_S
    if not armed.any():
        return 0.0, 0.0
    return float(a[armed].max()), float((a[armed] > 5.0).mean())


def main():
    so100, act, out_path = sys.argv[1:4]
    pj = P2.limits_per_joint()
    tele_rule = dict(tele_mode='extrap', tele_hold_us=30_000, vff_alpha=0.5)
    inf = {'C (Acc 50)': P2.Pipe2('C', 'direct30', 'direct', 50, 2840),
           'E0-50': P2.Pipe2('E0-50', 'direct30', 'interp', 50, 2840),
           'E0 (Acc 254)': P2.Pipe2('E0', 'direct30', 'interp', 254, 2840),
           'E2 (tracker)': P2.Pipe2('E2', 'direct30', 'track', 254, 2840, lim=pj)}
    tele = {'T-C (Acc 50)': P2.Pipe2('T-C', 'relay', 'direct', 50, 2840),
            'T-0 (Acc 254)': P2.Pipe2('T-0', 'relay', 'direct', 254, 2840),
            'T-E (tracker)': P2.Pipe2('T-E', 'relay', 'track', 254, 2840, lim=pj, **tele_rule)}
    acts, _ = W.act_streams(act)
    eps = W.so100_episodes(so100, eps=list(range(6)))
    rows = []
    for planner in ('vc', 'none'):
        for scn in ('normal', 'far-start'):
            for name, pp in inf.items():
                worst, share = 0.0, []
                for i, s in enumerate(acts):
                    out = P2.run(pp, P1.ActPolicy(s), R.SCENARIOS[scn], 'infer', 300 + i, SKW, planner=planner)
                    a, f = armed_stats(out)
                    worst = max(worst, a)
                    share.append(f)
                rows.append({'planner': planner, 'case': f'ACT {scn}', 'pipe': name, 'armed_acc_max': round(worst, 1),
                             'armed_share_above_5': round(float(np.median(share)), 4)})
                print(json.dumps(rows[-1]), flush=True)
        for name, pp in tele.items():
            worst, share = 0.0, []
            for i, ep in enumerate(eps):
                out = P2.run(pp, P1.Leader(ep['action']), P1.Scenario('tele'), 'tele', 7 + i, SKW, planner=planner)
                a, f = armed_stats(out)
                worst = max(worst, a)
                share.append(f)
            rows.append({'planner': planner, 'case': 'teleop', 'pipe': name, 'armed_acc_max': round(worst, 1),
                         'armed_share_above_5': round(float(np.median(share)), 4)})
            print(json.dumps(rows[-1]), flush=True)
    json.dump(rows, open(out_path, 'w'), indent=1)


if __name__ == '__main__':
    main()
