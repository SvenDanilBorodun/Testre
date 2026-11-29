"""fold-B probe 2 (spec B rev 4, after the independent check): the final runaway rule
   trip <=> torqued and outside band and (armed or wrong_way(goal_eff, present, 2048)), confirmed on TWO consecutive
   samples (20 ms) so one undetected corrupt reply cannot switch a joint off; armed set the first cycle inside the band
   after an off->on transition, never cleared by a redundant ENERGISE of a torqued joint.
Checks: (a) every in-window pair and band state never trips; (b) a service-path energise from outside the band with
the driver's legal goals never trips; (c) every seam crossing of an ARMED joint trips within two cycles; (d) an UNARMED
joint (energised outside the band) pushed across the seam trips; (e) single corrupt out-of-band samples never trip."""
import math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'robotis_ai_setup', 'tests'))
import test_feetech_bus as t  # noqa: E402
ns = t._load_node_functions(); fb = t.fb
ww = ns['wrong_way_joints']; BAND = ns['BOOT_POSITION_TOLERANCE_TICKS']
wins = [fb.position_limit_window(lo, hi, s) for (lo, hi), s in zip(ns['JOINT_LIMITS_RAD'], ns['JOINT_SIGNS'])]
def band(lo, hi): return max(lo - BAND, 0), min(hi + BAND, 4095)
def inband(p, lo, hi):
    a, b = band(lo, hi); return a <= p <= b
def wrong(g, p): return bool(ww({1: g}, {1: p}, threshold=2048))
class Guard:
    def __init__(s, lo, hi): s.lo, s.hi, s.armed, s.run = lo, hi, False, 0
    def step(s, goal_eff, p):
        if inband(p, s.lo, s.hi): s.armed = True
        cand = (not inband(p, s.lo, s.hi)) and (s.armed or wrong(goal_eff, p))
        s.run = s.run + 1 if cand else 0
        return s.run >= 2
# (a) in-window and band states (stride 3 for speed: candidates depend on present only when armed)
trips = 0; n = 0
for lo, hi in wins:
    a, b = band(lo, hi)
    for p in range(a, b + 1, 3):
        for g in range(lo, hi + 1, 37):
            n += 1; gd = Guard(lo, hi); gd.armed = True
            trips += gd.step(g, p) or gd.step(g, p)
print('(a) in-band states', n, 'trips', trips)
# (b) service-path energise from outside the band, goal_eff = clamp(present) as the seed gives, pulled in at 200 ticks/s
bad = 0; cases = 0
for lo, hi in wins:
    a, b = band(lo, hi)
    starts = [x for x in range(0, 4096, 9) if not (a <= x <= b)]
    for p0 in starts:
        if min(p0, 4095 - p0) < 40: continue            # the driver's edge guard refuses these
        g = min(max(p0, lo), hi)
        if wrong(g, p0): continue                       # the driver's post-energise check aborts these (G6)
        cases += 1; gd = Guard(lo, hi); p = float(p0)
        for k in range(2000):
            step = math.copysign(min(2.0, abs(g - p)), g - p)
            p += step
            if gd.step(g, int(round(p))): bad += 1; break
            if abs(g - p) < 1: break
print('(b) legal out-of-band energise pull-ins', cases, 'trips', bad)
# (c) armed seam crossings and (d) unarmed crossings
tick_per_rad = 4096 / (2 * math.pi)
late = 0; total = 0; unarmed_ok = 0; unarmed_total = 0
for lo, hi in wins:
    for side in ('hi', 'lo'):
        start, sign = (hi - 5, 1) if side == 'hi' else (lo + 5, -1)
        for v in (0.5, 2, 5, 10, 20, 44.5):
            step = v * tick_per_rad * 0.01 * sign
            gd = Guard(lo, hi); goal = start; u = float(start); crossed = None; trip = None
            for k in range(1, 900):
                u += step
                if crossed is None and (u >= 4096 or u < 0): crossed = k
                p = int(math.floor(u % 4096))
                if trip is None and gd.step(goal, p): trip = k
                if crossed and k > crossed + 4: break
            if crossed is None: continue
            total += 1
            if trip is None or trip > crossed + 2: late += 1
print('(c) armed crossings', total, 'trip later than two cycles after the crossing:', late)
# (d) an unarmed joint: energised outside its band (legal), then forced across the seam from that side
for lo, hi in wins:
    a, b = band(lo, hi)
    for p0 in (b + 60, a - 60):
        if p0 < 40 or p0 > 4055: continue
        g = min(max(p0, lo), hi)
        if wrong(g, p0): continue
        unarmed_total += 1
        gd = Guard(lo, hi)
        direction = 1 if p0 > b else -1
        u = float(p0); tripped = False; crossed = False
        for k in range(600):
            u += 25 * direction                          # pushed away from the window, through the seam
            if u >= 4096 or u < 0: crossed = True
            p = int(math.floor(u % 4096))
            if gd.step(g, p): tripped = crossed; break
        unarmed_ok += tripped
print('(d) unarmed joints forced across the seam', unarmed_total, 'tripped after crossing:', unarmed_ok)
# (e) one corrupt out-of-band sample in an otherwise in-window stream never trips
e_bad = 0
for lo, hi in wins:
    gd = Guard(lo, hi); g = (lo + hi) // 2
    for k in range(300):
        p = 100 if k % 50 == 25 else g
        if lo <= 100 <= hi: p = g
        if gd.step(g, p): e_bad += 1; break
print('(e) single corrupt samples that tripped:', e_bad)
