#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The Daten 2.0 sync model (spec §C2, §C3, §E10) — ONE decision for the library
badge, the recording Start (D14) and the upload that decides at upload time.

Stdlib only. No ``huggingface_hub`` import: the hub view is built by the caller
(``hub_sync.hub_view``, the sidecar's ``hub_reads``) and handed in, so this
module runs in the node, the sidecar, the HF worker and the deps-free tests.

    decide(root, record, hub) -> (state, reason, repair)

``state``  ``current`` | ``changed`` | ``newer`` | ``conflict`` | ``local`` | ``unknown``
``reason`` only for ``unknown``: ``not_asked`` | ``unreachable`` | ``not_visible``
``repair`` None, or ``{'hub_sha', 'hub_trees'}`` when the hub holds OUR last
           commit whose record write was lost (recognised by the commit-title
           marker); the caller writes it into the record.

The sync point is main's head commit. „Online changed" ⇔ the head differs from
the recorded one AND the tree ids of ``data/``, ``meta/``, ``videos/`` differ
from the recorded ones (a README-only commit — a dataset-card edit on the
website — is no change). A dataset without a record is decided by content every
time (the descendant rule, P15): ``data/`` and ``meta/`` exactly by Hugging
Face's official fields (an LFS entry by ``lfs.sha256`` — its ``blob_id`` is the
POINTER's id —, any other by its git blob sha1), videos by size; the upload
verifies every file this decision assumed equal exactly (``assumed_equal``).

The sibling files of a dataset folder ``<root>/<ns>/<name>`` (never inside it,
so never uploaded and never part of a swap):
``<name>.sync.json`` (the record), ``.<name>.sync.next.json`` (a swap's next
record, H-8), ``<name>.session.json`` (the recorder's crash marker),
``.<name>.lock`` (the per-stage lock file, R-19), ``.<name>.journal.json`` (a
split's journal, R-19).
"""

from __future__ import annotations

from collections import Counter
import datetime
import errno
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys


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


P = _sibling('dataset_paths')

RECORD_VERSION = 1
SYNC_STATE = ('hub_sha', 'hub_trees', 'local_digest', 'files', 'synced_at', 'tag_ok')      # of the record's keys
SYNC_DIRS = ('data', 'meta', 'videos')
UNFINISHED_SUFFIX = '.unfinished'
SYNC_TOP = ('data/', 'meta/', 'videos/')
EPISODE_TOP = ('data/', 'meta/episodes/', 'videos/')   # files a resumed session never rewrites (P15)
MARKER_PREFIX = '[edubotics:'                          # = contract.MARKER_PREFIX
SESSION_MARKER_SUFFIX = '.session.json'                # = DataManager.SESSION_MARKER_SUFFIX
RECORD_SUFFIX = '.sync.json'
LFS_EXT = ('.parquet', '.mp4')                         # the hub stores these as LFS (P11)
# = contract.DATASET_PART_RE / RESERVED_SUFFIXES (lockstep-tested): a dataset
# folder (and a namespace folder) is one component of this shape; a name with a
# reserved suffix is a transaction's tmp/bak/trash directory, never a dataset.
DATASET_PART_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$')
RESERVED_SUFFIXES = ('.tmp_edit', '.bak_edit', '.tmp_sync', '.bak_sync', '.tmp_keep', '.tmp_base',
                     '.trash_edit')
_CHUNK = 1 << 20


# ── the dataset's sibling files ─────────────────────────────────────────────────

def folder_id(root) -> str:
    """The dataset id a folder stands for: ``<ns>/<name>`` of ``<root>/<ns>/<name>``."""
    root = Path(root)
    return f'{root.parent.name}/{root.name}'


def record_path(root) -> Path:
    root = Path(root)
    return root.parent / (root.name + RECORD_SUFFIX)


def record_next_path(root) -> Path:
    """The record a swap is about to make true, written BEFORE its first rename
    and promoted right after its second one (H-8); recovery promotes or drops it
    from the rename state alone (``hub_sync.recover``)."""
    root = Path(root)
    return root.parent / f'.{root.name}.sync.next.json'


def session_marker_path(root) -> Path:
    """The recorder's crash marker (``DataManager._session_marker_path``):
    present while a session runs and after one that never finalized."""
    root = Path(root)
    return root.parent / (root.name + SESSION_MARKER_SUFFIX)


UNREADABLE = 'unreadable'                 # daten/contract.py::UNREADABLE_DIGEST


def is_what_was_shown(folder, digest) -> bool:
    """Is the dataset still what the student decided on? ``digest``: its content's, as the page got it, or ``UNREADABLE`` for
    one whose files the robot could not read for minutes; then they still must not be. Where nothing at all can be opened,
    nothing is known of this dataset: that is raised, as every other trouble is."""
    try:
        return meta_digest(folder) == digest
    except OSError as e:
        if (digest != UNREADABLE or not P.platform_compat.unreadable(e)
                or e.errno in (errno.EMFILE, errno.ENFILE, errno.ENOMEM)):
            raise
        return True


def holds_no_take(folder) -> bool:
    """Neither rows nor a video, not even a torn one: what a lesson leaves that ended before its first saved episode."""
    return not any(P.platform_compat.files_below(Path(folder) / part) for part in ('data', 'videos'))


def note_damage(root) -> None:
    """A gate, an edit or a Start found this dataset damaged, or LeRobot refuses it and nobody knows why: Daten offers
    „Reparieren“ beside everything else. No crash marker, which is a dead session's and locks: the student can still
    look at it and delete the take himself. The note is of the content now (``is_damaged``), so whatever changes the
    dataset voids it. The caller holds the dataset. Never raises: without the note the next look finds the damage again."""
    try:
        update_record(root, folder_id(root), damaged=meta_digest(P.live_dir(root)))
    except OSError as e:
        print(f'{folder_id(root)} is damaged, not noted: {e!r}', file=sys.stderr, flush=True)


def is_damaged(record, digest) -> bool:
    return bool(record) and record.get('damaged') == digest


def lock_path(root) -> Path:
    """``<ns>/.<name>.lock``: the per-stage lock file (R-19, G-3)."""
    root = Path(root)
    return root.parent / f'.{root.name}.lock'


def journal_path(root) -> Path:
    """``<ns>/.<name>.journal.json``: a split's two promotions as one transaction (with generations one rename is it)."""
    root = Path(root)
    return root.parent / f'.{root.name}.journal.json'


def unfinished_path(build) -> Path:
    """``X.tmp_edit.unfinished``: an edit is building ``build`` and no name has moved yet, so all of its takes stand where they
    come from. A build that an older release left has none, and may be the only place of a take (``hub_sync._only_here``)."""
    return Path(f'{build}{UNFINISHED_SUFFIX}')


def edit_was_cut_off(root) -> bool:
    """An edit or a download of this dataset ended between its renames: a split's journal or the old copy is still beside it.
    Until it is settled (``data_editor_v3.settle_edit``) only they know where some of the takes are. Never with generations,
    where one rename decides: what bears such a name there somebody copied in."""
    return not P.generations_on() and (journal_path(root).exists() or any(
        os.path.exists(f'{root}{suffix}') for suffix in RESERVED_SUFFIXES if suffix.startswith('.bak')))


# D-3 (F1, 2026-12-11): LeRobot's streaming encoder makes one
# tempfile.mkdtemp(dir=<dataset root>) per camera and take ('tmp' + 8 of
# mkdtemp's characters) holding '<key>_streaming.mp4'; a take that ends cleanly
# removes it, a hard end leaves it behind. Exactly such a folder is an encoder
# stray, nothing else (no symlink, no subfolder, no other file).
_ENCODER_TMP_RE = re.compile(r'^tmp[a-z0-9_]{8}$')
_ENCODER_TMP_FILE_SUFFIX = '_streaming.mp4'


def encoder_strays(root) -> list:
    """The streaming encoder's temp folders directly in the dataset root."""
    root = Path(root)
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        p = root / name
        if not _ENCODER_TMP_RE.fullmatch(name) or p.is_symlink() or not p.is_dir():
            continue
        try:
            entries = list(p.iterdir())
        except OSError:
            continue
        if all(e.name.endswith(_ENCODER_TMP_FILE_SUFFIX) and e.is_file() and not e.is_symlink()
               for e in entries):
            out.append(p)
    return out


def remove_encoder_strays(root) -> int:
    """Remove the streaming encoder's temp folders a hard end left in the dataset
    root; only when nothing records into it (the caller holds the dataset). Never
    raises; returns how many went."""
    removed = 0
    for p in encoder_strays(root):
        try:
            for f in p.iterdir():
                f.unlink()
            p.rmdir()
            removed += 1
        except OSError:
            continue
    return removed


def listed_names(base) -> list:
    """R-28: the folder names under ``base`` a list may show, in directory
    order — a valid dataset/namespace name only: no hidden sibling (a lock, a
    journal, a next record), no record or marker file, no tmp/bak/trash
    directory of a running or broken transaction, no symlink; with generations no
    folder that only holds what a delete or a first download left."""
    base = Path(base)
    out = []
    for name in os.listdir(base):
        p = base / name
        if (DATASET_PART_RE.fullmatch(name) and not name.endswith(RESERVED_SUFFIXES)
                and p.is_dir() and not p.is_symlink() and P.is_listed(p)):
            out.append(name)
    return out


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ── the record ─────────────────────────────────────────────────────────────────

def read_json(path):
    """The object in a dataset's small file, None when it is missing or damaged. With
    generations one that another program holds raises OSError."""
    try:
        j = json.loads(P.platform_compat.read_small(path) or '')
    except ValueError:
        return None
    return j if isinstance(j, dict) else None


def read_record(root):
    """The record, read tolerantly: absent, unreadable, not an object, another
    schema version → None. With generations the record of a finished swap counts from
    the moment its content is the dataset, promoted or not, and a held one raises; and
    what a record says about the hub counts for the content it was written for alone (a
    backup copied over the folder is another one: an upload would take the newer
    episodes off the hub)."""
    pending = pending_record(root)
    rec = pending['record'] if pending and pending.get('record') else read_json(record_path(root))
    if not isinstance(rec, dict) or rec.get('v') != RECORD_VERSION:
        return None
    if P.generations_on():
        live = P.read_layout(root).live or ''
        if rec.pop('generation', '' if P.name_of(live) else live) != live:   # (a plain one may bring its own)
            rec = {k: v for k, v in rec.items() if k not in SYNC_STATE}
            if hides(rec):                                # the numbers are the other content's
                rec['private_here'] = {'from': 0}
    return rec


def write_json_atomic(path, obj) -> None:
    """temp in the same dir + fsync + ``os.replace`` (with generations tried again while
    another program holds the old file, and no temp left behind)."""
    path = Path(path)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        with open(tmp, 'wb') as f:
            f.write(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode('utf-8'))
            f.flush()
            os.fsync(f.fileno())
        P.platform_compat.replace_with_retry(tmp, path)
    except OSError:
        if P.generations_on():
            tmp.unlink(missing_ok=True)
        raise


def write_record(root, rec, path=None) -> None:
    promote_record(root)
    if P.generations_on():
        rec = {**rec, 'generation': P.read_layout(root).live}
    write_json_atomic(path or record_path(root), rec)


def marker_stamp(root):
    """The crash marker there is now, as a fact a swap can note; None without one."""
    try:
        return session_marker_path(root).stat().st_mtime_ns
    except FileNotFoundError:
        return None


def pending_record(root):
    """With generations: what a swap noted (``{'record', 'generation', 'marker'}``) when
    its content is the dataset and the note is still there, else None."""
    note = read_json(record_next_path(root)) if P.generations_on() else None
    return note if note and note.get('generation') == P.read_layout(root).live else None


def promote_record(root) -> None:
    """Make the record of a finished swap THE record; the note of any other one goes. The
    crash marker it noted warned of the content that is gone; one of a later session
    stays. Every step may be repeated."""
    if not P.generations_on():
        return
    note = pending_record(root) or {}
    if note.get('marker') is not None and marker_stamp(root) == note['marker']:
        P.platform_compat.unlink_with_retry(session_marker_path(root))
    if note.get('record'):
        write_json_atomic(record_path(root), note['record'])
    P.platform_compat.unlink_with_retry(record_next_path(root))


def own_record(root, repo_id) -> dict:
    """The record only when ``repo_id`` is the folder's own id ``<ns>/<name>`` AND
    the record names it (G-11, H-7: an old page can upload folder X as repo Y;
    nothing about Y is ever read from or written into X's record). ``{}`` else."""
    if not P.same_id(repo_id, folder_id(root)):
        return {}
    rec = read_record(root)
    return rec if rec and P.same_id(rec.get('repo_id'), repo_id) else {}


def record_that_counts(root) -> dict:
    """The folder's own record, for whoever writes the next one from it. One that is there and says nothing (damaged, of
    another schema or another repository) is no word that none of its takes is private: then all of them count."""
    return own_record(root, folder_id(root)) or (nobody_knows(root) if record_path(root).exists() else {})


def nobody_knows(root) -> dict:
    """The record of a dataset whose takes nobody can tell about any more: each may be a private one."""
    return {'v': RECORD_VERSION, 'repo_id': folder_id(root), 'private_here': {'from': 0}}


# ── takes recorded with „Privat“ that are in no repository ────────────────────
#
# A repository is public or private as a whole, and the record said the same of a dataset: „private“. That cannot tell
# private takes that are only here from a dataset made public on purpose, and the next upload published them (until
# 2.41.15). So the record names them by their numbers in this dataset: ``private_here: {'takes': [2, 5], 'from': 7}``.
# ``from``: a session with „Privat“ began there, and every take from that one on is one. It is written before the session's
# first frame, so it is true at every moment, also behind a hard end. An edit writes the numbers anew, an upload that landed
# takes them out.

def takes_in(root) -> int:
    n = (read_json(Path(root) / 'meta' / 'info.json') or {}).get('total_episodes')
    return n if isinstance(n, int) else 0


def private_takes(record, numbers) -> list:
    """Those of ``numbers`` (takes of the dataset the record is of) that were recorded with „Privat“ and are in no
    repository. All of them when nobody can say which: a damaged note, and a dataset called private that was never online
    (an older release's, or one made of a private one)."""
    record = record or {}
    here = record.get('private_here')
    if here is None:
        return list(numbers) if record.get('private') is True and not record.get('hub_sha') else []
    takes, first = (here.get('takes', []), here.get('from')) if isinstance(here, dict) else (None, None)
    if not isinstance(takes, list) or not (first is None or isinstance(first, int)):
        return list(numbers)
    return [n for n in numbers if n in takes or first is not None and n >= first]


def private_from_now_on(record, total, private):
    """The note at the start of a session on a dataset with ``total`` takes: from here on, or no longer."""
    if private:
        return {'takes': private_takes(record, range(total)), 'from': total}
    here = (record or {}).get('private_here')
    return {'takes': private_takes(record, range(total))} if here is not None else None


def hides(record) -> bool:
    """May it have private takes that are only here, whatever their numbers?"""
    return (record or {}).get('private_here') not in (None, {'takes': []})


def known_private(*said):
    """Private as soon as one says so, None when nobody says anything."""
    return max((v for v in said if isinstance(v, bool)), default=None)


def made_of(*sources) -> dict:
    """What the record of a NEW dataset says about who may see it: exactly what would have been suggested for those it is
    made of, ``(record, root)`` each. One known to be private makes it private. Unknown stays unknown: „private“ cannot be
    trained in the cloud, and „public“ would be a claim. Then it names the repositories that can be asked when it is
    uploaded (``hub_reads.HubReads.hubstate``). Whose private takes it has only an edit knows, which counts them; until
    then all of them count."""
    said = [(rec or {}).get('private') for rec, _ in sources]
    here = {'private_here': {'from': 0}} if any(hides(rec) for rec, _ in sources) else {}
    if known_private(*said) or None not in said:
        return {'private': known_private(*said), **here}
    return {'made_of': sorted({repo for (rec, root), private in zip(sources, said) if private is None
                               for repo in (folder_id(root), *((rec or {}).get('made_of') or ()))}), **here}


def update_record(root, repo_id, **changes):
    """Read-modify-write; a value of None removes the key. Only for the folder's
    own id (H-7): any other repo id writes nothing (returns None); a record that
    names another repo is invalid and is replaced (``record_that_counts``)."""
    if not P.same_id(repo_id, folder_id(root)):
        return None
    rec = record_that_counts(root) or {'v': RECORD_VERSION, 'repo_id': repo_id}
    for k, v in changes.items():
        if v is None:
            rec.pop(k, None)
        else:
            rec[k] = v
    write_record(root, rec)
    return rec


# ── hashing ────────────────────────────────────────────────────────────────────

def sha256_file(path) -> str:
    h = hashlib.sha256()
    with P.platform_compat.retry_busy(P.platform_compat.open_to_read, path) as f:
        for b in iter(lambda: f.read(_CHUNK), b''):
            h.update(b)
    return h.hexdigest()


def git_sha1_bytes(data: bytes) -> str:
    return hashlib.sha1(b'blob %d\x00' % len(data) + data).hexdigest()


def git_sha1_file(path) -> str:
    h = hashlib.sha1(b'blob %d\x00' % os.path.getsize(path))
    with P.platform_compat.retry_busy(P.platform_compat.open_to_read, path) as f:
        for b in iter(lambda: f.read(_CHUNK), b''):
            h.update(b)
    return h.hexdigest()


def lfs_pointer(sha256_hex: str, size: int) -> bytes:
    """The git-lfs pointer file the hub's ``blob_id`` of an LFS file is the git
    sha1 of (P11: 171/171 LFS entries in 4 public repos)."""
    return f'version https://git-lfs.github.com/spec/v1\noid sha256:{sha256_hex}\nsize {size}\n'.encode()


def meta_digest(root) -> str:
    """sha256 over ``"<path>\\0<sha256(content)>\\n"`` of every file under ``meta/``
    in sorted order: THE local version id (the record's ``local_digest``, the
    commit-title marker, the sidecar's caches, the stale-page guard)."""
    root = Path(root)
    lines = []
    meta = root / 'meta'
    if meta.is_dir():
        for p in sorted(P.platform_compat.files_below(meta)):
            lines.append(f'{p.relative_to(root).as_posix()}\0{sha256_file(p)}\n')
    return hashlib.sha256(''.join(lines).encode('utf-8')).hexdigest()


def marker(digest: str) -> str:
    return f'{MARKER_PREFIX}{digest[:16]}]'


def manifest(sha256_by_path) -> dict:
    """The record's ``files``: sha256 of every file under data/, meta/episodes/, videos/."""
    return {p: h for p, h in sorted(sha256_by_path.items()) if p.startswith(EPISODE_TOP)}


def files_manifest(root) -> dict:
    """The record's ``files`` of a folder on disk (one read of every episode file)."""
    root = Path(root)
    out = {}
    for top in SYNC_DIRS:
        base = root / top
        if not base.is_dir():
            continue
        for p in P.platform_compat.files_below(base):
            rel = p.relative_to(root).as_posix()
            if rel.startswith(EPISODE_TOP) and '.cache' not in p.relative_to(root).parts:
                out[rel] = sha256_file(p)
    return manifest(out)


# ── content comparison ─────────────────────────────────────────────────────────

def local_files(root) -> dict:
    """``{relative path: size}`` of every file under data/, meta/, videos/ (no .cache)."""
    root = Path(root)
    out = {}
    for top in SYNC_DIRS:
        base = root / top
        if not base.is_dir():
            continue
        for p in P.platform_compat.files_below(base):
            if '.cache' not in p.relative_to(root).parts:
                out[p.relative_to(root).as_posix()] = p.stat().st_size
    return out


def hub_entries(tree_items) -> dict:
    """``list_repo_tree(recursive=True)`` items → ``{path: {size, blob_id,
    lfs_sha256}}`` for the sync dirs (folders, which have no ``blob_id``, are
    skipped)."""
    out = {}
    for t in tree_items:
        if not hasattr(t, 'blob_id') or not str(t.path).startswith(SYNC_TOP):
            continue
        lfs = getattr(t, 'lfs', None)
        out[t.path] = {'size': t.size, 'blob_id': t.blob_id,
                       'lfs_sha256': getattr(lfs, 'sha256', None) if lfs else None}
    return out


def file_equal_exact(root, rel, entry) -> bool:
    p = Path(root) / rel
    if p.stat().st_size != entry['size']:
        return False
    if entry['lfs_sha256']:
        return sha256_file(p) == entry['lfs_sha256']
    return git_sha1_file(p) == entry['blob_id']


def file_equal_decision(root, rel, entry) -> bool:
    """The decision's rule: data/ and meta/ exact, videos by size (exactness
    moves to the upload, §E2 step 4)."""
    if rel.startswith('videos/'):
        return (Path(root) / rel).stat().st_size == entry['size']
    return file_equal_exact(root, rel, entry)


def content_decision(root, hub_files) -> str:
    """A dataset without a synced record, decided by content (the descendant
    rule, R-5; P15: a resumed session never rewrites an earlier data,
    meta-episodes or video file — it only rewrites meta/info.json,
    meta/stats.json and meta/tasks.parquet)."""
    loc = local_files(root)
    common = set(loc) & set(hub_files)
    equal = {p for p in common if file_equal_decision(root, p, hub_files[p])}
    if set(loc) == set(hub_files) and equal == common:
        return 'current'
    l_ep = {p for p in loc if p.startswith(EPISODE_TOP)}
    h_ep = {p for p in hub_files if p.startswith(EPISODE_TOP)}
    if h_ep <= equal and l_ep - h_ep:
        return 'changed'          # local = hub + more sessions
    if l_ep <= equal and h_ep - l_ep:
        return 'newer'            # hub = local + more sessions
    return 'conflict'


def assumed_equal(root, hub_files) -> list:
    """The files a content decision TREATED as equal without hashing (the common
    videos of equal size): the upload checks exactly these against lfs.sha256."""
    loc = local_files(root)
    return sorted(p for p in set(loc) & set(hub_files)
                  if p.startswith('videos/') and loc[p] == hub_files[p]['size'])


def ours(hub, digest) -> bool:
    """The hub's newest change of ``meta/`` is OUR commit made from exactly this
    local state (its title carries ``marker(digest)``), and neither ``data/``
    nor ``videos/`` changed after it."""
    last = (hub or {}).get('last') or {}
    m = last.get('meta')
    if not m or marker(digest) not in (m.get('title') or ''):
        return False
    for f in ('data', 'videos'):
        x = last.get(f)
        if x and not (x['oid'] == m['oid'] or x['date'] < m['date']):
            return False
    return True


def now_online(record, total, private=True) -> dict:
    """What changes in the record once the dataset's ``total`` takes are in a repository: no private one is only here any
    more. (A session that has just begun goes on: its takes come after them.) A ``private`` repository keeps the dataset
    private, also when somebody deletes it there."""
    here = (record or {}).get('private_here')
    if here is None:
        return {}
    first = here.get('from') if isinstance(here, dict) else None
    return {'private_here': {'takes': [], 'from': first} if isinstance(first, int) and first >= total else None,
            **({'private': True} if private and private_takes(record, range(total)) else {})}


def decide(root, record, hub):
    """hub: None (not asked) | ``{'state': 'unreachable'}`` |
    ``{'state': 'absent', 'complete': bool}`` |
    ``{'state': 'present', 'head', 'trees': {data, meta, videos}, 'last':
    {folder: {oid, title, date}}, 'files': callable -> hub_entries(...)}``.

    ``complete`` = the listing could see private repos of that namespace (the
    token's own account); a partner's namespace is listed public-only, so its
    absence proves nothing. A present repo with no data/, meta/, videos/ tree
    (an empty repo) counts as absent."""
    record = record if isinstance(record, dict) else None
    synced = bool(record and record.get('hub_sha'))
    digest = meta_digest(root)
    local_changed = synced and (record.get('local_digest') != digest or record.get('tag_ok') is False)
    state = (hub or {}).get('state')
    if hub is None or state == 'unreachable' or (state == 'absent' and not hub.get('complete')):
        if local_changed:
            return 'changed', None, None
        reason = 'not_asked' if hub is None else ('unreachable' if state == 'unreachable' else 'not_visible')
        return 'unknown', reason, None
    if state == 'absent' or not any((hub.get('trees') or {}).values()):
        return 'local', None, None
    if synced:
        hub_changed = hub['head'] != record['hub_sha'] and hub['trees'] != record.get('hub_trees')
        if hub_changed and ours(hub, digest):
            repair = {'hub_sha': hub['head'], 'hub_trees': hub['trees'], **now_online(record, takes_in(root))}
            return ('changed' if record.get('tag_ok') is False else 'current'), None, repair
        return {(False, False): 'current', (False, True): 'newer',
                (True, False): 'changed', (True, True): 'conflict'}[(local_changed, hub_changed)], None, None
    state = content_decision(root, hub['files']())
    if state == 'current' and record and record.get('tag_ok') is False:   # an unconfirmed first upload
        state = 'changed'
    return state, None, None


# ── „Beide behalten" (three-way, G-2) ──────────────────────────────────────────

def plan_keep_both(local_ids, hub_ids, base_ids=None) -> list:
    """Three-way merge of two copies' episodes (G-2: what was deleted since the
    last sync stays deleted). Ids are ``v3_surgery.episode_identity`` values
    (data rows AND video packets, G-16). Per id with counts l (here), h
    (online), b (base; 0 without a base) keep ``clamp(l + h - b, 0, max(l, h))``
    copies — first from the local copy in its order, the rest from the hub copy
    in its order. So an episode deleted on either side since the base is gone,
    one added on either side is kept, the same take on both sides is kept once,
    and a take deliberately present twice in one copy stays twice. Without a
    base (a record-less dataset, or a base commit the hub no longer has) this is
    the union by multiplicity. Returns ``[('L'|'H', index), …]`` in output
    order."""
    cl, ch, cb = Counter(local_ids), Counter(hub_ids), Counter(base_ids or ())
    want = {x: max(0, min(cl[x] + ch[x] - cb[x], max(cl[x], ch[x]))) for x in set(cl) | set(ch)}
    out, used = [], Counter()
    for side, ids in (('L', local_ids), ('H', hub_ids)):
        for i, x in enumerate(ids):
            if used[x] < want[x]:
                out.append((side, i))
                used[x] += 1
    return out
