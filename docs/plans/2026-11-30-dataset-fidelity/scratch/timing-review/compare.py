"""Three recorders on identical streams, 10 s takes, many random phases.
Run: python compare.py [scenario ...]"""
import random
import sys
import statistics as st
from sim_lib import *

FPS = 30.0
TAKE0, TAKE_S = 2.0, 10.0
DUR = TAKE0 + TAKE_S + 1.0
N = 300
SEEDS = range(24)


def one(seed, scn):
    rng = random.Random(1000 + seed)
    hz = scn['hz']
    kw = scn.get('cam_kw', {})
    cams = {}
    for ci, h in enumerate(hz):
        cams[f'c{ci}'] = gen_camera(random.Random(rng.random()), DUR + 1, h, **kw)
    fol = gen_joint(random.Random(rng.random()), DUR + 1, stamped=True)
    lea = gen_joint(random.Random(rng.random()), DUR + 1, stamped=False)
    if scn.get('stall'):
        a, b = scn['stall']
        for n in cams:
            apply_stall(cams[n], a, b)
        apply_stall(fol, a, b)
        apply_stall(lea, a, b)
    cams_hz = {f'c{ci}': h for ci, h in enumerate(hz)}
    out = {}
    # EduBotics slot sampler (real class)
    dec, samp, _ = run_edu(cams, fol, lea, FPS, DUR, random.Random(seed), tick_sd=scn.get('tick_sd', 0.002),
                           stall=scn.get('stall'))
    fr = edu_frames(dec, cams, fol, lea, TAKE0)[:N]
    out['edu'] = metrics(fr, FPS, cams_hz)
    out['edu']['frames'] = len(fr)
    # LeRobot loop
    fl = run_lerobot(cams, FPS, DUR, random.Random(seed + 7), t_start=TAKE0,
                     eps_loop=scn.get('eps_loop', 0.0), loop_sd=scn.get('loop_sd', 0.0003),
                     body=scn.get('body', 0.012))[:N]
    out['lero'] = metrics(fl, FPS, cams_hz)
    out['lero']['frames'] = len(fl)
    # old cached
    fc = run_cache(cams, fol, lea, FPS, DUR, random.Random(seed + 11), tick_sd=scn.get('tick_sd', 0.002),
                   t_start=TAKE0)[:N]
    out['cache'] = metrics(fc, FPS, cams_hz)
    out['cache']['frames'] = len(fc)
    return out


SCN = {
    # (name): dict
    'clean30': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0010, wake_mean=0.0004)),
    'drift+300ppm': dict(hz=[30.009], cam_kw=dict(arr_sd=0.0015)),
    'drift-1000ppm': dict(hz=[29.97], cam_kw=dict(arr_sd=0.0015)),
    'drift+1%': dict(hz=[30.3], cam_kw=dict(arr_sd=0.0015)),
    'jit_sd2': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0020, stamp_extra_sd=0.0)),
    'jit_sd4': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0040)),
    'jit_sd6': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0060)),
    'jit_sd8': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0080)),
    'stampjit4_arrclean': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0010, stamp_extra_sd=0.0040)),
    'stampjit8_arrclean': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0010, stamp_extra_sd=0.0080)),
    'two_cams_30_29.97': dict(hz=[30.0, 29.97], cam_kw=dict(arr_sd=0.0015)),
    'two_cams_30_25': dict(hz=[30.0, 25.0], cam_kw=dict(arr_sd=0.0015)),
    'cam25_at30': dict(hz=[25.0], cam_kw=dict(arr_sd=0.0015)),
    'cam60_at30': dict(hz=[60.0], cam_kw=dict(arr_sd=0.0015)),
    'stall300ms': dict(hz=[30.0, 29.97], cam_kw=dict(arr_sd=0.0015), stall=(7.0, 7.3)),
    'zero_stamp(driver gives none)': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0015, zero_stamp=True)),
    'lerobot_loop_eps+0.45%(linux oversleep)': dict(hz=[30.0], cam_kw=dict(arr_sd=0.0015), eps_loop=0.0045),
}

KEYS = ['frames', 'c0_rep%', 'c0_skip%', 'c0_excess%', 'c0_timeline_max_ms', 'c0_dt_sd_ms', 'state_dt_sd_ms',
        'state_dt_max_ms', 'act_dt_sd_ms', 'skew_state_minus_img_mean_ms', 'skew_state_minus_img_sd_ms',
        'skew_act_minus_state_sd_ms', 'cam_spread_p95_ms']

if __name__ == '__main__':
    names = sys.argv[1:] or list(SCN)
    for name in names:
        scn = SCN[name]
        runs = [one(s, scn) for s in SEEDS]
        print(f'=== {name}  (hz={scn["hz"]}, {len(list(SEEDS))} takes x 10 s, fps {FPS})')
        for rec in ('edu', 'lero', 'cache'):
            a = agg([r[rec] for r in runs])
            ex = [r[rec].get('c0_excess%', 0.0) for r in runs]
            bad = sum(1 for x in ex if x > 2.0)
            print(f'  {rec:5s} ' + fmt(a, KEYS) + f'  | takes with excess>2%: {bad}/{len(runs)}')
