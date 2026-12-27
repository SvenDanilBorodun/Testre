# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The timing column goes through every edit of the Daten tab (spec C, C5-01 acceptance 11): a V1's dataset is split, loses an
episode and is put together again by the product's own editor and LeRobot, and each frame keeps its action, its picture's episode and
its own times. And a policy is given what it was given before there was a column."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import make_v1_dataset_fixture as fixture  # noqa: E402

pytestmark = pytest.mark.stack


@pytest.fixture(params=[
    pytest.param("images", marks=pytest.mark.skipif(os.name == "nt", reason="the images' layout is Linux' and never on Windows")),
    "generations"])
def editor(request, monkeypatch):
    """The product's editor, in the images' layout of a dataset and in the one the app has on Windows."""
    sys.path.insert(0, fixture.reference_paths.abspath(fixture.reference_paths.SERVER_PACKAGE_PARENT))
    import bridge_rig  # noqa: F401  (the shim first)
    from physical_ai_server.data_processing import data_editor_v3
    from physical_ai_server.utils import platform_compat

    monkeypatch.setattr(platform_compat, "DATASET_GENERATIONS", request.param == "generations")
    return data_editor_v3


@pytest.fixture
def dataset(editor, tmp_path):
    return a_copy(tmp_path.resolve() / "anna" / "v1_studio_wuerfel")


def a_copy(root: Path) -> Path:
    from physical_ai_server.data_processing import dataset_paths, hub_sync

    shutil.copytree(fixture.FIXTURE, dataset_paths.live_dir(root))
    hub_sync.recover(root)                               # with generations it writes the pointer
    return root


def frames(root: Path) -> list:
    """Every episode as LeRobot reads it: ``(action, state, timing)`` of its frames. Its pictures are decoded as well."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from physical_ai_server.data_processing import dataset_paths

    data = LeRobotDataset("anna/v1", root=dataset_paths.live_dir(root), video_backend="pyav")
    found: dict = {}
    for row in (data[n] for n in range(data.num_frames)):
        assert row["observation.images.scene"].shape == row["observation.images.gripper"].shape == (3, 480, 640)
        found.setdefault(int(row["episode_index"]), []).append(
            np.concatenate([row[key].numpy() for key in ("action", "observation.state", "edubotics.timing")]))
    return [np.stack(found[episode]) for episode in sorted(found)]


def same(ours: list, theirs: list) -> bool:
    return len(ours) == len(theirs) and all(np.array_equal(a, b) for a, b in zip(ours, theirs))


def test_a_deletion_a_split_and_a_merge_keep_every_frame_s_times(editor, dataset):
    first, second = whole = frames(dataset)
    assert first.shape[1] == second.shape[1] == 6 + 6 + 7 and np.unique(first[:, 12]).size == len(first), "each frame has its own instant"
    other, both, one = (dataset.parent / f"v1_studio_{name}" for name in ("halb", "beide", "eine"))
    a_copy(one)
    editor.delete_episodes_v3(one, [0])
    assert same(frames(one), [second])
    editor.split_episodes_v3(dataset, [1], other)
    assert same(frames(dataset), [first]) and same(frames(other), [second])
    editor.merge_datasets_v3([dataset, other], both)
    assert same(frames(both), whole)


def test_a_split_that_dies_is_settled_with_every_frame_s_times(editor, dataset, tmp_path, monkeypatch):
    """The PC goes off before each change of the split on the disk; the next Start settles it (``DataManager._settle_edit``). Then
    each take is there once, with its frames' own times, and the one that was recorded with „Privat" is still known as that. Each
    dead folder is put back in the dataset's own place first: a split's journal names whole paths."""
    from physical_ai_server.data_processing import dataset_sync

    first, second = frames(dataset)
    dataset_sync.update_record(dataset, dataset_sync.folder_id(dataset), private_here={"takes": [1]})
    shown_by, deaths = dataset.parent, []

    def dies_before(change):
        def changes(*given, **more):
            deaths.append(Path(shutil.copytree(shown_by, tmp_path / f"dead {len(deaths)}" / "anna", symlinks=True)))
            return change(*given, **more)
        return changes
    with monkeypatch.context() as patched:
        for name in ("rename", "replace"):
            patched.setattr(os, name, dies_before(getattr(os, name)))
        editor.split_episodes_v3(dataset, [1], shown_by / "v1_studio_halb")
    assert len(deaths) >= 4, "it changes the disk more than once"
    outcomes = set()
    for dead in [None, *deaths]:                          # the one that did not die is there already
        if dead is not None:
            shutil.rmtree(shown_by)
            shutil.move(dead, shown_by)
        editor.settle_edit(dataset)
        takes = [(name, number, take) for name in dataset_sync.listed_names(shown_by) for number, take in enumerate(frames(shown_by / name))]
        assert sorted(np.array_equal(take, second) for _, _, take in takes) == [False, True], (dead, [take[:2] for take in takes])
        for name, number, take in takes:
            assert np.array_equal(take, second) or np.array_equal(take, first)
            private = dataset_sync.private_takes(dataset_sync.record_that_counts(shown_by / name), [number])
            assert bool(private) is np.array_equal(take, second), (dead, name, number)
        outcomes.add(tuple(sorted({name for name, _, _ in takes})))
    assert outcomes == {("v1_studio_wuerfel",), ("v1_studio_halb", "v1_studio_wuerfel")}, "undone before a point, finished after it"


def test_a_policy_is_given_what_it_was_given_before(dataset):
    from lerobot.datasets.lerobot_dataset import LeRobotDatasetMetadata
    from lerobot.utils.feature_utils import dataset_to_policy_features
    from physical_ai_server.data_processing import dataset_paths

    features = LeRobotDatasetMetadata("anna/v1", root=dataset_paths.live_dir(dataset)).features
    assert "edubotics.timing" in features
    assert sorted(dataset_to_policy_features(features)) == ["action", "observation.images.gripper", "observation.images.scene",
                                                           "observation.state"]
