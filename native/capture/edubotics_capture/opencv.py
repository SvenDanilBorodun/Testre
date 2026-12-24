# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether this process has the OpenCV that opens cameras (spec C, C4-10 (a), (d)).

The app ships two. The engine's is built without Media Foundation, and both would import under one name; this process has an
interpreter folder whose path names its own alone (``native/packaging/stage_base.ps1``). It proves that all the same, before a
camera is asked for anything: one OpenCV and one numpy, in the versions of ``requirements-capture.win.lock``, with Media
Foundation built in. ``getBackends()`` is no proof: it names a backend that could be loaded as a plugin, and does so in the
engine's OpenCV as well (measured, ``native/spikes/results/github/S16.json``)."""

from __future__ import annotations

import os
import sys
from typing import NamedTuple

from edubotics_capture import mf_devices, texts_de

VERSIONS = {"opencv-python": "5.0.0.93", "numpy": "2.4.6"}      # test_capture_sites.py holds them to the lock

# Media Foundation's hardware transforms are on by default, and users name them as the cause of opens of 40 s and more; a
# camera's own JPEG needs none. OpenCV asks for this word at every open (cap_msmf.cpp, getDefaultSourceConfig), in the
# environment as it was when its library was loaded.
TRANSFORMS = "OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS"


class Verdict(NamedTuple):
    code: str                    # "" when cameras can be opened
    message: str = ""            # German
    why: str = ""                # for the log


def check() -> Verdict:
    """On the main thread, whose COM apartment every later thread then is in."""
    if sys.platform != "win32":
        return Verdict("not_windows", texts_de.CAPTURE_BROKEN_DE, f"this is {sys.platform}: there is no Media Foundation")
    if not mf_devices.media_foundation_is_there():
        return Verdict("media_feature_pack", texts_de.CAPTURE_NO_MEDIA_DE, "Windows has no Media Foundation (an N edition)")
    os.environ[TRANSFORMS] = "0"
    try:
        mf_devices.begin()
        import cv2
        import numpy
        from cv2 import videoio_registry
    except (ImportError, OSError) as error:
        return Verdict("broken", texts_de.CAPTURE_BROKEN_DE, f"OpenCV does not load: {type(error).__name__}: {error}")
    wrong = _wrong_distributions()
    if not videoio_registry.isBackendBuiltIn(cv2.CAP_MSMF):
        wrong.append(f"OpenCV {cv2.__version__} is built without Media Foundation")
    if wrong:
        return Verdict("broken", texts_de.CAPTURE_BROKEN_DE, f"{'; '.join(wrong)} ({cv2.__file__}, {numpy.__file__})")
    cv2.VideoCapture(-1, cv2.CAP_MSMF)           # opens nothing: OpenCV's own part of Media Foundation starts on this thread
    return Verdict("", why=f"OpenCV {cv2.__version__} from {cv2.__file__}, numpy {numpy.__version__} from {numpy.__file__}")


def _wrong_distributions() -> list:
    from importlib import metadata

    providers = metadata.packages_distributions()
    wrong = [f"{module} comes from {sorted(set(providers.get(module, ())))}" for module, name in
             (("cv2", "opencv-python"), ("numpy", "numpy")) if set(providers.get(module, ())) != {name}]
    return wrong or [f"{name} is {metadata.version(name)}, not {version}" for name, version in VERSIONS.items()
                     if metadata.version(name) != version]
