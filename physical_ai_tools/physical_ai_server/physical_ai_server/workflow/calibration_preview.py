#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The hand-held lens step's live picture (release 2.41.4).

While „Kamera mit der Tafel vermessen“ runs, the calibration service hands the node every look's full capture
frame, the tags it recognised IN THAT FRAME and whether that look's board lay in place at the current spot;
:func:`render` reduces the whole frame to ``size`` (area interpolation, on a copy: the studio camera's frame is
shared and read-only), draws those tags' outlines and encodes a JPEG. The outline's colour is the student's „in
place“ signal: green (:data:`OUTLINE_BGR`) while the board lies where the glowing frame shows, orange
(:data:`OUTLINE_SEEN_BGR`) while it is only seen. The node publishes it as ``sensor_msgs/CompressedImage`` on
``autocal.service.PREVIEW_TOPIC + '/compressed'`` and the page streams it through web_video_server
(``type=ros_compressed``, the bytes passed through), so the picture and its outlines are one frame by construction.
The page draws the spot's ghost (the glowing frame) itself, from the state.

Bounded: one picture per look at most, at most ``PREVIEW_MAX_HZ`` (the service), 960 × 540 at
:data:`JPEG_QUALITY` — measured about 60–90 kB, under 0.5 MB/s at 5 Hz — and nothing outside the step.
"""

from __future__ import annotations

import numpy as np

JPEG_QUALITY = 70
OUTLINE_BGR = (60, 200, 60)          # the board lies in place: green
OUTLINE_SEEN_BGR = (0, 165, 255)     # the board is seen, not (yet) in place: orange
OUTLINE_PX = 2


def render(frame, tags, size, matched=False) -> bytes:
    """The JPEG bytes of ``frame`` (BGR, full resolution) reduced to ``size`` = ``(width, height)`` with the
    outline of every tag of ``tags`` (``{id: (4, 2) corners}`` in full-frame pixels, pixel centres on the
    integers) drawn in: green when ``matched`` (the look's board lay in place), else orange."""
    import cv2
    width, height = (int(v) for v in size)
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
    sx, sy = width / float(w), height / float(h)
    quads = []
    for corners in tags.values():
        c = np.asarray(corners, dtype=np.float64).reshape(4, 2)
        if not np.all(np.isfinite(c)):
            continue
        # a pixel centre u of the frame is (u + 0.5)·s − 0.5 in the reduced picture; 4 bits of sub-pixel shift
        p = ((c + 0.5) * (sx, sy) - 0.5) * 16.0
        quads.append(np.round(p).astype(np.int32).reshape(-1, 1, 2))
    if quads:
        cv2.polylines(small, quads, True, OUTLINE_BGR if matched else OUTLINE_SEEN_BGR, OUTLINE_PX, cv2.LINE_AA, 4)
    ok, buf = cv2.imencode('.jpg', small, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise ValueError('the preview did not encode')
    return buf.tobytes()
