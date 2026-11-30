"""Probe: train/inference consistency and dataset timing of the observation rules.

For every scenario and seed the SAME raw streams are turned into
  record:    S  = today's SlotSampler (real class)
             Ut = the proposed ONE rule, cameras by mapped t
             Ua = the ONE rule, cameras by arrival
  inference: It = today's tick (F65 pair + latest follower)
             Io = the ONE rule at the tick
             Ii = sampler convention at inference (state at the newest image's time)
and the pairs (S,It) today, (Ut,Io) and (Ua,Io) proposed, (S,Ii) alternative B are compared on
img_age_vs_state = state time - image content time (ms): mean shift and 1-Wasserstein.
"""
import copy
import random
import sys

import world as W

FPS = 30.0
DUR = 40.0
SEEDS = int(sys.argv[1]) if len(sys.argv) > 1 else 8


def scen(name, cams, *, q=0.0, noise=0.0, stall=None, steps=(), pipe=0.060):
    return {'name': name, 'cams': cams, 'q': q, 'noise': noise, 'stall': stall, 'steps': steps,
            'pipe': pipe}


SCENARIOS = [
    scen('1 cam 30 Hz, exact stamps (Pi-like)', {'c0': 30.0}),
    scen('1 cam 29.97 Hz', {'c0': 29.97}),
    scen('2 cams 30 / 29.97 Hz', {'c0': 30.0, 'c1': 29.97}),
    scen('1 cam 30 Hz, stamps quantised 1 ms (Win, timeBeginPeriod honoured)', {'c0': 30.0}, q=0.001),
    scen('1 cam 30 Hz, stamps quantised 15.625 ms (Win, default tick)', {'c0': 30.0}, q=0.015625),
    scen('2 cams 30/29.97, stamps quantised 15.625 ms', {'c0': 30.0, 'c1': 29.97}, q=0.015625),
    scen('2 cams 30/29.97, stamps quantised 1 ms', {'c0': 30.0, 'c1': 29.97}, q=0.001),
    scen('1 cam 30 Hz, stamp noise SD 8 ms', {'c0': 30.0}, noise=0.008),
    scen('1 cam 25 Hz at 30 fps (slow camera)', {'c0': 25.0}),
    scen('1 cam 15 Hz at 30 fps (dark room)', {'c0': 15.0}),
    scen('1 cam 30 Hz, 300 ms server stall at 20 s', {'c0': 30.0}, stall=(20.0, 20.3)),
    scen('1 cam 30 Hz, camera clock steps -0.2 s at 20 s', {'c0': 30.0}, steps=((20.0, -0.2),)),
]


def make(sc, seed):
    rng = random.Random(seed)
    cams = {n: W.camera(rng, DUR, hz * (1 + rng.uniform(-0.002, 0.002)), q_stamp=sc['q'], stamp_noise_sd=sc['noise'], steps=sc['steps'],
                        pipe=sc['pipe'])
            for n, hz in sc['cams'].items()}
    fol = W.joints(rng, DUR, stamped=True)
    lea = W.joints(rng, DUR, stamped=False)
    if sc['stall']:
        a, b = sc['stall']
        for fr in cams.values():
            W.stall(fr, a, b)
        W.stall(fol, a, b)
        W.stall(lea, a, b)
    return cams, fol, lea


def fresh(streams, with_leader=True):
    cams, fol, lea = copy.deepcopy(streams)
    return W.Server(cams, fol, lea if with_leader else None)


def pooled(rule_rows, keyname):
    out = []
    for rows in rule_rows:
        f = W.facts(rows, FPS, CAMHZ)
        out.append(f)
    return out


for sc in SCENARIOS:
    CAMHZ = sc['cams']
    res = {k: [] for k in ('S', 'Ut', 'Ua', 'Um', 'Un', 'It', 'Io', 'Ii')}
    for seed in range(SEEDS):
        streams = make(sc, 1000 + seed)
        stall_ticks = sc['stall']
        rows, _ = W.rule_slot_sampler_run(fresh(streams), FPS, DUR, random.Random(seed), stall_ticks=stall_ticks)
        res['S'].append(W.facts(rows, FPS, CAMHZ))
        res['Ut'].append(W.facts(W.rule_one_run(fresh(streams), FPS, DUR, random.Random(seed), key='t',
                                                stall_ticks=stall_ticks), FPS, CAMHZ))
        res['Ua'].append(W.facts(W.rule_one_run(fresh(streams), FPS, DUR, random.Random(seed), key='arr',
                                                stall_ticks=stall_ticks), FPS, CAMHZ))
        res['Um'].append(W.facts(W.rule_one_run(fresh(streams), FPS, DUR, random.Random(seed), key='med',
                                                stall_ticks=stall_ticks), FPS, CAMHZ))
        res['Un'].append(W.facts(W.rule_one_run(fresh(streams), FPS, DUR, random.Random(seed), key='min',
                                                stall_ticks=stall_ticks), FPS, CAMHZ))
        res['It'].append(W.facts(W.rule_inference_today(fresh(streams, False), FPS, DUR, random.Random(seed + 77), stall=stall_ticks),
                                 FPS, CAMHZ))
        res['Io'].append(W.facts(W.rule_inference_one(fresh(streams, False), FPS, DUR, random.Random(seed + 77), stall=stall_ticks),
                                 FPS, CAMHZ))
        res['Ii'].append(W.facts(W.rule_inference_imagetime(fresh(streams, False), FPS, DUR,
                                                            random.Random(seed + 77), stall=stall_ticks), FPS, CAMHZ))
    print(f'\n=== {sc["name"]}  ({SEEDS} seeds x {DUR:.0f} s, fps {FPS:.0f})')
    pool = {k: [x for f in v for x in f['img_age_list']] for k, v in res.items()}
    for k, label in (('S', 'REC today: slot sampler'), ('Ut', 'REC one rule (t)'), ('Ua', 'REC one rule (arrival)'), ('Um', 'REC one rule (t+median d)'), ('Un', 'REC one fn min(arr,t+d)'),
                     ('It', 'INF today: F65 + latest'), ('Io', 'INF one rule'), ('Ii', 'INF state@image time')):
        d = pool[k]
        m = sum(d) / len(d)
        sd = (sum((x - m) ** 2 for x in d) / len(d)) ** 0.5
        extra = ''
        f0 = res[k][0]
        def avg(key, i=None):
            vals = [f[key] if i is None else f[key][i] for f in res[k] if key in f]
            return sum(vals) / len(vals) if vals else float('nan')
        def mx(key, i=None):
            vals = [f[key] if i is None else f[key][i] for f in res[k] if key in f]
            return max(vals) if vals else float('nan')
        cams_ex = ' '.join(f'{c}:{avg(c + "_excess_rep_skip_%"):5.2f}%(max {mx(c + "_excess_rep_skip_%"):5.2f})'
                           for c in CAMHZ)
        if 'action_dup_%' in f0:
            extra = (f' | act dup {avg("action_dup_%"):5.2f}% grid-err sd {avg("action_grid_err_ms", 0):5.2f} '
                     f'max {mx("action_grid_err_ms", 1):6.1f} ms | act-state {avg("action_minus_state_ms", 0):5.1f} ms')
        if 'cam_spread_ms' in f0:
            extra += f' | spread mean {avg("cam_spread_ms", 0):5.1f} p95 {avg("cam_spread_ms", 1):5.1f} max {mx("cam_spread_ms", 2):6.1f}'
        print(f'  {label:26s} img-age {m:6.1f} sd {sd:5.1f} p95 {W.pct(d, 95):6.1f} max {max(d):6.1f} | '
              f'excess rep+skip {cams_ex} | state dup {avg("state_dup_%"):5.2f}%{extra}')
    for a, b, label in (('S', 'It', 'TODAY     (S  vs It)'), ('Ut', 'Io', 'ONE RULE t (Ut vs Io)'),
                        ('Ua', 'Io', 'ONE RULE a (Ua vs Io)'), ('Um', 'Io', 'ONE RULE m (Um vs Io)'), ('Un', 'Io', 'ONE FN  min(Un vs Io)'), ('S', 'Ii', 'ALT-B     (S  vs Ii)')):
        ma = sum(pool[a]) / len(pool[a])
        mb = sum(pool[b]) / len(pool[b])
        print(f'  mismatch {label}: mean shift {mb - ma:+6.1f} ms   W1 {W.w1(pool[a], pool[b]):5.1f} ms')
