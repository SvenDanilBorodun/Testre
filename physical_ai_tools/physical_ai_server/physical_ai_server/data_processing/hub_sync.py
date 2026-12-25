#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Daten 2.0 — the dataset's transactions on disk and on Hugging Face (spec §C2,
§D3, §E2, §E3, §E10).

* ``hub_view``: what the sync decision reads of a repo — main's head, the tree
  ids and last commits of ``data/``, ``meta/``, ``videos/`` (one
  ``list_repo_tree(expand=True)``), the recursive file listing on demand.
* ``upload``: EVERY upload of a dataset is ONE guarded commit — the local gate
  (crash marker, the record's ``files``, ``v3_surgery.integrity``), the
  namespace, the permission against the head the caller's decision saw, the
  exact check of every file a content decision assumed equal, the bytes
  (``preupload_lfs_files`` per file), ONE ``create_commit(parent_commit=head)``
  with the marker ``[edubotics:<meta digest[:16]>]`` FIRST in its title and the
  orphan deletes in the same commit, the read-back at the returned commit (its
  value is never trusted: huggingface_hub's no-op path returns main's current
  head with no parent check, G-1), the ``v3.0`` training pointer moved only to
  main's current head while main holds our data, the record. A failure is
  classified by RE-READING the hub, never by a status code.
* ``download``: the ONE dataset download (S-2) the Daten download worker runs —
  modes ``new`` | ``replace`` | ``copy`` (the page), ``sync`` (the recorder's
  D14/D7), ``keep`` | ``base`` („Beide behalten"); every file checked against
  the hub's ``lfs.sha256`` / git sha1 (audit m5), swapped in with its record.
* ``stage_lock`` / ``swap_in`` / ``recover``: the per-stage lock file (R-19,
  G-3) and the swap of a verified tmp copy into place together with the record
  that describes it (H-8), finished or undone from the rename state alone. With
  generations (Windows, ``dataset_paths``) the copy is built where it stays and
  the pointer's replacement is the swap: ``begin_build``, ``swap_in``, ``settle``.
* ``remember_identical``: the sync record of a dataset WITHOUT one that is
  provably identical to its hub copy (T2-1, „remember the state first“) — the
  library's background step, so a later local edit reads „changed“.

``huggingface_hub`` is imported inside the functions that use it, never at
module level (A18: the deps-free loaders stub it with a fixed attribute list,
and the sidecar must not pay for it). The stdlib siblings (``dataset_sync``,
``v3_surgery``) are reached through ``_sibling``: by package name in the image,
by file path when a deps-free loader gave the package no ``__path__``.
"""

from __future__ import annotations

try:
    import fcntl
except ImportError:                    # Windows: platform_compat.lock_file
    fcntl = None
import hashlib
import importlib
import importlib.util
import itertools
import json
import os
from pathlib import Path
import shutil
import sys
import time


def _sibling(name):
    """A sibling module of this package: by package name in the image, by file
    path when a deps-free test loader gave the package no ``__path__``."""
    try:
        return importlib.import_module(f'physical_ai_server.data_processing.{name}')
    except ImportError:
        key = f'_edubotics_dp_{name}'
        module = sys.modules.get(key)
        if module is None:
            spec = importlib.util.spec_from_file_location(key, str(Path(__file__).with_name(f'{name}.py')))
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(key, None)
                raise
        return module


S = _sibling('dataset_sync')
P = _sibling('dataset_paths')
PC = P.platform_compat
TOKENS = _sibling('hf_token_store')

# The tmp/bak/trash suffixes of a dataset's transactions (contract.RESERVED_SUFFIXES).
COPY_SUFFIXES = ('.tmp_keep', '.tmp_base')            # „Beide behalten“, in both layouts
TMP_SUFFIXES = ('.tmp_sync', *COPY_SUFFIXES, '.tmp_edit')
BAK_SUFFIXES = ('.bak_sync', '.bak_edit')
TRASH_SUFFIX = '.trash_edit'
NAME_MAX = 96                              # of a dataset's name (contract.DATASET_PART_RE)
# = contract.TAG / TAG_RETRIES / READBACK_TRIES (lockstep-tested). LeRobot 0.5.1
# trains at revision CODEBASE_VERSION == 'v3.0'.
TAG = 'v3.0'
TAG_RETRIES = 3
READBACK_TRIES = 3
# = signal_status.DISK_START_FLOOR_BYTES: a download must leave room to record.
DISK_START_FLOOR_BYTES = 3_000_000_000
# A download's connection was lost: the next try after this pause; so many tries without a new file (_fetch).
FETCH_PAUSE_S = 10.0
FETCH_TRIES = 10
DOWNLOAD_MODES = ('new', 'replace', 'copy', 'sync', 'keep', 'base')
UNSET = object()
# T2-1: a stage waits this long for a dataset lock held only briefly — the library's
# remember step holds it for a check and one record write (milliseconds), far less than
# any stage — so that step never refuses a stage; another stage is still refused.
STAGE_LOCK_WAIT_S = 1.0
_STAGE_LOCK_POLL_S = 0.02


class Refused(Exception):
    """A refusal of the hub side; ``code`` is the machine code (``namespace``,
    ``hub_changed``, ``hub_differs``, ``in_session``, the local gate's ``damaged``,
    ``not_known``, ``not_checked`` and ``local_broken``, or a download code:
    ``exists``, ``stale``, ``invalid``, ``disk``, ``broken``,
    ``old_format``, ``other_robot``, ``unsupported``, ``not_found``,
    ``tmp_stuck``); ``extra`` carries numbers a caller may show
    (``free``/``need``)."""

    def __init__(self, code, detail='', **extra):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code = code
        self.detail = detail
        self.extra = extra


# ── the per-stage lock and the swap transaction ─────────────────────────────

def stage_lock(root, wait_s=None):
    """``<ns>/.<name>.lock``, locked exclusively, held by the process of
    ONE stage (G-3: a job never holds it across its child stages — a flock is per
    open file, so its own child stage would fail). Returns the fd; raises
    ``BlockingIOError`` when another stage/process still owns it after
    ``wait_s`` (default ``STAGE_LOCK_WAIT_S``; 0 = never wait). Each attempt
    opens the lock file anew and keeps a lock only on the file that is still at
    the path (a whole-dataset delete unlinks it; a lock on the old file would
    exclude nobody). The kernel releases it when the process dies."""
    root = Path(root)
    root.parent.mkdir(parents=True, exist_ok=True)
    path = S.lock_path(root)
    deadline = time.monotonic() + max(0.0, STAGE_LOCK_WAIT_S if wait_s is None else float(wait_s))
    while True:
        fd = _open_lock(path)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                PC.lock_file(fd)
        except BlockingIOError:
            os.close(fd)
            if time.monotonic() >= deadline:
                raise
            time.sleep(_STAGE_LOCK_POLL_S)
            continue
        if _is_the_file_at(fd, path):
            return fd
        os.close(fd)                                      # unlinked meanwhile: lock the file that is there now


def _open_lock(path):
    try:
        return PC.retry_busy(os.open, path, os.O_RDWR | os.O_CREAT, 0o644, wait_s=STAGE_LOCK_WAIT_S)
    except OSError as e:
        if PC.is_busy(e):                                 # Windows: removed, and somebody still has it open
            raise BlockingIOError(e.errno, 'the lock file is held') from e
        raise


def _is_the_file_at(fd, path):
    if PC.WINDOWS:                                        # an open file keeps its name there
        return True
    try:
        st = os.stat(path)
    except OSError:
        return False
    own = os.fstat(fd)
    return (own.st_dev, own.st_ino) == (st.st_dev, st.st_ino)


def release_lock(fd):
    try:
        if fcntl is None:
            PC.unlock_file(fd)
    except OSError:                                       # the close frees it all the same
        pass
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def swap_in(tmp, target, rec, tmp_suffix, bak_suffix, check=None, progress=None):
    """``tmp`` → ``target`` with the record made true in the same transaction
    (H-8): the record that will describe ``target`` is written first as
    ``.<name>.sync.next.json`` (it names the swap's tmp/bak suffixes), then
    ``target → bak``, ``tmp → target``, the record promoted, the crash marker
    removed (H-1: the content it warned about is gone), the bak dropped.
    ``rec`` None writes no record. ``check(target)`` (optional) re-verifies the
    promoted tree before the record is promoted; a failure rolls the swap back
    and re-raises. ``recover`` finishes or undoes any break. With generations no
    folder is renamed (``_swap_generation``).

    Nothing old goes before the new is on the disk (2026-12-24): ``tmp`` is flushed
    before it gets the name, and the names before the bak goes. The system writes a
    new file up to half a minute late, but its name and the removal of an old one
    within seconds: a power cut soon after an edit took the whole dataset, and the
    page had said done. ``progress(done, total)``: the files flushed."""
    if P.generations_on():
        _swap_generation(tmp, target, rec, check, progress)
        return
    target = Path(target)
    nxt = S.record_next_path(target)
    bak = Path(f'{target}{bak_suffix}') if target.exists() else None
    promoted = False
    try:
        PC.fsync_tree(tmp, progress)
        S.write_json_atomic(nxt, {'record': rec, 'tmp': tmp_suffix, 'bak': bak_suffix})
        if bak:
            remove_backup(bak)
            target.rename(bak)
        Path(tmp).rename(target)
        promoted = True
        if check is not None:
            check(target)
        PC.fsync_folder(target.parent)
    except BaseException:
        # roll back: the old copy (or nothing) at target, no next record, no tmp
        if promoted:
            shutil.rmtree(target, ignore_errors=True)
        if bak and bak.exists() and not target.exists():
            bak.rename(target)
        nxt.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    _promote_next(target, nxt)
    if bak:
        remove_backup(bak)


def remove_backup(bak):
    """``X.bak_*`` goes, but first it loses its name, in one rename: what is called a backup is whole at any moment, and
    whoever finds one may go back to it. Its removal was cut off once, a split was undone afterwards, and the half that was
    left of the backup took the place of a whole dataset (2026-12-24). What is left of ``X.trash_edit`` is nobody's dataset
    and goes at the next start, or with the next backup of ``X``."""
    P.only_in_the_images_layout('remove_backup')
    bak = Path(bak)
    if not bak.exists():
        return
    trash = bak.with_name(bak.name.removesuffix(bak.suffix) + TRASH_SUFFIX)
    shutil.rmtree(trash, ignore_errors=True)
    try:
        bak.rename(trash)
        PC.fsync_folder(bak.parent)
    except OSError:                                   # it stays, and it is whole
        return
    shutil.rmtree(trash, ignore_errors=True)


def keep_under_a_name(holder, dataset, old, origin=None):
    """``holder``, a backup or a build that has takes no dataset shows, becomes a dataset: under the name of ``dataset``, or the
    first one beside it that nobody has. ``old`` is the record of what it was: its title goes with it, numbered like the
    name, and whether it is private (``dataset_sync.made_of``; ``origin``: the dataset its takes are from, when that is
    another one). Nothing it says about the hub holds for another name."""
    P.only_in_the_images_layout('keep_under_a_name')
    dataset, n = Path(dataset), 1
    name = dataset
    while name.exists() or (n > 1 and S.edit_was_cut_off(name)):
        n += 1
        name = dataset.with_name(f'{dataset.name[:NAME_MAX - len(str(n)) - 1]}_{n}')
    rec = {'v': S.RECORD_VERSION, 'repo_id': S.folder_id(name), 'files': S.files_manifest(holder),
           **S.made_of((old, origin or dataset))}
    if (old or {}).get('display_name'):
        rec['display_name'] = old['display_name'] + (f' {n}' if n > 1 else '')
    S.write_record(name, rec)
    Path(holder).rename(name)
    PC.fsync_folder(name.parent)
    return name


def are_strangers(dataset, bak):
    """Do they share no take? An edit keeps at least one, so a dataset always shares one with its own backup. None: one of
    them says nothing."""
    V = _sibling('v3_surgery')
    here, before = V.takes_of(dataset), V.takes_of(bak)
    return None if here is None or before is None else not any(before.where(here, ep) for ep in here.rows)


def disown(dataset):
    """A dataset recorded under the name of another one, invisible for the moment, was given that one's record. Its files and
    its state online are not this dataset's, and the upload refused it for good."""
    rec = S.read_record(dataset)
    if rec and not (rec.get('files') and rec['files'].items() <= S.files_manifest(dataset).items()):
        S.write_record(dataset, {k: v for k, v in rec.items() if k in ('v', 'repo_id', 'display_name', 'private')} | (
            {'private_here': {'from': 0}} if S.hides(rec) else {}))         # the numbers are the other one's


def _build_of(bak) -> Path:
    return bak.with_suffix(bak.suffix.replace('.bak_', '.tmp_'))


def _is_anothers(bak, target, begun=False) -> bool:
    """Is ``bak`` no older self of the ``target`` that stands beside it? A release before 2.41.14 let the student record or
    merge a new dataset under a name that was free for the moment, and the backup is all there is of the old one. While the
    swap's build is there the target is not its result: it is what the build was made from, and has its takes, or it is
    another dataset. Half a build says that no swap had begun, unless its note is there (``begun``). Without one a backup
    that is not whole was being thrown away."""
    V, build = _sibling('v3_surgery'), _build_of(bak)
    if build.exists() and (begun or V.has_its_files(build)):
        here, build = V.takes_of(target), V.takes_of(build)
        if here and build:
            return not here.holds_all(build)
    elif bak.suffix == '.bak_sync' or not V.has_its_files(bak):
        return False                                      # the online version came, asked for: it may share none
    return are_strangers(target, bak) is not False


def _only_here(build) -> bool:
    """Has a whole build, whose name nobody has, a take that no dataset beside it has, nor a backup? Then it is no litter: a
    split died before its last rename, and what told so is gone, for the student split again or deleted the dataset. But
    one that holds a whole dataset which still stands is a merge's: that never touches its sources, so what is missing
    there now the student has deleted since."""
    V = _sibling('v3_surgery')
    takes = V.takes_of(build) if V.has_its_files(build) else None
    left = set(takes.rows) if takes else set()
    for name in sorted(os.listdir(build.parent)) if left else ():
        other = build.parent / name
        if other.is_dir() and (name.endswith(BAK_SUFFIXES) or not name.endswith(S.RESERVED_SUFFIXES)) and left:
            has = V.takes_of(other)
            if has and takes.holds_all(has):
                return False
            left -= {ep for ep in left if has and has.where(takes, ep)}
    return bool(left)


def drop_backup(bak, *new):
    """The old copy of an edit that was cut off goes, once the disk has the ``new`` ones: who
    made them may have been a release that did not wait for it."""
    P.only_in_the_images_layout('drop_backup')
    if not Path(bak).exists():
        return
    for dataset in new:
        PC.fsync_tree(dataset)
        PC.fsync_folder(Path(dataset).parent)
    remove_backup(bak)


def _promote_next(target, nxt):
    P.only_in_the_images_layout('_promote_next')
    j = S.read_json(nxt)
    if j is None:
        return
    if j.get('record') is not None:
        S.write_record(target, j['record'])
    Path(nxt).unlink(missing_ok=True)
    S.session_marker_path(target).unlink(missing_ok=True)


def recover(target, *, keep_builds=False):
    """One dataset's recovery (boot recovery, and the download supervisor right
    after it killed a worker, H-9), under the dataset's lock (the caller's):
    decided by the rename state alone, never by hashing (P32's four states).

    * ``X.bak_*`` with no ``X``: the swap broke between its two renames → the bak
      goes back to ``X``, the next record is dropped;
    * a next record whose swap tmp is gone while ``X`` exists: the second rename
      happened → ``X`` is the verified new copy, its record is promoted and the
      crash marker removed;
    * a next record whose tmp still exists: the swap never started → dropped;
    * ``X.tmp_edit`` without ``X``, with a take that is nowhere else: it becomes ``X``
      (``_only_here``; so the boot takes these last, when everybody else is settled),
      unless it is an unfinished one of our own (``dataset_sync.unfinished_path``);
    * ``X.bak_*`` WITH ``X``: removed, unless it is another dataset's (``_is_anothers``):
      then it gets a name of its own; every tmp dir of ``X``: removed (LAST, so a
      caller that recovers before removing the tmp sees the true state, U-1).

    ``keep_builds``: the tmp dirs stay. One may be the other half of a split that is
    not decided (``data_editor_v3.recover_split``).

    With generations there is no rename state: ``settle``, then the copies of a „Beide
    behalten“. What the images' layout left there is not looked at."""
    if P.generations_on():
        settle(target)
        for x in COPY_SUFFIXES:
            PC.remove_tree(f'{target}{x}')
        return
    target = Path(target)
    nxt = S.record_next_path(target)
    j = S.read_json(nxt)
    swapping = j and Path(f'{target}{j.get("tmp") or ".tmp_none"}').exists()
    restored = False
    for bak in (Path(f'{target}{x}') for x in BAK_SUFFIXES):
        if bak.exists() and not target.exists():      # broke between the two renames: roll back
            if j or _build_of(bak).exists() or _sibling('v3_surgery').takes_of(bak):
                bak.rename(target)
                restored = True
            else:                                     # the swap was done, the dataset deleted since, and no take is left here
                remove_backup(bak)
        elif bak.exists() and _is_anothers(bak, target, begun=bool(swapping)):
            keep_under_a_name(bak, target, j.get('record') if swapping else None)
            disown(target)
        elif target.exists():
            drop_backup(bak, target)
    if j and target.exists() and not swapping and not restored:
        _promote_next(target, nxt)                    # tmp -> target happened: the new copy is true
    else:
        nxt.unlink(missing_ok=True)                   # the swap never started (or never wrote a record)
    build = Path(f'{target}.tmp_edit')
    ours = S.unfinished_path(build)
    if not (keep_builds or ours.exists() or target.exists()) and build.exists() and _only_here(build):
        # Whose it was nobody knows: any that stands here, or one that is deleted. So it is as private as the strictest, and
        # never known to be public.
        beside = [target.with_name(name) for name in S.listed_names(target.parent)]
        whose = S.made_of(*((S.record_that_counts(p), p) for p in beside))
        keep_under_a_name(build, target, None if whose.get('private') is False else whose)
    for x in () if keep_builds else TMP_SUFFIXES:
        shutil.rmtree(f'{target}{x}', ignore_errors=True)
    if not build.exists():                                # last: half a build without it would be asked for its takes
        ours.unlink(missing_ok=True)


# ── the swap without a rename (generations, ``dataset_paths``) ───────────────

def build_dir(dataset, suffix):
    """Where the next content of ``dataset`` is built: ``<dataset><suffix>``, with
    generations a folder of its own (another one with every call)."""
    return P.new_dir(dataset) if P.generations_on() else Path(f'{dataset}{suffix}')


def begin_build(folder):
    """Before a stage makes ``folder`` (``build_dir``), under the dataset's lock. With
    generations: what an earlier stage left is settled, and ``folder`` gets its mark,
    which already says what the pointer to it will say."""
    name = P.name_of(folder) if P.generations_on() else None
    if name:
        dataset = Path(folder).parent
        settle(dataset)
        dataset.mkdir(parents=True, exist_ok=True)
        with open(P.mark_path(dataset, name), 'x', encoding='utf-8') as f:
            json.dump({'generation': name}, f)
            f.flush()
            os.fsync(f.fileno())


def part_of(folder, source):
    """The build ``folder`` of a new dataset holds episodes that a split takes from
    ``source``: it is there once that one's own swap is made, and never without it."""
    source = Path(source)
    S.write_json_atomic(P.part_path(Path(folder).parent, P.name_of(folder)),
                        {'of': S.folder_id(source), 'generation': P.read_layout(source).live})


def undo_split(dataset, name, told=None) -> bool:
    """What a split that died left: its new dataset, whole and hidden, a copy of takes the old one still has (``part_of``).
    It gets its mark and is nobody's, as if the split had never been, when each of its takes stands whole in the old one NOW.
    Else that one is torn since, this may be the last whole copy, and False: it is shown. So no whole take ever goes here.
    A torn one is no copy (``v3_surgery.is_whole``). Asked by whoever settles its name (``settle``), and before anything
    makes another content of the old one (``undo_splits_of``). ``told()`` before each take: it reads both copies of it, and a
    download that says nothing for ``DOWNLOAD_STALL_S`` is ended."""
    V = _sibling('v3_surgery')
    half = P.generation_dir(dataset, name)
    here, old = V.takes_of(half), V.takes_of(P.generation_dir(*P.split_from(dataset, name)))
    for ep in here.rows if here else ():
        if told is not None:
            told()
        if not (old and old.where(here, ep)) and V.is_whole(here.src, ep):
            return False
    _sign(P.mark_path(dataset, name), half)
    return True


def undo_splits_of(source, told=None):
    """Before ``source`` becomes another content or none, under its lock, which every split of it holds: none is alive. What
    follows finds the dataset as if the student had never tried to split it, and what he deletes there does not come back."""
    for dataset, name in P.halves_of(source):
        if not undo_split(dataset, name, told):
            PC.unlink_with_retry(P.part_path(dataset, name))
        elif P.points_at(dataset, name):
            PC.unlink_with_retry(P.pointer_path(dataset))


def discard(folder):
    """Remove a build that will not be swapped in; never the generation that is the
    dataset (a failure after the swap names the same folder)."""
    name = P.name_of(folder) if P.generations_on() else None
    if not name:
        shutil.rmtree(folder, ignore_errors=True)
        return
    dataset = Path(folder).parent
    try:
        now = P.read_layout(dataset)
        if name != now.live and name in now.folders | now.marked:
            if name not in now.rubbish - now.marked - now.deleted:    # else its split failed after its swap: ``settle`` asks
                _remove_generation(dataset, name)
            settle(dataset)
    except OSError as e:                                  # the next stage or the next start does it
        _later(dataset, f'a build is still there ({e})')


def _later(dataset, what):
    print(f'dataset {S.folder_id(dataset)}: {what}', file=sys.stderr, flush=True)


def _forget(path):
    """Remove a file whose removal can wait for the next ``settle``, so nobody waits here."""
    try:
        os.unlink(path)
    except OSError:
        pass


def point_to(dataset, name):
    """The generation ``name`` IS the dataset from this one replacement on."""
    S.write_json_atomic(P.pointer_path(dataset), {'generation': name})


def _swap_generation(tmp, dataset, rec, check, progress):
    """``swap_in`` with generations. The new content is checked and on the disk before ONE
    rename makes its mark the pointer: a crash, a power cut or a refusal at any point
    leaves the old content, and the new one marked, or the new one, whole and pointed at.
    A reader keeps the folder it opened. Up to that rename a failure leaves the old
    content and raises; after it the new content stands, and what is left to do is
    finished by the next stage or the next start (``settle``)."""
    dataset, new = Path(dataset), P.name_of(tmp)
    if not new or Path(tmp).parent != dataset:
        raise ValueError(f'{tmp} is no generation of {dataset}')
    try:
        if check is not None:
            check(tmp)
        PC.fsync_tree(tmp, progress)
        S.write_json_atomic(S.record_next_path(dataset), {
            'record': rec and {**rec, 'generation': new}, 'generation': new,
            'marker': S.marker_stamp(dataset), 'replaced': P.read_layout(dataset).live})
        PC.replace_with_retry(P.mark_path(dataset, new), P.pointer_path(dataset))
    except BaseException:
        discard(tmp)
        raise
    try:
        if P.read_layout(dataset).live == new:            # else it waits for its split (``part_of``)
            settle(dataset)
    except OSError as e:
        _later(dataset, f'the new content stands, the rest is finished later ({e})')


def settle(dataset, told=None):
    """Bring everything beside a dataset's content in line with it, under its lock; every
    step may be repeated. What a finished swap replaced gets its mark, and its record is
    promoted; what is marked or deleted is removed, as far as no other program holds it;
    then a missing or damaged pointer is written, for which a full disk may need that
    room. Raises OSError when one of the small files cannot be read, with nothing removed,
    or when the pointer or the record cannot be written yet."""
    dataset = Path(dataset)
    now = P.read_layout(dataset)
    S.pending_record(dataset)                             # raises while nothing is removed yet
    for sign, named in ((P.mark_path, now.marked), (P.tombstone_path, now.deleted)):
        if now.live in named:                             # it came with a backup (``read_layout``)
            PC.unlink_with_retry(sign(dataset, now.live))
    for name in now.rubbish - now.marked - now.deleted:   # its split died
        if not undo_split(dataset, name, told) and now.live is None:    # else it waits on, beside the dataset that has its name now
            PC.unlink_with_retry(P.part_path(dataset, name))
            now = P.read_layout(dataset)
    if now.live is None:                                  # nothing here any more: neither are its files
        for sibling in (P.pointer_path(dataset), S.record_path(dataset), S.session_marker_path(dataset)):
            _forget(sibling)
    try:
        _mark_replaced(dataset, now)
        S.promote_record(dataset)                         # its note goes before what it names does
    finally:
        _sweep(dataset)
        now = P.read_layout(dataset)
        if now.live is not None and not now.pointed:
            point_to(dataset, now.live)


def _mark_replaced(dataset, now):
    """The content that the one that is the dataset took the place of: until it has its
    mark only the note of the swap says so."""
    old = (S.pending_record(dataset) or {}).get('replaced')
    if old in now.folders - now.marked - {now.live}:
        _sign(P.mark_path(dataset, old), P.generation_dir(dataset, old))


def _sign(path, folder):
    """The empty file ``path``, which says that ``folder`` is not (or no longer) whole. On
    a full disk any file of its content becomes it: a rename needs no space."""
    try:
        path.touch()
    except OSError:
        for one in [Path(sub) / f for sub, files in P.walk(folder) for f in files if sub != str(folder)]:
            try:
                os.replace(one, path)
                return
            except OSError:                               # another program holds this one
                continue
        raise


def _remove_generation(dataset, name):
    """As far as no other program holds it. Its mark or its tombstone says so until it is
    gone: half of a folder never passes for a whole one."""
    folder = P.generation_dir(dataset, name)
    if folder != dataset:
        PC.remove_tree(folder)
        return
    for part in ('images', 'videos', 'data', 'meta'):     # a plain one is called after ``meta``, which goes last
        PC.remove_tree(dataset / part)
        if (dataset / part).exists():
            return
    S.remove_encoder_strays(dataset)


def _sweep(dataset):
    now = P.read_layout(dataset)
    for name in now.rubbish & (now.marked | now.deleted):  # what only waits for its split has the last word in ``settle``
        _remove_generation(dataset, name)
    now = P.read_layout(dataset)
    for name in now.litter:
        _forget(dataset / name)
    for name in now.marked - now.folders:
        _forget(P.mark_path(dataset, name))
    for name in now.deleted - now.folders:
        _forget(P.tombstone_path(dataset, name))
    if not now.folders:
        _forget(P.pointer_path(dataset))
        try:
            dataset.rmdir()
        except OSError:                                   # someone's own file is in it, or it never was there
            pass


def delete_dataset(dataset):
    """The whole dataset and its sibling files, under its lock, with generations. ONE
    rename decides: the pointer becomes the tombstone of the content it named. It needs no
    free space, and a pointer another program holds leaves the dataset as it was. (What
    that content had replaced is marked before: it would be the dataset next.)"""
    dataset = Path(dataset)
    now = P.read_layout(dataset)
    if now.live is None:
        return
    _mark_replaced(dataset, now)
    tombstone = P.tombstone_path(dataset, now.live)
    if P.pointer_path(dataset).exists():
        PC.replace_with_retry(P.pointer_path(dataset), tombstone)
    else:
        _sign(tombstone, P.live_dir(dataset))
    _forget_siblings(dataset)
    _sweep(dataset)


def drop_content(dataset):
    """The content that is the dataset, and only that, under its lock: a Start found it
    incomplete. A whole one that was copied in beside it is the dataset then."""
    dataset = Path(dataset)
    live = P.read_layout(dataset).live
    if live is None:
        return
    _sign(P.mark_path(dataset, live), P.generation_dir(dataset, live))
    PC.unlink_with_retry(P.pointer_path(dataset))
    _forget_siblings(dataset)
    settle(dataset)


def _forget_siblings(dataset):
    """What the files beside a dataset say is of the content that goes. The half of a split that waits there stays, and its own
    note of who may see it went when the name was used again."""
    for sibling in (S.record_path(dataset), S.session_marker_path(dataset), S.record_next_path(dataset),
                    S.journal_path(dataset)):
        _forget(sibling)
    now = P.read_layout(dataset)
    if now.rubbish - now.marked - now.deleted:
        S.write_json_atomic(S.record_path(dataset), S.nobody_knows(dataset))


def leftover_datasets(ns):
    """The datasets of a namespace folder that ``settle`` has work for."""
    out = set()
    for name in os.listdir(ns):
        is_record = name.endswith(S.RECORD_SUFFIX)        # one may have outlived its dataset
        dataset = Path(ns) / name.removesuffix(S.RECORD_SUFFIX)
        if name.startswith('.') or dataset.name.endswith(S.RESERVED_SUFFIXES) or not (is_record or dataset.is_dir()):
            continue
        try:
            now = P.read_layout(dataset)
        except OSError:                                   # held now; the recovery tries again
            out.add(dataset.name)
            continue
        if now.live is None:
            work = now.rubbish or now.marked or now.deleted or now.empty
        else:
            work = now.marked or now.deleted or now.litter or not now.pointed
        if work:
            out.add(dataset.name)
    return out


# ── the hub view ───────────────────────────────────────────────────────────────

def is_not_found(error) -> bool:
    """R-12: „not there / no access“ — a ``RepositoryNotFoundError`` of ANY
    status (401 anonymous, 404 with a token; ``GatedRepoError`` is one) anywhere
    in the cause chain. By class name, so a stubbed huggingface_hub (the
    deps-free loaders) needs no such class."""
    seen = 0
    while error is not None and seen < 8:
        if any(c.__name__ == 'RepositoryNotFoundError' for c in type(error).__mro__):
            return True
        error = error.__cause__ or error.__context__
        seen += 1
    return False


def head_of(api, repo):
    """main's head commit (``list_repo_refs``); raises the library's error,
    ``RepositoryNotFoundError`` included."""
    refs = api.list_repo_refs(repo, repo_type='dataset')
    head = next((b.target_commit for b in refs.branches if b.name == 'main'), None)
    if not head:
        raise Refused('not_found', 'no main branch')
    return head


def tree_view(api, repo, head):
    """``{'trees': {data, meta, videos}, 'last': {folder: {oid, title, date}}}`` at
    ``head`` from ONE top-level ``list_repo_tree(expand=True)`` (P11: folders
    carry a content-addressed ``tree_id`` and, expanded, their last commit)."""
    trees, last = {k: None for k in S.SYNC_DIRS}, {}
    for e in api.list_repo_tree(repo, repo_type='dataset', revision=head, expand=True):
        if e.path in S.SYNC_DIRS and hasattr(e, 'tree_id'):
            trees[e.path] = e.tree_id
            lc = getattr(e, 'last_commit', None)
            if lc is not None:
                date = lc.date.isoformat() if hasattr(lc.date, 'isoformat') else str(lc.date)
                last[e.path] = {'oid': lc.oid, 'title': lc.title, 'date': date}
    return {'trees': trees, 'last': last}


def file_listing(api, repo, revision):
    """The recursive listing at ``revision`` as ``dataset_sync.hub_entries``."""
    return S.hub_entries(api.list_repo_tree(repo, repo_type='dataset', recursive=True, revision=revision))


def hub_view(api, repo, *, complete=True, head=None, strict=False):
    """The hub side of ``dataset_sync.decide``. ``head`` may come from
    ``list_datasets().sha`` (the library's fast path). A missing or unreadable
    repo is ``{'state': 'absent', 'complete': complete}`` — a
    ``RepositoryNotFoundError`` of ANY status, 401 included (R-12) — unless
    ``strict`` (the upload: the caller classifies the library's own error). The
    recursive ``files`` listing is fetched lazily, at most once."""
    try:
        head = head or head_of(api, repo)
        view = tree_view(api, repo, head)
    except Exception as e:  # noqa: BLE001 — not-found FIRST (R-12); everything else is the caller's
        if strict or not is_not_found(e):
            raise
        return {'state': 'absent', 'complete': complete}
    cache = {}

    def files():
        if 'files' not in cache:
            cache['files'] = file_listing(api, repo, head)
        return cache['files']
    return {'state': 'present', 'head': head, 'trees': view['trees'], 'last': view['last'], 'files': files}


def _read_back(api, repo, head=None):
    """The hub view, retried; None when it cannot be read (G-13)."""
    for _ in range(READBACK_TRIES):
        try:
            v = hub_view(api, repo, head=head, strict=True)
            if v.get('state') == 'present':
                return v
        except Exception:  # noqa: BLE001 — retried, then reported as unreadable
            continue
    return None


# ── the local gate (audit M3, m2) ──────────────────────────────────────────────

def _gate_cheap(dataset):
    if S.session_marker_path(dataset).exists():
        raise Refused('in_session', 'crash marker')
    if not (P.live_dir(dataset) / 'meta' / 'info.json').is_file():
        raise Refused('damaged', 'no meta/info.json')


def local_gate(dataset, rec, sha=None, *, integrity=True):
    """The local gate of every upload path: no crash marker; every file the
    record vouches for (``files``: data/, meta/episodes/, videos/ as last known
    good) still has its sha256 — an already-synced video included; the dataset
    loads and every episode is whole (``v3_surgery.integrity``, which does not
    re-read the vouched-for videos). A ``damaged`` one, and one that LeRobot alone
    refuses for a reason nobody knows (``not_known``), is noted for Daten's
    „Reparieren“ and stays open for everything else; what this PC cannot check is
    ``not_checked``. ``sha`` = {path: sha256} when the caller hashed the files
    anyway (the upload); else the vouched-for files are hashed.
    ``integrity=False``: the caller ran the whole gate earlier in the same
    upload (a repo that does not exist yet), only the hashes are compared again."""
    V = _sibling('v3_surgery')
    _gate_cheap(dataset)
    root = P.live_dir(dataset)
    known = (rec or {}).get('files') or {}
    if sha is None:
        sha = {p: S.sha256_file(root / p) for p in known if (root / p).is_file()}
    changed = sorted(p for p, h in known.items() if sha.get(p) != h)
    if integrity:
        try:
            V.integrity(root, known_good=frozenset(known).difference(changed))
        except V.SurgeryError as e:
            S.note_damage(dataset)
            raise Refused('damaged', str(e)) from e
        except V.NotChecked as e:
            if e.pcs:
                raise Refused('not_checked', str(e)) from e
            S.note_damage(dataset)
            raise Refused('not_known', str(e)) from e
    if changed:
        raise Refused('local_broken', f'changed on disk since the last sync: {changed[0]}')


# ── remember the state first (T2-1) ────────────────────────────────────────────

REMEMBER_WRITTEN = 'written'


def sync_snapshot(root):
    """``{rel: (size, mtime_ns, inode)}`` of every file under data/, meta/,
    videos/ (no ``.cache``), and the folder's own identity under ``''``."""
    root = Path(root)
    st = root.stat()
    out = {'': (st.st_dev, st.st_ino, None)}
    for top in S.SYNC_DIRS:
        base = root / top
        if not base.is_dir():
            continue
        for p in PC.files_below(base):
            rel = p.relative_to(root)
            if '.cache' not in rel.parts:
                s = p.stat()
                out[rel.as_posix()] = (s.st_size, s.st_mtime_ns, s.st_ino)
    return out


def _hash_file(path, lfs):
    """sha256 and — for a file the hub keeps as a plain git blob — its git
    sha1, in one read (the hub's own identities, P11)."""
    h256 = hashlib.sha256()
    h1 = None if lfs else hashlib.sha1(b'blob %d\x00' % os.path.getsize(path))
    with PC.retry_busy(open, path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h256.update(b)
            if h1 is not None:
                h1.update(b)
    return h256.hexdigest(), (h1.hexdigest() if h1 is not None else None)


def _record_kind(dataset, repo):
    """``'free'`` (no record, or one without ``hub_sha`` that names this repo),
    ``'foreign'`` (it names another repo, G-11), ``'synced'`` (``hub_sha``, or
    an unconfirmed first upload: ``tag_ok`` false)."""
    rec = S.read_record(dataset)
    if not rec:
        return 'free'
    if not P.same_id(rec.get('repo_id'), repo):
        return 'foreign'
    if rec.get('hub_sha') or rec.get('tag_ok') is False:
        return 'synced'
    return 'free'


def remember_identical(dataset, repo, hub, hub_files):
    """T2-1 (owner: „remember the state first“): the sync record of a dataset
    WITHOUT one that is identical to its hub copy at ``hub['head']`` — exactly
    what a download or an upload writes (``hub_sha`` = that head,
    ``hub_trees``, ``local_digest``, ``files``, ``synced_at``; every other key
    kept) — so a later local edit reads ``changed`` (one upload) instead of a
    conflict whose „Beide behalten“ has no base (S-1's „no adopt writer“,
    narrowly reversed). The library's background step; never part of the
    decision itself, never in the recorder.

    Written only on proof: the same file set under data/, meta/, videos/ as
    ``hub_files`` (``dataset_sync.hub_entries`` at the head) and every file
    hashed and equal — ``lfs.sha256``, else git sha1 == ``blob_id``, videos
    included; only for the folder's own repo, never over a record that names
    another repo (G-11/H-7) or that is synced, never with a crash marker. The
    final check and the write happen under the dataset's stage lock, never
    waited for (a stage holding it goes first; the next look tries again), on
    the lock file that is at the path, and only if nothing changed since the
    hashing began. Returns ``written`` | ``differs`` | ``foreign`` | ``synced``
    | ``in_session`` | ``no_hub`` | ``busy`` | ``changed``."""
    if not P.same_id(repo, S.folder_id(dataset)):
        return 'foreign'
    if not hub or hub.get('state') != 'present' or not hub.get('head') or not any((hub.get('trees') or {}).values()):
        return 'no_hub'
    if S.session_marker_path(dataset).exists():
        return 'in_session'
    kind = _record_kind(dataset, repo)
    if kind != 'free':
        return kind
    try:
        root = P.live_dir(dataset)
        before = sync_snapshot(root)
        digest = S.meta_digest(root)
        local = set(before) - {''}
        if local != set(hub_files):
            return 'differs'
        sha = {}
        for rel in sorted(local):
            entry = hub_files[rel]
            if before[rel][0] != entry['size']:
                return 'differs'
            h256, h1 = _hash_file(root / rel, bool(entry.get('lfs_sha256')))
            if (h256 != entry['lfs_sha256']) if entry.get('lfs_sha256') else (h1 != entry['blob_id']):
                return 'differs'
            sha[rel] = h256
    except OSError:
        return 'changed'                                  # a file vanished while it was read
    try:
        fd = stage_lock(dataset, wait_s=0)
    except (BlockingIOError, OSError):
        return 'busy'
    try:
        if P.live_dir(dataset) != root:                   # swapped meanwhile; a reader may still hold ``root``
            return 'changed'
        if S.session_marker_path(dataset).exists():
            return 'in_session'
        kind = _record_kind(dataset, repo)
        if kind != 'free':
            return kind
        try:
            if sync_snapshot(root) != before or S.meta_digest(root) != digest:
                return 'changed'
        except OSError:
            return 'changed'
        S.update_record(dataset, repo, hub_sha=hub['head'], hub_trees=dict(hub['trees']), local_digest=digest,
                        files=S.manifest(sha), synced_at=S.now_iso(),
                        **S.now_online(S.record_that_counts(dataset), S.takes_in(root)))
        return REMEMBER_WRITTEN
    finally:
        release_lock(fd)


# ── the guarded single-commit upload (§E2) ─────────────────────────────────────

def _local_ops(root, hub_files):
    """One addition per local file under data/, meta/, videos/ plus README.md
    (``CommitOperationAdd`` hashes each file now), one deletion per hub file
    under data/, meta/, videos/ the local copy no longer has."""
    from huggingface_hub import CommitOperationAdd, CommitOperationDelete
    root = Path(root)
    adds = []
    for p in sorted(PC.files_below(root)):
        rel = p.relative_to(root).as_posix()
        if (rel.startswith(S.SYNC_TOP) or rel == 'README.md') and '.cache' not in rel.split('/'):
            adds.append(PC.retry_busy(lambda rel=rel, p=p: CommitOperationAdd(
                path_in_repo=rel, path_or_fileobj=str(p))))
    local = {a.path_in_repo for a in adds}
    dels = [CommitOperationDelete(path_in_repo=f) for f in sorted(hub_files)
            if f.startswith(S.SYNC_TOP) and f not in local]
    return adds, dels


def move_tag(api, repo, new, trees_new):
    """m4/G-13/H-6: ``v3.0`` is only ever pointed at main's CURRENT head. Before
    our first tag write, main holding other data than our commit (a newer
    upload; a card edit leaves the trees equal) → ``'newer'``: that commit's own
    upload moves the tag. Once we have written the tag, every attempt ends at
    main's current head (a racing upload may have tagged inside our delete/create,
    and a failed re-read must not leave our older commit behind main). Returns
    ``'ok'`` | ``'newer'`` | ``'failed'``."""
    from huggingface_hub.errors import RevisionNotFoundError
    wrote = False
    for _ in range(TAG_RETRIES):
        try:
            cur = head_of(api, repo)
            if not wrote and cur != new and tree_view(api, repo, cur)['trees'] != trees_new:
                return 'newer'
            for _ in range(3):
                try:
                    api.delete_tag(repo, tag=TAG, repo_type='dataset')
                except RevisionNotFoundError:
                    pass
                api.create_tag(repo, tag=TAG, revision=cur, repo_type='dataset')
                wrote = True
                after = head_of(api, repo)
                if after == cur:
                    return 'ok'
                cur = after                               # main moved while we tagged: follow it
            return 'ok'                                   # still moving: the last mover's own step follows it
        except Exception:  # noqa: BLE001 — retried, then reported
            continue
    return 'failed'


def _note_upload(dataset, repo, **changes):
    """The record of a commit that has landed. One another program holds for longer
    (Windows) makes no failure of it: the next decision knows the commit by its title."""
    try:
        S.update_record(dataset, repo, **changes)
    except OSError as e:
        if not PC.unreadable(e):
            raise
        _later(dataset, f'the upload landed, its record is written later ({e})')


def _made_of_a_private_one(api, rec) -> bool:
    """A record that does not say who may see its dataset names what it is made of (``dataset_sync.made_of``): is one of
    those repositories private? One that is gone, or that this account may not see, says nothing. No answer is no „no“,
    and raises."""
    for repo in rec.get('made_of') or ():
        try:
            if api.dataset_info(repo).private:
                return True
        except Exception as e:  # noqa: BLE001
            if not is_not_found(e) and _sibling('hf_errors').classify_hf_error(e) != 'auth':
                raise
    return False


def private_here(dataset, rec) -> list:
    """The numbers of its takes that were recorded with „Privat“ and are in no repository (``dataset_sync.private_takes``).
    ``rec``: the record for the repository asked about. An old page may name another one than the dataset's: every take of a
    private one is new there."""
    if not rec:
        rec = S.record_that_counts(dataset)
        if rec.get('private') is True:
            rec = {'private': True}
    return S.private_takes(rec, range(S.takes_in(P.live_dir(dataset))))


def private_here_de(dataset, repo) -> str:
    """Why nothing was uploaded, which takes it is about, and the two ways out."""
    rec = S.own_record(dataset, repo)
    return _sibling('record_texts_de').private_here_de(
        rec.get('display_name') or repo.split('/')[-1], private_here(dataset, rec), S.takes_in(P.live_dir(dataset)))


def is_private(api, rec, here) -> bool:
    """Who may see a dataset that is not online yet, by its record, by its takes that are only here (``private_here``) and by
    what it is made of. Asked by the upload dialog, and again by the upload: nobody's word alone makes one public."""
    if here or isinstance(rec.get('private'), bool):
        return bool(here) or rec['private']
    return _made_of_a_private_one(api, rec)


def upload(dataset, repo, *, expected=UNSET, private=True, publish_private=None, api=None, progress=None,
           write_card=None):
    """The ONE dataset upload. ``expected``: the head the caller's decision saw
    (the Start check, the upload dialog); ``None`` = the hub must hold no
    dataset; ``UNSET`` = decide here and now (the old page, a Start that could
    not ask the hub). ``publish_private``: the meta digest of the dataset the student
    was shown when they said that its private takes may be published; without it, or
    for another content, a public repository gets nothing while one of them is only
    here, and nobody changes a repository's visibility. ``write_card(root, repo, private)`` writes ``README.md``
    with the repo's REAL visibility before the operations are built.
    ``progress(done, total)`` after every pre-uploaded file.

    Returns ``{'commit', 'tag': 'ok'|'newer'|'failed'|'unconfirmed', 'tag_ok',
    'unconfirmed', 'private', 'files'}``. Raises ``Refused`` (``in_session``,
    the local gate's codes, ``namespace``, ``private_here``, ``hub_changed``, ``hub_differs``) or the
    library's own error (the caller classifies it); in every raising case
    nothing of ours was committed, and a dataset the local gate refuses never
    creates a repo (V1-6: the gate runs before ``create_repo`` when there is
    none yet)."""
    api = api or TOKENS.hub_api()
    root = P.live_dir(dataset)
    _gate_cheap(dataset)                                  # M3: before any network call
    rec = S.own_record(dataset, repo)                     # G-11: another repo's record is ignored
    if repo.split('/')[0] != TOKENS.account_of(api):      # R-10: the token's ACCOUNT only
        raise Refused('namespace')
    here = private_here(dataset, rec)
    gated = not api.repo_exists(repo, repo_type='dataset')
    if gated:                                             # nothing exists yet: refuse a broken copy BEFORE creating
        local_gate(dataset, rec)
        private = private or is_private(api, rec, here)
    api.create_repo(repo, repo_type='dataset', private=bool(private), exist_ok=True)
    hub = hub_view(api, repo, strict=True)
    head = hub['head']
    real_private = bool(api.dataset_info(repo, revision=head).private)   # H-13: the repo's REAL visibility
    exists = any(hub['trees'].values())
    if expected is UNSET:
        state, _, _ = S.decide(root, rec, hub)
        if state not in ('current', 'changed', 'local'):
            raise Refused('hub_differs', state)
    elif expected is None:
        if exists:
            raise Refused('hub_changed', 'a dataset exists')
    elif head != expected and not (rec.get('hub_sha') == expected and hub['trees'] == rec.get('hub_trees')):
        raise Refused('hub_changed')
    if here and not real_private and publish_private != S.meta_digest(root):
        raise Refused('private_here', f'{len(here)} takes')
    hub_files = hub['files']() if exists else {}
    check_exact = S.assumed_equal(root, hub_files) if exists and not rec.get('hub_sha') else []   # S-1
    if write_card is not None:
        write_card(root, repo, real_private)
    digest = S.meta_digest(root)
    adds, dels = _local_ops(root, hub_files)
    sha = {a.path_in_repo: a.upload_info.sha256.hex() for a in adds}
    local_gate(dataset, rec, sha, integrity=not gated)       # M3 + m2, on the hashes CommitOperationAdd computed
    for p in check_exact:                                 # nothing is overwritten on a guess (record-less)
        want = hub_files.get(p, {}).get('lfs_sha256')
        if want and sha.get(p) != want:
            raise Refused('hub_differs', f'exact check {p}')
    for i, a in enumerate(adds):                          # the bytes, per file (progress + stall watch)
        PC.retry_busy(lambda a=a: api.preupload_lfs_files(repo, additions=[a], repo_type='dataset'))
        if progress:
            progress(i + 1, len(adds))
    title = f'{S.marker(digest)} EduBotics: {Path(dataset).name}'   # G-13: the marker first
    try:
        new = api.create_commit(repo, repo_type='dataset', operations=adds + dels, parent_commit=head,
                                commit_message=title).oid
    except Exception as e:  # noqa: BLE001 — classified by the hub's state, never by a status code
        now = _read_back(api, repo)
        if now is not None and now['head'] != head and S.ours(now, digest):
            new, after = now['head'], now                 # it landed; only the response was lost
        elif now is not None and now['head'] != head:
            raise Refused('hub_changed', 'parent_commit refused') from e
        else:
            raise
    else:
        after = _read_back(api, repo, head=new)           # G-1: never trust the returned commit
        if after is None:                                 # G-13: landed, only the confirmation failed
            _note_upload(dataset, repo, tag_ok=False)        # the card reads `changed`; the next upload settles it
            return {'commit': new, 'tag': 'unconfirmed', 'tag_ok': False, 'unconfirmed': True,
                    'private': real_private, 'files': S.manifest(sha)}
        if new != head and not S.ours(after, digest) and after['trees'] != hub['trees']:
            raise Refused('hub_changed', 'the no-op return names a main that moved to other data')
    tag = move_tag(api, repo, new, after['trees'])
    _note_upload(dataset, repo, hub_sha=new, hub_trees=after['trees'], local_digest=digest,
                 files=S.manifest(sha), synced_at=S.now_iso(), tag_ok=False if tag == 'failed' else None,
                 **S.now_online(rec or S.record_that_counts(dataset), S.takes_in(root), real_private))
    return {'commit': new, 'tag': tag, 'tag_ok': tag != 'failed', 'unconfirmed': False,
            'private': real_private, 'files': S.manifest(sha)}


# ── the ONE dataset download (§E3, S-2) ────────────────────────────────────────

def _verify_against_listing(tmp, listing, progress=None):
    """m5: every listed file is there with the hub's bytes (``lfs.sha256``, else
    git sha1 == ``blob_id``) and nothing else is. Returns {path: sha256}.
    ``progress(bytes_hashed)`` after every file is the heartbeat the supervisor
    counts as progress while nothing new arrives in the tmp (H-10)."""
    tmp = Path(tmp)
    have = {p.relative_to(tmp).as_posix() for p in PC.files_below(tmp)
            if '.cache' not in p.relative_to(tmp).parts}
    if have != set(listing):
        raise Refused('broken', f'files {sorted(have ^ set(listing))[:3]}')
    out, done = {}, 0
    for rel, e in sorted(listing.items()):
        p = tmp / rel
        size = p.stat().st_size
        h256, h1 = hashlib.sha256(), hashlib.sha1(b'blob %d\x00' % size)
        with PC.retry_busy(open, p, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h256.update(b)
                h1.update(b)
        good = h256.hexdigest() == e['lfs_sha256'] if e['lfs_sha256'] else h1.hexdigest() == e['blob_id']
        if size != e['size'] or not good:
            raise Refused('broken', f'bytes {rel}')
        out[rel] = h256.hexdigest()
        done += size
        if progress:
            progress(done)
    return out


def _listing(api, repo, revision, allow_top=None):
    out = {}
    for t in api.list_repo_tree(repo, repo_type='dataset', recursive=True, revision=revision):
        if not hasattr(t, 'blob_id') or '.cache' in t.path.split('/'):
            continue
        if allow_top and not t.path.startswith(allow_top):
            continue
        lfs = getattr(t, 'lfs', None)
        out[t.path] = {'size': t.size, 'blob_id': t.blob_id,
                       'lfs_sha256': getattr(lfs, 'sha256', None) if lfs else None}
    return out


_TMP_OF_MODE = {'keep': '.tmp_keep', 'base': '.tmp_base'}


def tmp_path_of(target, mode):
    """The tmp copy a download of ``mode`` lands in, beside ``target``. With
    generations a mode that swaps builds the next one."""
    if mode in _TMP_OF_MODE:
        return Path(f'{target}{_TMP_OF_MODE[mode]}')
    return build_dir(target, '.tmp_sync')


def _disk_free(path):
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(str(p)).free


def _fetch(api, repo, revision, folder, files, patterns=None):
    """``files`` of ``revision`` into ``folder``. The library ends the whole download with the first connection
    that is reset or cannot be opened, and a slow line keeps its connections for an hour; a further try into the
    same folder asks only for the files that are not there. So it is tried on for as long as tries bring files;
    ``FETCH_TRIES`` in a row that brought none, or an error a line does not make, are the end. (A line that hangs
    is the supervisor's watch's to end.)"""
    there = Path(PC.extended(folder))
    before = tries = 0
    while True:
        error = ConnectionError('the library shows what there was: it could not ask')   # offline it does, no error
        try:
            api.snapshot_download(repo, repo_type='dataset', revision=revision, local_dir=PC.extended(folder),
                                  allow_patterns=patterns)
        except Exception as e:  # noqa: BLE001 — judged below
            error = e
        have = sum((there / rel).is_file() for rel in files)
        if have == len(files):
            return PC.remove_tree(Path(folder) / '.cache')
        tries = 1 if have > before else tries + 1
        before = have
        if tries > FETCH_TRIES or _sibling('hf_errors').classify_hf_error(error) not in ('network', 'server', 'busy'):
            raise error
        print(f'{have} of {len(files)} files are there, another try: {error!r}'[:300], file=sys.stderr, flush=True)
        time.sleep(FETCH_PAUSE_S)


def _link_base_videos(api, repo, base, root, keep_dir, bdir):
    """The base copy's video files: linked from this copy or the hub copy when a
    file with the same path has the base's ``lfs.sha256`` (always, unless both
    sides rewrote it by an edit), else fetched at the base revision and
    checked. Returns the number fetched."""
    vids = _listing(api, repo, base, ('videos/',))
    missing = []
    for rel, e in vids.items():
        dst = Path(bdir) / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        for cand in (Path(root) / rel, Path(keep_dir) / rel):
            if cand.is_file() and cand.stat().st_size == e['size'] and S.sha256_file(cand) == e['lfs_sha256']:
                try:
                    os.link(cand, dst)
                except OSError:
                    PC.retry_busy(shutil.copyfile, cand, dst)
                break
        else:
            missing.append(rel)
    if missing:
        _fetch(api, repo, base, bdir, missing, missing)
        for rel in missing:
            if S.sha256_file(Path(bdir) / rel) != vids[rel]['lfs_sha256']:
                raise Refused('broken', f'base bytes {rel}')
    return len(missing)


def download(api, repo, revision, target, *, mode, robot_type=None, display_name=None, progress=None,
             meta_digest=None, disk_floor=DISK_START_FLOOR_BYTES, after_check=None,
             on_total=None, before_swap=None, on_tmp=None):
    """The ONE dataset download. ``mode``: the page's ``new`` | ``replace`` |
    ``copy``; the recorder's ``sync`` (D14 „newer", D7 „exists":
    replace-or-create, record written); „Beide behalten"'s ``keep`` (the hub copy
    into ``<target>.tmp_keep``, the upload's local gate first, checked, no swap,
    no record) and ``base`` (``data/`` + ``meta/`` of the base commit into
    ``<target>.tmp_base``, its videos linked from this copy or the hub copy when
    the hashes match, else fetched; no record). ``revision`` None = main's head,
    resolved here. ``replace`` must carry the ``meta_digest`` of the local copy
    the page showed (T-1 c, checked under the dataset's lock). Every request is
    made as ``api``. ``after_check(tmp)`` (tests) runs after the check;
    ``on_total(bytes)`` once the size is known; ``before_swap()`` right before
    the swap of a swapping mode (the worker's exit guard: a token watch that
    fires then waits for the swap instead of removing a tmp mid-rename);
    ``on_tmp(tmp)`` right after this stage made its tmp, under the dataset's lock
    (the worker's claim on that directory, VA-06). The tmp is always made anew: an
    old one the cleanup could not remove refuses the stage (``tmp_stuck``), so a
    claim never names a directory another stage made.

    Returns ``{'revision', 'dir', 'files', 'trees', 'private', 'fetched'}`` (+
    ``'no_base': True`` for a base the hub no longer has). Raises ``Refused``
    (``invalid``, ``exists``, ``stale``, ``not_found``, ``disk`` (with
    ``free``/``need``), ``broken``, ``old_format``, ``other_robot``,
    ``unsupported``, ``in_session``, the local gate's codes, ``namespace``,
    ``tmp_stuck``) or the library's own error; the tmp is always removed on
    failure."""
    from huggingface_hub.errors import RepositoryNotFoundError, RevisionNotFoundError
    V = _sibling('v3_surgery')
    if mode not in DOWNLOAD_MODES:
        raise Refused('invalid', f'mode {mode}')
    if mode == 'replace' and not meta_digest:
        raise Refused('invalid', 'replace without meta_digest')
    target = Path(target)
    tmp = tmp_path_of(target, mode)
    lock = stage_lock(target)                             # this stage's own lock (G-3)
    try:
        steps = itertools.count(1)
        told = progress and (lambda: progress(next(steps)))
        _sibling('data_editor_v3').settle_edit(target, told)   # else the only old copy goes with the swap
        if P.generations_on() and mode in ('new', 'copy'):
            settle(target, told)                          # the name may be a dataset's after that
        here = P.live_dir(target)
        tmp = tmp_path_of(target, mode)
        if mode in ('new', 'copy') and here.exists():
            raise Refused('exists')
        if mode == 'replace':                             # T-1: never over a copy the page did not see
            if not here.exists():
                raise Refused('not_found', 'no local copy')
            if not S.is_what_was_shown(here, meta_digest):
                raise Refused('stale')
        if mode == 'keep':                                # an upload path: refused before anything is fetched
            local_gate(target, S.own_record(target, repo))
            if repo.split('/')[0] != TOKENS.account_of(api):   # H-3: a partner's dataset is never merged here
                raise Refused('namespace')
        try:
            revision = revision or head_of(api, repo)
            info = api.dataset_info(repo, revision=revision, files_metadata=True)
        except RevisionNotFoundError:
            if mode == 'base':                            # squashed history: no base -> the union
                return {'revision': revision, 'dir': None, 'files': {}, 'trees': None, 'private': None,
                        'fetched': 0, 'no_base': True}
            raise Refused('not_found', 'revision')
        except RepositoryNotFoundError:                   # any status, 401 included (R-12)
            raise Refused('not_found')
        allow = ('data/', 'meta/') if mode == 'base' else None
        need = sum(int(getattr(f, 'size', 0) or 0) for f in (info.siblings or [])
                   if not allow or str(f.rfilename).startswith(allow))
        free = _disk_free(target.parent)
        if disk_floor is not None and free - need < disk_floor:
            raise Refused('disk', free=free, need=need)
        if on_total is not None:
            on_total(need)
        shutil.rmtree(tmp, ignore_errors=True)
        begin_build(tmp)
        try:
            tmp.mkdir()
        except FileExistsError as e:                      # never taken over: it may be another stage's
            raise Refused('tmp_stuck', 'an old tmp could not be removed') from e
        if on_tmp is not None:
            on_tmp(tmp)
        listing = _listing(api, repo, revision, allow)
        _fetch(api, repo, revision, tmp, listing, ['data/**', 'meta/**'] if allow else None)
        sha = _verify_against_listing(tmp, listing, progress)   # m5
        fetched = 0
        if mode == 'base':
            fetched = _link_base_videos(api, repo, revision, here, tmp_path_of(target, 'keep'), tmp)
        else:
            meta = S.read_json(tmp / 'meta' / 'info.json')
            if meta is None:
                raise Refused('broken', 'meta/info.json')
            if not str(meta.get('codebase_version', '')).startswith('v3'):
                raise Refused('old_format')
            if robot_type and meta.get('robot_type') != robot_type:
                raise Refused('other_robot')
            try:
                V.Source(tmp)
                opened = _sibling('lerobot_local').LeRobotDataset
                PC.retry_busy(lambda: opened('download/check', root=tmp))
            except V.SurgeryError as e:
                raise Refused('unsupported' if e.code == 'unsupported' else 'broken', str(e)) from e
            except Exception as e:  # noqa: BLE001
                if PC.unreadable(e):
                    raise
                raise Refused('broken', type(e).__name__) from e
        if after_check is not None:
            after_check(tmp)
        trees = tree_view(api, repo, revision)['trees'] if mode != 'base' else None
        private = getattr(info, 'private', None)
        if mode in ('keep', 'base'):
            return {'revision': revision, 'dir': tmp, 'files': sha, 'trees': trees, 'private': private,
                    'fetched': fetched}
        own = S.folder_id(target)
        if mode == 'copy':                                # D12: a copy remembers its source (G-10)
            rec = {'v': S.RECORD_VERSION, 'repo_id': own, 'source': {'repo_id': repo, 'sha': revision},
                   'files': S.manifest(sha), **({} if private is None else {'private': private})}
            if display_name:
                rec['display_name'] = display_name
        elif repo == own:                                 # H-7: a record only for the folder's own repo
            here = S.own_record(target, repo)
            keep = {'display_name': here.get('display_name'), 'private': S.known_private(private, here.get('private'))}
            rec = {'v': S.RECORD_VERSION, 'repo_id': repo, 'hub_sha': revision, 'hub_trees': trees,
                   'local_digest': S.meta_digest(tmp), 'files': S.manifest(sha), 'synced_at': S.now_iso(),
                   **{k: v for k, v in keep.items() if v is not None}}
            if display_name and 'display_name' not in rec:
                rec['display_name'] = display_name
        else:
            rec = None
        if before_swap is not None:
            before_swap()
        checked = sum(e['size'] for e in listing.values())      # the heartbeat goes on: a flush can take as long as a stall
        swap_in(tmp, target, rec, '.tmp_sync', '.bak_sync',
                progress=progress and (lambda done, total: progress(checked + done)))
        return {'revision': revision, 'dir': target, 'files': sha, 'trees': trees, 'private': private,
                'fetched': 0}
    except BaseException:
        discard(tmp)
        raise
    finally:
        release_lock(lock)
