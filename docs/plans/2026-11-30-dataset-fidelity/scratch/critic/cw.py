"""Critic's own world + rules (independent of the architect's world.py). Imports only the REAL
capture_timeline.py (by path, unmodified) from the repo checkout."""
from __future__ import annotations
import bisect, importlib.util, math, random, statistics as st

REPO = '/Users/svenborodun/Desktop/eduboticscode/Testre'
CT = REPO + '/physical_ai_tools/physical_ai_server/physical_ai_server/communication/capture_timeline.py'
_spec = importlib.util.spec_from_file_location('ct_real_critic', CT)
ct = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ct)

WALL = 1_764_000_000.0


def make_camera(rng, dur, hz, *, phase=None, pipe=0.060, ret_sd=0.0015, ret_tail=0.0005,
                xport=0.012, xport_tail=0.003, q=0.0, noise=0.0, steps=(), stamp_zero=False,
                stamp_at='return'):
    """frames: dict(i, e=exposure(content), a=read return, s=stamp, r=server arrival)."""
    out = []
    t = rng.random() / hz if phase is None else phase
    pa = pr = -1.0
    i = 0
    while t <= dur:
        e = t
        t += 1.0 / hz
        a = max(pa + 1e-4, e + pipe + rng.gauss(0, ret_sd) + (rng.expovariate(1 / ret_tail) if ret_tail else 0))
        pa = a
        base = a if stamp_at == 'return' else e
        s = base + WALL + (rng.gauss(0, noise) if noise else 0.0)
        for tf, d in steps:
            if a >= tf:
                s += d
        if q:
            s = math.floor(s / q) * q
        if stamp_zero:
            s = 0.0
        r = max(pr + 1e-4, a + xport + (rng.expovariate(1 / xport_tail) if xport_tail else 0))
        pr = r
        out.append({'i': i, 'e': e, 'a': a, 's': s, 'r': r})
        i += 1
    return out


def make_joints(rng, dur, hz=100.0, stamped=True, lat=0.001, tail=0.0005):
    out, ph, i, pr = [], rng.random() / hz, 0, -1.0
    while True:
        tau = ph + i / hz
        if tau > dur:
            break
        r = max(pr + 1e-5, tau + lat + rng.expovariate(1 / tail))
        pr = r
        out.append({'i': i, 'e': tau, 'r': r, 's': (tau + WALL - 7.5) if stamped else 0.0})
        i += 1
    return out


def apply_stall(items, a, b):
    n = 0
    for it in items:
        if a <= it['r'] < b:
            it['r'] = b + 1e-5 * n
            n += 1
    items.sort(key=lambda x: x['r'])


class Feed:
    """Feeds the real SourceHistory objects in arrival order (as the Communicator callbacks do)."""
    def __init__(self, cams, fol, lea):
        self.hc = {n: ct.SourceHistory(ct.CAMERA_HISTORY_LEN) for n in cams}
        self.hf = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
        self.hl = ct.SourceHistory(ct.JOINT_HISTORY_LEN) if lea is not None else None
        ev = []
        for n, fr in cams.items():
            ev += [(f['r'], 0, n, f) for f in fr]
        ev += [(f['r'], 1, None, f) for f in fol]
        if lea is not None:
            ev += [(f['r'], 2, None, f) for f in lea]
        ev.sort(key=lambda x: x[0])
        self.ev, self.ei = ev, 0
        self.names = list(cams)

    def advance(self, now):
        while self.ei < len(self.ev) and self.ev[self.ei][0] <= now:
            r, kind, n, f = self.ev[self.ei]
            self.ei += 1
            if kind == 0:
                self.hc[n].append(r, f['s'], f)
            elif kind == 1:
                self.hf.append(r, f['s'], f)
            else:
                self.hl.append(r, 0.0, f)

    def snaps(self):
        return ({n: h.snapshot() for n, h in self.hc.items()}, self.hf.snapshot(),
                self.hl.snapshot() if self.hl is not None else None)


# ───────────── the proposal's rule, implemented from PROPOSAL.md §6 (O, R) ─────────────

def cam_delay(items, g):
    """d_c = median(arrival - t) over the camera's last 60 items with t <= g; 0 when fewer than 5."""
    ts = [it[2] for it in items]
    j = bisect.bisect_right(ts, g)
    win = [it[1] - it[2] for it in items[max(0, j - 60):j]]
    if len(win) < 5:
        return 0.0
    win.sort()
    return win[len(win) // 2]


def cam_pick(items, g, d):
    for it in reversed(items):
        if min(it[1], it[2] + d) <= g:
            return it
    return None


def newest_t_le(items, g):
    ts = [it[2] for it in items]
    j = bisect.bisect_right(ts, g) - 1
    return items[j] if j >= 0 else None


class GridSampler:
    MARGIN_S = 0.10
    MAX_SLOTS_PER_TICK = 2
    CATCHUP_MAX_S = 0.25
    LEADER_BURST_FRAC = 0.25

    def __init__(self, fps, cameras):
        self.T = 1.0 / fps
        self.cameras = list(cameras)
        self.t0 = None
        self.next_k = 0
        self.lost = 0
        self._last = {c: None for c in self.cameras}
        self.timed_out = 0

    def decide_due(self, now, cams, follower, leader):
        if self.t0 is None:
            self.t0 = now
            return []
        out = []
        while now - (self.t0 + self.next_k * self.T + self.MARGIN_S) > self.CATCHUP_MAX_S:
            self.lost += 1
            self.next_k += 1
        while len(out) < self.MAX_SLOTS_PER_TICK:
            g = self.t0 + self.next_k * self.T
            if g > now:
                break
            ds = {c: cam_delay(cams.get(c) or [], g) for c in self.cameras}
            complete = True
            for c in self.cameras:
                items = cams.get(c) or []
                if not items or min(items[-1][1], items[-1][2] + ds[c]) <= g:
                    complete = False
            if not follower or follower[-1][2] <= g:
                complete = False
            if leader is not None and (not leader or leader[-1][2] <= g):
                complete = False
            timed_out = now >= g + self.MARGIN_S
            if not complete and not timed_out:
                break
            self.next_k += 1
            chosen = {}
            ok = True
            for c in self.cameras:
                it = cam_pick(cams.get(c) or [], g, ds[c])
                if it is None:
                    ok = False
                    break
                last = self._last[c]
                if last is not None and it[0] < last[0]:
                    it = last
                chosen[c] = it
            fol = newest_t_le(follower, g)
            lea = None
            if leader is not None:
                lea = ct._newest_le_backdated(leader, g, now, self.LEADER_BURST_FRAC)
            if not ok or fol is None or (leader is not None and lea is None):
                self.lost += 1
                continue
            for c, it in chosen.items():
                self._last[c] = it
            if timed_out and not complete:
                self.timed_out += 1
            out.append({'g': g, 'cams': chosen, 'fol': fol, 'lea': lea, 'decided_at': now})
        return out


# ───────────── critic's alternative "B3": phase-locked image AT OR BEFORE g, arm data at g ─────────────

class B3Sampler(ct.SlotSampler):
    """The real SlotSampler with two changes (probe only, nothing in the repo):
    (1) follower/leader are the newest at or before the SLOT instant g (LeRobot's arm rule);
    (2) the tracked phase is wrapped into (-(1+HYST)P, +HYST*P) minus half a period, so the
        chosen image lies at or before g except inside the hysteresis band."""
    LO, HI = -1.0, 0.0            # centre window of the image time relative to g, in periods

    def _window(self, c, items, g):
        f_c, locked, half, _b = super()._window(c, items, g)
        ph = self.phi[c] if (locked and self.phi[c] is not None) else -half
        return f_c, locked, half, g + ph + half

    def _complete(self, k, now, cams, follower, leader):
        g = self.slot_time(k)
        for c in self.cameras:
            items = cams.get(c) or []
            if not items:
                return False
            _f, _l, _h, b = self._window(c, items, g)
            if items[-1][2] <= b:
                return False
        for hist in (follower, leader):
            if hist is None:
                continue
            if not hist or hist[-1][2] <= g:
                return False
        return True

    def _decide(self, k, now, cams, follower, leader):
        g = self.slot_time(k)
        chosen = {}
        for c in self.cameras:
            items = cams.get(c) or []
            f_c, locked, half, b = self._window(c, items, g)
            self.locked[c] = locked
            it = ct._newest_le(items, b, now)
            if it is None:
                return None
            last = self._last_item[c]
            if last is not None and it[0] < last[0]:
                it = last
            chosen[c] = (it, locked, half, f_c)
        fol = ct._newest_le(follower or [], g, now)
        if fol is None:
            return None
        lea = None
        if leader is not None:
            lea = ct._newest_le_backdated(leader, g, now, self.LEADER_BURST_FRAC)
            if lea is None:
                return None
        out = {'k': k, 'g': g, 'r': g, 'cams': {}, 'fol': fol, 'lea': lea, 'gaps': {}}
        for c, (it, locked, half, f_c) in chosen.items():
            seq = it[0]
            rep = seq <= self.last_seq[c]
            out['cams'][c] = {'item': it, 'repeat': rep, 'skip': 0, 'locked': locked, 'rate': f_c, 'step': 1}
            if not rep:
                e = it[2] - g
                P = 2.0 * half
                lo, hi = -P * (1.0 + self.HYST), P * self.HYST
                if self.phi[c] is None or not locked:
                    ph = e
                    while ph > 0.0:
                        ph -= P
                    while ph <= -P:
                        ph += P
                    self.phi[c] = ph
                else:
                    if f_c:
                        m_ = max(1, round(f_c * self.T))
                        self.phi[c] += (m_ / f_c - self.T)
                    self.phi[c] += self.ALPHA * (e - self.phi[c])
                    if self.phi[c] > hi:
                        self.phi[c] -= P
                    elif self.phi[c] < lo:
                        self.phi[c] += P
                self.last_seq[c] = seq
                self._last_item[c] = it
        return out


# ───────────── drivers ─────────────

def ticks(rng, fps, dur, tick_sd, stall=None, start=None):
    T = 1 / fps
    ph = rng.random() * T if start is None else start
    k, last = 0, -1.0
    while True:
        k += 1
        now = max(last + 1e-6, ph + k * T + abs(rng.gauss(0, tick_sd)))
        if stall and stall[0] <= now < stall[1]:
            now = stall[1]
        if now >= dur:
            return
        if now <= last:
            continue
        last = now
        yield now


def run_recorder(feed, sampler, fps, dur, rng, tick_sd=0.002, stall=None):
    rows = []
    for now in ticks(rng, fps, dur, tick_sd, stall):
        feed.advance(now)
        for d in sampler.decide_due(now, *feed.snaps()):
            cams = d['cams']
            get = (lambda v: v['item']) if isinstance(next(iter(cams.values())), dict) else (lambda v: v)
            rows.append({'g': d['g'], 'img': {n: get(v)[3]['e'] for n, v in cams.items()},
                         'img_i': {n: get(v)[3]['i'] for n, v in cams.items()},
                         'img_arr': {n: get(v)[1] for n, v in cams.items()},
                         'st': d['fol'][3]['e'], 'st_i': d['fol'][3]['i'],
                         'ac': d['lea'][3]['e'] if d.get('lea') else None,
                         'ac_i': d['lea'][3]['i'] if d.get('lea') else None,
                         'decided_at': d.get('decided_at')})
    return rows


def run_inference_newest(feed, fps, dur, rng, tick_sd=0.002, stall=None):
    """WP-2's inference rule: each camera's newest delivered frame + newest follower at the tick."""
    rows = []
    for now in ticks(rng, fps, dur, tick_sd, stall, start=1.0 + rng.random() / fps):
        feed.advance(now)
        cams, fol, _ = feed.snaps()
        if any(not c for c in cams.values()) or not fol:
            continue
        rows.append({'g': now, 'img': {n: c[-1][3]['e'] for n, c in cams.items()},
                     'img_i': {n: c[-1][3]['i'] for n, c in cams.items()},
                     'st': fol[-1][3]['e'], 'st_i': fol[-1][3]['i'], 'ac': None})
    return rows


def pct(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(p / 100 * (len(s) - 1)))))]


def w1(a, b, n=400):
    a, b = sorted(a), sorted(b)
    return st.mean(abs(pct(a, 100 * i / (n - 1)) - pct(b, 100 * i / (n - 1))) for i in range(n))


def age_list(rows, cam, skip=30):
    return [1000 * (r['st'] - r['img'][cam]) for r in rows[skip:]]


def alias_stats(rows, cam, cam_hz, fps, skip=30, win_s=1.0):
    rows = rows[skip:]
    idx = [r['img_i'][cam] for r in rows]
    steps = [b - a for a, b in zip(idx, idx[1:])]
    rep = [1 if s <= 0 else 0 for s in steps]
    skp = [max(0, s - 1) for s in steps]
    n = len(steps)
    honest = n * abs(1 - cam_hz / fps)
    excess = 100 * (sum(rep) + sum(skp) - honest) / n
    w = int(win_s * fps)
    worst = 0.0
    bad_windows = 0
    nwin = 0
    for i in range(0, n - w, w):
        nwin += 1
        frac = (sum(rep[i:i + w]) + sum(skp[i:i + w])) / w
        worst = max(worst, frac)
        if frac >= 0.20:
            bad_windows += 1
    return {'excess_%': excess, 'rep_%': 100 * sum(rep) / n, 'worst_1s_%': 100 * worst,
            'bad_1s_windows_%': 100 * bad_windows / max(1, nwin)}


def arm_stats(rows, fps, skip=30):
    rows = rows[skip:]
    out = {}
    si = [r['st_i'] for r in rows]
    out['state_dup_%'] = 100 * sum(1 for a, b in zip(si, si[1:]) if b == a) / (len(si) - 1)
    if rows[0].get('ac_i') is not None:
        ai = [r['ac_i'] for r in rows]
        out['action_dup_%'] = 100 * sum(1 for a, b in zip(ai, ai[1:]) if b == a) / (len(ai) - 1)
        ac = [r['ac'] for r in rows]
        res = [a - k / fps for k, a in enumerate(ac)]
        m = st.mean(res)
        out['action_grid_sd_ms'] = 1000 * st.pstdev(res)
        out['action_grid_max_ms'] = 1000 * max(abs(x - m) for x in res)
    return out
