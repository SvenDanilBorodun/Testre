"""AprilTag detector thread-safety (perception.py).

``pupil_apriltags.Detector.detect()`` wraps a C library that is NOT
thread-safe, but ``Perception`` is a single shared instance and the workflow
interpreter spawns one thread per hat block. Two concurrent AprilTag detect
calls (e.g. a ``when_object_seen`` hat racing the main stack) would race the
shared C detector → possible segfault of the whole ROS node.

These tests assert the per-detector lock serializes concurrent AprilTag
detection: a fake detector records whether two ``.detect()`` calls ever overlap.

The library also races against itself, inside its FIRST detection (see
``Perception._init_apriltag``): the last tests hold the empty picture that comes
before the first real one.
"""

from __future__ import annotations

import sys
import threading
import time
import types

import numpy as np
import pytest

from physical_ai_server.workflow.perception import Perception


class _OverlapTrackingDetector:
    """Stand-in for ``pupil_apriltags.Detector``. ``detect`` records the peak
    number of threads inside it at once and dwells briefly so an unlocked race
    would actually overlap."""

    def __init__(self) -> None:
        self._counter_lock = threading.Lock()
        self._inside = 0
        self.max_concurrent = 0
        self.calls = 0

    def detect(self, gray):  # noqa: D401 — mirrors pupil_apriltags API
        with self._counter_lock:
            self._inside += 1
            self.calls += 1
            self.max_concurrent = max(self.max_concurrent, self._inside)
        # Dwell so a missing lock would let a second thread enter concurrently.
        time.sleep(0.02)
        with self._counter_lock:
            self._inside -= 1
        return []  # no tags — the marshalling loop is a no-op


def _img():
    return np.zeros((16, 16, 3), dtype=np.uint8)


def test_apriltag_lock_present():
    p = Perception()
    assert hasattr(p, '_apriltag_lock')
    # A real lock exposes acquire/release.
    assert hasattr(p._apriltag_lock, 'acquire')
    assert hasattr(p._apriltag_lock, 'release')


def test_concurrent_detect_marker_is_serialized():
    """Many threads calling detect (apriltag mode) concurrently must NEVER be
    inside the C detector at the same time — the lock serializes them."""
    p = Perception()
    fake = _OverlapTrackingDetector()
    p._apriltag_detector = fake

    n_threads = 8
    barrier = threading.Barrier(n_threads)
    errors: list[BaseException] = []

    def worker():
        try:
            barrier.wait()  # release all threads at once → maximal contention
            p.detect(_img(), camera='scene', mode='apriltag', aruco_id=None)
        except BaseException as exc:  # noqa: BLE001 — surface to the assert
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f'worker raised: {errors!r}'
    assert fake.calls == n_threads, 'every call should reach the detector'
    # The whole point: never two threads inside the non-thread-safe detector.
    assert fake.max_concurrent == 1, (
        f'detector was entered by {fake.max_concurrent} threads at once — '
        'the apriltag lock is not serializing concurrent detection'
    )


def test_lock_held_around_detect_call():
    """Direct proof the lock is held while .detect() runs: the detector checks
    that the Perception lock cannot be acquired from another thread mid-detect."""
    p = Perception()
    held_during_detect = {'value': None}

    class _LockProbeDetector:
        def detect(self, gray):
            # Try to acquire the SAME lock from "another" logical path; it must
            # already be held by _detect_apriltag, so a non-blocking acquire
            # fails.
            acquired = p._apriltag_lock.acquire(blocking=False)
            held_during_detect['value'] = not acquired
            if acquired:
                p._apriltag_lock.release()
            return []

    p._apriltag_detector = _LockProbeDetector()
    p.detect(_img(), camera='scene', mode='apriltag', aruco_id=None)
    assert held_during_detect['value'] is True, (
        'the apriltag lock was NOT held during .detect()'
    )


def test_unknown_mode_returns_empty():
    """A non-apriltag mode (the colour/COCO modes were removed) returns [] rather
    than raising."""
    p = Perception()
    assert p.detect(_img(), camera='scene', mode='color') == []


def _perception_with(monkeypatch, on_detect):
    """A ``Perception`` whose ``pupil_apriltags`` is a fake. ``on_detect(perception,
    detector, image)`` runs inside every detection."""
    p = Perception.__new__(Perception)

    class _Detector:
        def __init__(self, **options):
            self.options = options

        def detect(self, image):
            on_detect(p, self, image)
            return []

    monkeypatch.setitem(
        sys.modules, 'pupil_apriltags', types.SimpleNamespace(Detector=_Detector))
    p.__init__()
    return p


def test_the_first_detection_is_an_empty_picture_nobody_else_can_reach(monkeypatch):
    """The library's threads start inside the first detection, and a real picture
    there can crash the node. So a new detector sees one empty picture before
    anybody can hand it a real one."""
    calls = []
    p = _perception_with(monkeypatch, lambda perception, detector, image: calls.append(
        (detector, perception._apriltag_detector, image)))

    assert len(calls) == 1
    detector, published, image = calls[0]
    assert p._apriltag_detector is detector
    assert published is None, 'the detector was handed out before its first detection'
    assert image.dtype == np.uint8 and image.ndim == 2
    assert image.min() == image.max(), 'only a picture without an edge ends in runs without a task'

    # The library's own arithmetic (apriltag_quad_thresh.c, AprilTag 3.1.0).
    threads = detector.options['nthreads']
    rows, cols = image.shape
    assert rows >= 4, 'threshold() reads beside its 4 x 4 tiles'
    assert cols == 32767, 'the widest it takes: the threads start while it is thresholded'
    union_find = len(range(1, rows, 1 + rows // (10 * threads)))
    step = 1 + (rows - 1) // threads
    clusters = len(range(1, rows - 1, step))
    assert max(union_find, clusters) <= 8, 'the ninth task moves the list under a late thread'
    cluster_map = int(0.2 * cols * rows) // ((rows - 1) // step + 1)
    assert 8 * 2 * cluster_map // 2048 >= 8, 'do_gradient_clusters() writes past its memory pools'


def test_a_first_detection_that_fails_leaves_the_detector_off(monkeypatch):
    def fail(perception, detector, image):
        raise RuntimeError('no detection')

    p = _perception_with(monkeypatch, fail)
    assert not p.apriltag_available()
    assert p.detect(_img(), camera='scene', mode='apriltag') == []
