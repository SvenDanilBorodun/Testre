# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How a module of the sandbox spikes reaches a sibling (spec B, B05): ``load("pipes")`` loads
``sandbox/pipes.py`` BY PATH under the private name ``eb_spike_sandbox_pipes`` and shares it through
``sys.modules``.

The files keep the names spec B gives them (``appcontainer.py``, ``pipes.py``, ``job.py``, ...), and
those names are generic: ``pipes`` is a standard-library module on CPython 3.12, and a by-name import
binds to whichever module of that name was imported first. So no module here imports a sibling by its
own name (``test_native_spikes_sandbox.py`` holds that); only this module is imported by name.
"""

from __future__ import annotations

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = "eb_spike_sandbox_"


def load(name):
    """The sibling ``<name>.py`` of this folder, loaded once under ``eb_spike_sandbox_<name>``."""
    key = PREFIX + name
    module = sys.modules.get(key)
    if module is not None:
        return module
    path = os.path.join(HERE, name + ".py")
    if not os.path.isfile(path):
        raise ImportError(f"no sandbox module {name!r} at {path}")
    spec = importlib.util.spec_from_file_location(key, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(key, None)
        raise
    return module
