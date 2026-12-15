# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's one bootstrap order (spec C, C4-05; Appendix 5 revision 7).

``bootstrap.boot`` runs ``install()`` → the arm-link ``connect()`` (C4-09: before the node's imports, the arm
link's 120 s hello) → the Daten sidecar (C4-05c) → ``admit_arm_check()`` (C4-11) → the node file's import → its
unchanged ``main()``; each later package adds its step at its place, under the name ``STEPS`` gives it. The AST half
holds the order in the source; the runtime half boots the real tier with an audit hook on every import and holds
what the order is for: the first ``rclpy`` comes from the shim, and when the node file is imported the shim is first on
``sys.path``, the control channel is attached (the node's ``rclpy.init()`` reads it) and ``sys.argv`` carries the
launch's parameter files - after ``win_timing.apply()`` and the environment check of ``__main__``.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
ROBOT = ENGINE / "edubotics_robot"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(REPO / "native" / "protocol"))
from edubotics_proc import channel, spawn  # noqa: E402
import reference_paths  # noqa: E402

CHILD_TIMEOUT_S = 300   # the boot took 2.5 s on a workstation
NODE_MODULE = "physical_ai_server.physical_ai_server"
# The steps of ``boot`` in their order, each recognised by the call or import that is it.
STEPS = ("install", "connect", "sidecar", "admit_arm_check", "import_node", "main")
REQUIRED_NOW = ("install", "import_node", "main")


def _function(path: Path, name: str) -> ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def _step(statement: ast.stmt):
    """The step a top-level statement of ``boot`` is, or None."""
    if isinstance(statement, ast.ImportFrom) and statement.module == NODE_MODULE.rsplit(".", 1)[0] \
            and [alias.name for alias in statement.names] == [NODE_MODULE.rsplit(".", 1)[1]]:
        return "import_node"
    for node in ast.walk(statement):
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in ("install", "connect", "admit_arm_check", "main"):
                return name
            if "sidecar" in ast.unparse(node.func).lower():
                return "sidecar"
    return None


def boot_steps() -> list[tuple[str, int]]:
    """(step, statement index) of ``bootstrap.boot``, in source order."""
    body = _function(ROBOT / "bootstrap.py", "boot").body
    return [(step, index) for index, statement in enumerate(body) if (step := _step(statement)) is not None]


@pytest.mark.depsfree
def test_boot_runs_its_steps_in_the_one_order():
    steps = [step for step, _ in boot_steps()]
    assert set(REQUIRED_NOW) <= set(steps), steps
    assert len(steps) == len(set(steps)), steps
    assert steps == sorted(steps, key=STEPS.index), steps
    assert steps[0] == "install" and steps[-2:] == ["import_node", "main"]


@pytest.mark.depsfree
def test_the_node_is_imported_only_by_boot_and_its_main_is_the_imported_one():
    """No module of the tier imports the server package at its top (an import before ``install()`` would bind
    another ``rclpy``); ``boot`` imports the node file once and calls that module's ``main``."""
    body = _function(ROBOT / "bootstrap.py", "boot").body
    imports = [s for s in body if _step(s) == "import_node"]
    alias = imports[0].names[0].asname or imports[0].names[0].name
    main = [s for s in body if _step(s) == "main"]
    assert ast.unparse(main[0]) == f"{alias}.main()"
    for path in sorted(ROBOT.glob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.split(".")[0] in ("physical_ai_server", "rclpy") for n in names), (path.name, names)


@pytest.mark.depsfree
def test_the_entry_point_checks_the_environment_then_applies_win_timing_then_boots():
    """The refusals first (the environment, the control channel, the internal secret), then ``win_timing``, then
    the internal HTTP server (C4-06: its port goes out in ``ready``) before the boot, and its stop after it."""
    calls = []
    wanted = ("bootstrap.missing_environment", "Control.from_handle", "internal_http.read_secret", "win_timing.apply",
              "internal_http.InternalServer", "server.start", "bootstrap.boot", "server.stop")
    for node in ast.walk(_function(ROBOT / "__main__.py", "main")):
        if isinstance(node, ast.Call):
            text = ast.unparse(node.func)
            if text in wanted:
                calls.append((node.lineno, text))
    assert [text for _, text in sorted(calls)] == list(wanted)


ORDER_CHILD = """
import json, os, sys
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
engine = sys.argv.pop(1)
sys.path.insert(0, engine)
from edubotics_robot import __main__ as tier, bootstrap
from edubotics_runtime import shutdown
events = []
real_apply = tier.win_timing.apply
def apply():
    say({"step": "win_timing"})
    return real_apply()
tier.win_timing.apply = apply
seen = set()
def say(event):                       # each event the moment it happens: a wrong order fails the test at once
    events.append(event)
    sys.stdout.write("@@order@@ " + json.dumps(event) + "\\n")
    sys.stdout.flush()
def hook(event, args):
    if event != "import" or args[0] in seen or args[0] not in ("rclpy", %(node)r):
        return
    seen.add(args[0])
    say({"step": "import " + args[0], "shim_first": sys.path[0] == bootstrap.COMPAT_ROS,
         "control_attached": shutdown._configured is not None, "argv": sys.argv[1:]})
sys.addaudithook(hook)
code = tier.main(sys.argv[1:])
import rclpy
say({"step": "end", "rclpy": os.path.dirname(os.path.dirname(rclpy.__file__)) == bootstrap.COMPAT_ROS})
sys.exit(code)
""" % {"node": NODE_MODULE}


@pytest.mark.stack
def test_the_real_boot_imports_the_node_after_the_shim_the_channel_and_the_parameters(tmp_path):
    env = dict(os.environ, EDUBOTICS_ROBOT_TYPE="v1_studio", EDUBOTICS_CALIB_DIR=str(tmp_path),
               HF_HOME=str(tmp_path / "hf"), HF_HUB_DISABLE_TELEMETRY="1", HOME=str(tmp_path),
               USERPROFILE=str(tmp_path))
    parent, child_end = channel.pair()
    child = spawn.spawn_child(spawn.python_argv("-c", ORDER_CHILD, str(ENGINE), "--control", str(child_end.number)),
                              inherit_handles=[child_end.number], stdin_lines=[secrets.token_urlsafe(32)], env=env)
    child_end.close()
    stderr, events = [], []
    readers = [threading.Thread(target=lambda: stderr.extend(child.stderr.read().decode("utf-8", "replace")
                                                             .splitlines()), daemon=True),
               threading.Thread(target=lambda: events.extend(
                   json.loads(line[len(b"@@order@@ "):]) for line in iter(child.stdout.readline, b"")
                   if line.startswith(b"@@order@@ ")), daemon=True)]
    for reader in readers:
        reader.start()
    try:
        end, ready = time.monotonic() + CHILD_TIMEOUT_S, None
        while ready is None and time.monotonic() < end and child.poll() is None:
            wrong = [e for e in events if e["step"].startswith("import ")
                     and not (e["shim_first"] and e["control_attached"])]
            assert not wrong, f"the node was imported before its bootstrap was done: {wrong}"
            ready = parent.receive(0.2)
        assert ready is not None and ready["event"] == "ready", "\n".join(stderr[-40:])
        parent.send("shutdown")
        child.wait(CHILD_TIMEOUT_S)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(CHILD_TIMEOUT_S)
        for reader in readers:
            reader.join(CHILD_TIMEOUT_S)
        child.stdout.close()
        child.stderr.close()
        parent.close()
    assert child.returncode == 0, "\n".join(stderr[-40:])
    config = Path(reference_paths.abspath(reference_paths.V1_SERVER_CONFIG)).parent
    expected_argv = ["--ros-args"]
    for path in sorted(config.glob("*.yaml")):                       # the launch's list: every config file, sorted
        expected_argv += ["--params-file", os.path.realpath(path)]
    assert len(expected_argv) >= 5
    # The node file's import starts first; its own ``import rclpy`` (the tier's first) runs inside it.
    assert [event["step"] for event in events] == ["win_timing", f"import {NODE_MODULE}", "import rclpy", "end"]
    for event in events[1:3]:
        assert event["shim_first"] is True and event["control_attached"] is True, event
        assert [os.path.realpath(a) if a.endswith(".yaml") else a for a in event["argv"]] == expected_argv, event
    assert events[3]["rclpy"] is True
