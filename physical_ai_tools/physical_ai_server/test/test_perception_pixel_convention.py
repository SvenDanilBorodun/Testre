#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The detector's pixel convention.

``pupil_apriltags`` counts a pixel's centre at ``i + 0.5``, OpenCV at ``i``, so ``Perception`` moves every corner by
exactly -0.5 px (``perception.DETECTOR_TO_OPENCV_PX``), wherever the tag lies in the picture, and reports a tag's centre
as the INTERSECTION OF THE DIAGONALS of those corners. How exactly small tags are read, and that no shift is left over:
``test_perception_corner_accuracy.py``.

The truth is always OpenCV's convention: a square drawn over the pixels
``a … a+n-1`` spans ``[a - 0.5, a + n - 0.5]``. The real-detector cases need
``pupil_apriltags`` (``pupil_required.require_pupil``).
"""

from __future__ import annotations

import threading

import cv2
import numpy as np
import pytest

from physical_ai_server.workflow.perception import Perception
from pupil_required import require_pupil


class _FakeTagResult:
    """One pupil_apriltags result, as the C detector returns it."""

    def __init__(self, center, corners, tag_id=20, decision_margin=90.0):
        self.center = np.asarray(center, dtype=np.float64)
        self.corners = np.asarray(corners, dtype=np.float64)
        self.tag_id = tag_id
        self.decision_margin = decision_margin


class _FakeDetector:
    def __init__(self, results):
        self._results = results

    def detect(self, gray):            # noqa: D401 - mimics pupil's signature
        return self._results


def _perception_with(results):
    p = Perception.__new__(Perception)
    p._apriltag_lock = threading.Lock()
    p._apriltag_detector = _FakeDetector(results)
    return p


def _diagonal_intersection(c):
    """Where the line through corners 0 and 2 meets the line through 1 and 3,
    by Cramer's rule on ``c0 + s (c2 - c0) = c1 + t (c3 - c1)``."""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = (tuple(map(float, row)) for row in c)
    ax, ay = x2 - x0, y2 - y0
    bx, by = x3 - x1, y3 - y1
    det = ax * (-by) - ay * (-bx)
    s = ((x1 - x0) * (-by) - (y1 - y0) * (-bx)) / det
    return x0 + s * ax, y0 + s * ay


# A general quadrilateral: its diagonal intersection is neither the mean of the
# corners nor the detector's own centre.
_QUAD = np.array([[212.0, 96.0], [101.0, 104.0], [92.0, 231.0], [237.0, 186.0]])


def test_centre_is_the_diagonal_intersection_of_the_corners():
    p = _perception_with([_FakeTagResult(center=(150.0, 150.0), corners=_QUAD + 0.5)])
    dets = p.detect(np.zeros((480, 640, 3), dtype=np.uint8), 'scene', 'apriltag')
    assert len(dets) == 1
    want = _diagonal_intersection(_QUAD)
    assert np.hypot(*(np.asarray(want) - np.mean(_QUAD, axis=0))) > 1.0    # the quad tells them apart
    assert dets[0].centroid_px == pytest.approx(want, abs=1e-9)
    assert all(isinstance(v, float) for v in dets[0].centroid_px)
    np.testing.assert_allclose(dets[0].corners_px, _QUAD, rtol=0, atol=1e-9)


@pytest.mark.parametrize('at', [2.5, 60.5], ids=['at the image edge', 'inside the image'])
def test_the_corners_are_the_detectors_own_moved_by_half_a_pixel(at):
    """The same rule everywhere in the picture, and nothing read from the picture itself: here a dark square drawn a
    pixel beside the corners, which a corner search would follow."""
    raw = at + np.array([[42.0, 0.0], [0.0, 0.0], [0.0, 42.0], [42.0, 42.0]])
    image = np.full((120, 160, 3), 235, np.uint8)
    a = int(at) + 1
    image[a:a + 42, a:a + 42] = 25
    p = _perception_with([_FakeTagResult(center=(at + 21.0, at + 21.0), corners=raw)])
    dets = p.detect(image, 'scene', 'apriltag')
    np.testing.assert_allclose(dets[0].corners_px, raw - 0.5, rtol=0, atol=1e-12)
    assert dets[0].centroid_px == pytest.approx((at + 20.5, at + 20.5), abs=1e-9)


def test_a_centre_the_corners_cannot_give_falls_back_to_the_shifted_detector_centre():
    """Corners whose diagonals do not cross (here: all four on one line) give
    no centre; the detector's own centre, moved by -0.5 px, stands in."""
    raw = np.array([[2.5, 30.5], [12.5, 30.5], [22.5, 30.5], [32.5, 30.5]])
    p = _perception_with([_FakeTagResult(center=(17.5, 30.7), corners=raw)])
    dets = p.detect(np.full((120, 160, 3), 235, np.uint8), 'scene', 'apriltag')
    assert dets[0].centroid_px == pytest.approx((17.0, 30.2), abs=1e-9)


# ── the real detector ────────────────────────────────────────────────────────
def _tag_image(n, blur, tag_id=7):
    dic = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36H11)
    img = np.full((400, 400), 255, np.uint8)
    a = 200 - n // 2
    img[a:a + n, a:a + n] = cv2.aruco.generateImageMarker(dic, tag_id, n)
    if blur:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


@pytest.fixture(scope='module')
def real_perception():
    require_pupil()
    p = Perception()
    assert p.apriltag_available()
    return p


@pytest.mark.parametrize('n, blur', [(160, 0.0), (160, 0.7), (80, 0.0), (80, 1.2)])
def test_the_real_detector_reports_an_upright_tag_centred_at_199_5(real_perception, n, blur):
    """Upright, its edges exactly on pixel borders: the detector's worst case, because it samples across an edge in
    quarter pixels and all samples of an edge then fall alike. Its centre is up to 0.22 px off here (bound: twice that);
    any other place or turn averages this out."""
    dets = real_perception.detect(_tag_image(n, blur), 'scene', 'apriltag')
    assert [d.aruco_id for d in dets] == [7]
    assert np.max(np.abs(np.asarray(dets[0].centroid_px) - 199.5)) < 0.45
