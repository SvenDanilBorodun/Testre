#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The recorder on a dataset stored in generations, as on Windows (spec C, C5-05).

``_save_path`` stays the dataset (its lease, its sibling files, what an upload is
handed); everything LeRobot opens, reads or creates is in the folder
``dataset_paths.live_dir`` answers once the Start holds the dataset. Before these
lines the Start of an edited dataset found no ``meta/`` in its folder, took it for
an incomplete copy and removed every recording of it.

Deps-free, on the counting LeRobot of test_data_manager_scene_provenance.py.
"""

import errno
import json
import os
import sys
import types
import unittest
from unittest import mock

import test_data_manager_scene_provenance as S

F = S.F
ENGINE = 'physical_ai_server.data_processing.'


def setUpModule():
    S.setUpModule()


def held(path):
    """What CPython raises for a file Windows refuses to open: errno alone."""
    return PermissionError(errno.EACCES, 'Permission denied', str(path))


class TheRecorderOnGenerations(S.ProvenanceCase):

    def setUp(self):
        super().setUp()
        siblings = mock.patch.dict(sys.modules, {ENGINE + 'dataset_paths': S.MOD.dataset_paths,
                                                 ENGINE + 'dataset_sync': S.MOD.dataset_sync})
        siblings.start()
        self.addCleanup(siblings.stop)
        self.P, self.H = S.MOD.dataset_paths, S.MOD._sibling('hub_sync')
        sys.modules[ENGINE + 'hub_sync'] = self.H
        for compat in {self.P.platform_compat, S.MOD.dataset_sync.P.platform_compat, self.H.PC}:
            for name, value in (('DATASET_GENERATIONS', True), ('REPLACE_RETRY_S', 0.02)):
                patch = mock.patch.object(compat, name, value)
                patch.start()
                self.addCleanup(patch.stop)
        self.opened = []

        def opening(how):
            real = getattr(S.CountingWrapper, how)

            def opened(cls_or_self, repo_id=None, root=None, **k):
                self.opened.append((how, os.path.relpath(root, self.path)))
                return real(cls_or_self, repo_id, root, **k) if how == '__init__' else real(repo_id, root=root, **k)
            return opened if how == '__init__' else classmethod(opened)
        for how in ('__init__', 'resume'):
            patch = mock.patch.object(S.CountingWrapper, how, opening(how))
            patch.start()
            self.addCleanup(patch.stop)

    def recorded(self, folder, episodes=2):
        S.write_complete(folder)
        (folder / 'meta' / 'info.json').write_text(json.dumps(
            {'codebase_version': 'v3.0', 'fps': 30, 'total_episodes': episodes, 'features': {}}), encoding='utf-8')

    def edited(self, *beside):
        """The dataset after an edit: its content is ``gen-2``; ``beside`` it what a hand copied in."""
        for name in ('gen-2', *beside):
            self.recorded(self.path / name)
        self.H.point_to(self.path, 2)

    def files(self):
        return sorted(p.relative_to(self.path).as_posix() for p in self.path.rglob('*') if p.is_file())

    def start(self, **attributes):
        dm = self.dm(S.legacy)
        for name, value in attributes.items():
            setattr(dm, name, value)
        return self.check(dm), dm._last_warning_message

    def test_a_start_goes_on_in_the_content_the_last_edit_made(self):
        self.edited()
        before = self.files()
        encoder = mock.Mock(return_value={})
        with mock.patch.object(S.MOD.record_profiles, 'dataset_encoder', encoder):
            self.assertEqual(self.start(), (True, ''))
        self.assertEqual(self.opened, [('__init__', 'gen-2'), ('resume', 'gen-2')], 'the generation, both times')
        self.assertEqual([str(c.args[0]) for c in encoder.call_args_list], [str(self.path / 'gen-2')])
        self.assertEqual((self.files(), self.created), (before, []), 'no recording was removed')

    def test_a_plain_dataset_goes_on_where_it_lies(self):
        self.recorded(self.path)
        self.assertEqual(self.start(), (True, ''))
        self.assertEqual(self.opened, [('__init__', '.'), ('resume', '.')])

    def test_the_copy_a_sync_download_just_put_there_is_the_one_that_goes_on(self):
        self.edited()

        def download(dm, repo_id, root):
            self.recorded(self.path / 'gen-3', episodes=5)
            self.H.point_to(self.path, 3, [2])
            return True
        with mock.patch.object(S.MOD.DataManager, '_check_dataset_exists', download):
            self.assertEqual(self.start(), (True, ''))
        self.assertEqual(self.opened, [('__init__', 'gen-3'), ('resume', 'gen-3')])

    def test_the_stamps_that_refuse_are_the_contents_own(self):
        self.edited()
        (self.path / 'gen-2' / S.STAMP).write_bytes(S.TOWER_STAMP)
        self.assertEqual(self.start(), (False, S.texts().resume_scene_camera_de(S.NAME, 'tower_v1', 'legacy')))
        (self.path / 'gen-2' / S.STAMP).unlink()
        S.MOD.record_rule.write_stamp(self.path / 'gen-2', 'grid')
        self.assertEqual(self.start(_record_rule='phase'),
                         (False, S.texts().resume_record_rule_de(S.NAME, 'grid', 'phase')))
        self.assertEqual(self.opened, [])

    def test_a_new_dataset_is_made_in_its_first_generation_with_its_stamps(self):
        made = []

        class Wrapper(S.CountingWrapper):
            @classmethod
            def create(cls, repo_id, root=None, **k):
                made.append((repo_id, os.path.relpath(root, self.path)))
                (root / 'meta').mkdir(parents=True, exist_ok=False)
                return F._OpenedDataset()
        S.MOD.LeRobotDatasetWrapper = Wrapper
        dm = self.dm(S.tower)
        del dm._create_dataset                                          # the product's own
        dm._record_rule = 'grid'
        dm._dataset_features = lambda images, joints: {}
        self.assertTrue(self.check(dm), dm._last_warning_message)
        self.assertEqual(made, [(S.REPO, 'gen-1')])
        self.assertEqual(self.files(), ['gen-1/meta/edubotics_record_rule.json', 'gen-1/' + S.STAMP])
        record = json.loads((self.path.parent / (self.path.name + '.sync.json')).read_text(encoding='utf-8'))
        self.assertEqual((record['repo_id'], record['display_name']), (S.REPO, S.NAME))

    def test_an_incomplete_copy_is_made_anew_and_nothing_else_goes(self):
        """A Start whose stamp failed left ``meta/`` alone. What another PC's copy lies beside it stays."""
        self.edited('gen-7')
        for top in ('data', 'videos'):
            S.shutil.rmtree(self.path / 'gen-2' / top)
        dm = self.dm(S.legacy)
        dm._create_dataset = lambda repo, images, joints: self.created.append(repo) or F._OpenedDataset()
        self.check(dm)
        self.assertEqual({name.split('/')[0] for name in self.files() if '/' in name}, {'gen-7'})
        self.assertEqual(self.created, [S.REPO])

    def test_what_an_earlier_edit_left_goes_before_the_session(self):
        self.edited('gen-1')
        self.H.point_to(self.path, 2, [1])
        self.P.mark_path(self.path, 3).touch()
        self.recorded(self.path / 'gen-3')
        self.assertEqual(self.start(), (True, ''))
        self.assertEqual(sorted(os.listdir(self.path)), ['current', 'gen-2'])

    def test_a_file_another_program_holds_refuses_in_its_own_words_and_changes_nothing(self):
        """Not „lässt sich nicht öffnen“ and not „Reparieren“: nothing is wrong with the dataset."""
        busy = S.MOD._daten_texts().DATASET_FILE_BUSY_DE
        self.edited()
        before = self.files()
        read_text, scandir = S.pathlib.Path.read_text, os.scandir

        def pointer(path, *a, **k):
            if path.name == 'current':
                raise held(path)
            return read_text(path, *a, **k)

        def folder(path='.'):
            if str(path) == str(self.path):
                raise held(path)
            return scandir(path)

        def raises(*a, **k):
            raise held('file-000.mp4')
        for what, patch in {
                'the pointer': mock.patch.object(S.pathlib.Path, 'read_text', pointer),
                'the folder': mock.patch.object(os, 'scandir', folder),
                'read to resume': mock.patch.object(S.CountingWrapper, '__init__', raises),
                'opened to write': mock.patch.object(S.CountingWrapper, 'resume', raises)}.items():
            with self.subTest(what), patch:
                self.assertEqual(self.start(), (False, busy))
            self.assertEqual(self.files(), before)
        S.MOD.dataset_sync.session_marker_path(self.path).write_text('{}', encoding='utf-8')
        engine = types.SimpleNamespace(integrity=raises)
        with self.subTest('judged after a hard end'), mock.patch.dict(sys.modules, {ENGINE + 'v3_surgery': engine}):
            self.assertEqual(self.start(), (False, busy))
        self.assertTrue(S.MOD.dataset_sync.session_marker_path(self.path).exists())

    def test_a_name_windows_cannot_open_the_files_of_is_refused_before_anything_is_recorded(self):
        with mock.patch.object(self.P.platform_compat, 'MAX_PATH_CHARS', 60):
            self.assertEqual(self.start(), (False, self.P.PATH_TOO_LONG_DE))
        self.assertEqual((self.created, self.path.exists()), ([], False))

    def test_the_upload_is_handed_the_dataset_and_registers_its_content(self):
        self.edited()
        requests = []
        rig = mock.patch.object(S.MOD.DataManager, '_rig_hf_namespaces', classmethod(lambda cls: None))
        rig.start()
        self.addCleanup(rig.stop)
        S.MOD.DataManager(self.base, 'omx_f', F._TaskInfo(), upload_callback=lambda *a, **k: requests.append(a)
                          )._upload_dataset([], private=True)
        self.assertEqual([str(r[1]) for r in requests], [str(self.path)])
        info = S.MOD.DataManager._upload_info_json(self.path, S.REPO, True)
        self.assertEqual((info['fps'], info['total_episodes']), (30, 2))

    def test_the_session_is_named_as_the_disk_spells_the_dataset(self):
        """„würfel in die schale“ goes on in „Wuerfel-in-die-Schale“ where the disk says they are one."""
        self.edited()
        if not (self.path.parent / self.path.name.upper()).exists():
            self.skipTest('this disk tells upper from lower case')
        task = F._TaskInfo(push=False)
        task.task_name, task.user_id = S.NAME.upper(), 'MaxMuster'
        dm = S.MOD.DataManager(self.base, 'omx_f', task)
        self.assertEqual((dm._save_repo_name, dm._save_path), (S.REPO, self.path))


if __name__ == '__main__':
    unittest.main()
