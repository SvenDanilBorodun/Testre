"""The comparison: every pipeline x {teleop, perfect policy, real ACT chunks} x timing scenarios.

Usage: python -I run_compare.py <so100 parquet> <act_chunks.npz> <out.json> [--servo nominal|so100|stiff]
                                [--planner vc|none] [--episodes N] [--seed S]
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import pipelines as P  # noqa: E402
import world as W  # noqa: E402
from tracker import Limits  # noqa: E402

TICK = 2 * np.pi / 4096.0
SERVOS = {   # inner-loop variants (fit_servo.py on SO-100 data; V1 nominal = P 32 instead of 16, see RESEARCH §2.4)
    'so100': dict(wn=39.1, zeta=1.64, kappa=0.23, vm=4.7 / TICK, am=60.0 / TICK),
    'nominal': dict(wn=55.3, zeta=1.16, kappa=0.23, vm=4.7 / TICK, am=60.0 / TICK),
    'stiff': dict(wn=78.0, zeta=0.82, kappa=0.23, vm=4.7 / TICK, am=60.0 / TICK),
    'weak': dict(wn=39.1, zeta=1.64, kappa=0.23, vm=4.7 / TICK, am=25.0 / TICK),
}


LIM = Limits(V=2840, A=20000, J=1.0e6)     # the recommended envelope: 4.36 rad/s, 30.7 rad/s^2, 1534 rad/s^3


def pipes(planner):
    L = LIM
    return [
        # inference pipelines
        P.Pipe('C: direct 30Hz, Acc50 (spec C/Q10)', 'direct30', 'direct', 50, 2840, planner=planner),
        P.Pipe('LR: direct 30Hz, Acc254/max speed', 'direct30', 'direct', 254, 0, planner=planner),
        P.Pipe('LRi3: LeRobot ActionInterpolator x3, Acc254', 'lrinterp3', 'direct', 254, 0, planner=planner),
        P.Pipe('lin100, Acc50', 'lin100', 'direct', 50, 2840, planner=planner),
        P.Pipe('lin100, Acc254', 'lin100', 'direct', 254, 2840, planner=planner),
        P.Pipe('cubic100, Acc254', 'cubic100', 'direct', 254, 2840, planner=planner),
        P.Pipe('naive switch (w=1) + lin100, Acc254', 'lin100', 'direct', 254, 2840, join='latest', planner=planner),
        P.Pipe('E1: lin100 + board tracker, Acc254', 'lin100', 'track', 254, 2840, lim=L, planner=planner),
        P.Pipe('E1: lin100 + board tracker, Acc50', 'lin100', 'track', 50, 2840, lim=L, planner=planner),
        P.Pipe('E2: 30Hz rows + board interp + tracker, Acc254', 'direct30', 'track', 254, 2840, lim=L,
               planner=planner),
        P.Pipe('xfade + lin100 + tracker, Acc254', 'lin100', 'track', 254, 2840, join='xfade', lim=L,
               planner=planner),
        P.Pipe('E2: 30Hz rows + board interp + tracker, Acc150', 'direct30', 'track', 150, 2840, lim=L,
               planner=planner),
        P.Pipe('E2-ref: 30Hz rows + board interp + Ruckig, Acc254', 'direct30', 'ruckig', 254, 2840, lim=L,
               planner=planner),
    ]


def te_pipes(planner):
    L = LIM
    return [
        P.Pipe('TE local: direct 30Hz, Acc50', 'direct30', 'direct', 50, 2840, planner=planner),
        P.Pipe('TE local: direct 30Hz, Acc254', 'direct30', 'direct', 254, 0, planner=planner),
        P.Pipe('TE local + E2 tracker, Acc254', 'direct30', 'track', 254, 2840, lim=L, planner=planner),
    ]


def tele_pipes(planner):
    L = LIM
    return [
        P.Pipe('T-C: relay 100Hz direct, Acc50 (spec B TELEOP)', 'relay', 'direct', 50, 2840, planner=planner),
        P.Pipe('T-LR: relay 100Hz direct, Acc254', 'relay', 'direct', 254, 0, planner=planner),
        P.Pipe('T-E: relay 100Hz + board tracker (vff diff), Acc254', 'relay', 'track', 254, 2840, lim=L,
               vff='diff', planner=planner),
        P.Pipe('T-E: relay 100Hz + board tracker (vff diff), Acc50', 'relay', 'track', 50, 2840, lim=L,
               vff='diff', planner=planner),
        P.Pipe('T-E: relay 100Hz + board tracker (vff diff), Acc150', 'relay', 'track', 150, 2840, lim=L,
               vff='diff', planner=planner),
    ]


SCENARIOS = {
    'normal': P.Scenario('normal', rtt_med=0.30, rtt_sig=0.30),
    'slow': P.Scenario('slow', rtt_med=0.70, rtt_sig=0.25),
    'late+stall': P.Scenario('late+stall', rtt_med=0.30, rtt_sig=0.30, spikes=((6, 2.5),),
                             relay_stalls=((4.0, 0.25),), stalls=((7.0, 0.5),)),
    'far-start': P.Scenario('far-start', rtt_med=0.30, rtt_sig=0.30,
                            start_offset=np.array([0.0, -0.5, 0.4, 0.0, 0.3]) / TICK),
}

PAIRS = {   # inference pipeline -> the teleop pipeline that runs the same board+servo path
    'C: direct 30Hz, Acc50 (spec C/Q10)': 'T-C: relay 100Hz direct, Acc50 (spec B TELEOP)',
    'LR: direct 30Hz, Acc254/max speed': 'T-LR: relay 100Hz direct, Acc254',
    'lin100, Acc50': 'T-C: relay 100Hz direct, Acc50 (spec B TELEOP)',
    'lin100, Acc254': 'T-LR: relay 100Hz direct, Acc254',
    'E1: lin100 + board tracker, Acc254': 'T-E: relay 100Hz + board tracker (vff diff), Acc254',
    'E1: lin100 + board tracker, Acc50': 'T-E: relay 100Hz + board tracker (vff diff), Acc50',
    'E2: 30Hz rows + board interp + tracker, Acc254': 'T-E: relay 100Hz + board tracker (vff diff), Acc254',
    'E2: 30Hz rows + board interp + tracker, Acc150': 'T-E: relay 100Hz + board tracker (vff diff), Acc150',
}


def consistency(inf, tel):
    """Train = run: the follower under inference (perfect policy) against the follower under teleop of the
    same demonstration, aligned by demonstration time (row e <-> e/30 s), and the two action - state gaps."""
    ex = inf['executed']
    if len(ex) < 10:
        return {}
    t_rows = np.array([e[0] for e in ex], float)
    e_idx = np.array([e[1] for e in ex], float)
    t = inf['t']
    sel = (t >= t_rows[0]) & (t <= t_rows[-1])
    tau = np.interp(t[sel], t_rows, e_idx) / 30.0                      # demonstration time of each inf ms
    tel_th = np.array([np.interp(tau * 1000.0, tel['t'], tel['th'][:, j]) for j in range(5)]).T
    d = (inf['th'][sel] - tel_th) * TICK
    # hold-free part only: rows advancing at ~30 Hz
    rate = np.gradient(np.interp(t[sel], t_rows, e_idx), t[sel] / 1000.0)
    steady = np.abs(rate - 30.0) < 3.0
    return {'inf_vs_tele_rms_mrad': float(np.sqrt(np.mean(d[steady] ** 2)) * 1000),
            'inf_vs_tele_p99_mrad': float(np.percentile(np.abs(d[steady]), 99) * 1000)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('so100'); ap.add_argument('act'); ap.add_argument('out')
    ap.add_argument('--servo', default='nominal'); ap.add_argument('--planner', default='vc')
    ap.add_argument('--episodes', type=int, default=6); ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--scenarios', default='normal,slow,late+stall,far-start')
    ap.add_argument('--act-streams', type=int, default=8)
    args = ap.parse_args()
    skw = SERVOS[args.servo]
    eps = W.so100_episodes(args.so100, eps=list(range(args.episodes)))
    acts, meta = W.act_streams(args.act)
    acts = acts[:args.act_streams]
    report = {'args': vars(args), 'servo': {k: float(v) for k, v in skw.items()}, 'act_meta': meta, 'rows': []}
    t0 = time.time()
    # ---------------------------------------------------------------- teleop (per SO-100 episode)
    tele = {}
    for ep_i, ep in enumerate(eps):
        src = P.Leader(ep['action'])
        for pp in tele_pipes(args.planner):
            out = P.run(pp, src, P.Scenario('tele', relay_stalls=()), 'tele', args.seed + ep_i, servo_kw=skw)
            res = M.summarize(out, lambda ts, f=src.f, te=src.t_end: f(np.minimum(ts, te)),
                              0.2, src.t_end)
            res.update({'kind': 'teleop', 'pipe': pp.name, 'src': ep['name'], 'scenario': 'tele'})
            report['rows'].append(res)
            tele[(pp.name, ep['name'])] = out
        print(f'teleop {ep["name"]} {time.time() - t0:.0f}s', file=sys.stderr, flush=True)
    # ---------------------------------------------------------------- perfect policy + ACT chunks
    for scn in args.scenarios.split(','):
        sc = SCENARIOS[scn]
        jobs = [('perfect', ep['name'], P.PerfectPolicy(ep['action'])) for ep in eps]
        jobs += [('act', s['name'], P.ActPolicy(s)) for s in acts]
        for ji, (kind, name, src) in enumerate(jobs):
            for pp in pipes(args.planner):
                out = P.run(pp, src, sc, 'infer', args.seed + 100 + ji, servo_kw=skw)
                if len(out['executed']) < 30:
                    report['rows'].append({'kind': kind, 'pipe': pp.name, 'src': name, 'scenario': scn,
                                           'error': 'too few rows', 'ends': out['ends']})
                    continue
                ref, ta, tb = M.intended_from_rows(out['executed'])
                res = M.summarize(out, ref, ta, tb)
                res.update(M.join_spikes(out))
                res.update({'kind': kind, 'pipe': pp.name, 'src': name, 'scenario': scn,
                            'ends': out['ends'], 'counters': out['counters'],
                            'rows_executed': len(out['executed'])})
                if kind == 'perfect' and pp.name in PAIRS:
                    tl = tele.get((PAIRS[pp.name], name))
                    if tl is not None:
                        res.update(consistency(out, tl))
                        res['pair'] = PAIRS[pp.name]
                report['rows'].append(res)
            print(f'{scn} {kind} {name} {time.time() - t0:.0f}s', file=sys.stderr, flush=True)
    # ---------------------------------------------------------------- temporal ensembling (local, no latency)
    for si, s in enumerate(acts):
        src = P.TEPolicy(s)
        for pp in te_pipes(args.planner):
            out = P.run(pp, src, P.Scenario('te'), 'te', args.seed + 300 + si, servo_kw=skw)
            ref, ta, tb = M.intended_from_rows(out['executed'])
            res = M.summarize(out, ref, ta, tb)
            res.update({'kind': 'act-te', 'pipe': pp.name, 'src': s['name'], 'scenario': 'local-te',
                        'rows_executed': len(out['executed'])})
            report['rows'].append(res)
    report['secs'] = round(time.time() - t0, 1)
    json.dump(report, open(args.out, 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
