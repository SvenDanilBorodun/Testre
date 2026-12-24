# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Today's code the sandbox runs on (spec C, C6-03): the container's supervisor and its numbers, and the pipes of the code RPC.
Loaded file by file: none of the three lies in a package that is on this process's path."""

from __future__ import annotations

import importlib.util
import os
import sys

import edubotics_sources


def _load(name: str, path: str):
    """One module of today's code by its file, under the name the others import it by."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_RUNNER = edubotics_sources.abspath(edubotics_sources.CODE_RUNNER)
L = _load("runner_limits", os.path.join(_RUNNER, "runner_limits.py"))
supervisor = _load("supervisor", os.path.join(_RUNNER, "supervisor.py"))
code_transport = _load("code_transport", edubotics_sources.abspath(edubotics_sources.CODE_TRANSPORT))
