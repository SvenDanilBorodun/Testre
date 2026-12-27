#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a camera's picture weighs on its way to the cloud (spec C, C5-07): over the budget it is made smaller once, by the client's
own thread, and only when that makes it smaller."""

from __future__ import annotations

import ast
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest

pytest.importorskip('aiohttp')
from physical_ai_server.inference import cloud_protocol as P  # noqa: E402
from physical_ai_server.inference import upload_budget  # noqa: E402
from physical_ai_server.inference.upload_budget import UPLOAD_JPEG_MAX_BYTES, fit_frame, fit_jpeg  # noqa: E402
from test_cloud_client import STATE, clients, fake, ready_client, take_until  # noqa: E402,F401  (its real HTTP server and client)

_NODE = Path(__file__).resolve().parents[1] / 'physical_ai_server' / 'physical_ai_server.py'
YCRCB_420, YCRCB_422 = 0x22, 0x21


def picture(grain, seed=0):
    """A desk: soft colours, and as much grain as makes the JPEG as heavy as the test wants."""
    rng = np.random.default_rng(seed)
    soft = cv2.resize(rng.uniform(60, 200, (6, 8, 3)).astype(np.float32), (640, 480), interpolation=cv2.INTER_CUBIC)
    return np.clip(soft + rng.normal(0, grain, (480, 640, 3)), 0, 255).astype(np.uint8)


def jpeg(grain, quality=95, sampling=cv2.IMWRITE_JPEG_SAMPLING_FACTOR_422):
    ok, data = cv2.imencode('.jpg', picture(grain), [cv2.IMWRITE_JPEG_QUALITY, quality, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, sampling])
    assert ok
    return data.tobytes()


def sampling_of(data):
    """The luminance's sampling factors, of the frame header."""
    at = 2
    while True:
        marker, length = data[at + 1], int.from_bytes(data[at + 2:at + 4], 'big')
        if marker in (0xC0, 0xC2):
            return data[at + 11]
        at += 2 + length


def test_a_picture_within_the_budget_is_sent_as_the_camera_made_it():
    data = jpeg(3)
    assert UPLOAD_JPEG_MAX_BYTES == 96_000 and 80_000 < len(data) <= UPLOAD_JPEG_MAX_BYTES
    assert fit_jpeg(data) is data


def test_a_heavier_one_is_made_smaller_once():
    data = jpeg(4)
    assert UPLOAD_JPEG_MAX_BYTES < len(data) < 110_000 and sampling_of(data) == YCRCB_422
    sent = fit_jpeg(data)
    assert len(sent) < len(data) and P.jpeg_size(sent) == P.jpeg_size(data) == (640, 480) and sampling_of(sent) == YCRCB_420
    was, now = (cv2.imdecode(np.frombuffer(d, np.uint8), cv2.IMREAD_COLOR).astype(float) for d in (data, sent))
    assert np.abs(was - now).mean() < 3 and np.abs(was.mean((0, 1)) - now.mean((0, 1))).max() < 1      # the same picture and colours
    assert sent == cv2.imencode('.jpg', was.astype(np.uint8), [
        cv2.IMWRITE_JPEG_QUALITY, 90, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_420])[1].tobytes()


def test_one_that_would_only_grow_is_sent_as_it_is():
    data = jpeg(45, quality=60, sampling=cv2.IMWRITE_JPEG_SAMPLING_FACTOR_420)
    assert len(data) > UPLOAD_JPEG_MAX_BYTES
    assert fit_jpeg(data) is data


@pytest.mark.parametrize('broken', [b'\xff\xd8' + bytes(UPLOAD_JPEG_MAX_BYTES), bytes(UPLOAD_JPEG_MAX_BYTES + 1)])
def test_what_nobody_can_read_is_the_server_s_to_refuse(broken):
    assert fit_jpeg(broken) is broken


def test_a_turned_camera_is_not_turned_back():
    """The recorder ignores the orientation in a JPEG's EXIF, and so does the server."""
    data = jpeg(4)
    exif = b'Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x03\0\0\0\0\0\0'
    turned = data[:2] + b'\xff\xe1' + (len(exif) + 2).to_bytes(2, 'big') + exif + data[2:]
    assert fit_jpeg(turned) == fit_jpeg(data)


def test_a_frame_keeps_everything_but_the_heavy_picture():
    light, heavy, state = jpeg(3), jpeg(4), np.linspace(-1, 1, 6, dtype=np.float32)
    frame = P.build_obs(3, 15, {'scene': light, 'gripper': heavy}, state)
    sent, made_smaller = fit_frame(frame)
    seq, obs_e, pictures, got, task = P.parse_obs(*P.decode(sent))
    assert (seq, obs_e, list(pictures), task, made_smaller) == (3, 15, ['scene', 'gripper'], None, 1)
    assert bytes(pictures['scene']) == light and bytes(pictures['gripper']) == fit_jpeg(heavy) and np.array_equal(got, state)
    small = P.build_obs(4, 20, {'scene': light}, state)
    assert fit_frame(small) == (small, 0) and fit_frame(small)[0] is small


def test_the_client_s_own_thread_does_it(fake, clients, monkeypatch):  # noqa: F811
    """The tick hands the pictures over and goes on: whatever the encoder takes, its action is not later for it."""
    threads, waits = [], threading.Event()
    fits = upload_budget.fit_jpeg

    def slow(data):
        threads.append(threading.current_thread().name)
        assert waits.wait(10)
        return fits(data)
    monkeypatch.setattr(upload_budget, 'fit_jpeg', slow)
    client = ready_client(fake, clients)
    heavy = jpeg(4)
    client.offer(P.build_obs(0, 0, {'gripper': heavy, 'scene': heavy}, STATE), 0, 0)      # back at once: the encoder still waits
    waits.set()
    (_, _, actions), = take_until(client, 1)
    assert actions is not None and threads == ['cloud-inference-client'] * 2
    sent = next(r['body'] for r in fake.requests if r['path'] == P.INFER_PATH)
    assert [bytes(p) for p in P.parse_obs(*P.decode(sent))[2].values()] == [fits(heavy)] * 2
    snap = client.snapshot()
    assert (snap.sent_bytes, snap.made_smaller) == (len(sent), 2)


def test_the_tick_calls_no_encoder():
    tree = ast.parse(_NODE.read_text(encoding='utf-8'))
    for name in ('_cloud_inference_tick_body', '_cloud_build_obs'):
        body = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
        called = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(body) if isinstance(n, (ast.Attribute, ast.Name))}
        assert not called & {'imencode', 'imdecode', 'cv2', 'fit_jpeg', 'fit_frame', 'upload_budget'}, name
