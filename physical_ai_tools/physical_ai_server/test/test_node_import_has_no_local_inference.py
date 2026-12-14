# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Importing the node loads no local inference (spec C, C4-02, acceptance 3).

``import physical_ai_server.physical_ai_server`` in a child interpreter leaves neither
``physical_ai_server.inference.inference_manager`` nor any ``lerobot.policies`` module in
``sys.modules`` (the deleted inference manager alone pulled LeRobot's policy modules). ``torch``
stays: the recorder's ``data_manager`` and ``data_converter`` import it through ``lerobot.datasets``.
A module of the child's ``STUBBED`` packages that it cannot import (ROS's packages, absent here and on
the native stack, which gets its runtime with C4-04; LeRobot and torch where they are not installed) is
a stub answering any name; whatever is installed loads for real, so on the native stack this is
LeRobot's own import graph.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

SERVER_ROOT = Path(__file__).resolve().parents[1]

CHILD = r'''
import importlib.machinery, json, sys, types

class _StubType(type):
    """A stub class: any constant read off it (TaskStatus.COLLISION) is a number."""

    def __getattr__(cls, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return 0

class _Stub(types.ModuleType):
    __path__ = []

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        value = _StubType(name, (), {'__init__': lambda self, *a, **k: None})
        setattr(self, name, value)
        return value

# ROS's packages, LeRobot with torch, what python-tests does not install (pandas, psutil) and the
# POSIX-only fcntl (Windows).
STUBBED = {'rclpy', 'builtin_interfaces', 'std_msgs', 'std_srvs', 'sensor_msgs', 'geometry_msgs',
           'nav_msgs', 'trajectory_msgs', 'control_msgs', 'dynamixel_interfaces', 'cv_bridge',
           'rosbag_recorder', 'physical_ai_interfaces', 'lerobot', 'torch', 'torchvision', 'pandas',
           'psutil', 'fcntl'}

class _StubWhatIsMissing:
    """Last on sys.meta_path: reached only by a module no real finder has."""

    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] not in STUBBED:
            return None
        return importlib.machinery.ModuleSpec(name, self, is_package=True)

    def create_module(self, spec):
        return _Stub(spec.name)

    def exec_module(self, module):
        pass

sys.meta_path.append(_StubWhatIsMissing())
import physical_ai_server.physical_ai_server  # noqa: E402,F401
print(json.dumps(sorted(n for n in sys.modules
                        if n == 'physical_ai_server.inference.inference_manager'
                        or n == 'lerobot.policies' or n.startswith('lerobot.policies.'))))
'''


def test_importing_the_node_loads_no_inference_manager_and_no_lerobot_policy():
    # 600 s like the native suite's other child imports (test_stack_lock.child): torch and LeRobot
    # load in a few seconds on a workstation and far slower on the Windows proof leg.
    result = subprocess.run([sys.executable, '-c', CHILD], cwd=SERVER_ROOT, capture_output=True,
                            text=True, encoding='utf-8', timeout=600)
    assert result.returncode == 0, result.stderr[-4000:]
    assert json.loads(result.stdout.strip().splitlines()[-1]) == []
