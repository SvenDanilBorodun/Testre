#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A simulated student with the Kamera-Tafel in front of the tower camera (release 2.41.4; test helper).

THE CAMERA is a kit's true lens from ``autocal_sim.sample_kit`` (Kannala–Brandt inside the contract's band, its
principal point and focal length spread, plus a small decentering the solve's model does not have), in its own
camera frame.

THE BOARD is the Kamera-Tafel (``scene_fixture.handheld_board_tag_corners``) as a sheet really is: printed at a
scale ``(sx, sy)`` (a uniform scale and a small anisotropy), maybe bent (``z = b_xx·x̂² + b_yy·ŷ²`` over the grid's
half extents, metres), held by two thumbs in its white edge.

THE HAND (:class:`Hand`): between two poses the student moves the board on a minimum-jerk path in ``move_s``; at
a pose the board drifts (an Ornstein–Uhlenbeck velocity, ``drift_mm_s`` typical, time constant 0.7 s) and
trembles (``tremor_mm`` at 9 Hz) and turns slowly (``drift_deg_s``). A look's frame is exposed for
``exposure_s`` while the sensor reads its rows over ``readout_s`` (rolling shutter): the corners are the board's
at each corner's own row time and the smear of the exposure counts.

THE DETECTOR (corner level, :func:`look`): a tag is seen when all four corners lie in the image, it is not covered
by a finger, it does not lie flatter than 75° to the view, and it does not smear more than ``smear_max_px``
within the exposure; its corners carry the detector's per-corner error (0.2 px rms, measured on rendered
boards with the production ``Perception``: ``test_autocal_handheld_board.py``) plus a part of the smear.

THE STUDENT (:func:`session`): reads the robot's hint (``Capture.hint`` and ``next_need``), chooses a pose that
answers it, moves there and holds it until a photo is taken or ``patience_s`` passed; now and then a thumb slips
over a tag. Looks come at ``look_hz`` (the robot's capture rate).

Pure NumPy; the real detector on rendered images is the scratch probe's (it is too slow for the suite).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import numpy as np

import autocal_sim as S
from physical_ai_server.workflow import scene_fixture as sf
from physical_ai_server.workflow.autocal import chain, handheld as HH
from physical_ai_server.workflow.autocal.camera_model import radial_map, unproject_normalised

W, H = S.WIDTH, S.HEIGHT
DETECTOR_PX = 0.2          # per-corner rms of the production detector on a sharp rendered board
SMEAR_MAX_PX = 6.0         # a tag smeared more than this within the exposure does not decode
FLAT_MAX_DEG = 75.0        # a tag seen flatter than this does not decode
BOARD_IDS = sf.handheld_board_ids()
_HALF = HH._BOARD_HALF


@dataclass
class Lens:
    """A true camera in its own frame (+z forward), with decentering."""
    f: float
    a: float
    cx: float
    cy: float
    k1: float
    k2: float
    p1: float = 0.0
    p2: float = 0.0

    def project(self, X):
        X = np.asarray(X, dtype=np.float64)
        rho = np.hypot(X[..., 0], X[..., 1])
        r = radial_map(np.arctan2(rho, X[..., 2]), self.k1, self.k2)
        s = np.divide(r, rho, out=np.ones_like(rho), where=rho > 1e-12)
        xn, yn = X[..., 0] * s, X[..., 1] * s
        r2 = xn * xn + yn * yn
        xn, yn = (xn + 2 * self.p1 * xn * yn + self.p2 * (r2 + 2 * xn * xn),
                  yn + self.p1 * (r2 + 2 * yn * yn) + 2 * self.p2 * xn * yn)
        return np.stack([self.f * xn + self.cx, self.a * self.f * yn + self.cy], axis=-1)

    def ray(self, uv):
        uv = np.asarray(uv, dtype=np.float64)
        xd, yd = (uv[..., 0] - self.cx) / self.f, (uv[..., 1] - self.cy) / (self.a * self.f)
        xn, yn = xd.copy(), yd.copy()
        for _ in range(8):
            r2 = xn * xn + yn * yn
            xn = xd - (2 * self.p1 * xn * yn + self.p2 * (r2 + 2 * xn * xn))
            yn = yd - (self.p1 * (r2 + 2 * yn * yn) + 2 * self.p2 * xn * yn)
        return unproject_normalised(xn, yn, self.k1, self.k2)

    def kb(self) -> dict:
        return {'f': self.f, 'aspect': self.a, 'cx': self.cx, 'cy': self.cy, 'k1': self.k1, 'k2': self.k2}


def kit_lens(kind, seed, opt=None):
    """``(Lens, kit)`` of the kit ``autocal_sim.sample_kit`` draws for ``(kind, seed)``."""
    kit = S.sample_kit(kind, np.random.default_rng(seed), opt or S.Options())
    c = kit.cam
    return Lens(c.f, c.a, c.cx, c.cy, c.k1, c.k2, c.p1, c.p2), kit


@dataclass
class Board:
    sx: float = 1.0
    sy: float = 1.0
    b_xx: float = 0.0
    b_yy: float = 0.0

    def points(self):
        """``(96, 3)`` the physical corners, row-major over the tags, ``tag_corners_xy`` order each."""
        P = np.array([(x, y, 0.0) for _tid, cs in sf.handheld_board_tag_corners() for x, y in cs])
        P[:, 2] = self.b_xx * (P[:, 0] / _HALF[0]) ** 2 + self.b_yy * (P[:, 1] / _HALF[1]) ** 2
        P[:, 0] *= self.sx
        P[:, 1] *= self.sy
        return P


# ── poses ────────────────────────────────────────────────────────────────────
def facing(lens: Lens, u, v, d, *, edge=None, tilt_deg=0.0, spin_deg=0.0):
    """A board pose ``(R, t)``: its centre ``d`` metres along the ray of pixel ``(u, v)``, upright in the image
    (its top toward the image's top) turned by ``spin_deg``; facing the lens, or — with ``edge`` — with its
    normal ``tilt_deg`` off the optical axis so that that image edge lies farther from the camera."""
    ray = lens.ray(np.array([u, v], dtype=np.float64))
    if edge is None:
        n = ray                                   # the normal away from the camera, along the ray
    else:
        dx, dy = {'left': (1.0, 0.0), 'right': (-1.0, 0.0), 'top': (0.0, 1.0), 'bottom': (0.0, -1.0)}[edge]
        t = math.radians(tilt_deg)
        n = np.array([math.sin(t) * dx, math.sin(t) * dy, math.cos(t)])
    z = -n / np.linalg.norm(n)                    # the board's z: out of the printed side, toward the camera
    up = np.array([0.0, -1.0, 0.0])               # the board's x (the sheet's top) toward the image's top
    x = up - z * float(up @ z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.stack([x, y, z], axis=1) @ chain.rodrigues((0.0, 0.0, math.radians(spin_deg)))
    return R, d * ray


@dataclass
class Hand:
    drift_mm_s: float = 5.0
    drift_deg_s: float = 0.6
    tremor_mm: float = 0.08
    tau_s: float = 0.7
    move_s: tuple = (0.8, 1.8)


@dataclass
class Camera:
    look_hz: float = 5.0
    exposure_s: float = 0.02
    readout_s: float = 0.025
    detector_px: float = DETECTOR_PX


@dataclass
class Student:
    hand: Hand = field(default_factory=Hand)
    patience_s: float = 4.0
    react_s: tuple = (1.0, 2.5)      # reading the next hint before moving on
    finger_on_tag: float = 0.08      # chance per pose that a thumb covers a tag
    obey: float = 0.9                # chance the student does what the hint asks (else a random pose)


class _Pose:
    """The board's pose over time: a minimum-jerk move from ``(R0, t0)`` to ``(R1, t1)`` from ``t_start`` over
    ``move_s``, then the hand's drift and tremor."""

    def __init__(self, rng, hand, R0, t0, R1, t1, t_start, move_s, t_now=None):
        self.rng, self.hand = rng, hand
        self.R0, self.t0, self.R1, self.t1 = R0, t0, R1, t1
        self.t_start, self.move_s = t_start, move_s
        self.rv = chain.rvec_of(R1 @ R0.T)
        self.drift_v = np.zeros(3)
        self.drift_w = np.zeros(3)
        self.drift_p = np.zeros(3)
        self.drift_r = np.zeros(3)
        self.t_last = t_start if t_now is None else min(t_now, t_start)
        self.phase = rng.uniform(0, 2 * math.pi, 3)
        self.tremor_dir = rng.normal(size=3)
        self.tremor_dir /= np.linalg.norm(self.tremor_dir)

    def _advance(self, t):
        """The drift to time ``t`` (a step of the OU process)."""
        h = self.hand
        while self.t_last < t:
            dt = min(0.02, t - self.t_last)
            a = math.exp(-dt / h.tau_s)
            sv = h.drift_mm_s / 1000.0 * math.sqrt(1 - a * a)
            sw = math.radians(h.drift_deg_s) * math.sqrt(1 - a * a)
            self.drift_v = a * self.drift_v + self.rng.normal(0, sv / math.sqrt(3), 3)
            self.drift_w = a * self.drift_w + self.rng.normal(0, sw / math.sqrt(3), 3)
            self.drift_p = self.drift_p + self.drift_v * dt
            self.drift_r = self.drift_r + self.drift_w * dt
            self.t_last += dt

    def at(self, t):
        """``(R, t)`` at time ``t``: held at the start (still reading the hint) with the hand's drift, moving, or
        held at the goal with the hand's drift (no drift is simulated backward: a time before the last is read
        at it)."""
        s = (t - self.t_start) / self.move_s
        if 0.0 <= s < 1.0:
            m = 10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5
            return chain.rodrigues(self.rv * m) @ self.R0, self.t0 + (self.t1 - self.t0) * m
        self._advance(t)
        tremor = self.hand.tremor_mm / 1000.0 * math.sin(2 * math.pi * 9.0 * t + self.phase[0]) * self.tremor_dir
        R, p = (self.R0, self.t0) if s < 0.0 else (self.R1, self.t1)
        return chain.rodrigues(self.drift_r) @ R, p + self.drift_p + tremor


def look(lens: Lens, board: Board, pose: _Pose, t_frame, camera: Camera, rng, covered=()):
    """One look's detections ``{tag id: (4, 2) corners in tag_corners_xy order rolled by one}`` (A14)."""
    P = board.points()
    # each corner at its own row time (rolling shutter), the exposure's middle; the smear over the exposure
    R, t = pose.at(t_frame)
    uv0 = lens.project(np.einsum('ij,nj->ni', R, P) + t)
    if not np.all(np.isfinite(uv0)):
        return {}
    times = t_frame + np.clip(uv0[:, 1], 0, H) / H * camera.readout_s
    uv_mid = np.empty_like(uv0)
    smear = np.empty(len(P))
    for k, tk in enumerate(times):
        Ra, ta = pose.at(tk)
        Rb, tb = pose.at(tk + camera.exposure_s)
        a = lens.project(Ra @ P[k] + ta)
        b = lens.project(Rb @ P[k] + tb)
        uv_mid[k] = (a + b) / 2.0
        smear[k] = float(np.linalg.norm(b - a))
    out = {}
    normal = R[:, 2]
    for k, tid in enumerate(BOARD_IDS):
        c = uv_mid[4 * k:4 * k + 4]
        if tid in covered or not np.all(np.isfinite(c)):
            continue
        if c[:, 0].min() < 0 or c[:, 1].min() < 0 or c[:, 0].max() > W - 1 or c[:, 1].max() > H - 1:
            continue
        centre = np.einsum('ij,j->i', R, P[4 * k:4 * k + 4].mean(axis=0)) + t
        view = -centre / np.linalg.norm(centre)
        if math.degrees(math.acos(min(1.0, abs(float(normal @ view))))) > FLAT_MAX_DEG:
            continue
        if smear[4 * k:4 * k + 4].max() > SMEAR_MAX_PX:
            continue
        noise = math.hypot(camera.detector_px, 0.15 * smear[4 * k:4 * k + 4].max()) / math.sqrt(2.0)
        out[tid] = np.roll(c + rng.normal(0.0, noise, (4, 2)), 1, axis=0)
    return out


# ── the student ──────────────────────────────────────────────────────────────
def _goal(lens, rng, capture, student):
    """A pose answering the robot's current request."""
    need = capture.next_need()
    if rng.uniform() > student.obey:
        need = None
    d = rng.uniform(0.30, 0.48)
    u, v = W / 2 + rng.normal(0, 200), H / 2 + rng.normal(0, 120)
    spin = rng.normal(0, 12)
    if need is not None and need['kind'] == 'area':
        c, r = need['area']
        u = (c + rng.uniform(0.3, 0.7)) * W / HH.GRID_COLS
        v = (r + rng.uniform(0.3, 0.7)) * H / HH.GRID_ROWS
        return facing(lens, u, v, d, spin_deg=spin)
    if need is not None and need['kind'] == 'tilt':
        return facing(lens, u, v, d, edge=need['edge'], tilt_deg=rng.uniform(28, 42), spin_deg=spin)
    if need is not None and need['kind'] == 'near':
        return facing(lens, u, v, rng.uniform(0.25, 0.32), spin_deg=spin)
    if need is not None and need['kind'] == 'far':
        return facing(lens, u, v, rng.uniform(0.48, 0.58), spin_deg=spin)
    edge = rng.choice(HH.TILT_EDGES) if rng.uniform() < 0.5 else None
    return facing(lens, u, v, d, edge=edge, tilt_deg=rng.uniform(15, 35), spin_deg=spin)


@dataclass
class SessionResult:
    seconds: float
    looks: int
    photos: list
    result: object
    capture: object
    events: dict
    solves: int


def session(lens: Lens, board: Board, rng, *, student: Student = None, camera: Camera = None,
            arm_key='v1', max_s=600.0, solve=True, look_fn=None):
    """One hand-held step from the first look to the solve (resumed after ``needs_more``)."""
    student = student or Student()
    camera = camera or Camera()
    capture = HH.Capture(arm_key, image_size=(W, H))
    R, t = facing(lens, W / 2, H / 2, 0.45)
    now = 0.0
    pose = _Pose(rng, student.hand, R, t, R, t, now, 1e-6)
    hold_since, covered = now, ()
    events = {'photo': 0, 'blurred': 0, 'same': 0, 'unneeded': 0}
    solves, result = 0, None
    looks = 0
    while now < max_s:
        now += 1.0 / camera.look_hz * rng.uniform(0.85, 1.15)
        looks += 1
        tags = (look_fn or look)(lens, board, pose, now, camera, rng, covered)
        got = capture.offer(tags, now)
        if got in events:
            events[got] += 1
        if capture.finished:
            if not solve:
                break
            solves += 1
            result = HH.solve(capture.photos, allow_more=solves <= HH.MAX_RESUMES)
            if result.code != 'needs_more':
                break
            capture.drop(result.dropped)
        moving = now < pose.t_start + pose.move_s
        if got in ('photo', 'same', 'unneeded') or (not moving and now - hold_since > student.patience_s):
            R0, t0 = pose.at(now)
            R1, t1 = _goal(lens, rng, capture, student)
            move = rng.uniform(*student.hand.move_s)
            start = now + (rng.uniform(*student.react_s) if got == 'photo' else 0.3)
            pose = _Pose(rng, student.hand, R0, t0, R1, t1, start, move, t_now=now)
            hold_since = start + move
            covered = (int(rng.choice(BOARD_IDS)),) if rng.uniform() < student.finger_on_tag else ()
    return SessionResult(now, looks, list(capture.photos), result, capture, events, solves)


# ── how good a lens is ───────────────────────────────────────────────────────
_GU, _GV = np.meshgrid(np.linspace(20, W - 21, 33), np.linspace(20, H - 21, 19))
GRID = np.stack([_GU.ravel(), _GV.ravel()], axis=1)


def lens_error(kb: dict, lens: Lens):
    """``(rms, p95, max)`` px over the whole image: each grid pixel's TRUE ray through the estimated lens, after
    the one rotation that aligns the two cameras (a rotation is the camera pose's, which the mat check solves)."""
    from physical_ai_server.workflow.autocal.camera_model import KB
    est = KB(kb['f'], kb['aspect'], kb['cx'], kb['cy'], kb['k1'], kb['k2'])
    rays, erays = lens.ray(GRID), est.unproject(GRID)
    ok = np.all(np.isfinite(rays), axis=1) & np.all(np.isfinite(erays), axis=1)
    A, B = rays[ok], erays[ok]
    U, _s, Vt = np.linalg.svd(np.einsum('ni,nj->ij', B, A))
    Rb = U @ np.diag([1.0, 1.0, float(np.sign(np.linalg.det(U @ Vt)))]) @ Vt
    d = np.linalg.norm(est.project(np.einsum('ij,nj->ni', Rb, A)) - GRID[ok], axis=1)
    return float(np.sqrt(np.mean(d * d))), float(np.percentile(d, 95)), float(d.max())
