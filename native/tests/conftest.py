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

* ``firmware`` — the native stack, Docker and the board's two flash images (``tools/emulated_board.py``), so it is deselected
  everywhere but where ``EDUBOTICS_FIRMWARE_IMAGES=1`` says they are there: ci.yml's ``firmware-build``, which has just built them.

* ``app`` — the app that was built: ``EDUBOTICS_APP`` names its folder (``app-<version>``), a stage or an installed one. Deselected
  everywhere but in ``.github/workflows/native-build.yml``, which builds it. ``installer`` — the same for the installers of a small app
  (``EDUBOTICS_SETUPS``, made by ``tools/small_app.py``), ``elevated`` for those an administrator tries (``EDUBOTICS_ELEVATED``), ``pupil`` for the installed app, tried as a pupil (``EDUBOTICS_INSTALLED``).

A test without one of these markers, or with two, stops the run before any test runs.

**No test asks anybody outside this computer** (``tools/own_computer.py``): whoever is asked for is refused, named, and turns the test red.

After every file ``leaves.nothing_is_left_behind`` holds what it left in the process: threads, open files, memory. A test's own
thread belongs to the test it began in (``tools/whose_threads.py``): whoever leaves one behind is red itself, and what it says later is no other's.

**An error in any of its threads turns a test red.** The broker serves every program in a thread of its own, the arm and the
station have theirs, all in the tests' process: an error of a stand-in there ends the thread, nobody hears it, and the test was
green over what never took place. A test that means such an error says so itself, for the one thread:
``@pytest.mark.filterwarnings(r"ignore:Exception in thread <name>\n:pytest.PytestUnhandledThreadExceptionWarning")``. Only
``SystemExit`` is no error, as for Python itself: it is how a stand-in ends a thread of the product; not in ``test_sandbox_*.py``,
where a program's own may not get so far.
"""

from __future__ import annotations

import gc
import os
from pathlib import Path
import runpy
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import own_computer  # noqa: E402
from leaves import nothing_is_left_behind  # noqa: E402,F401  (after every test file, for all of them)
from whose_threads import (  # noqa: E402,F401  (hooks: pytest finds them by their names)
    pytest_fixture_setup, pytest_runtest_makereport, pytest_runtest_protocol, pytest_runtest_teardown, pytest_sessionstart)

# The dev venv's path file (``make_dev_venv.sh``) names every import root of the app, GitHub's interpreters none: a test that
# needs one puts it there itself, or it is green here and red there. The staged base on Windows runs without ``site`` and
# keeps its roots, which its children need.
if not sys.flags.no_site:
    _REPO = Path(__file__).resolve().parents[2]
    _ROOTS = {str(_REPO / root) for root in runpy.run_path(str(_REPO / "native/packaging/import_roots.py"))["ROOTS"]}
    sys.path[:] = [path for path in sys.path if path not in _ROOTS]

PLACEMENT_MARKERS = ("depsfree", "stack", "windows", "linux", "reference", "firmware", "app", "installer", "elevated", "pupil")
_PLATFORM_OF_MARKER = {"windows": "win32", "linux": "linux"}
_VARIABLE_OF_MARKER = {"reference": "EDUBOTICS_REFERENCE_STACK", "firmware": "EDUBOTICS_FIRMWARE_IMAGES", "app": "EDUBOTICS_APP",
                       "installer": "EDUBOTICS_SETUPS", "elevated": "EDUBOTICS_ELEVATED", "pupil": "EDUBOTICS_INSTALLED"}
THREADS = "error::pytest.PytestUnhandledThreadExceptionWarning"


@pytest.fixture(scope="module", autouse=True)
def what_stands_is_no_garbage():
    """As the product does before its node turns: a full collection of all that the files and tests before left standing, 785 000 objects, stopped
    every thread for 0.3 s in the middle of a test that judges less, and in another one after every merge."""
    gc.collect()
    gc.freeze()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--proof-part", metavar="NAME", help="run one part of this root (native/tests/tools/proof_parts.py)")


def pytest_configure(config: pytest.Config) -> None:
    config.pluginmanager.register(own_computer)
    if part := config.getoption("--proof-part"):
        import proof_parts

        config.pluginmanager.register(proof_parts.Part(Path(__file__).resolve().parent, "native", part))
    if sys.platform == "win32":                       # nothing else there ends a test that never ends
        sys.path.insert(0, str(Path(__file__).with_name("tools")))
        import hang_guard

        config.pluginmanager.register(hang_guard)
    config.addinivalue_line("markers", "depsfree: stdlib and pytest only; runs on every interpreter")
    config.addinivalue_line("markers", "stack: needs the native stack (Python 3.13 with the native locks)")
    config.addinivalue_line("markers", "windows: the native stack on the Windows leg only")
    config.addinivalue_line("markers", "linux: the native stack on the Linux leg only")
    config.addinivalue_line("markers", "reference: the trainer's packages (EDUBOTICS_REFERENCE_STACK=1)")
    config.addinivalue_line("markers", "app: the built app (EDUBOTICS_APP names its folder)")
    config.addinivalue_line("markers", "installer: the installers of a small app (EDUBOTICS_SETUPS names their folder)")
    config.addinivalue_line("markers", "elevated: the installer for a whole PC, as an administrator (EDUBOTICS_ELEVATED=1)")
    config.addinivalue_line("markers", "pupil: the installed app (EDUBOTICS_INSTALLED names its folder)")
    config.addinivalue_line("markers", "firmware: Docker and the board's flash images (EDUBOTICS_FIRMWARE_IMAGES=1)")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    keep, drop, wrong = [], [], []
    for item in items:
        placed = [m for m in PLACEMENT_MARKERS if item.get_closest_marker(m) is not None]
        if len(placed) != 1:
            wrong.append(f"{item.nodeid}: {placed or 'no placement marker'}")
            continue
        platform, variable = _PLATFORM_OF_MARKER.get(placed[0]), _VARIABLE_OF_MARKER.get(placed[0])
        elsewhere = platform is not None and sys.platform != platform or variable is not None and os.environ.get(variable, "0") in ("", "0")
        (drop if elsewhere else keep).append(item)
        item.add_marker(pytest.mark.filterwarnings(THREADS), append=False)       # below the test's own marks, or none would count
    if wrong:
        raise pytest.UsageError(
            "every test in native/tests carries exactly one of " + ", ".join(PLACEMENT_MARKERS) + ":\n  "
            + "\n  ".join(wrong))
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
