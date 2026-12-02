#!/usr/bin/env python3
"""Real ACT action chunks for the execution simulation (runs inside the released server image, CPU, LeRobot 0.5.1).

The model is loaded exactly as Cloud-Inferenz loads one (``chunk_engine.ChunkEngine.load(dir, 'cpu')``, the
checkout's module) and queried on the dataset's own recorded observations at EVERY frame k of a few episodes:
an open-loop replay (the arm is not simulated in the scene), so consecutive chunks are the model's real answers to
real successive observations, which is what decides the chunk-boundary discontinuities.

    docker run --rm --platform linux/arm64 -v "$PWD":/w:ro -v <out>:/out -v <scratch hf cache>:/root/.cache/huggingface \
      -e HF_HUB_DISABLE_TELEMETRY=1 --entrypoint /bin/bash ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2 \
      -c 'python3 /w/docs/plans/2026-12-02-smooth-motion/sim/act_chunks.py /out/act_chunks.npz'
"""
import json
import os
import sys
import time

import numpy as np

CHECKOUT = '/w'
sys.path.insert(0, os.path.join(CHECKOUT, 'physical_ai_tools/physical_ai_server/physical_ai_server/inference'))
import chunk_engine as CE  # noqa: E402

MODEL = 'lerobot/act_aloha_sim_transfer_cube_human'
EPISODES = [0, 1, 2, 3]
STRIDE = 1


def main():
    out = sys.argv[1]
    import torch
    from huggingface_hub import HfApi, snapshot_download
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    torch.manual_seed(0)
    api = HfApi()
    rev = api.model_info(MODEL).sha
    mdir = snapshot_download(MODEL, revision=rev)
    eng = CE.ChunkEngine.load(mdir, 'cpu')
    summ = eng.summary
    tc = json.load(open(os.path.join(mdir, 'train_config.json')))
    ds_id = tc['dataset']['repo_id']
    ds_rev = [t.target_commit for t in api.list_repo_refs(ds_id, repo_type='dataset').tags if t.name == 'v3.0'][0]
    ds = LeRobotDataset(ds_id, revision=ds_rev)
    eps = ds.meta.episodes
    frm = {int(eps[i]['episode_index']): (int(eps[i]['dataset_from_index']), int(eps[i]['length']))
           for i in range(len(eps))}
    cams = summ['expected_cameras']
    hf = ds.hf_dataset
    acts = np.asarray(hf.data.column('action').to_pylist(), dtype=np.float32)
    states = np.asarray(hf.data.column('observation.state').to_pylist(), dtype=np.float32)
    res = {'model': f'{MODEL}@{rev}', 'dataset': f'{ds_id}@{ds_rev}', 'fps': float(ds.meta.fps),
           'chunk_size': summ['chunk_size'], 'episodes': EPISODES}
    arrays = {}
    t0 = time.time()
    for e in EPISODES:
        start, L = frm[e]
        ks = list(range(0, L - 1, STRIDE))
        ch = np.zeros((len(ks), summ['chunk_size'], summ['action_dim']), np.float32)
        for i, k in enumerate(ks):
            item = ds[start + k]
            imgs = {c: np.round(item[f'observation.images.{c}'].numpy() * 255.0).astype(np.uint8).transpose(1, 2, 0)
                    for c in cams}
            st = item['observation.state'].numpy().astype(np.float32)
            ch[i], _ = eng.chunk(imgs, st, summ['chunk_size'])
        arrays[f'ep{e}_chunks'] = ch
        arrays[f'ep{e}_ks'] = np.array(ks)
        arrays[f'ep{e}_actions'] = acts[start:start + L]
        arrays[f'ep{e}_states'] = states[start:start + L]
        print(f'episode {e}: {len(ks)} chunks, {time.time() - t0:.0f} s', file=sys.stderr, flush=True)
    np.savez_compressed(out, meta=json.dumps(res), **arrays)
    print(json.dumps(res))


if __name__ == '__main__':
    main()
