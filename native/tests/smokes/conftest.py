# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Where and as whom the smokes run (spec C, C5-08)."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest


@pytest.fixture
def user_root():
    """The native app's user root (``hf`` and ``datasets`` lie in it) of a student whose name has umlauts and a space.
    Not ``tmp_path``, which is so long that no file below it would tell anything about a school PC."""
    if sys.platform == "win32":
        import ctypes
        assert ctypes.windll.shell32.IsUserAnAdmin() == 0, "run it as a standard user: an administrator proves nothing"
    made = os.path.realpath(tempfile.mkdtemp())
    yield Path(made, "Jörg Müller")
    shutil.rmtree(made)                       # on Windows only once nothing holds a file of it any more
