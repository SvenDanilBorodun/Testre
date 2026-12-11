# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Probe of spikes S7 and S8 (spec B, B04): LeRobot 0.5.1's own writer, loader and decoder, nothing
of ours — run inside the stack interpreter.

A two-camera dataset (640 x 480, the recorder's defaults: ``vcodec='h264'`` = libx264,
``streaming_encoding=True``) is created, 300 frames are added with a frame counter burnt into both
pictures and the state, the episode is saved, the dataset finalized, loaded again with
``LeRobotDataset`` and three frames of each camera decoded at the train-time timestamps with PyAV
(the server images' decoder; LeRobot's own default is recorded too). Prints ONE
JSON line; exit 0 only when every step held.

    python writer_smoke.py --root <empty dir> [--frames 300]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

FPS = 30
H, W = 480, 640
CAMERAS = ("observation.images.gripper", "observation.images.scene")


def picture(cam_index, frame):
    import numpy as np
    img = np.zeros((H, W, 3), dtype=np.uint8)
    img[:, :, cam_index] = 40 + (frame * 5) % 200          # a level that moves every frame
    bar = (frame * 7) % (W - 40)
    img[200:280, bar:bar + 40, :] = 255                      # a white block that walks across
    return img


def run(root, frames):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    out = {"frames": frames, "steps": {}}
    t = time.monotonic()
    import numpy as np
    import av
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    out["steps"]["import_s"] = round(time.monotonic() - t, 3)
    out["av"] = {k: list(v) for k, v in av.library_versions.items()}

    features = {cam: {"dtype": "video", "shape": (H, W, 3), "names": ["height", "width", "channels"]}
                for cam in CAMERAS}
    names = [f"joint{i}" for i in range(1, 6)] + ["gripper"]
    features["observation.state"] = {"dtype": "float32", "shape": (6,), "names": names}
    features["action"] = {"dtype": "float32", "shape": (6,), "names": names}

    t = time.monotonic()
    ds = LeRobotDataset.create(repo_id="spike/s7_writer", fps=FPS, root=root, robot_type="v1_studio",
                               features=features, use_videos=True, vcodec="h264", streaming_encoding=True)
    for f in range(frames):
        frame = {cam: picture(i, f) for i, cam in enumerate(CAMERAS)}
        frame["observation.state"] = np.full(6, f, dtype=np.float32)
        frame["action"] = np.full(6, f + 0.5, dtype=np.float32)
        frame["task"] = "spike"
        ds.add_frame(frame)
    out["steps"]["add_s"] = round(time.monotonic() - t, 3)
    t = time.monotonic()
    ds.save_episode()
    out["steps"]["save_s"] = round(time.monotonic() - t, 3)
    t = time.monotonic()
    ds.finalize()
    out["steps"]["finalize_s"] = round(time.monotonic() - t, 3)

    t = time.monotonic()
    try:
        from lerobot.datasets.video_utils import get_safe_default_codec
        out["default_video_backend"] = get_safe_default_codec()
    except Exception as exc:  # noqa: BLE001 - recorded, the decode below names pyav itself
        out["default_video_backend"] = f"unknown ({type(exc).__name__})"
    # The server images decode with PyAV (no torchcodec in any server image, CLAUDE.md Rule §5).
    loaded = LeRobotDataset("spike/s7_writer", root=root, video_backend="pyav")
    out["loaded"] = {"frames": loaded.num_frames, "episodes": loaded.num_episodes}
    checks = []
    for f in (0, frames // 2, frames - 1):
        item = loaded[f]
        state = float(item["observation.state"][0])
        for i, cam in enumerate(CAMERAS):
            got = item[cam].numpy()                           # float CHW in [0, 1]

            def err_to(g):
                want = picture(i, g).astype("float32").transpose(2, 0, 1) / 255.0
                return float(abs(got - want).mean())

            err = err_to(f)
            # the decoded picture is THIS frame's, not a neighbour's (a one-frame shift is caught)
            neighbours = [err_to(g) for g in (f - 1, f + 1) if 0 <= g < frames]
            checks.append({"frame": f, "camera": cam, "shape": list(got.shape), "mean_abs_err": round(err, 4),
                           "closest_is_self": all(err < e for e in neighbours), "state": state})
    out["steps"]["load_decode_s"] = round(time.monotonic() - t, 3)
    out["decoded"] = checks
    ok = (out["loaded"] == {"frames": frames, "episodes": 1}
          and all(c["shape"] == [3, H, W] and c["mean_abs_err"] < 0.03 and c["closest_is_self"] for c in checks)
          and all(c["state"] == float(c["frame"]) for c in checks))
    out["ok"] = ok
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--frames", type=int, default=300)
    a = p.parse_args()
    try:
        out = run(a.root, a.frames)
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        out = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
               "trace": traceback.format_exc()[-3000:]}
    print(json.dumps(out), flush=True)
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
