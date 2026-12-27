# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The students' Python and Java beside a robot tier in a process of its own (spec C, C6-01).

The sandbox's broker, today's runner, the program's own process and the robot's library are the product's on every platform
(``sandbox_rig``). On Windows the wall and both pipes are real: the broker serves in the test's process, and the tier finds it by
the two names the station hands down. Elsewhere there is no such pipe between two processes, so broker, the model of the pipes and
the tier share one process (``serves``), and only the student's program has its own."""

from __future__ import annotations

import contextlib
import functools
import os
from pathlib import Path
import sys
from typing import NamedTuple

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sandbox_rig  # noqa: E402
from sandbox_rig import WINDOWS, fake_sandbox, product  # noqa: E402

needs_java = pytest.mark.skipif(not WINDOWS and sandbox_rig.java_home() is None, reason="no JDK 21 on this machine")


class Side(NamedTuple):
    """``environment``: what the tier's needs. ``begins`` and ``ends``: what is asked of the tier once it is up, and before it ends."""

    environment: dict = {}
    begins: str = "None"
    ends: str = "None"


@contextlib.contextmanager
def broker(folder: Path):
    if not WINDOWS:
        yield Side(begins=f"__import__('text_programs').serves({str(folder)!r}, {sandbox_rig.java_home()!r})",
                   ends="__import__('text_programs').serves_no_more()")
        return
    with pytest.MonkeyPatch.context() as patch, sandbox_rig.rig(patch, folder) as rig:
        yield Side({product.code_transport.PACKAGE_SID_ENV: rig.container.sid, product.code_transport.CONTROL_PIPE_ENV: rig.address})


_serving: list = []


def serves(folder: str, java_home) -> None:
    """In the tier's process, before its first program: what ``_init_code_rpc`` does on Windows."""
    import kit_tier
    from physical_ai_server.workflow import code_rpc, code_transport

    if java_home:
        os.environ["JAVA_HOME"] = java_home
    patch = pytest.MonkeyPatch()
    entered = sandbox_rig.rig(patch, Path(folder))
    rig = entered.__enter__()
    patch.setattr(code_transport, "_winapi", rig.kernel.winapi)
    code_transport._api.cache_clear()
    patch.setattr(code_transport, "listen_for_run", fake_sandbox.listen_for_run)
    patch.setenv(code_transport.PACKAGE_SID_ENV, rig.container.sid)
    patch.setenv(code_transport.CONTROL_PIPE_ENV, rig.address)
    server = kit_tier.node("physical_ai_server")._code_rpc = code_rpc.CodeRpcServer.over_pipes()
    _serving.extend((server.close, functools.partial(entered.__exit__, None, None, None), patch.undo))


def serves_no_more() -> None:
    while _serving:
        _serving.pop(0)()
