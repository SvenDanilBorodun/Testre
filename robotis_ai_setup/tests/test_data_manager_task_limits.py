#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# C4-05d: a task without exactly one instruction (every Cloud-Inferenz start
# without one: features/cloudInference/taskInfoWire.js drops a blank
# instruction) records without a limit INSIDE the recorder, and /task/status
# publishes the TaskInfo the page sent. Before, DataManager._init_task_limits
# wrote the unlimited value into that TaskInfo, get_current_record_status put
# the live object on the wire, and the page adopted 65535 (main) / 16960 (the
# fleet's wire cut of 1_000_000) into the student's Aufnahme form.
#
# Every reader of the two limits is driven here, with its behaviour pinned to
# what it was: the take length and the episode count of such a task stay
# UINT16_MAX inside the recorder, and a task with one instruction keeps the
# page's own. Runs on the deps-free stubs of test_data_manager_record_fsm.py.

import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from timeout_guard import BoundedTestCase  # V1-3: a hang fails within the limit

import test_data_manager_record_fsm as F

# The page's form defaults (taskSlice.defaultTaskInfo: numEpisodes 5,
# episodeTime 20), which taskInfoWire sends for a cloud start.
PAGE_EPISODES = 5
PAGE_EPISODE_S = 20
NO_ONE_INSTRUCTION = ([], ['Greife den Würfel.', 'Lege ihn in die Schale.'])


class _Dataset(F._FakeDataset):
    """The fake writer plus the calls only a task without one instruction makes
    (save() and FINISH take the multi-task branches)."""

    def save_episode_without_video_encoding(self):
        self.save_episode_without_write_image()

    def check_append_buffer_completed(self):
        return True

    def video_encoding(self):
        pass


def _task(instructions, **kw):
    info = F._TaskInfo(**kw)
    info.task_instruction = list(instructions)
    return info


def _first_take(dm, limit=1000):
    """Tick until the first take is committed; its frame count."""
    for _ in range(limit):
        if dm._lerobot_dataset.committed_sizes:
            return dm._lerobot_dataset.committed_sizes[0]
        F.tick(dm)
    return None


def _fields(info):
    return {name: (list(value) if isinstance(value, list) else value)
            for name, value in vars(info).items()}


class _LimitsTestCase(BoundedTestCase):
    @classmethod
    def setUpClass(cls):
        F._ensure_loaded()

    def make(self, instructions, **kw):
        uploads = []
        root = Path(tempfile.mkdtemp(prefix='dm_limits_'))
        self.addCleanup(shutil.rmtree, root, True)
        info = _task(instructions, **kw)
        dm = F.DataManager(root, 'omx_f', info,
                           upload_callback=lambda repo, path, private: uploads.append(repo))
        dm._lerobot_dataset = _Dataset()
        dm.create_frame = lambda images, state, action: {'x': 1}
        return dm, info, uploads


class PublishedTaskInfoTest(_LimitsTestCase):
    """What /task/status carries: the TaskInfo the page sent, never the
    recorder's limit and never the recorder's own object."""

    def test_a_task_without_one_instruction_publishes_the_task_info_the_page_sent(self):
        for instructions in NO_ONE_INSTRUCTION:
            with self.subTest(instructions=instructions):
                sent = _fields(_task(instructions, n=PAGE_EPISODES, episode=PAGE_EPISODE_S))
                dm, _, _ = self.make(instructions, n=PAGE_EPISODES, episode=PAGE_EPISODE_S)
                published = dm.get_current_record_status().task_info
                self.assertEqual(published.num_episodes, PAGE_EPISODES)
                self.assertEqual(published.episode_time_s, PAGE_EPISODE_S)
                self.assertEqual(_fields(published), sent)

    def test_the_task_info_the_page_sent_is_never_written(self):
        # The cloud start hands the SAME object to its run (run.task_info) and
        # to the DataManager; the recorder's limit is its own.
        for instructions in NO_ONE_INSTRUCTION + (['Greife den Würfel.'],):
            with self.subTest(instructions=instructions):
                sent = _fields(_task(instructions, n=PAGE_EPISODES, episode=PAGE_EPISODE_S))
                dm, info, _ = self.make(instructions, n=PAGE_EPISODES, episode=PAGE_EPISODE_S)
                dm.get_current_record_status()
                self.assertEqual(_fields(info), sent)
                self.assertEqual(_fields(dm.get_task_info()), sent)

    def test_the_status_carries_a_copy_of_the_live_task_info(self):
        dm, info, _ = self.make([], n=PAGE_EPISODES, episode=PAGE_EPISODE_S)
        published = dm.get_current_record_status().task_info
        self.assertIsNot(published, info)
        self.assertIsNot(published.task_instruction, info.task_instruction)
        self.assertIsNot(published.tags, info.tags)
        published.num_episodes = 99
        published.tags.append('fremd')
        self.assertEqual(info.num_episodes, PAGE_EPISODES)
        self.assertEqual(info.tags, [])

    def test_the_status_carries_the_sessions_upload_decision(self):
        # F4: a session without a usable token records WITHOUT upload, and the
        # page's adopted session reads that from the status (recordSession.js
        # snapshotFromWire: pushToHub). A status built before the decision
        # keeps what it carried.
        dm, info, _ = self.make(['Greife den Würfel.'], push=True)
        before = dm.get_current_record_status()
        dm._upload_off('no_token', None, 'maxmuster/omx_f_Wuerfel')
        self.assertTrue(before.task_info.push_to_hub)
        self.assertFalse(dm.get_current_record_status().task_info.push_to_hub)
        self.assertFalse(info.push_to_hub)

    def test_a_task_with_one_instruction_publishes_its_own_limits(self):
        dm, _, _ = self.make(['Greife den Würfel.'], n=PAGE_EPISODES, episode=PAGE_EPISODE_S)
        published = dm.get_current_record_status().task_info
        self.assertEqual((published.num_episodes, published.episode_time_s),
                         (PAGE_EPISODES, PAGE_EPISODE_S))


class InternalLimitsTest(_LimitsTestCase):
    """Each reader of the limits inside the recorder keeps its behaviour: a task
    without one instruction is unlimited there (UINT16_MAX), a task with one
    obeys the page."""

    def test_a_take_without_one_instruction_is_not_cut_at_the_pages_time(self):
        # record() 'run': n_target = round(episode_time_s * fps).
        for instructions in NO_ONE_INSTRUCTION:
            with self.subTest(instructions=instructions):
                dm, _, _ = self.make(instructions, warmup=0, episode=2, n=1)
                F.run_until(dm, 'run')
                F.ticks(dm, 600)                     # the page's 2 s are 60 frames
                self.assertEqual(dm.get_status(), 'run')
                self.assertEqual(dm._lerobot_dataset.episode_buffer['size'], 600)

    def test_the_internal_take_length_is_uint16_max_seconds(self):
        # The limit is the module's UINT16_MAX, read when the take runs (made
        # small here so the take can end): 3 s at 30 fps, not the page's 2 s.
        for instructions in NO_ONE_INSTRUCTION:
            with self.subTest(instructions=instructions), \
                    mock.patch.object(F.MOD, 'UINT16_MAX', 3):
                dm, _, _ = self.make(instructions, warmup=0, episode=2, n=1)
                self.assertEqual(_first_take(dm), 90)

    def test_a_take_with_one_instruction_ends_at_the_pages_time(self):
        dm, _, _ = self.make(['Greife den Würfel.'], warmup=0, episode=2, n=1)
        self.assertEqual(_first_take(dm), 60)

    def test_the_episode_count_without_one_instruction_is_uint16_max(self):
        # record()'s save completion (count < limit -> reset, else finish) and
        # its closing check (count >= limit -> finalize, upload, completed).
        for instructions in NO_ONE_INSTRUCTION:
            with self.subTest(instructions=instructions), \
                    mock.patch.object(F.MOD, 'UINT16_MAX', 2):
                dm, _, uploads = self.make(instructions, warmup=0, episode=1, n=1)
                seen, done = [], False
                for _ in range(2000):
                    done = F.tick(dm)
                    if not seen or seen[-1] != dm.get_status():
                        seen.append(dm.get_status())
                    if done:
                        break
                self.assertTrue(done)
                self.assertEqual(seen, ['run', 'save', 'reset', 'run', 'save', 'finish'])
                self.assertEqual(dm._record_episode_count, 2)
                self.assertEqual(dm._lerobot_dataset.committed, 2)
                self.assertTrue(dm._lerobot_dataset.finalized)
                self.assertEqual(len(uploads), 1)

    def test_the_episode_count_with_one_instruction_is_the_pages(self):
        dm, _, uploads = self.make(['Greife den Würfel.'], warmup=0, episode=1, n=1)
        done = False
        for _ in range(2000):
            done = F.tick(dm)
            if done:
                break
        self.assertTrue(done)
        self.assertEqual(dm._record_episode_count, 1)
        self.assertEqual(len(uploads), 1)

    def test_a_collision_in_the_save_window_rewinds_without_one_instruction(self):
        # re_record()'s Q7 count: count >= limit -> 'finish', else rewind. (A
        # small UINT16_MAX lets the take end.)
        for instructions in NO_ONE_INSTRUCTION:
            with self.subTest(instructions=instructions), \
                    mock.patch.object(F.MOD, 'UINT16_MAX', 2):
                dm, _, _ = self.make(instructions, warmup=0, episode=1, n=1)
                F.run_until(dm, 'save')
                F.tick(dm)
                self.assertTrue(dm._on_saving)
                dm.re_record()
                self.assertEqual(dm._record_episode_count, 1)
                self.assertEqual(dm.get_status(), 'reset')
        dm, _, _ = self.make(['Greife den Würfel.'], warmup=0, episode=1, n=1)
        F.run_until(dm, 'save')
        F.tick(dm)
        dm.re_record()
        self.assertEqual(dm.get_status(), 'finish')

    def test_the_run_phase_publishes_the_internal_take_length(self):
        # get_current_record_status() 'run': total_time is the take the
        # recorder runs (uint16 TaskStatus.total_time), the TaskInfo the page's.
        for instructions, total in ((NO_ONE_INSTRUCTION[0], F.MOD.UINT16_MAX),
                                    (NO_ONE_INSTRUCTION[1], F.MOD.UINT16_MAX),
                                    (['Greife den Würfel.'], PAGE_EPISODE_S)):
            with self.subTest(instructions=instructions):
                dm, _, _ = self.make(instructions, warmup=0, episode=PAGE_EPISODE_S)
                F.run_until(dm, 'run')
                status = dm.get_current_record_status()
                self.assertEqual(status.phase, F._TaskStatus.RECORDING)
                self.assertEqual(status.total_time, total)
                self.assertEqual(status.task_info.episode_time_s, PAGE_EPISODE_S)

    def test_a_data_manager_built_without_init_reads_the_task_info(self):
        # The contract tests build DataManager with __new__ (no _init_task_limits):
        # such a recorder reads the TaskInfo's own limits, as before, whatever
        # _single_task says.
        dm = F.DataManager.__new__(F.DataManager)
        dm._robot_type = 'omx_f'
        dm._task_info = _task([], n=4, episode=7)
        dm._single_task = False
        dm._status = 'run'
        dm.current_instruction = ''
        dm._proceed_time = 0
        dm._record_episode_count = 0
        dm._last_warning_message = ''
        dm._cpu_checker = F._Cpu()
        dm._current_scenario_number = 0
        self.assertEqual(dm.get_current_record_status().total_time, 7)


class CreateFrameInstructionTest(_LimitsTestCase):
    """create_frame names the take's instruction by _current_task modulo the
    instruction count, unchanged."""

    def test_the_instruction_of_each_take(self):
        np_stub = types.SimpleNamespace(array=lambda value, dtype=None: value, float32=None)
        with mock.patch.object(F.MOD, 'np', np_stub):
            for instructions, expected in ((['eins'], ['eins', 'eins', 'eins']),
                                           (['eins', 'zwei'], ['eins', 'zwei', 'eins'])):
                with self.subTest(instructions=instructions):
                    dm, _, _ = self.make(instructions)
                    named = []
                    for current in range(3):
                        dm._current_task = current
                        F.DataManager.create_frame(dm, {}, [], [])
                        named.append(dm.current_instruction)
                    self.assertEqual(named, expected)


class CreateFrameColourTest(_LimitsTestCase):
    """Red stays red: the converter hands the recorder RGB, LeRobot's order, and a policy trained on swapped colours
    fails on the arm although every test of the dataset's shape passes."""

    def test_one_red_pixel_is_red_in_the_frame(self):
        dm, _, _ = self.make(['eins'])
        dm._current_task = 0
        for pixel in ([200, 30, 10], [10, 30, 200]):
            image = [[list(pixel)]]
            frame = F.DataManager.create_frame(dm, {'gripper': image, 'scene': image}, [], [])
            for camera in ('gripper', 'scene'):
                self.assertEqual(frame[f'observation.images.{camera}'], [[pixel]], camera)


if __name__ == '__main__':
    unittest.main()
