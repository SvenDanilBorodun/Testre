#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Datasets across the recorder's encoder profiles (spec C, C5-00, owner N6): a dataset keeps the
quality it was recorded in for life, and Daten merges two qualities.

``fixtures/lerobot_051_dataset`` was written by the fleet's recorder (the server package and
LeRobot 0.5.1 of the 2.41.11 robot image: ``build_real_dataset(..., sessions=((12, 13),))`` and
its ``grid`` stamp). The quality is read from what x264 wrote into each MP4 (x264_options.py),
never from info.json alone. The resume tests run on LeRobot 0.5.1 too (the fence's environment).
"""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip('av')
pytest.importorskip('pyarrow')

from test_record_profiles import needs_new_lerobot  # noqa: E402
from test_v3_surgery_layout import _frame, build_real_dataset, default_motion  # noqa: E402
import x264_options as X  # noqa: E402

FLEET = Path(__file__).resolve().parent / 'fixtures' / 'lerobot_051_dataset' / 'lena' / 'omx_f_alt'


@pytest.fixture
def fleet_dataset(tmp_path):
    return Path(shutil.copytree(FLEET, tmp_path / 'lena' / 'omx_f_alt'))


def _info(root):
    return json.loads((root / 'meta' / 'info.json').read_text(encoding='utf-8'))


def _digests(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def _loads(root):
    """(episodes, frames) of the dataset LeRobot loads, its first and last frame decoded."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    ds = LeRobotDataset(f'{root.parent.name}/{root.name}', root=root, video_backend='pyav')
    ds[0], ds[ds.num_frames - 1]
    return ds.num_episodes, ds.num_frames


def _resume(root, episodes=2, frames=11):
    """A session as DataManager records it: resume(), and every episode but the last checkpointed."""
    from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper
    ds = LeRobotDatasetWrapper.resume(f'{root.parent.name}/{root.name}', root=str(root))
    ds.set_robot_type('omx_f')
    first = ds.meta.total_episodes
    for ep in range(first, first + episodes):
        if ep > first:
            ds.finalize()
            ds = ds.reopen()
        states, actions = default_motion(ep, frames, 6)
        for f in range(frames):
            frame = {f'observation.images.{c}': _frame(ci, ep, f, 48, 64, 0) for ci, c in enumerate(('gripper', 'scene'))}
            ds.add_frame(dict(frame, **{'observation.state': states[f], 'action': actions[f],
                                        'task': 'Lege den gelben Würfel in die blaue Schale.'}))
        ds.save_episode()
    ds.finalize()


def _recorded(root, profile, monkeypatch, **kw):
    """A dataset the recorder makes with that profile, stamped like the fleet's."""
    from physical_ai_server.data_processing import lerobot_dataset_wrapper
    monkeypatch.setattr(lerobot_dataset_wrapper, 'EDUBOTICS_VCODEC', profile)
    root = build_real_dataset(root, **{'sessions': ((12,),), **kw})
    shutil.copy(FLEET / 'meta' / 'edubotics_record_rule.json', root / 'meta')
    return root


def test_the_fixture_is_what_the_fleet_records():
    video = _info(FLEET)['features']['observation.images.scene']['info']
    assert video['video.codec'] == 'h264' and not {'video.crf', 'video.preset', 'video.g'} & set(video)
    assert list(X.of_every_video(FLEET).values()) == [X.LEROBOT_051] * 2


def test_a_fleet_dataset_is_continued_in_its_own_quality_and_stays_as_it_was(fleet_dataset):
    pytest.importorskip('lerobot')
    before, info = _digests(fleet_dataset), _info(fleet_dataset)
    _resume(fleet_dataset)
    assert _loads(fleet_dataset) == (4, 47)
    videos = X.of_every_video(fleet_dataset)
    assert len(videos) == 6 and all(options == X.LEROBOT_051 for options in videos.values()), videos
    # Of what was there, only the totals and the statistics moved.
    after = _digests(fleet_dataset)
    assert {path for path in before if after.get(path) != before[path]} <= {
        'meta/info.json', 'meta/stats.json', 'meta/tasks.parquet'}
    assert _info(fleet_dataset) == dict(info, total_episodes=4, total_frames=47, splits={'train': '0:4'})


@needs_new_lerobot
def test_a_new_dataset_is_continued_in_the_new_quality(tmp_path, monkeypatch):
    root = _recorded(tmp_path / 'lena' / 'omx_f_neu', 'h264', monkeypatch)
    # Another profile on this robot by now: the dataset's own decides.
    from physical_ai_server.data_processing import lerobot_dataset_wrapper
    monkeypatch.setattr(lerobot_dataset_wrapper, 'EDUBOTICS_VCODEC', 'h264-crf30')
    _resume(root)
    assert _loads(root) == (3, 34)
    videos = X.of_every_video(root)
    assert len(videos) == 6 and all(options == X.PSNR_VERYFAST_CRF21 for options in videos.values()), videos


@needs_new_lerobot
@pytest.mark.parametrize('new_first', [False, True])
def test_daten_merges_the_two_qualities(fleet_dataset, tmp_path, monkeypatch, new_first):
    from physical_ai_server.data_processing import data_editor_v3, dataset_paths, v3_surgery
    new = tmp_path / 'lena' / 'omx_f_neu'
    _recorded(new, 'h264', monkeypatch)
    sources = [new, fleet_dataset] if new_first else [fleet_dataset, new]
    out = tmp_path / 'lena' / 'omx_f_gesamt'
    assert data_editor_v3.merge_datasets_v3([str(s) for s in sources], str(out)) == (3, 0)     # runs the engine's verify
    out = dataset_paths.live_dir(out)
    v3_surgery.integrity(out)
    assert _loads(out) == (3, 37)
    videos = list(X.of_every_video(out).values())
    assert len(videos) == 4 and videos.count(X.LEROBOT_051) == videos.count(X.PSNR_VERYFAST_CRF21) == 2
    # The merged dataset is continued in the quality its info.json names, the first source's.
    _resume(out, episodes=1)
    first = X.PSNR_VERYFAST_CRF21 if new_first else X.LEROBOT_051
    assert list(X.of_every_video(out).values()).count(first) == 4
    assert _loads(out) == (4, 48)


@needs_new_lerobot
def test_an_edit_keeps_the_quality_for_the_next_resume(tmp_path, monkeypatch):
    from physical_ai_server.data_processing import data_editor_v3, dataset_paths
    dataset = tmp_path / 'lena' / 'omx_f_neu'
    _recorded(dataset, 'h264', monkeypatch, sessions=((12, 13),))
    assert data_editor_v3.delete_episodes_v3(str(dataset), [0]) == 1
    root = dataset_paths.live_dir(dataset)
    _resume(root, episodes=1)
    assert set(map(str, X.of_every_video(root).values())) == {str(X.PSNR_VERYFAST_CRF21)}
    assert _loads(root) == (2, 24)


@needs_new_lerobot
def test_two_codecs_do_not_merge(fleet_dataset, tmp_path, monkeypatch):
    from physical_ai_server.data_processing import data_editor_v3
    other = tmp_path / 'lena' / 'omx_f_hevc'
    _recorded(other, 'hevc', monkeypatch)
    out = tmp_path / 'lena' / 'omx_f_gesamt'
    with pytest.raises(data_editor_v3.DataEditError) as refusal:
        data_editor_v3.merge_datasets_v3([str(fleet_dataset), str(other)], str(out))
    assert refusal.value.code == 'incompatible' and 'Videoformat' in str(refusal.value) and not out.exists()


@needs_new_lerobot
def test_a_codec_we_cannot_record_is_refused_before_anything_is_opened(fleet_dataset):
    from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper, record_profiles
    path = fleet_dataset / 'meta' / 'info.json'
    path.write_text(path.read_text(encoding='utf-8').replace('"h264"', '"vp9"'), encoding='utf-8')
    before = _digests(fleet_dataset)
    with pytest.raises(record_profiles.ResumeCodecRefused, match='vp9'):
        LeRobotDatasetWrapper.resume('lena/omx_f_alt', root=str(fleet_dataset))
    assert _digests(fleet_dataset) == before
