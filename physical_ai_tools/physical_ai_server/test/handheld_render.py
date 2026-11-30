#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The printed Kamera-Tafel rendered through a true camera, pixel by pixel (release 2.41.4; test helper).

The board is the print file's own raster (``tools/generate_kamera_tafel.py`` at 300 dpi, loaded from the
repository) on cardboard reaching :data:`CARD_MM` beyond the sheet, seen by a ``handheld_sim.Lens`` (Kannala–Brandt
with decentering). Every image pixel is cast through the true lens (``ss`` × ``ss`` samples), meets the board's
surface (its bow included, two Newton steps), and takes the board's grey there: paper, ink, cardboard, or a thumb
(two thumbs in the white edge by default; one can be moved over a tag). The board moves during the frame: a pixel
of row ``v`` is exposed from ``v / H · readout_s`` for ``exposure_s`` (rolling shutter and motion blur,
``n_exp`` samples), the pose at time ``τ`` being ``exp([w]τ)·R0, T0 + v·τ`` (first order in the small motion).
Then the lens blur, the sensor noise and the camera's MJPEG (a JPEG round trip).

Only the board's bounding box is rendered; the rest of the frame is the table's grey. About 0.3–1.5 s a frame.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import importlib.util
import math
from pathlib import Path
import sys

import cv2
import numpy as np

_REPO = Path(__file__).resolve().parents[3]
_TOOLS = _REPO / 'tools'

W, H = 1920, 1080
PAPER, INK, CARD, SKIN, BACK = 228.0, 28.0, 150.0, 175.0, 92.0
CARD_MM = 6.0


def _generator():
    if str(_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TOOLS))
    if 'generate_kamera_tafel' in sys.modules:
        return sys.modules['generate_kamera_tafel']
    spec = importlib.util.spec_from_file_location('generate_kamera_tafel', _TOOLS / 'generate_kamera_tafel.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['generate_kamera_tafel'] = module
    spec.loader.exec_module(module)
    return module


GT = _generator()
RASTER_DPI = 300
_RASTER = GT.render_sheet(GT.layout(), RASTER_DPI).index        # palette index: 0 paper, 1 ink
_K = RASTER_DPI / 25.4
PAGE_W, PAGE_H = GT.PAGE_MM
OU, OV = GT.BOARD_FRAME.origin


def _rot_batch(rv):
    rv = np.asarray(rv, dtype=np.float64).reshape(-1, 3)
    th = np.linalg.norm(rv, axis=1)
    k = np.divide(rv, th[:, None], out=np.zeros_like(rv), where=th[:, None] > 1e-15)
    K = np.zeros((len(rv), 3, 3))
    K[:, 0, 1], K[:, 0, 2], K[:, 1, 0] = -k[:, 2], k[:, 1], k[:, 2]
    K[:, 1, 2], K[:, 2, 0], K[:, 2, 1] = -k[:, 0], -k[:, 1], k[:, 0]
    s, c = np.sin(th)[:, None, None], (1.0 - np.cos(th))[:, None, None]
    return np.eye(3)[None] + s * K + c * np.einsum('nij,njk->nik', K, K)


@dataclass
class Board:
    """The physical board: print scale ``(sx, sy)``, bow (``b_xx·(x/0.075)² + b_yy·(y/0.115)²``, metres) and the
    thumbs (board-frame centres, metres; ellipses of ``thumb_axes``)."""
    sx: float = 1.0
    sy: float = 1.0
    b_xx: float = 0.0
    b_yy: float = 0.0
    thumbs: list = field(default_factory=lambda: [(0.0, 0.132), (0.0, -0.132)])
    thumb_axes: tuple = (0.013, 0.010)

    def z(self, x, y):
        return self.b_xx * (x / 0.075) ** 2 + self.b_yy * (y / 0.115) ** 2


@dataclass
class Motion:
    """``R(τ) = exp([w]τ)·R0``, ``T(τ) = T0 + v·τ``; ``τ`` from the start of row 0's exposure."""
    R0: np.ndarray
    T0: np.ndarray
    v: np.ndarray = field(default_factory=lambda: np.zeros(3))
    w: np.ndarray = field(default_factory=lambda: np.zeros(3))


def shade(board: Board, x, y):
    """The grey of physical board points (metres); NaN beyond the cardboard."""
    xm, ym = x / board.sx * 1000.0, y / board.sy * 1000.0
    u, v = OU - ym, OV - xm
    on_page = (u >= 0) & (u < PAGE_W) & (v >= 0) & (v < PAGE_H)
    on_card = (u >= -CARD_MM) & (u < PAGE_W + CARD_MM) & (v >= -CARD_MM) & (v < PAGE_H + CARD_MM)
    col = np.clip((u * _K).astype(np.int64), 0, _RASTER.shape[1] - 1)
    row = np.clip((v * _K).astype(np.int64), 0, _RASTER.shape[0] - 1)
    g = np.where(on_page, np.where(_RASTER[row, col] == 1, INK, PAPER), CARD)
    for cx, cy in board.thumbs:
        g = np.where(((x - cx) / board.thumb_axes[0]) ** 2 + ((y - cy) / board.thumb_axes[1]) ** 2 <= 1.0, SKIN, g)
    return np.where(on_card, g, np.nan)


def _bbox(lens, motion, board, readout_s, exposure_s):
    hx, hy = (OV + CARD_MM) / 1000.0 * board.sx, (OU + CARD_MM) / 1000.0 * board.sy
    corners = np.array([[sx * hx, sy * hy, 0.0] for sx in (-1, 1) for sy in (-1, 1)])
    pts = []
    for tau in np.linspace(0.0, readout_s + exposure_s, 4):
        R = _rot_batch(motion.w * tau)[0] @ motion.R0
        X = np.einsum('ij,nj->ni', R, corners) + motion.T0 + motion.v * tau
        if np.any(X[:, 2] <= 0.0):
            return None
        pts.append(lens.project(X))
    pts = np.concatenate(pts)
    if not np.all(np.isfinite(pts)):
        return None
    u0, v0 = np.floor(pts.min(axis=0)) - 4
    u1, v1 = np.ceil(pts.max(axis=0)) + 4
    return int(max(u0, 0)), int(max(v0, 0)), int(min(u1, W)), int(min(v1, H))


def render(lens, motion: Motion, board: Board, *, exposure_s=0.02, readout_s=0.025, n_exp=3, ss=2,
           blur_px=0.7, noise=2.0, jpeg=90, rng=None):
    """A full 1920 × 1080 BGR frame."""
    rng = np.random.default_rng(0) if rng is None else rng
    img = np.full((H, W), BACK, dtype=np.float64)
    box = _bbox(lens, motion, board, readout_s, exposure_s)
    if box is not None and box[2] > box[0] and box[3] > box[1]:
        u0, v0, u1, v1 = box
        uu, vv = np.meshgrid(np.arange(u0, u1, dtype=np.float64), np.arange(v0, v1, dtype=np.float64))
        acc = np.zeros(uu.shape)
        for i in range(ss):
            for j in range(ss):
                pu, pv = uu + (i + 0.5) / ss - 0.5, vv + (j + 0.5) / ss - 0.5
                d = lens.ray(np.stack([pu, pv], axis=-1).reshape(-1, 2))
                ok = np.all(np.isfinite(d), axis=1)
                d = np.where(ok[:, None], d, 0.0)
                row_t = pv.ravel() / H * readout_s
                for k in range(n_exp):
                    t = row_t + (k + 0.5) / n_exp * exposure_s
                    wt = motion.w[None, :] * t[:, None]
                    a = np.einsum('ni,ij->nj', d - np.cross(wt, d), motion.R0)
                    T = motion.T0[None, :] + motion.v[None, :] * t[:, None]
                    b = np.einsum('ni,ij->nj', T - np.cross(wt, T), motion.R0)
                    with np.errstate(divide='ignore', invalid='ignore'):
                        lam = b[:, 2] / a[:, 2]
                        for _ in range(2):
                            xb, yb, zb = lam * a[:, 0] - b[:, 0], lam * a[:, 1] - b[:, 1], lam * a[:, 2] - b[:, 2]
                            lam = lam + (board.z(xb, yb) - zb) / a[:, 2]
                        xb, yb = lam * a[:, 0] - b[:, 0], lam * a[:, 1] - b[:, 1]
                        g = shade(board, xb, yb)
                    g = np.where(ok & (lam > 0.0) & np.isfinite(g), g, BACK).reshape(uu.shape)
                    acc += g
        img[v0:v1, u0:u1] = acc / (ss * ss * n_exp)
    if blur_px > 0:
        img = cv2.GaussianBlur(img, (0, 0), blur_px)
    img = np.clip(img + rng.normal(0.0, noise, img.shape), 0, 255).astype(np.uint8)
    bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if jpeg:
        _ok, buf = cv2.imencode('.jpg', bgr, [cv2.IMWRITE_JPEG_QUALITY, int(jpeg)])
        bgr = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    return bgr


def true_corners(lens, motion: Motion, board: Board, readout_s=0.025, exposure_s=0.02):
    """``{id: (4, 2)}``: each tag corner at the middle of its own row's exposure (``tag_corners_xy`` order)."""
    out = {}
    for tid, corners in GT.sf.handheld_board_tag_corners():
        P = np.array([(x * board.sx, y * board.sy, 0.0) for x, y in corners])
        P[:, 2] = board.z(P[:, 0], P[:, 1])
        uv = lens.project(np.einsum('ij,nj->ni', motion.R0, P) + motion.T0)
        for _ in range(2):
            t = uv[:, 1] / H * readout_s + exposure_s / 2.0
            X = np.stack([(_rot_batch(motion.w * ti)[0] @ motion.R0) @ p + motion.T0 + motion.v * ti
                          for p, ti in zip(P, t)])
            uv = lens.project(X)
        out[tid] = uv
    return out


def motion_at(pose_fn, t, dt=0.01):
    """The ``Motion`` of a pose function ``t -> (R, T)`` around ``t`` (finite differences over ``dt``)."""
    R0, T0 = pose_fn(t)
    R1, T1 = pose_fn(t + dt)
    from physical_ai_server.workflow.autocal import chain
    return Motion(R0, np.asarray(T0, dtype=np.float64), (np.asarray(T1) - T0) / dt, chain.rvec_of(R1 @ R0.T) / dt)
