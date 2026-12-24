#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""LeRobot takes a file it does not find for „this dataset is not here“, asks the Hub for the same name and downloads the
older copy into the folder: the takes recorded since were gone (2026-12-23, ``data_processing/lerobot_local.py``)."""

import pytest

pytest.importorskip('lerobot')

from lerobot.datasets import dataset_metadata, lerobot_dataset  # noqa: E402
from physical_ai_server.data_processing.lerobot_dataset_wrapper import LeRobotDatasetWrapper  # noqa: E402
from test_v3_surgery_layout import build_real_dataset  # noqa: E402

ID = 'lena-schmidt/omx_f_a'


def test_each_of_the_two_things_lerobot_asks_the_hub_with_is_closed():
    for module in (dataset_metadata, lerobot_dataset):
        for name in ('get_safe_version', 'snapshot_download'):
            with pytest.raises(FileNotFoundError):
                getattr(module, name)(ID)


@pytest.mark.parametrize('lost', ['meta/info.json', 'meta/tasks.parquet', 'data/chunk-000/file-000.parquet',
                                  'videos/observation.images.scene/chunk-000/file-000.mp4'])
def test_a_lost_file_is_what_the_start_says_and_nothing_changes(tmp_path, lost):
    root = tmp_path / 'omx_f_a'
    build_real_dataset(root, sessions=((12, 13), (12,)))
    (root / lost).unlink()
    before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
    with pytest.raises(FileNotFoundError):
        LeRobotDatasetWrapper(ID, root=str(root))
    assert {p: p.read_bytes() for p in root.rglob('*') if p.is_file()} == before
