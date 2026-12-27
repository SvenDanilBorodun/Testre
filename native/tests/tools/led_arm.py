# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A V1 somebody leads, from the leader's servos to the dataset on the disk (spec C, C5-01).

The robot tier and the arm link are the product's, each in a process of its own; the arm link opens two serial lines
(``edubotics_devboard.serial_line``) with spec B's soft board and the leader's servos at their far ends, and the leader's can lose
answers and hand them over late. The cameras have a process as well. Everything that moves says when: the leader's
pose is a function of the PC's clock that can be read backwards (``Hand.when``), and each camera's picture shows the moment it
was taken. So whatever lies in the dataset is held against when it was true, in milliseconds, and nothing in between is asked."""

from __future__ import annotations

import contextlib
import json
import math
import multiprocessing
from pathlib import Path
import socket
import statistics
import struct
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_proc import ingest_handshake  # noqa: E402
from real_tier import RealTier  # noqa: E402

START = (0.0, 0.9, 0.9, -1.2, 0.0, 0.3)
CAMERAS = ("scene", "gripper")
PREAMBLE = "cD4-" + "y" * 39
FPS = 30
READY, WARMING_UP, RESETTING, RECORDING = 0, 1, 2, 3
START_RECORD, MOVE_TO_NEXT, FINISH = 1, 4, 6


class Hand:
    """Joints 1 and 5 go to and fro, a quarter of a turn apart, so one of the two is always in the middle of its way; joint 4
    creeps and says which turn it is, for two minutes, until its end. Until ``begins`` it rests at ``START``."""

    SWING, SPEED, CREEP = 0.5, 1.0, 0.02
    TURN_S = 4 * SWING / SPEED

    def __init__(self) -> None:
        self.began = math.inf

    def begins(self) -> None:
        self.began = time.monotonic()

    def rests(self) -> None:
        """Back at ``START``, and still."""
        self.began = math.inf

    def _to_and_fro(self, since: float) -> float:
        """0, ``SWING``, 0, ``-SWING`` and so on."""
        phase = (since / self.TURN_S + 0.25) % 1.0
        return self.SWING * (4 * phase - 1 if phase < 0.5 else 3 - 4 * phase)

    def at(self, moment: float) -> list:
        since = moment - self.began
        if since < 0:
            return list(START)
        return [self._to_and_fro(since), START[1], START[2], START[3] + self.CREEP * since,
                self._to_and_fro(since + self.TURN_S / 4) - self.SWING, START[5]]

    def when(self, pose) -> float:
        """The moment at which the leader stood so: to half a tick of a servo, 0.8 ms at this speed."""
        coarse = (pose[3] - START[3]) / self.CREEP
        turned = (coarse / self.TURN_S + 0.25) % 0.5         # 0 and 0.5: joint 1 turns round
        joint, shift, offset = (0, 0.0, 0.0) if 0.125 < turned < 0.375 else (4, self.TURN_S / 4, -self.SWING)
        here = self._to_and_fro(coarse + shift) + offset
        slope = math.copysign(self.SPEED, self._to_and_fro(coarse + shift + 1e-3) + offset - here)
        return self.began + coarse + (pose[joint] - here) / slope


def leader_s_bus(servos):
    """The leader's servos as the far end of a line, whose answers can come late or never."""
    from edubotics_devboard import feetech_sim, serial_line

    class Bus(serial_line.FeetechBus):
        def __init__(self) -> None:
            super().__init__(servos)
            self._faults: dict = {}
            self._serial = feetech_sim.LateSerial(servos, lambda number: self._faults.get(number, 0.0), timeout=serial_line.IDLE_S)

        def hands_over_late(self, *late) -> None:
            """The next questions' answers, each by so many seconds; ``None``: that one is lost."""
            first = len(self._serial.asked) + 1
            self._faults.update({first + n: seconds for n, seconds in enumerate(late)})
    return Bus()


def furthest(a, b) -> float:
    return max(abs(x - y) for x, y in zip(a, b))


class Camera:
    """Sends its pictures to the tier's ingest as the capture process does, each with the moment on it."""

    CAM_ID = {"gripper": 0, "scene": 1}
    BITS, BLOCK = 24, 24                         # tenths of a millisecond: 28 minutes until they begin anew

    def __init__(self, role: str, port: int, fps: float) -> None:
        from edubotics_proc import spawn

        code = f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); import led_arm; led_arm.Camera.runs({role!r}, {port}, {fps})"
        self._process = spawn.spawn_child(spawn.python_argv("-c", code))
        self.pid = self._process.pid

    @classmethod
    def shows(cls, role: str, moment: float):
        import numpy as np

        image = np.full((480, 640, 3), (90, 120, 60) if role == "scene" else (60, 90, 140), dtype=np.uint8)
        value = int(moment * 10_000) % (1 << cls.BITS)
        for bit in range(cls.BITS):
            image[200:200 + 2 * cls.BLOCK, 20 + bit * cls.BLOCK:20 + (bit + 1) * cls.BLOCK] = 255 if value >> bit & 1 else 0
        return image

    @classmethod
    def when(cls, picture, near: float) -> float:
        """``picture``: height x width x 3, 0 to 255."""
        middle = [picture[200 + cls.BLOCK, 20 + bit * cls.BLOCK + cls.BLOCK // 2].mean() > 127 for bit in range(cls.BITS)]
        value, turn = sum(1 << bit for bit, on in enumerate(middle) if on), 1 << cls.BITS
        return (value + turn * round((near * 10_000 - value) / turn)) / 10_000

    @classmethod
    def runs(cls, role: str, port: int, fps: float) -> None:
        """Its process, until the tier is gone. A second of pictures waits in the socket, as the capture process's does."""
        import cv2

        epoch_ns = time.time_ns() - time.monotonic_ns()      # one distance for its life (``gui/app/capture_clock.py``)
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 10) as connection:
            connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 6_000_000)
            ingest_handshake.greet(connection, PREAMBLE)
            due = time.monotonic()
            while True:
                taken_ns = time.monotonic_ns()
                jpeg = cv2.imencode(".jpg", cls.shows(role, taken_ns / 1e9), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()
                connection.sendall(struct.pack(">BIQ", cls.CAM_ID[role], len(jpeg), taken_ns + epoch_ns) + jpeg)
                due = max(due + 1 / fps, time.monotonic())
                time.sleep(max(0.0, due - time.monotonic()))

    def close(self) -> None:
        self._process.kill()
        self._process.wait(30)


class Lesson:
    """``with Lesson(environment) as lesson``: the tier is ready, its arm under power, both cameras send, the leader rests."""

    def __init__(self, environment: dict, fps=(29.5, 30.0)) -> None:
        self._environment, self._fps = environment, fps
        self.hand, self.cameras = Hand(), []
        self.follower: list = []                 # (when, the six joints), 200 times a second

    def __enter__(self) -> "Lesson":
        from edubotics_boardproto import convert
        from edubotics_devboard import armlink_child, children, feetech_sim, serial_line, softboard
        from test_arm_link_on_a_serial_line import ARM_LINK

        ticks = [convert.rad_to_tick(q, sign) for q, sign in zip(START, convert.JOINT_SIGNS)]
        self.arm = feetech_sim.v1_arm(present=ticks, clock=armlink_child.PacedClock())
        self._board = softboard.SoftBoard(self.arm)
        self._port = armlink_child.WallPort(self._board, timeout=serial_line.IDLE_S)
        self.leader = feetech_sim.leader_arm(state="provisioned", present=ticks, clock=feetech_sim.RealClock())
        for joint, servo in enumerate(self.leader.servos):
            servo.reading = lambda joint=joint: 2048 + self.hand.at(time.monotonic())[joint] * convert.JOINT_SIGNS[joint] * 2048 / math.pi
        self.line = leader_s_bus(self.leader)
        self._lines = [serial_line.Line(self._port), serial_line.Line(self.line)]
        connection, theirs = multiprocessing.Pipe()
        code = ARM_LINK.format(ports=[line.port for line in self._lines], slow=None, slow_s=0.0)
        self.arm_link = children.start_code(code, "--ipc-handle", theirs.fileno(), ends=[theirs])
        theirs.close()
        self._over = threading.Event()
        self._looks = threading.Thread(target=self._look, args=(convert,), daemon=True, name="follower-truth")
        self._looks.start()
        self.tier = RealTier(connection, self._environment, preamble=PREAMBLE)
        try:
            self.tier.__enter__()
            port = self.tier.said("ready")[0]["ingest_port"]
            self.cameras = [Camera(role, port, fps) for role, fps in zip(CAMERAS, self._fps)]
            self.tier.until(lambda: (rows := self.tier.said("arm_state")) and rows[-1]["torqued"] and rows[-1]["leader_state"] == "ok")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        if exc:                                   # the lesson was one; what went wrong in it is read from its own words
            print(json.dumps({"the student was told": self.tier.notices()}))
            if exc[0] is not None:                # in letters every console of Windows has
                print(self.diary().encode("ascii", "backslashreplace").decode())
        self.tier.__exit__()
        for camera in self.cameras:
            camera.close()
        self.arm_link.kill()
        self._over.set()
        self._looks.join(10)
        for line in self._lines:
            line.close()
        self._board.close()
        assert [line.failed for line in self._lines] == [None, None]

    def _look(self, convert) -> None:
        while not self._over.wait(0.005):
            with self._port.lock:
                self._port._run_due()
                self.follower.append((time.monotonic(), [convert.tick_to_rad(servo.reading(), sign) for servo, sign in zip(
                    self.arm.servos, convert.JOINT_SIGNS)]))

    # ── what the pupil does ────────────────────────────────────────────────
    def presses_leader(self, ask: str, within_s: float = 60.0) -> dict:
        """„Leader verbinden“ (``enable``), „Leader abschalten“ (``disable``) or „Leader prüfen“ (``check``), as the station hands it on."""
        number = len(self.tier.said("leader_answer")) + 1
        self.tier.parent.send("leader", id=number, ask=ask)
        return self.tier.until(lambda: [said for said in self.tier.said("leader_answer") if said["id"] == number], within_s)[0]

    def leads(self) -> dict:
        """„Roboter aktivieren“: home, to the leader, and the arm follows it."""
        said = self.tier.call("/edubotics/activate")
        assert said["success"], said
        return self.tier.state("active", 60.0)

    def pulls_the_leader(self) -> None:
        self._lines[1].pull()

    def plugs_the_leader(self) -> None:
        self._lines[1].plug()

    def stands_still(self, seconds: float) -> None:
        """The PC: the robot tier and the arm link. The arms, the hand and the cable go on."""
        import family

        with family.standing_still(self.tier.process.pid), family.standing_still(self.arm_link.process.pid):
            time.sleep(seconds)

    def behind(self) -> float:
        """How far the arm is from the hand now, in its worst joint."""
        at, pose = self.follower[-1]
        return furthest(self.hand.at(at), pose)

    def starts(self, name: str, *, takes: int, seconds: int = 4, warmup: int = 1, reset: int = 1, private: bool = True,
               fps: int = FPS) -> dict:
        return self.tier.call("/task/command", command=START_RECORD, task_info={
            "task_name": name, "task_type": "record", "user_id": "anna", "task_instruction": ["Lege den Würfel in die Schale."],
            "fps": fps, "warmup_time_s": warmup, "episode_time_s": seconds, "reset_time_s": reset, "num_episodes": takes,
            "push_to_hub": False, "private_mode": private, "use_optimized_save_mode": True})

    def presses(self, command: int) -> tuple:
        """„Jetzt speichern" or „Beenden", and between which two moments the robot heard it."""
        before = time.monotonic()
        answer = self.tier.call("/task/command", command=command, task_info={"task_type": "record", "task_instruction": ["x"]})
        assert answer["success"], answer
        return before, time.monotonic()

    def statuses(self) -> list:
        return [status for status in self.tier.heard.get("/task/status", []) if status["task_info"]["task_name"]]

    def diary(self) -> str:
        """What a failed test has to tell: each change of the session, and the end of the tier's log."""
        changes: list = []
        for status in self.tier.heard.get("/task/status", []):
            now = (status["task_info"]["task_name"], status["phase"], status["current_episode_number"], status["error"])
            if not changes or changes[-1] != now:
                changes.append(now)
        log = [line for line in self.tier.log if "libx264" not in line and "examples/s" not in line]
        return "\n".join([*map(str, changes[-30:]), *log[-60:], *self.arm_link.said[-10:]])

    def _until(self, there, within_s: float) -> list:
        """A session that is over is not waited for: whoever waits for a take hears why there is none."""
        end, begun = time.monotonic() + within_s, len(self.statuses())
        while not (found := there(self.statuses()[begun:])):
            assert time.monotonic() < end, self.diary()
            time.sleep(0.01)
        return found

    def reaches(self, phase: int, take: int, within_s: float = 60.0) -> None:
        """``take``: 1 for the first. The status counts what was saved."""
        def there(statuses: list):
            assert not any(status["phase"] == READY for status in statuses), self.diary()
            return [status for status in statuses if (status["phase"], status["current_episode_number"]) == (phase, take - 1)]
        self._until(there, within_s)

    def ends(self, within_s: float = 60.0) -> str:
        """What the last word of the session says."""
        return self._until(lambda statuses: [status for status in statuses if status["phase"] == READY], within_s)[0]["error"]


def dataset(environment: dict, name: str):
    """What LeRobot loads."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from physical_ai_server.data_processing import dataset_paths

    folder = Path(environment["EDUBOTICS_DATA_ROOT"]) / "anna" / f"v1_studio_{name}"
    return LeRobotDataset(f"anna/v1_studio_{name}", root=dataset_paths.live_dir(folder), video_backend="pyav")


class Frame:
    """One frame of a take and when each part of it was true. ``instant`` is the take's: one beginning for all its frames."""

    def __init__(self, row, names, hand: Hand) -> None:
        self.timing = dict(zip(names, row["edubotics.timing"].tolist(), strict=True))
        self.action, self.state = row["action"].tolist(), row["observation.state"].tolist()
        self.led_at = hand.when(self.action)
        self.pictures = {role: Camera.when(row[f"observation.images.{role}"].numpy().transpose(1, 2, 0) * 255, self.led_at)
                         for role in CAMERAS}
        self.begins = self.led_at + self.timing["action_age_s"] - self.timing["slot_s"]


class Take:
    def __init__(self, data, episode: int, lesson: Lesson) -> None:
        names = data.meta.features["edubotics.timing"]["names"]
        rows = [n for n in range(data.num_frames) if int(data.hf_dataset[n]["episode_index"]) == episode]
        self.frames = [Frame(data[n], names, lesson.hand) for n in rows]
        self.begins = statistics.median(frame.begins for frame in self.frames)
        self._follower = lesson.follower

    def instants(self) -> list:
        return [self.begins + frame.timing["slot_s"] for frame in self.frames]

    def action_errors_ms(self) -> list:
        """How far the time the column claims for the action is from when the hand was there."""
        return [(frame.begins - self.begins) * 1000 for frame in self.frames]

    def action_ages_ms(self) -> list:
        """How long before its frame the hand was there. Below 0: an action out of the future."""
        return [(at - frame.led_at) * 1000 for at, frame in zip(self.instants(), self.frames)]

    def picture_errors_ms(self, role: str) -> list:
        """The picture's own moment against the claimed one: the way from the camera to the recorder at its quickest."""
        return [(at - frame.timing[f"{role}_image_age_s"] - frame.pictures[role]) * 1000
                for at, frame in zip(self.instants(), self.frames)]

    def state_errors_rad(self) -> list:
        """The recorded state against where the arm's servos stood at the claimed moment."""
        import bisect

        moments, out = [at for at, _ in self._follower], []
        for at, frame in zip(self.instants(), self.frames):
            claimed = at - frame.timing["state_age_s"]
            n = min(max(bisect.bisect(moments, claimed), 1), len(moments) - 1)
            (a, before), (b, after) = self._follower[n - 1], self._follower[n]
            part = min(max((claimed - a) / (b - a), 0.0), 1.0)
            out.append(max(abs(x + (y - x) * part - q) for x, y, q in zip(before, after, frame.state)))
        return out
