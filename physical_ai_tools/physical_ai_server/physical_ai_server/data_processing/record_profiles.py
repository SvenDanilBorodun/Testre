#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The recorder's video encoder settings (stdlib only; LeRobot is imported inside
the functions).

A NEW dataset is recorded with a profile of ``RECORD_PROFILES``; every setting is
written out here, so a LeRobot bump never changes what a recording looks like. A
RESUMED dataset keeps its own settings, read from its ``meta/info.json``: the
training sees one picture quality per dataset, and LeRobot's own ``resume()``
would encode the new episodes as AV1.

LeRobot 0.5.1 takes the codec alone (it hard-codes CRF 30, GOP 2 and no preset);
both functions then answer what it takes.
"""

import json
from pathlib import Path

RECORD_PROFILES = {
    # tune=psnr turns off x264's psychovisual bias, which serves an eye and not a policy; veryfast
    # costs the encoder less CPU than 0.5.1's settings did.
    'h264': {'vcodec': 'h264', 'pix_fmt': 'yuv420p', 'g': 2, 'crf': 21, 'preset': 'veryfast',
             'extra_options': {'tune': 'psnr'}},
    # What LeRobot 0.5.1 hard-codes: every dataset recorded before the profiles.
    'h264-crf30': {'vcodec': 'h264', 'pix_fmt': 'yuv420p', 'g': 2, 'crf': 30, 'preset': None,
                   'extra_options': {}},
}
DEFAULT_PROFILE = 'h264'


class ResumeCodecRefused(Exception):
    """A dataset in a video format this recorder cannot continue."""


def new_encoder(name) -> dict:
    """The writer arguments of a new dataset: the profile ``name``, or a video
    codec of LeRobot's at LeRobot's own settings (ValueError for neither)."""
    settings = RECORD_PROFILES.get(name, {'vcodec': name})
    try:
        from lerobot.configs import RGBEncoderConfig
    except ImportError:                     # LeRobot 0.5.1
        return {'vcodec': settings['vcodec']}
    return {'rgb_encoder': RGBEncoderConfig(**settings)}


def dataset_encoder(root) -> dict:
    """The writer arguments that continue the dataset at ``root`` in its own
    settings, read from ``meta/info.json`` before LeRobot opens anything; {} when
    the writer's default applies (LeRobot 0.5.1, a dataset without a camera).

    LeRobot's public ``encoder_config_from_video_info`` reads them. What the file
    does not name is LeRobot's default, and for h264 that is ``h264-crf30``, so a
    dataset LeRobot 0.5.1 wrote keeps CRF 30. Raises ResumeCodecRefused for a
    video format this recorder cannot write, and for cameras in different ones
    (LeRobot encodes all of them alike); another quality is never refused."""
    try:
        from lerobot.configs import encoder_config_from_video_info
    except ImportError:                     # LeRobot 0.5.1
        return {}
    info = json.loads((Path(root) / 'meta' / 'info.json').read_text(encoding='utf-8'))
    encoders = []
    for feature in info['features'].values():
        if feature.get('dtype') != 'video':
            continue
        video = feature.get('info') or {}
        if not video.get('video.codec'):    # LeRobot would read its default codec, AV1
            encoders.append(new_encoder('h264-crf30')['rgb_encoder'])
            continue
        try:
            encoders.append(encoder_config_from_video_info(video))
        except ValueError as e:
            raise ResumeCodecRefused(str(e)) from e
    formats = {(encoder.vcodec, encoder.pix_fmt) for encoder in encoders}
    if len(formats) > 1:
        raise ResumeCodecRefused(f'its cameras are recorded in different formats: {sorted(formats)}')
    return {'rgb_encoder': encoders[0]} if encoders else {}
