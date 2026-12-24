#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-5 of BUILD-SPEC-2.41.13 (WP-P): the mat check's field tags over kits, release 2.41.12 against this tree.

Opt-in evidence, never collected by CI. Usage (from ``physical_ai_tools/physical_ai_server``)::

    git archive 704f7fa3 physical_ai_tools/physical_ai_server | tar -x -C <before>
    python test/proofs_2_41_13/run_field_tags.py --before-tree <before> --kits 100000 --tag p5_field_tags

The repository's kit simulator, exactly as ``spec_2_41_13/probes/p_p5b_field_tags_sim.py`` reads it: per kit
``autocal_sim.sample_kit(kind, default_rng([11, trial]), Options())`` and ``mat_check_frames`` (three looks, a quarter
of the field tags hidden at random — the simulator's arm occlusion —, pixel noise, a tag seen only with every corner
``autocal_sim.visible``); per kit the FEWEST field tags any of its three frames shows. A kit below
``mat_check.MIN_FIELD_TAGS`` (6) is refused ``tags_hidden``.

Each configuration runs in its own interpreter on its own tree, so release 2.41.12's level is ITS simulator, contract
and lens population (the 704f7fa3 tree), never an emulation of it:

* ``before`` — the 704f7fa3 tree (contract 0087eb45…, its lens population, a tag seen 6 px inside the picture);
* ``after`` — this tree (its contract, the lens population ``production``, ``autocal_sim.VISIBLE_BORDER_PX`` = the
  product's ``tags.EDGE_MARGIN_PX`` 8 px: WP-R4's border rule);
* ``after_6px`` — this tree with the old 6 px border (WP-R4's own share, for the report);
* ``after_band_uniform`` — this tree, lenses uniform over ``LENS_BAND`` (the stress case, for the report).

``--v1-far-r R`` moves the V1 mat's far tags 404, 405, 406 to radius R on their azimuths in every ``after``
configuration (BUILD-SPEC §2.2 P9: r 0.39 → 0.365 m, only if the plain run fails), before the kits are drawn.

Criterion (P-5): ``after`` ≤ ``before`` per arm (BUILD-SPEC: "≤ 0.25 %, today's 704f7fa3 level"); with Wilson 95 %
intervals, since 400 kits (the spec's probe) resolve 0.25 % as one kit.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(os.path.dirname(HERE))
CONFIGS = ('before', 'after', 'after_6px', 'after_band_uniform')


P9_TAGS = (404, 405, 406)


def _worker(tree, config, kind, lo, hi, far_r):
    """Runs inside its own interpreter: ``[min field tags per kit]`` for trials ``lo`` … ``hi - 1``."""
    for v in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
        os.environ.setdefault(v, '1')
    sys.path[:0] = [os.path.join(tree, 'test'), tree]
    import numpy as np
    import autocal_sim as S
    from physical_ai_server.workflow import scene_fixture as SF
    if far_r and config != 'before':
        tags = dict(SF.ARM_V1['mat_tags_f'])
        for tid in P9_TAGS:
            x, y = tags[tid]
            az = math.atan2(y, x)
            tags[tid] = (round(far_r * math.cos(az), 4), round(far_r * math.sin(az), 4))
        SF.ARM_V1['mat_tags_f'] = tags
        assert SF.ARMS['v1'] is SF.ARM_V1
    opt = S.Options()
    if config == 'after_band_uniform':
        opt = S.Options(lens_population='band_uniform')
    if config == 'after_6px':
        S.VISIBLE_BORDER_PX = 6.0
    field = set(SF.ARMS[kind]['mat_tags_f'])
    mins, unseen = [], {}
    for trial in range(lo, hi):
        kit = S.sample_kit(kind, np.random.default_rng([11, trial]), opt)
        frames = S.mat_check_frames(kit, kit.cam, kit.mat, np.random.default_rng([11, trial, 3]), opt)
        seen = [field & set(f.tags) for f in frames]
        mins.append(min(len(s) for s in seen))
        for tid, P in S.mat_points(kit, kit.mat).items():
            if tid in field and not S.visible(kit.cam.project(P)):
                unseen[tid] = unseen.get(tid, 0) + 1
    border = getattr(S, 'VISIBLE_BORDER_PX', 6.0)
    return dict(mins=mins, out_of_picture={str(k): v for k, v in sorted(unseen.items())},
                contract_hash=SF.contract_hash(), lens_f_nominal=SF.LENS_NOMINAL['f_px'], border_px=border,
                v1_far_tags={str(t): SF.ARMS['v1']['mat_tags_f'][t] for t in P9_TAGS})


def _wilson(k, n, z=1.959964):
    p = k / n
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    return [round(100 * max(0.0, centre - half), 4), round(100 * (centre + half), 4)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--before-tree', required=False)
    ap.add_argument('--kits', type=int, default=100000)
    ap.add_argument('--chunk', type=int, default=5000)
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    ap.add_argument('--tag')
    ap.add_argument('--v1-far-r', type=float, default=0.0)
    ap.add_argument('--worker', nargs=6, metavar=('TREE', 'CONFIG', 'KIND', 'LO', 'HI', 'FAR_R'))
    args = ap.parse_args(argv)
    if args.worker:
        tree, config, kind, lo, hi, far_r = args.worker
        print(json.dumps(_worker(tree, config, kind, int(lo), int(hi), float(far_r))))
        return
    if not (args.before_tree and args.tag):
        ap.error('--before-tree and --tag are required')
    sys.path.insert(0, HERE)
    import proof_lib as L
    started = L.header()
    t0 = time.time()
    trees = {c: (os.path.abspath(os.path.join(args.before_tree, 'physical_ai_tools', 'physical_ai_server'))
                 if c == 'before' else SERVER) for c in CONFIGS}
    jobs = [(c, kind, lo, min(lo + args.chunk, args.kits)) for c in CONFIGS for kind in ('v1', 'omx')
            for lo in range(0, args.kits, args.chunk)]
    from concurrent.futures import ThreadPoolExecutor

    def run(job):
        c, kind, lo, hi = job
        out = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--worker', trees[c], c, kind,
                              str(lo), str(hi), str(args.v1_far_r)], capture_output=True, text=True, check=True, cwd=trees[c])
        return job, json.loads(out.stdout.strip().splitlines()[-1])
    acc = {}
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        for (c, kind, _lo, _hi), res in ex.map(run, jobs):
            a = acc.setdefault((c, kind), dict(mins=[], out=dict(), meta=None))
            a['mins'].extend(res['mins'])
            for t, v in res['out_of_picture'].items():
                a['out'][t] = a['out'].get(t, 0) + v
            meta = {k: res[k] for k in ('contract_hash', 'lens_f_nominal', 'border_px', 'v1_far_tags')}
            assert a['meta'] in (None, meta), (a['meta'], meta)
            a['meta'] = meta
    summary = {}
    for (c, kind), a in sorted(acc.items()):
        n = len(a['mins'])
        mins = sorted(a['mins'])
        k6 = sum(m < 6 for m in mins)
        summary[f'{c}_{kind}'] = dict(
            **a['meta'], kits=n, below_6=k6, below_6_pct=round(100 * k6 / n, 4), below_6_pct_wilson95=_wilson(k6, n),
            below_8_pct=round(100 * sum(m < 8 for m in mins) / n, 4), median=mins[n // 2], min=mins[0],
            out_of_picture_pct={t: round(100 * v / n, 3) for t, v in sorted(a['out'].items())})
    crit = {}
    for kind in ('v1', 'omx'):
        b, a = summary[f'before_{kind}'], summary[f'after_{kind}']
        crit[kind] = dict(before_pct=b['below_6_pct'], after_pct=a['below_6_pct'],
                          after_le_before=a['below_6_pct'] <= b['below_6_pct'],
                          intervals_overlap=a['below_6_pct_wilson95'][0] <= b['below_6_pct_wilson95'][1],
                          after_le_spec_0_25pct=a['below_6_pct'] <= 0.25)
    out = dict(started)
    out.update(tool='run_field_tags.py', before_tree=trees['before'], kits=args.kits, v1_far_r=args.v1_far_r or None,
               seconds=round(time.time() - t0, 1), criterion=crit, summary=summary)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(dict(criterion=crit, summary=summary), indent=1))
    print('written', path)


if __name__ == '__main__':
    main()
