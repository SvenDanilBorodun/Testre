"""Revision 2 of the board tracker (the fixes of REVIEW-CRITIC B1, M5, m1, m2, m5), integer only.

Differences from `tracker.TrackerI` (revision 1, kept unchanged for reproducibility):
  * per-joint limits (V, A, J) and per-joint stop limits (A_s, J_s);
  * two laws per joint and cycle, chosen by the target generator:
      TRACK  the revision-1 law towards (p_t, v_t);
      BRAKE  brake in place: the target is the tracker's OWN position, re-read EVERY cycle, v_t = 0, at the stop
             limits.  It decelerates to rest and stays: it never returns to an earlier target (B1, m1);
  * the clamp band [lo, hi] (Q8) is a hard state bound (anti-windup) AND a braking constraint: v_des never exceeds
    the speed from which the joint can still stop at the band edge (m2);
  * `isqrt32_ok()` proves at render time that the radicand stays below 2^31 for this arm's limits and band, so the
    firmware may use a 16-iteration 32-bit integer square root (m5).

Units: Q8 ticks (p), Q8 ticks/cycle (v), Q8 ticks/cycle^2 (a), cycle h = 10 ms.  `sim/c/bp_track2.c` is the C port.
"""
from tracker import H, Q, div_rha, isqrt

TRACK, BRAKE = 0, 1


class Limits2:
    """Per-joint limits in physical units (ticks/s^k); scalars broadcast to every joint."""

    def __init__(self, n, V, A, J, A_s=None, J_s=None, T_V=0.02, T_LIN=0.08, lo=128, hi=4095 - 128):
        def vec(x):
            return [float(x)] * n if not hasattr(x, '__len__') else [float(v) for v in x]
        self.n = n
        self.V, self.A, self.J = vec(V), vec(A), vec(J)
        self.A_s = vec(A if A_s is None else A_s)
        self.J_s = vec(J if J_s is None else J_s)
        self.T_V, self.T_LIN = T_V, T_LIN
        self.lo, self.hi = vec(lo), vec(hi)


def _q(x, scale):
    return max(1, round(x * scale))


class _Law:
    """The integer constants of one limit set for one joint."""

    def __init__(self, V, A, J, nv):
        self.Vq = _q(V, H * Q)
        self.Aq = _q(A, H * H * Q)
        self.Jq = _q(J, H ** 3 * Q)
        self.Ac = (self.Aq * self.Aq) // (2 * self.Jq) + self.Aq * nv
        self.Ac2 = self.Ac * self.Ac
        # the band-edge constraint assumes the worst acceleration (a full A toward the edge, reversed at J):
        # twice the jerk term, so the stop fits from any (v, a) the law can be in (fuzzed in setpoint_validate.py)
        self.Ae = (self.Aq * self.Aq) // self.Jq + self.Aq * nv
        self.Ae2 = self.Ae * self.Ae

    def brake_speed(self, d):
        """Largest speed (Q8 ticks/cycle) from which a jerk-limited stop fits in d >= 0 (Q8 ticks)."""
        return isqrt(self.Ac2 + 2 * d * self.Aq) - self.Ac

    def edge_speed(self, d):
        """The same with the acceleration-reversal reaction (Ae): the band-edge constraint."""
        return isqrt(self.Ae2 + 2 * d * self.Aq) - self.Ae


class TrackerI2:
    def __init__(self, n, p0_ticks, lim):
        self.n = n
        self.nv = max(1, round(lim.T_V / H))
        self.nlin = max(1, round(lim.T_LIN / H))
        self.law = [_Law(lim.V[j], lim.A[j], lim.J[j], self.nv) for j in range(n)]
        self.stop = [_Law(lim.V[j], lim.A_s[j], lim.J_s[j], self.nv) for j in range(n)]
        self.lo = [int(round(lim.lo[j])) * Q for j in range(n)]
        self.hi = [int(round(lim.hi[j])) * Q for j in range(n)]
        self.p = [min(max(int(x) * Q, self.lo[j]), self.hi[j]) for j, x in enumerate(p0_ticks)]
        self.v = [0] * n
        self.a = [0] * n

    def isqrt32_ok(self):
        """True iff every radicand this tracker can form is below 2^31 (band width bounds d)."""
        worst = 0
        for j in range(self.n):
            d = self.hi[j] - self.lo[j]
            for L in (self.law[j], self.stop[j]):
                worst = max(worst, L.Ac2 + 2 * d * L.Aq, L.Ae2 + 2 * d * L.Aq)
        return worst < (1 << 31), worst

    @staticmethod
    def _c(x, lo, hi):
        return lo if x < lo else hi if x > hi else x

    def step_q(self, pt_q, vt_q, laws):
        """One cycle.  pt_q / vt_q: Q8 target and its velocity (ignored under BRAKE); laws: TRACK or BRAKE per joint.
        Returns the Goal_Position ticks to write this cycle."""
        c = self._c
        goals = []
        for j in range(self.n):
            p = self.p[j] + self.v[j]
            if p < self.lo[j] or p > self.hi[j]:          # anti-windup: the band is a hard bound
                p = c(p, self.lo[j], self.hi[j])
                if (p == self.hi[j] and self.v[j] > 0) or (p == self.lo[j] and self.v[j] < 0):
                    self.v[j] = 0
                    self.a[j] = 0
            self.p[j] = p
            goals.append(div_rha(p, Q))
            if laws[j] == BRAKE:
                L = self.stop[j]
                v_des = 0                                  # target = own position, re-read every cycle
            else:
                L = self.law[j]
                e = int(pt_q[j]) - p
                d = e if e >= 0 else -e
                w_b = L.brake_speed(d)
                w_l = d // self.nlin
                w = w_b if w_b < w_l else w_l
                v_des = c(int(vt_q[j]) + (w if e >= 0 else -w), -L.Vq, L.Vq)
                # m2: never faster than a stop at the band edge allows
                up = L.edge_speed(self.hi[j] - p)
                dn = L.edge_speed(p - self.lo[j])
                v_des = c(v_des, -dn, up)
            a_des = c(div_rha(v_des - self.v[j], self.nv), -L.Aq, L.Aq)
            a = c(a_des, self.a[j] - L.Jq, self.a[j] + L.Jq)
            self.v[j] = c(self.v[j] + a, -L.Vq, L.Vq)
            self.a[j] = a
        return goals
