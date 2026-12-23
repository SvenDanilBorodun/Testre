# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every path a recording opens, by the recorder's own writer and the installed ``datasets`` (spec C, C4-08a).

    python recorded_paths.py <server package's parent> <data root> <cache of datasets>

records two episodes, reopens the dataset as the recorder does after each episode, records a third and reads it, in a
process whose every ``open``, ``mkdir`` and ``rename`` is watched, and prints ``{"dataset": […], "cache": […]}``: the paths
below each of the two folders. What LeRobot and Arrow open in C is seen by the folders' own content at the end of each step.
"""

import json
import os
from pathlib import Path
import sys

# The events of ``sys.audit`` that carry a path; others carry code or data as bytes (an import's own).
OPENS = {"open", "os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.listdir", "os.scandir", "os.link", "shutil.move"}


def main() -> int:
    server, root, cache = (Path(path).resolve() for path in sys.argv[1:])
    os.environ.update(HF_DATASETS_CACHE=str(cache), HF_HOME=str(root.parent / "hf"), HF_HUB_OFFLINE="1")
    seen: set = set()

    def watch(event, given) -> None:
        for path in given if event in OPENS else ():
            if isinstance(path, (str, bytes, os.PathLike)):
                seen.add(os.path.abspath(os.fsdecode(path)))

    def look() -> None:
        for top in (root, cache):
            for folder, folders, files in os.walk(top):
                seen.update(os.path.join(folder, name) for name in folders + files)
    sys.addaudithook(watch)
    sys.path.insert(0, str(server))
    import numpy as np
    from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper

    size, joints = (48, 64, 3), 6
    features = {name: {"dtype": "float32", "shape": (joints,), "names": [f"joint{number}" for number in range(joints)]}
                for name in ("observation.state", "action")}
    features |= {f"observation.images.{role}": {"dtype": "video", "shape": size, "names": ["height", "width", "channels"]}
                 for role in ("scene", "gripper")}
    dataset = LeRobotDatasetWrapper.create("lena/omx", fps=30, root=root / "dataset", robot_type="v1_studio",
                                           features=features, use_videos=True)

    def episode(number: int) -> None:
        for frame in range(5):
            picture = np.full(size, (frame * 37 + number) % 200, dtype=np.uint8)
            dataset.add_frame({"observation.state": np.zeros(joints, "float32"), "action": np.ones(joints, "float32"),
                               "observation.images.scene": picture, "observation.images.gripper": picture, "task": "t"})
        dataset.save_episode()
        look()
    for number in range(3):
        episode(number)
        dataset.finalize()
        dataset = dataset.reopen()                  # the recorder's checkpoint after each episode
        look()
    assert dataset.num_episodes == 3
    dataset.finalize()
    print(json.dumps({name: sorted(path for path in seen if path.startswith(str(top) + os.sep))
                      for name, top in (("dataset", root / "dataset"), ("cache", cache))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
