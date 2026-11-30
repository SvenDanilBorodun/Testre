#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Kamera-Tafel through the REAL detector (release 2.41.4).

* The print file's own raster (``tools/generate_kamera_tafel.py``) read by ``Perception`` (``pupil_apriltags`` with
  the production ``cornerSubPix`` refinement): exactly the 24 ids, each at its place and upright.
* Rendered views of that raster through a true Kannala–Brandt lens with decentering (``handheld_render``: the
  pixels cast through the lens onto the board, lens blur, sensor noise, the camera's JPEG), read by
  ``service.detect_tags`` as the node hands looks to the capture: the production detector's per-corner error is
  about 0.2 px rms (the number ``handheld_sim.DETECTOR_PX`` carries), a still view passes its own check, a view
  turned fast within its exposure does not, and fifteen rendered photos of the guided set measure the lens.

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


@pytest.mark.parametrize('u,v,d,edge,tilt', [(960, 540, 0.40, None, 0), (600, 400, 0.30, 'left', 35),
                                             (1400, 750, 0.50, 'top', 30)])
def test_a_rendered_still_view_measures_like_the_simulated_detector(perception, u, v, d, edge, tilt):
    """The production detector on a rendered still board: every tag seen, the per-corner error about 0.2 px rms
    (``handheld_sim.DETECTOR_PX``), the view's own check passes."""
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
    assert 0.08 <= rms <= 0.35 and err.max() <= 1.0, (rms, err.max())
    fit = HH.fit_view(HH.board_target(), *_ordered(seen))
    assert fit.ok and fit.rms_px <= 0.4, fit.rms_px


@pytest.mark.parametrize('seed', range(3))
def test_a_view_moving_within_its_exposure_fails_its_own_check(perception, seed):
    """A board still moving at 0.2 m/s while the frame is exposed and read (a hand that has not stopped; the
    steady rule never offers such a look, this is the second line): the smear shifts the corners unevenly and the
    rolling shutter shears the board, no one pose fits and the photo is refused — or too few tags decode."""
    lens = _lens()
    rng = np.random.default_rng(seed)
    R, T = HS.facing(lens, rng.uniform(800, 1100), rng.uniform(450, 650), 0.45, edge='left', tilt_deg=30)
    axis = rng.normal(size=3)
    mo = RD.Motion(R, T, v=0.2 * axis / np.linalg.norm(axis))
    img = RD.render(lens, mo, RD.Board(), exposure_s=1 / 30, rng=rng)
    seen = SV.detect_tags(perception, img).tags
    if len(seen) >= HH.BOARD_MIN_TAGS:
        fit = HH.fit_view(HH.board_target(), *_ordered(seen))
        assert not fit.ok and fit.rms_px > HH.PHOTO_RMS_MAX_PX, fit.rms_px


def test_fifteen_rendered_photos_of_the_guided_set_measure_the_lens(perception):
    """The guided student's photos (still), rendered and read by the production detector, through the capture
    and the solve: the lens within 0.5 % in f and 3.5 px over the whole image (p95; the 16 rendered sets of the
    2.41.4 simulation: median 1.3, p90 2.4, worst 4.3 px), every gate."""
    lens = _lens()
    rng = np.random.default_rng(4)
    capture = HH.Capture('v1')
    t = 0.0
    for _ in range(40):
        if capture.finished:
            break
        need = capture.next_need()
        R, T = _answer(lens, need, rng)
        img = RD.render(lens, RD.Motion(R, T), RD.Board(), rng=rng)      # a still board: one frame, four looks
        tags = SV.detect_tags(perception, img).tags
        for k in range(4):
            capture.offer(tags, t + 0.2 * k)
        t += 10.0
    assert capture.finished, capture.needs()
    result = HH.solve(capture.photos)
    assert result.ok, (result.code, result.rms_px)
    err = HS.lens_error(result.kb, lens)
    assert abs(result.kb['f'] - lens.f) / lens.f <= 0.005 and err[1] <= 3.5, (result.kb, err)
    assert result.rms_px <= HH.QUALITY_GOOD_PX


def _answer(lens, need, rng):
    d = rng.uniform(0.33, 0.45)
    u, v = W / 2 + rng.normal(0, 150), H / 2 + rng.normal(0, 90)
    if need is not None and need['kind'] == 'area':
        c, r = need['area']
        return HS.facing(lens, (c + rng.uniform(0.35, 0.65)) * W / 4, (r + rng.uniform(0.35, 0.65)) * H / 3, d)
    if need is not None and need['kind'] == 'tilt':
        return HS.facing(lens, u, v, d, edge=need['edge'], tilt_deg=rng.uniform(30, 40))
    if need is not None and need['kind'] == 'near':
        return HS.facing(lens, u, v, rng.uniform(0.27, 0.31))
    if need is not None and need['kind'] == 'far':
        return HS.facing(lens, u, v, rng.uniform(0.50, 0.55))
    return HS.facing(lens, u, v, d, edge=str(rng.choice(HH.TILT_EDGES)), tilt_deg=rng.uniform(15, 30))
