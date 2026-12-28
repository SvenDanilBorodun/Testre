# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a student's program may use on Windows (spec C, C6-03): the numbers of today's container (``runner_limits.py`` and
the ``code_runner`` service of the compose file, held equal by ``test_sandbox_limits.py``) in the words of a Job Object.

A Job has no word for some of them. ``RLIMIT_NOFILE``: open files are not counted. ``RLIMIT_NPROC`` counts threads too, a Job
only processes; what threads cost is held by the memory. Memory that programs share is counted by nobody
(``docs/KNOWN-ISSUES.md``).

``RLIMIT_AS`` makes an allocation fail, and so does the Job's memory limit, which counts what is committed. ``RLIMIT_FSIZE``
and the size of the container's ``/work`` have no counterpart at all: the broker looks at the disk (``run.Run._watch``).
"""

from __future__ import annotations

from typing import NamedTuple

MIB = 1024 * 1024
MEMORY_BYTES = {"python": 512 * MIB, "java": 1024 * MIB}     # runner_limits.RLIMIT_AS_BYTES
MAX_PROCESSES = 32                                               # runner_limits.RLIMIT_NPROC
WRITTEN_BYTES = 256 * MIB                                    # what a program may put on the drive
FREE_FLOOR_BYTES = 1_000_000_000                             # of the drive: below it the recorder ends an episode, so no program runs
CPUS = 1.0                                                   # the compose file's cpus
JVM_RAM_BYTES = 768 * MIB                                    # its mem_limit, what a JVM there takes for the PC's

KILL_ON_JOB_CLOSE = 0x2000
DIE_ON_UNHANDLED_EXCEPTION = 0x0400                          # no error dialog of Windows on the student's desktop
ACTIVE_PROCESS = 0x0008
JOB_MEMORY = 0x0200
PRIORITY_CLASS = 0x0020
LIMIT_FLAGS = KILL_ON_JOB_CLOSE | DIE_ON_UNHANDLED_EXCEPTION | ACTIVE_PROCESS | JOB_MEMORY | PRIORITY_CLASS
BELOW_NORMAL_PRIORITY_CLASS = 0x4000                         # a pupil's own program: behind everything else on his PC
NORMAL_PRIORITY_CLASS = 0x0020                               # the compiler: he waits for it, and it runs nothing of his
UI_LIMITS = 0x00FF                                           # every JOB_OBJECT_UILIMIT_ there is
CPU_HARD_CAP = 0x1 | 0x4                                     # ENABLE | HARD_CAP

# The JVM writes UTF-8 whatever the PC's code page, and keeps its temporary files in the run's folder. The rest is what the
# container gives a program without a word: a priority that is no priority (on Windows the highest one would be the engine's
# own), no screen, so that a window ends in the same exception instead of opening where nobody sees it, and English numbers
# and messages on every PC; only javac speaks German (runner_limits.JAVAC_GERMAN_FLAGS, last on its line).
JAVA_FLAGS = ("-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8", "-Djava.io.tmpdir={run_dir}",
              "-Djdk.net.unixdomain.tmpdir={run_dir}", f"-XX:MaxRAM={JVM_RAM_BYTES}", "-XX:-UseThreadPriorities",
              "-Djava.awt.headless=true", "-Duser.language=en", "-Duser.country=US")


class Limits(NamedTuple):
    """One run's: committed bytes, processes at a time, and the share of ALL processors in hundredths of a percent."""

    memory: int
    processes: int
    cpu_rate: int


def limits(language: str, processors: int) -> Limits:
    share = CPUS / max(1, processors)
    return Limits(MEMORY_BYTES[language], MAX_PROCESSES, max(1, min(10000, round(share * 10000))))


def java_flags(run_dir: str) -> list[str]:
    return [flag.format(run_dir=run_dir) for flag in JAVA_FLAGS]
