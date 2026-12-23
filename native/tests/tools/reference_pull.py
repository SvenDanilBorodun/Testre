# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The pinned reference image (spec C, Appendix 1 A6) on this machine, before a re-check records from it."""

from __future__ import annotations

import subprocess
import time

PULL_TIMEOUT_S = 1800            # 7.2 GB
TRIES = 3                        # a registry that drops the connection once says nothing about the image


def have(image: str) -> None:
    """Pull ``image`` unless it is here. A failed pull is tried again: Docker keeps the layers it has."""
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True, check=False).returncode == 0:
        return
    for left in reversed(range(TRIES)):
        done = subprocess.run(["docker", "pull", "--platform", "linux/amd64", image], check=False,
                              timeout=PULL_TIMEOUT_S)
        if done.returncode == 0:
            return
        if left:
            time.sleep(20)
    raise RuntimeError(f"docker pull failed {TRIES} times")
