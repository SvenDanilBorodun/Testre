# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a lesson has on the disk, opened by LeRobot itself as a training opens it (spec C, C4-12b). A process of its own: the one that
asks has the arm's board in it, and LeRobot's import would hold that up.

    python lesson_takes.py <the folder with the datasets>

One JSON line: ``{"<account>/<name>": [{"frames": …, "task": …, "numbers": …, "state": [lowest, highest], "action": […]}, …]}``, an entry for
each take: the numbers in twenty of its pictures (``kit_camera``), and how far joint 1 was turned and was told to turn."""

from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_camera  # noqa: E402  (today's server package on the path)

CAMERA = "observation.images.scene"


def number_in(picture) -> int:
    """Of a recorded picture, the 1080p one's window for the recording."""
    from physical_ai_server.workflow.scene_fixture import OUTSIDE

    grey = (picture.mean(dim=0) * 255).numpy()
    x, y = kit_camera.CORNER_PX
    middle, shrinks = kit_camera.SQUARE_PX / 2, OUTSIDE["width"] / OUTSIDE["window_w"]
    return sum(1 << bit for bit in range(kit_camera.BITS)
               if grey[round((y + middle) * shrinks), round((x + middle + bit * kit_camera.SQUARE_PX - OUTSIDE["window_x0"]) * shrinks)] > 127)


def takes_of(root: Path) -> list:
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    from physical_ai_server.data_processing import dataset_paths

    dataset = LeRobotDataset(f"{root.parent.name}/{root.name}", root=dataset_paths.live_dir(root), video_backend="pyav")
    found = []
    for episode in range(dataset.num_episodes):
        begins, ends = (int(dataset.meta.episodes[episode][name]) for name in ("dataset_from_index", "dataset_to_index"))
        frames = [dataset[at] for at in (begins + (ends - 1 - begins) * k // 19 for k in range(20))]
        found.append({"frames": ends - begins, "task": frames[0]["task"], "numbers": [number_in(frame[CAMERA]) for frame in frames],
                      **{name: [min(turned), max(turned)] for name, turned in (
                          ("state", [float(frame["observation.state"][0]) for frame in frames]),
                          ("action", [float(frame["action"][0]) for frame in frames]))}})
    return found


if __name__ == "__main__":
    datasets = sorted(path for path in Path(sys.argv[1]).glob("*/*") if path.is_dir())
    print(json.dumps({f"{path.parent.name}/{path.name}": takes_of(path) for path in datasets}))
