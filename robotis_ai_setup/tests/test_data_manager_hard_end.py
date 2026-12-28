#!/usr/bin/env python3
"""F1 (2026-12-11, review D-1/D-2/D-3): a recording survives a hard end.

LeRobot 0.5.1 writes ``info.json``/``stats.json`` at every saved episode but
the footers of its data and episode parquet files only when they are closed,
so a hard end (power cut, ``wsl --shutdown``, an OOM kill, SIGKILL) in a
RESUMED session left a dataset nobody could load — the earlier, cleanly
finalized sessions included. The recorder now checkpoints every committed
episode it keeps recording after: LeRobot's public ``finalize()``, then the
wrapper's ``reopen()`` (LeRobot's public ``resume()`` with the session's own
write settings). The real writer's proof is ``.github/scripts/record_fsm_smoke.py``
(``hard_kill_after_resume``); here the state machine with the record-FSM test's
fake writer and clock:

* a checkpoint after every committed episode the session continues after, in
  the save-completion step (no frame there), never after the last one (the
  finish finalizes it) and never as a „finished" dataset for the shutdown path;
* the collision's count in the save window (Q7) never checkpoints inside the
  trip; the next record step (or the resync's cancel) does, before any frame,
  re-stamping a run that „Jetzt starten" opened meanwhile;
* an ending session (FINISH, STOP, an error stop, the shutdown) never reopens;
* a reopen that fails ends the session like „Beenden" with its German sentence,
  a finalize that fails ends it with the finalize failure (no upload; what is
  taken back then: test_data_manager_failed_save.py);
* the Start (D-2, D-3): a crash marker is judged by the Daten integrity gate —
  intact: the encoder's temp folders and the marker go and the dataset resumes;
  broken: a sentence that names the interruption and the Daten tab, nothing
  opened; a resume that raises says the dataset cannot be opened.

``data_manager`` is loaded by path with the record-FSM test's stubs (A18).
"""

import io
import os
import json
import pathlib
import shutil
import tempfile
import types
import unittest
from unittest import mock

from timeout_guard import BoundedTestCase  # V1-3: a hang fails within the limit

import test_data_manager_d14 as D
import test_data_manager_record_fsm as F

FSM = None          # the record-FSM test's module copy (its _Clock is the time)
START = None        # a fresh copy with the real time (the Start path sleeps)


def setUpModule():
    global FSM, START
    FSM = F._ensure_loaded()
    START = F._load_data_manager_module()
    START.DataManager._rig_hf_namespaces = classmethod(lambda cls: None)


class _Dataset(F._FakeDataset):
    """The fake writer plus the two calls a checkpoint makes: finalize() and the
    wrapper's reopen(), which returns the NEXT object of the same dataset (all
    objects of a session share ``chain`` and one event timeline)."""

    def __init__(self, chain, events=None, reopen_cost_s=0.0):
        super().__init__()
        self.chain = chain
        chain.append(self)
        if events is not None:
            self.events = events
        self.reopen_raises = False
        self.reopen_cost_s = reopen_cost_s
        self.robot_type = None
        self.image_writer = []

    def add_frame_without_write_image(self, frame, task):
        assert not self.finalized, 'a frame was added to a finalized dataset object'
        super().add_frame_without_write_image(frame, task)

    add_frame = add_frame_without_write_image

    def save_episode(self):
        self.save_episode_without_write_image()

    def finalize(self):
        self.events.append(('finalize', F._TICK_NO[0]))
        super().finalize()

    def reopen(self):
        assert self.finalized, 'reopen() before finalize()'
        self.events.append(('reopen', F._TICK_NO[0]))
        if self.reopen_raises:
            raise self.reopen_raises if isinstance(self.reopen_raises, Exception) else RuntimeError('meta/episodes unreadable')
        F._Clock.t += self.reopen_cost_s
        return _Dataset(self.chain, self.events, self.reopen_cost_s)

    def set_robot_type(self, robot_type):
        self.robot_type = robot_type

    def start_image_writer(self, num_processes=0, num_threads=4):
        self.image_writer.append((num_processes, num_threads))


def make(**kw):
    dm, uploads = F.make(**kw)
    chain = []
    dm._lerobot_dataset = _Dataset(chain)
    dm._session_marker_enabled = True
    return dm, uploads, chain


def run_to_end(dm, limit=4000):
    for _ in range(limit):
        if F.tick(dm):
            return True
    return False


def latched_save(dm):
    """Run to the tick after save() committed the episode (_on_saving latched)."""
    assert F.run_until(dm, 'save')
    F.tick(dm)
    assert dm._on_saving and dm.get_status() == 'save'


def kinds(chain):
    return [e[0] for e in chain[0].events if e[0] in ('save', 'finalize', 'reopen')]


class CheckpointAfterEveryEpisode(F._FsmTestCase):

    def test_every_episode_the_session_continues_after_is_checkpointed(self):
        dm, uploads, chain = make(n=3)
        self.assertTrue(run_to_end(dm))
        # two checkpoints (after episodes 1 and 2), the last episode is finalized
        # by the finish, never reopened
        self.assertEqual(kinds(chain), ['save', 'finalize', 'reopen', 'save', 'finalize', 'reopen',
                                        'save', 'finalize'])
        self.assertEqual(len(chain), 3)
        self.assertEqual([d.committed for d in chain], [1, 1, 1])
        self.assertTrue(all(d.finalized for d in chain))
        self.assertIs(dm._lerobot_dataset, chain[-1])
        self.assertEqual(dm._record_episode_count, 3)
        self.assertEqual(len(uploads), 1)

    def test_the_checkpoint_lands_in_the_save_completion_step(self):
        # In the step that counts the episode (no frame there), so a hard end
        # one tick later already finds the episode durable on disk.
        dm, _, chain = make(n=3)
        latched_save(dm)
        self.assertEqual(len(chain), 1)
        F.tick(dm)                                   # the save completes: counted + checkpoint
        self.assertEqual(dm._record_episode_count, 1)
        self.assertEqual(dm.get_status(), 'reset')
        self.assertEqual(len(chain), 2)
        self.assertTrue(chain[0].finalized)
        self.assertIs(dm._lerobot_dataset, chain[1])
        self.assertEqual(chain[1].committed, 0)

    def test_a_single_episode_session_is_never_reopened(self):
        dm, uploads, chain = make(n=1)
        self.assertTrue(run_to_end(dm))
        self.assertEqual(kinds(chain), ['save', 'finalize'])
        self.assertEqual(len(uploads), 1)

    def test_the_reopened_dataset_is_prepared_like_the_starts(self):
        # The image writer (non-optimized save mode) and the robot type the
        # Start gives its dataset, again on every reopened object.
        for optimized, writers in ((True, []), (False, [(1, 1)])):
            with self.subTest(optimized=optimized):
                dm, _, chain = make(n=2)
                dm._task_info.use_optimized_save_mode = optimized
                latched_save(dm)
                F.tick(dm)
                self.assertEqual(chain[1].image_writer, writers)
                self.assertEqual(chain[1].robot_type, 'omx_f')

    def test_a_checkpoint_is_no_finished_dataset_for_the_shutdown(self):
        # end_for_shutdown leaves a session alone whose dataset it believes
        # finalized for good; a checkpoint's finalize is not that.
        dm, uploads, chain = make(n=3)
        latched_save(dm)
        F.tick(dm)
        self.assertTrue(F.run_until(dm, 'run'))
        F.ticks(dm, 5)
        self.assertFalse(dm._dataset_finalized)
        self.assertEqual(dm.end_for_shutdown(), FSM.DataManager.SHUTDOWN_FINALIZED)
        self.assertTrue(chain[1].finalized)
        self.assertEqual(uploads, [])
        self.assertEqual(sum(d.committed for d in chain), 1)


class TheCollisionsCountChecksPointsLater(F._FsmTestCase):
    """Q7: a collision between save()'s commit and the count counts the episode
    in the trip's own call (request_collision_discard → re_record). The trip
    never waits for a checkpoint; the next record step does it."""

    def _collided(self, n=3):
        dm, uploads, chain = make(n=n)
        latched_save(dm)
        self.assertTrue(dm.request_collision_discard())        # lock free: applied now
        self.assertEqual(dm._record_episode_count, 1)
        return dm, uploads, chain

    def test_never_inside_the_trip_then_at_the_next_record_step(self):
        dm, _, chain = self._collided()
        self.assertEqual(dm.get_status(), 'reset')
        self.assertEqual(len(chain), 1, 'no checkpoint inside the collision trip')
        self.assertFalse(chain[0].finalized)
        F.tick(dm)
        self.assertEqual(len(chain), 2)
        self.assertTrue(chain[0].finalized)
        self.assertIs(dm._lerobot_dataset, chain[1])

    def test_the_resyncs_cancel_runs_it_while_the_arm_is_still_frozen(self):
        dm, _, chain = self._collided()
        dm.cancel_pending_discard()                  # collision_monitor._on_resync_complete
        self.assertEqual(len(chain), 2)
        F.tick(dm)
        self.assertEqual(len(chain), 2, 'checkpointed once')

    def test_a_take_jetzt_starten_opened_meanwhile_starts_after_it(self):
        dm, _, chain = self._collided()
        for d in chain:
            d.reopen_cost_s = 0.2
        self.assertEqual(dm.record_early_save(), 'run')
        opened_at = dm.run_entered_mono
        F.tick(dm)                                   # checkpoint first, then the take's frame
        self.assertEqual(len(chain), 2)
        self.assertGreaterEqual(dm.run_entered_mono, opened_at + 0.2)
        self.assertEqual(chain[1].committed + chain[1]._buf['size'], 1)

    def test_the_last_episode_finishes_instead(self):
        dm, uploads, chain = self._collided(n=1)
        self.assertEqual(dm.get_status(), 'finish')
        self.assertTrue(run_to_end(dm))
        self.assertEqual(len(chain), 1)
        self.assertEqual(len(uploads), 1)

    def test_an_ending_session_never_reopens(self):
        for end in ('finish', 'stop', 'error', 'shutdown'):
            with self.subTest(end=end):
                dm, uploads, chain = self._collided()
                if end == 'finish':
                    dm.record_finish()
                    self.assertTrue(run_to_end(dm))
                elif end == 'stop':
                    dm.record_stop()
                    self.assertTrue(run_to_end(dm))
                elif end == 'error':
                    self.assertTrue(dm.end_after_error())
                else:
                    self.assertEqual(dm.end_for_shutdown(), FSM.DataManager.SHUTDOWN_FINALIZED)
                self.assertEqual(len(chain), 1, end)
                self.assertNotIn('reopen', kinds(chain), end)
                self.assertTrue(chain[0].finalized, end)
                self.assertEqual(len(uploads), 1 if end in ('finish', 'stop') else 0, end)


class AFailedCheckpointEndsTheSession(F._FsmTestCase):

    def _warnings_until_done(self, dm):
        seen = []
        for _ in range(400):
            done = F.tick(dm)
            error = dm.get_current_record_status().error
            if error:
                seen.append(error)
            if done:
                return True, seen
        return False, seen

    def test_a_reopen_that_fails_ends_the_session_and_leaves_the_marker(self):
        # Until 2026-12-23 the episodes were uploaded and the marker removed,
        # though LeRobot had just failed to open the dataset.
        dm, uploads, chain = make(n=3)
        chain[0].reopen_raises = True
        latched_save(dm)
        done, seen = self._warnings_until_done(dm)
        self.assertTrue(done)
        self.assertIn(f'[WARNUNG] {FSM.record_texts_de.FINALIZE_FAILED_DE}', seen)
        self.assertEqual(len(chain), 1)
        self.assertEqual(dm._record_episode_count, 1)
        self.assertEqual(chain[0].committed, 1)
        self.assertEqual(uploads, [])
        self.assertTrue(dm._session_marker_path().exists())

    def test_the_log_names_the_file_that_could_not_be_opened(self):
        # Windows' „too long“ alone took a day to read: which path, and how long, is the answer.
        path = 'c' * 300
        for error, says in ((FileNotFoundError(2, 'too long.', path), f"'{path}' (300 characters), winerror"),
                            (RuntimeError('unreadable'), "failed (RuntimeError('unreadable'));")):
            dm, _uploads, chain = make(n=3)
            chain[0].reopen_raises = error
            latched_save(dm)
            with mock.patch('sys.stderr', new_callable=io.StringIO) as log:
                self._warnings_until_done(dm)
            self.assertIn(says, next(line for line in log.getvalue().splitlines() if 'reopen failed' in line))

    def test_a_finalize_that_fails_once_is_not_believed_the_second_time(self):
        # The verifier's probe (fix round 1, m2): the checkpoint's finalize
        # fails on a full disk and the finish's returns, as pyarrow's second
        # close() does without the footer (2026-12-23). The session ends after
        # episode 1 of 3 and must say why; here nobody noted what the dataset
        # held, so nothing can be taken back (test_data_manager_failed_save.py)
        # and the crash marker offers „Reparieren“.
        dm, uploads, chain = make(n=3)
        ds = chain[0]
        real = ds.finalize
        calls = []

        def once():
            calls.append(1)
            if len(calls) == 1:
                ds.events.append(('finalize', F._TICK_NO[0]))
                raise OSError(28, 'No space left on device')
            return real()
        ds.finalize = once
        latched_save(dm)
        done, seen = self._warnings_until_done(dm)
        self.assertTrue(done)
        self.assertIn(f'[WARNUNG] {FSM.record_texts_de.FINALIZE_FAILED_DE}', seen)
        self.assertEqual(uploads, [])
        self.assertTrue(dm._session_marker_path().exists())

    def test_a_finalize_that_fails_ends_it_without_an_upload(self):
        dm, uploads, chain = make(n=3)
        chain[0].finalize_raises = True
        latched_save(dm)
        done, seen = self._warnings_until_done(dm)
        self.assertTrue(done)
        self.assertNotIn('reopen', kinds(chain))
        self.assertEqual(uploads, [])
        self.assertEqual(dm._upload_blocked_reason_de, FSM.record_texts_de.FINALIZE_FAILED_DE)
        self.assertTrue(dm._session_marker_path().exists(), 'the crash marker stays (F3)')


STREAMING_MP4 = 'observation.images.scene_streaming.mp4'


class _StartCase(BoundedTestCase):
    """The Start of a dataset that already exists on the robot (no hub: upload
    off unless a test turns it on with the D14 fake hub)."""

    def setUp(self):
        saved = (START.hf_token_store.hub_api, START.LeRobotDatasetWrapper, START._resume_compatibility_check)
        self.addCleanup(self._restore, saved)
        self.hub = D.FakeHub()
        START.hf_token_store.hub_api = self.hub
        self.opened = []
        self.opened_dataset = F._OpenedDataset()
        self.open_raises = None

        def opener(repo, root):
            if self.open_raises is not None:
                raise self.open_raises
            self.opened.append(repo)
            return self.opened_dataset
        START.LeRobotDatasetWrapper = F.wrapper_stub(opener)
        START._resume_compatibility_check = lambda *a, **k: None
        self.root = pathlib.Path(tempfile.mkdtemp(prefix='dm_hard_end_'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.dm = START.DataManager(self.root, 'omx_f', F._TaskInfo(push=False),
                                    upload_callback=lambda *a: None)
        self.judged = []
        self.intact = True
        self.dm._dataset_intact = lambda root: self.judged.append(pathlib.Path(root)) or self.intact
        self.path = self.dm._save_path
        D.write_tree(self.path, D.SESSION1)
        (self.path / 'meta' / 'info.json').write_text(json.dumps({
            'codebase_version': 'v3.0', 'fps': 30, 'total_episodes': 3, 'features': {'action': {'dtype': 'float32'}},
            'data_path': 'data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet'}), encoding='utf-8')
        self.marker = pathlib.Path(f'{self.path}.session.json')
        self.name = self.dm._task_info.task_name

    @staticmethod
    def _restore(saved):
        START.hf_token_store.hub_api, START.LeRobotDatasetWrapper, START._resume_compatibility_check = saved

    def check(self):
        return self.dm.check_lerobot_dataset({'scene': F._Img()}, ['j1'])

    def crash_marker(self):
        self.marker.write_text('{"episodes_saved": 2}', encoding='utf-8')

    def stray(self, name, files=(STREAMING_MP4,)):
        d = self.path / name
        d.mkdir()
        for f in files:
            (d / f).write_bytes(b'\x00' * 64)
        return d

    def texts(self):
        return START.record_texts_de


class TheStartJudgesACrashMarker(_StartCase):

    def test_an_intact_dataset_loses_its_marker_and_temp_folders_and_resumes(self):
        self.crash_marker()
        tmp = self.stray('tmpab12cd_9')
        self.assertTrue(self.check())
        self.assertEqual(self.judged, [self.path])
        self.assertEqual(self.opened, [self.dm._save_repo_name])
        self.assertFalse(self.marker.exists())
        self.assertFalse(tmp.exists())

    def test_a_broken_dataset_is_refused_with_the_interruption_and_the_daten_tab(self):
        self.crash_marker()
        self.intact = False
        digest = START.dataset_sync.meta_digest(self.path)
        self.assertFalse(self.check())
        sentence = self.texts().dataset_interrupted_de(self.name)
        self.assertEqual(self.dm._last_warning_message, sentence)
        self.assertIn('Tab Daten', sentence)
        self.assertIn('„Reparieren“', sentence)
        self.assertNotIn('Internetverbindung', sentence)
        self.assertEqual(self.opened, [])
        self.assertIsNone(self.dm._lerobot_dataset)
        self.assertTrue(self.marker.exists(), 'the Start never repairs; Daten does')
        self.assertEqual(START.dataset_sync.meta_digest(self.path), digest)

    def test_the_note_of_the_dead_session_decides_before_the_gate(self):
        """The gate would judge this PC and every old take too. An episode the hard end cost is named once."""
        journal, texts = START.save_journal, self.texts()
        for settled, goes_on, said in (
                (journal.WHOLE, True, ''), (journal.KEPT, True, ''), (journal.UNDONE, True, texts.last_episode_lost_de(self.name)),
                (journal.UNFIT, False, texts.dataset_interrupted_de(self.name))):
            with self.subTest(settled=settled), mock.patch.object(journal, 'settle', lambda dataset: settled):
                self.crash_marker()
                self.dm._last_warning_message = self.dm._start_notice_de = ''
                self.dm._lerobot_dataset, self.opened[:] = None, []
                self.assertEqual(self.check(), goes_on)
                self.assertEqual(self.dm._last_warning_message, said)
                self.assertEqual((self.judged, len(self.opened), self.marker.exists()), ([], int(goes_on), not goes_on))

    def test_an_episode_the_start_took_back_is_named_though_the_start_is_then_refused(self):
        """Its marker is gone, so no later boot or Start would name it. The refusal comes first, as the page knows it."""
        texts, UNDONE = self.texts(), START.save_journal.UNDONE
        lost = texts.last_episode_lost_de(self.name)
        self.dm._resume_is_compatible = lambda *a: setattr(self.dm, '_last_warning_message', 'andere Kamera.') or False

        def start():
            self.crash_marker()
            self.dm._last_warning_message, self.dm._lerobot_dataset = '', None
            with mock.patch.object(START.save_journal, 'settle', lambda dataset: UNDONE):
                started = self.check()
            self.assertFalse(self.marker.exists())
            return started, self.dm._last_warning_message
        self.assertEqual(start(), (False, 'andere Kamera. ' + lost))
        self.dm._resume_is_compatible = lambda *a: setattr(self.dm, '_last_warning_message', '') or False
        self.assertEqual(start(), (False, texts.DATASET_NOT_OPENED_DE + ' ' + lost))         # one without a sentence of its own
        self.dm._resume_is_compatible = lambda *a: True
        self.dm._task_info.push_to_hub = True                       # and a session that runs without upload says both
        self.dm._resume_against_hub = lambda *a: self.dm._upload_off('no_token', None, 'lena/x') or True
        self.assertEqual(start(), (True, texts.UPLOAD_OFF_NO_TOKEN_DE + ' ' + lost))
        self.dm._last_warning_message = ''
        self.assertEqual((self.check(), self.dm._last_warning_message), (True, ''), 'named once')

    def test_a_dataset_nobody_could_check_is_not_called_interrupted(self):
        # LeRobot's own cache has no room or no path here: „Reparieren“ would
        # not get further either (2026-12-23). When nobody knows what it is, it is
        # offered: it proves every episode before it replaces anything.
        for pcs, sentence in ((True, self.texts().dataset_not_now_de), (False, self.texts().dataset_damaged_de)):
            self.crash_marker()
            not_checked = type('NotChecked', (Exception,), {'pcs': pcs})('no room')

            def judge(root, error=not_checked):
                raise error
            self.dm._dataset_intact = judge
            self.assertFalse(self.check())
            self.assertEqual(self.dm._last_warning_message, sentence(self.name))
            self.assertEqual('„Reparieren“' in self.dm._last_warning_message, not pcs)
            self.assertEqual(self.opened, [])
            self.assertTrue(self.marker.exists())

    def test_only_a_verdict_makes_a_dataset_broken(self):
        engine = START._sibling('data_editor_v3')._load_sibling('data_processing', 'v3_surgery')
        for error, broken in ((engine.SurgeryError('broken'), True), (engine.NotChecked(OSError(28, 'no room')), False),
                              (MemoryError(), False), (PermissionError(13, 'held'), False)):
            with mock.patch.object(START, '_sibling', lambda name: types.SimpleNamespace(
                    SurgeryError=engine.SurgeryError, integrity=lambda root: (_ for _ in ()).throw(error))):
                if broken:
                    self.assertIs(START.DataManager._dataset_intact(self.path), False)
                else:
                    with self.assertRaises(type(error)):
                        START.DataManager._dataset_intact(self.path)

    def test_a_broken_dataset_is_refused_before_the_hub_is_asked(self):
        self.dm._task_info.push_to_hub = True
        self.crash_marker()
        self.intact = False
        self.assertFalse(self.check())
        self.assertEqual(self.dm._last_warning_message, self.texts().dataset_interrupted_de(self.name))
        self.assertEqual(self.hub.calls, [])

    def test_without_a_marker_nothing_is_judged(self):
        self.assertTrue(self.check())
        self.assertEqual(self.judged, [])
        self.assertEqual(self.opened, [self.dm._save_repo_name])

    def test_a_resume_that_raises_names_the_dataset_that_cannot_be_opened(self):
        """And what the student can do: „Reparieren“ is offered for it, unless it is known to be this PC."""
        engine, sibling = START._sibling('v3_surgery'), START._sibling
        for error, loads_here, sentence in (
                (RuntimeError('An error occurred while generating the dataset'), True, self.texts().dataset_damaged_de),
                (RuntimeError('An error occurred while generating the dataset'), False, self.texts().dataset_not_now_de),
                (OSError(28, 'No space left on device'), True, self.texts().dataset_not_now_de)):
            self.open_raises = error
            with mock.patch.object(engine, '_loads_here', lambda: loads_here), \
                    mock.patch.object(START, '_sibling', lambda name: engine if name == 'v3_surgery' else sibling(name)):
                self.assertFalse(self.check())
            said = self.dm._last_warning_message
            self.assertEqual(said, sentence(self.name))
            self.assertIn('Tab Daten', said)
            self.assertNotIn('Internetverbindung', said)
            record = START.dataset_sync.read_record(self.path) or {}
            self.assertEqual(START.dataset_sync.is_damaged(record, START.dataset_sync.meta_digest(self.path)),
                             '„Reparieren“' in said)
            START.dataset_sync.update_record(self.path, START.dataset_sync.folder_id(self.path), damaged=None)
            self.assertFalse(self.marker.exists(), 'no session died here')

    def test_a_dataset_that_does_not_hold_what_it_counts_is_not_recorded_on(self):
        """An old fault's: LeRobot opens it and records on, and then nothing repairs it, both lessons are gone."""
        for episodes, counted, with_rows in ((2, 1, 1), (1, 2, 2), (1, 1, 2), (1, 1, 0)):
            self.opened_dataset = F._OpenedDataset(episodes=episodes, counted=counted, with_rows=with_rows)
            self.assertFalse(self.check())
            self.assertEqual(self.dm._last_warning_message, self.texts().dataset_damaged_de(self.name))
            self.assertIsNone(self.dm._lerobot_dataset)
            self.assertTrue(START.dataset_sync.is_damaged(
                START.dataset_sync.read_record(self.path), START.dataset_sync.meta_digest(self.path)))


    def test_a_dataset_of_another_format_is_not_sent_to_the_repair(self):
        """Its card has no „Reparieren“: nothing there would help."""
        info = self.path / 'meta' / 'info.json'
        self.open_raises = RuntimeError('The dataset you requested is in 2.1 format')
        for text in ('{"codebase_version": "v2.1", "total_episodes": 3}',
                     '{"codebase_version": "v3.0", "total_episodes": 3, "data_path": "rows/{episode_index}.parquet"}'):
            info.write_text(text, encoding='utf-8')
            self.assertFalse(self.check())
            self.assertEqual(self.dm._last_warning_message, self.texts().dataset_foreign_de(self.name))
            self.assertNotIn('Reparieren', self.dm._last_warning_message)
            self.assertIsNone(START.dataset_sync.read_record(self.path))

    def test_a_first_save_that_was_taken_back_leaves_a_new_dataset(self):
        """The session died in the first save, and nobody has looked at it since: nothing of it is left, so the Start makes the
        dataset as it makes any new one. It said „beschädigt … Reparieren“, and the second press started."""
        def undone(dataset):
            for part in ('data', 'videos'):
                shutil.rmtree(self.path / part)
            return START.save_journal.UNDONE
        made = []
        self.crash_marker()
        self.dm._create_dataset = lambda *a: made.append(self.path.exists()) or self.opened_dataset
        with mock.patch.object(START.save_journal, 'settle', undone):
            self.assertTrue(self.check())
        self.assertEqual((made, self.opened, self.judged), ([False], [], []))
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.dm._last_warning_message, self.texts().last_episode_lost_de(self.name))


class TheStartSettlesAnEditThatWasCutOff(_StartCase):
    """The boot could not read a split's journal. A lesson on the half that is there was rolled away at the next boot, with
    the episodes just recorded, and nobody said so (T-m2, 2026-12-24)."""

    def setUp(self):
        super().setUp()
        self.bak = pathlib.Path(f'{self.path}.bak_edit')
        self.build = self.path.with_name('omx_f_neu.tmp_edit')
        self.journal = START.dataset_sync.journal_path(self.path)

    def half_a_split(self):
        shutil.copytree(self.path, self.bak)
        shutil.copytree(self.path, self.build)
        (self.path / 'REST').write_text('x')
        START.dataset_sync.write_json_atomic(self.journal, {
            'op': 'split', 'path': str(self.path), 'new': str(self.path.with_name('omx_f_neu')),
            'records': {'path': {'files': START.dataset_sync.files_manifest(self.path)}}})
        engine = START._sibling('data_editor_v3')._load_sibling('data_processing', 'v3_surgery')
        whole = mock.patch.object(engine, 'has_its_files', lambda root: True)       # these trees are no datasets
        whole.start()
        self.addCleanup(whole.stop)

    def test_the_lesson_is_recorded_on_the_whole_dataset(self):
        self.half_a_split()
        self.assertTrue(self.check())
        self.assertEqual(len(self.opened), 1)
        self.assertEqual([p.exists() for p in (self.path / 'REST', self.bak, self.build, self.journal)], [False] * 4)
        self.assertTrue((self.path / 'meta' / 'info.json').is_file())

    def test_while_the_journal_does_not_answer_the_start_is_refused_and_nothing_changes(self):
        self.half_a_split()
        self.dm._task_info.push_to_hub = True
        real = pathlib.Path.read_text

        def no_answer(path, *a, **k):
            if path == self.journal:
                raise OSError(5, 'Input/output error')
            return real(path, *a, **k)
        with mock.patch.object(pathlib.Path, 'read_text', no_answer):
            self.assertFalse(self.check())
        self.assertEqual(self.dm._last_warning_message, self.texts().dataset_not_now_de(self.name))
        self.assertEqual((self.opened, self.hub.calls), ([], []))
        self.assertTrue(all(p.exists() for p in (self.path / 'REST', self.bak, self.build, self.journal)))

    def test_an_old_copy_without_its_dataset_is_the_dataset(self):
        """An edit ended between its two renames. A new dataset under that name, and the next boot had removed the old one."""
        START.dataset_sync.write_json_atomic(START.dataset_sync.record_next_path(self.path), {
            'record': None, 'tmp': '.tmp_edit', 'bak': '.bak_edit'})
        self.path.rename(self.bak)
        self.assertTrue(self.check())
        self.assertTrue((self.path / 'meta' / 'info.json').is_file())
        self.assertFalse(self.bak.exists())


class TheStartRemovesTheEncodersTempFolders(_StartCase):
    """D-3: LeRobot's streaming encoder makes ``tempfile.mkdtemp(dir=<dataset
    root>)`` per camera and take; a hard end leaves them. Only exactly those
    go: a directory ``tmp`` + 8 of mkdtemp's characters directly in the root,
    no symlink, holding nothing but ``*_streaming.mp4`` files (or nothing)."""

    def test_only_the_encoders_folders_go(self):
        gone = [self.stray('tmpab12cd_9'), self.stray('tmp_zz00yy1', files=()),
                self.stray('tmpqrstuvwx', files=(STREAMING_MP4, 'observation.images.gripper_streaming.mp4'))]
        kept = [self.stray('tmpkeep0001', files=(STREAMING_MP4, 'notes.txt')),
                self.stray('tmpShort1'), self.stray('tmpUPPER001'), self.stray('temp1234567')]
        deep = self.stray('tmpdeep0001', files=())
        (deep / 'sub').mkdir()
        (self.path / 'tmpfile0001').write_bytes(b'x')
        target = self.stray('elsewhere')
        os.symlink(target, self.path / 'tmplink0001')
        self.assertTrue(self.check())
        self.assertEqual([d.exists() for d in gone], [False, False, False])
        self.assertEqual([d.exists() for d in kept], [True] * len(kept))
        self.assertTrue(deep.exists())
        self.assertTrue((self.path / 'tmpfile0001').exists())
        self.assertTrue((self.path / 'tmplink0001').is_symlink())
        self.assertTrue((target / STREAMING_MP4).exists())
        for top in ('data', 'meta', 'videos'):
            self.assertTrue((self.path / top).is_dir(), top)

    def test_they_go_at_a_start_without_a_marker_too(self):
        tmp = self.stray('tmpab12cd_9')
        self.assertTrue(self.check())
        self.assertFalse(tmp.exists())

    def test_a_refused_start_touches_nothing(self):
        self.crash_marker()
        self.intact = False
        tmp = self.stray('tmpab12cd_9')
        self.assertFalse(self.check())
        self.assertTrue(tmp.exists())


if __name__ == '__main__':
    unittest.main()
