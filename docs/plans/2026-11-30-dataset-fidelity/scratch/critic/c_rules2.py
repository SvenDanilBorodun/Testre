"""Critic probe 2 (adversarial cases for PROPOSAL §6 O3's key min(arrival, t + median delay)):
 (a) pairwise-bursty delivery (two frames handed over back-to-back every other period);
 (b) the transient after a backward camera-clock step: frames whose image is NEWER than any
     image inference could have had at that instant;
 (c) the REAL TakeIntegrity fed GridSampler decisions: C5's excess-repeat warning with
     step = 1 (as specified) when the camera runs at 2 x fps and drops 10 % of its frames."""
import copy, random, statistics as st
import cw as W

FPS, DUR = 30.0, 40.0


def burst_pairs(frames, hold):
    """Every second frame's server arrival is held back until its successor's (a pair burst)."""
    for a, b in zip(frames[0::2], frames[1::2]):
        a['r'] = max(a['r'], b['r'] - hold)
    frames.sort(key=lambda x: x['r'])
    pr = -1.0
    for f in frames:
        f['r'] = max(f['r'], pr + 1e-4); pr = f['r']


print('(a) pairwise bursts: the first frame of each pair is delivered `gap` before the second')
for gap in (None, 0.020, 0.002):
    pool = {'G': [], 'I': []}; al = []
    ds = []
    for seed in range(8):
        rng = random.Random(900 + seed)
        cam = W.make_camera(rng, DUR, 30.0 * (1 + rng.uniform(-0.002, 0.002)))
        if gap is not None:
            burst_pairs(cam, gap)
        fol = W.make_joints(rng, DUR); lea = W.make_joints(rng, DUR, stamped=False)
        streams = ({'c0': cam}, fol, lea)
        f = W.Feed(*copy.deepcopy(streams))
        rows = W.run_recorder(f, W.GridSampler(FPS, ['c0']), FPS, DUR, random.Random(seed))
        pool['G'] += W.age_list(rows, 'c0'); al.append(W.alias_stats(rows, 'c0', 30.0, FPS))
        snap = f.snaps()[0]['c0']
        ds.append(W.cam_delay(snap, snap[-1][2]))
        c2, f2, _ = copy.deepcopy(streams)
        rows = W.run_inference_newest(W.Feed(c2, f2, None), FPS, DUR, random.Random(seed + 77))
        pool['I'] += W.age_list(rows, 'c0')
    print(f'  gap {gap}: REC grid age mean {st.mean(pool["G"]):6.1f} sd {st.pstdev(pool["G"]):5.1f} | INF age mean {st.mean(pool["I"]):6.1f} sd {st.pstdev(pool["I"]):5.1f}'
          f' | mismatch dmean {st.mean(pool["I"]) - st.mean(pool["G"]):+6.1f} W1 {W.w1(pool["G"], pool["I"]):5.1f} ms'
          f' | median delay d_c per seed (ms): {[round(1000 * d, 1) for d in ds]} | rec excess rep+skip {st.mean(x["excess_%"] for x in al):5.2f} %')

print('\n(b) camera clock steps -0.2 s at t = 20 s (1 cam 30 Hz): recorded frames whose image is newer than')
print('    the newest image that had ARRIVED at the slot instant g (inference at g could not have had it)')
for name, mk in (('SlotSampler', lambda: W.ct.SlotSampler(FPS, ['c0'])), ('GridSampler', lambda: W.GridSampler(FPS, ['c0'])),
                 ('B3', lambda: W.B3Sampler(FPS, ['c0']))):
    fut_n, fut_ms, n_after, span = [], [], [], []
    for seed in range(8):
        rng = random.Random(1200 + seed)
        cam = W.make_camera(rng, DUR, 30.0 * (1 + rng.uniform(-0.002, 0.002)), steps=((20.0, -0.2),))
        fol = W.make_joints(rng, DUR); lea = W.make_joints(rng, DUR, stamped=False)
        rows = W.run_recorder(W.Feed({'c0': copy.deepcopy(cam)}, fol, lea), mk(), FPS, DUR, random.Random(seed))
        after = [r for r in rows if 19.5 <= r['g'] <= 26.0]
        fut = [1000 * (r['img_arr']['c0'] - r['g']) for r in after if r['img_arr']['c0'] > r['g'] + 0.012]
        base = [r for r in rows if 5.0 <= r['g'] <= 19.0 and r['img_arr']['c0'] > r['g'] + 0.012]
        fut_n.append(len(fut)); fut_ms.append(max(fut) if fut else 0.0); n_after.append(len(base))
        ts = [r['g'] for r in after if r['img_arr']['c0'] > r['g'] + 0.012]
        span.append((max(ts) - min(ts)) if ts else 0.0)
    print(f'  {name:12s}: frames with an image that arrived > 12 ms AFTER its slot instant, in the 6.5 s around the step: mean {st.mean(fut_n):5.1f}'
          f' (same test over 14 s before the step: {st.mean(n_after):5.1f}); worst lead {max(fut_ms):5.0f} ms; affected span {st.mean(span):4.2f} s')

print('\n(c) REAL TakeIntegrity, 10 s take, camera at 60 Hz recorded at 30 fps; the camera repeats 10 % of its frames')
for step_rule in ('step=1 (proposal)', 'step=round(rate/fps)'):
    out = []
    for seed in range(6):
        rng = random.Random(77 + seed)
        cam = W.make_camera(rng, 14.0, 60.0)
        # a camera that hands the SAME picture twice 10 % of the time (frozen sensor frames)
        for i in range(1, len(cam)):
            if rng.random() < 0.10:
                cam[i]['i'] = cam[i - 1]['i']; cam[i]['dup'] = True
        fol = W.make_joints(rng, 14.0); lea = W.make_joints(rng, 14.0, stamped=False)
        feed = W.Feed({'c0': cam}, fol, lea)
        smp = W.GridSampler(FPS, ['c0'])
        ti = W.ct.TakeIntegrity(['c0'], FPS)
        ti.reset(start_mono=2.0)
        last_pic = None
        seqmap = {}
        for now in W.ticks(random.Random(seed), FPS, 13.0, 0.002):
            feed.advance(now)
            for d in smp.decide_due(now, *feed.snaps()):
                if d['g'] < 2.0 or ti.frames >= 300:
                    continue
                it = d['cams']['c0']
                step = 1 if step_rule.startswith('step=1') else 2
                dec = {'k': 0, 'g': d['g'], 'r': d['g'], 'fol': d['fol'], 'lea': d['lea'], 'gaps': {},
                       'cams': {'c0': {'item': it, 'repeat': False, 'skip': 0, 'locked': False, 'rate': 60.0, 'step': step}},
                       'timed_out': False, 'late': False, 'decided_at': now, 'lost_before': []}
                ti.add(dec)
        out.append((ti.frames, ti.repeats['c0'], ti.skips['c0'], round(ti.excess_repeats('c0'), 1), bool(ti.warning_de(1))))
    print(f'  {step_rule:22s}: (frames, repeats, skips, excess, warning) per seed: {out}')
