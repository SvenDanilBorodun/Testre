"""Q3: is the distribution the model is TRAINED on the one it is FED?

For every recorder (edu slot sampler, lerobot loop, old cache) the pooled distribution of
  skew = (true time of the arm state in the frame) - (true exposure time of camera-0's image)
and, for 2 cameras, the content-time spread between the two images,
against what inference feeds today (latest follower msg + F65-paired / latest camera msgs).
Everything in ms. Positive skew = state newer than the image content.
Run: python infer_cmp.py
"""
import random
import statistics as st
import sys
from sim_lib import *

FPS = 30.0
TAKE0, TAKE_S = 2.0, 10.0
DUR = TAKE0 + TAKE_S + 1.0
N = 300


def pct(x, p):
    x = sorted(x)
    return x[min(len(x) - 1, int(round(p * (len(x) - 1))))]


def pooled(frames_list, key):
    return [key(f) for fr in frames_list for f in fr]


def summarize(name, xs):
    xs = [1000 * x for x in xs]
    print(f'    {name:34s} mean={st.mean(xs):7.2f}  sd={st.pstdev(xs):6.2f}  p5={pct(xs,.05):7.2f}  p95={pct(xs,.95):7.2f}  max={max(xs):7.2f}')


def case(title, hz, seeds=range(30), cam_kw=None, pipe=0.060, xport=0.012):
    cam_kw = dict(cam_kw or {})
    cam_kw.setdefault('pipe', pipe)
    cam_kw.setdefault('xport', xport)
    E, L, C, I = [], [], [], []
    fb = 0
    for s in seeds:
        rng = random.Random(500 + s)
        cams = {f'c{i}': gen_camera(random.Random(rng.random()), DUR + 1, h, **cam_kw) for i, h in enumerate(hz)}
        fol = gen_joint(random.Random(rng.random()), DUR + 1, stamped=True)
        lea = gen_joint(random.Random(rng.random()), DUR + 1, stamped=False)
        dec, samp, _ = run_edu(cams, fol, lea, FPS, DUR, random.Random(s))
        E.append(edu_frames(dec, cams, fol, lea, TAKE0)[:N])
        L.append(run_lerobot(cams, FPS, DUR, random.Random(s + 7), t_start=TAKE0)[:N])
        C.append(run_cache(cams, fol, lea, FPS, DUR, random.Random(s + 11), t_start=TAKE0)[:N])
        fr, f = run_inference_obs(cams, fol, FPS, DUR, random.Random(s + 13), t_start=TAKE0)
        I.append(fr[:N])
        fb += f
    print(f'=== {title}  cams={hz}  pipe={pipe*1000:.0f}ms xport_min~{xport*1000:.0f}ms   (pooled over {len(list(seeds))} takes)')
    c0 = 'c0'
    print('  skew = state_time - image_content_time (cam c0), ms')
    summarize('TRAIN  edu slot sampler', pooled(E, lambda f: f['ts'] - f['cams'][c0][1]))
    summarize('TRAIN  lerobot loop', pooled(L, lambda f: f['ts'] - f['cams'][c0][1]))
    summarize('TRAIN  old cached ROS timer', pooled(C, lambda f: f['ts'] - f['cams'][c0][1]))
    summarize('INFER  EduBotics (latest follower)', pooled(I, lambda f: f['ts'] - f['cams'][c0][1]))
    # the lerobot loop run as inference reads the same way as its training (identical code path)
    if len(hz) > 1:
        print('  spread = |content time cam c0 - cam c1|, ms')
        summarize('TRAIN  edu slot sampler', pooled(E, lambda f: abs(f['cams']['c0'][1] - f['cams']['c1'][1])))
        summarize('TRAIN  lerobot loop', pooled(L, lambda f: abs(f['cams']['c0'][1] - f['cams']['c1'][1])))
        summarize('INFER  EduBotics (F65 picker)', pooled(I, lambda f: abs(f['cams']['c0'][1] - f['cams']['c1'][1])))
        print(f'    F65 fell back to latest-per-camera on {fb} of {len(list(seeds))*N} ticks')
        # age of the oldest image used vs newest available (how stale a pair)
    # worst age of the picked image relative to the newest arrived frame
    print()


if __name__ == '__main__':
    case('1 camera, ideal 30 Hz', [30.0])
    case('1 camera, 29.97 Hz', [29.97])
    case('2 cameras independent 30 / 30 Hz', [30.0, 30.0])
    case('2 cameras 30 / 29.97 Hz', [30.0, 29.97])
    case('2 cameras 30 / 30.03 Hz', [30.0, 30.03])
    case('1 camera, big pipeline latency 120 ms, xport 25ms', [30.0], pipe=0.120, xport=0.025)
