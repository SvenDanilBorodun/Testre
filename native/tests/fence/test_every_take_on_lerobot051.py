# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``native/tests/smokes/test_every_take_stays_reachable.py`` on LeRobot 0.5.1, which the robot images have and which made
every dataset the schools have today. Here, in the fence's environment, the same property and the same ways into it."""

from __future__ import annotations

from importlib.metadata import version
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smokes"))
import test_every_take_stays_reachable as property_test  # noqa: E402


@pytest.mark.reference
@pytest.mark.parametrize("layout", ["", "--generations"], ids=["today", "generations"])
def test_the_page_offers_an_action_that_leaves_every_whole_take_on_051(tmp_path, layout):
    assert version("lerobot") == "0.5.1"
    environment = dict(os.environ, HF_HUB_OFFLINE="1", HF_HOME=str(tmp_path / "hf"), EDUBOTICS_SMOKE_RUNTIME="native",
                       EDUBOTICS_SMOKE_ROOT=str(tmp_path / "datasets"), PYTHONUTF8="1")
    wrong = property_test.run_child(property_test.spawn.python_argv(), environment, layout)
    assert wrong == [], "\n".join(json.dumps(w, ensure_ascii=False) for w in wrong)
