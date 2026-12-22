# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""pytest setup of ``native/tests`` (spec C, C4-01): the markers that decide where a test runs.

Spec C's native tests live here and run with pytest (spec B's live in
``robotis_ai_setup/tests/test_native_*.py`` and run with unittest). Every test carries exactly ONE
of these markers:

* ``depsfree`` — the standard library and pytest only. It runs everywhere, also on python-tests'
  Python 3.12 with numpy 1.26.4, where ``robotis_ai_setup/tests/test_depsfree_native_suite.py``
  runs ``python -m pytest native/tests -m depsfree`` (acceptance 0).
* ``stack`` — needs the native stack: Python 3.13 with this platform's
  ``requirements-engine.*.lock`` and ``requirements-test.*.lock`` installed (both legs of
  ``.github/workflows/native-proof.yml``; on a workstation ``bash native/packaging/make_dev_venv.sh``).
* ``windows`` / ``linux`` — the native stack on that leg only. Elsewhere the test is DESELECTED,
  never skipped: a leg never reports a skip it did not earn, and the other leg runs it.

* ``reference`` — the cross-version fence (``fence/``, spec C, C5-00): needs the trainer's packages
  on Python 3.12 (``requirements-reference-lerobot051.linux.lock``), so it is deselected everywhere
  but where ``EDUBOTICS_REFERENCE_STACK=1`` says they are there: the Linux leg's fence step.

A test without one of these markers, or with two, stops the run before any test runs.
"""

from __future__ import annotations

import os
import sys

import pytest

PLACEMENT_MARKERS = ("depsfree", "stack", "windows", "linux", "reference")
_PLATFORM_OF_MARKER = {"windows": "win32", "linux": "linux"}


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "depsfree: stdlib and pytest only; runs on every interpreter")
    config.addinivalue_line("markers", "stack: needs the native stack (Python 3.13 with the native locks)")
    config.addinivalue_line("markers", "windows: the native stack on the Windows leg only")
    config.addinivalue_line("markers", "linux: the native stack on the Linux leg only")
    config.addinivalue_line("markers", "reference: the trainer's packages (EDUBOTICS_REFERENCE_STACK=1)")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    keep, drop, wrong = [], [], []
    for item in items:
        placed = [m for m in PLACEMENT_MARKERS if item.get_closest_marker(m) is not None]
        if len(placed) != 1:
            wrong.append(f"{item.nodeid}: {placed or 'no placement marker'}")
            continue
        platform = _PLATFORM_OF_MARKER.get(placed[0])
        elsewhere = (os.environ.get("EDUBOTICS_REFERENCE_STACK") != "1" if placed[0] == "reference"
                     else platform is not None and sys.platform != platform)
        (drop if elsewhere else keep).append(item)
    if wrong:
        raise pytest.UsageError(
            "every test in native/tests carries exactly one of " + ", ".join(PLACEMENT_MARKERS) + ":\n  "
            + "\n  ".join(wrong))
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
