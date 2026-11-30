"""Probe: does a PERFECT policy (it outputs exactly the recorded action rows) reproduce the
recorded follower states, when its actions go through today's inference execution path?

Model (PLAUSIBLE, not measured; the rig measures it):
- Servo: Dynamixel velocity-based profile from the shipped follower xacro: Profile Velocity 50
  (x 0.229 rpm = 1.199 rad/s), Profile Acceleration 25 (x 214.577 rev/min^2 = 9.363 rad/s^2);
  on every Goal write the profile re-plans from its own current state (online trapezoid,
  1 kHz); the motor follows the profile with a first-order lag TAU_MOTOR.
- ros2_control 100 Hz: each cycle reads the motor, the JTC samples its active trajectory and
  writes the Goal. JTC 4.39 (CONFIRMED from its source): a new message's interpolation starts at
  its first sample from the MEASURED state (interpolate_from_desired_state=false), linear (no
  velocities in the point); time_from_start 0 -> the point itself at once.
- Teleop (the recording): the leader read at 100 Hz, ~1.5 ms DDS, time_from_start 0.
- Inference: one action row per tick at FPS, rows = the recorded action grid (leader at the
  slot instant), published with time_from_start = 1.5/FPS (today), 0, or upsampled to 100 Hz.
Metric: follower position in each inference mode minus the recorded follower position, at the
recorded frame instants (what the policy will observe vs what it was trained on).
"""
import math
import random
import statistics as st

FPS = 30.0
VMAX = 50 * 0.229 * 2 * math.pi / 60          # rad/s
AMAX = 25 * 214.577 * 2 * math.pi / 3600       # rad/s^2
DT = 0.001


def demo(rng, dur, vmax_demo):
    """min-jerk moves between random targets (one joint, rad)."""
    pts = [(0.0, 0.0)]
    t, x = 0.0, 0.0
    while t < dur:
        tgt = max(-1.2, min(1.2, x + rng.uniform(-0.9, 0.9)))
        d = abs(tgt - x)
        T = max(0.4, 1.875 * d / vmax_demo)        # min-jerk peak speed = 1.875 d / T
        hold = rng.uniform(0.1, 0.6)
        pts.append((t + T, tgt))
        pts.append((t + T + hold, tgt))
        t += T + hold
        x = tgt

    def L(tt):
        for (ta, xa), (tb, xb) in zip(pts, pts[1:]):
            if ta <= tt <= tb:
                if tb == ta or xa == xb:
                    return xa
                s = (tt - ta) / (tb - ta)
                return xa + (xb - xa) * (10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5)
        return pts[-1][1]
    return L


class Servo:
    def __init__(self, tau):
        self.p = self.v = self.x = 0.0
        self.goal = 0.0
        self.tau = tau

    def step(self, dt):
        e = self.goal - self.p
        vdes = math.copysign(min(VMAX, math.sqrt(2 * AMAX * abs(e))), e) if abs(e) > 1e-9 else 0.0
        dv = max(-AMAX * dt, min(AMAX * dt, vdes - self.v))
        self.v += dv
        self.p += self.v * dt
        if (self.goal - self.p) * e < 0:            # overshoot of the goal: settle
            self.p, self.v = self.goal, 0.0
        self.x += (self.p - self.x) * dt / self.tau


def run(L, dur, mode, tau, lead_lat=0.0015, rng=None):
    """Simulate 1 kHz; the 100 Hz control cycle at every 10 ms. Returns sampler x(t) at 1 kHz."""
    s = Servo(tau)
    T = 1 / FPS
    xs = []
    traj = None                    # (t_recv, x_start or None, target, dur)
    last_msg_t = -1.0
    pending = []                   # messages (deliver_t, target, tfs)
    k_next = 0
    n = int(dur / DT)
    for i in range(n):
        t = i * DT
        # message generation
        if mode == 'teleop':
            if i % 10 == 0:
                pending.append((t + lead_lat, L(t), 0.0))
        else:
            while k_next * T <= t:
                a = L(k_next * T)                      # the recorded action row for this tick
                if mode == 'tfs':
                    pending.append((t + 0.0005, a, 1.5 / FPS))
                elif mode == 'tfs0':
                    pending.append((t + 0.0005, a, 0.0))
                elif mode == 'up100':
                    a1 = L((k_next + 1) * T)
                    for j in range(3):
                        pending.append((t + j * T / 3 + 0.0005, a + (a1 - a) * j / 3, 0.0))
                k_next += 1
        # 100 Hz control cycle
        if i % 10 == 0:
            ready = [m for m in pending if m[0] <= t]
            if ready:
                m = ready[-1]
                pending = [p for p in pending if p[0] > t]
                traj = [t, None, m[1], m[2]]          # x_start set at its first sample (now)
            if traj is not None:
                if traj[1] is None:
                    traj[1] = s.x                     # measured state at the first sample
                el = t - traj[0]
                if traj[3] <= 0 or el >= traj[3]:
                    s.goal = traj[2]
                else:
                    s.goal = traj[1] + (traj[2] - traj[1]) * el / traj[3]
        s.step(DT)
        xs.append(s.x)
    return xs


def main():
    rng = random.Random(7)
    print(f'servo profile: vmax {VMAX:.3f} rad/s, amax {AMAX:.3f} rad/s^2')
    for vdemo in (0.5, 0.9):
        for tau in (0.010, 0.025):
            errs = {m: [] for m in ('tfs', 'tfs0', 'up100')}
            lag = {m: [] for m in ('teleop', 'tfs', 'tfs0', 'up100')}
            for seed in range(6):
                L = demo(random.Random(seed), 30.0, vdemo)
                xt = run(L, 30.0, 'teleop', tau)
                frames = [int(k / FPS / DT) for k in range(int(1 * FPS), int(29 * FPS))]
                for m in ('tfs', 'tfs0', 'up100'):
                    xm = run(L, 30.0, m, tau)
                    errs[m] += [xm[i] - xt[i] for i in frames]
                    lag[m] += [L(i * DT) - xm[i] for i in frames]
                lag['teleop'] += [L(i * DT) - xt[i] for i in frames]
            print(f'\n demo peak speed {vdemo} rad/s, motor lag tau {1000 * tau:.0f} ms '
                  f'(6 demos x 28 s, {len(errs["tfs"])} frames)')
            print(f'   recorded (teleop)   action - state: mean {1000 * st.mean(lag["teleop"]):6.1f} '
                  f'rms {1000 * math.sqrt(st.mean([x * x for x in lag["teleop"]])):6.1f} mrad')
            for m, label in (('tfs', 'today: tfs 1.5/fps'), ('tfs0', 'tfs 0 at fps'),
                             ('up100', '100 Hz upsampled, tfs 0')):
                e = errs[m]
                rms = math.sqrt(st.mean([x * x for x in e]))
                print(f'   {label:22s} action - state: mean {1000 * st.mean(lag[m]):6.1f} rms '
                      f'{1000 * math.sqrt(st.mean([x * x for x in lag[m]])):6.1f} mrad | follower vs '
                      f'recorded: rms {1000 * rms:6.1f} mrad, max |{1000 * max(abs(x) for x in e):6.1f}| mrad')


if __name__ == '__main__':
    main()
