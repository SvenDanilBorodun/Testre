#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Kamera-Tafel through the REAL detector (release 2.41.4).

* The print file's own raster (``tools/generate_kamera_tafel.py``) read by ``Perception`` (the production path over
  ``pupil_apriltags``): exactly the 24 ids, each at its place and upright.
* Rendered views of that raster through a true Kannala–Brandt lens with decentering (``handheld_render``: the
  pixels cast through the lens onto the board, lens blur, sensor noise, the camera's JPEG), read by
  ``service.detect_tags`` as the node hands looks to the capture: the production detector's per-corner error is
  at most about 0.2 px rms (the number ``handheld_sim.DETECTOR_PX`` carries), a still view passes its own check, a
  board that still slides gets no photo, and the table plan's rendered photos (each spot laid with a student's
  error until the robot's match says in place) measure the lens through the capture and the solve.

Needs ``pupil_apriltags`` (``pupil_required.require_pupil``); CI sets ``EDUBOTICS_REQUIRE_PUPIL=1``.
"""

from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

import handheld_render as RD
import handheld_sim as HS
from physical_ai_server.workflow import scene_fixture as SF
from physical_ai_server.workflow.autocal import handheld as HH
from physical_ai_server.workflow.autocal import service as SV
from physical_ai_server.workflow.autocal import tags as TG
from pupil_required import require_pupil

W, H = 1920, 1080


@pytest.fixture(scope='module')
def perception():
    require_pupil()
    from physical_ai_server.workflow.perception import Perception
    p = Perception()
    assert p.apriltag_available()
    return p


def _lens():
    lens, _kit = HS.kit_lens('v1', 3)
    return lens


def _ordered(frame_tags):
    return HH.order_corners(HH.board_target(), {t: o.corners for t, o in frame_tags.items()})


def test_the_print_raster_decodes_to_the_24_ids_at_their_places(perception):
    gt = RD.GT
    raster = gt.render_sheet(gt.layout(), 200).index
    grey = np.where(raster == 1, 0, 255).astype(np.uint8)
    found = SV.detect_tags(perception, cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR)).tags
    assert sorted(found) == list(range(540, 564))
    k = 200 / 25.4
    expected = {tid: c for tid, c in SF.handheld_board_tag_corners()}
    for tid, obs in found.items():
        c = obs.corners
        centre = c.mean(axis=0)
        x, y = gt.BOARD_FRAME.frame_of_page((centre[0] + 0.5) / k, (centre[1] + 0.5) / k)
        ex = np.mean(np.asarray(expected[tid]), axis=0) * 1000.0
        assert math.hypot(x - ex[0], y - ex[1]) <= 0.3, tid
        top = (c[0] + c[1]) / 2.0 - centre                      # the detector's corners 0, 1 are the tag's top
        dx, dy = gt.BOARD_FRAME.frame_direction_of_page(top[0], top[1])
        assert abs(math.degrees(math.atan2(dy, dx))) < 2.0, tid


@pytest.mark.parametrize('u,v,d,edge,tilt', [(960, 540, 0.40, None, 0), (600, 400, 0.45, 'left', 35),
                                             (1400, 750, 0.50, 'top', 30)])
def test_a_rendered_still_view_measures_like_the_simulated_detector(perception, u, v, d, edge, tilt):
    """The production detector on a rendered still board: every tag seen, the per-corner error at most about 0.2 px
    rms (``handheld_sim.DETECTOR_PX``), the view's own check passes. The views are no nearer than 0.40 m (12 px per
    cell); the table plan shows the board at 5 to 9. On a tag much larger than that the lens visibly bends the edges
    the detector fits as straight lines."""
    lens = _lens()
    R, T = HS.facing(lens, u, v, d, edge=edge, tilt_deg=tilt, spin_deg=8)
    mo = RD.Motion(R, T)
    img = RD.render(lens, mo, RD.Board(), rng=np.random.default_rng(1))
    seen = SV.detect_tags(perception, img).tags
    assert len(seen) >= 22
    truth = RD.true_corners(lens, mo, RD.Board())
    err = np.concatenate([np.linalg.norm(TG.match_corners(o.corners, truth[t]) - truth[t], axis=1)
                          for t, o in seen.items()])
    rms = float(np.sqrt(np.mean(err ** 2)))
    assert 0.08 <= rms <= 0.40 and err.max() <= 1.0, (rms, err.max())       # measured: 0.17 to 0.195
    fit = HH.fit_view(HH.board_target(), *_ordered(seen))
    assert fit.ok and fit.rms_px <= 0.4, fit.rms_px


@pytest.mark.parametrize('speed_m_s', [0.0, 0.03, 0.2])
def test_a_board_still_sliding_gets_no_photo_and_a_resting_one_does(perception, speed_m_s):
    """The rest rule on real detections: a board in place that still slides (at 0.03 m/s about 60 px/s, seven times
    ``REST_PX_S``) gets no photo however well its tags decode. The photo's own check is no guard against motion: a
    smear is symmetric, the detector finds its middle and the view still fits. (The rest rule does not catch every
    motion either: a sway in step with the looks can pass both.) The same board at rest gets its photo."""
    lens, kit = HS.kit_lens('v1', 3)
    rng = np.random.default_rng(5)
    capture = HH.Capture('v1')
    R, T = HS.camera_pose(kit, capture.spot)
    v = speed_m_s * np.array([0.8, 0.6, 0.0])
    got = []
    for k in range(4):                                                   # four looks 0.2 s apart around the spot
        t = 0.2 * k
        img = RD.render(lens, RD.Motion(R, T + v * (t - 0.3), v=v), RD.Board(), exposure_s=1 / 30, rng=rng)
        got.append(capture.offer(SV.detect_tags(perception, img).tags, t))
    assert ('photo' in got) == (speed_m_s == 0.0), got


def test_the_rendered_table_plan_measures_the_lens(perception):
    """FAILS FIRST: the 8 spots of kit ``('v1', 3)``, each laid with the student's error (±4 cm, ±10°; a flat board
    at any spin) and laid again until the robot's match says in place, the print rendered still through the kit's
    true lens (one frame stands for its three looks 0.2 s apart) and read by the production detector, through the
    capture and the solve: the capture finishes, every gate, f within 0.5 %, the whole image within 3.5 px (p95;
    the rendered probe: worst 0.28 % / 2.52 px on 10 kit cameras)."""
    lens, kit = HS.kit_lens('v1', 3)
    rng = np.random.default_rng(3)
    capture = HH.Capture('v1')
    student = HS.TableStudent()
    t, frames = 0.0, 0
    while not capture.finished and frames < 80:
        placed, spin = HS.placed_spot(capture.spot, rng, student)
        R, T = HS.camera_pose(kit, placed, spin)
        img = RD.render(lens, RD.Motion(R, T), RD.Board(), exposure_s=0.033, rng=rng)
        frames += 1
        tags = SV.detect_tags(perception, img).tags
        for k in range(3):
            capture.offer(tags, t + 0.2 * k)
        t += 10.0
    assert capture.finished and capture.skipped == () and len(capture.photos) == 8, (frames, capture.status)
    assert all(p.rms_px <= HH.PHOTO_RMS_MAX_PX for p in capture.photos)
    result = HH.solve(capture.photos)
    assert result.ok and all(result.gates.values()), (result.code, result.rms_px)
    err = HS.lens_error(result.kb, lens)
    print(f'{frames} frames, photos {[round(p.rms_px, 3) for p in capture.photos]}, rms {result.rms_px:.3f} px, '
          f'f {100 * (result.kb["f"] - lens.f) / lens.f:+.2f} %, lens p95 {err[1]:.2f} px')
    assert abs(result.kb['f'] - lens.f) / lens.f <= 0.005 and err[1] <= 3.5, (result.kb, err)
