# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a program may use is today's container's (spec C, C6-03): ``win_limits`` against ``runner_limits.py`` and the
``code_runner`` service of the compose file, number by number."""

from __future__ import annotations

from pathlib import Path
import re
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
for _root in ("native/sandbox", "native/engine"):
    sys.path.insert(0, str(REPO / _root))
from edubotics_sandbox import broker, run, texts_de, win_limits  # noqa: E402
import edubotics_sources  # noqa: E402

pytestmark = pytest.mark.depsfree
COMPOSE = REPO / "robotis_ai_setup" / "docker" / "docker-compose.yml"


def _service() -> str:
    text = COMPOSE.read_text(encoding="utf-8")
    return re.search(r"^  code_runner:\n(.*?)(?=^\S|\Z)", text, re.MULTILINE | re.DOTALL).group(1)


def _mebibytes(pattern: str) -> int:
    return int(re.search(pattern, _service(), re.MULTILINE).group(1)) * win_limits.MIB


def test_the_numbers_are_the_containers():
    runner = run.L
    assert win_limits.MEMORY_BYTES == runner.RLIMIT_AS_BYTES
    assert win_limits.MAX_PROCESSES == runner.RLIMIT_NPROC
    assert win_limits.WRITTEN_BYTES >= _mebibytes(r"^\s+- /work:size=(\d+)m,"), "a drive is no memory: more, and not without end"
    assert win_limits.JVM_RAM_BYTES == _mebibytes(r"^\s+mem_limit: (\d+)m$")
    assert win_limits.CPUS == float(re.search(r"^\s+cpus: ([\d.]+)$", _service(), re.MULTILINE).group(1))
    assert broker.CONTROL_CONNECTIONS == broker.supervisor._LISTEN_BACKLOG


def test_the_floor_of_free_bytes_is_the_recorders():
    """Below it the recorder ends an episode; a program must not have taken the last of that."""
    path = Path(edubotics_sources.abspath(edubotics_sources.SERVER_PACKAGE_PARENT), "physical_ai_server", "signal_status.py")
    assert f"DISK_CRITICAL_FLOOR_BYTES = {win_limits.FREE_FLOOR_BYTES:_}\n" in path.read_text(encoding="utf-8")


def test_each_language_has_the_memory_that_is_its_own():
    assert run.L.RLIMIT_AS_BYTES["python"] != run.L.RLIMIT_AS_BYTES["java"]
    for language, memory in run.L.RLIMIT_AS_BYTES.items():
        assert win_limits.limits(language, 4).memory == memory


def test_the_jvm_throws_before_its_job_refuses():
    """Its heap, and all it may take beside it, fit under the job's limit, or a full heap ends in a crash without a word."""
    flags = dict(re.fullmatch(r"-(Xmx|Xss|XX:\w+=)(\d+)m", flag).groups() for flag in run.L.JAVA_FLAGS
                 if re.fullmatch(r"-(Xmx|Xss|XX:\w+=)(\d+)m", flag))
    heap = int(flags["Xmx"])
    outside = heap + sum(int(flags[f"XX:{name}="]) for name in ("CompressedClassSpaceSize", "ReservedCodeCacheSize",
                                                                "MaxMetaspaceSize"))       # direct buffers: as much as the heap
    assert (heap + outside) * win_limits.MIB < win_limits.MEMORY_BYTES["java"]


@pytest.mark.parametrize("processors, rate", [(1, 10000), (2, 5000), (4, 2500), (8, 1250), (12, 833), (16, 625), (0, 10000),
                                              (100000, 1)])
def test_a_program_gets_one_processor_whatever_the_pc_has(processors, rate):
    """The Job counts in hundredths of a percent of ALL processors."""
    assert win_limits.limits("python", processors).cpu_rate == rate


def test_nothing_of_the_user_interface_and_no_way_out():
    assert win_limits.UI_LIMITS == 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x20 | 0x40 | 0x80
    assert win_limits.LIMIT_FLAGS & (0x0800 | 0x1000) == 0, "JOB_OBJECT_LIMIT_BREAKAWAY_OK, _SILENT_BREAKAWAY_OK"
    assert win_limits.LIMIT_FLAGS == 0x2000 | 0x0400 | 0x0200 | 0x0020 | 0x0008


def test_the_jvms_flags():
    assert win_limits.java_flags("C:\\r") == [
        "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8", "-Djava.io.tmpdir=C:\\r", "-Djdk.net.unixdomain.tmpdir=C:\\r",
        "-XX:MaxRAM=805306368", "-XX:-UseThreadPriorities", "-Djava.awt.headless=true", "-Duser.language=en",
        "-Duser.country=US"]
    assert "-XX:-UsePerfData" in run.L.JAVA_FLAGS, "or the JVM leaves hsperfdata in the temp folder"


def test_what_a_student_reads_is_german():
    sentences = {name: value for name, value in vars(texts_de).items() if name.endswith("_DE")}
    assert len(sentences) >= 5
    for name, sentence in sentences.items():
        assert not re.search(r"\b\w*(?:ae|oe|ue)\w*\b", sentence.replace("neue", "").replace("zuerst", "")), name
        assert sentence.endswith(".") and re.search(r"\b(?:das|der|die|den|und|bitte)\b", sentence, re.IGNORECASE), name
