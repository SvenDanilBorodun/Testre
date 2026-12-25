# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the test files that reach the agent's image load share: ``setUpModule = no_real_pull.lock``.

A mock ends with its ``with`` block, a thread the agent started does not. On 2026-12-25 one outlived its mocks and pulled
16 GB from ghcr.io on a developer's machine, in a suite that was green. Hours later a mock that was missing would have freed
„old“ images there. So there is no ``docker`` in these files at all: one stands in front of it that refuses, and a command
that would have changed something is a red test.
"""

import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from pi_agent import image_pull

_AGENTS_OWN = ("agent-", "update-", "image-pull")
_ONLY_ASKS = ("inspect ", "image inspect ", "images ", "info", "manifest inspect ", "buildx imagetools inspect ",
              "network inspect ", "network ls ", "volume ls ", "logs ", "compose -f ")
_REFUSES = '#!/bin/sh\necho "$*" >> "$(dirname "$0")/asked"\necho "there is no docker in a test" >&2\nexit 1\n'


def left_behind(patience_s=5.0):
    """Names of the agent's threads that still run; the ones about to end get ``patience_s``."""
    end = time.monotonic() + patience_s
    while True:
        names = sorted(t.name for t in threading.enumerate() if t.is_alive() and t.name.startswith(_AGENTS_OWN))
        if not names or time.monotonic() > end:
            return names
        time.sleep(0.05)


def changes(asked):
    """The commands among ``asked`` that would have changed something."""
    return [line for line in asked if not line.startswith(_ONLY_ASKS)
            or line.startswith("compose ") and not {"config", "ps", "images"} & set(line.split())]


def lock():
    folder = Path(tempfile.mkdtemp(prefix="no-docker-"))
    unittest.addModuleCleanup(shutil.rmtree, folder, True)
    (folder / "docker").write_text(_REFUSES, encoding="utf-8")
    (folder / "docker").chmod(0o755)

    def nothing_was_changed():
        names = left_behind()
        if names:
            raise AssertionError(f"these threads of the agent outlived their tests: {names}")
        asked = folder / "asked"
        would = changes(asked.read_text(encoding="utf-8").splitlines()) if asked.exists() else []
        if would:
            raise AssertionError(f"these would have changed the Docker of this machine: {sorted(set(would))}")

    unittest.addModuleCleanup(nothing_was_changed)
    for stands in (patch.object(image_pull, "pull", side_effect=AssertionError("no real pull in a test")),
                   patch.dict(os.environ, {"PATH": f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"})):
        stands.start()
        unittest.addModuleCleanup(stands.stop)
