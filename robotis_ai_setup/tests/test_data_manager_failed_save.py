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
            content, self.row = self.row, 'begun'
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
        dm._lerobot_dataset = _Writer([], root, {})
        dm._session_marker_enabled = True
        dm._prepare_dataset(dm._lerobot_dataset)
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

    def it_says_so(self, dm, uploads):
        self.assertTrue(dm._session_marker_path().exists())
        self.assertEqual(dm._upload_blocked_reason_de, FSM.record_texts_de.FINALIZE_FAILED_DE)
        self.assertEqual(uploads, [])
        self.assertFalse(dm._dataset_finalized)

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

    def test_a_dataset_lerobot_cannot_open_again(self):
        """The checkpoint's reopen. The episode is closed, but nobody knows whether the dataset is whole: the next start of
        the robot judges it and removes the marker then."""
        dm, uploads, root, _ = self.before_the_save_of(2, n=5)
        with mock.patch.object(_Writer, 'reopen', side_effect=RuntimeError('meta/episodes unreadable')):
            self.assertTrue(H.run_to_end(dm))
        self.it_says_so(dm, uploads)
        self.assertEqual(dm.end_for_shutdown(), dm.SHUTDOWN_FAILED)
        self.it_says_so(dm, uploads)
        self.assertTrue(whole(root))
        self.assertEqual(dm.saved_episode_count(), 2)

    def test_a_dataset_nobody_took_down(self):
        dm, uploads, root, _ = self.failed()
        dm._save_journal = None
        self.assertIs(dm.end_after_error(), False)
        self.it_says_so(dm, uploads)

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

    def test_a_journal_that_cannot_be_written_down_stops_no_recording(self):
        with mock.patch.object(FSM.save_journal.SaveJournal, '__init__', side_effect=OSError(24, 'too many open files')):
            dm, uploads, root = self.session(n=2)
            self.assertTrue(H.run_to_end(dm))
        self.assertTrue(whole(root))
        self.assertEqual((dm.saved_episode_count(), len(uploads)), (2, 1))
        self.assertFalse(dm._session_marker_path().exists())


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


if __name__ == '__main__':
    unittest.main()
