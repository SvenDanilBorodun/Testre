#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm check's ``lens`` refusals of genuine in-band cameras, on two lens populations (verify report 2.41.14, M3 / m5).

Opt-in evidence, never collected by CI. Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_lens_refusals.py --kits 1100 --seed 101 --tag m5_lens_refusals

Per kit, ``autocal_sim``'s default ``Options()`` (skew 0.4°, INL 0.2°, the H3 camera spread) and the product's own arm
check (``arm_check.run``) on the kit's first look sequence. The SAME kits (stream ``[seed, trial]``: mount, mat,
tilts, tower, camera pose) are judged with the lens drawn from each population, so the rates are paired:

- ``production``: the simulator's box-centred population (``autocal_sim.PRODUCTION_SIGMA`` about ``LENS_NOMINAL``:
  f 1251 σ 1.5 %, cx 979.5 σ 20 px, cy 539.5 σ 15 px, aspect σ 0.002, k1 −0.135 σ 0.012, k2 −0.005 σ 0.006);
- ``rig_centred``: the build spec's evidence population (b1) (``spec_2_41_13/INDEPENDENT-GATE-AND-RESEARCH.md``):
  centred on the mean of the rig camera's three calibrations R1/R4/R5 (f 1256.4, cx 1003.6, cy 539.3, k1 −0.139, k2 −0.003, aspect 1), σ f 2 %,
  aspect 0.005, cx and cy 20 px, k1 0.012, k2 0.006.

Both are redrawn until the lens lies in ``LENS_BAND`` with a valid field to the image corner (``in_lens_band``, the
simulator's own population rule): the per-camera production check (P6) keeps every out-of-band camera out of a kit, so
the arm check only ever meets in-band lenses. ``--populations`` adds ``rig_centred_p6``: the rig-centred draws the
production check ITSELF passes (the six ``LENS_BAND`` gates and the valid field ``LENS_FIELD_MIN_RAD``), which keeps
the lenses whose image corner lies beyond the model's valid field (the simulator's rule drops them; no product gate
does). ``rejection_split`` (``--split-draws`` raw rig-centred draws) reports apart what the band's six gates reject per
key, what the production valid field rejects, and what only the simulator's corner rule drops. For each population:
the first failures, the lens refusals and, per refused kit, the ``LENS_BAND`` gates its SOLVED lens failed; per lens
key the arm check's estimation error.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time

for _v in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ.setdefault(_v, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import proof_lib as L  # noqa: E402

import numpy as np  # noqa: E402

from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.autocal import arm_check  # noqa: E402
from physical_ai_server.workflow.autocal.camera_model import LENS_FIELD_MIN_RAD, valid_theta  # noqa: E402

S = L.S
POPULATIONS = ('production', 'rig_centred')
ALL_POPULATIONS = POPULATIONS + ('rig_centred_p6',)
RIG_CENTRE = {'f_px': 1256.4, 'aspect': 1.0, 'cx': 1003.6, 'cy': 539.3, 'k1': -0.139, 'k2': -0.003}
RIG_SIGMA = {'f': 0.02, 'aspect': 0.005, 'cx': 20.0, 'cy': 20.0, 'k1': 0.012, 'k2': 0.006}
_DRAWS = collections.Counter()
_box_centred_draw = S.draw_lens


def _rig_lens(rl):
    c, sg = RIG_CENTRE, RIG_SIGMA
    return (c['f_px'] * (1 + rl.normal(0, sg['f'])), c['aspect'] + rl.normal(0, sg['aspect']),
            c['cx'] + rl.normal(0, sg['cx']), c['cy'] + rl.normal(0, sg['cy']),
            c['k1'] + rl.normal(0, sg['k1']), c['k2'] + rl.normal(0, sg['k2']))


def production_check_passes(f, a, cx, cy, k1, k2) -> bool:
    """What the per-camera production check (P6) accepts of a lens: the six strict ``LENS_BAND`` gates and the valid
    field (``LENS_FIELD_MIN_RAD``) — no rule about the image corner."""
    return (all(arm_check.lens_band_gates(f, a, cx, cy, k1, k2).values())
            and valid_theta(round(float(k1), 9), round(float(k2), 9)) >= LENS_FIELD_MIN_RAD)


def _draw(population, rl):
    """``autocal_sim.draw_lens`` plus the rig-centred populations: ``rig_centred`` redrawn until ``in_lens_band`` (the
    simulator's own rule), ``rig_centred_p6`` until the production check passes."""
    if population not in ('rig_centred', 'rig_centred_p6'):
        return _box_centred_draw(population, rl)
    keep = S.in_lens_band if population == 'rig_centred' else production_check_passes
    for _ in range(100000):
        lens = _rig_lens(rl)
        _DRAWS['drawn'] += 1
        if keep(*lens):
            _DRAWS['kept'] += 1
            return lens
    raise RuntimeError('no lens of the band found')


def rejection_split(n, seed):
    """Of ``n`` raw rig-centred draws: the share outside each ``LENS_BAND`` key, outside any, failing the production
    valid field among the band-passing, and dropped ONLY by the simulator's corner rule (``in_lens_band`` false while
    the production check passes) — the production check rejects the first two, the simulator alone the third."""
    rl = np.random.default_rng([seed, 31])
    keys = ('f_px', 'aspect', 'cx_px', 'cy_px', 'k1', 'k2')
    per = collections.Counter()
    band_out = field_out = corner_only = 0
    for _ in range(n):
        lens = _rig_lens(rl)
        value = dict(zip(keys, lens))
        bad = [k for k in keys if not (sf.LENS_BAND[k][0] <= value[k] <= sf.LENS_BAND[k][1])]
        per.update(bad)
        if bad:
            band_out += 1
        elif valid_theta(round(float(lens[4]), 9), round(float(lens[5]), 9)) < LENS_FIELD_MIN_RAD:
            field_out += 1
        elif not S.in_lens_band(*lens):
            corner_only += 1
    pct = lambda k: round(100.0 * k / n, 2)  # noqa: E731
    return dict(draws=n, band_key_out_pct={k: pct(per[k]) for k in keys}, band_any_out_pct=pct(band_out),
                production_valid_field_out_pct=pct(field_out), production_check_rejects_pct=pct(band_out + field_out),
                simulator_corner_rule_only_pct=pct(corner_only),
                simulator_rejects_pct=pct(band_out + field_out + corner_only))



S.draw_lens = _draw


def one_kit(kind, seed, trial, population):
    opt = S.Options(lens_population=population)
    rng = np.random.default_rng([seed, trial])
    kit = S.sample_kit(kind, rng, opt)
    inp = S.arm_check_inputs(kit, rng, opt)
    r = arm_check.run(inp.records, inp.looks, profile_id=S.PROFILE[kind])
    out = dict(trial=trial, code=r.code,
               true_lens=[round(float(v), 6) for v in (kit.cam.f, kit.cam.a, kit.cam.cx, kit.cam.cy,
                                                       kit.cam.k1, kit.cam.k2)])
    if 'p' in r.details:                         # every solved kit (the pre-solve refusals carry no solve)
        p = r.details['p']
        solved = tuple(float(v) for v in p[:6])
        out['solved_lens'] = [round(v, 6) for v in solved]
        out['rms_ok'] = bool(r.details['gates'].get('rms'))
        out['failed_band_gates'] = sorted(k for k, ok in arm_check.lens_band_gates(*solved).items() if not ok)
        out['failed_gates'] = sorted(k for k in arm_check.LENS_GATE_KEYS if not r.details['gates'].get(k, True))
    return out


LENS_KEYS = ('f_px', 'aspect', 'cx_px', 'cy_px', 'k1', 'k2')


def estimation_errors(recs):
    """Per lens key the arm check's |solved − true| over the kits whose solve passed its RMS gates (a sound solve;
    a kit refused there is refused whatever its lens): n, sd, p99, max — what sizes the arm check's guard band."""
    rows = [r for r in recs if r.get('rms_ok')]
    out = dict(kits=len(rows))
    for i, key in enumerate(LENS_KEYS):
        e = np.array([r['solved_lens'][i] - r['true_lens'][i] for r in rows])
        a = np.abs(e)
        out[key] = dict(mean=round(float(e.mean()), 6), sd=round(float(e.std(ddof=1)), 6),
                        p99=round(float(np.percentile(a, 99)), 6), max=round(float(a.max()), 6))
    return out


def _work(job):
    kind, seed, trials, population = job
    _DRAWS.clear()
    recs = [one_kit(kind, seed, t, population) for t in trials]
    return job, recs, dict(_DRAWS)


def _wilson_pct(k, n, z=1.959964):
    """The Wilson score interval of ``k`` in ``n``, in percent."""
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(100 * max(0.0, c - h), 2), round(100 * min(1.0, c + h), 2)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--kits', type=int, default=1100)
    ap.add_argument('--seed', type=int, default=101)
    ap.add_argument('--jobs', type=int, default=5)
    ap.add_argument('--chunk', type=int, default=25)
    ap.add_argument('--populations', default=','.join(POPULATIONS))
    ap.add_argument('--split-draws', type=int, default=200000)
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    pops = tuple(p for p in args.populations.split(',') if p)
    assert set(pops) <= set(ALL_POPULATIONS), pops
    started = L.header()
    t0 = time.time()
    jobs = [(kind, args.seed, list(range(i, min(i + args.chunk, args.kits))), pop)
            for kind in ('v1', 'omx') for pop in pops for i in range(0, args.kits, args.chunk)]
    from concurrent.futures import ProcessPoolExecutor
    acc, draws = {}, {}
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        for (kind, _seed, _trials, pop), recs, d in ex.map(_work, jobs, chunksize=1):
            acc.setdefault((kind, pop), []).extend(recs)
            for k, v in d.items():
                draws.setdefault((kind, pop), collections.Counter())[k] += v
    summary = {}
    for (kind, pop), recs in sorted(acc.items()):
        recs.sort(key=lambda r: r['trial'])
        codes = collections.Counter(r['code'] for r in recs)
        lens = [r for r in recs if r['code'] == 'lens']
        by_gate = collections.Counter(g for r in lens for g in r.get('failed_band_gates', []))
        first_gate = collections.Counter((r.get('failed_band_gates') or ['valid_field_or_along'])[0] for r in lens)
        n = len(recs)
        row = dict(kits=n, first_failures=dict(sorted(codes.items())),
                   lens_refused=len(lens), lens_refused_pct=round(100.0 * len(lens) / n, 2),
                   lens_refused_wilson95_pct=_wilson_pct(len(lens), n),
                   failed_band_gates=dict(sorted(by_gate.items())),
                   first_failed_band_gate=dict(sorted(first_gate.items())))
        row['estimation_error'] = estimation_errors(recs)
        d = draws.get((kind, pop))
        if d and d.get('drawn'):
            # the share of raw draws this population's own rule removed (rig_centred: the band AND the simulator's
            # corner rule; rig_centred_p6: the production check alone) - apart in rejection_split
            row['redrawn_pct'] = round(100.0 * (1 - d['kept'] / d['drawn']), 2)
        summary[f'{kind}_{pop}'] = row
        acc[(kind, pop)] = recs
    paired = {}
    for kind in ('v1', 'omx'):
        if (kind, 'production') not in acc or (kind, 'rig_centred') not in acc:
            continue
        a = {r['trial']: r['code'] == 'lens' for r in acc[(kind, 'production')]}
        b = {r['trial']: r['code'] == 'lens' for r in acc[(kind, 'rig_centred')]}
        both = [t for t in a if t in b]
        paired[kind] = dict(kits=len(both), lens_in_both=sum(a[t] and b[t] for t in both),
                            only_box_centred=sum(a[t] and not b[t] for t in both),
                            only_rig_centred=sum(b[t] and not a[t] for t in both))
    out = dict(started, tool='run_lens_refusals.py', seed=args.seed, kits_per_arm_and_population=args.kits,
               options='autocal_sim.Options() defaults', rig_centre=RIG_CENTRE, rig_sigma=RIG_SIGMA,
               box_sigma=S.PRODUCTION_SIGMA, seconds=round(time.time() - t0, 1), summary=summary, paired=paired,
               rejection_split=rejection_split(args.split_draws, args.seed),
               kits={f'{k}_{p}': v for (k, p), v in sorted(acc.items())})
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(dict(summary=summary, paired=paired), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
