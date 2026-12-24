#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-3 of BUILD-SPEC-2.41.13 (WP-P): the mat check's solve error of the lens ACROSS the optical axis, the term of
``TOWER_LEAN_AT_LENS_M`` = (``LENS_FOLLOW_MAX_M`` + that error) / cos 18.8° (revision 2: "the mat check refuses a lens
farther than 10 mm across the axis, its own solve error is <= 6.6 mm at B (7 200 kits), so a rigid lean stays undetected
up to 17.5 mm at the lens").

Opt-in evidence, never collected by CI. Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_lean_proof.py --kits 2000 --tag p3_lean_pp

Per kit (``autocal_sim.sample_kit``): the product's arm check (``arm_check.run``) writes the calibration; then a mat
check at a later start (three looks, ``mat_check.screen`` + ``mat_check.measure`` against that calibration, the
camera where it was) solves the lens position; ``mat_check.lens_against_tower``'s reading is compared with the truth —
both in the tower's frame (the estimate through the arm check's fitted tower pose and mat slope, the truth through the
kit's true placement), split along / across ``mat_check.contract_axis``. The ACROSS error's maximum (and p99.9) over the
accepted kits is the lean term; ``--moved`` repeats the mat check after the mat and the camera moved (2 mm / 0.3°).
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

from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.autocal import arm_check, mat_check  # noqa: E402

S = L.S
COS_TILT = math.cos(math.radians(18.8))     # the axis's tilt the revision-2 derivation divides by


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]])


def _est_frame(P, pose):
    psi, tx, ty = pose
    out = np.array(P, float)
    out[:2] = (out[:2] - (tx, ty)) @ _rz(psi)
    return out


def _true_frame(P, place):
    c0, tT, psiT = place
    out = np.array(P, float)
    out[:2] = (out[:2] - c0 - tT) @ _rz(psiT) + c0
    return out


def one_kit(kind, seed, trial, contract_mode, population, moved):
    opt = S.Options() if population == 'r6' else S.Options(lens_population=population)
    rng = np.random.default_rng([seed, trial])
    kit = S.sample_kit(kind, rng, opt)
    if population == 'r6':
        L.set_lens(kit, *L.draw_r6_lens(seed, trial))
    inp = S.arm_check_inputs(kit, rng, opt)
    r = arm_check.run(inp.records, inp.looks, profile_id=S.PROFILE[kind])
    if not r.ok:
        return dict(trial=trial, accepted=False, first=r.code)
    cal = dict(r.calibration, target_removed=True)
    out = dict(trial=trial, accepted=True)
    cases = [('static', kit.mat, kit.cam)]
    if moved:
        mat1, cam1 = S.moved(kit, np.random.default_rng([seed, trial, 1]), opt)
        cases.append(('moved', mat1, cam1))
    axis = mat_check.contract_axis()
    for name, mat, cam in cases:
        frames = S.mat_check_frames(kit, cam, mat, np.random.default_rng([seed, trial, 3]), opt)
        found = mat_check.screen(frames, kind, profile='tower_v1', camera_streaming=True, stamp=0.0)
        if isinstance(found, mat_check.MatCheckResult):
            out[name] = dict(refused=found.code)
            continue
        m = mat_check.measure(found.field_med, found.fixture_med, cal, kind)
        ax = kit.ax
        Rt = mat_check.tilt_rotation(*cal['tilt'])
        P0 = np.array([ax, 0.0, sf.MAT_THICKNESS_M])
        L_a = P0 + Rt.T @ (np.asarray(m.lens_w, float) - P0)
        est = _est_frame(L_a, cal['tower_pose']) - (np.asarray(sf.LENS_F) + (ax, 0.0, 0.0))
        true = _true_frame(cam.lens, kit.tower_true) - (np.asarray(sf.LENS_F) + (ax, 0.0, 0.0))
        e = est - true
        out[name] = dict(err_across_mm=float(np.linalg.norm(e - (e @ axis) * axis)) * 1000,
                         err_along_mm=abs(float(e @ axis)) * 1000,
                         reading_across_mm=float(m.lens_across_m) * 1000,
                         true_across_mm=float(np.linalg.norm(true - (true @ axis) * axis)) * 1000)
    return out


def _work(job):
    kind, seed, trials, contract_mode, population, moved = job
    with L.contract(contract_mode):
        return job, [one_kit(kind, seed, t, contract_mode, population, moved) for t in trials]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--population', choices=('production', 'band_uniform'), default='production')
    ap.add_argument('--kits', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=2413)
    ap.add_argument('--moved', action='store_true')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    ap.add_argument('--chunk', type=int, default=20)
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    started = L.header()
    t0 = time.time()
    jobs = [(kind, args.seed, list(range(i, min(i + args.chunk, args.kits))), 'repo', args.population,
             args.moved) for kind in ('v1', 'omx') for i in range(0, args.kits, args.chunk)]
    from concurrent.futures import ProcessPoolExecutor
    acc = {}
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        for (kind, *_r), recs in ex.map(_work, jobs, chunksize=1):
            acc.setdefault(kind, []).extend(recs)
    summary = {}
    for kind, recs in sorted(acc.items()):
        ok = [r for r in recs if r['accepted']]
        row = dict(kits=len(recs), accepted=len(ok))
        for case in ('static', 'moved'):
            vals = [r[case] for r in ok if case in r and 'err_across_mm' in r[case]]
            if not vals:
                continue
            a = np.array([v['err_across_mm'] for v in vals])
            row[case] = dict(n=len(vals), refused=sum(1 for r in ok if case in r and 'refused' in r[case]),
                             err_across=L.stats(a), err_across_p999_mm=round(float(np.percentile(a, 99.9)), 3),
                             err_along=L.stats([v['err_along_mm'] for v in vals]))
        st = row.get('static')
        if st:
            worst = st['err_across']['max']
            row['lean_at_lens_mm'] = round((sf.LENS_FOLLOW_MAX_M * 1000 + worst) / COS_TILT, 2)
        summary[kind] = row
    worst = max(summary[k]['static']['err_across']['max'] for k in summary)
    out = dict(started)
    out.update(tool='run_lean_proof.py', contract_hash=sf.contract_hash(),
               population=args.population, kits=args.kits, seed=args.seed, seconds=round(time.time() - t0, 1),
               lens_follow_max_mm=sf.LENS_FOLLOW_MAX_M * 1000, cos_18_8=round(COS_TILT, 5),
               lean_today_mm=sf.TOWER_LEAN_AT_LENS_M * 1000, worst_err_across_mm=worst,
               lean_from_worst_mm=round((sf.LENS_FOLLOW_MAX_M * 1000 + worst) / COS_TILT, 2), summary=summary)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(out, indent=1))
    print('written', path)


if __name__ == '__main__':
    main()
