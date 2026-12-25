#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""v3.0-layout dataset curation on the Daten 2.0 engine (spec §D1, §D2).

The legacy ``DataEditor`` (data_editor.py) performs in-place surgery on the
LeRobot **v2.1** per-episode layout; running it on the recorder's **v3.0**
concatenated layout corrupts. This module is the v3.0 path —
``edit_worker.run_edit`` routes here unless ``meta/info.json`` POSITIVELY says
v2.x (``is_v21_dataset``).

Every operation is ONE engine primitive, ``v3_surgery.assemble``, which copies
data rows and video packets losslessly by STREAM COPY at episode boundaries
(no re-encode, no private LeRobot name — the old ``dataset_tools`` delegation
and its ``_copy_and_reindex_videos`` monkeypatch are gone):

* delete  = the complement of the chosen episodes, built into
  ``<dataset>.tmp_edit``, verified, swapped in (``.bak_edit``), re-checked,
  the bak dropped; restored on any failure;
* split   = the chosen episodes into a NEW dataset and the rest back into the
  original — two builds, both verified, promoted under a JOURNAL
  (``<ns>/.<name>.journal.json``) that makes the two promotions all or nothing
  even across a crash (``recover_split``);
* merge   = every episode of every source, in the given order, into a NEW
  dataset;
* union   = „Beide behalten": the three-way plan of the local and the hub copy
  against the last synced base (``dataset_sync.plan_keep_both`` over
  ``v3_surgery.episode_identity``), swapped in like a delete; the record of the
  hub copy is written so the result reads „changed" against that head.
* repair  = „Reparieren" (F1, 2026-12-11): a dataset a hard end left with its
  crash marker. Intact (``v3_surgery.integrity``): only the marker and the
  streaming encoder's temp folders go. Broken: its provably whole part
  (``v3_surgery.salvage``, the readable prefix of episodes) is rebuilt and
  swapped in like a delete; info.json and stats.json are recomputed by the
  engine, the old tree (its unreadable files and temp folders) goes with the
  swap, the marker with the promotion.

With generations (Windows, ``dataset_paths``) nothing is renamed: an output is built
in the dataset's next generation folder and ``hub_sync.swap_in`` points the dataset
at it; a split is two such swaps, and the second one decides both (``_promote_split``).

Every promoted output's record gets ``files`` (the sha256 of every file under
``data/``, ``meta/episodes/``, ``videos/`` — what the next upload checks the
local copy against). A swap and its record are one transaction
(``hub_sync.swap_in``, H-8).

``v3_surgery`` (pyarrow/PyAV, LeRobot inside its functions) is imported INSIDE
the functions that use it, never at module level (A18: deps-free loaders load
this file by path). Student-facing failures raise ``DataEditError`` whose
``str()`` is German (Rule §1) and whose ``code`` is the engine's
(``contract.JOB_FAIL_CODES``); the English cause goes to the logger.
"""

from __future__ import annotations

from contextlib import contextmanager
import functools
from functools import partial
import importlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import shutil
import sys
from typing import Callable, List, Optional

V3_CODEBASE_VERSION = 'v3.0'

# Suffixes of the swap: both live NEXT TO the dataset (same filesystem, so
# Path.rename is an atomic rename(2), never a copy).
_TMP_SUFFIX = '.tmp_edit'
_BAK_SUFFIX = '.bak_edit'
# = signal_status.DISK_CRITICAL_FLOOR_BYTES: what must stay free after a merge.
_DISK_FLOOR_BYTES = 1_000_000_000

ProgressFn = Optional[Callable[[str, int, int], None]]


class DataEditError(RuntimeError):
    """Curation failure whose str() is the student-facing German message and
    whose ``code`` is the machine code (``contract.JOB_FAIL_CODES``)."""

    def __init__(self, message, code='internal'):
        super().__init__(message)
        self.code = code


def _load_sibling(package, name):
    """A module of this package: by package name in the image, by file path when
    a deps-free loader gave the package no ``__path__`` (cached by key)."""
    try:
        return importlib.import_module(f'physical_ai_server.{package}.{name}')
    except ImportError:
        key = f'_edubotics_{package}_{name}'
        module = sys.modules.get(key)
        if module is None:
            path = Path(__file__).resolve().parent.parent / package / f'{name}.py'
            spec = importlib.util.spec_from_file_location(key, str(path))
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(key, None)
                raise
        return module


def _texts():
    return _load_sibling('daten', 'texts_de')


def _hub_sync():
    return _load_sibling('data_processing', 'hub_sync')


def _paths():
    return _load_sibling('data_processing', 'dataset_paths')


def _live(dataset) -> Path:
    """The folder with the dataset's files now (the stage holds its lock)."""
    return _paths().live_dir(dataset)


def _swap_failure_de(error):
    """A swap that failed: another program holds a file (Windows), or the general one."""
    if _paths().platform_compat.is_busy(error):
        return _texts().DATASET_FILE_BUSY_DE
    return 'Beim Ersetzen des Datensatzes ist ein Fehler aufgetreten.'


def _scene_provenance():
    """``scene_provenance`` (D58, stdlib only, the package root): by package name
    in the image, by file path when a deps-free loader gave the package no
    ``__path__`` (cached by key)."""
    try:
        return importlib.import_module('physical_ai_server.scene_provenance')
    except ImportError:
        key = '_edubotics_scene_provenance'
        module = sys.modules.get(key)
        if module is None:
            path = Path(__file__).resolve().parent.parent / 'scene_provenance.py'
            spec = importlib.util.spec_from_file_location(key, str(path))
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(key, None)
                raise
        return module


def _record_rule():
    """``record_rule`` (release 2.41.6, stdlib only, the package root): by
    package name in the image, by file path when a deps-free loader gave the
    package no ``__path__`` (cached by key)."""
    try:
        return importlib.import_module('physical_ai_server.record_rule')
    except ImportError:
        key = '_edubotics_record_rule'
        module = sys.modules.get(key)
        if module is None:
            path = Path(__file__).resolve().parent.parent / 'record_rule.py'
            spec = importlib.util.spec_from_file_location(key, str(path))
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(key, None)
                raise
        return module


def _default_logger() -> logging.Logger:
    logger = logging.getLogger('DataEditorV3')
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter('[%(levelname)s] %(message)s'))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


def _progress(progress: ProgressFn, stage: str, done: int, total: int) -> None:
    if progress is not None:
        try:
            progress(stage, done, total)
        except Exception:  # noqa: BLE001 — a progress line must never break an edit
            pass


def read_dataset_info(dataset_path: Path) -> dict:
    """Parse meta/info.json; {} when missing/unreadable (caller decides), with
    generations only when missing or damaged (``dataset_sync.read_json``)."""
    S = _load_sibling('data_processing', 'dataset_sync')
    return S.read_json(Path(dataset_path) / 'meta' / 'info.json') or {}


def is_v3_dataset(dataset_path: Path) -> bool:
    """True when meta/info.json declares the v3.0 codebase version."""
    version = read_dataset_info(dataset_path).get('codebase_version')
    return isinstance(version, str) and version.startswith('v3')


def is_v21_dataset(dataset_path) -> bool:
    """True ONLY when meta/info.json POSITIVELY declares a v2.x codebase version.

    The routing to the DESTRUCTIVE legacy in-place editor keys off THIS, never
    the negation of ``is_v3_dataset``: a v3.0 dataset with a missing or corrupt
    ``info.json`` (``read_dataset_info`` answers ``{}``) is NOT positively v2.1,
    so it routes here and fails in German instead of receiving v2.1 surgery
    (which once clobbered ``info.json`` to ``{}`` and reported success)."""
    version = read_dataset_info(dataset_path).get('codebase_version')
    return isinstance(version, str) and version.startswith('v2')


def dataset_dir_missing(dataset_path) -> bool:
    """True when the path is not an existing directory."""
    return not Path(dataset_path).is_dir()


def _derive_repo_id(dataset_path: Path) -> str:
    """``<ns>/<name>`` from the on-disk layout (``<root>/<ns>/<name>``)."""
    dataset_path = Path(dataset_path)
    parent = dataset_path.parent.name
    if parent and not parent.startswith('.'):
        return f'{parent}/{dataset_path.name}'
    return dataset_path.name


def surgery_message_de(error) -> str:
    """The German sentence of an engine refusal (§D1, §J.6)."""
    t = _texts()
    code = getattr(error, 'code', '')
    if code == 'unsupported':
        return t.UNSUPPORTED_DE
    if code == 'layout':
        return t.LAYOUT_DE
    if code == 'unaligned':
        return t.UNALIGNED_DE
    if code == 'incompatible':
        return t.incompatible_de([n for n in str(getattr(error, 'detail', '')).split(',') if n])
    if code == 'exists':
        return t.EXISTS_DE
    if code == 'verify_failed':
        return t.VERIFY_FAILED_DE
    return t.RUN_EDIT_FAILED_DE


def _as_edit_error(error, logger) -> DataEditError:
    logger.error(f'dataset edit refused by the engine: {error}')
    return DataEditError(surgery_message_de(error), code=getattr(error, 'code', 'internal'))


def _require_dataset(path: Path) -> int:
    """German pre-validation of an existing v3 dataset: returns total_episodes."""
    root = _live(path)
    if not root.is_dir():
        raise DataEditError(f'Datensatz-Ordner nicht gefunden: {path.name}', code='not_found')
    total = read_dataset_info(root).get('total_episodes')
    if not isinstance(total, int) or isinstance(total, bool) or total <= 0:
        raise DataEditError(
            'Der Datensatz enthält keine gültige Episodenzahl '
            '(meta/info.json) — er ist unvollständig oder beschädigt.', code='layout')
    return total


def _validate_indices(indices, total, *, verb='gelöscht') -> list:
    chosen = sorted({int(i) for i in indices})
    if not chosen:
        raise DataEditError('Keine Episoden zum Löschen ausgewählt.' if verb == 'gelöscht'
                            else 'Keine Episoden ausgewählt.')
    out_of_range = [i for i in chosen if i < 0 or i >= total]
    if out_of_range:
        raise DataEditError(
            f'Episoden {out_of_range} gibt es nicht — der Datensatz hat die '
            f'Episoden 0 bis {total - 1}.')
    if len(chosen) >= total:
        raise DataEditError(
            'Alle Episoden können nicht gelöscht werden — zum vollständigen '
            'Entfernen bitte den ganzen Datensatz löschen.' if verb == 'gelöscht' else
            'Es müssen Episoden im ursprünglichen Datensatz bleiben — wähle nicht alle aus.')
    return chosen


def _clear_stale(*paths: Path, logger) -> None:
    """What an earlier stage of this layout left. (With generations a backup is somebody's copy, and nobody's to remove.)"""
    for stale in paths:
        if stale.exists() and not (stale.name.endswith(_BAK_SUFFIX) and _paths().generations_on()):
            logger.warning(f'Removing stale edit artifact: {stale}')
            if stale.name.endswith(_BAK_SUFFIX):
                _load_sibling('data_processing', 'hub_sync').remove_backup(stale)
            else:
                shutil.rmtree(stale, ignore_errors=True)


def _build(out: Path, parts, repo_id, progress: ProgressFn, logger):
    """assemble + verify into ``out``; any failure removes ``out`` and raises a
    German DataEditError. D58: the output carries its sources' scene-camera
    stamp (one source: its bytes; several: their common stamp). 2.41.6: and
    their record-rule stamp the same way (several sources of different rules
    raise, so the edit fails closed)."""
    V = _load_sibling('data_processing', 'v3_surgery')
    H = _hub_sync()
    retry_busy = _paths().platform_compat.retry_busy
    unfinished = _load_sibling('data_processing', 'dataset_sync').unfinished_path(out)
    try:
        H.begin_build(out)
        if not _paths().generations_on():
            unfinished.touch()
        V.assemble(out, parts, repo_id,
                   progress=lambda stage, done, total: _progress(progress, 'copy', done, total))
        sources = list({id(s): s for s, _ in parts}.values())
        retry_busy(_scene_provenance().copy_stamp, [s.root for s in sources], out)
        retry_busy(_record_rule().copy_stamp, [s.root for s in sources], out)
        _progress(progress, 'verify', 0, 1)
        V.verify_or_raise(out, parts)
        _progress(progress, 'verify', 1, 1)
    except V.SurgeryError as e:
        H.discard(out)
        raise _as_edit_error(_or_damage(e, parts), logger) from e
    except Exception as e:  # noqa: BLE001 — the boundary to LeRobot/PyAV
        H.discard(out)
        logger.error(f'dataset edit build failed: {e!r}')
        t = _texts()
        raise DataEditError(t.failure_de(e, _paths().platform_compat, t.RUN_EDIT_FAILED_DE), code='internal') from e
    finally:
        if not out.exists():
            unfinished.unlink(missing_ok=True)


@contextmanager
def _or_discarded(*builds):
    """What is read after a build can be held too (Windows): the edit is refused then, and
    its builds go with it."""
    try:
        yield
    except OSError:
        if _paths().generations_on():
            for build in builds:
                _hub_sync().discard(build)
        raise


def _or_damage(error, parts):
    """A take the engine could not copy: its damage, noted for its dataset so that Daten offers „Reparieren“; else
    ``error`` itself (a video of somebody else's recorder that cannot be cut is no damage)."""
    V = _load_sibling('data_processing', 'v3_surgery')
    for source, episode in parts if error.code in ('layout', 'unaligned') else ():
        try:
            V.prove(source, episode)
        except V.SurgeryError as e:
            if e.code != 'unaligned':
                if getattr(source, 'dataset', None) is not None:
                    _load_sibling('data_processing', 'dataset_sync').note_damage(source.dataset)
                return e
    return error


def settle_edit(dataset, told=None) -> bool:
    """An edit of ``dataset`` that was cut off is finished or undone. The node does that at its start; a split's journal it
    could not read then waits, and the dataset looks like any other meanwhile. A lesson or an edit on it would be on one half,
    and go with it, or take the backup with the other half away. So both ask here first. True: the dataset is another one than
    the student saw. Raises when the journal cannot be read now either. The caller holds the lock. With generations one rename
    decides an edit, and only a split can leave something (``hub_sync.undo_splits_of``)."""
    if _paths().generations_on():
        _hub_sync().undo_splits_of(dataset, told)
        return False
    if not _load_sibling('data_processing', 'dataset_sync').edit_was_cut_off(dataset):
        return False
    seen = Path(dataset).exists()
    undone = recover_split(dataset) == 'back'
    _load_sibling('data_processing', 'hub_sync').recover(dataset)
    return undone or not seen


def _settle_first(*datasets):
    """Before an edit reads its datasets. The student chose episodes of what the page showed, so it is refused then."""
    if any([settle_edit(dataset) for dataset in datasets]):
        raise DataEditError(_texts().STALE_DE, code='stale')


def _is_taken(out: Path) -> bool:
    """A name for a new dataset: there is one, or only the backup of one, whose edit died between its two renames (it is on
    no page, and its backup went for the new one's sake), or a build that may be the other half of a split nobody could
    decide yet. (With generations none of that is ours, but the half of a split that died may turn out to be a dataset.)"""
    if _paths().generations_on():
        _hub_sync().settle(out)
    return _live(out).exists() or _load_sibling('data_processing', 'dataset_sync').edit_was_cut_off(out) or (
        not _paths().generations_on() and out.with_name(out.name + _TMP_SUFFIX).exists()
        and any(out.parent.parent.glob('*/.*.journal.json')))


def _open_source(path: Path, logger):
    V = _load_sibling('data_processing', 'v3_surgery')
    try:
        return V.Source(path)
    except V.SurgeryError as e:
        raise _as_edit_error(e, logger) from e


def _open_dataset(dataset: Path, logger, total=None):
    """A dataset of the student as the source of an edit. One whose episodes do not fit its data is refused, and Daten
    offers its repair."""
    try:
        src = _open_source(_live(dataset), logger)
        if total is not None and len(src.episodes) != total:
            raise DataEditError(_texts().LAYOUT_DE, code='layout')
    except DataEditError as e:
        if e.code == 'layout':
            _load_sibling('data_processing', 'dataset_sync').note_damage(dataset)
        raise
    src.dataset = dataset
    return src


def _rename_check(digest_before):
    """The swap's re-verify: the promoted tree is the verified one (cheap: the
    meta digest the verified tmp had)."""
    S = _load_sibling('data_processing', 'dataset_sync')

    def check(target):
        if S.meta_digest(target) != digest_before:
            raise DataEditError(_texts().VERIFY_FAILED_DE, code='verify_failed')
    return check


def _record_with_files(root, base_record, files, **extra) -> dict:
    """``base_record`` (or a fresh one for the folder's own id) with ``files``
    and ``extra`` set; ``None`` values remove a key."""
    S = _load_sibling('data_processing', 'dataset_sync')
    repo_id = S.folder_id(root)
    rec = dict(base_record) if base_record and _paths().same_id(base_record.get('repo_id'), repo_id) else {
        'v': S.RECORD_VERSION, 'repo_id': repo_id}
    rec['files'] = files
    for k, v in extra.items():
        if v is None:
            rec.pop(k, None)
        else:
            rec[k] = v
    return rec


def _private_in(source, rec, made_new=False) -> set:
    """Which takes of ``source``, by their place in it, were recorded with „Privat“ and are in no repository
    (``dataset_sync.private_takes``). ``made_new``: the takes go into another dataset, which has no repository yet; there
    every take of a private one is one of them."""
    S = _load_sibling('data_processing', 'dataset_sync')
    if made_new and (rec or {}).get('private') is True:
        rec = {'private': True}
    number = [int(row.get('episode_index', ep)) for ep, row in enumerate(source.episodes)]      # a repair has gaps
    private = set(S.private_takes(rec, number))
    return {ep for ep, n in enumerate(number) if n in private}


def _private_here(parts, private) -> dict:
    """The note for a content made of ``parts``; ``private``: ``{id(source): _private_in(...)}``."""
    return {'takes': [n for n, (source, ep) in enumerate(parts) if ep in private.get(id(source), ())]}


def _still_private(parts, rec) -> dict:
    """What an edit of a dataset in its place changes in that note."""
    if (rec or {}).get('private_here') is None:           # none, or every take is one
        return {}
    source = parts[0][0]
    return {'private_here': _private_here(parts, {id(source): _private_in(source, rec)})}


def _made_new(parts, whose, private) -> dict:
    """What the record of a NEW dataset says about who may see it: ``whose`` (``dataset_sync.made_of``), and which of its
    takes are only here."""
    note = _private_here(parts, private)
    return {**whose, 'private_here': note if note['takes'] or whose.get('private') else None}


def _swap(tmp: Path, target: Path, rec, logger, *, progress: ProgressFn = None):
    """tmp → target through hub_sync.swap_in (H-8), with the cheap re-check; a
    failure restores the original and raises German."""
    H = _hub_sync()
    S = _load_sibling('data_processing', 'dataset_sync')
    digest = S.meta_digest(tmp)
    _progress(progress, 'swap', 0, 1)
    try:
        H.swap_in(tmp, target, rec, _TMP_SUFFIX, _BAK_SUFFIX, check=_rename_check(digest),
                  progress=partial(_progress, progress, 'swap'))
    except DataEditError:
        raise
    except Exception as e:  # noqa: BLE001
        logger.error(f'Swap failed, the original dataset was restored: {e!r}')
        raise DataEditError(_swap_failure_de(e), code='internal') from e
    finally:
        S.unfinished_path(tmp).unlink(missing_ok=True)
    _progress(progress, 'swap', 1, 1)


def delete_episodes_v3(
    dataset_path: str,
    episode_indices: List[int],
    logger: Optional[logging.Logger] = None,
    progress: ProgressFn = None,
) -> int:
    """Delete episodes from a v3.0 dataset; returns the remaining episode count.

    tmp → verify → ``.bak_edit`` swap → re-check → drop bak; the original is
    untouched unless the swap fully succeeds. Raises DataEditError (German)."""
    logger = logger or _default_logger()
    src_path = Path(dataset_path).resolve()
    _progress(progress, 'prepare', 0, 1)
    _settle_first(src_path)
    total = _require_dataset(src_path)
    chosen = _validate_indices(episode_indices, total)
    tmp = _hub_sync().build_dir(src_path, _TMP_SUFFIX)
    _clear_stale(tmp, src_path.parent / (src_path.name + _BAK_SUFFIX), logger=logger)
    src = _open_dataset(src_path, logger, total)
    keep = [e for e in range(total) if e not in set(chosen)]
    _progress(progress, 'prepare', 1, 1)
    logger.info(f'delete_episodes_v3: removing {chosen} from {src_path} ({total} -> {len(keep)} episodes)')
    parts = [(src, e) for e in keep]
    _build(tmp, parts, _derive_repo_id(src_path), progress, logger)
    S = _load_sibling('data_processing', 'dataset_sync')
    with _or_discarded(tmp):
        old = S.record_that_counts(src_path)
        rec = _record_with_files(src_path, old, S.files_manifest(tmp), **_still_private(parts, old))
    _swap(tmp, src_path, rec, logger, progress=progress)
    logger.info(f'delete_episodes_v3: success, {len(keep)} episodes remain')
    return len(keep)


def split_episodes_v3(
    dataset_path: str,
    episode_indices: List[int],
    new_path: str,
    logger: Optional[logging.Logger] = None,
    progress: ProgressFn = None,
    display_name: Optional[str] = None,
) -> tuple:
    """Move the chosen episodes into a NEW dataset at ``new_path``; the rest stays
    under the original name (D11). Both outputs are built and verified first;
    then a JOURNAL makes the two promotions one transaction (R-19). Returns
    ``(kept, moved)``."""
    logger = logger or _default_logger()
    S = _load_sibling('data_processing', 'dataset_sync')
    src_path = Path(dataset_path).resolve()
    new_path = Path(new_path).resolve()
    _progress(progress, 'prepare', 0, 1)
    _settle_first(src_path)
    if _is_taken(new_path):
        raise DataEditError(_texts().EXISTS_DE, code='exists')
    total = _require_dataset(src_path)
    chosen = _validate_indices(episode_indices, total, verb='verschoben')
    src = _open_dataset(src_path, logger, total)
    rest = [e for e in range(total) if e not in set(chosen)]
    tmp_rest = _hub_sync().build_dir(src_path, _TMP_SUFFIX)
    tmp_new = _hub_sync().build_dir(new_path, _TMP_SUFFIX)
    bak = src_path.parent / (src_path.name + _BAK_SUFFIX)
    _clear_stale(tmp_rest, tmp_new, bak, logger=logger)
    if bak.exists() and not _paths().generations_on():        # an older one that does not go: undoing this split would put it back
        raise DataEditError(_texts().RUN_EDIT_FAILED_DE, code='internal')
    _progress(progress, 'prepare', 1, 1)
    new_path.parent.mkdir(parents=True, exist_ok=True)
    _build(tmp_new, [(src, e) for e in chosen], _derive_repo_id(new_path), progress, logger)
    try:
        _build(tmp_rest, [(src, e) for e in rest], _derive_repo_id(src_path), progress, logger)
    except DataEditError:
        _hub_sync().discard(tmp_new)
        raise
    with _or_discarded(tmp_rest, tmp_new):
        old_rec = S.record_that_counts(src_path)
        rec_rest = _record_with_files(src_path, old_rec, S.files_manifest(tmp_rest),
                                      **_still_private([(src, e) for e in rest], old_rec))
        rec_new = _record_with_files(new_path, None, S.files_manifest(tmp_new),
                                     display_name=display_name or None,
                                     **_made_new([(src, e) for e in chosen], S.made_of((old_rec, src_path)),
                                                 {id(src): _private_in(src, old_rec, made_new=True)}))
    records = {'path': rec_rest, 'new': rec_new}
    _progress(progress, 'swap', 0, 1)
    if _paths().generations_on():
        _promote_split(tmp_rest, tmp_new, records, logger, progress)
    else:
        journal = {'op': 'split', 'path': str(src_path), 'new': str(new_path), 'records': records}
        try:                                  # on the disk before the first name moves (hub_sync.swap_in)
            for build in (tmp_rest, tmp_new):
                _paths().platform_compat.fsync_tree(build, partial(_progress, progress, 'swap'))
            S.write_json_atomic(S.journal_path(src_path), journal)
            for build in (tmp_rest, tmp_new):                         # from here on the journal says it
                S.unfinished_path(build).unlink(missing_ok=True)
            src_path.rename(bak)
            tmp_rest.rename(src_path)
            tmp_new.rename(new_path)
        except Exception as e:  # noqa: BLE001 — the journal rolls it back right now
            logger.error(f'split promotion failed, rolling back: {e!r}')
            recover_split(src_path, journal)
            raise DataEditError(_swap_failure_de(e), code='internal') from e
        recover_split(src_path, journal)      # the roll forward: records promoted, bak and journal removed
    _progress(progress, 'swap', 1, 1)
    logger.info(f'split_episodes_v3: {len(chosen)} episodes -> {new_path.name}, {len(rest)} stay')
    return len(rest), len(chosen)


def _promote_split(tmp_rest, tmp_new, records, logger, progress=None):
    """A split's two promotions with generations, and ONE rename decides both: the old
    dataset's. The new one lies there whole and on the disk before it, and is nobody's until
    then (``hub_sync.part_of``), so no page ever shows an episode twice and a crash leaves
    nothing to decide."""
    H = _hub_sync()
    flushed = partial(_progress, progress, 'swap')
    try:
        H.part_of(tmp_new, tmp_rest.parent)
        H.swap_in(tmp_new, tmp_new.parent, records['new'], _TMP_SUFFIX, _BAK_SUFFIX, progress=flushed)
        H.swap_in(tmp_rest, tmp_rest.parent, records['path'], _TMP_SUFFIX, _BAK_SUFFIX, progress=flushed)
    except Exception as e:  # noqa: BLE001
        logger.error(f'split promotion failed: {e!r}')
        H.discard(tmp_rest)
        H.discard(tmp_new)
        raise DataEditError(_swap_failure_de(e), code='internal') from e
    try:
        H.settle(tmp_new.parent)
    except OSError as e:                                  # both datasets stand; the next stage or start does it
        logger.warning(f'split: the rest is finished later: {e!r}')


def repair_dataset_v3(
    dataset_path: str,
    logger: Optional[logging.Logger] = None,
    progress: ProgressFn = None,
    rebuild: bool = True,
) -> dict:
    """„Reparieren" (F1, 2026-12-11, review D-1, owner OD-B1 c): every take that
    can be proven whole, of a dataset a hard end or an old fault left damaged. The
    caller holds the dataset's stage lock and the Daten ``edit`` lease (nothing
    records into it).

    A dead session's note decides first (``save_journal.settle``): what it settles
    needs no judgement, no copy and no room. Without one the integrity gate judges.
    Then only the crash marker and the streaming encoder's temp folders go; nothing
    is rewritten. Damaged: the whole takes (``v3_surgery.salvage``) are rebuilt by
    the lossless engine into ``<dataset>.tmp_edit``, verified and swapped in like a
    delete (the record keeps every key but ``files``); a take whose copy does not
    decode is left out too. When nothing can be built, that is said and nothing is
    touched. ``rebuild=False`` (the node's boot judgement, or no room for a copy)
    never rebuilds.

    Returns ``{'intact', 'rebuilt', 'kept', 'lost', 'left_out'}``: ``left_out`` are
    the numbers (from 1) of the episodes that are gone, as the student knows them,
    ``lost`` how many; None when nothing was decided. Raises what this PC cannot do
    just now: then nobody decided anything."""
    logger = logger or _default_logger()
    V = _load_sibling('data_processing', 'v3_surgery')
    S = _load_sibling('data_processing', 'dataset_sync')
    src_path = Path(dataset_path).resolve()
    _progress(progress, 'prepare', 0, 1)
    settle_edit(src_path)
    root = _live(src_path)
    if not root.is_dir():
        raise DataEditError(f'Datensatz-Ordner nicht gefunden: {src_path.name}', code='not_found')

    def intact(kept, left_out=()):
        S.remove_encoder_strays(root)
        _paths().platform_compat.unlink_with_retry(S.session_marker_path(src_path))
        if S.own_record(src_path, S.folder_id(src_path)).get('damaged'):
            S.update_record(src_path, S.folder_id(src_path), damaged=None)
        return _repaired(True, kept, left_out)

    J = _load_sibling('data_processing', 'save_journal')
    settled = J.settle(src_path)
    if settled:
        logger.info(f'repair_dataset_v3: {src_path.name}: {settled} by its session\'s note')
    if settled in (J.WHOLE, J.KEPT, J.UNDONE):
        kept = read_dataset_info(root)['total_episodes']
        return intact(kept, [kept + 1] if settled == J.UNDONE else ())
    if S.holds_no_take(root):                             # an older release's, killed before its first save
        return intact(0)
    try:
        if settled == J.UNFIT:
            raise V.SurgeryError('broken', 'a whole take, and a small file that does not count it')
        kept = len(V.integrity(root).episodes)
        logger.info(f'repair_dataset_v3: {src_path.name} is intact')
        return intact(kept)
    except V.NotChecked as e:
        if e.pcs:
            raise
        logger.info(f'repair_dataset_v3: LeRobot does not load {src_path.name}, and nobody knows why ({e})')
    except V.SurgeryError as e:
        logger.info(f'repair_dataset_v3: {src_path.name} is damaged ({e})')
    if not rebuild:
        return {'intact': False, 'rebuilt': False, 'kept': None, 'lost': None, 'left_out': None}
    try:
        src = V.salvage(root, src_path.name, partial(_progress, progress, 'prepare'))
    except V.SurgeryError as e:
        logger.error(f'repair_dataset_v3: nothing to build {src_path.name} from ({e})')
        raise DataEditError(_texts().REPAIR_UNALIGNED_DE if e.code == 'unaligned' else _texts().REPAIR_IMPOSSIBLE_DE,
                            code=e.code) from e
    tmp = _hub_sync().build_dir(src_path, _TMP_SUFFIX)
    whole = list(range(len(src.episodes)))
    while True:
        _clear_stale(tmp, src_path.parent / (src_path.name + _BAK_SUFFIX), logger=logger)
        _progress(progress, 'prepare', 1, 1)
        logger.info(f'repair_dataset_v3: rebuilding {len(whole)} episodes of {src_path.name} '
                    f'(left out {src.left_out}, unreadable {src.skipped})')
        try:
            _build(tmp, [(src, ep) for ep in whole], _derive_repo_id(src_path), progress, logger)
            break
        except DataEditError as e:
            bad = {whole[part] for part in getattr(e.__cause__, 'parts', ())}
            if not bad or len(bad) == len(whole):
                raise
            whole = [ep for ep in whole if ep not in bad]
            src.left_out = sorted([*src.left_out, *(src.episodes[ep]['episode_index'] for ep in bad)])
    with _or_discarded(tmp):
        old = S.record_that_counts(src_path)
        rec = _record_with_files(src_path, old, S.files_manifest(tmp),
                                 **_still_private([(src, ep) for ep in whole], old))
    _swap(tmp, src_path, rec, logger, progress=progress)
    logger.info(f'repair_dataset_v3: success, {len(whole)} episodes kept, {len(src.left_out)} lost')
    return _repaired(False, len(whole), [n + 1 for n in src.left_out])


def _repaired(intact, kept, left_out) -> dict:
    return {'intact': intact, 'rebuilt': not intact, 'kept': kept, 'lost': len(left_out), 'left_out': list(left_out)}


def _is_whole(bak: Path, rest: Path) -> bool:
    """Has the backup every file its tables name, and every one directly in ``meta/`` that ``rest``, made from it, has?
    Nothing names the two stamps (``scene_provenance``, ``record_rule``), and a dataset without one is another kind. A
    folder that cannot be listed just now raises: it is no emptied one."""
    if not _load_sibling('data_processing', 'v3_surgery').has_its_files(bak):
        return False
    try:
        named = os.listdir(rest / 'meta')
    except FileNotFoundError:                                # it lost its tables: nothing left to compare with
        return True
    return {n for n in named if n.endswith('.json')} <= set(os.listdir(bak / 'meta'))


def _has_more(rest, files, bak) -> bool:
    """Was anything put into ``rest`` since the split wrote it? ``files``: the hashes of what it wrote, from the journal. A
    file that is gone is no more: an undo that was cut off had begun to remove it. Without the journal the takes say it; a
    dataset that does not open may hold the half of one, and that counts."""
    if files is not None:
        now = _load_sibling('data_processing', 'dataset_sync').files_manifest(rest)
        return any(files.get(path) != sha for path, sha in now.items())
    V = _load_sibling('data_processing', 'v3_surgery')
    here, before = V.takes_of(rest), V.takes_of(bak)
    return here is None or before is None or not before.holds_all(here)


def _is_the_other_half(new, files, bak, rest) -> bool:
    """Is what stands under the new name the split's, whatever was done with it since? An edit writes every file anew, so
    the takes say it: one of the moved ones, which the backup has and the rest has not. A download or a merge, also of the
    rest, may have taken the name of a split that died before its last rename. ``files``: what the split wrote, by the
    journal."""
    S = _load_sibling('data_processing', 'dataset_sync')
    if not bak.exists() or files and files.items() <= S.files_manifest(new).items():
        return True
    V = _load_sibling('data_processing', 'v3_surgery')
    here, before, stayed = (V.takes_of(root) if root.exists() else None for root in (new, bak, rest))
    return before is None or here is not None and any(
        before.where(here, ep) and not (stayed and stayed.where(here, ep)) for ep in here.rows)


def recover_split(dataset_path, note=None) -> Optional[str]:
    """Finish or undo a split from its journal (R-19, §D3). Once the new
    output is promoted it is rolled FORWARD (both records promoted, the bak
    removed). Until then it is rolled BACK (the original restored from
    ``.bak_edit``, both tmps removed, the prepared records dropped), also when the
    new output is nowhere or the journal is damaged: then only the bak is known to
    have its episodes.

    Never back over a dataset that has something the bak has not (2026-12-24). In a
    release before 2.41.14 the student went on with it after the worker had died, and
    the take he had recorded since went with the undo. What stands stays then. Whose
    takes are whose they say themselves (``v3_surgery.Takes``), no name and no time:
    what holds episodes that no dataset shows, the split's own build or else the
    whole bak, gets the new dataset's name, or a free one beside it. Nor back to half
    a bak: those releases removed it under its own name (``hub_sync.remove_backup``).

    The journal is removed either way. Returns ``'back'``, ``'forward'`` or None (no
    journal). ``note``: what the journal says, for the split that wrote it. One that
    is there and cannot be read just now raises and stays: it knows where the moved
    episodes are. Caller holds the lock. In the images' layout alone: with generations
    a split has no journal (``_promote_split``)."""
    _paths().only_in_the_images_layout('recover_split')
    S, H = _load_sibling('data_processing', 'dataset_sync'), _hub_sync()
    V = _load_sibling('data_processing', 'v3_surgery')
    src_path = Path(dataset_path)
    journal = S.journal_path(src_path)
    bak = src_path.parent / (src_path.name + _BAK_SUFFIX)
    if note is None and not journal.exists():
        return None
    j = note or S.read_json(journal)
    if j is None and not bak.exists():
        journal.unlink(missing_ok=True)
        return None

    def said(of, key, kind=dict):
        """What the journal says there, or nothing: a damaged one must not keep the episodes hidden for good."""
        return of[key] if isinstance((of or {}).get(key), kind) else None
    rest, moved = said(said(j, 'records'), 'path') or {}, said(said(j, 'records'), 'new') or {}
    files, moved_files = said(rest, 'files'), said(moved, 'files')
    new_path = Path(j['new']) if said(j, 'new', str) else None
    tmp_rest = src_path.parent / (src_path.name + _TMP_SUFFIX)
    tmp_new = new_path and new_path.parent / (new_path.name + _TMP_SUFFIX)
    stands = []                               # beside the dataset itself, on the disk before the bak goes

    def bak_is_whole():
        """One that is not was being thrown away."""
        return bak.exists() and _is_whole(bak, tmp_rest if tmp_rest.exists() else src_path)

    @functools.lru_cache(None)
    def the_rest_stands():
        """Is what stands the rest, whatever came since? Only an edit rewrites its files, and that wrote its own record. One
        answer is enough: nobody asks before an undo has put the backup there."""
        return src_path.exists() and files is not None and files.items() <= S.files_manifest(src_path).items()

    def keep_the_rest():
        if (S.read_record(src_path) or {}).get('files') != files:       # else an upload since wrote a newer one
            S.write_record(src_path, rest)
    if new_path and new_path.exists() and not tmp_new.exists() and (
            note is not None or _is_the_other_half(new_path, moved_files, bak, src_path)):
        if note is not None or the_rest_stands():                       # roll forward
            keep_the_rest()
        if moved_files and S.read_record(new_path) is None and (        # it may have been used since, or be another one
                note is not None or moved_files.items() <= S.files_manifest(new_path).items()):
            S.write_record(new_path, moved)
        stands.append(new_path)
        outcome = 'forward'
    elif bak.exists() and (not src_path.exists() or (bak_is_whole() and not _has_more(src_path, files, bak))):
        trash = src_path.with_name(src_path.name + H.TRASH_SUFFIX)      # roll back, in two renames: never half a dataset
        if src_path.exists():
            shutil.rmtree(trash, ignore_errors=True)
            src_path.rename(trash)
        bak.rename(src_path)
        if files is not None and (S.read_record(src_path) or {}).get('files') == files:
            S.update_record(src_path, S.folder_id(src_path), files=None,     # and the numbers are the rest's
                            **({'private_here': {'from': 0}} if S.hides(rest) or S.hides(moved) else {}))
        shutil.rmtree(trash, ignore_errors=True)
        outcome = 'back'
    else:
        outcome = 'forward'
        # Another dataset took the name, that was free for the moment, and only the bak has the rest: the rest is still a
        # build, or its files are gone. An edit would have cleared the bak away before it rewrote them.
        stranger = bak.exists() and not the_rest_stands() and bool(
            tmp_rest.exists() or files is not None or H.are_strangers(src_path, bak))
        was = moved or (None if stranger else S.record_that_counts(src_path))
        if stranger:
            H.disown(src_path)
        elif the_rest_stands():
            keep_the_rest()
        # Not when everything of it stands there, for he loaded the online version since.
        shown, was_there = (V.takes_of(root) if root.exists() else None for root in (src_path, bak))
        if bak_is_whole() and not (shown and was_there and shown.holds_all(was_there)) and (
                stranger or not (tmp_new and tmp_new.exists() and V.has_its_files(tmp_new))):
            if tmp_new:                       # the bak has its episodes too
                shutil.rmtree(tmp_new, ignore_errors=True)
            stands.append(H.keep_under_a_name(bak, new_path or src_path, was, src_path))
    build = V.takes_of(tmp_new) if tmp_new and tmp_new.exists() else None
    if build:
        here = V.takes_of(src_path) if src_path.exists() else None
        # Undone, or no name had moved. While the rest stands they had, though each may have an equal in it.
        if here and not the_rest_stands() and here.holds_all(build):
            outcome = 'back'
        else:
            if src_path.exists():             # first: a start cut off here finds the build alone, and not the bak as well
                H.drop_backup(bak, src_path, tmp_new)
            H.keep_under_a_name(tmp_new, new_path, moved, src_path)
    if src_path.exists():                     # else the bak is a later edit's, and all there is of the rest (hub_sync.recover)
        H.drop_backup(bak, src_path, *stands)
    for build in filter(None, (tmp_new, tmp_rest)):
        shutil.rmtree(build, ignore_errors=True)
        S.unfinished_path(build).unlink(missing_ok=True)
    journal.unlink(missing_ok=True)
    return outcome


def _refuse_incompatible(sources):
    """Every dataset the student chose is judged, before anybody asks which of its takes go in: the engine's own check
    (``v3_surgery.assemble``) sees only those that give one."""
    bad = [check for ok, check in _load_sibling('data_processing', 'v3_surgery').check_compatible(sources) if not ok]
    if bad:
        raise DataEditError(_texts().incompatible_de(bad), code='incompatible')


def _each_take_once(sources, private=None) -> tuple:
    """``(parts, doubles)`` of a merge: every take of every source in order, but one that an earlier source has. The same
    take has the same rows, the same pictures (``v3_surgery.Takes``, the identity of „Beide behalten“) and the same task
    in every frame: its text is trained on. One that a source has twice stays twice, as there (``dataset_sync.plan_keep_both``).
    ``private`` (``_private_here``): the one that stays is private when the one left out was."""
    V = _load_sibling('data_processing', 'v3_surgery')
    known, parts, doubles = [], [], 0
    for source in sources:
        takes = V.Takes(source)

        def same(other, ep):
            return [e for e in other.where(takes, ep) if V.tasks_of(other.src, e) == V.tasks_of(source, ep)]
        for ep in range(len(source.episodes)):
            earlier = max((len(same(other, ep)) for other in known), default=0)
            if earlier and sum(e < ep for e in same(takes, ep)) < earlier:
                doubles += 1
                for other in known if ep in (private or {}).get(id(source), ()) else ():
                    private[id(other.src)].update(same(other, ep))
            else:
                parts.append((source, ep))
        known.append(takes)
    return parts, doubles


def _room_for(parts, folder):
    """A merge writes the takes it keeps, not its sources: refused when they do not fit, before anything is written."""
    files_below = _paths().platform_compat.files_below
    frames, need = {}, 0
    for source, ep in parts:
        kept = frames.setdefault(id(source), [source, 0])
        kept[1] += int(source.episodes[ep]['length'])
    for source, kept in frames.values():
        size = sum(path.stat().st_size for path in files_below(source.root))
        need += size * kept // max(1, sum(int(row['length']) for row in source.episodes))
    free = _hub_sync()._disk_free(folder)
    if free - need < _DISK_FLOOR_BYTES:
        raise DataEditError(_texts().disk_edit_de(free, need), code='disk')


def merge_datasets_v3(
    dataset_paths: List[str],
    output_path: str,
    logger: Optional[logging.Logger] = None,
    progress: ProgressFn = None,
    display_name: Optional[str] = None,
) -> tuple:
    """Merge v3.0 datasets, every episode in the given order, into a NEW dataset
    at ``output_path`` (the target must not exist), a take that several of them have
    once (:func:`_each_take_once`). Returns ``(episodes, doubles left out)``."""
    logger = logger or _default_logger()
    S = _load_sibling('data_processing', 'dataset_sync')
    if not dataset_paths or len(dataset_paths) < 2:
        raise DataEditError('Zum Zusammenführen müssen mindestens zwei Datensätze ausgewählt sein.')
    sources = [Path(p).resolve() for p in dataset_paths]
    out = Path(output_path).resolve()
    there = _live(out)
    _progress(progress, 'prepare', 0, 1)
    _settle_first(*sources)
    if _is_taken(out) and (not there.is_dir() or any(there.iterdir())):
        raise DataEditError(_texts().EXISTS_DE, code='exists')
    if any(out == p or p in out.parents for p in sources):
        raise DataEditError('Der Ziel-Ordner darf keiner der Quell-Datensätze sein.')
    for p in sources:
        if not p.is_dir():
            raise DataEditError(f'Datensatz-Ordner nicht gefunden: {p.name}', code='not_found')
        _require_dataset(p)
    srcs = [_open_dataset(p, logger) for p in sources]
    _refuse_incompatible(srcs)                                 # also one of which every take turns out to be a double
    records = [S.record_that_counts(p) for p in sources]
    private = {id(src): _private_in(src, rec, made_new=True) for src, rec in zip(srcs, records)}
    parts, doubles = _each_take_once(srcs, private)
    _room_for(parts, out.parent)
    if there.exists():
        there.rmdir()                                          # an empty leftover directory
    tmp = _hub_sync().build_dir(out, _TMP_SUFFIX)
    _clear_stale(tmp, logger=logger)
    out.parent.mkdir(parents=True, exist_ok=True)
    _progress(progress, 'prepare', 1, 1)
    logger.info(f'merge_datasets_v3: merging {len(sources)} datasets ({len(parts)} episodes, {doubles} doubles left out) into {out}')
    _build(tmp, parts, _derive_repo_id(out), progress, logger)
    with _or_discarded(tmp):
        rec = _record_with_files(out, None, S.files_manifest(tmp), display_name=display_name or None,
                                 **_made_new(parts, S.made_of(*zip(records, sources)), private))
    _swap(tmp, out, rec, logger, progress=progress)
    logger.info(f'merge_datasets_v3: success ({len(parts)} episodes)')
    return len(parts), doubles


def union_episodes_v3(
    dataset_path: str,
    hub_copy_path: str,
    base_copy_path: Optional[str],
    logger: Optional[logging.Logger] = None,
    progress: ProgressFn = None,
    hub_sha: Optional[str] = None,
    hub_trees: Optional[dict] = None,
    hub_private: Optional[bool] = None,
) -> dict:
    """„Beide behalten" (§E10): the THREE-WAY merge of the local copy and the hub
    copy against the base (the record's ``hub_sha``; ``base_copy_path`` None =
    no base → the union by multiplicity), by episode identity (data rows AND
    video packets). Built into ``<dataset>.tmp_edit``, verified, swapped in like
    a delete; the record of the HUB copy is written (``hub_sha``/``hub_trees``
    of that head, its meta digest, ``files`` of the result) so the result reads
    „changed" until its upload. The hub and base copies are removed."""
    logger = logger or _default_logger()
    S = _load_sibling('data_processing', 'dataset_sync')
    V = _load_sibling('data_processing', 'v3_surgery')
    src_path = Path(dataset_path).resolve()
    hub_path = Path(hub_copy_path).resolve()
    base_path = Path(base_copy_path).resolve() if base_copy_path else None
    _progress(progress, 'prepare', 0, 1)
    try:
        _settle_first(src_path)
        loc = _open_dataset(src_path, logger)
        hub = _open_source(hub_path, logger)
        base = _open_source(base_path, logger) if base_path else None
        _refuse_incompatible([loc, hub])
        try:
            lid = [V.episode_identity(loc, e) for e in range(len(loc.episodes))]
            hid = [V.episode_identity(hub, e) for e in range(len(hub.episodes))]
            bid = [V.episode_identity(base, e) for e in range(len(base.episodes))] if base else None
        except V.SurgeryError as e:
            raise _as_edit_error(e, logger) from e
        plan = S.plan_keep_both(lid, hid, bid)
        parts = [(loc if side == 'L' else hub, i) for side, i in plan]
        tmp = _hub_sync().build_dir(src_path, _TMP_SUFFIX)
        _clear_stale(tmp, src_path.parent / (src_path.name + _BAK_SUFFIX), logger=logger)
        _progress(progress, 'prepare', 1, 1)
        _build(tmp, parts, _derive_repo_id(src_path), progress, logger)
        with _or_discarded(tmp):
            old = S.record_that_counts(src_path)
            mine = _private_here(parts, {id(loc): {e for e in _private_in(loc, old) if lid[e] not in hid}})
            rec = _record_with_files(
                src_path, None, S.files_manifest(tmp), hub_sha=hub_sha or None, hub_trees=hub_trees or None,
                local_digest=S.meta_digest(hub_path), synced_at=S.now_iso(),
                display_name=old.get('display_name') if old else None,
                private=S.known_private(hub_private, old.get('private')),
                private_here=mine if mine['takes'] else None)
        _swap(tmp, src_path, rec, logger, progress=progress)
    finally:
        shutil.rmtree(hub_path, ignore_errors=True)
        if base_path is not None:
            shutil.rmtree(base_path, ignore_errors=True)
    n_local = sum(1 for side, _ in plan if side == 'L')
    logger.info(f'union_episodes_v3: {len(plan)} episodes ({n_local} here, {len(plan) - n_local} from the hub)')
    return {'episodes': len(plan), 'local': n_local, 'from_hub': len(plan) - n_local,
            'three_way': base is not None}
