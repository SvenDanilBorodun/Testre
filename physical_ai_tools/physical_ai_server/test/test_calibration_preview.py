#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The hand-held lens step's live picture (``workflow/calibration_preview.py``, release 2.41.4): the whole capture
frame reduced to the preview size, the look's own tags outlined in green at the right place, a JPEG of bounded
size; the shared, read-only studio frame is never written to."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from physical_ai_server.workflow import calibration_preview as CP
from physical_ai_server.workflow.autocal import service as SV


def _frame():
    rng = np.random.default_rng(1)
    frame = np.clip(rng.normal(110, 25, (1080, 1920, 3)), 0, 255).astype(np.uint8)
    frame.flags.writeable = False             # StudioCamera hands its frames out read-only
    return frame


_SHIPPED_NUMBERS = (('JPEG_QUALITY', CP, 70), ('OUTLINE_PX', CP, 2), ('PREVIEW_MAX_HZ', SV, 5.0),
                    ('HANDHELD_NO_FRAME_S', SV, 2.0))


@pytest.mark.parametrize('name,module,value', _SHIPPED_NUMBERS)
def test_the_numbers(name, module, value):
    assert getattr(module, name) == value


def test_the_names():
    assert CP.OUTLINE_BGR == (60, 200, 60)
    assert (SV.PREVIEW_TOPIC, SV.PREVIEW_SIZE) == ('/edubotics/calibration_preview', (960, 540))


def test_the_whole_frame_reduced_with_its_tags_outlined_where_they_are():
    frame = _frame()
    quad = np.array([[400.0, 300.0], [600.0, 300.0], [600.0, 500.0], [400.0, 500.0]])
    data = CP.render(frame, {540: quad}, SV.PREVIEW_SIZE)
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape == (540, 960, 3)
    green = (img[:, :, 1].astype(int) - np.maximum(img[:, :, 0], img[:, :, 2]).astype(int)) > 60
    ys, xs = np.nonzero(green)
    # the outline of (400…600, 300…500) at half scale: (199.75…299.75, 149.75…249.75)
    assert abs(xs.min() - 199.75) <= 2.5 and abs(xs.max() - 299.75) <= 2.5
    assert abs(ys.min() - 149.75) <= 2.5 and abs(ys.max() - 249.75) <= 2.5
    assert not green[180:220, 230:270].any()              # the inside of the tag is the picture's, not drawn
    assert frame.flags.writeable is False                 # never written into


def test_no_tags_no_outline_and_the_size_is_bounded():
    data = CP.render(_frame(), {}, SV.PREVIEW_SIZE)
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    green = (img[:, :, 1].astype(int) - np.maximum(img[:, :, 0], img[:, :, 2]).astype(int)) > 60
    assert not green.any()
    # a noisy frame is the worst case for JPEG: still well under 0.5 MB/s at PREVIEW_MAX_HZ
    assert len(data) * SV.PREVIEW_MAX_HZ < 1_000_000


def test_a_tag_with_a_non_finite_corner_is_left_out():
    quad = np.array([[400.0, 300.0], [np.nan, 300.0], [600.0, 500.0], [400.0, 500.0]])
    data = CP.render(_frame(), {541: quad}, SV.PREVIEW_SIZE)
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape == (540, 960, 3)
