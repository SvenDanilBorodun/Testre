# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Today's V1 driver as the arm bridge's library (spec C, C4-09): its decisions judge with the numbers the board is built
with, whatever stands in the account's environment, and importing it disturbs neither that environment nor the path."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import product_path  # noqa: E402,F401  (the app's roots)
import reference_paths  # noqa: E402

CHILD_TIMEOUT_S = 120        # 0.4 s on a workstation

# One harmful value each: every guard off or as wide as it goes, a joint turned round.
HARMFUL = {
    "EDUBOTICS_FEETECH_JOINT_SIGNS": "-1,-1,-1,-1,-1,-1", "EDUBOTICS_FEETECH_BOOT_POS_TOL_TICKS": "4096",
    "EDUBOTICS_FEETECH_EDGE_MARGIN_TICKS": "0", "EDUBOTICS_FEETECH_TORQUE_ABORT_TICKS": "4095",
    "EDUBOTICS_FEETECH_GOAL_EDGE_MARGIN_TICKS": "0", "EDUBOTICS_HOME_FLOOR_TOL_M": "0"}

CHILD = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
from edubotics_robot import bootstrap
bootstrap.install()
path, environment = list(sys.path), dict(os.environ)
from edubotics_robot.arm_bridge import driver
assert dict(os.environ) == environment and type(os.environ).__name__ == "_Environ"
assert sys.path == path, "the shim first, each folder once"
node = driver.node
print(json.dumps({
    "numbers": {name: repr(value) for name, value in vars(node).items()
                if name.isupper() and isinstance(value, (int, float, tuple))},
    "floor": node.boot_home_floor_decision(json.loads(sys.argv[2])),
    "resend": node.boot_home_resend_refusal(json.loads(sys.argv[2]) + [0.1], [2], {"EDUBOTICS_SCENE_CAMERA_PROFILE": "tower_v1"}),
}))
"""


def driver_tree() -> ast.Module:
    return ast.parse(Path(reference_paths.abspath(reference_paths.DRIVER_NODE)).read_text("utf-8"))


def numbers(environment: dict, start) -> dict:
    result = subprocess.run([sys.executable, "-c", CHILD, str(ENGINE), json.dumps(start)], capture_output=True, text=True,
                            timeout=CHILD_TIMEOUT_S, env={**os.environ, **environment})
    assert result.returncode == 0, result.stderr
    assert "[WARN]" not in result.stdout + result.stderr
    return json.loads(result.stdout.splitlines()[-1])


@pytest.mark.stack
def test_no_variable_of_the_account_moves_a_number_of_the_driver():
    """All six at once, then each alone: the numbers, the floor's verdict and the re-send's are the ones of an environment
    without any."""
    start = [0.0, 2.9, 0.1, 0.0, 0.0]
    clean = numbers({}, start)
    assert clean["floor"][0] is False and clean["resend"], "a start the check refuses, or the test shows nothing"
    for environment in (HARMFUL, *({name: value} for name, value in HARMFUL.items())):
        assert numbers(environment, start) == clean, environment


@pytest.mark.depsfree
def test_every_variable_the_driver_reads_at_its_import_is_on_the_list():
    """A sixth one of tomorrow would be believed again."""
    bridge = ast.parse((ENGINE / "edubotics_robot" / "arm_bridge" / "driver.py").read_text("utf-8"))
    settings = next(ast.literal_eval(statement.value) for statement in bridge.body
                    if isinstance(statement, ast.Assign) and ast.unparse(statement.targets[0]) == "SETTINGS")
    read = {node.args[0].value for statement in driver_tree().body
            if not isinstance(statement, (ast.FunctionDef, ast.ClassDef)) for node in ast.walk(statement)
            if isinstance(node, ast.Call) and ast.unparse(node.func).endswith("environ.get")}
    assert read == set(settings) == set(HARMFUL)
    text = Path(reference_paths.abspath(reference_paths.DRIVER_NODE)).read_text("utf-8")
    module_level = [node for statement in driver_tree().body if not isinstance(statement, (ast.FunctionDef, ast.ClassDef))
                    for node in ast.walk(statement) if isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv")]
    assert len(module_level) == len(read), "read in another form"
    assert "getenv" not in text
