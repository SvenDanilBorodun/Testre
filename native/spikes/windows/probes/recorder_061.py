# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Probe of spike S7, gate B-S7-061 (spec C, C5-00): does LeRobot 0.6.1 record as the native
recorder would, in the 0.6.1 stack interpreter? LeRobot's public surface only, nothing of ours.

Three judgements, each its own field:

* ``requirements_ok``: every requirement an installed package declares (LeRobot's ``dataset`` extra
  included) is installed at a version it accepts, except the engine lock's named exclusions.
* ``recorder_ok``: two cameras at 30 fps with streaming encoding, the recorder profile passed as
  ``rgb_encoder``; one take discarded (``clear_episode_buffer``), then three episodes, each
  committed by ``finalize()`` and ``resume()`` as the recorder's per-episode checkpoint does (the
  profile passed again: 0.6.1's ``resume`` would otherwise encode AV1); the robot-compatibility
  check on the resume; loaded with ``LeRobotDataset`` and decoded with PyAV; no frame dropped, no
  encoder temp file left.
* ``profile_ok``: every MP4 was written by x264 with the profile, read from x264's own options SEI in
  its first access unit, and ``meta/info.json`` names the same settings.

Prints ONE JSON line; exit 0 only when all three held.

    python recorder_061.py --root <empty dir>
"""

from __future__ import annotations

import argparse
import glob
import json
import logging
import os
import re
import sys
import time
import traceback

FPS = 30
H, W = 480, 640
CAMERAS = ("observation.images.gripper", "observation.images.scene")
JOINTS = ["joint1", "joint2", "joint3", "joint4", "joint5", "gripper"]
REPO_ID = "spike/s7_recorder061"
EPISODES, FRAMES = 3, 100
DISCARDED_FRAMES = 45
# The discarded take's frames are counted from here, so a leaked one is another picture and state.
DISCARDED_BASE = 1000
# The recorder profile of spec C's C5-00 (the V1's h264, CRF 21, tune=psnr, preset=veryfast).
PROFILE = {"vcodec": "h264", "pix_fmt": "yuv420p", "g": 2, "crf": 21, "preset": "veryfast",
           "extra_options": {"tune": "psnr"}}
# What x264 writes about PROFILE into the options SEI. Measured with PyAV 15.1.0, one setting varied
# at a time: preset veryfast is the only preset with subme=2 (superfast 1, faster 4, medium 7); tune
# psnr gives psy=0 and adaptive quantisation at strength 0 (without it psy=1, aq=1:1.00); CRF and GOP
# are crf and keyint. LeRobot 0.5.1's hard-coded settings differ in crf, subme, ref, trellis,
# weightp, psy and aq.
SEI_EXPECTED = {"rc": "crf", "crf": "21.0", "keyint": "2", "me": "hex", "subme": "2", "ref": "1",
                "trellis": "0", "weightp": "1", "psy": "0", "aq": "1:0.00"}
# The video.* keys 0.6.1 writes into meta/info.json for each camera.
INFO_EXPECTED = {"video.codec": "h264", "video.pix_fmt": "yuv420p", "video.g": 2, "video.crf": 21,
                 "video.preset": "veryfast", "video.extra_options": {"tune": "psnr"}}
# The engine lock's `#! exclude` names (native/packaging/requirements-engine.in).
EXCLUDED_DISTS = {"rerun-sdk", "wandb", "cmake", "imageio-ffmpeg", "pynput", "evdev", "python-xlib",
                  "torchcodec"}
DROP_LOGGER = "lerobot.datasets.video_utils"


def _name(dist):
    return re.sub(r"[-_.]+", "-", dist).lower()


def requirements():
    """(unmet names, {"a -> b": (specifier, installed)}) over the installed set."""
    from importlib import metadata

    from packaging.markers import default_environment
    from packaging.requirements import Requirement

    dists = {_name(d.metadata["Name"]): d for d in metadata.distributions()}
    unmet, wrong, seen = set(), {}, set()
    pending = [(name, "") for name in dists] + [("lerobot", "dataset")]
    while pending:
        name, extra = pending.pop()
        if (name, extra) in seen:
            continue
        seen.add((name, extra))
        env = dict(default_environment(), extra=extra)
        for line in dists[name].requires or []:
            req = Requirement(line)
            if req.marker is not None and not req.marker.evaluate(env):
                continue
            if req.marker is None and extra:
                continue                    # an unconditional requirement was judged with extra ""
            target = _name(req.name)
            if target not in dists:
                unmet.add(target)
                continue
            if not req.specifier.contains(dists[target].version, prereleases=True):
                wrong[f"{name} -> {target}"] = (str(req.specifier), dists[target].version)
            pending.extend((target, e) for e in req.extras)
    return sorted(unmet), wrong


def picture(cam_index, frame):
    import numpy as np
    img = np.zeros((H, W, 3), dtype=np.uint8)
    # Neighbouring frames differ by 37 levels or more, so a shifted frame shows at any CRF (at a step
    # of 5, CRF 30 already decodes a flat frame nearer to its neighbour than to itself).
    img[:, :, cam_index] = 40 + (frame * 37) % 200
    bar = (frame * 7) % (W - 40)
    img[200:280, bar:bar + 40, :] = 255                      # a white block that walks across
    return img


class _Drops(logging.Handler):
    """LeRobot reports a frame it dropped only as this warning (the recorder's drop watch reads it)."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        text = record.getMessage()
        if "Encoder queue full" in text or "dropped frame" in text:
            self.messages.append(text[:200])


def record(root):
    """A discarded take, then EPISODES episodes with finalize + resume between them."""
    from types import SimpleNamespace

    import numpy as np
    from lerobot.common.control_utils import sanity_check_dataset_robot_compatibility
    from lerobot.configs import RGBEncoderConfig
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from lerobot.utils.constants import DEFAULT_FEATURES

    features = dict(DEFAULT_FEATURES)
    for cam in CAMERAS:
        features[cam] = {"dtype": "video", "shape": (H, W, 3), "names": ["height", "width", "channels"]}
    for key in ("observation.state", "action"):
        features[key] = {"dtype": "float32", "shape": (len(JOINTS),), "names": JOINTS}
    write = {"rgb_encoder": RGBEncoderConfig(**PROFILE), "streaming_encoding": True}

    def take(dataset, base, count):
        start = time.monotonic()
        for n in range(count):
            f = base + n
            frame = {cam: picture(i, f) for i, cam in enumerate(CAMERAS)}
            frame["observation.state"] = np.full(len(JOINTS), f, dtype=np.float32)
            frame["action"] = np.full(len(JOINTS), f + 0.5, dtype=np.float32)
            frame["task"] = "spike"
            dataset.add_frame(frame)
            time.sleep(max(0.0, start + (n + 1) / FPS - time.monotonic()))   # the recorder's pace

    ds = LeRobotDataset.create(repo_id=REPO_ID, fps=FPS, root=root, robot_type="v1_studio",
                               features=features, use_videos=True, **write)
    take(ds, DISCARDED_BASE, DISCARDED_FRAMES)
    ds.clear_episode_buffer()
    for episode in range(EPISODES):
        if episode:
            ds.finalize()
            ds = LeRobotDataset.resume(REPO_ID, root=root, **write)
            sanity_check_dataset_robot_compatibility(ds, SimpleNamespace(robot_type="v1_studio"), FPS, features)
        take(ds, episode * FRAMES, FRAMES)
        ds.save_episode(parallel_encoding=False)
    ds.finalize()


def load_and_decode(root):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    loaded = LeRobotDataset(REPO_ID, root=root, video_backend="pyav")
    total = EPISODES * FRAMES
    checks = []
    for f in (0, FRAMES - 1, FRAMES, total // 2, 2 * FRAMES, total - 1):
        item = loaded[f]
        state = float(item["observation.state"][0])
        for i, cam in enumerate(CAMERAS):
            got = item[cam].numpy()                           # float CHW in [0, 1]

            def err_to(g):
                want = picture(i, g).astype("float32").transpose(2, 0, 1) / 255.0
                return float(abs(got - want).mean())

            err = err_to(f)
            neighbours = [err_to(g) for g in (f - 1, f + 1) if 0 <= g < total]
            checks.append({"frame": f, "camera": cam, "shape": list(got.shape), "mean_abs_err": round(err, 4),
                           "closest_is_self": all(err < e for e in neighbours), "state": state})
    return {"frames": loaded.num_frames, "episodes": loaded.num_episodes}, checks


def x264_options(path):
    """(frames, codec, pix_fmt, x264 version, {option: value}) of one MP4; the last two None without
    x264's SEI in the first access unit."""
    import av

    with av.open(path) as container:
        stream = container.streams.video[0]
        codec, pix_fmt = stream.codec_context.name, stream.codec_context.pix_fmt
        packets = [bytes(p) for p in container.demux(stream) if p.size]
    first = packets[0] if packets else b""
    at = first.find(b"x264 - core")
    if at < 0:
        return len(packets), codec, pix_fmt, None, None
    text = first[at:first.index(b"\x00", at)].decode("ascii", "replace")
    head, _, options = text.partition("options: ")
    core = head.split(" - ")[1] if " - " in head else head
    return len(packets), codec, pix_fmt, core, dict(kv.split("=", 1) for kv in options.split() if "=" in kv)


def profile(root):
    """Every MP4's x264 settings against SEI_EXPECTED, and info.json against INFO_EXPECTED."""
    files, ok = [], True
    paths = sorted(glob.glob(os.path.join(glob.escape(root), "videos", "**", "*.mp4"), recursive=True))
    for path in paths:
        frames, codec, pix_fmt, core, options = x264_options(path)
        seen = {k: (options or {}).get(k) for k in SEI_EXPECTED}
        good = codec == "h264" and pix_fmt == "yuv420p" and core is not None and seen == SEI_EXPECTED
        ok = ok and good
        files.append({"file": os.path.relpath(path, root).replace(os.sep, "/"), "frames": frames, "codec": codec,
                      "pix_fmt": pix_fmt, "x264": core, "options": seen, "ok": good})
    with open(os.path.join(root, "meta", "info.json"), encoding="utf-8") as fh:
        features = json.load(fh)["features"]
    info = {cam: {k: features[cam].get("info", {}).get(k) for k in INFO_EXPECTED} for cam in CAMERAS}
    ok = ok and all(info[cam] == INFO_EXPECTED for cam in CAMERAS)
    return ok and bool(files), files, info


def run(root, out):
    """Fill ``out`` as it goes: a step that raises leaves the judgements made before it."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    unmet, wrong = requirements()
    out["unmet"], out["wrong_versions"] = unmet, wrong
    out["requirements_ok"] = set(unmet) <= EXCLUDED_DISTS and not wrong

    t = time.monotonic()
    import lerobot
    from lerobot.utils.import_utils import get_safe_default_video_backend
    out["lerobot"] = lerobot.__version__
    out["default_video_backend"] = get_safe_default_video_backend()
    drops = _Drops()
    logging.getLogger(DROP_LOGGER).addHandler(drops)
    record(root)
    out["steps"]["record_s"] = round(time.monotonic() - t, 3)

    # The files first: a wrong one is then named even when LeRobot cannot load the dataset.
    out["profile_ok"], out["files"], out["info"] = profile(root)

    t = time.monotonic()
    out["loaded"], out["decoded"] = load_and_decode(root)
    out["steps"]["load_decode_s"] = round(time.monotonic() - t, 3)
    out["dropped"] = drops.messages
    out["strays"] = [os.path.relpath(p, root) for p in
                     glob.glob(os.path.join(glob.escape(root), "**", "*_streaming.mp4"), recursive=True)]
    per_camera = {cam: [f["frames"] for f in out["files"] if f"/{cam}/" in f["file"]] for cam in CAMERAS}
    out["recorder_ok"] = (
        out["loaded"] == {"frames": EPISODES * FRAMES, "episodes": EPISODES}
        and all(sum(n) == EPISODES * FRAMES for n in per_camera.values())
        and all(c["shape"] == [3, H, W] and c["mean_abs_err"] < 0.03 and c["closest_is_self"]
                and c["state"] == float(c["frame"]) for c in out["decoded"])
        and not out["dropped"] and not out["strays"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    a = p.parse_args()
    out = {"requirements_ok": False, "recorder_ok": False, "profile_ok": False, "steps": {}}
    try:
        run(a.root, out)
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        out["error"] = f"{type(exc).__name__}: {exc}"[:500]
        out["trace"] = traceback.format_exc()[-3000:]
    out["ok"] = bool(out["requirements_ok"] and out["recorder_ok"] and out["profile_ok"])
    print(json.dumps(out), flush=True)
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
