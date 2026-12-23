#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Takes a save that did not finish back out of a dataset (2026-12-23).

LeRobot saves an episode in a dozen steps: new data, video and episode files, and ``tasks.parquet``, ``info.json`` and
``stats.json`` rewritten in place. When one fails, the earlier ones stay, and a dataset that closes without an error is
no whole one. Its ``finalize()`` is no proof either way: after one that failed the next may return without the footer the
first could not write, or never return again.

So the recorder notes what the dataset holds each time it opens it (a Start, every checkpoint), and after a failure puts
exactly that back: SQLite's rollback journal, in memory. The proof is the comparison with the note, not a judgement: that
state is the one LeRobot had just opened. Every checkpoint makes the next save open files of its own, so what it leaves
is new files and those three.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import os
from pathlib import Path


def _sibling(name):
    try:
        return importlib.import_module(f'physical_ai_server.data_processing.{name}')
    except ImportError:
        spec = importlib.util.spec_from_file_location(
            f'_edubotics_sj_{name}', str(Path(__file__).with_name(f'{name}.py')))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


dataset_sync = _sibling('dataset_sync')

WRITTEN_BY_LEROBOT = ('data', 'meta', 'videos')
# Below a file nobody can make a folder: whatever is written there never is.
NOWHERE = Path(__file__)


class SaveJournal:
    """What the dataset in ``root`` holds now, while nobody writes to it."""

    def __init__(self, root):
        self._root = Path(root)
        self._small = {p: p.read_bytes() for p in (self._root / 'meta').iterdir() if p.is_file()}
        self._there = self._look()

    def _look(self) -> dict:
        """``{path: (size, mtime)}``, None for a folder and for a file kept whole."""
        def refused(error):                     # a file nobody saw would be „new“, and removed
            if not isinstance(error, FileNotFoundError):
                raise error
        there = {}
        for name in WRITTEN_BY_LEROBOT:
            for folder, _, files in os.walk(self._root / name, onerror=refused):
                there[Path(folder)] = None
                for path in (Path(folder, file) for file in files):
                    facts = path.stat()
                    there[path] = None if path in self._small else (facts.st_size, facts.st_mtime_ns)
        return there

    def take_back(self, dataset) -> bool:
        """Put the files back. True: they are what they were, and ``dataset`` can change them no more. Never raises, never
        waits for a held file."""
        # The one thing it could still make is the episode table's file, from the row it holds in memory: in the next
        # finalize(), or when Python frees it.
        dataset.meta.root = NOWHERE
        for _ in range(2):                      # the second lets go of a file the first could not finish (Windows)
            with contextlib.suppress(Exception):
                dataset.finalize()
            self._remove_what_is_new()
        for path, content in self._small.items():
            with contextlib.suppress(OSError):
                self._put_back(path, content)
        try:
            return (self._look() == self._there
                    and all(path.read_bytes() == content for path, content in self._small.items()))
        except OSError:
            return False

    def _remove_what_is_new(self):
        dataset_sync.remove_encoder_strays(self._root)
        for name in WRITTEN_BY_LEROBOT:
            for folder, _, files in os.walk(self._root / name, topdown=False):
                for path in (Path(folder, file) for file in files):
                    if path not in self._there:
                        with contextlib.suppress(OSError):
                            os.unlink(path)
                if Path(folder) not in self._there:
                    with contextlib.suppress(OSError):
                        os.rmdir(folder)

    @staticmethod
    def _put_back(path, content):
        if path.is_file() and path.read_bytes() == content:
            return
        new = path.with_name(f'.{path.name}.tmp')
        try:
            with open(new, 'wb') as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(new, path)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(new)
