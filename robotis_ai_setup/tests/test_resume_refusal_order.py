#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Start's refusals of an existing dataset, in their one order (spec C, C5-00):
D14 (busy, the hub), the scene camera (D58) and its framing (which only a tower
dataset has: test_data_manager_scene_provenance.py), the record rule, the video
codec, D4 (LeRobot's own check). Deps-free, on the counting LeRobot of
test_data_manager_scene_provenance.py: whatever refuses before D4 opens nothing,
and D4 judges a dataset opened for reading, before anything opens it to write.
"""

import json
import os
import sys
import types
import unittest
from unittest import mock

import test_data_manager_scene_provenance as S

setUpModule = S.setUpModule
RECORDABLE = ('h264', 'hevc', 'av1')


def _read_encoder(video):
    if video['video.codec'] not in RECORDABLE:
        raise ValueError(f"Invalid vcodec '{video['video.codec']}'")
    return types.SimpleNamespace(vcodec=video['video.codec'], pix_fmt='yuv420p')


class TheOrder(S.ProvenanceCase):

    def setUp(self):
        super().setUp()
        configs = types.SimpleNamespace(encoder_config_from_video_info=_read_encoder)
        patched = mock.patch.dict(sys.modules, {'lerobot.configs': configs})
        patched.start()
        self.addCleanup(patched.stop)
        self.compatible = False

        def lerobots_check(dataset, robot_type, fps, features):
            if not self.compatible:
                raise ValueError('mismatches:\nrobot_type: expected omx_f, got v1_studio')
        S.MOD._resume_compatibility_check = lerobots_check          # setUp's cleanup puts the real one back

    def write(self, codec='mpeg4'):
        S.write_complete(self.path)
        (self.path / 'meta' / 'info.json').write_text(json.dumps({
            'codebase_version': 'v3.0', 'fps': 30, 'total_episodes': 2, 'features': {
                'observation.images.scene': {'dtype': 'video', 'info': {'video.codec': codec}}},
            'data_path': 'data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet',
            'video_path': 'videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4'}), encoding='utf-8')

    def start(self, *, lease=None, camera=S.legacy, rule='phase'):
        S.Calls.reset()
        before = S.snapshot(self.base)
        dm = self.dm(camera)
        dm._dataset_lease = lambda root: lease
        dm._record_rule = rule
        started = self.check(dm)
        if not started:
            self.assertIsNone(dm._lerobot_dataset)
            after = S.snapshot(self.base)
            if dm._last_warning_message == S.texts().dataset_damaged_de(S.NAME):      # Daten's card says it too
                self.assertIsNotNone(after.pop(S.MOD.dataset_sync.record_path(self.path).relative_to(self.base).as_posix(), None))
            self.assertEqual(after, before, 'a refused resume changed a file')
        return started, dm._last_warning_message

    def test_a_dataset_every_rule_refuses_is_refused_by_the_first(self):
        """The fault each step leaves behind is the next one's; the dataset has all of them."""
        self.write()
        T = S.texts()
        faults = dict(lease='edit', camera=S.tower, rule='grid')
        for fixed, sentence in (
                (None, T.DATASET_BUSY_START_DE),
                ('lease', T.resume_scene_camera_de(S.NAME, 'legacy', 'tower_v1')),
                ('camera', T.resume_record_rule_de(S.NAME, 'phase', 'grid')),
                ('rule', T.resume_codec_de(S.NAME))):
            faults.pop(fixed, None)
            with self.subTest(fixed=fixed):
                self.assertEqual(self.start(**faults), (False, sentence))
                self.assertEqual(S.Calls.total(), 0, 'LeRobot opened a dataset the Start refuses')
        self.write(codec='h264')
        self.assertEqual(self.start(), (False, T.resume_robot_de(S.NAME)))
        self.assertEqual((S.Calls.wrapper_init, S.Calls.wrapper_resume, S.Calls.dataset_resume), (1, 0, 0),
                         'D4 judges a dataset opened for reading only')
        self.compatible = True
        self.assertEqual(self.start(), (True, ''))
        self.assertEqual((S.Calls.wrapper_init, S.Calls.wrapper_resume), (1, 1))

    def test_the_codec_sentence(self):
        self.assertEqual(S.texts().resume_codec_de(S.NAME),
                         'Der Datensatz „Würfel in die Schale“ wurde in einem Videoformat aufgenommen, das dieser '
                         'Roboter nicht aufnimmt. Wähle einen neuen Aufgabennamen.')

    def test_the_session_records_in_the_datasets_own_encoder(self):
        self.write(codec='hevc')
        self.compatible = True
        seen = []
        with mock.patch.object(S.CountingWrapper, 'resume', classmethod(
                lambda cls, repo, root=None, **encoder: seen.append(encoder) or S.F._OpenedDataset())):
            self.assertTrue(self.start()[0])
        self.assertEqual([e['rgb_encoder'].vcodec for e in seen], ['hevc'])

    def lerobot_loads_here(self):
        """The probe of ``v3_surgery.NotChecked``: this PC is not the reason."""
        engine, sibling = S.MOD._sibling('v3_surgery'), S.MOD._sibling
        for patched in (mock.patch.object(engine, '_loads_here', lambda: True), mock.patch.object(
                S.MOD, '_sibling', lambda name: engine if name == 'v3_surgery' else sibling(name))):
            patched.start()
            self.addCleanup(patched.stop)

    def test_a_broken_info_json_is_a_damaged_dataset_never_a_codec(self):
        self.lerobot_loads_here()
        self.write()
        (self.path / 'meta' / 'info.json').write_text('{"features": ', encoding='utf-8')
        self.assertEqual(self.start(), (False, S.texts().dataset_damaged_de(S.NAME)))

    def test_a_dataset_that_cannot_be_opened_to_write_says_whose_fault_it_is(self):
        self.lerobot_loads_here()
        self.write(codec='h264')
        self.compatible = True
        for error, sentence in ((OSError(30, 'Read-only file system'), S.texts().dataset_not_now_de),
                                (ValueError('no such feature'), S.texts().dataset_damaged_de)):
            with mock.patch.object(S.CountingWrapper, 'resume', side_effect=error):
                self.assertEqual(self.start(), (False, sentence(S.NAME)))

    def test_what_does_not_answer_is_named_as_the_student_called_it(self):
        """The folder's name is no name for a student („omx_f_wuerfel-in-die-schale“)."""
        self.write(codec='h264')
        real = os.open

        def no_answer(path, *args, **kwargs):
            if str(path).endswith('edubotics_record_rule.json'):
                raise OSError(5, 'Input/output error')
            return real(path, *args, **kwargs)
        (self.path / 'meta' / 'edubotics_record_rule.json').write_text('{"v":1,"record_rule":"grid"}', encoding='utf-8')
        with mock.patch('os.open', no_answer):
            self.assertEqual(self.start(), (False, S.texts().dataset_not_now_de(S.NAME)))


if __name__ == '__main__':
    unittest.main()
