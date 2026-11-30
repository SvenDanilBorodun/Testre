"""Critic probe 4: more rates for S / G / B3 (60 Hz at 30 fps, 26 Hz at 25 fps, 30.5 Hz at 30 fps,
the second camera of a 2-camera rig), 8 seeds x 40 s."""
import copy, random, statistics as st
import cw as W
DUR = 40.0
CASES = [('60 Hz cam at 30 fps', 30.0, {'c0': 60.0}, 'c0'), ('26 Hz cam at 25 fps', 25.0, {'c0': 26.0}, 'c0'),
         ('30.5 Hz cam at 30 fps (fast drift)', 30.0, {'c0': 30.5}, 'c0'),
         ('2 cams 30/29.97: the SECOND camera', 30.0, {'c0': 30.0, 'c1': 29.97}, 'c1'),
         ('2 cams 30 Hz fixed half-period apart: c1', 30.0, {'c0': 30.0, 'c1': 30.0}, 'c1')]
for name, fps, cams_hz, cam in CASES:
    names = list(cams_hz)
    pool = {k: [] for k in ('S', 'G', 'B3', 'I')}; al = {k: [] for k in pool}; arm = {k: [] for k in ('S', 'G', 'B3')}
    for seed in range(8):
        rng = random.Random(7000 + seed)
        cams = {}
        for j, (n, hz) in enumerate(cams_hz.items()):
            if 'fixed half-period' in name:
                cams[n] = W.make_camera(rng, DUR, 30.0, phase=(0.004 + j * (1 / 60.0)))
            else:
                cams[n] = W.make_camera(rng, DUR, hz * (1 + rng.uniform(-0.002, 0.002)))
        fol = W.make_joints(rng, DUR); lea = W.make_joints(rng, DUR, stamped=False)
        streams = (cams, fol, lea)
        for key, mk in (('S', lambda: W.ct.SlotSampler(fps, names)), ('G', lambda: W.GridSampler(fps, names)),
                        ('B3', lambda: W.B3Sampler(fps, names))):
            rows = W.run_recorder(W.Feed(*copy.deepcopy(streams)), mk(), fps, DUR, random.Random(seed))
            pool[key] += W.age_list(rows, cam); al[key].append(W.alias_stats(rows, cam, cams_hz[cam], fps)); arm[key].append(W.arm_stats(rows, fps))
        c2, f2, _ = copy.deepcopy(streams)
        rows = W.run_inference_newest(W.Feed(c2, f2, None), fps, DUR, random.Random(seed + 77))
        pool['I'] += W.age_list(rows, cam); al['I'].append(W.alias_stats(rows, cam, cams_hz[cam], fps))
    print(f'\n=== {name}')
    mi = st.mean(pool['I'])
    for key in ('S', 'G', 'B3', 'I'):
        line = (f'  {key:3s} age mean {st.mean(pool[key]):6.1f} sd {st.pstdev(pool[key]):5.1f} | excess rep+skip {st.mean(x["excess_%"] for x in al[key]):6.2f} %'
                f' | 1 s windows >=20 % aliased {st.mean(x["bad_1s_windows_%"] for x in al[key]):5.1f} %')
        if key != 'I':
            line += (f' | arm dup {st.mean(x["state_dup_%"] for x in arm[key]):5.2f} % | mismatch vs INF dmean {mi - st.mean(pool[key]):+6.1f} W1 {W.w1(pool[key], pool["I"]):5.1f} ms')
        print(line)
