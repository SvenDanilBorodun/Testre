# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Today's camera modules, as a package of the capture process (spec C, C4-10): ``camera_bridge``, ``capture_clock``,
``constants``, ``scene_split`` and ``win_camera`` of the WSL product's ``gui/app``, run from where they lie until C7-06 moves
them here.

``constants`` reads the repository's ``VERSION`` and some variables when it is imported and writes nothing. The numbers of
the picture are its own defaults: the station hands none of the names that would change them (``robot_env.RETIRED``).
"""

from __future__ import annotations

import importlib.util
import sys

import edubotics_sources

_FOLDER = edubotics_sources.abspath(edubotics_sources.GUI_APP)
_SPEC = importlib.util.spec_from_file_location("edubotics_capture.gui_app", _FOLDER + "/__init__.py",
                                               submodule_search_locations=[_FOLDER])
_PACKAGE = sys.modules[_SPEC.name] = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_PACKAGE)

from edubotics_capture.gui_app import camera_bridge, capture_clock, constants, scene_split, win_camera  # noqa: E402, F401
