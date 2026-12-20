#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Shared machinery of the 2.41.13 re-proofs (BUILD-SPEC-2.41.13 §3 WP-P). Evidence, never imported by the product.

Not a test module and never collected (no ``test_`` prefix): the proofs are ``run_*.py`` scripts that write their
results to ``out/`` beside them, with the seed, the commit and the population.

* :func:`contract` switches the fixture contract the product modules read between the repository's own block
  (``'repo'``) and revision 6's measured block (``'r6'``, release/2.41 704f7fa3: ``data/contract_block_r6_704f7fa3.txt``,
  copied byte for byte from that commit's ``scene_fixture.py`` and verified against its pinned sha256 AND its
  ``contract_hash()``), so the residual tool can reproduce revision 6 on the OLD contract after the contract changed.
* :data:`CELLS` are revision 6's p01 Monte Carlo cells (``scratch/r6/probes/p01_residual.py``), expressed over the
  repository's simulator ``test/autocal_sim.py`` (the port of revision 6's ``mc8v`` truth model).
* :func:`draw_r6_lens` is revision 6's lens population (``mc8v`` ``lens=band``: f 1037.8 · (1 + N(0, 2 %)), aspect
  N(1, 0.001), centre N(959.5 / 539.5, 15 px), k1, k2 uniform in [−0.15, 0.15]² until HFOV 102–106°, DFOV
  117–130° and the valid field reaches the farthest image corner); :func:`r6_lens_gates` revision 6's lens gates
  (f 965–1120, principal point within 60 px of the image centre, aspect 1 %, |k| ≤ 0.25, valid field ≥ 0.80 rad).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER_ROOT = HERE.parents[1]                 # physical_ai_tools/physical_ai_server
TEST_DIR = HERE.parent
for _p in (str(SERVER_ROOT), str(TEST_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np  # noqa: E402

import autocal_sim as S  # noqa: E402
from physical_ai_server.workflow import scene_fixture as sf  # noqa: E402
from physical_ai_server.workflow.autocal import arm_check, chain, tags  # noqa: E402
from physical_ai_server.workflow.autocal.camera_model import LENS_FIELD_MIN_RAD, valid_theta  # noqa: E402

DATA = HERE / 'data'
OUT = HERE / 'out'

# ── the two contracts ────────────────────────────────────────────────────────
R6_BLOCK_FILE = DATA / 'contract_block_r6_704f7fa3.txt'
R6_BLOCK_SHA256 = '9ea025fa8b05f202ce6763dcc64bdaded264f0b0464d1422384d1d19821d5105'   # test_scene_fixture.py at 704f7fa3
R6_CONTRACT_HASH = '0087eb45f8e74b0c831d11123ea3c48ed5e9c2a6a39c30ac6d8ff0fa0c8ce79c'  # scene_fixture.contract_hash() at 704f7fa3
P51_FILE = DATA / 'p51_probe_poses.json'
P51_SHA256 = 'c4a1ff6da2bee62cb27d0d5a773306571c944774747391387de239b38209bfad'      # scratch/architect/r4/out/p51_probe_poses.json


def r6_block_values() -> dict:
    """Revision 6's contract block (704f7fa3) as ``{name: value}``, verified against its pinned sha256."""
    text = R6_BLOCK_FILE.read_text(encoding='utf-8')
    got = hashlib.sha256(text.encode('utf-8')).hexdigest()
    if got != R6_BLOCK_SHA256:
        raise RuntimeError(f'{R6_BLOCK_FILE.name}: sha256 {got}, not revision 6\'s {R6_BLOCK_SHA256}')
    ns: dict = {}
    exec(compile(text, str(R6_BLOCK_FILE), 'exec'), ns)  # noqa: S102 — the repository's own literals
    return {k: v for k, v in ns.items() if not k.startswith('__')}


_PERMISSIVE_BAND = {'f_px': (-math.inf, math.inf), 'cx_px': (-math.inf, math.inf), 'cy_px': (-math.inf, math.inf),
                    'aspect': (-math.inf, math.inf), 'k1': (-math.inf, math.inf), 'k2': (-math.inf, math.inf)}


@contextlib.contextmanager
def contract(mode: str, open_lens_band: bool = True):
    """``'repo'``: the module as it is. ``'r6'``: every contract name set to revision 6's block, the result checked
    against revision 6's ``contract_hash()``; when the product's lens gate reads the per-axis ``LENS_BAND`` keys
    (2.41.13's ``arm_check.lens_band_gates``), those keys are then ADDED wide open, so the product's judge never
    refuses on them and the caller applies revision 6's own lens gates (:func:`r6_lens_gates`); and the simulator
    sees a tag 6 px inside the picture, as it did before 2.41.13's border rule (``autocal_sim.VISIBLE_BORDER_PX``).
    ``open_lens_band=False`` leaves the band revision 6's (a caller that never judges a lens but needs
    ``contract_hash()``, which cannot serialise the open band's infinities). Restored on exit."""
    if mode == 'repo':
        yield sf.contract_hash()
        return
    if mode != 'r6':
        raise ValueError(mode)
    vals = r6_block_values()
    if set(vals) != set(sf.CONTRACT_NAMES):
        raise RuntimeError('revision 6 block names differ from CONTRACT_NAMES: '
                           f'{sorted(set(vals) ^ set(sf.CONTRACT_NAMES))}')
    saved = {name: getattr(sf, name) for name in sf.CONTRACT_NAMES}
    saved_arms = dict(sf.ARMS)
    saved_border = getattr(S, 'VISIBLE_BORDER_PX', None)
    try:
        if saved_border is not None:
            S.VISIBLE_BORDER_PX = 6.0
        for name, value in vals.items():
            setattr(sf, name, value)
        sf.ARMS.clear()
        sf.ARMS.update({'omx': sf.ARM_OMX, 'v1': sf.ARM_V1})
        h = sf.contract_hash()
        if h != R6_CONTRACT_HASH:
            raise RuntimeError(f'the patched contract hashes to {h}, not revision 6\'s {R6_CONTRACT_HASH}')
        if open_lens_band and hasattr(arm_check, 'lens_band_gates'):
            sf.LENS_BAND = dict(vals['LENS_BAND'], **_PERMISSIVE_BAND)
        yield h
    finally:
        for name, value in saved.items():
            setattr(sf, name, value)
        sf.ARMS.clear()
        sf.ARMS.update(saved_arms)
        if saved_border is not None:
            S.VISIBLE_BORDER_PX = saved_border


def git_commit() -> str:
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=HERE, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def git_dirty() -> bool:
    try:
        out = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=HERE,
                             capture_output=True, text=True, check=True).stdout
        return bool(out.strip())
    except (OSError, subprocess.CalledProcessError):
        return True


def probe_poses() -> dict:
    """Revision 4's p51 probe poses (random poses inside each arm's Roboter-Studio limits whose boxes come within
    100 mm of the tower; groups ``upper`` / ``column`` / ``base``, 400 each), verified by sha256."""
    raw = P51_FILE.read_bytes()
    got = hashlib.sha256(raw).hexdigest()
    if got != P51_SHA256:
        raise RuntimeError(f'{P51_FILE.name}: sha256 {got}, not {P51_SHA256}')
    return {kind: {g: np.asarray(v, float) for g, v in groups.items()} for kind, groups in json.loads(raw).items()}


# ── revision 6's lens population and lens gates ──────────────────────────────
def _r6_angle_of_radius(rn, k1, k2):
    th = np.arange(0.0, 1.75, 0.0005)
    s_ = 1 + 3 * k1 * th ** 2 + 5 * k2 * th ** 4
    fold = np.nonzero(s_ <= 0)[0]
    end = fold[0] if len(fold) else len(th)
    i = np.nonzero((th * (1 + k1 * th ** 2 + k2 * th ** 4))[:end] >= rn)[0]
    return None if not len(i) else float(th[i[0]])


def _r6_valid_theta(k1, k2, lim=0.2):
    th = np.arange(0.0, math.pi / 2 + 1e-9, 0.001)
    bad = np.nonzero(1 + 3 * k1 * th ** 2 + 5 * k2 * th ** 4 < lim)[0]
    return float(th[bad[0]]) if len(bad) else float(math.pi / 2)


def r6_in_lens_band(f, a, cx, cy, k1, k2) -> bool:
    """``mc8v.in_lens_band``: HFOV 102–106°, DFOV 117–130°, the valid field reaching the farthest image corner."""
    rc = max(math.hypot((u - cx) / f, (v - cy) / (a * f)) for u in (0.0, 1919.0) for v in (0.0, 1079.0))
    ah = _r6_angle_of_radius(959.5 / f, k1, k2)
    ad = _r6_angle_of_radius(math.hypot(959.5, 539.5) / f, k1, k2)
    ct = _r6_angle_of_radius(rc, k1, k2)
    if ah is None or ad is None or ct is None:
        return False
    H, D = 2 * math.degrees(ah), 2 * math.degrees(ad)
    return _r6_valid_theta(k1, k2) >= ct and 102.0 <= H <= 106.0 and 117.0 <= D <= 130.0


def draw_r6_lens(seed, trial):
    """Revision 6's true lens of kit ``trial`` (``h10.sample_truth``'s f, aspect and centre, then ``mc8v``
    ``lens=band``'s k1, k2 from the stream ``[seed, trial, 3]``)."""
    rng = np.random.default_rng([seed, trial, 30])
    f = 1037.8 * (1 + rng.normal(0, 0.02))
    a = 1 + rng.normal(0, 0.001)
    cx, cy = 959.5 + rng.normal(0, 15), 539.5 + rng.normal(0, 15)
    rl = np.random.default_rng([seed, trial, 3])
    for _ in range(200000):
        k1, k2 = rl.uniform(-0.15, 0.15), rl.uniform(-0.15, 0.15)
        if r6_in_lens_band(f, a, cx, cy, k1, k2):
            return f, a, cx, cy, k1, k2
    raise RuntimeError('no r6 lens found')


def r6_lens_gates(p) -> dict:
    """Revision 6's lens gates (``arm_check`` at 704f7fa3): f 965–1120, principal point within 60 px of
    (959.5, 539.5), |aspect − 1| ≤ 1 %, max |k| ≤ 0.25, valid field ≥ ``LENS_FIELD_MIN_RAD``."""
    f, a, cx, cy, k1, k2 = (float(v) for v in p[:6])
    return {'lens_f': 965.0 <= f <= 1120.0, 'lens_pp': math.hypot(cx - 959.5, cy - 539.5) <= 60.0,
            'lens_aspect': abs(a - 1.0) <= 0.01, 'lens_k': max(abs(k1), abs(k2)) <= 0.25,
            'lens_field': valid_theta(k1, k2) >= LENS_FIELD_MIN_RAD}


# ── revision 6's cells over autocal_sim ──────────────────────────────────────
# cell: (skew deg, inl deg, truth flags, camera option, extra) exactly as r6 p01's CELLS; the camera option 'h3' is
# autocal_sim's default spread (1.5 mm / 0.7° per axis, 1σ), 'r1' revision 1's 3 mm / 1.2° (times 3 with cam3).
CELLS = {
    'base':     (0.0, 0.0, 'nominal', 'h3', {}),
    'inl02':    (0.0, 0.2, 'nominal', 'h3', {}),
    'skew02':   (0.2, 0.2, 'nominal', 'h3', {}),
    'skew04':   (0.4, 0.2, 'nominal', 'h3', {}),
    'droop3x':  (0.2, 0.2, 'droop3x', 'h3', {}),
    'p14':      (0.2, 0.2, 'p14', 'h3', {}),
    'tilt05':   (0.2, 0.2, 'tilt05', 'h3', {}),
    'worst':    (0.4, 0.2, 'tilt05,seat1mm,decenter3,print1pct,backlash2x', 'h3', {}),
    'badtower': (0.2, 0.2, 'cam3,decenter3', 'r1', {'camshift': 5.0}),
    'stress':   (0.4, 0.2, 'noise2x,curl1,occl,cam3,backlash2x,droop3x,zero2x,print05pct', 'r1', {}),
    'zero2x':   (0.2, 0.2, 'zero2x', 'h3', {}),
    'skew04d3': (0.4, 0.2, 'droop3x,backlash2x', 'h3', {}),
}
# r6 p04's cells (the uncalibrated residual): the constant is the max over the DESIGN cells, zero2x is a stress cell.
UNCAL_CELLS = {'base': (0.0, 0.0, 'nominal'), 'inl02': (0.0, 0.2, 'nominal'), 'skew02': (0.2, 0.2, 'nominal'),
               'skew04': (0.4, 0.2, 'nominal'), 'backlash2x': (0.2, 0.2, 'backlash2x'),
               'zero2x': (0.2, 0.2, 'zero2x')}
UNCAL_DESIGN_CELLS = ('base', 'inl02', 'skew02', 'skew04', 'backlash2x')
# p14: the 14 poses r6 kept, ``[i for i in range(20) if i % 10 not in (2, 5, 8)][:14]``
P14_POSES = tuple([i for i in range(20) if i % 10 not in (2, 5, 8)][:14])


def options_for(skew, inl, flags, camopt, population=None) -> 'S.Options':
    cm = 3.0 if 'cam3' in flags else 1.0
    lens_m, rot_deg = (0.0015, 0.7) if camopt == 'h3' else (0.003 * cm, 1.2 * cm)
    opt = S.Options(skew_deg=skew, inl_deg=inl,
                    droop_scale=3.0 if 'droop3x' in flags else 1.0,
                    zero_scale=2.0 if 'zero2x' in flags else 1.0,
                    cam_lens_m=lens_m, cam_rot_deg=rot_deg,
                    decenter=9e-4 if 'decenter3' in flags else 3e-4,
                    noise=2.0 if 'noise2x' in flags else 1.0)
    if population is not None:
        opt = replace(opt, lens_population=population)
    return opt


def apply_truth_flags(kit, flags, seed, trial):
    """The truth flags autocal_sim's Options do not carry (``h10.sample_truth``): from their own stream."""
    rng = np.random.default_rng([seed, trial, 21])
    if 'backlash2x' in flags:
        kit.backlash *= 2.0
    if 'seat1mm' in flags:          # the target's seat: 1 mm / 1° per axis instead of 0.3 mm / 0.3°
        kit.mount = arm_check.mount_nominal(kit.kind) @ S._T(chain.rodrigues(rng.normal(0, math.radians(1.0), 3)),
                                                               rng.normal(0, 0.001, 3))
    ps = 0.01 if 'print1pct' in flags else (0.005 if 'print05pct' in flags else None)
    if ps is not None:
        kit.mat['s'] = (1 + ps, 1 + ps + rng.normal(0, 0.0005))
    if 'tilt05' in flags:
        kit.mat['slope'] = rng.normal(0, math.radians(0.5), 2)
    if 'curl1' in flags:
        kit.mat['curl'] = 0.001
    return kit


def set_lens(kit, f, a, cx, cy, k1, k2):
    kit.cam.f, kit.cam.a, kit.cam.cx, kit.cam.cy, kit.cam.k1, kit.cam.k2 = f, a, cx, cy, k1, k2
    return kit


def camshift(kit, mm, seed, trial):
    """r6 ``camshift``: the lens built ``mm`` beside the contract point, across the optical axis."""
    ri = np.random.default_rng([seed, trial, 5])
    c = kit.cam
    axv = c.R[2]
    v = ri.normal(0, 1, 3)
    v -= (v @ axv) * axv
    v /= np.linalg.norm(v)
    L2 = c.lens + v * mm / 1000.0
    c.t = -c.R @ L2
    return kit


def occlude(kit, inp, seed, trial):
    """r6 ``occl``: each field tag hidden with probability 0.4 (every look), each target tag hidden with 0.2 per
    pose; a pose with fewer than 6 target tags left is not captured."""
    rng = np.random.default_rng([seed, trial, 22])
    field_ids = sorted(kit.spec['mat_tags_f'])
    hidden = {tid for tid in field_ids if rng.random() < 0.4}
    looks = [{tid: c for tid, c in lk.items() if tid not in hidden} for lk in inp.looks]
    records = []
    for r in inp.records:
        if r.target is None:
            records.append(r)
            continue
        kept = {tid: c for tid, c in r.target.items() if rng.random() >= 0.2}
        cap = arm_check.capturable(r.commanded, r.measured, len(kept))
        records.append(arm_check.PoseRecord(r.index, r.commanded, r.measured, kept if cap else None))
    return S.ArmCheckInput(records=records, looks=looks, commanded_records=inp.commanded_records)


def only_poses(inp, keep):
    keep = set(keep)
    idx = [k for k, r in enumerate(inp.records) if r.index in keep]
    return S.ArmCheckInput(records=[inp.records[k] for k in idx], looks=[inp.looks[k] for k in idx],
                           commanded_records=[inp.commanded_records[k] for k in idx])


def solve_and_judge(kind, prep, mode):
    """``(accepted, model, sol, judged, first_failure)``: the product's solve and gates (``arm_check`` +
    ``autocal_sim.solve_arm_check``'s counts); in ``'r6'`` mode the lens gates are revision 6's."""
    # the product's pre-solve refusals, in arm_check.run's order (a kit refused there is never solved)
    if len(prep.captured) < arm_check.MIN_POSES or len(prep.fit) < 6:
        return False, None, None, None, 'too_few_poses'
    if len(prep.field_ids) < arm_check.MIN_FIELD_TAGS:
        return False, None, None, None, 'tags_hidden'
    if any(prep.fixture_frames[t] < arm_check.MIN_TAG_FRAMES for t in tags.FIXTURE_IDS):
        return False, None, None, None, 'fixture_hidden'
    counts_ok = True
    model = arm_check.build_model(prep)
    sol = model.solve()
    j = arm_check.judge(prep, model, sol)
    if mode == 'r6':
        g = {k: v for k, v in j['gates'].items() if not k.startswith('lens_') or k in ('lens_along', 'lens_across')}
        g.update(r6_lens_gates(sol.p))
        j = dict(j, gates=g)
        first = _r6_first_failure(g)
    else:
        first = arm_check.first_failure(j)
    if not counts_ok:
        first = first or 'counts'
    return bool(counts_ok and first is None), model, sol, j, first


def _r6_first_failure(g):
    if not g['rms']:
        return 'rms'
    if not (g['lens_f'] and g['lens_pp'] and g['lens_aspect'] and g['lens_k'] and g['lens_field']):
        return 'lens'
    if not (g['offsets'] and g['tilts']):
        return 'joint'
    if not g['mount']:
        return 'mount'
    if not (g['mat_pose'] and g['scale'] and g['slope']):
        return 'mat'
    if not g['fixture_layout']:
        return 'fixture_layout'
    if not (g['lens_across'] and g['axis']):
        return 'tower'
    if not g['lens_along']:
        return 'lens'
    return None


def stats(values) -> dict | None:
    a = np.asarray(values, float)
    if not len(a):
        return None
    return dict(n=int(len(a)), p50=round(float(np.percentile(a, 50)), 3), p95=round(float(np.percentile(a, 95)), 3),
                p99=round(float(np.percentile(a, 99)), 3), max=round(float(a.max()), 3))


def header(**extra) -> dict:
    return dict(commit=git_commit(), dirty_tree=git_dirty(), python=sys.version.split()[0],
                numpy=np.__version__, **extra)
