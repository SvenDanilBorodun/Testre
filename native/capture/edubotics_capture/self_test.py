# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``python -X utf8 -I -m edubotics_capture.self_test``: the capture process's share of the app's self-test (spec C, C7-01), on its own
interpreter: every compiled file of its packages, and whether its OpenCV can open a camera at all. No camera is opened. What it says is
``edubotics_proc/loaded.py``'s, and ``says``: a German sentence for a PC that is no camera PC, which is no fault of the app."""

from __future__ import annotations

import sys

from edubotics_capture import opencv
from edubotics_proc import loaded, log_drain


def main() -> int:
    loaded.say(at="the OpenCV of the cameras")
    verdict = opencv.check()                     # first: an N edition of Windows cannot load it, and nothing of the app is damaged then
    loaded.load_files("site-capture", but="site-capture/cv2" if verdict.code == "media_feature_pack" else None)
    loaded.say(at="the OpenCV of the cameras")
    if verdict.code == "media_feature_pack":
        loaded.say(says=verdict.message)
    elif verdict.code:
        print(verdict.why, file=sys.stderr, flush=True)
        return 1
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    log_drain.end_now(main())
