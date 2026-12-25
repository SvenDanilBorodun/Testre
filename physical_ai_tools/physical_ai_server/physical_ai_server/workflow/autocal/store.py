#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The stored tower calibration (spec 40 S4): ``<calib dir>/calibration/arm_check.json``.

* :meth:`Store.write` writes the arm check's result atomically (temp file,
  fsync, ``os.replace``) and bumps the process-wide :func:`version`, so a
  reader that caches (the arm model) compares the counter on each call and a
  new arm check takes effect without a restart.
* :meth:`Store.read` answers ``Read(status, data)``: ``'ok'`` with the dict,
  ``'none'`` when there is no readable file, ``'contract_changed'`` when the
  file was made under another fixture, contract hash, arm profile or image
  size (it then reads as absent).
* ``mat_check_last.json`` keeps the last mat check's result beside it.
* ``camera_only.json`` is the CAMERA-ONLY record a skipped arm check leaves
  (owner request 2026-11-29, ``autocal/camera_only.py``): the camera measured
  at the mat with a measured lens, the arm not measured. :meth:`Store.read`
  never answers it — it keeps meaning „a real arm check", so the arm model,
  the tower guard and the arrival trim take their no-arm-check paths unchanged
  —, and only the mat check reads :meth:`Store.read_baseline` (a valid arm
  check first, else the camera-only record). :meth:`Store.retire_arm_check`
  moves an arm check aside when a skip replaces it (never deleted), and
  :meth:`Store.discard_camera_only` removes the record once a real arm check
  is written; both bump :func:`version`.
* **A file that is there and gives no answer is no „none"** (2.41.16;
  ``platform_compat.unreadable``: no file handle or memory left, a bad block).
  The arm model reads the arm check ONCE after each write; taken for „none",
  one read that failed left it the nominal arm until the next write, beside a
  tower guard whose own read had come through and which keeps a measured arm's
  distance. So this process answers with what it last read or wrote itself.
  Where it knows nothing yet the answer is ``'none'``, and the first read that
  comes through bumps :func:`version`: whoever keeps a copy asks again. A file
  that is not there and one that holds no JSON are answers, as before.

The legacy YAML files are never read and are left on disk. The calibration
directory is the caller's (the service resolves it); nothing here reads the
environment. Standard library alone (``platform_compat`` is too).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import json
import math
import os
import tempfile
import threading

from physical_ai_server.utils import platform_compat as _pc
from physical_ai_server.workflow import scene_fixture as _sf

SUBDIR = 'calibration'
ARM_CHECK_FILE = 'arm_check.json'
MAT_CHECK_LAST_FILE = 'mat_check_last.json'
CAMERA_ONLY_FILE = 'camera_only.json'
RETIRED_ARM_CHECK_FILE = 'arm_check.before_skip.json'
FORMAT_VERSION = 1
CAMERA_ONLY_KIND = 'camera_only'

# Keys every stored arm check carries (spec 40 S4).
REQUIRED_KEYS = (
    'v', 'fixture_id', 'contract_hash', 'profile_id', 'camera_profile_id', 'image_size', 'created_utc', 'kb',
    'print_scale', 'joint_offsets_rad', 'axis_tilts_rad', 'tilt', 'mat_pose', 'camera_pose_mat', 'lens_w',
    'fixture_xy_mat', 'fixture_px', 'mount', 'droop_envelope_rad', 'tower_pose', 'tower_fit_rms_m',
    'target_removed', 'quality',
)
# Keys every camera-only record carries: what the mat check reads (``mat_check.measure``) and its provenance.
CAMERA_ONLY_REQUIRED_KEYS = (
    'v', 'kind', 'fixture_id', 'contract_hash', 'profile_id', 'camera_profile_id', 'image_size', 'created_utc',
    'kb', 'lens_source', 'print_scale', 'tilt', 'mat_pose', 'camera_pose_mat', 'lens_w', 'fixture_xy_mat',
    'fixture_px', 'tower_pose', 'tower_fit_rms_m', 'target_removed', 'quality',
)

_lock = threading.Lock()
_version = 0
_files = threading.Lock()   # held for one read of a file, or for putting one in its place or away: what is known is what lies there
_known: dict = {}           # {path: its object or None}, as this process read or wrote it last; under _files
_unanswered: set = set()    # read as „none" although it gave no answer, and nothing is known of it; under _files


def version() -> int:
    """Bumped by every successful write of any :class:`Store` in this process, and by the first answer of a file that had
    given none."""
    return _version


def _bump():
    global _version
    with _lock:
        _version += 1


@dataclass(frozen=True)
class Read:
    status: str            # 'ok' | 'none' | 'contract_changed'
    data: dict | None = None


def _finite(value) -> bool:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return True
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_finite(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return all(_finite(v) for v in value)
    return False


def _atomic_write_json(path: str, data: dict) -> None:
    text = json.dumps(data, indent=1, sort_keys=True, allow_nan=False)
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        holds = json.loads(text)
        with _files:
            os.replace(tmp, path)
            _known[path] = holds
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dfd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dfd)
    except OSError:
        pass
    finally:
        os.close(dfd)


def _fsync_dir(directory: str) -> None:
    try:
        dfd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dfd)
    except OSError:
        pass
    finally:
        os.close(dfd)


def is_camera_only(data) -> bool:
    """True for a camera-only record (a skipped arm check), False for an arm check or anything else."""
    return isinstance(data, dict) and data.get('kind') == CAMERA_ONLY_KIND


def _read_json(path: str):
    """The object in the file, or None: nothing lies there, or what lies there is none. While it gives no answer, what is known."""
    with _files:
        try:
            with open(path, encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError) as e:
            if _pc.unreadable(e):
                if path not in _known:
                    _unanswered.add(path)
                return copy.deepcopy(_known.get(path))
            data = None
        _known[path] = data = data if isinstance(data, dict) else None
        answered = path in _unanswered
        _unanswered.discard(path)
    if answered:
        _bump()
    return copy.deepcopy(data)


def _delete(path: str) -> None:
    """``os.unlink``, after which it is known that nothing lies there."""
    with _files:
        os.unlink(path)
        _known[path] = None


class Store:
    """``calib_dir`` is ``$EDUBOTICS_CALIB_DIR`` (the service passes it)."""

    def __init__(self, calib_dir: str) -> None:
        self._dir = os.path.join(str(calib_dir), SUBDIR)

    @property
    def path(self) -> str:
        return os.path.join(self._dir, ARM_CHECK_FILE)

    @property
    def mat_check_path(self) -> str:
        return os.path.join(self._dir, MAT_CHECK_LAST_FILE)

    def write(self, data: dict) -> None:
        """Write a complete arm check (every :data:`REQUIRED_KEYS`, finite
        numbers) atomically and bump :func:`version`. Raises ``ValueError``
        for an incomplete or non-finite dict; nothing is written then."""
        missing = [k for k in REQUIRED_KEYS if k not in data]
        if missing:
            raise ValueError(f'arm check incomplete: {missing}')
        if data['v'] != FORMAT_VERSION or not _finite(data):
            raise ValueError('arm check malformed')
        _atomic_write_json(self.path, data)
        _bump()

    def read(self, profile_id: str, image_size=None) -> Read:
        """The stored arm check for ``profile_id`` (and ``image_size`` when given)."""
        data = _read_json(self.path)
        if data is None or any(k not in data for k in REQUIRED_KEYS) or data.get('v') != FORMAT_VERSION:
            return Read('none')
        if (data.get('fixture_id') != _sf.FIXTURE_ID
                or data.get('contract_hash') != _sf.contract_hash()
                or data.get('profile_id') != profile_id):
            return Read('contract_changed')
        if image_size is not None and list(data.get('image_size') or ()) != [int(v) for v in image_size]:
            return Read('contract_changed')
        return Read('ok', data)

    def set_target_removed(self, profile_id: str, removed: bool) -> bool:
        """Set the stored arm check's ``target_removed`` flag (the button, or a
        target tag seen later). ``False`` when there is no valid arm check."""
        r = self.read(profile_id)
        if r.status != 'ok':
            return False
        data = dict(r.data)
        data['target_removed'] = bool(removed)
        self.write(data)
        return True

    # ── the camera-only record (a skipped arm check) ─────────────────────────
    @property
    def camera_only_path(self) -> str:
        return os.path.join(self._dir, CAMERA_ONLY_FILE)

    def write_camera_only(self, data: dict) -> None:
        """Write a complete camera-only record (every :data:`CAMERA_ONLY_REQUIRED_KEYS`, ``kind``
        ``camera_only``, finite numbers) atomically and bump :func:`version`. Raises ``ValueError``
        for an incomplete or non-finite dict; nothing is written then."""
        missing = [k for k in CAMERA_ONLY_REQUIRED_KEYS if k not in data]
        if missing:
            raise ValueError(f'camera-only record incomplete: {missing}')
        if data['v'] != FORMAT_VERSION or not is_camera_only(data) or not _finite(data):
            raise ValueError('camera-only record malformed')
        _atomic_write_json(self.camera_only_path, data)
        _bump()

    def read_camera_only(self, profile_id: str, image_size=None) -> Read:
        """The stored camera-only record for ``profile_id`` (and ``image_size`` when given), with
        :meth:`read`'s three answers."""
        data = _read_json(self.camera_only_path)
        if (data is None or any(k not in data for k in CAMERA_ONLY_REQUIRED_KEYS)
                or data.get('v') != FORMAT_VERSION or not is_camera_only(data)):
            return Read('none')
        if (data.get('fixture_id') != _sf.FIXTURE_ID
                or data.get('contract_hash') != _sf.contract_hash()
                or data.get('profile_id') != profile_id):
            return Read('contract_changed')
        if image_size is not None and list(data.get('image_size') or ()) != [int(v) for v in image_size]:
            return Read('contract_changed')
        return Read('ok', data)

    def read_baseline(self, profile_id: str, image_size=None) -> Read:
        """What the mat check measures against: a valid arm check, else a valid camera-only record;
        otherwise ``'contract_changed'`` when either is stale, else ``'none'``."""
        arm = self.read(profile_id, image_size)
        if arm.status == 'ok':
            return arm
        cam = self.read_camera_only(profile_id, image_size)
        if cam.status == 'ok':
            return cam
        if 'contract_changed' in (arm.status, cam.status):
            return Read('contract_changed')
        return Read('none')

    def baseline(self):
        """A store whose ``read`` is :meth:`read_baseline` (what ``mat_check.run`` is handed)."""
        return _BaselineStore(self)

    def retire_arm_check(self) -> bool:
        """Move a stored ``arm_check.json`` aside as :data:`RETIRED_ARM_CHECK_FILE` (a skip
        replaces it; nothing is deleted) and bump :func:`version`, so the arm model and the
        tower guard stop using it. ``False`` when there was none."""
        try:
            with _files:
                os.replace(self.path, os.path.join(self._dir, RETIRED_ARM_CHECK_FILE))
                _known[self.path] = None
        except FileNotFoundError:
            return False
        _fsync_dir(self._dir)
        _bump()
        return True

    def discard_camera_only(self) -> bool:
        """Remove the camera-only record (a real arm check was written) and bump :func:`version`.
        ``False`` when there was none, or when it cannot be removed, whatever the reason: then it stays. The arm check is written
        by now and comes first in every read, so that is no reason to call it lost."""
        try:
            _delete(self.camera_only_path)
        except OSError:
            return False
        _fsync_dir(self._dir)
        _bump()
        return True

    def write_mat_check_last(self, result: dict) -> None:
        _atomic_write_json(self.mat_check_path, result)

    def read_mat_check_last(self):
        return _read_json(self.mat_check_path)


class _BaselineStore:
    """:meth:`Store.baseline`: ``read`` answers :meth:`Store.read_baseline`."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def read(self, profile_id: str, image_size=None) -> Read:
        return self._store.read_baseline(profile_id, image_size)
