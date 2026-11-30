"""(c, corrected) REAL TakeIntegrity fed GridSampler decisions: a camera at 60 Hz recorded at
30 fps that loses 4 consecutive frames (a 67 ms hole) about every 0.4 s, so ~8 % of the slots must
repeat the previous picture. `step` as PROPOSAL §6 R says (1) versus the camera's real decimation."""
import random
import cw as W
FPS = 30.0
for step_rule, step in (('step = 1 (PROPOSAL §6 R)', 1), ('step = round(rate / fps) = 2', 2)):
    out = []
    for seed in range(6):
        rng = random.Random(77 + seed)
        cam = W.make_camera(rng, 14.0, 60.0)
        keep, i = [], 0
        while i < len(cam):
            if rng.random() < 0.04:
                i += 4
                continue
            keep.append(cam[i]); i += 1
        fol = W.make_joints(rng, 14.0); lea = W.make_joints(rng, 14.0, stamped=False)
        feed = W.Feed({'c0': keep}, fol, lea)
        smp = W.GridSampler(FPS, ['c0'])
        ti = W.ct.TakeIntegrity(['c0'], FPS)
        ti.reset(start_mono=2.0)
        for now in W.ticks(random.Random(seed), FPS, 13.0, 0.002):
            feed.advance(now)
            for d in smp.decide_due(now, *feed.snaps()):
                if d['g'] < 2.0 or ti.frames >= 300:
                    continue
                dec = {'k': 0, 'g': d['g'], 'r': d['g'], 'fol': d['fol'], 'lea': d['lea'], 'gaps': {},
                       'cams': {'c0': {'item': d['cams']['c0'], 'repeat': False, 'skip': 0, 'locked': False,
                                       'rate': 60.0 * len(keep) / len(cam), 'step': step}},
                       'timed_out': False, 'late': False, 'decided_at': now, 'lost_before': []}
                ti.add(dec)
        out.append((ti.frames, ti.repeats['c0'], ti.skips['c0'], round(ti.excess_repeats('c0'), 1), bool(ti.warning_de(1))))
    print(f'{step_rule:30s}: (frames, repeats, skips, excess, C5 warning) per seed: {out}')
