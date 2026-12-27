# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Does Windows let every compiled file of the app in (spec C, C7-01)? The standard library only.

A process of the self-test (``edubotics_host/selftest.py`` starts it and reads it) says one JSON object a line: ``at``, what it is about to
touch, so that a library that ends the process has its name written down; ``refused`` with Windows' own number, for a file that is missing
something, damaged or blocked by a policy; ``no_module``, for one that loads and that Python cannot import, which is no fault of the file."""

from __future__ import annotations

import contextlib
import ctypes
import importlib
import json
from pathlib import Path
import sys

HOME = Path(sys.executable).parents[1]
MODULE_NOT_FOUND = 126   # ctypes says it in words alone


def say(**fact) -> None:
    print(json.dumps(fact), flush=True)


def load_files(*folders: str, but: str | None = None) -> None:
    """Every module of the folders of the app is imported and every other library loaded, ``but`` those of one folder. An import that fails
    says nothing of the reason in a form one could rely on, so Windows is then asked for the file itself."""
    for folder in folders:
        for path in sorted((HOME / folder).rglob("*")):
            if path.suffix.lower() not in (".pyd", ".dll"):
                continue
            name, why = path.relative_to(HOME).as_posix(), ""
            if but is not None and name.startswith(but + "/"):
                continue
            say(at=name)
            with contextlib.suppress(Exception):             # a package says at its import where its libraries lie
                importlib.import_module(path.relative_to(HOME / folder).parts[0])
            if path.suffix.lower() == ".pyd":
                try:
                    importlib.import_module(".".join([*path.relative_to(HOME / folder).parent.parts, path.name.split(".")[0]]))
                    continue
                except Exception as error:   # noqa: BLE001 - a module's own reason
                    why = f"{type(error).__name__}: {error}"
            try:
                ctypes.WinDLL(str(path))
            except OSError as error:
                say(refused=name, error=getattr(error, "winerror", None) or MODULE_NOT_FOUND)
            else:
                if why:
                    say(no_module=name, why=why)
