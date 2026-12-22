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
@pytest.mark.parametrize("change", [_other_pictures, _another_action, _another_encoder,
                                    lambda root: (root / "meta" / "edubotics_record_rule.json").unlink()],
                         ids=["other pictures", "another statistic", "another encoder", "no stamp"])
def test_a_dataset_that_differs_is_seen(written, tmp_path, change):
    other = Path(shutil.copytree(written, tmp_path / "dataset"))
    change(other)
    assert fixture.differences(fixture.FIXTURE, other)
