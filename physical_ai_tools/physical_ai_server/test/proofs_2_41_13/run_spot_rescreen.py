#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-8 of BUILD-SPEC-2.41.13 (WP-P): the Kamera-Tafel's spots re-screened on the K1 lens.

Opt-in evidence, never collected by CI. Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_spot_rescreen.py --tag p8_spots

The screening rules of the table plan (``docs/plans/2026-12-06-kamera-tafel-tisch/probes/screen.py``), each through the
product's own functions (``handheld.spot_pose``, ``spot_seen_tags`` with its lens set per case, ``spot_arm_clearance_m``,
``spot_footprint_f``):

* ``home24`` — all 24 tags with 30 px to spare and none hidden by the arm at HOME, both arms, for the contract's nominal
  lens and the rig's one camera in its three calibrations R1, R4, R5;
* ``obs20`` — at least ``SPOT_MIN_TAGS`` (20) at the observation pose for the same lenses;
* ``band`` (reported, never a rule) — the fewest tags at HOME and at the observation pose over the 64 corners of
  ``LENS_BAND``: under the owner's band (P1) no plan meets 20 there (P2 14, P3 19 at their unchanged places), so a move
  may only never make it worse than the spot's own place;
* ``clear`` — the sheet 2 cm from every tower box, out of the base (r < 0.10 m below 0.12 m), and the arm at least
  ``SPOT_ARM_CLEAR_M`` away at HOME and at the observation pose (the product's own rule);
* ``robust`` — of ``--placements`` placements off by N(0, 3 cm) in x and y and N(0, 8°) in turn and lean, at least 95 %
  keep ≥ 20 tags on both arms (nominal lens, the arm at HOME);
* ``footprint`` — every sheet corner inside D6's x −0.30 … 0.50, |y| ≤ 0.50;
* ``label`` — a turned spot keeps the sign of f.x − d.x its German label is made from (``test_the_labels_say_what…``).

Every spot of the plan and the reserves is judged; a spot that fails is searched for the SMALLEST move (same kind, turn
and lean; 1 cm grid within ±6 cm) that passes every rule, keeps its label and does not lower its band minimum, and
whose robustness, measured again over ``--confirm`` (4000) placements, keeps a Wilson 95 % lower bound of at least
0.95 (at 400 placements a share of 0.95 is ±2 %, so a move on the threshold could be noise); the
independent gate's candidates (P4 → (0.10, −0.29), R1 → (0.06, −0.20), R3 → (0.05, 0.27)) are judged and reported
too.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_lib as L  # noqa: E402

import numpy as np  # noqa: E402

from physical_ai_server import robot_profiles  # noqa: E402
from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.autocal import chain, handheld as HH  # noqa: E402

KINDS = ('v1', 'omx')
RIG = {'R1': (1231.5472, 0.9929, 1002.9425, 538.4771, -0.1293, -0.0063),
       'R4': (1267.2093, 0.9895, 1001.5356, 539.9119, -0.1468, 0.0001),
       'R5': (1270.530387, 0.9922005814903693, 1006.2357346519419, 539.6470890256925, -0.1405944191363209,
              -0.0030176035149509215)}
NOMINAL = tuple(float(sf.LENS_NOMINAL[k]) for k in ('f_px', 'aspect', 'cx', 'cy', 'k1', 'k2'))
_BAND_KEYS = ('f_px', 'aspect', 'cx_px', 'cy_px', 'k1', 'k2')
BAND_CORNERS = [tuple(sf.LENS_BAND[k][b] for k, b in zip(_BAND_KEYS, bits))
                for bits in itertools.product((0, 1), repeat=6)]
CANDIDATES = {'P4': (0.10, -0.29), 'R1': (0.06, -0.20), 'R3': (0.05, 0.27)}
HOME = {'v1': robot_profiles.resolve('v1_studio').home_joints_rad,
        'omx': robot_profiles.resolve('omx_full').home_joints_rad}
OBS = {k: sf.ARMS[k]['observe_joints_rad'] for k in KINDS}


def seen(spot, kind, lens, joints, margin=30.0):
    old = HH._LENS0
    HH._LENS0 = tuple(lens)
    try:
        return HH.spot_seen_tags(spot, kind, joints, margin_px=margin)
    finally:
        HH._LENS0 = old


def _sheet_samples_f(spot):
    R, c = HH.spot_pose(spot, 0.0)
    hx, hy = HH.SHEET_HALF_M
    return np.array([c + R[:, 0] * a + R[:, 1] * b for a in np.linspace(-hx, hx, 7) for b in np.linspace(-hy, hy, 9)])


def clear(spot):
    P = _sheet_samples_f(spot)
    for name, centre, rows, half in sf.TOWER_OBB_F:
        local = (P - np.asarray(centre)) @ np.asarray(rows)
        if np.any(np.all(np.abs(local) <= np.asarray(half) + 0.02, axis=1)):
            return False, f'tower box {name}'
    if np.any((P[:, 2] < 0.12) & (np.hypot(P[:, 0], P[:, 1]) < 0.10)):
        return False, 'base'
    worst = min(HH.spot_arm_clearance_m(spot, k, q) for k in KINDS for q in (HOME[k], OBS[k]))
    return worst >= HH.SPOT_ARM_CLEAR_M, round(worst, 4)


def fx_minus_dx(spot):
    if spot.kind == 'flat' or spot.turn_deg == 0.0:
        return None
    d = np.array([sf.LENS_F[0] - spot.x_m, sf.LENS_F[1] - spot.y_m])
    d /= np.linalg.norm(d)
    return round(math.cos(math.radians(HH.spot_facing_deg(spot))) - d[0], 3)


def robust(spot, n, rng):
    good = 0
    for _ in range(n):
        dx, dy = rng.normal(0.0, 0.03, 2)
        if spot.kind == 'flat':
            p = spot._replace(x_m=spot.x_m + dx, y_m=spot.y_m + dy)
        else:
            dt, dl = rng.normal(0.0, 8.0, 2)
            p = spot._replace(x_m=spot.x_m + dx, y_m=spot.y_m + dy, turn_deg=spot.turn_deg + dt,
                              lean_deg=min(89.0, spot.lean_deg + dl))
        if min(seen(p, k, NOMINAL, HOME[k]) for k in KINDS) >= HH.SPOT_MIN_TAGS:
            good += 1
    return good / n


def judge(spot, placements, seed):
    lenses = dict(RIG, nominal=NOMINAL)
    home = {f'{k}_{n}': seen(spot, k, lens, HOME[k]) for k in KINDS for n, lens in lenses.items()}
    obs = {f'{k}_{n}': seen(spot, k, lens, OBS[k]) for k in KINDS for n, lens in lenses.items()}
    band = min(seen(spot, k, lens, q) for k in KINDS for lens in BAND_CORNERS for q in (HOME[k], OBS[k]))
    ok_clear, clear_detail = clear(spot)
    fp = HH.spot_footprint_f(spot)
    footprint = bool(fp[:, 0].min() >= -0.30 and fp[:, 0].max() <= 0.50 and np.abs(fp[:, 1]).max() <= 0.50)
    rob = robust(spot, placements, np.random.default_rng(seed))
    rules = dict(home24=min(home.values()) == 24, obs20=min(obs.values()) >= HH.SPOT_MIN_TAGS,
                 clear=ok_clear, robust=rob >= 0.95, footprint=footprint)
    return dict(spot=list(spot), passes=all(rules.values()), rules=rules, home_min=min(home.values()),
                obs_min=min(obs.values()), home=home, obs=obs, band_min=band, clear=clear_detail, robust=rob,
                fx_minus_dx=fx_minus_dx(spot), footprint_x=[round(float(fp[:, 0].min()), 3), round(float(fp[:, 0].max()), 3)],
                footprint_abs_y=round(float(np.abs(fp[:, 1]).max()), 3),
                arm_clearance_m={f'{k}_{n}': round(HH.spot_arm_clearance_m(spot, k, q), 4) for k in KINDS
                                 for n, q in (('home', HOME[k]), ('obs', OBS[k]))})


def _wilson_lower(p, n, z=1.959964):
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def search(spot, placements, seed, band_floor, confirm):
    """The smallest move (1 cm grid within ±6 cm, same kind, turn and lean) that passes every rule, keeps the label's
    sign and keeps the band minimum at least ``band_floor`` (the spot's own)."""
    sign = None if fx_minus_dx(spot) is None else fx_minus_dx(spot) > 0
    tried = []
    if spot.name in CANDIDATES:
        x, y = CANDIDATES[spot.name]
        tried.append((math.hypot(x - spot.x_m, y - spot.y_m), round(x, 3), round(y, 3)))
    for dx, dy in itertools.product(np.arange(-0.06, 0.0601, 0.01), repeat=2):
        tried.append((math.hypot(dx, dy), round(spot.x_m + dx, 3), round(spot.y_m + dy, 3)))
    tried.sort(key=lambda t: (round(t[0], 6), t[1], t[2]))
    candidate = None
    if spot.name in CANDIDATES:
        x, y = CANDIDATES[spot.name]
        candidate = judge(spot._replace(x_m=x, y_m=y), placements, seed)
    for d, x, y in tried:
        s2 = spot._replace(x_m=x, y_m=y)
        if sign is not None and (fx_minus_dx(s2) > 0) != sign:
            continue
        j = judge(s2, placements, seed)
        if j['passes'] and j['band_min'] >= band_floor:
            big = robust(s2, confirm, np.random.default_rng(seed + 1000))
            j['robust_confirm'] = dict(placements=confirm, share=big, wilson_lower=round(_wilson_lower(big, confirm), 4))
            if j['robust_confirm']['wilson_lower'] >= 0.95:
                return dict(move_cm=round(d * 100, 2), judged=j, candidate=candidate)
    return dict(move_cm=None, judged=None, candidate=candidate)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--placements', type=int, default=400)
    ap.add_argument('--seed', type=int, default=3)
    ap.add_argument('--confirm', type=int, default=4000)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--only', nargs='*')
    args = ap.parse_args(argv)
    started = L.header()
    t0 = time.time()
    spots = [s for s in HH.SPOTS + HH.RESERVE_SPOTS if not args.only or s.name in args.only]
    judged = {s.name: judge(s, args.placements, args.seed) for s in spots}
    moves = {name: search(HH.SPOTS_BY_NAME[name], args.placements, args.seed, j['band_min'], args.confirm)
             for name, j in judged.items() if not j['passes']}
    out = dict(started)
    out.update(tool='run_spot_rescreen.py', contract_hash=sf.contract_hash(), lens_nominal=NOMINAL,
               placements=args.placements, confirm=args.confirm, seed=args.seed, seconds=round(time.time() - t0, 1),
               judged=judged, moves=moves)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    for name, j in judged.items():
        print(name, 'PASS' if j['passes'] else 'FAIL', {k: v for k, v in j['rules'].items() if not v},
              'home', j['home_min'], 'obs', j['obs_min'], 'band', j['band_min'], 'robust', j['robust'],
              'clear', j['clear'])
    for name, m in moves.items():
        jj = m['judged']
        print('move', name, m['move_cm'], 'cm ->', None if jj is None else jj['spot'][2:4],
              None if jj is None else (jj['home_min'], jj['obs_min'], jj['band_min'], jj['robust'],
                                       jj['robust_confirm'], jj['clear']),
              '| candidate', None if m['candidate'] is None else (m['candidate']['passes'],
                                                                  {k: v for k, v in m['candidate']['rules'].items()
                                                                   if not v}))
    print('written', path)


if __name__ == '__main__':
    main()
