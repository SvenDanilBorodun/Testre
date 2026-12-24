#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A simulated student with the Kamera-Tafel on the table in front of the tower camera (test helper; the board
held in front of the camera since release 2.41.4, resting on the table since release 2.41.8).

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
within the exposure; its corners carry the detector's per-corner error (0.2 px rms, the upper end of what the
production ``Perception`` shows on rendered boards at the table plan's size, ``test_autocal_handheld_board.py``)
plus a part of the smear.

THE STUDENT (:func:`table_session`, :class:`TableStudent`): NOT an oracle. It knows only the spot table (as a
human reads the glowing frame) and the robot's match (``Capture.progress()['match']``, the outlines' colour): per
try it lays or stands the board at the current spot with Gaussian errors in position, turn and lean (a flat board
at any spin), the kit's TRUE camera looks at ``look_hz`` (the hand of the spot's kind: a flat board lies, a
standing one is held by one finger), and while the match is not ``in_place`` after two looks it tries again; after
``max_tries`` it presses „Diesen Platz überspringen“ (``Capture.skip``). Now and then a finger lies on a tag.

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
DETECTOR_PX = 0.2          # per-corner rms: the production detector on a rendered board (0.11 to 0.18), rounded up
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
        facing = float(normal @ view)
        if facing <= 0.0:                    # the printed side faces away: a board seen from behind shows no tag
            continue
        if math.degrees(math.acos(min(1.0, facing))) > FLAT_MAX_DEG:
            continue
        if smear[4 * k:4 * k + 4].max() > SMEAR_MAX_PX:
            continue
        noise = math.hypot(camera.detector_px, 0.15 * smear[4 * k:4 * k + 4].max()) / math.sqrt(2.0)
        out[tid] = np.roll(c + rng.normal(0.0, noise, (4, 2)), 1, axis=0)
    return out


# ── the student at the table ─────────────────────────────────────────────────
@dataclass
class TableStudent:
    sig_pos_m: float = 0.04         # placement error per try: position (each axis) …
    sig_deg: float = 10.0           # … and the turn and the lean of a standing board
    react_s: tuple = (2.0, 4.0)     # one try: look at the picture, move the board
    flat_hand: Hand = field(default_factory=lambda: Hand(drift_mm_s=0.2, drift_deg_s=0.02, tremor_mm=0.0))
    stand_hand: Hand = field(default_factory=lambda: Hand(drift_mm_s=2.0, drift_deg_s=0.3, tremor_mm=0.10))  # one finger
    max_tries: int = 30             # then it presses „Diesen Platz überspringen“
    finger_on_tag: float = 0.05     # chance per placement that a finger covers a tag
    looks_per_try: int = 40         # a board in place that never gets its photo is placed again after this many


@dataclass
class TableResult:
    seconds: float
    looks: int
    photos: list
    skipped: tuple
    result: object
    capture: object
    solves: int
    tries: dict                     # placements per spot name
    lens: Lens
    kit: object


def placed_spot(spot, rng, student):
    """The spot as the student really laid or stood the board: ``spot`` with Gaussian errors (position; turn and
    lean of a standing board, the lean below 88°) and, for a flat board, the spin it lies at."""
    x, y = spot.x_m + rng.normal(0, student.sig_pos_m), spot.y_m + rng.normal(0, student.sig_pos_m)
    if spot.kind == 'flat':
        return HH.Spot(spot.name, 'flat', x, y), rng.uniform(-math.pi, math.pi)
    turn = spot.turn_deg + rng.normal(0, student.sig_deg)
    lean = min(88.0, spot.lean_deg + rng.normal(0, student.sig_deg))
    return HH.Spot(spot.name, 'stand', x, y, turn, lean), 0.0


def _world_pose(kit, spot, spin=0.0):
    R_w, c = HH.spot_pose(spot, kit.ax)
    if spin:
        R_w = R_w @ chain.rodrigues((0.0, 0.0, spin))
    return R_w, c


def camera_pose(kit, spot, spin=0.0):
    """The board resting at ``spot`` (turned by ``spin`` about its normal) in the kit's TRUE camera frame."""
    R_w, c = _world_pose(kit, spot, spin)
    return kit.cam.R @ R_w, kit.cam.R @ c + kit.cam.t


def arm_covered(kit, board, R_w, c, kind, joints):
    """The board tags the arm at ``joints`` hides from the kit's true lens (the robot's own capsule rule)."""
    if joints is None:
        return ()
    P = board.points() @ R_w.T + c
    C = np.asarray(kit.cam.lens, dtype=np.float64)
    d = P - C
    end = C + d * (1.0 - HH._SIGHT_SHORT_M / np.linalg.norm(d, axis=1))[:, None]
    arm = HH._arm_polyline(kind, joints)
    hidden = (HH._segment_distances(np.broadcast_to(C, P.shape), end, arm[:-1], arm[1:])
              < HH.ARM_LINK_RADIUS_M).any(axis=1).reshape(-1, 4).any(axis=1)
    return tuple(int(t) for t, h in zip(BOARD_IDS, hidden) if h)


def table_session(kind, seed, *, student=None, camera=None, board=None, joints=None, only=None, max_s=1800.0):
    """One „Kamera mit der Tafel vermessen“ on kit ``(kind, seed)`` from the first look to the solve (resumed
    after ``needs_more`` as the service does): the capture's plan for ``joints`` (the arm's five joints; ``None``
    unknown, and then the arm hides nothing), the student of :class:`TableStudent`, the kit's true camera.
    ``only``: the spot names the student photographs; it skips every other (the solve is then left to the
    caller when the photos are not enough). ``board``: a :class:`Board`, or a callable ``(spot, rng) → Board``
    drawn at every placement (a sheet that sags when it stands, or curls differently each time; its ``rng`` is
    the session's own board stream, so the student's draws stay those of a rigid board)."""
    student = student or TableStudent()
    camera = camera or Camera()
    shape = board if callable(board) else (lambda _spot, _rng, b=board or Board(): b)
    board_rng = np.random.default_rng(seed * 7 + 2)
    rng = np.random.default_rng(seed * 7 + 1)
    lens, kit = kit_lens(kind, seed)
    capture = HH.Capture(kind, image_size=(W, H), joints=joints)
    now, looks, solves, result = 0.0, 0, 0, None
    tries: dict = {}
    while now < max_s:
        if capture.finished:
            if not capture.enough:
                break
            solves += 1
            result = HH.solve(capture.photos, allow_more=solves <= HH.MAX_RESUMES)
            if result.code != 'needs_more':
                break
            capture.drop(result.dropped)
            continue
        spot = capture.spot
        if only is not None and spot.name not in only:
            capture.skip(now)
            continue
        tries[spot.name] = tries.get(spot.name, 0) + 1
        if tries[spot.name] > student.max_tries or capture.tries.get(spot.name, 0) >= HH.PHOTO_TRIES:
            capture.skip(now)
            continue
        now += rng.uniform(*student.react_s)
        placed, spin = placed_spot(spot, rng, student)
        board = shape(spot, board_rng)
        R_w, c = _world_pose(kit, placed, spin)
        Rc, tc = kit.cam.R @ R_w, kit.cam.R @ c + kit.cam.t
        hand = student.flat_hand if spot.kind == 'flat' else student.stand_hand
        pose = _Pose(rng, hand, Rc, tc, Rc, tc, now, 1e-6)
        covered = arm_covered(kit, board, R_w, c, kind, joints)
        if rng.uniform() < student.finger_on_tag:
            covered = covered + (int(rng.choice(BOARD_IDS)),)
        for k in range(student.looks_per_try):
            now += 1.0 / camera.look_hz * rng.uniform(0.85, 1.15)
            looks += 1
            got = capture.offer(look(lens, board, pose, now, camera, rng, covered), now)
            if got == 'photo' or capture.spot is not spot:
                break
            if got == 'unsharp' and capture.tries.get(spot.name, 0) >= HH.PHOTO_TRIES:
                break
            if k >= 1 and capture.progress()['match'] != 'in_place':
                break
    return TableResult(now, looks, list(capture.photos), capture.skipped, result, capture, solves, tries, lens, kit)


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
