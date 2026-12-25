# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware's core as Windows' compiler makes it does what it does on the chip (spec B's vectors, on the Windows leg of
the native proof).

The simulated arm is only as good as that. The chip runs every vector family of the two runners under QEMU
(``fwbuild.py --qemu-vectors``); here the same families, taken from the same list, run in this system's build and are
judged by the same function: no mismatch, and each family's hash the one its file holds. Undefined behaviour there
ends a runner at once (``hostbuild.SANITIZERS``)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "firmware" / "host"), str(NATIVE / "firmware" / "hat_a" / "tools")]
import fwbuild  # noqa: E402
import hostbuild  # noqa: E402

pytestmark = pytest.mark.windows          # on Linux ci.yml's native-tests runs the families, family by family


@pytest.fixture(scope="session", autouse=True)
def _whose_build(record_testsuite_property):
    """The leg's file says which compiler this was."""
    said = subprocess.run([hostbuild.compiler(), "--version"], capture_output=True, text=True, timeout=60)
    record_testsuite_property("C compiler", f"{hostbuild.compiler()}: {said.stdout.splitlines()[0]}")


@pytest.mark.parametrize("tracker", [0, 1])
def test_every_vector_family_of_the_chip(tracker):
    families = fwbuild.qemu_families(str(NATIVE), tracker)
    assert len(families) >= (6 if tracker else 19), "the chip's list"
    runners = {0: hostbuild.build_guards(), 1: hostbuild.build_kernel_vectors(tracker=bool(tracker))}
    said, codes, files = [], {}, {}
    for kernel, family, path in families:
        ran = hostbuild.run(runners[kernel], family, *([path] if path else []))
        said.append(ran.stdout)
        codes[family] = codes.get(family) or ran.returncode        # "info" is in both runners
        if path and family not in fwbuild.FILE_OF:
            files[family] = json.loads(Path(path).read_text("utf-8"))
    here = {**fwbuild.parse_vector_run("".join(said)), "rcs": codes}
    assert fwbuild.compare_vector_runs(here, here, files, [family for _kernel, family, _path in families]) == []


def test_the_codec_s_vectors():
    codec = hostbuild.build()
    ran = hostbuild.run(codec, "vectors", hostbuild.VECTORS)
    assert (ran.returncode, ran.stdout.strip()[-14:]) == (0, ", 0 mismatches"), ran.stdout + ran.stderr
    assert hostbuild.run(codec, "unit").returncode == 0
