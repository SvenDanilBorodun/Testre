#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-6 of BUILD-SPEC-2.41.13 (WP-P): the tower-pose fit with D2's tag baseline (46.3 mm, was 74.3 mm), and R33.

Opt-in evidence, never collected by CI. Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_tower_fit_proofs.py --tag p6_tower_fit

Everything through the product's own functions, on the old contract (``proof_lib.contract('r6')``) and this tree's:

1. R33, geometry alone: one label's black square 3 mm off its pocket centre — at right angles to the line between
   the tags (the direction the fit cannot see), along it, diagonally — through ``scene_fixture.tower_pose_fit``: the
   fit RMS (refused above ``TOWER_FIT_MAX_M``), the yaw, and how far the placed boxes' centres move
   (``tower_obbs_w``); and the largest right-angle offset the gate cannot see (``TOWER_FIT_MAX_M`` over the RMS per
   mm) with the column's move at it.
2. Noise: the 8 corners' pixels (the contract camera, the nominal lens) with detector noise σ of 0.1 / 0.2 / 0.3 px
   (the mat check's median of 5 looks: 0.15 / √5 ≈ 0.07 px), back-projected onto the fixture plane
   (``mat_check.backproject_to_z``) and fitted: the yaw's σ, the lens the pose carries (``scene_fixture.lens_w``) and
   the top parts' centres (block, head, lens, bridge).
3. The pockets (each tag σ 0.07 mm, clipped 0.2) and the print shop's label registration (σ 0.3 mm, clipped 1.0,
   P-2): the yaw and the placed boxes' worst moves over 20 000 draws.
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

from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.autocal import chain, mat_check  # noqa: E402

BOXES = ('column', 'block', 'head', 'lens', 'socket', 'bridge')
TOP = ('block', 'head', 'lens', 'bridge')


def _measured(shifts):
    """The 8 fixture corners (W, ax 0) with each tag's corners moved by ``shifts[tid]`` (m)."""
    out = []
    for tid in (480, 481):
        cx, cy = sf.FIXTURE_TAGS_F[tid]
        dx, dy = shifts.get(tid, (0.0, 0.0))
        out += sf.tag_corners_xy(cx + dx, cy + dy, sf.FIXTURE_TAG_SIZE_M)
    return out


def _moves(pose):
    nominal = {n: np.asarray(c[:2]) for n, c, _r, _h in sf.tower_obbs_w(0.0, None)}
    placed = {n: np.asarray(c[:2]) for n, c, _r, _h in sf.tower_obbs_w(0.0, pose)}
    return {n: float(np.linalg.norm(placed[n] - nominal[n])) * 1000 for n in BOXES}


def r33():
    a, b = np.asarray(sf.FIXTURE_TAGS_F[480]), np.asarray(sf.FIXTURE_TAGS_F[481])
    u = (b - a) / np.linalg.norm(b - a)
    dirs = {'right_angles': np.array([-u[1], u[0]]), 'along': u, 'diagonal': (u + np.array([-u[1], u[0]])) / math.sqrt(2)}
    rows = []
    for name, d in dirs.items():
        for tid in (480, 481):
            for s in (3.0, -3.0):
                psi, tx, ty, rms = sf.tower_pose_fit(_measured({tid: tuple(d * s / 1000)}), 0.0)
                rows.append(dict(direction=name, tag=tid, mm=s, rms_mm=round(rms * 1000, 4),
                                 refused=bool(rms > sf.TOWER_FIT_MAX_M), yaw_deg=round(math.degrees(psi), 4),
                                 moves_mm={k: round(v, 3) for k, v in _moves((psi, tx, ty)).items()}))
    perp = [r for r in rows if r['direction'] == 'right_angles']
    rms_per_mm = perp[0]['rms_mm'] / 3.0
    unseen_mm = sf.TOWER_FIT_MAX_M * 1000 / rms_per_mm
    worst_at_unseen = 0.0
    for tid in (480, 481):
        psi, tx, ty, _ = sf.tower_pose_fit(_measured({tid: tuple(dirs['right_angles'] * unseen_mm / 1000)}), 0.0)
        worst_at_unseen = max(worst_at_unseen, max(_moves((psi, tx, ty))[k] for k in ('column', 'block', 'socket')))
    return dict(baseline_mm=round(float(np.linalg.norm(b - a)) * 1000, 2), rows=rows,
                largest_unseen_right_angle_offset_mm=round(unseen_mm, 3),
                column_block_socket_move_at_it_mm=round(worst_at_unseen, 3),
                worst_right_angle_3mm_move_mm=round(max(max(r['moves_mm'][k] for k in ('column', 'block', 'socket'))
                                                        for r in perp), 3))


def noise(rng, n=4000):
    R0, t0 = mat_check.contract_camera(0.0)
    nom = sf.LENS_NOMINAL
    kb = (nom['f_px'], nom['aspect'], nom['cx'], nom['cy'], nom['k1'], nom['k2'])
    F = np.array([(x, y, sf.FIXTURE_TAG_Z_M) for x, y in _measured({})])
    uv = mat_check.project(F, R0, t0, kb)
    lens0 = np.asarray(sf.lens_w(0.0, None)[:2])
    top0 = {n: np.asarray(c[:2]) for n, c, _r, _h in sf.tower_obbs_w(0.0, None) if n in TOP}
    out = {}
    for spx in (0.07, 0.1, 0.2, 0.3):
        yaws, lens, tops = [], [], []
        for _ in range(n):
            W = mat_check.backproject_to_z(uv + rng.normal(0, spx, uv.shape), R0, t0, kb, sf.FIXTURE_TAG_Z_M)
            psi, tx, ty, _ = sf.tower_pose_fit(W[:, :2], 0.0)
            yaws.append(psi)
            lens.append(np.linalg.norm(np.asarray(sf.lens_w(0.0, (psi, tx, ty))[:2]) - lens0))
            placed = {n_: np.asarray(c[:2]) for n_, c, _r, _h in sf.tower_obbs_w(0.0, (psi, tx, ty)) if n_ in TOP}
            tops.append(max(np.linalg.norm(placed[k] - top0[k]) for k in TOP))
        out[f'{spx}px'] = dict(yaw_sd_mdeg=round(math.degrees(float(np.std(yaws))) * 1000, 2),
                               carried_lens_rms_mm=round(float(np.sqrt(np.mean(np.square(lens)))) * 1000, 4),
                               carried_lens_max_mm=round(float(np.max(lens)) * 1000, 4),
                               top_parts_max_mm=round(float(np.max(tops)) * 1000, 4))
    return out


def tolerances(rng, n=20000):
    out = {}
    for name, sig, clip in (('pockets', 0.00007, 0.0002), ('labels', 0.0003, 0.0010)):
        yaws, worst = [], {k: 0.0 for k in BOXES}
        for _ in range(n):
            d = np.clip(rng.normal(0, sig, (2, 2)), -clip, clip)
            psi, tx, ty, _ = sf.tower_pose_fit(_measured({480: tuple(d[0]), 481: tuple(d[1])}), 0.0)
            yaws.append(psi)
            for k, v in _moves((psi, tx, ty)).items():
                worst[k] = max(worst[k], v)
        out[name] = dict(yaw_sd_mdeg=round(math.degrees(float(np.std(yaws))) * 1000, 2),
                         yaw_worst_mdeg=round(math.degrees(float(np.max(np.abs(yaws)))) * 1000, 2),
                         worst_box_move_mm={k: round(v, 3) for k, v in worst.items()})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    started = L.header()
    t0 = time.time()
    result = {}
    for label, mode in (('before_704f7fa3', 'r6'), ('after', 'repo')):
        with L.contract(mode) as h:
            rng = np.random.default_rng(2026)
            result[label] = dict(contract_hash=h, tags=dict(sf.FIXTURE_TAGS_F), r33=r33(), noise=noise(rng),
                                 tolerances=tolerances(rng))
    b, a = result['before_704f7fa3'], result['after']
    result['ratios_after_over_before'] = {
        f'yaw_sd_{k}': round(a['noise'][k]['yaw_sd_mdeg'] / b['noise'][k]['yaw_sd_mdeg'], 3) for k in a['noise']}
    out = dict(started)
    out.update(tool='run_tower_fit_proofs.py', seconds=round(time.time() - t0, 1), result=result)
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1, default=str) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'before_704f7fa3' or True}, indent=1, default=str)[:6000])
    print('written', path)


if __name__ == '__main__':
    main()
