# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``ArmLinkClient`` never blocks and never raises (spec B, B14 acceptance 3c; main spec §8.9, M19).

Real threads on the in-process pipe (``ipc.in_process_pair`` with a capacity: ``send_bytes`` blocks once the peer
stops reading, as a real pipe does after ≈ 8 KB, §12 P35). The assertions are structural — which thread touched the
pipe, which thread took the writer's lock — and timing is p99 only, never a max (FX-E3). Every wait below is a hang
guard that only a defect reaches.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import client as C  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402

HANG_GUARD_S = 10.0
PIPE_BYTES = 8192                     # what a real pipe holds before send_bytes blocks (§12 P35: 8 190 bytes)


class WatchedConnection:
    """A connection that records which threads called it."""

    def __init__(self, conn):
        self.conn = conn
        self.threads = set()

    def _seen(self):
        self.threads.add(threading.get_ident())

    def send_bytes(self, data):
        self._seen()
        return self.conn.send_bytes(data)

    def recv_bytes(self, maxlength=None):
        self._seen()
        return self.conn.recv_bytes(maxlength)

    def poll(self, timeout=0.0):
        self._seen()
        return self.conn.poll(timeout)

    def close(self):
        return self.conn.close()


class WatchedLock:
    """A lock that records which threads acquired it."""

    def __init__(self):
        self.lock = threading.Lock()
        self.threads = set()

    def acquire(self, *a, **kw):
        self.threads.add(threading.get_ident())
        return self.lock.acquire(*a, **kw)

    def release(self):
        return self.lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


def wait_until(done, guard=HANG_GUARD_S):
    end = time.monotonic() + guard
    while not done():
        if time.monotonic() > end:
            raise AssertionError("hang guard")
        time.sleep(0.001)


def blocked_client():
    """A client whose writer is blocked on a full pipe: the fake arm link never reads."""
    armlink_end, engine_end = ipc.in_process_pair(blocking=True, capacity_bytes=PIPE_BYTES)
    watched = WatchedConnection(engine_end)
    client = C.ArmLinkClient(watched)
    lock = WatchedLock()
    client._send_lock = lock                                   # noqa: SLF001 - the writer's lock, instrumented
    for _ in range(PIPE_BYTES // 10):                          # fill the pipe: the writer ends up in send_bytes
        client.heartbeat(0.01)
        time.sleep(0.0002)
    wait_until(lambda: armlink_end.queued_bytes() > PIPE_BYTES - 40)
    return client, watched, lock, armlink_end


class Client(unittest.TestCase):
    def test_heartbeat_never_blocks(self):
        client, watched, lock, armlink_end = blocked_client()
        self.addCleanup(armlink_end.close)
        me = threading.get_ident()
        coalesced_before = client.stats().get("hb_coalesced", 0)
        times = []
        for _ in range(2000):
            t0 = time.perf_counter_ns()
            ok = client.heartbeat(0.01)
            times.append(time.perf_counter_ns() - t0)
            self.assertTrue(ok)
        self.assertNotIn(me, watched.threads, "the caller never touches the pipe")
        self.assertNotIn(me, lock.threads, "the caller never waits on the writer's lock")
        coalesced = client.stats()["hb_coalesced"] - coalesced_before
        self.assertGreaterEqual(coalesced, 1999, "only the newest heartbeat waits")
        times.sort()
        p99 = times[int(len(times) * 0.99)] / 1000
        print(f"\nheartbeat() with the writer blocked: p50 {times[1000] / 1000:.1f} µs, p99 {p99:.1f} µs, "
              f"{coalesced} coalesced")
        self.assertLessEqual(p99, 100.0)

    def test_setpoint_latest_wins(self):
        client, _watched, _lock, armlink_end = blocked_client()
        q = [0.1, 0.9, 1.0, -0.3, 0.1, 0.6]
        for k in range(100):
            self.assertTrue(client.setpoint([v + k * 1e-3 for v in q]))
        self.assertGreaterEqual(client.stats()["sp_coalesced"], 99)
        received = []
        while armlink_end.poll(0.5):                         # the pipe drains: the writer goes on
            received.append(armlink_end.recv_bytes())
        setpoints = [f for name, f in map(ipc.decode, received) if name == "I_SETPOINT"]
        self.assertEqual(len(setpoints), 1, "exactly the newest one arrives")
        self.assertAlmostEqual(setpoints[0]["q"][0], q[0] + 99e-3, places=12)
        armlink_end.close()

    def test_process_gone(self):
        armlink_end, engine_end = ipc.in_process_pair(blocking=True)
        states = []
        client = C.ArmLinkClient(engine_end, on_link_state=lambda *a: states.append(a))
        self.assertTrue(client.heartbeat(0.01))
        armlink_end.close()                                  # the arm-link process is gone
        wait_until(lambda: states)
        for _ in range(200):
            self.assertFalse(client.heartbeat(0.01))
            self.assertFalse(client.setpoint([0.0] * 6))
        self.assertEqual(states, [("absent", "absent", "armlink_gone")], "reported exactly once")
        t0 = time.monotonic()
        result = client.energise()
        self.assertEqual((result.ok, result.code), (False, "armlink_gone"))
        self.assertLess(time.monotonic() - t0, 0.1, "a request answers at once, without waiting")
        self.assertIn("Armsteuerung", result.sentence_de)
        prep = client.teleop_prepare()
        self.assertEqual(prep.code, "armlink_gone")

    def test_heartbeat_swallows_internal_errors(self):
        class Broken:
            def send_bytes(self, data):
                raise RuntimeError("a foreign failure inside the connection")

            def recv_bytes(self, maxlength=None):
                time.sleep(HANG_GUARD_S)

            def poll(self, timeout=0.0):
                return False

            def close(self):
                pass

        states = []
        client = C.ArmLinkClient(Broken(), on_link_state=lambda *a: states.append(a))
        self.assertTrue(client.heartbeat(0.01), "handed to the writer")
        wait_until(lambda: client.gone)
        self.assertFalse(client.heartbeat(0.01))
        self.assertEqual(client.stats()["send_errors"], 1)
        self.assertEqual(states, [("absent", "absent", "armlink_gone")])
        healthy = C.ArmLinkClient(ipc.in_process_pair()[0])
        self.assertFalse(healthy.heartbeat(object()), "an argument that cannot be sent: False, nothing raised")
        self.assertFalse(healthy.setpoint([float("nan")] * 5))
        self.assertEqual(healthy.stats()["hb_errors"], 1)
        self.assertEqual(healthy.stats()["sp_errors"], 1)

    def test_a_request_times_out_busy(self):
        armlink_end, engine_end = ipc.in_process_pair(blocking=True)
        self.addCleanup(armlink_end.close)
        clock_start = time.monotonic()
        client = C.ArmLinkClient(engine_end)
        with mock.patch.object(C, "REQUEST_TIMEOUT_S", 0.2):
            result = client._result("energise")              # noqa: SLF001 - the shared request path
        self.assertEqual(result.code, "busy")
        self.assertLess(time.monotonic() - clock_start, 2.0)


if __name__ == "__main__":
    unittest.main()
