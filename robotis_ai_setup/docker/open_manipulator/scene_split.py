# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The tower scene camera's one derivation, shared by both capture owners.

TWIN MODULE. This file exists twice, byte for byte: ``gui/app/scene_split.py``
(the Windows GUI's copy) and ``docker/open_manipulator/scene_split.py`` (the
arm container's copy). A recording must not depend on which platform cut its
picture, so ``tests/test_scene_split_twin_lockstep.py`` fails when the two
differ. Edit one, copy it over the other. Imports: the standard library,
numpy and cv2 only, and numpy/cv2 only inside the functions that touch
pixels, so the profile reader, the JPEG header rules and the verifier also
work where OpenCV cannot load.

THE PROFILE. ``EDUBOTICS_SCENE_CAMERA_PROFILE`` is ``tower_v1`` or, for any
other value and for its absence, ``legacy`` (today's camera path, untouched).
With ``tower_v1`` one camera on the tower captures MJPEG 1920x1080 at 30 fps.
The recorded scene picture (the "outside" frame, camera id 1, wire unchanged)
is the 1440x1080 window at (300, 0) — the largest 4:3 window, full height
(2.41.14, decision D4: the real lens is narrower than the contract's first
one, and the V1's zone left the 1280x960 window) — reduced 2.25:1 to
640x480; Roboter Studio gets the camera's own frame on camera id 16 at most
15 Hz; a JSON state message rides camera id 17. ``profile_id`` names this
derivation (window, sizes, reduction, JPEG quality of the outside frame) for
the dataset stamp.

TWO DERIVATIONS, ONE STAGE 2. Stage 1 makes the half-size image (960x540):
``outside_from_jpeg`` decodes the camera's own JPEG at half size
(``IMREAD_REDUCED_COLOR_2``, no full decode; with ``IMREAD_IGNORE_ORIENTATION``,
so an EXIF orientation tag never turns or mirrors the picture: the cloud decode
and the recorder's cv_bridge never follow one either), ``outside_from_bgr`` reduces a
decoded frame 2:1 with ``INTER_AREA`` (the exact 2x2 block mean, rounded).
Stage 2 (``_stage2``) is SHARED: the crop 720x540 at (150, 0) of the
half-size image, reduced to 640x480 with ``STAGE2_INTERP``. So the two paths
differ only in stage 1 (a reduction of the whole window by 2.25 straight from
a decoded frame differed from the JPEG path by up to 39 levels on a tag
frame; through one stage 2 they differ by at most 2). A pixel (u, v) of the
outside frame is the capture pixel (2.25u + 300.625, 2.25v + 0.625): OpenCV's
area and linear centre convention through both stages,
2·(1.125u + 0.0625 + 150) + 0.5. The output is pinned bit for bit on CI's
OpenCV (the goldens in tests/test_scene_split.py); ``selftest()`` re-proves
the derivation with tolerances, and that a tag turns nothing, on whatever OpenCV build runs it, so a
rounding difference of one level never switches the camera off while a wrong
window does.

THE CAPTURE VERIFIER. ``CaptureVerifier`` is a pure state machine with the
time injected: closed -> opening -> verifying -> streaming -> fault. Only a
frame it releases (``frame()`` returns True, i.e. only in ``streaming``) may be
split into the outside frame or sent as the studio frame. Every frame is
checked; a passthrough frame must be a COMPLETE JPEG (decision D59: a lost
USB packet cuts a JPEG short, and OpenCV 4.6/4.10 still decode such a frame
to full size with black, garbage or the previous frame's rows). A refused
frame is dropped and counted (``dropped``, the state message's last key).
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import re
import struct
import time

# ---------------------------------------------------------------------------
# The profile key
# ---------------------------------------------------------------------------

PROFILE_LEGACY, PROFILE_TOWER = 'legacy', 'tower_v1'
# The one value table every reader of EDUBOTICS_SCENE_CAMERA_PROFILE uses.
PROFILE_VALUES = {'tower_v1': 'tower_v1', 'legacy': 'legacy'}
# What a raw value loses at both ends before the lookup: blanks and the quotes
# config_generator.upsert_env_var writes around every value.
_PROFILE_STRIP = ' \t\r\n\v\f"\''

# ---------------------------------------------------------------------------
# The geometry and the wire
# ---------------------------------------------------------------------------

CAPTURE_W, CAPTURE_H, CAPTURE_FPS = 1920, 1080, 30
# The recorded window (scene_fixture.OUTSIDE, held equal by tests/test_scene_split_contract_lockstep.py).
WINDOW_X0, WINDOW_Y0, WINDOW_W, WINDOW_H = 300, 0, 1440, 1080
OUT_W, OUT_H = 640, 480
OUTSIDE = f'{OUT_W}x{OUT_H}'
# Stage 1 makes the half-size image; stage 2 crops the window out of it and reduces it to the outside frame.
HALF_W, HALF_H = CAPTURE_W // 2, CAPTURE_H // 2
CROP_X0, CROP_W, CROP_H = WINDOW_X0 // 2, WINDOW_W // 2, WINDOW_H // 2
# Stage 2's interpolation, the ONE switch of the reduction: 'linear' (INTER_LINEAR), owner decision Q1 of 2026-12-21
# (the 2.41.14 window research: INTER_AREA cost about 9 times the stage-2 CPU for 0.14 dB before the codec, which
# removes 4-6 dB; W-G1 no longer picks it). 'area' (INTER_AREA) stays the one alternative, proven by the tests. It is
# part of PROFILE_STRING, so a switch names a new derivation and a new profile_id (one framing: the window is the
# same, scene_provenance.FRAMING_TEMPLATES names both). INTER_LINEAR gives the same bytes on every build the product
# runs (measured: CI's 4.10.0.84, the GUI's pin 5.0.0.93 on Linux x86_64, the Pi arm image's apt 4.6.0; the GUI's
# Windows wheel inspected, not run: an ipp HAL, no KleidiCV); only aarch64 wheels whose HAL is ARM's
# KleidiCV 26.x (OpenCV 5.0's aarch64 wheels), which no product image ships, round it at most one level apart in about
# half the pixels (plan folder probes/m_r5_selector_out.txt).
STAGE2_INTERP = 'linear'
_STAGE2_CV2_FLAG = {'area': 'INTER_AREA', 'linear': 'INTER_LINEAR'}
# The window must start on an even capture pixel (the half-size image's crop is then exactly the window), fill the
# capture's height (the self-test's vertical shift rolls the frame) and be 4:3 like the outside frame.
if not (WINDOW_X0 % 2 == 0 and WINDOW_Y0 == 0 and WINDOW_H == CAPTURE_H and WINDOW_W * OUT_H == WINDOW_H * OUT_W
        and 0 <= WINDOW_X0 and WINDOW_X0 + WINDOW_W <= CAPTURE_W and STAGE2_INTERP in _STAGE2_CV2_FLAG):
    raise AssertionError('scene_split: the window must be even, full height, 4:3 and inside the capture')
SCENE_CAM_ID, STUDIO_CAM_ID, STATE_CAM_ID, HELLO_CAM_ID = 1, 16, 17, 255
STUDIO_MAX_HZ = 15.0
HELLO = b'\x01'                  # payload of the hello frame AND the ingest's one-byte answer to it
# Must contain neither '/scene/image_raw' nor '/gripper/image_raw': the composes'
# healthchecks grep for those, and a studio stream must never satisfy them.
STUDIO_TOPIC = '/studio/tower/compressed'
STATE_TOPIC = '/edubotics/scene_camera_state'
STATE_SCHEMA = 1
STATE_MAX_BYTES = 4096           # the ingest node drops a larger state message
PLATFORMS = ('windows', 'pi')

# D59: below this a DECODED stream is refused as wrong_mode. YUY2 1080p, what the
# rate test exists to refuse, runs at 5 fps; a camera with automatic exposure
# halves its MJPEG rate in a dim room (30 -> 15), which revision 2's 20.0 refused.
MIN_MODE_FPS = 10.0
LOW_FPS = 27.0                   # below this the state says fps_low; the stream keeps running (C9)

PROFILE_STRING = (f'{PROFILE_TOWER}|{CAPTURE_W}x{CAPTURE_H}@{CAPTURE_FPS}|MJPG'
                  f'|window={WINDOW_X0},{WINDOW_Y0},{WINDOW_W},{WINDOW_H}'
                  f'|out={OUT_W}x{OUT_H}|reduce=half_crop_{STAGE2_INTERP}|q={{q}}')

# ---------------------------------------------------------------------------
# The verifier's states, faults and timings (spec 40 S1)
# ---------------------------------------------------------------------------

STATE_CLOSED, STATE_OPENING, STATE_VERIFYING, STATE_STREAMING, STATE_FAULT = (
    'closed', 'opening', 'verifying', 'streaming', 'fault')
STATES = (STATE_CLOSED, STATE_OPENING, STATE_VERIFYING, STATE_STREAMING, STATE_FAULT)
FAULT_NONE, FAULT_SELFTEST, FAULT_OPEN_FAILED, FAULT_WRONG_MODE, FAULT_NO_FRAMES, FAULT_BAD_FRAMES = (
    '', 'selftest', 'open_failed', 'wrong_mode', 'no_frames', 'bad_frames')
FAULTS = (FAULT_NONE, FAULT_SELFTEST, FAULT_OPEN_FAILED, FAULT_WRONG_MODE, FAULT_NO_FRAMES,
          FAULT_BAD_FRAMES)
VERIFY_FRAMES = 20               # passing frames that prove the mode ...
VERIFY_WINDOW_S = 3.0            # ... within this long after the FIRST frame, else wrong_mode
BAD_FRAMES_LIMIT = 15            # consecutive refused frames while streaming -> bad_frames
SILENCE_S = 2.0                  # this long without any frame after the first one -> no_frames
# The camera's own start-up: Media Foundation and V4L2 start the stream at the
# first read, and a UVC camera may take seconds for its first frame (sensor
# power-up, automatic exposure). Counted against SILENCE_S and the window, a
# working camera was switched off before it had sent anything (2.41.2). Ten
# seconds is OpenCV's own MSMF grab timeout.
FIRST_FRAME_WAIT_S = 10.0        # this long after the open without any frame -> no_frames
RETRY_FIRST_S, RETRY_MAX_S = 2.0, 10.0   # after a fault: 2, 4, 8, 10, 10 ... s
FPS_WINDOW_FRAMES = 31           # the measured rate spans the last 30 frame intervals

STATE_KEYS = ('v', 'profile', 'state', 'width', 'height', 'fps', 'fps_low', 'passthrough',
              'outside', 'profile_id', 'platform', 'fault', 'dropped')

# selftest() limits (2.41.14, the two-stage derivation). The reference is numpy's 2x2 block mean of the window (float)
# reduced by the same stage 2. Measured with BOTH stage-2 choices on the arm64 wheels 4.6.0, 4.10.0.84, 4.13.0.92 and
# 5.0.0.93 (docs/plans/2026-12-13-tower-two-tags/impl_2_41_13/probes/m_w1_selftest_limits_out.txt) and, for 'linear', in
# the Pi arm image (apt 4.6.0, aarch64) and on x86_64 5.0.0.93 (m_r5_selftest_limits_linux_out.txt): INTER_AREA reads
# the same on all, INTER_LINEAR the same everywhere except the arm64 5.0 wheel, whose HAL is KleidiCV 26.x and which no
# product build ships ("linear KleidiCV" below). Each limit keeps at least twice the worst measured value inside
# (a maximum is >= 2x the largest reading, a minimum <= half the smallest), so one level of rounding never switches
# the camera off while a moved window does. Re-measured with the EXIF flag and 'linear' shipping (round 4,
# probes/m_r4_selftest_limits_out.txt: the same readings); 'linear' binds, KleidiCV's bgr maximum 1.481 against 3.0:
#                              area (all)        linear       linear KleidiCV
#   bgr vs reference, max       0.994             0.998        1.481
#   bgr vs moved 1 px, mean     3.932             3.938        3.943   (smallest of the four moves)
#   jpeg vs reference, mean     0.915             0.950        0.964
#   jpeg vs moved 2 px, mean    7.868             7.882        7.885   (one half-size pixel; smallest of the four)
SELFTEST_JPEG_QUALITY = 90
SELFTEST_BGR_MAX_DIFF = 3.0      # outside_from_bgr vs the reference, every pixel
SELFTEST_BGR_MOVED_MIN = 1.9     # ... vs the window moved by one capture pixel, mean
SELFTEST_JPEG_MEAN_DIFF = 2.5    # outside_from_jpeg vs the reference, mean
SELFTEST_JPEG_MOVED_MIN = 3.9    # ... vs the window moved by one half-size pixel (two capture pixels), mean
# Every EXIF orientation but 1 (the identity): the self-test's JPEG tagged with each must give exactly its untagged
# outside frame (2.41.14, WP-1). One flag decides all seven on an OpenCV build; each is checked on the build that runs.
SELFTEST_EXIF_ORIENTATIONS = (2, 3, 4, 5, 6, 7, 8)

_SHIFTS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_PROFILE_ID_RE = re.compile(r'[0-9a-f]{12}')

# JPEG markers: RST0-7 and TEM stand alone, every other marker carries a length.
_STANDALONE = frozenset(range(0xD0, 0xD8)) | {0x01}
_SOF_WITH_SIZE = frozenset((0xC0, 0xC1, 0xC2))   # baseline, extended, progressive
_SOS = 0xDA
_NONE = frozenset()
_EOI = b'\xff\xd9'


class SplitError(ValueError):
    """A frame that is not the tower camera's 1920x1080 picture."""


def normalise_profile(value) -> str:
    """The profile a raw ``EDUBOTICS_SCENE_CAMERA_PROFILE`` value selects:
    blanks and quotes stripped at both ends, lower-cased, looked up in
    ``PROFILE_VALUES``; anything else, ``None`` and a non-string included, is
    ``legacy``."""
    if not isinstance(value, str):
        return PROFILE_LEGACY
    return PROFILE_VALUES.get(value.strip(_PROFILE_STRIP).lower(), PROFILE_LEGACY)


def profile_id(jpeg_quality: int) -> str:
    """The first 12 hex digits of the sha256 of ``PROFILE_STRING`` with the
    outside frame's JPEG quality: '9ea91e4e21e0' at 80 (Windows),
    '2596ef50c5e3' at 95 (Orange Pi) with stage 2 'linear' ('1c54ab754981' /
    '6fd28036e598' with 'area', never shipped). Until 2.41.12 the 1280x960
    window's derivation was '3efca10f3a05' / '8b7f72cb250c'
    (``scene_provenance.FRAMING_TEMPLATES`` names every one of them)."""
    if type(jpeg_quality) is not int or not 1 <= jpeg_quality <= 100:
        raise ValueError(f'a JPEG quality is an int in 1..100, not {jpeg_quality!r}')
    return hashlib.sha256(PROFILE_STRING.format(q=jpeg_quality).encode('utf-8')).hexdigest()[:12]


# ---------------------------------------------------------------------------
# The JPEG header rules (no decode)
# ---------------------------------------------------------------------------

def _frame_kind(frame):
    """('jpeg', bytes) for a passthrough sample, ('bgr', array) for a decoded
    frame, (None, None) for anything else. A passthrough sample is bytes,
    bytearray, memoryview or a 1-D / 1xN uint8 array (MSMF's raw sample); a
    decoded frame is an array with three dimensions."""
    if isinstance(frame, (bytes, bytearray)):
        return 'jpeg', frame
    if isinstance(frame, memoryview):
        return 'jpeg', frame.tobytes()
    try:
        import numpy
    except ImportError:
        return None, None
    if isinstance(frame, numpy.ndarray):
        if frame.ndim == 3:
            return 'bgr', frame
        if frame.dtype == numpy.uint8 and (frame.ndim == 1 or (frame.ndim == 2 and frame.shape[0] == 1)):
            return 'jpeg', frame.tobytes()
    return None, None


def _header_segment(data, wanted):
    """Walk a JPEG's marker segments from its SOI to the first marker in
    ``wanted`` or the first SOS, whichever comes first, and return
    ``(marker, i, length)`` with ``i`` the index of that segment's length
    field; ``None`` for a broken header. A run of FF fill bytes before a marker
    is skipped; RST0-7 and TEM have no length; any other marker is followed by
    a big-endian length L >= 2 that lies inside the data. An SOI or EOI before
    the first scan, a byte other than FF where a marker must start, a walk that
    leaves the data or a bad length make the header broken."""
    n = len(data)
    if n < 4 or data[0] != 0xFF or data[1] != 0xD8:
        return None
    i = 2
    while i < n:
        if data[i] != 0xFF:
            return None
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            return None
        marker = data[i]
        i += 1
        if marker in _STANDALONE:
            continue
        if marker == 0xD8 or marker == 0xD9:
            return None
        if i + 2 > n:
            return None
        length = (data[i] << 8) | data[i + 1]
        if length < 2 or i + length > n:
            return None
        if marker == _SOS or marker in wanted:
            return marker, i, length
        i += length
    return None


def _size(raw):
    found = _header_segment(raw, _SOF_WITH_SIZE)
    if found is None:
        return None
    marker, i, length = found
    if marker == _SOS or length < 8:
        return None
    return (raw[i + 5] << 8) | raw[i + 6], (raw[i + 3] << 8) | raw[i + 4]


def _complete(raw):
    found = _header_segment(raw, _NONE)
    if found is None:
        return False
    _, i, length = found
    sos_end = i + length
    return raw.rfind(_EOI, sos_end) > sos_end


def jpeg_size(data) -> tuple[int, int] | None:
    """``(width, height)`` from the first SOF0/SOF1/SOF2 segment, read without a
    decode; ``None`` when the header is broken or names another frame kind."""
    kind, raw = _frame_kind(data)
    if kind != 'jpeg':
        return None
    return _size(raw)


def jpeg_complete(data) -> bool:
    """True when the JPEG is whole (decision D59; spec 40 S1, revision 5): it
    starts with SOI, its header walks cleanly to the FIRST SOS, and an EOI
    (FF D9) lies strictly after that scan header. Entropy-coded data never holds FF D9 and an
    embedded thumbnail's own EOI sits inside an APP segment the walk skips, so
    a frame cut anywhere after its header has no EOI past the scan header;
    bytes after the EOI (zero padding, FF fill, anything a camera appends) keep
    a frame that decodes. An EOI right after the scan header is an empty scan,
    which is incomplete."""
    kind, raw = _frame_kind(data)
    if kind != 'jpeg':
        return False
    return _complete(raw)


# ---------------------------------------------------------------------------
# The two derivations
# ---------------------------------------------------------------------------

def _numpy_cv2():
    import numpy
    import cv2
    return numpy, cv2


def outside_from_jpeg(data):
    """The outside frame (480x640x3 uint8 BGR) from the camera's own JPEG:
    stage 1 is the half-size decode (960x540, an EXIF orientation ignored), then :func:`_stage2`. Raises
    ``SplitError`` unless the data is a complete 1920x1080 JPEG whose
    half-size decode is 960x540x3 (the header size is read too: 1919x1080 and
    1920x1079 also half-decode to 960x540)."""
    kind, raw = _frame_kind(data)
    if kind != 'jpeg':
        raise SplitError('not a JPEG sample')
    size = _size(raw)
    if size != (CAPTURE_W, CAPTURE_H):
        raise SplitError(f'the JPEG is {size}, not {CAPTURE_W}x{CAPTURE_H}')
    if not _complete(raw):
        raise SplitError('the JPEG is incomplete')
    np, cv2 = _numpy_cv2()
    try:
        # Never the EXIF orientation: a tag must not turn or mirror the picture (5-8 would also transpose it).
        half = cv2.imdecode(np.frombuffer(raw, np.uint8),
                            cv2.IMREAD_REDUCED_COLOR_2 | cv2.IMREAD_IGNORE_ORIENTATION)
    except cv2.error as exc:
        raise SplitError(f'the half-size decode failed: {exc}') from None
    if half is None or half.shape != (HALF_H, HALF_W, 3):
        raise SplitError(f'the half-size decode is {None if half is None else half.shape}')
    return _stage2(np, cv2, half)


def outside_from_bgr(frame):
    """The outside frame (480x640x3 uint8 BGR) from a decoded 1080x1920x3 uint8
    frame: stage 1 reduces the whole frame 2:1 with INTER_AREA (the rounded 2x2
    block mean, 960x540), then :func:`_stage2`. Raises ``SplitError`` for any
    other frame."""
    np, cv2 = _numpy_cv2()
    if (not isinstance(frame, np.ndarray) or frame.shape != (CAPTURE_H, CAPTURE_W, 3)
            or frame.dtype != np.uint8):
        shape = getattr(frame, 'shape', type(frame).__name__)
        raise SplitError(f'the frame is {shape}, not a {CAPTURE_H}x{CAPTURE_W}x3 uint8 image')
    half = cv2.resize(frame, (HALF_W, HALF_H), interpolation=cv2.INTER_AREA)
    return _stage2(np, cv2, half)


def _stage2(np, cv2, half):
    """Stage 2, the same for both derivations: the window's crop of the
    half-size image (``CROP_W`` x ``CROP_H`` at (``CROP_X0``, 0)) reduced to
    ``OUT_W`` x ``OUT_H`` with ``STAGE2_INTERP``."""
    return _stage2_crop(np, cv2, np.ascontiguousarray(half[0:CROP_H, CROP_X0:CROP_X0 + CROP_W]))


def _stage2_crop(np, cv2, crop):
    """Stage 2's reduction of a crop (any dtype cv2.resize takes) to the outside size."""
    return cv2.resize(crop, (OUT_W, OUT_H), interpolation=getattr(cv2, _STAGE2_CV2_FLAG[STAGE2_INTERP]))


# ---------------------------------------------------------------------------
# The self-test: the derivation on THIS OpenCV build, with tolerances
# ---------------------------------------------------------------------------

def selftest() -> str:
    """'' when both derivations behave on the running OpenCV build, else the
    reason (English, for the log). Never raises. Both capture owners run it
    once before they open the camera; a reason is the fault ``selftest``."""
    try:
        return _selftest()
    except Exception as exc:  # a broken build is a reason, never a crash of the capture owner
        return f'the self-test raised {type(exc).__name__}: {exc}'


def _selftest_frame(np):
    """A fixed 1080x1920x3 frame from a closed formula: channel c at pixel
    (x, y) is round(128 + 52 sin(2 pi x / 61 + 0.7 c) + 44 sin(2 pi y / 47 + 1.3 c)
    + 20 sin(2 pi (x + y) / 29)), every value inside 12..244."""
    x = np.arange(CAPTURE_W, dtype=np.float64)[None, :]
    y = np.arange(CAPTURE_H, dtype=np.float64)[:, None]
    diagonal = 20.0 * np.sin(2.0 * np.pi * (x + y) / 29.0)
    frame = np.empty((CAPTURE_H, CAPTURE_W, 3), np.uint8)
    for c in range(3):
        value = (128.0 + 52.0 * np.sin(2.0 * np.pi * x / 61.0 + 0.7 * c)
                 + 44.0 * np.sin(2.0 * np.pi * y / 47.0 + 1.3 * c) + diagonal)
        frame[:, :, c] = np.clip(np.rint(value), 0, 255)
    return frame


def _reference(np, cv2, frame, dx, dy):
    """The derivation of the frame moved by (dx, dy) capture pixels, computed
    another way: numpy's 2x2 block mean (unrounded, float) of the window, then
    the same stage-2 reduction. The window is full height, so a vertical move
    rolls the frame's rows; a horizontal one slices the window's columns."""
    w = np.roll(frame, -dy, axis=0)[:, WINDOW_X0 + dx:WINDOW_X0 + dx + WINDOW_W].astype(np.float64)
    half = (w[0::2, 0::2] + w[0::2, 1::2] + w[1::2, 0::2] + w[1::2, 1::2]) / 4.0
    return _stage2_crop(np, cv2, half)


def _exif_tagged(jpeg, orientation):
    """``jpeg`` with an APP1 Exif segment right after SOI whose IFD0 holds the
    Orientation tag (0x0112, SHORT) = ``orientation``."""
    tiff = (b'II*\x00' + struct.pack('<I', 8) + struct.pack('<H', 1)
            + struct.pack('<HHIHH', 0x0112, 3, 1, orientation, 0) + struct.pack('<I', 0))
    body = b'Exif\x00\x00' + tiff
    return jpeg[:2] + b'\xff\xe1' + struct.pack('>H', len(body) + 2) + body + jpeg[2:]


def _not_outside(np, out, name):
    if (not isinstance(out, np.ndarray) or out.shape != (OUT_H, OUT_W, 3)
            or out.dtype != np.uint8):
        return f'{name} returned {getattr(out, "shape", type(out).__name__)}, not {OUT_H}x{OUT_W}x3 uint8'
    return ''


def _selftest():
    np, cv2 = _numpy_cv2()
    frame = _selftest_frame(np)
    reference = _reference(np, cv2, frame, 0, 0)

    out = outside_from_bgr(frame)
    reason = _not_outside(np, out, 'outside_from_bgr')
    if reason:
        return reason
    out = out.astype(np.float64)
    worst = float(np.abs(out - reference).max())
    if worst > SELFTEST_BGR_MAX_DIFF:
        return (f'outside_from_bgr differs from the reference derivation by up to {worst:.2f} levels '
                f'(limit {SELFTEST_BGR_MAX_DIFF})')
    for dx, dy in _SHIFTS:
        moved = float(np.abs(out - _reference(np, cv2, frame, dx, dy)).mean())
        if moved < SELFTEST_BGR_MOVED_MIN:
            return (f'outside_from_bgr is within {moved:.2f} levels of the window moved by '
                    f'({dx}, {dy}) (at least {SELFTEST_BGR_MOVED_MIN} expected)')

    ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, SELFTEST_JPEG_QUALITY])
    if not ok:
        return 'cv2.imencode refused the self-test frame'
    encoded = encoded.tobytes()
    out = outside_from_jpeg(encoded)
    reason = _not_outside(np, out, 'outside_from_jpeg')
    if reason:
        return reason
    for orientation in SELFTEST_EXIF_ORIENTATIONS:
        try:
            tagged = outside_from_jpeg(_exif_tagged(encoded, orientation))
        except SplitError as exc:
            return f'outside_from_jpeg follows the EXIF orientation {orientation} on this OpenCV build: {exc}'
        if _not_outside(np, tagged, 'outside_from_jpeg') or not np.array_equal(tagged, out):
            return f'outside_from_jpeg follows the EXIF orientation {orientation} on this OpenCV build'
    out = out.astype(np.float64)
    mean = float(np.abs(out - reference).mean())
    if mean > SELFTEST_JPEG_MEAN_DIFF:
        return (f'outside_from_jpeg differs from the reference derivation by {mean:.2f} levels on '
                f'average (limit {SELFTEST_JPEG_MEAN_DIFF})')
    for dx, dy in _SHIFTS:
        moved = float(np.abs(out - _reference(np, cv2, frame, 2 * dx, 2 * dy)).mean())
        if moved < SELFTEST_JPEG_MOVED_MIN:
            return (f'outside_from_jpeg is within {moved:.2f} levels of the crop moved by '
                    f'({dx}, {dy}) (at least {SELFTEST_JPEG_MOVED_MIN} expected)')
    return ''


# ---------------------------------------------------------------------------
# The capture verifier
# ---------------------------------------------------------------------------

def _inspect(frame):
    """(kind, (width, height) or None, passes the frame check)."""
    kind, value = _frame_kind(frame)
    if kind == 'jpeg':
        size = _size(value)
        return kind, size, size == (CAPTURE_W, CAPTURE_H) and _complete(value)
    if kind == 'bgr':
        shape = value.shape
        size = (int(shape[1]), int(shape[0]))
        return kind, size, shape == (CAPTURE_H, CAPTURE_W, 3) and value.dtype.name == 'uint8'
    return None, None, False


class CaptureVerifier:
    """The capture owner's state machine (spec 40 S1); every method takes ``now``,
    a monotonic time in seconds.

    The owner calls ``opening(now)`` before it opens the device, then
    ``opened(now)`` or ``open_failed(now)``; ``frame(now, frame)`` for each
    frame read (``None`` for a read that returned nothing) and ``tick(now)``
    whenever it wakes without a frame. ``frame`` returns True only for a frame
    that may leave the capture site: one that passed the frame check while the
    verifier is ``streaming``. Only such a frame is split into the outside
    frame and sent as the studio frame. A frame the split still refuses is
    reported with ``split_failed(now)``. In ``fault`` the owner closes the
    device and opens it again once ``retry_due(now)``; ``selftest_failed`` is
    final. ``close(now)`` is the owner stopping.

    verifying: the first frame may take ``FIRST_FRAME_WAIT_S`` after the open
    (the camera's start-up), else ``no_frames``; within ``VERIFY_WINDOW_S`` of
    that FIRST frame, ``VERIFY_FRAMES`` frames must pass the frame check
    (passthrough: a complete 1920x1080 JPEG; decoded: a 1080x1920x3 uint8
    frame) and, for a decoded stream, arrive at ``MIN_MODE_FPS`` or faster;
    else ``wrong_mode``. The first passing frame freezes the kind (passthrough
    or decoded); a frame of the other kind is refused. streaming: every frame
    is checked again; a refused frame is dropped and counted;
    ``BAD_FRAMES_LIMIT`` refused frames in a row are ``bad_frames``. After the
    first frame, ``SILENCE_S`` without any frame is ``no_frames`` in both.
    After a fault the device is retried after 2, 4, 8, then every 10 s;
    reaching ``streaming`` starts that sequence over. ``opened_at``,
    ``first_frame_at`` and ``passed`` (frames that passed the check) describe
    the current open for a caller that reports what the camera did.
    """

    def __init__(self, platform: str, jpeg_quality: int):
        if platform not in PLATFORMS:
            raise ValueError(f'the platform is one of {PLATFORMS}, not {platform!r}')
        self.platform = platform
        self.profile_id = profile_id(jpeg_quality)
        self.state = STATE_CLOSED
        self.fault = FAULT_NONE
        self.generation = 0          # moves on every change of state or fault
        self.retry_at = None
        self.dropped = 0             # frames the check refused since the device was last opened
        self.passed = 0              # frames that passed the check since the device was last opened
        self.opened_at = None        # when the device was last opened, None before
        self.first_frame_at = None   # the first frame of this open, None while there is none
        self.width = None            # of the last frame seen, None while unknown
        self.height = None
        self.passthrough = None      # True: the camera's own JPEG; False: a decoded frame
        self._faults_in_a_row = 0
        self._start_session()

    # -- the owner's calls ------------------------------------------------

    def opening(self, now):
        if not (self.state == STATE_CLOSED
                or (self.state == STATE_FAULT and self.fault != FAULT_SELFTEST)):
            raise RuntimeError(f'cannot open from {self.state}/{self.fault or "-"}')
        self.retry_at = None
        self._set(STATE_OPENING, FAULT_NONE)

    def opened(self, now):
        self._require(STATE_OPENING)
        self.dropped = self.passed = 0
        self.opened_at, self.first_frame_at = now, None
        self.width = self.height = self.passthrough = None
        self._start_session()
        self._set(STATE_VERIFYING, FAULT_NONE)

    def open_failed(self, now):
        self._require(STATE_OPENING)
        self._fail(now, FAULT_OPEN_FAILED)

    def selftest_failed(self, now):
        self.retry_at = None
        self._set(STATE_FAULT, FAULT_SELFTEST)

    def close(self, now):
        if self.fault == FAULT_SELFTEST:
            return
        self.retry_at = None
        self._faults_in_a_row = 0
        self._set(STATE_CLOSED, FAULT_NONE)

    def retry_due(self, now) -> bool:
        return (self.state == STATE_FAULT and self.fault != FAULT_SELFTEST
                and self.retry_at is not None and now >= self.retry_at)

    def tick(self, now):
        if self.state not in (STATE_VERIFYING, STATE_STREAMING):
            return
        if self._last_frame_at is None:          # the camera is still starting
            if now - self.opened_at >= FIRST_FRAME_WAIT_S:
                self._fail(now, FAULT_NO_FRAMES)
        elif now - self._last_frame_at >= SILENCE_S:
            self._fail(now, FAULT_NO_FRAMES)
        elif self.state == STATE_VERIFYING and now >= self._deadline:
            self._fail(now, FAULT_WRONG_MODE)

    def frame(self, now, frame) -> bool:
        self.tick(now)
        if frame is None or self.state not in (STATE_VERIFYING, STATE_STREAMING):
            return False
        if self._last_frame_at is None:          # the first frame opens the window
            self.first_frame_at = now
            self._deadline = now + VERIFY_WINDOW_S
        self._last_frame_at = now
        kind, size, ok = _inspect(frame)
        self.width, self.height = size if size is not None else (None, None)
        if ok and self._kind is not None and kind != self._kind:
            ok = False
        if not ok:
            self._refused(now)
            return False
        self._run_at_release = self._bad_in_a_row
        self._bad_in_a_row = 0
        if self._kind is None:
            self._kind = kind
            self.passthrough = kind == 'jpeg'
        self.passed += 1
        self._times.append(now)
        if self.state == STATE_VERIFYING:
            self._good += 1
            if self._good < VERIFY_FRAMES:
                return False
            if not self.passthrough:
                rate = self._rate()
                if rate is None or rate < MIN_MODE_FPS:
                    self._fail(now, FAULT_WRONG_MODE)
                    return False
            self._faults_in_a_row = 0
            self._set(STATE_STREAMING, FAULT_NONE)
        return True

    def split_failed(self, now):
        """A released frame the split still refused: dropped and counted like a
        frame the check refused. Its release did not end the run of refused
        frames (nothing left), so the run goes on from where ``frame()`` found
        it, and ``BAD_FRAMES_LIMIT`` such frames in a row are ``bad_frames``."""
        if self.state == STATE_STREAMING:
            self._bad_in_a_row = max(self._bad_in_a_row, self._run_at_release)
            self._refused(now)

    # -- what the state message reports -----------------------------------

    @property
    def fps(self):
        """The measured rate of passing frames over the last 30 intervals while
        verifying or streaming, else None."""
        if self.state not in (STATE_VERIFYING, STATE_STREAMING):
            return None
        return self._rate()

    @property
    def fps_low(self) -> bool:
        fps = self.fps
        return fps is not None and fps < LOW_FPS

    def state_fields(self) -> dict:
        """The keyword arguments of ``state_message`` for this verifier."""
        fps = self.fps
        return {'profile': PROFILE_TOWER, 'state': self.state, 'width': self.width,
                'height': self.height, 'fps': None if fps is None else round(fps, 1),
                'fps_low': self.fps_low, 'passthrough': self.passthrough, 'outside': OUTSIDE,
                'profile_id': self.profile_id, 'platform': self.platform, 'fault': self.fault,
                'dropped': self.dropped}

    # -- inside -------------------------------------------------------------

    def _start_session(self):
        self._last_frame_at = None   # no frame yet: FIRST_FRAME_WAIT_S applies
        self._deadline = None        # set by the first frame
        self._good = 0
        self._bad_in_a_row = 0
        self._run_at_release = 0     # the run of refused frames the last released frame ended
        self._kind = None
        self._times = collections.deque(maxlen=FPS_WINDOW_FRAMES)

    def _rate(self):
        if len(self._times) < 2:
            return None
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0 else None

    def _refused(self, now):
        self.dropped += 1
        if self.state == STATE_STREAMING:
            self._bad_in_a_row += 1
            if self._bad_in_a_row >= BAD_FRAMES_LIMIT:
                self._fail(now, FAULT_BAD_FRAMES)

    def _fail(self, now, fault):
        self._faults_in_a_row += 1
        self.retry_at = now + min(RETRY_FIRST_S * 2 ** min(self._faults_in_a_row - 1, 8), RETRY_MAX_S)
        self._set(STATE_FAULT, fault)

    def _require(self, state):
        if self.state != state:
            raise RuntimeError(f'expected {state}, the verifier is {self.state}')

    def _set(self, state, fault):
        if (state, fault) != (self.state, self.fault):
            self.state, self.fault = state, fault
            self.generation += 1


# ---------------------------------------------------------------------------
# The studio stream's rate limit and the state message
# ---------------------------------------------------------------------------

class RateLimiter:
    """At most ``max_hz`` frames per second on average, one per slot of
    1 / max_hz, never a burst. The slots stay anchored to the first allowed
    frame, so a frame that arrives a little early for its slot is taken late
    in the slot rather than skipping to the next one: 30 fps with jitter
    becomes 15 Hz, not 10. After a gap of a whole slot the schedule restarts
    at the next frame. ``now`` defaults to ``time.monotonic()``."""

    def __init__(self, max_hz: float):
        if type(max_hz) not in (int, float) or not math.isfinite(max_hz) or max_hz <= 0:
            raise ValueError(f'max_hz is a positive finite number, not {max_hz!r}')
        self.max_hz = float(max_hz)
        self._period = 1.0 / self.max_hz
        self._next = None

    def allow(self, now=None) -> bool:
        if now is None:
            now = time.monotonic()
        if self._next is not None and now < self._next:
            return False
        if self._next is None or now - self._next >= self._period:
            self._next = now + self._period
        else:
            self._next += self._period
        return True


def _bad_state_field(key, value):
    if key == 'profile':
        return value not in PROFILE_VALUES.values()
    if key == 'state':
        return value not in STATES
    if key == 'fault':
        return value not in FAULTS
    if key == 'platform':
        return value not in PLATFORMS
    if key == 'profile_id':
        return type(value) is not str or not _PROFILE_ID_RE.fullmatch(value)
    if key == 'outside':
        return value != OUTSIDE
    if key in ('width', 'height'):
        return value is not None and (type(value) is not int or value < 0)
    if key == 'fps':
        return value is not None and (type(value) not in (int, float) or not math.isfinite(value)
                                      or value < 0)
    if key == 'fps_low':
        return type(value) is not bool
    if key == 'passthrough':
        return value is not None and type(value) is not bool
    return type(value) is not int or value < 0          # dropped


def state_message(**fields) -> bytes:
    """The camera state (camera id 17) as compact UTF-8 JSON, keys in the
    fixed order of ``STATE_KEYS`` with ``v`` = ``STATE_SCHEMA`` first and
    ``dropped`` last. Every other key must be given, and nothing else;
    a value of the wrong kind is refused."""
    expected = STATE_KEYS[1:]
    if set(fields) != set(expected):
        raise TypeError(f'state_message takes exactly {expected}; missing '
                        f'{sorted(set(expected) - set(fields))}, unknown {sorted(set(fields) - set(expected))}')
    for key in expected:
        if _bad_state_field(key, fields[key]):
            raise ValueError(f'state_message: {key}={fields[key]!r} is not allowed')
    message = {'v': STATE_SCHEMA}
    message.update((key, fields[key]) for key in expected)
    data = json.dumps(message, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')
    if len(data) > STATE_MAX_BYTES:
        raise ValueError(f'state_message is {len(data)} bytes, more than {STATE_MAX_BYTES}')
    return data
