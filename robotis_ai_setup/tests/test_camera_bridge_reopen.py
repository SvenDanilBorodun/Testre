# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""MA-4 (release 2.41.10): the Windows capture worker reopens a camera that
stopped sending frames by TIME, not by a count of failed reads.

``_CaptureWorker.run`` reopened only after 10 failed reads in a row, and on
Media Foundation one read of a camera that is plugged in but silent blocks
for OpenCV's 10 s sample wait (``cap_msmf.cpp``, ``grabFrame``): up to about
100 s with a dead picture (data-pipeline review A, MA-4). Now a camera that
delivered no good frame for ``_SILENCE_REOPEN_S`` (3 s) is released and opened
again at its next failed read, so on MSMF after one blocking read (about
10 s); before its first frame after an open it gets ``_FIRST_FRAME_REOPEN_S``
(10 s), the tower verifier's first-frame rule, because Media Foundation starts
the stream at the first read (release 2.41.2 switched working cameras off for
counting that start-up as silence), and at least two failed reads, because one
MSMF read alone reaches that grace (verification F1). A short run of failed
reads that ends in a frame reopens nothing.

The loop runs in the test's own thread on a fake clock (``camera_bridge.time``
replaced); each scripted read advances it by the time the read took.
"""

import sys
import types
import unittest
from unittest import mock

from gui.app import camera_bridge, constants
from timeout_guard import BoundedTestCase

_FRAME_S = 1 / 30
_SILENCE_S = 3.0          # the shipped _SILENCE_REOPEN_S
_FIRST_S = 10.0           # the shipped _FIRST_FRAME_REOPEN_S


class _Frame:
    """A frame of exactly the bridge's target size (no resize, no crop)."""

    shape = (constants.CAMERA_HEIGHT, constants.CAMERA_WIDTH, 3)


class _FakeTime:
    """``monotonic`` and ``sleep`` of a clock that only the test moves."""

    def __init__(self, start=1000.0):
        self.now = start

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _ScriptedCap:
    """One open of a camera: each read takes ``seconds`` of the fake clock
    and returns a frame (``True``) or nothing (``False``); after the script
    the worker is stopped."""

    def __init__(self, clock, script, worker, log):
        self.clock = clock
        self.script = list(script)
        self.worker = worker
        self.log = log

    def read(self):
        if not self.script:
            self.worker.stop()
            return False, None
        ok, seconds = self.script.pop(0)
        self.clock.now += seconds
        self.log.append(('frame' if ok else 'fail', self.clock.now))
        return (True, _Frame()) if ok else (False, None)

    def release(self):
        self.log.append(('release', self.clock.now))


def _frames(n):
    return [(True, _FRAME_S)] * n


def _fails(n, seconds):
    return [(False, seconds)] * n


class _ReopenCase(BoundedTestCase):

    TEST_TIMEOUT_S = 30.0

    def run_worker(self, *scripts, prepare=None):
        """Run the capture loop over one scripted cap per open; the last
        script ends the run. Returns the event log and the worker; the
        worker's error at each open is in ``self.errors_at_open``.
        ``prepare(worker, clock, log)`` runs before the loop."""
        self.errors_at_open = []
        clock = _FakeTime()
        worker = camera_bridge._CaptureWorker(1, 'scene', 0)
        log = []
        if prepare is not None:
            prepare(worker, clock, log)
        caps = [_ScriptedCap(clock, script, worker, log) for script in scripts]

        def open_capture(index, width, height, fps):
            log.append(('open', clock.now))
            self.errors_at_open.append(worker.last_error_de)
            if not caps:
                worker.stop()
                return _ScriptedCap(clock, [], worker, log), {'msmf': True}
            return caps.pop(0), {'fps': 30.0, 'fourcc': '', 'msmf': True}

        stand_in_cv2 = types.SimpleNamespace(resize=lambda frame, size: frame)
        with mock.patch.dict(sys.modules, {'cv2': stand_in_cv2}), \
                mock.patch.object(camera_bridge, 'time', clock), \
                mock.patch.object(camera_bridge.win_camera, 'open_capture', open_capture):
            worker.run()
        return log, worker

    @staticmethod
    def opens(log):
        return [t for kind, t in log if kind == 'open']

    @staticmethod
    def last(log, kind, before):
        return max(t for k, t in log if k == kind and t <= before)


class ASilentCameraIsReopenedByTime(_ReopenCase):

    def test_a_camera_that_goes_silent_on_msmf_is_reopened_after_one_blocking_read(self):
        # Review A's MA-4: each read of the silent camera waits out MSMF's
        # 10 s; ten of them reopened after about 100 s.
        log, _worker = self.run_worker(_frames(5) + _fails(20, 10.0), _frames(3))
        opens = self.opens(log)
        self.assertEqual(len(opens), 2, log)
        last_frame = self.last(log, 'frame', opens[1])
        self.assertLessEqual(opens[1] - last_frame, 11.0, 'the silent camera waited too long')
        released = [t for kind, t in log if kind == 'release']
        self.assertTrue(released and abs(released[0] - (opens[1] - 0.5)) < 1e-6, log)
        self.assertEqual(self.errors_at_open[0], '')
        self.assertIn("Kamera 'scene' liefert keine Bilder", self.errors_at_open[1])

    def test_fast_failing_reads_reopen_after_3_s_of_silence(self):
        log, _worker = self.run_worker(_frames(5) + _fails(100, 0.1), _frames(3))
        opens = self.opens(log)
        last_frame = self.last(log, 'frame', opens[1])
        silence = opens[1] - 0.5 - last_frame            # minus the pause after the release
        self.assertGreaterEqual(silence, _SILENCE_S - 1e-9)
        self.assertLess(silence, _SILENCE_S + 0.2)

    def test_a_read_that_fails_at_once_waits_before_the_next_one(self):
        # Verification F2: reads that fail at once (0 s each) must not spin a
        # core for the 3 s of the silence rule. The worker's stop event is
        # watched: every failed read that does not reopen is followed by one
        # wait of _FAILED_READ_WAIT_S, here advancing the fake clock by it.
        def record_waits(worker, clock, log):
            def wait(timeout=None):
                log.append(('wait', timeout))
                clock.now += timeout
                return worker._halt.is_set()
            worker._halt.wait = wait

        log, _worker = self.run_worker(_frames(5) + _fails(2000, 0.0), _frames(2),
                                       prepare=record_waits)
        kinds = [kind for kind, _t in log]
        opens = self.opens(log)
        self.assertEqual(len(opens), 2, 'no reopen: the failed reads never let time pass')
        before_reopen = kinds[:kinds.index('release')]
        fails = before_reopen.count('fail')
        self.assertEqual(before_reopen.count('wait'), fails - 1,
                         'a failed read that reopened nothing did not wait')
        for i, kind in enumerate(before_reopen[:-1]):
            if kind == 'fail':
                self.assertEqual(before_reopen[i + 1], 'wait', i)
        self.assertEqual({t for kind, t in log if kind == 'wait'},
                         {camera_bridge._FAILED_READ_WAIT_S})
        silence = opens[1] - 0.5 - self.last(log, 'frame', opens[1])
        self.assertGreaterEqual(silence, _SILENCE_S - 1e-9)
        self.assertLess(silence, _SILENCE_S + 2 * camera_bridge._FAILED_READ_WAIT_S)

    def test_a_short_run_of_failed_reads_that_ends_in_a_frame_reopens_nothing(self):
        # 25 failed reads in 2.5 s, then frames again: a glitch, not a dead camera.
        log, worker = self.run_worker(_frames(5) + _fails(25, 0.1) + _frames(5))
        self.assertEqual(len(self.opens(log)), 1, log)
        self.assertEqual(worker.last_error_de, '')
        self.assertEqual(worker.latest()[1], 10)

    def test_the_first_frame_after_an_open_may_take_up_to_10_s(self):
        # Media Foundation starts the stream at the first read; a camera whose
        # first frame takes 6 s is not switched off for it (release 2.41.2).
        log, worker = self.run_worker(_fails(12, 0.5) + _frames(5))
        self.assertEqual(len(self.opens(log)), 1, log)
        self.assertEqual(worker.latest()[1], 5)

    def test_a_first_frame_after_one_full_msmf_read_wait_is_kept(self):
        # Verification F1: OpenCV's MSMF read waits 10 s itself, so the first
        # read of a slow-starting camera fails right at the 10 s grace; the
        # second read of the SAME open has the frame 2 s later. One failed
        # read never reopens before the first frame.
        log, worker = self.run_worker([(False, 10.0), (True, 2.0)] + _frames(3))
        self.assertEqual(len(self.opens(log)), 1, log)
        self.assertEqual(worker.latest()[1], 4)
        self.assertEqual(worker.last_error_de, '')

    def test_a_camera_dead_from_the_open_on_msmf_is_reopened_after_two_reads(self):
        # About 20 s on MSMF (two 10 s reads), accepted (verification F1).
        log, _worker = self.run_worker(_fails(5, 10.0), _frames(2))
        opens = self.opens(log)
        self.assertEqual(len(opens), 2, log)
        self.assertEqual([kind for kind, _t in log][:4], ['open', 'fail', 'fail', 'release'])
        self.assertAlmostEqual(opens[1] - 0.5 - opens[0], 20.0, places=6)

    def test_a_camera_that_never_delivers_after_an_open_is_reopened_after_10_s(self):
        log, _worker = self.run_worker(_fails(40, 0.5), _frames(2))
        opens = self.opens(log)
        self.assertGreaterEqual(len(opens), 2, log)
        waited = opens[1] - 0.5 - opens[0]
        self.assertGreaterEqual(waited, _FIRST_S - 1e-9)
        self.assertLess(waited, _FIRST_S + 0.6)

    def test_the_rule_is_3_s_of_silence_and_10_s_before_the_first_frame(self):
        self.assertEqual(getattr(camera_bridge, '_SILENCE_REOPEN_S', None), _SILENCE_S)
        self.assertEqual(getattr(camera_bridge, '_FIRST_FRAME_REOPEN_S', None), _FIRST_S)
        self.assertEqual(getattr(camera_bridge, '_FIRST_FRAME_MIN_FAILED_READS', None), 2)
        self.assertFalse(hasattr(camera_bridge, '_MAX_READ_FAILURES'),
                         'the count rule is gone; the reopen is time-based')

    def test_the_reopen_uses_the_same_index(self):
        # The role stays bound to its OpenCV index (MA-1, binding the role to the
        # camera itself, is not in this release); only the time to the reopen changes.
        indices = []
        clock = _FakeTime()
        worker = camera_bridge._CaptureWorker(1, 'scene', 4)
        log = []
        caps = [_ScriptedCap(clock, _frames(1) + _fails(5, 1.0), worker, log),
                _ScriptedCap(clock, _frames(1), worker, log)]

        def open_capture(index, width, height, fps):
            indices.append(index)
            return caps.pop(0), {'msmf': True}

        with mock.patch.dict(sys.modules, {'cv2': types.SimpleNamespace(resize=None)}), \
                mock.patch.object(camera_bridge, 'time', clock), \
                mock.patch.object(camera_bridge.win_camera, 'open_capture', open_capture):
            worker.run()
        self.assertEqual(indices, [4, 4])


if __name__ == '__main__':
    unittest.main()
