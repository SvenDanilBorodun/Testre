"""The TELEOP stale rule (REVIEW-CRITIC B1 as folded): when does a TELEOP target count as stale, and what does the
board do until then?  The critic's literal rule ("older than 15 ms -> brake in place") is tested against
extrapolation with a longer hold, on the base and the Windows-like relay (2 ms jitter, 2 % dropped frames), both
planner models.

  T-0            relay direct, Acc 254 (no tracker; E0's teleop)
  T-E brake15    tracker, target q, v_t = v_ff while age <= 15 ms, then BRAKE (the critic's literal rule)
  T-E brake30    the same with 30 ms
  T-E extrap20/30/50   tracker, target q + v_ff * age, v_t = v_ff while age <= H, then BRAKE

Per pipe: the normal teleop metrics against the leader (6 SO-100 episodes), the fraction of board cycles in BRAKE,
and, for a 0.25 s and a 1.2 s relay stall at the fastest moment of each episode, the swing-back and the travel
(b1_probe.excursions).  Usage: python -I tele_probe2.py <so100 parquet> <out.json>
"""
import json
import os
import sys

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import b1_probe as B  # noqa: E402
import metrics as M  # noqa: E402
import pipelines as P1  # noqa: E402
import pipelines2 as P2  # noqa: E402
import run_compare as R  # noqa: E402
import world as W  # noqa: E402

SKW = R.SERVOS['nominal']


def pipes():
    pj = P2.limits_per_joint()
    out = [P2.Pipe2('T-0', 'relay', 'direct', 254, 2840)]
    out.append(P2.Pipe2('T-E brake15', 'relay', 'track', 254, 2840, lim=pj, tele_mode='brake', tele_hold_us=15_000))
    out.append(P2.Pipe2('T-E brake30', 'relay', 'track', 254, 2840, lim=pj, tele_mode='brake', tele_hold_us=30_000))
    for h in (20, 30, 50):
        out.append(P2.Pipe2(f'T-E extrap{h}', 'relay', 'track', 254, 2840, lim=pj, tele_mode='extrap',
                            tele_hold_us=h * 1000))
    return out


def main():
    so100, out_path = sys.argv[1:3]
    eps = W.so100_episodes(so100, eps=list(range(6)))
    rows = []
    for cond in ('base', 'windows'):
        for planner in ('vc', 'none'):
            for pp in pipes():
                agg = []
                for i, ep in enumerate(eps):
                    src = P1.Leader(ep['action'])
                    out = P2.run(pp, src, P1.Scenario('tele'), 'tele', 7 + i, SKW, planner=planner,
                                 cond=P2.CONDS[cond])
                    r = M.summarize(out, lambda ts, f=src.f, te=src.t_end: f(np.minimum(ts, te)), 0.2, src.t_end)
                    cyc = out['law'] >= 0
                    r['brake_frac'] = float((out['law'][cyc] == 1).mean()) if cyc.any() else 0.0
                    agg.append(r)
                row = {'cond': cond, 'planner': planner, 'pipe': pp.name}
                for k in ('lag_ms', 'tool_err_rms_mm', 'j_lp_p99', 'ripple_rms', 'brake_frac'):
                    row[k] = float(np.median([a[k] for a in agg]))
                row['a_lp_peak'] = float(np.max([a['a_lp_peak'] for a in agg]))
                if cond == 'base':
                    for stall_s in (0.25, 1.2):
                        ex = []
                        for i, ep in enumerate(eps):
                            src = P1.Leader(ep['action'])
                            tf = B.fastest_time(src)
                            t0, t1 = int(tf * 1000), int((tf + stall_s) * 1000)
                            out = P2.run(pp, src, P1.Scenario('stall'), 'tele', 7 + i, SKW, planner=planner,
                                         relay_stalls=((tf, stall_s),))
                            ex.append(B.excursions(out, t0, t1))
                        row[f'stall{stall_s}_swing_max_mrad'] = float(max(e['swing_back_mrad'] for e in ex))
                        row[f'stall{stall_s}_travel_max_mrad'] = float(max(e['travel_mrad'] for e in ex))
                rows.append(row)
                print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()}),
                      flush=True)
    json.dump(rows, open(out_path, 'w'), indent=1)


if __name__ == '__main__':
    main()
