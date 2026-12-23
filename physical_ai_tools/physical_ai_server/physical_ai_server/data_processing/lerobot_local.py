#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""LeRobot's dataset, which stays on this disk (2026-12-23).

When LeRobot does not find a file of a dataset, it takes that for „this dataset is not here“, asks the Hub for the same
name and downloads what it finds INTO the folder it was given. A student whose copy had lost one old file got the Hub's
older ``info.json`` over the newer one: the takes recorded since were gone, and the next was recorded over them.

Nothing of ours wants that way: our uploads and downloads are ``hub_sync``'s. So what LeRobot asks the Hub with is
replaced for the whole process, by the error that sent it there. Everything that opens a dataset takes LeRobot's classes
from here (``test_lerobot_never_asks_the_hub.py``).
"""

import errno
import sys

from lerobot.datasets import dataset_metadata, lerobot_dataset
from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata  # noqa: F401 — for those who open a dataset
from lerobot.datasets.dataset_reader import DatasetReader
from lerobot.datasets.lerobot_dataset import LeRobotDataset  # noqa: F401


def _stays_here(*_, **__):
    raise sys.exc_info()[1] or FileNotFoundError(errno.ENOENT, 'LeRobot wanted to download the dataset')


for _module in (dataset_metadata, lerobot_dataset):
    for _name in ('get_safe_version', 'snapshot_download'):
        getattr(_module, _name)                 # another LeRobot may ask by another name: then this must not pass
        setattr(_module, _name, _stays_here)

_try_load = DatasetReader.try_load


def _load_or_say_why(reader):
    """``DatasetReader.try_load``, whose „no“ sends LeRobot to the Hub without an error."""
    if _try_load(reader):
        return True
    reader.load_and_activate()                  # raises what is missing, if it is a file
    raise FileNotFoundError(errno.ENOENT, 'an episode has no rows or no video', str(reader.root))


DatasetReader.try_load = _load_or_say_why
