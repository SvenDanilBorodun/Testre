"""Critic probe 5: repeat+skip aliasing and train/inference mismatch as a function of
(i) STAMP noise (delivery jitter fixed) and (ii) DELIVERY jitter (stamps exact). 1 cam 30 Hz +-0.2 %,
6 seeds x 40 s. S = real SlotSampler, G = proposal's GridSampler, B3 = critic's alternative."""
import copy, random, statistics as st
import cw as W
FPS, DUR = 30.0, 40.0
def run(cam_kw):
    pool = {k: [] for k in ('S', 'G', 'B3', 'I')}; al = {k: [] for k in ('S', 'G', 'B3')}
    for seed in range(6):
        rng = random.Random(9000 + seed)
        cams = {'c0': W.make_camera(rng, DUR, 30.0 * (1 + rng.uniform(-0.002, 0.002)), **cam_kw)}
        fol = W.make_joints(rng, DUR); lea = W.make_joints(rng, DUR, stamped=False)
        for key, mk in (('S', lambda: W.ct.SlotSampler(FPS, ['c0'])), ('G', lambda: W.GridSampler(FPS, ['c0'])), ('B3', lambda: W.B3Sampler(FPS, ['c0']))):
            rows = W.run_recorder(W.Feed(copy.deepcopy(cams), fol, lea), mk(), FPS, DUR, random.Random(seed))
            pool[key] += W.age_list(rows, 'c0'); al[key].append(W.alias_stats(rows, 'c0', 30.0, FPS))
        rows = W.run_inference_newest(W.Feed(copy.deepcopy(cams), fol, None), FPS, DUR, random.Random(seed + 77))
        pool['I'] += W.age_list(rows, 'c0')
    return '  '.join(f'{k}: alias {st.mean(x["excess_%"] for x in al[k]):5.2f} % (1 s win>=20 %: {st.mean(x["bad_1s_windows_%"] for x in al[k]):4.1f} %) W1 {W.w1(pool[k], pool["I"]):4.1f} ms' for k in ('S', 'G', 'B3'))
print('(i) stamp noise SD (ms), delivery: return SD 1.5 ms, transport tail 3 ms')
for n in (0, 2, 4, 6, 8, 12):
    print(f'  {n:4.1f}: {run({"noise": n / 1000})}')
print('(ii) delivery jitter: transport tail mean (ms), stamps exact')
for t in (0.5, 1.5, 3, 6, 12):
    print(f'  {t:4.1f}: {run({"xport_tail": t / 1000})}')
