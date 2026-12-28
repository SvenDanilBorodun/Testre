# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A joint nobody moved in the recordings, and what a model makes of it at the run (``training_handler._prepare_statistics``).

LeRobot divides each joint by its spread over the dataset. A task without the claw records one that stands still, so at the run
one degree of difference is sixty spreads, and the answer for EVERY joint is wrong (LeRobot issue 5289). The worker raises the
spread in LeRobot's own copy of the dataset before LeRobot starts. Here that step runs on a dataset LeRobot wrote, LeRobot reads it
back, and a small ACT learns a reach from it, once without the step and once with it."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[3]
DATASET = "anna/v1_studio_schieben"
JOINTS = ["joint1", "joint2", "joint3", "joint4", "joint5", "gripper_joint_1"]
TICK = 2 * np.pi / 4096                    # one step of either arm's encoders
FRAMES, CHUNK, AHEAD = 120, 30, 15         # AHEAD: the rows a run executes before the next answer
OFF_BY = (0.0, 0.26, 1.1, 6.0)             # degrees between the claw at the run and in the recordings
# Measured on a workstation (Apple M5 Pro) under a load of 45: 73 s for the slowest test, 3 s for a child of the hub's.
BOUND_S = 600


def takes(seed: int, number: int, *, claw_moves: bool = False) -> list:
    """``(state, action, where the object lies)`` of each: a reach to the object and away, the arm 150 ms behind the hand."""
    chance, out = np.random.default_rng(seed), []
    for _ in range(number):
        x, y = chance.uniform(-1, 1, 2)
        rest = np.array([0, 0.64, 0.64, 0, 0]) + chance.uniform(-0.02, 0.02, 5)
        there, away = np.array([0.6 * x, 1.1 + 0.3 * y, 0.9 - 0.2 * y, 0.4 * x * y, 0.3 * y]), np.array([-0.5, 0.8, 0.7 + 0.1 * x, 0.2, 0])
        share = np.clip(np.linspace(0, 1, FRAMES // 2) * chance.uniform(1.0, 1.3), 0, 1)[:, None]
        share = share ** 3 * (10 - 15 * share + 6 * share ** 2)
        hand = np.concatenate([rest + (there - rest) * share, there + (away - there) * share])
        arm = hand.copy()
        for t in range(1, FRAMES):
            arm[t] = arm[t - 1] + (hand[t] - arm[t - 1]) * 0.2
        moved = 0.5 * np.sin(np.linspace(0, np.pi, FRAMES)) if claw_moves else 0.0
        claws = [0.30 + moved + TICK * (chance.random(FRAMES) < often) for often in (0.05, 0.02)]       # an encoder's own noise
        out.append((np.c_[np.round(arm / TICK) * TICK, claws[0]].astype(np.float32), np.c_[hand, claws[1]].astype(np.float32),
                    np.tile([x, y], (FRAMES, 1)).astype(np.float32)))
    return out


def recorded(root: Path, recordings: list, joints=JOINTS) -> None:
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    six = {"dtype": "float32", "shape": (6,), "names": list(joints)}
    place = {"dtype": "float32", "shape": (2,), "names": ["x", "y"]}
    dataset = LeRobotDataset.create(DATASET, fps=30, root=root, robot_type="v1_studio", use_videos=False, features={
        "observation.state": six, "action": six, "observation.environment_state": place})
    for state, action, where in recordings:
        for row in zip(state, action, where):
            dataset.add_frame(dict(zip(("observation.state", "action", "observation.environment_state"), row)) | {"task": "Schiebe den Würfel."})
        dataset.save_episode()
    dataset.finalize()


def middle_one(first: np.ndarray) -> np.ndarray:
    return min(first, key=lambda pose: np.abs(pose - np.median(first, axis=0)).sum())


@pytest.fixture()
def worker(tmp_path, monkeypatch):
    """The trainer's own module, with the folder LeRobot looks in for a dataset."""
    import lerobot.datasets.dataset_metadata as metadata

    monkeypatch.syspath_prepend(str(REPO / "robotis_ai_setup" / "modal_training"))
    monkeypatch.setattr(metadata, "HF_LEROBOT_HOME", tmp_path)
    import training_handler

    return training_handler


def as_lerobot_reads_it() -> dict:
    from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata

    return LeRobotDatasetMetadata(DATASET).stats


class Model:
    """A small ACT on LeRobot's own scaling of these statistics."""

    def __init__(self, stats: dict, recordings: list, steps: int = 1000) -> None:
        import torch
        from lerobot.configs.types import FeatureType, PolicyFeature
        from lerobot.policies.act.configuration_act import ACTConfig
        from lerobot.policies.act.modeling_act import ACTPolicy
        from lerobot.policies.factory import make_pre_post_processors

        torch.manual_seed(0)
        self.torch, chance = torch, np.random.default_rng(0)
        config = ACTConfig(device="cpu", push_to_hub=False, chunk_size=CHUNK, n_action_steps=AHEAD, dim_model=128, n_heads=4,
                           dim_feedforward=512, use_vae=False, output_features={"action": PolicyFeature(FeatureType.ACTION, (6,))},
                           input_features={"observation.state": PolicyFeature(FeatureType.STATE, (6,)),
                                           "observation.environment_state": PolicyFeature(FeatureType.ENV, (2,))})
        self.policy = ACTPolicy(config)
        self.scales, self.unscales = make_pre_post_processors(config, dataset_stats=stats)
        optimizer = torch.optim.AdamW(self.policy.parameters(), lr=1e-4, weight_decay=1e-4)
        state, action, where = (np.stack(rows) for rows in zip(*recordings))
        self.policy.train()
        for _ in range(steps):
            take, t = chance.integers(0, len(recordings), 16), chance.integers(0, FRAMES, 16)
            ahead = t[:, None] + np.arange(CHUNK)
            batch = self.scales(self._seen(state[take, t], where[take, t])
                                | {"action": torch.tensor(action[take[:, None], np.minimum(ahead, FRAMES - 1)])})
            loss, _ = self.policy(batch | {"action_is_pad": torch.tensor(ahead >= FRAMES)})
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
        self.policy.eval()

    def _seen(self, state, where) -> dict:
        return {"observation.state": self.torch.tensor(state), "observation.environment_state": self.torch.tensor(where)}

    def errors(self, recordings: list) -> list:
        """The mean error of the five joints that work (rad), for each of ``OFF_BY``."""
        state, action, where = (np.stack(rows) for rows in zip(*recordings))
        moments, out = range(0, FRAMES - AHEAD, 7), []
        wanted = np.concatenate([action[:, t:t + AHEAD] for t in moments])
        for degrees in OFF_BY:
            seen = np.concatenate([state[:, t] for t in moments])
            seen[:, 5] = 0.30 + np.radians(degrees)
            with self.torch.inference_mode():
                said = self.unscales(self.policy.predict_action_chunk(self.scales(self._seen(seen, np.concatenate([where[:, t] for t in moments])))))
            out.append(float(np.abs(said.numpy()[:, :AHEAD, :5] - wanted[..., :5]).mean()))
        return out


@pytest.mark.reference
def test_a_joint_nobody_moved_throws_the_others_off_no_more(worker, tmp_path):
    shown, unseen, told = takes(1, 40), takes(2, 8), []
    recorded(tmp_path / DATASET, shown)
    before = Model(as_lerobot_reads_it(), shown).errors(unseen)
    worker._prepare_statistics(DATASET, None, told.append)
    after = Model(as_lerobot_reads_it(), shown).errors(unseen)
    print(f"claw off by {OFF_BY} degrees: before {before}, after {after}")
    assert before[2] > 2.5 * before[0], "the fault itself: without it this test sees nothing"
    assert after[2] < 1.6 * after[0] and after[2] < before[2] / 2 and after[3] < before[3]
    assert after[0] < 1.3 * before[0], "and nothing is lost where the claw stands as recorded"
    assert len(told) == 2 and all("gripper_joint_1" in line and "joint1" not in line.replace("gripper_joint_1", "") for line in told), told


@pytest.mark.reference
def test_where_every_joint_moves_a_training_gets_the_recorded_numbers(worker, tmp_path):
    recordings = takes(3, 4, claw_moves=True)
    recorded(tmp_path / DATASET, recordings)
    before, told = as_lerobot_reads_it(), []
    worker._prepare_statistics(DATASET, None, told.append)
    after = as_lerobot_reads_it()
    begin = {key: after.pop(key) for key in ("episode_start_middle", "episode_start_spread")}
    assert told == [] and list(after) == list(before)
    for feature, numbers in before.items():
        assert {name: value.tolist() for name, value in numbers.items()} == {name: value.tolist() for name, value in after[feature].items()}
    first = np.stack([state[0] for state, _, _ in recordings])
    middle = middle_one(first)
    assert [float(begin["episode_start_middle"][name]) for name in JOINTS] == pytest.approx(middle.tolist())
    assert [float(begin["episode_start_spread"][name]) for name in JOINTS] == pytest.approx(np.quantile(np.abs(first - middle), 0.9, axis=0).tolist())


@pytest.mark.reference
@pytest.mark.parametrize("number", [10, 11])
def test_a_start_is_a_pose_in_which_a_recording_began(worker, tmp_path, number):
    """Two pupils: the takes of one begin upright, of the other stretched and turned by 0.5 rad. Nobody may be sent to a pose between
    them, nor to one with a joint of each."""
    recordings = takes(3, number)
    for n, (state, _, _) in enumerate(recordings):
        state[0, :3] = [(0.0, 0.4, 0.9), (0.5, 0.9, 0.4)][n % 2]
    recorded(tmp_path / DATASET, recordings)
    worker._prepare_statistics(DATASET, None, lambda line: None)
    stats = as_lerobot_reads_it()
    assert [float(stats["episode_start_middle"][name]) for name in JOINTS] in [state[0].tolist() for state, _, _ in recordings]
    assert float(stats["episode_start_spread"]["joint1"]) == 0.5


@pytest.mark.reference
@pytest.mark.parametrize("seed", [2, 4, 5])
def test_a_claw_that_begins_open_in_half_the_takes_does_not_choose_the_start(worker, tmp_path, seed):
    """An ordinary class, but in the first take the arm stood elsewhere. Every take is as far from the middle in the claw as any other, so
    by the furthest joint alone the claw's noise chooses, and in these classes it chose that first take."""
    chance, recordings = np.random.default_rng(seed), takes(3, 8)
    first = np.c_[np.array([0, 0.64, 0.64, 0, 0]) + chance.normal(0, 0.03, (8, 5)), np.tile([0.0, 0.8], 4) + chance.normal(0, 0.01, 8)].astype(np.float32)
    first[0, :4] += 0.3
    assert np.abs(first - np.median(first, axis=0)).max(axis=1).argmin() == 0, "not such a class"
    for (state, _, _), pose in zip(recordings, first):
        state[0] = pose
    recorded(tmp_path / DATASET, recordings)
    worker._prepare_statistics(DATASET, None, lambda line: None)
    stats = as_lerobot_reads_it()
    assert [float(stats["episode_start_middle"][name]) for name in JOINTS] in first[1:].tolist()


def checkpoint_s_statistics(folder: Path) -> Path:
    """The file LeRobot saves with every checkpoint of a training on this dataset."""
    from lerobot.policies.act.configuration_act import ACTConfig
    from lerobot.policies.factory import make_pre_post_processors

    scales, _ = make_pre_post_processors(ACTConfig(device="cpu", push_to_hub=False), dataset_stats=as_lerobot_reads_it())
    scales.save_pretrained(folder)
    (file,) = folder.glob("*.safetensors")
    return file


@pytest.mark.reference
def test_a_slash_in_a_joint_s_name_costs_no_training(worker, tmp_path):
    recorded(tmp_path / DATASET, takes(3, 3), ["left/shoulder", *JOINTS[1:]])
    worker._prepare_statistics(DATASET, None, lambda line: None)
    assert "episode_start_middle.left_shoulder" in checkpoint_s_statistics(tmp_path / "model").read_bytes().decode("latin-1")


@pytest.mark.reference
def test_the_api_finds_the_start_in_a_checkpoint_s_statistics(worker, tmp_path):
    recordings = takes(3, 4)
    for number, (state, _, _) in enumerate(recordings):
        state[0, 0] = number % 2                      # the first joint begins here or a radian away: no one start
    recorded(tmp_path / DATASET, recordings)
    worker._prepare_statistics(DATASET, None, lambda line: None)
    file = REPO / "robotis_ai_setup" / "cloud_training_api" / "app" / "services" / "model_start.py"
    spec = importlib.util.spec_from_file_location("model_start", file)
    model_start = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model_start)
    statistics = checkpoint_s_statistics(tmp_path / "model")
    assert statistics.name == worker.PRE_STATE_FILE
    said = model_start.of_statistics(str(statistics))
    first = np.stack([state[0] for state, _, _ in recordings])
    middle = dict(zip(JOINTS, middle_one(first).tolist()))
    assert set(said["dataset_start"]) == set(said["dataset_start_spread"]) == set(JOINTS)
    assert said["dataset_start"].pop("joint1") is None and said["dataset_start_spread"]["joint1"] == 1.0
    assert said["dataset_start"] == {name: pytest.approx(middle[name], abs=1e-4) for name in JOINTS[1:]}


@pytest.mark.reference
def test_preparing_twice_is_preparing_once(worker, tmp_path):
    """A pod prepares again after a checkpoint the API refused."""
    recorded(tmp_path / DATASET, takes(3, 3))
    stats, wrote = tmp_path / DATASET / "meta" / "stats.json", []
    for _ in range(2):
        worker._prepare_statistics(DATASET, None, lambda line: None)
        wrote.append(stats.read_bytes())
    assert wrote[0] == wrote[1]


# As on a pod: the worker prepares the statistics in its own process, LeRobot then downloads the dataset in another one.
UPLOAD = """
import sys
from huggingface_hub import HfApi
api = HfApi(token=sys.argv[3])
api.create_repo(sys.argv[1], repo_type="dataset")
print(api.upload_folder(repo_id=sys.argv[1], repo_type="dataset", folder_path=sys.argv[2]).oid)
"""
WORKER = "import sys; sys.path.insert(0, sys.argv[1]); import training_handler as th; th._prepare_statistics(*sys.argv[2:4], print)"
LEROBOT = """
import json, sys
from lerobot.configs.default import DatasetConfig
from lerobot.configs.train import TrainPipelineConfig
from lerobot.datasets.factory import make_dataset
from lerobot.policies.act.configuration_act import ACTConfig
data = make_dataset(TrainPipelineConfig(dataset=DatasetConfig(repo_id=sys.argv[1], revision=sys.argv[2], video_backend="pyav"),
                                        policy=ACTConfig(device="cpu", push_to_hub=False)))
stats = data.root / "meta" / "stats.json"
print(json.dumps({"rows": len(data), "picture": list(data[len(data) - 1]["observation.images.scene"].shape), "root": str(data.root),
                  "spread": {key: data.meta.stats[key]["std"].tolist() for key in ("observation.state", "action")},
                  "begins": sorted(data.meta.stats["episode_start_middle"]),
                  "link": stats.is_symlink(), "others are links": (data.root / "meta" / "info.json").is_symlink()}))
"""


@pytest.mark.reference
def test_lerobot_s_own_download_keeps_what_the_worker_wrote(tmp_path, monkeypatch):
    """The recorder's own dataset with its two films, which the worker does not ask for, from a hub on this computer."""
    monkeypatch.syspath_prepend(str(REPO / "physical_ai_tools" / "physical_ai_server" / "test"))
    import loopback_hub

    (tmp_path / "hub").mkdir()
    shutil.copytree(REPO / "native" / "tests" / "fixtures" / "v1_dataset_061", tmp_path / "local")
    file = tmp_path / "local" / "meta" / "stats.json"
    stats, info = json.loads(file.read_text(encoding="utf-8")), json.loads((file.parent / "info.json").read_text(encoding="utf-8"))
    for feature in ("observation.state", "action"):
        stats[feature]["std"][5] = 0.0003
    file.write_text(json.dumps(stats), encoding="utf-8")
    repo = "lena-schmidt/v1_studio_schieben"
    with loopback_hub.server(tmp_path / "hub") as hub:
        environment = {k: v for k, v in os.environ.items() if not k.startswith(("HF_", "EDUBOTICS_"))} | {
            "HF_HOME": str(tmp_path / "pod"), "HF_ENDPOINT": hub.endpoint, "HF_HUB_DISABLE_XET": "1"}

        def runs(*argv) -> str:
            done = subprocess.run([sys.executable, "-c", *map(str, argv)], env=environment, capture_output=True, text=True, timeout=BOUND_S)
            assert done.returncode == 0, done.stderr[-3000:]
            return done.stdout
        commit = runs(UPLOAD, repo, tmp_path / "local", loopback_hub.LENA).split()[-1]
        told = runs(WORKER, REPO / "robotis_ai_setup" / "modal_training", repo, commit)
        assert told.count(info["features"]["action"]["names"][5]) == 2, told
        assert not [path for _, path, _ in hub.requests if "resolve" in path and path.endswith(".mp4")], "the films are LeRobot's to fetch"
        read = json.loads(runs(LEROBOT, repo, commit).splitlines()[-1])
    assert read["rows"] == info["total_frames"] and read["picture"] == [3, 480, 640] and Path(read["root"]).name == commit
    assert read["begins"] == sorted(info["features"]["action"]["names"])
    for feature, spread in read["spread"].items():
        assert spread == [*stats[feature]["std"][:5], 0.01]
    # Nothing was written THROUGH the cache's link: what was downloaded is still there as it was.
    assert not read["link"] and read["others are links"]
    assert file.read_bytes() in [blob.read_bytes() for blob in (Path(read["root"]).parents[1] / "blobs").iterdir()]
