#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A small lesson: cubes on the mat, the arm WHERE IT STANDS in the camera's picture, a claw that catches or misses.

Real: the detector, the workflow manager, the interpreter, every handler, the arm model and the tower guard, on the
contract's camera place with a lens of the kit's band. Drawn: each cube's tag through that lens, and over it the arm,
as the mesh boxes of ``arm_cells`` at the joints last commanded (so a cube behind the arm is not in the picture).
A Python program runs through the real code route too: the shipped stub over a socket to the manager's own server.
Simple: the arm is where it was told to be; the claw catches a cube within 15 mm unless one of its blades (their real
meshes), from open to holding, meets another cube. The clock is the program's own: a sleep moves it, nothing waits.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import socket
import tempfile
import threading
import time
import traceback
import types

import cv2
import numpy as np
import pytest

import autocal_sim as S
import test_autocal_detector_end_to_end as D
from physical_ai_server import robot_profiles
from physical_ai_server.workflow import (
    arm_cells, arm_model, fixture_guard, interpreter, object_catalog, scene_fixture as sf, trajectory_builder,
    workflow_manager)
from physical_ai_server.workflow.autocal import chain
from physical_ai_server.workflow.autocal.camera_model import KBDistortion
from physical_ai_server.workflow.code_rpc import CONTROL_MAX_FRAME_BYTES, CodeRpcServer, read_frame, write_frame
from physical_ai_server.workflow.handlers import motion, perception_blocks, trajectory
from physical_ai_server.workflow.perception import Perception
from test_arm_geometry_v1 import _load_stl
from test_code_rpc_stub_client import _REPO, _stub_module

CUBE_M, TAG_M, LABEL_M = 0.030, 0.024, 0.030
HOLDING_RAD = {'v1': 0.20, 'omx': 0.25}         # where the jaws stop on the cube
CATCH_M = 0.015
JUMP_RAD = 0.1                                  # a published way begins nearer than this to where the last one ended
PAPER, ARM = 225.0, 90.0
_MESHES = _REPO / 'physical_ai_tools/physical_ai_manager/public'
BLADES = {'v1': (('v1-urdf/meshes/right_finger.STL', 'v1-urdf/meshes/left_finger.STL'), 1.0),
          'omx': (('omx-urdf/meshes/follower_07_gripper_motorized.stl', 'omx-urdf/meshes/follower_08_gripper_gear.stl'), 0.001)}
_TIMED = (motion, perception_blocks, trajectory, trajectory_builder, interpreter, workflow_manager)


class _Clock:
    """``time`` for the product's modules."""

    def __init__(self):
        self.now = 1000.0
        self._lock = threading.Lock()
        self.turns = False              # with several threads: a sleep lets the others work, too

    def monotonic(self):
        return self.now

    perf_counter = time = monotonic

    def sleep(self, seconds):
        with self._lock:
            self.now += max(0.0, float(seconds))
        if self.turns:
            time.sleep(min(0.004, float(seconds) / 50.0))


class Cube:
    """A cube with its tag on top. ``way`` (seconds since the start -> x, y) moves it, e.g. in a hand."""

    def __init__(self, tag, x, y, yaw=0.0, way=None):
        self.tag, self.x, self.y, self.yaw, self.way = tag, x, y, yaw, way

    def corners(self, margin=0.0):
        """The square's four corners on the table."""
        h = CUBE_M / 2.0 + margin
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return np.array([(self.x + c * a - s * b, self.y + s * a + c * b) for a, b in ((h, h), (h, -h), (-h, -h), (-h, h))])


def _overlap(a, b) -> bool:
    """Two convex outlines on the table meet (separating axes)."""
    for poly in (a, b):
        edges = np.roll(poly, -1, axis=0) - poly
        for ex, ey in edges:
            n = np.array([-ey, ex])
            pa, pb = a @ n, b @ n
            if pa.max() <= pb.min() or pb.max() <= pa.min():
                return False
    return True


class _Runner:
    """The code runner's place: executes the project's ``main.py`` with the shipped stub as its ``robot``."""

    def __init__(self, folder):
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(os.path.join(folder, 'runner.sock'))
        self._sock.listen(8)
        self.rpc_path = os.path.join(folder, 'rpc.sock')
        self.failed = None
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        with contextlib.closing(conn):
            frame = read_frame(conn, CONTROL_MAX_FRAME_BYTES, timeout_s=10.0)
            if (frame or {}).get('ev') != 'start':
                write_frame(conn, {'ev': 'killed'}, CONTROL_MAX_FRAME_BYTES, timeout_s=5.0)
                return
            write_frame(conn, {'ev': 'started'}, CONTROL_MAX_FRAME_BYTES, timeout_s=5.0)
            robot = _stub_module()
            robot._rpc.connect(self.rpc_path, frame['token'])
            try:
                exec(compile(frame['files']['main.py'], 'main.py', 'exec'), {'robot': robot, '__name__': '__main__'})
            except Exception:  # noqa: BLE001 — shown by the test that asked for the program
                self.failed = traceback.format_exc()
            robot._rpc.close()
            with contextlib.suppress(OSError):          # a run stopped from outside has closed its end
                write_frame(conn, {'ev': 'exited', 'code': 0}, CONTROL_MAX_FRAME_BYTES, timeout_s=5.0)

    def close(self):
        self._sock.close()


class Lesson:
    """One robot of ``kind`` ('v1' | 'omx') in front of a class. ``cubes`` may be changed between programs."""

    def __init__(self, kind, monkeypatch, tmp_path, cubes=()):
        self.kind, self.cubes = kind, list(cubes)
        self.clock = _Clock()
        fake = types.SimpleNamespace(monotonic=self.clock.monotonic, sleep=self.clock.sleep, time=self.clock.time,
                                     perf_counter=self.clock.perf_counter)
        for module in _TIMED:
            monkeypatch.setattr(module, 'time', fake, raising=False)
        self.profile = robot_profiles.resolve(S.PROFILE[kind])
        self.n = 5
        self.home = [float(v) for v in self.profile.home_joints_rad]
        self.observe = [float(v) for v in self.profile.observe_pose_joints]
        self.open = float(self.profile.gripper_open_rad)
        self.base_x = chain.BASE_AXIS_X[kind]
        self.cam = S.clean_kit(kind, cam_lens_m=0.0, cam_rot_deg=0.0).cam
        self.ik = arm_model.for_robot(S.solver(kind), S.PROFILE[kind], str(tmp_path))
        self.perception = Perception()
        self.rng = np.random.default_rng(5)
        names, unit = BLADES[kind]
        self._blade_meshes = [_load_stl(_MESHES / name).reshape(-1, 3, 3) * unit for name in names]
        self.joints = self.home + [self.open]
        self.claw = self.open
        self.held = None
        self.path, self.closes, self.looks = [], [], 0
        self.jumps = []
        self.recordings, self.destinations = {}, []

    # ── the picture ──────────────────────────────────────────────────────────
    def frame(self):
        self.looks += 1
        width, height = int(sf.CAPTURE['width']), int(sf.CAPTURE['height'])
        image = np.full((height, width), PAPER, dtype=np.float32)
        for cube in self.cubes:
            self._draw_tag(image, cube)
        for hull in self.arm_outlines():
            cv2.fillConvexPoly(image, np.round(hull * 16).astype(np.int32), ARM, cv2.LINE_AA, 4)
        image += self.rng.normal(0.0, 1.0, (height, 1)).astype(np.float32)      # no two frames are the same
        return cv2.cvtColor(np.clip(np.round(image), 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)

    def _draw_tag(self, image, cube):
        self._move(cube)
        top = sf.MAT_THICKNESS_M + CUBE_M
        square = np.hstack([cube.corners(), np.full((4, 1), top)])
        uv = self.cam.project(square)
        if not np.all(np.isfinite(uv)):
            return
        u0, v0 = np.maximum(np.floor(uv.min(axis=0)).astype(int) - 3, 0)
        u1, v1 = np.minimum(np.ceil(uv.max(axis=0)).astype(int) + 3, (image.shape[1] - 1, image.shape[0] - 1))
        if u1 <= u0 or v1 <= v0:
            return
        fine = (np.arange(3) + 0.5) / 3 - 0.5
        us = (np.arange(u0, u1 + 1)[:, None] + fine).ravel()
        vs = (np.arange(v0, v1 + 1)[:, None] + fine).ravel()
        points = D._hit(self.cam, *np.meshgrid(us, vs), top)
        dx, dy = points[..., 0] - cube.x, points[..., 1] - cube.y
        c, s = math.cos(cube.yaw), math.sin(cube.yaw)
        grey = D._shade(c * dx + s * dy, -s * dx + c * dy, cube.tag, (0.0, 0.0), TAG_M, LABEL_M)
        box = image[v0:v1 + 1, u0:u1 + 1]
        under = np.repeat(np.repeat(box, 3, axis=0), 3, axis=1)          # what lies there already, e.g. a neighbour's tag
        grey = np.where(np.isnan(grey), under, grey).reshape(v1 + 1 - v0, 3, u1 + 1 - u0, 3).mean(axis=(1, 3))
        box[:] = cv2.GaussianBlur(grey.astype(np.float32), (0, 0), D.BLUR_PX)

    def boxes(self, joints, claw):
        """The arm's mesh boxes in W, ``[(name, corners (8, 3))]``."""
        boxes = fixture_guard.arm_boxes(self.kind, claw, claw, level=2)
        corners, _axes = fixture_guard.world_boxes(np.asarray(self.ik.guard_frames(np.array([joints[:self.n]]))), boxes)
        return list(zip(boxes.group, corners[0]))

    def blades_below(self, joints, claw, top):
        """Per blade the points (in W) that outline its mesh below the height ``top``, exact: its corners there and
        where its edges cross that height."""
        link5 = np.asarray(self.ik.guard_frames(np.array([joints[:self.n]])))[0, 4]
        out = []
        for blade, triangles in zip(arm_cells.ARM_CELLS[self.kind]['blades'], self._blade_meshes):
            T = link5 @ np.vstack([np.array(blade['origin'], float)[:3], (0.0, 0.0, 0.0, 1.0)])
            T[:3, :3] = T[:3, :3] @ fixture_guard._turn(blade['axis'], blade['multiplier'] * claw)
            p = triangles @ T[:3, :3].T + T[:3, 3]
            q = np.roll(p, -1, axis=1)
            cross = (p[..., 2] < top) != (q[..., 2] < top)
            a, b = p[cross], q[cross]
            at_top = a + (b - a) * ((top - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None]
            out.append(np.vstack([p[p[..., 2] < top], at_top]))
        return out

    def arm_outlines(self):
        out = []
        for _name, corners in self.boxes(self.joints, self.claw):
            uv = self.cam.project(corners)
            if np.all(np.isfinite(uv)) and np.abs(uv).max() < 8000.0:
                out.append(cv2.convexHull(uv.astype(np.float32)).reshape(-1, 2))
        return out

    # ── the arm and the claw ─────────────────────────────────────────────────
    def publish(self, chunk):
        last = [float(v) for v in chunk[-1][0]]
        jump = max(abs(float(a) - b) for a, b in zip(chunk[0][0], self.joints))
        if jump > JUMP_RAD:
            self.jumps.append(round(jump, 2))
        moved = max(abs(a - b) for a, b in zip(last[:self.n], self.joints[:self.n])) > 1e-6
        self.path.append((self.clock.now, last))
        if last[self.n] < self.joints[self.n] - 0.05 and not moved:
            self._close(last)
        elif last[self.n] > self.claw + 0.05 and self.held is not None:
            self.held = None
        self.joints = last
        if self.held is None:
            self.claw = last[self.n]
        else:
            x, y, _z = self.ik.fk(last[:self.n])[1]
            self.held.x, self.held.y = float(x), float(y)

    def _close(self, target):
        x, y, z = (float(v) for v in self.ik.fk(target[:self.n])[1])
        for cube in self.cubes:
            self._move(cube)
        near = [c for c in self.cubes if math.hypot(c.x - x, c.y - y) <= CATCH_M and z < 0.04]
        blocked = [c.tag for c in self.cubes if near and c is not near[0] and self._in_the_jaws_way(target, c)]
        self.closes.append((near[0].tag if near else None, blocked))
        if near and not blocked:
            self.held = near[0]
            self.held.way = None
            self.claw = HOLDING_RAD[self.kind]

    def _in_the_jaws_way(self, joints, cube) -> bool:
        """A blade, from open to holding, meets ``cube`` below its top."""
        for claw in np.linspace(self.open, HOLDING_RAD[self.kind], 6):
            for points in self.blades_below(joints, float(claw), sf.MAT_THICKNESS_M + CUBE_M - 0.001):
                if len(points) and _overlap(cv2.convexHull(points[:, :2].astype(np.float32)).reshape(-1, 2).astype(float),
                                            cube.corners(-0.0005)):
                    return True
        return False

    def _move(self, cube):
        if cube.way is not None and cube is not self.held:
            cube.x, cube.y, *yaw = cube.way(self.clock.now - self.started)
            cube.yaw = yaw[0] if yaw else cube.yaw

    # ── a program ────────────────────────────────────────────────────────────
    def play(self, *blocks, **more):
        """Run the blocks from where the arm stands (:meth:`_run`)."""
        return self._run({'blocks': {'blocks': [stack(*blocks)]}, 'destinations': self.destinations,
                          'trajectories': self.recordings, **ZIEL}, **more)

    def play_beside(self, main, events, **more):
        """A main program with event blocks beside it."""
        self.clock.turns = True
        return self._run({'blocks': {'blocks': [stack(*main), *events]}, 'destinations': self.destinations, **ZIEL}, **more)

    def play_python(self, source, stopped=False, **more):
        """The same for a Python program. ``stopped``: it is ended from outside, its own last word does not count."""
        with tempfile.TemporaryDirectory(prefix='stunde-') as folder:       # short: a socket's path is limited
            runner, server = _Runner(folder), CodeRpcServer(os.path.join(folder, 'rpc.sock'))
            try:
                answer = self._run({'language': 'python', 'files': {'main.py': source}, 'destinations': []},
                                   code_rpc=server, **more)
                assert stopped or runner.failed is None, runner.failed
                return answer
            finally:
                runner.close()
                server.close()

    def context(self, *blocks):
        """The ``WorkflowContext`` a program of these blocks gets, with nothing running: to call a handler by hand."""
        with pytest.MonkeyPatch.context() as patch:
            got = []
            patch.setattr(workflow_manager.WorkflowManager, '_run', lambda manager, _program, ctx: (
                got.append(ctx), manager._on_finished('finished')))
            self.play(*blocks)
        return got[0]

    def _run(self, payload, wait_s=8.0, limit_s=400.0, code_rpc=None, breakpoints=(), during=None):
        """Answers ``(phase, error, lines)``; a program that waits longer than ``wait_s`` of its own time is stopped
        and answers ``'waits'``."""
        log, errors, done, phase = [], [], threading.Event(), []

        def status(d):
            if d.get('log_message'):
                log.append(d['log_message'])
            if d.get('error'):
                errors.append(d['error'])
        K = np.array([[self.cam.f, 0.0, self.cam.cx], [0.0, self.cam.a * self.cam.f, self.cam.cy], [0.0, 0.0, 1.0]])
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = self.cam.R.T, self.cam.lens
        z_table = sf.MAT_THICKNESS_M + sf.FINGERTIP_BELOW_EE_M[self.kind]
        calibration = {'scene_intrinsics': {'K': K, 'dist': KBDistortion(self.cam.k1, self.cam.k2)}, 'scene_extrinsics': T,
                       'image_size': (sf.CAPTURE['width'], sf.CAPTURE['height']), 'board_table_z': sf.MAT_THICKNESS_M,
                       'z_table': z_table, 'table_plane': None}
        profile = S.PROFILE[self.kind]
        manager = workflow_manager.WorkflowManager(
            self.publish, ik_factory=lambda: self.ik, perception_factory=lambda: self.perception,
            load_calibration=lambda: calibration, emit_status=status,
            on_finished=lambda p: (phase.append(p), done.set()),
            get_scene_frame=self.frame, get_scene_frame_age=lambda: 0.03,
            get_current_pose_xyz=lambda: [float(v) for v in self.ik.fk(self.joints[:self.n])[1]],
            get_follower_joints=lambda: list(self.joints[:self.n]) + [self.claw],
            load_object_catalog=lambda: object_catalog.fixed_catalog(profile), arm_profile=self.profile,
            fixture_guard_provider=lambda: fixture_guard.make_guard(profile, self.ik.guard_frames,
                                                                    base_axis_x=self.ik.base_axis_x),
            **({} if code_rpc is None else {'code_rpc': code_rpc}))
        self.started = self.clock.now
        if breakpoints:
            manager.set_breakpoints(list(breakpoints))
        ok, said, _unreachable = manager.start(json.dumps(payload), 'stunde')
        assert ok, said
        waiting_since = None
        while not done.wait(0.01):
            if during is not None:
                during(manager)
            now = self.clock.now
            waits = bool(log) and log[-1].startswith('Warte auf')
            waiting_since = (waiting_since or now) if waits else None
            if now - self.started > limit_s or (waits and now - waiting_since > wait_s):
                manager.stop()
                assert done.wait(20)
                return 'waits' if waits else 'limit', ' / '.join(errors), log
        return phase[0], ' / '.join(errors), log

    def left_the_picture(self):
        """How often the arm drove to the observation pose."""
        there = [max(abs(a - b) for a, b in zip(q[:self.n], self.observe)) < 1e-6 for _t, q in self.path]
        return sum(now and not before for before, now in zip([False] + there, there))


# ── blocks ───────────────────────────────────────────────────────────────────
def stack(*blocks):
    whole = None
    for i, block in reversed(list(enumerate(blocks))):
        whole = {'id': f'b{i}', **block, **({'next': {'block': whole}} if whole else {})}
    return whole


def pin(name, x, y):
    return {'type': 'edubotics_destination_pin', 'fields': {'NAME': name, 'X': str(x), 'Y': str(y), 'Z': '0.0'}}


def _to(kind, name):
    return {'type': kind,
            'inputs': {'DESTINATION': {'block': {'type': 'edubotics_destination_ref', 'fields': {'NAME': name}}}}}


def drop(name):
    return _to('edubotics_drop_at', name)


def move_to(name):
    return _to('edubotics_move_to', name)


def value(kind, **fields):
    return {'block': {'type': kind, 'fields': {'OBJECT_TYPE': 'wuerfel', **fields}}}


def say(what):
    return {'type': 'edubotics_log', 'inputs': {'MESSAGE': what}}


def remember(what):
    return {'type': 'variables_set', 'fields': {'VAR': {'id': 'z'}}, 'inputs': {'VALUE': what}}


def with_ziel(kind):
    return {'type': kind, 'inputs': {'ZIEL': {'block': {'type': 'variables_get', 'fields': {'VAR': {'id': 'z'}}}}}}


def step(kind, **fields):
    return {'type': kind, 'fields': fields}


def forever(*body):
    return {'type': 'edubotics_forever', 'inputs': {'DO': {'block': stack(*body)}}}


def when(condition, then, otherwise=()):
    inputs = {'IF0': condition, 'DO0': {'block': stack(*then)}}
    if otherwise:
        inputs['ELSE'] = {'block': stack(*otherwise)}
    return {'type': 'controls_if', **({'extraState': {'hasElse': True}} if otherwise else {}), 'inputs': inputs}


def wait(seconds):
    return {'type': 'edubotics_wait_seconds',
            'inputs': {'SECONDS': {'block': {'type': 'math_number', 'fields': {'NUM': seconds}}}}}


def while_visible(*body):
    return {'type': 'edubotics_while_visible', 'fields': {'OBJECT_TYPE': 'wuerfel'},
            'inputs': {'DO': {'block': stack(*body)}}}


ZIEL = {'variables': [{'name': 'ziel', 'id': 'z'}]}
HOME = {'type': 'edubotics_home'}
LIFT = {'type': 'edubotics_lift'}
GRASP = {'type': 'edubotics_grasp_object', 'fields': {'OBJECT_TYPE': 'wuerfel'}}
