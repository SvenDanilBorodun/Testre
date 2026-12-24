#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""AprilTag perception for Roboter Studio named-object grasping.

The only detection mode is ``apriltag`` (``pupil_apriltags``, BSD, tag36h11
family) with an optional ``aruco_id`` filter. A printed object carries a unique
tag whose id maps — via the teacher's object catalog — to a type + grasp recipe;
the named-object blocks (``handlers/perception_blocks``) read the tag id, center,
and sub-pixel corners to recover the grasp point + tag yaw.

The earlier colour (LAB blob) and YOLOX-tiny COCO detection backends were removed
with the legacy colour/object/marker/open-vocabulary Blockly blocks (P4) — the
named-object AprilTag workflow superseded them.

The detector is constructed eagerly in ``__init__``. On any failure (missing
``pupil_apriltags``, init error) the handle stays ``None`` and ``_detect_apriltag``
returns ``[]``; the named-object blocks check ``apriltag_available()`` and raise a
precise German error AT THE BLOCK rather than silently yielding "no detections".
A scene-frame freshness gate (``handlers/perception_blocks._scene_frame``) does
the same for a stale/absent camera frame.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

# pupil_apriltags reports its corners and centre about +0.4 px off OpenCV's
# pixel convention (pixel centres on the integers): about +0.3 ... +0.5 px per
# axis, with the blur and the tag size. cornerSubPix-refined corners are
# unbiased on average (mean -0.003, +0.004 px); raw corners the refinement
# cannot polish are moved by this instead (A13).
UNREFINED_CORNER_SHIFT_PX = -0.4

# The first picture of a new detector (see Perception._init_apriltag), rows and
# columns. 4 rows, the least AprilTag 3.1.0 reads inside its buffer, make 4
# tasks; the list moves at the ninth. 32767 columns, the most it takes: they
# keep it busy while its threads start, before it adds the first task.
_EMPTY_PICTURE_SHAPE = (4, 32767)


def _corner_centre(corners) -> tuple[float, float] | None:
    """Where the diagonals of a tag quad cross (corner 0 to 2, corner 1 to 3):
    the image of the tag's centre under any perspective, which the mean of the
    corners is not. ``None`` unless both diagonals cross inside the quad."""
    try:
        c = np.asarray(corners, dtype=np.float64).reshape(4, 2)
    except (ValueError, TypeError):
        return None
    if not np.all(np.isfinite(c)):
        return None
    d1 = c[2] - c[0]
    d2 = c[3] - c[1]
    w = c[1] - c[0]
    det = d1[1] * d2[0] - d1[0] * d2[1]
    if abs(det) <= 1e-9 * float(np.dot(d1, d1) + np.dot(d2, d2)):
        return None
    s = (w[1] * d2[0] - w[0] * d2[1]) / det
    t = (w[1] * d1[0] - w[0] * d1[1]) / det
    if not (0.0 <= s <= 1.0 and 0.0 <= t <= 1.0):
        return None
    return float(c[0, 0] + s * d1[0]), float(c[0, 1] + s * d1[1])


@dataclass
class Detection:
    # Sub-pixel float, for the SAME reason corners_px below is float: this centre
    # is what handlers/perception_blocks._attach_named_world back-projects through
    # projection.project_pixel_to_table to get the grasp x/y. It used to be stored
    # as int(r.center[...]), and int() TRUNCATES rather than rounds, so the error
    # was a systematic bias, never zero-mean noise. Measured 2026-09-07 against the
    # real project_pixel_to_table (102 deg HFOV / 640 px -> fx 259 px, camera 0.50 m
    # above the table, 350 poses): int -> mean dx -0.975 mm, dy +0.927 mm,
    # mean|err| 1.449 mm, max 2.654 mm; float -> 0.000 mm everywhere. That the bias
    # is systematic shows in mean|dx| == |mean dx| (0.975 == 0.975) — every pixel
    # coordinate is positive, so truncation always pulls the same way. The real
    # detector genuinely carries the information being thrown away: on a rendered
    # tag36h11 the raw centre came back at .857/.880 px past the integer grid.
    # The two ROS-wire consumers in physical_ai_server.py already coerce at their
    # own call site (det.cx = int(cx) for the int32 Detection.msg field, float(cx)
    # for the verify-point projection), so they are unaffected by construction.
    # In OpenCV's pixel convention (A13): the intersection of the diagonals of
    # the refined corners, not pupil's raw centre (see _corner_centre).
    centroid_px: tuple[float, float]
    bbox_px: tuple[int, int, int, int]   # x, y, w, h
    confidence: float
    label: str
    aruco_id: int | None = None
    world_xyz_m: tuple[float, float, float] | None = None
    # AprilTag only: the 4 tag corners in image pixels as a float (4, 2) ndarray,
    # in pupil_apriltags' native counter-clockwise order and in OpenCV's pixel
    # convention (refined, or shifted by UNREFINED_CORNER_SHIFT_PX). Kept as
    # float (the detector also computes an int-cast copy for the bbox) because the
    # downstream tag-pose solvePnP (workflow/tag_pose.py) needs sub-pixel
    # corners — an int cast measurably degrades the recovered yaw of a ~24 mm tag.
    corners_px: Any | None = None
    extras: dict[str, Any] = field(default_factory=dict)


class Perception:
    """Eager-initialised wrapper over the AprilTag backend.

    If the detector can't be constructed (missing ``pupil_apriltags``), the
    handle stays ``None`` and ``_detect_apriltag`` returns an empty list at this
    level. ``apriltag_available()`` exposes that state so the workflow's
    named-object blocks (``handlers/perception_blocks``) can fail LOUD with a
    German error at the block instead of silently yielding "no detections".
    """

    def __init__(self) -> None:
        self._apriltag_detector = None
        # pupil_apriltags.Detector.detect() wraps a C library that is NOT
        # thread-safe. Perception is a SINGLE shared instance and the workflow
        # interpreter spawns one thread per hat block, so two concurrent
        # detect calls (e.g. a when_object_seen hat + the main stack) would race
        # the shared C detector → possible segfault of the whole ROS node.
        # Serialize AprilTag detection with this per-detector lock.
        self._apriltag_lock = threading.Lock()
        self._init_apriltag()

    def apriltag_available(self) -> bool:
        """True when the AprilTag marker detector loaded."""
        return self._apriltag_detector is not None

    def detect(
        self,
        bgr: np.ndarray,
        camera: str,
        mode: str,
        aruco_id: int | None = None,
    ) -> list[Detection]:
        if mode == 'apriltag':
            return self._detect_apriltag(bgr, aruco_id=aruco_id)
        return []

    # ------------------------------------------------------------------
    # AprilTag
    # ------------------------------------------------------------------
    def _init_apriltag(self) -> None:
        """Construct the pupil_apriltags detector and let it look at one empty
        picture. On failure (missing dependency, init error) the detector stays
        None and detect_apriltag silently returns []."""
        try:
            from pupil_apriltags import Detector
            detector = Detector(
                families='tag36h11',
                nthreads=2,
                quad_decimate=1.0,
                quad_sigma=0.0,
                refine_edges=True,
                decode_sharpening=0.25,
                debug=False,
            )
            # The C library starts its threads inside the FIRST detection and
            # fills their task list without its lock: a real picture's list grows
            # and moves in memory while a late thread reads it, and the process
            # dies. The empty picture's list stays where it is, and after it both
            # threads wait for the lock's signal before they read one.
            detector.detect(np.zeros(_EMPTY_PICTURE_SHAPE, dtype=np.uint8))
            self._apriltag_detector = detector
        except Exception:
            self._apriltag_detector = None

    # Sub-pixel corner refinement criteria/window for the AprilTag corners.
    _SUBPIX_CRITERIA = (
        cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.01,
    )
    _SUBPIX_WIN = (5, 5)
    _SUBPIX_ZERO_ZONE = (-1, -1)

    @staticmethod
    def _refine_corners_subpix(gray: np.ndarray, corners_f: np.ndarray) -> np.ndarray:
        """Polish the float tag corners with ``cv2.cornerSubPix`` on the gray
        image. Returns the refined (4, 2) float64 corners in the SAME order;
        falls back to the raw corners on any failure or when the search window
        can't fit (tiny / image-edge tags), moved by
        ``UNREFINED_CORNER_SHIFT_PX`` onto OpenCV's convention (A13)."""
        try:
            pts = np.asarray(corners_f, dtype=np.float64).reshape(-1, 2)
            unrefined = pts + UNREFINED_CORNER_SHIFT_PX
            if pts.shape[0] < 1 or not np.all(np.isfinite(pts)):
                return unrefined
            h, w = gray.shape[:2]
            win_x, win_y = Perception._SUBPIX_WIN
            # cornerSubPix reads a (2*win+1) neighbourhood around each point; if
            # any corner sits within that margin of the image border the call
            # raises — bail to the raw corners rather than crash detection.
            margin_x, margin_y = win_x + 1, win_y + 1
            if (pts[:, 0].min() < margin_x or pts[:, 0].max() > w - 1 - margin_x
                    or pts[:, 1].min() < margin_y or pts[:, 1].max() > h - 1 - margin_y):
                return unrefined
            corners32 = pts.astype(np.float32).reshape(-1, 1, 2)
            refined = cv2.cornerSubPix(
                gray, corners32, Perception._SUBPIX_WIN,
                Perception._SUBPIX_ZERO_ZONE, Perception._SUBPIX_CRITERIA,
            )
            out = np.asarray(refined, dtype=np.float64).reshape(-1, 2)
            if out.shape != pts.shape or not np.all(np.isfinite(out)):
                return unrefined
            return out
        except Exception:
            return np.asarray(corners_f, dtype=np.float64) + UNREFINED_CORNER_SHIFT_PX

    def _detect_apriltag(self, bgr: np.ndarray, aruco_id: int | None) -> list[Detection]:
        if self._apriltag_detector is None:
            return []
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        # Serialize the non-thread-safe C detector across concurrent hat-block
        # threads (see __init__). Holding the lock only around .detect() keeps
        # the gray-conversion + result marshalling parallel.
        with self._apriltag_lock:
            results = self._apriltag_detector.detect(gray)
        detections: list[Detection] = []
        for r in results:
            if aruco_id is not None and r.tag_id != aruco_id:
                continue
            # Sub-pixel float corners (pupil's native CCW order) for the
            # downstream tag-pose math; a separate int-cast copy drives the
            # bbox so the existing overlay/bbox path is byte-unchanged.
            corners_f = np.asarray(r.corners, dtype=np.float64)
            # Sub-pixel corner polish. pupil already runs refine_edges=True, but
            # a cv2.cornerSubPix pass on the gray image squeezes the corners to
            # the local intensity-gradient saddle — yaw error scales as
            # pixel_noise / tag_edge_pixels, so a fraction-of-a-pixel corner
            # improvement directly tightens the recovered wrist roll. cornerSubPix
            # PRESERVES the input point order (it refines each point in place), so
            # pupil's CCW winding is kept. Guard tags too small / against the image
            # edge where the (5,5) search window can't fit — fall back to the raw
            # detector corners, moved onto OpenCV's convention, on any failure.
            corners_f = self._refine_corners_subpix(gray, corners_f)
            # Sub-pixel float centre — NOT int(). See Detection.centroid_px for the
            # measurement: the int cast truncated (never rounded), biasing every
            # grasp point by ~1.4 mm mean / 2.7 mm max in the same direction.
            # The centre is where the corners' diagonals cross (A13); pupil's own
            # centre, moved like raw corners, only when they give none.
            centre = _corner_centre(corners_f)
            if centre is None:
                centre = (float(r.center[0]) + UNREFINED_CORNER_SHIFT_PX,
                          float(r.center[1]) + UNREFINED_CORNER_SHIFT_PX)
            cx, cy = centre
            corners_i = corners_f.astype(int)
            xs, ys = corners_i[:, 0], corners_i[:, 1]
            x, y = int(xs.min()), int(ys.min())
            w, h = int(xs.max() - xs.min()), int(ys.max() - ys.min())
            detections.append(Detection(
                centroid_px=(cx, cy),
                bbox_px=(x, y, w, h),
                confidence=float(r.decision_margin) / 100.0,
                label=f'tag{r.tag_id}',
                aruco_id=int(r.tag_id),
                corners_px=corners_f,
            ))
        return detections
