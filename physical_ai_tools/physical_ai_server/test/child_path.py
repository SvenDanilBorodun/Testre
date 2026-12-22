#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A child interpreter's import path, set by the code the child runs (spec C, C4-01).

Not a test module. An interpreter with a ``._pth`` file beside it builds ``sys.path`` from that
file alone and ignores the environment, PYTHONPATH and PYTHONHOME included: "When the file
exists, all registry and environment variables are ignored, isolated mode is enabled"
(https://docs.python.org/3.13/library/sys_path_init.html#pth-files). The native app's interpreter
is one (``native/packaging/stage_base.ps1`` writes its ``python313._pth``), so a test that handed a
child its path through PYTHONPATH failed there: run 49104414649's
``test_tower_guard.py::test_runtime_budget_here``, ``No module named 'test_fixture_guard'``. A
child gets its path in its own code instead, which every interpreter runs alike.
"""


def with_path(code: str, *paths) -> str:
    """``code`` behind one line that puts ``paths`` first on the child's ``sys.path``.
    A Python that ships a ``sitecustomize`` (Homebrew's) has loaded its own by then: forgotten,
    so that a test's is found, never the real Hugging Face behind a fake hub that was not loaded."""
    return f'import sys; sys.path[:0] = {[str(p) for p in paths]!r}; sys.modules.pop("sitecustomize", None)\n{code}'
