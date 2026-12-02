"""bp_track2.c against tracker2.TrackerI2, bit for bit: random TRACK/BRAKE switching, steps, noise, ramps beyond V,
stalls, the band edges, per-joint limits.  Usage: python -I check_c_port2.py <libbptrack2.so> <out.json>"""
import ctypes
import json
import os
import sys
import time

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tracker import Q  # noqa: E402
import tracker2 as T2  # noqa: E402


class Law(ctypes.Structure):
    _fields_ = [('Vq', ctypes.c_int32), ('Aq', ctypes.c_int32), ('Jq', ctypes.c_int32), ('Ac', ctypes.c_int32),
                ('Ae', ctypes.c_int32), ('Ac2', ctypes.c_int64), ('Ae2', ctypes.c_int64)]


class JCfg(ctypes.Structure):
    _fields_ = [('law', Law), ('stop', Law), ('lo', ctypes.c_int32), ('hi', ctypes.c_int32)]


class Cfg(ctypes.Structure):
    _fields_ = [('nv', ctypes.c_int32), ('nlin', ctypes.c_int32)]


class St(ctypes.Structure):
    _fields_ = [('p', ctypes.c_int32), ('v', ctypes.c_int32), ('a', ctypes.c_int32)]


LIMSETS = [  # the recommended per-joint set of revision 2 (§1.2) and three adversarial ones
    T2.Limits2(6, V=2840, A=[8000, 20000, 15000, 15000, 15000, 15000], J=[3e5, 1e6, 6e5, 8e5, 8e5, 8e5],
               A_s=[12000, 25400, 25400, 25400, 25400, 25400], J_s=2e6),
    T2.Limits2(6, V=2840, A=20000, J=1e6, A_s=25400, J_s=2e6),
    T2.Limits2(6, V=1000, A=5000, J=1e5, A_s=8000, J_s=2e5, T_V=0.03, T_LIN=0.12),
    T2.Limits2(6, V=2840, A=40000, J=3e6, A_s=40000, J_s=3e6, T_V=0.01, T_LIN=0.04),
]


def streams(rng, n_cycles, n):
    t = np.arange(n_cycles) * 0.01
    out = []
    base = 2048 + 900 * np.sin(2 * np.pi * 0.7 * t)[:, None] * rng.uniform(-1, 1, n)
    out.append(('smooth', base, np.gradient(base, 0.01, axis=0)))
    steps = np.clip(2048 + np.cumsum((rng.random((n_cycles, n)) < 0.02) * rng.integers(-1900, 1900, (n_cycles, n)), 0),
                    0, 4095)
    out.append(('steps', steps, np.zeros_like(steps, float)))
    noisy = base + rng.normal(0, 3, base.shape)
    out.append(('noise', noisy, np.gradient(noisy, 0.01, axis=0)))
    ramp = np.clip(2048 + np.cumsum(rng.choice([-1, 1], (n_cycles // 50 + 1, n)).repeat(50, 0)[:n_cycles] * 45.0, 0),
                   0, 4095)
    out.append(('ramp>V', ramp, np.gradient(ramp, 0.01, axis=0)))
    ext = np.where((np.arange(n_cycles) // 60) % 2 == 0, 0, 4095)[:, None].repeat(n, 1).astype(float)
    out.append(('band edges', ext, rng.normal(0, 3000, ext.shape)))
    return out


def main():
    lib = ctypes.CDLL(sys.argv[1])
    lib.bp_law_init.argtypes = [ctypes.POINTER(Law)] + [ctypes.c_int32] * 4
    rng = np.random.default_rng(20261203)
    n, N = 6, 3000
    rep = {'cases': [], 'joint_cycles': 0, 'mismatches': 0, 'max_goal_step_ticks': 0, 'goal_outside_band': 0}
    for li, lim in enumerate(LIMSETS):
        for name, pt, vt in streams(rng, N, n):
            laws = (rng.random((N, n)) < 0.15).astype(np.int32)          # random BRAKE cycles
            laws[rng.random(N) < 0.3] = 0
            p0 = [int(x) for x in np.clip(np.round(pt[0]), 128, 3967)]
            ref = T2.TrackerI2(n, p0, lim)
            ptq = np.round(pt * Q).astype(np.int64)
            vtq = np.round(np.clip(vt, -32767, 32767) * 0.01 * Q).astype(np.int64)
            g_py = np.array([ref.step_q(list(ptq[k]), list(vtq[k]), list(laws[k])) for k in range(N)], np.int32)
            C = Cfg(ref.nv, ref.nlin)
            J = (JCfg * n)()
            for j in range(n):
                for which, L in (('law', ref.law[j]), ('stop', ref.stop[j])):
                    lib.bp_law_init(ctypes.byref(getattr(J[j], which)), L.Vq, L.Aq, L.Jq, ref.nv)
                J[j].lo, J[j].hi = ref.lo[j], ref.hi[j]
            s = (St * n)(*[St(max(min(x * Q, ref.hi[j]), ref.lo[j]), 0, 0) for j, x in enumerate(p0)])
            out = np.zeros(N * n, np.int32)
            P = ctypes.POINTER(ctypes.c_int32)
            pt32, vt32, lw = ptq.astype(np.int32).ravel(), vtq.astype(np.int32).ravel(), laws.ravel().copy()
            lib.bp_track2_run(ctypes.byref(C), J, s, n, N, pt32.ctypes.data_as(P), vt32.ctypes.data_as(P),
                              lw.ctypes.data_as(P), out.ctypes.data_as(P))
            g_c = out.reshape(N, n)
            mism = int((g_c != g_py).sum())
            step = int(np.abs(np.diff(g_py, axis=0)).max())
            outside = int(((g_py < 128) | (g_py > 3967)).sum())
            ok, worst = ref.isqrt32_ok()
            rep['cases'].append({'limits': li, 'stream': name, 'mismatches': mism, 'max_goal_step': step,
                                 'goal_outside_band': outside, 'isqrt32_ok': ok, 'radicand_max': worst})
            rep['joint_cycles'] += N * n
            rep['mismatches'] += mism
            rep['max_goal_step_ticks'] = max(rep['max_goal_step_ticks'], step)
            rep['goal_outside_band'] += outside
    # host timing, 6 joints, the recommended set
    lim = LIMSETS[0]
    ref = T2.TrackerI2(6, [2048] * 6, lim)
    C = Cfg(ref.nv, ref.nlin)
    J = (JCfg * 6)()
    for j in range(6):
        for which, L in (('law', ref.law[j]), ('stop', ref.stop[j])):
            lib.bp_law_init(ctypes.byref(getattr(J[j], which)), L.Vq, L.Aq, L.Jq, ref.nv)
        J[j].lo, J[j].hi = ref.lo[j], ref.hi[j]
    s = (St * 6)(*[St(2048 * Q, 0, 0) for _ in range(6)])
    M = 200000
    pt = np.round((2048 + 900 * np.sin(2 * np.pi * 0.5 * np.arange(M) * 0.01))[:, None].repeat(6, 1) * Q).astype(np.int32).ravel()
    z = np.zeros(M * 6, np.int32)
    out = np.zeros(M * 6, np.int32)
    P = ctypes.POINTER(ctypes.c_int32)
    t0 = time.perf_counter()
    lib.bp_track2_run(ctypes.byref(C), J, s, 6, M, pt.ctypes.data_as(P), z.ctypes.data_as(P), z.ctypes.data_as(P),
                      out.ctypes.data_as(P))
    rep['host_ns_per_cycle_6_joints'] = (time.perf_counter() - t0) / M * 1e9
    json.dump(rep, open(sys.argv[2], 'w'), indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k != 'cases'}))


if __name__ == '__main__':
    main()
