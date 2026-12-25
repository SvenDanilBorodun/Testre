# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A V1 somebody leads, from the leader's servos to the dataset on the disk (spec C, C5-01).

The robot tier is the product's, in a process of its own; the arm link and the board are spec B's (``board_rig``), the leader's
servos stand on a simulated line that can lose answers and hand them over late. Everything that moves says when: the leader's
pose is a function of the PC's clock that can be read backwards (``Hand.when``), and each camera's picture shows the moment it
was taken. So whatever lies in the dataset is held against when it was true, in milliseconds, and nothing in between is asked."""

from __future__ import annotations

import contextlib
import math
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
SWITCH = f"sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); import teleop_switch; teleop_switch.serve()"
READY, WARMING_UP, RECORDING = 0, 1, 3
START_RECORD, FINISH = 1, 6


class Hand:
    """Joints 1 and 5 go to and fro, a quarter of a turn apart, so one of the two is always in the middle of its way; joint 4
    creeps and says which turn it is, for two minutes, until its end. Until ``begins`` it rests at ``START``."""

    SWING, SPEED, CREEP = 0.5, 1.0, 0.02
    TURN_S = 4 * SWING / SPEED

    def __init__(self) -> None:
        self.began = math.inf

    def begins(self) -> None:
        self.began = time.monotonic()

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


class Line:
    """The leader's cable on a PC: ``faults`` maps the number of a question from now on to how late its answer comes, in
    seconds, or to ``None`` for one that is lost."""

    def __init__(self) -> None:
        self.port, self._faults, self._lock = None, {}, threading.Lock()

    def make(self, servos):
        from edubotics_devboard import feetech_sim

        self.port = feetech_sim.LateSerial(servos, self._late)
        return self.port

    def _late(self, number: int):
        return self._faults.get(number, 0.0)

    def hands_over_late(self, *late) -> None:
        """The next questions' answers."""
        first = len(self.port.asked) + 1
        self._faults.update({first + n: seconds for n, seconds in enumerate(late)})


class Camera:
    """Sends its pictures to the tier's ingest as the capture process does, each with the moment on it."""

    CAM_ID = {"gripper": 0, "scene": 1}
    BITS, BLOCK = 24, 24                         # tenths of a millisecond: 28 minutes until they begin anew

    def __init__(self, role: str, port: int, fps: float) -> None:
        self.role, self.fps = role, fps
        self._socket = socket.create_connection(("127.0.0.1", port), 10)
        self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        ingest_handshake.greet(self._socket, PREAMBLE)
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name=f"camera-{role}")
        self._thread.start()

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

    def _run(self) -> None:
        import cv2

        epoch_ns = time.time_ns() - time.monotonic_ns()      # one distance for its life (``gui/app/capture_clock.py``)
        due = time.monotonic()
        with contextlib.suppress(OSError):
            while not self._over.is_set():
                taken_ns = time.monotonic_ns()
                jpeg = cv2.imencode(".jpg", self.shows(self.role, taken_ns / 1e9), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()
                self._socket.sendall(struct.pack(">BIQ", self.CAM_ID[self.role], len(jpeg), taken_ns + epoch_ns) + jpeg)
                due = max(due + 1 / self.fps, time.monotonic())
                time.sleep(max(0.0, due - time.monotonic()))

    def close(self) -> None:
        self._over.set()
        self._thread.join(10)
        self._socket.close()


class Lesson:
    """``with Lesson(environment) as lesson``: the tier is ready, its arm under power, both cameras send, the leader rests."""

    def __init__(self, environment: dict, fps=(29.5, 30.0)) -> None:
        self._environment, self._fps = environment, fps
        self.hand, self.line, self.cameras = Hand(), Line(), []
        self.follower: list = []                 # (when, the six joints), 200 times a second

    def __enter__(self) -> "Lesson":
        import board_rig
        from edubotics_boardproto import convert

        self.board = board_rig.Board(START, leader=self.line.make)
        for joint, servo in enumerate(self.board.leader.servos):
            servo.reading = lambda joint=joint: 2048 + self.hand.at(time.monotonic())[joint] * convert.JOINT_SIGNS[joint] * 2048 / math.pi
        self._over = threading.Event()
        self._looks = threading.Thread(target=self._look, args=(convert,), daemon=True, name="follower-truth")
        self._looks.start()
        self.tier = RealTier(self.board.connection, self._environment, before=SWITCH, preamble=PREAMBLE)
        try:
            self.tier.__enter__()
            port = self.tier.said("ready")[0]["ingest_port"]
            self.cameras = [Camera(role, port, fps) for role, fps in zip(CAMERAS, self._fps)]
            self.tier.until(lambda: any(row["torqued"] for row in self.tier.said("arm_state")))
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self.tier.__exit__()
        for camera in self.cameras:
            camera.close()
        self._over.set()
        self._looks.join(10)
        self.board.close()

    def _look(self, convert) -> None:
        while not self._over.wait(0.005):
            with self.board.held():
                self.board.port._run_due()
                self.follower.append((time.monotonic(), [convert.tick_to_rad(servo.reading(), sign) for servo, sign in zip(
                    self.board.arm.servos, convert.JOINT_SIGNS)]))

    # ── what the pupil does ────────────────────────────────────────────────
    def teleop(self, on: bool = True) -> dict:
        return self.tier.call("/test/teleop", data=on)

    def starts(self, name: str, *, takes: int, seconds: int = 4, warmup: int = 1, reset: int = 1) -> dict:
        return self.tier.call("/task/command", command=START_RECORD, task_info={
            "task_name": name, "task_type": "record", "user_id": "anna", "task_instruction": ["Lege den Würfel in die Schale."],
            "fps": FPS, "warmup_time_s": warmup, "episode_time_s": seconds, "reset_time_s": reset, "num_episodes": takes,
            "push_to_hub": False, "private_mode": True, "use_optimized_save_mode": True})

    def statuses(self) -> list:
        return [status for status in self.tier.heard.get("/task/status", []) if status["task_info"]["task_name"]]

    def diary(self) -> str:
        """What a failed test has to tell: each change of the session, and the end of the tier's log."""
        changes: list = []
        for status in self.tier.heard.get("/task/status", []):
            now = (status["task_info"]["task_name"], status["phase"], status["current_episode_number"], status["error"])
            if not changes or changes[-1] != now:
                changes.append(now)
        return "\n".join([*map(str, changes[-30:]), *self.tier.log[-60:]])

    def _until(self, there, within_s: float) -> list:
        """A session that is over is not waited for: whoever waits for a take hears why there is none."""
        end, begun = time.monotonic() + within_s, len(self.statuses())
        while not (found := there(self.statuses()[begun:])):
            assert time.monotonic() < end, self.diary()
            time.sleep(0.01)
        return found

    def reaches(self, phase: int, episode: int, within_s: float = 60.0) -> None:
        def there(statuses: list):
            assert not any(status["phase"] == READY for status in statuses), self.diary()
            return [status for status in statuses if (status["phase"], status["current_episode_number"]) == (phase, episode)]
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
