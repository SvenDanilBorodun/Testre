# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The runtime's surface and its runtime-only promises (spec C, C4-04; Appendix 1 A1 rules 2-6, R11).

* The shim serves exactly the import lines of the server package and of every file of ``edubotics_sources.py``
  (A1 rule 2); ``control_msgs`` and ``dynamixel_interfaces`` stay unserved and their importers degrade.
* No attribute call on a shimmed name that the runtime lacks (A1 rule 3): an AST scan follows the objects the
  shim hands out (``rclpy``, a ``Node`` and its subclasses' ``self``, what ``create_*``, ``get_logger``,
  ``get_clock``, ``call_async``, the executors and ``QoSProfile`` return) and holds every rclpy method called on
  them to what the runtime implements; it counts those call sites per root into
  ``fixtures/shim_callers.json`` (``EDUBOTICS_WRITE_SHIM_CALLERS=1`` rewrites it). An rclpy name the runtime does
  not serve raises ``NotImplementedError``, a name rclpy lacks too ``AttributeError``.
* The logger (A1 rule 5), the name rules (A1 rule 6), the control channel (R14), the runtime-only
  extension points (A1 rule 4), ``Publisher.publish`` from a foreign thread, and the one pacing wait of the timer
  path (R11, IDEA-C1 condition d).
"""

from __future__ import annotations

import ast
import collections
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ENGINE = REPO / "native" / "engine"
COMPAT = ENGINE / "compat_ros"
RUNTIME = ENGINE / "edubotics_runtime"
CALLERS = HERE / "fixtures" / "shim_callers.json"
API_FIXTURE = HERE / "fixtures" / "rclpy_reference" / "rclpy_api.json"
sys.path.insert(0, str(REPO / "native" / "protocol"))
sys.path.insert(0, str(ENGINE))
import edubotics_sources  # noqa: E402
import reference_paths  # noqa: E402

sys.path.insert(0, str(HERE / "tools"))
import asked_to_wait  # noqa: E402
import sink_report  # noqa: E402

CHILD_TIMEOUT_S = 120   # every child here finished within 4 s on a workstation

# Appendix 1 A1 rule 2: the import lines the shim serves; (module, None) is ``import module``.
SERVED_IMPORTS = {
    ("rclpy", None), ("rclpy.qos", None), ("rclpy.node", "Node"),
    ("rclpy.callback_groups", "MutuallyExclusiveCallbackGroup"), ("rclpy.callback_groups", "ReentrantCallbackGroup"),
    ("rclpy.executors", "SingleThreadedExecutor"), ("rclpy.executors", "MultiThreadedExecutor"),
    ("rclpy.executors", "ExternalShutdownException"), ("rclpy.qos", "QoSProfile"), ("rclpy.qos", "ReliabilityPolicy"),
    ("rclpy.qos", "DurabilityPolicy"), ("rclpy.qos", "HistoryPolicy"), ("rclpy.duration", "Duration"),
    ("rclpy.impl.implementation_singleton", "rclpy_implementation"),
    ("std_msgs.msg", "Empty"), ("std_msgs.msg", "String"), ("std_msgs.msg", "Bool"), ("std_srvs.srv", "Trigger"),
    ("std_srvs.srv", "SetBool"), ("sensor_msgs.msg", "CompressedImage"), ("sensor_msgs.msg", "JointState"),
    ("trajectory_msgs.msg", "JointTrajectory"), ("trajectory_msgs.msg", "JointTrajectoryPoint"),
    ("builtin_interfaces.msg", "Duration"), ("geometry_msgs.msg", "Twist"), ("nav_msgs.msg", "Odometry"),
}
SERVED_ANY_NAME = ("physical_ai_interfaces.msg", "physical_ai_interfaces.srv")
NOT_SERVED = ("control_msgs", "dynamixel_interfaces")
SHIMMED = ("rclpy", "std_msgs", "std_srvs", "sensor_msgs", "trajectory_msgs", "builtin_interfaces", "geometry_msgs",
           "nav_msgs", "physical_ai_interfaces", *NOT_SERVED)

# What a call on a shimmed object returns (any receiver: these names are ROS's own), and the shim's classes.
FACTORIES = {"create_publisher": "Publisher", "create_subscription": "Subscription", "create_service": "Service",
             "create_client": "Client", "create_timer": "Timer", "create_guard_condition": "GuardCondition",
             "create_node": "Node", "get_logger": "Logger", "get_clock": "Clock", "call_async": "Future",
             "get_parameter": "Parameter", "declare_parameter": "Parameter"}
# A Node's own method names, called on a receiver the scan cannot type (``self._node``, a parameter without an
# annotation): no other object of the roots has them, so the call is a node's.
NODE_METHODS = ("create_", "destroy_", "declare_parameter", "get_logger", "get_clock", "get_parameter", "has_parameter")
CLASSES = {"Node": "Node", "MultiThreadedExecutor": "Executor", "SingleThreadedExecutor": "Executor",
           "QoSProfile": "QoSProfile", "Duration": "Duration", "MutuallyExclusiveCallbackGroup": "CallbackGroup",
           "ReentrantCallbackGroup": "CallbackGroup"}


def root_files() -> list[Path]:
    """The scan's roots: every module of the server package and every file of ``edubotics_sources.py``."""
    package = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE))
    files = sorted(p for p in package.rglob("*.py") if "__pycache__" not in p.parts)
    arm_side = sorted(edubotics_sources.ARM_CONTAINER_FILES.values())
    return files + [Path(edubotics_sources.abspath(rel)) for rel in arm_side]


def _relative(path: Path) -> str:
    return path.resolve().relative_to(REPO).as_posix()


def import_lines(tree: ast.AST) -> list[tuple]:
    """(module, name or None, the node) of every absolute import of a shimmed package."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(alias.name, None, node) for alias in node.names if alias.name.split(".")[0] in SHIMMED]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module.split(".")[0] in SHIMMED:
            found += [(node.module, alias.name, node) for alias in node.names]
    return found


class FileScan:
    """The shim objects of one file and the rclpy methods called on them (flow-insensitive, per scope)."""

    def __init__(self, tree: ast.AST) -> None:
        self.module = {}            # local name -> "rclpy" (the module) or a CLASSES owner
        for module, name, node in import_lines(tree):
            if name is None:
                for alias in node.names:
                    if alias.name.split(".")[0] == "rclpy":
                        self.module[(alias.asname or alias.name).split(".")[0]] = "rclpy"
            elif module.startswith("rclpy") and name in CLASSES:
                bound = next(a.asname or a.name for a in node.names if a.name == name)
                self.module[bound] = CLASSES[name]
        self.node_classes = set()
        classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        changed = True
        while changed:
            changed = False
            for cls in classes:
                if cls.name not in self.node_classes and any(
                        self.owner(base, {}, None) == "class:Node" or getattr(base, "id", None) in self.node_classes
                        for base in cls.bases):
                    self.node_classes.add(cls.name)
                    changed = True
        self.class_attrs = collections.defaultdict(dict)
        self.calls = []             # (owner, method)
        self._scopes = []
        for cls in classes:
            for item in cls.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._scopes.append((item, cls.name))
        in_class = {id(item) for item, _ in self._scopes}
        self._scopes += [(fn, None) for fn in ast.walk(tree)
                         if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and id(fn) not in in_class]
        self._scopes.append((tree, None))
        for _ in range(3):          # self attributes assigned in one method and read in another
            for scope, cls in self._scopes:
                self._names(scope, cls)
        for scope, cls in self._scopes:
            names = self._names(scope, cls)
            for node in self._own_nodes(scope):
                if isinstance(node, ast.Call):
                    self._call(node, names, cls)

    @staticmethod
    def _own_nodes(scope):
        """The nodes of ``scope`` without those of the functions nested in it (they are scopes of their own)."""
        stack = list(ast.iter_child_nodes(scope))
        while stack:
            node = stack.pop()
            yield node
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                stack.extend(ast.iter_child_nodes(node))

    def _names(self, scope, cls) -> dict:
        names = {}
        if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for arg in scope.args.args + scope.args.kwonlyargs:
                if arg.annotation is not None and self.owner(arg.annotation, {}, None) == "class:Node":
                    names[arg.arg] = "Node"
        for node in self._own_nodes(scope):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                kind = self.owner(node.value, names, cls)
                if kind is None:
                    continue
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                    if isinstance(target, ast.Name):
                        names[target.id] = kind
                    elif (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                          and target.value.id == "self" and cls is not None):
                        self.class_attrs[cls][target.attr] = kind
        return names

    def owner(self, expr, names, cls):
        """The shim kind ``expr`` evaluates to, or ``None``."""
        if isinstance(expr, ast.Name):
            if expr.id == "self" and cls in self.node_classes:
                return "Node"
            if expr.id in names:
                return names[expr.id]
            kind = self.module.get(expr.id)
            return kind if kind == "rclpy" else (f"class:{kind}" if kind else None)
        if isinstance(expr, ast.Attribute):
            if isinstance(expr.value, ast.Name) and expr.value.id == "self" and cls is not None:
                return self.class_attrs[cls].get(expr.attr)
            if self.owner(expr.value, names, cls) == "rclpy":
                return f"class:{CLASSES[expr.attr]}" if expr.attr in CLASSES else "rclpy"
            return None
        if isinstance(expr, ast.Call):
            func = expr.func
            if isinstance(func, ast.Attribute):
                if func.attr in FACTORIES:
                    return FACTORIES[func.attr]
                if func.attr == "now" and self.owner(func.value, names, cls) == "Clock":
                    return "Time"
                kind = self.owner(func, names, cls)
                return kind[len("class:"):] if kind and kind.startswith("class:") else None
            if isinstance(func, ast.Name):
                if func.id == "super" and cls in self.node_classes:
                    return "Node"
                kind = self.owner(func, names, cls)
                return kind[len("class:"):] if kind and kind.startswith("class:") else None
        return None

    def _call(self, node: ast.Call, names, cls) -> None:
        func = node.func
        constructed = self.owner(func, names, cls)
        if constructed and constructed.startswith("class:"):
            self.calls.append((constructed[len("class:"):], "__init__"))
        elif isinstance(func, ast.Attribute):
            kind = self.owner(func.value, names, cls)
            if kind and not kind.startswith("class:"):
                self.calls.append((kind, func.attr))
            elif kind is None and func.attr.startswith(NODE_METHODS):
                self.calls.append(("Node", func.attr))


def scan(source: str) -> FileScan:
    return FileScan(ast.parse(source))


@pytest.fixture(scope="module")
def surface():
    """rclpy's names per kind (recorded in the reference) and the runtime's, from a child with the shim."""
    child = textwrap.dedent("""
        import json, sys
        sys.path[:0] = sys.argv[1:3]
        import rclpy, rclpy.qos
        from rclpy import executors, task, callback_groups
        from edubotics_runtime import clock, context, entities, guard_condition, logger, node, parameters, qos, timer
        def public(cls):
            return sorted(n for n in dir(cls) if not n.startswith("_"))
        vendored = {"Executor": public(executors.MultiThreadedExecutor) + public(executors.SingleThreadedExecutor),
                    "Future": public(task.Future),
                    "CallbackGroup": public(callback_groups.MutuallyExclusiveCallbackGroup)}
        served = {"rclpy": [n for n in vars(rclpy) if not n.startswith("_")], "Node": public(node.Node),
                  "Publisher": public(entities.Publisher), "Subscription": public(entities.Subscription),
                  "Service": public(entities.Service), "Client": public(entities.Client), "Timer": public(timer.Timer),
                  "GuardCondition": public(guard_condition.GuardCondition), "Logger": public(logger.Logger),
                  "Clock": public(clock.Clock), "Time": public(clock.Time), "Duration": public(clock.Duration),
                  "Parameter": public(parameters.Parameter), "QoSProfile": public(qos.QoSProfile),
                  "Context": public(context.Context), **vendored}
        print(json.dumps({"served": served, "vendored": vendored}))
    """)
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", child, str(COMPAT), str(ENGINE)],
                            capture_output=True, text=True, timeout=CHILD_TIMEOUT_S, check=False)
    assert result.returncode == 0, result.stderr
    runtime = json.loads(result.stdout)
    api = {kind: set(names) for kind, names in json.loads(API_FIXTURE.read_text(encoding="utf-8"))["api"].items()}
    api.update({kind: set(names) for kind, names in runtime["vendored"].items()})
    return api, {kind: set(names) for kind, names in runtime["served"].items()}


def shim_callers(api) -> dict:
    """Per root: how many calls of rclpy names on shim objects (and constructions of shim classes) it has."""
    out = {}
    for path in root_files():
        found = scan(path.read_text(encoding="utf-8"))
        names = collections.Counter(f"{kind}.{method}" for kind, method in found.calls
                                    if method == "__init__" or method in api.get(kind, ()))
        if names:
            out[_relative(path)] = {"calls": sum(names.values()), "names": dict(sorted(names.items()))}
    return out


@pytest.mark.stack
def test_the_shim_serves_exactly_the_import_lines_of_the_roots():
    lines = collections.Counter()
    unserved = []
    for path in root_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        guarded = {id(n) for node in ast.walk(tree) if isinstance(node, (ast.Try, ast.FunctionDef))
                   for n in ast.walk(node)}
        for module, name, node in import_lines(tree):
            if module.split(".")[0] in NOT_SERVED:
                unserved.append((_relative(path), module, id(node) in guarded))
                continue
            lines[(module, name)] += 1
    assert lines, "the scan found no import of a shimmed package"
    stray = {line for line in lines if line not in SERVED_IMPORTS and line[0] not in SERVED_ANY_NAME}
    assert not stray, f"import lines outside Appendix 1 A1 rule 2: {sorted(stray, key=str)}"
    assert {module for _, module, _ in unserved} == {"control_msgs.msg", "dynamixel_interfaces.srv"}
    assert all(guarded for _, _, guarded in unserved), "an unserved package is imported where its failure is not caught"
    child = textwrap.dedent("""
        import importlib, json, sys
        sys.path[:0] = sys.argv[1:3]
        failed = {}
        for module, name in json.loads(sys.argv[3]):
            try:
                loaded = importlib.import_module(module)
                if name is not None:
                    getattr(loaded, name)
            except Exception as error:
                failed[f"{module}:{name}"] = repr(error)
        for package in json.loads(sys.argv[4]):
            try:
                importlib.import_module(package)
                failed[package] = "imported"
            except ModuleNotFoundError:
                pass
        print(json.dumps(failed))
    """)
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", child, str(COMPAT), str(ENGINE),
                             json.dumps(sorted(lines, key=str)),
                             json.dumps(list(NOT_SERVED))], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {}


@pytest.mark.stack
def test_no_attribute_call_on_a_shimmed_name_that_the_runtime_lacks(surface):
    api, served = surface
    missing = collections.defaultdict(list)
    for path in root_files():
        for kind, method in scan(path.read_text(encoding="utf-8")).calls:
            if method != "__init__" and method in api.get(kind, ()) and method not in served[kind]:
                missing[f"{kind}.{method}"].append(_relative(path))
    assert not missing, f"rclpy calls the runtime does not implement: {dict(missing)}"


# The rclpy entities whose names the package reads by a literal ``getattr``/``hasattr`` (``Logger`` is left out:
# its ``info``, ``error``, ``log`` and ``name`` are read off messages and workflow contexts too).
ENTITY_OWNERS = ("Node", "Publisher", "Subscription", "Service", "Client", "Timer", "GuardCondition")


def literal_attribute_reads(tree: ast.AST) -> list[str]:
    """The names ``getattr(x, '<name>'[, default])`` and ``hasattr(x, '<name>')`` read, in source order."""
    return [node.args[1].value for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("getattr", "hasattr")
            and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)]


@pytest.mark.depsfree
def test_the_literal_attribute_scan_sees_getattr_and_hasattr():
    tree = ast.parse("getattr(node, 'count_publishers', None)\nhasattr(pub, 'get_subscription_count')\n"
                     "getattr(node, name)\nnode.getattr('x', 'y')\n")
    assert literal_attribute_reads(tree) == ["count_publishers", "get_subscription_count"]


@pytest.mark.stack
def test_no_rclpy_entity_name_read_by_getattr_that_the_runtime_lacks(surface):
    """A1 rule 3 for a name the package reads by a string: ``StudioCamera._watch_owner`` reads
    ``getattr(self._node, 'count_publishers', None)`` (release 2.41.12) and falls back on ``None``; the runtime's
    ``Node`` answered rclpy's unserved name with ``NotImplementedError``, which killed the studio camera's thread at
    boot (C4-05). Every such name of the roots that an rclpy entity has must be served by that entity here."""
    api, served = surface
    missing = collections.defaultdict(list)
    for path in root_files():
        for name in literal_attribute_reads(ast.parse(path.read_text(encoding="utf-8"))):
            for owner in ENTITY_OWNERS:
                if name in api.get(owner, ()) and name not in served[owner]:
                    missing[f"{owner}.{name}"].append(_relative(path))
    assert not missing, f"rclpy names read by getattr/hasattr that the runtime does not serve: {dict(missing)}"


@pytest.mark.stack
def test_the_shim_callers_are_recorded_per_root(surface):
    """Appendix 1 A1 rule 3: the call sites of shimmed names per root; from C5-10 on the count may only fall."""
    api, _ = surface
    counted = shim_callers(api)
    if os.environ.get("EDUBOTICS_WRITE_SHIM_CALLERS") == "1":
        CALLERS.write_text(json.dumps({"schema": "edubotics-shim-callers/1", "roots": counted,
                                       "total": sum(r["calls"] for r in counted.values())}, indent=1) + "\n",
                           encoding="utf-8")
    recorded = json.loads(CALLERS.read_text(encoding="utf-8"))
    assert recorded["total"] == sum(r["calls"] for r in recorded["roots"].values())
    assert recorded["roots"] == counted, ("the shim's call sites changed: rerun this test with "
                                          "EDUBOTICS_WRITE_SHIM_CALLERS=1 and commit "
                                          "native/tests/fixtures/shim_callers.json")
    assert set(counted) >= {_relative(Path(reference_paths.abspath(reference_paths.SERVER_NODE)))}
    assert recorded["roots"][_relative(Path(reference_paths.abspath(reference_paths.SERVER_NODE)))]["calls"] > 300


@pytest.mark.depsfree
def test_the_scan_sees_each_way_of_calling():
    """The scan follows every way the roots reach a shim object, and nothing else."""
    found = scan(textwrap.dedent("""
        import rclpy
        import rclpy.qos
        from rclpy.node import Node
        from rclpy.executors import MultiThreadedExecutor as MTE

        class Server(Node):
            def __init__(self):
                super().__init__('n')
                self._pub = self.create_publisher(String, 't', 1)
                self.get_logger().info('x')
            def go(self):
                self._pub.publish(m)
                self.helper()
                self.create_rate(1.0)

        class Deeper(Server):
            def tick(self):
                self.destroy_timer(t)

        def main(node: Node):
            rclpy.init()
            logger = node.get_logger()
            logger.log('x', 1)
            ex = MTE(num_threads=8)
            ex.spin()
            future = node.create_client(T, 's').call_async(r)
            future.done()
            stamp = node.get_clock().now()
            stamp.to_msg()
            rclpy.qos.QoSProfile(depth=1)
            ctx.log('not a shim object')
            shim.log('nor this')
            datetime.now().to_msg()
            self._node.create_timer(1.0, cb)
    """))
    assert sorted(found.calls) == sorted([
        ("Node", "__init__"), ("Node", "create_publisher"), ("Node", "get_logger"), ("Logger", "info"),
        ("Publisher", "publish"), ("Node", "helper"), ("Node", "create_rate"), ("Node", "destroy_timer"),
        ("rclpy", "init"), ("Node", "get_logger"), ("Logger", "log"), ("Executor", "__init__"), ("Executor", "spin"),
        ("Node", "create_client"), ("Client", "call_async"), ("Future", "done"), ("Node", "get_clock"),
        ("Clock", "now"), ("Time", "to_msg"), ("QoSProfile", "__init__"), ("Node", "create_timer")])


@pytest.mark.stack
def test_the_scan_fails_on_a_call_the_runtime_lacks(surface):
    api, served = surface
    calls = scan("from rclpy.node import Node\nclass N(Node):\n    def f(self):\n"
                 "        self.create_rate(1.0)\n        self.get_logger().info('x', once=True)\n"
                 "        self.get_logger().log('x', 1)\n").calls
    lacking = {(kind, method) for kind, method in calls if method in api.get(kind, ()) and method not in served[kind]}
    assert lacking == {("Node", "create_rate"), ("Logger", "log")}


@pytest.mark.stack
def test_the_refusal_tables_are_rclpys():
    """``edubotics_runtime.rclpy_api.API`` is the reference's ``dir()``, owner by owner."""
    from edubotics_runtime import rclpy_api
    recorded = json.loads(API_FIXTURE.read_text(encoding="utf-8"))["api"]
    assert {owner: sorted(names) for owner, names in rclpy_api.API.items()} == {
        owner: recorded[owner] for owner in rclpy_api.API}


def _child(code: str, *args: str, stdin=subprocess.DEVNULL, **kwargs):
    """Run ``code`` in a child interpreter with the shim on its path (``-X utf8 -I``, as the robot tier runs)."""
    prelude = f"import sys\nsys.path[:0] = [{str(COMPAT)!r}, {str(ENGINE)!r}]\n"
    return subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", prelude + textwrap.dedent(code), *args],
                          capture_output=True, text=True, timeout=CHILD_TIMEOUT_S, stdin=stdin, **kwargs)


@pytest.mark.stack
def test_an_unserved_rclpy_name_raises_not_implemented_and_an_unknown_one_attribute_error():
    result = _child("""
        import json, rclpy, rclpy.qos
        from rclpy.context import Context
        context = Context()
        rclpy.init(context=context)
        node = rclpy.create_node("refusals", context=context)
        out = {}
        for label, thing, name in (("rclpy", rclpy, "spin_until_future_complete"), ("rclpy.qos", rclpy.qos,
                                   "qos_profile_sensor_data"), ("Node", node, "create_rate"),
                                   ("Logger", node.get_logger(), "set_level"), ("Node", node, "no_such_name"),
                                   ("rclpy", rclpy, "no_such_name")):
            try:
                getattr(thing, name)
                out[f"{label}.{name}"] = "served"
            except NotImplementedError as error:
                out[f"{label}.{name}"] = "NotImplementedError: " + str(error)
            except AttributeError:
                out[f"{label}.{name}"] = "AttributeError"
        from std_msgs.msg import String
        for label, call in (("~name", lambda: node.create_publisher(String, "~x", 1)),
                            ("remap", lambda: rclpy.init(args=["x", "--ros-args", "-r", "a:=b"], context=Context())),
                            ("namespace", lambda: rclpy.create_node("ns", namespace="/robot", context=context))):
            try:
                call()
                out[label] = "accepted"
            except NotImplementedError:
                out[label] = "NotImplementedError"
        try:
            node.get_logger().info("x", throttle_duration_sec=1.0)
            out["keyword"] = "accepted"
        except TypeError:
            out["keyword"] = "TypeError"
        print(json.dumps(out))
    """)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    for name in ("rclpy.spin_until_future_complete", "rclpy.qos.qos_profile_sensor_data", "Node.create_rate",
                 "Logger.set_level"):
        assert out[name].startswith("NotImplementedError: ") and name.split(".")[-1] in out[name]
    assert out["Node.no_such_name"] == out["rclpy.no_such_name"] == "AttributeError"
    assert out["~name"] == out["remap"] == out["namespace"] == "NotImplementedError"
    assert out["keyword"] == "TypeError"


def _first_line(child: subprocess.Popen) -> bytes:
    """The child's first line of stdout, or a failure (and the child killed) when none comes in time."""
    line = {}
    reader = threading.Thread(target=lambda: line.setdefault("first", child.stdout.readline()), daemon=True)
    reader.start()
    reader.join(CHILD_TIMEOUT_S)
    if reader.is_alive():
        child.kill()
        pytest.fail(f"the child wrote no line within {CHILD_TIMEOUT_S} s: a call blocked")
    return line["first"]


LOGGER_CHILD = """
    import sys, time
    from edubotics_runtime.logger import Logger
    log = Logger("flood")
    assert log.debug("dropped") is False
    text = "x" * 200
    start = time.perf_counter()
    for number in range(3000):
        log.info(f"{number:04d} {text}")
    sys.stdout.write(f"{time.perf_counter() - start:.6f}\\n")
    sys.stdout.flush()
    sys.stdin.readline()
    time.sleep(1.0)
"""


@pytest.mark.stack
def test_3000_records_while_stderr_is_not_read_block_nobody_and_overflow_is_one_line():
    """A1 rule 5: 3 000 records (200 characters each, so a pipe holds only a few hundred) while nobody reads
    ``stderr`` return at once; the lines that do not fit are counted and reported as ONE line; DEBUG is dropped."""
    prelude = f"import sys\nsys.path[:0] = [{str(COMPAT)!r}, {str(ENGINE)!r}]\n"
    child = subprocess.Popen([sys.executable, "-X", "utf8", "-I", "-c", prelude + textwrap.dedent(LOGGER_CHILD)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        seconds = float(_first_line(child))
        child.stdin.write(b"go\n")
        child.stdin.flush()
        _, err = child.communicate(timeout=CHILD_TIMEOUT_S)
    finally:
        child.kill()
    lines = err.decode("utf-8").splitlines()
    assert child.returncode == 0, err.decode()[-2000:]
    # 3 000 non-blocking calls measured 0.06 s on a workstation; a blocked call would wait for the reader.
    assert seconds < 1.0, seconds
    # Exactly one, by the sink's accounting (sink_report.py): a pipe holds at most 64 KiB, about 290 of these lines,
    # so nobody reading stderr until the flood is over drops at least 3000 - 2001 - 290 of them, and 3000 records
    # are fewer than the 2 x (QUEUE_LINES + 1) a second overflow line needs.
    assert sink_report.violations(lines, 3000, "flood") == []
    assert sum(1 for line in lines if sink_report.NOTICE.match(line)) == 1, lines[-3:]


PENDING_CHILD = """
    import json, sys, time
    from edubotics_runtime.logger import SINK, Logger
    log = Logger("pending")
    for number in range(int(sys.argv[1])):
        log.info(f"{number:04d} " + "x" * 200)
    emitted = SINK.pending()
    end = time.monotonic() + 10
    while SINK.pending() and time.monotonic() < end:
        time.sleep(0.01)
    print(json.dumps({"emitted": emitted, "drained": SINK.pending()}), flush=True)
"""


@pytest.mark.stack
@pytest.mark.parametrize("lines", [300, 3000])
def test_pending_counts_every_line_the_sink_has_not_written(lines):
    """The writer is a daemon thread: a line it has not written when the interpreter ends is lost, so the robot tier
    waits for ``SINK.pending()`` to reach 0 before it exits. Counted: every line emitted and not yet written, and
    the overflow report of 3 000 lines (more than ``QUEUE_LINES``) until it is written too. Once the count is 0,
    every kept line and the report are on ``stderr`` although the child exits at once."""
    prelude = f"import sys\nsys.path[:0] = [{str(COMPAT)!r}, {str(ENGINE)!r}]\n"
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", prelude + textwrap.dedent(PENDING_CHILD),
                             str(lines)], capture_output=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr.decode()[-2000:]
    counts = json.loads(result.stdout)
    assert counts["drained"] == 0 and 0 < counts["emitted"] <= lines, counts
    assert sink_report.violations(result.stderr.decode("utf-8").splitlines(), lines, "pending") == []


CONTROL_CHILD = """
    import json, sys, threading, time
    from edubotics_runtime import shutdown
    events = []
    shutdown.configure(sys.stdin.buffer, on_event=events.append)
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    rclpy.init()
    node = rclpy.create_node("control")
    node.create_timer(0.01, lambda: None)
    executor = MultiThreadedExecutor(num_threads=2)
    executor.add_node(node)
    print("READY", flush=True)
    started = time.monotonic()
    executor.spin()
    print(json.dumps({"returned_after_s": time.monotonic() - started, "ok": rclpy.ok(), "events": events}), flush=True)
"""


@pytest.mark.stack
@pytest.mark.parametrize("stop", ["shutdown", "eof"])
def test_the_control_channel_ends_spin_on_shutdown_and_on_eof(stop):
    """R14 / Appendix 4 B1.3: ``shutdown`` and the end of the stream (the parent is gone) shut the context down,
    ``spin()`` returns; another event reaches ``on_event``, a line that is no event is logged and skipped."""
    prelude = f"import sys\nsys.path[:0] = [{str(COMPAT)!r}, {str(ENGINE)!r}]\n"
    child = subprocess.Popen([sys.executable, "-X", "utf8", "-I", "-c", prelude + textwrap.dedent(CONTROL_CHILD)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert _first_line(child).strip() == b"READY"
        child.stdin.write(b'{"event": "orderly_end", "force": false}\nnot json\n[1]\n')
        child.stdin.flush()
        time.sleep(0.3)
        assert child.poll() is None, "the channel stopped on an event that is not shutdown"
        if stop == "shutdown":
            child.stdin.write(b'{"event": "shutdown"}\n')
            child.stdin.flush()
        else:
            child.stdin.close()
        out, err = child.communicate(timeout=CHILD_TIMEOUT_S)
    finally:
        child.kill()
    assert child.returncode == 0, err.decode()[-2000:]
    result = json.loads(out.decode().strip().splitlines()[-1])
    assert result["ok"] is False and result["events"] == [{"event": "orderly_end", "force": False}]
    assert err.decode().count("control channel: a line that is no event was skipped") == 2


@pytest.fixture
def context():
    """A context of its own for an in-process test (the shim on this process's path, the default context untouched)."""
    for path in (str(COMPAT), str(ENGINE)):
        if path not in sys.path:
            sys.path.insert(0, path)
    import rclpy
    from rclpy.context import Context
    own = Context()
    rclpy.init(context=own)
    yield own
    own.try_shutdown()


@pytest.mark.stack
def test_publish_from_a_foreign_thread(context, record_property):
    """A1 rule 4: 10 000 publishes from a plain thread while the subscriber's executor is blocked return within 1 s
    in total and all arrive, in order. Not one of them asks to wait for anything, and that is said of every ten thousand; a busy
    workstation holds one up now and then, so there the fastest of up to five has the second (depth 10 000 for each)."""
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import QoSProfile
    from std_msgs.msg import String
    node = rclpy.create_node("foreign_publish", context=context)
    received = []
    node.create_subscription(String, "/foreign", lambda m: received.append(int(m.data)), QoSProfile(depth=50000))
    publisher = node.create_publisher(String, "/foreign", QoSProfile(depth=50000))
    release, took, waits, tries = threading.Event(), [], [], asked_to_wait.tries(5)
    node.create_timer(0.001, release.wait)
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)

    def spin():
        while not (release.is_set() and len(received) >= 10000 * len(took)):
            executor.spin_once(timeout_sec=0.05)
    spinner = threading.Thread(target=spin, daemon=True)
    spinner.start()
    time.sleep(0.2)                    # the executor is now inside the blocking timer callback

    def publish():
        message = String()
        while not took or min(took) >= 1.0 and len(took) < tries:
            with asked_to_wait.AskedToWait() as asked:
                first, start = 10000 * len(took), time.perf_counter()
                for number in range(first, first + 10000):
                    message.data = str(number)
                    publisher.publish(message)
                took.append(time.perf_counter() - start)
            waits.extend(asked.waits)
    worker = threading.Thread(target=publish, daemon=True)
    worker.start()
    worker.join(timeout=30)
    record_property("ten_thousand_s", str([round(seconds, 3) for seconds in took]))
    try:
        assert not received, "the subscriber ran while its executor was blocked"
        assert not waits, f"{len(waits)} waits, the first {waits[0]}"
        # Measured 0.03 s on a workstation (3 us per String publish, two typed copies); the bar is the spec's 1 s.
        assert took and min(took) < 1.0, took
    finally:
        release.set()
        spinner.join(timeout=60)
    executor.shutdown()
    assert received == list(range(10000 * len(took)))


@pytest.mark.stack
def test_who_asks_to_hear_a_message_at_once_hears_it_in_the_publisher_s_thread(context):
    """Before ``publish`` returns; what it has dealt with never comes a second time, and the other readers miss nothing."""
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    node = rclpy.create_node("at_once", context=context)
    queued, others, heard = [], [], []
    subscription = node.create_subscription(String, "/at_once", lambda m: queued.append(m.data), 10)
    node.create_subscription(String, "/at_once", lambda m: others.append(m.data), 10)
    publisher = node.create_publisher(String, "/at_once", 10)
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)

    def at_once(message) -> bool:
        heard.append((message.data, threading.get_ident()))
        if message.data == "broken":
            raise ValueError(message.data)
        return message.data == "mine"
    subscription.handle.at_once = at_once
    for data in ("mine", "yours"):
        publisher.publish(String(data=data))
        assert heard[-1] == (data, threading.get_ident()), "and nobody has spun yet"
    with pytest.raises(ValueError):
        publisher.publish(String(data="broken"))
    deadline = time.monotonic() + 10
    while len(others) < 2 and time.monotonic() < deadline:
        executor.spin_once(timeout_sec=0.05)
    executor.spin_once(timeout_sec=0.05)
    executor.shutdown()
    assert (queued, others) == (["yours"], ["mine", "yours"])


@pytest.mark.stack
def test_cospin_register_spins_with_the_named_node_and_leaves_with_it(context):
    """A1 rule 4: a node registered before its host exists is spun by whichever executor spins the host, never
    added itself, and leaves the executor with the host; ``Context.find_node`` finds the live host."""
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    from edubotics_runtime import cospin
    bridge = rclpy.create_node("arm_bridge", context=context)
    ticks = []
    bridge.create_timer(0.01, lambda: ticks.append(time.monotonic()))
    cospin.register(bridge, with_node="host")
    assert context.find_node("host") is None and context.find_node("arm_bridge") is bridge
    host = rclpy.create_node("host", context=context)
    assert context.find_node("host") is host
    executor = MultiThreadedExecutor(num_threads=2, context=context)
    executor.add_node(host)
    assert bridge.executor is executor
    with pytest.raises(RuntimeError, match="spins with 'host'"):
        executor.add_node(bridge)
    assert executor.get_nodes() == [host], "a registered node is never in an executor itself"
    thread = threading.Thread(target=lambda: [executor.spin_once(timeout_sec=0.05) for _ in range(20)])
    thread.start()
    thread.join(timeout=30)
    assert len(ticks) >= 5
    executor.remove_node(host)
    for _ in range(10):             # rclpy's generator still serves the ready set it took before the removal
        executor.spin_once(timeout_sec=0.02)
    time.sleep(0.1)
    before = len(ticks)
    for _ in range(20):
        executor.spin_once(timeout_sec=0.02)
    time.sleep(0.1)
    assert len(ticks) == before, "the registered node still spins after its host left the executor"
    host.destroy_node()
    assert context.find_node("host") is None
    executor.shutdown()


AT_INIT_CHILD = """
    import sys, threading
    sys.path.insert(0, sys.argv[1])
    from edubotics_robot import bootstrap
    bootstrap.install()
    import rclpy
    from edubotics_runtime import context, cospin, shutdown
    said = []
    def make():
        said.append(("made", threading.current_thread() is threading.main_thread(), context.get_default_context().ok(),
                     shutdown._configured is not None))
        rclpy.create_node("made_at_init")
    cospin.at_init(make)
    rclpy.init(args=[], context=context.Context())        # another context's start is not the tier's
    assert said == []
    shutdown.configure(iter([b'{"event": "shutdown"}']))   # a stop that is already waiting
    rclpy.init(args=[])
    assert said == [("made", True, True, True)], said      # before the channel is read, or there were no context to make it in
    rclpy.try_shutdown()
    rclpy.init(args=[])
    assert len(said) == 1, "once"
    def fails():
        raise LookupError("no arm")
    rclpy.try_shutdown()
    cospin.at_init(fails)
    try:
        rclpy.init(args=[])
    except LookupError:
        print("raised")
"""


@pytest.mark.stack
def test_what_is_made_at_init_is_there_before_main_goes_on():
    """C4-09: the command rail's subscription must exist before the server node does (R9d), and a node needs a context,
    which only ``main()`` initialises. What cannot be made ends the start: a tier without its arm would look healthy."""
    result = subprocess.run([sys.executable, "-c", textwrap.dedent(AT_INIT_CHILD), str(ENGINE)], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0 and result.stdout.split() == ["raised"], result.stderr


@pytest.mark.stack
def test_busy_workers_counts_the_callbacks_running_now(context):
    import rclpy
    from rclpy.callback_groups import ReentrantCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from edubotics_runtime import cospin
    node = rclpy.create_node("busy", context=context)
    release = threading.Event()
    entered = threading.Semaphore(0)
    started = {"n": 0}

    def block():
        if started["n"] < 3:
            started["n"] += 1
            entered.release()
            release.wait()
    node.create_timer(0.01, block, callback_group=ReentrantCallbackGroup())
    executor = MultiThreadedExecutor(num_threads=4, context=context)
    executor.add_node(node)
    thread = threading.Thread(target=executor.spin, daemon=True)
    thread.start()
    try:
        for _ in range(3):
            assert entered.acquire(timeout=10)
        assert cospin.busy_workers(executor) == 3
    finally:
        release.set()                  # a failed assertion must not leave pool threads blocked at exit
    deadline = time.monotonic() + 10
    while cospin.busy_workers(executor) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert cospin.busy_workers(executor) == 0
    executor.shutdown()


@pytest.mark.stack
def test_a_deadline_earlier_than_the_one_a_sleeper_sleeps_toward_is_served_on_time(context):
    """``time.sleep`` cannot be interrupted, so the context's deadline service gives an earlier deadline a sleeper
    of its own instead of letting it wait for the later one (deadline.py)."""
    service = context.handle.deadlines
    fired = {}
    start = time.monotonic_ns()
    service.add(start + 600_000_000, lambda: fired.setdefault("late", time.monotonic_ns()))
    time.sleep(0.05)
    service.add(start + 100_000_000, lambda: fired.setdefault("early", time.monotonic_ns()))
    time.sleep(0.8)
    assert set(fired) == {"early", "late"}
    early_ms = (fired["early"] - start) / 1e6
    # Served at 100 ms plus the sleep's overshoot (measured at most 2 ms on a workstation); never at 600 ms.
    assert 100 <= early_ms < 300, early_ms
    assert service.sleepers() <= 3


SLEEP_ONLY_CHILD = """
    import json, sys, threading, time, traceback
    timed, sleeps = [], []
    wait, sleep = threading.Condition.wait, time.sleep

    def watched_wait(self, timeout=None):
        if timeout not in (None, 0):    # 0 is a poll (the pool's idle-thread check on submit), never a wait
            timed.append("".join(traceback.format_stack(limit=4)))
        return wait(self, timeout)

    def watched_sleep(seconds):
        sleeps.append(sys._getframe(1).f_code.co_qualname)
        return sleep(seconds)
    threading.Condition.wait = watched_wait
    time.sleep = watched_sleep
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    rclpy.init()
    node = rclpy.create_node("pacing")
    calls = []
    node.create_timer(0.02, lambda: calls.append(1))
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        executor.spin_once()
    print(json.dumps({"calls": len(calls), "timed": timed, "sleeps": sorted(set(sleeps))}))
"""


@pytest.mark.stack
def test_the_timer_path_paces_with_sleep_only():
    """R11 / IDEA-C1 condition d: the vendored executor's one blocking wait is ``WaitSet.wait``, which waits
    UNTIMED, and the context's deadline threads (``DeadlineService._sleep``) wake it with ``time.sleep``. By AST:
    no runtime wait takes a timeout, ``time.sleep`` is called in exactly those two places (the deadline thread,
    and rclpy's own polling ``Client.wait_for_service``). By running a 20 ms timer: no timed condition wait, and
    every sleep is the deadline thread's."""
    sleeps, timed = [], []
    for path in sorted(RUNTIME.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr == "sleep" and getattr(node.func.value, "id", None) == "time":
                sleeps.append(path.name)
            elif (node.func.attr in ("wait", "wait_for") and (node.args or node.keywords)) or (
                    node.func.attr in ("get", "acquire", "join") and any(k.arg == "timeout" for k in node.keywords)):
                timed.append(f"{path.name}:{node.lineno}: {ast.unparse(node)}")
    assert sorted(sleeps) == ["deadline.py", "entities.py"]
    assert timed == []
    wait_set = ast.parse((RUNTIME / "wait_set.py").read_text(encoding="utf-8"))
    blocking = [n for n in ast.walk(wait_set) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "wait"
                and getattr(n.func.value, "attr", "") == "_cond"]
    assert len(blocking) == 1 and not blocking[0].args and not blocking[0].keywords
    result = _child(SLEEP_ONLY_CHILD)
    assert result.returncode == 0, result.stderr
    observed = json.loads(result.stdout)
    assert observed["calls"] >= 25, observed
    assert observed["timed"] == [], observed["timed"][:3]
    assert observed["sleeps"] == ["DeadlineService._sleep"], observed["sleeps"]


@pytest.mark.stack
def test_a_wait_set_honours_its_own_positive_timeout(context):
    """``_rclpy.WaitSet.wait(timeout)`` ends at its timeout with nothing ready, also with no timer in the set (the
    vendored executor always adds one; rcl's ``rcl_wait`` does not need it): served by the deadline threads."""
    from edubotics_runtime.guard_condition import GuardConditionHandle
    from edubotics_runtime.wait_set import WaitSet
    guard = GuardConditionHandle(context.handle)
    wait_set = WaitSet(0, 1, 0, 0, 0, 0, context.handle)
    wait_set.add_guard_condition(guard)

    def bounded_wait(timeout_ns):
        waiter = threading.Thread(target=wait_set.wait, args=(timeout_ns,), daemon=True)
        start = time.monotonic()
        waiter.start()
        waiter.join(10)
        if waiter.is_alive():
            guard.trigger_guard_condition()     # release the thread before failing
            pytest.fail("WaitSet.wait did not return")
        return time.monotonic() - start
    waited = bounded_wait(50_000_000)
    assert wait_set.get_ready_entities("guard_condition") == []
    # 50 ms plus the sleep's overshoot (measured under 2 ms on a workstation), never "until something is ready".
    assert 0.05 <= waited < 1.0, waited
    guard.trigger_guard_condition()
    bounded_wait(-1)
    assert wait_set.get_ready_entities("guard_condition") == [guard.pointer]
    with pytest.raises(RuntimeError, match="'nope' is not a known entity"):
        wait_set.get_ready_entities("nope")


@pytest.mark.stack
def test_the_sleepers_end_with_their_context(context):
    """An idle one waited for ever, and with it everything a wait still on its list belongs to. What asks after the shutdown
    (a node's last work) is served all the same, by one that ends when it is done."""
    service = context.handle.deadlines
    fired = threading.Event()

    def alive() -> list:
        return [thread for thread in threading.enumerate() if thread.name.startswith(f"edubotics-deadline-{service._name}-")]
    end, woken, go_on = time.monotonic() + 60, threading.Semaphore(0), threading.Event()
    try:
        for _ in range(3):                                   # the ones before are busy with a wake: a sleeper of its own
            service.add(time.monotonic_ns(), lambda: (woken.release(), go_on.wait(60)))
            assert woken.acquire(timeout=30)
        assert len(alive()) == service.sleepers() == 3
    finally:
        go_on.set()
    while service._idle < 3:
        assert time.monotonic() < end, service._idle
        time.sleep(0.01)
    with service._cond:                                      # one sleeps, the others wait; nobody sleeps toward the one taken back
        service.add(time.monotonic_ns() + 50_000_000, lambda: None)
        service.add(time.monotonic_ns() + 60_000_000_000, lambda: None).cancel()
    context.try_shutdown()
    while alive():
        assert time.monotonic() < end, alive()
        time.sleep(0.01)
    service.add(time.monotonic_ns() + 20_000_000, fired.set)
    assert fired.wait(10)
    while alive():
        assert time.monotonic() < end, alive()
        time.sleep(0.01)


@pytest.mark.stack
def test_a_cancelled_deadline_never_wakes(context):
    """Neither a cancelled deadline that a sleeper finds first nor one that falls due beside a live one wakes."""
    service, fired, over = context.handle.deadlines, [], threading.Event()
    at = time.monotonic_ns() + 50_000_000
    with service._cond:                                      # no sleeper looks before all of them are there, however slow this is
        service.add(at, lambda: fired.append("cancelled first")).cancel()
        service.add(at + 50_000_000, lambda: fired.append("kept"))
        service.add(at + 50_000_000, lambda: fired.append("cancelled beside it")).cancel()               # due in the same pop
        service.add(at + 50_000_000, over.set)
    assert over.wait(10) and fired == ["kept"]


@pytest.mark.stack
def test_node_names_are_unique_per_context(context):
    """INTENTIONAL, stricter than rclpy (Appendix 1 R12): real rclpy 7.1.4 lets two live nodes share a name (measured
    in the reference image: the second ``create_node("dup_name")`` returns a node), the runtime refuses the second,
    which ``Context.find_node`` and ``cospin.register`` rely on; a destroyed node's name is free again."""
    import rclpy
    first = rclpy.create_node("unique_name", context=context)
    with pytest.raises(RuntimeError, match="already exists in this context"):
        rclpy.create_node("unique_name", context=context)
    first.destroy_node()
    rclpy.create_node("unique_name", context=context).destroy_node()


@pytest.mark.stack
def test_lines_dropped_while_the_sink_drains_are_reported_once_it_has_drained(monkeypatch):
    """A1 rule 5 under load: a second flood that overflows the queue again while the writer is still draining the
    first one adds to the count, and ONE overflow line reports both, once the queue has drained."""
    for path in (str(COMPAT), str(ENGINE)):
        if path not in sys.path:
            sys.path.insert(0, path)
    from edubotics_runtime import logger
    gate, written = threading.Event(), []

    class SlowStderr:
        def write(self, text):
            gate.wait()
            time.sleep(0.0005)           # a reader slower than the flood
            written.append(text.rstrip("\n"))

        def flush(self):
            pass
    monkeypatch.setattr(sys, "stderr", SlowStderr())
    sink = logger._Sink()
    sent = 2 * (logger.QUEUE_LINES + 100)
    for number in range(sent // 2):
        sink.emit(f"first {number}")
    gate.set()
    for number in range(sent // 2):
        sink.emit(f"second {number}")
    deadline = time.monotonic() + 30
    while not any("were dropped" in line for line in written) and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.2)
    overflow = [line for line in written if "were dropped" in line]
    assert len(overflow) == 1, overflow
    assert overflow == written[-1:], "reported only once the queue had drained"
    dropped = int(overflow[0].split("]: ")[1].split()[0])
    assert dropped + len(written) - 1 == sent


def _records(*indices) -> list[str]:
    return [f"[INFO] [flood]: {index:04d} x" for index in indices]


def _notice(count: int) -> str:
    return f"[WARN] [edubotics_runtime]: {count} log lines were dropped while stderr was not read"


@pytest.mark.depsfree
def test_the_sink_judge_names_each_way_the_guarantee_breaks():
    """``sink_report.violations``, on outputs written by hand: what the sink may write passes, and each break of
    its guarantee is named (the tests above rely on the judge, so the judge is held too)."""
    judge = sink_report.violations
    assert judge(_records(*range(2002)) + [_notice(998)] + _records(*range(3000, 3005)), 3005, "flood") == []
    assert judge(_records(0, 1, 2), 3, "flood") == []
    cases = [   # (output, records emitted, what the judge must say)
        (_records(0) + [_notice(998)] + _records(*range(1, 2001)), 2999, "reported drops counted after the queue"),
        (_records(0, 1, 2, 5) + [_notice(1)] + _records(6), 7, "it was decided before the queue had drained"),
        (_records(1, 0, 2), 3, "not in emission order"),
        (_records(0, 2), 3, "2 records written + 0 reported dropped != 3 emitted"),
        (_records(0) + [_notice(1)] + _records(2), 3, "1 overflow lines for 3 records: at most 0"),
        (_records(0, 1) + ["[INFO] [other]: 0002 x"], 3, "neither a record of 'flood'"),
        (_records(0, 1, 2) + [_notice(0)], 3, "reports 0 lines"),
        (_records(0, 1, 3), 3, "outside 0..2"),
    ]
    for lines, emitted, expected in cases:
        found = judge(lines, emitted, "flood")
        assert any(expected in text for text in found), (expected, found)


class _UnreadPipe:
    """``sys.stderr`` as a pipe nobody reads while ``closed`` is set: a write blocks until it opens."""

    def __init__(self) -> None:
        self.open = threading.Event()
        self.open.set()
        self.blocked = threading.Event()
        self.lines: list[str] = []

    def write(self, text: str) -> None:
        if not self.open.is_set():
            self.blocked.set()
        self.open.wait()
        self.lines.extend(text.splitlines())

    def flush(self) -> None:
        pass


SCHEDULE_BOUND_S = 10   # every wait below took milliseconds; a schedule that cannot happen fails at this bound


def _drained(sink) -> None:
    end = time.monotonic() + SCHEDULE_BOUND_S
    while sink.pending() and time.monotonic() < end:
        time.sleep(0.01)
    assert sink.pending() == 0, "the sink did not drain"


@pytest.mark.depsfree
def test_the_overflow_line_is_decided_at_the_instant_the_queue_is_empty(monkeypatch):
    """The forced schedule of the race the fix closed: the writer has written the first record and seen the queue
    empty, and is held there while a flood fills the queue and counts drops behind it, with stderr a pipe nobody
    reads. Reading the emptiness and taking the count are ONE critical section, so the flood waits for it, the
    writer takes no count, and ONE overflow line follows the records, reporting every drop. When the writer read
    the emptiness outside the lock, it took the flood's drops as if they came before its record and reported them
    at once, and a second overflow line followed the drained queue."""
    sys.path.insert(0, str(ENGINE))
    from edubotics_runtime import logger
    pipe = _UnreadPipe()
    monkeypatch.setattr(sys, "stderr", pipe)
    sink = logger._Sink()
    held, release = threading.Event(), threading.Event()
    real_empty, armed = sink._lines.empty, [True]

    def empty():
        result = real_empty()
        if result and armed[0] and threading.current_thread().name == "edubotics-log-sink":
            armed[0] = False
            held.set()
            release.wait(SCHEDULE_BOUND_S)
        return result
    monkeypatch.setattr(sink._lines, "empty", empty)
    sink.emit("[INFO] [flood]: 0000 first")
    assert held.wait(SCHEDULE_BOUND_S), "the writer never saw the queue empty"
    pipe.open.clear()
    flood = threading.Thread(target=lambda: [sink.emit(f"[INFO] [flood]: {n:04d} x") for n in range(1, 2500)],
                             daemon=True)
    flood.start()
    flood.join(0.5)
    release.set()
    flood.join(SCHEDULE_BOUND_S)
    assert not flood.is_alive(), "an emit blocked"
    assert pipe.blocked.wait(SCHEDULE_BOUND_S), "the writer never reached the unread pipe"
    for n in range(2500, 3000):
        sink.emit(f"[INFO] [flood]: {n:04d} x")
    pipe.open.set()
    _drained(sink)
    assert sink_report.violations(pipe.lines, 3000, "flood") == []
    assert sum(1 for line in pipe.lines if sink_report.NOTICE.match(line)) == 1, pipe.lines[-3:]


@pytest.mark.depsfree
def test_a_drop_is_counted_at_the_instant_its_line_found_the_queue_full(monkeypatch):
    """The other half of the one instant: an emitter whose line found the queue full is held right there, before
    it counts the drop. Putting and counting are ONE critical section, so the writer cannot judge the queue
    meanwhile, and the drop is in the overflow line. Counted outside the lock, the writer drained the queue and
    judged it without the drop, which was then never reported."""
    import queue

    sys.path.insert(0, str(ENGINE))
    from edubotics_runtime import logger
    pipe = _UnreadPipe()
    monkeypatch.setattr(sys, "stderr", pipe)
    sink = logger._Sink()
    pipe.open.clear()
    sink.emit("[INFO] [flood]: 0000 x")
    assert pipe.blocked.wait(SCHEDULE_BOUND_S), "the writer never reached the unread pipe"
    for n in range(1, logger.QUEUE_LINES + 1):    # the writer holds record 0: the queue is now exactly full
        sink.emit(f"[INFO] [flood]: {n:04d} x")
    held, release = threading.Event(), threading.Event()
    real_put = sink._lines.put_nowait

    def put_nowait(item):
        try:
            real_put(item)
        except queue.Full:
            held.set()
            release.wait(SCHEDULE_BOUND_S)
            raise
    monkeypatch.setattr(sink._lines, "put_nowait", put_nowait)
    emitter = threading.Thread(target=sink.emit, args=(f"[INFO] [flood]: {logger.QUEUE_LINES + 1:04d} x",),
                               daemon=True)
    emitter.start()
    assert held.wait(SCHEDULE_BOUND_S), "the last record found room"
    pipe.open.set()
    # Long enough to drain the 2 001 records (milliseconds); watched on the pipe, since ``pending()`` takes the
    # lock the held emitter owns. The fixed sink writes record 0 and then waits for that lock.
    end = time.monotonic() + 1.0
    while len(pipe.lines) <= logger.QUEUE_LINES and time.monotonic() < end:
        time.sleep(0.01)
    release.set()
    emitter.join(SCHEDULE_BOUND_S)
    assert not emitter.is_alive()
    _drained(sink)
    assert sink_report.violations(pipe.lines, logger.QUEUE_LINES + 2, "flood") == []
    assert pipe.lines[-1] == "[WARN] [edubotics_runtime]: 1 log lines were dropped while stderr was not read"


@pytest.mark.depsfree
def test_pending_counts_a_line_until_it_and_its_overflow_line_are_written(monkeypatch):
    """``pending()`` reaches 0 only after the last line AND the overflow line its drain decided are on
    ``stderr``: held inside each of those writes by a pipe nobody reads, the count stays 1."""
    sys.path.insert(0, str(ENGINE))
    from edubotics_runtime import logger
    pipe = _UnreadPipe()
    monkeypatch.setattr(sys, "stderr", pipe)
    sink = logger._Sink()
    pipe.open.clear()
    sink.emit("[INFO] [one]: 0000 alone")
    assert pipe.blocked.wait(SCHEDULE_BOUND_S), "the writer never reached the unread pipe"
    assert sink.pending() == 1, "a line in the middle of its write is not pending"
    pipe.open.set()
    _drained(sink)
    assert pipe.lines == ["[INFO] [one]: 0000 alone"]

    pipe = _UnreadPipe()
    monkeypatch.setattr(sys, "stderr", pipe)
    pipe.open.clear()
    for n in range(logger.QUEUE_LINES + 2):      # one in the writer's hand, QUEUE_LINES queued, one dropped
        sink.emit(f"[INFO] [two]: {n:04d} x")
    assert pipe.blocked.wait(SCHEDULE_BOUND_S)
    held = []

    def hold_the_notice(text):
        if sink_report.NOTICE.match(text.rstrip("\n")):
            held.append(sink.pending())
        pipe.lines.extend(text.splitlines())
    monkeypatch.setattr(pipe, "write", hold_the_notice)
    pipe.open.set()
    _drained(sink)
    assert held == [1], "the overflow line was not counted while it was written"
    assert sink_report.violations(pipe.lines, logger.QUEUE_LINES + 2, "two") == []


@pytest.mark.stack
def test_a_destroyed_handle_reads_as_rclpys(context):
    """As rclpy 7.1.4 in the reference image (probed there): a destroyed timer's ``handle.pointer`` is 0, entering
    its handle raises ``InvalidHandle`` with rclpy's words, and the node keeps it in ``timers``."""
    import rclpy
    from rclpy.exceptions import InvalidHandle
    node = rclpy.create_node("destroyed_handle", context=context)
    timer = node.create_timer(1.0, lambda: None)
    assert timer.handle.pointer != 0
    timer.destroy()
    assert timer.handle.pointer == 0
    with pytest.raises(InvalidHandle, match="cannot use Destroyable because destruction was requested"):
        with timer.handle:
            pass
    assert timer in list(node.timers)
    node.destroy_node()


@pytest.mark.stack
def test_a_cancelled_timer_sets_no_deadline(context, monkeypatch):
    """rcl's ``rcl_wait`` drops a cancelled timer from the wait (jazzy ``wait.c``: ``RCL_RET_TIMER_CANCELED`` clears
    its slot, so it adds no timeout): an untimed ``spin_once`` with only a cancelled timer stays blocked, never
    waking at the timer's old time and then again and again (a busy loop of thousands of waits)."""
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from edubotics_runtime import wait_set
    waits = []
    real_wait = wait_set.WaitSet.wait

    def counted(self, timeout_ns):
        waits.append(timeout_ns)
        return real_wait(self, timeout_ns)
    monkeypatch.setattr(wait_set.WaitSet, "wait", counted)
    node = rclpy.create_node("cancelled_deadline", context=context)
    timer = node.create_timer(0.02, lambda: None)
    timer.cancel()
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)
    ended = threading.Event()
    threading.Thread(target=lambda: (executor.spin_once(), ended.set()), daemon=True).start()
    time.sleep(0.3)                    # fifteen of the timer's old periods
    assert not ended.is_set()
    # The first wait ends at once on the executor's own guard condition, which add_node triggered (vendored
    # executors.py); the second blocks.
    assert len(waits) == 2, len(waits)
    timer.reset()                      # ends the wait, so the thread does not outlive the test
    assert ended.wait(5.0)
    executor.shutdown()
    node.destroy_node()
