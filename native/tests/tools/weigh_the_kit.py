# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm check of the product on an arm that has weight (``studio_lesson.HANGS``), as a school does it: twenty poses, the target taken
off, the mat checked. Its record is what the lessons' kit has, and ``test_held_arm.py`` measures it anew and holds the two together.

    .venv-native/bin/python native/tests/tools/weigh_the_kit.py        # three minutes; writes ``fixtures/weighed_kit.json``
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import kit_tier  # noqa: E402
from physical_ai_server.workflow.autocal import texts_de  # noqa: E402
from studio_lesson import Lesson  # noqa: E402


def weigh(folder: Path) -> dict:
    with Lesson(folder, measured=False) as lesson:
        page = lesson.page
        lesson.activates()
        page.camera.shows = lambda look: kit_tier.with_the_target(lesson.pose()[:5], look, as_drawn=True)
        page.until(lambda: page.call("/calibration/start", step="arm_check")["success"], 30.0)
        page.calibration("confirm_target_removed", 900.0)
        page.camera.shows = lesson.mat.shows
        page.until(lambda: page.call("/calibration/start", step="mat_check")["message"] == texts_de.TARGET_NOT_CONFIRMED_DE, 30.0)
        assert page.call("/calibration/start", step="target_removed")["success"]
        page.calibration("ok")
        return json.loads(json.dumps(lesson.calibration.read("v1_studio").data, default=lambda value: value.tolist()))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as made:
        record = weigh(Path(made))
    kit_tier.WEIGHED.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(kit_tier.WEIGHED, record["quality"])
