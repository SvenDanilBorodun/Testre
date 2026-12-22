# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The settings x264 wrote into an MP4, for the tests of the recorder's encoder (spec C, C5-00).

x264 puts its version and every option into an SEI message of the first access unit. ``info.json``
says what was asked for; this is what the encoder did."""

import av

# What each profile of record_profiles.py makes x264 write, by the options that tell them apart. Measured with
# PyAV 15.1.0, one setting varied at a time: of the presets only veryfast has subme=2, and tune=psnr gives psy=0
# with adaptive quantisation at strength 0.
PSNR_VERYFAST_CRF21 = {'rc': 'crf', 'crf': '21.0', 'keyint': '2', 'subme': '2', 'psy': '0', 'aq': '1:0.00'}
LEROBOT_051 = {'rc': 'crf', 'crf': '30.0', 'keyint': '2', 'subme': '7', 'psy': '1', 'aq': '1:1.00'}


def x264_options(path) -> dict:
    """The tell-tale options of ``path``'s first access unit; ValueError when x264 did not write it."""
    with av.open(str(path)) as container:
        first = next(bytes(p) for p in container.demux(container.streams.video[0]) if p.size)
    _, found, text = first.partition(b'x264 - core')
    if not found:
        raise ValueError(f'{path}: no x264 options')
    options = dict(kv.split('=', 1) for kv in text.split(b'\0', 1)[0].decode('ascii', 'replace').split() if '=' in kv)
    return {key: options.get(key) for key in PSNR_VERYFAST_CRF21}


def of_every_video(root) -> dict:
    """{path under ``root``: its options} of every MP4 of a dataset."""
    return {p.relative_to(root).as_posix(): x264_options(p) for p in sorted((root / 'videos').rglob('*.mp4'))}
