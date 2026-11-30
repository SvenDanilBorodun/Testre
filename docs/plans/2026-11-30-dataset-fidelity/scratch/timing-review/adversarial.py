"""Adversarial inputs against the REAL SlotSampler / ClockMap. Invariants checked on every decision:
 I1 slot index strictly increasing, g = t0 + k/fps
 I2 R non-decreasing
 I3 every chosen camera/state/action item had ARRIVED by decided_at, and chosen t <= g + 1.25/fps + eps
 I4 state.t <= R and leader.t <= R (after back-dating)
 I5 per camera, chosen seq never goes backwards
 I6 camera chosen frame's TRUE content time never in the future of the slot by more than 1.25T+pipeline
Reports repeats/skips/timeline error/image-state skew drift vs the clean baseline.
"""
import math
import random
import statistics as st
import sys
from sim_lib import *

FPS = 30.0
T = 1 / FPS
TAKE0 = 2.0
DUR = 14.0
SKEW0 = None


def check(dec, cams, fol, lea, tag):
    bad = []
    last_k = -1
    last_r = -1e18
    last_seq = {}
    t0 = None
    for d in dec:
        if d['k'] <= last_k:
            bad.append(('I1 k not increasing', d['k']))
        last_k = d['k']
        if d['r'] < last_r - 1e-12:
            bad.append(('I2 R went back', d['k'], d['r'] - last_r))
        last_r = d['r']
        for n, v in d['cams'].items():
            seq, arr, t, msg = v['item']
            if arr > d['decided_at'] + 1e-9:
                bad.append(('I3 future arrival', n, d['k']))
            if t > d['g'] + 1.25 * T + 1e-6:
                bad.append(('I3b chosen t beyond g+1.25T', n, d['k'], round(t - d['g'], 4)))
            if n in last_seq and seq < last_seq[n]:
                bad.append(('I5 seq backwards', n, d['k']))
            last_seq[n] = max(seq, last_seq.get(n, 0))
        if d['fol'][2] > d['r'] + 1e-9:
            bad.append(('I4 state after R', d['k']))
        if d.get('lea') is not None and d['lea'][2] > d['r'] + 1e-9:
            bad.append(('I4 leader after R', d['k']))
        if d['fol'][1] > d['decided_at'] + 1e-9 or (d.get('lea') is not None and d['lea'][1] > d['decided_at'] + 1e-9):
            bad.append(('I3 arm future arrival', d['k']))
    return bad


def summarize(name, cams, fol, lea, dec, samp, hz0):
    fr = edu_frames(dec, cams, fol, lea, TAKE0)[:300]
    if len(fr) < 10:
        print(f'  {name:46s} frames={len(fr)}  (too few)  lost={samp.lost}')
        return None
    m = metrics(fr, FPS, {'c0': hz0})
    bad = check(dec, cams, fol, lea, name)
    kinds = sorted({b[0] for b in bad})
    sk = [f['ts'] - f['cams']['c0'][1] for f in fr]
    # fraction of frames whose image-state skew is > 40 ms away from the median (misaligned)
    med = st.median(sk)
    mis = sum(1 for x in sk if abs(x - med) > 0.040) / len(sk)
    # image content-time error vs the dataset's own clock, relative to its median offset
    off = [f['cams']['c0'][1] - (i * T) for i, f in enumerate(fr)]
    medo = st.median(off)
    worst = max(abs(x - medo) for x in off)
    print(f'  {name:46s} frames={len(fr):3d} lost={samp.lost:2d} rep%={m["c0_rep%"]:5.2f} skip%={m["c0_skip%"]:5.2f} '
          f'timeline_dev_max={1000*worst:6.1f}ms skew_mean={m["skew_state_minus_img_mean_ms"]:6.1f} '
          f'skew_sd={m["skew_state_minus_img_sd_ms"]:5.1f} misaligned>40ms={100*mis:5.1f}%  '
          f'violations={kinds if kinds else "none"}')
    return m


def scenario(name, seed=1, hz=[30.0], cam_kw=None, stall=None, tick_sd=0.002, cam_hook=None, fol_hook=None,
             lea_hook=None, fps=FPS, two=False):
    rng = random.Random(seed)
    cam_kw = cam_kw or {}
    cams = {}
    for i, h in enumerate(hz):
        cams[f'c{i}'] = gen_camera(random.Random(rng.random()), DUR + 1, h, **(cam_kw if i == 0 else {}))
    fol = gen_joint(random.Random(rng.random()), DUR + 1, stamped=True)
    lea = gen_joint(random.Random(rng.random()), DUR + 1, stamped=False)
    if cam_hook:
        cams = cam_hook(cams)
    if fol_hook:
        fol = fol_hook(fol)
    if lea_hook:
        lea = lea_hook(lea)
    if stall:
        for n in cams:
            apply_stall(cams[n], *stall)
        apply_stall(fol, *stall)
        apply_stall(lea, *stall)
    dec, samp, _ = run_edu(cams, fol, lea, fps, DUR, random.Random(seed + 5), tick_sd=tick_sd, stall=stall)
    return summarize(name, cams, fol, lea, dec, samp, hz[0])


def run_all():
    print('Baseline')
    scenario('clean 30 Hz', seed=3)
    print('Stamp-domain steps on camera 0 (a host clock step / NTP step) -- documented gap m3')
    for d in (+0.2, -0.05, -0.1, -0.2, -0.45, -1.0, +5.0, -5.0):
        scenario(f'stamp step {d:+.2f}s at t=7.0', seed=3, cam_kw=dict(stamp_steps=[(7.0, d)]))
    print('Stamp clock RATE offset vs the server clock (ppm)')
    def rate_ppm(ppm):
        def f(cams):
            for fr in cams.values():
                for x in fr:
                    x['stamp'] += (x['arr'] * ppm * 1e-6)
            return cams
        return f
    for ppm in (100, 500, 2000, 10000):
        scenario(f'stamp clock {ppm} ppm fast', seed=3, cam_hook=rate_ppm(ppm))
    print('Stamps quantised (Windows time_ns() at the default 15.6 ms tick, if timeBeginPeriod ever lapses)')
    def quant(q):
        def f(cams):
            for fr in cams.values():
                for x in fr:
                    x['stamp'] = math.floor(x['stamp'] / q) * q
            return cams
        return f
    for q in (0.001, 0.0156):
        scenario(f'stamp quantised to {q*1000:.1f} ms', seed=3, cam_hook=quant(q))
    print('Stamp-less camera among stamped, and intermittent stamp loss')
    def drop_stamp(p):
        def f(cams):
            r = random.Random(9)
            for fr in cams.values():
                for x in fr:
                    if r.random() < p:
                        x['stamp'] = 0.0
            return cams
        return f
    for p in (0.02, 0.2, 1.0):
        scenario(f'{int(p*100)}% of frames have stamp 0', seed=3, cam_hook=drop_stamp(p))
    print('Pathological stamps')
    def patho(kind):
        def f(cams):
            r = random.Random(4)
            for fr in cams.values():
                for x in fr:
                    if r.random() < 0.05:
                        x['stamp'] = {'nan': float('nan'), 'inf': float('inf'), 'neg': -3.0, 'huge': 1e19}[kind]
            return cams
        return f
    for kind in ('nan', 'inf', 'neg', 'huge'):
        scenario(f'5% frames stamp={kind}', seed=3, cam_hook=patho(kind))
    print('Stalls (every callback of the process bunches at the end)')
    for dur in (0.1, 0.3, 0.6, 1.0, 2.0, 3.0):
        scenario(f'process stall {dur:.1f}s at t=7', seed=3, hz=[30.0, 29.97], stall=(7.0, 7.0 + dur))
    print('A camera dies for a while and comes back in a NEW stamp domain')
    def die(gap, newoff):
        def f(cams):
            fr = cams['c0']
            out = []
            for x in fr:
                if 7.0 <= x['arr'] < 7.0 + gap:
                    continue
                if x['arr'] >= 7.0 + gap:
                    x = dict(x)
                    x['stamp'] += newoff
                out.append(x)
            cams['c0'] = out
            return cams
        return f
    for gap in (0.2, 0.4, 0.8):
        scenario(f'camera dark {gap:.1f}s then +3.0s stamp domain', seed=3, cam_hook=die(gap, 3.0))
        scenario(f'camera dark {gap:.1f}s same domain', seed=3, cam_hook=die(gap, 0.0))
    print('Arm stream problems')
    def fol_gap(gap):
        def f(items):
            return [x for x in items if not (7.0 <= x['arr'] < 7.0 + gap)]
        return f
    for gap in (0.12, 0.3):
        scenario(f'follower silent {gap:.2f}s', seed=3, fol_hook=fol_gap(gap))
        scenario(f'leader silent {gap:.2f}s', seed=3, lea_hook=fol_gap(gap))
    print('Rate changes inside a take (auto exposure drops fps in low light)')
    scenario('camera 30 -> 15 Hz at t=7', seed=3, cam_kw=dict(rate_changes=[(7.0, 15.0)]))
    scenario('camera 30 -> 20 Hz at t=7', seed=3, cam_kw=dict(rate_changes=[(7.0, 20.0)]))
    scenario('camera 30 -> 22 Hz at t=7', seed=3, cam_kw=dict(rate_changes=[(7.0, 22.0)]))
    print('Other fps')
    for fps, hz in ((15.0, 30.0), (60.0, 60.0), (25.0, 30.0)):
        T_ = 1 / fps
        rng = random.Random(3)
        cams = {'c0': gen_camera(random.Random(5), DUR + 1, hz)}
        fol = gen_joint(random.Random(6), DUR + 1, stamped=True)
        lea = gen_joint(random.Random(7), DUR + 1, stamped=False)
        dec, samp, _ = run_edu(cams, fol, lea, fps, DUR, random.Random(8))
        bad = check(dec, cams, fol, lea, 'x')
        n = len([d for d in dec if d['g'] >= TAKE0])
        print(f'  fps={fps:4.0f} camera {hz:4.0f} Hz: decisions in take window={n} (expected {int((DUR-TAKE0)*fps - 2)}), lost={samp.lost}, violations={sorted({b[0] for b in bad}) or "none"}')


if __name__ == '__main__':
    run_all()
