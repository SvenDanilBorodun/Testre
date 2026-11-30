"""Critic probe 1: the proposal's headline observation numbers, re-derived with an independent
world + my own implementation of PROPOSAL §6 (GridSampler / observation_at), against the REAL
SlotSampler; plus the alternative B3 (phase-locked image at or before g, arm data at g)."""
import copy, random, sys
import statistics as st
import cw as W

FPS, DUR = 30.0, 40.0
SEEDS = int(sys.argv[1]) if len(sys.argv) > 1 else 8


def scen(name, cams, **kw):
    d = {'name': name, 'cams': cams, 'stall': None, 'cam_kw': {}}
    d.update(kw)
    return d


SC = [
    scen('1 cam 30 Hz, exact stamps', {'c0': 30.0}),
    scen('2 cams 30/29.97', {'c0': 30.0, 'c1': 29.97}),
    scen('1 cam 30 Hz, stamps q=15.625 ms', {'c0': 30.0}, cam_kw={'q': 0.015625}),
    scen('2 cams, stamps q=15.625 ms', {'c0': 30.0, 'c1': 29.97}, cam_kw={'q': 0.015625}),
    scen('1 cam 30 Hz, stamp noise 8 ms', {'c0': 30.0}, cam_kw={'noise': 0.008}),
    scen('1 cam 30 Hz, stamp 0 (unstamped)', {'c0': 30.0}, cam_kw={'stamp_zero': True}),
    scen('1 cam 25 Hz', {'c0': 25.0}),
    scen('1 cam 15 Hz', {'c0': 15.0}),
    scen('1 cam 30 Hz, 300 ms stall', {'c0': 30.0}, stall=(20.0, 20.3)),
    scen('1 cam 30 Hz, clock step -0.2 s', {'c0': 30.0}, cam_kw={'steps': ((20.0, -0.2),)}),
    scen('1 cam 30 Hz, transport jitter x3 (tail 9 ms)', {'c0': 30.0}, cam_kw={'xport_tail': 0.009}),
    scen('1 cam 30 Hz, low jitter (ret 0.3, tail 0.5 ms)', {'c0': 30.0},
         cam_kw={'ret_sd': 0.0003, 'ret_tail': 0.0001, 'xport_tail': 0.0005}),
]


def make(sc, seed):
    rng = random.Random(seed)
    cams = {n: W.make_camera(rng, DUR, hz * (1 + rng.uniform(-0.002, 0.002)), **sc['cam_kw'])
            for n, hz in sc['cams'].items()}
    fol = W.make_joints(rng, DUR, stamped=True)
    lea = W.make_joints(rng, DUR, stamped=False)
    if sc['stall']:
        for fr in cams.values():
            W.apply_stall(fr, *sc['stall'])
        W.apply_stall(fol, *sc['stall'])
        W.apply_stall(lea, *sc['stall'])
    return cams, fol, lea


def feed(streams, leader=True):
    cams, fol, lea = copy.deepcopy(streams)
    return W.Feed(cams, fol, lea if leader else None)


for sc in SC:
    names = list(sc['cams'])
    c0 = names[0]
    pool = {k: [] for k in ('S', 'G', 'B3', 'I')}
    al = {k: [] for k in ('S', 'G', 'B3', 'I')}
    arm = {k: [] for k in ('S', 'G', 'B3')}
    late = {k: [] for k in ('S', 'G', 'B3')}
    lost = {k: 0 for k in ('S', 'G', 'B3')}
    for seed in range(SEEDS):
        streams = make(sc, 4000 + seed)
        for key, mk in (('S', lambda: W.ct.SlotSampler(FPS, names)),
                        ('G', lambda: W.GridSampler(FPS, names)),
                        ('B3', lambda: W.B3Sampler(FPS, names))):
            smp = mk()
            rows = W.run_recorder(feed(streams), smp, FPS, DUR, random.Random(seed), stall=sc['stall'])
            pool[key] += W.age_list(rows, c0)
            al[key].append(W.alias_stats(rows, c0, sc['cams'][c0], FPS))
            arm[key].append(W.arm_stats(rows, FPS))
            late[key] += [1000 * (r['decided_at'] - r['g']) for r in rows[30:]]
            lost[key] += smp.lost
        rows = W.run_inference_newest(feed(streams, False), FPS, DUR, random.Random(seed + 77), stall=sc['stall'])
        pool['I'] += W.age_list(rows, c0)
        al['I'].append(W.alias_stats(rows, c0, sc['cams'][c0], FPS))
    print(f'\n=== {sc["name"]} ({SEEDS} seeds x {DUR:.0f} s)')
    mi = st.mean(pool['I'])
    for key, label in (('S', 'REC SlotSampler (today)'), ('G', 'REC GridSampler (proposal)'),
                       ('B3', 'REC B3 (critic alt)'), ('I', 'INF newest (WP-2)')):
        a = al[key]
        line = (f'  {label:27s} age mean {st.mean(pool[key]):6.1f} sd {st.pstdev(pool[key]):5.1f} max {max(pool[key]):6.1f}'
                f' | excess rep+skip {st.mean(x["excess_%"] for x in a):6.2f}% (max seed {max(x["excess_%"] for x in a):5.2f})'
                f' worst 1 s {max(x["worst_1s_%"] for x in a):5.1f}% | 1 s windows >=20% aliased: {st.mean(x["bad_1s_windows_%"] for x in a):5.1f}%')
        if key != 'I':
            r = arm[key]
            line += (f' | arm dup st {st.mean(x["state_dup_%"] for x in r):5.2f}% ac {st.mean(x.get("action_dup_%", 0) for x in r):5.2f}%'
                     f' grid sd {st.mean(x.get("action_grid_sd_ms", 0) for x in r):5.2f} ms'
                     f' | mismatch vs INF: dmean {mi - st.mean(pool[key]):+6.1f} W1 {W.w1(pool[key], pool["I"]):5.1f} ms'
                     f' | decide lag p50 {W.pct(late[key], 50):5.1f} p95 {W.pct(late[key], 95):5.1f} ms lost {lost[key]}')
        print(line)
