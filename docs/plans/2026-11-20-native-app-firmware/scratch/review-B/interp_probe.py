"""Review-B: re-derive D-B7 / P10. Driver = interpolate in radians per sample, clamp to JOINT_LIMITS_RAD,
rad_to_command_tick. Kernel model = waypoints converted to ticks, int64 interpolation with round-half-away,
per-cycle command clamp [m, 4095-m]. Three kernel variants: (A) waypoint ticks from UNCLAMPED radians clipped to
register (no radian clamp), (B) waypoints radian-clamped only at waypoints, (C) B + subdivision at the radian-limit
crossing (the spec's D-B7)."""
import math, random
from drv_load import NS
interp, r2t, r2c, LIM, RPT = NS['interpolate_trajectory'], NS['rad_to_tick'], NS['rad_to_command_tick'], NS['JOINT_LIMITS_RAD'], NS['RAD_PER_TICK']
M = 128
def div_rha(n, d):
    q = abs(n) * 2 + d
    r = q // (2 * d)
    return r if n >= 0 else -r
def kernel_goal(wps, tau_us):
    # wps: list of (t_us, tick); JUMP semantics; before t0 -> p0, after last -> p_last
    if tau_us <= wps[0][0]: g = wps[0][1]
    elif tau_us >= wps[-1][0]: g = wps[-1][1]
    else:
        for (ta, pa), (tb, pb) in zip(wps, wps[1:]):
            if ta <= tau_us <= tb:
                g = pa + div_rha((pb - pa) * (tau_us - ta), tb - ta); break
    return max(M, min(4095 - M, g))
def driver_goal(pts, j, tau):
    q = interp([([p], t) for t, p in pts], tau)[0]
    lo, hi = LIM[j]
    return r2c(max(lo, min(hi, q)), 1)
def subdivide(pts, j):
    lo, hi = LIM[j]
    out = [pts[0]]
    for (ta, qa), (tb, qb) in zip(pts, pts[1:]):
        for lim in sorted((lo, hi), key=lambda L: (L - qa) / (qb - qa) if qb != qa else 9):
            if qb != qa and (qa - lim) * (qb - lim) < 0:
                s = (lim - qa) / (qb - qa)
                out.append((ta + s * (tb - ta), lim))
        out.append((tb, qb))
    return out
def to_wps(pts, j, clamp_rad):
    lo, hi = LIM[j]
    return [(round(t * 1e6), r2t(max(lo, min(hi, q)) if clamp_rad else q, 1)) for t, q in pts]
random.seed(7)
worst = {'inband': 0, 'B_cross': 0, 'C_cross': 0}; n = 0
for trial in range(4000):
    j = random.randrange(6); lo, hi = LIM[j]
    k = random.randrange(2, 12); t = 0.0; pts = []
    span = hi - lo
    for _ in range(k):
        t += random.choice((1/30, 1/25, 0.04, 0.1, 0.25, 0.5))
        pts.append((t, random.uniform(lo, hi)))
    pts_x = [(tt, q + random.uniform(-0.6, 0.6)) for tt, q in pts]      # may cross the limits
    wA = to_wps(pts, j, True); wB = to_wps(pts_x, j, True); wC = to_wps(subdivide(pts_x, j), j, True)
    # strictly increasing us after subdivision?
    if any(b[0] <= a[0] for a, b in zip(wC, wC[1:])):
        wC = [w for i, w in enumerate(wC) if i == 0 or w[0] > wC[i-1][0]]
    T = pts[-1][0] + 0.2
    for c in range(int(T * 100) + 1):
        tau = c * 0.01; n += 1
        worst['inband'] = max(worst['inband'], abs(driver_goal(pts, j, tau) - kernel_goal(wA, round(tau * 1e6))))
        d = driver_goal(pts_x, j, tau)
        worst['B_cross'] = max(worst['B_cross'], abs(d - kernel_goal(wB, round(tau * 1e6))))
        worst['C_cross'] = max(worst['C_cross'], abs(d - kernel_goal(wC, round(tau * 1e6))))
print('samples', n, 'max |driver - kernel| ticks:', worst)
# worst theoretical waypoint-only-clamp error for the driver's joints: a segment from the limit-side to far beyond
