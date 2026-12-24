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

# pupil_apriltags counts a pixel's centre at i + 0.5, OpenCV (and with it every
# projection here) at i: exactly half a pixel, whatever the blur, the tag's
# size or the picture's quality. One reading scatters by up to about 0.2 px
# around it: the detector samples across an edge in quarter pixels, so an
# upright tag whose edges lie on pixel borders reads +0.3 ... +0.5 px.
DETECTOR_TO_OPENCV_PX = -0.5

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
    # In OpenCV's pixel convention (DETECTOR_TO_OPENCV_PX): the intersection of
    # the diagonals of corners_px (see _corner_centre).
    centroid_px: tuple[float, float]
    bbox_px: tuple[int, int, int, int]   # x, y, w, h
    confidence: float
    label: str
    aruco_id: int | None = None
    world_xyz_m: tuple[float, float, float] | None = None
    # AprilTag only: the 4 tag corners in image pixels as a float (4, 2) ndarray,
    # in pupil_apriltags' native counter-clockwise order and in OpenCV's pixel
    # convention (DETECTOR_TO_OPENCV_PX). Kept as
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
            # The detector's own sub-pixel corners (pupil's native CCW order), on
            # OpenCV's convention; a separate int-cast copy drives the bbox.
            # refine_edges fits each side of the black square along its whole
            # length and a corner is where two sides meet. No corner search
            # (cv2.cornerSubPix) goes on top: at the tower camera's 4 to 9 px
            # per cell its window also holds the tag's inner cells and the rim
            # of the label's white margin and pulls single corners towards
            # them, which turns and shifts the grasp
            # (test_perception_corner_accuracy.py). Past about 10 px per cell
            # the lens bends an edge visibly and the straight fit is the worse
            # one: measure again before the camera or its height changes. Only
            # a Kamera-Tafel printed larger than A4 gets there (A3: 13.8), and
            # it still measures the lens better than an A4 sheet.
            corners_f = np.asarray(r.corners, dtype=np.float64) + DETECTOR_TO_OPENCV_PX
            # Sub-pixel float centre — NOT int(). See Detection.centroid_px for the
            # measurement: the int cast truncated (never rounded), biasing every
            # grasp point by ~1.4 mm mean / 2.7 mm max in the same direction.
            # The centre is where the corners' diagonals cross; pupil's own
            # centre, moved like the corners, only when they give none.
            centre = _corner_centre(corners_f)
            if centre is None:
                centre = (float(r.center[0]) + DETECTOR_TO_OPENCV_PX,
                          float(r.center[1]) + DETECTOR_TO_OPENCV_PX)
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
