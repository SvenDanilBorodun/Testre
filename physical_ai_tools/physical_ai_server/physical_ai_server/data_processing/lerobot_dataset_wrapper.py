#!/usr/bin/env python3
#
# Copyright 2025 ROBOTIS CO., LTD.
# Modifications copyright 2026 Sven Danil Borodun (EduBotics)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Author: Dongyun Kim, Seongwoo Kim
#
# Modified 2026-05 for EduBotics v2.5.0 — streaming_encoding replaces the
# v2.4 JPEG-in-RAM hack. Most of the prior wrapper became upstream-native.

"""Thin EduBotics shim over LeRobotDataset.

Runs on LeRobot 0.5.1 (the robot images) and 0.6.1 (the native engine). New
datasets get record_profiles' encoder settings, a resumed one its own, both with
streaming_encoding=True, so:
  - Student PCs always record with software H.264 (the upstream default is
    libsvtav1, which is slow to decode on Windows 10 CPUs in the React preview).
  - No PNG-per-frame temp files written to disk during recording. Frames go
    directly into ffmpeg via StreamingVideoEncoder. Episode-buffer image slots
    hold None placeholders; in-RAM footprint is bounded regardless of episode
    length, replacing the v2.4 in-RAM safety valve (formerly toggled by
    an env var that no longer exists; see CLAUDE.md "Recent changes").

Wrapper-only methods kept ONLY for backward compatibility with data_manager.py
call sites — every one is a thin alias that delegates to upstream
LeRobotDataset / DatasetWriter. The 460+ lines of forked save logic, JpegFrame
class, _LazyDecodeBuffer, per-camera FFmpegEncoder thread management, and
compute_episode_stats_buffer are GONE. Upstream LeRobot v0.5.1 owns all of it.
"""

import importlib
import importlib.util
import os


def _sibling(name):
    """A stdlib-only sibling module: by package name in the image, by path when
    a deps-free test loader gave the package no __path__."""
    try:
        return importlib.import_module(f'physical_ai_server.data_processing.{name}')
    except ImportError:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'{name}.py')
        spec = importlib.util.spec_from_file_location(f'_edubotics_{name}', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


record_profiles = _sibling('record_profiles')
LeRobotDataset = _sibling('lerobot_local').LeRobotDataset       # which never repairs a dataset from the Hub

# Round 5 (owner Q2): frame drops are detected through LeRobot's PUBLIC logged
# warning („Encoder queue full for <key>, dropped N frame(s)“, logger
# lerobot.datasets.video_utils), never through the encoder's private counter.
# One handler for the process; the thin Dockerfile asserts the message text is
# still in StreamingVideoEncoder.feed_frame (the tripwire for a LeRobot bump).
_FRAME_DROP_WATCH = _sibling('encoder_drop_watch').install()


# This robot's encoder for NEW datasets: a profile of record_profiles, or one of
# LeRobot's video codecs ('hevc', 'libsvtav1', ...). 'h264' = software x264, a
# fast CPU decode on student PCs in the React video preview.
EDUBOTICS_VCODEC = os.environ.get('EDUBOTICS_VCODEC', record_profiles.DEFAULT_PROFILE)


def _apply_edubotics_defaults(kwargs: dict, root=None) -> dict:
    """Mutate kwargs in place to set EduBotics' recording defaults if absent: the
    encoder of the dataset at ``root`` when one is resumed, else this robot's."""
    if 'vcodec' not in kwargs and 'rgb_encoder' not in kwargs:
        own = {} if root is None else record_profiles.dataset_encoder(root)
        kwargs.update(own or record_profiles.new_encoder(EDUBOTICS_VCODEC))
    kwargs.setdefault('streaming_encoding', True)
    return kwargs


# The PUBLIC write settings a dataset is made, opened or resumed with. reopen()
# resumes with exactly these, so a checkpoint never changes the session's codec
# or encoder (LeRobot's own resume() defaults to libsvtav1 without streaming).
# The encoder is rgb_encoder on LeRobot >= 0.6, vcodec on 0.5.1.
_WRITE_SETTINGS = ('vcodec', 'rgb_encoder', 'streaming_encoding', 'encoder_queue_maxsize', 'encoder_threads',
                   'batch_encoding_size')


def _write_settings(kwargs: dict) -> dict:
    return {k: kwargs[k] for k in _WRITE_SETTINGS if k in kwargs}


class LeRobotDatasetWrapper(LeRobotDataset):
    """LeRobotDataset with EduBotics recording defaults pre-applied.

    All wrapper-only methods on this class are thin aliases over upstream
    LeRobotDataset methods so existing data_manager.py call sites keep working
    without a full refactor of the recording state machine.
    """

    def __init__(self, *args, **kwargs):
        # Opens for reading only; create() and resume() write.
        super().__init__(*args, **kwargs)
        self._robot_type = 'default'

    @classmethod
    def create(cls, *args, **kwargs):
        _apply_edubotics_defaults(kwargs)
        obj = super().create(*args, **kwargs)
        obj._edubotics_write = _write_settings(kwargs)
        return obj

    @classmethod
    def resume(cls, repo_id, root=None, **kwargs):
        """LeRobot's public resume() in the dataset's own encoder settings
        (record_profiles.ResumeCodecRefused before LeRobot opens it when this
        recorder cannot write them). It builds the object without __init__, so
        the wrapper's own attributes are set here."""
        _apply_edubotics_defaults(kwargs, root)
        obj = super().resume(repo_id, root=root, **kwargs)
        obj._edubotics_write = _write_settings(kwargs)
        obj._robot_type = 'default'
        return obj

    def reopen(self):
        """This dataset resumed for appending, as a NEW object, with the write
        settings it was made or opened with (F1, 2026-12-11: the per-episode
        checkpoint; DataManager calls finalize() first and then records into
        the object this returns). Only LeRobot's public resume()."""
        return type(self).resume(self.repo_id, root=self.root,
                                 **getattr(self, '_edubotics_write', {}))

    # ---------- EduBotics shim methods (data_manager.py call sites) ----------

    def set_robot_type(self, robot_type: str) -> None:
        """Set the robot_type field. We'd prefer to pass robot_type
        at .create() time, but the current data_manager flow sets it post-create
        after the joint list is resolved — keep this method as a back-compat
        alias that also patches meta.info."""
        self._robot_type = robot_type
        if hasattr(self, 'meta') and self.meta is not None and getattr(self.meta, 'info', None) is not None:
            info = self.meta.info
            if isinstance(info, dict):          # LeRobot 0.5.1
                info['robot_type'] = robot_type
            else:
                info.robot_type = robot_type

    def get_episode_index(self):
        """Return the current episode index from the writer's episode buffer."""
        buf = getattr(self.writer, 'episode_buffer', None)
        if buf is None or 'episode_index' not in buf:
            return None
        return buf['episode_index']

    # ---- v0.5.1 lifecycle bridges (DatasetWriter moved these off the dataset) ----
    # In LeRobot v0.5.1 the in-flight episode buffer, the image writer, and the
    # streaming encoder all live on self.writer (DatasetWriter), not on the
    # dataset object. data_manager.py still uses the pre-v0.5.1 call shapes
    # (self._lerobot_dataset.episode_buffer, a 2-arg add_frame, and a direct
    # start_image_writer). These three bridges keep those call sites working
    # without a full state-machine refactor, so the recording loop runs against
    # real v0.5.1 instead of raising AttributeError/TypeError on the first save.

    @property
    def episode_buffer(self):
        """Bridge data_manager.py's ``self._lerobot_dataset.episode_buffer``
        reads onto the v0.5.1 DatasetWriter. Returns None before the first
        frame or when the dataset is read-only (writer is None)."""
        writer = getattr(self, 'writer', None)
        if writer is None:
            return None
        return getattr(writer, 'episode_buffer', None)

    @episode_buffer.setter
    def episode_buffer(self, value):
        """Bridge the ``episode_buffer = None`` teardown in
        data_manager._episode_reset onto the writer. Setting None is safe:
        upstream add_frame lazily recreates the buffer via
        _create_episode_buffer(), and save_episode() already resets it to a
        fresh empty buffer on its own."""
        writer = getattr(self, 'writer', None)
        if writer is not None:
            writer.episode_buffer = value

    def add_frame(self, frame: dict, task: str = None, **kwargs) -> None:
        """v0.5.1 add_frame takes a single ``frame`` dict that must carry a
        ``'task'`` key. The non-optimized-save call site in data_manager.py
        passes the task as a second positional arg (the pre-v0.5.1 signature);
        accept it and fold it into the dict so both the one-arg (upstream) and
        two-arg (legacy) call styles work."""
        if task is not None:
            frame = dict(frame)
            frame['task'] = task
        return super().add_frame(frame, **kwargs)

    def start_image_writer(self, num_processes: int = 0, num_threads: int = 4) -> None:
        """v0.5.1 moved start_image_writer onto the DatasetWriter. Forward to
        it so data_manager.py's non-optimized-save branch keeps working. With
        streaming_encoding=True (our default) and all-video camera features
        there are no PNG image-features to write, so this is effectively a
        no-op — but we forward for correctness if image-dtype features are
        ever added."""
        writer = getattr(self, 'writer', None)
        if writer is not None and hasattr(writer, 'start_image_writer'):
            writer.start_image_writer(num_processes, num_threads)

    def add_frame_without_write_image(self, frame: dict, task: str) -> None:
        """Alias for upstream add_frame — streaming_encoding=True means there
        are no PNG temp files to skip writing in the first place. We keep the
        name so data_manager.py's optimized-save branch keeps compiling."""
        frame = dict(frame)
        frame['task'] = task
        self.add_frame(frame)

    def save_episode_without_video_encoding(self):
        """Alias for upstream save_episode — streaming inlines video encoding
        during add_frame, so the "without video encoding" semantic is moot."""
        self.save_episode(parallel_encoding=False)

    def save_episode_without_write_image(self):
        """Alias for upstream save_episode — same reason as above."""
        self.save_episode(parallel_encoding=False)

    # ---------- Streaming frame-drop accounting ----------
    # With streaming_encoding=True, the per-camera StreamingVideoEncoder drops
    # frames when its bounded queue stays full (encoder can't keep up — e.g. a
    # CPU-starved student PC, video_utils.StreamingVideoEncoder.feed_frame). It
    # only logs a warning; meanwhile add_frame still appends a parquet row (with
    # a None video placeholder), so a dropped frame leaves the encoded video
    # SHORTER than the data parquet for that episode. At train time LeRobot then
    # raises FrameTimestampError. Round 5: the take's drops are read from that
    # PUBLIC warning (the frame-drop watch, re-armed by DataManager at the take's
    # first frame), BEFORE save_episode() commits — data_manager.save() then
    # discards + re-records the episode.

    def arm_frame_drop_watch(self) -> None:
        """A new take starts: forget earlier drop reports."""
        _FRAME_DROP_WATCH.arm()

    def streaming_dropped_frame_count(self) -> int:
        """Frames LeRobot reported dropped since the take's first frame (> 0
        is exact; the count is a lower bound: LeRobot logs the 1st drop and then
        every 10th)."""
        return int(_FRAME_DROP_WATCH.dropped())

    def cancel_streaming_episode(self) -> None:
        """Alias of discard_episode() (Aufnahme 2.0 round 5, owner O6: LeRobot's
        official cancel only — no private encoder attribute anywhere on the
        recording path)."""
        self.discard_episode()

    def discard_episode(self) -> None:
        """Discard the in-flight take the way LeRobot's own record loop does
        (scripts/lerobot_record.py, between takes): the PUBLIC
        clear_episode_buffer() cancels the streaming encoder immediately and
        leaves a fresh, empty buffer.

        DataManager calls this in the record tick right after a discard (a reset
        or discard tick, no frame recorded), so the cancel's wait for the encoder
        threads (~0.9 s: they poll their queue with a 1 s timeout) never falls
        into the next take — before, start_episode() cancelled the stale encoder
        lazily on that take's first frame. No-op on a read-only dataset.
        """
        writer = getattr(self, 'writer', None)
        if writer is None:
            return
        # delete_images reads the buffer's episode_index; DataManager may already
        # have dropped the buffer (streaming video leaves no temp images anyway).
        self.clear_episode_buffer(delete_images=writer.episode_buffer is not None)

    # ---------- Multi-task / batched-encode no-ops ----------
    # EduBotics v2.5.0 is single-task per recording session (Modal Cloud
    # handles multi-task model training). The wrapper's pre-v2.5.0 multi-task
    # batched-encode path is gone; these stubs satisfy the existing
    # data_manager.py polling logic without doing anything.

    def video_encoding(self) -> None:
        """No-op — streaming encoder finishes inline during save_episode."""
        return None

    def check_video_encoding_completed(self) -> bool:
        """Always True — save_episode blocks on streaming_encoder.finish_episode()
        before returning, so by the time data_manager polls this, encoding is done."""
        return True

    def check_append_buffer_completed(self) -> bool:
        """Always True — single-task flow has no async append buffer."""
        return True

    def append_episode_buffer(self, episode_buffer: dict, episode_length) -> None:
        """No-op — multi-task batched encode is not used in v2.5.0."""
        return None

    # ---------- Removed in v2.5.0 (kept ONLY as no-ops to avoid AttributeError) ----------

    def reset_buffer_accounting(self) -> None:
        """No-op — the v2.4 in-RAM safety valve is replaced by upstream
        streaming_encoding. The data_manager.py reset call is now harmless."""
        return None
