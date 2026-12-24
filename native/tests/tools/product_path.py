# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The product interpreter's import path for a test and for every child it starts: ``import_roots.ROOTS``, the one list.

Imported, it puts the roots on this process's path. ``CODE`` in front of a child's source does the same there. A child that
names some of them itself finds the rest only through a developer's own ``.pth``, and GitHub's Linux machines have none:
``test_import_roots.py`` refuses one that runs a process of the app."""

from __future__ import annotations

from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[3]
if str(REPO / "native" / "packaging") not in sys.path:
    sys.path.append(str(REPO / "native" / "packaging"))
import import_roots  # noqa: E402

ROOTS = import_roots.pth_lines(REPO)
CODE = f"import sys; sys.path[:0] = {ROOTS!r}\n"
sys.path[:0] = [root for root in ROOTS if root not in sys.path]
