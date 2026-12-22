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
                'observation.images.scene': {'dtype': 'video', 'info': {'video.codec': codec}}}}), encoding='utf-8')

    def start(self, *, lease=None, camera=S.legacy, rule='phase'):
        S.Calls.reset()
        before = S.snapshot(self.base)
        dm = self.dm(camera)
        dm._dataset_lease = lambda root: lease
        dm._record_rule = rule
        started = self.check(dm)
        if not started:
            self.assertIsNone(dm._lerobot_dataset)
            self.assertEqual(S.snapshot(self.base), before, 'a refused resume changed a file')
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

    def test_a_broken_info_json_is_an_unreadable_dataset_never_a_codec(self):
        self.write()
        (self.path / 'meta' / 'info.json').write_text('{"features": ', encoding='utf-8')
        self.assertEqual(self.start(), (False, S.texts().dataset_unreadable_de(S.NAME)))

    def test_a_dataset_that_cannot_be_opened_to_write_is_unreadable(self):
        self.write(codec='h264')
        self.compatible = True
        with mock.patch.object(S.CountingWrapper, 'resume', side_effect=OSError('read-only')):
            self.assertEqual(self.start(), (False, S.texts().dataset_unreadable_de(S.NAME)))


if __name__ == '__main__':
    unittest.main()
