# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""CI smoke for the trainer image (data-pipeline review M1): the PRODUCT's training command on CPU.

    docker run --rm --network none --shm-size=2g --entrypoint python \
      -v <repo>/robotis_ai_setup/runpod_training/ci_train_smoke.py:/ci/ci_train_smoke.py:ro \
      -v <repo>/robotis_ai_setup/runpod_training/ci_fixture:/ci/fixture:ro \
      -v <repo>/robotis_ai_setup/cloud_training_api/app/services/artifact_validation.py:/ci/artifact_validation.py:ro \
      <trainer image> /ci/ci_train_smoke.py

    python ci_train_smoke.py make <dir>     # (re)write the fixture, by hand, in the image

Runs a few CPU steps of exactly the command a pod runs (training_handler._fresh_args with the
pod's own worker count, entry.cpu_budget) on ci_fixture/, a v3.0 dataset written by LeRobot
0.5.1's writer the way the robots record it (two 640x480 cameras, h264, streaming encoding),
loaded through the Hugging Face cache path a pod uses (no --dataset.root, a pinned revision,
offline). One substitution only: TRAIN_DEVICE = "cpu" (the runner has no GPU). Then it judges
what LeRobot wrote with the product's own rules:

  * the worker: its exact-step and timing reader (_ManagedRun._read_output, the run summary) on
    LeRobot's real log, its formatter against LeRobot's, its resume check of the intermediate checkpoint
    (_validate_resume_dir) and its regenerated train_config.json against LeRobot's own;
  * a joint that hardly moves (_prepare_statistics): the copy's claw is told to have stood still, and every
    checkpoint must scale it as MIN_JOINT_SPREAD, every other joint as recorded; then the intermediate
    checkpoint, given the scaling of a training from before that floor, is resumed the way a pod resumes
    (_prepare_resume), and the model that comes out must have the floor;
  * the API (artifact_validation.py, stdlib only, mounted): the dataset's features, every
    checkpoint's manifest and JSON files (ckpt-done) and the final model (publish).

Prints ONE JSON line and exits 0 iff every check holds.
"""

from __future__ import annotations

import importlib.util
import json
import os
import queue
import shutil
import sys
from pathlib import Path

# Before LeRobot is imported anywhere (HF_LEROBOT_HOME is read at import): the dataset comes from
# the local Hugging Face cache, exactly where a pod's LeRobot looks for a repo id.
LEROBOT_HOME = Path("/tmp/lerobot")
os.environ["HF_LEROBOT_HOME"] = str(LEROBOT_HOME)
os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, "/app")

FIXTURE = Path("/ci/fixture")
ARTIFACT_VALIDATION = Path("/ci/artifact_validation.py")
DATASET = "edubotics-ci/omx-fixture"
MODEL = "EduBotics-Solutions/ci-act"
REVISION = "c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0"   # a commit sha; not PEP 440, so never a version tag
STEPS, SAVE_FREQ = 4, 2

# The fixture: two episodes of eight frames, so one batch of 8 is full.
H, W, EPISODES, FRAMES, FPS = 480, 640, 2, 8, 30
JOINTS = ["joint1", "joint2", "joint3", "joint4", "joint5", "gripper_joint_1"]


def make(root: str) -> int:
    """Write the fixture with LeRobot 0.5.1's writer, as the recorder does (h264, streaming)."""
    import numpy as np
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    video = {"dtype": "video", "shape": (H, W, 3), "names": ["height", "width", "channels"]}
    features = {
        "observation.state": {"dtype": "float32", "shape": (6,), "names": JOINTS},
        "action": {"dtype": "float32", "shape": (6,), "names": JOINTS},
        "observation.images.gripper": video,
        "observation.images.scene": video,
    }
    ds = LeRobotDataset.create(DATASET, fps=FPS, features=features, root=root, robot_type="omx_f",
                               use_videos=True, vcodec="h264", streaming_encoding=True)
    yy, xx = np.mgrid[0:H, 0:W]
    for ep in range(EPISODES):
        for t in range(FRAMES):
            cx, cy = 160 + 40 * t + 20 * ep, 240 + 10 * t
            img = np.empty((H, W, 3), np.uint8)
            img[..., 0] = xx * 255 // W
            img[..., 1] = yy * 255 // H
            img[..., 2] = 96
            img[(xx - cx) ** 2 + (yy - cy) ** 2 < 50 ** 2] = (200, 40, 40)
            q = np.sin(np.arange(6) * 0.3 + t * 0.05 + ep).astype(np.float32)
            ds.add_frame({"observation.state": q, "action": q + 0.01,
                          "observation.images.gripper": img,
                          "observation.images.scene": np.ascontiguousarray(img[::-1, ::-1]),
                          "task": "pick the cube"})
        ds.save_episode()
    ds.finalize()
    print("frames", ds.meta.total_frames, "episodes", ds.meta.total_episodes)
    return 0


def _load_artifact_validation():
    spec = importlib.util.spec_from_file_location("artifact_validation", ARTIFACT_VALIDATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


STATS_FILES = {   # the statistics a checkpoint carries to the robot's run, and whose spread they are
    "policy_preprocessor_step_3_normalizer_processor.safetensors": ("observation.state", "action"),
    "policy_postprocessor_step_0_unnormalizer_processor.safetensors": ("action",),
}


def _spreads(checkpoint: Path) -> list:
    """Each joint's spread in each of a checkpoint's two scalings."""
    from safetensors.numpy import load_file

    return [load_file(checkpoint / "pretrained_model" / name)[f"{feature}.std"].tolist()
            for name, features in STATS_FILES.items() for feature in features]


def _statistics(checkpoint: Path) -> set:
    from safetensors.numpy import load_file

    return set(load_file(checkpoint / "pretrained_model" / "policy_preprocessor_step_3_normalizer_processor.safetensors"))


def _resumes_a_model_without_the_floor(th, checkpoint: Path, still: list, params: dict, fresh: list, workers: int) -> int:
    """LeRobot's exit code after the product resumed ``checkpoint`` as an earlier trainer left it: scaled with ``still``."""
    import httpx
    import numpy as np
    from safetensors.numpy import load_file, save_file

    earlier = LEROBOT_HOME / "earlier"
    shutil.rmtree(earlier, ignore_errors=True)
    shutil.copytree(checkpoint, earlier)
    for name, features in STATS_FILES.items():
        path = earlier / "pretrained_model" / name
        tensors = load_file(path)
        save_file(tensors | {f"{f}.std": np.array(still, np.float32) for f in features}, path)
    files = {rel: th._hash_file(earlier / rel) | {"url": f"http://r2.test/{rel}"} for rel in th.CHECKPOINT_RELPATHS}
    served = httpx.MockTransport(lambda request: httpx.Response(200, content=(earlier / request.url.path[1:]).read_bytes()))
    with httpx.Client(transport=served) as client:
        command = th._prepare_resume({"step": SAVE_FREQ, "step_id": checkpoint.name, "files": files}, fresh, workers,
                                     MODEL, params["steps"], client)
    process = th._spawn_lerobot(command, th._lerobot_env())
    print(process.stdout.read())
    return process.wait()


def smoke() -> int:
    import entry
    import training_handler as th
    from lerobot.utils.utils import format_big_number

    th.TRAIN_DEVICE = "cpu"   # the one substitution
    api = _load_artifact_validation()
    checks, facts = {}, {}

    checks["formatter_is_lerobots"] = all(
        th._format_big_number(n) == format_big_number(n)
        for n in list(range(0, 3000, 7)) + list(range(49_000, 51_000, 11)) + [499_999, 999_500, 1_000_000])

    target = LEROBOT_HOME / DATASET
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(FIXTURE, target)
    try:   # the start's feature rules (S20)
        api.act_feature_rules(*api.dataset_policy_features(_json(target / "meta" / "info.json")["features"]))
        checks["api_accepts_the_dataset_features"] = True
    except api.ArtifactRefused as e:
        checks["api_accepts_the_dataset_features"] = False
        facts["dataset_refusal"] = str(e)

    # The spec as routes/training_worker.py::_spec hands it to a pod (ACT, batch 8, the cadences
    # in the row), with a step count a CPU finishes.
    params = {"seed": 1000, "batch_size": 8, "steps": STEPS, "eval_freq": 0, "log_freq": 1,
              "save_freq": SAVE_FREQ, "mirror_every": SAVE_FREQ, "timeout_hours": 3, "dataset_revision": REVISION}
    spec = {"dataset_name": DATASET, "model_name": MODEL, "model_type": "act", "training_params": params,
            "total_steps": STEPS, "save_freq": SAVE_FREQ, "mirror_every": SAVE_FREQ,
            "dataset_revision": REVISION, "output_dir": api.output_dir_for(MODEL)}
    workers = th._num_workers(entry.cpu_budget())
    fresh = th._fresh_args(spec, workers)            # the pod's fresh command (its rmtree included)
    facts["command"] = fresh[3:]
    ref = th._regenerate_train_config(fresh[3:])     # before LeRobot creates the output directory
    stats_file = target / "meta" / "stats.json"
    recorded = _json(stats_file)
    for feature in ("observation.state", "action"):
        recorded[feature]["std"][-1] = 0.0003        # a claw nobody used: an encoder's own noise
    stats_file.write_text(json.dumps(recorded), encoding="utf-8")
    still = recorded["observation.state"]["std"]
    th._prepare_statistics(DATASET, REVISION, lambda line: facts.setdefault("still_joints", []).append(line))

    run = th._ManagedRun("http://127.0.0.1:9", "http://127.0.0.1:9", "anon", 1, 1,
                         "00000000-0000-0000-0000-000000000000", entry.cpu_budget(), None)
    try:
        run.spec, run.total_steps, run.resume_step = spec, STEPS, 0
        run.points = queue.Queue()
        proc = th._spawn_lerobot(fresh, th._lerobot_env())
        run._read_output(proc)                       # the worker's own reader, on LeRobot's real log
        rc = proc.wait()
    finally:
        run.close()
    reported = []
    while not run.points.empty():
        reported.append(run.points.get_nowait())
    facts["returncode"], facts["num_workers"], facts["reported"] = rc, workers, reported
    checks["lerobot_exited_0"] = rc == 0
    checks["every_step_reported_exactly_with_a_loss"] = (
        [s for s, _ in reported] == list(range(1, STEPS + 1)) and all(l is not None for _, l in reported))
    checks["a_new_step_was_logged"] = run.new_step_logged
    checks["lerobots_timings_are_read"] = (
        len(run.metrics) == STEPS and all(m[2] is not None and m[3] is not None for m in run.metrics))
    facts["summary"] = run.summary()               # the published log's closing line

    out = th._output_path(MODEL) / "checkpoints"
    for step in range(SAVE_FREQ, STEPS + 1, SAVE_FREQ):
        sid = th.step_id(step, STEPS)
        ckpt = out / sid
        final = step == STEPS
        rels = th.FINAL_CHECKPOINT_RELPATHS if final else th.CHECKPOINT_RELPATHS
        present = all((ckpt / rel).is_file() for rel in rels)
        checks[f"{sid}_has_its_files"] = present
        if not present:
            continue
        if not final:
            try:
                th._validate_resume_dir(ckpt, step)          # what a resume from it would check
                checks[f"{sid}_is_a_valid_resume_source"] = True
            except th._CkptBad as bad:
                checks[f"{sid}_is_a_valid_resume_source"] = False
                facts[f"{sid}_ckpt_bad"] = [bad.reason, bad.detail]
        checks[f"{sid}_train_config_is_the_regenerated_one"] = (
            _json(ckpt / "pretrained_model" / "train_config.json") == ref)
        manifest = {rel: th._hash_file(ckpt / rel) for rel in rels}
        docs = {rel: api.parse_json_bytes((ckpt / rel).read_bytes(), rel)
                for rel in api.PM_JSON_RELPATHS + (() if final else api.TS_JSON_RELPATHS)}
        try:
            # upload-url's manifest rule, then ckpt-done's JSON rules (for the final step these are
            # validate_model_jsons, the publish's own check).
            api.validate_ckpt_manifest(step, manifest, total_steps=STEPS, save_freq=SAVE_FREQ, resume_step=0)
            api.validate_checkpoint_jsons(docs, step=step, total_steps=STEPS, dataset_name=DATASET,
                                          training_params=params, output_dir=api.output_dir_for(MODEL))
            checks[f"{sid}_accepted_by_the_api"] = True
        except (api.ManifestError, api.ArtifactRefused) as e:
            checks[f"{sid}_accepted_by_the_api"] = False
            facts[f"{sid}_api_refusal"] = f"{type(e).__name__}: {e}"

    middle, last = out / th.step_id(SAVE_FREQ, STEPS), out / th.step_id(STEPS, STEPS)

    def floored(checkpoint: Path) -> bool:
        return all(abs(s - max(r, th.MIN_JOINT_SPREAD)) < 1e-4 for joints in _spreads(checkpoint)
                   for s, r in zip(joints, still, strict=True))
    checks["every_checkpoint_scales_the_still_joint_as_the_floor"] = floored(middle) and floored(last)
    joints = _json(target / "meta" / "info.json")["features"]["observation.state"]["names"]
    begins = {f"{statistic}.{joint}" for statistic in (th.START_MIDDLE, th.START_SPREAD) for joint in joints}
    checks["every_checkpoint_says_where_the_recordings_begin"] = begins <= _statistics(middle) & _statistics(last)
    facts["resumed_returncode"] = _resumes_a_model_without_the_floor(th, middle, still, params, fresh, workers)
    checks["a_resumed_model_gets_the_floor"] = facts["resumed_returncode"] == 0 and floored(last)
    try:
        docs = {rel: api.parse_json_bytes((last / rel).read_bytes(), rel) for rel in api.PM_JSON_RELPATHS}
        api.validate_checkpoint_jsons(docs, step=STEPS, total_steps=STEPS, dataset_name=DATASET, training_params=params,
                                      output_dir=api.output_dir_for(MODEL))
        checks["the_resumed_model_is_accepted_by_the_api"] = True
    except api.ArtifactRefused as e:
        checks["the_resumed_model_is_accepted_by_the_api"] = False
        facts["resumed_api_refusal"] = str(e)

    ok = all(checks.values())
    print(json.dumps({"smoke": "train", "verdict": "pass" if ok else "fail", "checks": checks, "facts": facts},
                     sort_keys=True), flush=True)
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    if argv[:1] == ["make"] and len(argv) == 2:
        return make(argv[1])
    if argv:
        print(__doc__, file=sys.stderr)
        return 2
    return smoke()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
