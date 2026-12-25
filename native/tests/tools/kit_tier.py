# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A V1 beside its camera tower, with the real robot tier (spec C, C4-11; Appendix 2).

``Kit`` is one tower kit: its mat and its two markers in a picture as the tower's camera takes it, and the calibration a
perfect arm check of exactly that kit would leave. ``KitTier`` is the robot tier as the station starts it, in a process of
its own: the picture goes in where the capture process sends its own, the real detector finds the markers, and the page is
on the real rosbridge. Nothing of the calibration is stood in for but the arm (``fake_link``, which needs no compiler) and
the glass of the lens."""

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
EVERY_S = 0.2
LOOKS = 4                        # pictures that differ by the sensor's noise alone
_HEADER = struct.Struct(">BIQ")

# In the tier's process, before its ``main``: the arm link's stand-in, and whoever asks what is on the bus gets it.
_BEFORE = """
sys.path.append({tools!r})
import fake_link
from edubotics_proc.board_finding import Finding
from edubotics_robot.arm_bridge import link_adapter
def _an_arm(number):
    arm = fake_link.FakeLink({pose!r})
    arm.found = Finding(board={board!r})
    return arm
link_adapter.LinkAdapter.from_handle = _an_arm
import kit_tier
kit_tier.note_what_runs()
kit_tier.answer({address!r})
"""


@functools.cache
def _drawn() -> tuple:
    """``(the kit's calibration as text, its pictures)``."""
    import autocal_sim
    import cv2
    import numpy
    import test_autocal_detector_end_to_end as real
    from physical_ai_server.workflow.autocal import arm_check, chain

    kit = autocal_sim.clean_kit("v1")
    clean, noise = real._draw(kit, kit.cam), numpy.random.default_rng(1)
    pictures = []
    for _ in range(LOOKS):
        grey = numpy.clip(clean + noise.normal(0, real.NOISE_GREY, clean.shape), 0, 255).astype(numpy.uint8)
        done, jpeg = cv2.imencode(".jpg", cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR), [cv2.IMWRITE_JPEG_QUALITY, 95])
        assert done
        pictures.append(jpeg.tobytes())
    target = arm_check.mount_nominal("v1")
    record = autocal_sim.ideal_calibration(kit) | {"mount": {"rvec": chain.rvec_of(target[:3, :3]), "t": target[:3, 3]}}
    return json.dumps(record, default=lambda value: value.tolist()), tuple(pictures)


def an_arm_check(at: str = "2026-12-24T10:00:00Z", board=ARM) -> dict:
    """What the arm check of this kit leaves, once its target is off the gripper."""
    record = {**json.loads(_drawn()[0]), "created_utc": at, "camera_profile_id": CAMERA}
    return record if board is None else {**record, "board": board}


class Camera:
    """The capture process's end of the pictures: the tower's own, the outside one made of it, and the camera's state."""

    def __init__(self, port: int) -> None:
        self._over = threading.Event()
        self._connection = socket.create_connection(("127.0.0.1", port), timeout=10)
        ingest_handshake.greet(self._connection, PREAMBLE)
        self.sees = True                     # False: somebody has put a box over the camera
        self._thread = threading.Thread(target=self._sends, daemon=True, name="the tower's camera")
        self._thread.start()

    def _sends(self) -> None:
        import cv2
        import numpy

        number = 0
        done, dark = cv2.imencode(".jpg", numpy.zeros((split.CAPTURE_H, split.CAPTURE_W, 3), numpy.uint8))
        seen = [(jpeg, split.outside_from_jpeg(jpeg)) for jpeg in _drawn()[1]]
        nothing = (dark.tobytes(), split.outside_from_jpeg(dark.tobytes()))
        state = split.state_message(profile=split.PROFILE_TOWER, state=split.STATE_STREAMING, width=split.CAPTURE_W, height=split.CAPTURE_H,
                                    fps=30.0, fps_low=False, passthrough=True, outside=split.OUTSIDE, profile_id=CAMERA,
                                    platform="windows", fault=split.FAULT_NONE, dropped=0)
        while not self._over.wait(EVERY_S):
            whole, outside = seen[number % len(seen)] if self.sees else nothing
            number += 1
            stamp = time.time_ns()
            for camera, payload in ((split.STATE_CAM_ID, state), (split.STUDIO_CAM_ID, whole), (split.SCENE_CAM_ID, _jpeg(outside))):
                try:
                    self._connection.sendall(_HEADER.pack(camera, len(payload), stamp) + payload)
                except OSError:
                    return                   # the tier is gone

    def close(self) -> None:
        self._over.set()
        self._thread.join(10)
        self._connection.close()


def _jpeg(picture) -> bytes:
    import cv2

    return picture if isinstance(picture, bytes) else cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


class KitTier(RealTier):
    """``with KitTier(environment) as tier``: ready, its page connected, its camera sending."""

    HEARS = (*RealTier.HEARS, ("/edubotics/calibration_state", "std_msgs/msg/String"),
             (split.STATE_TOPIC, "std_msgs/msg/String"), ("/workflow/status", "physical_ai_interfaces/msg/WorkflowStatus"))

    def __init__(self, environment: dict, *, board: str = ARM, pose=(0.0, 0.64, 0.64, 0.0, 0.0, 0.9)) -> None:
        self._asks = multiprocessing.connection.Listener(("127.0.0.1", 0))
        ours, theirs = multiprocessing.Pipe()
        self._ours, self.camera, self._asked = ours, None, None
        super().__init__(theirs, environment, preamble=PREAMBLE, before=_BEFORE.format(
            tools=str(Path(__file__).resolve().parent), pose=tuple(pose), board=board, address=self._asks.address))

    def __enter__(self) -> "KitTier":
        super().__enter__()
        try:
            self._asked = self._asks.accept()                # it is there since before the tier's first line
            self.camera = Camera(self.said("ready")[0]["ingest_port"])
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


def answer(address: tuple) -> None:
    threading.Thread(target=_answers, args=(address,), daemon=True, name="asked").start()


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
