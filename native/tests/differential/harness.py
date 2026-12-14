# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Runs one differential scenario on one side and prints what it observed (spec C, C4-04; Appendix 1 A3).

    python -X utf8 -I harness.py --side runtime <scenario>      the engine (compat_ros and the runtime)
    python3 harness.py --side reference <scenario>             real rclpy, inside the reference image

A scenario is ``scenarios/<id>.py`` with ``run(side) -> dict``; it imports ``rclpy…`` and message names only,
so the same file runs on both sides. ``side`` gives what differs: its ``name``, ``child(argv)`` (the command
that runs a Python child the same way, for a scenario whose subject is a process, r14) and ``stop(child)``
(what ends such a child: SIGINT under real rclpy, the control channel's ``shutdown`` event under the runtime -
Appendix 1 R14). The observations come out as ONE line, ``RESULT_MARK`` and JSON, on stdout; anything else a
scenario prints or logs is ignored. The import path is set here, in the child's own code (``-I`` ignores
PYTHONPATH, and the staged Windows interpreter's ``._pth`` ignores it too).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SCENARIOS = HERE / "scenarios"
RESULT_MARK = "@@edubotics-scenario@@ "


def _reference_paths():
    path = REPO / "native" / "protocol" / "reference_paths.py"
    spec = importlib.util.spec_from_file_location("reference_paths", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SERVER_PACKAGE_PARENT = Path(_reference_paths().abspath(_reference_paths().SERVER_PACKAGE_PARENT))


def import_path(side: str) -> list[str]:
    """What a scenario child puts first on ``sys.path``: this directory (``scenario_kit``) and the server package's
    parent on both sides (the scenarios drive its ``TimerManager``, ``parameter_utils`` and ``ros_shutdown``), and
    the engine on the runtime side."""
    paths = [str(HERE), str(SERVER_PACKAGE_PARENT)]
    if side == "runtime":
        paths = [str(REPO / "native" / "engine" / "compat_ros"), str(REPO / "native" / "engine")] + paths
    return paths


class Side:
    """What differs between the two sides for a scenario."""

    def __init__(self, name: str) -> None:
        self.name = name

    def child(self, argv: list[str], control: bool = False) -> list[str]:
        """The command that runs ``python <argv>`` on this side, with this side's import path; ``control``: the
        child's stdin is its control channel (the runtime side; ``stop`` writes to it)."""
        if self.name == "runtime":
            flags = ["--control"] if control else []
            return [sys.executable, "-X", "utf8", "-I", str(Path(__file__)), "--side", "runtime", *flags, "--exec",
                    *argv]
        return [sys.executable, str(Path(__file__)), "--side", "reference", "--exec", *argv]

    def stop(self, child: subprocess.Popen) -> None:
        """End ``child`` the way this side's product ends the node: SIGINT (ROS), or the control event."""
        if self.name == "reference":
            child.send_signal(signal.SIGINT)
        else:
            child.stdin.write(b'{"event": "shutdown"}\n')
            child.stdin.flush()


def load(scenario: str):
    path = SCENARIOS / f"{scenario}.py"
    spec = importlib.util.spec_from_file_location(scenario, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def emit(observations: dict) -> None:
    sys.stdout.write(RESULT_MARK + json.dumps(observations, sort_keys=True) + "\n")
    sys.stdout.flush()


def parse(stdout: str) -> dict:
    """The observations a scenario child printed."""
    lines = [line for line in stdout.splitlines() if line.startswith(RESULT_MARK)]
    if len(lines) != 1:
        raise ValueError(f"expected one result line, found {len(lines)}:\n{stdout[-3000:]}")
    return json.loads(lines[0][len(RESULT_MARK):])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--side", choices=("runtime", "reference"), required=True)
    parser.add_argument("--control", action="store_true",
                        help="(runtime) stdin is the control channel: rclpy.init() reads its events")
    parser.add_argument("--exec", dest="exec_argv", nargs=argparse.REMAINDER,
                        help="run this script with the side's import path instead of a scenario")
    parser.add_argument("scenario", nargs="?")
    args = parser.parse_args()
    sys.path[:0] = import_path(args.side)
    if args.control:
        from edubotics_runtime import shutdown
        shutdown.configure(sys.stdin.buffer)
    if args.exec_argv:
        script, *rest = args.exec_argv
        sys.argv = [script, *rest]
        spec = importlib.util.spec_from_file_location("__main__", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return
    emit(load(args.scenario).run(Side(args.side)))
    os._exit(0)   # a scenario's daemon threads (a blocked executor among them) must not hold the exit


if __name__ == "__main__":
    main()
