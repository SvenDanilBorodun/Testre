# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The shim never reaches anything but the robot tier (spec C, C4-04; Appendix 1 A1 rule 1).

``native/engine/compat_ros`` serves the ROS import names (``rclpy`` and the message packages); on a ROS image it
would shadow the real rclpy. Only ``edubotics_robot.bootstrap.install()`` (C4-05) puts it on ``sys.path``: no
``.pth`` names it, no workflow sets a PYTHONPATH with it, no ``conftest.py`` sits at the repository root, and no
module of ``native/engine`` adds it. A fresh interpreter with only the server package on its path cannot import
``rclpy``. And neither ``build-images.sh``'s staging nor ``image_source_parity.sh`` names ``native/``, so the shim
never reaches a ROS image (both files are only READ here).
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

ENGINE = REPO / "native" / "engine"
BUILD_IMAGES = REPO / "robotis_ai_setup" / "docker" / "build-images.sh"
IMAGE_PARITY = REPO / ".github" / "scripts" / "image_source_parity.sh"
CHILD_TIMEOUT_S = 120   # an interpreter start measured 0.05 s on a workstation


SKIP_DIRS = {".git", ".claude", "node_modules", "__pycache__"}


def _files(suffixes: tuple) -> list[Path]:
    """The repository's files with one of ``suffixes``, read from the checkout (no git: the Windows leg's
    standard user does not own the checkout, and git refuses such a repository)."""
    found = []
    for directory, subdirectories, names in os.walk(REPO):
        subdirectories[:] = [d for d in subdirectories if d not in SKIP_DIRS and not d.startswith(".venv")]
        found += [Path(directory) / name for name in names if name.endswith(suffixes)]
    return found


@pytest.mark.depsfree
def test_a_fresh_interpreter_with_the_server_package_cannot_import_rclpy():
    server = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    child = ("import importlib.util, json, sys\n"
             "sys.path.insert(0, sys.argv[1])\n"
             "print(json.dumps({name: importlib.util.find_spec(name) is not None for name in sys.argv[2:]}))\n")
    names = ["rclpy", "std_msgs", "edubotics_runtime", "physical_ai_server"]
    result = subprocess.run([sys.executable, "-I", "-c", child, server, *names], capture_output=True, text=True,
                            timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == '{"rclpy": false, "std_msgs": false, "edubotics_runtime": false, ' \
                                    '"physical_ai_server": true}'


@pytest.mark.depsfree
def test_nothing_but_the_bootstrap_puts_the_shim_on_the_path():
    assert not (REPO / "conftest.py").exists(), "a conftest.py at the repository root"
    for path in _files((".pth",)):
        assert "compat_ros" not in path.read_text(encoding="utf-8"), path
    workflows = [p for p in (REPO / ".github").rglob("*") if p.suffix in (".yml", ".yaml")]
    assert workflows
    for path in workflows:
        for line in path.read_text(encoding="utf-8").splitlines():
            assert not ("PYTHONPATH" in line and "native" in line), f"{path.name}: {line.strip()}"
    for path in sorted(ENGINE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "compat_ros" in node.value:
                docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                              if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                              and isinstance(n.body[0], ast.Expr)}
                assert id(node) in docstrings, f"{path.relative_to(REPO)}:{node.lineno} names compat_ros in code"


@pytest.mark.depsfree
def test_no_image_build_stages_native():
    for script in (BUILD_IMAGES, IMAGE_PARITY):
        text = script.read_text(encoding="utf-8")
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        assert not re.search(r"(^|[\s/\"'$({])native/", code), f"{script.name} names native/"
        assert "compat_ros" not in text and "edubotics_runtime" not in text
    staged = re.findall(r'cp -a "\$\{PHYSICAL_AI_TOOLS_DIR\}/([^"]+)"', BUILD_IMAGES.read_text(encoding="utf-8"))
    assert staged == ["physical_ai_server/."], staged
    server = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
    assert not any(p.name in ("compat_ros", "rclpy", "edubotics_runtime") for p in server.rglob("*") if p.is_dir())
