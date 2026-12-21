#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""W-G1: what the tower camera's outside frame costs per frame on THIS machine (for RG-6's CPU budget of the node).

Stage 2 is INTER_LINEAR since the owner's decision Q1 of 2026-12-21 (the 2.41.14 window research); W-G1 measures the
derivation's cost for RG-6 and no longer picks stage 2. ``area`` is kept as the one alternative's row.

Self-contained on purpose (the standard library, numpy and cv2; it does NOT import scene_split), so it runs in the
arm container of an Orange Pi that still carries 2.41.12, and with the Python of a school PC. It measures, on N frames
of a 1920x1080 JPEG (the self-test frame at q 90, or a real camera JPEG given with --jpeg):

* ``old``         2.41.12's derivation: half-size decode + the 1280x960 window's crop (no resize);
* ``stage1``      the half-size decode alone (960x540, ``IMREAD_REDUCED_COLOR_2`` | ``IMREAD_IGNORE_ORIENTATION``);
* ``linear``      2.41.14 as shipped, stage 2 INTER_LINEAR: half-size decode + crop 720x540 at (150, 0) + resize to
                  640x480;
* ``area``        the same with stage 2 INTER_AREA (the alternative, about 9 times the stage-2 CPU);
* ``encode``      the outside frame's JPEG encode at --quality (95 on the Pi, 80 on Windows);

with OpenCV's default thread count (what scene_camera_node.py runs with) and with one thread. Per-frame CPU is the
process time of a batch over its frames (every OpenCV thread counted); ``core_pct_at_30fps`` is that times 30, in %.

Usage (the owner; exact steps in docs/plans/2026-12-13-tower-two-tags/impl_2_41_13/W-G1-BENCHMARK.md):
    python3 bench_scene_split.py [--frames 600] [--quality 95] [--jpeg camera_frame.jpg] [--json out.json]
"""

import argparse
import json
import math
import platform
import statistics
import sys
import time

import cv2
import numpy as np

CAPTURE_W, CAPTURE_H = 1920, 1080
OLD_WINDOW = (320, 60, 1280, 960)              # 2.41.12
CROP_X0, CROP_W, CROP_H = 150, 720, 540       # 2.41.14: the 1440x1080 window at (300, 0) in the half-size image
OUT_W, OUT_H = 640, 480
# scene_split.outside_from_jpeg's stage-1 flags: the half-size decode, an EXIF orientation ignored (2.41.14).
HALF_DECODE = cv2.IMREAD_REDUCED_COLOR_2 | cv2.IMREAD_IGNORE_ORIENTATION


def selftest_frame():
    """scene_split._selftest_frame's closed formula (1080x1920x3, every value inside 12..244)."""
    x = np.arange(CAPTURE_W, dtype=np.float64)[None, :]
    y = np.arange(CAPTURE_H, dtype=np.float64)[:, None]
    diagonal = 20.0 * np.sin(2.0 * np.pi * (x + y) / 29.0)
    frame = np.empty((CAPTURE_H, CAPTURE_W, 3), np.uint8)
    for c in range(3):
        value = (128.0 + 52.0 * np.sin(2.0 * np.pi * x / 61.0 + 0.7 * c)
                 + 44.0 * np.sin(2.0 * np.pi * y / 47.0 + 1.3 * c) + diagonal)
        frame[:, :, c] = np.clip(np.rint(value), 0, 255)
    return frame


def old(data):
    half = cv2.imdecode(np.frombuffer(data, np.uint8), HALF_DECODE)
    x0, y0, w, h = (v // 2 for v in OLD_WINDOW)
    return np.ascontiguousarray(half[y0:y0 + h, x0:x0 + w])


def stage1(data):
    return cv2.imdecode(np.frombuffer(data, np.uint8), HALF_DECODE)


def two_stage(interp):
    def run(data):
        half = cv2.imdecode(np.frombuffer(data, np.uint8), HALF_DECODE)
        crop = np.ascontiguousarray(half[0:CROP_H, CROP_X0:CROP_X0 + CROP_W])
        return cv2.resize(crop, (OUT_W, OUT_H), interpolation=interp)
    return run


def measure(fn, arg, frames, batch=50):
    """Per-frame wall times (ms) and per-frame CPU (ms) from batches of ``batch`` frames."""
    fn(arg)                                       # warm the code path and the allocator
    walls, cpus = [], []
    done = 0
    while done < frames:
        n = min(batch, frames - done)
        c0 = time.process_time()
        for _ in range(n):
            t0 = time.perf_counter()
            fn(arg)
            walls.append((time.perf_counter() - t0) * 1e3)
        cpus.append((time.process_time() - c0) * 1e3 / n)
        done += n
    walls.sort()
    p99 = walls[min(len(walls) - 1, int(math.ceil(0.99 * len(walls))) - 1)]
    cpu = statistics.median(cpus)
    return {'wall_median_ms': round(statistics.median(walls), 3), 'wall_p99_ms': round(p99, 3),
            'cpu_per_frame_ms': round(cpu, 3), 'core_pct_at_30fps': round(cpu * 30 / 10.0, 2)}


def main(argv=None):
    ap = argparse.ArgumentParser(description='W-G1: the outside frame\'s cost per frame')
    ap.add_argument('--frames', type=int, default=600)
    ap.add_argument('--quality', type=int, default=95, help='the outside JPEG quality (Pi 95, Windows 80)')
    ap.add_argument('--jpeg', help='a real 1920x1080 camera JPEG instead of the self-test frame at q 90')
    ap.add_argument('--json', help='also write the result here')
    args = ap.parse_args(argv)
    if args.jpeg:
        with open(args.jpeg, 'rb') as fh:
            data = fh.read()
        source = args.jpeg
    else:
        ok, enc = cv2.imencode('.jpg', selftest_frame(), [cv2.IMWRITE_JPEG_QUALITY, 90])
        assert ok
        data = enc.tobytes()
        source = 'selftest frame, q 90'
    half = stage1(data)
    if half is None or half.shape != (CAPTURE_H // 2, CAPTURE_W // 2, 3):
        sys.exit(f'not a 1920x1080 JPEG: half-size decode {None if half is None else half.shape}')
    outside = two_stage(cv2.INTER_LINEAR)(data)
    result = {'cv2': cv2.__version__, 'numpy': np.__version__, 'python': sys.version.split()[0],
              'machine': platform.machine(), 'platform': platform.platform(), 'frames': args.frames,
              'source': source, 'jpeg_bytes': len(data), 'quality': args.quality, 'runs': {}}
    default_threads = cv2.getNumThreads()
    for threads in (default_threads, 1):
        cv2.setNumThreads(threads)
        # named by the REQUEST: some builds (macOS's GCD backend) report and use their default whatever is set,
        # so the count OpenCV reports afterwards is recorded beside the rows instead of naming them
        key = 'threads_default' if threads == default_threads else f'threads_{threads}'
        run = {'opencv_threads_reported': cv2.getNumThreads()}
        for name, fn, arg in (('old', old, data), ('stage1', stage1, data),
                              ('area', two_stage(cv2.INTER_AREA), data),
                              ('linear', two_stage(cv2.INTER_LINEAR), data),
                              ('encode', lambda img: cv2.imencode('.jpg', img,
                                                                 [cv2.IMWRITE_JPEG_QUALITY, args.quality]),
                               outside)):
            run[name] = measure(fn, arg, args.frames)
        for variant in ('area', 'linear'):
            run[f'added_by_{variant}_core_pct_at_30fps'] = round(
                run[variant]['core_pct_at_30fps'] - run['old']['core_pct_at_30fps'], 2)
        result['runs'][key] = run
    cv2.setNumThreads(default_threads)
    text = json.dumps(result, indent=1)
    print(text)
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as fh:
            fh.write(text + '\n')


if __name__ == '__main__':
    main()
