#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A save that did not finish never leaves a dataset that calls itself safe (2026-12-23).

LeRobot saves an episode in a dozen steps on the disk, and what a failure leaves of the earlier ones stays: rows no
``info.json`` counts, a video nobody names, an emptied ``info.json``. The recorder then closed the dataset, took „closed“
for „whole“, removed the crash marker and told the student that everything is safe. Now it takes the save back
(``save_journal``): the files are the ones the last checkpoint left, byte for byte, or the crash marker stays.

The writer here is a double that writes real files in LeRobot's order; ``test_failed_save_lerobot.py`` of the server suite
has LeRobot's own. ``data_manager`` is loaded by path with the record-FSM test's stubs (A18).
"""

import contextlib
import itertools
import json
import os
import pathlib
import types
import unittest
from unittest import mock

import test_data_manager_hard_end as H
import test_data_manager_record_fsm as F

FSM = None


def setUpModule():
    global FSM
    FSM = F._ensure_loaded()


CAMERAS = ('gripper', 'scene')
SAVE_STEPS = ('tasks', 'data', 'encoder', 'gripper', 'scene', 'info', 'stats')
CLOSE_STEPS = ('footer', 'row')


class _Writer(H._Dataset):
    """LeRobot's writer as far as a failure goes: a save opens new files and rewrites the small ones in place; the data
    file's footer and the episode's own row come with ``finalize()``. Measured on a full disk: the data file's second
    close returns without the footer, and once the row's file was begun and not finished, every later ``finalize()`` raises."""

    def __init__(self, chain, root, plan, events=None):
        super().__init__(chain, events)
        self.root, self.plan = root, plan               # {step: how it fails}, each once
        self.number = json.loads((root / 'meta/info.json').read_text('utf-8'))['total_episodes']
        self.open_file, self.row = None, None
        self.meta = types.SimpleNamespace(root=root)    # where the row goes, whenever it is written

    def _write(self, step, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        how = self.plan.pop(step, None)
        if how == 'full':                               # truncated or half written, then the disk's error
            path.write_bytes(content[:len(content) // 2])
            raise OSError(28, 'No space left on device')
        if how is not None:
            raise how
        path.write_bytes(content)

    def _file(self, *parts):
        return self.root.joinpath(*parts, 'chunk-000', f'file-{self.number:03d}')

    def save_episode_without_write_image(self):
        self.events.append(('save', F._TICK_NO[0]))
        self._buf.pop('size')                           # LeRobot takes its buffer apart first
        meta = self.root / 'meta'
        self._write('tasks', meta / 'tasks.parquet', b'one task')
        data = self._file('data').with_suffix('.parquet')
        self._write('data', data, b'rows')
        self.open_file = data
        folders = {camera: self.root / f'tmp{number}bcdefgh' for number, camera in enumerate(CAMERAS)}
        for camera, folder in folders.items():
            (folder / f'{camera}_streaming.mp4').parent.mkdir()
            (folder / f'{camera}_streaming.mp4').write_bytes(b'video')
        if 'encoder' in self.plan:
            raise self.plan.pop('encoder')
        for camera, folder in folders.items():
            self._write(camera, self._file('videos', camera).with_suffix('.mp4'), b'video')
            (folder / f'{camera}_streaming.mp4').unlink()
            folder.rmdir()
        self.row = b'row of episode %d' % self.number
        self._write('info', meta / 'info.json', json.dumps({'total_episodes': self.number + 1}).encode())
        self._write('stats', meta / 'stats.json', b'stats of %d episodes' % (self.number + 1))
        self.number += 1
        self._buf = {'size': 0, 'task': [], 'timestamp': []}

    def finalize(self):
        if self.finalized:
            return
        self.events.append(('finalize', F._TICK_NO[0]))
        if self.open_file is not None:
            data, self.footer_failed = self.open_file, getattr(self, 'footer_failed', False)
            if not self.footer_failed:
                self.footer_failed = True
                self._write('footer', data, b'rows and footer')
            self.open_file = None
        if self.row is not None:
            if self.row == 'begun':
                raise ValueError('Operation on closed file')
            number = int(self.row.split()[-1])
            row = self.meta.root / 'meta' / 'episodes' / 'chunk-000' / f'file-{number:03d}.parquet'
            row.parent.mkdir(parents=True, exist_ok=True)
            content = self.row
            if self.plan.get('row') == 'full':
                self.row = 'begun'                      # refused before it is begun, it stays in memory
            self._write('row', row, content)
            self.row = None
        self.finalized = True

    def reopen(self):
        assert self.finalized
        self.events.append(('reopen', F._TICK_NO[0]))
        return _Writer(self.chain, self.root, self.plan, self.events)


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in sorted(root.rglob('*'))}


def whole(root):
    """Every episode ``info.json`` counts is there in all its files, and nothing else is."""
    there = files(root)
    n = json.loads(there['meta/info.json'])['total_episodes']
    names = {f'data/chunk-000/file-{i:03d}.parquet': b'rows and footer' for i in range(n)}
    names.update({f'meta/episodes/chunk-000/file-{i:03d}.parquet': b'row of episode %d' % i for i in range(n)})
    names.update({f'videos/{c}/chunk-000/file-{i:03d}.mp4': b'video' for i in range(n) for c in CAMERAS})
    if n:
        names.update({'meta/tasks.parquet': b'one task', 'meta/stats.json': b'stats of %d episodes' % n})
    return {k: v for k, v in there.items() if v is not None and k != 'meta/info.json'} == names


class _Case(F._FsmTestCase):

    def session(self, **kw):
        """A session whose dataset is on the disk, prepared as the Start prepares it."""
        dm, uploads = F.make(**kw)
        root = pathlib.Path(dm._save_path)
        (root / 'meta').mkdir(parents=True)
        (root / 'meta' / 'info.json').write_text(json.dumps({'total_episodes': 0}), encoding='utf-8')
        dm._write_create_record()
        dm._lerobot_dataset = _Writer([], root, {})
        dm._session_marker_enabled = True
        dm._prepare_dataset(dm._lerobot_dataset)
        dm._note_the_dataset(dm._lerobot_dataset)
        return dm, uploads, root

    def before_the_save_of(self, episode, **kw):
        """The session in the last frames of its take ``episode``, and the files the last checkpoint left."""
        dm, uploads, root = self.session(**kw)
        self.assertTrue(self.until(dm, lambda: dm._record_episode_count == episode - 1 and dm.get_status() == 'run'
                                   and dm._buffer_size() > 60))
        self.assertTrue(dm._session_marker_path().exists())
        return dm, uploads, root, files(root)

    @staticmethod
    def until(dm, condition, limit=3000):
        for _ in range(limit):
            if condition():
                return True
            F.tick(dm)
        return False

    def nothing_is_left_of_it(self, dm, uploads, root, before, saved):
        self.assertEqual(files(root), before)
        self.assertTrue(whole(root))
        self.assertFalse(dm._session_marker_path().exists())
        self.assertEqual((dm.saved_episode_count(), uploads), (saved, []))
        dataset = dm._lerobot_dataset
        with contextlib.suppress(Exception):
            dataset.finalize()                          # what LeRobot's __del__ does, whenever Python gets to it
        self.assertEqual(files(root), before, 'the closed dataset object wrote again')
        added = [e for e in dataset.events if e[0] in ('save', 'add')]
        self.assertEqual(added[-1][0], 'save', 'a take was recorded behind the save that failed')


ENDINGS = {
    'the error stop': lambda dm: dm.end_after_error(),
    'the environment stops': lambda dm: dm.end_for_shutdown() == dm.SHUTDOWN_FINALIZED,
    'a collision, and the session resumes': lambda dm: dm.re_record() or H.run_to_end(dm),
    'a collision, and the recovery is forced': lambda dm: dm.end_session_now(),
    'STOP': lambda dm: dm.record_stop() or H.run_to_end(dm),
    'FINISH': lambda dm: dm.record_finish() or H.run_to_end(dm),
}


class ASaveThatRaised(_Case):

    def test_is_taken_back_whatever_step_failed_and_whatever_comes_next(self):
        for step in SAVE_STEPS:
            for error in (PermissionError(13, 'held by another program'), 'full'):
                if step == 'encoder' and error == 'full':
                    error = RuntimeError('Encoder thread for observation.images.scene failed: disk full')
                for episode in (1, 3):
                    for ending, end in ENDINGS.items():
                        with self.subTest(step=step, error=str(error), episode=episode, ending=ending):
                            dm, uploads, root, before = self.before_the_save_of(episode, n=5)
                            dm._lerobot_dataset.plan[step] = error
                            with self.assertRaises(Exception):
                                H.run_to_end(dm)
                            self.assertTrue(end(dm))
                            self.nothing_is_left_of_it(dm, uploads, root, before, saved=episode - 1)
                            self.assertEqual(dm._upload_blocked_reason_de,
                                             FSM.record_texts_de.episode_not_saved_de(episode))

    def test_is_taken_back_when_finish_or_stop_began_it(self):
        for command in ('record_finish', 'record_stop'):
            with self.subTest(command=command):
                dm, uploads, root, before = self.before_the_save_of(2, n=5)
                dm._lerobot_dataset.plan['info'] = 'full'
                getattr(dm, command)()
                with self.assertRaises(OSError):
                    H.run_to_end(dm)
                self.assertTrue(dm.end_after_error())
                self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)

    def test_is_taken_back_when_a_forced_recovery_began_it(self):
        dm, uploads, root, before = self.before_the_save_of(2, n=5)
        dm._lerobot_dataset.plan['info'] = 'full'
        self.assertTrue(dm.end_session_now())
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)

    def test_is_taken_back_when_the_stop_of_the_node_interrupted_it(self):
        dm, uploads, root, before = self.before_the_save_of(2, n=5)
        dm._lerobot_dataset.plan['stats'] = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            H.run_to_end(dm)
        self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FINALIZED)
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)

    def test_is_taken_back_though_the_close_fails_too(self):
        """For good, too: what counts is that the files are back and that the object can write none of them again."""
        for step in ('gripper', 'info'):
            for close in CLOSE_STEPS:
                with self.subTest(step=step, close=close):
                    dm, uploads, root, before = self.before_the_save_of(2, n=5)
                    dm._lerobot_dataset.plan.update({step: 'full', close: 'full'})
                    with self.assertRaises(OSError):
                        H.run_to_end(dm)
                    self.assertTrue(dm.end_after_error())
                    dm._lerobot_dataset.plan.clear()
                    self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)

    def test_is_taken_back_with_a_row_that_is_still_in_memory(self):
        """Both closes fail before the row is written: Python would write it when it frees the object, days later."""
        dm, uploads, root, before = self.before_the_save_of(2, n=5)
        dm._lerobot_dataset.plan.update(info='full', footer='full', row=OSError(28, 'No space left on device'))
        with self.assertRaises(OSError):
            H.run_to_end(dm)
        self.assertTrue(dm.end_after_error())
        dm._lerobot_dataset.plan.clear()                # there is room again
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)

    def test_is_taken_back_where_an_open_file_cannot_be_removed(self):
        """Windows. The data file is let go by the second close only."""
        dm, uploads, root, before = self.before_the_save_of(2, n=5)
        writer, real = dm._lerobot_dataset, os.unlink
        writer.plan.update(info='full', footer='full')
        with self.assertRaises(OSError):
            H.run_to_end(dm)

        def unlink(path, *args, **kwargs):
            if pathlib.Path(path) == writer.open_file:
                raise PermissionError(13, 'The process cannot access the file because it is being used')
            real(path, *args, **kwargs)
        with mock.patch('os.unlink', unlink):
            self.assertTrue(dm.end_after_error())
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)


class AReopenThatFails(_Case):

    def test_ends_the_session_like_beenden(self):
        """LeRobot's cache has no room. The dataset is what its note says: whole, and uploaded as the owner decided (OD-B1)."""
        dm, uploads, root, _ = self.before_the_save_of(2, n=5)
        with mock.patch.object(_Writer, 'reopen', side_effect=OSError(28, 'No space left on device')):
            self.assertTrue(H.run_to_end(dm))
        self.assertTrue(whole(root))
        self.assertEqual((dm.saved_episode_count(), len(uploads)), (2, 1))
        self.assertFalse(dm._session_marker_path().exists())
        self.assertEqual(dm._last_warning_message, FSM.record_texts_de.checkpoint_failed_de(2))
        self.assertFalse(dm._upload_blocked_reason_de)


class ACloseThatRaised(_Case):
    """``finalize()`` writes the footers and the episode's row: only then is the episode saved."""

    def test_the_episode_it_did_not_close_is_taken_back_and_named(self):
        for step in CLOSE_STEPS:
            for error in (PermissionError(13, 'held by another program'), 'full'):
                for n, when in ((5, 'the checkpoint'), (2, 'the last episode')):
                    with self.subTest(step=step, error=str(error), when=when):
                        dm, uploads, root, before = self.before_the_save_of(2, n=n)
                        dm._lerobot_dataset.plan[step] = error
                        self.assertTrue(H.run_to_end(dm))
                        self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)
                        self.assertEqual(dm._upload_blocked_reason_de, FSM.record_texts_de.episode_not_saved_de(2))

    def test_an_episode_the_error_stop_still_counted_is_taken_back(self):
        dm, uploads, root, before = self.before_the_save_of(2, n=5)
        H.latched_save(dm)
        dm._lerobot_dataset.plan['footer'] = 'full'
        self.assertTrue(dm.end_after_error())
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)


class WhatIsNotProvenKeepsItsMarker(_Case):

    def failed(self, step='info', error='full'):
        dm, uploads, root, before = self.before_the_save_of(3, n=5)
        dm._lerobot_dataset.plan[step] = error
        with self.assertRaises(OSError):
            H.run_to_end(dm)
        return dm, uploads, root, before

    def it_says_so(self, dm, uploads, lost=3):
        self.assertTrue(dm._session_marker_path().exists())
        self.assertEqual(dm._upload_blocked_reason_de, FSM.record_texts_de.finalize_failed_de(lost))
        self.assertEqual(uploads, [])
        self.assertFalse(dm._dataset_finalized)
        if lost is not None:                            # nobody counts it any more, whatever becomes of its files
            self.assertEqual(dm.saved_episode_count(), lost - 1)

    def test_a_file_nobody_can_remove(self):
        """Windows, a virus scanner. The small files are put back all the same: „Reparieren“ reads them."""
        dm, uploads, root, before = self.failed()
        with mock.patch('os.unlink', side_effect=PermissionError(13, 'held by another program')):
            self.assertIs(dm.end_after_error(), False)
        self.it_says_so(dm, uploads)
        self.assertEqual(files(root)['meta/info.json'], before['meta/info.json'])
        # The stop of the environment comes later, and the file is free.
        self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FINALIZED)
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=2)

    def test_a_small_file_nobody_can_put_back(self):
        dm, uploads, root, before = self.failed()
        with mock.patch('os.replace', side_effect=PermissionError(13, 'held by another program')):
            self.assertIs(dm.end_after_error(), False)
        self.it_says_so(dm, uploads)
        self.assertEqual(set(files(root)), set(before), 'its replacement stayed')
        self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FINALIZED)
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=2)

    def test_an_old_file_that_is_no_longer_the_same(self):
        for change in (lambda p: p.write_bytes(b'other content'), lambda p: p.unlink()):
            dm, uploads, root, _ = self.failed('scene', PermissionError(13, 'held'))
            change(root / 'data/chunk-000/file-000.parquet')
            self.assertIs(dm.end_after_error(), False)
            self.it_says_so(dm, uploads)

    def test_a_dataset_that_is_not_as_noted_after_a_failed_reopen(self):
        """Nobody knows what happened to it then: the next start of the robot judges it."""
        for harm in (lambda: (root / 'meta/info.json').write_text(''), lambda: (root / 'data/chunk-000/file-000.parquet').unlink()):
            dm, uploads, root, _ = self.before_the_save_of(2, n=5)

            def reopen(writer):
                harm()
                raise RuntimeError('meta/episodes unreadable')
            with mock.patch.object(_Writer, 'reopen', reopen):
                self.assertTrue(H.run_to_end(dm))
            self.it_says_so(dm, uploads, lost=None)
            self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FAILED)
            self.it_says_so(dm, uploads, lost=None)
            self.assertEqual(dm.saved_episode_count(), 2)

    def test_a_dataset_nobody_took_down(self):
        dm, uploads, root, _ = self.failed()
        dm._save_journal = None
        self.assertIs(dm.end_after_error(), False)
        self.it_says_so(dm, uploads, lost=None)
        left = files(root)
        with contextlib.suppress(Exception):
            dm._lerobot_dataset.finalize()              # Python frees it in the next session, the dataset repaired meanwhile
        self.assertEqual(files(root), left, 'the dataset object of the session before wrote again')

    def test_a_folder_that_cannot_be_listed_is_not_noted_as_empty(self):
        """Its files would be „new“, and the episodes in it removed with the save."""
        dm, uploads, root = self.session(n=2)
        self.assertTrue(H.run_to_end(dm))
        real = os.scandir

        def scandir(path):
            if pathlib.Path(path).name == 'chunk-000':
                raise PermissionError(13, 'held by another program')
            return real(path)
        with mock.patch('os.scandir', scandir), self.assertRaises(PermissionError):
            FSM.save_journal.SaveJournal(root)

    def test_a_note_that_is_older_than_a_saved_episode_takes_nothing_back(self):
        """No new note after episode 2. By the old one its files are new, and the failed save of episode 3 would cost both."""
        dm, uploads, root, _ = self.before_the_save_of(2, n=5)
        with mock.patch.object(FSM.save_journal.SaveJournal, '__init__', side_effect=OSError(24, 'too many open files')):
            self.assertTrue(self.until(dm, lambda: dm._record_episode_count == 2 and dm.get_status() == 'run'))
        saved = files(root)
        dm._lerobot_dataset.plan['data'] = 'full'
        with self.assertRaises(OSError):
            H.run_to_end(dm)
        self.assertIs(dm.end_after_error(), False)
        self.it_says_so(dm, uploads, lost=None)
        self.assertEqual({k: v for k, v in files(root).items() if k in saved}, saved)
        self.assertEqual(dm.saved_episode_count(), 2)

    def test_a_journal_that_cannot_be_written_down_stops_no_recording(self):
        with mock.patch.object(FSM.save_journal.SaveJournal, '__init__', side_effect=OSError(24, 'too many open files')):
            dm, uploads, root = self.session(n=2)
            self.assertTrue(H.run_to_end(dm))
        self.assertTrue(whole(root))
        self.assertEqual((dm.saved_episode_count(), len(uploads)), (2, 1))
        self.assertFalse(dm._session_marker_path().exists())


class ASaveIsOnTheDiskBeforeItCounts(_Case):
    """A power cut takes what only the system's memory had: half a minute of videos and rows, while ``info.json`` was there
    already and counted them. So the order is SQLite's: the marker's note, the save, the save's files, the next note."""

    def disk(self, dm, root, error=None):
        """What reaches the disk, in order: a file's name when it is flushed, the marker when it is renamed or goes."""
        import fcntl
        order, fsync, replace, unlink = [], os.fsync, os.replace, pathlib.Path.unlink
        marker = dm._session_marker_path()

        def flushed(fd):
            path = pathlib.Path(os.readlink(f'/proc/self/fd/{fd}') if os.path.isdir('/proc/self/fd') else
                                fcntl.fcntl(fd, 50, bytes(1024)).split(b'\0')[0].decode())
            name = path.name + '/' * path.is_dir()
            order.append(name)
            if error is not None and name.startswith('file-'):
                raise error
            fsync(fd)

        def renamed(src, dst):
            replace(src, dst)
            if pathlib.Path(dst) == marker:
                order.append(('marker', json.loads(marker.read_text('utf-8'))['episodes_saved']))

        def gone(path, *args, **kwargs):
            unlink(path, *args, **kwargs)
            if path == marker:
                order.append('marker gone')
        return order, (mock.patch('os.fsync', flushed), mock.patch('os.replace', renamed),
                       mock.patch.object(pathlib.Path, 'unlink', gone))

    def test_the_order(self):
        """The save's files, the folders their names stand in, the note, and only then LeRobot opens the dataset again."""
        dm, uploads, root, _ = self.before_the_save_of(1, n=2)
        order, patches = self.disk(dm, root)
        reopen = _Writer.reopen
        with patches[0], patches[1], patches[2], mock.patch.object(
                _Writer, 'reopen', lambda writer: order.append('reopen') or reopen(writer)):
            self.assertTrue(H.run_to_end(dm))
        marker, home = dm._session_marker_path(), root.parent.name + '/'
        noted = order.index(marker.name + '.tmp')
        self.assertEqual(order.count(marker.name + '.tmp'), 1, 'flushed once per checkpoint, never at the count')
        self.assertEqual(order[noted + 1:noted + 4], [('marker', 1), home, 'reopen'])
        self.assertEqual(order[-1], 'marker gone')
        for flushed, number in ((order[:noted], 0), (order[noted + 4:-1], 1)):
            names = [x for x in flushed if isinstance(x, str)]
            files_of_it = sorted(x for x in names if not x.endswith('/'))
            self.assertEqual(files_of_it, [f'file-00{number}.mp4'] * 2 + [f'file-00{number}.parquet'] * 2
                             + ['info.json', 'stats.json', 'tasks.parquet'])
            self.assertEqual(max(i for i, x in enumerate(names) if not x.endswith('/')) + 1,
                             min(i for i, x in enumerate(names) if x.endswith('/')), 'a file before its name')
            self.assertEqual({x for x in names if x.endswith('/')},
                             {'chunk-000/', 'meta/'} | ({'data/', 'episodes/', 'videos/', 'gripper/', 'scene/', root.name + '/'}
                                                        if number == 0 else set()))
        self.assertEqual(len(uploads), 1)

    def test_a_name_an_old_fault_left_is_flushed_too(self):
        """The strays of a save that failed under an older release have the next take's names: it writes over them."""
        dm, _, root = self.session(n=1)
        stray = root / 'data/chunk-000/file-000.parquet'
        stray.parent.mkdir(parents=True)
        stray.write_bytes(b'rows of a take nobody counts')
        dm._note_the_dataset(dm._lerobot_dataset)
        order, patches = self.disk(dm, root)
        with patches[0], patches[1], patches[2]:
            self.assertTrue(H.run_to_end(dm))
        self.assertEqual(order.count('file-000.parquet'), 2)

    def test_a_disk_that_refuses_it_has_not_saved_the_episode(self):
        """Never asked a second time: the next fsync would answer „yes“ for pages the system has given up."""
        for n in (5, 2):
            dm, uploads, root, before = self.before_the_save_of(2, n=n)
            _, patches = self.disk(dm, root, error=OSError(5, 'Input/output error'))
            with patches[0], patches[1], patches[2]:
                self.assertTrue(H.run_to_end(dm))
            self.nothing_is_left_of_it(dm, uploads, root, before, saved=1)

    def held(self, dm, root, until):
        """Windows: a virus scanner reads what was just written, and a flush needs to write."""
        _, patches = self.disk(dm, root, error=PermissionError(13, 'held by another program'))
        flush = patches[0].new

        def fsync(fd):
            if F._Clock.t < until:
                flush(fd)
        return mock.patch('os.fsync', fsync), mock.patch.object(
            FSM.save_journal.dataset_paths.platform_compat, 'is_busy', lambda e: isinstance(e, PermissionError))

    def test_a_file_another_program_reads_is_waited_for(self):
        """The note may call no file safe that is not on the disk. No step waits; the next one asks again."""
        dm, uploads, root, _ = self.before_the_save_of(1, n=2)
        marker = dm._session_marker_path()
        self.assertTrue(self.until(dm, lambda: dm.get_status() == 'save'))
        old, free = json.loads(marker.read_text('utf-8'))['holds'], F._Clock.t + 5
        patches = self.held(dm, root, until=free)
        with patches[0], patches[1]:
            self.assertTrue(self.until(dm, lambda: F._Clock.t > free - 1))
            self.assertEqual((dm.saved_episode_count(), json.loads(marker.read_text('utf-8'))['holds']), (1, old))
            self.assertEqual(dm.get_current_record_status().error, '')
            self.assertTrue(self.until(dm, lambda: dm.get_status() == 'run' and dm._buffer_size() > 3))
        self.assertGreater(F._Clock.t, free)
        self.assertIn('data/chunk-000/file-000.parquet', json.loads(marker.read_text('utf-8'))['holds']['there'])
        self.assertTrue(H.run_to_end(dm))
        self.assertEqual((dm.saved_episode_count(), len(uploads)), (2, 1))

    def somebody_has_the_marker(self, dm, until):
        return self.somebody_has(dm._session_marker_path(), until)

    def somebody_has(self, marker, until):
        """Windows neither replaces nor removes a file that somebody has open."""
        compat = FSM.save_journal.dataset_paths.platform_compat
        patches = [mock.patch.object(compat, 'is_busy', lambda e: isinstance(e, PermissionError))]
        for name in ('replace', 'unlink'):
            def refused(*paths, real=getattr(os, name), **kw):
                if pathlib.Path(paths[-1]) == marker and F._Clock.t < until:
                    raise PermissionError(13, 'held by another program')
                return real(*paths, **kw)
            patches.append(mock.patch(f'os.{name}', refused))
        together = contextlib.ExitStack()
        for patch in patches:
            together.enter_context(patch)
        return together

    def test_a_marker_somebody_has_open_is_written_by_a_later_step(self):
        """Before, the old one stayed with its old note and a line in the log."""
        dm, uploads, _, _ = self.before_the_save_of(1, n=2)
        self.assertTrue(self.until(dm, lambda: dm.get_status() == 'save'))
        marker, free = dm._session_marker_path(), F._Clock.t + 5
        with self.somebody_has_the_marker(dm, until=free):
            self.assertTrue(self.until(dm, lambda: F._Clock.t > free - 1))
            self.assertEqual((dm.saved_episode_count(), dm.get_status(), dm._buffer_size()), (1, 'reset', 0))
            self.assertTrue(self.until(dm, lambda: dm.get_status() == 'run' and dm._buffer_size() > 3))
        self.assertGreater(F._Clock.t, free)
        self.assertIn('data/chunk-000/file-000.parquet', json.loads(marker.read_text('utf-8'))['holds']['there'])
        self.assertTrue(H.run_to_end(dm))
        self.assertEqual((dm.saved_episode_count(), len(uploads), marker.exists()), (2, 1, False))

    def test_a_finished_lesson_ends_without_its_marker_and_only_then_uploads(self):
        """With it the card offered „Reparieren“ for a whole dataset, and its upload was refused. For a minute the last step
        comes again; then the lesson ends as it is, and the next boot settles it."""
        ends = {'its last take': lambda dm: None, 'Beenden': lambda dm: dm.request_end('finish'), 'Stopp': lambda dm: dm.request_end('stop')}
        for (how, end), seconds in itertools.product(ends.items(), (5, float('inf'))):
            with self.subTest(how=how, seconds=seconds):
                dm, uploads, root, _ = self.before_the_save_of(1, n=1 if how == 'its last take' else 3)
                marker = dm._session_marker_path()
                self.assertTrue(self.until(dm, lambda: dm.get_status() == ('save' if how == 'its last take' else 'reset')))
                end(dm)
                began = F._Clock.t
                with self.somebody_has_the_marker(dm, until=began + seconds):
                    self.assertTrue(self.until(dm, lambda: dm._dataset_finalized))
                    self.assertTrue(marker.exists())
                    self.assertEqual((uploads, dm.get_status()), ([], 'stop' if how == 'Stopp' else 'finish'))
                    self.assertTrue(H.run_to_end(dm, 8000))
                self.assertLess(F._Clock.t - began, 70)
                self.assertEqual((marker.exists(), len(uploads), dm.saved_episode_count()), (seconds > 5, 1, 1))
                self.assertTrue(whole(root))

    def test_a_lesson_recorded_as_private_is_noted_so_before_it_ends(self):
        """The record is a file somebody may have open as well, and no lesson comes after the last one to try it again:
        the next one with „Öffentlich“ would have made it public."""
        sync, stops = F.MOD.dataset_sync, 'the environment stops'
        for how, seconds in itertools.product(('its last take', stops), (2, float('inf'))):
            with self.subTest(how=how, seconds=seconds):
                dm, uploads, root, _ = self.before_the_save_of(1, n=3 if how == stops else 1)
                sync.update_record(root, dm._save_repo_name, private=False)
                dm._chose_private, record = True, sync.record_path(root)
                with self.somebody_has(record, until=float('inf')):          # through the checkpoint, and into the end
                    self.assertTrue(self.until(dm, lambda: dm.get_status() == 'reset' if how == stops else dm._dataset_finalized))
                self.assertIs(sync.read_record(root)['private'], False)
                began = F._Clock.t
                with self.somebody_has(record, until=began + seconds), mock.patch.object(
                        F._Clock, 'sleep', lambda s: setattr(F._Clock, 't', F._Clock.t + s), create=True):
                    if how == stops:
                        self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FINALIZED)
                    else:
                        self.assertEqual(uploads, [], 'it still has something to do')
                        self.assertTrue(H.run_to_end(dm, 8000))
                self.assertLess(F._Clock.t - began, 70)
                self.assertIs(sync.read_record(root)['private'], seconds == 2)
                self.assertEqual((whole(root), dm.saved_episode_count(), len(uploads)), (True, 1, 0 if how == stops else 1))
                self.assertEqual(dm._session_marker_path().exists(), how == stops and seconds > 2)

    def test_a_forced_recovery_has_no_next_step_to_wait_for(self):
        dm, uploads, root, _ = self.before_the_save_of(2, n=5)
        with self.somebody_has_the_marker(dm, until=float('inf')):
            self.assertTrue(dm.end_session_now())
        self.assertTrue(dm._session_marker_path().exists())
        self.assertEqual((len(uploads), whole(root)), (1, True))

    def test_a_shutdown_asks_for_its_marker_again(self):
        """No later step does, and it runs in a thread that has the time. Held for one instant, the marker stayed, and the
        whole dataset had to be repaired."""
        dm, uploads, root, _ = self.before_the_save_of(2, n=5)
        marker, tries, real = dm._session_marker_path(), [], os.unlink

        def refused(path, **kw):
            if pathlib.Path(path) == marker and len(tries) < 3:
                tries.append(path)
                raise PermissionError(13, 'held by another program')
            return real(path, **kw)
        with mock.patch('os.unlink', refused), mock.patch.object(
                FSM.save_journal.dataset_paths.platform_compat, 'is_busy', lambda e: isinstance(e, PermissionError)), \
                mock.patch.object(F._Clock, 'sleep', lambda s: setattr(F._Clock, 't', F._Clock.t + s), create=True):
            self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FINALIZED)
        self.assertEqual((marker.exists(), len(tries), uploads, whole(root)), (False, 3, [], True))

    def test_only_the_file_that_is_held_stays_behind(self):
        """At the end of a session nothing waits: the others are on the disk."""
        dm, uploads, root, _ = self.before_the_save_of(1, n=1)
        order, patches = self.disk(dm, root)
        flush = patches[0].new

        def fsync(fd):
            flush(fd)
            if order[-1] == 'file-000.parquet' and order.count(order[-1]) == 1:      # the rows, the first of all
                raise PermissionError(13, 'held by another program')
        with mock.patch('os.fsync', fsync), patches[1], patches[2], mock.patch.object(
                FSM.save_journal.dataset_paths.platform_compat, 'is_busy', lambda e: isinstance(e, PermissionError)):
            self.assertTrue(H.run_to_end(dm))
        self.assertEqual(sorted(x for x in order if x[:5] == 'file-'), ['file-000.mp4'] * 2 + ['file-000.parquet'] * 2)
        self.assertIn('info.json', order)
        self.assertEqual((order[-1], len(uploads)), ('marker gone', 1))

    def test_a_file_held_for_good_and_a_marker_nobody_can_write_stop_no_lesson(self):
        """The safety net never ends a lesson that would have gone on. The marker keeps the note it has, and that one costs
        no finished take (``save_journal.settle``, ``test_failed_save_lerobot.py``)."""
        for trouble in ('held', 'no room for the marker'):
            with self.subTest(trouble=trouble):
                dm, uploads, root, _ = self.before_the_save_of(1, n=4)
                marker = dm._session_marker_path()
                old = json.loads(marker.read_text('utf-8'))['holds']
                patches = self.held(dm, root, until=float('inf')) if trouble == 'held' else (self.without_a_new_note(dm),)
                with contextlib.ExitStack() as all_of_them:
                    for patch in patches:
                        all_of_them.enter_context(patch)
                    self.assertTrue(self.until(dm, lambda: dm._record_episode_count == 3 and dm.get_status() == 'run', 12000))
                    self.assertEqual(json.loads(marker.read_text('utf-8'))['holds'], old)
                    self.assertEqual(list(marker.parent.glob('*.tmp')), [], 'a full disk needs that room')
                    self.assertTrue(H.run_to_end(dm, 8000))
                self.assertEqual((dm.saved_episode_count(), len(uploads)), (4, 1))
                self.assertTrue(whole(root))

    def test_a_save_that_fails_after_a_note_nobody_could_write_down_costs_itself_alone(self):
        dm, uploads, root, _ = self.before_the_save_of(2, n=5)
        with self.without_a_new_note(dm):
            self.assertTrue(self.until(dm, lambda: dm._record_episode_count == 2 and dm.get_status() == 'run'))
            before = files(root)
            dm._lerobot_dataset.plan['info'] = 'full'
            with self.assertRaises(OSError):
                H.run_to_end(dm)
            self.assertTrue(dm.end_after_error())
        self.nothing_is_left_of_it(dm, uploads, root, before, saved=2)

    def test_a_collision_never_waits_for_the_disk(self):
        """The trip counts the episode a save had just committed, and writes the marker."""
        dm, _, root, _ = self.before_the_save_of(1, n=3)
        H.latched_save(dm)
        order, patches = self.disk(dm, root)
        with patches[0], patches[1], patches[2]:
            dm.re_record()
        self.assertEqual(order, [('marker', 1)])

    def test_privat_is_noted_with_the_lesson_and_never_by_a_collision(self):
        """The record of a dataset that began as public. It waits for the disk, so it comes where the recorder waits anyway."""
        sync = F.MOD.dataset_sync
        for n, ending in ((1, 'the last lesson'), (3, 'a checkpoint'), (3, 'a collision')):
            with self.subTest(ending):
                dm, _, root, _ = self.before_the_save_of(1, n=n)
                sync.update_record(root, dm._save_repo_name, private=False)
                says = lambda: sync.read_record(root)['private']                                       # noqa: E731, B023
                if ending == 'a collision':
                    H.latched_save(dm)
                    dm.re_record()
                    self.assertEqual((dm._record_episode_count, says()), (1, False), 'the trip waits for nothing')
                    self.assertTrue(self.until(dm, says), 'the next step does it')
                elif ending == 'a checkpoint':
                    self.assertTrue(self.until(dm, lambda: dm._record_episode_count == 1))
                    F.tick(dm)
                    self.assertTrue(says())
                self.assertTrue(H.run_to_end(dm))
                self.assertTrue(says())

    def test_a_session_without_a_lesson_notes_nothing(self):
        sync = F.MOD.dataset_sync
        dm, _, root, _ = self.before_the_save_of(1, n=3)
        sync.update_record(root, dm._save_repo_name, private=False)
        dm.re_record()
        dm.end_session_now()
        self.assertEqual((dm._record_episode_count, sync.read_record(root)['private']), (0, False))

    def without_a_new_note(self, dm):
        """The marker's note cannot be renewed from now on; everything else can be written."""
        replace, marker = os.replace, dm._session_marker_path()

        def refused(src, dst):
            if pathlib.Path(dst) == marker:
                raise OSError(28, 'No space left on device')
            replace(src, dst)
        return mock.patch('os.replace', refused)

    def test_never_more_than_one_save_is_taken_away(self):
        dm, _, root, _ = self.before_the_save_of(2, n=5)
        old = dm._session_marker_path().read_text(encoding='utf-8')
        self.assertTrue(self.until(dm, lambda: dm._record_episode_count == 3))
        dm._session_marker_path().write_text(old, encoding='utf-8')
        (root / 'meta' / 'info.json').write_text('', encoding='utf-8')
        torn = files(root)
        self.assertIsNone(self.settled(root))
        self.assertEqual(files(root), torn)

    @staticmethod
    def settled(root, whole=False):
        """What the robot does after a hard end. Whether a take is whole is LeRobot's format: ``test_failed_save_lerobot.py``."""
        with mock.patch.object(FSM.save_journal.SaveJournal, '_take_is_whole', lambda self, episode: whole):
            return FSM.save_journal.settle(root)

    def test_a_note_names_no_file_outside_the_dataset(self):
        dm, _, root, _ = self.before_the_save_of(2, n=5)
        marker = dm._session_marker_path()
        said = json.loads(marker.read_text(encoding='utf-8'))
        said['holds']['small'].update({'../outside': 'eA==', str(root.parent / 'outside'): 'eA=='})
        marker.write_text(json.dumps(said), encoding='utf-8')
        self.assertIsNone(self.settled(root))
        self.assertFalse((root.parent / 'outside').exists())
        self.assertFalse((root / 'meta' / 'outside').exists())

    def test_the_marker_notes_what_the_dataset_held_before_the_save(self):
        dm, _, root, before = self.before_the_save_of(3, n=5)
        dm._lerobot_dataset.plan['info'] = 'full'
        with self.assertRaises(OSError):
            H.run_to_end(dm)
        torn, marker = files(root), dm._session_marker_path()
        self.assertNotEqual(torn, before)
        said = json.loads(marker.read_text(encoding='utf-8'))
        marker.write_text(json.dumps({**said, 'holds': {**said['holds'], 'folder': 'gen-of-another-edit'}}), encoding='utf-8')
        self.assertIsNone(self.settled(root))
        self.assertEqual(files(root), torn)
        marker.write_text(json.dumps(said), encoding='utf-8')
        self.assertEqual(self.settled(root), FSM.save_journal.UNDONE)
        self.assertEqual(files(root), before)
        self.assertEqual(self.settled(root), FSM.save_journal.WHOLE)

    def test_what_the_pc_cannot_read_decides_nothing(self):
        """And nothing is removed. A small file that does not answer is put back the next time."""
        dm, _, root, before = self.before_the_save_of(2, n=5)
        dm._lerobot_dataset.plan['info'] = 'full'
        with self.assertRaises(OSError):
            H.run_to_end(dm)
        torn = files(root)
        with mock.patch.object(pathlib.Path, 'read_text', side_effect=OSError(5, 'Input/output error')), \
                self.assertRaises(OSError):
            self.settled(root)                          # the marker itself
        with mock.patch.object(FSM.save_journal.SaveJournal, '_take_is_whole', side_effect=OSError(24, 'Too many open files')), \
                self.assertRaises(OSError):
            FSM.save_journal.settle(root)               # a file of the take
        self.assertEqual(files(root), torn)
        with mock.patch.object(pathlib.Path, 'read_bytes', side_effect=OSError(5, 'Input/output error')):
            self.assertIsNone(self.settled(root))
        self.assertEqual(self.settled(root), FSM.save_journal.UNDONE)
        self.assertEqual(files(root), before)


class TheMarkerOfAnEarlierSession(_Case):
    """A Start that opened no dataset recorded nothing: it writes no marker, and the one that is there is not its own."""

    def test_stays_however_the_start_ends(self):
        for ending, end in {**ENDINGS, 'a FINISH while the recorder is busy': lambda dm: (dm.request_end('finish'), H.run_to_end(dm))}.items():
            with self.subTest(ending=ending):
                dm, uploads = F.make(n=5)
                dm._lerobot_dataset = None              # „wähle dort „Reparieren““, or it still waits for the sensors
                dm._session_marker_enabled = True
                marker = dm._session_marker_path()
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text('of an earlier session', encoding='utf-8')
                if ending != 'a collision, and the session resumes':        # there is no session to resume without a dataset
                    end(dm)
                self.assertEqual(marker.read_text(encoding='utf-8'), 'of an earlier session')
                self.assertEqual(uploads, [])

    def test_stays_when_a_session_ends_that_wrote_none(self):
        dm, uploads, root = self.session(n=2)
        marker = dm._session_marker_path()
        marker.write_text('of an earlier session', encoding='utf-8')
        self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FINALIZED)          # before its first record step
        self.assertEqual(marker.read_text(encoding='utf-8'), 'of an earlier session')


if __name__ == '__main__':
    unittest.main()
