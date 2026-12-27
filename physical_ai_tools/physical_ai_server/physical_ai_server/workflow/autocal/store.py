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
  size (it then reads as absent), ``'other_arm'`` for one of another arm (below).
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

The legacy YAML files are never read and are left on disk. The calibration
directory is the caller's (the service resolves it); nothing here reads the
environment. Pure standard library.

**A file is replaced while nobody of this process reads it** (the native app).
Windows refuses to replace, move or delete a file that somebody has open, however
it is shared (``ERROR_ACCESS_DENIED``, measured on Windows Server 2025), and the
node reads these files once a second for its state: an arm check of five minutes
would be lost at the moment it is written. So a read and a replace take turns
(:data:`_files`), each for the moment of that one call. Another program's hold is
waited for as ``platform_compat`` does it: where the caller gave its thread the
time (``patience``), else the first refusal stands, raised to the caller.

**A file that is there and cannot be opened just now is no answer**, whatever the
reason (another program has it, no file handle is left, a bad block:
``platform_compat.unreadable``). Read as „none“ it would set the arm model back to
the nominal arm, and it would stay there until the next write, while the tower
guard, whose own read may have succeeded, keeps the calibrated arm's distance.
Only this process writes these files, so what it read or wrote last
(:data:`_known`) is what stands there. Before it has read a file once there is
nothing to know; the first read that then succeeds bumps :func:`version`, so
whoever took „none“ for an answer asks again.

**A step that has failed never counts.** What was written for it is deleted; where
another program has that file too, a note beside it says that it is void
(:func:`void_name`), and the native app's next start, which counts a record from
the moment it is written whole, leaves it out.

**A calibration belongs to one arm** (the native app; owner,
D-20261224-notice-another-arm). The V1's board has a number of its own. It is kept
in every record that is measured (``board``), and once the board at the cable has
said its own (:func:`connected`), a record with another one, or with none, answers
``'other_arm'`` to everybody: the arm model is nominal, the tower guard keeps the
distance of an arm nobody measured, no real program starts. Until then, and for a
board that has no number, nothing is compared. Nothing of another arm is written
over or taken away (:func:`_keep_another_arm_s`). The robots in schools know no
number: no key, no comparison.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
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
BOARD_KEY = 'board'                # the number of the arm's board, in a record of the native app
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
_files = threading.Lock()          # held for one read of a file, or one try to replace, move or delete it
_known: dict = {}                  # {path: what stands in it}, as this process read or wrote it last; under _files
_unanswered: set = set()           # read as „none“ although it gave no answer, and never read since; under _files
_void: set = set()                 # what lies there and counts for nothing in this process; under _files
_board: str | None = None          # the number of the board at the cable; None: nobody knows, and nothing is compared
_why_none: tuple = ('none', None)  # why there is no calibration, and the board that was said of (:func:`none_because`)


def version() -> int:
    """Bumped by every successful write of any :class:`Store` in this process."""
    return _version


def _bump():
    global _version
    with _lock:
        _version += 1


def connected(board) -> None:
    """The board at the cable has said its number (``None``: it has none). It stays until another one is said: a cable that
    is pulled says nothing about which arm comes next."""
    global _board
    if board != _board:
        _board = board
        _bump()


def board():
    """The number of the board at the cable, ``None`` while nobody knows it."""
    return _board


def none_because(why: str) -> None:
    """Why there is none while there is none, from whoever looked for one (the native app's start): ``'new_arm'``, there are
    some and none is of this arm; ``'not_taken'``, there is one and it could not be taken; ``'none'``."""
    global _why_none
    _why_none = why, _board


def measured_with(data: dict, number) -> dict:
    """A record as it is written: with the ``number`` of the board it was measured with."""
    return data if number is None else {**data, BOARD_KEY: number}


@dataclass(frozen=True)
class Read:
    status: str            # 'ok' | 'none' | 'contract_changed' | 'other_arm' (then with its data, for whoever keeps it), and
    #                        from ``read_baseline`` the words of ``none_because``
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


def _alone(operation, path: str, holds=None):
    """``operation`` while no read of this process is under way, after which ``path`` holds ``holds``; a wait
    between two tries holds up nobody."""
    def tried(*args):
        with _files:
            operation(*args)
            _known[path] = holds
            _void.discard(path)
    return tried


def _delete(path: str) -> None:
    """``os.unlink``, one try: nothing lies there afterwards, and that is known. Nor when nothing lay there."""
    with _files:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        _known[path] = None


def remember(path: str, holds) -> None:
    """What counts in ``path`` from now on, from whoever chose it (the native app's start); ``None``: nothing that lies there
    does, until something is written."""
    with _files:
        _known[path] = holds
        (_void.add if holds is None else _void.discard)(path)
    _bump()


def settle(path: str, judge) -> bool:
    """Ask again for what counts for nothing in ``path`` only because it gave no answer (:func:`remember`): ``judge(raw)`` says
    what it is worth, ``None`` for nothing. ``False``: it still gives none. What was written meanwhile counts as it is."""
    with _files:
        if path not in _void:
            return True
        try:
            with open(path, 'rb') as fh:
                holds = judge(fh.read())
        except (FileNotFoundError, NotADirectoryError):
            holds = None
        except OSError:
            return False
        _known[path] = holds
        if holds is not None:
            _void.discard(path)
    _bump()
    return True


def void_name(path: str, raw: bytes) -> str:
    """The note beside ``path`` that says: with this content it belongs to a step that has failed. (Windows
    writes a text's line ends its own way.)"""
    directory, name = os.path.split(path)
    mark = hashlib.sha256(b'\n'.join(raw.splitlines())).hexdigest()[:16]
    return os.path.join(directory, f'.{name}.{mark}.void')


def _take_back(path: str, raw: bytes) -> None:
    """Delete what a failed step wrote; the note where that is refused as well."""
    try:
        with _files:
            _void.add(path)
            os.unlink(path)
            _void.discard(path)
            _known.pop(path, None)
    except FileNotFoundError:
        _void.discard(path)
    except OSError:
        try:
            with open(void_name(path, raw), 'x', encoding='utf-8'):
                pass
        except OSError:
            pass


def kept_name(path: str, raw: bytes) -> str:
    """Where a record of another arm lies until that arm is back: ``arm_check.arm-<16 hex>.json``."""
    return f"{path.removesuffix('.json')}.arm-{hashlib.sha256(raw).hexdigest()[:16]}.json"


def _keep_another_arm_s(path: str, number) -> bool:
    """What lies in ``path`` was measured with another board than ``number``: it gets a name of its own, by which the native
    app's start finds it again. ``False``: nothing of another arm lies there."""
    try:
        with _files, open(path, 'rb') as fh:
            raw = fh.read()
        its = json.loads(raw).get(BOARD_KEY)
    except (OSError, ValueError, AttributeError):
        return False                    # nothing is there, or nobody can say whose it is
    if its is None or its == number:
        return False
    _pc.retry_busy(_alone(os.replace, path), path, kept_name(path, raw))
    _fsync_dir(os.path.dirname(path))
    _bump()
    return True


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
        # a scanner looks at what is new
        _pc.retry_busy(_alone(os.replace, path, json.loads(text)), tmp, path, wait_s=_pc.SCAN_WAIT_S)
    except BaseException:
        _take_back(tmp, text.encode('utf-8'))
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
    data, answered = _read_known(path)
    if answered:
        _bump()
    return data


def _read_known(path: str) -> tuple:
    """``(the object in the file or None, whether an earlier „none“ was no answer)``."""
    with _files:
        if path in _void:
            return None, False
        try:
            with open(path, encoding='utf-8') as fh:
                data = json.loads(fh.read())
        except OSError as e:
            if _pc.unreadable(e):
                if path not in _known:
                    _unanswered.add(path)
                return copy.deepcopy(_known.get(path)), False
            data = None
        except ValueError:
            data = None
        _known[path] = data = data if isinstance(data, dict) else None
        answered = path in _unanswered
        _unanswered.discard(path)
    return copy.deepcopy(data), answered


def arm_check_of(data, profile_id: str, image_size=None) -> Read:
    """What the object of an ``arm_check.json`` is worth for ``profile_id`` (and ``image_size`` when given)."""
    if data is None or any(k not in data for k in REQUIRED_KEYS) or data.get('v') != FORMAT_VERSION:
        return Read('none')
    return _of_this_contract(data, profile_id, image_size)


def camera_only_of(data, profile_id: str, image_size=None) -> Read:
    """The same for the object of a ``camera_only.json``."""
    if (data is None or any(k not in data for k in CAMERA_ONLY_REQUIRED_KEYS)
            or data.get('v') != FORMAT_VERSION or not is_camera_only(data)):
        return Read('none')
    return _of_this_contract(data, profile_id, image_size)


def baseline_of(arm: Read, cam: Read) -> Read:
    """:meth:`Store.read_baseline`'s answer, from the two."""
    if arm.status == 'ok':
        return arm
    if cam.status == 'ok':
        return cam
    return next((Read(status) for status in ('other_arm', 'contract_changed') if status in (arm.status, cam.status)), Read('none'))


def _of_this_contract(data, profile_id, image_size) -> Read:
    if (data.get('fixture_id') != _sf.FIXTURE_ID
            or data.get('contract_hash') != _sf.contract_hash()
            or data.get('profile_id') != profile_id):
        return Read('contract_changed')
    if image_size is not None and list(data.get('image_size') or ()) != [int(v) for v in image_size]:
        return Read('contract_changed')
    return Read('ok' if _board is None or data.get(BOARD_KEY) == _board else 'other_arm', data)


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
        _keep_another_arm_s(self.path, data.get(BOARD_KEY))
        _atomic_write_json(self.path, data)
        _bump()

    def read(self, profile_id: str, image_size=None) -> Read:
        """The stored arm check for ``profile_id`` (and ``image_size`` when given)."""
        return arm_check_of(_read_json(self.path), profile_id, image_size)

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
        _keep_another_arm_s(self.camera_only_path, data.get(BOARD_KEY))
        _atomic_write_json(self.camera_only_path, data)
        _bump()

    def read_camera_only(self, profile_id: str, image_size=None) -> Read:
        """The stored camera-only record for ``profile_id`` (and ``image_size`` when given), with
        :meth:`read`'s three answers."""
        return camera_only_of(_read_json(self.camera_only_path), profile_id, image_size)

    def read_baseline(self, profile_id: str, image_size=None) -> Read:
        """What the mat check measures against: a valid arm check, else a valid camera-only record;
        otherwise ``'contract_changed'`` when either is stale, else ``'none'``, or why there is none
        (:func:`none_because`)."""
        arm = self.read(profile_id, image_size)
        got = arm if arm.status == 'ok' else baseline_of(arm, self.read_camera_only(profile_id, image_size))
        if got.status != 'none' or _why_none[0] == 'none':
            return got
        why, its = _why_none
        return Read(why if its == _board else 'other_arm')       # what was said of one arm is not true of the next

    def baseline(self):
        """A store whose ``read`` is :meth:`read_baseline` (what ``mat_check.run`` is handed)."""
        return _BaselineStore(self)

    def retire_arm_check(self) -> bool:
        """Move a stored ``arm_check.json`` aside as :data:`RETIRED_ARM_CHECK_FILE` (a skip
        replaces it; nothing is deleted) and bump :func:`version`, so the arm model and the
        tower guard stop using it. ``False`` when there was none."""
        if _keep_another_arm_s(self.path, (_read_json(self.camera_only_path) or {}).get(BOARD_KEY)):
            return False
        try:
            _pc.retry_busy(_alone(os.replace, self.path), self.path, os.path.join(self._dir, RETIRED_ARM_CHECK_FILE))
        except FileNotFoundError:
            return False
        _fsync_dir(self._dir)
        _bump()
        return True

    def discard_camera_only(self) -> bool:
        """Remove the camera-only record (a real arm check was written) and bump :func:`version`.
        ``False`` when there was none, or when it cannot be removed, whatever the reason: then it stays. The arm
        check is written by now and comes first in every read, so that is no reason to call it lost."""
        try:
            if _keep_another_arm_s(self.camera_only_path, (_read_json(self.path) or {}).get(BOARD_KEY)):
                return False
            _pc.retry_busy(_alone(os.unlink, self.camera_only_path), self.camera_only_path)
        except OSError:
            return False
        _fsync_dir(self._dir)
        _bump()
        return True

    def take_back_camera_only(self) -> None:
        """The skip that wrote the record has failed: it never counts, whoever has the file open just now."""
        data = _read_json(self.camera_only_path)
        if data is not None:
            _take_back(self.camera_only_path, json.dumps(data, indent=1, sort_keys=True, allow_nan=False).encode('utf-8'))
            _bump()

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
