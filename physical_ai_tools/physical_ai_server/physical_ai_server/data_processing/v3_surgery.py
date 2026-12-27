#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Lossless episode-level assembly of LeRobot v3.0 datasets (Daten 2.0, spec §D1).

Delete, split, merge and „Beide behalten" are ONE primitive, :func:`assemble`:
an output that holds exactly the given ``(Source, episode)`` parts, built by
STREAM COPY at episode boundaries — data rows copied verbatim (three index
columns renumbered), video packets cut out in decode order and re-muxed without
a re-encode. Proven bit-exact against LeRobot's own loader at the train-time
decode tolerance (spec P1–P4, P18–P21).

Safety rules this module enforces before anything is written (R-2, P19): a
dataset is only opened when its ``info.json`` carries exactly LeRobot's default
``data_path``/``video_path`` templates and every feature key matches
``FEATURE_KEY_RE``; every file it will make us open is built from the DEFAULT
templates with integer indices and confined under the dataset root (symlinks
followed) — a path a dataset names itself is never opened. Every output is
written with the default templates.

Only LeRobot's PUBLIC API is used (``LeRobotDatasetMetadata.create /
save_episode_tasks / save_episode / finalize / get_task_index``,
``LeRobotDataset``, ``video_utils.decode_video_frames``), and LeRobot is
imported function-locally, so :func:`cut_episode`, :func:`check_layout`,
:func:`confine` and :class:`Source` import with ``av``/``pyarrow``/``numpy``
only — the Daten sidecar uses them and must not pay LeRobot's import (nor reach
``torch``). The image pins :data:`DEFAULT_DATA_PATH`/:data:`DEFAULT_VIDEO_PATH`
equal to ``lerobot.datasets.utils``'s (the thin Dockerfile's Daten gate).
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import types

import av
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

# R-2: only LeRobot 0.5.1's DEFAULT templates are accepted and every output is
# written with them. The Dockerfile's Daten gate asserts equality in the image.
DEFAULT_DATA_PATH = 'data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet'
DEFAULT_VIDEO_PATH = 'videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4'
# = daten/contract.py FEATURE_KEY_RE / MAX_INDEX (lockstep-tested).
FEATURE_KEY_RE = re.compile(r'^[A-Za-z0-9._-]+$')
MAX_INDEX = 10 ** 6
TASKS_PATH = 'meta/tasks.parquet'
INFO_PATH = 'meta/info.json'
STATS_PATH = 'meta/stats.json'
EPISODES_DIR = 'meta/episodes'
# Columns a copy renumbers; every OTHER data column is payload and copied verbatim.
INDEX_COLUMNS = ('index', 'episode_index', 'task_index')
# contract.MERGE_CHECKS, in that order.
MERGE_CHECKS = ('version', 'robot', 'fps', 'cameras', 'joints', 'video', 'stats', 'scene_camera',
                'record_rule')
_VIDEO_INFO_KEYS = ('video.codec', 'video.pix_fmt', 'video.height', 'video.width', 'video.fps')
# LeRobot's own defaults for a source info.json that omits a size setting.
_DEFAULT_CHUNKS_SIZE = 1000
_DEFAULT_DATA_FILES_MB = 100
_DEFAULT_VIDEO_FILES_MB = 200
# verify() decodes the first and the last frame of every output episode at this
# tolerance: the train-time FrameTimestampError condition (P1).
DECODE_TOLERANCE_S = 1e-4


def _scene_provenance():
    """``scene_provenance`` (D58, stdlib only): by package name, by file path when
    this module was loaded without its package."""
    try:
        return importlib.import_module('physical_ai_server.scene_provenance')
    except ImportError:
        spec = importlib.util.spec_from_file_location(
            '_edubotics_v3_scene_provenance', str(Path(__file__).resolve().parent.parent / 'scene_provenance.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


scene_provenance = _scene_provenance()


def _record_rule():
    """``record_rule`` (release 2.41.6, stdlib only): by package name, by file
    path when this module was loaded without its package."""
    try:
        return importlib.import_module('physical_ai_server.record_rule')
    except ImportError:
        spec = importlib.util.spec_from_file_location(
            '_edubotics_v3_record_rule', str(Path(__file__).resolve().parent.parent / 'record_rule.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


record_rule = _record_rule()


def _robot_profiles():
    """``robot_profiles`` (stdlib only), like its two siblings above."""
    try:
        return importlib.import_module('physical_ai_server.robot_profiles')
    except ImportError:
        spec = importlib.util.spec_from_file_location(
            '_edubotics_v3_robot_profiles', str(Path(__file__).resolve().parent.parent / 'robot_profiles.py'))
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module                  # its dataclasses look themselves up
        spec.loader.exec_module(module)
        return module


def _platform_compat():
    """``utils/platform_compat`` (stdlib only): by package name, by file path when
    this module was loaded without its package."""
    try:
        return importlib.import_module('physical_ai_server.utils.platform_compat')
    except ImportError:
        spec = importlib.util.spec_from_file_location(
            '_edubotics_v3_platform_compat',
            str(Path(__file__).resolve().parent.parent / 'utils' / 'platform_compat.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


platform_compat = _platform_compat()


def _patiently(operation, *args, **kwargs):
    """Every file of a dataset is opened through this: one that another program holds is
    waited for (``platform_compat.retry_busy``; on POSIX a plain call)."""
    return platform_compat.retry_busy(lambda: operation(*args, **kwargs))


class SurgeryError(RuntimeError):
    """A refusal of the engine. ``code`` is one of ``unsupported``, ``layout``,
    ``unaligned``, ``incompatible``, ``exists``, ``verify_failed``, ``broken``
    (contract.JOB_FAIL_CODES); ``detail`` is English, for the log only."""

    def __init__(self, code, detail=''):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code = code
        self.detail = detail


class NotChecked(RuntimeError):
    """A dataset passed our own checks and LeRobot could not load it. That is no verdict about the dataset, so it is no
    ``SurgeryError``. ``pcs``: it is known to be this PC, for the loader writes a cache of its own (a full disk, a path
    too long). Else nobody knows what it is, and nobody may say so."""

    def __init__(self, error):
        super().__init__(f'{type(error).__name__}: {error}')
        self.pcs = platform_compat.unreadable(error) or not _loads_here()


def _loads_here() -> bool:
    """Does LeRobot's loader take a table of one row on this PC? The folders of its cache have names of one length,
    whatever is in them, so a path too long for a dataset is too long for this one."""
    try:
        from datasets import Dataset                    # function-local (sidecar fence)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            table = Path(folder) / 'one_row.parquet'
            pq.write_table(pa.table({'row': [0]}), table)
            Dataset.from_parquet(str(table))
        return True
    except Exception:  # noqa: BLE001 — whatever it is, no dataset is the reason
        return False


def _parquet_below(folder) -> list:
    return sorted(f for f in platform_compat.files_below(folder) if f.suffix == '.parquet')


def _verdict(error) -> str:
    """What an error of a read says about the dataset. One that kept the file from being
    read says nothing and is raised."""
    if platform_compat.unreadable(error):
        raise error
    return type(error).__name__


def _noop_progress(stage, done, total):
    return None


# ── layout + confinement (R-2) ──────────────────────────────────────────────────

def confine(root, rel):
    """The path ``rel`` under ``root``, symlinks followed and judged; else
    ``SurgeryError('unsupported')`` (P19: a dataset never makes us open a path
    outside itself)."""
    base = Path(root).resolve()
    p = (base / rel).resolve()
    if p != base and base not in p.parents:
        raise SurgeryError('unsupported', 'path outside the dataset')
    return p


def video_keys_of(info) -> list:
    return [k for k, v in (info.get('features') or {}).items()
            if isinstance(v, dict) and v.get('dtype') == 'video']


def check_layout(info, episodes):
    """``info.json`` names LeRobot's default templates, every feature key is
    safe, every chunk/file index of every episode row is an int in
    ``[0, MAX_INDEX)``. Raises ``SurgeryError('unsupported')``."""
    if not isinstance(info, dict) or info.get('data_path') != DEFAULT_DATA_PATH:
        raise SurgeryError('unsupported', 'data_path')
    features = info.get('features')
    if not isinstance(features, dict) or not features:
        raise SurgeryError('unsupported', 'features')
    if not all(isinstance(k, str) and FEATURE_KEY_RE.fullmatch(k) for k in features):
        raise SurgeryError('unsupported', 'feature key')
    videos = video_keys_of(info)
    if videos and info.get('video_path') != DEFAULT_VIDEO_PATH:
        raise SurgeryError('unsupported', 'video_path')
    cols = ['data/chunk_index', 'data/file_index'] + [
        f'videos/{k}/{c}' for k in videos for c in ('chunk_index', 'file_index')]
    for r in episodes:
        for c in cols:
            v = r.get(c)
            if type(v) is not int or not 0 <= v < MAX_INDEX:
                raise SurgeryError('unsupported', c)


def foreign_format(info) -> str:
    """``old_format`` (v2.1) or ``unsupported`` when the engine opens no dataset with this ``info.json``, else ''."""
    if str(info.get('codebase_version', '')).startswith('v2'):
        return 'old_format'
    try:
        check_layout(info, [])
    except SurgeryError:
        return 'unsupported'
    return ''


def read_info(root) -> dict:
    """``meta/info.json`` (confined); raises ``SurgeryError('layout')``."""
    try:
        info = json.loads(_patiently(confine(root, INFO_PATH).read_text, encoding='utf-8'))
    except SurgeryError:
        raise
    except Exception as e:  # noqa: BLE001 — every read error is a layout error (G-15)
        raise SurgeryError('layout', _verdict(e)) from e
    if not isinstance(info, dict):
        raise SurgeryError('layout', 'info.json is not an object')
    return info


def _read_task_table(path) -> dict:
    """``meta/tasks.parquet`` → {task_index: task string}. LeRobot writes it from
    a pandas frame indexed by the task string, which pyarrow returns as the
    column ``task`` (older writers: ``__index_level_0__``); no pandas needed."""
    rows = _patiently(pq.read_table, path).to_pylist()
    out = {}
    for r in rows:
        task = r.get('task', r.get('__index_level_0__'))
        if not isinstance(task, str) or 'task_index' not in r:
            raise SurgeryError('layout', 'tasks.parquet')
        out[int(r['task_index'])] = task
    return out


class Source:
    """One dataset opened for reading: ``info``, the episodes table (sorted,
    contiguous ``0..N-1``), the task table, and confined paths to every file it
    will make us open — all checked before any output exists. Every error is a
    ``SurgeryError``: ``unsupported`` for a layout we refuse to open, ``layout``
    for anything unreadable (a footer-less parquet, a missing key — never a raw
    exception, G-15). ``salvage=True`` (:func:`salvage`) opens what is left of a
    damaged one: an episode file that does not read is skipped and named in
    ``skipped``, episodes may be missing, and what the task table does not say is
    read off the takes. What this PC cannot read just now (``platform_compat.unreadable``) says
    nothing about the dataset: that error goes through, here and in
    :func:`integrity`."""

    def __init__(self, root, *, salvage=False, info=None):
        try:
            self._open(root, salvage, info)
        except SurgeryError:
            raise
        except Exception as e:  # noqa: BLE001 — G-15: production never lets a raw error out
            raise SurgeryError('layout', _verdict(e)) from e

    def _open(self, root, salvage, info):
        self.root = Path(root)
        self.info = read_info(self.root) if info is None else info
        base = self.root.resolve()
        ep_dir = confine(self.root, EPISODES_DIR)
        files = _parquet_below(ep_dir)
        if not files:
            raise SurgeryError('layout', 'no meta/episodes')
        rows = []
        self.skipped = []
        for f in files:
            rel = f.relative_to(base)
            path = confine(self.root, rel)            # a symlink out of the dataset refuses, never skips
            try:
                table = _patiently(pq.read_table, path)
            except Exception as e:  # noqa: BLE001 — a footer-less file: skipped only when salvaging
                _verdict(e)                           # the PC's trouble: its episodes would be lost
                if not salvage:
                    raise
                self.skipped.append(rel.as_posix())
                continue
            rows.extend(table.to_pylist())
        rows.sort(key=lambda r: r['episode_index'])
        if not salvage and [r['episode_index'] for r in rows] != list(range(len(rows))):
            raise SurgeryError('layout', 'episode indices not contiguous')
        check_layout(self.info, rows)
        self.episodes = rows
        self.video_keys = video_keys_of(self.info)
        self._data_cache = {}
        try:
            self.task_by_index = _read_task_table(confine(self.root, TASKS_PATH))
        except Exception as e:  # noqa: BLE001 — a torn one, G-15
            _verdict(e)
            if not salvage:
                raise
            self.task_by_index = {}
        if salvage:                                     # a torn table, or one of before the last take
            self.task_by_index = {**self._tasks_of_the_takes(), **self.task_by_index}
        # R-2: every file this dataset will make us open is confined NOW (a
        # symlink to outside the dataset is refused here, not mid-write).
        for ep in range(len(rows)):
            self.data_file(ep)
            for k in self.video_keys:
                self.video_file(ep, k)

    def _tasks_of_the_takes(self) -> dict:
        """The task table once more: a take's row has the text of its task, its data rows the number."""
        out = {}
        for ep in range(len(self.episodes)):
            try:
                numbers = set(self.data_rows(ep)['task_index'].to_pylist())
            except SurgeryError:
                continue
            if len(numbers) == 1 and self.task_of(ep):
                out.setdefault(numbers.pop(), self.task_of(ep))
        return out

    @property
    def fps(self):
        return self.info.get('fps')

    def data_file(self, ep):
        r = self.episodes[ep]
        return confine(self.root, DEFAULT_DATA_PATH.format(
            chunk_index=r['data/chunk_index'], file_index=r['data/file_index']))

    def video_file(self, ep, key):
        r = self.episodes[ep]
        return confine(self.root, DEFAULT_VIDEO_PATH.format(
            video_key=key, chunk_index=r[f'videos/{key}/chunk_index'],
            file_index=r[f'videos/{key}/file_index']))

    def data_rows(self, ep) -> pa.Table:
        """The rows of episode ``ep`` (its data file read once, lazily)."""
        r = self.episodes[ep]
        key = (r['data/chunk_index'], r['data/file_index'])
        t = self._data_cache.get(key)
        if t is None:
            try:
                t = _patiently(pq.read_table, self.data_file(ep))
            except SurgeryError:
                raise
            except Exception as e:  # noqa: BLE001 — G-15: a footer-less / unreadable data file
                raise SurgeryError('layout', _verdict(e)) from e
            self._data_cache[key] = t
        try:
            return t.filter(pc.equal(t['episode_index'], r['episode_index']))
        except Exception as e:  # noqa: BLE001 — a data file without episode_index
            raise SurgeryError('layout', type(e).__name__) from e

    def stats(self, ep) -> dict:
        """``{feature: {stat: np.array}}`` from the per-episode ``stats/<feature>/<stat>`` columns."""
        out = {}
        for col, val in self.episodes[ep].items():
            if not col.startswith('stats/'):
                continue
            if col.count('/') != 2:
                # feature names contain dots, never slashes: stats/<feature>/<stat>
                raise SurgeryError('layout', f'unexpected stats column {col}')
            _, feat, stat = col.split('/', 2)
            # LeRobot 0.5.1 wrote a whole number's least and greatest as whole numbers, 0.6.1 writes them as decimals, and one
            # table takes one kind
            out.setdefault(feat, {})[stat] = np.array(val, dtype=None if stat == 'count' else np.float64)
        return out

    def task_of(self, ep) -> str:
        tasks = self.episodes[ep].get('tasks') or []
        return tasks[0] if tasks else ''


def tasks_of(src, ep) -> tuple:
    """The texts take ``ep`` is trained with: the episode's own, and that of every frame."""
    return src.episodes[ep]['tasks'], [src.task_by_index.get(i) for i in src.data_rows(ep)['task_index'].to_pylist()]


def has_its_files(root) -> bool:
    """Is every file there that the dataset's own tables name, and a row for every take it counts? A folder somebody began
    to remove has lost some, or a table. Only names are looked at: 60 ms for 100 takes, whatever the videos weigh."""
    try:
        src = Source(root)
    except SurgeryError:
        return False
    return len(src.episodes) == src.info.get('total_episodes') and confine(src.root, STATS_PATH).is_file() and all(
        path.is_file() for ep in range(len(src.episodes))
        for path in (src.data_file(ep), *(src.video_file(ep, k) for k in src.video_keys)))


# ── compatibility (merge, „Beide behalten") ─────────────────────────────────────

def _comparable_features(info):
    f = {}
    for k, v in (info.get('features') or {}).items():
        f[k] = {'dtype': v.get('dtype'), 'shape': list(v.get('shape') or []), 'names': v.get('names')}
        if v.get('dtype') == 'video':
            vi = v.get('info') or {}
            f[k]['video'] = {x: vi.get(x) for x in _VIDEO_INFO_KEYS}
    return f


def stat_names(src) -> dict:
    """``{feature: sorted stat names}`` from the per-episode stats columns."""
    out = {}
    for col in (src.episodes[0] if src.episodes else {}):
        if col.startswith('stats/') and col.count('/') == 2:
            _, feat, stat = col.split('/', 2)
            out.setdefault(feat, set()).add(stat)
    return {k: sorted(v) for k, v in out.items()}


def check_compatible(sources) -> list:
    """``[(ok, check_id)]`` with exactly ``MERGE_CHECKS``' ids, in that order.
    ``stats``: the per-episode statistics carry the same names per feature — a
    LeRobot that writes no quantiles ``q01…q99`` cannot be merged with one that
    does (LeRobot's own metadata writer would crash, P21). ``scene_camera``
    (D58): two or more sources must all have a readable scene-camera profile,
    the same one; ONE source (a delete, a split) is never refused for its stamp,
    whatever it says; since 2.41.14 two ``tower_v1`` sources whose stamps name
    two known, different framings (``scene_provenance.framing_of`` of their
    ``profile_id``: another recorded window) fail it too, an unknown or null id
    never. ``record_rule`` (2.41.6, D3): the same for the record-rule stamp (no
    stamp = ``phase``)."""
    a = sources[0]
    fa = _comparable_features(a.info)

    def vids(f):
        return {k: v['video'] for k, v in f.items() if 'video' in v}

    def joints(f):
        return {k: v for k, v in f.items() if 'video' not in v}

    fs = [_comparable_features(s.info) for s in sources]
    several = sources if len(sources) > 1 else []
    scenes = [_patiently(scene_provenance.dataset_profile, s.root, platform_compat.unreadable) for s in several]
    framings = {scene_provenance.framing_of(_patiently(
        scene_provenance.dataset_profile_id, s.root, platform_compat.unreadable)) for s in several} - {None}
    rules = [_patiently(record_rule.dataset_rule, s.root, platform_compat.unreadable) for s in several]
    return [
        (all(str(s.info.get('codebase_version', '')).startswith('v3') for s in sources), 'version'),
        (all(s.info.get('robot_type') == a.info.get('robot_type') for s in sources), 'robot'),
        (all(s.info.get('fps') == a.info.get('fps') for s in sources), 'fps'),
        (all(set(vids(f)) == set(vids(fa)) for f in fs), 'cameras'),
        (all(joints(f) == joints(fa) for f in fs), 'joints'),
        (all(vids(f) == vids(fa) for f in fs), 'video'),
        (all(stat_names(s) == stat_names(a) for s in sources), 'stats'),
        (None not in scenes and len(set(scenes)) <= 1 and len(framings) <= 1, 'scene_camera'),
        (None not in rules and len(set(rules)) <= 1, 'record_rule'),
    ]


# ── the ONE cutter (R-23) ───────────────────────────────────────────────────────

def _pictures(container, stream):
    """The packets that are pictures, in DECODE order. A file that ends inside one gives half of it, marked: that is
    none, and nothing comes after it."""
    for pkt in container.demux(stream):
        if pkt.is_corrupt:
            return
        if pkt.size and pkt.dts is not None and pkt.pts is not None:
            yield pkt


def cut_episode(container, stream, from_ts, to_ts, length):
    """The packets of one episode, in DECODE order, by stream copy.

    From the keyframe whose pts is the episode's first frame up to (excluding) the
    first packet at or after the episode's end, or EOF. What is behind the end is
    never asked for anything: a neighbour's damaged first packet is no keyframe any
    more. Refuses (``SurgeryError('unaligned')``) unless there are exactly
    ``length`` packets with distinct pts in ``[from_pts, to_pts)``: trailing
    B-frames of an unaligned source come behind that end in decode order, and are
    then missing (P20). Returns ``(packets, from_pts, to_pts)``."""
    tb = stream.time_base
    from_pts = round(from_ts / tb)
    to_pts = round(to_ts / tb)
    container.seek(from_pts, stream=stream, backward=True, any_frame=False)
    pkts = []
    for pkt in _pictures(container, stream):
        if not pkts:
            if pkt.pts > from_pts and pkt.is_keyframe:
                break                      # passed the start without a keyframe on it
            if pkt.pts != from_pts or not pkt.is_keyframe:
                continue
        elif pkt.pts >= to_pts:
            break
        pkts.append(pkt)
    pts = {p.pts for p in pkts}
    if not pkts or min(pts) < from_pts or len(pts) != len(pkts) or len(pts) != length:
        raise SurgeryError('unaligned', f'{len(pkts)} packets for {length} frames')
    return pkts, from_pts, to_pts


def cut_episode_file(path, from_ts, to_ts, length):
    """:func:`cut_episode` on a file: ``(payload bytes per packet, relative pts,
    stream template info)``. The container is always closed."""
    c = _patiently(av.open, str(path))
    try:
        s = c.streams.video[0]
        pkts, a, _ = cut_episode(c, s, from_ts, to_ts, length)
        return [bytes(p) for p in pkts], [p.pts - a for p in pkts]
    finally:
        c.close()


def write_clip(src_path, from_ts, to_ts, length, out_path):
    """One episode's clip by stream copy into a faststart MP4 at ``out_path``
    (the sidecar's player clips: a clip starts at 0 and ENDS at the episode
    end). Raises ``SurgeryError('unaligned')`` exactly when the engine would."""
    cin = _patiently(av.open, str(src_path))
    try:
        s = cin.streams.video[0]
        pkts, a, _ = cut_episode(cin, s, from_ts, to_ts, length)
        out = av.open(str(out_path), 'w', format='mp4', options={'movflags': 'faststart'})
        try:
            os_ = out.add_stream_from_template(template=s, opaque=True)
            os_.time_base = s.time_base
            for p in pkts:
                p.pts -= a
                p.dts -= a
                p.stream = os_
                out.mux(p)
        finally:
            out.close()
        return len(pkts)
    finally:
        cin.close()


class _VideoOut:
    """One camera's output video files, rolled like LeRobot's writer."""

    def __init__(self, out_root, key, size_limit_mb, chunks_size):
        self.out_root, self.key = Path(out_root), key
        self.limit = float(size_limit_mb) * 1024 * 1024
        self.chunks_size = int(chunks_size)
        self.chunk, self.file = 0, -1
        self.container = None
        self.stream = None
        self.extradata = None
        self.tb = None
        self.offset = 0          # next pts (in tb) in the current file
        self.bytes = 0

    def _path(self):
        return self.out_root / DEFAULT_VIDEO_PATH.format(
            video_key=self.key, chunk_index=self.chunk, file_index=self.file)

    def _roll(self, in_stream):
        self.close()
        self.file += 1
        if self.file >= self.chunks_size:
            self.chunk, self.file = self.chunk + 1, 0
        p = self._path()
        p.parent.mkdir(parents=True, exist_ok=True)
        self.container = av.open(str(p), 'w', options={'movflags': 'faststart'})
        self.stream = self.container.add_stream_from_template(template=in_stream, opaque=True)
        self.stream.time_base = in_stream.time_base
        self.extradata = bytes(in_stream.codec_context.extradata or b'')
        self.tb = in_stream.time_base
        self.offset = 0
        self.bytes = 0

    def append_episode(self, src_path, from_ts, to_ts, length):
        cin = _patiently(av.open, str(src_path))
        try:
            s = cin.streams.video[0]
            tb = s.time_base
            pkts, from_pts, to_pts = cut_episode(cin, s, from_ts, to_ts, length)
            size = sum(p.size for p in pkts)
            if (self.container is None or bytes(s.codec_context.extradata or b'') != self.extradata
                    or tb != self.tb or (self.bytes and self.bytes + size >= self.limit)):
                self._roll(s)
            out_from = self.offset
            shift = out_from - from_pts
            for pkt in pkts:
                pkt.pts += shift
                pkt.dts += shift
                pkt.stream = self.stream
                self.container.mux(pkt)
            self.bytes += size
            dur_pts = to_pts - from_pts
            self.offset = out_from + dur_pts
            return {
                f'videos/{self.key}/chunk_index': self.chunk,
                f'videos/{self.key}/file_index': self.file,
                f'videos/{self.key}/from_timestamp': float(out_from * tb),
                f'videos/{self.key}/to_timestamp': float((out_from + dur_pts) * tb),
            }, len(pkts)
        finally:
            cin.close()

    def close(self):
        if self.container is not None:
            self.container.close()
            self.container = None


def _setting(info, key, default):
    value = info.get(key)
    return default if value is None else value


def assemble(out_root, parts, repo_id, *, progress=None) -> dict:
    """Build a NEW dataset at ``out_root`` holding exactly ``parts`` — the ordered
    list of ``(Source, source_episode_index)`` — by stream copy. The output must
    not exist. Compatibility is checked first (``incompatible``); the settings
    (fps, features, chunk and file sizes) are the first source's. Progress:
    ``progress('copy', k, n)`` per output episode."""
    progress = progress or _noop_progress
    t0 = time.time()
    out_root = Path(out_root)
    if out_root.exists():
        raise SurgeryError('exists')
    if not parts:
        raise SurgeryError('layout', 'nothing to assemble')
    srcs = list({id(s): s for s, _ in parts}.values())
    bad = [c for ok, c in check_compatible(srcs) if not ok]
    if bad:
        raise SurgeryError('incompatible', ','.join(bad))
    from physical_ai_server.data_processing import save_journal                           # function-local (sidecar fence)
    from physical_ai_server.data_processing.lerobot_local import LeRobotDatasetMetadata
    first = srcs[0].info
    chunks_size = int(_setting(first, 'chunks_size', _DEFAULT_CHUNKS_SIZE))
    data_mb = _setting(first, 'data_files_size_in_mb', _DEFAULT_DATA_FILES_MB)
    video_mb = _setting(first, 'video_files_size_in_mb', _DEFAULT_VIDEO_FILES_MB)
    meta = LeRobotDatasetMetadata.create(
        repo_id=repo_id, fps=first['fps'], features=dict(first['features']),
        robot_type=first.get('robot_type'), root=out_root, use_videos=bool(srcs[0].video_keys),
        chunks_size=first.get('chunks_size'), data_files_size_in_mb=first.get('data_files_size_in_mb'),
        video_files_size_in_mb=first.get('video_files_size_in_mb'))
    try:
        frames, packets = _fill(out_root, parts, srcs, meta, data_mb, video_mb, chunks_size, progress)
    except BaseException:
        # Else it writes its episode table once more when Python frees it, behind the removal of a build that failed.
        save_journal.let_go(types.SimpleNamespace(root=out_root, meta=meta, finalize=meta.finalize))
        raise
    return {'episodes': len(parts), 'frames': frames, 'packets': packets, 'secs': round(time.time() - t0, 3)}


def _fill(out_root, parts, srcs, meta, data_mb, video_mb, chunks_size, progress) -> tuple:
    """``assemble``'s copy into the dataset ``meta`` has just made: ``(frames, packets)``."""
    # tasks, in first-seen order
    seen = []
    for s, ep in parts:
        for t in s.episodes[ep]['tasks']:
            if t not in seen:
                seen.append(t)
    meta.save_episode_tasks(seen)
    vouts = {k: _VideoOut(out_root, k, video_mb, chunks_size) for k in srcs[0].video_keys}
    data_writer = data_schema = data_fh = None
    data_chunk, data_file = 0, -1
    data_limit = float(data_mb) * 1024 * 1024
    global_index = 0
    packets = 0
    total = len(parts)
    try:
        for new_ep, (s, ep) in enumerate(parts):
            rec = s.episodes[ep]
            length = int(rec['length'])
            # ---- data rows: three index columns renumbered, the payload verbatim
            check_order(s, ep)
            t = s.data_rows(ep)
            if t.num_rows != length:
                raise SurgeryError('layout', 'data rows != length')
            new_ti = [meta.get_task_index(s.task_by_index[i]) for i in t['task_index'].to_pylist()]
            for col, values in (('episode_index', [new_ep] * length),
                                ('index', range(global_index, global_index + length)),
                                ('task_index', new_ti)):
                i = t.schema.get_field_index(col)
                t = t.set_column(i, t.schema.field(col), pa.array(values, type=t.schema.field(col).type))
            if data_writer is None or data_fh.tell() >= data_limit:     # G-15: roll the data file like LeRobot
                if data_writer is not None:
                    data_writer.close()
                    data_fh.close()
                data_file += 1
                if data_file >= chunks_size:
                    data_chunk, data_file = data_chunk + 1, 0
                if data_schema is None:
                    data_schema = t.schema
                p = out_root / DEFAULT_DATA_PATH.format(chunk_index=data_chunk, file_index=data_file)
                p.parent.mkdir(parents=True, exist_ok=True)
                data_fh = open(p, 'wb')
                data_writer = pq.ParquetWriter(data_fh, schema=data_schema, compression='snappy',
                                               use_dictionary=True)
            # F-7: a source's column order may differ from the first source's
            data_writer.write_table(t.select(data_schema.names).cast(data_schema))
            ep_meta = {'data/chunk_index': data_chunk, 'data/file_index': data_file,
                       'dataset_from_index': global_index, 'dataset_to_index': global_index + length}
            global_index += length
            # ---- videos: the episode's packets, cut in decode order
            for k, vo in vouts.items():
                vm, n = vo.append_episode(s.video_file(ep, k), rec[f'videos/{k}/from_timestamp'],
                                          rec[f'videos/{k}/to_timestamp'], length)
                if n != length:
                    raise SurgeryError('unaligned', f'{k}: {n} packets for {length} frames')
                packets += n
                ep_meta.update(vm)
            meta.save_episode(new_ep, length, list(rec['tasks']), s.stats(ep), ep_meta)
            progress('copy', new_ep + 1, total)
    finally:
        if data_writer is not None:
            data_writer.close()
            data_fh.close()
        for vo in vouts.values():
            vo.close()
    meta.finalize()
    return global_index, packets


# ── identity, verification, integrity ──────────────────────────────────────────

def _episode_digest(path, from_ts, to_ts, length):
    """(sha256 of the payload bytes, packet count, sha256 of the relative pts)."""
    payloads, rel = cut_episode_file(path, from_ts, to_ts, length)
    h = hashlib.sha256()
    for b in payloads:
        h.update(b)
    return h.hexdigest(), len(payloads), hashlib.sha256(json.dumps(rel).encode()).hexdigest()


def _col_digest(table, cols):
    h = hashlib.sha256()
    for c in cols:
        h.update(c.encode())
        h.update(json.dumps(table[c].to_pylist()).encode())
    return h.hexdigest()


def payload_columns(table) -> list:
    return sorted(c for c in table.column_names if c not in INDEX_COLUMNS)


def _rows_identity(src, ep) -> str:
    t = src.data_rows(ep)
    return _col_digest(t, payload_columns(t))


def episode_identity(src, ep) -> str:
    """„Beide behalten"'s episode identity (G-16, audit m1): sha256 over the
    data-row payload (every column but the three index columns, by sorted name)
    AND, per camera by sorted key, the episode's packet bytes and relative pts.
    Two takes with bit-identical joint rows but different video (a still arm)
    are two episodes; the same take is the same id in every copy (assemble
    copies rows and packets verbatim). ``SurgeryError('unaligned')`` for an
    episode the cutter refuses."""
    h = hashlib.sha256(_rows_identity(src, ep).encode())
    r = src.episodes[ep]
    for k in sorted(src.video_keys):
        d, _, rel = _episode_digest(src.video_file(ep, k), r[f'videos/{k}/from_timestamp'],
                                    r[f'videos/{k}/to_timestamp'], int(r['length']))
        h.update(f'\0{k}\0{d}\0{rel}'.encode())
    return h.hexdigest()


class Takes:
    """The takes of a dataset, to ask whether it has one of another's: the same one, rows and pictures
    (:func:`episode_identity`), never a likeness. The rows are compared first, and the pictures are read only where those
    agree, as a still arm's do: two datasets without a common take cost their rows alone, whatever the videos weigh. A take
    whose files are gone is none."""

    def __init__(self, src):
        self.src, self.rows, self._at, self._identity = src, {}, {}, {}
        for ep in range(len(src.episodes)):
            try:
                self.rows[ep] = _rows_identity(src, ep)
            except SurgeryError:
                continue
            self._at.setdefault(self.rows[ep], []).append(ep)

    def _whole(self, ep):
        if ep not in self._identity:
            try:
                self._identity[ep] = episode_identity(self.src, ep)
            except Exception as e:  # noqa: BLE001 — a torn or a missing video
                _verdict(e)
                self._identity[ep] = None
        return self._identity[ep]

    def where(self, other, ep) -> list:
        """The episodes that are ``other``'s take ``ep``."""
        same = self._at.get(other.rows.get(ep), ())
        return [mine for mine in same if self._whole(mine) and self._whole(mine) == other._whole(ep)]

    def holds_all(self, other) -> bool:
        return all(self.where(other, ep) for ep in other.rows)


def takes_of(root):
    """:class:`Takes` of what a folder still has, None when nothing in it can be known."""
    try:
        takes = Takes(Source(root, salvage=True))
    except SurgeryError:
        return None
    return takes if takes.rows else None


def _stats_equal(a, b):
    if set(a) != set(b):
        return False
    for feat in a:
        if set(a[feat]) != set(b[feat]):
            return False
        for st in a[feat]:
            x, y = np.asarray(a[feat][st]), np.asarray(b[feat][st])
            if x.shape != y.shape or not np.array_equal(x, y, equal_nan=x.dtype.kind == 'f'):
                return False
    return True


def _physical_index(root) -> list:
    """The ``index`` column of every data file in (chunk, file) order."""
    phys = []
    for f in _parquet_below(Path(root) / 'data'):
        phys += _patiently(pq.read_table, f, columns=['index'])['index'].to_pylist()
    return phys


def check_totals(src) -> None:
    if src.info.get('total_episodes') != len(src.episodes):
        raise SurgeryError('broken', 'total_episodes')
    if src.info.get('total_frames') != sum(int(r['length']) for r in src.episodes):
        raise SurgeryError('broken', 'total_frames')


def check_stats(src, *, exactly=False) -> None:
    """``meta/stats.json``, by which a training normalises: an object with an entry for every feature the episodes have
    statistics of; LeRobot takes a dataset without the file. ``exactly``: they are the statistics of these episodes and no
    others, for LeRobot adds up how many values each was made of."""
    path = confine(src.root, STATS_PATH)
    if not path.exists() and not exactly:
        return
    stats = json.loads(_patiently(path.read_text, encoding='utf-8')) if path.exists() else None
    for feature, names in stat_names(src).items():
        if not isinstance(stats, dict) or not isinstance(stats.get(feature), dict):
            raise SurgeryError('broken', 'stats')
        if exactly and 'count' in names and np.sum(stats[feature].get('count', 0)) != sum(
                np.sum(row[f'stats/{feature}/count']) for row in src.episodes):
            raise SurgeryError('broken', 'stats of other episodes')


def verify(out_root, parts) -> list:
    """Production verify of an assembled output against its ``parts`` (P3,
    R-22, G-15). NEVER raises but for a file that is there and cannot be read
    (Windows, :func:`_verdict`): every failure — a ``SurgeryError`` raised inside
    (never surfaced as ``unaligned``), a decode error, any exception — is a
    problem. Returns the list of problems (empty = verified):
    LeRobot's own loader loads the output; the physical row order (every data
    file's ``index`` in (chunk, file) order is ``0..total_frames-1``); per output
    episode and camera the span, the packet payload digest and relative pts
    equal to the source's, the first and last frame decode at the train-time
    tolerance (two calls); per episode the data rows (count, contiguous
    ``index``, ``frame_index``, one ``episode_index``, the payload columns and
    the task strings equal to the source's) and the per-episode statistics;
    totals."""
    try:
        from physical_ai_server.data_processing.lerobot_local import LeRobotDataset
        from lerobot.datasets.video_utils import decode_video_frames
        out = Source(out_root)
    except SurgeryError as e:
        return [('source', e.code)]
    except Exception as e:  # noqa: BLE001
        return [('load', _verdict(e))]
    try:
        phys = _physical_index(out_root)
    except Exception as e:  # noqa: BLE001
        return [('data', _verdict(e))]
    if phys != list(range(int(out.info.get('total_frames') or 0))):
        return [('data', 'row_order')]
    try:
        # LeRobot's own loader, LAST (our checks above already proved every file
        # it reads); the repo id is nobody's, and nobody is asked for it
        # (lerobot_local).
        _patiently(LeRobotDataset, 'verify/check', root=out_root)
    except Exception as e:  # noqa: BLE001
        return [('load', _verdict(e))]
    fps = out.info['fps']
    problems = []
    for new_ep, (s, ep) in enumerate(parts):
        try:
            ro, rs = out.episodes[new_ep], s.episodes[ep]
            length = int(ro['length'])
            if length != int(rs['length']):
                problems.append((new_ep, 'length'))
            for k in out.video_keys:
                fo, to = ro[f'videos/{k}/from_timestamp'], ro[f'videos/{k}/to_timestamp']
                if abs((to - fo) - length / fps) > 0.5 / fps:
                    problems.append((new_ep, k, 'span'))
                if _episode_digest(out.video_file(new_ep, k), fo, to, length) != _episode_digest(
                        s.video_file(ep, k), rs[f'videos/{k}/from_timestamp'],
                        rs[f'videos/{k}/to_timestamp'], length):
                    problems.append((new_ep, k, 'packets'))
                for ts in (fo, fo + (length - 1) / fps):    # two calls (one decodes the whole episode)
                    _patiently(decode_video_frames, out.video_file(new_ep, k), [ts],
                               tolerance_s=DECODE_TOLERANCE_S, backend='pyav')
            to_, ts_ = out.data_rows(new_ep), s.data_rows(ep)
            if to_.num_rows != length:
                problems.append((new_ep, 'rows'))
            if to_['index'].to_pylist() != list(range(ro['dataset_from_index'], ro['dataset_to_index'])):
                problems.append((new_ep, 'index'))
            if to_['frame_index'].to_pylist() != list(range(length)):
                problems.append((new_ep, 'frame_index'))
            if set(to_['episode_index'].to_pylist()) != {new_ep}:
                problems.append((new_ep, 'episode_index'))
            payload = payload_columns(ts_)
            if payload_columns(to_) != payload or _col_digest(to_, payload) != _col_digest(ts_, payload):
                problems.append((new_ep, 'data'))
            if ([out.task_by_index[i] for i in to_['task_index'].to_pylist()]
                    != [s.task_by_index[i] for i in ts_['task_index'].to_pylist()]):
                problems.append((new_ep, 'task_index'))
            if not _stats_equal(out.stats(new_ep), s.stats(ep)):
                problems.append((new_ep, 'stats'))
        except SurgeryError as e:
            problems.append((new_ep, 'verify:' + e.code))
        except Exception as e:  # noqa: BLE001 — a decode error is a problem, not a crash
            problems.append((new_ep, 'error:' + _verdict(e)))
    if out.info.get('total_episodes') != len(parts):
        problems.append('total_episodes')
    if out.info.get('total_frames') != sum(int(s.episodes[e]['length']) for s, e in parts):
        problems.append('total_frames')
    return problems


def verify_or_raise(out_root, parts):
    """:func:`verify`, raising ``SurgeryError('verify_failed')`` on any problem;
    ``parts`` of it names the positions of the parts at fault, none when it is the
    whole output's."""
    problems = verify(out_root, parts)
    if problems:
        error = SurgeryError('verify_failed', str(problems[:5]))
        error.parts = {p[0] for p in problems if isinstance(p, tuple) and isinstance(p[0], int)}
        raise error


def _check_task(src, rows) -> None:
    if not set(pc.unique(rows['task_index']).to_pylist()) <= set(src.task_by_index):
        raise SurgeryError('layout', 'a task without its text')


def _innermost(kind):
    while pa.types.is_list(kind) or pa.types.is_large_list(kind) or pa.types.is_fixed_size_list(kind):
        kind = kind.value_type
    return kind


def _numbers(kind) -> bool:
    return pa.types.is_floating(_innermost(kind)) or pa.types.is_integer(_innermost(kind))


def _pictures_that_decode(path, from_ts, to_ts) -> int:
    """How many pictures of that span there really are, for a take the cutter refused: one whose first packet is damaged
    is no keyframe any more, and looks like a take of somebody else's recorder."""
    c = _patiently(av.open, str(path))
    n = 0
    try:
        s = c.streams.video[0]
        a, b = round(from_ts / s.time_base), round(to_ts / s.time_base)
        c.seek(a, stream=s, backward=True, any_frame=False)
        for pkt in _pictures(c, s):
            if pkt.is_keyframe and pkt.pts >= b:
                break
            n += sum(a <= frame.pts < b for frame in pkt.decode())
        return n + sum(a <= frame.pts < b for frame in s.codec_context.decode(None))
    except av.error.FFmpegError as e:
        _verdict(e)
        return n
    finally:
        c.close()


def check_order(src, ep) -> None:
    """Raises ``SurgeryError('layout')`` for a take behind a save that failed while the lesson went on (before the per-episode
    checkpoint). Its pictures stayed in the video, and LeRobot's own table names those of the take before from there on.
    What shows it is a number that begins twice in the rows."""
    src.data_rows(ep)
    row = src.episodes[ep]
    table = src._data_cache[row['data/chunk_index'], row['data/file_index']]
    try:
        before = table.slice(0, max(0, pc.index(table['episode_index'], row['episode_index']).as_py()))
        begun = pc.sum(pc.equal(before['frame_index'], 0)).as_py() or 0
        numbers = pc.count_distinct(before['episode_index']).as_py()
    except Exception as e:  # noqa: BLE001 — G-15: a data file without these columns
        raise SurgeryError('layout', type(e).__name__) from e
    if begun > numbers:
        raise SurgeryError('layout', 'behind a save that failed: whose pictures they are is not known')


def prove(src, ep) -> None:
    """Raises ``SurgeryError`` unless the take is whole: as many data rows as the
    episode table says, in their order, of a task that has a text and with numbers in
    every column of the features, and from every camera exactly its packets.
    ``unaligned``: they are all there and cannot be cut out without a new encoding (a
    dataset of somebody else's recorder); that is no damage."""
    try:
        r = src.episodes[ep]
        length = int(r['length'])
        check_order(src, ep)
        rows = src.data_rows(ep)
        if rows['frame_index'].to_pylist() != list(range(length)):
            raise SurgeryError('layout', 'data rows != length')
        _check_task(src, rows)
        for k, feature in src.info['features'].items():
            if feature.get('dtype') in ('float32', 'float64', 'int64') and not _numbers(rows.schema.field(k).type):
                raise SurgeryError('layout', f'{k}: {rows.schema.field(k).type}')
        for k in src.video_keys:
            clip = src.video_file(ep, k), r[f'videos/{k}/from_timestamp'], r[f'videos/{k}/to_timestamp']
            try:
                cut_episode_file(*clip, length)
            except SurgeryError as e:
                if _pictures_that_decode(*clip) < length:
                    raise SurgeryError('layout', f'{k}: {e.detail}') from e
                raise
    except SurgeryError:
        raise
    except Exception as e:  # noqa: BLE001 — a file that is gone, a video without its index
        raise SurgeryError('layout', _verdict(e)) from e


def is_whole(src, ep) -> bool:
    """:func:`prove` as a question, so that „whole“ means one thing: what „Reparieren“ keeps. One that is all
    there and cannot be cut out (somebody else's recorder) is whole."""
    try:
        prove(src, ep)
    except SurgeryError as e:
        return e.code == 'unaligned'
    return True


def info_of_the_files(root, name) -> dict:
    """An ``info.json`` that a power cut emptied, once more from what else says it: the robot from the dataset's ``name``
    (``<robot>_<task>``) and its joints from that robot's profile, the rest from the rows and the videos themselves. Raises
    ``SurgeryError('broken')`` when they do not fit together: then nothing here says which joint a column is."""
    robot = next((p for p in _robot_profiles().ROBOT_PROFILES.values() if name.startswith(p.data_robot_type + '_')), None)
    if robot is None:
        raise SurgeryError('broken', 'info.json, and no robot is known')
    features, fps = {}, None
    for path in _parquet_below(Path(root) / 'data'):
        try:
            rows = _patiently(pq.read_table, path)
            times = rows['timestamp'].to_pylist()[:2]
            fps = round(1 / (times[1] - times[0]))
            for column in ('observation.state', 'action'):
                if len(rows[column][0]) != len(robot.joint_names):
                    raise SurgeryError('broken', f'info.json, and {column} is not of {robot.data_robot_type}')
                features[column] = {'dtype': 'float32', 'shape': [len(robot.joint_names)], 'names': list(robot.joint_names)}
            break
        except SurgeryError:
            raise
        except Exception as e:  # noqa: BLE001 — a damaged one, the next may say it
            _verdict(e)
    from lerobot.datasets.video_utils import get_video_info                 # function-local (sidecar fence)
    from physical_ai_server.data_processing import record_profiles
    encoder = record_profiles.new_encoder(record_profiles.DEFAULT_PROFILE).get('rgb_encoder')       # none for LeRobot 0.5.1
    videos = Path(root) / 'videos'
    if not videos.is_dir():
        raise SurgeryError('broken', 'info.json, and no videos')
    for folder in sorted(p for p in videos.iterdir() if p.is_dir()):
        for path in sorted(f for f in platform_compat.files_below(folder) if f.suffix == '.mp4'):
            try:
                seen = _patiently(get_video_info, path)
                if encoder and encoder.vcodec == seen['video.codec']:        # its settings, which no video names
                    seen = _patiently(get_video_info, path, encoder)
                features[folder.name] = {
                    'dtype': 'video', 'shape': [seen['video.height'], seen['video.width'], seen['video.channels']],
                    'names': ['height', 'width', 'channels'], 'info': seen}
                break
            except Exception as e:  # noqa: BLE001
                _verdict(e)
        else:                                            # a take is not whole without one of its cameras
            raise SurgeryError('broken', f'info.json, and no video of {folder.name}')
    if not fps or 'action' not in features:
        raise SurgeryError('broken', 'info.json, and no rows')
    return {'codebase_version': 'v3.0', 'robot_type': robot.data_robot_type, 'fps': fps, 'features': features,
            'data_path': DEFAULT_DATA_PATH, 'video_path': DEFAULT_VIDEO_PATH}


def _known_by(row) -> tuple:
    """What tells a take from the others: its number and its files. Two takes can have one number: an old release's save that
    failed between the episode table and ``info.json`` left its number to the next lesson's first take."""
    return row['episode_index'], *(row[k] for k in sorted(row) if re.match('(data|videos)/.*(chunk|file)_index$', k))


def _takes_with_rows(root) -> tuple:
    """The number of every take that has rows, whatever counts it, and the files whose rows do not read."""
    numbers, torn = set(), []
    for path in _parquet_below(Path(root) / 'data'):
        try:
            numbers.update(_patiently(pq.read_table, path, columns=['episode_index'])['episode_index'].to_pylist())
        except Exception as e:  # noqa: BLE001 — a damaged one
            _verdict(e)
            torn.append(path.relative_to(root).as_posix())
    return numbers, torn


# ── whose pictures they are ────────────────────────────────────────────────────
#
# A torn row of the episode table is made again from the take's own files (2026-12-24): a full disk most often costs a take
# this one small file. The row says which pictures belong to which rows of the arm, and a wrong one teaches a robot something
# false that nobody ever sees. So THE PROOF is LeRobot's order, and never a number of pictures: the takes of a lesson are
# equally long, and any count fits by accident.
#
# 1. The files. A Start and a checkpoint open the next file of every kind, the table's last, when the pictures are in their
#    place, and with a torn table no release opens the dataset again. So the next files behind a KNOWN end are one lesson's.
#    Known is an end that a table row names, and that of a lesson of which every take was found or that had only one.
# 2. The takes. A save appends its take to the rows, then to the video of every camera, so the n-th take of the rows is the
#    n-th encoding in each video. Where one begins the encoder says itself. Only the last save of a lesson can have failed
#    in between: behind any other the next take got the same number again, and then nothing here is known.
# 3. The count, last. It says that a take is complete and nothing else: one that lost pictures costs itself.
#
# What is not proven is left out and named.

# x264 writes its name into the first packet of everything it encodes, and joining and cutting copy the packet (libavcodec's
# libx264.c: „Write the SEI as part of the first frame“). No other encoder of LeRobot's does: then only a lesson of one take
# has an order.
_ENCODER = b'x264 - core'


def _encodings(path) -> tuple:
    """Every encoding in a video, ``[its first second, its pictures]``, whether an encoder named itself at all, and whether
    the file holds as many pictures as its own index says. What is in front of a damage is as good as ever."""
    found, named, pictures = [], False, None
    try:
        c = _patiently(av.open, str(path))
        try:
            for s in c.streams.video[:1]:
                pictures = s.frames
                for pkt in _pictures(c, s):
                    begins = _ENCODER in bytes(pkt)
                    named = named or begins
                    if begins or not found:
                        found.append([float(pkt.pts * s.time_base), 0])
                    found[-1][1] += 1
        finally:
            c.close()
    except av.error.FFmpegError as e:
        _verdict(e)
    return found, named, bool(found) and sum(n for _, n in found) == pictures


def _takes_in_the_videos(src, key, file, takes) -> list:
    """Of a lesson of so many ``takes`` those in one camera's videos, ``(file, first second, pictures)``, in their order.
    LeRobot opens the next ``file`` when one is full, while the rows stay in theirs. It is read for two missing takes or
    more: the first of them was saved then, so LeRobot had put the file there. For one it may be another lesson's, that lay
    there when this lesson's last save failed."""
    size = int(_setting(src.info, 'chunks_size', _DEFAULT_CHUNKS_SIZE))
    found = []
    while takes - len(found) >= (2 if found else 1):
        path = confine(src.root, DEFAULT_VIDEO_PATH.format(video_key=key, chunk_index=file // size, file_index=file % size))
        here, named, whole = _encodings(path)
        if takes > 1 and not named:
            break
        found += [(file, *encoding) for encoding in here]
        if not whole:                                     # which one the next file begins with is not known any more
            break
        file += 1
    return found


def _statistics(path, from_ts, to_ts, length) -> dict:
    """Of a take's pictures, as LeRobot's encoder takes them while it records. Every one of them must decode."""
    from lerobot.datasets.compute_stats import RunningQuantileStats, auto_downsample_height_width  # function-local (fence)
    seen, n = RunningQuantileStats(), 0
    c = _patiently(av.open, str(path))
    try:
        s = c.streams.video[0]
        for pkt in [*cut_episode(c, s, from_ts, to_ts, length)[0], None]:
            for frame in s.codec_context.decode(pkt):
                small = auto_downsample_height_width(frame.to_ndarray(format='rgb24').transpose(2, 0, 1))
                seen.update(small.transpose(1, 2, 0).reshape(-1, len(small)))
                n += 1
    finally:
        c.close()
    if n != length:
        raise SurgeryError('layout', f'{path.name}: {n} of {length} pictures decode')
    return {name: value if name == 'count' else value.reshape(-1, 1, 1) / 255.0 for name, value in seen.get_statistics().items()}


def _rows_of_a_lesson(src, first, progress) -> tuple:
    """The table rows of the lesson whose first files ``first`` names, as LeRobot had written them (only the pictures'
    statistics differ in the last digits: LeRobot took them from the camera's pictures, here they come from the video); for a
    take that is not proven only what names it. And the last file of every kind, None when that is not known."""
    size = int(_setting(src.info, 'chunks_size', _DEFAULT_CHUNKS_SIZE))
    table = _patiently(pq.read_table, confine(src.root, DEFAULT_DATA_PATH.format(
        chunk_index=first['data/chunk_index'], file_index=first['data/file_index'])))
    begins = [n for n, frame in enumerate(table['frame_index'].to_pylist()) if frame == 0]
    if begins[:1] != [0]:
        raise SurgeryError('layout', 'rows of no take')
    takes = [table.slice(a, b - a) for a, b in zip(begins, [*begins[1:], table.num_rows])]
    rows = [{**first, 'episode_index': take['episode_index'][0].as_py()} for take in takes]
    if len({row['episode_index'] for row in rows}) < len(rows):              # a save failed, and the lesson went on
        return rows, None
    files = {k: first[f'videos/{k}/chunk_index'] * size + first[f'videos/{k}/file_index'] for k in src.video_keys}
    videos = {k: _takes_in_the_videos(src, k, file, len(takes)) for k, file in files.items()}
    if any(len(found) > len(takes) for found in videos.values()):            # pictures nobody has rows of: not this lesson's
        return rows, None
    known = all(len(found) == len(takes) for found in videos.values())
    if known:
        files = {k: found[-1][0] for k, found in videos.items()}
    for n, take in enumerate(takes):
        progress(n, len(takes))
        clips = {k: found[n] for k, found in videos.items() if n < len(found)}
        if len(clips) < len(videos):
            break
        if any(pictures > take.num_rows for _, _, pictures in clips.values()):       # the next one did not say where it begins
            return rows, None
        if any(pictures < take.num_rows for _, _, pictures in clips.values()):
            continue
        try:
            rows[n] = _row_of_a_take(src, first, take, clips)
        except Exception as e:  # noqa: BLE001 — a picture that does not decode, a column LeRobot counts nothing of
            if not isinstance(e, SurgeryError):
                _verdict(e)
    ends = [first['data/chunk_index'] * size + first['data/file_index'], *files.values()]
    return rows, ends if known or len(takes) == 1 else None


def _row_of_a_take(src, first, take, clips) -> dict:
    from lerobot.datasets.compute_stats import compute_episode_stats                 # function-local (sidecar fence)
    size = int(_setting(src.info, 'chunks_size', _DEFAULT_CHUNKS_SIZE))
    length, begins = take.num_rows, take['index'][0].as_py()
    stats = compute_episode_stats(
        {c: np.array(take[c].to_pylist(), dtype=_innermost(take.schema.field(c).type).to_pandas_dtype())
         for c in take.column_names}, {c: {'dtype': 'number'} for c in take.column_names})
    row = {**first, 'episode_index': take['episode_index'][0].as_py(), 'length': length,
           'tasks': [src.task_by_index.get(i) for i in pc.unique(take['task_index']).to_pylist()],       # None: prove() refuses it
           'dataset_from_index': begins, 'dataset_to_index': begins + length}
    for k, (file, start, _) in clips.items():
        row.update({f'videos/{k}/chunk_index': file // size, f'videos/{k}/file_index': file % size,
                    f'videos/{k}/from_timestamp': start, f'videos/{k}/to_timestamp': start + length / src.fps})
        stats[k] = _statistics(confine(src.root, DEFAULT_VIDEO_PATH.format(
            video_key=k, chunk_index=file // size, file_index=file % size)), start, start + length / src.fps, length)
    row.update({f'stats/{k}/{name}': np.asarray(value).tolist() for k, of in stats.items() for name, value in of.items()})
    if any(set(row) != set(other) for other in src.episodes[:1]):
        raise SurgeryError('layout', 'not the columns of the other rows')
    return row


def _torn_rows(src, torn, numbers, progress) -> list:
    """A row for every take behind a torn file of the episode table: the whole one where it is proven, else only what names the
    take. ``torn``: files with rows that do not read, ``numbers``: of the takes whose rows do."""
    size = int(_setting(src.info, 'chunks_size', _DEFAULT_CHUNKS_SIZE))
    kinds = ['meta/episodes', 'data', *(f'videos/{k}' for k in src.video_keys)]
    known = [([row.get(f'{kind}/chunk_index', 0) * size + row.get(f'{kind}/file_index', 0) for kind in kinds], row['episode_index'])
             for row in src.episodes]
    rows = []
    for name in [*src.skipped, *torn]:
        place = re.fullmatch(r'(meta/episodes|data)/chunk-(\d+)/file-(\d+)\.parquet', name)
        if place is None:                                # no file of LeRobot's
            continue
        at, there = kinds.index(place[1]), int(place[2]) * size + int(place[3])
        if any(places[at] == there for places, _ in known):
            continue
        before, number = max((end for end in known if end[0][at] < there), default=([-1] * len(kinds), -1))
        steps = there - before[at]
        first = {'episode_index': number + steps}
        for kind, last in zip(kinds, before):
            first[f'{kind}/chunk_index'], first[f'{kind}/file_index'] = divmod(last + steps, size)
        if steps == 1 and at == 0:
            try:
                made, ends = _rows_of_a_lesson(src, first, progress)
                rows += made
                if ends:
                    known.append(([there, *ends], made[-1]['episode_index']))
                continue
            except Exception as e:  # noqa: BLE001 — its rows are gone or damaged too
                if not isinstance(e, SurgeryError):
                    _verdict(e)
        if number + steps not in numbers:                # those are named by their rows
            rows.append(first)
    return rows


def salvage(root, name='', progress=None) -> 'Source':
    """What „Reparieren“ builds a damaged dataset again from: a :class:`Source`
    with every take :func:`prove` finds whole, however old it is, and ``left_out``,
    the numbers (from 0) of the others: what ``info.json``, the episode table or the
    rows still count. The videos, the rows and the table row are a take, and the table
    row alone can be made again (:func:`_torn_rows`); ``stats.json`` and the
    task table are made again from the takes, and so is ``info.json`` for the dataset of
    that ``name``. The rebuild itself proves the takes a second time (``assemble`` +
    ``verify``). Raises ``SurgeryError('broken', <what>)`` when there is nothing to
    build from: a layout the engine refuses, a path out of the dataset, no whole
    take; and ``unaligned`` when takes are whole and cannot be cut."""
    try:
        try:
            info = read_info(root)
        except SurgeryError as e:
            if e.code != 'layout':
                raise
            info = {}
        if not info.get('fps') or not info.get('features'):
            info = info_of_the_files(root, name)
        src = Source(root, salvage=True, info=info)
    except SurgeryError as e:
        raise SurgeryError('broken', f'{e.code}: {e.detail}') from e
    numbers, torn = _takes_with_rows(root)
    src.episodes = sorted(src.episodes + _torn_rows(src, torn, numbers, progress or (lambda done, total: None)), key=_known_by)
    takes = {}
    for ep, row in enumerate(src.episodes):
        take = _known_by(row)
        if takes.get(take):                              # an old fault wrote its row twice
            continue
        try:
            prove(src, ep)
            takes[take] = row
        except SurgeryError as e:
            if e.code == 'unaligned':
                raise
            takes[take] = None
    if not any(takes.values()):
        raise SurgeryError('broken', 'no whole episode')
    counted = src.info.get('total_episodes')
    uncounted = numbers.union(
        range(counted if type(counted) is int and 0 < counted < MAX_INDEX else 0)).difference(take[0] for take in takes)
    src.left_out = sorted([take[0] for take, row in takes.items() if not row] + list(uncounted))
    src.episodes = [row for row in takes.values() if row]
    return src


def integrity(root, *, known_good=frozenset()) -> 'Source':
    """The local gate of EVERY dataset upload (audit M3/m2, §E2 step 5b): the
    dataset loads, ``info.json``'s totals equal the episodes table, every data
    file under ``data/`` reads (LeRobot loads them by glob) and their ``index``
    columns concatenated are ``0..total_frames-1``, every episode has ``length``
    data rows of a task that has a text, ``stats.json`` covers the features, and
    every video file the episodes reference demuxes to its end with at least as many
    frames as its episodes claim — except the files in ``known_good`` (byte-equal to
    the record's ``files``, checked by the caller), so the cost follows what changed
    since the last sync. LeRobot's own loader
    runs LAST (the repo id is nobody's, and nobody is asked for it). Raises
    ``SurgeryError('broken', <what>)`` for what our checks find, and
    :class:`NotChecked` when only LeRobot's loader fails."""
    try:
        src = Source(root)
        check_totals(src)
        if _physical_index(root) != list(range(int(src.info['total_frames']))):
            raise SurgeryError('broken', 'data index')
        need = {}
        for ep, r in enumerate(src.episodes):
            rows = src.data_rows(ep)
            if rows.num_rows != int(r['length']):
                raise SurgeryError('broken', f'rows {ep}')
            _check_task(src, rows)
            for k in src.video_keys:
                p = src.video_file(ep, k)
                need[p] = need.get(p, 0) + int(r['length'])
        root_r = Path(root).resolve()
        for path, frames in need.items():
            if path.relative_to(root_r).as_posix() in known_good:
                continue
            c = _patiently(av.open, str(path))
            try:
                n = sum(1 for _ in _pictures(c, c.streams.video[0]))
            finally:
                c.close()
            if n < frames:
                raise SurgeryError('broken', f'{path.name}: {n} < {frames} frames')
        check_stats(src)
        from physical_ai_server.data_processing.lerobot_local import LeRobotDataset
        try:
            _patiently(LeRobotDataset, 'integrity/check', root=root)
        except Exception as e:  # noqa: BLE001
            raise NotChecked(e) from e
        return src
    except NotChecked:
        raise
    except SurgeryError as e:
        if e.code == 'broken':
            raise
        raise SurgeryError('broken', f'{e.code}: {e.detail}') from e
    except Exception as e:  # noqa: BLE001
        raise SurgeryError('broken', _verdict(e)) from e
