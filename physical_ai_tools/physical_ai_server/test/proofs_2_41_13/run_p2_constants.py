#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-2 / P-3 of BUILD-SPEC-2.41.13 (WP-P): the guard's constants from the residual and lean proofs' outputs.

Opt-in evidence, never collected by CI. It reads only outputs::

    python test/proofs_2_41_13/run_p2_constants.py --sample <plan>/p2_kits/p2_pp_s01_kits.json \
        --holdout <plan>/p2_kits/p2_pp_s23_kits.json <plan>/p2_kits/p2_pp_s45_kits.json \
        --stress <plan>/p2_kits/p2_bu_s01_kits.json --lean out/p3_lean_pp.json --tag p2_constants

* **Residuals** (P-2): per arm the largest residual of the SAMPLE (calibrated: every accepted kit of every cell, every
  probe group with the guard's route; uncalibrated: every kit of the design cells), rounded up to 0.5 mm above it
  (``ceil((max + 0.5 mm) / 0.5 mm) · 0.5 mm``: revision 6's 12.25 → 13.0, 9.35 → 10.0 and 25.4 → 26.0 follow it; its
  OMX uncalibrated 19.1 → 19.5 does not, the rule gives 20.0).
* **R32 on the HOLDOUT samples** (other seeds): the cells of one seed share one arm draw per trial
  (``default_rng([seed, trial])``, the same ``sample_kit`` stream scaled by the cell), so an ARM is a distinct
  ``(seed, trial)`` and is counted once, however many of its cell rows exceed. Calibrated, the four design cells (truth
  ``'nominal'``: base, inl02, skew02, skew04) and the eight stress cells are reported apart; uncalibrated, the design
  cells. A maximum over n arms bounds the p-quantile only with confidence 1 − pⁿ (Wilks' non-parametric tolerance
  limit; ``wilks``): over 300 arms "max + 0.5 mm" is a p99-class bound (95 %), not a one-in-a-thousand one.
* **κ** (P-3): the largest true-sag / chain-bound ratio of the sample (revision 6's ``gabs`` convention, which r6 p01
  reported as 2.49 / 1.71), + 0.05 rounded up to 0.1 (2.49 → 2.6, 1.71 → 1.8); the guard's own δ-box ratio and the
  absolute excess of the sag over δ(κ) are reported beside it.
* **The lean** (P-3): (``LENS_FOLLOW_MAX_M`` + the mat check's worst lens error across the axis) / cos 18.8°, rounded
  up to 0.5 mm.

"Old" is release 2.41.12's contract (``proof_lib.contract('r6')``, whatever this tree holds). A constant whose proven
value is BELOW the old one keeps the old one (a safety allowance only grows without the owner; the smaller value is
reported for the sign-off). ``new_mm`` is what the rule gives; ``tree_mm`` what this tree holds — the owner may keep a
value below the rule (2.41.14: 14.5 / 11.5 after D-M3, "loose until the bench results") — and ``sample_vs_tree`` /
``holdout_vs_tree`` count the arms over the tree's value.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_lib as L  # noqa: E402

from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402

GROUPS = ('upper', 'column', 'base', 'route')
DESIGN = L.UNCAL_DESIGN_CELLS                                               # the uncalibrated residual's design cells
CAL_DESIGN = tuple(c for c, v in L.CELLS.items() if v[2] == 'nominal')      # base, inl02, skew02, skew04
CAL_STRESS = tuple(c for c in L.CELLS if c not in CAL_DESIGN)


def _ceil(v, step, margin):
    return round(math.ceil(round((v + margin) / step, 9)) * step, 4)


def _load(paths):
    out = []
    for p in paths:
        out.extend(json.load(open(p)))
    return out


def per_arm(kits):
    """``(calibrated, uncalibrated)`` rows per arm kind, each row carrying its ``cell`` and ``seed``."""
    cal, unc = {}, {}
    for rec in kits:
        tag = dict(cell=rec['cell'], seed=rec['seed'])
        if rec['what'] == 'cal':
            for r in rec['records']:
                if r.get('accepted'):
                    cal.setdefault(rec['kind'], []).append(dict(r, **tag))
        elif rec['cell'] in DESIGN:
            unc.setdefault(rec['kind'], []).extend(dict(r, **tag) for r in rec['records'])
    return cal, unc


def _worst(r, key):
    return max(r[key][g] for g in GROUPS)


def wilks(n):
    """The confidence with which a maximum over ``n`` independent arms bounds the p99 / p99.9 / p99.5 quantile."""
    return dict(arms=n, p99=round(1 - 0.99 ** n, 3), p995=round(1 - 0.995 ** n, 3), p999=round(1 - 0.999 ** n, 3))


def exceed(rows, key, limit_mm, cells=None):
    """R32 over distinct arms ``(seed, trial)`` of ``rows`` (restricted to ``cells``): how many arms, how many of them
    exceed ``limit_mm`` in at least one of their cell rows, in which cells, and the largest residual."""
    rows = [r for r in rows if cells is None or r['cell'] in cells]
    arms = {(r['seed'], r['trial']) for r in rows}
    over = [r for r in rows if _worst(r, key) > limit_mm]
    return dict(arms=len(arms), cell_rows=len(rows), exceed_arms=len({(r['seed'], r['trial']) for r in over}),
                exceed_cell_rows=len(over), exceed_cells=sorted({r['cell'] for r in over}),
                max_mm=round(max(_worst(r, key) for r in rows), 3) if rows else None, wilks=wilks(len(arms)))


def _ratio_max(rows, key):
    vals = [max(r[key].values()) for r in rows if r.get(key)]
    return round(max(vals), 3) if vals else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--sample', nargs='+', required=True)
    ap.add_argument('--holdout', nargs='*', default=[])
    ap.add_argument('--stress', nargs='*', default=[])
    ap.add_argument('--lean', required=True)
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    started = L.header()
    cal, unc = per_arm(_load(args.sample))
    hcal, hunc = per_arm(_load(args.holdout)) if args.holdout else ({}, {})
    scal, sunc = per_arm(_load(args.stress)) if args.stress else ({}, {})
    with L.contract('r6', open_lens_band=False):
        old_srv, old_unc = dict(sf.TOWER_RESIDUAL_SERVER_M), dict(sf.TOWER_RESIDUAL_UNCALIBRATED_M)
        old_kappa, old_lean = dict(sf.TOWER_DROOP_KAPPA), float(sf.TOWER_LEAN_AT_LENS_M)
    tree = dict(server=dict(sf.TOWER_RESIDUAL_SERVER_M), uncalibrated=dict(sf.TOWER_RESIDUAL_UNCALIBRATED_M),
                kappa=dict(sf.TOWER_DROOP_KAPPA), lean=sf.TOWER_LEAN_AT_LENS_M, driver=sf.TOWER_RESIDUAL_DRIVER_M)
    res = {}
    for kind in ('v1', 'omx'):
        cmax = max(max(r['res_a_mm'][g] for g in GROUPS) for r in cal[kind])
        umax = max(max(r['res_mm'][g] for g in GROUPS) for r in unc[kind])
        gabs = max(max(r['gabs_ratio'].values()) for r in cal[kind] if r.get('gabs_ratio'))
        prod = max(max(r['product_ratio'].values()) for r in cal[kind] if r.get('product_ratio'))
        excess = max(max(r['kappa_excess_mm'].values()) for r in cal[kind] if r.get('kappa_excess_mm'))
        p_srv, p_unc, p_kappa = _ceil(cmax, 0.5, 0.5), _ceil(umax, 0.5, 0.5), _ceil(gabs, 0.1, 0.05)

        def r32(rows, key, limit_mm, split):
            if not split:
                return exceed(rows, key, limit_mm)
            return dict(design_cells=exceed(rows, key, limit_mm, CAL_DESIGN),
                        stress_cells=exceed(rows, key, limit_mm, CAL_STRESS), all_cells=exceed(rows, key, limit_mm))
        new_srv, new_unc = max(p_srv, old_srv[kind] * 1000), max(p_unc, old_unc[kind] * 1000)
        tree_srv, tree_unc = tree['server'][kind] * 1000, tree['uncalibrated'][kind] * 1000
        hk = hcal.get(kind, [])
        row = dict(
            calibrated=dict(sample_kits=len(cal[kind]), sample_max_mm=round(cmax, 3), old_mm=old_srv[kind] * 1000,
                            proven_mm=p_srv, new_mm=max(p_srv, old_srv[kind] * 1000),
                            res_w_sample_max_mm=round(max(max(r['res_w_mm'][g] for g in GROUPS) for r in cal[kind]), 3),
                            sample_arms=len({(r['seed'], r['trial']) for r in cal[kind]}),
                            holdout_vs_old=r32(hk, 'res_a_mm', old_srv[kind] * 1000, True),
                            holdout_vs_new=r32(hk, 'res_a_mm', new_srv, True),
                            tree_mm=round(tree_srv, 3), sample_vs_tree=r32(cal[kind], 'res_a_mm', tree_srv, True),
                            holdout_vs_tree=r32(hk, 'res_a_mm', tree_srv, True),
                            stress_max_mm=round(max(max(r['res_a_mm'][g] for g in GROUPS) for r in scal[kind]), 3)
                            if scal.get(kind) else None),
            uncalibrated=dict(sample_kits=len(unc[kind]), sample_max_mm=round(umax, 3), old_mm=old_unc[kind] * 1000,
                              proven_mm=p_unc, new_mm=max(p_unc, old_unc[kind] * 1000),
                              sample_arms=len({(r['seed'], r['trial']) for r in unc[kind]}),
                              holdout_vs_old=r32(hunc.get(kind, []), 'res_mm', old_unc[kind] * 1000, False),
                              holdout_vs_new=r32(hunc.get(kind, []), 'res_mm', new_unc, False),
                              tree_mm=round(tree_unc, 3), sample_vs_tree=r32(unc[kind], 'res_mm', tree_unc, False),
                              holdout_vs_tree=r32(hunc.get(kind, []), 'res_mm', tree_unc, False),
                              stress_max_mm=round(max(max(r['res_mm'][g] for g in GROUPS) for r in sunc[kind]), 3)
                              if sunc.get(kind) else None),
            kappa=dict(gabs_ratio_max=round(gabs, 3), old=old_kappa[kind], proven=p_kappa,
                       new=max(p_kappa, old_kappa[kind]), product_ratio_max=round(prod, 3),
                       excess_over_delta_kappa_mm=round(excess, 3),
                       holdout_gabs_ratio_max=_ratio_max(hk, 'gabs_ratio'),
                       holdout_excess_over_delta_kappa_mm=_ratio_max(hk, 'kappa_excess_mm')))
        res[kind] = row
    lean = json.load(open(args.lean))
    worst = lean['worst_err_across_mm']
    proven_lean = _ceil((sf.LENS_FOLLOW_MAX_M * 1000 + worst) / math.cos(math.radians(18.8)), 0.5, 0.0)
    out = dict(started)
    out.update(tool='run_p2_constants.py', contract_hash=sf.contract_hash(),
               inputs=dict(sample=[os.path.basename(p) for p in args.sample],
                           holdout=[os.path.basename(p) for p in args.holdout],
                           stress=[os.path.basename(p) for p in args.stress], lean=os.path.basename(args.lean)),
               residuals_kappa=res,
               lean=dict(mat_check_err_across_worst_mm=worst, old_mm=old_lean * 1000,
                         proven_mm=proven_lean, new_mm=max(proven_lean, old_lean * 1000)),
               driver_twin_mm=res['v1']['uncalibrated']['new_mm'], this_tree_holds=tree)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in out.items() if k in ('residuals_kappa', 'lean', 'driver_twin_mm')}, indent=1))
    print('written', path)


if __name__ == '__main__':
    main()
