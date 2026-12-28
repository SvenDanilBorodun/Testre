# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the tower camera sees of a simulated kit: the mat and the tower's two tags on the table, the clip-on target on the arm as
the arm stands at this moment, and a number that grows with every picture (spec C, C4-12b).

The calibration's own simulation (``autocal_sim``) makes the kit and where each thing of it truly is, and its detector test draws what
lies on the table; new here are the target, whose place follows from the servos, and the number. ``Eye`` is asked for its pictures
by a camera of ``fake_pc`` in the capture process; it asks ``Truth`` in the test's process how the arm stands.

A real camera costs the PC next to nothing, this one would cost a processor: 135 ms a picture, 7 where nothing had moved. So the kit is drawn anew
only once the arm stands (nothing of the product measures in a picture of a moving arm), five pictures of each place are made once, and
into each that goes out only the rows with the number are put anew (``Finished``). What it costs all the same it says with every question
(``Truth.spent_s``), and a test tells that beside its numbers.

The number stands in every picture as ``BITS`` squares, black or white, in a corner the page's tiles show: a test reads it off the page
itself, so a tile that stands still, or shows a picture of before, is seen."""

from __future__ import annotations

import json
import re
import socket
import sys
import threading
import time

import product_path  # noqa: F401  (the app's roots)
import reference_paths

SERVER = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
sys.path[:0] = [path for path in (SERVER, SERVER + "/test") if path not in sys.path]

BITS, SQUARE_PX = 20, 40                 # of the 1080p picture; the tile shows 640 of its 1440 in the middle: 18 px a square
CORNER_PX = (560, 12)                    # where the first one is; no tag is up there
SAMPLES = 3                              # a pixel and axis on the target
ANSWER_S = 5.0
SEED = 3                                 # of the one kit there is
STANDS_RAD = 2e-4                        # from one picture to the next, and from what is drawn: a tenth of a pixel
NOISES, QUALITY = 5, 92
MCU = 16                                 # pixels a side of what a JPEG is made of, with the colours at half
ROWS = -(-(CORNER_PX[1] + SQUARE_PX) // MCU)        # of those, from the top: the ones with the number


def the_kit():
    """A V1's kit as the calibration's own tests draw one: a lens, a mat and a mount a little off what the contract says."""
    import test_autocal_arm_check as real

    return real._kit("v1", real.QUIET, SEED)[0]


class Truth:
    """``ask(number)`` answers ``{"joints": five of them in radians, "target": is it on the arm}``, ``number`` being the picture's that is
    made of it, 0 for whoever makes none; served to the app's processes on a port of its own. ``spent_s``: the processor time the camera has
    taken for its pictures."""

    def __init__(self, ask) -> None:
        self._ask, self.spent_s = ask, 0.0
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.bind(("127.0.0.1", 0))
        self.port = self._socket.getsockname()[1]
        self._thread = threading.Thread(target=self._serves, daemon=True, name="kit-truth")
        self._thread.start()

    def _serves(self) -> None:
        while True:
            try:
                question, who = self._socket.recvfrom(40)
            except ConnectionResetError:                 # Windows: whoever had asked last did not wait for the answer
                continue
            if not question:
                return
            number, *spent_ms = map(int, question.split())
            if spent_ms:
                self.spent_s = spent_ms[0] / 1000
            self._socket.sendto(json.dumps(self._ask(number)).encode("ascii"), who)

    def close(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as end:
            end.sendto(b"", ("127.0.0.1", self.port))
        self._thread.join(ANSWER_S)
        self._socket.close()


class Finished:
    """A picture that is made but for its number. Each row of a JPEG's blocks is a piece of its own here (a restart marker after each), so the
    upper ones of another picture with the same tables take the place of its own."""

    def __init__(self, image) -> None:
        self._top = image[:ROWS * MCU].copy()
        self._head, scan = _jpeg(image)
        ends = [found.start() for found in re.finditer(rb"\xff[\xd0-\xd7]", scan)]
        self._rest = scan[ends[ROWS - 1]:]

    def numbered(self, number: int) -> bytes:
        for bit in range(BITS):
            x = CORNER_PX[0] + bit * SQUARE_PX
            self._top[CORNER_PX[1]:CORNER_PX[1] + SQUARE_PX, x:x + SQUARE_PX] = 255 if number >> bit & 1 else 0
        return self._head + _jpeg(self._top)[1][:-2] + self._rest                    # without the end of the picture


def _jpeg(image) -> tuple:
    """Its head up to where the blocks begin, and the blocks."""
    import cv2
    import numpy as np

    ok, data = cv2.imencode(".jpg", np.repeat(image[..., None], 3, axis=2), [cv2.IMWRITE_JPEG_QUALITY, QUALITY,
                                                                            cv2.IMWRITE_JPEG_RST_INTERVAL, image.shape[1] // MCU])
    assert ok
    data = data.tobytes()
    begins = data.index(b"\xff\xda") + 2
    begins += int.from_bytes(data[begins:begins + 2], "big")
    return data[:begins], data[begins:]


class Eye:
    def __init__(self, port: int) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.settimeout(ANSWER_S)
        self._socket.connect(("127.0.0.1", port))
        self._scene = Scene(the_kit())
        self._count, self._spent_s = 0, 0.0
        self._finished = [(self._scene.empty, {})]       # an image, and by its noise what is made of it: the table alone, and the place drawn last
        self._noise = None                       # a camera's, another one in each picture: without it the recorder says that the camera hangs
        self._lock = threading.Lock()

    def __call__(self, width: int, height: int) -> bytes:
        """The camera's next picture, a JPEG of that size."""
        with self._lock:
            began = time.thread_time()
            self._count += 1
            self._socket.send(b"%d %d" % (self._count, self._spent_s * 1000))
            told = json.loads(self._socket.recv(1000))
            self._scene.lay(told.get("cubes") or [])
            image = self._scene.picture(tuple(told["joints"]) if told["target"] else None)
            assert (width, height) == (image.shape[1], image.shape[0]), "the tower's camera has one size"
            made = next((made for of, made in self._finished if of is image), None)
            if made is None and image is self._scene.empty:              # other cubes lie there now
                self._finished = [(image, made := {})]
            elif made is None:
                self._finished[1:] = [(image, made := {})]
            which = self._count % NOISES
            if which not in made:
                made[which] = Finished(self._noisy(image, which))
            jpeg = made[which].numbered(self._count)
            self._spent_s += time.thread_time() - began
            return jpeg

    def _noisy(self, image, which: int):
        import cv2
        import numpy as np

        if self._noise is None:
            import test_autocal_detector_end_to_end as drawn

            self._noise = [np.random.default_rng(k).normal(0.0, drawn.NOISE_GREY, image.shape).round().astype(np.int16) for k in range(NOISES)]
        return cv2.add(image, self._noise[which], dtype=cv2.CV_8U)


class Scene:
    """Grey, 1080p. The arm itself is not drawn: nothing that reads the picture looks for it."""

    def __init__(self, kit) -> None:
        import cv2
        import test_autocal_detector_end_to_end as drawn

        self.kit = kit
        blur, cv2.GaussianBlur = cv2.GaussianBlur, lambda image, *_: image            # the whole is blurred once, with the target
        try:
            self._table = drawn._draw(kit, kit.cam)
        finally:
            cv2.GaussianBlur = blur
        self._bare = self.empty = self._as_seen(self._table)
        self._cubes: list = []
        self._place = None                       # where the arm stood when it was drawn last, and that picture
        self._asked = None

    def picture(self, joints):
        """``joints``: where the arm with the target on it stands; ``None``: it is not on it. While the arm moves there is no target to be seen: a
        picture of where it was would be measured as where it is."""
        stands, self._asked = _apart(self._asked, joints) <= STANDS_RAD, joints
        if joints is None or not stands:
            return self.empty
        if self._place is None or _apart(self._place[0], joints) > STANDS_RAD:
            image = self._table.copy()
            _draw_target(self.kit, joints, image)
            self._place = joints, self._as_seen(image)
        return self._place[1]

    def lay(self, cubes: list) -> None:
        """``cubes``: ``[tag, x, y]`` of each that lies on the mat, its tag on top; one in the claw is hidden under it."""
        if cubes == self._cubes:
            return
        self._cubes = cubes
        self.empty = _with_cubes(self.kit, cubes, self._bare) if cubes else self._bare

    @staticmethod
    def _as_seen(image):
        import cv2
        import numpy as np
        import test_autocal_detector_end_to_end as drawn

        return np.clip(np.round(cv2.GaussianBlur(image, (0, 0), drawn.BLUR_PX)), 0, 255).astype(np.int16)


def _apart(a, b) -> float:
    """The joint that differs most, in radians."""
    if a is None or b is None:
        return float("inf")
    return max(abs(x - y) for x, y in zip(a, b))


def _with_cubes(kit, cubes: list, seen):
    """``kit_tier.with_cubes``, for this kit and its camera."""
    import kit_tier
    import numpy as np
    from physical_ai_server.workflow import object_catalog, scene_fixture

    catalog, image = object_catalog.fixed_catalog("v1_studio"), seen.astype(np.float32)
    half = catalog.tag_size_m / 2
    out = np.array([(half, half), (half, -half), (-half, -half), (-half, half)])
    for tag, *at in cubes:
        top = scene_fixture.MAT_THICKNESS_M + catalog.recipe_for_tag(tag).object_height_m
        kit_tier._lay(image, tag, kit.cam.project(np.column_stack([out + at, np.full(4, top)])), out)
    return np.clip(np.round(image), 0, 255).astype(np.int16)


def _draw_target(kit, joints, image) -> None:
    """The label on its plate, where ``autocal_sim.target_points`` has its corners at the true joints."""
    import numpy as np
    import test_autocal_detector_end_to_end as drawn
    from physical_ai_server.workflow import scene_fixture as sf
    from physical_ai_server.workflow.autocal import chain
    from physical_ai_server.workflow.autocal.camera_model import unproject_normalised

    hand = chain.ee(kit.kind, np.asarray(joints) + kit.dzero, kit.tilts, kit.geometry) @ kit.mount
    hand[2, 3] += sf.LIFT_M
    turn, at, cam = hand[:3, :3], hand[:3, 3], kit.cam
    half = sf.TARGET["plate_m"] / 2.0
    uv = cam.project(np.array([(x, y, 0.0) for x in (-half, half) for y in (-half, half)]) @ turn.T + at)
    if (cam.lens - at) @ turn[:, 2] <= 0 or not np.isfinite(uv).all():
        return                                                               # its back
    height, width = image.shape
    (u0, v0), (u1, v1) = np.maximum(np.floor(uv.min(axis=0)).astype(int) - 2, 0), np.ceil(uv.max(axis=0)).astype(int) + 2
    u1, v1 = min(u1, width - 1), min(v1, height - 1)
    if u0 >= u1 or v0 >= v1:
        return
    v, u = np.mgrid[v0:v1 + 1, u0:u1 + 1].astype(np.float64)
    under, total = image[v0:v1 + 1, u0:u1 + 1].copy(), np.zeros(v.shape)
    offsets = (np.arange(SAMPLES) + 0.5) / SAMPLES - 0.5
    for dv in offsets:
        for du in offsets:
            rays = unproject_normalised((u + du - cam.cx) / cam.f, (v + dv - cam.cy) / (cam.a * cam.f), cam.k1, cam.k2) @ cam.R
            far = ((at - cam.lens) @ turn[:, 2]) / (rays @ turn[:, 2])
            x, y = np.moveaxis((cam.lens + far[..., None] * rays - at) @ turn[:, :2], -1, 0)
            grey = np.where((np.abs(x) <= half) & (np.abs(y) <= half) & (far > 0), drawn.PAPER_GREY, np.nan)
            for tid, corners in sf.target_tag_corners(kit.spec):
                centre = np.mean(corners, axis=0)
                near = np.hypot(x - centre[0], y - centre[1]) <= sf.TARGET["tag_size_m"]
                tag = drawn._shade(x[near], y[near], tid, centre, sf.TARGET["tag_size_m"], sf.TARGET["tag_size_m"])
                grey[near] = np.where(np.isnan(tag), grey[near], tag)
            total += np.where(np.isnan(grey), under, grey)
    image[v0:v1 + 1, u0:u1 + 1] = total / SAMPLES ** 2


def number_in(image) -> int:
    """The number of a grey 1080p picture, for a test of this file; the page's own way is ``e2e/lesson.mjs``."""
    x, y = CORNER_PX[0] + SQUARE_PX // 2, CORNER_PX[1] + SQUARE_PX // 2
    return sum(1 << bit for bit in range(BITS) if image[y, x + bit * SQUARE_PX] > 127)


def nearest_mm(poses: list, across: float, down: float) -> dict:
    """Of these poses the one with the fingertips nearest to the place of the mat that is there in the page's picture (parts of its width and
    height): how far beside it they were, seen from above, and how high over the table."""
    import numpy as np
    import test_autocal_detector_end_to_end as drawn
    from physical_ai_server.workflow.autocal import chain
    from physical_ai_server.workflow.scene_fixture import LIFT_M, OUTSIDE

    kit = the_kit()
    place = drawn._hit(kit.cam, OUTSIDE["window_x0"] + across * OUTSIDE["window_w"], OUTSIDE["window_y0"] + down * OUTSIDE["window_h"], 0.0)
    tips = chain.ee_batch(kit.kind, np.asarray(poses) + kit.dzero, kit.tilts, kit.geometry)[:, :3, 3]
    beside = np.linalg.norm(tips[:, :2] - place[:2], axis=1)
    at = int(beside.argmin())
    return {"beside": 1000 * float(beside[at]), "above": 1000 * float(tips[at, 2] + LIFT_M)}


def where_the_arm_stands(arm) -> list:
    """The five joints of a simulated V1's servos and its claw, in radians."""
    from edubotics_boardproto import convert

    return [(servo.p - convert.CENTER_TICK) * convert.RAD_PER_TICK * sign for servo, sign in zip(arm.servos, convert.JOINT_SIGNS)]
