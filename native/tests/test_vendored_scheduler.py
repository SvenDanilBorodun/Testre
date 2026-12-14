# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The five conditions of IDEA-C1, as the owner adopted it (spec C, main file §15; Appendix 5 C4-04).

(a) Exactly ``executors.py``, ``callback_groups.py``, ``task.py`` and ``waitable.py`` are vendored, byte-identical
    to the reference image's rclpy, and the runtime never patches them while it runs.
(b) That release is the reference image's, 7.1.4; ``test_reference_drift.py`` re-checks the image itself.
(c) A shutdown is judged on BOTH sides by the package's own ``ros_shutdown.ended_by_shutdown`` alone: the
    vendored ``SingleThreadedExecutor`` raises where rclpy's raises, and the rule accepts it.
(d) ``WaitSet.wait`` blocks untimed, woken by the context's deadline threads, which sleep with ``time.sleep``
    (``test_runtime_surface.py::test_the_timer_path_paces_with_sleep_only`` names both; here: per context).
(e) No test or document claims identical behaviour under contention: the default group's starvation count is
    recorded, never compared.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ENGINE = REPO / "native" / "engine"
COMPAT = ENGINE / "compat_ros"
SHIM = COMPAT / "rclpy"
FIXTURES = HERE / "fixtures" / "rclpy_reference"
sys.path.insert(0, str(HERE / "differential"))
sys.path.insert(0, str(REPO / "native" / "protocol"))
import properties  # noqa: E402
import recorder  # noqa: E402
import reference_paths  # noqa: E402

VENDORED = ("executors.py", "callback_groups.py", "task.py", "waitable.py")
RCLPY_HEADER = "Copyright 201{} Open Source Robotics Foundation, Inc."
EDUBOTICS_HEADER = "Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved."
CHILD_TIMEOUT_S = 120   # every child here finished within 3 s on a workstation


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _recorded_digests() -> list[dict]:
    return [json.loads(path.read_text(encoding="utf-8"))["provenance"]["vendored_sha256"]
            for path in sorted(FIXTURES.glob("*.json")) if path.name != "r20_message_field_types.json"]


@pytest.mark.depsfree
def test_the_four_files_are_rclpys():
    """(a) Byte-identical to the sha256 every reference fixture recorded from the image, and to VENDORED.md."""
    recorded = _recorded_digests()
    assert len(recorded) == len(properties.SCENARIOS) + 1 and all(d == recorded[0] for d in recorded)
    assert sorted(recorded[0]) == sorted(VENDORED) == sorted(recorder.VENDORED)
    documented = (SHIM / "VENDORED.md").read_text(encoding="utf-8")
    for name in VENDORED:
        assert _sha256(SHIM / name) == recorded[0][name], f"{name} differs from rclpy 7.1.4's"
        assert f"| `{name}` | `{recorded[0][name]}` |" in documented


@pytest.mark.depsfree
def test_exactly_those_four_are_rclpys_code():
    """(a) Every other module of the shim is EduBotics' own, and no vendored file gained a modification line."""
    for path in sorted(SHIM.rglob("*.py")):
        head = path.read_text(encoding="utf-8").splitlines()[:3]
        if path.name in VENDORED and path.parent == SHIM:
            assert any(RCLPY_HEADER.format(year) in head[0] for year in (7, 8)), path.name
            assert "Licensed under the Apache License, Version 2.0" in "\n".join(head)
            assert "EduBotics" not in path.read_text(encoding="utf-8")
        else:
            assert EDUBOTICS_HEADER in head[0], f"{path.relative_to(REPO)} is not EduBotics' own"
    attributes = (REPO / ".gitattributes").read_text(encoding="utf-8")
    for name in VENDORED:
        assert f"native/engine/compat_ros/rclpy/{name}" in attributes, f"{name} is not pinned LF on checkout"


PATCH_CHILD = """
    import ast, importlib, json, sys
    sys.path[:0] = sys.argv[1:3]
    import rclpy
    from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor
    from edubotics_runtime import cospin, node, shutdown, wire   # every runtime module that could patch
    from rclpy import duration, impl, qos, utilities  # noqa: F401  (and every shim module)
    from rclpy.impl import implementation_singleton  # noqa: F401
    rclpy.init()
    n = rclpy.create_node("patch_probe")
    n.create_timer(0.01, lambda: None)
    for executor in (MultiThreadedExecutor(num_threads=2), SingleThreadedExecutor()):
        executor.add_node(n)
        for _ in range(5):
            executor.spin_once(timeout_sec=0.05)
        executor.shutdown()

    def code(value):
        for inner in (value, getattr(value, "fget", None), getattr(value, "__func__", None)):
            if hasattr(inner, "__code__"):
                return inner.__code__.co_filename
        return None
    report = {}
    for name in sys.argv[3:]:
        module = importlib.import_module(f"rclpy.{name}")
        tree = ast.parse(open(module.__file__, encoding="utf-8").read())
        expected, found = {}, {}
        for item in tree.body:
            if not isinstance(item, (ast.FunctionDef, ast.ClassDef)):
                continue
            value = getattr(module, item.name)
            if isinstance(item, ast.FunctionDef):
                expected[item.name] = None
                found[item.name] = (code(value) == module.__file__, value.__module__)
                continue
            source = sorted({f.name for f in item.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))})
            expected[item.name] = source
            members = {k: code(v) for k, v in vars(value).items() if code(v) is not None}
            ours = sorted(k for k, filename in members.items() if filename == module.__file__)
            # a member whose code lives in the engine but not in this file: a patch by the runtime (what the
            # class machinery adds, an Enum's __new__ or _generate_next_value_, lives in the standard library)
            foreign = sorted(k for k, filename in members.items()
                             if filename != module.__file__ and filename.startswith(sys.argv[2]))
            found[item.name] = (ours, foreign, value.__module__)
        report[name] = {"file": module.__file__, "expected": expected, "found": found}
    print(json.dumps(report))
"""


@pytest.mark.stack
def test_the_runtime_never_patches_the_vendored_modules():
    """(a) After the whole runtime is imported and both executors spun, every function and class the four files
    define is the one their source defines: nothing added, replaced or wrapped at run time."""
    names = [name[:-3] for name in VENDORED]
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", textwrap.dedent(PATCH_CHILD), str(COMPAT),
                             str(ENGINE), *names], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    for name in names:
        entry = report[name]
        assert Path(entry["file"]) == SHIM / f"{name}.py"
        for item, methods in entry["expected"].items():
            found = entry["found"][item]
            if methods is None:
                assert found == [True, f"rclpy.{name}"], (name, item)
            else:
                functions, foreign, module = found
                assert foreign == [] and module == f"rclpy.{name}", (name, item, foreign)
                assert set(functions) == set(methods), (name, item)


@pytest.mark.depsfree
def test_the_release_is_the_reference_images():
    """(b) Every fixture was recorded from the A6 image by digest, which ships rclpy 7.1.4 and rcl 9.2.7."""
    image = recorder.reference_image()
    assert image == ("ghcr.io/svendanilborodun/physical-ai-server"
                     "@sha256:5efe0cc2caf63bf799ab0f12595098996cadfbc6a76bc463a65295a04c64308c")
    for path in sorted(FIXTURES.glob("*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        assert fixture["image"]["ref"] == image, path.name
        if path.name != "r20_message_field_types.json":
            assert "ros-jazzy-rclpy 7.1.4-1noble.20250623.172252" in fixture["provenance"]["ros_packages"]
            assert "ros-jazzy-rcl 9.2.7-1noble.20250623.171853" in fixture["provenance"]["ros_packages"]


SHUTDOWN_CHILD = """
    import json, sys, threading, time
    sys.path[:0] = sys.argv[1:4]
    import rclpy
    from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor
    from physical_ai_server import ros_shutdown
    out = {}
    rclpy.init()
    node = rclpy.create_node("shutdown_probe")
    single = SingleThreadedExecutor()
    single.add_node(node)
    timer = threading.Timer(0.2, rclpy.get_default_context().try_shutdown)
    timer.start()
    def judged(call):
        try:
            call()
            return "returned"
        except Exception as error:
            return f"{type(error).__name__}: {str(error)[:60]} -> {ros_shutdown.ended_by_shutdown(error, rclpy.ok)}"
    out["waiting"] = judged(lambda: single.spin_once(timeout_sec=5.0))
    out["after_with_timeout"] = judged(lambda: single.spin_once(timeout_sec=0.1))
    out["after_without"] = judged(lambda: single.spin_once())
    rclpy.try_shutdown()
    rclpy.init()
    node = rclpy.create_node("shutdown_probe_multi")
    multi = MultiThreadedExecutor(num_threads=2)
    multi.add_node(node)
    threading.Timer(0.2, rclpy.get_default_context().try_shutdown).start()
    out["multi_spin"] = judged(multi.spin)
    print(json.dumps(out))
"""


@pytest.mark.stack
def test_the_vendored_single_threaded_executor_raises_where_rclpy_raises():
    """(c) Appendix 1 R14 as measured on real rclpy 7.1.4: a ``SingleThreadedExecutor`` waiting when the context
    shuts down raises ``ExternalShutdownException`` (20 of 20 when idle); every ``spin_once`` after it raises
    ``RCLError`` ("failed to create timer" with a timeout, "failed to initialize wait set" without);
    ``MultiThreadedExecutor.spin()`` returns. ``ended_by_shutdown`` accepts every one of them."""
    server = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", textwrap.dedent(SHUTDOWN_CHILD), str(COMPAT),
                             str(ENGINE), server], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["waiting"] == "ExternalShutdownException:  -> True"
    assert out["after_with_timeout"].startswith("RCLError: failed to create timer: the given context is not valid")
    assert out["after_with_timeout"].endswith("-> True")
    assert out["after_without"].startswith("RCLError: failed to initialize wait set: the given context is not")
    assert out["after_without"].endswith("-> True")
    assert out["multi_spin"] == "returned"


@pytest.mark.depsfree
def test_r14_is_judged_by_ended_by_shutdown_alone_on_both_sides():
    """(c) The scenario's child judges each loop with the package's rule, the property takes 'returned' or an
    error that rule accepted, and the reference fixture shows real rclpy raising on a shutdown."""
    child = (HERE / "differential" / "children" / "r14_main_shape.py").read_text(encoding="utf-8")
    assert "ros_shutdown.ended_by_shutdown(error, rclpy.ok)" in child
    assert properties._ended("returned") and properties._ended("RCLError accepted")
    assert not properties._ended("RCLError REJECTED") and not properties._ended("")
    reference = json.loads((FIXTURES / "r14_spin_ends_on_shutdown.json").read_text(encoding="utf-8"))
    sensor = [trial["sensor"] for trial in reference["observations"]["trials"]]
    assert any(outcome.endswith(" accepted") for outcome in sensor), "real rclpy raised on no shutdown"


DEADLINE_CHILD = """
    import json, sys, threading, time
    sys.path[:0] = sys.argv[1:3]
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    names = set()
    for index in range(2):
        context = Context()
        rclpy.init(context=context)
        node = rclpy.create_node(f"deadline_{index}", context=context)
        node.create_timer(0.02, lambda: None)
        executor = SingleThreadedExecutor(context=context)
        executor.add_node(node)
        for _ in range(3):
            executor.spin_once()
        executor.shutdown()
    print(json.dumps(sorted(t.name.rsplit("-", 1)[0] for t in threading.enumerate()
                            if t.name.startswith("edubotics-deadline"))))
"""


@pytest.mark.stack
def test_each_context_has_its_own_deadline_threads():
    """(d) The deadline threads are per context (Appendix 1 R11): two contexts' timers wake two services."""
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", textwrap.dedent(DEADLINE_CHILD), str(COMPAT),
                             str(ENGINE)], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    services = sorted(set(json.loads(result.stdout)))
    assert len(services) == 2, services


@pytest.mark.depsfree
def test_no_claim_of_identical_behaviour_under_contention():
    """(e) ``r01_default_group``'s ``service_calls_done`` is reported, never compared; the reference fixture shows
    why (real rclpy 7.1.4 on CPython 3.12 finished none of the ten calls in 1 s)."""
    reference = json.loads((FIXTURES / "r01_default_group.json").read_text(encoding="utf-8"))["observations"]
    assert "service_calls_done" in reference
    assert "service_calls_done" in properties.REPORTED["r01_default_group"](reference)
    for count in (0, 5, 10):
        assert properties.r01_default_group({**reference, "service_calls_done": count}) == \
            properties.r01_default_group(reference)
    assert "service_calls_done" not in properties.EXPECTED["r01_default_group"]
    source = (HERE / "differential" / "properties.py").read_text(encoding="utf-8")
    compared = ast.unparse(next(n for n in ast.walk(ast.parse(source))
                                if isinstance(n, ast.FunctionDef) and n.name == "r01_default_group"))
    assert "service_calls_done" not in compared
