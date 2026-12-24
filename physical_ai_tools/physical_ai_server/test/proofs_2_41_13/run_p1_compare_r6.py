#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-1's acceptance (BUILD-SPEC-2.41.13 §3 WP-P): does run_tower_residual_mc.py reproduce revision 6 within ITS Monte
Carlo noise?

Opt-in evidence, never collected by CI. It reads only outputs: revision 6's own probes' JSON (``p01_<kind>_<cell>_s<seed>
.json``, ``p04_<kind>_<cell>_s<seed>.json``; the original run's seeds 0-1 and the replicate seeds this implementation ran
with r6's unmodified scripts) and this tool's ``p1_r6_*.json`` summaries plus one per-kit file::

    python test/proofs_2_41_13/run_p1_compare_r6.py --r6-out <r6/out> <r6-copy/out> \
        --mine out/p1_r6_reproduction.json out/p1_r6_replicate_s23.json out/p1_r6_replicate_s45.json \
        --mine-kits <plan>/impl_2_41_13/p1_kits/p1_r6_reproduction_kits.json --tag p1_compare_r6

The two tools are different simulators of the same kits (r6: mc8v's truth and estimator; this tool: the product's
``autocal_sim`` and arm check), so no kit is the same draw and the comparison is statistical:

* A — the statistic the spec names (calibrated: the max over every guard-box corner, every accepted kit, every cell,
  per pair of seeds; uncalibrated: the same over the design cells), r6 against itself over its replicate seeds and this
  tool against r6;
* B — the per-cell, per-group medians and 95th percentiles of the same seeds (well resolved where a maximum is not):
  the differences between the tools against r6's own seed-to-seed differences.

Verdict: reproduced when B shows no bias beyond r6's own seed-to-seed spread and every value of A lies inside the range
r6's own replicates span (widened by nothing). The spec's ±0.5 / ±1.0 mm were its estimate of that noise; this file
measures it.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
from pathlib import Path
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_lib as L  # noqa: E402

import numpy as np  # noqa: E402

CAL_CELLS = ('base', 'inl02', 'skew02', 'skew04', 'droop3x', 'p14', 'tilt05', 'worst', 'badtower', 'stress', 'zero2x',
             'skew04d3')
DESIGN_UNCAL = ('base', 'inl02', 'skew02', 'skew04', 'backlash2x')
GROUPS = ('upper', 'column', 'base')
SPEC = {('cal', 'v1'): (12.25, 0.5), ('cal', 'omx'): (9.35, 0.5), ('uncal', 'v1'): (25.4, 1.0),
        ('uncal', 'omx'): (19.1, 1.0)}


def _r6_files(dirs, probe):
    out = {}
    for d in dirs:
        for f in glob.glob(os.path.join(d, f'{probe}_*_s*.json')):
            m = re.match(rf'{probe}_(v1|omx)_(\w+?)_s(\d+)\.json$', os.path.basename(f))
            if m:
                out[(m.group(1), m.group(2), int(m.group(3)))] = json.load(open(f))
    return out


def _run_name(folder) -> str:
    """The end of the path, which tells two runs apart, without the folders of the machine it ran on."""
    p = Path(folder).resolve()
    p = p.relative_to(Path.home() if p.is_relative_to(Path.home()) else p.anchor)
    return '/'.join(p.parts[-3:])


def _quantile(values, q):
    return float(np.percentile(np.asarray(values, float), q))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--r6-out', nargs='+', required=True)
    ap.add_argument('--mine', nargs='+', required=True)
    ap.add_argument('--mine-kits', required=True)
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    started = L.header()
    p01, p04 = _r6_files(args.r6_out, 'p01'), _r6_files(args.r6_out, 'p04')
    mine = [json.load(open(f)) for f in args.mine]
    out = dict(started)
    out.update(tool='run_p1_compare_r6.py', r6_out=[_run_name(f) for f in args.r6_out], mine=[os.path.basename(f) for f in args.mine])

    # ── A: the maxima ──────────────────────────────────────────────────────────────────────────────────────────────
    a = {}
    for kind in ('v1', 'omx'):
        seeds = sorted({s for (k, c, s) in p01 if k == kind})
        r6_cal = {s: max(p01[(kind, c, s)]['residual_nd_accepted'][g]['max'] for c in CAL_CELLS for g in GROUPS
                         if (kind, c, s) in p01 and p01[(kind, c, s)]['residual_nd_accepted'][g].get('n'))
                  for s in seeds if all((kind, c, s) in p01 for c in CAL_CELLS)}
        useeds = sorted({s for (k, c, s) in p04 if k == kind})
        r6_uncal = {s: max(p04[(kind, c, s)]['box_residual_mm'][g]['max'] for c in DESIGN_UNCAL for g in GROUPS)
                    for s in useeds if all((kind, c, s) in p04 for c in DESIGN_UNCAL)}
        pairs = lambda d: {f'{s},{s + 1}': max(d[s], d[s + 1]) for s in d if s % 2 == 0 and s + 1 in d}  # noqa: E731
        mine_cal = {','.join(map(str, m['seeds'])): m['summary'][kind]['calibrated']['res_a_p51_max_mm'] for m in mine}
        mine_uncal = {','.join(map(str, m['uncal_seeds'])): m['summary'][kind]['uncalibrated']['design_p51_max_mm']
                      for m in mine}
        r6_cal_pairs, r6_uncal_pairs = pairs(r6_cal), pairs(r6_uncal)
        row = {}
        for what, r6_single, r6_pairs, mv in (('cal', r6_cal, r6_cal_pairs, mine_cal),
                                              ('uncal', r6_uncal, r6_uncal_pairs, mine_uncal)):
            target, tol = SPEC[(what, kind)]
            pv = list(r6_pairs.values())
            sv = list(r6_single.values())
            inside = {}
            for key, v in mv.items():
                ref = sv if ',' not in key else pv
                inside[key] = bool(ref) and min(ref) <= v <= max(ref)
            row[what] = dict(
                spec_target=target, spec_tolerance=tol,
                r6_per_seed=r6_single, r6_per_seed_pair=r6_pairs,
                r6_pair_range=[min(pv), max(pv)] if pv else None,
                r6_pairs_inside_spec_tolerance=f'{sum(abs(v - target) <= tol for v in pv)} of {len(pv)}',
                r6_seeds_inside_spec_tolerance=f'{sum(abs(v - target) <= tol for v in sv)} of {len(sv)}',
                mine=mv, mine_inside_spec_tolerance={k: abs(v - target) <= tol for k, v in mv.items()},
                mine_inside_r6_own_range=inside)
        a[kind] = row
    out['A_maxima'] = a

    # ── B: the medians and 95th percentiles per cell and group, seeds 0 and 1 ─────────────────────────────────────
    kits = json.load(open(args.mine_kits))
    mine_q = {}
    for rec in kits:
        if rec['what'] == 'cal':
            vals = [r for r in rec['records'] if r.get('accepted')]
            for g in GROUPS:
                mine_q.setdefault((rec['kind'], rec['cell'], rec['seed'], g), []).extend(r['res_a_mm'][g] for r in vals)
    b = {}
    for kind in ('v1', 'omx'):
        rows = {q: dict(tool_minus_r6=[], r6_s0_minus_s1=[], tool_s0_minus_s1=[]) for q in ('p50', 'p95')}
        for c in CAL_CELLS:
            for g in GROUPS:
                r6s = {s: p01.get((kind, c, s), {}).get('residual_nd_accepted', {}).get(g) for s in (0, 1)}
                if not all(r6s.values()) or not all(r6s[s].get('n') for s in (0, 1)):
                    continue
                mq = {s: mine_q.get((kind, c, s, g)) for s in (0, 1)}
                if not all(mq.values()):
                    continue
                for q, pct in (('p50', 50), ('p95', 95)):
                    m0, m1 = _quantile(mq[0], pct), _quantile(mq[1], pct)
                    rows[q]['tool_minus_r6'] += [m0 - r6s[0][q], m1 - r6s[1][q]]
                    rows[q]['r6_s0_minus_s1'].append(r6s[0][q] - r6s[1][q])
                    rows[q]['tool_s0_minus_s1'].append(m0 - m1)
        summ = {}
        for q, r in rows.items():
            d, own, tool_own = (np.asarray(r[k]) for k in ('tool_minus_r6', 'r6_s0_minus_s1', 'tool_s0_minus_s1'))
            n = len(d)
            summ[q] = dict(
                n_cell_groups=n, tool_minus_r6_mean_mm=round(float(d.mean()), 3),
                tool_minus_r6_sem_mm=round(float(d.std(ddof=1) / np.sqrt(n)), 3),
                tool_minus_r6_rms_mm=round(float(np.sqrt(np.mean(d ** 2))), 3),
                tool_minus_r6_positive_share=round(float(np.mean(d > 0)), 3),
                r6_own_seed_difference_rms_mm=round(float(np.sqrt(np.mean(own ** 2))), 3),
                tool_own_seed_difference_rms_mm=round(float(np.sqrt(np.mean(tool_own ** 2))), 3),
                # two independent seeds differ by sqrt(2) x one seed's noise; tool vs r6 (one seed each) likewise
                rms_ratio_tool_vs_r6_to_r6_vs_r6=round(float(np.sqrt(np.mean(d ** 2)) / np.sqrt(np.mean(own ** 2))),
                                                      3))
        b[kind] = summ
    out['B_quantiles_seeds_0_1'] = b

    verdict = {}
    for kind in ('v1', 'omx'):
        ok_a = all(all(v for v in a[kind][w]['mine_inside_r6_own_range'].values()) for w in ('cal', 'uncal'))
        ok_b = all(abs(b[kind][q]['tool_minus_r6_mean_mm']) <= 2.0 * b[kind][q]['tool_minus_r6_sem_mm'] + 0.1
                   and b[kind][q]['rms_ratio_tool_vs_r6_to_r6_vs_r6'] <= 1.5 for q in ('p50', 'p95'))
        verdict[kind] = dict(maxima_inside_r6_own_replicate_range=ok_a, quantiles_unbiased_within_r6_noise=ok_b)
    out['verdict'] = verdict
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(dict(A=a, B=b, verdict=verdict), indent=1))
    print('written', path)


if __name__ == '__main__':
    main()
