#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Datasets in generations, as on Windows, in this process and every Python process it starts (spec C, C5-05).

Not a test module. ``on()`` sets the seam ``platform_compat.DATASET_GENERATIONS`` and answers how to take it back;
``pytest -p generation_mode`` runs a whole suite that way (``test_dataset_generations.py`` runs the Daten suites
so). A child has its own copy of the seam: one whose path ``child_path.with_path`` sets calls ``on()`` first.
"""

from pathlib import Path
import sys

TEST_DIR = str(Path(__file__).resolve().parent)
PATHS = [str(Path(TEST_DIR).parent), TEST_DIR]
_ON = f'import sys; sys.path[:0] = {PATHS!r}; import generation_mode; generation_mode.on()\n'


def on():
    sys.path[:0] = [p for p in PATHS if p not in sys.path]
    import child_path
    from physical_ai_server.utils import platform_compat
    with_path, before = child_path.with_path, platform_compat.DATASET_GENERATIONS

    def off():
        platform_compat.DATASET_GENERATIONS, child_path.with_path = before, with_path
    platform_compat.DATASET_GENERATIONS = True
    child_path.with_path = lambda code, *paths: _ON + with_path(code, *paths)
    return off


def pytest_configure(config):
    """The suite's datasets are built in generations too, so a reader that joins the root and the name itself finds
    no folder there."""
    on()
    from physical_ai_server.data_processing import dataset_paths
    import test_v3_surgery_layout as layout
    for name in ('build_dataset', 'build_real_dataset'):
        build = getattr(layout, name)
        setattr(layout, name, lambda root, _build=build, **k: _build(dataset_paths.live_dir(root), **k))
