#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""data_manager.py loads on LeRobot 0.5.1 (the robot images) and >= 0.6 (the
native engine), which moved the two names it takes. Deps-free: a stand-in module
is only where that version has it, for as long as the module loads and asks."""

import sys
import types
import unittest
from unittest import mock

import test_data_manager_record_fsm as F


class BothLeRobots(unittest.TestCase):

    def _loads_and_asks(self, features_home, check_home, gone):
        asked = []
        modules = dict.fromkeys(gone)
        modules[check_home] = types.SimpleNamespace(
            sanity_check_dataset_robot_compatibility=lambda *args: asked.append(args))
        if features_home != 'lerobot.datasets.utils':       # the loader's own stand-in is 0.5.1's
            modules[features_home] = types.SimpleNamespace(DEFAULT_FEATURES={'timestamp': {}})
        with mock.patch.dict(sys.modules, modules):
            module = F._load_data_manager_module()
            self.assertIs(module.DEFAULT_FEATURES, sys.modules[features_home].DEFAULT_FEATURES)
            dataset, features = object(), {'action': {}}
            module._resume_compatibility_check(dataset, 'v1_studio', 30.0, features)
        self.assertEqual([(a[0], a[1].robot_type, a[2], a[3]) for a in asked],
                         [(dataset, 'v1_studio', 30, features)])

    def test_lerobot_051(self):
        self._loads_and_asks('lerobot.datasets.utils', 'lerobot.utils.control_utils',
                             gone=('lerobot.utils.constants', 'lerobot.common.control_utils'))

    def test_lerobot_06(self):
        self._loads_and_asks('lerobot.utils.constants', 'lerobot.common.control_utils',
                             gone=('lerobot.utils.control_utils',))


if __name__ == '__main__':
    unittest.main()
