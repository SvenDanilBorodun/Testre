# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Decode reference hashes (question 19): seven frozen camera JPEGs and the RGB pixels they decode to.

``fixtures/decode_goldens/`` holds JPEG files made by the product's own encode paths (the Windows
bridge at q80, the Pi's image_transport at q95, the tower's outside frame at q80 and q95, a camera's
MJPEG frame at 4:2:2 without Huffman tables, one progressive frame, and the bridge's frame with an EXIF
Orientation 3 tag) and ``goldens.json``: per file the sha256 of its bytes and the sha256 and shape of the
RGB uint8 array ``cv_bridge``'s rgb8 decode made of it in a robot server image. The files are frozen; a
new fixture gets its golden the same way.

The goldens are a TRIPWIRE, not a quality metric. They fail on any change of a single decoded pixel:
a swapped colour order, other ``IMREAD`` flags (a reduced decode, or an EXIF orientation applied: the
fleet's robots decode with ``cv_bridge``'s ``IMREAD_UNCHANGED``, which ignores it, so the EXIF fixture's
golden is the unturned picture), libjpeg's fast integer IDCT (IFAST) instead of the accurate one, or an OpenCV /
libjpeg-turbo bump that moves pixels. They say nothing about how far the pixels moved, and the training
video moves them much further than any decoder difference.

The same goldens are checked in three places: here, ``chunk_engine.decode_jpeg_rgb`` on the OpenCV
that runs this suite (ci.yml::python-tests pins the build the Modal image installs) and, where
``cv_bridge`` exists (a robot server image: DEPLOY.md §2b's pre-deploy run, a 2.41 image smoke), the
fleet robot's own rgb8 decode; and ``modal_inference/inference_app.py::smoke_test`` on Modal's image.
On ``main`` the recorder decodes without ``cv_bridge`` (spec C, C4-05: the cloud's flags), and
``native/tests/test_decode_parity.py`` holds that decode to the same goldens.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip('cv2')

try:   # the shipped package; an image older than the cloud files gets them on PYTHONPATH
    from physical_ai_server.inference import chunk_engine as CE
except ImportError:  # pragma: no cover - only against a pre-Cloud-Inferenz image
    import chunk_engine as CE

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'decode_goldens'
GOLDENS = json.loads((FIXTURES / 'goldens.json').read_text(encoding='utf-8'))
NAMES = sorted(GOLDENS['fixtures'])
MAX_TOTAL_BYTES = 512 * 1024
EXIF = 'bridge_q80_exif_orientation_3'


def _sha(a) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def _jpeg(name) -> bytes:
    return (FIXTURES / GOLDENS['fixtures'][name]['file']).read_bytes()


def _frame_header(data):
    """(SOF marker, width, height, [(h, v) per component], has DHT) of a JPEG, read from its markers."""
    assert data[:2] == b'\xff\xd8'
    i, sof, dht = 2, None, False
    while True:
        marker = data[i + 1]
        if marker == 0xDA:
            return sof[0], sof[1], sof[2], sof[3], dht
        length = int.from_bytes(data[i + 2:i + 4], 'big')
        segment = data[i + 4:i + 2 + length]
        if marker == 0xC4:
            dht = True
        if marker in (0xC0, 0xC2):
            n = segment[5]
            sampling = [(segment[7 + 3 * k] >> 4, segment[7 + 3 * k] & 15) for k in range(n)]
            sof = (marker, int.from_bytes(segment[3:5], 'big'), int.from_bytes(segment[1:3], 'big'), sampling)
        i += 2 + length


def _exif_orientation(data):
    """(offset of the EXIF Orientation value in the file, its byte order) or None without one."""
    i = 2
    while data[i + 1] != 0xDA:
        length = int.from_bytes(data[i + 2:i + 4], 'big')
        if data[i + 1] == 0xE1 and data[i + 4:i + 10] == b'Exif\x00\x00':
            tiff = i + 10
            order = {b'II': 'little', b'MM': 'big'}[data[tiff:tiff + 2]]
            ifd = tiff + int.from_bytes(data[tiff + 4:tiff + 8], order)
            for k in range(int.from_bytes(data[ifd:ifd + 2], order)):
                entry = ifd + 2 + 12 * k
                if int.from_bytes(data[entry:entry + 2], order) == 0x0112:
                    return entry + 8, order
        i += 2 + length
    return None


def _with_orientation(value) -> bytes:
    """The frozen EXIF fixture with its Orientation tag set to ``value`` (in memory only)."""
    offset, order = _exif_orientation(_jpeg(EXIF))
    data = bytearray(_jpeg(EXIF))
    data[offset:offset + 2] = value.to_bytes(2, order)
    return bytes(data)


def _matches(decoded, want) -> bool:
    return (decoded is not None and decoded.dtype == np.uint8 and list(decoded.shape) == want['shape']
            and _sha(decoded) == want['rgb_sha256'])


def test_the_fixtures_are_frozen_and_small():
    """Every JPEG named once, with the bytes its golden was recorded from; nothing else in the folder."""
    assert GOLDENS['v'] == 1 and len(NAMES) == 7
    files = sorted(p.name for p in FIXTURES.glob('*.jpg'))
    assert files == sorted(GOLDENS['fixtures'][n]['file'] for n in NAMES)
    for name in NAMES:
        assert hashlib.sha256(_jpeg(name)).hexdigest() == GOLDENS['fixtures'][name]['file_sha256'], name
    assert sum(len(_jpeg(n)) for n in NAMES) <= MAX_TOTAL_BYTES


def test_the_fixtures_are_the_kinds_the_cloud_receives():
    """640 x 480 like every camera image the cloud decodes; baseline 4:2:0 from the bridge, the Pi and
    the tower; one camera frame at 4:2:2 without DHT; one progressive frame; one bridge frame whose EXIF
    says Orientation 3 (turn by 180 degrees), and its golden is the plain frame's."""
    kinds = {}
    for name in NAMES:
        data = _jpeg(name)
        marker, width, height, sampling, dht = _frame_header(data)
        assert (width, height) == (640, 480), name
        assert GOLDENS['fixtures'][name]['shape'] == [480, 640, 3], name
        at = _exif_orientation(data)
        orientation = None if at is None else int.from_bytes(data[at[0]:at[0] + 2], at[1])
        kinds[name] = (marker, sampling[0], dht, orientation)
    baseline_420 = (0xC0, (2, 2), True, None)
    assert kinds == {
        'windows_bridge_q80': baseline_420, 'pi_image_transport_q95': baseline_420,
        'tower_outside_q80': baseline_420, 'tower_outside_q95': baseline_420,
        'camera_mjpeg_q90_422_nodht': (0xC0, (2, 1), False, None), 'progressive_q80': (0xC2, (2, 2), True, None),
        EXIF: (0xC0, (2, 2), True, 3),
    }
    assert _jpeg(EXIF)[2:] != _jpeg('windows_bridge_q80')[2:]
    assert GOLDENS['fixtures'][EXIF]['rgb_sha256'] == GOLDENS['fixtures']['windows_bridge_q80']['rgb_sha256']


@pytest.mark.parametrize('name', NAMES)
def test_the_cloud_decode_makes_the_golden_pixels(name):
    want = GOLDENS['fixtures'][name]
    height, width = want['shape'][:2]
    decoded = CE.decode_jpeg_rgb(_jpeg(name), width, height)
    assert decoded is not None and list(decoded.shape) == want['shape'] and decoded.dtype == np.uint8
    assert _sha(decoded) == want['rgb_sha256']


@pytest.mark.parametrize('orientation', range(1, 9))
def test_an_exif_orientation_never_turns_the_cloud_picture(orientation):
    """No robot applies a camera JPEG's EXIF orientation (the fleet's cv_bridge decodes with
    IMREAD_UNCHANGED, main's recorder with IMREAD_IGNORE_ORIENTATION), so the cloud must not apply it
    either: every orientation decodes to the plain, unturned picture. Applied, 2 to 4 would mirror or
    turn it and 5 to 8 would make it 480 wide (refused)."""
    want = GOLDENS['fixtures'][EXIF]
    decoded = CE.decode_jpeg_rgb(_with_orientation(orientation), 640, 480)
    assert decoded is not None and list(decoded.shape) == want['shape']
    assert _sha(decoded) == want['rgb_sha256']


def test_the_robots_cv_bridge_rgb8_decode_makes_the_golden_pixels():
    """The robot's local path (``DataConverter.compressed_image2cvmat(msg, 'rgb8')``), where it exists."""
    pytest.importorskip('cv_bridge')
    pytest.importorskip('sensor_msgs')
    from cv_bridge import CvBridge
    from sensor_msgs.msg import CompressedImage

    bridge = CvBridge()
    differ = []
    for name in NAMES:
        msg = CompressedImage()
        msg.format = 'jpeg'
        msg.data = _jpeg(name)
        if not _matches(bridge.compressed_imgmsg_to_cv2(msg, 'rgb8'), GOLDENS['fixtures'][name]):
            differ.append(name)
    for orientation in range(1, 9):       # the premise of the cloud's IMREAD_IGNORE_ORIENTATION
        msg = CompressedImage()
        msg.format = 'jpeg'
        msg.data = _with_orientation(orientation)
        if not _matches(bridge.compressed_imgmsg_to_cv2(msg, 'rgb8'), GOLDENS['fixtures'][EXIF]):
            differ.append(f'{EXIF} with orientation {orientation}')
    assert differ == []
