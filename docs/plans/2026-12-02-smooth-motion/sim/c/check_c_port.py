"""The C port (bp_track.c) against the Python integer reference (tracker.TrackerI), bit for bit, on random and
adversarial target streams; plus the float reference (TrackerF) within one tick; plus host timing.

Usage: python -I check_c_port.py <libbptrack.so> <out.json>
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from tracker import Limits, TrackerF, TrackerI, Q  # noqa: E402

LIMSETS = [Limits(2840, 20000, 1.0e6), Limits(2840, 15000, 6.0e5), Limits(2840, 30000, 2.0e6),
           Limits(1000, 5000, 1.0e5, 0.03, 0.12), Limits(2840, 25400, 3.0e6, 0.01, 0.04)]


class JointC(ctypes.Structure):
    _fields_ = [('p', ctypes.c_int32), ('v', ctypes.c_int32), ('a', ctypes.c_int32)]


class LimC(ctypes.Structure):
    _fields_ = [('Vq', ctypes.c_int32), ('Aq', ctypes.c_int32), ('Jq', ctypes.c_int32), ('nv', ctypes.c_int32),
                ('nlin', ctypes.c_int32), ('Ac', ctypes.c_int64), ('Ac2', ctypes.c_int64)]


def streams(rng, n_cycles, n):
    """Target streams that exercise every branch: smooth, steps (incl. far: the whole window), noise, ramps at
    and beyond V, reversals, stalls (repeats), extremes of the register."""
    kinds = []
    t = np.arange(n_cycles) * 0.01
    base = 2048 + 700 * np.sin(2 * np.pi * 0.7 * t)[:, None] * rng.uniform(-1, 1, n)
    kinds.append(('smooth', base, np.gradient(base, 0.01, axis=0)))
    steps = 2048 + np.cumsum((rng.random((n_cycles, n)) < 0.02) * rng.integers(-1900, 1900, (n_cycles, n)), 0)
    steps = np.clip(steps, 128, 3967)
    kinds.append(('steps', steps, np.zeros_like(steps, float)))
    noisy = base + rng.normal(0, 3, base.shape)
    kinds.append(('noise', noisy, np.gradient(noisy, 0.01, axis=0)))
    ramp = 2048 + np.cumsum(rng.choice([-1, 1], (n_cycles // 50 + 1, n)).repeat(50, 0)[:n_cycles] * 45.0, 0)
    ramp = np.clip(ramp, 128, 3967)
    kinds.append(('ramp>V', ramp, np.gradient(ramp, 0.01, axis=0)))
    stall = base.copy()
    for k in range(0, n_cycles, 97):
        stall[k:k + 25] = stall[k]
    kinds.append(('stall', stall, np.gradient(stall, 0.01, axis=0)))
    ext = np.where((np.arange(n_cycles) // 60) % 2 == 0, 128, 3967)[:, None].repeat(n, 1).astype(float)
    kinds.append(('extremes', ext, np.zeros_like(ext)))
    return kinds


def main():
    lib = ctypes.CDLL(sys.argv[1])
    lib.bp_track_init.argtypes = [ctypes.POINTER(LimC)] + [ctypes.c_int32] * 5
    lib.bp_track_run.argtypes = [ctypes.POINTER(LimC), ctypes.POINTER(JointC), ctypes.c_int, ctypes.c_int,
                                 ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_int32),
                                 ctypes.POINTER(ctypes.c_int32)]
    rng = np.random.default_rng(20261202)
    n, n_cycles = 6, 3000
    report = {'cases': [], 'total_cycles': 0, 'mismatches_c_vs_py': 0, 'max_abs_float_vs_int_ticks': 0}
    for li, lim in enumerate(LIMSETS):
        for name, pt, vt in streams(rng, n_cycles, n):
            p0 = [int(x) for x in np.round(pt[0])]
            ti = TrackerI(n, p0, lim)
            tf = TrackerF(n, np.array(p0, float), lim)
            ptq = np.round(pt * Q).astype(np.int32)
            vtq = np.round(np.clip(vt, -lim.V, lim.V) * 0.01 * Q).astype(np.int32)
            g_py = np.zeros((n_cycles, n), np.int32)
            g_f = np.zeros((n_cycles, n))
            for k in range(n_cycles):
                g_py[k] = ti.step_q(list(ptq[k]), list(vtq[k]))
                g_f[k] = tf.step(ptq[k] / Q, vtq[k] / Q / 0.01)
            L = LimC()
            lib.bp_track_init(ctypes.byref(L), ti.Vq, ti.Aq, ti.Jq, ti.nv, ti.nlin)
            js = (JointC * n)(*[JointC(x * Q, 0, 0) for x in p0])
            out = np.zeros(n_cycles * n, np.int32)
            lib.bp_track_run(ctypes.byref(L), js, n, n_cycles,
                             ptq.ravel().ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
                             vtq.ravel().ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
                             out.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)))
            g_c = out.reshape(n_cycles, n)
            mism = int((g_c != g_py).sum())
            dfl = float(np.abs(g_f - g_py).max())
            # limit checks on the integer output (goal increments: |v| <= V per cycle + 1 tick of rounding)
            dv = np.abs(np.diff(g_py, axis=0)).max()
            report['cases'].append({'limits': li, 'stream': name, 'mismatch_c_py': mism, 'max_float_int': dfl,
                                    'max_goal_step_ticks': int(dv), 'V_ticks_per_cycle': lim.V * 0.01})
            report['total_cycles'] += n_cycles * n
            report['mismatches_c_vs_py'] += mism
            report['max_abs_float_vs_int_ticks'] = max(report['max_abs_float_vs_int_ticks'], dfl)
    # host timing: 6 joints, 1e6 cycles
    lim = LIMSETS[0]
    ti = TrackerI(6, [2048] * 6, lim)
    L = LimC(); lib.bp_track_init(ctypes.byref(L), ti.Vq, ti.Aq, ti.Jq, ti.nv, ti.nlin)
    js = (JointC * 6)(*[JointC(2048 * Q, 0, 0) for _ in range(6)])
    N = 200000
    t = np.arange(N) * 0.01
    pt = (2048 + 900 * np.sin(2 * np.pi * 0.5 * t))[:, None].repeat(6, 1)
    ptq = np.round(pt * Q).astype(np.int32).ravel(); vtq = np.zeros(N * 6, np.int32)
    out = np.zeros(N * 6, np.int32)
    t0 = time.perf_counter()
    lib.bp_track_run(ctypes.byref(L), js, 6, N, ptq.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
                     vtq.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
                     out.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)))
    dt = time.perf_counter() - t0
    report['host_ns_per_cycle_6_joints'] = dt / N * 1e9
    json.dump(report, open(sys.argv[2], 'w'), indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != 'cases'}, indent=1))


if __name__ == '__main__':
    main()
