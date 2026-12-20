#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""K2 (BUILD-SPEC-2.41.13 WP-K): WP-T1's acceptance set re-judged on this tree's contract.

``robotis_ai_setup/tests/fixtures/v1_limp_starts_b.json`` carries the 807 physically possible limp starts of the V1
(INPUTS: ``start``, from revision 4's ``p42_X0.575.npz``) and, per glide, the server guard's verdict on it (``refused``,
``margin_m``, ``part``: the reference ``test_feetech_tower_check.py`` holds the V1 driver's tower check to). The
reference came from ``scratch/build-WP-T1/ref_server.py`` (band mode); this file is that method in the repository, so a
contract change re-derives the verdicts from the tree instead of by hand:

``fixture_guard.TowerGuard`` on ``TOWER_T1_PARTS`` at the contract place, ``TOWER_RESIDUAL_DRIVER_M``, the V1's design
droop envelope with κ, every dense sample of the straight joint line to HOME with the claw blended 0 → 0.9 rad and
judged in 0.1 rad bands: the glide's smallest margin and its part.

Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_limp_starts_margins.py --tag k2_limp_starts            # report only
    python test/proofs_2_41_13/run_limp_starts_margins.py --tag k2_limp_starts --write    # rewrite the fixture

The starts are never changed; ``--write`` rewrites only the verdict fields and the header's counts. ``--contract r6``
judges on release 2.41.12's contract (``proof_lib.contract('r6')``): it must reproduce the fixture as it was committed
(every margin to 1e-9), which proves this port equals ``ref_server.py``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_lib as L  # noqa: E402

import numpy as np  # noqa: E402

from physical_ai_server.workflow import arm_cells, fixture_guard as FG, scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.v1_ik import V1IKSolver  # noqa: E402

FIXTURE = L.HERE.parents[3] / 'robotis_ai_setup' / 'tests' / 'fixtures' / 'v1_limp_starts_b.json'
_IK = V1IKSolver()


def _frames(Q):
    out = np.stack([np.stack([np.asarray(f) for f in _IK.link_frames(list(q))[1:6]]) for q in Q])
    out[:, :, 2, 3] += sf.LIFT_M
    return out


def judge_all(glides, home, claw_end):
    parts = [FG.Part(n, c, r, h) for n, c, r, h in sf.tower_obbs_w(0.0, None) if n in sf.TOWER_T1_PARTS]
    g = FG.TowerGuard('v1', _frames, parts, arm_cells.ARM_CELLS['v1'], sf.ARM_V1['link_masses'],
                      sf.TOWER_RESIDUAL_DRIVER_M, sf.TOWER_DROOP_DESIGN_ENV_RAD['v1'], False)
    out = []
    for glide in glides:
        Q = FG.dense_samples('v1', np.asarray(glide['start'], float), np.asarray(home, float))
        n = len(Q) - 1
        claw = claw_end * np.arange(n + 1) / n
        worst, part = math.inf, None
        for k in range(int(round(claw_end / 0.1))):
            lo, hi = k * 0.1, k * 0.1 + 0.1
            sel = np.nonzero((claw >= lo - 1e-9) & (claw <= hi + 1e-9))[0]
            if not len(sel):
                continue
            M = g.margins(Q[sel], lo, hi, broad=False, precheck=False).M
            a, b = np.unravel_index(int(np.argmin(M)), M.shape)
            if M[a, b] < worst:
                worst, part = float(M[a, b]), g.parts[b].name
        out.append((worst, part))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag', required=True)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--contract', choices=('repo', 'r6'), default='repo')
    args = ap.parse_args(argv)
    started = L.header()
    t0 = time.time()
    d = json.loads(FIXTURE.read_text(encoding='utf-8'))
    glides = d['glides']
    with L.contract(args.contract) as chash:
        res = judge_all(glides, d['home'], d['claw_end'])
        residual = sf.TOWER_RESIDUAL_DRIVER_M
    if args.write and args.contract != 'repo':
        raise SystemExit('--write only on the tree\'s own contract')
    placed = [m for g, (m, _p) in zip(glides, res) if g['start'][1] > 0.5]
    refused = [(m, p) for m, p in res if m < 0.0]
    by_part = {}
    for _m, p in refused:
        by_part[p] = by_part.get(p, 0) + 1
    changed = [dict(index=i, start=g['start'], old=[g['refused'], g['margin_m'], g['part']], new=[m < 0.0, m, p])
               for i, (g, (m, p)) in enumerate(zip(glides, res))
               if (g['refused'], g['part']) != (m < 0.0, p) or abs(g['margin_m'] - m) > 1e-9]
    fallen = all(g['start'][1] <= 0.30 for g, (m, _p) in zip(glides, res) if m < 0.0)
    summary = dict(glides=len(glides), refused=len(refused), refused_by_part=dict(sorted(by_part.items())),
                   refused_all_fallen_back=fallen, placed=len(placed),
                   placed_refused=sum(m < 0.0 for m in placed),
                   smallest_placed_margin_mm=round(1000 * min(placed), 2),
                   verdicts_changed=sum(c['old'][0] != c['new'][0] for c in changed),
                   margins_changed=len(changed),
                   residual_driver_m=residual, contract_hash=chash, contract=args.contract)
    if args.write:
        for g, (m, p) in zip(glides, res):
            g['refused'], g['margin_m'], g['part'] = bool(m < 0.0), m, p
        parts_text = ', '.join(f'{p} {n}' for p, n in sorted(by_part.items()))
        d['about'] = (f"WP-T1's acceptance set (spec 40, revision 6; the revision-4 amendment of WP-T1; verdicts "
                      f"re-judged on contract {sf.contract_hash()[:8]}, release 2.41.13): the {len(glides)} physically "
                      f"possible limp starts of the V1 at placement B, each judged as its activation glide - the straight "
                      f"joint line to HOME with the claw blended from claw_start to claw_end - against TOWER_T1_PARTS "
                      f"with the driver's allowance. {len(refused)} are refused ({parts_text}), every one fallen back "
                      f"(joint 2 <= 0.30 rad); none of the {len(placed)} placed starts (joint 2 > 0.5 rad), the smallest "
                      f"of their margins {1000 * min(placed):.1f} mm.")
        d['refused_from'] = ('the margin below 0 (margin_from); revision 6 took the set from scratch/r6/out/'
                             'p08_wpt1_gabs.json, which equals this rule on its contract')
        d['margin_from'] = ("physical_ai_server/workflow/fixture_guard.TowerGuard on TOWER_T1_PARTS at the contract "
                            "place, TOWER_RESIDUAL_DRIVER_M, the V1's design droop envelope and kappa, the claw in 0.1 rad "
                            "bands, every part at every dense sample: the smallest margin of the glide and its part "
                            "(physical_ai_tools/physical_ai_server/test/proofs_2_41_13/run_limp_starts_margins.py; "
                            "before it scratch/build-WP-T1/ref_server.py)")
        lines = ['{']
        for k, v in d.items():
            if k != 'glides':
                lines.append(f'  {json.dumps(k)}: {json.dumps(v)},')
        lines.append('  "glides": [')
        for n, g in enumerate(glides):
            lines.append('    ' + json.dumps(g) + (',' if n < len(glides) - 1 else ''))
        lines += ['  ]', '}']
        FIXTURE.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    out = dict(started)
    out.update(tool='run_limp_starts_margins.py', seconds=round(time.time() - t0, 1), written=args.write,
               summary=summary, changed=changed)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=1))
    print('changed glides:', len(changed))
    print('written', path)


if __name__ == '__main__':
    main()
