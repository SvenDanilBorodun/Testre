# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which robot a model was trained for (spec C, C5-07).

A model of an OMX and one of a V1 have the same width and the same camera names; only the robot type and the joint names of
the training's dataset tell them apart. The start check has read the dataset anyway, so ``POST /trainings/start`` keeps both
in the row's ``training_params``, and from there they go into the published model's meta and into the reserve's answer: also
when the dataset is private or deleted by then. The page and the robot decide with them
(``physical_ai_server/inference/cloud_contract.py::model_robot_refusal``).

Two keys, each only where it is known: a row from before this, or a dataset that names no robot, has fewer.
"""

from __future__ import annotations

ROBOT_TYPE, JOINT_NAMES = KEYS = ("dataset_robot_type", "dataset_joint_names")
V1 = "v1_studio"  # robot_profiles' data_robot_type
_NAME_MAX, _JOINTS_MAX = 64, 20  # a dataset is a stranger's file; dataset_preflight.MAX_JOINTS


def _name(value) -> bool:
    return isinstance(value, str) and 0 < len(value) <= _NAME_MAX


def _known(robot_type, joint_names) -> dict:
    out = {}
    if _name(robot_type):
        out[ROBOT_TYPE] = robot_type
    if isinstance(joint_names, list) and 0 < len(joint_names) <= _JOINTS_MAX and all(map(_name, joint_names)):
        out[JOINT_NAMES] = joint_names
    return out


def of_info(info) -> dict:
    """What a dataset's ``meta/info.json`` says."""
    info = info if isinstance(info, dict) else {}
    features = info.get("features")
    action = features.get("action") if isinstance(features, dict) else None
    return _known(info.get("robot_type"), action.get("names") if isinstance(action, dict) else None)


def of_params(params) -> dict:
    """What a training's ``training_params`` say."""
    params = params if isinstance(params, dict) else {}
    return _known(params.get(ROBOT_TYPE), params.get(JOINT_NAMES))
