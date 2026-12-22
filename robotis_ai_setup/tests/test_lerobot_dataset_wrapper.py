#!/usr/bin/env python3
#
# Regression tests for the EduBotics LeRobotDatasetWrapper v0.5.1 bridges.
#
# Context: the v2.5.0 LeRobot v0.2.0 -> v0.5.1 migration moved the in-flight
# episode buffer, the image writer, and the streaming encoder off the dataset
# object and onto the DatasetWriter (self.writer). data_manager.py still uses
# the pre-v0.5.1 call shapes (self._lerobot_dataset.episode_buffer reads/writes,
# a 2-arg add_frame, and a direct start_image_writer). The wrapper bridges those
# call sites onto the writer so the recording loop runs against real v0.5.1
# instead of raising AttributeError/TypeError on the first episode save.
#
# The only recording-path test (test_lerobot_stats_contract.py) was deleted in
# the migration commit (10243f7) with no replacement, which is why those crash
# bugs reached the shipped overlay unnoticed. This file restores coverage of the
# wrapper bridges WITHOUT requiring the real (heavy, GPU) lerobot install — it
# stubs lerobot.datasets.lerobot_dataset.LeRobotDataset with a minimal fake that
# mirrors the v0.5.1 API surface we depend on.

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
# v2.5.3: physical-ai-server is now COPY-wholesale — the single source of truth
# is the package tree, not the (deleted) docker overlays/ dir.
WRAPPER_PATH = (
    REPO_ROOT / 'physical_ai_tools' / 'physical_ai_server' / 'physical_ai_server'
    / 'data_processing' / 'lerobot_dataset_wrapper.py'
)


class _FakeWriter:
    """Stand-in for lerobot v0.5.1 DatasetWriter (only what we bridge to)."""

    def __init__(self):
        self.episode_buffer = {'size': 0, 'task': [], 'episode_index': 0}
        self.image_writer_calls = []

    def start_image_writer(self, num_processes=0, num_threads=4):
        self.image_writer_calls.append((num_processes, num_threads))


class _FakeLeRobotDataset:
    """Minimal stand-in for lerobot v0.5.1 LeRobotDataset.

    Mirrors the contract the wrapper relies on: a one-arg add_frame, a create()
    classmethod, and NO episode_buffer / start_image_writer of its own (those
    moved to the writer in v0.5.1 — accessing them on the dataset is exactly the
    AttributeError the wrapper bridges away).
    """

    def __init__(self, *args, **kwargs):
        self.init_args = args
        self.init_kwargs = kwargs
        self.writer = None
        self.added_frames = []

    def add_frame(self, frame):  # upstream v0.5.1: single positional dict
        self.added_frames.append(frame)

    def clear_episode_buffer(self, delete_images=True):
        # Upstream v0.5.1 (public): cancels the streaming encoder at once, then
        # replaces the buffer; with delete_images it reads the buffer's
        # episode_index, so a None buffer raises there.
        calls = self.__dict__.setdefault('clear_calls', [])
        calls.append(delete_images)
        if delete_images and self.writer.episode_buffer is None:
            raise TypeError("'NoneType' object is not subscriptable")
        self.writer.episode_buffer = {'size': 0, 'task': [], 'episode_index': 0}

    @classmethod
    def create(cls, *args, **kwargs):
        obj = cls.__new__(cls)
        obj.init_args = args
        obj.init_kwargs = kwargs
        obj.create_kwargs = kwargs
        obj.repo_id = kwargs.get('repo_id')
        obj.root = kwargs.get('root')
        obj.writer = None
        obj.added_frames = []
        return obj

    @classmethod
    def resume(cls, repo_id, root=None, **kwargs):
        # Upstream (public): builds the object with cls.__new__ and runs NO
        # __init__; its encoder default is AV1, never the recorder's.
        if 'vcodec' not in kwargs and 'rgb_encoder' not in kwargs:
            kwargs['vcodec'] = 'libsvtav1'
        obj = cls.__new__(cls)
        obj.resume_args = (repo_id,)
        obj.resume_kwargs = dict(kwargs, root=root)
        obj.repo_id = repo_id
        obj.root = root
        obj.writer = _FakeWriter()
        obj.added_frames = []
        return obj


def _load_wrapper_module():
    lerobot_pkg = types.ModuleType('lerobot')
    datasets_pkg = types.ModuleType('lerobot.datasets')
    ld_mod = types.ModuleType('lerobot.datasets.lerobot_dataset')
    ld_mod.LeRobotDataset = _FakeLeRobotDataset
    sys.modules['lerobot'] = lerobot_pkg
    sys.modules['lerobot.datasets'] = datasets_pkg
    sys.modules['lerobot.datasets.lerobot_dataset'] = ld_mod

    spec = importlib.util.spec_from_file_location(
        '_edubotics_wrapper_under_test', str(WRAPPER_PATH)
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LeRobotDatasetWrapperBridgeTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.mod = _load_wrapper_module()
        cls.Wrapper = cls.mod.LeRobotDatasetWrapper

    def _bare_wrapper(self, with_writer=True):
        """An instance without running __init__ (we don't need the real base
        constructor), with the attributes the bridges touch."""
        w = self.Wrapper.__new__(self.Wrapper)
        w.writer = _FakeWriter() if with_writer else None
        w.added_frames = []
        return w

    # ---- EduBotics recording defaults ----

    def test_the_constructor_only_opens(self):
        # LeRobot's split: create() and resume() write, the constructor reads. With
        # write settings injected it once opened every dataset for appending.
        ds = self.Wrapper('u/x', root='/data/u/x')
        self.assertEqual(ds.init_kwargs, {'root': '/data/u/x'})
        self.assertEqual(ds._robot_type, 'default')

    def test_create_applies_streaming_and_vcodec_defaults(self):
        ds = self.Wrapper.create(repo_id='u/x', fps=30, features={})
        self.assertTrue(ds.create_kwargs.get('streaming_encoding'))
        self.assertIn('vcodec', ds.create_kwargs)

    def test_create_respects_explicit_overrides(self):
        ds = self.Wrapper.create(
            repo_id='u/x', fps=30, features={},
            streaming_encoding=False, vcodec='hevc',
        )
        self.assertFalse(ds.create_kwargs.get('streaming_encoding'))
        self.assertEqual(ds.create_kwargs.get('vcodec'), 'hevc')

    # ---- B1: episode_buffer property bridges to the writer ----

    def test_episode_buffer_getter_delegates_to_writer(self):
        w = self._bare_wrapper()
        self.assertIs(w.episode_buffer, w.writer.episode_buffer)
        self.assertEqual(w.episode_buffer['size'], 0)

    def test_episode_buffer_setter_delegates_to_writer(self):
        w = self._bare_wrapper()
        w.episode_buffer = None
        self.assertIsNone(w.writer.episode_buffer)

    def test_episode_buffer_getter_none_when_no_writer(self):
        w = self._bare_wrapper(with_writer=False)
        self.assertIsNone(w.episode_buffer)

    def test_episode_buffer_setter_safe_without_writer(self):
        w = self._bare_wrapper(with_writer=False)
        w.episode_buffer = None  # must not raise

    # ---- B2: add_frame accepts the legacy 2-arg call and folds task in ----

    def test_add_frame_two_arg_injects_task(self):
        w = self._bare_wrapper()
        frame = {'observation.state': [1, 2, 3]}
        w.add_frame(frame, 'pick the cube')
        self.assertEqual(len(w.added_frames), 1)
        self.assertEqual(w.added_frames[0]['task'], 'pick the cube')
        # The caller's dict must not be mutated.
        self.assertNotIn('task', frame)

    def test_add_frame_one_arg_passthrough(self):
        w = self._bare_wrapper()
        frame = {'task': 'already', 'x': 1}
        w.add_frame(frame)
        self.assertEqual(w.added_frames[0], frame)

    def test_add_frame_without_write_image_injects_task(self):
        w = self._bare_wrapper()
        w.add_frame_without_write_image({'x': 1}, 'place')
        self.assertEqual(w.added_frames[0]['task'], 'place')

    # ---- start_image_writer forwards to the writer ----

    def test_start_image_writer_forwards_to_writer(self):
        w = self._bare_wrapper()
        w.start_image_writer(num_processes=1, num_threads=1)
        self.assertEqual(w.writer.image_writer_calls, [(1, 1)])

    def test_start_image_writer_noop_without_writer(self):
        w = self._bare_wrapper(with_writer=False)
        w.start_image_writer(num_processes=1, num_threads=1)  # must not raise

    # ---- discard_episode: LeRobot's own discard (Aufnahme 2.0 round 3) ----

    def test_discard_episode_calls_the_public_clear_episode_buffer(self):
        w = self._bare_wrapper()
        w.writer.episode_buffer = {'size': 12, 'task': [], 'episode_index': 3}
        w.discard_episode()
        self.assertEqual(w.clear_calls, [True])
        self.assertEqual(w.writer.episode_buffer['size'], 0)

    def test_discard_episode_after_the_buffer_was_dropped(self):
        # DataManager drops the buffer at discard time; the cancel follows a
        # tick later. No buffer means no episode index to clean images for.
        w = self._bare_wrapper()
        w.writer.episode_buffer = None
        w.discard_episode()                       # must not raise
        self.assertEqual(w.clear_calls, [False])
        self.assertEqual(w.writer.episode_buffer['size'], 0)

    def test_discard_episode_without_a_writer_is_a_noop(self):
        w = self._bare_wrapper(with_writer=False)
        w.discard_episode()                       # read-only dataset: nothing to do
        self.assertNotIn('clear_calls', w.__dict__)

    def test_cancel_streaming_episode_is_the_official_discard(self):
        # Round 5 (O6): no private encoder cancel; the old name is an alias.
        w = self._bare_wrapper()
        w.writer.episode_buffer = {'size': 4, 'task': [], 'episode_index': 1}
        w.cancel_streaming_episode()
        self.assertEqual(w.clear_calls, [True])
        self.assertEqual(w.writer.episode_buffer['size'], 0)

    # ---- reopen: the per-episode checkpoint's second half (F1) ----

    def test_resume_applies_the_recording_defaults(self):
        # LeRobot's resume() defaults to libsvtav1 and no streaming; the
        # recorder's resume must not silently switch codec or encoder.
        ds = self.Wrapper.resume('u/x', root='/data/u/x')
        self.assertTrue(ds.resume_kwargs.get('streaming_encoding'))
        self.assertEqual(ds.resume_kwargs.get('vcodec'), self.mod.EDUBOTICS_VCODEC)
        self.assertIsInstance(ds, self.Wrapper)
        self.assertEqual(ds._robot_type, 'default')

    def test_reopen_resumes_with_the_write_settings_the_dataset_was_made_with(self):
        # The frame-drop smoke makes its dataset with encoder_queue_maxsize=1 and
        # hevc: every checkpoint must carry exactly those on.
        ds = self.Wrapper.create(repo_id='u/x', fps=30, features={}, root='/data/u/x',
                                 vcodec='hevc', encoder_queue_maxsize=1)
        again = ds.reopen()
        self.assertIsInstance(again, self.Wrapper)
        self.assertIsNot(again, ds)
        self.assertEqual(again.resume_args, ('u/x',))
        self.assertEqual(again.resume_kwargs, {
            'root': '/data/u/x', 'vcodec': 'hevc', 'encoder_queue_maxsize': 1,
            'streaming_encoding': True})
        # and the next checkpoint again
        self.assertEqual(again.reopen().resume_kwargs, again.resume_kwargs)

    def test_reopen_of_a_dataset_resumed_by_the_start(self):
        ds = self.Wrapper.resume('u/x', root='/data/u/x')
        again = ds.reopen()
        self.assertEqual(again.resume_kwargs, {
            'root': '/data/u/x', 'vcodec': self.mod.EDUBOTICS_VCODEC, 'streaming_encoding': True})

    def test_set_robot_type_writes_a_dict_and_lerobot_06s_dataclass(self):
        w = self._bare_wrapper()
        for info in ({'robot_type': None}, types.SimpleNamespace(robot_type=None)):
            w.meta = types.SimpleNamespace(info=info)
            w.set_robot_type('omx_f')
            self.assertEqual(info['robot_type'] if isinstance(info, dict) else info.robot_type, 'omx_f')

    # ---- no-op shims used by the data_manager state machine ----

    def test_video_encoding_shims(self):
        w = self._bare_wrapper()
        self.assertIsNone(w.video_encoding())
        self.assertTrue(w.check_video_encoding_completed())
        self.assertTrue(w.check_append_buffer_completed())
        self.assertIsNone(w.reset_buffer_accounting())


class _Encoder:
    """LeRobot 0.6.1's RGBEncoderConfig: the settings it was built with."""

    def __init__(self, **settings):
        self.vcodec, self.pix_fmt = settings['vcodec'], settings.get('pix_fmt', 'yuv420p')
        self.settings = settings


class TheEncoderOnLeRobot06(unittest.TestCase):
    """create(), resume() and reopen() hand LeRobot >= 0.6 an ``rgb_encoder`` and
    never ``vcodec``, which it no longer takes; a resume hands over the dataset's own."""

    def setUp(self):
        self.mod = _load_wrapper_module()
        configs = types.ModuleType('lerobot.configs')
        configs.RGBEncoderConfig = _Encoder
        configs.encoder_config_from_video_info = lambda info: _Encoder(
            vcodec=info['video.codec'], crf=info.get('video.crf', 30))
        patched = mock.patch.dict(sys.modules, {'lerobot.configs': configs})
        patched.start()
        self.addCleanup(patched.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def _info(self, **video):
        (self.root / 'meta').mkdir()
        (self.root / 'meta' / 'info.json').write_text(json.dumps(
            {'features': {'observation.images.scene': {'dtype': 'video', 'info': video}}}), encoding='utf-8')

    def test_a_new_dataset_gets_the_default_profile(self):
        ds = self.mod.LeRobotDatasetWrapper.create(repo_id='u/x', fps=30, features={})
        self.assertNotIn('vcodec', ds.create_kwargs)
        self.assertEqual(ds.create_kwargs['rgb_encoder'].settings,
                         self.mod.record_profiles.RECORD_PROFILES['h264'])
        self.assertTrue(ds.create_kwargs['streaming_encoding'])

    def test_the_environment_names_another_profile_or_codec(self):
        for value, crf in (('h264-crf30', 30), ('hevc', None)):
            with mock.patch.object(self.mod, 'EDUBOTICS_VCODEC', value):
                encoder = self.mod.LeRobotDatasetWrapper.create(repo_id='u/x').create_kwargs['rgb_encoder']
            self.assertEqual((encoder.vcodec, encoder.settings.get('crf')), (value.split('-')[0], crf))

    def test_a_resume_records_in_the_datasets_own_settings(self):
        self._info(**{'video.codec': 'h264'})
        ds = self.mod.LeRobotDatasetWrapper.resume('u/x', root=self.root)
        self.assertEqual(ds.resume_kwargs['rgb_encoder'].settings, {'vcodec': 'h264', 'crf': 30})
        self.assertNotIn('vcodec', ds.resume_kwargs)
        # ... and every checkpoint of the session with the same ones, without reading them again.
        (self.root / 'meta' / 'info.json').unlink()
        self.assertIs(ds.reopen().reopen().resume_kwargs['rgb_encoder'], ds.resume_kwargs['rgb_encoder'])

    def test_a_checkpoint_of_a_new_dataset_keeps_the_sessions_encoder(self):
        ds = self.mod.LeRobotDatasetWrapper.create(repo_id='u/x', root=self.root, encoder_queue_maxsize=1)
        again = ds.reopen()
        self.assertEqual(again.resume_kwargs, {
            'root': self.root, 'rgb_encoder': ds.create_kwargs['rgb_encoder'], 'streaming_encoding': True,
            'encoder_queue_maxsize': 1})

    def test_an_encoder_the_caller_names_is_used(self):
        mine = _Encoder(vcodec='hevc')
        self.assertIs(self.mod.LeRobotDatasetWrapper.create(
            repo_id='u/x', rgb_encoder=mine).create_kwargs['rgb_encoder'], mine)
        self.assertIs(self.mod.LeRobotDatasetWrapper.resume(
            'u/x', root=self.root, rgb_encoder=mine).resume_kwargs['rgb_encoder'], mine)


THIN_DOCKERFILE = REPO_ROOT / 'robotis_ai_setup' / 'docker' / 'physical_ai_server' / 'Dockerfile'


class TheBuildAssertsTheCheckpointSurface(unittest.TestCase):
    """F1 (2026-12-11): every checkpoint is LeRobot's public finalize() and
    resume() with the write settings the wrapper carries. A LeRobot bump that
    renames a resume() parameter would build green and stop every recording
    after its first episode (the reopen raises), so the thin Dockerfile's seam
    step must assert exactly that surface — the names taken from the wrapper,
    so a write setting added there without the assertion fails here. The image
    installs LeRobot 0.5.1, whose resume() has no ``rgb_encoder``: its half of
    the surface is the one the image must hold, and LeRobot 0.6.1's is held
    where that LeRobot is (test_record_profiles.py on the native stack)."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load_wrapper_module()
        text = THIN_DOCKERFILE.read_text(encoding='utf-8')
        start = text.index('RUN python3 -c "\\\nimport inspect; \\\nimport lerobot;')
        cls.seam = text[start:text.index('\n\n', start)]

    def test_resume_takes_the_root_and_every_write_setting(self):
        line = next((ln for ln in self.seam.splitlines()
                     if 'inspect.signature(LeRobotDataset.resume).parameters' in ln), None)
        self.assertIsNotNone(line, 'the seam step does not assert LeRobotDataset.resume\'s parameters')
        for name in {'root', *self.mod._WRITE_SETTINGS} - {'rgb_encoder'}:
            self.assertIn(f"'{name}'", line, f'the seam step does not assert resume({name}=...)')

    def test_finalize_is_asserted(self):
        self.assertIn('callable(LeRobotDataset.finalize)', self.seam)


if __name__ == '__main__':
    unittest.main()
