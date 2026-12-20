#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-4 of BUILD-SPEC-2.41.13 (WP-P): the tower camera's view of the K2 contract, over kits.

Opt-in evidence, never collected by CI. Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_view_proofs.py --kits 200000 --tag p4_view

Criteria (BUILD-SPEC §3 WP-P, P-4), each on the repository's contract (``scene_fixture``) and projection model
(``mat_check.project``'s Kannala–Brandt, plus the kit's decentering as ``autocal_sim.TrueCam`` draws it):

1. both fixture tags' quiet zones (the 31.25 mm square around each 25 mm black square) at least 60 px inside the
   1920x1080 picture for every MEASURED lens (the rig's R1, R4, R5) at the contract pose;
2. a fixture tag lost (its quiet zone closer than 6 px to the border, the spec's criterion) in at most 0.1 % of
   accepted kits; stricter than the intake's rule (``tags.EDGE_MARGIN_PX``, 8 px on the black square's corners),
   since the quiet zone lies 3.125 mm (about 7 px at the tower foot) outside those corners;
3. both arms' printed zones inside the recorded window (``OUTSIDE``: 1440x1080 at x0) at the mat AND at a cube's top
   (mat + 30 mm) in at least 99 % of accepted kits;
4. the arm's centreline (``handheld._arm_polyline``) at least 60 mm from every fixture-tag sight line at HOME and at
   the observation pose, and no tower solid on a sight line.

The kits are ``autocal_sim.sample_kit``'s pose model, vectorised: the camera 0.7° and 1.5 mm per axis (1σ), its
decentering σ 3e-4, the tower 0.5 mm (clipped 1 mm) and 0.2° (clipped 0.5°) about the fixture tags' centroid, each
tag 0.07 mm in its pocket (clipped 0.2 mm), the mat 1.5 mm, 0.3°, print scale 0.2 % (+0.05 % in y), height
0.4 ± 0.5 mm, slope 0.15°. Lenses: ``production`` (``autocal_sim.PRODUCTION_SIGMA`` about ``LENS_NOMINAL``) and
``band_uniform`` (uniform over ``LENS_BAND``), each redrawn until in the band (every draw is accepted: the proofs
are made over the band, the band is the gate).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

for _v in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ.setdefault(_v, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_lib as L  # noqa: E402

import numpy as np  # noqa: E402

from physical_ai_server import robot_profiles  # noqa: E402
from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.autocal import arm_check, chain, handheld as HH, mat_check  # noqa: E402

S = L.S
W, H = 1920, 1080
QUIET_M = 0.03125                  # 10 cells of 3.125 mm: the label's white border around the 25 mm black square
LOST_PX = 6.0
RIG = {'R1': (1231.5472, 0.9929, 1002.9425, 538.4771, -0.1293, -0.0063),
       'R4': (1267.2093, 0.9895, 1001.5356, 539.9119, -0.1468, 0.0001),
       'R5': (1270.530387, 0.9922005814903693, 1006.2357346519419, 539.6470890256925, -0.1405944191363209,
              -0.0030176035149509215)}
D2R = math.pi / 180.0
_KEYS = ('f_px', 'aspect', 'cx_px', 'cy_px', 'k1', 'k2')


def square(cx, cy, side, z, n=8):
    h = side / 2.0
    c = [(cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h), (cx - h, cy - h)]
    out = []
    for i in range(4):
        a, b = np.array(c[i]), np.array(c[(i + 1) % 4])
        for s in np.linspace(0.0, 1.0, n, endpoint=False):
            out.append((*(a + (b - a) * s), z))
    return np.array(out)


def lenses(population, n, rng):
    """``(n, 6)`` lenses of ``population`` in ``LENS_BAND`` (every range and the valid field), vectorised."""
    nom, band, sg = sf.LENS_NOMINAL, sf.LENS_BAND, S.PRODUCTION_SIGMA
    out = np.zeros((0, 6))
    while len(out) < n:
        m = 2 * (n - len(out)) + 16
        if population == 'production':
            z = rng.normal(0.0, 1.0, (m, 6))
            cand = np.column_stack([nom['f_px'] * (1 + sg['f'] * z[:, 0]), 1 + sg['aspect'] * z[:, 1],
                                    nom['cx'] + sg['cx'] * z[:, 2], 539.5 + sg['cy'] * z[:, 3],
                                    nom['k1'] + sg['k1'] * z[:, 4], nom['k2'] + sg['k2'] * z[:, 5]])
        else:
            cand = np.column_stack([rng.uniform(*band[k], m) for k in ('f_px', 'aspect', 'cx_px', 'cy_px', 'k1', 'k2')])
        ok = np.ones(m, bool)
        for i, k in enumerate(('f_px', 'aspect', 'cx_px', 'cy_px', 'k1', 'k2')):
            ok &= (cand[:, i] >= band[k][0]) & (cand[:, i] <= band[k][1])
        cand = cand[ok]
        field = np.array([S.in_lens_band(*row) for row in cand]) if len(cand) else np.zeros(0, bool)
        out = np.vstack([out, cand[field]])
    return out[:n]


def rotvecs(w):
    th = np.linalg.norm(w, axis=1)[:, None, None]
    k = w / np.maximum(np.linalg.norm(w, axis=1), 1e-300)[:, None]
    K = np.zeros((len(w), 3, 3))
    K[:, 0, 1], K[:, 0, 2], K[:, 1, 0] = -k[:, 2], k[:, 1], k[:, 2]
    K[:, 1, 2], K[:, 2, 0], K[:, 2, 1] = -k[:, 0], -k[:, 1], k[:, 0]
    return np.eye(3) + np.sin(th) * K + (1 - np.cos(th)) * K @ K


def project(P, R, Lc, lens, dec):
    """Batched ``autocal_sim.TrueCam.project``: ``P (n, m, 3)`` world points, camera ``R (n, 3, 3)`` at ``Lc``."""
    Xc = np.einsum('nij,nmj->nmi', R, P - Lc[:, None, :])
    f, a, cx, cy, k1, k2 = (lens[:, i:i + 1] for i in range(6))
    rho = np.hypot(Xc[..., 0], Xc[..., 1])
    th = np.arctan2(rho, Xc[..., 2])
    r = th * (1 + k1 * th ** 2 + k2 * th ** 4)
    s = np.where(rho > 1e-12, r / np.maximum(rho, 1e-300), 1.0)
    xn, yn = Xc[..., 0] * s, Xc[..., 1] * s
    p1, p2 = dec[:, :1], dec[:, 1:]
    r2 = xn * xn + yn * yn
    xd = xn + 2 * p1 * xn * yn + p2 * (r2 + 2 * xn * xn)
    yd = yn + p1 * (r2 + 2 * yn * yn) + 2 * p2 * xn * yn
    return np.stack([f * xd + cx, a * f * yd + cy], -1)


def margin(uv):
    return np.minimum(np.minimum(uv[..., 0], W - 1 - uv[..., 0]), np.minimum(uv[..., 1], H - 1 - uv[..., 1]))


def kits(kind, population, n, seed):
    rng = np.random.default_rng(seed)
    ax = chain.BASE_AXIS_X[kind]
    R0, t0 = mat_check.contract_camera(ax)
    L0 = -R0.T @ t0
    k = dict(lens=lenses(population, n, rng))
    k['R'] = rotvecs(rng.normal(0, 0.7 * D2R, (n, 3)) + 1e-18) @ R0
    k['L'] = L0 + rng.normal(0, 0.0015, (n, 3))
    k['dec'] = rng.normal(0, 3e-4, (n, 2))
    k['tT'] = np.clip(rng.normal(0, 0.0005, (n, 2)), -0.001, 0.001)
    k['psiT'] = np.clip(rng.normal(0, 0.2 * D2R, n), -0.5 * D2R, 0.5 * D2R)
    k['pocket'] = np.clip(rng.normal(0, 0.00007, (n, 2, 2)), -0.0002, 0.0002)
    ps = rng.normal(0, 0.002, n)
    k['ms'] = np.column_stack([1 + ps, 1 + ps + rng.normal(0, 0.0005, n)])
    k['mdxy'] = rng.normal(0, 0.0015, (n, 2))
    k['mpsi'] = rng.normal(0, 0.3 * D2R, n)
    k['mh'] = 0.0004 + rng.normal(0, 0.0005, n)
    k['slope'] = rng.normal(0, 0.15 * D2R, (n, 2))
    k['ax'] = ax
    return k


def tag_points(k):
    """``{tid: (n, m, 3)}`` quiet-zone outline points after the tower's placement and the pocket."""
    ids = sorted(sf.FIXTURE_TAGS_F)
    ax = k['ax']
    c0 = np.mean([(sf.FIXTURE_TAGS_F[t][0] + ax, sf.FIXTURE_TAGS_F[t][1]) for t in ids], axis=0)
    out = {}
    for j, tid in enumerate(ids):
        Q = square(sf.FIXTURE_TAGS_F[tid][0] + ax, sf.FIXTURE_TAGS_F[tid][1], QUIET_M, sf.FIXTURE_TAG_Z_M)
        xy = Q[:, :2] - c0
        c, s = np.cos(k['psiT'])[:, None], np.sin(k['psiT'])[:, None]
        X = c * xy[None, :, 0] - s * xy[None, :, 1] + c0[0] + k['tT'][:, :1] + k['pocket'][:, j, :1]
        Y = s * xy[None, :, 0] + c * xy[None, :, 1] + c0[1] + k['tT'][:, 1:] + k['pocket'][:, j, 1:]
        out[tid] = np.stack([X, Y, np.full_like(X, sf.FIXTURE_TAG_Z_M)], -1)
    return out


def zone_points(k, kind, top):
    """The printed zone's outline (``arm_check.zone_outline_f``) on the kit's mat, at the mat or a cube's top."""
    Z = arm_check.zone_outline_f(sf.ARMS[kind])
    xs, ys = Z[None, :, 0] * k['ms'][:, :1], Z[None, :, 1] * k['ms'][:, 1:]
    c, s = np.cos(k['mpsi'])[:, None], np.sin(k['mpsi'])[:, None]
    X = k['ax'] + c * xs - s * ys + k['mdxy'][:, :1]
    Y = s * xs + c * ys + k['mdxy'][:, 1:]
    Zs = k['mh'][:, None] + k['slope'][:, :1] * (X - k['ax']) + k['slope'][:, 1:] * Y
    return np.stack([X, Y, Zs + (arm_check.ZONE_TOP_ABOVE_MAT_M if top else 0.0)], -1)


def one_batch(args):
    kind, population, n, seed = args
    k = kits(kind, population, n, seed)
    T = tag_points(k)
    res = {f'm{tid}': margin(project(P, k['R'], k['L'], k['lens'], k['dec'])).min(1) for tid, P in T.items()}
    o = sf.OUTSIDE
    for top in (False, True):
        uv = project(zone_points(k, kind, top), k['R'], k['L'], k['lens'], k['dec'])
        key = 'top' if top else 'mat'
        res[f'{key}_left'] = (uv[..., 0] - o['window_x0']).min(1)
        res[f'{key}_right'] = (o['window_x0'] + o['window_w'] - 1 - uv[..., 0]).min(1)
        res[f'{key}_top'] = (uv[..., 1] - o['window_y0']).min(1)
        res[f'{key}_bottom'] = (o['window_y0'] + o['window_h'] - 1 - uv[..., 1]).min(1)
    return kind, population, res


def measured_lenses():
    out = {}
    for kind in ('v1', 'omx'):
        R0, t0 = mat_check.contract_camera(chain.BASE_AXIS_X[kind])
        for name, lens in list(RIG.items()) + [('nominal', tuple(sf.LENS_NOMINAL[k] for k in
                                                                ('f_px', 'aspect', 'cx', 'cy', 'k1', 'k2')))]:
            m = {}
            for tid, (x, y) in sorted(sf.FIXTURE_TAGS_F.items()):
                P = square(x + chain.BASE_AXIS_X[kind], y, QUIET_M, sf.FIXTURE_TAG_Z_M)
                m[tid] = round(float(margin(mat_check.project(P, R0, t0, lens)).min()), 2)
            out[f'{kind}_{name}'] = m
    return out


def sight_lines():
    """Criterion 4: the arm's centreline at HOME and OBS against every fixture-tag sight line from LENS_F (the
    quiet zones' outline), and the tower's solids on those lines."""
    out = {}
    lens = np.asarray(sf.LENS_F, float)
    for kind, pid in (('v1', 'v1_studio'), ('omx', 'omx_full')):
        prof = robot_profiles.resolve(pid)
        ax = chain.BASE_AXIS_X[kind]
        L_w = lens + (ax, 0.0, 0.0)
        for pname, q in (('HOME', prof.home_joints_rad), ('OBS', sf.ARMS[kind]['observe_joints_rad'])):
            arm = HH._arm_polyline(kind, q)
            d = math.inf
            for tid, (x, y) in sf.FIXTURE_TAGS_F.items():
                P = square(x + ax, y, QUIET_M, sf.FIXTURE_TAG_Z_M)
                dd = HH._segment_distances(np.broadcast_to(L_w, P.shape), P, arm[:-1], arm[1:])
                d = min(d, float(dd.min()))
            out[f'{kind}_{pname}_mm'] = round(d * 1000.0, 1)
        blocked = 0
        for tid, (x, y) in sf.FIXTURE_TAGS_F.items():
            for Pt in square(x + ax, y, QUIET_M, sf.FIXTURE_TAG_Z_M):
                end = L_w + (Pt - L_w) * (1 - 0.002 / np.linalg.norm(Pt - L_w))
                for name, c, Rr, h in sf.tower_obbs_w(ax):
                    if name in ('pad', 'head', 'lens'):
                        continue
                    blocked += int(_seg_hits_obb(L_w, end, np.array(c), np.array(Rr), np.array(h)))
        out[f'{kind}_sight_lines_blocked_by_tower'] = blocked
    return out


def _seg_hits_obb(P0, P1, c, Rm, h):
    a0, a1 = (P0 - c) @ Rm, (P1 - c) @ Rm
    d = a1 - a0
    t0, t1 = 0.0, 1.0
    for i in range(3):
        if abs(d[i]) < 1e-15:
            if abs(a0[i]) > h[i]:
                return False
            continue
        ta, tb = sorted(((-h[i] - a0[i]) / d[i], (h[i] - a0[i]) / d[i]))
        t0, t1 = max(t0, ta), min(t1, tb)
        if t0 > t1:
            return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--kits', type=int, default=200000)
    ap.add_argument('--batch', type=int, default=5000)
    ap.add_argument('--seed', type=int, default=2413)
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    started = L.header()
    t0 = time.time()
    jobs = [(kind, pop, args.batch, [args.seed, i, ['v1', 'omx'].index(kind), ['production', 'band_uniform'].index(pop)])
            for kind in ('v1', 'omx') for pop in ('production', 'band_uniform')
            for i in range(args.kits // args.batch)]
    from concurrent.futures import ProcessPoolExecutor
    acc = {}
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        for kind, pop, res in ex.map(one_batch, jobs, chunksize=1):
            for key, v in res.items():
                acc.setdefault((kind, pop), {}).setdefault(key, []).append(v)
    summary = {'measured_lenses_quiet_margin_px': measured_lenses(), 'sight_lines': sight_lines(), 'populations': {}}
    for (kind, pop), res in sorted(acc.items()):
        d = {k: np.concatenate(v) for k, v in res.items()}
        n = len(d['m480'])
        row = {'kits': n}
        for tid in sorted(sf.FIXTURE_TAGS_F):
            m = d[f'm{tid}']
            row[f'tag{tid}'] = dict(lost_pct=round(100 * float(np.mean(m < LOST_PX)), 4), worst_px=round(float(m.min()), 2),
                                    p0_1_px=round(float(np.percentile(m, 0.1)), 2), median_px=round(float(np.median(m)), 2))
        for level in ('mat', 'top'):
            inside = np.ones(n, bool)
            for side in ('left', 'right', 'top', 'bottom'):
                inside &= d[f'{level}_{side}'] >= 0.0
            row[f'zone_inside_{level}_pct'] = round(100 * float(np.mean(inside)), 4)
            row[f'zone_{level}_p1_margins_px'] = {side: round(float(np.percentile(d[f'{level}_{side}'], 1)), 1)
                                                  for side in ('left', 'right', 'top', 'bottom')}
        both = np.ones(n, bool)
        for level in ('mat', 'top'):
            for side in ('left', 'right', 'top', 'bottom'):
                both &= d[f'{level}_{side}'] >= 0.0
        row['zone_inside_both_levels_pct'] = round(100 * float(np.mean(both)), 4)
        summary['populations'][f'{kind}_{pop}'] = row
    crit = {
        'c1_measured_lenses_quiet_zone_ge_60px': all(min(v.values()) >= 60.0 for k, v in
                                                     summary['measured_lenses_quiet_margin_px'].items()
                                                     if not k.endswith('nominal')),
        'c2_tag_lost_le_0_1pct': all(r[f'tag{t}']['lost_pct'] <= 0.1 for r in summary['populations'].values()
                                    for t in sorted(sf.FIXTURE_TAGS_F)),
        'c3_zone_inside_ge_99pct': all(r['zone_inside_both_levels_pct'] >= 99.0
                                      for r in summary['populations'].values()),
        'c4_sight_lines_ge_60mm': all(v >= 60.0 for k, v in summary['sight_lines'].items() if k.endswith('_mm'))
                                  and all(v == 0 for k, v in summary['sight_lines'].items() if 'blocked' in k),
    }
    out = dict(started)
    out.update(tool='run_view_proofs.py', contract_hash=sf.contract_hash(), kits_per_population=args.kits,
               seed=args.seed, seconds=round(time.time() - t0, 1), criteria=crit, summary=summary)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(out, indent=1))
    print('written', path)


if __name__ == '__main__':
    main()
