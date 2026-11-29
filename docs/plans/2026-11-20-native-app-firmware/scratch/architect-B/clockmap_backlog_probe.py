"""Probe (M9): does today's ClockMap keep the spacing of a board backlog that a
stalled engine receives in one burst? Uses the REAL class from capture_timeline.py.

Model: the board stamps STATE at 100 Hz in board time (us since board boot). The
arm link (a separate process, not stalled) stamps arrival in the PC monotonic clock.
The engine stalls for S seconds, then receives the whole backlog within 5 ms.
Three mappings are compared on the backlog's spacing (should stay 10 ms):
  A  ClockMap(arrival = ENGINE receipt, stamp = board time)            (today's config)
  B  ClockMap with MAX_LAG_S = inf (C5-01: lag clamp lifted)
  C  t = arm-link arrival_mono (already PC clock, stamped before the engine stall)
  D  unchanged ClockMap, but arrival = the arm link's arrival stamp, stamp = board time
"""
import importlib.util
import math
import random
import sys

spec = importlib.util.spec_from_file_location('ct', sys.argv[1])
ct = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ct)

BOARD_EPOCH_OFFSET = 123.456          # board clock = PC clock - this (unknown to the engine)
USB_LAT = 0.002                       # board read -> arm-link arrival


def run(stall_s, mapper_kind):
    random.seed(4)
    cm = ct.ClockMap()
    if mapper_kind == 'B':
        cm.MAX_LAG_S = math.inf
    out = []
    t_pc = 1000.0
    period = 0.010
    stall_from = 1000.0 + 3.0
    for k in range(int((3.0 + stall_s + 1.0) / period)):
        t_read = t_pc + k * period                      # true sample instant (PC clock)
        board_stamp = t_read - BOARD_EPOCH_OFFSET       # board time
        armlink_arrival = t_read + USB_LAT + random.uniform(0, 0.001)
        if stall_from <= armlink_arrival < stall_from + stall_s:
            engine_receipt = stall_from + stall_s + random.uniform(0, 0.005)   # backlog burst
        else:
            engine_receipt = armlink_arrival + random.uniform(0.0002, 0.001)
        if mapper_kind == 'C':
            t = armlink_arrival
        elif mapper_kind == 'D':
            t = cm.map(armlink_arrival, board_stamp)   # unchanged ClockMap, arm-link arrival
        else:
            t = cm.map(engine_receipt, board_stamp)
        out.append((t_read, t))
    in_stall = [(r, t) for r, t in out if stall_from <= r < stall_from + stall_s]
    gaps = [b[1] - a[1] for a, b in zip(in_stall, in_stall[1:])]
    err = [t - r for r, t in in_stall]
    return min(gaps) * 1000, max(gaps) * 1000, (max(err) - min(err)) * 1000


for stall in (0.3, 0.8, 1.5, 3.0):
    for kind in ('A', 'B', 'C', 'D'):
        g0, g1, spread = run(stall, kind)
        print(f'stall {stall:3.1f}s  mapper {kind}: backlog spacing {g0:6.2f}..{g1:6.2f} ms, '
              f'mapping error spread {spread:7.2f} ms')
