#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""K2 / P3 of BUILD-SPEC-2.41.13: what the tower guard passes and refuses on the guard_margin gate's own legs, on
release 2.41.12's contract and on this tree's (the repository port of ``spec_2_41_13/probes/
p_p3_box_growth_rerun.py``).

Opt-in evidence, never collected by CI. Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_guard_margins.py --tag k2_guard_margins

Through the real guard (``fixture_guard.make_guard``, ``test_fixture_guard.py``'s harness: the nominal frames, the
design envelope), both arms, calibrated (a tower pose of 0) and uncalibrated: the smallest margin of HOME ↔ OBS over
every claw state, of the pinned arm-check route with the claw closed, and how many of the 78 hovers (claw open and
holding) are refused via HOME and directly from OBS.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_lib as L  # noqa: E402

import numpy as np  # noqa: E402

import test_fixture_guard as H  # noqa: E402
from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402


def _route(arm):
    poses = [np.array(p, float) for p in H.SPEC[arm]['arm_check_poses_rad']]
    pts = [H.HOME[arm]] + poses + [H.HOME[arm]]
    return list(zip(pts[:-1], pts[1:]))


def measure(contract_hash):
    F = H.fg()
    out = {}
    for arm in ('v1', 'omx'):
        for cal in (True, False):
            check = {'tower_pose': (0.0, 0.0, 0.0), 'droop_envelope_rad': H.DESIGN_ENV[arm]} if cal else None
            g = F.make_guard(H.PROFILE[arm], H.nominal_frames(arm), base_axis_x=H.BASE_X[arm], arm_check=check,
                             contract_hash=contract_hash)
            ho = min(g.smallest_margin(H.HOME[arm], H.OBS[arm], s, s).margin_m for s in H.GR[arm].values())
            rt = H.smallest_over(g, arm, _route(arm), H.GR[arm]['closed'])
            grid = H._hover_grid(arm, 0.0)
            ref_home = ref_obs = 0
            for s in ('open', 'holding'):
                ref_home += int(np.sum(H.leg_minima(g, arm, [(H.HOME[arm], q) for _k, q in grid], H.GR[arm][s]) < 0))
                ref_obs += int(np.sum(H.leg_minima(g, arm, [(H.OBS[arm], q) for _k, q in grid], H.GR[arm][s]) < 0))
            out[f'{arm}_{"cal" if cal else "uncal"}'] = dict(
                home_obs_mm=round(H.mm(ho), 2), route_mm=round(H.mm(rt), 2), hovers_refused_via_home=ref_home,
                hovers_refused_direct_from_obs=ref_obs)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    started = L.header()
    result = {}
    for label, mode in (('before_704f7fa3', 'r6'), ('this_tree', 'repo')):
        with L.contract(mode, open_lens_band=False) as h:
            result[label] = dict(contract_hash=h, residual_server_m=dict(sf.TOWER_RESIDUAL_SERVER_M),
                                 residual_uncalibrated_m=dict(sf.TOWER_RESIDUAL_UNCALIBRATED_M),
                                 kappa=dict(sf.TOWER_DROOP_KAPPA), lean_m=sf.TOWER_LEAN_AT_LENS_M,
                                 margins=measure(h))
    out = dict(started)
    out.update(tool='run_guard_margins.py', result=result)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    for label, r in result.items():
        for k, v in r['margins'].items():
            print(f'{label:16s} {k:10s} {v}')
    print('written', path)


if __name__ == '__main__':
    main()
