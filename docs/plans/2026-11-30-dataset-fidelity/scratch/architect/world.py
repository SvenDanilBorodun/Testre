"""Independent world model for the dataset-fidelity review (written fresh; it does NOT import
the earlier review's sim_lib). It imports exactly one module under review, the real
capture_timeline.py, by path, unmodified.

True time tau (s). Every sample carries its TRUE content time so each rule can be judged:
  camera frame : exposure e (content time); the capturing app's read returns at
                 a = e + pipe + gauss(arr_sd) + exp(arr_tail); the bridge stamps the wall clock
                 at the read return, QUANTISED to `q_stamp` seconds (0 = exact); the server
                 callback runs at r = a + xport_min + exp(xport_tail), in order.
  follower     : read at tau (100 Hz, stamped exactly at tau in its own clock domain),
                 callback at tau + 1 ms + exp(0.5 ms).
  leader       : read at tau (100 Hz, stamp 0 = unstamped), callback at tau + 1 ms + exp(0.5 ms).
Stalls move every callback inside [a, b) to b (in order). A clock step adds `delta` to the
camera's STAMP domain only, from a given time on.
"""
from __future__ import annotations

import bisect
import importlib.util
import math
import random
import statistics as st

REPO = '/Users/svenborodun/Desktop/eduboticscode/Testre'
CT = REPO + '/physical_ai_tools/physical_ai_server/physical_ai_server/communication/capture_timeline.py'
_spec = importlib.util.spec_from_file_location('ct_real', CT)
ct = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ct)

WALL = 1_760_000_000.0      # the camera stamp domain (Windows wall clock) vs server monotonic
FOL_OFF = -12.345           # the follower's stamp domain offset


def quant(x, q):
    return math.floor(x / q) * q if q else x


def camera(rng, dur, hz, *, phase=None, pipe=0.060, arr_sd=0.0015, arr_tail=0.0005,
           xport=0.012, xport_tail=0.003, q_stamp=0.0, stamp_noise_sd=0.0, steps=(),
           exp_sd=0.0002):
    out, t, i = [], (rng.random() / hz if phase is None else phase), 0
    pa = pr = -1.0
    while True:
        e = t + rng.gauss(0, exp_sd)
        t += 1.0 / hz
        if e > dur:
            break
        a = max(pa + 1e-4, e + pipe + rng.gauss(0, arr_sd) + rng.expovariate(1 / arr_tail))
        pa = a
        s = a + WALL + (rng.gauss(0, stamp_noise_sd) if stamp_noise_sd else 0.0)
        for (tf, d) in steps:
            if a >= tf:
                s += d
        s = quant(s, q_stamp)
        r = max(pr + 1e-4, a + xport + rng.expovariate(1 / xport_tail))
        pr = r
        out.append({'i': i, 'e': e, 'a': a, 'r': r, 's': s})
        i += 1
    return out


def joints(rng, dur, *, hz=100.0, stamped=True):
    out, ph, i, pr = [], rng.random() / hz, 0, -1.0
    while True:
        tau = ph + i / hz
        if tau > dur:
            break
        r = max(pr + 1e-5, tau + 0.001 + rng.expovariate(1 / 0.0005))
        pr = r
        out.append({'i': i, 'e': tau, 'r': r, 's': (tau + WALL + FOL_OFF) if stamped else 0.0})
        i += 1
    return out


def stall(items, a, b):
    n = 0
    for it in items:
        if a <= it['r'] < b:
            it['r'] = b + 1e-5 * n
            n += 1
    items.sort(key=lambda x: x['r'])
    return items


# ───────────────────────────── the server's view ─────────────────────────────

class Server:
    """Feeds the REAL SourceHistory (with the REAL ClockMap) in arrival order."""

    def __init__(self, cams, fol, lea):
        self.cams, self.fol, self.lea = cams, fol, lea
        self.hc = {n: ct.SourceHistory(ct.CAMERA_HISTORY_LEN) for n in cams}
        self.hf = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
        self.hl = ct.SourceHistory(ct.JOINT_HISTORY_LEN) if lea is not None else None
        ev = []
        for n, fr in cams.items():
            ev += [(f['r'], 'c', n, f) for f in fr]
        ev += [(f['r'], 'f', None, f) for f in fol]
        if lea is not None:
            ev += [(f['r'], 'l', None, f) for f in lea]
        ev.sort(key=lambda x: x[0])
        self.ev, self.ei = ev, 0
        # live caches = Communicator's camera_topic_msgs / follower_topic_msgs / F65 rings
        self.latest = {n: None for n in cams}
        self.ring = {n: [] for n in cams}
        self.latest_f = None

    def advance(self, now):
        while self.ei < len(self.ev) and self.ev[self.ei][0] <= now:
            r, kind, n, f = self.ev[self.ei]
            self.ei += 1
            if kind == 'c':
                self.hc[n].append(r, f['s'], f)
                self.latest[n] = f
                self.ring[n].append(f)
                if len(self.ring[n]) > 8:
                    self.ring[n].pop(0)
            elif kind == 'f':
                self.hf.append(r, f['s'], f)
                self.latest_f = f
            else:
                self.hl.append(r, 0.0, f)

    def snaps(self):
        return ({n: h.snapshot() for n, h in self.hc.items()}, self.hf.snapshot(),
                self.hl.snapshot() if self.hl is not None else None)


# ───────────────────────────── observation rules ─────────────────────────────

def rule_slot_sampler_run(srv, fps, dur, rng, tick_sd=0.002, stall_ticks=None):
    """Today's recorder: the REAL SlotSampler driven like the record tick."""
    T = 1 / fps
    ph = rng.random() * T
    s = ct.SlotSampler(fps, list(srv.cams))
    out, k, last = [], 0, -1.0
    while True:
        k += 1
        now = max(last, ph + k * T + abs(rng.gauss(0, tick_sd)))
        if stall_ticks and stall_ticks[0] <= now < stall_ticks[1]:
            now = stall_ticks[1]
        last = now
        if now >= dur:
            break
        srv.advance(now)
        for d in s.decide_due(now, *srv.snaps()):
            out.append({'g': d['g'],
                        'img': {n: v['item'][3]['e'] for n, v in d['cams'].items()},
                        'img_i': {n: v['item'][3]['i'] for n, v in d['cams'].items()},
                        'st': d['fol'][3]['e'],
                        'ac': d['lea'][3]['e'] if d.get('lea') else None})
    return out, s


def newest_t_le(items, g):
    """newest history item with mapped t <= g (items are in arrival order, t non-decreasing)."""
    ts = [it[2] for it in items]
    j = bisect.bisect_right(ts, g) - 1
    return items[j] if j >= 0 else None


def newest_arr_le(items, g):
    ar = [it[1] for it in items]
    j = bisect.bisect_right(ar, g) - 1
    return items[j] if j >= 0 else None


def newest_med_le(items, g):
    """newest item whose t + d <= g, d = median(arrival - t) of the camera's last 60 items
    with t <= g (stall-robust estimate of the typical delivery delay)."""
    ts = [it[2] for it in items]
    j = bisect.bisect_right(ts, g) - 1
    if j < 0:
        return None
    win = sorted(it[1] - it[2] for it in items[max(0, j - 59):j + 1])
    d = win[len(win) // 2]
    j2 = bisect.bisect_right(ts, g - d) - 1
    return items[j2] if j2 >= 0 else None


def newest_min_le(items, g):
    """ONE-function camera key: min(arrival, t + d), d = median(arrival - t) of the last 60
    items. At inference (g = now) every item in the history has arrival <= now, so this is
    'the newest arrived'; at recording it is stall-robust."""
    if not items:
        return None
    win = sorted(it[1] - it[2] for it in items[-60:])
    d = win[len(win) // 2]
    for it in reversed(items):
        if min(it[1], it[2] + d) <= g:
            return it
    return None


def rule_one_run(srv, fps, dur, rng, *, key='t', tick_sd=0.002, stall_ticks=None,
                 margin=0.10, max_per_tick=2, catchup=0.25):
    """The proposed ONE rule at recording: slot g = t0 + k/fps; every source's newest sample
    at or before g (cameras by mapped t or by arrival; follower by mapped t; leader by its
    back-dated t), decided once every source has a sample beyond g, or `margin` after g.
    Same give-up rule as the sampler (catch-up bound)."""
    T = 1 / fps
    ph = rng.random() * T
    pick = {'t': newest_t_le, 'arr': newest_arr_le, 'med': newest_med_le, 'min': newest_min_le}[key]
    out, k, last, t0, nk = [], 0, -1.0, None, 0
    while True:
        k += 1
        now = max(last, ph + k * T + abs(rng.gauss(0, tick_sd)))
        if stall_ticks and stall_ticks[0] <= now < stall_ticks[1]:
            now = stall_ticks[1]
        last = now
        if now >= dur:
            break
        srv.advance(now)
        if t0 is None:
            t0 = now
            continue
        cams, fol, lea = srv.snaps()
        while now - (t0 + nk * T + margin) > catchup:
            nk += 1                      # given up (lost)
        n_this = 0
        while n_this < max_per_tick:
            g = t0 + nk * T
            if g > now:
                break
            key_of = (lambda it: it[1]) if key == 'arr' else (lambda it: it[2])
            complete = all(c and key_of(c[-1]) > g for c in cams.values()) and fol and fol[-1][2] > g \
                and (lea is None or (lea and lea[-1][2] > g))
            if not complete and now < g + margin:
                break
            row = {'g': g, 'img': {}, 'img_i': {}}
            ok = True
            for n, items in cams.items():
                it = pick(items, g)
                if it is None:
                    ok = False
                    break
                row['img'][n] = it[3]['e']
                row['img_i'][n] = it[3]['i']
            fo = newest_t_le(fol, g)
            le = ct._newest_le_backdated(lea, g, now, ct.SlotSampler.LEADER_BURST_FRAC) if lea is not None else None
            nk += 1
            n_this += 1
            if not ok or fo is None or (lea is not None and le is None):
                continue
            row['st'] = fo[3]['e']
            row['ac'] = le[3]['e'] if le is not None else None
            out.append(row)
    return out


def f65(rings):
    def walk(idx, picked):
        if idx == len(rings):
            ss = [x['s'] for x in picked]
            if max(ss) - min(ss) <= 0.015:
                yield picked
            return
        for e in reversed(rings[idx]):
            yield from walk(idx + 1, picked + [e])
    return next(walk(0, []), None)


def rule_inference_today(srv, fps, dur, rng, tick_sd=0.002, t_start=None, stall=None):
    """Today's inference tick: get_latest_data = F65 pair (by stamp, 15 ms slop, 8-deep rings,
    newest-first walk) + the latest follower message."""
    T, names, out, k = 1 / fps, list(srv.cams), [], 0
    t_start = 1.0 + rng.random() * T if t_start is None else t_start
    while True:
        k += 1
        now = t_start + k * T + abs(rng.gauss(0, tick_sd))
        if stall and stall[0] <= now < stall[1]:
            now = stall[1]
        if now <= getattr(srv, '_last_tick', -1.0):
            continue
        srv._last_tick = now
        if now >= dur:
            break
        srv.advance(now)
        if any(srv.latest[n] is None for n in names) or srv.latest_f is None:
            continue
        pick = f65([srv.ring[n] for n in names]) if len(names) > 1 else None
        row = {'g': now, 'img': {}, 'img_i': {}}
        for j, n in enumerate(names):
            f = pick[j] if pick else srv.latest[n]
            row['img'][n] = f['e']
            row['img_i'][n] = f['i']
        row['st'] = srv.latest_f['e']
        row['ac'] = None
        out.append(row)
    return out


def rule_inference_one(srv, fps, dur, rng, tick_sd=0.002, t_start=None, stall=None):
    """The ONE rule at inference: at the tick, each source's newest sample in its history
    (everything in a history has arrived, so 'newest with t <= now' = 'newest arrived')."""
    T, out, k = 1 / fps, [], 0
    t_start = 1.0 + rng.random() * T if t_start is None else t_start
    while True:
        k += 1
        now = t_start + k * T + abs(rng.gauss(0, tick_sd))
        if stall and stall[0] <= now < stall[1]:
            now = stall[1]
        if now <= getattr(srv, '_last_tick', -1.0):
            continue
        srv._last_tick = now
        if now >= dur:
            break
        srv.advance(now)
        cams, fol, _ = srv.snaps()
        if any(not c for c in cams.values()) or not fol:
            continue
        row = {'g': now, 'img': {n: c[-1][3]['e'] for n, c in cams.items()},
               'img_i': {n: c[-1][3]['i'] for n, c in cams.items()},
               'st': fol[-1][3]['e'], 'ac': None}
        out.append(row)
    return out


def rule_inference_imagetime(srv, fps, dur, rng, tick_sd=0.002, t_start=None, stall=None):
    """Alternative B: inference takes the sampler's convention (state at the newest image's
    mapped time) and needs latency compensation of the action rows."""
    T, out, k = 1 / fps, [], 0
    t_start = 1.0 + rng.random() * T if t_start is None else t_start
    while True:
        k += 1
        now = t_start + k * T + abs(rng.gauss(0, tick_sd))
        if stall and stall[0] <= now < stall[1]:
            now = stall[1]
        if now <= getattr(srv, '_last_tick', -1.0):
            continue
        srv._last_tick = now
        if now >= dur:
            break
        srv.advance(now)
        cams, fol, _ = srv.snaps()
        if any(not c for c in cams.values()) or not fol:
            continue
        r = max(c[-1][2] for c in cams.values())
        fo = newest_t_le(fol, r)
        if fo is None:
            continue
        out.append({'g': now, 'img': {n: c[-1][3]['e'] for n, c in cams.items()},
                    'img_i': {n: c[-1][3]['i'] for n, c in cams.items()},
                    'st': fo[3]['e'], 'ac': None, 'lag_rows': (now - r) * fps})
    return out


# ───────────────────────────── metrics ───────────────────────────────────────

def pct(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(p / 100 * (len(s) - 1)))))]


def facts(rows, fps, cam_hz, skip=30):
    rows = rows[skip:]
    T = 1 / fps
    n = len(rows)
    if n < 10:
        return {'n': n}
    f = {'n': n}
    c0 = next(iter(cam_hz))
    d = [1000 * (r['st'] - r['img'][c0]) for r in rows]          # state minus image content, ms
    f['img_age_vs_state'] = (st.mean(d), st.pstdev(d), pct(d, 5), pct(d, 95), max(d))
    f['img_age_list'] = d
    for c, hz in cam_hz.items():
        idx = [r['img_i'][c] for r in rows]
        steps = [b - a for a, b in zip(idx, idx[1:])]
        rep = sum(1 for s in steps if s <= 0)
        skp = sum(s - 1 for s in steps if s > 1)
        honest = (n - 1) * abs(1 - hz / fps)
        f[f'{c}_excess_rep_skip_%'] = 100 * (rep + skp - honest) / (n - 1)
    st_t = [r['st'] for r in rows]
    ds = [1000 * (b - a) for a, b in zip(st_t, st_t[1:])]
    f['state_dup_%'] = 100 * sum(1 for x in ds if x < 0.5) / len(ds)
    f['state_dt_sd_ms'] = st.pstdev(ds)
    if rows[0].get('ac') is not None:
        ac = [r['ac'] for r in rows]
        da = [1000 * (b - a) for a, b in zip(ac, ac[1:])]
        f['action_dup_%'] = 100 * sum(1 for x in da if x < 0.5) / len(da)
        f['action_dt_sd_ms'] = st.pstdev(da)
        # label time-warp: deviation of the action's true time from a uniform k/fps grid
        # fitted to the take (offset only; the grid's rate is the dataset's fps)
        res = [a - k * T for k, a in enumerate(ac)]
        m = st.mean(res)
        f['action_grid_err_ms'] = (1000 * st.pstdev(res), 1000 * max(abs(x - m) for x in res))
        sa = [1000 * (r['ac'] - r['st']) for r in rows]
        f['action_minus_state_ms'] = (st.mean(sa), st.pstdev(sa))
    if len(cam_hz) > 1:
        cs = list(cam_hz)
        sp = [1000 * abs(r['img'][cs[0]] - r['img'][cs[1]]) for r in rows]
        f['cam_spread_ms'] = (st.mean(sp), pct(sp, 95), max(sp))
    return f


def w1(a, b):
    """1-Wasserstein distance between two empirical distributions (ms)."""
    a, b = sorted(a), sorted(b)
    n = 400
    return st.mean(abs(pct(a, 100 * i / (n - 1)) - pct(b, 100 * i / (n - 1))) for i in range(n))
