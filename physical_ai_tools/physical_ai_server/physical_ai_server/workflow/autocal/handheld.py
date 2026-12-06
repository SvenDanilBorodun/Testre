#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The hand-held lens calibration, „Kamera von Hand vermessen" (spec 40 S4, decision D9's fallback; redesigned
for release 2.41.4: the Kamera-Tafel).

The student holds a printed board in front of the tower camera; nobody presses anything during the photos and the
arm never moves.

* WHAT A VIEW SHOWS (:func:`targets`): the Kamera-Tafel (``scene_fixture.HANDHELD_BOARD``: 6 × 4 tags 540–563, one
  board for both arms, printed at any size), or — the fallback, so no school is stuck without a printer — this
  arm's clip-on target plate (``TARGET``, its own nine ids). A look shows the board when at least
  :data:`BOARD_MIN_TAGS` of its tags are seen, else the plate when at least :data:`PLATE_MIN_TAGS` of this arm's
  plate tags are; another arm's plate is never a view. A tag with a corner within :data:`EDGE_MARGIN_PX` of the
  image border is left out of the look (a tag cut by the border decodes with a wrong corner).
* THE PHOTO (:class:`Capture`): taken automatically once the board has stayed steady for :data:`STEADY_S` over at
  least :data:`STEADY_LOOKS` looks — between every two consecutive looks the median tag centre moved at most
  :data:`STEADY_PX_S` pixels per second (a hand's drift; the arm check's own still rule, ``still_between``,
  three looks within 0.4 px, is a resting arm's and stays the arm check's). The photo is the LAST look's corners
  alone (a hand drifts a few pixels in half a second; a median over the looks would mix poses). Every photo is
  checked on its own (:func:`fit_view`): its corners are fitted with a free focal length, ``k1``, ``k2``, its
  pose and, for the board, its own bow; a tag farther than :data:`TAG_DROP_PX` from that fit is dropped (at most
  :data:`MAX_TAG_DROPS`), and a photo whose fit RMS exceeds :data:`PHOTO_RMS_MAX_PX` is smeared and refused
  („Verwackelt – bitte noch einmal ruhig halten."). A photo counts only when it is NEW (its centre moved at least
  :data:`NEW_MOVE_PX`,
  its normal turned at least :data:`NEW_TILT_DEG` or its distance changed by :data:`NEW_DISTANCE_FRAC` against
  every earlier photo); after :data:`PHOTOS_REQUIRED` only when it fills a missing need; at most
  :data:`PHOTOS_MAX`.
* THE GUIDED SET (:func:`needs`): done when there are at least :data:`PHOTOS_REQUIRED` photos AND the detected
  CORNERS reached every one of the :data:`GRID_COLS` × :data:`GRID_ROWS` image areas (at least
  :data:`AREA_MIN_CORNERS` each: the image edges constrain ``k1``/``k2``), at least :data:`DISTANCE_PHOTOS` photos
  are near (≤ :data:`NEAR_MAX_M`) and as many far (≥ :data:`FAR_MIN_M`, the board's nominal distance), and at
  least :data:`TILT_PHOTOS` photo is tilted by :data:`TILT_MIN_DEG` against the optical axis in each of the four
  directions (fronto-parallel views cannot separate the focal length from the distance). The robot always names
  the next missing need (:meth:`Capture.next_need`): the missing area nearest the board, then a tilt, then near,
  then far, then more photos.
* THE HINT (:meth:`Capture.hint`): one code with its German sentence (``texts_de.HANDHELD_HINTS_DE``), chosen from
  what the last look saw; an event (a photo, a smeared or repeated one) is shown for :data:`HINT_EVENT_S`.
* THE SOLVE (:func:`solve`): the six lens parameters, one pose per photo and, for the board, a shared bow
  (``z = b_xx·x̂² + b_yy·ŷ² + b_xy·x̂·ŷ`` over the grid's half extents) and a shared print anisotropy (``x`` scaled
  by ``1 + a``); Levenberg–Marquardt from the nominal lens, each pose started from its own fit. A uniform print
  scale needs no parameter: every photo has its own pose, so it cannot be seen. Robust: while the worst photo's
  RMS exceeds both :data:`VIEW_DROP_FACTOR` × the median and :data:`VIEW_DROP_MIN_PX` it is dropped (at most
  :data:`MAX_VIEW_DROPS`) and the rest solved again; when the rest no longer completes the set the answer is
  ``needs_more`` (the service resumes the capture, at most :data:`MAX_RESUMES` times; after that ``not_flat``:
  every photo passed its own check, so photos out of line with the others show a board that changed its shape;
  a set of the rigid plate alone answers ``rms`` instead). Gates: RMS ≤ :data:`RMS_MAX_PX`, the bow at the grid's
  corners ≤ :data:`BOW_MAX_M` (else the board is not flat), and the arm check's lens gates (focal length,
  principal point, aspect, ``k``, valid field).

WHY THESE NUMBERS (the 2.41.4 simulation: kits of ``autocal_sim``, a hand model, the print rendered pixel by
pixel and read by the production detector; ``docs/CLAUDE-CHANGELOG.md`` has the measurements). A hand trying to
hold still drifts about 5–15 mm/s; at 30–60 cm that is 10–40 px/s, so :data:`STEADY_PX_S` lets a hand through while
a board still being moved (≥ 100 mm/s, ≥ 200 px/s) never is; at 50 px/s a 1/50 s exposure smears 1 px, which moved
the rendered corners by under 0.05 px rms. Still rendered photos fit their own model to 0.15–0.38 px (the near ones
highest), photos moving 0.1–0.2 m/s within the exposure to 0.5–2.3 px: :data:`PHOTO_RMS_MAX_PX`. The rendered
sessions' joint RMS was 0.16–0.21 px; :data:`RMS_MAX_PX` (kept from the plate step) leaves room for a real camera's
noise. Without tilted photos the focal length was off by up to 5 % (simulated); with the bow and the anisotropy as
parameters a 2–8 mm bent or 0.3–0.5 % stretched print measures like a perfect one, and a uniform scale 0.85–1.15
gives the same lens to the solver's tolerance.
* THE RESULT: :data:`FILE_NAME` beside ``arm_check.json`` (:func:`write`, :func:`read`, :func:`discard`), format
  :data:`FORMAT_VERSION` unchanged (the quality object gained keys, nothing else). The next arm check under the
  same ``camera_profile_id`` holds that lens fixed (``arm_check.run``'s ``lens_prior``, D89-1), a skipped arm
  check measures the camera with it (``camera_only``); a written arm check or a skip uses it up (the service).

Pure NumPy and the standard library.
"""

from __future__ import annotations

import math
import os
from typing import NamedTuple

import numpy as np

from physical_ai_server.workflow import scene_fixture as _sf
from physical_ai_server.workflow.autocal import arm_check as _ac
from physical_ai_server.workflow.autocal import chain, lm
from physical_ai_server.workflow.autocal import mat_check as _mc
from physical_ai_server.workflow.autocal import store as _store
from physical_ai_server.workflow.autocal import tags as _tags
from physical_ai_server.workflow.autocal import texts_de as _t
from physical_ai_server.workflow.autocal.camera_model import KB, LENS_FIELD_MIN_RAD, radial_map, valid_theta

# ── what a look shows ────────────────────────────────────────────────────────
BOARD_MIN_TAGS = 8
PLATE_MIN_TAGS = _ac.CAPTURE_MIN_TARGET_TAGS
EDGE_MARGIN_PX = 8.0

# ── the photo ────────────────────────────────────────────────────────────────
STEADY_S = 0.5
STEADY_LOOKS = 3
STEADY_PX_S = 50.0
TAG_DROP_PX = 1.0
MAX_TAG_DROPS = 3
PHOTO_RMS_MAX_PX = 0.5
NEW_MOVE_PX = 120.0
NEW_TILT_DEG = 10.0
NEW_DISTANCE_FRAC = 0.2
PHOTOS_REQUIRED = 15
PHOTOS_MAX = 40

# ── the guided set ───────────────────────────────────────────────────────────
GRID_COLS = 4
GRID_ROWS = 3
AREA_MIN_CORNERS = 16
TILT_MIN_DEG = 20.0
TILT_PHOTOS = 1
TILT_EDGES = ('left', 'right', 'top', 'bottom')     # the edge of the board (in the image) farther from the camera
NEAR_MAX_M = 0.35
FAR_MIN_M = 0.45
DISTANCE_PHOTOS = 2
HINT_EVENT_S = 1.5

# ── the table plan ───────────────────────────────────────────────────────────
SPOT_RAY_TOL_DEG = 5.0
SPOT_NORMAL_TOL_DEG = 15.0
SPOT_CLOSE_FACTOR = 2.0
SPOT_MIN_TAGS = 20
SPOT_ARM_CLEAR_M = 0.03
ARM_LINK_RADIUS_M = 0.035
SHEET_HALF_M = (0.105, 0.1485)      # the A4 sheet's half extents (x: half its height, y: half its width): page_mm / 2000
REST_PX_S = 8.0
REST_LOOKS = 3
REST_S = 0.4
PHOTO_TRIES = 3
MIN_PHOTOS = 6
MIN_STAND_PHOTOS = 4
VIEW_ROTATION_DEG = 180
_SIGHT_SHORT_M = 0.01               # a corner's line of sight ends this short of the corner (the board hides nothing)
_SHEET_SAMPLES = (7, 9)             # the sheet's sample points for the arm's clearance (along x, along y)

# ── the solve ────────────────────────────────────────────────────────────────
RMS_MAX_PX = 0.5
VIEW_DROP_FACTOR = 2.0
VIEW_DROP_MIN_PX = 0.35
MAX_VIEW_DROPS = 3
MAX_RESUMES = 2
BOW_MAX_M = 0.008
QUALITY_VERY_GOOD_PX = 0.25
QUALITY_GOOD_PX = 0.35

FILE_NAME = 'intrinsics_handheld.json'
FORMAT_VERSION = 1
_KB_KEYS = ('f', 'aspect', 'cx', 'cy', 'k1', 'k2')
_LENS0 = tuple(float(_sf.LENS_NOMINAL[k]) for k in ('f_px', 'aspect', 'cx', 'cy', 'k1', 'k2'))
_SIGMA = _ac.PIXEL_SIGMA


# ── the targets ──────────────────────────────────────────────────────────────
class Target(NamedTuple):
    """What a view can show: ``name`` (``'board'`` / ``'plate'``), its tag ``ids`` in model order, each tag's four
    model corners (``model[id]``, ``(4, 3)`` metres, ``tag_corners_xy`` order), the ``pitch_m`` the homography
    normalises by, the fewest tags a view of it needs and whether the solve gives it a bow and an anisotropy."""

    name: str
    ids: tuple
    model: dict
    pitch_m: float
    min_tags: int
    printed: bool


def _model(pairs):
    return {int(tid): np.array([(x, y, 0.0) for x, y in corners], dtype=np.float64) for tid, corners in pairs}


def _half_extents():
    b = _sf.HANDHELD_BOARD
    return ((b['rows'] - 1) / 2.0 * b['pitch_m'] + b['tag_size_m'] / 2.0,
            (b['cols'] - 1) / 2.0 * b['pitch_m'] + b['tag_size_m'] / 2.0)


_BOARD_HALF = _half_extents()   # (x, y) half extents of the tag grid: the bow's normalisation


def board_target() -> Target:
    pairs = _sf.handheld_board_tag_corners()
    return Target('board', tuple(t for t, _c in pairs), _model(pairs), _sf.HANDHELD_BOARD['pitch_m'],
                  BOARD_MIN_TAGS, True)


def plate_target(arm_key) -> Target:
    pairs = _sf.target_tag_corners(_sf.ARMS[arm_key])
    return Target('plate', tuple(t for t, _c in pairs), _model(pairs), _sf.TARGET['pitch_m'], PLATE_MIN_TAGS, False)


def targets(arm_key):
    """``(board, plate)``: the Kamera-Tafel and this arm's clip-on target plate."""
    return board_target(), plate_target(arm_key)


# ── geometry helpers ─────────────────────────────────────────────────────────
def _corners(obs) -> np.ndarray:
    return np.asarray(obs.corners if isinstance(obs, _tags.TagObs) else obs, dtype=np.float64).reshape(4, 2)


def _rotate(R, P):
    """``P·Rᵀ`` row by row (einsum: a tiny product never wakes a BLAS thread pool)."""
    return np.einsum('ij,nj->ni', R, P)


def _null_vector(M):
    """The unit vector ``h`` minimising ``|M·h|``: the eigenvector of ``MᵀM`` (formed by einsum) with the
    smallest eigenvalue. LAPACK's SVD of the tall ``M`` woke OpenBLAS's thread pool on every call — measured on
    the capture's per-look path, 18 s of other threads' CPU for 1 s of its own — so the tall product never goes
    to BLAS; a 9 × 9 symmetric eigenproblem does not wake it."""
    w, V = np.linalg.eigh(np.einsum('ki,kj->ij', M, M))
    return V[:, int(np.argmin(w))]


def _homography_2d(src, dst):
    """The 3 × 3 projective map of ``src`` (n, 2) onto ``dst`` (n, 2), n ≥ 4, by the normalised DLT."""
    def norm(P):
        m = P.mean(axis=0)
        s = math.sqrt(2.0) / max(float(np.mean(np.linalg.norm(P - m, axis=1))), 1e-12)
        return np.array([[s, 0.0, -s * m[0]], [0.0, s, -s * m[1]], [0.0, 0.0, 1.0]])
    Ts, Td = norm(src), norm(dst)
    a = np.einsum('ij,nj->ni', Ts, np.hstack([src, np.ones((len(src), 1))]))
    b = np.einsum('ij,nj->ni', Td, np.hstack([dst, np.ones((len(dst), 1))]))
    rows = []
    for (x, y, w), (u, v, z) in zip(a, b):
        rows.append([0.0, 0.0, 0.0, -z * x, -z * y, -z * w, v * x, v * y, v * w])
        rows.append([z * x, z * y, z * w, 0.0, 0.0, 0.0, -u * x, -u * y, -u * w])
    Hn = _null_vector(np.asarray(rows)).reshape(3, 3)
    s, mx, my = Td[0, 0], -Td[0, 2] / Td[0, 0], -Td[1, 2] / Td[1, 1]
    Td_inv = np.array([[1.0 / s, 0.0, mx], [0.0, 1.0 / s, my], [0.0, 0.0, 1.0]])
    return np.einsum('ij,jk,kl->il', Td_inv, Hn, Ts)


def _apply_h(Hm, P):
    q = np.einsum('ij,nj->ni', Hm, np.hstack([P, np.ones((len(P), 1))]))
    return q[:, :2] / q[:, 2:3]


def order_corners(target: Target, corners: dict):
    """``(ids, (4·n, 3) model points, (4·n, 2) pixels)`` of the seen tags in model order: each tag's corners put
    into the model's order against the projective map of the tag centres (A14), or ``None`` when the centres
    cannot be placed (fewer than four, or degenerate)."""
    ids = [tid for tid in target.ids if tid in corners]
    if len(ids) < 4:
        return None
    centres = [_tags.centre_from_corners(corners[tid]) for tid in ids]
    if any(c is None for c in centres):
        return None
    src = np.array([target.model[tid][:, :2].mean(axis=0) for tid in ids])
    try:
        Hm = _homography_2d(src, np.asarray(centres, dtype=np.float64))
    except np.linalg.LinAlgError:
        return None
    if not np.all(np.isfinite(Hm)):
        return None
    points, pixels = [], []
    for tid in ids:
        nominal = _apply_h(Hm, target.model[tid][:, :2])
        if not np.all(np.isfinite(nominal)):
            return None
        pixels.append(_tags.match_corners(corners[tid], nominal))
        points.append(target.model[tid])
    return tuple(ids), np.concatenate(points), np.concatenate(pixels)


def _homography_pose(points, pixels, lens, pitch):
    """A target pose ``(R, t)`` (``X_c = R·X + t``) from its homography (Zhang), the pixels unprojected through
    ``lens`` first (under the Kannala–Brandt model a plane does not image as a homography of pixels)."""
    rays = KB(*lens).unproject(pixels)
    xn, yn = rays[:, 0] / rays[:, 2], rays[:, 1] / rays[:, 2]
    X, Y = points[:, 0] / pitch, points[:, 1] / pitch
    one, zero = np.ones_like(X), np.zeros_like(X)
    M = np.vstack([np.stack([X, Y, one, zero, zero, zero, -xn * X, -xn * Y, -xn], axis=1),
                   np.stack([zero, zero, zero, X, Y, one, -yn * X, -yn * Y, -yn], axis=1)])
    Hm = _null_vector(M).reshape(3, 3)
    lam = 2.0 / (np.linalg.norm(Hm[:, 0]) + np.linalg.norm(Hm[:, 1]))
    if lam * Hm[2, 2] < 0.0:                     # the target lies in front of the camera
        lam = -lam
    # The nearest rotation to (r1, r2), symmetric in the two: orthonormalise their bisectors.
    r1, r2 = Hm[:, 0] / np.linalg.norm(Hm[:, 0]), Hm[:, 1] / np.linalg.norm(Hm[:, 1])
    if lam < 0.0:
        r1, r2 = -r1, -r2
    c, d = r1 + r2, r1 - r2
    c, d = c / np.linalg.norm(c), d / np.linalg.norm(d)
    x, y = (c + d) / math.sqrt(2.0), (c - d) / math.sqrt(2.0)
    R = np.stack([x, y, np.cross(x, y)], axis=1)
    return R, lam * Hm[:, 2] * pitch


def _bow_z(points, b):
    """The bow's height of model points: ``b_xx·x̂² + b_yy·ŷ² + b_xy·x̂·ŷ`` over the grid's half extents."""
    x, y = points[:, 0] / _BOARD_HALF[0], points[:, 1] / _BOARD_HALF[1]
    return b[0] * x * x + b[1] * y * y + b[2] * x * y


def _project(points, R, t, f, a, cx, cy, k1, k2):
    X = _rotate(R, points) + t
    rho = np.hypot(X[:, 0], X[:, 1])
    r = radial_map(np.arctan2(rho, X[:, 2]), k1, k2)
    s = np.divide(r, rho, out=np.zeros_like(rho), where=rho > 0.0)
    return np.stack([f * X[:, 0] * s + cx, a * f * X[:, 1] * s + cy], axis=-1)


# ── one photo, checked on its own ────────────────────────────────────────────
class ViewFit(NamedTuple):
    """A view's own fit: ``ok``, the tags kept (model order), their model points and pixels, the RMS (px), the
    pose ``(R, t)`` and the tags dropped from it."""

    ok: bool
    ids: tuple
    points: np.ndarray
    pixels: np.ndarray
    rms_px: float
    R: np.ndarray
    t: np.ndarray
    dropped: tuple


def _fit_once(target, points, pixels):
    """``(params, R, t, residual (n, 2))``: f, k1, k2, the pose and (for the board) its own bow."""
    R0, t0 = _homography_pose(points, pixels, _LENS0, target.pitch_m)
    nb = 3 if target.printed else 0
    p0 = np.concatenate([[_LENS0[0], 0.0, 0.0], np.zeros(nb), chain.rvec_of(R0), t0])
    steps = np.concatenate([[0.5, 1e-3, 1e-3], np.full(nb, 1e-5), np.full(6, 1e-5)])
    _f, a, cx, cy, _k1, _k2 = _LENS0

    def proj(p):
        P = points
        if nb:
            P = points.copy()
            P[:, 2] = _bow_z(points, p[3:6])
        return _project(P, chain.rodrigues(p[3 + nb:6 + nb]), p[6 + nb:9 + nb], p[0], a, cx, cy, p[1], p[2])

    sol = lm.solve(lambda p: (proj(p) - pixels).ravel() / _SIGMA, p0, steps, max_iter=40)
    return sol.p, chain.rodrigues(sol.p[3 + nb:6 + nb]), sol.p[6 + nb:9 + nb].copy(), proj(sol.p) - pixels


def fit_view(target: Target, ids, points, pixels) -> ViewFit:
    """The photo's own check: the fit, the worst tag dropped while it is farther than :data:`TAG_DROP_PX` (at most
    :data:`MAX_TAG_DROPS`, never below ``min_tags``), ``ok`` when the RMS is at most :data:`PHOTO_RMS_MAX_PX`."""
    ids = list(ids)
    points, pixels = np.asarray(points, dtype=np.float64), np.asarray(pixels, dtype=np.float64)
    dropped = []
    while True:
        _p, R, t, e = _fit_once(target, points, pixels)
        per_tag = np.linalg.norm(e, axis=1).reshape(-1, 4).mean(axis=1)
        k = int(np.argmax(per_tag))
        if per_tag[k] <= TAG_DROP_PX or len(dropped) >= MAX_TAG_DROPS or len(ids) - 1 < target.min_tags:
            break
        dropped.append(ids.pop(k))
        keep = np.ones(len(points), dtype=bool)
        keep[4 * k:4 * k + 4] = False
        points, pixels = points[keep], pixels[keep]
    rms = math.sqrt(float(np.mean(np.sum(e * e, axis=1))) / 2.0)
    ok = bool(math.isfinite(rms) and rms <= PHOTO_RMS_MAX_PX and np.all(np.isfinite(t)))
    return ViewFit(ok, tuple(ids), points, pixels, rms, R, t, tuple(dropped))


# ── a photo ──────────────────────────────────────────────────────────────────
class Photo(NamedTuple):
    """A photo of the set: what it showed (``target``), its tags, model points and pixels (model order), its own
    fit's RMS and pose, its tilt against the optical axis (deg) and the edge farther from the camera (``None``
    below :data:`TILT_MIN_DEG`), its nominal distance (m, the target printed at 100 %), the centre of its corners
    (px), the corners per image area and the tags its own check dropped."""

    target: str
    ids: tuple
    points: np.ndarray
    pixels: np.ndarray
    rms_px: float
    R: np.ndarray
    t: np.ndarray
    tilt_deg: float
    tilt_edge: str | None
    distance_m: float
    centre_px: tuple
    areas: dict
    dropped: tuple
    spot: str = ''


def tilt_of(R):
    """``(tilt deg, edge)``: the angle between the target's normal (away from the camera) and the optical axis,
    and the edge of the target in the image that lies farther from the camera — the one to hold LOWER (the camera
    looks down) — or ``None`` below :data:`TILT_MIN_DEG`."""
    n = -np.asarray(R, dtype=np.float64)[:, 2]          # the printed side faces the camera: its normal away from it
    if n[2] < 0.0:
        n = -n
    tilt = math.degrees(math.acos(max(-1.0, min(1.0, float(n[2])))))
    if tilt < TILT_MIN_DEG:
        return tilt, None
    # z = (c − nx·x − ny·y)/nz on the plane: the side toward −x is farther when nx > 0.
    if abs(n[0]) >= abs(n[1]):
        return tilt, ('left' if n[0] > 0.0 else 'right')
    return tilt, ('top' if n[1] > 0.0 else 'bottom')


def area_of(u, v, width, height):
    return (min(max(int(u * GRID_COLS / width), 0), GRID_COLS - 1),
            min(max(int(v * GRID_ROWS / height), 0), GRID_ROWS - 1))


def make_photo(target: Target, fit: ViewFit, width, height, spot='') -> Photo:
    """The photo of a view that passed its own check, taken at the plan's spot ``spot`` (its name; ``''``: none).
    Its pose (the tilt, the distance, the solve's start) is the homography pose under the NOMINAL lens: the own
    fit's focal length is free, and for a view facing the camera focal length and distance trade off, so its
    distance could be anything."""
    R, t = _homography_pose(fit.points, fit.pixels, _LENS0, target.pitch_m)
    tilt, edge = tilt_of(R)
    areas: dict = {}
    for u, v in fit.pixels:
        key = area_of(float(u), float(v), width, height)
        areas[key] = areas.get(key, 0) + 1
    centre = fit.pixels.mean(axis=0)
    return Photo(target.name, fit.ids, fit.points, fit.pixels, fit.rms_px, R, t, tilt, edge,
                 float(np.linalg.norm(t)), (float(centre[0]), float(centre[1])), areas, fit.dropped, str(spot))


def _normal(R):
    n = -np.asarray(R)[:, 2]
    return n if n[2] >= 0.0 else -n


def is_new(photo: Photo, photos) -> bool:
    """True when ``photo`` differs from every earlier photo: another target, its centre moved at least
    :data:`NEW_MOVE_PX`, its normal turned at least :data:`NEW_TILT_DEG` or its distance changed by at least
    :data:`NEW_DISTANCE_FRAC`."""
    for other in photos:
        if other.target != photo.target:
            continue
        moved = math.hypot(photo.centre_px[0] - other.centre_px[0], photo.centre_px[1] - other.centre_px[1])
        turned = math.degrees(math.acos(max(-1.0, min(1.0, float(_normal(photo.R) @ _normal(other.R))))))
        ratio = abs(photo.distance_m - other.distance_m) / max(other.distance_m, 1e-9)
        if moved < NEW_MOVE_PX and turned < NEW_TILT_DEG and ratio < NEW_DISTANCE_FRAC:
            return False
    return True


# ── the table plan: where the board rests ───────────────────────────────────
class Spot(NamedTuple):
    """One resting place of the board on the table, in the fixture frame F (metres, degrees). ``kind``
    ``'flat'``: lying, printed side up, its centre at ``(x_m, y_m)``, the sheet's top toward the robot (−x).
    ``'stand'``: on its long bottom edge (the foot), the foot's middle at ``(x_m, y_m)``, its printed side facing
    the camera's foot (``scene_fixture.LENS_F``'s x, y) turned by ``turn_deg`` (counter-clockwise from above) and
    leaning back so that its normal stands ``lean_deg`` above the table (90 would be flat)."""

    name: str
    kind: str
    x_m: float
    y_m: float
    turn_deg: float = 0.0
    lean_deg: float = 90.0


# The pinned plan in the student's order (one side, then the other; on each side the flat spot first, then three
# standing ones at nearly the same place, turned three ways) and its reserves. Why these: the module docstring.
SPOTS = (
    Spot('P1', 'flat', 0.10, -0.25),
    Spot('P2', 'stand', 0.05, -0.25, 0.0, 30.0),
    Spot('P3', 'stand', 0.05, -0.30, 40.0, 30.0),
    Spot('P4', 'stand', 0.15, -0.30, -40.0, 50.0),
    Spot('P5', 'flat', 0.10, 0.35),
    Spot('P6', 'stand', 0.05, 0.25, -40.0, 30.0),
    Spot('P7', 'stand', 0.05, 0.20, 40.0, 30.0),
    Spot('P8', 'stand', 0.20, 0.25, 0.0, 50.0),
)
RESERVE_SPOTS = (
    Spot('R1', 'stand', 0.10, -0.20, 0.0, 50.0),
    Spot('R2', 'stand', 0.05, 0.25, 0.0, 30.0),
    Spot('R3', 'stand', 0.05, 0.30, 40.0, 50.0),
    Spot('R4', 'stand', 0.20, 0.25, -40.0, 50.0),
)
SPOTS_BY_NAME = {s.name: s for s in SPOTS + RESERVE_SPOTS}

# The sheet's corners in the board frame B: top-left, top-right, bottom-right, bottom-left on the sheet (x toward
# the sheet's top, y toward its left edge).
_SHEET_CORNERS_B = np.array([(SHEET_HALF_M[0], SHEET_HALF_M[1], 0.0), (SHEET_HALF_M[0], -SHEET_HALF_M[1], 0.0),
                             (-SHEET_HALF_M[0], -SHEET_HALF_M[1], 0.0), (-SHEET_HALF_M[0], SHEET_HALF_M[1], 0.0)])


def _board_corners_b() -> np.ndarray:
    """``(96, 3)`` the board's tag corners in B, model order (row-major over the tags, ``tag_corners_xy`` each)."""
    target = board_target()
    return np.concatenate([target.model[tid] for tid in target.ids])


_BOARD_CORNERS_B = _board_corners_b()


def _board_R(normal, top) -> np.ndarray:
    """The board's rotation: its columns the board's x (``top``, made ⟂ ``normal``), y = z × x and z (``normal``)."""
    z = np.asarray(normal, dtype=np.float64)
    z = z / np.linalg.norm(z)
    x = np.asarray(top, dtype=np.float64)
    x = x - z * float(x @ z)
    x = x / np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z], axis=1)


def _foot_azimuth_deg(spot) -> float:
    """The azimuth (F, degrees) from the spot to the camera's foot."""
    return math.degrees(math.atan2(_sf.LENS_F[1] - spot.y_m, _sf.LENS_F[0] - spot.x_m))


def spot_pose(spot, base_axis_x) -> tuple:
    """``(R, c)`` of the board resting at ``spot`` in W (= F + ``(base_axis_x, 0, 0)``): R's columns the board's
    x, y, z axes (the sheet's top, its left edge, out of the printed side), ``c`` the sheet's centre (metres).
    A flat board's spin is free on the table; this is its pose with the sheet's top toward −x."""
    off = np.array([float(base_axis_x), 0.0, 0.0])
    if spot.kind == 'flat':
        return _board_R((0.0, 0.0, 1.0), (-1.0, 0.0, 0.0)), np.array([spot.x_m, spot.y_m, 0.0]) + off
    if spot.kind != 'stand':
        raise ValueError(f'not a spot kind: {spot.kind!r}')
    psi = math.radians(_foot_azimuth_deg(spot) + spot.turn_deg)
    lam = math.radians(spot.lean_deg)
    normal = np.array([math.cos(psi) * math.cos(lam), math.sin(psi) * math.cos(lam), math.sin(lam)])
    top = np.array([-math.cos(psi) * math.sin(lam), -math.sin(psi) * math.sin(lam), math.cos(lam)])
    c = np.array([spot.x_m, spot.y_m, 0.0]) + top * SHEET_HALF_M[0]
    return _board_R(normal, top), c + off


def spot_in_camera(spot, kind) -> tuple:
    """``(R_p, t_p)``: the board at ``spot`` in the CONTRACT camera's frame (``mat_check.contract_camera`` of arm
    ``kind``; ``X_c = R_p·X_B + t_p``, metres)."""
    ax = chain.BASE_AXIS_X[kind]
    R, c = spot_pose(spot, ax)
    R0, t0 = _mc.contract_camera(ax)
    return np.einsum('ij,jk->ik', R0, R), np.einsum('ij,j->i', R0, c) + t0


def spot_footprint_f(spot) -> np.ndarray:
    """``(4, 2)`` the sheet's corners projected on the table (F, x and y, metres): a standing spot's foot first —
    ``[bottom-left, bottom-right, top-right, top-left]`` —, a flat spot's ``[top-left, top-right, bottom-right,
    bottom-left]``."""
    R, c = spot_pose(spot, 0.0)
    corners = c + np.einsum('ij,nj->ni', R, _SHEET_CORNERS_B)
    order = (3, 2, 1, 0) if spot.kind == 'stand' else (0, 1, 2, 3)
    return corners[list(order), :2].copy()


def spot_facing_deg(spot):
    """The azimuth (F, degrees, −180 … 180) the printed side of a standing spot faces (its normal's horizontal
    part); ``None`` for a flat spot."""
    if spot.kind == 'flat':
        return None
    R, _c = spot_pose(spot, 0.0)
    return math.degrees(math.atan2(R[1, 2], R[0, 2]))


def spot_outline_px(spot, kind):
    """The ghost of ``spot`` in the CAPTURE picture of arm ``kind``'s contract camera with the nominal lens:
    ``{'sheet': [[u, v] × 4], 'foot': [[u, v] × 2] | None}`` (pixels, the sheet's top-left, top-right,
    bottom-right, bottom-left; a standing spot's foot = [bottom-left, bottom-right]), or ``None`` when a point is
    not finite."""
    ax = chain.BASE_AXIS_X[kind]
    R, c = spot_pose(spot, ax)
    R0, t0 = _mc.contract_camera(ax)
    uv = _mc.project(c + np.einsum('ij,nj->ni', R, _SHEET_CORNERS_B), R0, t0, _LENS0)
    if not np.all(np.isfinite(uv)):
        return None
    sheet = [[float(u), float(v)] for u, v in uv]
    return {'sheet': sheet, 'foot': [sheet[3], sheet[2]] if spot.kind == 'stand' else None}


def _arm_polyline(kind, joints) -> np.ndarray:
    """``(P, 3)`` the arm's link points in W (``chain.link_points``, the base on the plate)."""
    pts = np.asarray(chain.link_points(kind, tuple(float(v) for v in joints), n=6), dtype=np.float64).reshape(-1, 3)
    return pts + np.array([0.0, 0.0, _sf.LIFT_M])


def _segment_distances(p1, q1, p2, q2) -> np.ndarray:
    """``(N, M)``: the exact distance between every segment ``p1[i]–q1[i]`` and every segment ``p2[j]–q2[j]``
    (the clamped closest points; degenerate segments are points)."""
    eps = 1e-15
    p1, q1, p2, q2 = (np.asarray(v, dtype=np.float64) for v in (p1, q1, p2, q2))
    r = p1[:, None, :] - p2[None, :, :]
    d1, d2 = np.broadcast_arrays((q1 - p1)[:, None, :], (q2 - p2)[None, :, :])

    def dot(u, v):
        return np.einsum('nmk,nmk->nm', u, v)
    a, e, f, c, b = dot(d1, d1), dot(d2, d2), dot(d2, r), dot(d1, r), dot(d1, d2)
    a_ok, e_ok = a > eps, e > eps
    a_s, e_s = np.where(a_ok, a, 1.0), np.where(e_ok, e, 1.0)
    den = a * e - b * b
    s = np.where(den > eps, np.clip((b * f - c * e) / np.where(den > eps, den, 1.0), 0.0, 1.0), 0.0)
    t = (b * s + f) / e_s
    low, high = t < 0.0, t > 1.0
    s = np.where(low, np.clip(-c / a_s, 0.0, 1.0), np.where(high, np.clip((b - c) / a_s, 0.0, 1.0), s))
    t = np.clip(t, 0.0, 1.0)
    s = np.where(e_ok, s, np.clip(-c / a_s, 0.0, 1.0))           # p2–q2 a point
    t = np.where(e_ok, t, 0.0)
    t = np.where(a_ok, t, np.where(e_ok, np.clip(f / e_s, 0.0, 1.0), 0.0))   # p1–q1 a point
    s = np.where(a_ok, s, 0.0)
    gap = (r + d1 * s[..., None]) - d2 * t[..., None]
    return np.sqrt(np.einsum('nmk,nmk->nm', gap, gap))


def spot_seen_tags(spot, kind, joints=None, *, margin_px=EDGE_MARGIN_PX) -> int:
    """How many of the board's 24 tags arm ``kind``'s contract camera (nominal lens) sees at ``spot``: all four
    corners finite and inside the CAPTURE picture with ``margin_px`` to spare, and — ``joints`` (the arm's five
    joints, radians) given — none of their lines of sight from the lens (each ending :data:`_SIGHT_SHORT_M` short
    of its corner) passes within :data:`ARM_LINK_RADIUS_M` of a segment of the arm's link polyline."""
    ax = chain.BASE_AXIS_X[kind]
    R, c = spot_pose(spot, ax)
    R0, t0 = _mc.contract_camera(ax)
    P = c + np.einsum('ij,nj->ni', R, _BOARD_CORNERS_B)
    uv = _mc.project(P, R0, t0, _LENS0).reshape(-1, 4, 2)
    w, h, m = float(_sf.CAPTURE['width']), float(_sf.CAPTURE['height']), float(margin_px)
    with np.errstate(invalid='ignore'):
        ok = (np.all(np.isfinite(uv), axis=(1, 2)) & (uv[..., 0].min(axis=1) > m) & (uv[..., 1].min(axis=1) > m)
              & (uv[..., 0].max(axis=1) < w - 1.0 - m) & (uv[..., 1].max(axis=1) < h - 1.0 - m))
    if joints is not None:
        C = _mc.camera_centre(R0, t0)
        d = P - C
        end = C + d * (1.0 - _SIGHT_SHORT_M / np.linalg.norm(d, axis=1))[:, None]
        arm = _arm_polyline(kind, joints)
        dist = _segment_distances(np.broadcast_to(C, P.shape), end, arm[:-1], arm[1:])
        ok &= ~(dist < ARM_LINK_RADIUS_M).any(axis=1).reshape(-1, 4).any(axis=1)
    return int(np.count_nonzero(ok))


def spot_arm_clearance_m(spot, kind, joints) -> float:
    """The smallest distance (metres) from the sheet at ``spot`` (7 × 9 sample points of the whole sheet) to the
    arm's link polyline at ``joints``, minus :data:`ARM_LINK_RADIUS_M`; ``inf`` with the joints unknown."""
    if joints is None:
        return math.inf
    ax = chain.BASE_AXIS_X[kind]
    R, c = spot_pose(spot, ax)
    a = np.linspace(-SHEET_HALF_M[0], SHEET_HALF_M[0], _SHEET_SAMPLES[0])
    b = np.linspace(-SHEET_HALF_M[1], SHEET_HALF_M[1], _SHEET_SAMPLES[1])
    S = (c + a[:, None, None] * R[:, 0] + b[None, :, None] * R[:, 1]).reshape(-1, 3)
    arm = _arm_polyline(kind, joints)
    return float(_segment_distances(S, S, arm[:-1], arm[1:]).min()) - ARM_LINK_RADIUS_M


def spot_usable(spot, kind, joints) -> bool:
    """A spot the arm at ``joints`` leaves usable: at least :data:`SPOT_MIN_TAGS` tags seen and the arm at least
    :data:`SPOT_ARM_CLEAR_M` away; every spot with the joints unknown (nothing to judge)."""
    if joints is None:
        return True
    return (spot_seen_tags(spot, kind, joints) >= SPOT_MIN_TAGS
            and spot_arm_clearance_m(spot, kind, joints) >= SPOT_ARM_CLEAR_M)


def plan_with_reserves(kind, joints) -> tuple:
    """``(plan, spare reserves)``: :func:`active_plan` and the usable reserves it did not use (the capture keeps
    them for a skipped spot)."""
    usable = [r for r in RESERVE_SPOTS if spot_usable(r, kind, joints)]
    plan = []
    for spot in SPOTS:
        if spot_usable(spot, kind, joints):
            plan.append(spot)
            continue
        free = [r for r in usable if r not in plan]
        pick = next((r for r in free if (r.y_m < 0.0) == (spot.y_m < 0.0)), None) or next(iter(free), None)
        if pick is not None:
            plan.append(pick)
    return tuple(plan), tuple(r for r in usable if r not in plan)


def active_plan(kind, joints) -> tuple:
    """The spots of one run for arm ``kind`` standing at ``joints`` (its five joints, radians; ``None``: unknown):
    :data:`SPOTS` in order, a spot the arm leaves unusable (:func:`spot_usable`) replaced in its place by the first
    usable reserve not yet used on the same side (the sign of y), else on either side, else left out."""
    return plan_with_reserves(kind, joints)[0]


def _angle_deg(a, b) -> float:
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    return math.degrees(math.atan2(float(np.linalg.norm(np.cross(a, b))), float(a @ b)))


def spot_match(spot, kind, R_det, t_det) -> tuple:
    """``(ray_deg, normal_deg)``: how far the detected board pose ``(R_det, t_det)`` (camera frame, the homography
    pose under the nominal lens) lies from ``spot`` seen by the contract camera — the angle between the sheet
    centre's directions from the lens (a print scale only scales ``t_det``: the match does not see the print size)
    and between the printed side's normals (a flat board's spin is free)."""
    R_p, t_p = spot_in_camera(spot, kind)
    R_det = np.asarray(R_det, dtype=np.float64)
    return _angle_deg(t_det, t_p), _angle_deg(R_det[:, 2], R_p[:, 2])


def match_state(ray_deg, normal_deg) -> str:
    """``'in_place'`` within :data:`SPOT_RAY_TOL_DEG` and :data:`SPOT_NORMAL_TOL_DEG`, ``'close'`` within
    :data:`SPOT_CLOSE_FACTOR` times both, else ``'off'``."""
    if ray_deg <= SPOT_RAY_TOL_DEG and normal_deg <= SPOT_NORMAL_TOL_DEG:
        return 'in_place'
    if ray_deg <= SPOT_CLOSE_FACTOR * SPOT_RAY_TOL_DEG and normal_deg <= SPOT_CLOSE_FACTOR * SPOT_NORMAL_TOL_DEG:
        return 'close'
    return 'off'


def enough(photos) -> bool:
    """D7: at least :data:`MIN_PHOTOS` photos, at least :data:`MIN_STAND_PHOTOS` of them not on a flat spot (a
    photo without a spot counts as standing)."""
    photos = list(photos)
    standing = sum(1 for p in photos if getattr(SPOTS_BY_NAME.get(p.spot), 'kind', None) != 'flat')
    return len(photos) >= MIN_PHOTOS and standing >= MIN_STAND_PHOTOS


# ── the guided set ───────────────────────────────────────────────────────────
def area_counts(photos) -> dict:
    out = {(c, r): 0 for r in range(GRID_ROWS) for c in range(GRID_COLS)}
    for p in photos:
        for key, n in p.areas.items():
            out[key] = out.get(key, 0) + n
    return out


def needs(photos) -> dict:
    """What the set still lacks: ``areas`` (missing areas, row-major), ``tilts`` (missing edges, in
    :data:`TILT_EDGES` order), ``near`` / ``far`` (photos still missing) and ``photos`` (still missing)."""
    counts = area_counts(photos)
    tilts = {e: sum(1 for p in photos if p.tilt_edge == e) for e in TILT_EDGES}
    near = sum(1 for p in photos if p.distance_m <= NEAR_MAX_M)
    far = sum(1 for p in photos if p.distance_m >= FAR_MIN_M)
    return {'areas': [k for k in sorted(counts, key=lambda k: (k[1], k[0])) if counts[k] < AREA_MIN_CORNERS],
            'tilts': [e for e in TILT_EDGES if tilts[e] < TILT_PHOTOS],
            'near': max(0, DISTANCE_PHOTOS - near), 'far': max(0, DISTANCE_PHOTOS - far),
            'photos': max(0, PHOTOS_REQUIRED - len(photos))}


def complete(photos) -> bool:
    n = needs(photos)
    return not (n['areas'] or n['tilts'] or n['near'] or n['far'] or n['photos'])


def fills_a_need(photo: Photo, photos) -> bool:
    n = needs(photos)
    counts = area_counts(photos)
    if any(counts[k] < AREA_MIN_CORNERS and photo.areas.get(k, 0) > 0 for k in n['areas']):
        return True
    if photo.tilt_edge is not None and photo.tilt_edge in n['tilts']:
        return True
    if n['near'] and photo.distance_m <= NEAR_MAX_M:
        return True
    return bool(n['far'] and photo.distance_m >= FAR_MIN_M)


# ── the capture ──────────────────────────────────────────────────────────────
class _Look(NamedTuple):
    stamp: float
    target: str
    centres: dict


class Capture:
    """The guided hand-held capture of one step (see the module docstring). ``offer(tags, stamp)`` takes one look's
    detections (``{tag id: corners or TagObs}``) and the time its frame was taken; it answers ``'photo'``,
    ``'blurred'``, ``'same'``, ``'unneeded'`` or ``None``."""

    def __init__(self, arm_key, *, image_size=(1920, 1080)) -> None:
        self.board, self.plate = targets(arm_key)
        self.width, self.height = (int(v) for v in image_size)
        self.photos: list = []
        self.rejected = {'blurred': 0, 'same': 0, 'unneeded': 0}
        self._streak: list = []
        self._event = None           # (code, fields, until)
        self._seen = None            # (target name or None, tags seen, centre px or None, steady)
        self.looks = 0
        self.last_tags: dict = {}    # the last look's usable tags of the board and this arm's plate (the picture)

    # -- what the set lacks --
    @property
    def finished(self) -> bool:
        return complete(self.photos)

    def needs(self) -> dict:
        return needs(self.photos)

    def next_need(self):
        """``{'kind': 'area', 'area': (c, r)}`` (the missing area nearest the board's centre, else the first),
        ``{'kind': 'tilt', 'edge': …}``, ``{'kind': 'near'}``, ``{'kind': 'far'}``, ``{'kind': 'more', 'k': n}``
        or ``None`` (the set is complete)."""
        n = self.needs()
        if n['areas']:
            centre = self._seen[2] if self._seen and self._seen[2] is not None else None
            area = n['areas'][0]
            if centre is not None:
                cw, ch = self.width / GRID_COLS, self.height / GRID_ROWS
                area = min(n['areas'], key=lambda k: (math.hypot((k[0] + 0.5) * cw - centre[0],
                                                                 (k[1] + 0.5) * ch - centre[1]), k[1], k[0]))
            return {'kind': 'area', 'area': area}
        if n['tilts']:
            return {'kind': 'tilt', 'edge': n['tilts'][0]}
        if n['near']:
            return {'kind': 'near'}
        if n['far']:
            return {'kind': 'far'}
        if n['photos']:
            return {'kind': 'more', 'k': n['photos']}
        return None

    def drop(self, indices) -> None:
        """Remove photos (the solve found them out of line); the capture can go on."""
        gone = set(int(i) for i in indices)
        self.photos = [p for k, p in enumerate(self.photos) if k not in gone]
        self._streak = []

    def note(self, code, stamp) -> None:
        """Show the event hint ``code`` (``needs_more``: the solve sent the student back) for :data:`HINT_EVENT_S`."""
        self._event = (code, {}, float(stamp) + HINT_EVENT_S)

    # -- one look --
    def _own(self, target, tags):
        """``{id: (4, 2)}`` of ``target``'s tags in a look, a tag near the image border left out."""
        out = {}
        m = EDGE_MARGIN_PX
        for tid, obs in tags.items():
            if tid not in target.model:
                continue
            c = _corners(obs)
            if (np.all(np.isfinite(c)) and c[:, 0].min() >= m and c[:, 1].min() >= m
                    and c[:, 0].max() <= self.width - 1 - m and c[:, 1].max() <= self.height - 1 - m):
                out[int(tid)] = c
        return out

    def offer(self, tags, stamp):
        self.looks += 1
        board, plate = self._own(self.board, tags), self._own(self.plate, tags)
        target, own = (self.board, board) if len(board) >= BOARD_MIN_TAGS else (
            (self.plate, plate) if len(plate) >= PLATE_MIN_TAGS else (None, {}))
        any_seen = any(tid in self.board.model or tid in self.plate.model for tid in tags)
        self.last_tags = {**board, **plate}
        if target is None:
            self._streak = []
            self._seen = (None, any_seen, None, False)
            return None
        centres = {tid: c.mean(axis=0) for tid, c in own.items()}
        centre = tuple(float(v) for v in np.mean(np.concatenate(list(own.values())), axis=0))
        stamp = float(stamp)
        if self._streak:
            prev = self._streak[-1]
            dt = stamp - prev.stamp
            if dt <= 0.0:
                return None                              # the same frame again: no new look
            common = [tid for tid in centres if tid in prev.centres]
            steady = (prev.target == target.name and len(common) >= target.min_tags
                      and float(np.median([np.linalg.norm(centres[t] - prev.centres[t]) for t in common])) / dt
                      <= STEADY_PX_S)
            if not steady:
                self._streak = []
        self._streak.append(_Look(stamp, target.name, centres))
        span = self._streak[-1].stamp - self._streak[0].stamp
        self._seen = (target.name, True, centre, len(self._streak) >= 2)
        if len(self._streak) < STEADY_LOOKS or span < STEADY_S - 1e-9:
            return None
        self._streak = []
        return self._candidate(target, own, stamp)

    def _candidate(self, target, own, stamp):
        ordered = order_corners(target, own)
        if ordered is None:
            return self._reject('blurred', stamp)
        fit = fit_view(target, *ordered)
        if not fit.ok:
            return self._reject('blurred', stamp)
        photo = make_photo(target, fit, self.width, self.height)
        if not is_new(photo, self.photos):
            return self._reject('same', stamp)
        if len(self.photos) >= PHOTOS_MAX or (len(self.photos) >= PHOTOS_REQUIRED
                                              and not fills_a_need(photo, self.photos)):
            return self._reject('unneeded', stamp)
        self.photos.append(photo)
        self._event = ('photo', {'k': len(self.photos)}, stamp + HINT_EVENT_S)
        return 'photo'

    def _reject(self, code, stamp):
        self.rejected[code] += 1
        if code == 'same' and self._event is not None and self._event[0] == 'photo' and stamp < self._event[2]:
            return code          # the board still where the last photo was taken: its hint stays up
        self._event = (code, {}, stamp + HINT_EVENT_S)
        return code

    # -- the hint --
    def hint(self, now):
        """``(code, fields)`` of the one hint line (``texts_de.handheld_hint_de``): an event of the last
        :data:`HINT_EVENT_S` (``photo``, ``blurred``, ``same``, ``unneeded``), else what the last look saw
        (``show_board``, ``partial``, ``hold_still`` while a steady streak runs), else the next need
        (``need_area``, ``need_tilt``, ``need_near``, ``need_far``, ``need_more``)."""
        if self._event is not None and now < self._event[2]:
            code, fields, _until = self._event
            if code == 'photo':
                return 'photo', dict(fields, n=PHOTOS_REQUIRED, next=need_hint(self.next_need()))
            return code, dict(fields)
        if self.finished:
            return 'complete', {}
        seen = self._seen
        if seen is None or seen[0] is None:
            return ('partial' if seen is not None and seen[1] else 'show_board'), {}
        if seen[3]:
            return 'hold_still', {}
        return need_hint(self.next_need())

    def progress(self, now=None) -> dict:
        """The state topic's ``handheld`` object (the page draws the areas, the ticks and the next area)."""
        counts = area_counts(self.photos)
        n = self.needs()
        tilts = {e: sum(1 for p in self.photos if p.tilt_edge == e) for e in TILT_EDGES}
        done = [[c, r] for (c, r), k in sorted(counts.items(), key=lambda kv: (kv[0][1], kv[0][0]))
                if k >= AREA_MIN_CORNERS]
        need = self.next_need()
        out = {'photos': len(self.photos), 'photos_needed': PHOTOS_REQUIRED, 'grid': [GRID_COLS, GRID_ROWS],
               'areas_done': done, 'areas': [[c, r, int(counts[(c, r)])] for r in range(GRID_ROWS)
                                             for c in range(GRID_COLS)],
               'area_min_corners': AREA_MIN_CORNERS,
               'tilts': {e: int(tilts[e]) for e in TILT_EDGES}, 'tilt_photos': TILT_PHOTOS,
               'near': DISTANCE_PHOTOS - n['near'], 'far': DISTANCE_PHOTOS - n['far'],
               'distance_photos': DISTANCE_PHOTOS,
               'next': _need_json(need),
               'seen': self._seen[0] if self._seen else None,
               # A page from before 2.41.4 draws its grid of filled cells from these four (one size class).
               'views': len(self.photos), 'views_needed': PHOTOS_REQUIRED, 'cells': len(done),
               'cells_needed': GRID_COLS * GRID_ROWS, 'filled': [[c, r, 1] for c, r in done]}
        if now is not None:
            code, fields = self.hint(now)
            out['hint'] = {'code': code, 'message_de': _t.handheld_hint_de(code, **fields)}
        return out


def _need_json(need):
    if need is None:
        return None
    out = dict(need)
    if 'area' in out:
        out['area'] = list(out['area'])
    return out


def need_hint(need):
    """``(code, fields)`` of the hint that names ``need`` (:meth:`Capture.next_need`); ``complete`` for none."""
    if need is None:
        return 'complete', {}
    kind = need['kind']
    if kind == 'area':
        return 'need_area', {'area': tuple(need['area'])}
    if kind == 'tilt':
        return 'need_tilt', {'edge': need['edge']}
    if kind == 'more':
        return 'need_more', {'k': need['k']}
    return 'need_' + kind, {}


# ── the solve ────────────────────────────────────────────────────────────────
class Result(NamedTuple):
    """``ok`` with the lens ``kb`` (``{'f', 'aspect', 'cx', 'cy', 'k1', 'k2'}``), or the ``code`` that refused
    (``rms`` | ``lens`` | ``not_flat``) or asks for more photos (``needs_more``: the photos ``dropped`` left the set
    incomplete); ``message_de`` either way. ``bow_m`` is the board's bow at the grid's corners, ``anisotropy`` its
    print's, ``per_photo_rms`` the RMS of each photo kept."""

    ok: bool
    code: str
    message_de: str
    kb: dict
    rms_px: float
    gates: dict
    dropped: tuple = ()
    bow_m: float = 0.0
    anisotropy: float = 0.0
    per_photo_rms: tuple = ()
    quality: str = ''


def _gates(kb: dict, rms_px: float, bow_m: float) -> dict:
    """Every gate's verdict (``True`` = passes): the RMS, the bow and the arm check's lens gates."""
    band = _sf.LENS_BAND['f_px']
    return {
        'rms': rms_px <= RMS_MAX_PX,
        'bow': bow_m <= BOW_MAX_M,
        'lens_f': band[0] <= kb['f'] <= band[1],
        'lens_pp': math.hypot(kb['cx'] - _sf.LENS_NOMINAL['cx'], kb['cy'] - _sf.LENS_NOMINAL['cy']) <= _ac.PP_MAX_PX,
        'lens_aspect': abs(kb['aspect'] - 1.0) <= _ac.ASPECT_TOL,
        'lens_k': max(abs(kb['k1']), abs(kb['k2'])) <= _ac.K_MAX,
        'lens_field': valid_theta(kb['k1'], kb['k2']) >= LENS_FIELD_MIN_RAD,
    }


def quality_of(rms_px: float) -> str:
    """The quality word of a passed solve (``texts_de.HANDHELD_QUALITY_DE``'s key)."""
    if rms_px <= QUALITY_VERY_GOOD_PX:
        return 'very_good'
    if rms_px <= QUALITY_GOOD_PX:
        return 'good'
    return 'sufficient'


_N_SHARED = 10        # f, aspect, cx, cy, k1, k2, b_xx, b_yy, b_xy, anisotropy


def _solve_once(photos, max_iter):
    V = len(photos)
    P = np.concatenate([p.points for p in photos])
    obs = np.concatenate([p.pixels for p in photos])
    vid = np.concatenate([np.full(len(p.points), k) for k, p in enumerate(photos)])
    printed = np.concatenate([np.full(len(p.points), p.target == 'board') for p in photos])
    any_board = bool(printed.any())
    p0 = np.concatenate([_LENS0, np.zeros(4)] + [np.concatenate([chain.rvec_of(p.R), p.t]) for p in photos])
    steps = np.full(p0.size, 1e-5)
    steps[:6] = (0.5, 1e-4, 0.2, 0.2, 1e-3, 1e-3)
    free = np.ones(p0.size, dtype=bool)
    free[6:10] = any_board

    def proj(p):
        f, a, cx, cy, k1, k2 = p[:6]
        Pb = P.copy()
        Pb[:, 2] = np.where(printed, _bow_z(P, p[6:9]), 0.0)
        Pb[:, 0] = np.where(printed, P[:, 0] * (1.0 + p[9]), P[:, 0])
        poses = p[_N_SHARED:].reshape(V, 6)
        R = np.stack([chain.rodrigues(r) for r in poses[:, :3]])
        X = np.einsum('nij,nj->ni', R[vid], Pb) + poses[vid, 3:]
        rho = np.hypot(X[:, 0], X[:, 1])
        r = radial_map(np.arctan2(rho, X[:, 2]), k1, k2)
        s = np.divide(r, rho, out=np.zeros_like(rho), where=rho > 0.0)
        return np.stack([f * X[:, 0] * s + cx, a * f * X[:, 1] * s + cy], axis=-1)

    sol = lm.solve(lambda p: (proj(p) - obs).ravel() / _SIGMA, p0, steps, free=free, max_iter=max_iter)
    e = proj(sol.p) - obs
    sq = np.sum(e * e, axis=1)
    rms = math.sqrt(float(np.mean(sq)) / 2.0)
    per = np.array([math.sqrt(float(np.mean(sq[vid == k])) / 2.0) for k in range(V)])
    bow = 0.0
    if any_board:
        bmodel = np.concatenate(list(board_target().model.values()))
        bow = float(np.max(np.abs(_bow_z(bmodel, sol.p[6:9]))))
    return sol.p, rms, per, bow


def solve(photos, max_iter: int = 60, *, allow_more: bool = True) -> Result:
    """The lens of the photos (see the module docstring). ``allow_more``: dropped photos that leave the set
    incomplete answer ``needs_more`` (the capture goes on); without it (the service's last try, after
    :data:`MAX_RESUMES`) they answer ``not_flat`` — every photo passed its own check, so photos that do not fit
    the others show a board whose shape changed between them. A set of the rigid clip-on plate alone has no
    board to blame: it answers ``rms`` there („unscharf“), never „Kamera-Tafel nicht flach“."""
    photos = list(photos)
    index = list(range(len(photos)))
    dropped = []
    p, rms, per, bow = _solve_once(photos, max_iter)
    while len(dropped) < MAX_VIEW_DROPS and len(photos) > 1:
        k = int(np.argmax(per))
        if per[k] <= max(VIEW_DROP_FACTOR * float(np.median(per)), VIEW_DROP_MIN_PX):
            break
        dropped.append(index.pop(k))
        photos.pop(k)
        p, rms, per, bow = _solve_once(photos, max_iter)
    kb = {k: float(v) for k, v in zip(_KB_KEYS, p[:6])}
    misfit = 'not_flat' if any(ph.target == 'board' for ph in photos) else 'rms'
    common = dict(dropped=tuple(dropped), bow_m=bow, anisotropy=float(p[9]), per_photo_rms=tuple(float(v) for v in per))
    if dropped and not complete(photos):
        if allow_more:
            return Result(False, 'needs_more', _t.HANDHELD_NEEDS_MORE_DE, kb, rms, {}, **common)
        return Result(False, misfit, _t.HANDHELD_FAILED_BY_REASON_DE[misfit], kb, rms, {}, **common)
    gates = _gates(kb, rms, bow)
    code = 'ok'
    if not gates['bow']:
        code = 'not_flat'
    elif not gates['rms']:
        code = misfit if bool(np.all(np.asarray([ph.rms_px for ph in photos]) <= PHOTO_RMS_MAX_PX)) else 'rms'
    elif not all(gates.values()):
        code = 'lens'
    if code == 'ok':
        quality = quality_of(rms)
        return Result(True, 'ok', _t.handheld_done_de(quality), kb, rms, gates, quality=quality, **common)
    return Result(False, code, _t.HANDHELD_FAILED_BY_REASON_DE[code], kb, rms, gates, **common)


# ── the result file ──────────────────────────────────────────────────────────
def _path(calib_dir) -> str:
    return os.path.join(str(calib_dir), _store.SUBDIR, FILE_NAME)


def result_dict(result: Result, photos, *, camera_profile_id, image_size, created_utc) -> dict:
    """The content of :data:`FILE_NAME` for a result that passed. ``quality`` keeps the keys of the plate-only
    step (``views``, ``cells``, ``rms_px``) and adds what the Kamera-Tafel brought."""
    kept = [p for k, p in enumerate(photos) if k not in set(result.dropped)]
    cells = sum(1 for n in area_counts(kept).values() if n >= AREA_MIN_CORNERS)
    return {'v': FORMAT_VERSION, 'image_size': [int(v) for v in image_size], 'camera_profile_id': camera_profile_id,
            'created_utc': created_utc, 'kb': dict(result.kb),
            'quality': {'views': len(kept), 'cells': cells, 'rms_px': float(result.rms_px),
                        'board_views': sum(1 for p in kept if p.target == 'board'),
                        'plate_views': sum(1 for p in kept if p.target == 'plate'),
                        'dropped': len(result.dropped), 'bow_mm': round(float(result.bow_m) * 1000.0, 3),
                        'anisotropy': round(float(result.anisotropy), 5), 'grade': result.quality}}


def write(calib_dir, data: dict) -> None:
    """Write the result atomically beside ``arm_check.json``."""
    _store._atomic_write_json(_path(calib_dir), data)


def _real(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def read(calib_dir, image_size, *, camera_profile_id):
    """The pending handheld result for ``image_size`` and the streaming
    camera's ``camera_profile_id`` (the camera state's ``profile_id``), or
    ``None`` (none, used up, made at another image size, made under another
    ``camera_profile_id`` or with it unknown on either side — a lens of
    unproven provenance is never held fixed —, or malformed)."""
    data = _store._read_json(_path(calib_dir))
    if data is None or data.get('v') != FORMAT_VERSION:
        return None
    if data.get('image_size') != [int(v) for v in image_size]:
        return None
    stored = data.get('camera_profile_id')
    if type(stored) is not str or type(camera_profile_id) is not str or stored != camera_profile_id:
        return None
    kb = data.get('kb')
    if not isinstance(kb, dict) or not all(_real(kb.get(k)) for k in _KB_KEYS):
        return None
    return data


def discard(calib_dir) -> None:
    """The result is used up (an arm check holding it was written)."""
    try:
        os.unlink(_path(calib_dir))
    except FileNotFoundError:
        pass
