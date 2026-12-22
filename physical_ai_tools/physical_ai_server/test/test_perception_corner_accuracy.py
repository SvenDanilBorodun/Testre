#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How exactly ``Perception`` reads small tags: the real detector on drawn tags of the sizes the tower camera sees.

The detector fits its corners to the tag's whole edges. A corner search on top of them (``cv2.cornerSubPix``) looks at a
square window around each corner, and on a tag of 4 to 7 px per cell that window also holds the tag's inner cells and,
on an object's label, the rim of its narrow white margin: it moves single corners by a pixel and more, which turns the
grasp and shifts it. These tests hold the RESULT, the tag's centre and its angle, so any such step fails them.

Each tag is drawn cell by cell through a perspective map at a random place, turn and tilt, every pixel the mean of
``SUPERSAMPLE``² samples, then blurred like the lens, sharpened like the tower camera sharpens (its pictures dip about
12 % below black beside an edge; the halo is what pulls a corner search along) and given sensor noise; the truth is the
map itself, in OpenCV's convention (pixel centres on the integers). Seeded, no file, no clock.
"""

from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

from physical_ai_server.workflow.perception import Perception
from pupil_required import require_pupil

SIZE = 112                     # the drawn picture, px
SUPERSAMPLE = 4                # samples per pixel and axis
PAPER, INK = 225.0, 30.0
VIEWS = 100                    # drawn views per case
SHARPEN, SHARPEN_RADIUS_PX = 1.0, 1.2      # an edge dips 12 % below black, as in the tower camera's own pictures

# The printed tags as the tower camera shows them: px per cell, white margin in cells, the grey around the label, and
# the largest angle error allowed (deg rms). Every case FAILS on an 11 x 11 px corner search: over 25 seeds the search
# read at least 0.82 / 0.46 / 0.21 / 0.20 / 0.38 deg (and the cube on a dark table 0.58 px off), the detector's own
# corners at most 0.13 / 0.13 / 0.09 / 0.08 / 0.13 deg. On a light table the two hardly differ, so it is no case.
PRINTS = {
    'object cube on a dark table': (4.7, 1.0, 40.0, 0.3),     # 24 mm on a 30 mm label: the narrowest margin
    'object cube on a wooden table': (4.7, 1.0, 120.0, 0.3),
    'scene mat': (5.9, 1.33, PAPER, 0.19),
    'tower fixture on its dark plate': (6.1, 1.6, 45.0, 0.17),
    'arm-check target, Kamera-Tafel': (4.0, 1.2, PAPER, 0.3),
}
CENTRE_RMS_MAX_PX = 0.2        # 2.7 times the worst of 25 seeds (0.072 px)
CENTRE_BIAS_MAX_PX = 0.05      # 7 times the worst of 25 seeds; the half pixel taken as 0.4 px gives 0.1


def _draw(tag_id, corners, margin_cells, surround, blur, sharpen, noise, rng) -> np.ndarray:
    """A BGR picture of the tag whose black square has the pixel ``corners`` (top left, top right, bottom right,
    bottom left as printed), on a white label ``margin_cells`` wider on each side, on a ground of grey ``surround``."""
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36H11)
    white = cv2.aruco.generateImageMarker(dictionary, tag_id, 8, borderBits=1) > 127
    cells = np.array([[0, 0], [8, 0], [8, 8], [0, 8]], dtype=np.float32)
    to_cells = cv2.getPerspectiveTransform(corners.astype(np.float32), cells)
    at = (np.arange(SIZE * SUPERSAMPLE) + 0.5) / SUPERSAMPLE - 0.5
    u, v = np.meshgrid(at, at)
    x, y, w = (a * u + b * v + c for a, b, c in to_cells)
    x, y, m = x / w, y / w, margin_cells
    col, row = np.floor(x).astype(int), np.floor(y).astype(int)
    label = (x >= -m) & (x <= 8 + m) & (y >= -m) & (y <= 8 + m)
    grey = np.where(label, PAPER, surround)
    tag = (col >= 0) & (col < 8) & (row >= 0) & (row < 8)
    grey[tag] = np.where(white[row[tag], col[tag]], PAPER, INK)
    grey = grey.reshape(SIZE, SUPERSAMPLE, SIZE, SUPERSAMPLE).mean(axis=(1, 3))
    grey = cv2.GaussianBlur(grey, (0, 0), blur)
    grey = grey + sharpen * (grey - cv2.GaussianBlur(grey, (0, 0), SHARPEN_RADIUS_PX))
    grey = grey + rng.normal(0.0, noise, grey.shape)
    return cv2.cvtColor(np.clip(np.round(grey), 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def _view(cell_px, rng) -> np.ndarray:
    """The four corners of a tag of about ``cell_px`` per cell: any place, any turn, tilted by up to 25°."""
    half = 4.0 * cell_px
    square = np.array([[-half, -half], [half, -half], [half, half], [-half, half]])
    turn, about, tilt = rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi), math.radians(rng.uniform(0, 25))
    c, s = math.cos(turn), math.sin(turn)
    p = square @ np.array([[c, s], [-s, c]])
    n = np.array([math.cos(about), math.sin(about)])
    along = p @ n
    depth = 1.0 + along * math.sin(tilt) / (100.0 * cell_px)      # about 0.6 m away in units of the tag
    p = (p + np.outer(along * (math.cos(tilt) - 1.0), n)) / depth[:, None]
    return p + SIZE / 2.0 + rng.uniform(-1.0, 1.0, 2)


def _crossing(c) -> np.ndarray:
    """Where the diagonals 0-2 and 1-3 meet."""
    s, _t = np.linalg.solve(np.stack([c[2] - c[0], c[1] - c[3]], axis=1), c[1] - c[0])
    return c[0] + s * (c[2] - c[0])


def _angle_error_deg(found, truth) -> float:
    """The turn between the two quads, read as the grasp reads it (the sum of the two edges along the tag's x)."""
    a, b = ((q[1] - q[0]) + (q[2] - q[3]) for q in (found, truth))
    return math.degrees(math.atan2(b[0] * a[1] - b[1] * a[0], float(a @ b)))


@pytest.fixture(scope='module')
def perception():
    require_pupil()
    p = Perception()
    assert p.apriltag_available()
    return p


def _errors(perception, name, blur=0.6, sharpen=SHARPEN, seed=7):
    """``(centre errors (n, 2) px, angle errors (n,) deg)`` over ``VIEWS`` drawn views; every tag must be found."""
    cell_px, margin_cells, surround, _angle_max = PRINTS[name]
    rng = np.random.default_rng([seed, int(100 * cell_px), int(surround), int(10 * blur)])
    centres, angles = [], []
    for _ in range(VIEWS):
        tag_id, truth = int(rng.integers(0, 400)), _view(cell_px, rng)
        picture = _draw(tag_id, truth, margin_cells, surround, blur, sharpen, 2.0, rng)
        found = [d for d in perception.detect(picture, 'scene', 'apriltag') if d.aruco_id == tag_id]
        assert len(found) == 1, tag_id
        corners = np.asarray(found[0].corners_px, dtype=np.float64)
        # the detector starts at another corner than the print's: the rotation of the order that fits best
        corners = min((np.roll(corners[::k], r, axis=0) for k in (1, -1) for r in range(4)),
                      key=lambda q: float(np.sum((q - truth) ** 2)))
        centres.append(np.asarray(found[0].centroid_px) - _crossing(truth))
        angles.append(_angle_error_deg(corners, truth))
    return np.array(centres), np.array(angles)


@pytest.mark.parametrize('name', PRINTS)
def test_a_small_tags_centre_and_angle_are_read_as_exactly_as_its_edges_give_them(perception, name):
    """FAILS, in every case, on a corner search over a fixed window: its search finds the rim of the white label or a
    cell of the tag, and the tag comes back turned, the cube's on a dark table by about 1° and half a pixel off."""
    centre, angle = _errors(perception, name)
    centre_rms = float(np.sqrt(np.mean(np.sum(centre ** 2, axis=1))))
    angle_rms = float(np.sqrt(np.mean(angle ** 2)))
    assert centre_rms <= CENTRE_RMS_MAX_PX and angle_rms <= PRINTS[name][3], (centre_rms, angle_rms)


def test_the_corners_lie_on_opencvs_pixel_convention_without_a_shift(perception):
    """Over many places and turns the centre's error has no mean, in a sharpened and in a soft picture: a wrong constant
    (−0.4 for the detector's half pixel) shifts every reading the same way and shows here, however small it is beside
    one reading's scatter. The accuracy cases above would let it pass."""
    centre = np.concatenate([_errors(perception, 'scene mat')[0],
                             _errors(perception, 'tower fixture on its dark plate', blur=1.0, sharpen=0.0)[0]])
    assert np.all(np.abs(centre.mean(axis=0)) <= CENTRE_BIAS_MAX_PX), centre.mean(axis=0)
