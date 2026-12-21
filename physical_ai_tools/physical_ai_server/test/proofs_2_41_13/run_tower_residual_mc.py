#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""P-1 / P-2 / P-3 of BUILD-SPEC-2.41.13 (WP-P): the tower guard's residual constants, the droop factor κ and the
lens solve error behind the lean allowance, from ONE reproducible Monte Carlo over the repository's own modules.

Opt-in evidence, never collected by CI (a ``run_*.py`` name). Usage (from ``physical_ai_tools/physical_ai_server``)::

    python test/proofs_2_41_13/run_tower_residual_mc.py --contract r6 --population r6 --tag p1_r6_repro
    python test/proofs_2_41_13/run_tower_residual_mc.py --contract repo --population production \
        --remount --labels --tag p2_k1_production

THE DEFINITION is revision 6's p01 / p04 (``docs/plans/2026-11-16-scene-camera-tower-autocal/scratch/r6/probes/
p01_residual.py`` and ``p04_uncalibrated.py``, local and gitignored), restated over the product:

* a kit is ``autocal_sim.sample_kit`` (revision 6's ``mc8v`` truth model, ported) in one of revision 6's twelve
  cells (:data:`proof_lib.CELLS`), with revision 6's lens population (``--population r6``) or 2.41.14's
  (``production`` / ``band_uniform``, ``autocal_sim.Options.lens_population``);
* the arm check is the product's: ``arm_check.prepare`` / ``build_model`` / ``solve`` / ``judge`` on the simulated
  captures (the 20 pinned poses with the 45 g target, the capture rule, every fifth captured pose held out), the
  counts of ``autocal_sim.solve_arm_check``, the gates of ``arm_check.first_failure`` (``--contract r6``: revision
  6's lens gates, :func:`proof_lib.r6_lens_gates`). Only ACCEPTED kits enter a constant;
* the tower's planar pose is the product's fit (``arm_check.tower_pose_from_fixture``: the 8 fixture corners
  back-projected with the solved camera, ``scene_fixture.tower_pose_fit``);
* at every probe pose q (revision 4's p51 poses near the tower, groups upper / column / base, 400 each, with the
  claw closed and open; plus, as a fourth group ``route``, the guard_margin gate's own legs — HOME ↔ OBS, the pinned
  route HOME → AC01 … AC20 → HOME, OBS → every hover of the 78-pose grid — sampled every ``TOWER_COARSE_M``; on the
  route only the (sample, box) pairs whose nominal box comes within ``NEAR_M`` (100 mm) of a tower box at its contract
  place count, :func:`route_near_mask` — the arm's base link always sits that near the pad, so a per-pose filter keeps
  every pose, and a box far from the tower cannot meet it whatever its error), for
  every level-1 guard box (``fixture_guard.arm_boxes``) and every corner:

      residual = | T_true⁻¹(true corner) − T_est⁻¹(model corner) |

  the model corner placed by ``CalibratedIK.guard_frames`` of the solved offsets, tilts and slopes (taken back
  through the solved mat slope into the arm's frame, revision 6's convention ``res_A``), the true corner by the
  kit's true chain (``chain.frames_batch`` with its link-origin errors and axis tilts) at the shaft angles
  ``q + backlash − inl(q) + zero offset`` (droop-free: the droop has its own bound), ``T`` the tower's planar
  placement (true: the kit's own; estimated: the fitted pose). Max over corners, poses, claws, then over the
  accepted kits of every cell and seed;
* uncalibrated (p04): the nominal chain at q (``CalibratedIK`` with nothing calibrated) against the tower at its
  contract place, over revision 6's design cells ``base inl02 skew02 skew04 backlash2x`` (``zero2x`` reported);
* ``--remount`` (P2): after the arm check the true base is shifted uniformly in a 0.313 mm disc and turned uniformly
  ±0.235° about the joint-1 axis (plate 13b + base B's play, cad/CAD-REPORT.md R13b), independent of the arm check;
* ``--labels`` (R33): each fixture label's black square off its pocket centre by N(0, 0.3 mm) per axis clipped at
  1.0 mm (the print shop's registration), on top of the simulator's pocket term.

Also reported per kit: ``res_W`` — the same distance in the guard's OWN frame: the model corner in W
(``guard_frames`` as the guard uses it) taken back by the rigid map the guard applied to the arm-frame tower (fitted
from its placed parts' corners, :func:`guard_tower_map`). Until 2.41.14's fix round 2 the guard left the tower upright
in W while the solved mat slope tilted the arm (res_W > res_A by up to h·|slope|, verify report M2); since D-M2 it
carries the tower by the same R_t, so res_W equals res_A (revision 6 did not measure this term); the droop ratios behind κ (revision 6's
``droop_ratio_to_gravity_abs_bound``: per corner true sag / Σ_j θ_j(κ = 1)·D_j over joints 2–4, θ from the product's
``TowerGuard.droop_angles``, and the product's own per-box form ``max_corner sag / δ_box(κ = 1)``); the lens solve
error across the contract axis in the tower's frame (the 6.6 mm of ``TOWER_LEAN_AT_LENS_M``); the tower-pose fit RMS.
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

from physical_ai_server.workflow import fixture_guard as FG  # noqa: E402
from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.arm_model import CalibratedIK  # noqa: E402
from physical_ai_server.workflow.autocal import arm_check, chain, mat_check  # noqa: E402
from physical_ai_server.workflow.autocal import service as svc  # noqa: E402
from physical_ai_server import robot_profiles  # noqa: E402

S = L.S
PROFILE = {'v1': 'v1_studio', 'omx': 'omx_full'}
CLAWS = {'v1': (0.0, 0.90), 'omx': (-0.5, 0.80)}
NEAR_M = 0.100                     # p51's selection: boxes within 100 mm of the tower
REMOUNT_DISC_M = 0.000313
REMOUNT_YAW_RAD = math.radians(0.235)
LABEL_SIGMA_M, LABEL_CLIP_M = 0.0003, 0.0010


# ── the probe poses ──────────────────────────────────────────────────────────
def route_poses(kind) -> np.ndarray:
    """The guard_margin gate's legs, sampled every TOWER_COARSE_M of box travel (both ends included)."""
    prof = robot_profiles.resolve(PROFILE[kind])
    spec = sf.ARMS[kind]
    home = np.asarray(prof.home_joints_rad, float)
    obs = np.asarray(prof.observe_pose_joints or spec['observe_joints_rad'], float)
    nominal = CalibratedIK(S.solver(kind), fingertip_m=sf.FINGERTIP_BELOW_EE_M[kind],
                           joint1_window_deg=spec['joint1_window_deg'])
    legs = [(home, obs)]
    route = [home] + [np.asarray(p, float) for p in spec['arm_check_poses_rad']] + [home]
    legs += list(zip(route[:-1], route[1:]))
    for q in svc.guard_margin_hovers(nominal, PROFILE[kind]):
        legs.append((obs, np.asarray(q, float)))
    out = [FG.coarse_samples(kind, a, b) for a, b in legs]
    return np.concatenate(out)


_PROBES = {}
ROUTE_COUNTS = {}


ROUTE_MASK = {}


def route_near_mask(kind, Q):
    """``{claw: (N, nb) bool}``: the route's (sample, level-1 box) pairs whose nominal box comes within ``NEAR_M`` of a
    tower box at its contract place (the guard's own separating-axis gap, ``fixture_guard.gap_dir`` without droop: a
    lower bound of the distance, so a pair in doubt counts)."""
    nominal = CalibratedIK(S.solver(kind))
    guard = FG.make_guard(PROFILE[kind], nominal.guard_frames, base_axis_x=chain.BASE_AXIS_X[kind])
    F = nominal.guard_frames(Q)
    out = {}
    for g in CLAWS[kind]:
        boxes = FG.arm_boxes(kind, g, g, level=1)
        ca, ra = FG.world_boxes(F, boxes)                      # (N, nb, 8, 3), (N, nb, 3, 3)
        n, nb = ca.shape[:2]
        ca, ra = ca.reshape(-1, 8, 3), ra.reshape(-1, 3, 3)
        best = np.full(n * nb, np.inf)
        for part in guard.parts:
            cb = np.broadcast_to(part.corners, ca.shape)
            rb = np.broadcast_to(part.axes, ra.shape)
            gap = FG.gap_dir(ca, ra, cb, rb, np.zeros(len(ca)), np.tile([0.0, 0.0, 1.0], (len(ca), 1)))
            best = np.minimum(best, gap)
        out[g] = best.reshape(n, nb) < NEAR_M
    return out


def probes(kind):
    if kind not in _PROBES:
        groups = dict(L.probe_poses()[kind])
        groups['route'] = route_poses(kind)
        ROUTE_MASK[kind] = route_near_mask(kind, groups['route'])
        ROUTE_COUNTS[kind] = {str(g): [int(m.sum()), int(m.size)] for g, m in ROUTE_MASK[kind].items()}
        _PROBES[kind] = groups
    return _PROBES[kind]


def _near_only(kind, grp, g, d):
    """``d`` (N, nb, 8) with the route's far (sample, box) pairs set to 0; every other group unchanged."""
    if grp != 'route':
        return d
    return np.where(ROUTE_MASK[kind][g][:, :, None], d, 0.0)


# ── geometry helpers ─────────────────────────────────────────────────────────
def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]])


def to_tower_frame_est(P, pose):
    """W points (..., 3) into the nominal tower frame of a fitted pose (psi, tx, ty): R(psi)ᵀ (p − t)."""
    psi, tx, ty = pose
    out = np.array(P, float)
    out[..., :2] = (out[..., :2] - (tx, ty)) @ _rz(psi)
    return out


def to_tower_frame_true(P, place):
    """A points into the nominal tower frame of the kit's true placement (c0, tT, psiT): R(psiT)ᵀ(p − c0 − tT) + c0."""
    c0, tT, psiT = place
    out = np.array(P, float)
    out[..., :2] = (out[..., :2] - c0 - tT) @ _rz(psiT) + c0
    return out


def true_frames(kit, Q):
    F = chain.frames_batch(kit.kind, Q, kit.tilts, kit.geometry).copy()
    F[..., 2, 3] += sf.LIFT_M
    return F


def undo_tilt(Pw, slopes, ax):
    """W points back into the arm's frame A' (+ LIFT): P0 + R_tᵀ (p − P0)."""
    Rt = chain.tilt_rotation(*slopes)
    P0 = np.array([ax, 0.0, sf.MAT_THICKNESS_M])
    return (np.asarray(Pw, float) - P0) @ Rt + P0


def guard_tower_map(guard, base_axis_x, pose):
    """``(R, t)``: the rigid map the guard applied to the tower placed in the arm's frame
    (``tower_obbs_w(base_axis_x, pose)``), fitted (Kabsch) from every part's corners — identity for an upright tower,
    the slopes' R_t about P0 for a carried one. Read from ``guard.parts``, so it measures the product's placement."""
    A = np.vstack([FG.Part(n, c, r, h).corners for n, c, r, h in sf.tower_obbs_w(base_axis_x, pose)])
    B = np.vstack([part.corners for part in guard.parts])
    ca, cb = A.mean(0), B.mean(0)
    U, _s, Vt = np.linalg.svd((A - ca).T @ (B - cb))
    D = np.diag([1.0, 1.0, float(np.sign(np.linalg.det(Vt.T @ U.T)))])
    R = Vt.T @ D @ U.T
    return R, cb - R @ ca


def remount(P, kit, seed, trial):
    rr = np.random.default_rng([seed, trial, 29])
    r = REMOUNT_DISC_M * math.sqrt(rr.uniform())
    phi = rr.uniform(0, 2 * math.pi)
    yaw = rr.uniform(-REMOUNT_YAW_RAD, REMOUNT_YAW_RAD)
    piv = np.array([kit.ax, 0.0])
    out = np.array(P, float)
    out[..., :2] = (out[..., :2] - piv) @ _rz(yaw).T + piv + r * np.array([math.cos(phi), math.sin(phi)])
    return out


def kit_for(kind, cell, seed, trial, population, labels):
    skew, inl, flags, camopt, extra = L.CELLS[cell]
    opt = L.options_for(skew, inl, flags, camopt, None if population == 'r6' else population)
    rng = np.random.default_rng([seed, trial])
    kit = S.sample_kit(kind, rng, opt)
    L.apply_truth_flags(kit, flags, seed, trial)
    if population == 'r6':
        L.set_lens(kit, *L.draw_r6_lens(seed, trial))
    if extra.get('camshift'):
        L.camshift(kit, extra['camshift'], seed, trial)
    if labels:
        rl = np.random.default_rng([seed, trial, 23])
        off = np.clip(rl.normal(0, LABEL_SIGMA_M, (2, 2)), -LABEL_CLIP_M, LABEL_CLIP_M)
        kit.fixture_w[:, :2] += np.repeat(off, 4, axis=0)
    return kit, opt, rng, flags


# ── one kit, calibrated ──────────────────────────────────────────────────────
def calibrated_kit(kind, cell, seed, trial, contract_mode, population, do_remount, labels):
    kit, opt, rng, flags = kit_for(kind, cell, seed, trial, population, labels)
    inp = S.arm_check_inputs(kit, rng, opt)
    if 'occl' in flags:
        inp = L.occlude(kit, inp, seed, trial)
    if 'p14' in flags:
        inp = L.only_poses(inp, L.P14_POSES)
    prep = arm_check.prepare(kind, inp.records, inp.looks)
    acc, model, sol, j, first = L.solve_and_judge(kind, prep, contract_mode)
    rec = dict(trial=trial, accepted=acc, first=first, captured=len(prep.captured))
    if sol is None or j is None or j['tower_pose'] is None or not np.all(np.isfinite(j['tower_pose'][:3])):
        return rec
    p = sol.p
    offsets = [0.0, float(p[13]), float(p[14]), float(p[15]), 0.0]
    tilts = [float(p[17]), 0.0, float(p[19]), float(p[20]), float(p[21]), float(p[22])]
    slopes = (float(p[arm_check.I_TA]), float(p[arm_check.I_TB]))
    pose = tuple(float(v) for v in j['tower_pose'][:3])
    cik = CalibratedIK(S.solver(kind), offsets=offsets, axis_tilts=tilts, slopes=slopes)
    env = arm_check.droop_envelope(prep.records)
    guard = FG.make_guard(PROFILE[kind], cik.guard_frames, base_axis_x=kit.ax,
                          arm_check={'tower_pose': pose, 'droop_envelope_rad': [float(v) for v in env[1:4]],
                                     'tilt': slopes})
    R_g, t_g = guard_tower_map(guard, kit.ax, pose)
    kappa = sf.TOWER_DROOP_KAPPA[kind]
    rp = np.random.default_rng([seed, trial, 13])
    res_a, res_w, gabs, prod, excess, res_a_box = {}, {}, {}, {}, {}, {}
    for grp, Q in probes(kind).items():
        b = kit.backlash
        lb = np.column_stack([rp.uniform(-b / 2, b / 2, len(Q)), rp.uniform(-b / 4, b / 4, len(Q)),
                              rp.uniform(-b / 4, b / 4, len(Q)), rp.uniform(-b / 4, b / 4, len(Q)),
                              rp.uniform(-b / 2, b / 2, len(Q))])
        inl = np.array([kit.inl_of(q) for q in Q])
        kin = Q + lb - inl + kit.dzero
        Ft = true_frames(kit, kin)
        droop = np.array([S.droop(kit, q) for q in Q])
        Ftd = true_frames(kit, kin - droop)
        Fm = cik.guard_frames(Q)
        theta1 = guard.droop_angles(Fm) / kappa                       # θ(κ = 1)
        mA = mW = gmax = pmax = xmax = 0.0
        per_box = None
        for g in CLAWS[kind]:
            boxes = FG.arm_boxes(kind, g, g, level=1)
            cm, _ = FG.world_boxes(Fm, boxes)
            ct, _ = FG.world_boxes(Ft, boxes)
            ctd, _ = FG.world_boxes(Ftd, boxes)
            ct_room = remount(ct, kit, seed, trial) if do_remount else ct
            T_true = to_tower_frame_true(ct_room, kit.tower_true)
            dA = _near_only(kind, grp, g, np.linalg.norm(T_true - to_tower_frame_est(undo_tilt(cm, slopes, kit.ax),
                                                                                    pose), axis=-1))
            dW = _near_only(kind, grp, g, np.linalg.norm(T_true - to_tower_frame_est((cm - t_g) @ R_g, pose), axis=-1))
            mA, mW = max(mA, float(dA.max())), max(mW, float(dW.max()))
            # per level-1 box (links 1-4, housing, the two blades: r6 p01's per_box_nd_max_mm order)
            box_max = dA.max(axis=(0, 2))
            per_box = box_max if per_box is None else np.maximum(per_box, box_max)
            if acc:
                dd = np.linalg.norm(ctd - ct, axis=-1)                    # (N, nb, 8) true sag displacement
                origin = Fm[:, 1:4, :3, 3]
                u = np.einsum('njab,b->nja', Fm[:, 1:4, :3, :3], FG._DROOP_AXIS_LOCAL[kind])
                Sa = np.zeros(dd.shape)
                for k in range(3):
                    w = cm - origin[:, None, None, k]
                    along = np.einsum('nbcd,nd->nbc', w, u[:, k])
                    dist = np.sqrt(np.maximum((w * w).sum(-1) - along * along, 0.0))
                    Sa += theta1[:, None, None, k] * dist
                gmax = max(gmax, float((dd / np.maximum(Sa, 1e-12)).max()))
                _depth, delta = guard.droop_terms(Fm, cm, boxes, theta1)
                live = delta > 1e-12
                if np.any(live):
                    pmax = max(pmax, float((dd.max(-1)[live] / delta[live]).max()))
                # what the contract's κ leaves uncovered, in metres: true sag − δ_box(κ) (the guard's own δ)
                _depth, delta_k = guard.droop_terms(Fm, cm, boxes, theta1 * kappa)
                xmax = max(xmax, float((dd.max(-1) - delta_k).max()))
        res_a[grp], res_w[grp] = mA * 1000, mW * 1000
        res_a_box[grp] = [round(float(v) * 1000, 4) for v in per_box]
        if acc:
            gabs[grp], prod[grp], excess[grp] = gmax, pmax, xmax * 1000
    # the lens: the solved centre against the true one, both in the tower's frame (gauge free), across the axis
    R, t, _ = model.camera(p)
    L_est = undo_tilt(mat_check.camera_centre(R, t), slopes, kit.ax)
    e = to_tower_frame_est(L_est, pose) - to_tower_frame_true(kit.cam.lens, kit.tower_true)
    ax = mat_check.contract_axis()
    across = float(np.linalg.norm(e - (e @ ax) * ax)) * 1000
    along = abs(float(e @ ax)) * 1000
    rec.update(res_a_mm=res_a, res_a_box_mm=res_a_box, res_w_mm=res_w, gabs_ratio=gabs, product_ratio=prod, kappa_excess_mm=excess,
               env_rad=[float(v) for v in env],
               lens_solve_across_mm=across, lens_solve_along_mm=along,
               lens_gate_across_mm=float(j['lens_across_m']) * 1000, fit_rms_mm=float(j['tower_pose'][3]) * 1000,
               slope_rad=float(math.hypot(*slopes)), lens=[float(v) for v in p[:6]])
    return rec


# ── one kit, uncalibrated ────────────────────────────────────────────────────
def uncalibrated_kit(kind, cell, seed, trial, population):
    skew, inl_deg, flags = L.UNCAL_CELLS[cell]
    opt = L.options_for(skew, inl_deg, flags, 'h3', None if population == 'r6' else population)
    rng = np.random.default_rng([seed, trial])
    kit = S.sample_kit(kind, rng, opt)
    L.apply_truth_flags(kit, flags, seed, trial)
    nominal = CalibratedIK(S.solver(kind))
    rp = np.random.default_rng([seed, trial, 13])
    out = {}
    for grp, Q in probes(kind).items():
        b = kit.backlash
        lb = np.column_stack([rp.uniform(-b / 2, b / 2, len(Q)), rp.uniform(-b / 4, b / 4, len(Q)),
                              rp.uniform(-b / 4, b / 4, len(Q)), rp.uniform(-b / 4, b / 4, len(Q)),
                              rp.uniform(-b / 2, b / 2, len(Q))])
        inl = np.array([kit.inl_of(q) for q in Q])
        Ft = true_frames(kit, Q + lb - inl + kit.dzero)
        Fm = nominal.guard_frames(Q)
        m = 0.0
        for g in CLAWS[kind]:
            boxes = FG.arm_boxes(kind, g, g, level=1)
            cm, _ = FG.world_boxes(Fm, boxes)
            ct, _ = FG.world_boxes(Ft, boxes)
            d = _near_only(kind, grp, g, np.linalg.norm(to_tower_frame_true(ct, kit.tower_true) - cm, axis=-1))
            m = max(m, float(d.max()))
        out[grp] = m * 1000
    return dict(trial=trial, res_mm=out)


# ── the driver ───────────────────────────────────────────────────────────────
def _work(job):
    what, kind, cell, seed, trials, contract_mode, population, do_remount, labels = job
    with L.contract(contract_mode):
        if what == 'cal':
            return job, [calibrated_kit(kind, cell, seed, t, contract_mode, population, do_remount, labels)
                         for t in trials]
        return job, [uncalibrated_kit(kind, cell, seed, t, population) for t in trials]


def _max_over(recs, key, groups):
    vals = [r[key][g] for r in recs if r.get(key) for g in groups if g in r[key]]
    return round(max(vals), 3) if vals else None


def summarise(results, args):
    summ = {}
    p51 = ('upper', 'column', 'base')
    every = p51 + ('route',)
    for kind in args.kinds:
        cal = {c: [r for (job, rs) in results if job[0] == 'cal' and job[1] == kind and job[2] == c for r in rs]
               for c in args.cells}
        unc = {c: [r for (job, rs) in results if job[0] == 'uncal' and job[1] == kind and job[2] == c for r in rs]
               for c in L.UNCAL_CELLS}
        s = {}
        if any(cal.values()):
            acc = {c: [r for r in rs if r['accepted']] for c, rs in cal.items()}
            allacc = [r for rs in acc.values() for r in rs]
            worst = max(allacc, key=lambda r: max(r['res_a_mm'][g] for g in p51)) if allacc else None
            s['calibrated'] = dict(
                res_a_p51_max_mm=_max_over(allacc, 'res_a_mm', p51),
                res_a_p51_by_group_mm={g: _max_over(allacc, 'res_a_mm', (g,)) for g in p51},
                res_a_route_max_mm=_max_over(allacc, 'res_a_mm', ('route',)),
                res_a_all_max_mm=_max_over(allacc, 'res_a_mm', every),
                res_w_p51_max_mm=_max_over(allacc, 'res_w_mm', p51),
                res_w_all_max_mm=_max_over(allacc, 'res_w_mm', every),
                res_a_all_kits_p51_max_mm=_max_over([r for rs in cal.values() for r in rs if r.get('res_a_mm')],
                                                    'res_a_mm', p51),
                gabs_ratio_max=_max_over(allacc, 'gabs_ratio', every),
                gabs_ratio_max_p51=_max_over(allacc, 'gabs_ratio', p51),
                product_ratio_max=_max_over(allacc, 'product_ratio', every),
                kappa_excess_max_mm=_max_over(allacc, 'kappa_excess_mm', every),
                lens_solve_across_max_mm=round(max(r['lens_solve_across_mm'] for r in allacc), 3) if allacc else None,
                lens_solve_across=L.stats([r['lens_solve_across_mm'] for r in allacc]),
                lens_solve_along=L.stats([r['lens_solve_along_mm'] for r in allacc]),
                lens_gate_across=L.stats([r['lens_gate_across_mm'] for r in allacc]),
                fit_rms_mm=L.stats([r['fit_rms_mm'] for r in allacc]),
                res_a_p51_per_kit=L.stats([max(r['res_a_mm'][g] for g in p51) for r in allacc]),
                worst_kit=None if worst is None else dict(cell=next(c for c, rs in acc.items() if worst in rs),
                                                         trial=worst['trial'], res_a_mm=worst['res_a_mm']),
                per_cell={c: dict(accepted=f"{len(acc[c])}/{len(rs)}",
                                  res_a_p51_max_mm=_max_over(acc[c], 'res_a_mm', p51),
                                  res_a_route_max_mm=_max_over(acc[c], 'res_a_mm', ('route',)),
                                  res_w_p51_max_mm=_max_over(acc[c], 'res_w_mm', p51),
                                  gabs_ratio_max=_max_over(acc[c], 'gabs_ratio', every),
                                  product_ratio_max=_max_over(acc[c], 'product_ratio', every),
                                  refused={k: sum(1 for r in rs if r['first'] == k)
                                           for k in sorted({str(r['first']) for r in rs if not r['accepted']})})
                          for c, rs in cal.items() if rs})
        if any(unc.values()):
            design = [r for c in L.UNCAL_DESIGN_CELLS for r in unc.get(c, [])]
            s['uncalibrated'] = dict(
                design_p51_max_mm=_max_over(design, 'res_mm', p51),
                design_all_max_mm=_max_over(design, 'res_mm', every),
                design_route_max_mm=_max_over(design, 'res_mm', ('route',)),
                per_kit_p51=L.stats([max(r['res_mm'][g] for g in p51) for r in design]),
                per_cell={c: dict(p51_max_mm=_max_over(rs, 'res_mm', p51), route_max_mm=_max_over(rs, 'res_mm',
                                                                                                   ('route',)))
                          for c, rs in unc.items() if rs})
        summ[kind] = s
    return summ


def _rounded(v):
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, dict):
        return {k: _rounded(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_rounded(x) for x in v]
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--contract', choices=('r6', 'repo'), default='repo')
    ap.add_argument('--population', choices=('r6', 'production', 'band_uniform'), default='production')
    ap.add_argument('--what', choices=('cal', 'uncal', 'both'), default='both')
    ap.add_argument('--kinds', default='v1,omx')
    ap.add_argument('--cells', default=','.join(L.CELLS))
    ap.add_argument('--kits', type=int, default=150)
    ap.add_argument('--uncal-kits', type=int, default=150)
    ap.add_argument('--seeds', default='0,1')
    ap.add_argument('--uncal-seeds', default='0')
    ap.add_argument('--remount', action='store_true')
    ap.add_argument('--labels', action='store_true')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    ap.add_argument('--chunk', type=int, default=10)
    ap.add_argument('--kits-out', action='store_true', help='also write <tag>_kits.json (every kit, compact)')
    ap.add_argument('--tag', required=True)
    args = ap.parse_args(argv)
    args.kinds = args.kinds.split(',')
    args.cells = args.cells.split(',')
    seeds = [int(s) for s in args.seeds.split(',')]
    useeds = [int(s) for s in args.uncal_seeds.split(',')]
    jobs = []
    if args.what in ('cal', 'both'):
        for kind in args.kinds:
            for cell in args.cells:
                for seed in seeds:
                    for k in range(0, args.kits, args.chunk):
                        jobs.append(('cal', kind, cell, seed, list(range(k, min(k + args.chunk, args.kits))),
                                     args.contract, args.population, args.remount, args.labels))
    if args.what in ('uncal', 'both'):
        for kind in args.kinds:
            for cell in L.UNCAL_CELLS:
                for seed in useeds:
                    for k in range(0, args.uncal_kits, args.chunk):
                        jobs.append(('uncal', kind, cell, seed, list(range(k, min(k + args.chunk, args.uncal_kits))),
                                     args.contract, args.population, False, False))
    started = L.header()                          # the commit and tree the run STARTS from
    t0 = time.time()
    results = []
    if args.jobs <= 1:
        results = [_work(j) for j in jobs]
    else:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=args.jobs) as ex:
            for n, res in enumerate(ex.map(_work, jobs, chunksize=1)):
                results.append(res)
                if (n + 1) % 50 == 0:
                    print(f'{n + 1}/{len(jobs)} jobs, {time.time() - t0:.0f} s', flush=True)
    with L.contract(args.contract) as h:
        contract_hash = h
    out = dict(started)
    out.update(tool='run_tower_residual_mc.py', contract=args.contract, contract_hash=contract_hash,
               population=args.population, remount=args.remount, labels=args.labels, kits=args.kits,
               seeds=seeds, uncal_kits=args.uncal_kits, uncal_seeds=useeds, cells=args.cells,
               probe_sha256=L.P51_SHA256, seconds=round(time.time() - t0, 1),
               route_near_pairs={k: (probes(k), ROUTE_COUNTS[k])[1] for k in args.kinds},
               summary=summarise(results, args))
    kits = [dict(what=job[0], kind=job[1], cell=job[2], seed=job[3], records=rs) for job, rs in results]
    L.OUT.mkdir(exist_ok=True)
    path = L.OUT / f'{args.tag}.json'
    path.write_text(json.dumps(out, indent=1, sort_keys=False) + '\n', encoding='utf-8')
    if args.kits_out:
        (L.OUT / f'{args.tag}_kits.json').write_text(
            json.dumps(_rounded(kits), separators=(',', ':')) + '\n', encoding='utf-8')
    print(json.dumps(out['summary'], indent=1))
    print('written', path)


if __name__ == '__main__':
    main()
