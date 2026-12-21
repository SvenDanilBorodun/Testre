"""Revision 2 comparison (REVIEW-CRITIC M2, M3, m7): the spec-faithful generator (pipelines2), E0, E1, E2 (fixed,
per-joint limits), lin100, LeRobot-254 and spec C, under the extra conditions, both planner models.

Usage: python -I run_compare2.py <so100 parquet> <act npz> <out.json> --cond base|windows|noise2|heavy
                                 --planner vc|none [--servo nominal] [--seed 7] [--episodes 6] [--tag T]
"""
import argparse
import json
import os
import sys
import time

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import pipelines as P1  # noqa: E402
import pipelines2 as P2  # noqa: E402
import run_compare as R  # noqa: E402
import world as W  # noqa: E402


# The TELEOP rule revision 2 recommends: extrapolate q + v_ff * age for 30 ms, then BRAKE (tele_probe2.py); v_ff
# stays EMA 0.5 of the reading differences: EMA 0.25 halves the jitter at rest under 2-tick leader noise
# (noise_rest.py, REVIEW-CRITIC m3) but costs 1.5 mrad of train = run (out4_ema025 in scratch), so it waits for X12.
# The critic's literal 15 ms rule braked on 2.8 % of cycles under Windows-like relay timing.
TELE_RULE = dict(tele_mode='extrap', tele_hold_us=30_000, vff_alpha=0.5)


def inf_pipes(base_cond):
    pj = P2.limits_per_joint()
    pipes = [
        P2.Pipe2('C: spec C, setpoint per row, Acc50', 'direct30', 'direct', 50, 2840),
        P2.Pipe2('LR: setpoint per row, Acc254 (LeRobot)', 'direct30', 'direct', 254, 0),
        P2.Pipe2('lin100: PC 100 Hz interpolation, Acc254', 'lin100', 'direct', 254, 2840),
        P2.Pipe2('E0: board interpolation, no tracker, Acc254', 'direct30', 'interp', 254, 2840),
        P2.Pipe2('E0-50: board interpolation, no tracker, Acc50', 'direct30', 'interp', 50, 2840),
        P2.Pipe2('E1: PC 100 Hz + tracker (rev 2), Acc254', 'lin100', 'track', 254, 2840, lim=pj, **TELE_RULE),
        P2.Pipe2('E2: board interpolation + tracker (rev 2), Acc254', 'direct30', 'track', 254, 2840, lim=pj),
    ]
    if base_cond:
        pipes += [
            P2.Pipe2('E2-uniform: as E2, revision-1 uniform limits', 'direct30', 'track', 254, 2840,
                     lim=P2.limits_uniform()),
            P2.Pipe2('E2-g0: as E2, no grace (brake at age = span)', 'direct30', 'track', 254, 2840, lim=pj,
                     grace_us=0),
        ]
    return pipes


def tele_pipes():
    pj = P2.limits_per_joint()
    return [
        P2.Pipe2('T-C: relay direct, Acc50 (spec B)', 'relay', 'direct', 50, 2840),
        P2.Pipe2('T-LR: relay direct, Acc254, Goal_Speed 0', 'relay', 'direct', 254, 0),
        P2.Pipe2('T-0: relay direct, Acc254', 'relay', 'direct', 254, 2840),
        P2.Pipe2('T-E: relay + tracker (rev 2), Acc254', 'relay', 'track', 254, 2840, lim=pj, **TELE_RULE),
    ]


PAIRS = {'C': 'T-C', 'LR': 'T-LR', 'lin100': 'T-0', 'E0': 'T-0', 'E0-50': 'T-C', 'E1': 'T-E', 'E2': 'T-E',
         'E2-uniform': 'T-E', 'E2-g0': 'T-E'}


def short(name):
    return name.split(':')[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('so100'); ap.add_argument('act'); ap.add_argument('out')
    ap.add_argument('--cond', default='base'); ap.add_argument('--planner', default='vc')
    ap.add_argument('--servo', default='nominal'); ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--episodes', type=int, default=6); ap.add_argument('--tag', default='')
    ap.add_argument('--scenarios', default='normal,far-start,slow,late+stall')
    a = ap.parse_args()
    cond = P2.CONDS[a.cond]
    skw = R.SERVOS[a.servo]
    eps = W.so100_episodes(a.so100, eps=list(range(a.episodes)))
    acts, meta = W.act_streams(a.act)
    rep = {'args': vars(a), 'rows': []}
    t0 = time.time()
    tele = {}
    for i, ep in enumerate(eps):
        src = P1.Leader(ep['action'])
        for pp in tele_pipes():
            out = P2.run(pp, src, P1.Scenario('tele'), 'tele', a.seed + i, skw, planner=a.planner, cond=cond)
            r = M.summarize(out, lambda ts, f=src.f, te=src.t_end: f(np.minimum(ts, te)), 0.2, src.t_end)
            r.update({'kind': 'teleop', 'pipe': short(pp.name), 'src': ep['name'], 'scenario': 'tele'})
            rep['rows'].append(r)
            tele[(short(pp.name), ep['name'])] = out
    print(f'teleop {time.time() - t0:.0f}s', file=sys.stderr, flush=True)
    for scn in a.scenarios.split(','):
        sc = R.SCENARIOS[scn]
        jobs = [('perfect', ep['name'], P1.PerfectPolicy(ep['action'])) for ep in eps]
        jobs += [('act', s['name'], P1.ActPolicy(s)) for s in acts]
        for ji, (kind, name, src) in enumerate(jobs):
            for pp in inf_pipes(a.cond == 'base'):
                out = P2.run(pp, src, sc, 'infer', a.seed + 100 + ji, skw, planner=a.planner, cond=cond)
                if len(out['executed']) < 30:
                    continue
                ref, ta, tb = M.intended_from_rows(out['executed'])
                r = M.summarize(out, ref, ta, tb)
                r.update(M.join_spikes(out))
                r.update({'kind': kind, 'pipe': short(pp.name), 'src': name, 'scenario': scn,
                          'brake_cycles': int((out['law'] == 1).sum()), 'counters': out['counters']})
                if kind == 'perfect':
                    tl = tele.get((PAIRS[short(pp.name)], name))
                    if tl is not None:
                        r.update(R.consistency(out, tl))
                rep['rows'].append(r)
        print(f'{scn} {time.time() - t0:.0f}s', file=sys.stderr, flush=True)
    rep['secs'] = round(time.time() - t0, 1)
    json.dump(rep, open(a.out, 'w'), indent=None, default=float)


if __name__ == '__main__':
    main()
