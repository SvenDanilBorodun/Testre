"""Scratch probe (architect C, 2026-11-25, revision 2).

Question 1: with the REAL capture_timeline.SourceHistory, what spacing does the
follower history keep after an engine stall, (a) today (arrival = engine receipt,
stamp = publisher stamp) and (b) with the revision-2 rule for engine-stamped
sources (arrival = t = the source's own time on the engine clock, stamp 0)?

Question 2: does today's leader path (_backdated) move a correctly STAMPED leader
sample when two samples lie closer than LEADER_BURST_FRAC x period?

Question 3: does TakeIntegrity.gap_source discount a real leader hole when the
follower's "delivery" (item[1]) shows a pause at the same time?
"""
import importlib.util
import os
import random

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 6))
PATH = os.path.join(REPO, 'physical_ai_tools', 'physical_ai_server', 'physical_ai_server',
                    'communication', 'capture_timeline.py')
spec = importlib.util.spec_from_file_location('ct_probe', PATH)
ct = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ct)


def spacing(ts):
    d = [b - a for a, b in zip(ts, ts[1:])]
    return min(d) * 1000.0, max(d) * 1000.0


def q1(stall_s):
    period = 0.01
    # the arm bridge's unchanged ClockMap: arrival = arm-link arrival, stamp = board time
    bridge_clock = ct.ClockMap()
    today = ct.SourceHistory(256)
    rev2 = ct.SourceHistory(256)
    board0 = 5.0            # board epoch is unrelated to the PC's
    mono0 = 1000.0
    random.seed(7)
    n_before, n_stall = 150, int(stall_s / period)
    out_today, out_rev2 = [], []
    for k in range(n_before + n_stall + 20):
        board = board0 + k * period
        armlink_arrival = mono0 + k * period + 0.0015 + random.uniform(0.0, 0.0008)
        t = bridge_clock.map(armlink_arrival, board)
        if k < n_before:
            receipt = armlink_arrival + 0.0005                  # engine keeps up
        elif k < n_before + n_stall:
            receipt = mono0 + (n_before + n_stall) * period + (k - n_before) * 0.000005  # burst
        else:
            receipt = armlink_arrival + 0.0005
        # (a) today's Communicator path: arrival = receipt, stamp = header stamp (here: t)
        today.append(receipt, t, k)
        # (b) revision 2: the history's arrival AND time are t; stamp 0 -> ClockMap returns arrival
        rev2.append(t, 0.0, k)
    burst = slice(n_before, n_before + n_stall)
    out_today = [it[2] for it in today.snapshot() if n_before <= it[3] < n_before + n_stall]
    out_rev2 = [it[2] for it in rev2.snapshot() if n_before <= it[3] < n_before + n_stall]
    _ = burst
    return spacing(out_today), spacing(out_rev2)


def q2():
    random.seed(11)
    items = []
    t = 2000.0
    for k in range(400):
        step = 0.01 + random.choice([0.0, 0.0, 0.0, 0.0085, -0.0085]) * (1 if k % 2 else 0)
        t += max(0.0005, step)
        items.append((k + 1, t, t, k))            # arrival == t (stamped at the source)
    moved = 0
    worst = 0.0
    for it, tb in ct._backdated(items, arrived_by=t + 1.0, frac=ct.SlotSampler.LEADER_BURST_FRAC):
        if abs(tb - it[2]) > 1e-12:
            moved += 1
            worst = max(worst, abs(tb - it[2]))
    return moved, worst * 1000.0


def main():
    for s in (0.3, 0.8, 1.5, 3.0):
        a, b = q1(s)
        print(f'stall {s:>3} s  today min/max spacing ms = {a[0]:.3f}/{a[1]:.3f}   '
              f'rev2 = {b[0]:.3f}/{b[1]:.3f}')
    moved, worst = q2()
    print(f'_backdated on a STAMPED leader with jitter: {moved} of 400 samples moved, worst {worst:.2f} ms')


if __name__ == '__main__':
    main()
