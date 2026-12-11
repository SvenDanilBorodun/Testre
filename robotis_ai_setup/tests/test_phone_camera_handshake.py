# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""mi-4 (release 2.41.10): one idle TCP client no longer blocks the phone
camera receiver.

``PhoneCameraServer.start`` wrapped the listening socket for TLS with the
default ``do_handshake_on_connect=True``, so every handshake ran inside
``accept()`` on the one serving thread: a client that connected and never sent
a ClientHello blocked every other phone until it closed (data-pipeline review
A, probe p5: ``URLError`` after 3 s). The handshake now runs in each
connection's own thread, bounded by ``HANDSHAKE_TIMEOUT_S``. The receiver
stays LAN-reachable and unauthenticated by design; only the blocking goes.

Over a real loopback TLS socket with a throw-away self-signed certificate
(openssl); skips locally without openssl, fails on CI.
"""

import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import time
import unittest
import urllib.request
from unittest import mock

from gui.app import phone_camera
from timeout_guard import BoundedTestCase


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def _self_signed(directory):
    openssl = shutil.which('openssl')
    if openssl is None:
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            raise AssertionError('no openssl on the CI runner')
        raise unittest.SkipTest('needs openssl for a test certificate')
    cert, key = os.path.join(directory, 'cert.pem'), os.path.join(directory, 'key.pem')
    subprocess.run([openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', key,
                    '-out', cert, '-days', '1', '-subj', '/CN=edubotics-phone-cam'],
                   check=True, capture_output=True, timeout=60)
    return cert, key


class OneIdleClientBlocksNobody(BoundedTestCase):

    TEST_TIMEOUT_S = 60.0

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        cert, key = _self_signed(self.dir)
        self.port = _free_port()
        self.slot = phone_camera.LatestFrameSlot()
        self.server = phone_camera.PhoneCameraServer(cert, key, self.slot, port=self.port,
                                                     host='127.0.0.1')
        self.server.start()
        self.addCleanup(self.server.shutdown)
        self.context = ssl._create_unverified_context()

    def idle_client(self):
        """A TCP connection that never sends a ClientHello."""
        sock = socket.create_connection(('127.0.0.1', self.port), timeout=5.0)
        self.addCleanup(sock.close)
        time.sleep(0.3)
        return sock

    def health(self, timeout_s=3.0):
        """``200`` or the name of the error, within ``timeout_s``."""
        try:
            with urllib.request.urlopen(f'https://127.0.0.1:{self.port}/health',
                                        context=self.context, timeout=timeout_s) as answer:
                return answer.status
        except Exception as exc:  # noqa: BLE001 — the test reports what happened
            return type(exc).__name__

    def test_a_request_is_served_while_a_client_idles_before_its_handshake(self):
        self.assertEqual(self.health(), 200)
        self.idle_client()
        self.assertEqual(self.health(), 200, 'one idle client blocked the receiver (review A, p5)')

    def test_five_idle_clients_block_no_frame(self):
        for _ in range(5):
            self.idle_client()
        body = b'\xff\xd8 a phone frame \xff\xd9'
        request = urllib.request.Request(f'https://127.0.0.1:{self.port}/frame', data=body,
                                         method='POST',
                                         headers={'Content-Type': 'image/jpeg'})
        try:
            with urllib.request.urlopen(request, context=self.context, timeout=3.0) as answer:
                status = answer.status
        except Exception as exc:  # noqa: BLE001 — the test reports what happened
            status = type(exc).__name__
        self.assertEqual(status, 204, 'idle clients blocked the phone frame')
        self.assertEqual(self.slot.get()[0], body)

    def test_an_idle_client_is_closed_after_the_handshake_timeout(self):
        with mock.patch.object(phone_camera, 'HANDSHAKE_TIMEOUT_S', 0.5, create=True):
            sock = self.idle_client()
            sock.settimeout(5.0)
            started = time.monotonic()
            try:
                closed = sock.recv(1) == b''
            except ConnectionResetError:
                closed = True
            except socket.timeout:
                closed = False
        self.assertTrue(closed, 'the idle connection was never closed')
        self.assertLess(time.monotonic() - started, 3.0)

    def test_the_shipped_handshake_timeout_is_10_s(self):
        self.assertEqual(getattr(phone_camera, 'HANDSHAKE_TIMEOUT_S', None), 10.0)

    def test_a_client_idle_after_its_handshake_is_closed_after_the_request_timeout(self):
        # Verification F5: a client that finished its handshake and then sends
        # nothing held its thread forever. The handler's read timeout (30 s,
        # shortened here) closes it; requests are served as before.
        with mock.patch.object(phone_camera._PhoneRequestHandler, 'timeout', 0.5):
            raw = socket.create_connection(('127.0.0.1', self.port), timeout=5.0)
            tls = self.context.wrap_socket(raw, server_hostname='edubotics-phone-cam')
            self.addCleanup(tls.close)
            tls.settimeout(5.0)
            started = time.monotonic()
            try:
                closed = tls.recv(1) == b''
            except (ConnectionResetError, ssl.SSLError):
                closed = True
            except socket.timeout:
                closed = False
            self.assertTrue(closed, 'the idle connection was never closed')
            self.assertLess(time.monotonic() - started, 3.0)
            self.assertEqual(self.health(), 200)

    def test_the_shipped_request_timeout_is_30_s(self):
        self.assertEqual(phone_camera._PhoneRequestHandler.timeout, 30.0)


if __name__ == '__main__':
    unittest.main()
