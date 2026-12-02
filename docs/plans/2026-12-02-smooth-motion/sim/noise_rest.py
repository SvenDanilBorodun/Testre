"""REVIEW-CRITIC m3: the velocity estimate amplifies leader noise at rest.

A leader held still (constant position + Gaussian read noise of sigma ticks) relayed at 100 Hz, base timing, both
planner models.  Per variant: the goal's rms jitter around its mean (ticks), goal changes per second, the arm's
rms jitter (ticks, the servo model's true angle) - and what each variant costs in motion (6 SO-100 teleop episodes
with the same noise: lag, fingertip rms, jerk p99).

  T-0          relay direct (no tracker): the goal IS the noisy sample
  T-E a0.5     tracker, v_ff = EMA(0.5) of the sample differences (revision 1)
  T-E a0.25    EMA 0.25
  T-E db2/db3  EMA 0.5 with a dead band: a sample difference of <= 2 (3) ticks counts as zero velocity
All tracker variants use revision 2's TELEOP rule (extrapolate 30 ms, then brake) and the per-joint limits.
Usage: python -I noise_rest.py <so100 parquet> <out.json>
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
HOME_T = 2048.0 + np.array([0.0, 0.64, 0.64, 0.0, 0.0]) / TICK


def pipes():
    pj = P2.limits_per_joint()
    kw = dict(lim=pj, tele_mode='extrap', tele_hold_us=30_000)
    return [P2.Pipe2('T-0', 'relay', 'direct', 254, 2840),
            P2.Pipe2('T-E a0.5', 'relay', 'track', 254, 2840, vff_alpha=0.5, **kw),
            P2.Pipe2('T-E a0.25', 'relay', 'track', 254, 2840, vff_alpha=0.25, **kw),
            P2.Pipe2('T-E db2', 'relay', 'track', 254, 2840, vff_alpha=0.5, vff_deadband=2.0, **kw),
            P2.Pipe2('T-E db3', 'relay', 'track', 254, 2840, vff_alpha=0.5, vff_deadband=3.0, **kw)]


def main():
    so100, out_path = sys.argv[1:3]
    eps = W.so100_episodes(so100, eps=list(range(6)))
    rows = []
    for sigma in (0.5, 2.0):
        cond = P2.Cond(f'noise{sigma}', leader_noise=sigma)
        for planner in ('vc', 'none'):
            for pp in pipes():
                still = P1.Leader(np.tile(HOME_T, (300, 1)))           # 10 s at rest
                out = P2.run(pp, still, P1.Scenario('rest', dur_s=10.0), 'tele', 3, SKW, planner=planner, cond=cond)
                g = out['goal'][2000:]
                th = out['th'][2000:]
                changes = (np.abs(np.diff(g, axis=0)) > 0).any(1).sum() / (len(g) / 1000.0)
                row = {'sigma': sigma, 'planner': planner, 'pipe': pp.name,
                       'goal_jitter_rms_ticks': float(np.sqrt(((g - g.mean(0)) ** 2).mean(0)).max()),
                       'goal_changes_per_s': float(changes),
                       'arm_jitter_rms_ticks': float(np.sqrt(((th - th.mean(0)) ** 2).mean(0)).max())}
                ms = []
                for i, ep in enumerate(eps):
                    src = P1.Leader(ep['action'])
                    o = P2.run(pp, src, P1.Scenario('tele'), 'tele', 7 + i, SKW, planner=planner, cond=cond)
                    ms.append(M.summarize(o, lambda ts, f=src.f, te=src.t_end: f(np.minimum(ts, te)), 0.2, src.t_end))
                for k in ('lag_ms', 'tool_err_rms_mm', 'j_lp_p99'):
                    row[k] = float(np.median([m[k] for m in ms]))
                rows.append(row)
                print(json.dumps({k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items()}),
                      flush=True)
    json.dump(rows, open(out_path, 'w'), indent=1)


if __name__ == '__main__':
    main()
