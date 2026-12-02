"""Inputs for the execution simulation, mapped onto the V1's joint space (ticks).

* SO-100 demonstrations (`lerobot/svla_so100_pickplace`, `…_stacking`, v3.0, degrees, 30 fps): the leader
  reading (action) of five arm joints, shifted so each joint's dataset median sits at the V1 HOME
  (0, 0.64, 0.64, 0, 0) and clamped 0.15 rad inside the V1's EEPROM windows.  Same servo family (STS3215),
  same tick scale (4096/turn), so velocities and accelerations carry over unchanged.
* ACT chunks (`act_chunks.npz`, lerobot/act_aloha_sim_transfer_cube_human on its own dataset): the left and the
  right arm each give one 5-joint V1 stream (waist, shoulder, elbow, wrist_angle, wrist_rotate; forearm_roll
  dropped), radians 1:1, the 50 fps rows played at 30 Hz (motion slowed to 0.6x), shifted to HOME like above.
"""
import json

import numpy as np
import pyarrow.parquet as pq

TICK = 2 * np.pi / 4096.0
FPS = 30.0
HOME = np.array([0.0, 0.64, 0.64, 0.0, 0.0])
WIN_TICKS = np.array([[1024, 3072], [2048, 4095], [2048, 4095], [796, 3300], [1024, 3072]])   # sign +1
WIN_RAD = (WIN_TICKS - 2048) * TICK
MARGIN = 0.15


def rad2tick(q):
    return 2048.0 + np.asarray(q) / TICK


def tick2rad(t):
    return (np.asarray(t) - 2048.0) * TICK


def _to_v1(q_rad, med):
    q = HOME + (q_rad - med)
    lo = WIN_RAD[:, 0] + MARGIN
    hi = WIN_RAD[:, 1] - MARGIN
    return np.clip(q, lo, hi)


def so100_episodes(parquet, eps=None):
    t = pq.read_table(parquet).to_pydict()
    a = np.deg2rad(np.array(t['action'])[:, :5])
    s = np.deg2rad(np.array(t['observation.state'])[:, :5])
    ep = np.array(t['episode_index'])
    med = np.median(a, axis=0)
    out = []
    for e in (np.unique(ep) if eps is None else eps):
        m = ep == e
        out.append({'name': f'so100:{e}', 'action': rad2tick(_to_v1(a[m], med)),
                    'state': rad2tick(_to_v1(s[m], med))})
    return out


def act_streams(npz_path):
    z = np.load(npz_path)
    meta = json.loads(str(z['meta']))
    out = []
    sel = {'left': [0, 1, 2, 4, 5], 'right': [7, 8, 9, 11, 12]}
    allacts = np.concatenate([z[f'ep{e}_actions'] for e in meta['episodes']])
    for side, idx in sel.items():
        med = np.median(allacts[:, idx], axis=0)
        for e in meta['episodes']:
            ch = z[f'ep{e}_chunks'][:, :, idx]                       # (K, 100, 5)
            acts = z[f'ep{e}_actions'][:, idx]
            out.append({'name': f'act:{side}:{e}', 'chunks': rad2tick(_to_v1(ch, med)),
                        'action': rad2tick(_to_v1(acts, med)), 'ks': z[f'ep{e}_ks']})
    return out, meta
