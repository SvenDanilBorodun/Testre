# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The simulated board's cable on the wall clock (``armlink_child.WallPort``, dev/CI only): a write waits for nobody, and the board
hears it at the moment it was written, however far behind this process is with running the board.

With one lock for both a writer waited up to 1.9 s on a busy PC while the reader made up the board's lost time. The board had no
heartbeat for so long, and an ordinary lesson ended with „länger als eine Sekunde unterbrochen" (2026-12-27). What is truly late
stays late: a pause of whoever writes, and a byte that comes after the others. The judge is the board: when it heard which frame, by
its own clock, and whether it stopped the arm."""

from __future__ import annotations

import contextlib
import os
import sys
import threading
import time
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import frame, pack, unpack  # noqa: E402
from edubotics_devboard import armlink_child  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402

NONCE = 7
BEAT_S = 0.1
ONE_CYCLE_US = 20_000            # a frame that comes while a tick has the bus is heard behind it: two slots at the most
WITHIN_S = 20.0


class OnTheWall:
    """A board that has its arm, a reader on its port as the arm link has one, and a motion of ``seconds`` that is on."""

    def __init__(self, test, port=armlink_child.WallPort, seconds=8):
        self.board = S.SoftBoard(fs.v1_arm(present=HOME, clock=armlink_child.PacedClock()))
        self.port, self.said, self._over, self._seq = port(self.board), {}, threading.Event(), 0
        self._reader = threading.Thread(target=self._read, name="reads", daemon=True)
        self._reader.start()
        test.addCleanup(self.close)
        self.send("HELLO", proto=1, host_kind=1, session_nonce=NONCE)
        self.until(lambda: {"HELLO_ACK", "STATE"} <= set(self.said) and self.state() == "limp")
        self.beat()
        self.send("ENERGISE", cmd_id=1, stops=self.said["STATE"]["stops"])
        self.until(lambda: self.state() == "hold")
        self.beat()
        there = [HOME[0] + 60 * seconds, *HOME[1:]]
        self.send("TRAJ", cmd_id=2, stops=self.said["STATE"]["stops"], flags=0, purpose=0, start_at_us=0,
                  points=[{"t_us": 0, "tick": list(HOME)}, {"t_us": seconds * 1_000_000, "tick": there}])
        self.until(lambda: self.state() == "moving")

    def _read(self):
        decoder = frame.StreamDecoder()
        while not self._over.is_set():
            for packet in decoder.feed(self.port.read(4096)):
                name, fields = unpack(packet)
                self.said[name] = fields

    def state(self):
        with self.port.lock:
            return self.board.view()["state_name"]

    def latch(self):
        with self.port.lock:
            return self.board.view()["latch"]

    def until(self, there):
        end = time.monotonic() + WITHIN_S
        while not there():
            if time.monotonic() > end:
                raise AssertionError((self.state(), sorted(self.said), self.said.get("ACK")))
            time.sleep(0.005)

    def frame(self, name, **fields):
        self._seq = (self._seq + 1) & 0xFFFF
        return frame.encode_frame(pack(name, fields, self._seq))

    def send(self, name, **fields):
        self.port.write(b"\x00" + self.frame(name, **fields))

    def beat(self):
        self.send("HEARTBEAT", session_nonce=NONCE)

    def beats(self, seconds):
        """``[(before, after)]`` of each write, in µs of the board's clock."""
        with self.beating() as times:
            time.sleep(seconds)
        return times

    @contextlib.contextmanager
    def beating(self):
        times, over = [], threading.Event()

        def beats():
            while not over.is_set():
                before = self.board.clock.wall_us()
                self.beat()
                times.append((before, self.board.clock.wall_us()))
                over.wait(BEAT_S)
        thread = threading.Thread(target=beats)
        thread.start()
        try:
            yield times
        finally:
            over.set()
            thread.join()

    def heard(self, name="HEARTBEAT"):
        """When the board heard each one, in µs of its clock."""
        self.until(lambda: not self.port._wire)
        with self.port.lock:
            return [at for _, what, _, at in self.board.host_frames if what == name]

    def is_behind_for(self, seconds):
        """Something else has the simulation for so long, as a reader that makes up lost time."""
        def holds():
            with self.port.lock:
                has.set()
                time.sleep(seconds)
        has = threading.Event()
        thread = threading.Thread(target=holds)
        thread.start()
        has.wait(WITHIN_S)
        return thread

    def close(self):
        self._over.set()
        self._reader.join(10)
        self.port.close()
        with self.port.lock:
            self.board.close()


class TheWire(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def test_a_write_waits_for_nobody_and_is_heard_at_its_moment(self):
        for port in (armlink_child.WallPort, armlink_child.DeafPort):
            with self.subTest(port=port.__name__):
                wall = OnTheWall(self, port)
                first = len(wall.heard())
                with wall.beating() as times:
                    behind = wall.is_behind_for(1.9)
                    time.sleep(3.0)
                    behind.join()
                    wall.until(lambda: len(wall.heard()) - first >= 20)
                    stands = wall.state(), wall.latch()
                heard = wall.heard()[first:]
                self.assertEqual(len(heard), len(times))
                self.assertLess(max(after - before for before, after in times), 1_000_000, "a writer waited for the board")
                for (before, after), at in zip(times, heard):
                    self.assertTrue(before <= at <= after + ONE_CYCLE_US, (at - before, at - after))
                self.assertEqual(stands, ("moving", 0), "nobody was silent for a second")

    def test_a_pause_of_whoever_writes_is_one(self):
        """Also when the board is behind meanwhile: 1.2 s without a heartbeat, and it stops the arm by itself."""
        for behind_s in (0.0, 1.9):
            with self.subTest(behind_s=behind_s):
                wall = OnTheWall(self)
                wall.beats(0.5)
                behind = wall.is_behind_for(behind_s)
                time.sleep(1.2)
                wall.beats(1.5)
                behind.join()
                heard = wall.heard()
                self.assertGreater(max(b - a for a, b in zip(heard, heard[1:])), 1_190_000)
                self.assertTrue(wall.latch() & S.LATCH["link_lost"], hex(wall.latch()))

    def test_a_byte_that_comes_late_is_late(self):
        """The last byte of a heartbeat 0.4 s behind the others, and the board is behind with both."""
        wall = OnTheWall(self)
        wall.beats(0.3)
        behind = wall.is_behind_for(0.8)
        whole = b"\x00" + wall.frame("HEARTBEAT", session_nonce=NONCE)
        wall.port.write(whole[:-1])
        time.sleep(0.4)
        before = wall.board.clock.wall_us()
        wall.port.write(whole[-1:])
        after = wall.board.clock.wall_us()
        behind.join()
        self.assertTrue(before <= wall.heard()[-1] <= after + ONE_CYCLE_US)

    def test_what_is_written_keeps_its_order(self):
        wall = OnTheWall(self)
        behind = wall.is_behind_for(0.5)
        for number in range(3, 40):
            wall.send("STOP", cmd_id=number, kind=0)
            if number % 3 == 0:
                wall.beat()
        behind.join()
        wall.heard()
        with wall.port.lock:
            asked = [fields["cmd_id"] for _, what, fields, _ in wall.board.host_frames if what == "STOP"]
        self.assertEqual(asked, list(range(3, 40)))


if __name__ == "__main__":
    unittest.main()
