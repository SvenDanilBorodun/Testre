# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The two ends of a picture's quality agree (spec C, C4-10b (c), owner's OD-CAM-7, C5-00): the capture process encodes at 95
what it has to encode while the recorded video is CRF 23 or better, and at 80 otherwise, where the difference is lost."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "engine"), str(REPO / "native" / "capture")]
from edubotics_capture import bridge  # noqa: E402
from edubotics_capture.today import constants, scene_split  # noqa: E402

pytestmark = pytest.mark.depsfree


def test_the_quality_is_the_recording_s():
    (path,) = (REPO / "physical_ai_tools" / "physical_ai_server" / "physical_ai_server").rglob("record_profiles.py")
    spec = importlib.util.spec_from_file_location("record_profiles", path)
    record_profiles = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = record_profiles
    spec.loader.exec_module(record_profiles)
    crf = record_profiles.RECORD_PROFILES[record_profiles.DEFAULT_PROFILE]["crf"]
    assert bridge.CAPTURE_JPEG_QUALITY == (95 if crf <= 23 else 80), crf


def test_the_tower_s_state_names_the_quality_it_was_derived_with():
    """A dataset holds this name, and the arm container's bridge derives at another quality."""
    assert bridge.new_verifier().profile_id == scene_split.profile_id(bridge.CAPTURE_JPEG_QUALITY)
    assert constants.CAMERA_JPEG_QUALITY == 80 and scene_split.profile_id(80) != scene_split.profile_id(95)
