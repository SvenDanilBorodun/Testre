# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A V1 beside its camera tower, with the real robot tier (spec C, C4-11; Appendix 2).

``Kit`` is one tower kit: its mat and its two markers in a picture as the tower's camera takes it, and the calibration a
perfect arm check of exactly that kit would leave. ``KitTier`` is the robot tier as the station starts it, in a process of
its own: the picture goes in where the capture process sends its own, the real detector finds the markers, and the page is
on the real rosbridge. Nothing of the calibration is stood in for but the arm (``fake_link``, which needs no compiler) and
the glass of the lens. With ``arm_link`` the arm is another's: the end of a real arm link's pipe (``studio_lesson``)."""

from __future__ import annotations

import functools
import json
import multiprocessing.connection
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibrations  # noqa: E402,F401  (the server package's tests, for the simulated kit)
import product_path  # noqa: E402,F401  (the app's roots)
import edubotics_sources  # noqa: E402
from edubotics_proc import ingest_handshake  # noqa: E402
from real_tier import RealTier  # noqa: E402

split = edubotics_sources.load(edubotics_sources.SCENE_SPLIT)
PREAMBLE = "p" * 43
ARM = "020000000001"             # the number of ``fake_link``'s board
CAMERA = split.profile_id(95)    # how the tower's camera names itself
WEIGHED = Path(__file__).resolve().parents[1] / "fixtures" / "weighed_kit.json"
EVERY_S = 0.2
LOOKS = 4                        # pictures that differ by the sensor's noise alone
_HEADER = struct.Struct(">BIQ")

# What the tier's process runs before its ``main``.
_BEFORE = "sys.path.append({tools!r})\nimport kit_tier\nkit_tier.begins({pose!r}, {board!r}, {address!r})\n"


@functools.cache
def _scene() -> tuple:
    """``(the kit, what its camera sees of the table)``: a grey picture without the sensor's noise."""
    import autocal_sim
    import test_autocal_detector_end_to_end as real

    kit = autocal_sim.clean_kit("v1")
    return kit, real._draw(kit, kit.cam)


def _taken(grey, seed: int) -> tuple:
    """``(the tower's own picture, the outside one)`` of a grey picture, with the noise of one look."""
    import cv2
    import numpy
    import test_autocal_detector_end_to_end as real

    noisy = numpy.clip(grey + numpy.random.default_rng(seed).normal(0, real.NOISE_GREY, grey.shape), 0, 255).astype(numpy.uint8)
    done, jpeg = cv2.imencode(".jpg", cv2.cvtColor(noisy, cv2.COLOR_GRAY2BGR), [cv2.IMWRITE_JPEG_QUALITY, 95])
    assert done
    outside = cv2.imencode(".jpg", split.outside_from_jpeg(jpeg.tobytes()), [cv2.IMWRITE_JPEG_QUALITY, 95])[1]
    return jpeg.tobytes(), outside.tobytes()


@functools.cache
def the_mat() -> list:
    return [_taken(_scene()[1], seed) for seed in range(LOOKS)]


@functools.cache
def the_dark() -> list:
    import numpy

    return [_taken(numpy.zeros((split.CAPTURE_H, split.CAPTURE_W)), 0)]


def _lay(grey, tag: int, corners, out) -> None:
    """A tag on its white card into the picture. ``corners``: its black square's, where the camera has them; ``out``: the same about its
    middle, in the plane it lies in."""
    import cv2
    import numpy
    import test_autocal_detector_end_to_end as real

    fine, side = 4, 40                                        # samples per pixel; of a module in the drawing that is laid on
    x0, y0 = numpy.floor(corners.min(axis=0)).astype(int) - 12
    x1, y1 = numpy.ceil(corners.max(axis=0)).astype(int) + 12
    if min(x0, y0) < 0 or x1 >= split.CAPTURE_W or y1 >= split.CAPTURE_H:
        return
    modules = numpy.pad(numpy.where(real._modules(tag), real.INK_GREY, real.PAPER_GREY), 1, constant_values=real.PAPER_GREY)
    drawing = numpy.kron(modules, numpy.ones((side, side))).astype(numpy.float32)
    # Row 0 is on the side of +x, column 0 on that of +y, as on the mat (``test_autocal_detector_end_to_end._shade``).
    at = numpy.stack([numpy.where(out[:, 1] > 0, side, 9 * side), numpy.where(out[:, 0] > 0, side, 9 * side)], axis=1)
    place = cv2.getPerspectiveTransform((at - 0.5).astype(numpy.float32), ((corners - (x0, y0) + 0.5) * fine - 0.5).astype(numpy.float32))
    size = (int(x1 - x0) * fine, int(y1 - y0) * fine)
    card = cv2.warpPerspective(drawing, place, size, flags=cv2.INTER_AREA, borderValue=-1.0)
    under = cv2.resize(grey[y0:y1, x0:x1], size, interpolation=cv2.INTER_NEAREST).astype(numpy.float32)
    laid = cv2.resize(numpy.where(card < 0, under, card), None, fx=1 / fine, fy=1 / fine, interpolation=cv2.INTER_AREA)
    grey[y0:y1, x0:x1] = cv2.GaussianBlur(laid, (0, 0), real.BLUR_PX)


def with_the_target(joints, seed: int = 0, *, as_drawn: bool = False) -> tuple:
    """The same with the calibration target on the gripper of an arm that stands so: nine tags, each on its white card. ``as_drawn``: the
    arm has no error of its own, as the one whose claw takes the lessons' cubes (``studio_lesson.Mat``)."""
    import dataclasses

    import autocal_sim
    import numpy
    from physical_ai_server.workflow.autocal import arm_check

    kit, table = _scene()
    arm = dataclasses.replace(kit, dzero=0 * kit.dzero, tilts=0 * kit.tilts, geometry=None) if as_drawn else kit
    ids, local = arm_check.target_model("v1")
    seen = kit.cam.project(autocal_sim.target_points(arm, numpy.asarray(joints[:5]) + arm.dzero)).reshape(-1, 4, 2)
    grey = table.copy()
    for tag, corners, on_plate in zip(ids, seen, numpy.asarray(local).reshape(-1, 4, 3)):
        _lay(grey, tag, corners, on_plate[:, :2] - on_plate[:, :2].mean(axis=0))
    return _taken(grey, seed)


def with_cubes(cubes, height_m: float, seed: int = 0) -> tuple:
    """The same with cubes on the mat, ``((tag, (x, y)), …)``, each with its tag on top."""
    import numpy
    from physical_ai_server.workflow import object_catalog, scene_fixture

    kit, table = _scene()
    half, grey = object_catalog.fixed_catalog("v1_studio").tag_size_m / 2, table.copy()
    out = numpy.array([(half, half), (half, -half), (-half, -half), (-half, half)])
    for tag, at in cubes:
        top = numpy.column_stack([out + at, numpy.full(4, scene_fixture.MAT_THICKNESS_M + height_m)])
        _lay(grey, tag, kit.cam.project(top), out)
    return _taken(grey, seed)


@functools.cache
def _measured() -> str:
    """The kit's calibration as text."""
    import autocal_sim
    from physical_ai_server.workflow.autocal import arm_check, chain

    kit, target = _scene()[0], arm_check.mount_nominal("v1")
    record = autocal_sim.ideal_calibration(kit) | {"mount": {"rvec": chain.rvec_of(target[:3, :3]), "t": target[:3, 3]}}
    return json.dumps(record, default=lambda value: value.tolist())


def an_arm_check(at: str = "2026-12-24T10:00:00Z", board=ARM) -> dict:
    """What the arm check of this kit leaves, once its target is off the gripper."""
    record = {**json.loads(_measured()), "created_utc": at, "camera_profile_id": CAMERA}
    return record if board is None else {**record, "board": board}


def a_weighed_arm_check() -> dict:
    """The same of a kit whose arm has weight (``studio_lesson.HANGS``), as the product measured it: ``weigh_the_kit.py``."""
    return {**json.loads(WEIGHED.read_text("utf-8")), "camera_profile_id": CAMERA, "board": ARM}


class Camera:
    """The capture process's end of the pictures: the tower's own, the outside one made of it, and the camera's state."""

    def __init__(self, port: int) -> None:
        self._over = threading.Event()
        self._connection = socket.create_connection(("127.0.0.1", port), timeout=10)
        ingest_handshake.greet(self._connection, PREAMBLE)
        self.shows = lambda look: the_mat()[look % LOOKS]          # what lies before it
        self._thread = threading.Thread(target=self._sends, daemon=True, name="the tower's camera")
        self._thread.start()

    def _sends(self) -> None:
        look = 0
        state = split.state_message(profile=split.PROFILE_TOWER, state=split.STATE_STREAMING, width=split.CAPTURE_W, height=split.CAPTURE_H,
                                    fps=30.0, fps_low=False, passthrough=True, outside=split.OUTSIDE, profile_id=CAMERA,
                                    platform="windows", fault=split.FAULT_NONE, dropped=0)
        while not self._over.wait(EVERY_S):
            look += 1
            whole, outside = self.shows(look)
            stamp = time.time_ns()
            for camera, payload in ((split.STATE_CAM_ID, state), (split.STUDIO_CAM_ID, whole), (split.SCENE_CAM_ID, outside)):
                try:
                    self._connection.sendall(_HEADER.pack(camera, len(payload), stamp) + payload)
                except OSError:
                    return                   # the tier is gone

    def close(self) -> None:
        self._over.set()
        self._thread.join(10)
        self._connection.close()


class KitTier(RealTier):
    """``with KitTier(environment) as tier``: ready, its page connected, its camera sending. ``camera(port)`` sends the pictures
    to the ingest there, until its ``close``. ``arm_link``: the client's end of an arm link's pipe, or ``fake_link``'s arm that lies in
    ``pose`` on the board ``board``, inside the tier's process."""

    HEARS = (*RealTier.HEARS, ("/edubotics/calibration_state", "std_msgs/msg/String"),
             (split.STATE_TOPIC, "std_msgs/msg/String"), ("/workflow/status", "physical_ai_interfaces/msg/WorkflowStatus"))

    def __init__(self, environment: dict, *, camera=Camera, board: str = ARM, pose=(0.0, 0.64, 0.64, 0.0, 0.0, 0.9),
                 arm_link=None) -> None:
        self._asks = multiprocessing.connection.Listener(("127.0.0.1", 0))
        self._ours, theirs = multiprocessing.Pipe() if arm_link is None else (None, arm_link)
        self._camera, self.camera, self._asked = camera, None, None
        super().__init__(theirs, environment, preamble=PREAMBLE, before=_BEFORE.format(
            tools=str(Path(__file__).resolve().parent), pose=tuple(pose) if arm_link is None else None, board=board,
            address=self._asks.address))

    def __enter__(self) -> "KitTier":
        super().__enter__()
        try:
            self._asked = self._asks.accept()                # it is there since before the tier's first line
            self.camera = self._camera(self.said("ready")[0]["ingest_port"])
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        if self.camera is not None:
            self.camera.close()
        super().__exit__(*exc)
        for end in (self._ours, self._asks, self._asked):
            if end is not None:
                end.close()

    def inside(self, question: str):
        """What ``question``, a Python expression, is in the tier's own process, by its JSON: what stands below, such as
        ``bus()`` and ``node(name)``, is at hand."""
        self._asked.send_bytes(question.encode("utf-8"))
        said = json.loads(self.until(lambda: self._asked.poll(0.05) and self._asked.recv_bytes()))
        assert "wrong" not in said, said["wrong"]
        return said["is"]

    def sees(self) -> "KitTier":
        """Its camera has said that it streams."""
        self.until(lambda: self.heard.get(split.STATE_TOPIC))
        return self

    def calibration(self, code: str, within_s: float = 30.0) -> dict:
        """The state on the wire, once it is this one."""
        def now():
            states = self.heard.get("/edubotics/calibration_state", [])
            return states and (state := json.loads(states[-1]["data"]))["code"] == code and state
        return self.until(now, within_s)


# ── in the tier's own process ────────────────────────────────────────────────────────────────────────────────

def begins(pose, board: str, address: tuple) -> None:
    """The arm link has its stand-in, unless there is no ``pose``; what runs is noted, and whoever asks gets an answer."""
    if pose is not None:
        import fake_link
        from edubotics_proc.board_finding import Finding
        from edubotics_robot.arm_bridge import link_adapter

        def an_arm(_connection):
            arm = fake_link.FakeLink(pose)
            arm.found = Finding(board=board)
            return arm
        link_adapter.LinkAdapter.from_handle = an_arm
    note_what_runs()
    threading.Thread(target=_answers, args=(address,), daemon=True, name="asked").start()


_RAN: set = set()                # ``(file, qualified name)`` of every function this process has begun once


def note_what_runs() -> None:
    """Costs one call per function and process: each says „no more of this one“ (PEP 669)."""
    monitoring, begun = sys.monitoring, _RAN                  # its own names: a module's are gone while the process ends

    def begins(code, _offset):
        begun.add((code.co_filename, code.co_qualname))
        return monitoring.DISABLE
    monitoring.use_tool_id(monitoring.PROFILER_ID, "kit_tier")
    monitoring.register_callback(monitoring.PROFILER_ID, monitoring.events.PY_START, begins)
    monitoring.set_events(monitoring.PROFILER_ID, monitoring.events.PY_START)


def ran(*endings: str) -> list:
    """``[repository's path, function]`` of what has run of the files whose path ends so."""
    root = Path(__file__).resolve().parents[3]
    return sorted([Path(file).resolve().relative_to(root).as_posix(), name] for file, name in list(_RAN) if file.replace("\\", "/").endswith(endings))


def files() -> dict:
    """``{repository's path: module}`` of everything of ours this process has loaded."""
    root, found = Path(__file__).resolve().parents[3], {}
    for its in list(sys.modules.values()):
        file = getattr(its, "__file__", None)
        if file and Path(file).resolve().is_relative_to(root):
            found[Path(file).resolve().relative_to(root).as_posix()] = its
    return found


def ours(name: str):
    """A module of the server package, as this process would load it for a student's click."""
    import importlib

    return importlib.import_module(f"physical_ai_server.{name}")


def has(wanted: dict) -> list:
    """``file::name`` of those of ``{file: [names]}`` this process has loaded, from that file."""
    loaded, found = files(), []
    for file, names in wanted.items():
        for name in names:
            its = loaded.get(file)
            for part in name.split("."):
                its = getattr(its, part, None) if not isinstance(its, type) else its.__dict__.get(part)
            found += [f"{file}::{name}"] if its is not None else []
    return found


def a_recording_s_camera() -> str:
    """What the product writes into a recording's folder about its camera, read again."""
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "meta").mkdir()
        its = ours("scene_provenance")
        its.write_stamp(folder, CAMERA, "windows")
        return its.dataset_profile(folder)


def _answers(address: tuple) -> None:
    import traceback

    with multiprocessing.connection.Client(tuple(address)) as asker:
        while True:
            try:
                question = asker.recv_bytes().decode("utf-8")
            except (EOFError, OSError):
                return
            try:
                said = {"is": eval(question, globals())}      # noqa: S307 - the test beside us asks
            except Exception:    # noqa: BLE001 - whoever asked is told
                said = {"wrong": traceback.format_exc()}
            asker.send_bytes(json.dumps(said).encode("utf-8"))


def _nodes() -> dict:
    from edubotics_runtime.context import get_default_context

    return {name: found for name, ref in dict(get_default_context().handle._nodes).items() if (found := ref()) is not None}


def node(name: str):
    return _nodes()[name]


_said: list = []                             # every movement the node sent, ``[names, [[seconds, positions]]]``
_asked: list = []                            # every request to the arm link, ``[what, …]``


def listens() -> None:
    """From here on: what the node publishes for the arm, and what the arm link is asked."""
    from edubotics_robot.arm_bridge import link_adapter, rail

    server = node("physical_ai_server")
    server._workflow_traj_publisher = publisher = server.create_publisher(rail.JointTrajectory, rail.TOPIC, 10)
    publishes = publisher.publish

    def says(message) -> None:
        _said.append([list(message.joint_names), [[at.time_from_start.sec + at.time_from_start.nanosec * 1e-9, list(at.positions)]
                                                  for at in message.points]])
        publishes(message)
    publisher.publish = says

    def heard(name: str, asks):
        def asked(link, *given):
            _asked.append([name, *([list(part) if isinstance(part, (list, tuple, set, frozenset)) else part for part in given if not callable(part)])])
            return asks(link, *given)
        return asked
    for name in ("trajectory", "stop_on_path", "mode", "setpoint", "energise", "torque_off", "clear_latch"):
        setattr(link_adapter.LinkAdapter, name, heard(name, getattr(link_adapter.LinkAdapter, name)))


def bus() -> dict:
    """``{"topics": {name: [[node, type, reliability, durability, depth]]}, "services": {name: [node, type]}}`` of what is
    published and served, and ``"heard"`` of what is subscribed to."""
    def kind(of) -> str:
        return f"{of.__module__.split('.')[0]}/{of.__module__.split('.')[1]}/{of.__name__}"
    topics, heard, services = {}, {}, {}
    for name, its in _nodes().items():
        for one, into in [(one, topics) for one in its._publishers] + [(one, heard) for one in its._subscriptions]:
            qos = one.qos_profile
            into.setdefault(one.topic_name, []).append(
                [name, kind(one.msg_type), qos.reliability.name, qos.durability.name, qos.depth])
        for one in its._services:                            # its own: a node also counts those that spin with it
            services[one.srv_name] = [name, kind(one.srv_type)]
    return {"topics": topics, "heard": heard, "services": services}
