#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The recorder's encoder settings (data_processing/record_profiles.py; spec C, C5-00).

A new dataset gets the ``h264`` profile, a resumed one keeps its own, and a
video format the recorder cannot write is refused before LeRobot opens
anything. The rule runs here twice: on a stand-in for ``lerobot.configs``
(everywhere, python-tests included) and, on LeRobot >= 0.6, on LeRobot's own
``encoder_config_from_video_info``.
"""
import ast
import importlib.util
import inspect
import json
import sys
import types
from pathlib import Path

import pytest

MODULE = (Path(__file__).resolve().parents[1] / 'physical_ai_server' / 'data_processing'
          / 'record_profiles.py')

# info.json's block for one camera as LeRobot 0.5.1 writes it: the stream alone, no encoder setting.
BLOCK_051 = {'video.height': 48, 'video.width': 64, 'video.codec': 'h264', 'video.pix_fmt': 'yuv420p',
             'video.is_depth_map': False, 'video.fps': 30, 'video.channels': 3, 'has_audio': False}
# ... and what LeRobot 0.6.1 writes for the recorder's default profile.
BLOCK_061 = {'video.height': 480, 'video.width': 640, 'video.codec': 'h264', 'video.pix_fmt': 'yuv420p',
             'video.fps': 30, 'video.channels': 3, 'has_audio': False, 'video.g': 2, 'video.crf': 21,
             'video.preset': 'veryfast', 'video.fast_decode': 0, 'video.video_backend': 'pyav',
             'video.extra_options': {'tune': 'psnr'}, 'is_depth_map': False}


def _load():
    spec = importlib.util.spec_from_file_location('_record_profiles_under_test', str(MODULE))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dataset(root, *blocks):
    features = {f'observation.images.cam{i}': {'dtype': 'video', 'shape': [48, 64, 3], 'info': block}
                for i, block in enumerate(blocks)}
    features['action'] = {'dtype': 'float32', 'shape': [6]}
    (root / 'meta').mkdir(parents=True)
    (root / 'meta' / 'info.json').write_text(json.dumps({'features': features}), encoding='utf-8')
    return root


class _Encoder:
    """RGBEncoderConfig's stand-in: 0.6.1's defaults, and its refusal of a codec it cannot encode."""

    def __init__(self, **kw):
        self.__dict__.update(dict(vcodec='libsvtav1', pix_fmt='yuv420p', g=2, crf=30, preset=None,
                                  extra_options={}), **kw)
        self.vcodec = {'av1': 'libsvtav1'}.get(self.vcodec, self.vcodec)
        if self.vcodec not in ('h264', 'hevc', 'libsvtav1'):
            raise ValueError(f"Invalid vcodec '{self.vcodec}'")


def _stand_in(monkeypatch):
    configs = types.ModuleType('lerobot.configs')
    configs.RGBEncoderConfig = _Encoder
    names = {'video.codec': 'vcodec', 'video.pix_fmt': 'pix_fmt', 'video.g': 'g', 'video.crf': 'crf',
             'video.preset': 'preset', 'video.extra_options': 'extra_options'}
    configs.encoder_config_from_video_info = lambda info: _Encoder(
        **{names[k]: v for k, v in info.items() if k in names and v is not None})
    monkeypatch.setitem(sys.modules, 'lerobot', types.ModuleType('lerobot'))
    monkeypatch.setitem(sys.modules, 'lerobot.configs', configs)


def _has_new_lerobot():
    if importlib.util.find_spec('lerobot') is None:
        return False
    from lerobot import configs
    return hasattr(configs, 'encoder_config_from_video_info')


@pytest.fixture(params=['stand-in'] + (['lerobot'] if _has_new_lerobot() else []))
def P(request, monkeypatch):
    if request.param == 'stand-in':
        _stand_in(monkeypatch)
    return _load()


def _settings(kwargs):
    encoder = kwargs['rgb_encoder']
    return (encoder.vcodec, encoder.pix_fmt, encoder.g, encoder.crf, encoder.preset, encoder.extra_options)


NEW = ('h264', 'yuv420p', 2, 21, 'veryfast', {'tune': 'psnr'})
OLD = ('h264', 'yuv420p', 2, 30, None, {})


def test_the_h264_profile_is_crf21_psnr_veryfast():
    P = _load()
    assert P.DEFAULT_PROFILE == 'h264'
    assert P.RECORD_PROFILES == {
        'h264': {'vcodec': 'h264', 'pix_fmt': 'yuv420p', 'g': 2, 'crf': 21, 'preset': 'veryfast',
                 'extra_options': {'tune': 'psnr'}},
        'h264-crf30': {'vcodec': 'h264', 'pix_fmt': 'yuv420p', 'g': 2, 'crf': 30, 'preset': None,
                       'extra_options': {}},
    }


def test_the_module_needs_nothing_but_the_standard_library_to_load():
    tops = [n for n in ast.parse(MODULE.read_text(encoding='utf-8')).body
            if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = {a.name for n in tops if isinstance(n, ast.Import) for a in n.names} | {
        n.module for n in tops if isinstance(n, ast.ImportFrom)}
    assert names <= {'json', 'pathlib'}


def test_a_new_dataset_gets_the_profile_or_a_codec_at_lerobots_settings(P):
    assert _settings(P.new_encoder('h264')) == NEW
    assert _settings(P.new_encoder('h264-crf30')) == OLD
    assert _settings(P.new_encoder('hevc'))[:4] == ('hevc', 'yuv420p', 2, 30)
    with pytest.raises(ValueError):
        P.new_encoder('mpeg4')


def test_a_051_dataset_keeps_051s_settings(P, tmp_path):
    assert _settings(P.dataset_encoder(_dataset(tmp_path, BLOCK_051, BLOCK_051))) == OLD


def test_a_061_dataset_keeps_its_profile(P, tmp_path):
    assert _settings(P.dataset_encoder(_dataset(tmp_path, BLOCK_061, BLOCK_061))) == NEW


def test_another_quality_is_never_refused(P, tmp_path):
    odd = dict(BLOCK_061, **{'video.crf': 27, 'video.preset': 'slow', 'video.extra_options': {}})
    assert _settings(P.dataset_encoder(_dataset(tmp_path, odd)))[3:] == (27, 'slow', {})
    # Two cameras merged from sessions of different quality: one encoder serves both.
    assert _settings(P.dataset_encoder(_dataset(tmp_path / 'b', BLOCK_051, BLOCK_061))) == OLD


def test_an_av1_dataset_stays_av1(P, tmp_path):
    assert P.dataset_encoder(_dataset(tmp_path, dict(BLOCK_051, **{'video.codec': 'av1'})))[
        'rgb_encoder'].vcodec == 'libsvtav1'


def test_a_dataset_that_names_no_codec_never_becomes_av1(P, tmp_path):
    # LeRobot's own reading of an empty block is its default encoder, AV1.
    for i, block in enumerate((None, {}, {'video.fps': 30})):
        assert _settings(P.dataset_encoder(_dataset(tmp_path / str(i), block))) == OLD


def test_a_codec_the_recorder_cannot_write_is_refused(P, tmp_path):
    with pytest.raises(P.ResumeCodecRefused, match='mpeg4'):
        P.dataset_encoder(_dataset(tmp_path, dict(BLOCK_051, **{'video.codec': 'mpeg4'})))


def test_cameras_in_two_codecs_are_refused(P, tmp_path):
    # LeRobot encodes every camera of a session with ONE encoder.
    with pytest.raises(P.ResumeCodecRefused):
        P.dataset_encoder(_dataset(tmp_path, BLOCK_051, dict(BLOCK_051, **{'video.codec': 'hevc'})))


def test_cameras_in_two_pixel_formats_are_refused(P, tmp_path):
    with pytest.raises(P.ResumeCodecRefused, match='different formats'):
        P.dataset_encoder(_dataset(tmp_path, BLOCK_051, dict(BLOCK_051, **{'video.pix_fmt': 'yuv444p'})))


def test_an_unreadable_info_json_is_no_codec_refusal(P, tmp_path):
    root = _dataset(tmp_path, BLOCK_051)
    (root / 'meta' / 'info.json').write_text('{"features": ', encoding='utf-8')
    with pytest.raises(ValueError) as broken:
        P.dataset_encoder(root)
    assert not isinstance(broken.value, P.ResumeCodecRefused)
    (root / 'meta' / 'info.json').unlink()
    with pytest.raises(OSError):
        P.dataset_encoder(root)


def test_a_dataset_without_a_camera_leaves_the_encoder_alone(P, tmp_path):
    assert P.dataset_encoder(_dataset(tmp_path)) == {}


def test_lerobot_051_takes_the_codec_alone(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, 'lerobot.configs', None)       # its import raises, as the name's does on 0.5.1
    P = _load()
    assert P.new_encoder('h264') == P.new_encoder('h264-crf30') == {'vcodec': 'h264'}
    assert P.new_encoder('hevc') == {'vcodec': 'hevc'}
    assert P.dataset_encoder(_dataset(tmp_path, BLOCK_051)) == {}


needs_new_lerobot = pytest.mark.skipif(
    not _has_new_lerobot(), reason='needs LeRobot >= 0.6 (0.5.1 takes the codec alone)')


@needs_new_lerobot
def test_lerobot_takes_every_write_setting():
    # The per-episode checkpoint resumes with these: a renamed one would end every recording
    # after its first episode. The robot images' build asserts LeRobot 0.5.1's half.
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from physical_ai_server.data_processing.lerobot_dataset_wrapper import _WRITE_SETTINGS
    for method in (LeRobotDataset.create, LeRobotDataset.resume):
        assert set(_WRITE_SETTINGS) - {'vcodec'} <= set(inspect.signature(method).parameters), method


@needs_new_lerobot
def test_what_lerobot_hands_to_ffmpeg():
    P = _load()
    got = {name: P.new_encoder(name)['rgb_encoder'].get_codec_options(None, as_strings=True)
           for name in P.RECORD_PROFILES}
    assert got == {'h264': {'g': '2', 'crf': '21', 'preset': 'veryfast', 'tune': 'psnr'},
                   'h264-crf30': {'g': '2', 'crf': '30'}}
