# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier takes pictures from its own cameras and from nobody else (spec C, C4-10 acceptance 2 and 3; C4-10b (g)).

``edubotics_robot.capture_ingest`` on the compatibility runtime, in a process of its own for each test: the bus is one per
process. ``Taker`` is that process, with a subscriber on every camera topic; the test is the other end of the wire.
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import capture_rig  # noqa: E402
import fake_pc  # noqa: E402
from edubotics_capture import picture  # noqa: E402  (fake_pc put native/capture and native/engine on the path)
from edubotics_proc import ingest_handshake  # noqa: E402

pytestmark = pytest.mark.stack
ENGINE = Path(ingest_handshake.__file__).resolve().parents[1]
PREAMBLE = "p" * 43
HEADER = struct.Struct(">BIQ")
WITHIN_S = 30.0
GRIPPER, SCENE, STUDIO, STATE = (
    "/gripper/image_raw/compressed", "/scene/image_raw/compressed", "/studio/tower/compressed", "/edubotics/scene_camera_state")

TAKER = """
import hashlib, json, os, sys, threading
sys.path.insert(0, sys.argv[1])
from edubotics_robot import bootstrap
bootstrap.install()
import rclpy, rclpy.executors
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String
from edubotics_robot import capture_ingest
rclpy.init()
node = rclpy.create_node("listener")
lock = threading.Lock()
def say(**fields):
    with lock:
        print(json.dumps(fields), flush=True)
def picture(topic):
    return lambda msg: say(topic=topic, sha=hashlib.sha256(bytes(msg.data)).hexdigest(), stamp=[msg.header.stamp.sec, msg.header.stamp.nanosec],
                           frame_id=msg.header.frame_id, format=msg.format)
for topic in sys.argv[3:6]:
    node.create_subscription(CompressedImage, topic, picture(topic), 10)
node.create_subscription(String, sys.argv[6], lambda msg: say(topic=sys.argv[6], text=msg.data), 10)
ingest = capture_ingest.NativeCameraIngest(sys.argv[2])
begun_with = set(sys.modules)
say(port=ingest.port, bound=ingest._listener.getsockname()[0])
def obey():                      # stands in a read of a standard handle: on Windows no library loads meanwhile
    while sys.stdin.readline() == "count\\n":
        say(cameras=sum(thread.name.startswith("ingest-client") for thread in threading.enumerate()), strangers=len(ingest._strangers),
            loaded_since=sorted(set(sys.modules) - begun_with))
    ingest.close()
    os._exit(0)
threading.Thread(target=obey, daemon=True).start()
rclpy.spin(node)
"""


class Taker:
    def __init__(self, profile: str = "legacy", also: str = "") -> None:
        """``also``: what its process does beside, once the ingest is made."""
        import os

        environment = {**os.environ, "EDUBOTICS_SCENE_CAMERA_PROFILE": profile}
        for name in ("EDUBOTICS_CAMERA_NAMES", "EDUBOTICS_CAMERA_INGEST_PORT"):
            environment.pop(name, None)
        self.process = subprocess.Popen([sys.executable, "-X", "utf8", "-c", TAKER.replace("say(port", also + "\nsay(port", 1), str(ENGINE), PREAMBLE, GRIPPER, SCENE, STUDIO, STATE],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        self.said: list = []
        self.log: list = []
        self._new = threading.Condition()
        for stream, into in ((self.process.stdout, self.said), (self.process.stderr, self.log)):
            threading.Thread(target=self._read, args=(stream, into), daemon=True).start()

    def _read(self, stream, into: list) -> None:
        for line in stream:
            with self._new:
                into.append(json.loads(line) if into is self.said else line.decode("utf-8", "replace").rstrip())
                self._new.notify_all()

    def __enter__(self) -> "Taker":
        try:
            first = self.wait_for(lambda: self.said[:1])[0]
        except BaseException:
            self.__exit__()
            raise
        self.port, self.bound = first["port"], first["bound"]
        return self

    def __exit__(self, *exc) -> None:
        self.process.kill()
        self.process.wait(WITHIN_S)

    def wait_for(self, what, within_s: float = WITHIN_S):
        end = time.monotonic() + within_s
        with self._new:
            while not (found := what()):
                assert time.monotonic() < end and self.process.poll() is None, (self.said, self.log[-20:])
                self._new.wait(0.1)
        return found

    def pictures(self, topic: str) -> list:
        return [said for said in list(self.said) if said.get("topic") == topic]

    def wait_for_pictures(self, topic: str, count: int) -> list:
        return self.wait_for(lambda: self.pictures(topic) if len(self.pictures(topic)) >= count else None)

    def count(self) -> dict:
        """How many threads serve a camera, how many connections have proved nothing yet, and what was imported since the
        ingest listens."""
        counted = len([said for said in self.said if "cameras" in said])
        self.process.stdin.write(b"count\n")
        self.process.stdin.flush()
        return self.wait_for(lambda: [said for said in list(self.said) if "cameras" in said][counted:])[0]

    def connect(self) -> socket.socket:
        return socket.create_connection(("127.0.0.1", self.port), timeout=10)

    def camera(self) -> socket.socket:
        """A connection as the capture process makes it."""
        connection = self.connect()
        ingest_handshake.greet(connection, PREAMBLE)
        return connection


def frame(cam_id: int, payload: bytes, capture_ns: int = 1_700_000_000_123_456_789) -> bytes:
    return HEADER.pack(cam_id, len(payload), capture_ns) + payload


def sha(payload: bytes) -> str:
    import hashlib

    return hashlib.sha256(payload).hexdigest()


def is_closed(connection: socket.socket) -> bool:
    connection.settimeout(WITHIN_S)
    try:
        while connection.recv(4096):
            pass
        return True
    except ConnectionError:
        return True


def test_a_picture_arrives_as_it_was_sent_with_its_own_stamp():
    with Taker() as taker:
        assert taker.bound == "127.0.0.1"
        taker.wait_for(lambda: any(f"listening on 127.0.0.1:{taker.port} for 2 camera(s)" in line for line in taker.log))
        assert not any("0.0.0.0" in line for line in taker.log), "a school's IT reads the Protokoll"
        with taker.camera() as camera:
            for number, (cam_id, topic) in enumerate(((0, GRIPPER), (1, SCENE))):
                jpeg = fake_pc.picture(f"camera {cam_id}")
                camera.sendall(frame(cam_id, jpeg, 1_700_000_000_000_000_005 + number))
                (said,) = taker.wait_for_pictures(topic, 1)
                assert (said["sha"], said["stamp"], said["format"]) == (sha(jpeg), [1_700_000_000, 5 + number], "jpeg")


def test_a_first_picture_in_one_piece_with_the_proof_is_not_lost():
    """TCP keeps no borders: what follows the proof belongs to the picture."""
    jpeg = fake_pc.picture("ours")
    with Taker() as taker, taker.connect() as camera:
        send, kept = camera.sendall, []

        class Late:
            """The proof is held back until the picture goes with it."""
            def sendall(self, data):
                kept.append(data) if kept or len(data) == 32 and self.said else send(data)
                self.said = True

            def recv(self, length):
                return camera.recv(length)
            said = False
            gettimeout, settimeout = camera.gettimeout, camera.settimeout
        ingest_handshake.greet(Late(), PREAMBLE)
        assert [len(data) for data in kept] == [32]
        send(kept[0] + frame(1, jpeg))
        assert taker.wait_for_pictures(SCENE, 1)[0]["sha"] == sha(jpeg)


def test_a_connection_without_the_preamble_publishes_nothing():
    """Four strangers: one that sends pictures at once, as the arm container would have taken them; one that knows another
    preamble; one that sends rubbish; one that says nothing. A picture of ours that comes after them is the only one."""
    jpeg = fake_pc.picture("a stranger's")
    with Taker() as taker:
        with taker.connect() as stranger:
            with contextlib.suppress(ConnectionError):
                stranger.sendall(frame(1, jpeg) * 20)
            assert is_closed(stranger)
        with taker.connect() as stranger:
            with pytest.raises(ingest_handshake.NotOurs):
                ingest_handshake.greet(stranger, "q" * 43)
        with taker.connect() as stranger:
            stranger.sendall(b"\0" * 32)
            assert len(capture_rig.read_exactly(stranger, 64)) == 64, "random bytes and a proof, which tell it nothing"
            with contextlib.suppress(ConnectionError):
                stranger.sendall(b"\0" * 32 + frame(1, jpeg))
            assert is_closed(stranger)
        begun = time.monotonic()
        with taker.connect() as stranger:
            assert is_closed(stranger) and ingest_handshake.WITHIN_S - 1 < time.monotonic() - begun < 2 * ingest_handshake.WITHIN_S
        ours = fake_pc.picture("ours")
        with taker.camera() as camera:
            camera.sendall(frame(1, ours))
            assert [said["sha"] for said in taker.wait_for_pictures(SCENE, 1)] == [sha(ours)]
        time.sleep(0.3)
        assert [said["sha"] for said in taker.pictures(SCENE)] == [sha(ours)] and not taker.pictures(GRIPPER)
        assert not [line for line in taker.log if "listener failed" in line], "each was closed for itself, and nobody with it"


def test_one_byte_at_a_time_does_not_hold_a_place_for_longer():
    with Taker() as taker, taker.connect() as stranger:
        begun = time.monotonic()
        with contextlib.suppress(ConnectionError):
            for _ in range(40):
                stranger.sendall(b"\0")
                time.sleep(0.3)
        assert is_closed(stranger) and time.monotonic() - begun < 2.5 * ingest_handshake.WITHIN_S


def test_a_crowd_of_strangers_never_keeps_our_camera_out(record_property):
    """Any account of the PC reaches the port, as often as it likes, and need not close. Each stranger had a thread, and the
    oldest gave way by a ``shutdown`` that wakes no reader on Windows: a hundred of them were a hundred threads."""
    with Taker() as taker:
        crowd = [taker.connect() for _ in range(100)]
        jpeg = fake_pc.picture("ours")
        begun = time.monotonic()
        with taker.camera() as camera:
            record_property("admitted_s", round(time.monotonic() - begun, 4))
            assert time.monotonic() - begun < 2.0
            crowd += [taker.connect() for _ in range(100)]
            time.sleep(1.0)
            counted = taker.count()
            record_property("counted_after_1_s", str(counted))
            assert counted["cameras"] == 1 and 1 <= counted["strangers"] <= 64, "a thread is a camera's alone"
            camera.sendall(frame(0, jpeg))
            assert taker.wait_for_pictures(GRIPPER, 1)[0]["sha"] == sha(jpeg), "who proved itself is not one of them any more"
            assert is_closed(crowd[0]) and is_closed(crowd[99]), "the oldest gave way"
            taker.wait_for(lambda: taker.count()["strangers"] == 0, 2 * ingest_handshake.WITHIN_S)
            assert all(is_closed(stranger) for stranger in crowd), "and the others' time is over"
        for stranger in crowd:
            stranger.close()
        taker.wait_for(lambda: [line for line in taker.log if "100 connection(s) did not know" in line])
        assert len([line for line in taker.log if "did not know this tier's preamble" in line]) == 3, "at 1, 10 and 100"


def test_the_end_of_the_tier_closes_its_port():
    with Taker() as taker, taker.camera(), taker.connect():
        taker.process.stdin.write(b"end\n")
        taker.process.stdin.flush()
        assert taker.process.wait(WITHIN_S) == 0


def nobody_can_read() -> bytes:
    """A picture whole from its first to its last byte and of the right size, with a damaged header: the recorder's OpenCV
    gives nothing for it, and the recorder ended the lesson's recording with an error."""
    import random

    dice, whole = random.Random(6), fake_pc.picture("good")
    while True:
        damaged = bytearray(whole)
        damaged[dice.randrange(2, 700)] = dice.randrange(256)
        if picture.is_whole(bytes(damaged), picture.SIZE) and cv2.imdecode(np.frombuffer(damaged, np.uint8), cv2.IMREAD_COLOR) is None:
            return bytes(damaged)


def test_nothing_is_loaded_once_the_ingest_listens():
    """The first picture loaded OpenCV and numpy, on the thread of its camera. Windows answers no question about a pipe while
    somebody waits in a read of it, and these libraries ask about the standard handles while they load: with one thread in such
    a read not one picture arrived, and no line said why (GitHub's Windows machine, run 51575525733: every test here that waits
    for a picture). In the tier the node had loaded both by chance."""
    with Taker("tower_v1") as taker, taker.camera() as camera:
        camera.sendall(frame(255, b"\x01", 0) + frame(0, fake_pc.picture("a")) + frame(1, fake_pc.picture("b"))
                       + frame(16, fake_pc.picture("c", 1920, 1080)) + frame(17, b'{"v":1}') + frame(1, nobody_can_read())
                       + frame(1, fake_pc.picture("x", 800, 600)) + frame(0, fake_pc.picture("d")))
        taker.wait_for_pictures(GRIPPER, 2), taker.wait_for_pictures(SCENE, 1), taker.wait_for_pictures(STUDIO, 1)
        taker.wait_for_pictures(STATE, 1)
        assert taker.count()["loaded_since"] == []


def test_a_picture_nobody_can_read_ends_no_recording():
    good, damaged = fake_pc.picture("good"), nobody_can_read()
    with Taker() as taker, taker.camera() as camera:
        for cam_id, topic in ((0, GRIPPER), (1, SCENE)):
            camera.sendall(frame(cam_id, damaged) + frame(cam_id, good))
            assert [said["sha"] for said in taker.wait_for_pictures(topic, 1)] == [sha(good)]
            taker.wait_for(lambda: any(f"cam_id={cam_id} (a JPEG nobody can read)" in line for line in taker.log))


def test_a_client_that_is_gone_before_it_is_accepted_ends_nothing():
    """The arm container's node ends its accept loop at the first such error."""
    with Taker() as taker:
        for _ in range(30):
            gone = taker.connect()
            gone.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
            gone.close()
        with taker.camera() as camera:
            camera.sendall(frame(1, fake_pc.picture("after them")))
            taker.wait_for_pictures(SCENE, 1)


def test_a_failed_accept_ends_nothing():
    """What Windows and a full table of files answer for one connection is that one's."""
    also = """
class Failing:
    left, real = 3, ingest._listener
    def accept(self):
        if Failing.left:
            Failing.left -= 1
            Failing.real.accept()[0].close()
            raise OSError(10054, "gone")
        return Failing.real.accept()
    def __getattr__(self, name):
        return getattr(Failing.real, name)
ingest._listener = Failing()"""
    with Taker(also=also) as taker:
        for _ in range(3):
            assert is_closed(taker.connect())
        assert not [line for line in taker.log if "listener failed" in line], "nobody else is closed for it"
        with taker.camera() as camera:
            camera.sendall(frame(1, fake_pc.picture("after them")))
            taker.wait_for_pictures(SCENE, 1)


def test_a_picture_is_read_once_for_each_header():
    """The process of the arm: at thirty a second, and the tower's fifteen of 1080p, reading every one was up to half a core of a
    school's laptop. A header that is new is read, a damaged one too; a progressive picture each time."""
    also = """
real, reads = capture_ingest._can_be_read, []
def counted(jpeg):
    reads.append(len(jpeg))
    return real(jpeg)
capture_ingest._can_be_read = counted
capture_ingest.LOOKS_S = 1000.0
def tell():
    import time
    told = 0
    while True:
        time.sleep(0.05)
        if len(reads) != told:
            told = len(reads)
            say(reads=told)
threading.Thread(target=tell, daemon=True).start()"""
    good, other = fake_pc.picture("a"), cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 50])[1].tobytes()
    progressive = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8), [cv2.IMWRITE_JPEG_PROGRESSIVE, 1])[1].tobytes()

    with Taker(also=also) as taker, taker.camera() as camera:
        def reads_after(jpeg: bytes, times: int) -> int:
            before = len(taker.pictures(SCENE))
            camera.sendall(frame(1, jpeg) * times)
            taker.wait_for_pictures(SCENE, before + times)
            time.sleep(0.3)
            return [said for said in taker.said if "reads" in said][-1]["reads"]
        assert reads_after(good, 5) == 1 and reads_after(good, 5) == 1
        assert reads_after(other, 5) == 2, "another quality, another header"
        camera.sendall(frame(1, nobody_can_read()) * 3)
        assert reads_after(other, 5) == 5, "the damaged ones, and none of the good ones after them"
        assert reads_after(progressive, 4) == 9
        assert reads_after(good, 5) == 10


@pytest.mark.parametrize("how", [(), (cv2.IMWRITE_JPEG_SAMPLING_FACTOR, 0x211111), (cv2.IMWRITE_JPEG_RST_INTERVAL, 40)])
def test_nothing_behind_a_baseline_header_makes_a_picture_unreadable(how):
    """What the test above rests on, asked of the OpenCV that is there: a new one may think otherwise."""
    dice = np.random.default_rng(1)
    noise = cv2.GaussianBlur(dice.integers(0, 255, (480, 640, 3), np.uint8), (0, 0), 2)
    jpeg = cv2.imencode(".jpg", noise, [cv2.IMWRITE_JPEG_QUALITY, 85, *how])[1].tobytes()
    scan = jpeg.index(b"\xff\xda") + 14
    for _ in range(250):
        at, many = int(dice.integers(scan, len(jpeg) - 10)), int(dice.integers(1, 6000))
        junk = dice.integers(0, 256, many, np.uint8).tobytes()
        marker = bytes([0xFF, int(dice.choice([0xC0, 0xC2, 0xC4, 0xDA, 0xDB, 0xDD, 0xD8, 0xD9, 0xE1, 0xFE]))]) + junk[:40]
        for damaged in (jpeg[:at] + junk + jpeg[at + many:], jpeg[:at] + jpeg[at + many:], jpeg[:at] + marker + jpeg[at:],
                        jpeg[:scan] + junk):
            assert cv2.imdecode(np.frombuffer(damaged + b"\xff\xd9", np.uint8), cv2.IMREAD_COLOR) is not None


def damaged_inside(jpeg: bytes) -> bytes:
    middle = len(jpeg) * 2 // 3
    return jpeg[:middle] + jpeg[middle + len(jpeg) // 20:]


@pytest.mark.parametrize("profile, shown", [("legacy", "gripper 1 of 2, scene 0 of 1, tower 1 of 1"),
                                            ("tower_v1", "gripper 1 of 2, tower 1 of 1")])
def test_damage_inside_a_picture_is_counted_and_the_picture_goes_on(profile, shown):
    """A piece lost on the cable: the picture can be read, partly grey, and is recorded. How often is in the log. One picture a
    second is looked into; what is made here out of the tower's own is not, or it would always be sound."""
    noise = cv2.GaussianBlur(np.random.default_rng(1).integers(0, 255, (480, 640, 3), np.uint8), (0, 0), 2)
    sound = cv2.imencode(".jpg", noise)[1].tobytes()
    studio = damaged_inside(cv2.imencode(".jpg", cv2.resize(noise, (1920, 1080)))[1].tobytes())
    damaged = damaged_inside(sound)
    assert picture.is_whole(damaged, picture.SIZE) and picture.is_whole(studio, picture.STUDIO_SIZE), "nobody else sees it"
    also = "capture_ingest.RATES_S = 0.5"
    with Taker(profile, also=also) as taker, taker.camera() as camera:
        camera.sendall(frame(0, sound) + frame(0, damaged) * 9 + frame(1, sound) + frame(16, studio))
        assert [said["sha"] for said in taker.wait_for_pictures(GRIPPER, 10)][1:] == [sha(damaged)] * 9
        taker.wait_for_pictures(SCENE, 1), taker.wait_for_pictures(STUDIO, 1)
        time.sleep(1.1)
        camera.sendall(frame(0, damaged))
        taker.wait_for(lambda: any(line.endswith("pictures damaged inside, of those looked into: " + shown) for line in taker.log))


@pytest.mark.parametrize("fails", [
    "capture_ingest._Stranger.__init__ = failing(capture_ingest._Stranger.__init__)",
    "capture_ingest.ingest_handshake.Admission.hears = failing(capture_ingest.ingest_handshake.Admission.hears)",
    "ingest._log_rates = failing(ingest._log_rates); capture_ingest.RATES_S = 0.1",
    "ingest._refuse = failing(ingest._refuse)"])
def test_no_error_ends_the_thread_that_lets_the_cameras_in(fails):
    """Something nobody foresaw, three times, wherever it is: said, and a camera gets in afterwards."""
    also = """
left = [3]
def failing(real):
    def fails(*given, **more):
        if left[0]:
            left[0] -= 1
            raise RuntimeError("nobody foresaw it")
        return real(*given, **more)
    return fails
""" + fails
    with Taker(also=also) as taker:
        for _ in range(3):
            with contextlib.suppress(OSError), taker.connect() as stranger:
                stranger.sendall(b"\0" * 64)
                is_closed(stranger)

        def ours():
            with contextlib.suppress(OSError):
                return taker.camera()
        with capture_rig.wait_until(ours) as camera:
            camera.sendall(frame(1, fake_pc.picture("after them")))
            taker.wait_for_pictures(SCENE, 1)
        said = taker.wait_for(lambda: [line for line in taker.log if "listener failed (RuntimeError: nobody foresaw it)" in line])
        assert len(said) == 1 and "1 so far; it goes on" in said[0]


def test_one_connection_that_always_fails_keeps_nobody_out():
    """It is among those who are heard first, turn after turn, and its time would never be looked at."""
    also = """
wants, made = ingest_handshake.Admission.wants.fget, []
def asked(self):
    made.append(self) if not made else None
    if self is made[0]:
        raise RuntimeError("this one, always")
    return wants(self)
ingest_handshake.Admission.wants = property(asked)"""
    with Taker(also="from edubotics_proc import ingest_handshake" + also) as taker, taker.connect() as stranger:
        stranger.sendall(b"\0" * 32)
        assert is_closed(stranger)
        with taker.camera() as camera:
            camera.sendall(frame(1, fake_pc.picture("ours")))
            taker.wait_for_pictures(SCENE, 1)


def test_an_error_that_stays_is_no_loop_that_runs_away():
    """Beside the arm: four turns a second at most, and a line for the first, the tenth, the hundredth."""
    also = """
def fails(waiting):
    global turns
    turns += 1
    raise RuntimeError("for good")
turns = 0
ingest._turn = fails
def tell():
    import time
    time.sleep(2.0)
    say(turns=turns)
threading.Thread(target=tell, daemon=True).start()"""
    with Taker(also=also) as taker:
        (said,) = taker.wait_for(lambda: [said for said in taker.said if "turns" in said])
        assert 3 <= said["turns"] <= 9, "one every 0.25 s"
        assert len([line for line in taker.log if "listener failed" in line]) == 1


def test_what_is_no_picture_of_a_role_never_reaches_the_bus():
    """Acceptance 3 of C4-10b. On a connection that proved itself: only what stands in the bytes is left to judge."""
    good = fake_pc.picture("good")
    wrong = {"rubbish": b"GARBAGE!", "cut": good[:-200], "without an end": good[:-2], "empty": b"\xff\xd8\xff\xd9",
             "another size": fake_pc.picture("x", 1280, 720), "turned": fake_pc.picture("x", 480, 640),
             "the studio's": fake_pc.picture("x", 1920, 1080)}
    with Taker() as taker, taker.camera() as camera:
        for cam_id, topic in ((0, GRIPPER), (1, SCENE)):
            for payload in wrong.values():
                camera.sendall(frame(cam_id, payload))
            camera.sendall(frame(cam_id, good))
            assert [said["sha"] for said in taker.wait_for_pictures(topic, 1)] == [sha(good)]
        for payload in (good, fake_pc.picture("x", 1280, 720), b"GARBAGE!"):
            camera.sendall(frame(16, payload))
        studio = fake_pc.picture("studio", 1920, 1080)
        camera.sendall(frame(16, studio))
        assert [said["sha"] for said in taker.wait_for_pictures(STUDIO, 1)] == [sha(studio)]
        camera.sendall(frame(2, good) + frame(200, good) + frame(1, good))                # the phone's id, and nobody's
        taker.wait_for_pictures(SCENE, 2)
        assert len(taker.pictures(GRIPPER)) == 1 and len(taker.pictures(SCENE)) == 2


@pytest.mark.parametrize("profile", ["tower_v1", "legacy"])
def test_the_tower_s_ids_reach_their_topics(profile):
    """Acceptance 3 of C4-10: ids 16 and 17, the hello and its one answer, and under both profiles an id-1 picture of 640 x 480."""
    state = b'{"v":1,"state":"streaming"}'
    with Taker(profile) as taker, taker.camera() as camera:
        camera.sendall(frame(255, b"\x01", 0))
        assert camera.recv(1) == b"\x01"
        camera.sendall(frame(17, state) + frame(17, b"{nope") + frame(16, fake_pc.picture("s", 1920, 1080))
                       + frame(1, fake_pc.picture("x", 800, 600)) + frame(1, fake_pc.picture("ok")))
        (said,) = taker.wait_for_pictures(SCENE, 1)
        assert said["sha"] == sha(fake_pc.picture("ok"))
        assert [said["text"] for said in taker.wait_for_pictures(STATE, 1)] == [state.decode()]
        assert taker.wait_for_pictures(STUDIO, 1)[0]["frame_id"] == "scene_studio"


def test_no_idle_cut():
    """Acceptance 9 of C4-10b: a tower camera's first picture may take its time, and a lost camera sends nothing for a lesson.
    A cut connection took the next picture with it, and the one after it broke the pipe."""
    first, second = fake_pc.picture("first"), fake_pc.picture("second")
    with Taker() as taker, taker.camera() as camera:
        time.sleep(12.0)
        camera.sendall(frame(1, first))
        taker.wait_for_pictures(SCENE, 1)
        camera.sendall(frame(1, second))
        assert [said["sha"] for said in taker.wait_for_pictures(SCENE, 2)] == [sha(first), sha(second)]


def test_the_tier_is_ready_with_the_port_of_its_ingest_and_without_one_all_the_same(monkeypatch):
    """``control``: the ingest is made when the node is up, and before ``ready`` says its port."""
    from edubotics_robot import control as module

    class Context:
        def ok(self):
            return True

        def find_node(self, name):
            return type("Node", (), {"executor": object()})()

    class Sent:
        def __init__(self) -> None:
            self.events: list = []

        def send(self, event, **fields):
            self.events.append((event, fields))
    from edubotics_runtime import context

    monkeypatch.setattr(context, "get_default_context", Context)
    lines: list = []
    monkeypatch.setattr(module._LOGGER, "_emit", lambda level, message: lines.append(message))
    for works in (True, False):
        channel = Sent()
        tier = module.Control(channel)

        def before_ready():
            assert not channel.events
            if not works:
                raise OSError("no socket")
            tier.ready_fields["ingest_port"] = 4711
        tier._announce_ready("physical_ai_server", before_ready)
        assert channel.events == [("ready", {"internal_port": None, "ingest_port": 4711 if works else None})]
    assert "[FEHLER] " + module.NO_PICTURES_DE in lines
