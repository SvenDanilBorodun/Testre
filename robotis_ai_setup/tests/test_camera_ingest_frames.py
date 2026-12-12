# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""mi-1 and mi-2 (release 2.41.10): the camera ingest node keeps a silent
sender's connection and publishes only whole JPEGs.

mi-1: a sender writes only when its camera has a frame, and a tower camera's
first frame may take ``scene_split.FIRST_FRAME_WAIT_S`` (10 s); the studio
sender is silent through a fault. A 5 s receive timeout closed such a
connection, and the sender's next frame went into the closed socket (review
A, probe p4: the first frame lost, the second ``BrokenPipeError``, then a
reconnect with back-off). The connection now has no idle cut; TCP keepalive
reaps a peer that is gone.

mi-2: every camera id was published as ``format='jpeg'`` whatever its bytes
(p4: eight bytes of ``GARBAGE!`` published). Every image payload (the camera
ids and the studio picture, id 16) must now be a complete JPEG
(``scene_split.jpeg_complete``: SOI, a clean header to the first SOS, an EOI
after it) of a readable size between 1 and ``_MAX_IMAGE_SIDE`` per side; any
other is dropped and counted by the existing rate-limited warning. The hello
(255) and the state (17) are not images and keep their own rules.

The node is loaded under ``ros_stubs`` with the helpers of
test_camera_ingest_studio.py (its loopback client drives the node's real
per-connection handler).
"""

import socket
import threading
import time
import unittest

import test_camera_ingest_studio as studio
from timeout_guard import BoundedTestCase

_SPLIT = studio._SPLIT
_jpeg = studio._jpeg
_frame = studio._frame
_make_node = studio._make_node
_publisher = studio._publisher
_published = studio._published

try:  # numpy/cv2 may be absent on a bare runner.
    import cv2
    import numpy as np
    _HAVE_CV2 = True
except ImportError:  # pragma: no cover - environment dependent
    _HAVE_CV2 = False

_CAMERA_TOPICS = {0: '/gripper/image_raw/compressed', 1: '/scene/image_raw/compressed',
                  2: '/phone/image_raw/compressed', _SPLIT.STUDIO_CAM_ID: _SPLIT.STUDIO_TOPIC}

_NOT_WHOLE = {
    'eight bytes of garbage (review A, p4)': b'GARBAGE!',
    'no SOF and nothing decodable': b'\xff\xd8\xff\xe0 not really a jpeg \xff\xd9',
    'cut off before its EOI': _jpeg(640, 480)[:-2],
    'cut off inside its header': _jpeg(640, 480)[:12],
    'an empty scan': _jpeg(640, 480, body=b''),
    'zeros': b'\x00' * 64,
}


def _wait_until(predicate, timeout_s):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class ASilentSenderKeepsItsConnection(BoundedTestCase):
    """mi-1."""

    TEST_TIMEOUT_S = 60.0

    def test_a_frame_after_6_s_of_silence_is_published(self):
        node = _make_node('tower_v1')
        client = studio._LoopbackClient(node)
        self.addCleanup(client.sock.close)
        time.sleep(6.0)                       # longer than the old 5 s receive timeout
        frame = _jpeg(640, 480)
        try:
            client.send(_frame(0, frame))
        except OSError:
            pass                              # the node closed the connection
        pub = _publisher(node, '/gripper/image_raw/compressed')
        self.assertTrue(_wait_until(lambda: len(pub.published) == 1, 2.0),
                        'the frame after the silence was lost')
        self.assertEqual(pub.published[0].data, frame)
        self.assertTrue(client.handler.is_alive(), 'the node ended the connection')
        self.assertEqual(client.finish(), b'')

    def test_the_connection_has_no_receive_timeout_and_keepalive_on(self):
        node = _make_node()
        listener = socket.create_server(('127.0.0.1', 0))
        try:
            sock = socket.create_connection(listener.getsockname(), timeout=5.0)
            conn, addr = listener.accept()
        finally:
            listener.close()
        self.addCleanup(sock.close)
        handler = threading.Thread(target=node._client_handler, args=(conn, addr), daemon=True)
        handler.start()
        self.assertTrue(_wait_until(
            lambda: conn.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) != 0, 2.0),
            'no TCP keepalive on the connection')
        self.assertIsNone(conn.gettimeout(), 'the connection still has a receive timeout')
        sock.shutdown(socket.SHUT_WR)
        handler.join(5.0)
        self.assertFalse(handler.is_alive(), 'EOF did not end the connection')


class OnlyAWholeJpegIsPublished(unittest.TestCase):
    """mi-2."""

    def test_a_payload_that_is_not_a_whole_jpeg_is_dropped_on_every_image_id(self):
        for profile in (None, 'legacy', 'tower_v1'):
            for cam_id, topic in _CAMERA_TOPICS.items():
                for case, payload in _NOT_WHOLE.items():
                    with self.subTest(profile=profile, cam_id=cam_id, case=case):
                        node = _make_node(profile)
                        node._publish(cam_id, payload, studio._CAPTURE_NS)
                        self.assertEqual(_publisher(node, topic).published, [])
                        self.assertEqual(sum(node._frame_counts.values()), 0)
                        warnings = node.get_logger().lines('warn')
                        self.assertEqual(len(warnings), 1, warnings)
                        self.assertIn(f'cam_id={cam_id}', warnings[0])

    def test_a_jpeg_whose_size_is_not_sane_is_dropped(self):
        for width, height in ((0, 480), (640, 0), (65535, 65535), (4097, 480), (640, 4097)):
            for cam_id, topic in _CAMERA_TOPICS.items():
                with self.subTest(size=f'{width}x{height}', cam_id=cam_id):
                    node = _make_node('legacy')
                    node._publish(cam_id, _jpeg(width, height), studio._CAPTURE_NS)
                    self.assertEqual(_publisher(node, topic).published, [])
                    warnings = node.get_logger().lines('warn')
                    self.assertEqual(len(warnings), 1, warnings)
                    self.assertIn(f'{width}x{height}', warnings[0])

    def test_whole_jpegs_of_every_sane_size_pass_with_trailing_bytes_too(self):
        for width, height in ((640, 480), (1, 1), (1920, 1080), (4096, 4096), (480, 640)):
            for tail in (b'', b'\x00\x00', b'\xff\xff'):
                for cam_id, topic in _CAMERA_TOPICS.items():
                    with self.subTest(size=f'{width}x{height}', tail=tail, cam_id=cam_id):
                        node = _make_node('legacy')
                        payload = _jpeg(width, height) + tail
                        node._publish(cam_id, payload, studio._CAPTURE_NS)
                        self.assertEqual([m.data for m in _publisher(node, topic).published],
                                         [payload])
                        self.assertEqual(node.get_logger().lines('warn'), [])

    def test_100_refused_frames_warn_once_per_id(self):
        node = _make_node('legacy')
        for _ in range(100):
            node._publish(0, b'GARBAGE!', studio._CAPTURE_NS)
            node._publish(2, _jpeg(640, 480)[:-2], studio._CAPTURE_NS)
        warnings = node.get_logger().lines('warn')
        self.assertEqual(len(warnings), 2, warnings[:4])
        self.assertIn('cam_id=0', warnings[0])
        self.assertIn('cam_id=2', warnings[1])

    def test_the_tower_scene_size_check_still_runs_after_the_whole_jpeg_check(self):
        node = _make_node('tower_v1')
        scene = _publisher(node, '/scene/image_raw/compressed')
        node._publish(1, _jpeg(1280, 960), studio._CAPTURE_NS)
        node._publish(1, _jpeg(640, 480), studio._CAPTURE_NS)
        self.assertEqual([m.data for m in scene.published], [_jpeg(640, 480)])
        warnings = node.get_logger().lines('warn')
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn('1280x960', warnings[0])

    def test_the_state_is_not_judged_as_an_image(self):
        node = _make_node('tower_v1')
        state = studio._tower_state()
        node._publish(_SPLIT.STATE_CAM_ID, state, studio._CAPTURE_NS)
        self.assertEqual([m.data for m in _publisher(node, _SPLIT.STATE_TOPIC).published],
                         [state.decode('utf-8')])
        self.assertEqual(node.get_logger().lines('warn'), [])

    @unittest.skipUnless(_HAVE_CV2, 'cv2/numpy not available')
    def test_a_frame_the_bridge_encodes_is_published(self):
        image = np.random.default_rng(7).integers(0, 256, (480, 640, 3), dtype=np.uint8)
        for quality in (80, 95):
            with self.subTest(quality=quality):
                data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
                node = _make_node('tower_v1')
                for cam_id in (0, 1, 2):
                    node._publish(cam_id, data, studio._CAPTURE_NS)
                self.assertEqual(sum(len(m) for m in _published(node).values()), 3)
                self.assertEqual(node.get_logger().lines('warn'), [])


if __name__ == '__main__':
    unittest.main()
