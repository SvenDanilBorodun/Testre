# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The committed V1 dataset is what today's native recorder writes (spec C, C5-00 acceptance 5).

The fence proves that LeRobot 0.5.1 trains ``fixtures/v1_dataset_061``; that says something about the recorder only
while the fixture is the recorder's own output. ``stack``: the recorder on the engine lock's LeRobot writes it again.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import make_v1_dataset_fixture as fixture  # noqa: E402


@pytest.fixture(scope="module")
def written(tmp_path_factory):
    root = tmp_path_factory.mktemp("v1") / "dataset"
    fixture.write(root)
    return root


@pytest.mark.stack
def test_the_recorder_writes_the_committed_dataset(written):
    assert fixture.differences(fixture.FIXTURE, written) == []


@pytest.mark.stack
def test_the_fixture_is_small_and_x264_wrote_it_with_the_profile():
    sys.path.insert(0, str(Path(fixture.reference_paths.abspath(fixture.reference_paths.SERVER_PACKAGE_PARENT)) / "test"))
    import x264_options

    assert sum(p.stat().st_size for p in fixture.FIXTURE.rglob("*") if p.is_file()) < 2_000_000
    videos = x264_options.of_every_video(fixture.FIXTURE)
    assert len(videos) == 4 and all(v == x264_options.PSNR_VERYFAST_CRF21 for v in videos.values()), videos


@pytest.mark.stack
def test_the_fence_trains_the_columns_a_v1_s_recorder_makes(monkeypatch):
    """The product's ``DataManager`` decides them, for the V1's own config and cameras; the fixture's tool wrote a list by hand."""
    import types

    import numpy as np

    sys.path.insert(0, str(Path(fixture.reference_paths.abspath(fixture.reference_paths.SERVER_PACKAGE_PARENT))))
    import bridge_rig  # noqa: F401  (the shim first: data_manager imports the message packages)
    from physical_ai_server import robot_profiles
    from physical_ai_server.data_processing.data_manager import DataManager

    assert list(fixture.CAMERAS) == list(robot_profiles.resolve("v1_studio").camera_roles)
    assert fixture.JOINTS == list(robot_profiles.resolve("v1_studio").joint_names)
    recorder = types.SimpleNamespace(_timing_cameras=list(fixture.CAMERAS))
    pictures = {camera: np.zeros((fixture.H, fixture.W, 3), dtype=np.uint8) for camera in fixture.CAMERAS}
    made = DataManager._dataset_features(recorder, pictures, fixture.JOINTS)
    committed = json.loads((fixture.FIXTURE / "meta" / "info.json").read_text(encoding="utf-8"))["features"]
    keys = ("dtype", "shape", "names")
    assert {name: [list(f[k]) if k != "dtype" else f[k] for k in keys] if f["names"] else f["dtype"] for name, f in made.items()} \
        == {name: [f[k] for k in keys] if f["names"] else f["dtype"] for name, f in committed.items()}


def _another_age(root):
    stats = json.loads((root / "meta" / "stats.json").read_text(encoding="utf-8"))
    stats["edubotics.timing"]["max"][0] += 1e-3
    (root / "meta" / "stats.json").write_text(json.dumps(stats), encoding="utf-8")


def _other_pictures(root):
    video = root / "videos" / "observation.images.scene" / "chunk-000"
    shutil.copy(video / "file-001.mp4", video / "file-000.mp4")


def _another_action(root):
    stats = json.loads((root / "meta" / "stats.json").read_text(encoding="utf-8"))
    stats["action"]["mean"][0] += 1e-3
    (root / "meta" / "stats.json").write_text(json.dumps(stats), encoding="utf-8")


def _another_encoder(root):
    info = root / "meta" / "info.json"
    info.write_text(info.read_text(encoding="utf-8").replace('"video.crf": 21', '"video.crf": 30'), encoding="utf-8")


@pytest.mark.stack
@pytest.mark.parametrize("change", [_other_pictures, _another_action, _another_age, _another_encoder,
                                    lambda root: (root / "meta" / "edubotics_record_rule.json").unlink()],
                         ids=["other pictures", "another statistic", "another age", "another encoder", "no stamp"])
def test_a_dataset_that_differs_is_seen(written, tmp_path, change):
    other = Path(shutil.copytree(written, tmp_path / "dataset"))
    change(other)
    assert fixture.differences(fixture.FIXTURE, other)
