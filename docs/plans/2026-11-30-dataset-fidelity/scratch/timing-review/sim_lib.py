"""Independent simulation library for the timestamp-vs-LeRobot-loop review.

Written from scratch by the reviewer (NOT the repo's test helpers) so a shared bug
in those helpers cannot hide a defect. Only the module under review
(capture_timeline.py) is imported, by path, unmodified.

World model (true time, seconds):
  camera j : exposure e_i, frame available to the capturing app thread at
             acam_i = e_i + pipe + noise, the bridge stamps wall-clock at the read
             return (acam + wake), the server callback runs at
             arr_i = acam + wake + xport + tail (in order).
  joints   : follower / leader at 100 Hz; follower stamped, leader stamp 0.
Three recorders are run on the SAME streams:
  edu   : the repo's SlotSampler (real class)
  lero  : LeRobot 0.5.1 record_loop timing (read_latest cameras, sync_read state,
          leader read after, precise_sleep pacing)
  cache : the OLD ROS-timer recorder (latest cached message at a jittery tick)
and the two inference observation rules (latest data, F65 pair picker).
"""
from __future__ import annotations

import bisect
import importlib.util
import math
import random
import statistics as st

REPO = '/Users/svenborodun/Desktop/eduboticscode/Testre'
CT_PATH = REPO + '/physical_ai_tools/physical_ai_server/physical_ai_server/communication/capture_timeline.py'

_spec = importlib.util.spec_from_file_location('ct_under_review', CT_PATH)
ct = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ct)

STAMP_OFFSET = 1_700_000_000.123      # the stamp clock domain (wall clock) vs server monotonic


# ───────────────────────────── stream generators ─────────────────────────────

def gen_camera(rng, dur, hz, *, phase=None, exp_sd=0.0003, pipe=0.060, arr_sd=0.0015,
               arr_tail=0.0004, wake_mean=0.0006, stamp_extra_sd=0.0, xport=0.012,
               xport_tail=0.003, offset=STAMP_OFFSET, zero_stamp=False,
               rate_changes=None, stamp_steps=None):
    """List of frames. rate_changes = [(t_from, hz)], stamp_steps = [(t_from, delta)]
    adds a step to the STAMP domain only (a host clock step)."""
    frames = []
    ph = rng.random() / hz if phase is None else phase
    t_nom = ph
    i = 0
    prev_acam = -1.0
    prev_srv = -1.0
    cur_hz = hz
    while True:
        if rate_changes:
            for (tf, h) in rate_changes:
                if t_nom >= tf:
                    cur_hz = h
        e = t_nom + rng.gauss(0.0, exp_sd)
        t_nom += 1.0 / cur_hz
        if e > dur:
            break
        acam = e + pipe + rng.gauss(0.0, arr_sd) + rng.expovariate(1.0 / arr_tail)
        acam = max(acam, prev_acam + 1e-4)
        prev_acam = acam
        wake = rng.expovariate(1.0 / wake_mean)
        s_true = acam + wake + (rng.gauss(0.0, stamp_extra_sd) if stamp_extra_sd else 0.0)
        step = 0.0
        if stamp_steps:
            for (tf, d) in stamp_steps:
                if acam >= tf:
                    step += d
        stamp = s_true + offset + step
        arr = acam + wake + xport + rng.expovariate(1.0 / xport_tail)
        arr = max(arr, prev_srv + 1e-4)
        prev_srv = arr
        frames.append({'i': i, 'e': e, 'acam': acam, 'arr': arr,
                       'stamp': 0.0 if zero_stamp else stamp})
        i += 1
    return frames


def gen_joint(rng, dur, *, hz=100.0, stamped=True, lat=0.001, tail=0.0005, offset=STAMP_OFFSET - 7.5):
    out = []
    ph = rng.random() / hz
    i = 0
    prev = -1.0
    while True:
        tau = ph + i / hz + rng.gauss(0.0, 0.00005)
        if tau > dur:
            break
        arr = max(tau + lat + rng.expovariate(1.0 / tail), prev + 1e-5)
        prev = arr
        out.append({'i': i, 'tau': tau, 'arr': arr, 'stamp': (tau + offset) if stamped else 0.0})
        i += 1
    return out


def apply_stall(items, a, b):
    """Process stall [a,b): every server callback inside runs at b, in order."""
    n = 0
    for it in items:
        if a <= it['arr'] < b:
            it['arr'] = b + 2e-5 * n
            n += 1
    items.sort(key=lambda x: x['arr'])
    return items


# ───────────────────────────── EduBotics recorder ────────────────────────────

def run_edu(cams, fol, lea, fps, dur, rng, *, tick_sd=0.002, stall=None, hooks=None):
    """Drive the REAL SlotSampler exactly as the record tick does. Returns
    (decisions, sampler, histories). msg = the stream item's index."""
    names = list(cams)
    T = 1.0 / fps
    hist = {n: ct.SourceHistory(ct.CAMERA_HISTORY_LEN) for n in names}
    hf = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
    hl = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
    ev = []
    for n in names:
        ev += [(f['arr'], 'c', n, f['stamp'], f['i']) for f in cams[n]]
    ev += [(f['arr'], 'f', None, f['stamp'], f['i']) for f in fol]
    if lea is not None:
        ev += [(f['arr'], 'l', None, 0.0, f['i']) for f in lea]
    ev.sort(key=lambda e: e[0])
    s = ct.SlotSampler(fps, names)
    out = []
    ei = 0
    k = 0
    last_now = -1e9
    stall_done = False
    while True:
        k += 1
        now = k * T + abs(rng.gauss(0.0, tick_sd))
        if stall is not None and stall[0] <= now < stall[1]:
            if stall_done:
                continue
            stall_done = True
            now = stall[1] + 0.002
        now = max(now, last_now)
        last_now = now
        if now >= dur:
            break
        while ei < len(ev) and ev[ei][0] <= now:
            arr, kind, n, stamp, idx = ev[ei]
            ei += 1
            if kind == 'f':
                hf.append(arr, stamp, idx)
            elif kind == 'l':
                hl.append(arr, 0.0, idx)
            else:
                hist[n].append(arr, stamp, idx)
        snaps = {n: h.snapshot() for n, h in hist.items()}
        ds = s.decide_due(now, snaps, hf.snapshot(), hl.snapshot() if lea is not None else None)
        if hooks:
            hooks(now, ds, s)
        out += ds
    return out, s, (hist, hf, hl)


def edu_frames(decisions, cams, fol, lea, t_from):
    """Dataset frames as ground truth: per frame the TRUE content times.
    (msg of every history item is the stream item's own index `i`; look up by i,
    never by list position: a stream with removed items shifts positions.)"""
    cbi = {n: {f['i']: f for f in fr} for n, fr in cams.items()}
    fbi = {f['i']: f for f in fol}
    lbi = {f['i']: f for f in lea} if lea is not None else None
    frames = []
    for d in decisions:
        if d['g'] < t_from:
            continue
        fr = {'g': d['g'], 'r': d['r'], 'cams': {}}
        for n, v in d['cams'].items():
            idx = v['item'][3]
            fr['cams'][n] = (idx, cbi[n][idx]['e'])
        fr['ts'] = fbi[d['fol'][3]]['tau']
        fr['ta'] = lbi[d['lea'][3]]['tau'] if (d.get('lea') is not None and lbi is not None) else None
        fr['flags'] = (d.get('timed_out'), d.get('late'))
        frames.append(fr)
    return frames


# ───────────────────────────── LeRobot 0.5.1 loop ────────────────────────────

def run_lerobot(cams, fps, dur, rng, *, t_start=1.0, eps_loop=0.0, loop_sd=0.0003,
                obs_state=0.003, obs_cam=0.0008, act_read=0.002, postproc=0.0005,
                body=0.012, stall=None):
    """record_loop timing. Per pass: sync_read(state) takes obs_state, then each
    camera.read_latest() (newest frame whose capture thread finished
    `acam + postproc` before the read), then teleop.get_action() takes act_read, send_action,
    add_frame, precise_sleep(T - dt). The pass period is T*(1+eps_loop)+noise
    (precise_sleep is exact on Windows/macOS, oversleeps on Linux: eps_loop > 0).
    A pass that overruns (body > T) is modelled by `body`: dt_s = body."""
    T = 1.0 / fps
    acam = {n: [f['acam'] + postproc for f in fr] for n, fr in cams.items()}
    frames = []
    t = t_start
    while t < dur:
        st_time = t + obs_state / 2.0                 # bus read midpoint = true state instant
        t_cam = t + obs_state + obs_cam
        fr = {'cams': {}}
        ok = True
        for n in cams:
            j = bisect.bisect_right(acam[n], t_cam) - 1
            if j < 0:
                ok = False
                break
            fr['cams'][n] = (cams[n][j]['i'], cams[n][j]['e'])
        if ok:
            fr['ts'] = st_time
            fr['ta'] = t + obs_state + obs_cam * len(cams) + act_read / 2.0
            fr['t'] = t
            frames.append(fr)
        # precise_sleep(max(T - dt, 0)); dt = max(body, T) bounded
        dt = body
        nxt = t + max(T, dt) * (1.0 + eps_loop) + rng.gauss(0.0, loop_sd)
        t = max(nxt, t + 1e-3)
    return frames


# ───────────────────────── old ROS-timer cached recorder ─────────────────────

def run_cache(cams, fol, lea, fps, dur, rng, *, tick_sd=0.002, t_start=1.0):
    """The pre-round-5 rule: at each (jittery) timer tick take the latest message
    that has ARRIVED at the server, per source."""
    T = 1.0 / fps
    arr = {n: [f['arr'] for f in fr] for n, fr in cams.items()}
    farr = [f['arr'] for f in fol]
    larr = [f['arr'] for f in lea]
    frames = []
    k = 0
    while True:
        k += 1
        now = t_start + k * T + abs(rng.gauss(0.0, tick_sd))
        if now >= dur:
            break
        fr = {'cams': {}}
        ok = True
        for n in cams:
            j = bisect.bisect_right(arr[n], now) - 1
            if j < 0:
                ok = False
                break
            fr['cams'][n] = (cams[n][j]['i'], cams[n][j]['e'])
        jf = bisect.bisect_right(farr, now) - 1
        jl = bisect.bisect_right(larr, now) - 1
        if not ok or jf < 0 or jl < 0:
            continue
        fr['ts'] = fol[jf]['tau']
        fr['ta'] = lea[jl]['tau']
        frames.append(fr)
    return frames


# ───────────────────────────── inference observation ─────────────────────────

SLOP_S = 0.015      # communicator._CAMERA_SYNC_SLOP_NS
HIST = 8            # communicator._CAMERA_SYNC_HISTORY


def f65_pick(rings):
    """communicator._pick_synced_camera_msgs for N cameras. rings: per camera a list
    of (stamp, idx) (<= 8, oldest first), s > 0. Newest-first product walk, first
    acceptable tuple wins; else None (fallback = latest per camera)."""
    def walk(i, picked):
        if i == len(rings):
            ss = [s for (s, _) in picked]
            if max(ss) - min(ss) <= SLOP_S:
                yield picked
            return
        for e in reversed(rings[i]):
            yield from walk(i + 1, picked + [e])
    return next(walk(0, []), None)


def run_inference_obs(cams, fol, fps, dur, rng, *, tick_sd=0.002, t_start=1.0, use_f65=True):
    """What the policy is fed at each inference tick today (local and cloud both
    call communicator.get_latest_data): F65-paired camera msgs + the LATEST
    follower message. Returns frames in the same shape (ta=None)."""
    T = 1.0 / fps
    names = list(cams)
    arr = {n: [f['arr'] for f in fr] for n, fr in cams.items()}
    farr = [f['arr'] for f in fol]
    frames = []
    k = 0
    fallbacks = 0
    while True:
        k += 1
        now = t_start + k * T + abs(rng.gauss(0.0, tick_sd))
        if now >= dur:
            break
        latest = {}
        rings = []
        okc = True
        for n in names:
            j = bisect.bisect_right(arr[n], now) - 1
            if j < 0:
                okc = False
                break
            latest[n] = j
            lo = max(0, j - HIST + 1)
            rings.append([(cams[n][q]['stamp'], q) for q in range(lo, j + 1)])
        jf = bisect.bisect_right(farr, now) - 1
        if not okc or jf < 0:
            continue
        pick = None
        if use_f65 and len(names) > 1:
            pick = f65_pick(rings)
            if pick is None:
                fallbacks += 1
        fr = {'cams': {}}
        for n_i, n in enumerate(names):
            q = pick[n_i][1] if pick else latest[n]
            fr['cams'][n] = (cams[n][q]['i'], cams[n][q]['e'])
        fr['ts'] = fol[jf]['tau']
        fr['ta'] = None
        fr['now'] = now
        frames.append(fr)
    return frames, fallbacks


# ───────────────────────────────── metrics ───────────────────────────────────

def _sd(x):
    return st.pstdev(x) if len(x) > 1 else 0.0


def metrics(frames, fps, cams_hz, *, skip_first=0):
    """Per-take facts from TRUE times. cams_hz = nominal rate per camera."""
    T = 1.0 / fps
    fr = frames[skip_first:]
    n = len(fr)
    res = {'n': n}
    if n < 3:
        return res
    for c, hz in cams_hz.items():
        idx = [f['cams'][c][0] for f in fr]
        e = [f['cams'][c][1] for f in fr]
        steps = [b - a for a, b in zip(idx, idx[1:])]
        rep = sum(1 for s in steps if s <= 0)
        skip = sum(s - 1 for s in steps if s > 1)
        honest_rep = (n - 1) * max(0.0, 1 - hz / fps)
        honest_skip = (n - 1) * max(0.0, hz / fps - 1)
        res[f'{c}_rep%'] = 100 * rep / (n - 1)
        res[f'{c}_skip%'] = 100 * skip / (n - 1)
        res[f'{c}_excess%'] = 100 * (rep + skip - honest_rep - honest_skip) / (n - 1)
        # image content-time timeline error vs the dataset's own k/fps (frame 0 = reference)
        err = [(e[k] - e[0]) - k * T for k in range(n)]
        res[f'{c}_timeline_max_ms'] = 1000 * max(abs(x) for x in err)
        res[f'{c}_dt_sd_ms'] = 1000 * _sd([b - a for a, b in zip(e, e[1:])])
    cs = list(cams_hz)
    c0 = cs[0]
    ts = [f['ts'] for f in fr]
    res['state_dt_sd_ms'] = 1000 * _sd([b - a for a, b in zip(ts, ts[1:])])
    res['state_dt_max_ms'] = 1000 * max(b - a for a, b in zip(ts, ts[1:]))
    sk = [f['ts'] - f['cams'][c0][1] for f in fr]
    res['skew_state_minus_img_mean_ms'] = 1000 * st.mean(sk)
    res['skew_state_minus_img_sd_ms'] = 1000 * _sd(sk)
    if fr[0].get('ta') is not None:
        ska = [f['ta'] - f['ts'] for f in fr]
        res['skew_act_minus_state_mean_ms'] = 1000 * st.mean(ska)
        res['skew_act_minus_state_sd_ms'] = 1000 * _sd(ska)
        ta = [f['ta'] for f in fr]
        res['act_dt_sd_ms'] = 1000 * _sd([b - a for a, b in zip(ta, ta[1:])])
    if len(cs) > 1:
        sp = [abs(f['cams'][cs[0]][1] - f['cams'][cs[1]][1]) for f in fr]
        res['cam_spread_mean_ms'] = 1000 * st.mean(sp)
        res['cam_spread_p95_ms'] = 1000 * sorted(sp)[int(0.95 * (len(sp) - 1))]
    return res


def agg(list_of_dicts):
    keys = sorted({k for d in list_of_dicts for k in d})
    out = {}
    for k in keys:
        vals = [d[k] for d in list_of_dicts if k in d]
        out[k] = (st.mean(vals), max(vals))
    return out


def fmt(a, keys=None):
    keys = keys or sorted(a)
    return '  '.join(f'{k}={a[k][0]:.2f}(max {a[k][1]:.2f})' for k in keys if k in a)
