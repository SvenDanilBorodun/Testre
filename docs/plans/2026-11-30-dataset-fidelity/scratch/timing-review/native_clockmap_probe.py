"""Q5 / native plan: does the UNCHANGED ClockMap + SourceHistory hold up when fed
 follower: arrival = arm-link decode time (arrival_mono_ns), stamp = board_us
 leader  : t = (request + arrival)/2 passed as arrival with stamp 0.
We know the TRUE sample time (board clock + constant). Error = mapped t - (board_us/1e6 + C) with C fixed so the
median error is 0. Cases: steady, board crystal drift, USB/decode jitter, ENGINE stall (arrival_mono is unaffected),
ARM-LINK stall (its own decode time bunches: the spec's declared residual), board reset (board_us restarts),
board_us in microseconds with a large uptime offset."""
import random, statistics as st
from sim_lib import ct

def feed(samples, reset_on_back=False):
    cm = ct.ClockMap(); out = []
    last_us = None
    for arr, us in samples:
        if reset_on_back and last_us is not None and us < last_us:
            cm = ct.ClockMap()
        last_us = us
        out.append(cm.map(arr, us / 1e6))
    return out

def gen(dur=20.0, hz=100.0, drift_ppm=0.0, jit=0.0005, lat=0.0015, tail=0.0004, seed=1, boot_us=5_000_000):
    r = random.Random(seed); out = []; i = 0
    while True:
        true_t = i / hz
        if true_t > dur: break
        us = int(boot_us + true_t * 1e6 * (1 + drift_ppm * 1e-6))
        arr = 100.0 + true_t + lat + abs(r.gauss(0, jit)) + r.expovariate(1 / tail)
        out.append([arr, us, true_t]); i += 1
    for k in range(1, len(out)):
        if out[k][0] <= out[k - 1][0]: out[k][0] = out[k - 1][0] + 1e-6
    return out

def err_stats(samples, mapped, skip=100):
    # true time axis is the board clock: truth_k = k/hz; error of mapped t relative to arrival-latency-free truth
    e = [(m - 100.0) - s[2] for m, s in zip(mapped, samples)][skip:]
    med = st.median(e)
    e = [x - med for x in e]
    sp = [b - a for a, b in zip([m for m in mapped][skip:], [m for m in mapped][skip + 1:])]
    return (1000 * max(abs(x) for x in e), 1000 * st.pstdev(e), 1000 * min(sp), 1000 * max(sp))

def show(name, samples, mapped):
    mx, sd, smin, smax = err_stats(samples, mapped)
    print(f'{name:58s} max|err|={mx:7.2f} ms  sd={sd:6.2f} ms  spacing min/max={smin:6.2f}/{smax:7.2f} ms')

s = gen(); show('steady 100 Hz', s, feed([(a, u) for a, u, _ in s]))
for ppm in (50, 200, 1000):
    s = gen(drift_ppm=ppm); show(f'board crystal {ppm} ppm fast vs PC', s, feed([(a, u) for a, u, _ in s]))
s = gen(jit=0.003, tail=0.002); show('USB/decode jitter 3 ms + 2 ms tail', s, feed([(a, u) for a, u, _ in s]))

def bunch(samples, a, b):
    """samples whose arrival falls in [a,b) are all decoded at b (a stalled READER)"""
    out = []; n = 0
    for arr, us, tt in samples:
        if a <= arr - 100.0 < b:
            arr = 100.0 + b + 2e-5 * n; n += 1
        out.append([arr, us, tt])
    return out

for stall in (0.3, 1.0, 3.0):
    s = bunch(gen(), 10.0, 10.0 + stall)
    show(f'ARM-LINK stall {stall:.1f} s (its own decode time bunches)', s, feed([(a, u) for a, u, _ in s]))
# engine stall: arrival_mono is the arm link's, so the samples keep their arrival; the engine merely receives them late
for stall in (0.3, 3.0):
    s = gen(); show(f'ENGINE stall {stall:.1f} s (arrival_mono unchanged)', s, feed([(a, u) for a, u, _ in s]))
# reset on board restart
s = gen(); s2 = [[a, (u if tt < 10 else u - 14_000_000), tt] for a, u, tt in s]   # board_us restarts near 0 at t=10
show('board restart, ClockMap NOT reset', s2, feed([(a, u) for a, u, _ in s2]))
show('board restart, ClockMap reset on board_us decrease', s2, feed([(a, u) for a, u, _ in s2], reset_on_back=True))
# restart that lands ABOVE the old value (board_us restarts but the new boot is longer-lived: no decrease)
s3 = [[a, (u if tt < 10 else u + 40_000_000), tt] for a, u, tt in s]    # forward step 40 s
show('board_us jumps forward 40 s', s3, feed([(a, u) for a, u, _ in s3]))
s4 = [[a, (u if tt < 10 else u - 300_000), tt] for a, u, tt in s]    # board_us steps back 0.3 s (not to zero)
show('board_us steps back 0.3 s, ClockMap NOT reset', s4, feed([(a, u) for a, u, _ in s4]))
show('board_us steps back 0.3 s, reset on decrease', s4, feed([(a, u) for a, u, _ in s4], reset_on_back=True))
