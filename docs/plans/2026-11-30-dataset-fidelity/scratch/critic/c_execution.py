"""Critic probe: execution parity under the servo profile the shipped xacro REALLY selects.

omx_f.ros2_control.xacro sets Drive Mode 4 on every follower servo = bit 2 = TIME-based profile
(ROBOTIS e-manual XL430-W250): Profile Velocity 50 = 50 ms profile span (t3), Profile
Acceleration 25 = 25 ms acceleration time (t1). A new Goal re-plans from the present profile
velocity ("velocity is adjusted smoothly").

Two servo models are run side by side:
  V = the architect's velocity-based reading (1.199 rad/s, 9.363 rad/s^2)   [refuted by Drive Mode 4]
  T = time-based 50/25 ms; variant T-rw: every 100 Hz write re-plans even when the goal value
      is unchanged (firmware behaviour unknown here), variant T-chg: only a changed goal re-plans.
JTC (4.36.0 / 4.39.0 source): a new message starts from the MEASURED state at its first sample;
linear; the command written is the sample one update period AHEAD (command_next_).
"""
import math, random, statistics as st, sys

FPS = 30.0
DT = 0.001
VMAX = 50 * 0.229 * 2 * math.pi / 60
AMAX = 25 * 214.577 * 2 * math.pi / 3600


def demo(rng, dur, vpeak):
    pts = [(0.0, 0.0)]
    t, x = 0.0, 0.0
    while t < dur:
        tgt = max(-1.2, min(1.2, x + rng.uniform(-0.9, 0.9)))
        d = abs(tgt - x)
        T = max(0.25, 1.875 * d / vpeak)
        hold = rng.uniform(0.1, 0.6)
        pts.append((t + T, tgt)); pts.append((t + T + hold, tgt))
        t += T + hold; x = tgt
    def L(tt):
        for (ta, xa), (tb, xb) in zip(pts, pts[1:]):
            if ta <= tt <= tb:
                if tb == ta or xa == xb:
                    return xa
                s = (tt - ta) / (tb - ta)
                return xa + (xb - xa) * (10 * s**3 - 15 * s**4 + 6 * s**5)
        return pts[-1][1]
    return L


class ServoV:                       # the architect's model, verbatim logic
    def __init__(self, tau):
        self.p = self.v = self.x = 0.0; self.goal = 0.0; self.tau = tau
    def write(self, g, t):
        self.goal = g
    def step(self, t, dt):
        e = self.goal - self.p
        vdes = math.copysign(min(VMAX, math.sqrt(2 * AMAX * abs(e))), e) if abs(e) > 1e-9 else 0.0
        dv = max(-AMAX * dt, min(AMAX * dt, vdes - self.v))
        self.v += dv; self.p += self.v * dt
        if (self.goal - self.p) * e < 0:
            self.p, self.v = self.goal, 0.0
        self.x += (self.p - self.x) * dt / self.tau


class ServoT:                       # time-based profile t3 = 50 ms, t1 = 25 ms
    T3, T1 = 0.050, 0.025
    def __init__(self, tau, replan_on_same):
        self.p = self.v = self.x = 0.0; self.goal = 0.0; self.tau = tau
        self.rs = replan_on_same
        self.plan = None             # (t0, p0, v0, V, goal)
    def write(self, g, t):
        if g == self.goal and not self.rs:
            return
        self.goal = g
        d = g - self.p
        V = (d - self.v * self.T1 / 2) / (self.T3 - self.T1)
        self.plan = (t, self.p, self.v, V, g)
    def step(self, t, dt):
        if self.plan is not None:
            t0, p0, v0, V, g = self.plan
            el = t + dt - t0
            T1, T3 = self.T1, self.T3
            if el >= T3:
                self.p, self.v = g, 0.0; self.plan = None
            else:
                if el < T1:
                    v = v0 + (V - v0) * el / T1
                    p = p0 + v0 * el + (V - v0) * el * el / (2 * T1)
                elif el < T3 - T1:
                    v = V; p = p0 + (v0 + V) / 2 * T1 + V * (el - T1)
                else:
                    r = T3 - el
                    v = V * r / T1
                    p = g - V * r * r / (2 * T1)
                self.p, self.v = p, v
        self.x += (self.p - self.x) * dt / self.tau if self.tau > 0 else (self.p - self.x)


def run(L, dur, mode, mk):
    s = mk()
    T = 1 / FPS
    xs, goals = [], []
    traj = None; pending = []; k_next = 0
    n = int(dur / DT)
    for i in range(n):
        t = i * DT
        if mode == 'teleop':
            if i % 10 == 0:
                pending.append((t + 0.0015, L(t), 0.0))
        else:
            while k_next * T <= t:
                a = L(k_next * T)
                if mode == 'tfs':
                    pending.append((t + 0.0005, a, 1.5 / FPS))
                elif mode == 'tfs0':
                    pending.append((t + 0.0005, a, 0.0))
                elif mode == 'up100':
                    a1 = L((k_next + 1) * T)
                    for j in range(3):
                        pending.append((t + j * T / 3 + 0.0005, a + (a1 - a) * j / 3, 0.0))
                k_next += 1
        if i % 10 == 0:
            ready = [m for m in pending if m[0] <= t]
            if ready:
                m = ready[-1]
                pending = [p for p in pending if p[0] > t]
                traj = [t, None, m[1], m[2]]
            if traj is not None:
                if traj[1] is None:
                    traj[1] = s.x
                el = t - traj[0] + 0.010          # command_next_: one period ahead
                if traj[3] <= 0 or el >= traj[3]:
                    g = traj[2]
                else:
                    g = traj[1] + (traj[2] - traj[1]) * el / traj[3]
                s.write(g, t)
        s.step(t, DT)
        xs.append(s.x)
    return xs


def rms(v):
    return math.sqrt(st.mean([x * x for x in v]))


def main():
    models = {
        'V  velocity-based 1.2 rad/s (architect)': lambda tau: (lambda: ServoV(tau)),
        'T-chg time-based 50/25 ms, re-plan on change': lambda tau: (lambda: ServoT(tau, False)),
        'T-rw  time-based 50/25 ms, re-plan every write': lambda tau: (lambda: ServoT(tau, True)),
    }
    for name, mk in models.items():
        print(f'\n### servo model: {name}')
        for vdemo in (0.5, 0.9, 2.0):
            for tau in (0.010, 0.025):
                errs = {m: [] for m in ('tfs', 'tfs0', 'up100')}
                lag = {m: [] for m in ('teleop', 'tfs', 'tfs0', 'up100')}
                vmax_seen = {m: 0.0 for m in ('teleop', 'tfs', 'tfs0', 'up100')}
                jerk = {m: [] for m in ('teleop', 'tfs', 'tfs0', 'up100')}
                for seed in range(6):
                    L = demo(random.Random(seed), 30.0, vdemo)
                    frames = [int(k / FPS / DT) for k in range(int(1 * FPS), int(29 * FPS))]
                    res = {m: run(L, 30.0, m, mk(tau)) for m in ('teleop', 'tfs', 'tfs0', 'up100')}
                    for m, xm in res.items():
                        lag[m] += [L(i * DT) - xm[i] for i in frames]
                        v = [(b - a) / DT for a, b in zip(xm, xm[1:])]
                        acc = [(b - a) / DT for a, b in zip(v, v[1:])]
                        vmax_seen[m] = max(vmax_seen[m], max(abs(x) for x in v))
                        jerk[m].append(rms(acc[1000:29000]))
                        if m != 'teleop':
                            errs[m] += [xm[i] - res['teleop'][i] for i in frames]
                row = f' demo peak {vdemo} rad/s tau {1000*tau:.0f} ms | teleop a-s rms {1000*rms(lag["teleop"]):6.1f} acc-rms {st.mean(jerk["teleop"]):6.1f}'
                for m in ('tfs', 'tfs0', 'up100'):
                    row += (f' | {m}: vs-rec rms {1000*rms(errs[m]):6.1f} max {1000*max(abs(x) for x in errs[m]):6.1f} '
                            f'acc-rms {st.mean(jerk[m]):6.1f}')
                print(row)


def step_response():
    """A single 0.5 rad jump in the commanded action (first inference row far from the present
    pose, or an outlier row): peak follower velocity under each servo model and execution mode."""
    print('\n### 0.5 rad step in the action at t = 1 s: peak follower speed (rad/s), time to 90 %')
    def L(t):
        return 0.5 if t >= 1.0 else 0.0
    for name, mk in (('V  (architect)', lambda: ServoV(0.010)), ('T-chg', lambda: ServoT(0.010, False)),
                     ('T-rw', lambda: ServoT(0.010, True))):
        for m in ('teleop', 'tfs', 'tfs0'):
            xs = run(L, 2.5, m, mk)
            v = [(b - a) / DT for a, b in zip(xs, xs[1:])]
            t90 = next((i * DT - 1.0 for i, x in enumerate(xs) if x >= 0.45), float('nan'))
            print(f'   {name:14s} {m:7s} peak speed {max(v):6.2f} rad/s  t90 {1000*t90:6.0f} ms')


if __name__ == '__main__':
    main()
    step_response()
