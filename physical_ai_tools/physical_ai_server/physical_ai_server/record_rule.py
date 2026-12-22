#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The record rule of a dataset (release 2.41.6, owner decisions D3, D4, D9).

Two rules pick a dataset's frames: ``phase`` (the round-5 slot sampler,
``capture_timeline.SlotSampler``) and ``grid`` (``capture_timeline.GridSampler``,
the rule inference uses: every source's newest sample at each slot instant).
``grid`` is the default; ``EDUBOTICS_RECORD_RULE=phase`` is the one-variable
rollback of recording. A dataset never mixes the two (D3, like D58): a ``grid``
session stamps the dataset it creates with ONE file,
``meta/edubotics_record_rule.json`` (exactly ``{"v":1,"record_rule":"grid"}``);
no file means ``phase`` (every dataset recorded before 2.41.6, and every
``phase`` session, which writes none — D9). The file lives under ``meta/``: it
is uploaded and downloaded with the dataset, part of the meta digest, and
ignored by LeRobot's loader and writer and the cloud training.

The safety rules of reading and writing the stamp are ``scene_provenance``'s
(lstat, a regular file only, ``O_NOFOLLOW | O_NONBLOCK``, a bounded read, a
``meta/`` inside the dataset; the temp file in the dataset root, fsync,
``os.replace``, the directory fsynced), re-implemented here so D58's module
stays as it is.

Stdlib only and free of package imports: the recorder, the Daten engine, the
edit worker and the sidecar load it, some of them by file path.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat

RULES = ('phase', 'grid')
ENV_VAR = 'EDUBOTICS_RECORD_RULE'
STAMP_RELPATH = 'meta/edubotics_record_rule.json'
STAMP_VERSION = 1
# The stamp is 28 bytes; a larger file is not ours and is never read whole.
STAMP_MAX_BYTES = 4096
_STAMP_KEYS = ('v', 'record_rule')
# In the dataset ROOT, outside meta/: a crash between write and rename never
# leaves a file the upload sends or the meta digest hashes.
_TMP_NAME = '.edubotics_record_rule.json.tmp'
# The value table of the variable: the scene-profile table's strip set
# (scene_split._PROFILE_STRIP, lockstep-tested), so a quoted .env value reads
# like an unquoted one.
_STRIP = ' \t\r\n\v\f"\''
_GRID_BYTES = json.dumps({'v': STAMP_VERSION, 'record_rule': 'grid'},
                         separators=(',', ':')).encode('utf-8')


def rule_from_env(value) -> str:
    """``'phase'`` iff ``value`` is a str that reads ``phase`` once blanks and
    quotes are stripped from both ends (any case); everything else, ``None``
    included, is ``'grid'`` (the code default equals the compose default, so a
    new image under an older compose records ``grid`` too)."""
    if isinstance(value, str) and value.strip(_STRIP).lower() == 'phase':
        return 'phase'
    return 'grid'


def resume_refused(then, now) -> bool:
    """True only when both rules are known and differ (refuse on proof)."""
    return then in RULES and now in RULES and then != now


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


def _read_rule(root):
    """``'phase'`` (no stamp) or ``'grid'``; raises ValueError (or OSError) for a
    stamp that is there but is not a valid one."""
    data = _stamp_bytes(root)
    if data is None:
        return 'phase'
    try:
        stamp = json.loads(data.decode('utf-8'))
    except RecursionError as e:              # a deeply nested 4 KB file
        raise ValueError('the stamp is nested too deeply') from e
    if not isinstance(stamp, dict) or set(stamp) != set(_STAMP_KEYS):
        raise ValueError('the stamp has other keys')
    if type(stamp['v']) is not int or stamp['v'] != STAMP_VERSION:
        raise ValueError('unknown stamp version')
    rule = stamp['record_rule']
    if not (type(rule) is str and rule in RULES):
        raise ValueError('unknown record rule')
    return rule


def dataset_rule(root, unreadable=None):
    """``'phase'`` (no stamp), ``'grid'``, or None (a file that is not a valid
    stamp: not a regular file, a symlink, too large, not JSON, nested too deep,
    other keys, an unknown ``v`` or rule, or a ``meta/`` outside the dataset).
    Never raises, but for an OSError that ``unreadable`` (``platform_compat``'s, true
    only on Windows) says kept a stamp from being read that is there: „unknown“ would
    let a session of the other rule into the dataset."""
    try:
        return _read_rule(root)
    except OSError as e:
        if unreadable is not None and unreadable(e):
            raise
        return None
    except (ValueError, UnicodeDecodeError):
        return None
    except Exception:  # noqa: BLE001 — a reader never raises
        return None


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


def write_stamp(root, rule) -> None:
    """Stamp a dataset as recorded under ``grid`` (the only rule ever written:
    a ``phase`` dataset is one without a stamp). Raises ValueError for any other
    ``rule`` (nothing written) and OSError for an I/O failure."""
    if rule != 'grid':
        raise ValueError('only the grid rule is ever stamped')
    _write_into_meta(root, _GRID_BYTES)


def copy_stamp_bytes(src_root, dst_root) -> bool:
    """The source's stamp file into ``dst_root`` byte for byte, unparsed (a
    later ``v`` survives a delete or a split). False when the source has none."""
    data = _stamp_bytes(src_root)
    if data is None:
        return False
    _write_into_meta(dst_root, data)
    return True


def copy_stamp(src_roots, dst_root) -> bool:
    """A Daten output carries its sources' rule: ONE source -> its bytes
    (:func:`copy_stamp_bytes`); several (they passed the merge check
    ``record_rule``) -> the grid stamp when all are ``grid``, nothing when all
    are ``phase``. Raises ValueError when several sources do not share one
    readable rule (nothing written). True when a stamp was written."""
    roots = list(src_roots)
    if len(roots) == 1:
        return copy_stamp_bytes(roots[0], dst_root)
    rules = {dataset_rule(r, unreadable=lambda error: True) for r in roots}
    if len(rules) != 1 or None in rules:
        raise ValueError('the sources were recorded under different record rules')
    if rules == {'phase'}:
        return False
    write_stamp(dst_root, 'grid')
    return True
