"""fold-B probe (spec B rev 4, FX-C4): the PATH_DECEL stop generator in integer arithmetic, rev 3 vs rev 4.

rev 3 (appendix §5.4): T_stop = ceil(max|v| / A_STOP) [unit unstated], rate step ceil(65536*dt/T_stop)
rev 4: T_stop_us = max(dt_us, ceil(max|v| * 1e6 / A_STOP)), capped 2_000_000; max|v| == 0 -> HOLD at once.
The rate r (Q16, 65536 = 1) falls by ceil(65536*dt/T_stop) per cycle; tau advances (dt*(r_old+r_new)) >> 17.
Measures, for straight-line paths at every speed from 0 to the cap and beyond: no division by zero,
cycles to HOLD, distance travelled after the stop command, and the bound v^2/(2A) + one cycle."""

A_STOP = 5000          # ticks/s^2 (Acceleration 50 x 100)
DT = 10_000            # us
CAP_US = 2_000_000


def t_stop_rev4(vmax):
    if vmax == 0:
        return 0
    t = -(-vmax * 1_000_000 // A_STOP)          # ceil, integers
    return min(CAP_US, max(DT, t))


def run(v_ticks_s):
    """A path at constant v (ticks/s) that runs far beyond the stop; the stop arrives at path time 0."""
    # per-cycle goal difference as the kernel measures it (truncation toward zero)
    dg = int(v_ticks_s * DT / 1_000_000)
    vmeas = abs(dg) * 1_000_000 // DT
    ts = t_stop_rev4(vmeas)
    if ts == 0:
        return dict(v=v_ticks_s, vmeas=vmeas, t_stop_us=0, cycles=0, dist=0.0, bound=0.0)
    r = 65536
    tau = 0                                      # us of path time advanced since the stop
    cycles = 0
    step = -(-65536 * DT // ts)                  # ceil
    assert 1 <= step <= 65536, (v_ticks_s, ts, step)
    while r > 0:
        r_new = max(0, r - step)
        tau += (DT * (r + r_new)) >> 17
        r = r_new
        cycles += 1
        assert cycles < 1000
    dist = v_ticks_s * tau / 1_000_000
    bound = v_ticks_s ** 2 / (2 * A_STOP) + v_ticks_s * DT / 1_000_000
    return dict(v=v_ticks_s, vmeas=vmeas, t_stop_us=ts, cycles=cycles, dist=round(dist, 2), bound=round(bound, 2))


def rev3_divides_by_zero(vmax):
    t = -(-vmax // A_STOP)     # ceil(v / A), the literal formula read in seconds
    return t == 0


speeds = [0, 1, 50, 99, 100, 101, 250, 1000, 2000, 2840, 5000, 20000, 204800]
for v in speeds:
    print(run(v), '| rev 3 literal divides by zero:', rev3_divides_by_zero(v))
worst = max((run(v)['dist'] - run(v)['bound'], v) for v in range(0, 2841, 1))
print('largest (distance - bound) over every integer speed 0..2840 ticks/s:', worst)
print('rev 3 read in seconds: ceil(2840/5000) =', -(-2840 // 5000), 's (spec said 0.568 s)')
