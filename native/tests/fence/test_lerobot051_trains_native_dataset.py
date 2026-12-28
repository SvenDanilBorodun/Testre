# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The cloud trainer's LeRobot trains what the native recorder writes (spec C, C5-00; Rule §5's fence, half b).

The native engine records with LeRobot 0.6.1; the cloud trains with 0.5.1. Rule §5 allows the two versions only while
this holds, so the proof workflow's Linux leg runs this folder on every pull request, in an environment of its own:
CPython 3.12 with ``native/packaging/requirements-reference-lerobot051.linux.lock``, the trainer's packages on the CPU
(``EDUBOTICS_REFERENCE_STACK=1``; the native stack's run deselects it).

The training is the trainer image's own check, ``runpod_training/ci_train_smoke.py``, on the V1 dataset instead of its
0.5.1 one: the command a pod runs (``training_handler._fresh_args``: ACT, batch 8, 4 steps, on the CPU), judged by the
worker's reader, resume check, statistics (a claw that stands still) and regenerated ``train_config.json`` and by the API's artifact rules.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "native" / "tests" / "tools"))
import own_computer  # noqa: E402

LOCK = REPO / "native" / "packaging" / "requirements-reference-lerobot051.linux.lock"
FIXTURE = REPO / "native" / "tests" / "fixtures" / "v1_dataset_061"
RAS = REPO / "robotis_ai_setup"
JUDGE = r"""
import os, shutil, sys
from pathlib import Path
runpod, modal, fixture, validation, home = sys.argv[1:]
sys.path[:0] = [runpod, modal]
import ci_train_smoke as judge
judge.FIXTURE, judge.ARTIFACT_VALIDATION, judge.LEROBOT_HOME = Path(fixture), Path(validation), Path(home)
os.environ['HF_LEROBOT_HOME'] = home        # the import above named the pod's own path
try:
    code = judge.main([])
finally:                                    # the pod's fixed output directory, about 1 GB of checkpoints
    import training_handler
    shutil.rmtree(training_handler._output_path(judge.MODEL), ignore_errors=True)
sys.exit(code)
"""
# Measured: 34 s on a workstation (Apple M5 Pro), 103 s in the trainer's base image with this lock, amd64 emulated
# there on 4 CPUs, resnet18's weights (45 MB) fetched first; since it also resumes a checkpoint, 183 s on that workstation
# under a load of 40.
BOUND_S = 600


@pytest.mark.reference
def test_the_environment_is_the_trainers():
    from importlib import metadata

    pins = dict(re.findall(r"^([A-Za-z0-9][\w.-]*)==(\S+) \\$", LOCK.read_text(encoding="utf-8"), re.M))
    if sys.platform != "linux":             # a workstation's PyTorch has no `+cpu`
        pins = {name: version.split("+")[0] for name, version in pins.items()}
    assert {name: metadata.version(name) for name in pins} == pins
    assert pins["lerobot"] == "0.5.1" and sys.version_info[:2] == (3, 12)


@pytest.mark.reference
def test_the_051_trainer_trains_what_the_native_recorder_wrote(tmp_path):
    argv = [sys.executable, "-c", JUDGE, RAS / "runpod_training", RAS / "modal_training", FIXTURE,
            RAS / "cloud_training_api" / "app" / "services" / "artifact_validation.py", tmp_path / "lerobot"]
    env = {k: v for k, v in own_computer.way_out().items() if not k.startswith(("HF_", "EDUBOTICS_"))}
    result = subprocess.run([str(a) for a in argv], cwd=tmp_path, env=dict(env, HF_HOME=str(tmp_path / "hf")),
                            capture_output=True, text=True, timeout=BOUND_S)
    tail = result.stdout[-6000:] + result.stderr[-3000:]
    assert result.stdout.strip(), tail
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert result.returncode == 0 and report["verdict"] == "pass", tail
    losses = [loss for _, loss in report["facts"]["reported"]]
    assert len(losses) == 4 and all(math.isfinite(loss) for loss in losses), losses
    assert "api_accepts_the_dataset_features" in report["checks"] and "000004_accepted_by_the_api" in report["checks"]
