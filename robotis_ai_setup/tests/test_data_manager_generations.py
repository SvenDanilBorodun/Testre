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

import test_data_manager_hard_end as E
import test_data_manager_scene_provenance as S

F = S.F
G1, G2, G3, G7 = (f'gen-{n:08x}' for n in (1, 2, 3, 7))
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
        compats = {self.P.platform_compat, S.MOD.dataset_sync.P.platform_compat, self.H.PC}
        as_on_windows = [(c, n, v) for c in compats for n, v in (('DATASET_GENERATIONS', True), ('REPLACE_RETRY_S', 0.05))]
        for owner, name, value in as_on_windows:
            patch = mock.patch.object(owner, name, value)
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
        """The dataset after an edit: its content is ``G2``; ``beside`` it what a hand copied in."""
        for name in (G2, *beside):
            self.recorded(self.path / name)
        self.H.point_to(self.path, G2)

    def files(self):
        return sorted(p.relative_to(self.path).as_posix() for p in self.path.rglob('*') if p.is_file())

    def start(self, live=S.legacy, **attributes):
        dm = self.dm(live)
        for name, value in attributes.items():
            setattr(dm, name, value)
        return self.check(dm), dm._last_warning_message

    def test_a_start_goes_on_in_the_content_the_last_edit_made(self):
        self.edited()
        before = self.files()
        encoder = mock.Mock(return_value={})
        with mock.patch.object(S.MOD.record_profiles, 'dataset_encoder', encoder):
            self.assertEqual(self.start(), (True, ''))
        self.assertEqual(self.opened, [('__init__', G2), ('resume', G2)], 'the generation, both times')
        self.assertEqual([str(c.args[0]) for c in encoder.call_args_list], [str(self.path / G2)])
        self.assertEqual((self.files(), self.created), (before, []), 'no recording was removed')

    def test_a_plain_dataset_goes_on_where_it_lies(self):
        self.recorded(self.path)
        self.assertEqual(self.start(), (True, ''))
        self.assertEqual(self.opened, [('__init__', '.'), ('resume', '.')])

    def test_the_copy_a_sync_download_just_put_there_is_the_one_that_goes_on(self):
        self.edited()

        def download(dm, repo_id, root):
            self.recorded(self.path / G3, episodes=5)
            self.H.point_to(self.path, G3)
            return True
        with mock.patch.object(S.MOD.DataManager, '_check_dataset_exists', download):
            self.assertEqual(self.start(), (True, ''))
        self.assertEqual(self.opened, [('__init__', G3), ('resume', G3)])

    def test_the_stamps_that_refuse_are_the_contents_own(self):
        self.edited()
        (self.path / G2 / S.STAMP).write_bytes(S.TOWER_STAMP)
        self.assertEqual(self.start(), (False, S.texts().resume_scene_camera_de(S.NAME, 'tower_v1', 'legacy')))
        (self.path / G2 / S.STAMP).unlink()
        S.MOD.record_rule.write_stamp(self.path / G2, 'grid')
        self.assertEqual(self.start(_record_rule='phase'),
                         (False, S.texts().resume_record_rule_de(S.NAME, 'grid', 'phase')))
        (self.path / G2 / S.STAMP).write_bytes(S.tower_stamp(S.OLD_W))
        self.assertEqual(self.start(S.tower_at(S.NEW_W), _record_rule='grid'),
                         (False, S.texts().resume_scene_framing_de(S.NAME)))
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
        name = self.P.live_dir(self.path).name
        self.assertRegex(name, '^gen-[0-9a-f]{8}$')
        self.assertEqual(made, [(S.REPO, name)])
        self.assertEqual(self.files(), ['current', f'{name}/meta/edubotics_record_rule.json', f'{name}/' + S.STAMP])
        self.assertEqual(json.loads((self.path / 'current').read_text(encoding='utf-8')), {'generation': name},
                         'every copy and every backup of it brings its pointer along')
        record = json.loads((self.path.parent / (self.path.name + '.sync.json')).read_text(encoding='utf-8'))
        self.assertEqual((record['repo_id'], record['display_name'], record['generation']), (S.REPO, S.NAME, name))

    def test_a_pointer_a_scanner_refuses_costs_no_new_dataset(self):
        """It is written by the next stage or start; until then the only content there is the dataset."""
        replace = os.replace

        def refused(src, dst, **k):
            if os.path.basename(dst) == 'current':
                raise held(dst)
            return replace(src, dst, **k)
        dm = self.dm(S.legacy)

        def create(repo, images, joints):
            self.recorded(self.P.live_dir(self.path))
            return F._OpenedDataset()
        dm._create_dataset = create
        with mock.patch.object(os, 'replace', refused):
            self.assertTrue(self.check(dm), dm._last_warning_message)
        name = self.P.live_dir(self.path).name
        self.assertFalse((self.path / 'current').exists())
        self.H.recover(self.path)
        self.assertEqual((self.P.live_dir(self.path).name, self.P.read_layout(self.path).pointed), (name, True))

    def test_an_incomplete_copy_is_made_anew_and_nothing_else_goes(self):
        """A Start whose stamp failed left ``meta/`` alone. A copy from another PC beside it stays, and the first Start
        then failed with „Prüfe die Internetverbindung“."""
        self.edited(G7)
        for top in ('data', 'videos'):
            S.shutil.rmtree(self.path / G2 / top)
        dm = self.dm(S.legacy)
        self.assertTrue(self.check(dm), dm._last_warning_message)
        self.assertEqual(self.files(), ['current'] + [n for n in self.files() if n.startswith(f'{G7}/')])
        self.assertEqual((self.created, self.opened), ([], [('__init__', G7), ('resume', G7)]),
                         'the whole copy beside it is the dataset now, at once and not from the second Start on')

    def test_what_an_earlier_edit_left_goes_before_the_session(self):
        self.edited(G1)
        self.P.mark_path(self.path, G1).touch()
        self.P.mark_path(self.path, G3).touch()
        self.recorded(self.path / G3)
        self.assertEqual(self.start(), (True, ''))
        self.assertEqual(sorted(os.listdir(self.path)), ['current', G2])

    def test_a_start_leaves_a_split_that_died_to_the_node(self):
        """Its new dataset is whole and on the page, and may be the one that is recorded into next."""
        self.edited()
        part = self.path.with_name('omx_f_teil')
        self.recorded(part / G1, episodes=1)
        self.H.point_to(part, G1)
        sync = S.MOD.dataset_sync
        sync.write_json_atomic(sync.journal_path(self.path), {
            'op': 'split', 'path': str(self.path), 'new': str(part), 'was': sync.meta_digest(self.path / G2),
            'part': sync.meta_digest(part / G1)})
        self.assertEqual(self.start(), (True, ''))
        self.assertEqual(self.opened, [('__init__', G2), ('resume', G2)])
        self.assertEqual(sorted(os.listdir(part)), ['current', G1])
        self.assertTrue(sync.journal_path(self.path).exists())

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
        engine = types.SimpleNamespace(integrity=raises, SurgeryError=type('SurgeryError', (RuntimeError,), {}))
        with self.subTest('judged after a hard end'), mock.patch.dict(sys.modules, {ENGINE + 'v3_surgery': engine}):
            self.assertEqual(self.start(), (False, busy))
        self.assertTrue(S.MOD.dataset_sync.session_marker_path(self.path).exists())

    def test_a_stamp_nobody_can_read_lets_no_other_session_in(self):
        """A ``phase`` session was recorded into a ``grid`` dataset: two rules in one dataset, for good."""
        self.edited()
        S.MOD.record_rule.write_stamp(self.path / G2, 'grid')
        lstat = os.lstat
        for stamp in ('edubotics_record_rule.json', 'edubotics_scene_camera.json'):
            real = os.open

            def shut(path, *a, _stamp=stamp, _real=real, **k):
                if str(path).endswith(_stamp):
                    raise held(path)
                return _real(path, *a, **k)
            if stamp.startswith('edubotics_scene'):
                (self.path / G2 / S.STAMP).write_bytes(S.TOWER_STAMP)
            self.assertTrue(lstat(self.path / G2 / 'meta' / stamp))
            with self.subTest(stamp), mock.patch.object(os, 'open', shut):
                self.assertEqual(self.start(_record_rule='phase'),
                                 (False, S.MOD._daten_texts().DATASET_FILE_BUSY_DE))
        self.assertEqual(self.opened, [])

    def test_a_framing_nobody_can_read_lets_no_other_window_in(self):
        """The camera was read, and then a scanner took the stamp: its window is not „unknown“, which refuses nothing."""
        self.edited()
        (self.path / G2 / S.STAMP).write_bytes(S.tower_stamp(S.OLD_W))
        real, reads = os.open, []

        def shut(path, *a, **k):
            if str(path).endswith('edubotics_scene_camera.json'):
                reads.append(path)
                if len(reads) > 1:
                    raise held(path)
            return real(path, *a, **k)
        with mock.patch.object(os, 'open', shut):
            self.assertEqual(self.start(S.tower_at(S.NEW_W)), (False, S.MOD._daten_texts().DATASET_FILE_BUSY_DE))
        self.assertGreater(len(reads), 1)
        self.assertEqual(self.opened, [])

    def test_a_start_waits_for_a_scanner_that_is_gone_in_a_moment(self):
        self.edited()
        for what, target in (('the encoder settings', (S.MOD.record_profiles, 'dataset_encoder')),
                             ('read to resume', (S.CountingWrapper, '__init__')), ('opened to write', (S.CountingWrapper, 'resume'))):
            owner, name = target
            real, refusals = getattr(owner, name), [held('info.json')] * 2

            def scanned(*a, _real=real, _refusals=refusals, **k):
                if _refusals:
                    raise _refusals.pop()
                return _real(*a, **k)
            with self.subTest(what), mock.patch.object(self.P.platform_compat, 'REPLACE_RETRY_S', 5.0), \
                    mock.patch.object(owner, name, scanned):
                self.assertEqual(self.start(), (True, ''))
                self.assertEqual(refusals, [])

    def test_a_held_record_is_no_missing_internet(self):
        """Beside the hub's answers: the page said „ohne Internet“ and the session went on over a copy nobody had
        compared. A school that really has no internet still records."""
        self.edited()
        busy = S.MOD._daten_texts().DATASET_FILE_BUSY_DE
        view = {'state': 'present', 'head': 'h' * 40, 'trees': {'data': 't'}, 'complete': True, 'files': dict}

        def ask(own_record=None, decide=None, hub_view=None):
            def raises(error):
                def do(*a, **k):
                    raise error
                return do
            with mock.patch.object(S.MOD.hf_token_store, 'hub_api',
                                   lambda: types.SimpleNamespace(whoami=lambda: {'name': 'maxmuster'})), \
                    mock.patch.object(self.H, 'hub_view', raises(hub_view) if hub_view else lambda *a, **k: view), \
                    mock.patch.object(S.MOD.dataset_sync, 'own_record', raises(own_record) if own_record else lambda *a: {}), \
                    mock.patch.object(S.MOD.dataset_sync, 'decide', raises(decide) if decide else lambda *a: ('current', None, None)):
                dm = self.dm(S.legacy)
                dm._task_info.push_to_hub = True
                return self.check(dm), dm._last_warning_message
        self.assertEqual(ask(own_record=held('record')), (False, busy))
        self.assertEqual(ask(decide=held('file-000.parquet')), (False, busy))
        self.assertEqual(ask(), (True, ''))
        for network in (ConnectionResetError(errno.ECONNRESET, 'reset'), TimeoutError(), OSError(errno.ENETUNREACH, 'no net')):
            started, said = ask(hub_view=network)
            self.assertTrue(started, network)
            self.assertNotEqual(said, busy)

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

    def test_an_upload_that_met_a_held_file_says_so(self):
        """It said that Hugging Face was the cause, or nothing at all."""
        self.edited()
        for error, said in ((held('file-000.mp4'), S.MOD._daten_texts().DATASET_FILE_BUSY_DE),
                            (OSError(errno.ENOSPC, 'full'), None)):
            def upload(*a, _error=error, **k):
                raise _error
            with self.subTest(error), mock.patch.object(self.H, 'upload', upload):
                self.assertFalse(S.MOD.DataManager.upload_huggingface_repo(S.REPO, 'dataset', str(self.path)))
                reason = S.MOD.DataManager._last_hf_failure_reason_de
                self.assertEqual(reason == S.MOD._daten_texts().DATASET_FILE_BUSY_DE, said is not None, reason)

    def test_the_session_is_named_as_the_disk_spells_the_dataset(self):
        """„würfel in die schale“ goes on in „Wuerfel-in-die-Schale“ where the disk says they are one."""
        self.edited()
        if not (self.path.parent / self.path.name.upper()).exists():
            self.skipTest('this disk tells upper from lower case')
        task = F._TaskInfo(push=False)
        task.task_name, task.user_id = S.NAME.upper(), 'MaxMuster'
        dm = S.MOD.DataManager(self.base, 'omx_f', task)
        self.assertEqual((dm._save_repo_name, dm._save_path), (S.REPO, self.path))


class AHeldFileInASession(F._FsmTestCase):
    """A scanner reads the dataset's fresh ``info.json`` for 0.3 s: the session ended after episode 1 of 3. The step
    that meets it returns and the next tick tries again: no step waits, so no command does either."""

    def setUp(self):
        self.dm, self.uploads, self.chain = E.make(n=3, reset=1)
        self.platform = F.MOD.dataset_paths.platform_compat
        for name, value in (('DATASET_GENERATIONS', True), ('time', types.SimpleNamespace(
                monotonic=lambda: F._Clock.t, sleep=lambda s: self.fail('a record step waited')))):
            patch = mock.patch.object(self.platform, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.held_until = self.tries = 0
        reopen = E._Dataset.reopen

        def held_reopen(dataset):
            self.tries += 1
            if self.held_until and F._Clock.t < self.held_until:
                raise held('meta/info.json')
            return reopen(dataset)
        patch = mock.patch.object(E._Dataset, 'reopen', held_reopen)
        patch.start()
        self.addCleanup(patch.stop)

    def first_episode_saved(self, held_for):
        self.assertTrue(F.run_until(self.dm, 'save'))
        self.held_until = F._Clock.t + held_for

    def test_a_file_held_at_a_checkpoint_costs_a_moment_and_never_the_session(self):
        self.first_episode_saved(0.3)
        self.assertTrue(E.run_to_end(self.dm))
        self.assertEqual((self.dm._record_episode_count, self.dm._last_warning_message, len(self.uploads)), (3, '', 1))
        self.assertGreater(self.tries, 5)
        self.assertEqual([d.committed for d in self.chain], [1, 1, 1], 'every take is in the dataset that was opened for it')
        self.assertEqual(E.kinds(self.chain).count('finalize'), 3, 'closed once per episode')

    def test_no_take_begins_before_the_dataset_is_open_again(self):
        self.first_episode_saved(20.0)
        for _ in range(590):
            self.assertFalse(F.tick(self.dm))
            self.assertNotEqual(self.dm.get_status(), 'run')
        self.assertEqual((len(self.chain), self.chain[0].finalized), (1, True))
        self.assertTrue(F.run_until(self.dm, 'run'))
        self.assertEqual(len(self.chain), 2)

    def test_a_file_held_for_good_ends_the_session(self):
        self.first_episode_saved(1e9)
        began = F._Clock.t
        self.assertTrue(E.run_to_end(self.dm, limit=9000))
        self.assertGreater(F._Clock.t - began, 59.0)
        self.assertEqual(self.dm._record_episode_count, 1)
        self.assertEqual(self.dm._last_warning_message, F.MOD.record_texts_de.FINALIZE_FAILED_DE)

    def test_finish_is_taken_while_the_file_is_held(self):
        self.first_episode_saved(1e9)
        for _ in range(30):
            F.tick(self.dm)
        self.assertTrue(self.dm.request_end('finish'))
        for _ in range(5):
            if F.tick(self.dm):
                break
        else:
            self.fail('the session did not end')
        self.assertEqual((self.dm._record_episode_count, self.dm._last_warning_message), (1, ''))

    def test_the_collisions_resync_leaves_it_to_the_next_step(self):
        """It runs in the group of /task/command: one try, and the session goes on."""
        self.first_episode_saved(1e9)
        while not self.tries:
            F.tick(self.dm)
        self.dm.cancel_pending_discard()
        self.assertEqual((self.dm.get_status(), self.dm._last_warning_message), ('reset', ''))
        self.held_until = 0
        self.assertTrue(E.run_to_end(self.dm))
        self.assertEqual(self.dm._record_episode_count, 3)

    def test_an_end_that_has_no_later_step_ends_all_the_same(self):
        """A forced collision recovery drives the end itself, the record timer is stopped: „try again next step“
        would leave the dataset open for ever, and the monitor would call the session ended."""
        free = self.platform.free_to_write
        for waiting_for in ('the checkpoint', 'the save'):
            with self.subTest(waiting_for):
                self.dm, self.uploads, self.chain = E.make(n=3, reset=1)
                self.held_until, self.tries = 0, 0
                if waiting_for == 'the checkpoint':
                    self.first_episode_saved(1e9)
                    while not self.tries:
                        F.tick(self.dm)
                    saved = 1
                else:
                    self.assertTrue(F.run_until(self.dm, 'save'))
                    self.platform.free_to_write = mock.Mock(side_effect=held('info.json'))
                    self.addCleanup(setattr, self.platform, 'free_to_write', free)
                    F.ticks(self.dm, 5)
                    self.dm.request_collision_discard()
                    saved = 0
                self.assertTrue(self.dm.end_session_now())
                self.assertEqual((self.dm._record_episode_count, self.chain[-1].finalized), (saved, True))

    def test_a_save_begins_once_lerobot_may_write_its_small_files(self):
        """It rewrites info.json in the middle of a save: refused there, the take is half in the dataset."""
        asked, real = [], self.platform.free_to_write

        def free(path):
            asked.append(path.name)
            if F._Clock.t < self.held_until:
                raise held(path)
        self.assertTrue(callable(real))
        with mock.patch.object(self.platform, 'free_to_write', free):
            self.assertTrue(F.run_until(self.dm, 'save'))
            self.held_until = F._Clock.t + 2.0
            F.ticks(self.dm, 55)
            self.assertEqual((self.chain[-1].committed, self.dm.get_status()), (0, 'save'))
            self.held_until = 0
            self.assertTrue(E.run_to_end(self.dm))
        self.assertEqual(self.dm._record_episode_count, 3)
        self.assertEqual(set(asked), {'info.json', 'stats.json', 'tasks.parquet'})


if __name__ == '__main__':
    unittest.main()
