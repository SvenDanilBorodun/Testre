# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Where the recordings a model learned from begin, for the published model's meta.

A run that begins where the last one ended mostly fails: the model has never seen the arm there. So whoever starts a run needs
the pose the recordings began with. The trainer measures it on the dataset (``training_handler._prepare_statistics``) and LeRobot
carries it in the checkpoint among the dataset's statistics, so it comes in a file whose hash the API has checked, whichever way a
training ends, and nothing about it stands in the database.

Two keys, by joint name, in radians:
  * ``dataset_start``: the middle one of the episodes' first states; null for a joint in which they begin apart (``ONE_START_RAD``);
  * ``dataset_start_spread``: nine of ten episodes begin at most this far from it.
None of them: nobody knows (a model from before this).
"""

from __future__ import annotations

import json
import logging
import math
import struct

logger = logging.getLogger(__name__)

# == training_handler.START_MIDDLE, START_SPREAD (test_managed_training_lockstep.py)
MIDDLE, SPREAD = "episode_start_middle", "episode_start_spread"
# Runs that began with joint 1 turned by 0.3 rad succeeded as often as those that began like the recordings (76 of 100 each;
# docs/changelog/2026-12-27-where-a-run-has-to-begin.md).
ONE_START_RAD = 0.3
_NAME_MAX, _JOINTS_MAX = 64, 20     # dataset_preflight.MAX_JOINTS


def _numbers(data: bytes, statistic: str) -> dict:
    """``{joint: number}`` of a safetensors file's scalars named ``<statistic>.<joint>``."""
    begin = 8 + int.from_bytes(data[:8], "little")
    out = {}
    for name, about in json.loads(data[8:begin]).items():
        if name.startswith(statistic + ".") and about["dtype"] == "F32" and about["shape"] == []:
            out[name[len(statistic) + 1:]] = struct.unpack_from("<f", data, begin + about["data_offsets"][0])[0]
    return out


def of_statistics(path: str) -> dict:
    """The two keys from a checkpoint's normalizer file (``artifact_validation.PRE_STATE_FILE``), or ``{}``.

    A training host wrote the file, so whatever does not read as it should is a start nobody knows; the model is published all the same.
    What does read is still a stranger's word: whoever moves an arm there takes the arm's own joints and checks its limits.
    """
    with open(path, "rb") as file:          # at most 1 MiB: artifact_validation.SIZE_CAPS
        data = file.read()
    try:
        middle, spread = _numbers(data, MIDDLE), _numbers(data, SPREAD)
    except Exception as exc:  # noqa: BLE001 - a stranger's bytes
        logger.warning("a checkpoint's statistics are unreadable (%s): its model gets no start", type(exc).__name__)
        return {}
    if (not 0 < len(middle) <= _JOINTS_MAX or set(middle) != set(spread) or max(map(len, middle)) > _NAME_MAX
            or not all(map(math.isfinite, (*middle.values(), *spread.values())))):
        return {}
    spread = {joint: round(spread[joint], 4) for joint in middle}
    return {"dataset_start": {joint: round(value, 4) if spread[joint] <= ONE_START_RAD else None for joint, value in middle.items()},
            "dataset_start_spread": spread}
