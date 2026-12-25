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
first could not write, or raise the same error every time.

So the recorder notes what the dataset holds at a Start and after every save it closed, and after a failure puts exactly
that back: SQLite's rollback journal. The proof is the comparison with the note, not a judgement: that state is the one
LeRobot had just closed. Every checkpoint makes the next save open files of its own, so what it leaves is new files and
those three.

A session that dies inside a save, or before the disk has it, puts nothing back. For that the note is in the crash marker
too, and the order on the disk is SQLite's: the note, the save, the save's files (``flush``), the next note. After a hard
end the note decides (``settle``), as a hot journal does, and no look at the content: that would judge the PC and every
old take too, and could cost a take that is whole.
"""

from __future__ import annotations

import base64
import contextlib
import gc
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys


def _sibling(name):
    try:
        return importlib.import_module(f'physical_ai_server.data_processing.{name}')
    except ImportError:
        spec = importlib.util.spec_from_file_location(
            f'_edubotics_sj_{name}', str(Path(__file__).with_name(f'{name}.py')))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


dataset_paths = _sibling('dataset_paths')
dataset_sync = _sibling('dataset_sync')

WRITTEN_BY_LEROBOT = ('data', 'meta', 'videos')
# Below a file nobody can make a folder: whatever is written there never is.
NOWHERE = Path(__file__)


def let_go(dataset) -> None:
    """From now on LeRobot's ``dataset`` changes no file, and none of its files is open in this process. Never raises.

    What it could still make is the episode table's file, from the row it holds in memory: in the next ``finalize()``, or
    when Python frees it, in the middle of the next session and into a dataset that was repaired meanwhile. And pyarrow
    closes a file only when its writer closes without an error. One that never does, or that failed while it was made
    and is known to nobody but the error's traceback, keeps it open; Windows removes and replaces no open file."""
    with contextlib.suppress(Exception):
        folder = Path(dataset.root)
        dataset.meta.root = NOWHERE
        for _ in range(2):                      # the second closes what the first could not finish
            with contextlib.suppress(Exception):
                dataset.finalize()
        writers = getattr(sys.modules.get('pyarrow.parquet'), 'ParquetWriter', ())
        for writer in [o for o in gc.get_objects() if issubclass(type(o), writers)]:
            with contextlib.suppress(Exception):    # one that writes to no path at all
                if folder in Path(writer.where).parents:
                    writer.file_handle.close()


WHOLE, KEPT, UNDONE, UNFIT = 'whole', 'kept', 'undone', 'unfit'


def settle(dataset):
    """What the note in the crash marker of a dead session makes of its dataset:

    ``WHOLE``   it is what the note says: the session died between two saves;
    ``KEPT``    it holds one finished save more, whose note the disk never got;
    ``UNDONE``  a save had begun and its take is not whole: it is taken back, and the student has one episode less;
    ``UNFIT``   the take is whole and one of the small files does not count it: nothing is touched, „Reparieren“ makes
                the file again from the takes, and no gate may call this dataset intact;
    ``None``    the note decides nothing: there is none, it is another content's, or not everything could be put back.

    Raises what this PC cannot read just now (``platform_compat.unreadable``): then nobody decides anything. The caller
    holds the dataset."""
    root = dataset_paths.live_dir(dataset)
    text = dataset_paths.platform_compat.read_small(dataset_sync.session_marker_path(dataset))
    try:
        note = json.loads(text or '')['holds']
        if note['folder'] != root.name:
            return None
        journal = SaveJournal.__new__(SaveJournal)
        journal._root = root
        journal._small = {root / 'meta' / name: base64.b64decode(content) for name, content in note['small'].items()}
        journal._there = {root / path: facts and tuple(facts) for path, facts in note['there'].items()}
        episodes = json.loads(journal._small[root / 'meta' / 'info.json'])['total_episodes']
        if any(path.parent != root / 'meta' for path in journal._small):
            return None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if journal.still_holds():
        return WHOLE
    # What is not in the note is removed, so it must be this content's note: every old file is the noted one, and what is
    # new is one save, which makes one file in each folder.
    now = journal._look()
    new = [path.parent for path, facts in now.items() if facts is not None and path not in journal._there]
    if (any(facts is not None and now.get(path) != facts for path, facts in journal._there.items())
            or len(new) - new.count(root / 'meta') > len(set(new) - {root / 'meta'})):
        return None
    if journal._take_is_whole(episodes):
        if not journal._small_files_fit(episodes):
            return UNFIT
        journal.flush()                         # the note goes, and it has the small files as they were
        return KEPT
    return UNDONE if journal._put_all_back() else None


class SaveJournal:
    """What the dataset in ``root`` holds now, while nobody writes to it."""

    _text = None

    def __init__(self, root):
        self._root = Path(root)
        self._small = {p: p.read_bytes() for p in (self._root / 'meta').iterdir() if p.is_file()}
        self._there = self._look()

    def note(self) -> str:
        """All of it as JSON, for the crash marker (``settle``). Between two checkpoints it stays the same."""
        def name(path):
            return path.relative_to(self._root).as_posix()
        if self._text is None:
            self._text = json.dumps({
                'folder': self._root.name, 'there': {name(path): facts for path, facts in self._there.items()},
                'small': {path.name: base64.b64encode(content).decode() for path, content in self._small.items()}})
        return self._text

    def flush(self) -> None:
        """What the save wrote, on the disk and no longer in the system's memory alone, which a power cut takes: on ext4 the
        last half minute of it. Every file that is not the noted one, for an old fault may have left its name there before,
        and the folders the new ones stand in. Raises what the disk says; asked again it would say „yes“ (PostgreSQL's
        fsync story). A file another program holds is an error too, once everything else is there: the next note would
        call it safe."""
        platform, folders, held = dataset_paths.platform_compat, set(), []
        for path, facts in self._look().items():
            if path in self._small or facts != self._there.get(path, ()):
                folders.add(path.parent)
                if facts is not None or path in self._small:
                    try:
                        platform.fsync_file(path)
                    except OSError as e:
                        if not platform.is_busy(e):
                            raise
                        held[:] = [e]
        for folder in folders:
            platform.fsync_folder(folder)
        if held:
            raise held.pop()                    # and no name for it here: _may_be_free_soon says why

    def still_holds(self) -> bool:
        """Is the dataset what was noted? Raises what the PC cannot read."""
        return (self._look() == self._there
                and all(path.read_bytes() == content for path, content in self._small.items()))

    def _take_is_whole(self, episode) -> bool:
        """The take the note does not know: its rows, its videos and its row in the episode table."""
        V = _sibling('v3_surgery')
        try:
            src = V.Source(self._root, salvage=True, info=json.loads(self._small[self._root / 'meta' / 'info.json']))
            V.prove(src, [row['episode_index'] for row in src.episodes].index(episode))
            return True
        except (V.SurgeryError, ValueError):
            return False

    def _small_files_fit(self, episode) -> bool:
        """``info.json``, ``stats.json`` and ``tasks.parquet`` count that take as well."""
        V = _sibling('v3_surgery')
        try:
            src = V.Source(self._root)
            V.check_totals(src)
            V.check_stats(src, exactly=True)
            V.prove(src, episode)                       # its task in the table as it is
            return True
        except (V.SurgeryError, ValueError):
            return False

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
        waits for a file another program holds."""
        let_go(dataset)
        return self._put_all_back()

    def _put_all_back(self) -> bool:
        self._remove_what_is_new()
        for path, content in self._small.items():
            with contextlib.suppress(OSError):
                self._put_back(path, content)
        try:
            return self.still_holds()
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
            dataset_paths.platform_compat.replace(new, path)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(new)
