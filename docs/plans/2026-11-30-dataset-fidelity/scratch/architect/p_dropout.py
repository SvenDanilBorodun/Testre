"""Probe: claim 6b — a 0.1-0.5 s camera dropout (frames never sent) leaves extra repeat/skip
pairs after the dropout in today's sampler. Same streams through the real SlotSampler and the
proposed one rule (cameras keyed by t + median delivery delay)."""
import copy
import random

import world as W

FPS, DUR = 30.0, 40.0


def excess_after(rows, t_from, hz):
    rows = [r for r in rows if r['g'] >= t_from]
    idx = [r['img_i']['c0'] for r in rows]
    steps = [b - a for a, b in zip(idx, idx[1:])]
    rep = sum(1 for s in steps if s <= 0)
    skp = sum(s - 1 for s in steps if s > 1)
    honest = (len(idx) - 1) * abs(1 - hz / FPS)
    return rep + skp - honest


for gap in (0.0, 0.1, 0.2, 0.3, 0.5):
    tot_s = tot_u = 0.0
    n = 12
    for seed in range(n):
        rng = random.Random(500 + seed)
        hz = 30.0 * (1 + rng.uniform(-0.002, 0.002))
        cam = W.camera(rng, DUR, hz)
        cam = [f for f in cam if not (20.0 <= f['e'] < 20.0 + gap)]
        fol, lea = W.joints(rng, DUR), W.joints(rng, DUR, stamped=False)
        streams = ({'c0': cam}, fol, lea)
        rows, _ = W.rule_slot_sampler_run(W.Server(*copy.deepcopy(streams)), FPS, DUR, random.Random(seed))
        tot_s += excess_after(rows, 20.0 + gap + 0.5, hz)          # after the dropout, excluding it
        rows = W.rule_one_run(W.Server(*copy.deepcopy(streams)), FPS, DUR, random.Random(seed), key='med')
        tot_u += excess_after(rows, 20.0 + gap + 0.5, hz)
    print(f'dropout {gap:.1f} s: excess repeat+skip frames AFTER it (per take, mean of {n}): '
          f'sampler {tot_s / n:6.2f}   one rule {tot_u / n:6.2f}')
