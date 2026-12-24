# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
r"""pytest setup of ``native/tests`` (spec C, C4-01): the markers that decide where a test runs.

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

A test that leaves a thread behind is red itself, and what that thread says later is no other test's (``tools/whose_threads.py``).

**In ``test_sandbox_*.py`` an error in any thread of its own turns the test red.** The broker serves every program in a thread
in the tests' process: an error of a stand-in there ends the thread, nobody hears it, and the test was green over what never
took place. A test that means such an error says so itself, for the one thread:
``@pytest.mark.filterwarnings(r"ignore:Exception in thread <name>\n:pytest.PytestUnhandledThreadExceptionWarning")``.
"""

from __future__ import annotations

import os
from pathlib import Path
import runpy
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from whose_threads import (  # noqa: E402,F401  (hooks: pytest finds them by their names)
    pytest_fixture_setup, pytest_runtest_protocol, pytest_runtest_teardown, pytest_sessionstart)

# The dev venv's path file (``make_dev_venv.sh``) names every import root of the app, GitHub's interpreters none: a test that
# needs one puts it there itself, or it is green here and red there. The staged base on Windows runs without ``site`` and
# keeps its roots, which its children need.
if not sys.flags.no_site:
    _REPO = Path(__file__).resolve().parents[2]
    _ROOTS = {str(_REPO / root) for root in runpy.run_path(str(_REPO / "native/packaging/import_roots.py"))["ROOTS"]}
    sys.path[:] = [path for path in sys.path if path not in _ROOTS]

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
        if item.path.name.startswith("test_sandbox_"):       # below the test's own marks, or none of them would count
            item.add_marker(pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning"), append=False)
    if wrong:
        raise pytest.UsageError(
            "every test in native/tests carries exactly one of " + ", ".join(PLACEMENT_MARKERS) + ":\n  "
            + "\n  ".join(wrong))
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
