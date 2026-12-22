# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Probe of spikes S7 and S8 (spec B, B04): import the robot tier's third-party closure one module
at a time inside the stack interpreter and say, per module, whether it imported, how long it took
and — when it did not — which module was missing. Also: does PyAV offer libx264 for writing (the
recorder's ``vcodec='h264'``)? Prints ONE JSON line; exit 0 when every module imported.

    python stack_imports.py [--modules a,b,c]
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
import traceback

# The recorder, Daten and the cloud client (spec C, C4-01's closure). Order: the heavy roots first,
# so each later module's time is its own.
CLOSURE = (
    "numpy",
    "torch",
    "torchvision",
    "av",
    "pyarrow",
    "pyarrow.parquet",
    "pyarrow.compute",
    "cv2",
    "pupil_apriltags",
    "huggingface_hub",
    "aiohttp",
    "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.hazmat.primitives.asymmetric.ec",
    "lerobot.datasets.utils",
    "lerobot.datasets.video_utils",
    "lerobot.datasets.compute_stats",
    "lerobot.datasets.lerobot_dataset",
)
# The same closure on the LeRobot 0.6.1 stack (gate B-S7-061, spec C C5-00). "module:name" also
# requires the name: what C5-00's recorder and Daten import from LeRobot, under 0.6.1's paths. The
# packages 0.5.1 brought in by itself (psutil, serial) and the extras 0.6.1 moved out of its core
# (pandas, deepdiff) are listed, since no requirement declares all of them any more.
CLOSURE_061 = (
    "numpy",
    "torch",
    "torchvision",
    "av",
    "pyarrow",
    "pyarrow.parquet",
    "pyarrow.compute",
    "pandas",
    "cv2",
    "pupil_apriltags",
    "psutil",
    "serial",
    "serial.tools.list_ports",
    "tqdm",
    "deepdiff",
    "huggingface_hub",
    "huggingface_hub.utils._http:default_client_factory",
    "httpx",
    "aiohttp",
    "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.hazmat.primitives.asymmetric.ec",
    "cryptography.hazmat.primitives.kdf.hkdf",
    "lerobot.configs:RGBEncoderConfig",
    "lerobot.utils.constants:DEFAULT_FEATURES",
    "lerobot.common.control_utils:sanity_check_dataset_robot_compatibility",
    "lerobot.datasets.utils:create_lerobot_dataset_card",
    "lerobot.datasets.dataset_metadata:LeRobotDatasetMetadata",
    "lerobot.datasets.video_utils:decode_video_frames",
    "lerobot.datasets.compute_stats:aggregate_stats",
    "lerobot.datasets.lerobot_dataset:LeRobotDataset",
)
# What C4-01 leaves out of the lock; none may be imported on the closure's path.
EXCLUDED = ("rerun", "wandb", "pynput", "imageio_ffmpeg", "cmake", "torchcodec")


def probe(modules):
    rows, failed = [], []
    for name in modules:
        module, _, attr = name.partition(":")
        t = time.perf_counter()
        try:
            found = importlib.import_module(module)
            if attr:
                getattr(found, attr)
            rows.append({"module": name, "ok": True, "seconds": round(time.perf_counter() - t, 3)})
        except BaseException as exc:  # noqa: BLE001 - an import failure is the result
            missing = getattr(exc, "name", None) if isinstance(exc, ImportError) else None
            rows.append({"module": name, "ok": False, "seconds": round(time.perf_counter() - t, 3),
                         "error": f"{type(exc).__name__}: {exc}"[:500], "missing": missing,
                         "trace": traceback.format_exc()[-1200:]})
            failed.append(name)
    out = {"modules": rows, "failed": failed,
           "excluded_loaded": sorted(m for m in EXCLUDED if m in sys.modules)}
    try:
        import av
        codec = av.codec.Codec("libx264", "w")
        out["libx264"] = {"ok": True, "name": codec.name, "long_name": codec.long_name}
    except BaseException as exc:  # noqa: BLE001
        out["libx264"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    try:
        import av
        out["av_versions"] = {k: list(v) for k, v in av.library_versions.items()}
        out["h264_encoder"] = av.codec.Codec("h264", "w").name
    except BaseException as exc:  # noqa: BLE001
        out["h264_encoder"] = f"unavailable: {type(exc).__name__}"
    out["ok"] = not failed and out["libx264"]["ok"] and not out["excluded_loaded"]
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--modules", default=",".join(CLOSURE))
    a = p.parse_args()
    out = probe([m for m in a.modules.split(",") if m])
    print(json.dumps(out), flush=True)
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
