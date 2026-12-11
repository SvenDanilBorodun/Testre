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
  * ``FileBrowseUtils`` — no confinement at all; it walks to ``/``.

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

import os
from pathlib import Path
from typing import Optional, Union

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

# huggingface_hub's own download cache — where ``from_pretrained`` puts a model
# and therefore where ``inference_manager.get_saved_policies`` finds every
# policy it offers the student. A SIBLING of DATASET_ROOT_RELATIVE under
# ``~/.cache/huggingface``, never a parent or child of it.
HF_HUB_CACHE_RELATIVE = '.cache/huggingface/hub'

# Student-facing German (Rule §1). Deliberately does NOT echo the offending
# path back: the message is surfaced in the browser, and reflecting an
# arbitrary caller-supplied string into the UI is its own small problem.
OUTSIDE_ROOT_DE = (
    'Der Pfad liegt außerhalb des Datensatz-Ordners und wurde aus '
    'Sicherheitsgründen abgelehnt.'
)
EMPTY_PATH_DE = 'Es wurde kein Pfad angegeben.'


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
    return Path.home() / DATASET_ROOT_RELATIVE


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
    return Path.home() / MODEL_ROOT_RELATIVE


def browsable_roots():
    """Roots the FILE BROWSER may show: datasets, plus model checkpoints.

    Deliberately WIDER than the edit/delete confinement, which stays
    dataset-only: browsing is read-only, and React opens this browser with
    BOTH ``DEFAULT_PATHS.DATASET_PATH`` and ``DEFAULT_PATHS.POLICY_MODEL_PATH``
    („Modellpfad auswählen"). Confining it to the dataset root alone refused
    every path that second entry point was ever opened with.

    The falsy filter is kept although :func:`model_root` can no longer return
    None: an empty allowlist must never reach ``confine_any``, which is the one
    place that would then have to decide what "no roots" means.
    """
    return [r for r in (dataset_root(), model_root()) if r]


def hf_hub_cache_root() -> Path:
    """Where ``from_pretrained`` caches downloaded models.

    A THIRD legitimate location, and the reason :func:`policy_roots` is not
    just :func:`browsable_roots`: ``inference_manager.get_saved_policies``
    enumerates ``~/.cache/huggingface/hub/models--*/snapshots/*/pretrained_model``
    and hands those exact paths to the React dropdown, so confining
    ``TaskInfo.policy_path`` to the browsable pair would refuse every policy a
    student actually has. It is a sibling of :func:`dataset_root` under
    ``~/.cache/huggingface`` but NOT inside it — ``lerobot`` and ``hub`` are two
    directories, so neither root implies the other.
    """
    return Path.home() / HF_HUB_CACHE_RELATIVE


def policy_roots():
    """Roots a client-supplied INFERENCE policy path may live under.

    Two entries, both real: ``model_root()`` is where
    ``download_huggingface_repo(repo_type='model')`` writes, and
    :func:`hf_hub_cache_root` is where ``from_pretrained`` caches. The dataset
    root is deliberately NOT here — a policy is never a recorded dataset, and a
    wider allowlist buys nothing.
    """
    return [r for r in (model_root(), hf_hub_cache_root()) if r]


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

    The file BROWSER legitimately serves two areas — recorded datasets under
    ``~/.cache/huggingface/lerobot`` and downloaded model checkpoints under
    lerobot's ``outputs/train`` (React seeds it with both:
    ``DEFAULT_PATHS.DATASET_PATH`` and ``DEFAULT_PATHS.POLICY_MODEL_PATH``).
    Confining it to the dataset root alone made „Modellpfad auswählen" refuse
    every path it was ever opened with.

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

    The ``get_training_info_callback`` shape: a trusted root plus something like
    ``<model>/pretrained_model/train_config.json``, which is then ``open()``ed.
    The naive ``root / candidate`` is the bug — pathlib DISCARDS ``root`` when
    the right-hand side is ABSOLUTE, so ``root / '/etc/passwd'`` is
    ``/etc/passwd``.

    :func:`safe_child` is the wrong primitive here: it refuses EVERY separator,
    because an HF user id is one component, and these values legitimately have
    three.

    An ABSOLUTE argument that lands inside ``root`` is deliberately ACCEPTED
    rather than refused for being absolute. Both spellings name the same file,
    the confinement is what makes either safe, and the file BROWSER hands back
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
