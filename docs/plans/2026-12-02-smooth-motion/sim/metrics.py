"""Metrics of one simulated run (ms traces from pipelines.run)."""
import os
import sys

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.signal import butter, sosfiltfilt

_SOS_LP = butter(2, 15.0, fs=1000.0, output='sos')     # 15 Hz: the arm's motion band vs the 30/100 Hz staircase

sys.dont_write_bytecode = True        # never leave __pycache__ in the repository's source folders
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'physical_ai_tools/physical_ai_server/physical_ai_server/workflow'))
from v1_ik import V1IKSolver  # noqa: E402  (pure numpy; the shipped closed-form V1 kinematics)

TICK = 2 * np.pi / 4096.0
_IK = V1IKSolver()


def tick2rad(x):
    return (np.asarray(x, float) - 2048.0) * TICK


def tool_xyz(q_ticks):
    """Fingertip position (m) for each row of a (N, 5) ticks array (V1 FK, signs +1)."""
    q = tick2rad(q_ticks)
    return np.array([_IK.fk(r)[1] for r in q])


def _smooth(x, k):
    if k <= 1:
        return x
    ker = np.ones(k) / k
    return np.apply_along_axis(lambda c: np.convolve(c, ker, mode='same'), 0, x)


def kinematics(w_ticks_s, smooth_ms=5):
    """Follower velocity/acceleration/jerk (rad/s^k) from the servo model's 1 ms velocity trace (raw: the 100 Hz
    write staircase included, 5 ms smoothing only)."""
    v = np.asarray(w_ticks_s) * TICK
    a = _smooth(np.diff(v, axis=0) / 1e-3, smooth_ms)
    j = _smooth(np.diff(a, axis=0) / 1e-3, smooth_ms)
    return v, a, j


def motion_band(w_ticks_s):
    """Velocity low-passed at 15 Hz (zero phase), its acceleration and jerk, and the ripple (v - v_lp): the
    first three describe the motion a person sees, the ripple is the buzz the staircase leaves (rad/s)."""
    v = np.asarray(w_ticks_s) * TICK
    if len(v) < 50:
        z = np.zeros_like(v)
        return v, z, z, z
    vl = sosfiltfilt(_SOS_LP, v, axis=0)
    a = np.gradient(vl, 1e-3, axis=0)
    j = np.gradient(a, 1e-3, axis=0)
    return vl, a, j, v - vl


def intended_from_rows(executed):
    """The policy's intended path: a C1 (PCHIP) curve through the executed rows at their execution times."""
    ts = np.array([e[0] for e in executed], float) / 1000.0
    rows = np.array([e[2] for e in executed], float)
    keep = np.concatenate([[True], np.diff(ts) > 1e-6])
    return PchipInterpolator(ts[keep], rows[keep], axis=0, extrapolate=False), ts[0], ts[-1]


def best_lag(t_ms, th, ref_fn, max_ms=300, step=2):
    """Lag (ms) that best aligns the follower with the reference: argmin_L rms(th(t+L) - ref(t))."""
    t = np.asarray(t_ms)
    best = (None, np.inf)
    base = (t >= t[0] + max_ms) & (t <= t[-1] - max_ms)
    tt = t[base]
    ref = ref_fn(tt / 1000.0)
    ok = np.all(np.isfinite(ref), axis=1)
    for L in range(0, max_ms + 1, step):
        idx = np.searchsorted(t, tt + L)
        idx = np.minimum(idx, len(t) - 1)
        e = th[idx][ok] - ref[ok]
        r = np.sqrt(np.mean(e ** 2))
        if r < best[1]:
            best = (L, r)
    return best[0], best[1] * TICK


def summarize(out, ref_fn, t0_s, t1_s, tool=True):
    t = out['t']
    sel = (t >= t0_s * 1000) & (t <= t1_s * 1000)
    ts = t[sel] / 1000.0
    th = out['th'][sel]
    ref = ref_fn(ts)
    ok = np.all(np.isfinite(ref), axis=1)
    err = (th[ok] - ref[ok]) * TICK
    v, a, j = kinematics(out['w'][sel])
    vl, al, jl, rip = motion_band(out['w'][sel])
    goal = out['goal'][sel][::10]
    gv = np.diff(goal, axis=0) * TICK / 0.01
    lag, lagrms = best_lag(t[sel], out['th'][sel], ref_fn)
    res = {
        'err_rms_mrad': float(np.sqrt(np.mean(err ** 2)) * 1000),
        'err_p99_mrad': float(np.percentile(np.abs(err), 99) * 1000),
        'lag_ms': lag,
        'err_lagcomp_rms_mrad': float(lagrms * 1000),
        'v_peak': float(np.abs(v).max()), 'v_rms': float(np.sqrt(np.mean(v ** 2))),
        'a_peak': float(np.abs(a).max()), 'a_p99': float(np.percentile(np.abs(a), 99)),
        'a_rms': float(np.sqrt(np.mean(a ** 2))),
        'j_peak': float(np.abs(j).max()), 'j_p99': float(np.percentile(np.abs(j), 99)),
        'j_rms': float(np.sqrt(np.mean(j ** 2))),
        'goal_v_peak': float(np.abs(gv).max()) if len(gv) else 0.0,
        'a_lp_peak': float(np.abs(al).max()), 'a_lp_p99': float(np.percentile(np.abs(al), 99)),
        'j_lp_peak': float(np.abs(jl).max()), 'j_lp_p99': float(np.percentile(np.abs(jl), 99)),
        'j_lp_rms': float(np.sqrt(np.mean(jl ** 2))),
        'ripple_rms': float(np.sqrt(np.mean(rip ** 2))), 'ripple_peak': float(np.abs(rip).max()),
        # how far the written goal runs ahead of the arm (what spec B's tracking stop judges, §7.2)
        'goal_err_max_ticks': float(np.abs(out['goal'][sel][:, :5] - th).max()),
        'goal_err_p999_ticks': float(np.percentile(np.abs(out['goal'][sel][:, :5] - th), 99.9)),
    }
    if tool:
        idx = np.nonzero(ok)[0][::10]
        p_f = tool_xyz(th[idx])
        p_r = tool_xyz(ref[idx])
        d = np.linalg.norm(p_f - p_r, axis=1) * 1000
        res['tool_err_rms_mm'] = float(np.sqrt(np.mean(d ** 2)))
        res['tool_err_p99_mm'] = float(np.percentile(d, 99))
    return res


def join_spikes(out, window_ms=150):
    """Motion-band |jerk| and |accel| peaks in the window after each chunk adoption (median and max over the
    adoptions of the run), next to the same peaks in windows that hold no adoption (the baseline)."""
    _, a, j, _ = motion_band(out['w'])
    peaks, apk = [], []
    for ta in out['adoptions']:
        lo, hi = ta, min(ta + window_ms, len(j))
        if hi > lo:
            peaks.append(float(np.abs(j[lo:hi]).max()))
            apk.append(float(np.abs(a[lo:hi]).max()))
    return {'adoptions': len(peaks), 'join_jerk_p50': float(np.median(peaks)) if peaks else 0.0,
            'join_jerk_max': float(max(peaks)) if peaks else 0.0,
            'join_acc_p50': float(np.median(apk)) if apk else 0.0,
            'join_acc_max': float(max(apk)) if apk else 0.0}
