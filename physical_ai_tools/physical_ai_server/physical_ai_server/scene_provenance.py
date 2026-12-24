#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Scene-camera provenance of a dataset (decision D58).

A dataset never gets episodes of a second scene-camera arrangement, Daten never
merges two. A dataset recorded with the tower camera carries ONE stamp file,
``meta/edubotics_scene_camera.json``; no file means ``legacy`` (every dataset
recorded before the tower, and every legacy session, which writes none). The
file lives under ``meta/``: it is uploaded and downloaded with the dataset, part
of the meta digest, and ignored by LeRobot's loader, writer and the cloud
training (a key in ``info.json`` would be dropped by LeRobot >= 0.6).

The judge is the profile, never the ``profile_id`` itself (it also encodes the
JPEG quality, which differs between Windows and the Pi for one tower view).
Beside the profile, a resume and a merge judge the FRAMING (2.41.14): the
recorded window of the tower camera, read off the ``profile_id`` through
:data:`FRAMING_TEMPLATES` (the derivation strings the tower camera's split
module has named in its ``PROFILE_STRING``, the quality left open; the
recorder never imports that module, guard G2), so Windows' q 80 and the Pi's q 95 of one
framing stay one framing while the 1280x960 window of 2.41.12 and the
1440x1080 window of 2.41.14 never mix. Refuse on proof: an id no template
produces, or none at all, is never refused.

The robot learns its live profile from ONE provider, a callable answering
``{"profile": "legacy" | "tower_v1" | None, "profile_id": <12 hex> | None,
"platform": "windows" | "pi" | None}`` (``None`` = unknown: nothing is refused,
nothing is stamped). The node wires its provider to the arm container's stated
profile (decision D63; nothing stated = unknown); this module does not know
where that answer comes from. :data:`LEGACY_PROVIDER` is the constant ``legacy``
answer.

Stdlib only and free of package imports: the recorder, the Daten engine, the
edit worker and the sidecar load it, some of them by file path.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
from pathlib import Path
import re
import stat

STAMP_RELPATH = 'meta/edubotics_scene_camera.json'
PROFILES = ('legacy', 'tower_v1')
PROFILE_TOPIC = '/edubotics/scene_camera_profile'
STAMP_VERSION = 1
PLATFORMS = ('windows', 'pi')
# A stamp is far smaller (the writer's is below 200 bytes); a larger file is
# not ours and is never read whole.
STAMP_MAX_BYTES = 4096
_STAMP_KEYS = ('v', 'scene_camera_profile', 'profile_id', 'platform')
# fullmatch only: `$` would also accept a trailing newline.
_PROFILE_ID = re.compile(r'[0-9a-f]{12}')
# In the dataset ROOT, outside meta/: a crash between write and rename never
# leaves a file the upload sends or the meta digest hashes.
_TMP_NAME = '.edubotics_scene_camera.json.tmp'

# Every framing the tower camera has recorded with, oldest first: (name, the
# derivation string the split module's PROFILE_STRING had, its JPEG quality open). The
# LAST entry is today's PROFILE_STRING (tests/test_scene_provenance_lockstep.py
# holds it equal; a new window or reduction appends a template, never edits one).
# One window is one framing, whatever its stage 2: the 1440x1080 window's INTER_AREA
# string (2.41.14 as built, never shipped) and its INTER_LINEAR string (owner decision
# Q1, 2026-12-21, what 2.41.14 ships) share the name, so they never refuse each other.
FRAMING_TEMPLATES = (
    ('w1280x960+320+60',     # releases 2.41.0 ... 2.41.12
     'tower_v1|1920x1080@30|MJPG|window=320,60,1280,960|out=640x480|reduce=half_decode_crop|q={q}'),
    ('w1440x1080+300+0',     # 2.41.14 (decision D4), stage 2 INTER_AREA
     'tower_v1|1920x1080@30|MJPG|window=300,0,1440,1080|out=640x480|reduce=half_crop_area|q={q}'),
    ('w1440x1080+300+0',     # 2.41.14, stage 2 INTER_LINEAR (owner decision Q1)
     'tower_v1|1920x1080@30|MJPG|window=300,0,1440,1080|out=640x480|reduce=half_crop_linear|q={q}'),
)
# The JPEG qualities a profile id may encode (the split module's profile_id range).
_QUALITIES = range(1, 101)


def LEGACY_PROVIDER():  # noqa: N802 — a constant of the provider kind
    """The provider of a robot without a tower camera."""
    return {'profile': 'legacy', 'profile_id': None, 'platform': None}


def _unknown():
    return {'profile': None, 'profile_id': None, 'platform': None}


def _valid_profile_id(value) -> bool:
    return value is None or (type(value) is str and bool(_PROFILE_ID.fullmatch(value)))


def _valid_platform(value) -> bool:
    return value is None or (type(value) is str and value in PLATFORMS)


def live_profile(provider) -> dict:
    """What ``provider`` answers now, checked: its dict, or the unknown answer
    (``profile`` None) when there is no provider, it raises or it answers
    anything malformed. Never raises."""
    if provider is None:
        return _unknown()
    try:
        answer = provider()
    except Exception:  # noqa: BLE001 — a provider never breaks a recording
        return _unknown()
    if type(answer) is not dict:
        return _unknown()
    profile = answer.get('profile')
    profile_id = answer.get('profile_id')
    platform = answer.get('platform')
    if not (type(profile) is str and profile in PROFILES):
        return _unknown()
    if not (_valid_profile_id(profile_id) and _valid_platform(platform)):
        return _unknown()
    return {'profile': profile, 'profile_id': profile_id, 'platform': platform}


def resume_refused(dataset_profile, live) -> bool:
    """True only when both profiles are known and differ (refuse on proof)."""
    return dataset_profile in PROFILES and live in PROFILES and dataset_profile != live


@functools.lru_cache(maxsize=1)
def _framing_table() -> dict:
    """``{profile_id: framing name}`` of every template at every JPEG quality."""
    table = {}
    for name, template in FRAMING_TEMPLATES:
        for q in _QUALITIES:
            table[hashlib.sha256(template.format(q=q).encode('utf-8')).hexdigest()[:12]] = name
    return table


def framing_of(profile_id):
    """The framing a ``profile_id`` names (a :data:`FRAMING_TEMPLATES` name), or
    None for None, a malformed id or an id no template produces."""
    if not (type(profile_id) is str and _PROFILE_ID.fullmatch(profile_id)):
        return None
    return _framing_table().get(profile_id)


def framing_refused(dataset_id, live_id) -> bool:
    """True only when both profile ids name known framings and those differ
    (refuse on proof: an unknown id on either side is never refused, and one
    framing at two JPEG qualities, Windows and the Pi, is one framing)."""
    then, now = framing_of(dataset_id), framing_of(live_id)
    return then is not None and now is not None and then != now


def _meta_dir(root) -> str:
    """``<root>/meta``, refused (ValueError) when its real path is not inside
    the real path of ``root`` (a symlinked meta/ pointing elsewhere)."""
    root = os.fspath(root)
    meta = os.path.join(root, 'meta')
    real_root = Path(os.path.realpath(root))
    real_meta = Path(os.path.realpath(meta))
    if real_meta == real_root or not real_meta.is_relative_to(real_root):
        raise ValueError('meta/ lies outside the dataset')
    return meta


def _stamp_bytes(root):
    """The stamp file's bytes, or None when the dataset has none. Raises
    ValueError (OSError for an I/O failure) when a file is there but is not a
    regular file inside the dataset of at most STAMP_MAX_BYTES."""
    meta = _meta_dir(root)
    path = os.path.join(meta, os.path.basename(STAMP_RELPATH))
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode):
        raise ValueError('the stamp is not a regular file')
    if st.st_size > STAMP_MAX_BYTES:
        raise ValueError('the stamp is too large')
    flags = (os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0))
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('the stamp is not a regular file')
        data = os.read(fd, STAMP_MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > STAMP_MAX_BYTES:
        raise ValueError('the stamp is too large')
    return data


def read_stamp(root):
    """The dataset's validated stamp dict, or None when it has none. Raises
    ValueError (or OSError) when a stamp is there but unreadable, malformed, of
    an unknown ``v`` or names an unknown value."""
    data = _stamp_bytes(root)
    if data is None:
        return None
    try:
        stamp = json.loads(data.decode('utf-8'))
    except RecursionError as e:              # a deeply nested 4 KB file
        raise ValueError('the stamp is nested too deeply') from e
    if not isinstance(stamp, dict) or set(stamp) != set(_STAMP_KEYS):
        raise ValueError('the stamp has other keys')
    if type(stamp['v']) is not int or stamp['v'] != STAMP_VERSION:
        raise ValueError('unknown stamp version')
    profile = stamp['scene_camera_profile']
    if not (type(profile) is str and profile in PROFILES):
        raise ValueError('unknown scene camera profile')
    if not (_valid_profile_id(stamp['profile_id']) and _valid_platform(stamp['platform'])):
        raise ValueError('unknown profile id or platform')
    return stamp


def dataset_profile(root, unreadable=None):
    """``'legacy'`` (no stamp), ``'tower_v1'``, or None (a stamp that cannot be
    read: malformed, too large, a symlink, an unknown ``v`` or value). An OSError that
    ``unreadable`` (``platform_compat``'s, true only on Windows) says kept a stamp from
    being read that is there is raised: it says something."""
    try:
        stamp = read_stamp(root)
    except OSError as e:
        if unreadable is not None and unreadable(e):
            raise
        return None
    except ValueError:
        return None
    return 'legacy' if stamp is None else stamp['scene_camera_profile']


def dataset_profile_id(root, unreadable=None):
    """The stamp's ``profile_id`` (12 hex), read by :func:`dataset_profile`'s
    rules, or None: no stamp, a stamp that cannot be read, or a null id."""
    try:
        stamp = read_stamp(root)
    except OSError as e:
        if unreadable is not None and unreadable(e):
            raise
        return None
    except ValueError:
        return None
    return None if stamp is None else stamp['profile_id']


def _write_into_meta(root, data: bytes) -> None:
    """``data`` as ``meta/<stamp>``: written to the temp file in the dataset
    root, fsynced, renamed into meta/, the directory fsynced."""
    meta = _meta_dir(root)
    tmp = os.path.join(os.fspath(root), _TMP_NAME)
    flags = (os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_BINARY', 0)   # Windows: no text mode
             | getattr(os, 'O_NOFOLLOW', 0))
    fd = os.open(tmp, flags, 0o644)
    try:
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, os.path.join(meta, os.path.basename(STAMP_RELPATH)))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dir_fd = os.open(meta, os.O_RDONLY)
    except PermissionError:                  # Windows opens no folder; NTFS journals names itself
        return
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def write_stamp(root, profile_id, platform) -> None:
    """Stamp a dataset as recorded with the tower camera (the only profile that
    is ever written): compact JSON, the keys in their order. Raises on a value
    outside the schema or an I/O failure."""
    if not (_valid_profile_id(profile_id) and _valid_platform(platform)):
        raise ValueError('profile id or platform outside the schema')
    stamp = {'v': STAMP_VERSION, 'scene_camera_profile': 'tower_v1',
             'profile_id': profile_id, 'platform': platform}
    _write_into_meta(root, json.dumps(stamp, separators=(',', ':'), ensure_ascii=False).encode('utf-8'))


def copy_stamp_bytes(src_root, dst_root) -> bool:
    """The source's stamp file into ``dst_root`` byte for byte, unparsed (a
    later ``v`` survives a delete or a split). False when the source has none."""
    data = _stamp_bytes(src_root)
    if data is None:
        return False
    _write_into_meta(dst_root, data)
    return True


def copy_stamp(src_roots, dst_root) -> bool:
    """A Daten output carries its sources' stamp: ONE source -> its bytes
    (:func:`copy_stamp_bytes`); several (they passed the merge check
    ``scene_camera``) -> their common stamp, a field the sources do not share
    as null, or nothing when they are legacy. The one exception is the
    ``profile_id`` of sources that name exactly ONE known framing — at
    different JPEG qualities (a Windows q 80 and a Pi q 95 dataset) or beside
    sources of unknown id (a recording started before the camera state
    arrived): the first such source's id, so the merge keeps its framing for
    every later judgement (2.41.14, verify m7 / m9; a null id would pass
    everything, so a known one is never less safe). Raises
    ValueError when several sources do not share one readable profile, or
    name two known framings (2.41.14). True when a stamp was written."""
    roots = list(src_roots)
    if len(roots) == 1:
        return copy_stamp_bytes(roots[0], dst_root)
    stamps = [read_stamp(r) for r in roots]
    profiles = {'legacy' if s is None else s['scene_camera_profile'] for s in stamps}
    if len(profiles) != 1:
        raise ValueError('the sources were recorded with different scene cameras')
    if len({framing_of(s['profile_id']) for s in stamps if s is not None} - {None}) > 1:
        raise ValueError('the sources were recorded with different framings of the tower camera')
    if profiles == {'legacy'}:
        return False

    def common(key):
        values = {s[key] for s in stamps}
        return values.pop() if len(values) == 1 else None
    profile_id = common('profile_id')
    if profile_id is None:
        known = [s['profile_id'] for s in stamps if framing_of(s['profile_id']) is not None]
        if known and len({framing_of(pid) for pid in known}) == 1:
            profile_id = known[0]
    write_stamp(dst_root, profile_id, common('platform'))
    return True
