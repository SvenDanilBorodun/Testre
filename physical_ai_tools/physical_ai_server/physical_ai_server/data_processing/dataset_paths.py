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
import os
from pathlib import Path
import re
import sys
from typing import Optional, Union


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
RESERVED_NAME_DE = 'Ein Name darf nicht auf „.gen-“ und eine Zahl enden. Wähle einen anderen Namen.'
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
# ``<root>/<ns>/<name>`` is a dataset's LOGICAL path: its id, the key of its lease
# and the stem of its sibling files. On POSIX it is also the folder that holds the
# files. On Windows (``platform_compat.DATASET_GENERATIONS``) no folder is ever
# renamed: the files are in the generation folder ``<name>.gen-<n>``, an edit or a
# download builds the next one, and the pointer file ``<name>.current`` (the number)
# is replaced in one step. A folder that is not a dataset yet, or no longer, has a
# mark beside it (``.<name>.gen-<n>.unfinished``). So the dataset is the generation
# the pointer names or, when the pointer is missing or damaged, the newest one
# without a mark: neither file alone can hide a recording. A dataset the recorder
# makes has no pointer until its first edit or the next start. A plain folder
# ``<name>`` (recorded before generations, or copied in by hand) is generation 0.

_GENERATION = re.compile(r'(.+)\.gen-([1-9][0-9]*)')
_MARK_SUFFIX = '.unfinished'
# The longest file name LeRobot writes below a dataset's folder.
_LONGEST_FILE = os.path.join('videos', 'observation.images.gripper', 'chunk-000', 'file-000.mp4')


def generations_on() -> bool:
    return platform_compat.DATASET_GENERATIONS


def _split_name(name):
    """``(dataset name, generation)`` of a folder name; 0 for a plain one."""
    m = _GENERATION.fullmatch(name)
    return (m.group(1), int(m.group(2))) if m else (name, 0)


def generation_of(directory) -> int:
    return _split_name(Path(directory).name)[1]


def logical_path(directory) -> Path:
    """The dataset a folder belongs to (the path itself without generations)."""
    directory = Path(directory)
    return directory.with_name(_split_name(directory.name)[0]) if generations_on() else directory


def generation_dir(logical, n) -> Path:
    logical = Path(logical)
    return logical.with_name(f'{logical.name}.gen-{n}') if n else logical


def pointer_path(logical) -> Path:
    logical = Path(logical)
    return logical.with_name(f'{logical.name}.current')


def mark_path(directory) -> Path:
    directory = Path(directory)
    return directory.with_name(f'.{directory.name}{_MARK_SUFFIX}')


def marked_folder(name):
    """The folder that a file name beside a dataset marks, None for any other file."""
    return name[1:-len(_MARK_SUFFIX)] if name.startswith('.') and name.endswith(_MARK_SUFFIX) else None


def read_pointer(logical):
    """The generation the pointer names, None for a missing or damaged one."""
    try:
        text = platform_compat.retry_busy(pointer_path(logical).read_text, 'ascii').strip()
    except (OSError, ValueError):
        return None
    return int(text) if re.fullmatch(r'[0-9]{1,9}', text) else None


def _is_folder(path) -> bool:
    return path.is_dir() and not path.is_symlink() and not path.is_junction()


def generations(logical):
    """``({n: folder}, {marked n})`` of a dataset, from one listing."""
    logical = Path(logical)
    want = os.path.normcase(logical.name)
    folders, marked = {}, set()
    try:
        names = os.listdir(logical.parent)
    except OSError:
        return folders, marked
    for name in names:
        mark = marked_folder(name)
        if mark is not None:
            base, n = _split_name(mark)
            if os.path.normcase(base) == want:
                marked.add(n)
            continue
        base, n = _split_name(name)
        if os.path.normcase(base) == want and _is_folder(logical.parent / name):
            folders[n] = logical.parent / name
    return folders, marked


def live_generation(logical):
    """The generation that IS the dataset, None when there is none."""
    n = read_pointer(logical)
    if n is not None and _is_folder(generation_dir(logical, n)):
        return n
    folders, marked = generations(logical)
    return max(set(folders) - marked, default=None)


def next_generation(logical) -> Path:
    """The folder of the next generation: a number no folder, mark or pointer holds."""
    folders, marked = generations(logical)
    return generation_dir(logical, max([0, read_pointer(logical) or 0, *folders, *marked]) + 1)


def dataset_dir(logical) -> Path:
    """The folder with the files of the dataset ``logical``; for one that does not exist
    the folder a new one is made in. Raises DatasetPathError (German) for a name that
    cannot be a dataset's with generations, or too long for Windows."""
    logical = Path(logical)
    if not generations_on():
        return logical
    if generation_of(logical):
        raise DatasetPathError(RESERVED_NAME_DE)
    n = live_generation(logical)
    if n is not None:
        return generation_dir(logical, n)
    new = next_generation(logical)
    limit = platform_compat.MAX_PATH_CHARS
    if limit and len(os.path.join(new, _LONGEST_FILE)) > limit:
        raise DatasetPathError(PATH_TOO_LONG_DE)
    return new


def live_dir(path) -> Path:
    """``dataset_dir`` for a logical path or any generation folder of the dataset: a stage
    asks again under the dataset's lock, since another may have finished meanwhile."""
    return dataset_dir(logical_path(path))
