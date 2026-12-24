#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``save_journal`` takes a failed save of LeRobot's own writer back, byte for byte (2026-12-23).

Every step of LeRobot's save and of the close after it fails once, before it did anything and half done, on LeRobot
0.6.1 (the native engine) and 0.5.1 (the images; ``native/tests/fence/test_server_on_lerobot051.py`` runs this file
there). What the recorder does with it: ``robotis_ai_setup/tests/test_data_manager_failed_save.py``; the recorder on
LeRobot itself: ``native/tests/smokes/test_failed_save.py``.
"""

import base64
import contextlib
import errno
import gc
import json
import os
from pathlib import Path
import shutil
import sys
from unittest import mock

import pytest

pytest.importorskip('lerobot')

from lerobot.datasets import dataset_metadata, dataset_writer, video_utils  # noqa: E402
from ntfs_like import OwnFiles  # noqa: E402
from physical_ai_server.data_processing import data_editor_v3, dataset_paths, dataset_sync, save_journal, v3_surgery  # noqa: E402
from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper  # noqa: E402
from physical_ai_server.data_processing.save_journal import SaveJournal  # noqa: E402
import pyarrow as pa  # noqa: E402
from pyarrow.parquet import core  # noqa: E402
import test_v3_surgery_layout as layout  # noqa: E402

REPO = 'lena-schmidt/omx_f_a'
FRAMES = 12


def _last(folder):
    return max(folder.rglob('file-*'), key=lambda p: p.stat().st_mtime_ns)


# {step: (whose, function, which call of it, the file it was writing)}
STEPS = {
    'tasks': (dataset_metadata, 'write_tasks', 1, lambda root: root / 'meta/tasks.parquet'),
    'data': (dataset_writer.DatasetWriter, '_save_episode_data', 1, lambda root: _last(root / 'data')),
    'encoder': (video_utils.StreamingVideoEncoder, 'finish_episode', 1, None),
    'first camera': (dataset_writer.DatasetWriter, '_save_episode_video', 1, lambda root: _last(root / 'videos')),
    'second camera': (dataset_writer.DatasetWriter, '_save_episode_video', 2, lambda root: _last(root / 'videos')),
    'info': (dataset_metadata, 'write_info', 1, lambda root: root / 'meta/info.json'),
    'stats': (dataset_metadata, 'write_stats', 1, lambda root: root / 'meta/stats.json'),
    'footer': (dataset_writer.DatasetWriter, 'close_writer', 1, lambda root: _last(root / 'data')),
    'row': (dataset_metadata.LeRobotDatasetMetadata, '_flush_metadata_buffer', 1,
            lambda root: _last(root / 'meta/episodes')),
}


@pytest.fixture()
def fails(monkeypatch):
    """``fails(step, half_done, root)``: that call raises, once."""
    def arm(step, half_done, root):
        owner, name, nth, written = STEPS[step]
        real, calls = getattr(owner, name), []
        gc.collect()                                    # a dataset of an earlier test, freed later, would take the failure

        def call(*args, **kwargs):
            calls.append(1)
            if len(calls) != nth:
                return real(*args, **kwargs)
            if half_done:
                real(*args, **kwargs)
                if written is not None:                 # what a full disk leaves of a file
                    file = written(root)
                    file.write_bytes(file.read_bytes()[:20])
            raise OSError(28, 'No space left on device')
        monkeypatch.setattr(owner, name, call)
        return calls
    return arm


@pytest.fixture()
def no_room(monkeypatch):
    """``no_room(part, begun)``: pyarrow makes a file below ``part`` and cannot write it, not even its first bytes or not its
    rows, as on a disk that is full or has a few KB left. Either way pyarrow never closes that file."""
    def arm(part, begun=True):
        class Full(core.ParquetWriter):
            def __init__(self, where, *args, **kwargs):
                refused = {} if begun or part not in Path(where).parts else {
                    'side_effect': OSError(28, 'No space left on device')}
                with mock.patch.object(core._parquet, 'ParquetWriter', wraps=core._parquet.ParquetWriter, **refused):
                    super().__init__(where, *args, **kwargs)

            def write_table(self, table, *args, **kwargs):
                if part in Path(self.where).parts:
                    self.writer.close()                 # what Arrow does itself after the disk's error
                self.writer.write_table(table)
        monkeypatch.setattr(core, 'ParquetWriter', Full)
        monkeypatch.setattr(dataset_metadata.pq, 'ParquetWriter', Full)
    return arm


@pytest.fixture(autouse=True)
def windows(tmp_path):
    """No file of a dataset this process has open is removed, renamed or replaced, on any platform."""
    with contextlib.nullcontext() if sys.platform == 'win32' else OwnFiles(tmp_path):
        yield


def _open(root):
    if root.exists():
        return LeRobotDatasetWrapper.resume(REPO, root=str(root))
    features = {f'observation.images.{camera}': {'dtype': 'video', 'names': ['height', 'width', 'channels'],
                                                 'shape': (48, 64, 3)} for camera in ('gripper', 'scene')}
    for name in ('observation.state', 'action'):
        features[name] = {'dtype': 'float32', 'names': list(layout.JOINT_NAMES), 'shape': (6,)}
    return LeRobotDatasetWrapper.create(repo_id=REPO, fps=layout.FPS, features=features, use_videos=True, root=str(root))


def _mark(root):
    """The crash marker of a session that runs, with the note of what the dataset holds now."""
    dataset_sync.session_marker_path(root).write_text(
        f'{{"episodes_saved": 0, "holds": {SaveJournal(root).note()}}}', encoding='utf-8')


def _record(dataset, seed=0, task='Lege den gelben Würfel in die blaue Schale.'):
    state, action = layout.default_motion(seed, FRAMES, 6)
    for f in range(FRAMES):
        frame = {f'observation.images.{camera}': layout._frame(c, seed, f, 48, 64, seed)
                 for c, camera in enumerate(('gripper', 'scene'))}
        dataset.add_frame({**frame, 'observation.state': state[f], 'action': action[f], 'task': task})


def _content(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in root.rglob('*')}


@pytest.mark.parametrize('half_done', [False, True], ids=['refused', 'half-done'])
@pytest.mark.parametrize('step', STEPS)
@pytest.mark.parametrize('episodes', [0, 2])
def test_the_dataset_is_what_it_was_and_records_on(tmp_path, fails, episodes, step, half_done):
    root = Path(tmp_path, 'datasets', REPO)
    for episode in range(episodes):
        earlier = _open(root)
        _record(earlier, seed=episode)
        earlier.save_episode()
        earlier.finalize()
    dataset = _open(root)
    journal, before = SaveJournal(dataset.root), _content(root)
    _record(dataset, seed=7, task='Eine Aufgabe, die der Datensatz noch nicht hat.')
    calls = fails(step, half_done, root)
    with pytest.raises(OSError):
        dataset.save_episode()
        dataset.finalize()
    assert _content(root) != before or not half_done and step in ('tasks', 'data', 'encoder')

    assert journal.take_back(dataset) is True
    assert _content(root) == before and calls
    del dataset, journal
    gc.collect()                                        # LeRobot closes what nobody closed when Python frees it
    assert _content(root) == before

    if episodes:                                        # an empty dataset is made anew by the recorder's Start
        v3_surgery.integrity(root)
        again = _open(root)
        _record(again, seed=8)
        again.save_episode()
        again.finalize()
        v3_surgery.integrity(root)
        assert LeRobotDatasetWrapper(REPO, root=str(root)).num_episodes == episodes + 1


@pytest.mark.parametrize('rebuild', [False, True], ids=['the boot', 'Reparieren'])
@pytest.mark.parametrize('step', STEPS)
@pytest.mark.parametrize('episodes', [0, 2])
def test_a_session_that_died_inside_a_save_is_put_back_to_its_note(tmp_path, fails, episodes, step, rebuild):
    """A kill or a power cut: nobody closes anything. The crash marker has the note, and the robot's boot reads it. An
    ``info.json`` torn in LeRobot's rewrite made every earlier episode unreachable (2026-12-23)."""
    root = Path(tmp_path, 'datasets', REPO)
    for episode in range(episodes):
        earlier = _open(root)
        _record(earlier, seed=episode)
        earlier.save_episode()
        earlier.finalize()
    dataset = _open(root)
    before = _content(root)
    _mark(root)
    _record(dataset, seed=7, task='Eine Aufgabe, die der Datensatz noch nicht hat.')
    fails(step, True, root)
    with pytest.raises(OSError):
        dataset.save_episode()
        dataset.finalize()
    dead = Path(tmp_path, 'after the restart', REPO)                # as the disk has it: ``dataset`` never closes it
    shutil.copytree(root.parent, dead.parent)
    said = data_editor_v3.repair_dataset_v3(str(dead), rebuild=rebuild)
    assert _content(dead) == before
    assert said == {'intact': True, 'rebuilt': False, 'kept': episodes, 'lost': 1, 'left_out': [episodes + 1]}
    assert not dataset_sync.session_marker_path(dead).exists()
    if episodes:
        v3_surgery.integrity(dead)


@pytest.fixture()
def dead_after_a_save(tmp_path):
    """The session died when its second take was closed and on the disk, and the marker had the note of the first."""
    root = Path(tmp_path, 'datasets', REPO)
    for seed in range(2):
        dataset = _open(root)
        if seed:
            _mark(root)
        _record(dataset, seed=seed, task=f'Aufgabe {seed}')
        dataset.save_episode()
        dataset.finalize()
    return root


def test_a_finished_take_the_note_does_not_know_is_kept(dead_after_a_save, monkeypatch):
    """And it is on the disk before the note goes, which has the small files as they were: a program that ends keeps no
    promise for the system's memory, and a power cut soon after the start would have torn them for good."""
    before, marker, real, flushed = _content(dead_after_a_save), dataset_sync.session_marker_path(dead_after_a_save), os.fsync, set()

    def fsync(fd):
        assert marker.exists()
        flushed.add(os.fstat(fd).st_ino)
        real(fd)
    monkeypatch.setattr(os, 'fsync', fsync)
    said = data_editor_v3.repair_dataset_v3(str(dead_after_a_save), rebuild=False)
    new = [p for p in dead_after_a_save.rglob('*') if p.is_file() and (p.stem.endswith('001') or p.parent.name == 'meta')]
    assert len(new) == 4 + 3 and {p.stat().st_ino for p in new} <= flushed
    assert said == {'intact': True, 'rebuilt': False, 'kept': 2, 'lost': 0, 'left_out': []}
    assert _content(dead_after_a_save) == before
    v3_surgery.integrity(dead_after_a_save)


@pytest.mark.parametrize('harm', [
    lambda meta, old: (meta / 'info.json').write_text('', encoding='utf-8'),
    lambda meta, old: (meta / 'stats.json').write_text('', encoding='utf-8'),
    lambda meta, old: (meta / 'stats.json').write_bytes(old['meta/stats.json']),
    lambda meta, old: (meta / 'info.json').write_bytes(old['meta/info.json']),
    lambda meta, old: (meta / 'tasks.parquet').write_bytes(b'PAR1'),
    lambda meta, old: (meta / 'tasks.parquet').write_bytes(old['meta/tasks.parquet'])],
    ids=['info.json empty', 'stats.json empty', 'the old stats.json', 'the old info.json', 'tasks.parquet torn', 'the old tasks.parquet'])
@pytest.mark.parametrize('generations', [True] if sys.platform == 'win32' else [False, True], ids=lambda on: 'generations' if on else 'today')
def test_a_whole_take_is_never_taken_away_for_a_small_file(dead_after_a_save, monkeypatch, harm, generations):
    """What proves a take are its rows, its videos and its row in the table. A note older than it, and a small file the next
    save had just begun to rewrite, or that a power cut tore: the boot touches nothing, „Reparieren“ makes the file again."""
    monkeypatch.setattr(dataset_paths.platform_compat, 'DATASET_GENERATIONS', generations)
    root = dead_after_a_save
    small = json.loads(dataset_sync.session_marker_path(root).read_text(encoding='utf-8'))['holds']['small']
    harm(root / 'meta', {f'meta/{name}': base64.b64decode(content) for name, content in small.items()})
    before, takes = _content(root), [v3_surgery.episode_identity(v3_surgery.salvage(root, 'omx_f_a'), e) for e in range(2)]
    assert save_journal.settle(root) == save_journal.UNFIT
    assert data_editor_v3.repair_dataset_v3(str(root), rebuild=False)['intact'] is False
    assert _content(root) == before
    said = data_editor_v3.repair_dataset_v3(str(root))
    assert (said['kept'], said['left_out']) == (2, [])
    src = v3_surgery.integrity(dataset_paths.live_dir(root))
    assert [v3_surgery.episode_identity(src, e) for e in range(2)] == takes


@pytest.mark.parametrize('trouble', [errno.EIO, errno.EACCES, errno.EMFILE])
def test_one_trouble_of_the_pc_costs_no_take(dead_after_a_save, monkeypatch, trouble):
    """At every read of the judgement once: 17 of 19 took the finished take away, and called the rest „intact“."""
    import av
    root, before = dead_after_a_save, _content(dead_after_a_save)
    marker = dataset_sync.session_marker_path(root).read_text(encoding='utf-8')
    for turn in range(1, 60):
        reads = []

        def once(real):
            def read(path, *args, **kwargs):
                if str(root) in str(path):
                    reads.append(path)
                    if len(reads) == turn:
                        raise OSError(trouble, os.strerror(trouble), str(path))
                return real(path, *args, **kwargs)
            return read
        with monkeypatch.context() as pc:
            pc.setattr(dataset_metadata.pq, 'read_table', once(dataset_metadata.pq.read_table))
            pc.setattr(av, 'open', once(av.open))
            pc.setattr(Path, 'read_text', once(Path.read_text))
            pc.setattr(Path, 'read_bytes', once(Path.read_bytes))
            try:
                assert save_journal.settle(root) == save_journal.KEPT
            except OSError as e:
                assert e.errno == trouble
        assert _content(root) == before
        dataset_sync.session_marker_path(root).write_text(marker, encoding='utf-8')
        if len(reads) < turn:
            break
    assert 8 < turn < 59 and save_journal.settle(root) == save_journal.KEPT


@pytest.mark.parametrize('step', ['info', 'stats', 'footer', 'row'])
def test_a_kill_at_every_step_of_the_undo_is_undone_by_the_next(tmp_path, fails, step):
    """Two undos in a row, the first cut short at each of its changes: the files are the note's, and the take is named once."""
    root = Path(tmp_path, 'datasets', REPO)
    first = _open(root)
    _record(first)
    first.save_episode()
    first.finalize()
    dataset, before = _open(root), _content(root)
    _mark(root)
    _record(dataset, seed=1, task='Eine Aufgabe, die der Datensatz noch nicht hat.')
    fails(step, True, root)
    with pytest.raises(OSError):
        dataset.save_episode()
        dataset.finalize()
    class Killed(BaseException):
        pass
    for turn in range(1, 40):
        dead = Path(tmp_path, f'dead {turn}', REPO)
        shutil.copytree(root.parent, dead.parent)
        changes = []

        def dies(real):
            def change(*args, **kwargs):
                changes.append(args)
                if len(changes) == turn:
                    raise Killed
                return real(*args, **kwargs)
            return change
        with mock.patch('os.unlink', dies(os.unlink)), mock.patch('os.rmdir', dies(os.rmdir)), \
                mock.patch('os.replace', dies(os.replace)), contextlib.suppress(Killed):
            data_editor_v3.repair_dataset_v3(str(dead), rebuild=False)
        done = len(changes) < turn
        if not done:
            data_editor_v3.repair_dataset_v3(str(dead), rebuild=False)
        assert _content(dead) == before and not dataset_sync.session_marker_path(dead).exists()
        if done:
            break
    assert turn > 5


def test_a_note_that_is_not_of_this_dataset_changes_nothing(tmp_path):
    """What is not in the note would be removed: a dataset laid over it, or an old file that is another one now."""
    root = Path(tmp_path, 'datasets', REPO)
    first = _open(root)
    _record(first)
    first.save_episode()
    first.finalize()
    note, marker = json.loads(SaveJournal(root).note()), dataset_sync.session_marker_path(root)
    second = _open(root)
    _record(second, seed=1)
    second.save_episode()
    second.finalize()
    old = next((root / 'data').rglob('file-000.parquet'))
    os.utime(old, ns=(1, 1))
    before = _content(root)
    for said in ({'holds': note}, {'holds': {**note, 'folder': 'another'}}, {'holds': {}}, {}, None):
        marker.write_text('torn' if said is None else json.dumps(said), encoding='utf-8')
        assert save_journal.settle(root) is None
        assert _content(root) == before


def test_a_close_that_never_comes_through_leaves_nothing_behind(tmp_path, no_room):
    """„Operation on closed file“, at every later ``finalize()`` and when Python frees the object."""
    no_room('episodes')
    root = Path(tmp_path, 'datasets', REPO)
    dataset = _open(root)
    journal, before = SaveJournal(dataset.root), _content(root)
    _record(dataset)
    dataset.save_episode()
    for _ in range(3):
        with pytest.raises(Exception):  # noqa: B017 — whichever of pyarrow's it is
            dataset.finalize()
    assert journal.take_back(dataset) is True
    del dataset, journal
    gc.collect()
    assert _content(root) == before


@pytest.mark.parametrize('begun', [False, True], ids=['its first bytes', 'its rows'])
@pytest.mark.parametrize('part', ['tasks.parquet', 'data', 'episodes'])
def test_a_file_pyarrow_never_closed_is_let_go(tmp_path, no_room, part, begun):
    """Where the file was refused, only the error still knows it, and the node ends the session while it handles that error.
    Windows removes and replaces no file that is open (run 51438598490)."""
    root = Path(tmp_path, 'datasets', REPO)
    earlier = _open(root)
    _record(earlier)
    earlier.save_episode()
    earlier.finalize()
    dataset = _open(root)
    journal, before = SaveJournal(dataset.root), _content(root)
    _record(dataset, seed=1, task='Eine Aufgabe, die der Datensatz noch nicht hat.')
    no_room(part, begun)
    elsewhere = core.ParquetWriter(tmp_path / 'an_edit.parquet', pa.schema({'n': pa.int64()}))
    try:
        dataset.save_episode()
        dataset.finalize()
    except Exception:  # noqa: BLE001 — whichever of pyarrow's it is
        assert journal.take_back(dataset) is True
    else:
        pytest.fail('there was room')
    assert _content(root) == before
    elsewhere.write_table(pa.table({'n': [1]}))         # nobody else's file is closed
    elsewhere.close()
    assert core.read_table(tmp_path / 'an_edit.parquet').num_rows == 1


def _no_long_paths(monkeypatch):
    """A school's PC, where only an administrator lifts Windows' limit: no folder of 248 characters or more is made, and
    CPython says that it „is not there“ (WinError 206), which is what LeRobot takes for a dataset it should download."""
    mkdir = os.mkdir

    def limited(path, *args, **kwargs):
        if len(os.path.abspath(path)) >= 248:
            raise FileNotFoundError(errno.ENOENT, 'The filename or extension is too long', str(path))
        return mkdir(path, *args, **kwargs)
    monkeypatch.setattr(os, 'mkdir', limited)


@pytest.mark.parametrize('cache', ['full', 'a path too long for any PC', "a path too long for a school's PC"])
def test_the_dataset_is_not_blamed_for_what_the_pc_cannot_do(tmp_path, monkeypatch, cache):
    """The student's next click is „Hochladen“, whose gate has LeRobot load the dataset, which writes a cache. An ext4 disk
    without a free byte takes that cache's lock file; ``datasets`` then finds no room and says so without an errno."""
    import datasets.builder
    import datasets.config
    root = Path(tmp_path, 'datasets', REPO)
    dataset = _open(root)
    _record(dataset, seed=5)
    dataset.save_episode()
    dataset.finalize()
    with monkeypatch.context() as pc:
        if cache == 'full':
            pc.setattr(datasets.builder, 'has_sufficient_disk_space', lambda *_, **__: False)
        elif 'any' in cache:                            # Windows takes 32 767 characters where long paths are on
            pc.setattr(datasets.config, 'HF_DATASETS_CACHE', tmp_path.joinpath(*['long' * 50] * 170))
        else:                                           # the folder itself is short enough, what ``datasets`` makes in it is not
            pc.setattr(datasets.config, 'HF_DATASETS_CACHE', tmp_path / ('c' * max(1, 230 - len(str(tmp_path)))))
            _no_long_paths(pc)
        with pytest.raises(v3_surgery.NotChecked) as raised:
            v3_surgery.integrity(root)
        assert raised.value.pcs is True
    v3_surgery.integrity(root)


def test_what_only_lerobot_refuses_is_not_blamed_on_the_pc(tmp_path):
    """A column of another type passes our checks. „Sieh nach, ob noch genug Speicher frei ist“ would send the student nowhere."""
    root = Path(tmp_path, 'datasets', REPO)
    dataset = _open(root)
    _record(dataset)
    dataset.save_episode()
    dataset.finalize()
    file = next((root / 'data').rglob('*.parquet'))
    table = dataset_metadata.pq.read_table(file)
    dataset_metadata.pq.write_table(table.set_column(table.schema.get_field_index('action'), 'action', pa.array(['x'] * FRAMES)), file)
    with pytest.raises(v3_surgery.NotChecked) as raised:
        v3_surgery.integrity(root)
    assert raised.value.pcs is False


def test_without_it_a_closed_dataset_is_no_whole_one(tmp_path, fails):
    """What the recorder believed until 2026-12-23. When LeRobot takes its failed save back itself, this file can go."""
    root = Path(tmp_path, 'datasets', REPO)
    first = _open(root)
    _record(first)
    first.save_episode()
    first.finalize()
    dataset = _open(root)
    _record(dataset, seed=1)
    fails('second camera', False, root)
    with pytest.raises(OSError):
        dataset.save_episode()
    dataset.finalize()                                  # returns
    with pytest.raises(v3_surgery.SurgeryError):
        v3_surgery.integrity(root)
