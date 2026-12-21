"""A Feetech STS position-mode servo model (float, 1 kHz), vectorised over joints/episodes.

Two stages, each a documented ASSUMPTION (the Feetech firmware is closed; see RESEARCH.md §2.4):

1. Profile planner inside the servo, fed by the Goal_Position register g (ticks), the Acceleration register
   (units of 100 steps/s^2, ST memory table; 0 = maximum) and Goal_Speed (steps/s, 0 = maximum):
     'vc'      velocity-continuous, can-stop-at-goal planner: every internal tick the reference velocity moves
               by at most A*dt towards sign(d)*min(Vmax, sqrt(2*A*|d|)), d = g - r.  A new goal mid-motion is
               re-planned from the CURRENT reference velocity (Dynamixel-style).  This is the planner that best
               explains the SO-100 data (fit_servo.py).
     'restart' the same, but the reference velocity restarts from 0 whenever the goal register changes
               (refuted at Acceleration 254 by the SO-100 data: it caps a 30 Hz stream at ~0.64 rad/s while the
               follower states reach 2.95 rad/s; kept as a sensitivity case only).
     'none'    no planner (Acceleration 0 read as 'unlimited'): the reference jumps to the goal, rate-limited
               by Vmax only.
2. Inner position loop on the motor (fitted): th'' = wn^2 (r - th) + 2 zeta wn (kappa r' - th'), with the motor
   speed |th'| <= Vm and |th''| <= Am, a dead zone of `db` ticks (factory 1) on the error, and an integer encoder.

Units: ticks, seconds.  One tick = 2*pi/4096 rad.
"""
import numpy as np

TICK = 2 * np.pi / 4096.0          # rad per tick
ACC_UNIT = 100.0                   # steps/s^2 per Acceleration LSB (ST memory table: 8.7 deg/s^2)


def acc_reg_to_ticks(acc_reg):
    """Acceleration register -> ticks/s^2 (0 = unlimited -> inf)."""
    return np.inf if acc_reg == 0 else ACC_UNIT * acc_reg


class Servo:
    """N independent servos.  step(goal_ticks) advances `n_sub` internal ticks of `dt`."""

    def __init__(self, n, th0, *, acc_reg=50, goal_speed=2840, planner='vc', wn=60.0, zeta=0.9, kappa=0.0,
                 vm=4.7 / TICK, am=400.0 / TICK, db=1.0, dt=1e-3, bias=None):
        self.n = n
        self.dt = dt
        self.th = np.asarray(th0, dtype=float).copy()          # true angle (ticks, continuous)
        self.w = np.zeros(n)                                   # true velocity
        self.r = self.th.copy()                                # planner reference
        self.vr = np.zeros(n)
        self.g_last = np.round(self.th)
        self.set_regs(acc_reg, goal_speed)
        self.planner = planner
        self.wn, self.zeta, self.kappa = wn, zeta, kappa
        self.vm, self.am, self.db = vm, am, db
        self.bias = np.zeros(n) if bias is None else np.asarray(bias, float)
        self.r_prev = self.r.copy()

    def set_regs(self, acc_reg, goal_speed):
        self.A = acc_reg_to_ticks(acc_reg)
        self.V = np.inf if goal_speed == 0 else float(goal_speed)

    def _plan(self, g):
        dt = self.dt
        if self.planner == 'none' or not np.isfinite(self.A):
            vmax = self.V if np.isfinite(self.V) else self.vm
            step = np.clip(g - self.r, -vmax * dt, vmax * dt)
            self.vr = step / dt
            self.r = self.r + step
            return
        if self.planner == 'restart':
            changed = g != self.g_last
            self.vr = np.where(changed, 0.0, self.vr)
        d = g - self.r
        vt = np.sign(d) * np.minimum(self.V, np.sqrt(2.0 * self.A * np.abs(d)))
        dv = np.clip(vt - self.vr, -self.A * dt, self.A * dt)
        self.vr = self.vr + dv
        r_new = self.r + self.vr * dt
        # do not pass the goal by more than one internal step (discrete planner arrival)
        crossed = np.sign(g - r_new) != np.sign(d)
        settle = crossed & (np.abs(self.vr) <= self.A * dt * 2)
        self.r = np.where(settle, g, r_new)
        self.vr = np.where(settle, 0.0, self.vr)

    def step(self, goal_ticks, n_sub):
        """Hold Goal_Position = goal_ticks (int array) for n_sub internal ticks; return true angle trace end."""
        g = np.asarray(goal_ticks, dtype=float)
        for _ in range(n_sub):
            self.r_prev = self.r.copy()
            self._plan(g)
            self.g_last = g
            rd = (self.r - self.r_prev) / self.dt
            e = self.r - self.th
            e = np.where(np.abs(e) <= self.db, 0.0, e - np.sign(e) * self.db)
            acc = self.wn ** 2 * (e + self.bias) + 2 * self.zeta * self.wn * (self.kappa * rd - self.w)
            acc = np.clip(acc, -self.am, self.am)
            self.w = np.clip(self.w + acc * self.dt, -self.vm, self.vm)
            self.th = self.th + self.w * self.dt
        return self.th

    def present(self):
        """Present_Position as the encoder reports it (integer ticks)."""
        return np.round(self.th)
