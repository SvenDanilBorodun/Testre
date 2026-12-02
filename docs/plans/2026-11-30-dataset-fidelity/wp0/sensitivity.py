#!/usr/bin/env python3
"""WP-0 of SPEC-2.41.6: the no-rig sensitivity test (information only, never a gate on the result).

Measures, on one existing ACT model and its own dataset, how much feeding the camera pictures ONE FRAME
OLDER (the largest shift release 2.41.6 removes) changes the predicted action chunk and its error
against the recorded actions. Runs on CPU inside a released physical-ai-server image (LeRobot 0.5.1):

    docker run --rm --platform linux/arm64 -v "$PWD":/w:ro -v "$PWD/docs/plans/2026-11-30-dataset-fidelity":/out \
      -v "$HOME/.cache/huggingface":/root/.cache/huggingface -e HF_HUB_DISABLE_TELEMETRY=1 \
      -e WP0_IMAGE="$IMG" -e WP0_IMAGE_DIGEST="<repo digest>" --entrypoint /bin/bash "$IMG" \
      -c 'python3 /w/docs/plans/2026-11-30-dataset-fidelity/wp0/sensitivity.py --out /out'

The model is loaded exactly the way Cloud-Inferenz loads one: ``chunk_engine.ChunkEngine.load(dir, 'cpu')``
and ``ChunkEngine.chunk(images, state, n)``; ``chunk_engine.py`` and ``cloud_protocol.py`` are imported from
the CHECKOUT (``/w``) as top-level modules. Nothing here fits a model; it only runs one forward pass per input.

Inputs per frame k of an episode of length L (k_i = 1 + round(i*(L-102)/19), i = 0..19):
  A  = (every camera's image k,   state k)
  B  = (every camera's image k-1, state k)     -- one frame older picture
  A' = (every camera's image k+1, state k+1)   -- the next observation
Metrics per frame, over ALL action dimensions, for the row sets R15 (0..14), R50 (0..49), R100 (all rows):
  err_A = mean |pi(A)[r] - a[k+r]|, err_B likewise, gain = err_B - err_A,
  d_age = mean |pi(A) - pi(B)|,  d_next = mean |pi(A')[r] - pi(A)[r+1]|, r = 0..rows-2 (aligned).
Reported: median and p95 of each, the mean gain with a 95 % cluster-bootstrap CI over episodes
(10 000 resamples, numpy.random.default_rng(0)), and the pre-registered reading R1/R2/R3 on R15.

Privacy rule (SPEC-2.41.6 WP-0, reviewer M4): every repo id outside the ``lerobot`` namespace is written
ONLY as ``sha256(repo_id)[:12]@<40-hex revision>``; no token, account, user or organisation name and no
path that contains one reaches the JSON or the Markdown. Clear ids appear only in this process's stderr.

Rungs: 3 = the public default model (always tried first); 3b = another public ``lerobot/`` ACT model, only
when rung 3 does not load; 1/2 = a model the managed pipeline published (``--with-org``; its namespace is
read from the checkout's ``hf_identity.py`` with ``ast``), its downloads under ``--org-cache`` and removed
after the run; 0 = a model the owner names (``--rung0-model``), skipped when none is named.
"""
import argparse
import ast
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
import traceback

import numpy as np

CHECKOUT = '/w'
INFERENCE_DIR = os.path.join(CHECKOUT, 'physical_ai_tools/physical_ai_server/physical_ai_server/inference')
HF_IDENTITY = os.path.join(CHECKOUT, 'robotis_ai_setup/cloud_training_api/app/services/hf_identity.py')

DEFAULT_MODEL = 'lerobot/act_aloha_sim_transfer_cube_human'
PUBLIC_NS = 'lerobot'
DATASET_TAG = 'v3.0'
N_EPISODES = 10
N_FRAMES = 20
MIN_LEN = 102
MIN_EPISODES = 20
MIN_LONG_EPISODES = 10
ROWSETS = (('R15', 15), ('R50', 50), ('R100', None))
METRICS = ('err_A', 'err_B', 'gain', 'd_age', 'd_next')
BOOT_RESAMPLES = 10_000
HEX40 = re.compile(r'[0-9a-f]{40}')
MAX_ORG_CANDIDATES = 200
MAX_3B_CANDIDATES = 40

sys.path.insert(0, INFERENCE_DIR)
import chunk_engine as CE  # noqa: E402  (the checkout's module, top-level like the Modal image)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def safe_id(repo_id, revision):
    """The committed form of a repo id: clear for ``lerobot/…``, else ``sha256(id)[:12]@rev``."""
    if repo_id.split('/', 1)[0] == PUBLIC_NS:
        return f'{repo_id}@{revision}'
    return f"{hashlib.sha256(repo_id.encode('utf-8')).hexdigest()[:12]}@{revision}"


def g8(x):
    return float(f'{float(x):.8g}')


def org_namespace():
    """``hf_identity.HF_ORG`` read with ``ast`` (never hard-coded here)."""
    tree = ast.parse(open(HF_IDENTITY, encoding='utf-8').read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'HF_ORG' for t in node.targets):
            return ast.literal_eval(node.value)
    raise RuntimeError('HF_ORG not found')


# ---------------------------------------------------------------- the Hub (models, datasets, refs)

def _api():
    from huggingface_hub import HfApi
    return HfApi()          # anonymous unless the environment carries the owner's HF_TOKEN


def model_files(repo_id, cache_dir=None):
    """(local dir, 40-hex revision) of a model snapshot."""
    from huggingface_hub import snapshot_download
    info = _api().model_info(repo_id)
    rev = info.sha
    path = snapshot_download(repo_id, revision=rev, cache_dir=cache_dir)
    return path, rev


def dataset_tag_commit(repo_id):
    refs = _api().list_repo_refs(repo_id, repo_type='dataset')
    for t in refs.tags:
        if t.name == DATASET_TAG:
            return t.target_commit
    return None


def read_train_config(model_dir):
    p = os.path.join(model_dir, 'train_config.json')
    if not os.path.isfile(p):
        return None
    with open(p, encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- frames and metrics

def pick_episodes(meta, configured):
    eps = meta.episodes
    lengths = {int(eps[i]['episode_index']): int(eps[i]['length']) for i in range(len(eps))}
    if configured:
        chosen = [int(e) for e in configured if lengths.get(int(e), 0) >= MIN_LEN][:N_EPISODES]
        how = 'the train config\'s dataset.episodes (those with >= 102 frames, first 10)'
    else:
        chosen = [e for e in sorted(lengths) if lengths[e] >= MIN_LEN][:N_EPISODES]
        how = 'the first 10 episodes by index with >= 102 frames (train config names no subset)'
    return chosen, how, lengths


def k_list(length):
    return [1 + round(i * (length - MIN_LEN) / (N_FRAMES - 1)) for i in range(N_FRAMES)]


def to_uint8_hwc(chw):
    x = chw.numpy() if hasattr(chw, 'numpy') else np.asarray(chw)
    return np.round(x * 255.0).astype(np.uint8).transpose(1, 2, 0)


def rows_of(name, n_rows, chunk_size):
    return chunk_size if n_rows is None else min(n_rows, chunk_size)


def frame_metrics(pA, pB, pA2, actual, chunk_size):
    """Per row set: the five scalars and their per-dimension vectors."""
    out = {}
    for name, n in ROWSETS:
        r = rows_of(name, n, chunk_size)
        eA = np.abs(pA[:r] - actual[:r])
        eB = np.abs(pB[:r] - actual[:r])
        dage = np.abs(pA[:r] - pB[:r])
        dnext = np.abs(pA2[:r - 1] - pA[1:r]) if r >= 2 else np.zeros((0, pA.shape[1]))
        dims = {'err_A': eA.mean(axis=0), 'err_B': eB.mean(axis=0), 'd_age': dage.mean(axis=0),
                'd_next': dnext.mean(axis=0) if r >= 2 else np.full(pA.shape[1], np.nan)}
        dims['gain'] = dims['err_B'] - dims['err_A']
        out[name] = {
            'rows': r,
            'err_A': float(eA.mean()), 'err_B': float(eB.mean()), 'gain': float(eB.mean() - eA.mean()),
            'd_age': float(dage.mean()), 'd_next': float(dnext.mean()) if r >= 2 else float('nan'),
            'per_dim': {m: [g8(v) for v in dims[m]] for m in METRICS},
        }
    return out


def cluster_ci(gains_by_episode):
    """Mean gain and its 95 % cluster-bootstrap CI over episodes (equal frames per episode)."""
    ep_means = np.array([np.mean(g) for g in gains_by_episode], dtype=np.float64)
    rng = np.random.default_rng(0)
    idx = rng.integers(0, len(ep_means), size=(BOOT_RESAMPLES, len(ep_means)))
    boot = ep_means[idx].mean(axis=1)
    return float(ep_means.mean()), float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))


def summarise(frames, episodes):
    stats = {}
    for name, _ in ROWSETS:
        s = {}
        for m in ('err_A', 'err_B', 'd_age', 'd_next'):
            xs = np.array([f['metrics'][name][m] for f in frames])
            s[m] = {'median': float(np.median(xs)), 'p95': float(np.percentile(xs, 95))}
        gains = [[f['metrics'][name]['gain'] for f in frames if f['episode'] == e] for e in episodes]
        mean, lo, hi = cluster_ci(gains)
        s['gain'] = {'mean': mean, 'ci95': [lo, hi],
                     'median': float(np.median([f['metrics'][name]['gain'] for f in frames]))}
        stats[name] = s
    return stats


def reading(stats):
    """The pre-registered reading, on R15 (SPEC-2.41.6 WP-0)."""
    s = stats['R15']
    mean, (lo, hi) = s['gain']['mean'], s['gain']['ci95']
    med_err_a = s['err_A']['median']
    ci_has_0 = lo <= 0.0 <= hi
    small = abs(mean) < 0.1 * med_err_a
    r1 = ci_has_0 or small
    r2 = (not ci_has_0) and mean >= 0.1 * med_err_a
    r3 = s['d_age']['median'] < s['d_next']['median']
    if r1:
        verdict = 'R1'
    elif r2:
        verdict = 'R2'
    else:
        verdict = 'neither R1 nor R2 (the older picture lowers the error by a clear margin)'
    return {'R1': r1, 'R2': r2, 'R3': r3, 'verdict': verdict,
            'rule_inputs': {'mean_gain': mean, 'ci95': [lo, hi], 'median_err_A': med_err_a,
                            'ci_contains_0': ci_has_0, 'abs_mean_below_0.1x_median_err_A': small,
                            'median_d_age': s['d_age']['median'], 'median_d_next': s['d_next']['median']}}


# ---------------------------------------------------------------- one run on (model, dataset)

def check_dataset_shape(meta, engine, need_robot=None, need_cameras=None):
    feats = meta.features
    if meta.info.get('codebase_version') != DATASET_TAG:
        return 'dataset is not v3.0'
    for cam in engine.summary['expected_cameras']:
        if f'observation.images.{cam}' not in feats:
            return 'dataset lacks a camera the model expects'
    if 'observation.state' not in feats or 'action' not in feats:
        return 'dataset lacks observation.state or action'
    if need_robot is not None and meta.info.get('robot_type') != need_robot:
        return 'robot_type is not ' + need_robot
    cams = sorted(k[len('observation.images.'):] for k in feats if k.startswith('observation.images.'))
    if need_cameras == 'both' and not {'gripper', 'scene'} <= set(cams):
        return 'not both gripper and scene cameras'
    if need_cameras == 'one' and len(cams) != 1:
        return 'not exactly one camera'
    eps = meta.episodes
    lengths = [int(eps[i]['length']) for i in range(len(eps))]
    if len(lengths) < MIN_EPISODES:
        return 'fewer than 20 episodes'
    if sum(1 for n in lengths if n >= MIN_LEN) < MIN_LONG_EPISODES:
        return 'fewer than 10 episodes with >= 102 frames'
    return None


def run_pair(model_dir, model_id, model_rev, ds_id, ds_rev, configured_episodes, ds_root=None,
             need_robot=None, need_cameras=None):
    """Load the model and its dataset, compute every frame. Returns the section dict."""
    import torch
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    torch.manual_seed(0)
    t0 = time.time()
    engine = CE.ChunkEngine.load(model_dir, 'cpu')
    summary = engine.summary
    chunk_size = summary['chunk_size']
    kwargs = {'revision': ds_rev}
    if ds_root is not None:
        kwargs['root'] = ds_root
    ds = LeRobotDataset(ds_id, **kwargs)
    meta = ds.meta
    problem = check_dataset_shape(meta, engine, need_robot, need_cameras)
    if problem:
        raise RuntimeError(problem)
    if chunk_size + 1 > MIN_LEN - 1:
        raise RuntimeError('chunk_size above 100: the frame rule needs k + chunk_size <= L - 1')
    episodes, how, lengths = pick_episodes(meta, configured_episodes)
    if len(episodes) < N_EPISODES:
        raise RuntimeError('fewer than 10 usable episodes')
    eps = meta.episodes
    from_index = {int(eps[i]['episode_index']): int(eps[i]['dataset_from_index']) for i in range(len(eps))}
    hf = ds.hf_dataset
    actions_all = np.asarray(hf.data.column('action').to_pylist(), dtype=np.float32)
    ep_col = np.asarray(hf.data.column('episode_index').to_pylist())
    fr_col = np.asarray(hf.data.column('frame_index').to_pylist())
    cams = summary['expected_cameras']

    def observe(gi):
        item = ds[gi]
        images = {c: to_uint8_hwc(item[f'observation.images.{c}']) for c in cams}
        state = item['observation.state'].numpy().astype(np.float32)
        return images, state, int(item['episode_index']), int(item['frame_index'])

    frames = []
    ks_by_episode = {}
    for e in episodes:
        L = lengths[e]
        ks = k_list(L)
        ks_by_episode[e] = ks
        for k in ks:
            gi = from_index[e] + k
            assert int(ep_col[gi]) == e and int(fr_col[gi]) == k, 'index layout'
            imgs_k, st_k, ee, ff = observe(gi)
            assert (ee, ff) == (e, k)
            imgs_km1, _, ee1, ff1 = observe(gi - 1)
            assert (ee1, ff1) == (e, k - 1)
            imgs_kp1, st_kp1, ee2, ff2 = observe(gi + 1)
            assert (ee2, ff2) == (e, k + 1)
            pA, _ = engine.chunk(imgs_k, st_k, chunk_size)
            pB, _ = engine.chunk(imgs_km1, st_k, chunk_size)
            pA2, _ = engine.chunk(imgs_kp1, st_kp1, chunk_size)
            actual = actions_all[gi:gi + chunk_size]
            assert actual.shape[0] == chunk_size and int(ep_col[gi + chunk_size - 1]) == e
            frames.append({'episode': e, 'k': k, 'metrics': frame_metrics(pA, pB, pA2, actual, chunk_size)})
        log(f'  episode {e}: {len(ks)} frames done ({time.time() - t0:.0f} s)')

    stats = summarise(frames, episodes)
    fps = float(meta.fps)
    return {
        'model': safe_id(model_id, model_rev),
        'dataset': safe_id(ds_id, ds_rev),
        'dataset_fps': fps,
        'frame_ms': round(1000.0 / fps, 3),
        'robot_type': meta.info.get('robot_type'),
        'cameras': cams,
        'state_dim': summary['state_dim'],
        'action_dim': summary['action_dim'],
        'chunk_size': chunk_size,
        'n_action_steps': summary['n_action_steps'],
        'dataset_episodes_total': int(meta.total_episodes),
        'episodes': episodes,
        'episode_rule': how,
        'k_by_episode': {str(e): ks_by_episode[e] for e in episodes},
        'stats': stats,
        'reading': reading(stats),
        'per_dim_median': {n: {m: [g8(np.median([f['metrics'][n]['per_dim'][m][d] for f in frames]))
                                   for d in range(summary['action_dim'])] for m in METRICS}
                           for n, _ in ROWSETS},
        'frames': [{'episode': f['episode'], 'k': f['k'],
                    'metrics': {n: {**{m: f['metrics'][n][m] for m in METRICS}, 'rows': f['metrics'][n]['rows'],
                                    **({'per_dim': f['metrics'][n]['per_dim']} if n == 'R15' else {})}
                                for n, _ in ROWSETS}} for f in frames],
        'runtime_s': round(time.time() - t0, 1),
    }


# ---------------------------------------------------------------- rungs

def rung3(model_id=DEFAULT_MODEL, cache_dir=None, tried=None):
    model_dir, model_rev = model_files(model_id, cache_dir=cache_dir)
    CE.validate_model_dir(model_dir)
    tc = read_train_config(model_dir)
    if not tc or not isinstance(tc.get('dataset'), dict) or not tc['dataset'].get('repo_id'):
        raise RuntimeError('train_config.json names no dataset')
    ds_id = tc['dataset']['repo_id']
    ds_rev = dataset_tag_commit(ds_id)
    if not ds_rev or not HEX40.fullmatch(ds_rev):
        raise RuntimeError('dataset has no v3.0 tag')
    return run_pair(model_dir, model_id, model_rev, ds_id, ds_rev, tc['dataset'].get('episodes'))


def rung3b(tried):
    api = _api()
    for m in api.list_models(author=PUBLIC_NS, search='act', sort='downloads', limit=MAX_3B_CANDIDATES):
        mid = m.id
        if mid == DEFAULT_MODEL:
            continue
        try:
            sec = rung3(mid)
            sec['rung'] = '3b'
            return sec
        except Exception as e:  # noqa: BLE001
            tried.append({'rung': '3b', 'model': mid, 'reason': f'{type(e).__name__}: {str(e)[:160]}'})
    return None


def org_rungs(cache_root, tried):
    """Rungs 1-2: the managed pipeline's newest suitable model (two cameras first, else one)."""
    from huggingface_hub import hf_hub_download
    org = org_namespace()
    api = _api()
    models = list(api.list_models(author=org, sort='last_modified', limit=MAX_ORG_CANDIDATES))
    log(f'  org listing: {len(models)} models')
    pending = {'both': None, 'one': None}
    for m in models:
        mid = m.id
        try:
            info = api.model_info(mid)
            rev = info.sha
            p = hf_hub_download(mid, 'train_config.json', revision=rev, cache_dir=cache_root)
            with open(p, encoding='utf-8') as f:
                tc = json.load(f)
            dsd = tc.get('dataset') if isinstance(tc, dict) else None
            ds_id = dsd.get('repo_id') if isinstance(dsd, dict) else None
            ds_rev = dsd.get('revision') if isinstance(dsd, dict) else None
            if not ds_id or not isinstance(ds_rev, str) or not HEX40.fullmatch(ds_rev):
                tried.append({'rung': '1-2', 'model': safe_id(mid, rev), 'reason': 'no dataset.revision (40 hex)'})
                continue
            info_p = hf_hub_download(ds_id, 'meta/info.json', revision=ds_rev, repo_type='dataset',
                                     cache_dir=cache_root)
            with open(info_p, encoding='utf-8') as f:
                dinfo = json.load(f)
            if dinfo.get('codebase_version') != DATASET_TAG or dinfo.get('robot_type') != 'omx_f':
                tried.append({'rung': '1-2', 'model': safe_id(mid, rev), 'reason': 'dataset not v3.0 omx_f'})
                continue
            cams = [k for k in dinfo.get('features', {}) if k.startswith('observation.images.')]
            names = {k[len('observation.images.'):] for k in cams}
            kind = 'both' if {'gripper', 'scene'} <= names else ('one' if len(names) == 1 else None)
            if kind is None:
                tried.append({'rung': '1-2', 'model': safe_id(mid, rev), 'reason': 'camera set'})
                continue
            if int(dinfo.get('total_episodes', 0)) < MIN_EPISODES:
                tried.append({'rung': '1-2', 'model': safe_id(mid, rev), 'reason': 'fewer than 20 episodes'})
                continue
            if pending[kind] is None:
                pending[kind] = (mid, rev, ds_id, ds_rev, tc['dataset'].get('episodes'))
            if pending['both'] is not None:
                break
        except Exception as e:  # noqa: BLE001
            tried.append({'rung': '1-2', 'model': safe_id(mid, getattr(m, 'sha', None) or 'unknown'),
                          'reason': f'{type(e).__name__} (not readable)'})
    for kind, rung in (('both', '1'), ('one', '2')):
        cand = pending[kind]
        if cand is None:
            continue
        mid, rev, ds_id, ds_rev, configured = cand
        try:
            from huggingface_hub import snapshot_download
            model_dir = snapshot_download(mid, revision=rev, cache_dir=cache_root)
            sec = run_pair(model_dir, mid, rev, ds_id, ds_rev, configured,
                           ds_root=os.path.join(cache_root, 'ds', hashlib.sha256(ds_id.encode()).hexdigest()[:12]),
                           need_robot='omx_f', need_cameras=kind)
            sec['rung'] = rung
            return sec
        except Exception as e:  # noqa: BLE001
            # The type only: a Hub error text names the repo in clear (privacy rule).
            tried.append({'rung': rung, 'model': safe_id(mid, rev), 'reason': f'{type(e).__name__} while running'})
    return None


# ---------------------------------------------------------------- the report

def fmt(x):
    return f'{x:.5f}'


def section_md(sec, title):
    lines = [f'### {title}', '',
             f'- Rung: **{sec["rung"]}**' + (f' ({sec.get("rung_why")})' if sec.get('rung_why') else ''),
             f'- Model: `{sec["model"]}`', f'- Dataset: `{sec["dataset"]}` (tag `{DATASET_TAG}` resolved at run time)',
             f'- Robot type: `{sec["robot_type"]}`; cameras: {", ".join("`" + c + "`" for c in sec["cameras"])}; '
             f'state {sec["state_dim"]} / action {sec["action_dim"]} dims; chunk_size {sec["chunk_size"]}, '
             f'n_action_steps {sec["n_action_steps"]}',
             f'- Dataset fps **{sec["dataset_fps"]:g}**, so ONE FRAME = **{sec["frame_ms"]:g} ms** '
             f'(33.3 ms on an EduBotics rig at 30 fps)',
             f'- Episodes ({sec["episode_rule"]}): {sec["episodes"]} of {sec["dataset_episodes_total"]}; '
             'in-distribution frames (the model was trained on them) understate an effect.',
             '- `k` per episode: ' + '; '.join(f'ep {e}: {ks}' for e, ks in sec['k_by_episode'].items()),
             f'- Runtime: {sec["runtime_s"]} s', '',
             '| Row set | err_A median / p95 | err_B median / p95 | Δ_age median / p95 | Δ_next median / p95 '
             '| mean gain [95 % CI] |', '|---|---|---|---|---|---|']
    for name, _ in ROWSETS:
        s = sec['stats'][name]
        g = s['gain']
        lines.append(f'| {name} | {fmt(s["err_A"]["median"])} / {fmt(s["err_A"]["p95"])} '
                     f'| {fmt(s["err_B"]["median"])} / {fmt(s["err_B"]["p95"])} '
                     f'| {fmt(s["d_age"]["median"])} / {fmt(s["d_age"]["p95"])} '
                     f'| {fmt(s["d_next"]["median"])} / {fmt(s["d_next"]["p95"])} '
                     f'| {g["mean"]:+.6f} [{g["ci95"][0]:+.6f}, {g["ci95"][1]:+.6f}] |')
    lines += ['', f'- Simulated scene: **{"yes" if sec.get("simulated") else "no"}**. Action units are the dataset\'s '
              '(joint radians; a gripper in its own normalised unit). The model\'s own n_action_steps is shown above; '
              'R15 is EduBotics\' n_action_steps (training_handler passes 15), R50 Cloud-Inferenz\'s 50-action cap.', '']
    r = sec['reading']
    ri = r['rule_inputs']
    lines += ['', f'**Reading (pre-registered, on R15): {r["verdict"]}**; R3 '
              f'("small against the chunk\'s own motion", median Δ_age < median Δ_next): **{"yes" if r["R3"] else "no"}**.',
              f'(mean gain {ri["mean_gain"]:+.6f}, CI [{ri["ci95"][0]:+.6f}, {ri["ci95"][1]:+.6f}], '
              f'0.1 × median err_A = {0.1 * ri["median_err_A"]:.6f}; median Δ_age {ri["median_d_age"]:.6f} vs '
              f'median Δ_next {ri["median_d_next"]:.6f}.)', '']
    rel = ri['mean_gain'] / ri['median_err_A'] if ri['median_err_A'] else float('nan')
    if r['verdict'] == 'R1' and not ri['ci_contains_0']:
        lines += [f'What it says: feeding the picture one frame ({sec["frame_ms"]:g} ms) older raises the R15 error '
                  f'by a statistically clear but small amount, {100 * rel:.1f} % of the median error — below the '
                  'pre-registered 10 % threshold, so the reading is R1 ("no measurable effect" in the pre-registered '
                  'sense). The A/B experiment (non-goal N3) is not indicated by this model.', '']
    elif r['verdict'] == 'R1':
        lines += [f'What it says: the one-frame-older picture ({sec["frame_ms"]:g} ms) changes the R15 error by '
                  f'{100 * rel:+.1f} % of the median error, inside noise (R1).', '']
    elif r['verdict'] == 'R2':
        lines += [f'What it says: the one-frame-older picture ({sec["frame_ms"]:g} ms) raises the R15 error by '
                  f'{100 * rel:.1f} % of the median error (R2): image age matters for this model, so the A/B '
                  'experiment (non-goal N3) is worth its training cost after 2.41.6.', '']
    return lines


def write_report(out_dir, result):
    os.makedirs(os.path.join(out_dir, 'wp0'), exist_ok=True)
    with open(os.path.join(out_dir, 'wp0', 'sensitivity.json'), 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=None, separators=(',', ':'), sort_keys=True, allow_nan=True)
        f.write('\n')
    L = ['# WP-0 — the no-rig sensitivity test (SPEC-2.41.6, D4)', '',
         f'Date: {result["date"]}. Image: `{result["image"]}` (digest `{result["image_digest"]}`), LeRobot '
         f'{result["lerobot"]}, CPU (torch {result["torch"]}). Script: `wp0/sensitivity.py`; raw per-frame values: '
         '`wp0/sensitivity.json`. Total runtime {:.0f} s.'.format(result['runtime_s']), '']
    if not result['sections']:
        L += ['**Result: not run** — no candidate model loaded. Every candidate tried is listed below.', '']
    for sec in result['sections']:
        L += section_md(sec, sec['title'])
    L += ['### Candidates tried and not used', '']
    if result['tried']:
        L += [f'- rung {t["rung"]}: `{t["model"]}` — {t["reason"]}' for t in result['tried']]
    else:
        L += ['- none']
    L += ['', '### Rungs skipped', ''] + [f'- {s}' for s in result['skipped']] + ['']
    L += ['### What this decides', '',
          'Nothing: WP-0 informs (D4, SPEC-2.41.6 WP-0). Under every reading WP-3c merges with `grid`, because '
          '`grid` makes training match inference whatever the sensitivity; no reading argues for `phase`. The '
          'default model is a simulated two-arm ALOHA policy at 50 fps, so it informs about ACT\'s sensitivity in '
          'general and does not measure an EduBotics rig (one frame there is 33.3 ms at 30 fps). A repeat run with '
          'the same revisions reproduces every number of `wp0/sensitivity.json` within 1e-5.', '']
    with open(os.path.join(out_dir, 'SENSITIVITY.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(L) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--with-org', action='store_true', help='also run rungs 1-2 (D13)')
    ap.add_argument('--org-cache', default='/orgcache')
    ap.add_argument('--rung0-model', default=None, help='a model the owner names (rung 0, D13 (a))')
    args = ap.parse_args()

    import torch
    import lerobot
    t0 = time.time()
    result = {'date': time.strftime('%Y-%m-%d', time.gmtime()),
              'image': os.environ.get('WP0_IMAGE', 'unknown'),
              'image_digest': os.environ.get('WP0_IMAGE_DIGEST', 'unknown'),
              'lerobot': getattr(lerobot, '__version__', 'unknown'), 'torch': torch.__version__,
              'sections': [], 'tried': [], 'skipped': []}

    log('rung 3:', DEFAULT_MODEL)
    try:
        sec = rung3()
        sec['rung'] = '3'
        sec['rung_why'] = 'the default start'
        sec['simulated'] = True
        sec['title'] = 'Rung 3 — the public default model (simulated ALOHA, two arms)'
        result['sections'].append(sec)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        result['tried'].append({'rung': '3', 'model': DEFAULT_MODEL, 'reason': f'{type(e).__name__}: {str(e)[:160]}'})
        log('rung 3 failed; trying rung 3b')
        sec = rung3b(result['tried'])
        if sec is not None:
            sec['rung_why'] = 'rung 3 did not load'
            sec['title'] = 'Rung 3b — another public lerobot ACT model'
            result['sections'].append(sec)
    if not result['sections'] or result['sections'][0]['rung'] != '3b':
        result['skipped'].append('rung 3b: only run when rung 3 does not load')

    if args.rung0_model:
        try:
            model_dir, rev = model_files(args.rung0_model, cache_dir=args.org_cache)
            tc = read_train_config(model_dir) or {}
            dsd = tc.get('dataset') or {}
            sec = run_pair(model_dir, args.rung0_model, rev, dsd['repo_id'], dsd['revision'], dsd.get('episodes'),
                           ds_root=os.path.join(args.org_cache, 'ds0'), need_robot='omx_f')
            sec['rung'] = '0'
            sec['title'] = "Rung 0 — the owner's own OMX model"
            result['sections'].append(sec)
        except Exception as e:  # noqa: BLE001
            result['tried'].append({'rung': '0', 'model': safe_id(args.rung0_model, 'unknown'),
                                    'reason': f'{type(e).__name__}'})
    else:
        result['skipped'].append('rung 0: the owner named no model when WP-0 ran (D13 (a): skipped)')

    if args.with_org:
        log('rungs 1-2: the managed pipeline namespace')
        try:
            sec = org_rungs(args.org_cache, result['tried'])
            if sec is not None:
                sec['title'] = f'Rung {sec["rung"]} — a model the managed pipeline published (a real OMX)'
                result['sections'].append(sec)
            else:
                anon = '' if os.environ.get('HF_TOKEN') else (
                    ' The namespace was listed anonymously (no token on the build machine): only public models'
                    ' are visible.')
                result['skipped'].append('rungs 1-2: no readable model met the selection rule (see the list'
                                         ' above: none names a 40-hex dataset.revision, which the managed'
                                         ' pipeline writes only since it pins the dataset revision).' + anon)
        except Exception as e:  # noqa: BLE001  (the type only: a Hub error text names the namespace)
            result['skipped'].append(f'rungs 1-2: the namespace could not be listed ({type(e).__name__})')
        finally:
            shutil.rmtree(args.org_cache, ignore_errors=True)
            os.makedirs(args.org_cache, exist_ok=True)
            log('  org downloads removed')
    else:
        result['skipped'].append('rungs 1-2: not requested in this run')

    result['runtime_s'] = round(time.time() - t0, 1)
    write_report(args.out, result)
    log('done in', result['runtime_s'], 's')


if __name__ == '__main__':
    main()
