#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Writes and checks the V1 dataset the cross-version fence trains (spec C, C5-00; Rule §5).

``native/tests/fixtures/v1_dataset_061/`` is what the native recorder writes on the engine lock's LeRobot: two
cameras at 640 x 480, two episodes of 12 and 13 frames, the V1's joints, its timing column, the default encoder profile and
both stamps of a tower robot. It goes through the recorder's own class in the recorder's order: ``create()``, the stamps, an
episode, the checkpoint (``finalize()`` + ``reopen()``), the last episode, ``finalize()``.

* LeRobot 0.5.1, the cloud trainer's, trains it (``native/tests/fence/``);
* the cloud API's start checks accept it (``cloud_training_api/app/tests/test_native_recorder_dataset.py``).

``--check`` writes it again and compares ``meta/`` and ``data/`` value by value, key order included (floats to 1e-6:
numpy's sums differ in the last bits between CPUs; never the text, which LeRobot ends in CRLF on Windows), and each frame as LeRobot decodes
it to at most ``PICTURE_TOLERANCE`` grey levels of mean difference per channel, because x264 builds differ. The MP4
bytes are never compared.

Usage (on the native stack, from the repository root):
    python native/tests/tools/make_v1_dataset_fixture.py --write
    python native/tests/tools/make_v1_dataset_fixture.py --check
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

REPO = Path(__file__).resolve().parents[3]
FIXTURE = REPO / "native" / "tests" / "fixtures" / "v1_dataset_061"
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

sys.path.insert(0, reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))

REPO_ID = "edubotics-ci/v1-fixture"
FPS, H, W = 30, 480, 640
EPISODES = (12, 13)
CAMERAS = ("scene", "gripper")               # the profile's order, and the config's
# config/v1_studio_config.yaml's joint_order.
JOINTS = ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]
# The files scene_provenance.write_stamp and record_rule.write_stamp write, as bytes; write() has each module read its
# own.
STAMPS = {
    "meta/edubotics_scene_camera.json":
        b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":"8b7f72cb250c","platform":"windows"}',
    "meta/edubotics_record_rule.json": b'{"v":1,"record_rule":"grid"}',
}
PICTURE_TOLERANCE = 2.0


def picture(camera: int, frame: int):
    """A smooth background, a disc that walks and a level of blue of each frame's own: neighbours are 37 levels or
    more apart, so a frame that is off by one is far beyond PICTURE_TOLERANCE, and the file stays small."""
    import numpy as np
    y, x = np.mgrid[0:H, 0:W]
    image = np.stack([x * 255 // W, y * 255 // H, np.full((H, W), 40 + (37 * frame + 60 * camera) % 180)], axis=-1).astype(np.uint8)
    image[(x - 100 - 17 * frame) ** 2 + (y - 240 - 20 * camera) ** 2 < 45 ** 2] = (220, 60, 40)
    return image


def ages(frame: int) -> list:
    """A timing row: an arm at 100 readings a second, cameras a little slower than the frames."""
    row = [0.021 + frame / FPS, 0.001 * (frame * 7 % 10), 0.001 * (frame * 3 % 10)]
    for camera in range(len(CAMERAS)):
        row += [0.008 + 0.002 * ((frame + 5 * camera) % 12), 1.0 if frame % 11 == 6 + camera else 0.0]
    return row


def write(root: Path) -> None:
    import numpy as np
    from lerobot.utils.constants import DEFAULT_FEATURES
    from physical_ai_server import record_rule, scene_provenance
    from physical_ai_server.data_processing import frame_timing
    from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper

    features = dict(DEFAULT_FEATURES)
    for camera in CAMERAS:
        features[f"observation.images.{camera}"] = {
            "dtype": "video", "names": ["height", "width", "channels"], "shape": (H, W, 3)}
    for key in ("observation.state", "action"):
        features[key] = {"dtype": "float32", "names": JOINTS, "shape": (len(JOINTS),)}
    timing = frame_timing.names(CAMERAS)
    features[frame_timing.KEY] = {"dtype": "float32", "names": timing, "shape": (len(timing),)}
    dataset = LeRobotDatasetWrapper.create(repo_id=REPO_ID, fps=FPS, features=features, use_videos=True, root=str(root))
    for path, data in STAMPS.items():
        (root / path).write_bytes(data)
    assert scene_provenance.dataset_profile(root) == "tower_v1" and record_rule.dataset_rule(root) == "grid"
    first = 0
    for episode, length in enumerate(EPISODES):
        if episode:
            dataset.finalize()
            dataset = dataset.reopen()
        dataset.set_robot_type("v1_studio")
        for frame in range(first, first + length):
            state = np.array([0.3 * joint - 0.01 * frame for joint in range(len(JOINTS))], dtype=np.float32)
            dataset.add_frame({
                **{f"observation.images.{c}": picture(i, frame) for i, c in enumerate(CAMERAS)},
                "observation.state": state, "action": state - np.float32(0.01),
                frame_timing.KEY: np.array(ages(frame - first), dtype=np.float32), "task": "Lege den Würfel in die Schale."})
        dataset.save_episode()
        first += length
    dataset.finalize()


def frames(root: Path):
    """Every frame's pictures as LeRobot's loader hands them to a training: (camera, frame, HxWx3 in 0..255)."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    dataset = LeRobotDataset(REPO_ID, root=root, video_backend="pyav")
    for index in range(dataset.num_frames):
        item = dataset[index]
        for camera in CAMERAS:
            yield camera, index, item[f"observation.images.{camera}"].numpy().transpose(1, 2, 0) * 255.0


def _files(root: Path) -> list:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def _differs(a, b, where: str) -> list:
    """The places two JSON-like values differ, floats compared to 1e-6."""
    import math
    if isinstance(a, dict) and isinstance(b, dict) and list(a) == list(b):
        return [d for key in a for d in _differs(a[key], b[key], f"{where}.{key}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _differs(x, y, f"{where}[{i}]")]
    if isinstance(a, float) and isinstance(b, float) and math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6):
        return []
    return [] if type(a) is type(b) and a == b else [f"{where}: {a!r} is now {b!r}"]


def differences(committed: Path, written: Path) -> list:
    import numpy as np
    import pyarrow.parquet as pq

    if _files(committed) != _files(written):
        return [f"files: {_files(committed)} are now {_files(written)}"]
    found = []
    for path in _files(committed):
        old, new = committed / path, written / path
        if path.endswith(".json"):
            found += _differs(json.loads(old.read_text("utf-8")), json.loads(new.read_text("utf-8")), path)
        elif path.endswith(".parquet"):
            # Read as one file: a dataset path's `chunk-000` is no partition.
            tables = [pq.ParquetFile(p).read() for p in (old, new)]
            found += _differs([str(tables[0].schema.names), tables[0].to_pylist()],
                              [str(tables[1].schema.names), tables[1].to_pylist()], path)
    if not found:
        for (camera, index, old), (_, _, new) in zip(frames(committed), frames(written)):
            worst = float(np.abs(old - new).mean(axis=(0, 1)).max())
            if worst > PICTURE_TOLERANCE:
                found.append(f"{camera} frame {index}: {worst:.2f} levels off")
    return found


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    os.environ["HF_HUB_OFFLINE"] = "1"
    with tempfile.TemporaryDirectory(prefix="v1_dataset_") as folder:
        root = Path(folder) / "dataset"
        write(root)
        if args.write:
            shutil.rmtree(FIXTURE, ignore_errors=True)
            shutil.copytree(root, FIXTURE)
            print(json.dumps({"ok": True, "bytes": sum(p.stat().st_size for p in FIXTURE.rglob("*") if p.is_file())}))
            return 0
        found = differences(FIXTURE, root)
    print(json.dumps({"ok": not found, "differences": found[:20]}, ensure_ascii=False))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
