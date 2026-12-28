# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A cloud for the robot tier on this computer: a trained model's place in a run (spec C, C5-07).

``Cloud`` answers the robot's own client with the frames of ``cloud_protocol``, as slowly and as badly as a test wants, and keeps
what it was sent. ``Waves`` is what stands for the trained model: a motion that is a function of the time step, so whoever holds the
arm against it knows where it should have been. The real server's rules (``modal_inference``) have their own tests against the same
client; FastAPI, which it needs, is no part of the native stack.

``answers_at`` runs in the tier's own process before its boot: the cloud's address is a constant of the product, and nothing else of
the tier is another one."""

from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
import threading
import time
from typing import NamedTuple

import numpy as np

CONNECT, EDGE = "ACloudOnThisComputerConnectToken_0000000001", "a-cloud-on-this-computer.edge~token!0001"
V1 = {"model_robot_type": "v1_studio", "model_joint_names": ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]}
OMX = {"model_robot_type": "omx_f", "model_joint_names": ["joint1", "joint2", "joint3", "joint4", "joint5", "gripper_joint_1"]}
CAMERAS = ("scene", "gripper")
FPS = 30


def answers_at(url: str) -> str:
    """The statement for ``RealTier(before=…)``."""
    return f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); import a_cloud; a_cloud._answers_at({url!r})"


def is_called_by(page, cloud: "Cloud") -> None:
    """The same for a tier that is up already."""
    assert page.inside("__import__('physical_ai_server.inference.cloud_client', fromlist=['']).CloudClient.__init__.__kwdefaults__"
                       f".update(base_url={cloud.url!r}) or 1")


def _answers_at(url: str) -> None:
    from edubotics_robot import arm_bridge

    connects = arm_bridge.connect                # the tier has its import paths by then, and has not read the node's file

    def connect(*given):
        from physical_ai_server.inference import cloud_protocol

        cloud_protocol.CLOUD_BASE_URL = url
        return connects(*given)
    arm_bridge.connect = connect


class Seen(NamedTuple):
    at: float
    run: str                    # the robot's number for its run
    step: int                   # the time step the observation was made for
    state: np.ndarray
    pictures: dict              # name: the JPEG as it came


class Waves:
    """Joints 1 and 5 to and fro from where the arm stood at the run's first look, at most ``SWING * SPEED`` rad/s."""

    SWING, SPEED = 0.25, 1.6

    def __init__(self) -> None:
        self.began: dict = {}

    def row(self, run: str, step: int) -> np.ndarray:
        wave = self.SWING * (1 - np.cos(self.SPEED * step / FPS)) / 2
        return self.began[run] + np.array([wave, 0, 0, 0, -wave, 0])

    def __call__(self, seen: Seen, rows: int) -> np.ndarray:
        self.began.setdefault(seen.run, seen.state.copy())
        return np.array([self.row(seen.run, seen.step + n) for n in range(rows)], dtype=np.float32)


class Cloud:
    """``with Cloud() as cloud``: ``cloud.url``. ``takes_s``: how long an answer takes. ``silent``: nothing is answered any more, as
    behind a cable that was pulled; what already waits hears nothing either."""

    def __init__(self, model=None, *, takes_s: float = 0.08, cameras=CAMERAS) -> None:
        self.model, self.takes_s, self.silent, self.failed = model or Waves(), takes_s, False, None
        self.hellos, self.seen, self.byes = [], [], []
        self._cameras = cameras
        self._loop, self._ready = asyncio.new_event_loop(), threading.Event()
        self._thread = threading.Thread(target=self._runs, daemon=True, name="a-cloud")

    def __enter__(self) -> "Cloud":
        self._thread.start()
        assert self._ready.wait(30)
        return self

    def __exit__(self, *exc) -> None:
        self._loop.call_soon_threadsafe(self._over.set)
        self._thread.join(30)
        assert self.failed is None, repr(self.failed)

    def _runs(self) -> None:
        self._loop.run_until_complete(self._serves())
        self._loop.close()

    async def _waits(self) -> None:
        await asyncio.sleep(self.takes_s)
        while self.silent and not self._over.is_set():
            await asyncio.sleep(0.01)

    async def _serves(self) -> None:
        from aiohttp import web
        from physical_ai_server.inference import cloud_protocol as P, cloud_schedule

        limits = {**cloud_schedule.DEFAULTS, "max_end_in_s": 1800}
        policy = {"type": "act", "expected_cameras": list(self._cameras), "image_shapes": {name: [3, 480, 640] for name in self._cameras},
                  "trained_fps": FPS, "chunk_size": 100, "n_action_steps": 100, "state_dim": 6, "action_dim": 6, "requires_task": False}

        def frame(body: bytes):
            return web.Response(body=body, content_type=P.CONTENT_TYPE)

        def known(request) -> bool:
            return (request.headers.get(P.EDGE_AUTH_HEADER), request.headers.get(P.CONNECT_AUTH_HEADER)) == (f"Bearer {EDGE}", f"Bearer {CONNECT}")

        async def hello(request):
            said = P.parse_hello(*P.decode(await request.read()))
            self.hellos.append(said)
            await self._waits()
            return frame(P.build_ready(server_sha="a-cloud", policy=policy, limits=limits)) if known(request) else web.Response(status=401)

        async def infer(request):
            seq, step, pictures, state, _ = P.parse_obs(*P.decode(await request.read()))
            seen = Seen(time.monotonic(), request.headers[P.CONN_HEADER], step, np.array(state, float), {
                name: bytes(jpeg) for name, jpeg in pictures.items()})
            self.seen.append(seen)
            actions = self.model(seen, limits["actions_per_chunk"])
            await self._waits()
            return frame(P.build_chunk(seq, step, actions, gpu_ms=20.0))

        async def bye(request):
            self.byes.append(P.parse_bye(*P.decode(await request.read())))
            return web.Response(status=204)

        @web.middleware
        async def told(request, handler):
            try:
                return await handler(request)
            except Exception as wrong:  # noqa: BLE001 - told by __exit__, in the test's own thread
                self.failed = self.failed or wrong
                raise

        app = web.Application(client_max_size=P.MAX_FRAME_BYTES, middlewares=[told])
        app.add_routes([web.post(P.HELLO_PATH, hello), web.post(P.INFER_PATH, infer), web.post(P.BYE_PATH, bye)])
        self._over, runner = asyncio.Event(), web.AppRunner(app, access_log=None, shutdown_timeout=1.0)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        self.url = f"http://127.0.0.1:{runner.addresses[0][1]}"
        self._ready.set()
        await self._over.wait()
        with contextlib.suppress(asyncio.TimeoutError):
            await runner.cleanup()


def start(tier, model=None) -> dict:
    """„In der Cloud starten“, as the page sends it. ``model``: what its training's row says of its robot, the V1's by default."""
    return tier.call("/edubotics/cloud_inference/start", session_token=CONNECT, edge_token=EDGE, **(V1 if model is None else model), task_info={
        "task_name": "", "task_type": "inference", "user_id": "anna", "task_instruction": [], "fps": FPS,
        "policy_path": "EduBotics-Solutions/a-model"})


def stop(tier) -> dict:
    return tier.call("/edubotics/cloud_inference/stop")


def states(tier) -> list:
    return [json.loads(said["data"]) for said in tier.heard.get("/edubotics/cloud_inference_state", [])]
