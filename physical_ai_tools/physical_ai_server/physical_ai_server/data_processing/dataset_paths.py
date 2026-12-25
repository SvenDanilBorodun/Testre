#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Root confinement for every client-supplied dataset path (2026-08-06).

WHY THIS EXISTS. Every path below arrives over an UNAUTHENTICATED rosbridge,
which is the whole of the claim — the SPA's own student login gate
(physical_ai_manager/src/utils/authGate.js) now asks for a Supabase session
before the Daten tab renders, but that is a BROWSER-side gate on one client;
rosbridge itself authenticates nobody and any client that reaches it speaks
this protocol directly. Three surfaces took a path straight off the wire and
used it verbatim:

  * ``edit_worker.run_edit`` — ``delete_dataset_path`` fed the DESTRUCTIVE
    episode delete, so any student could destroy any other's episodes (and,
    with an absolute path, anything else the container could write);
    ``merge_dataset_list`` and ``output_path` were equally unchecked, and the
    output is WRITTEN to.
  * ``PhysicalAIServer.get_dataset_list_callback`` — joined a client-supplied
    ``user_id`` onto the save root, a directory-listing traversal.
  * ``FileBrowseUtils`` — no confinement at all; it walked to ``/`` (it went
    with the ``/browse_file`` service in spec C's C4-02).

So this module is the ONE place that decides "is this path inside the dataset
area", and it is deliberately paranoid:

  * ``os.path.join``/``pathlib`` DISCARD the root when a later segment is
    ABSOLUTE (``Path('/a') / '/etc'`` is ``/etc``), so an absolute segment is
    the easiest bypass and is handled by resolving and re-testing rather than
    by string surgery.
  * ``..`` is handled by ``resolve()``, not by scanning for the literal — a
    scan misses ``a/../../..`` spellings and symlink indirection.
  * Symlinks are FOLLOWED on both sides (``resolve()``), so a symlink planted
    inside the root that points outside it is refused. That is the safe
    direction: we judge where the path really lands, not what it is spelled.
  * BOTH sides are resolved, which also makes the check correct where the root
    itself sits behind a symlink (macOS ``/tmp`` -> ``/private/tmp``).
  * The root itself is refused by default: a dataset is ``<root>/<user>/<name>``
    and an edit targeting the root would take every student's work with it.

Stdlib-only and ROS-free on purpose: ``edit_worker`` runs as a bare subprocess
and must stay importable for compileall and the deps-free unit tests.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import sys
from typing import NamedTuple, Optional, Union


def _platform_compat():
    """``utils/platform_compat``: by package name in the image, by file path for the
    deps-free loaders (the loaders' usual pair, cached by key)."""
    try:
        return importlib.import_module('physical_ai_server.utils.platform_compat')
    except ImportError:
        key = '_edubotics_platform_compat'
        module = sys.modules.get(key)
        if module is None:
            path = Path(__file__).resolve().parent.parent / 'utils' / 'platform_compat.py'
            spec = importlib.util.spec_from_file_location(key, str(path))
            module = importlib.util.module_from_spec(spec)
            sys.modules[key] = module
            spec.loader.exec_module(module)
        return module


platform_compat = _platform_compat()

# Where recorded datasets live: <root>/<hf-user>/<dataset-name>.
# Single source of truth — PhysicalAIServer.DEFAULT_SAVE_ROOT_PATH is derived
# from this so the node and the edit subprocess can never disagree about what
# "inside" means. (Recorded datasets live inside the huggingface_cache volume;
# see docs/KNOWN-ISSUES.md — that is why confinement has to be per-PATH and
# cannot be done at the volume level.)
DATASET_ROOT_RELATIVE = '.cache/huggingface/lerobot'

# Where DOWNLOADED model checkpoints live: <root>/<hf-repo-id>.
#
# THREE PLACES USED TO DISAGREE ABOUT THIS, and the browse confinement turned
# the disagreement into a hard refusal (2026-08-07):
#
#   * ``data_manager.download_huggingface_repo(repo_type='model')`` WRITES here,
#     and its own comment says why — the vendored
#     ``ros2_ws/src/physical_ai_tools/lerobot`` tree is ``rm -rf``'d by the image
#     build, so downloads must land outside it;
#   * ``TrainingManager.get_weight_save_root_path()`` derived a DIFFERENT path
#     from ``lerobot.__file__``, i.e. the pip site-packages install, which
#     nothing ever writes to;
#   * React's ``constants/paths.js`` ``POLICY_MODEL_PATH`` named a THIRD path,
#     ``/root/ros2_ws/src/physical_ai_tools/lerobot/outputs/train/`` — inside
#     the very tree the build deletes.
#
# Before confinement the mismatch was merely useless (the modal opened on an
# empty directory and the student navigated UP). Afterwards
# „Modellpfad auswählen" opened on a path outside every browsable root and got
# a German security refusal with nowhere to go. This constant is now the single
# source of truth all three read, and
# ``physical_ai_server/test/test_model_root_agreement.py`` fences the
# cross-language half.
MODEL_ROOT_RELATIVE = 'ros2_ws/outputs/train'

# Student-facing German (Rule §1). Deliberately does NOT echo the offending
# path back: the message is surfaced in the browser, and reflecting an
# arbitrary caller-supplied string into the UI is its own small problem.
OUTSIDE_ROOT_DE = (
    'Der Pfad liegt außerhalb des Datensatz-Ordners und wurde aus '
    'Sicherheitsgründen abgelehnt.'
)
EMPTY_PATH_DE = 'Es wurde kein Pfad angegeben.'
PATH_TOO_LONG_DE = 'Dieser Name ist für Windows zu lang. Wähle einen kürzeren Namen.'


# Windows opens these names as DEVICES in every directory (``C:\\data\\NUL`` is the null device,
# ``CON`` the console), so a path ending in one resolves "inside" the root while it lands outside
# it: Windows spike S9 measured ``confine`` accept ``<dataset>\\NUL`` and ``<dataset>\\CON`` on
# Windows Server 2025 (2026-12-11). The table is CPython 3.13's ``ntpath._reserved_names``
# (``os.path.isreserved``, which 3.12 lacks): the base name before the first dot, trailing spaces
# removed, upper-cased. A name WITH an extension (``NUL.txt``) is a device on older Windows too,
# so it is refused as well (a false refusal is harmless: no dataset file is named like that).
_WINDOWS_DEVICE_NAMES = frozenset(
    {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'}
    | {f'COM{c}' for c in '123456789\u00b9\u00b2\u00b3'}
    | {f'LPT{c}' for c in '123456789\u00b9\u00b2\u00b3'}
)


def is_windows_device_name(component: str) -> bool:
    """True when ``component`` (one path component) names a Windows device."""
    return component.partition('.')[0].rstrip(' ').upper() in _WINDOWS_DEVICE_NAMES


def _judges_device_names() -> bool:
    """Device names exist only on Windows; elsewhere ``NUL`` is an ordinary name (a task named
    „Con" records under ``…/con`` on the robot). A function, so a test can judge as Windows."""
    return os.name == 'nt'


class DatasetPathError(Exception):
    """Raised when a client-supplied path escapes the dataset root.

    Carries the GERMAN student-facing text as ``str(exc)`` so callers can
    surface it directly, matching ``DataEditError``'s contract.
    """


def dataset_root() -> Path:
    """The one directory client-supplied dataset paths may live under."""
    return platform_compat.data_root() or Path.home() / DATASET_ROOT_RELATIVE


def model_root() -> Path:
    """The one directory downloaded model checkpoints live under.

    Derived from :data:`MODEL_ROOT_RELATIVE` and NOT from ``lerobot.__file__``.
    The lerobot-derived form was the defect: it named the pip install's
    ``outputs/train``, which nothing writes to, while the downloader wrote to
    ``~/ros2_ws/outputs/train`` and React browsed a third path inside the tree
    the image build deletes.

    Stdlib-only, like the rest of this module — ``edit_worker`` runs as a bare
    subprocess and the deps-free unit tests import it without lerobot. That is
    also why it can no longer fail: there is nothing left to resolve.
    """
    root = platform_compat.data_root()
    return Path.home() / MODEL_ROOT_RELATIVE if root is None else root.parent / 'models'


def browsable_roots():
    """Roots an upload's ``ControlHfServer.local_dir`` may lie under: datasets,
    plus model checkpoints.

    Deliberately WIDER than the edit/delete confinement, which stays
    dataset-only: an upload only reads. The pair was the file browser's, which
    React opened at both roots; the browser went with spec C's C4-02.

    The falsy filter is kept although :func:`model_root` can no longer return
    None: an empty allowlist must never reach ``confine_any``, which is the one
    place that would then have to decide what "no roots" means.
    """
    return [r for r in (dataset_root(), model_root()) if r]


def confine(
    candidate: Optional[Union[str, Path]],
    root: Optional[Union[str, Path]] = None,
    *,
    allow_root: bool = False,
) -> Path:
    """Return ``candidate`` resolved, or raise if it escapes ``root``.

    ``root`` defaults to :func:`dataset_root`. It is a PARAMETER rather than an
    environment variable on purpose: tests need to relocate it, but nothing
    reachable from the wire may. In particular the edit payload — which is
    built from the ROS request — must never carry it.

    Raises:
        DatasetPathError: with a German, student-facing message.
    """
    if candidate is None:
        raise DatasetPathError(EMPTY_PATH_DE)
    # A non-str/Path (a list, an int off a malformed payload) must be refused
    # rather than coerced — str(['/etc']) is a path-shaped string.
    if not isinstance(candidate, (str, Path)):
        raise DatasetPathError(EMPTY_PATH_DE)
    text = str(candidate).strip()
    if not text:
        raise DatasetPathError(EMPTY_PATH_DE)
    # A NUL byte makes the OS-level check disagree with the Python-level one.
    if '\x00' in text:
        raise DatasetPathError(OUTSIDE_ROOT_DE)

    root_path = Path(root) if root is not None else dataset_root()
    try:
        # strict=False: a merge OUTPUT path legitimately does not exist yet,
        # and the root itself may not exist on a fresh container.
        resolved_root = root_path.resolve()
        resolved = Path(text).resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        # RuntimeError: symlink loop on some platforms.
        raise DatasetPathError(OUTSIDE_ROOT_DE) from exc

    if resolved == resolved_root:
        if allow_root:
            return resolved
        raise DatasetPathError(OUTSIDE_ROOT_DE)

    # `in resolved.parents` is an exact ancestor test over path COMPONENTS, so
    # it cannot be fooled by a sibling with a shared prefix the way a
    # `startswith` on the string form can (`/a/lerobot-evil` vs `/a/lerobot`).
    if resolved_root not in resolved.parents:
        raise DatasetPathError(OUTSIDE_ROOT_DE)
    # On Windows a component below the root that names a device lands OUTSIDE it
    # whatever its spelling (see `_WINDOWS_DEVICE_NAMES`).
    if _judges_device_names() and any(
            is_windows_device_name(part)
            for part in resolved.relative_to(resolved_root).parts):
        raise DatasetPathError(OUTSIDE_ROOT_DE)
    return resolved


def confine_any(
    candidate: Optional[Union[str, Path]],
    roots,
    *,
    allow_root: bool = False,
) -> Path:
    """Like :func:`confine`, but accept the path if it is under ANY root.

    An upload's ``local_dir`` legitimately lies in two areas — recorded datasets
    under ``~/.cache/huggingface/lerobot`` and model checkpoints under
    ``outputs/train`` (:func:`browsable_roots`). The file browser, removed in
    spec C's C4-02, served the same two, and confining it to the dataset root
    alone made „Modellpfad auswählen" refuse every path it was ever opened with.

    Refuses when ``roots`` is empty rather than accepting everything — an empty
    allowlist must never mean "allow all".
    """
    roots = [r for r in (roots or []) if r]
    if not roots:
        raise DatasetPathError(OUTSIDE_ROOT_DE)
    last = None
    for root in roots:
        try:
            return confine(candidate, root, allow_root=allow_root)
        except DatasetPathError as exc:
            last = exc
    raise last


def is_inside(
    candidate: Optional[Union[str, Path]],
    root: Optional[Union[str, Path]] = None,
    *,
    allow_root: bool = False,
) -> bool:
    """Boolean form of :func:`confine`, for callers that return a dict."""
    try:
        confine(candidate, root, allow_root=allow_root)
        return True
    except DatasetPathError:
        return False


def safe_under(
    root: Union[str, Path],
    candidate: Optional[str],
    *,
    allow_root: bool = False,
) -> Path:
    """Resolve a client-supplied MULTI-component path against ``root``.

    The shape of a trusted root plus something like ``<namespace>/<name>`` or
    ``<model>/pretrained_model/train_config.json`` (the removed
    ``get_training_info_callback``'s, which ``open()``ed it). The naive ``root / candidate`` is the bug — pathlib DISCARDS ``root`` when
    the right-hand side is ABSOLUTE, so ``root / '/etc/passwd'`` is
    ``/etc/passwd``.

    :func:`safe_child` is the wrong primitive here: it refuses EVERY separator,
    because an HF user id is one component, and these values legitimately have
    three.

    An ABSOLUTE argument that lands inside ``root`` is deliberately ACCEPTED
    rather than refused for being absolute. Both spellings name the same file,
    the confinement is what makes either safe, and the file browser handed back
    absolute paths — refusing them would be the same self-inflicted refusal
    that made „Modellpfad auswählen" unusable when the browsable set and
    React's seed disagreed. What is refused is where a path LANDS, never how it
    is spelled; :func:`confine` decides that, including ``..``, symlinks and
    NUL bytes.
    """
    if candidate is None or not isinstance(candidate, str) or not candidate.strip():
        raise DatasetPathError(EMPTY_PATH_DE)
    return confine(Path(root) / candidate.strip(), root, allow_root=allow_root)


def safe_child(
    root: Union[str, Path],
    name: Optional[str],
    *,
    allow_root: bool = False,
) -> Path:
    """Join a single client-supplied NAME onto ``root``, confined.

    This is the ``get_dataset_list_callback`` shape: the caller has a trusted
    root and one untrusted component. Written as its own helper because the
    naive ``root / name`` is the exact bug — pathlib DISCARDS ``root`` when
    ``name`` is absolute, so ``root / '/etc'`` is ``/etc``.
    """
    if name is None or not isinstance(name, str) or not name.strip():
        raise DatasetPathError(EMPTY_PATH_DE)
    # Refuse a separator outright: a legitimate user id / dataset name is one
    # component. This is a cheap early no, and `confine` below is the fence.
    if os.sep in name or (os.altsep and os.altsep in name):
        raise DatasetPathError(OUTSIDE_ROOT_DE)
    return confine(Path(root) / name, root, allow_root=allow_root)


# ── where a dataset's files are (spec C, C5-05) ───────────────────────────────
#
# ``<root>/<ns>/<name>`` IS a dataset: its id, the key of its lease and the stem of its
# sibling files. On POSIX it is also the folder with the files. On Windows
# (``platform_compat.DATASET_GENERATIONS``) that folder is never renamed and holds:
#
#   gen-<8 hex>/             a generation: ``meta/``, ``data/``, ``videos/``
#   gen-<8 hex>.incomplete   its mark: it is being built or removed
#   current                  the pointer: the generation that is the dataset
#   gen-<8 hex>.deleted      the tombstone, the pointer of a dataset that was deleted
#   gen-<8 hex>.part         a split made it: the dataset the episodes come from, and the
#                            generation that dataset had then
#
# A generation's NAME is its identity: drawn at random, never made from what is there and
# never used again. So whatever a hand copies over the folder (another PC's dataset of
# that name, a backup) lies beside what was there, and no mark counts for another content.
# (Two states of ONE generation are the limit: ``docs/KNOWN-ISSUES.md``.)
# An edit or a download builds the next generation in place under its mark, and that mark,
# renamed to ``current``, is its pointer: ONE step makes it whole and the dataset.
# A split is one step too, the other dataset's: while that one still is the generation the
# episodes come from, the new dataset is not there yet, however whole it lies on the disk.
#
# ``meta/``, ``data/`` and ``videos/`` directly in the folder are a generation too: a
# dataset from before generations, or one copied in by hand. It is called after the disk's
# number of its ``meta`` folder, which a copy of it does not have.
#
# The dataset is the generation the pointer names or, when the pointer is missing or
# damaged, the whole one that was written last: neither file alone can hide a recording.
# A file that cannot be READ is neither: every function here then raises, and nothing is
# changed.

_GENERATION = re.compile(r'gen-[0-9a-f]{8}')
_BESIDE = re.compile(r'(gen-[0-9a-f]{8}|plain-[0-9]+)\.(incomplete|deleted|part)')
# A pointer, or a split's sign, whose writer ended before its replacement.
_UNWRITTEN = re.compile(r'\.(current|(gen-[0-9a-f]{8}|plain-[0-9]+)\.part)\.\d+\.tmp')
PLAIN_FOLDERS = ('meta', 'data', 'videos')
# The longest path LeRobot opens below a generation, but for one 9 characters longer
# that the limit's own 19 characters below MAX_PATH leave room for (a frame of images/).
_LONGEST_FILE = os.path.join('videos', 'observation.images.gripper', 'chunk-000', 'file-000.mp4')


def generations_on() -> bool:
    return platform_compat.DATASET_GENERATIONS


def only_in_the_images_layout(what):
    """There an edit moves folders by their names, and whoever undoes one removes what stands under a name. With generations
    that folder holds every content of a dataset, and what the images' layout leaves came with a copy by hand: a journal and a
    backup of a robot had the app's newer dataset deleted at its next start (2026-12-24). So who undoes that way asks here
    first, and a caller that comes with generations is a mistake, said at once."""
    if generations_on():
        raise RuntimeError(f"{what} is the images' layout's alone")


def generation_dir(dataset, name) -> Path:
    return Path(dataset) / name if _GENERATION.fullmatch(name) else Path(dataset)


def name_of(folder):
    """The name of a generation's own folder, None for any other folder."""
    name = Path(folder).name
    return name if _GENERATION.fullmatch(name) else None


def pointer_path(dataset) -> Path:
    return Path(dataset) / 'current'


def mark_path(dataset, name) -> Path:
    return Path(dataset) / f'{name}.incomplete'


def tombstone_path(dataset, name) -> Path:
    return Path(dataset) / f'{name}.deleted'


def part_path(dataset, name) -> Path:
    return Path(dataset) / f'{name}.part'


def points_at(dataset, name) -> bool:
    return _read_pointer(pointer_path(dataset)) == name


def halves_of(source) -> list:
    """``(dataset, generation)``: what splits of ``source`` made and never came to (``hub_sync.part_of``)."""
    source, out = Path(source), []
    for new in sorted(source.parent.iterdir()) if source.parent.is_dir() else ():
        for name in _look(new).parts if new != source else ():
            of = (split_from(new, name) or (None,))[0]
            if of and same_id(f'{of.parent.name}/{of.name}', f'{source.parent.name}/{source.name}') and _waits_for_its_split(new, name):
                out.append((new, name))
    return out


def split_from(dataset, name):
    """``(dataset, generation)`` a split took the episodes of the generation ``name`` from, None when no sign says so."""
    try:
        said = json.loads(platform_compat.read_small(part_path(dataset, name)) or '')
        return Path(dataset).parents[1].joinpath(*said['of'].split('/')), said['generation']
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def _waits_for_its_split(dataset, name) -> bool:
    """The episodes of the generation ``name`` are still in the dataset a split takes them
    from. A sign that says nothing, or names a dataset that is gone, hides nothing."""
    source, generation = split_from(dataset, name) or (None, None)
    return generation is not None and _read_pointer(pointer_path(source)) == generation


def _read_pointer(path):
    """The generation it names, None for a missing or damaged file."""
    try:
        name = json.loads(platform_compat.read_small(path) or '')['generation']
    except (ValueError, TypeError, KeyError):
        return None
    return name if isinstance(name, str) else None


class _Names(NamedTuple):
    """What the names in a dataset's folder say; no file is opened for it."""

    folders: set                # every generation there
    marked: set
    deleted: set                # the tombstones
    parts: set                  # those a split made
    pointer: bool               # there is one
    litter: list                # names of pointers never finished
    empty: bool                 # nothing but the pointer and litter is in it, or it is not there


def _look(dataset) -> _Names:
    folders, beside, pointer, litter, empty = set(), {'incomplete': set(), 'deleted': set(), 'part': set()}, False, [], True
    try:
        with os.scandir(dataset) as entries:
            for e in entries:
                if _UNWRITTEN.fullmatch(e.name):
                    litter.append(e.name)
                    continue
                if e.name == pointer_path('').name:
                    pointer = True
                    continue
                empty = False
                sign = _BESIDE.fullmatch(e.name)
                if sign:
                    beside[sign.group(2)].add(sign.group(1))
                elif (e.name == 'meta' or name_of(e.name)) and e.is_dir(follow_symlinks=False) and not e.is_junction():
                    folders.add(name_of(e.name) or f'plain-{e.inode()}')
    except (FileNotFoundError, NotADirectoryError):
        pass
    return _Names(folders, *beside.values(), pointer, litter, empty)


class Layout(NamedTuple):
    """What a dataset's folder holds, from one look."""

    live: Optional[str]         # the generation that is the dataset
    pointed: bool               # the pointer names it
    folders: frozenset          # every generation there
    rubbish: frozenset          # those of them that are to be removed
    marked: frozenset
    deleted: frozenset          # what a tombstone names
    litter: tuple               # names of pointers never finished, and signs of splits long done
    empty: bool                 # nothing but the pointer is in the folder, or it is not there


def read_layout(dataset) -> Layout:
    """Raises OSError when the pointer, or the folder, cannot be read."""
    dataset = Path(dataset)
    there = _look(dataset)
    now = _read_pointer(pointer_path(dataset))
    gone = there.marked | there.deleted
    if now in there.folders & gone and _has_every_part(generation_dir(dataset, now)):
        gone = gone - {now}             # no step of ours points at it: a backup was copied over the folder
    waiting = {name for name in there.parts & there.folders if _waits_for_its_split(dataset, name)}
    gone |= waiting
    whole = there.folders - gone
    pointed = now in whole
    live = now if pointed else max(whole, key=lambda name: (_written_at(dataset, name), name), default=None)
    return Layout(live, pointed, frozenset(there.folders), frozenset(there.folders & gone),
                  frozenset(there.marked), frozenset(there.deleted),
                  (*there.litter, *(part_path('', name).name for name in there.parts - waiting)), there.empty)


def _has_every_part(folder) -> bool:
    """A content that was half removed has not: what stayed is what another program held."""
    return (folder / 'meta' / 'info.json').is_file() and all(
        platform_compat.files_below(folder / part) for part in PLAIN_FOLDERS)


def _written_at(dataset, name):
    """When a session or an edit last wrote to the generation: each ends with info.json."""
    try:
        return os.stat(generation_dir(dataset, name) / 'meta' / 'info.json').st_mtime_ns
    except (FileNotFoundError, NotADirectoryError):
        return 0


def live_dir(dataset) -> Path:
    """The folder with the files of ``dataset``; for one that does not exist the folder a
    new one can be made in (``new_dir``). A stage asks once it holds the dataset's lock."""
    dataset = Path(dataset)
    if not generations_on():
        return dataset
    live = read_layout(dataset).live
    return new_dir(dataset) if live is None else generation_dir(dataset, live)


def new_dir(dataset) -> Path:
    """The folder of a generation nobody has yet: another one with every call. Raises
    DatasetPathError (German) when Windows could not open its files."""
    while True:
        new = Path(dataset) / f'gen-{secrets.token_hex(4)}'
        if not new.exists():
            break
    limit = platform_compat.MAX_PATH_CHARS
    if limit and len(os.path.join(new, _LONGEST_FILE)) > limit:
        raise DatasetPathError(PATH_TOO_LONG_DE)
    return new


def is_listed(folder) -> bool:
    """A dataset's or an account's folder is shown by a list, but for one that is empty or
    only holds what a delete or a first download left. The names alone say so: a list
    opens no file and waits for nobody, since the node answers one between two commands
    to a moving arm. So it also names what ``waits_for_its_split``, which the page's
    library, a process of its own, leaves out. A folder that cannot be listed now is
    shown."""
    if not generations_on():
        return True
    try:
        there = _look(folder)
    except OSError:
        return True
    whole = there.folders - there.marked - there.deleted
    return bool(whole or there.pointer and there.folders or not (there.marked or there.deleted or there.empty))


def waits_for_its_split(dataset) -> bool:
    """A split made it and has not taken the episodes from the other dataset yet: it is
    nobody's (``read_layout``), unless something else was recorded under its name. Raises
    OSError when that cannot be read."""
    return generations_on() and any(_waits_for_its_split(dataset, name) for name in _look(dataset).parts) and (
        read_layout(dataset).live is None)


def walk(root):
    """``(folder, files)`` of a dataset's content below ``root`` (``live_dir``): beside a
    plain one lie the other generations."""
    for folder, folders, files in os.walk(root):
        if generations_on() and folder == str(root):
            folders[:] = [name for name in folders if name_of(name) is None]
        yield folder, files


# ── one spelling of a dataset ─────────────────────────────────────────────────
#
# Windows' disks ignore case: „Wuerfel" and „wuerfel" are one folder. Without
# generations every name is what it is.

def _fold(text) -> str:
    return str(text).casefold() if generations_on() else str(text)


def same_id(a, b) -> bool:
    return isinstance(a, str) and isinstance(b, str) and _fold(a) == _fold(b)


class LeaseKey(str):
    """A dataset's path as the key of its lease: spelled as given, equal in any case."""

    def __eq__(self, other):
        return isinstance(other, str) and self.casefold() == other.casefold()

    def __hash__(self):
        return hash(self.casefold())


def lease_key(dataset) -> str:
    """Reads nothing from the disk: it is asked for under the lease registry's lock."""
    key = os.path.abspath(os.path.normpath(str(dataset)))
    return LeaseKey(key) if generations_on() else key


def on_disk(dataset) -> Path:
    """``<root>/<ns>/<name>`` as the disk spells it, unchanged for one that is not there."""
    dataset = Path(dataset)
    if not generations_on():
        return dataset
    return _spelled(_spelled(dataset.parent) / dataset.name)


def _spelled(path):
    try:
        names = os.listdir(path.parent)
    except OSError:
        return path
    if path.name in names:
        return path
    for name in names:
        if name.casefold() == path.name.casefold() and os.path.exists(path):
            return path.with_name(name)
    return path
