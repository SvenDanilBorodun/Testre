# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The wire inventory, the robot's half (spec C, C4-02, acceptance 1; F-17): the server package serves what
React uses.

ONE truth, ``native/tests/fixtures/wire_manifest.json``, checked from both sides: this test derives what the package
SERVES and holds it to the manifest's ``served``; ``physical_ai_manager/src/__tests__/wireInventory.test.js``
(React's half, a real parser and scope analyser, run by ci.yml's react-tests) derives what React USES and holds
it to ``used``; ``test_served_equals_used`` asserts that served equals used up to the manifest's named
exceptions, and ``test_the_react_half_runs_in_react_tests`` that React's half cannot silently disappear.

The served side is read by AST: the services of ``PhysicalAIServer._init_ros_service`` (its
``service_definitions``), ``Communicator.init_services`` and ``DatenService._wire_ros`` (a ``create_service``
anywhere else fails here), and the topic of every ``create_publisher``, with these rules:

* a relative name is resolved against the node's namespace ``/`` first (Appendix 1 A1 rule 6);
* a name held in a constant, or built as constant + literal, is resolved through the constant's one literal
  assignment;
* config-made topics: the ``leader`` entries of every ``joint_topic_list`` in the server's ``config/*.yaml``,
  the publishers ``Communicator.init_publishers`` creates from them;
* the manifest's exceptions: ``arm_side``, the SEVEN names React uses that the arm and camera side serve,
  derived here from the ``create_publisher`` / ``create_service`` names of the files
  ``native/engine/edubotics_sources.py`` lists (an f-string segment matches one ROS name segment), and
  ``allowlist``, exactly three names the package serves and React names nowhere, each with its reason;
* ``camera_topics``, the camera list React reads at run time, is the config's ``camera_topic_list`` (the robot
  side's hops pinned here, React's in its half).

Fail closed, never narrow: a name bound more than once or other than by one plain assignment (a parameter, a
loop variable, ``+=``, a ``global`` rebinding), the service table mutated, handed on, skipped in its loop or
beside a ROS name outside it, a config publisher's topic other than its loop variable, ``create_publisher`` /
``create_service`` reached through ``getattr`` or an alias, an action server or a lifecycle publisher, and the
ways ``untouched_modules`` names of writing a module a served name is read from: each fails the test instead of
being read as nothing. Not refused: ``setattr`` with a computed name on an object reached through a variable.
React's half is pinned where it loads the manifest and asserts on the real tree, and refused when a vitest
modifier, a block comment, the vitest config or a condition on ci.yml's react-tests could switch it off.

A ``stack`` test: PyYAML reads the config files and ci.yml.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import shutil
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
sys.path.insert(0, str(REPO / "native" / "engine"))
import edubotics_sources  # noqa: E402  (spec C, C4-02: the arm-container files the native packages import)
import reference_paths  # noqa: E402  (spec B §8.8: the one place naming today's product paths)

SERVER_PARENT = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
PKG = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE))
NODE_PY = Path(reference_paths.abspath(reference_paths.SERVER_NODE))
COMMUNICATOR_PY = PKG / "communication" / "communicator.py"
DATEN_SERVICE_PY = PKG / "daten" / "node_service.py"
CONFIG_DIR = SERVER_PARENT / "config"
MANIFEST = json.loads((REPO / "native" / "tests" / "fixtures" / "wire_manifest.json").read_text(encoding="utf-8"))
REACT_TEST = REPO / "physical_ai_tools" / "physical_ai_manager" / "src" / "__tests__" / "wireInventory.test.js"

# The three functions that create the package's services: (file, class, function).
SERVICE_SITES = frozenset({
    (NODE_PY, "PhysicalAIServer", "_init_ros_service"),
    (COMMUNICATOR_PY, "Communicator", "init_services"),
    (DATEN_SERVICE_PY, "DatenService", "_wire_ros"),
})
# The one function whose publishers take their topics from the config files.
CONFIG_PUBLISHERS = (COMMUNICATOR_PY, "Communicator", "init_publishers")

WILDCARD = "\0"   # one ROS name segment an f-string fills at run time
READ_FROM = set()  # every module whose constants a served name was read from
READ_NAMES = set()  # and the names of those constants


class Unresolvable(Exception):
    """A name expression this inventory cannot reduce to string literals."""


def _absolute(name):
    return name if name.startswith("/") else "/" + name


def _binders(nodes, name):
    """The nodes among ``nodes`` that bind ``name``, whichever way Python binds it."""
    out = []
    for n in nodes:
        if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del)):
            out.append(n)
        elif isinstance(n, ast.arg) and n.arg == name:
            out.append(n)
        elif isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names:
            out.append(n)
        elif isinstance(n, ast.alias) and (n.asname or n.name.split(".")[0]) == name:
            out.append(n)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name:
            out.append(n)
        elif isinstance(n, ast.ExceptHandler) and n.name == name:
            out.append(n)
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name == name:
            out.append(n)
    return out


def _plain_value(module, binders):
    """The value of ONE plain ``name = value`` statement, else None."""
    if len(binders) != 1 or not isinstance(binders[0], ast.Name):
        return None
    statement = module.parent.get(binders[0])
    if isinstance(statement, ast.Assign) and statement.targets == [binders[0]]:
        return statement.value
    return None


SERVING = frozenset({"create_publisher", "create_service"})
# What serves a name the inventory does not read at all: actions and lifecycle publishers.
UNREAD = frozenset({"ActionServer", "create_lifecycle_publisher", "LifecycleNode", "LifecyclePublisher"})
UNREAD_MODULES = ("rclpy.action", "rclpy.lifecycle")
# What runs or writes code the inventory cannot read, refused in every module it scans (none uses one).
DYNAMIC = frozenset({"exec", "eval", "compile", "builtins", "__setattr__", "__delattr__"})


def plain_serving_calls(module):
    """Refuse every way of serving a name the inventory cannot follow: ``create_publisher`` / ``create_service``
    reached other than by calling it where it is named (``getattr``, an alias, a method of that name), an
    action server and a lifecycle publisher."""
    for node in ast.walk(module.tree):
        parent = module.parent.get(node)
        if isinstance(node, ast.Attribute) and node.attr in SERVING:
            evasive = not (isinstance(parent, ast.Call) and parent.func is node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            evasive = node.value in SERVING | UNREAD
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            evasive = node.name in SERVING | UNREAD
        elif isinstance(node, ast.Name):
            evasive = node.id in SERVING | UNREAD
        elif isinstance(node, ast.Attribute):
            evasive = node.attr in UNREAD
        elif isinstance(node, ast.ImportFrom):
            evasive = (node.module or "").startswith(UNREAD_MODULES)
        elif isinstance(node, ast.Import):
            evasive = any(a.name.startswith(UNREAD_MODULES) for a in node.names)
        else:
            continue
        if evasive:
            shown = node if isinstance(node, ast.stmt) or parent is None else parent
            raise AssertionError(f"{module.path.name}:{node.lineno}: serves in a way this inventory cannot follow: "
                                 f"{ast.unparse(shown)[:120]}")


# ── the Python side: names a module creates ─────────────────────────────────────────────────────

class PyModule:
    """One Python module's AST with its module-level constants and the modules its names stand for."""

    _cache = {}

    @classmethod
    def of(cls, path):
        path = Path(path).resolve()
        if path not in cls._cache:
            cls._cache[path] = cls(path)
        return cls._cache[path]

    def __init__(self, path):
        self.path = path
        self.tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        self.parent = {c: p for p in ast.walk(self.tree) for c in ast.iter_child_nodes(p)}
        # The nodes that bind a module-level name: everything outside function and class bodies, and every
        # `global` statement (a function rebinding a module name).
        self.module_level, todo = [], list(ast.iter_child_nodes(self.tree))
        while todo:
            node = todo.pop()
            self.module_level.append(node)
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                todo.extend(ast.iter_child_nodes(node))
        self.module_level += [n for n in ast.walk(self.tree) if isinstance(n, ast.Global)]
        self.modules = {}     # local name -> path of the module it stands for
        self.imported = {}    # local name -> (module path, name in that module)
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found = self._locate(alias.name)
                    if found:
                        self._bind(self.modules, alias.asname or alias.name, found)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                for alias in node.names:
                    local = alias.asname or alias.name
                    sub = self._locate(f"{node.module}.{alias.name}")
                    base = self._locate(node.module)
                    if sub:
                        self._bind(self.modules, local, sub)
                    elif base:
                        self._bind(self.imported, local, (base, alias.name))
            elif (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                  and isinstance(node.value.func, ast.Name) and node.value.func.id == "_mod"):
                # node_service.py's loader: _mod('daten', 'contract') is physical_ai_server.daten.contract.
                package, name = (a.value for a in node.value.args)
                found = self._locate(".".join(p for p in ("physical_ai_server", package, name) if p))
                for target in node.targets:
                    self._bind(self.modules, target.id, found)

    def _locate(self, dotted):
        parts = dotted.split(".")
        base = SERVER_PARENT if parts[0] == "physical_ai_server" else self.path.parent
        path = base.joinpath(*parts).with_suffix(".py")
        return path if path.is_file() else None

    def _bind(self, table, name, value):
        if table.get(name, value) != value:
            raise AssertionError(f"{self.path.name}: {name} stands for two modules")
        table[name] = value

    def enclosing(self, node):
        """(class name, function node) around ``node``; None where there is none."""
        func = cls = None
        while node in self.parent:
            node = self.parent[node]
            if func is None and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func = node
            if cls is None and isinstance(node, ast.ClassDef):
                cls = node.name
        return cls, func

    def calls(self, attr):
        """Every ``<x>.<attr>(…)`` call with its class and function."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == attr:
                yield (node, *self.enclosing(node))

    def method(self, cls, name):
        for node in self.tree.body:
            if isinstance(node, ast.ClassDef) and node.name == cls:
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == name:
                        return item
        raise AssertionError(f"{self.path.name}: no {cls}.{name}")

    def names(self, node, func=None):
        """The strings ``node`` evaluates to (an f-string's fields as WILDCARD)."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return frozenset({node.value})
        if isinstance(node, ast.JoinedStr):
            return frozenset({"".join(v.value if isinstance(v, ast.Constant) else WILDCARD for v in node.values)})
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return frozenset(a + b for a in self.names(node.left, func) for b in self.names(node.right, func))
        if isinstance(node, ast.Name):
            if func is not None:
                binders = _binders([n for n in ast.walk(func) if n is not func], node.id)
                if binders:
                    return self.names(self._only_assignment(binders, node), func)
            return self.constant(node.id, node)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in self.modules:
            return PyModule.of(self.modules[node.value.id]).constant(node.attr, node)
        raise Unresolvable(f"{self.path.name}:{node.lineno}: {ast.unparse(node)}")

    def _only_assignment(self, binders, at):
        """The value of ``binders`` when they are ONE plain ``name = value``; a name bound twice, augmented, a
        parameter, a loop variable or bound any other way has no value this inventory can read."""
        value = _plain_value(self, binders)
        if value is None:
            raise Unresolvable(f"{self.path.name}:{at.lineno}: {ast.unparse(at)} is not bound once by `=`")
        return value

    def constant(self, name, at):
        READ_FROM.add(self.path)
        READ_NAMES.add(name)
        binders = _binders(self.module_level, name)
        if len(binders) == 1 and isinstance(binders[0], ast.alias) and name in self.imported:
            path, attr = self.imported[name]
            return PyModule.of(path).constant(attr, at)
        if binders:
            return self.names(self._only_assignment(binders, at))
        raise Unresolvable(f"{self.path.name}:{at.lineno}: {name}")


def _name_argument(call):
    if len(call.args) >= 2:
        return call.args[1]
    raise AssertionError(f"{ast.unparse(call)}: no name argument")


def _config_topics(key, pick):
    import yaml

    topics = set()
    for path in sorted(CONFIG_DIR.glob("*.yaml")):
        robots = yaml.safe_load(path.read_text(encoding="utf-8"))["physical_ai_server"]["ros__parameters"]
        for params in robots.values():
            for entry in params.get(key, []):
                name, topic = entry.split(":", 1)
                if pick(name):
                    topics.add(topic)
    assert topics, f"no config names a {key} topic"
    return frozenset(topics)


def _one_assignment(module, target, value):
    """``target = value`` is the module's only assignment to ``target`` (both as source text)."""
    found = [ast.unparse(n.value) if n.value else "" for n in ast.walk(module.tree)
             if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign))
             and any(ast.unparse(t) == target for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    assert found == [value], f"{module.path.name}: {target} is assigned {found}, not only {value}"


def config_made_topics():
    """The ``leader`` entries of every config's ``joint_topic_list``: the topics ``init_publishers`` publishes."""
    module = PyModule.of(COMMUNICATOR_PY)
    rule = ast.unparse(module.method(*CONFIG_PUBLISHERS[1:]))
    assert "'leader' in name.lower()" in rule, "init_publishers no longer picks the leader entries"
    _one_assignment(module, "self.joint_topics", "parse_topic_list_with_names(self.params['joint_topic_list'])")
    return _config_topics("joint_topic_list", lambda name: "leader" in name.lower())


def config_publisher_ok(module, call, func):
    """Whether ``call`` publishes the loop variable of ``for name, topic_name in self.joint_topics.items()``,
    bound nowhere else: the one publisher whose topic comes from the config files."""
    arg = _name_argument(call)
    if func is None or not (isinstance(arg, ast.Name) and arg.id == "topic_name"):
        return False
    binders = _binders([n for n in ast.walk(func) if n is not func], "topic_name")
    if len(binders) != 1 or not isinstance(module.parent.get(binders[0]), ast.Tuple):
        return False
    loop = module.parent.get(module.parent[binders[0]])
    return (isinstance(loop, ast.For) and loop.target is module.parent[binders[0]]
            and [getattr(e, "id", None) for e in loop.target.elts] == ["name", "topic_name"]
            and ast.unparse(loop.iter) == "self.joint_topics.items()")


TABLE_LOOP_BODY = (
    "if len(entry) == 4:\n"
    "    service_name, service_type, callback, cb_group = entry\n"
    "    self.create_service(service_type, service_name, callback, callback_group=cb_group)\n"
    "else:\n"
    "    service_name, service_type, callback = entry\n"
    "    self.create_service(service_type, service_name, callback)")


def service_table_names(module, func):
    """The names of ``_init_ros_service``'s table: ONE list literal, only ever iterated by
    ``for entry in service_definitions``, every entry unpacked into ``service_name`` (bound in no other way),
    the name each ``create_service`` there is handed."""
    inside = [n for n in ast.walk(func) if n is not func]
    table = _plain_value(module, _binders(inside, "service_definitions"))
    assert isinstance(table, ast.List), "service_definitions is not bound once, to one list literal"
    loops = []
    for n in inside:
        if isinstance(n, ast.Name) and n.id == "service_definitions" and isinstance(n.ctx, ast.Load):
            loop = module.parent.get(n)
            assert (isinstance(loop, ast.For) and loop.iter is n and isinstance(loop.target, ast.Name)
                    and loop.target.id == "entry"), "service_definitions is mutated or handed on"
            loops.append(loop)
    assert len(loops) == 1 and "\n".join(ast.unparse(s) for s in loops[0].body) == TABLE_LOOP_BODY, \
        "the table's loop is not the one that creates every entry"
    names_at = {id(e.elts[0]) for e in table.elts if isinstance(e, ast.Tuple) and e.elts}
    stray = [ast.unparse(n) for n in inside if isinstance(n, ast.Constant) and isinstance(n.value, str)
             and n.value.startswith("/") and id(n) not in names_at]
    assert not stray, f"a ROS name in the table's function outside the table: {stray}"
    assert len(_binders(inside, "entry")) == 1, "entry is bound more than once"
    for b in _binders(inside, "service_name"):
        unpack = module.parent.get(module.parent.get(b))
        assert (isinstance(module.parent.get(b), ast.Tuple) and module.parent[b].elts[0] is b
                and isinstance(unpack, ast.Assign) and ast.unparse(unpack.value) == "entry"), \
            "service_name is bound other than from the table entry"
    for call, _, f in module.calls("create_service"):
        if f is func:
            assert ast.unparse(_name_argument(call)) == "service_name", ast.unparse(call)
    names = set()
    for entry in table.elts:
        assert isinstance(entry, ast.Tuple) and entry.elts, ast.unparse(entry)
        names |= module.names(entry.elts[0], func)
    return frozenset(names)


def untouched_modules(paths, read_from, read_names):
    """No module a served name was read from is written behind the inventory's back. Refused in every module of
    ``paths``: a write (``=``, ``+=``, ``del``, a ``for`` or ``with`` target) through a module alias or
    ``sys.modules[…]``, or of an attribute named like a constant the inventory read (``read_names``), whatever
    the object; ``setattr`` / ``delattr`` on an alias or ``sys.modules``; a string literal equal to such a
    constant's name (``vars(C)['X']``, ``setattr(m, 'X', …)``); ``exec``, ``eval``, ``compile``, ``builtins``,
    ``__setattr__`` and ``__delattr__``; and ``globals()`` / ``vars()`` inside a module the inventory reads. Not
    refused: ``setattr`` with a computed name on an object reached through a variable."""
    for path in paths:
        module = PyModule.of(path)
        aliases = {name for name, target in module.modules.items() if Path(target).resolve() in read_from}
        for node in ast.walk(module.tree):
            written = isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, (ast.Store, ast.Del))
            for target in ast.walk(node) if written else ():
                if isinstance(target, ast.Attribute) and (
                        (isinstance(target.value, ast.Name) and target.value.id in aliases)
                        or (isinstance(target.value, ast.Subscript)
                            and ast.unparse(target.value.value) == "sys.modules")
                        or (target is node and target.attr in read_names)):
                    raise AssertionError(f"{module.path.name}:{node.lineno}: writes a module the inventory reads: "
                                         f"{ast.unparse(module.parent[node])[:120]}")
            if isinstance(node, ast.Constant) and node.value in read_names:
                raise AssertionError(f"{module.path.name}:{node.lineno}: names a constant the inventory reads: "
                                     f"{ast.unparse(module.parent[node])[:120]}")
            if (isinstance(node, ast.Name) and node.id in DYNAMIC) or (
                    isinstance(node, ast.Attribute) and node.attr in ("__setattr__", "__delattr__")):
                raise AssertionError(f"{module.path.name}:{node.lineno}: runs or writes code in a way this inventory "
                                     f"cannot follow: {ast.unparse(module.parent[node])[:120]}")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in ("setattr", "delattr") and node.args and (
                        (isinstance(node.args[0], ast.Name) and node.args[0].id in aliases)
                        or ast.unparse(node.args[0]).startswith("sys.modules")):
                    raise AssertionError(f"{module.path.name}:{node.lineno}: writes a module the inventory reads: "
                                         f"{ast.unparse(node)[:120]}")
                if node.func.id in ("globals", "vars") and module.path.resolve() in read_from:
                    raise AssertionError(f"{module.path.name}:{node.lineno}: globals() or vars() in a module the "
                                         f"inventory reads")


def served_names():
    """Every service and published topic of the server package, absolute."""
    names, sites = set(), set()
    for path in sorted(PKG.rglob("*.py")):
        module = PyModule.of(path)
        plain_serving_calls(module)
        for call, cls, func in module.calls("create_service"):
            site = (path, cls, func.name if func else None)
            assert site in SERVICE_SITES, f"{path.name}:{call.lineno}: a service outside the three scanned sites"
            sites.add(site)
            if func.name != "_init_ros_service":
                names |= module.names(_name_argument(call), func)
        for call, cls, func in module.calls("create_publisher"):
            site = (path, cls, func.name if func else None)
            if site == CONFIG_PUBLISHERS and config_publisher_ok(module, call, func):
                names |= config_made_topics()
            else:
                names |= module.names(_name_argument(call), func)
    assert sites == SERVICE_SITES, sorted(f"{p.name}::{c}.{f}" for p, c, f in SERVICE_SITES - sites)
    node = PyModule.of(NODE_PY)
    names |= service_table_names(node, node.method("PhysicalAIServer", "_init_ros_service"))
    untouched_modules(sorted(PKG.rglob("*.py")), READ_FROM, READ_NAMES)
    served = {_absolute(n) for n in names}
    assert not [n for n in served if WILDCARD in n], "the package serves a name only known at run time"
    return frozenset(served)


def arm_side_names():
    """What the files of ``edubotics_sources.py`` create, WILDCARD for an f-string's field."""
    names = set()
    for rel in edubotics_sources.ARM_CONTAINER_FILES.values():
        module = PyModule.of(edubotics_sources.abspath(rel))
        plain_serving_calls(module)
        for attr in ("create_publisher", "create_service"):
            for call, _, func in module.calls(attr):
                names |= {_absolute(n) for n in module.names(_name_argument(call), func)}
    untouched_modules([edubotics_sources.abspath(rel) for rel in edubotics_sources.ARM_CONTAINER_FILES.values()],
                      READ_FROM, READ_NAMES)
    return frozenset(names)


# React's half, verbatim where it loads this manifest and runs on the real tree: a vitest modifier, a weaker
# matcher or a renamed test changes one of these.
REACT_PINNED = (
    "import { describe, expect, test } from 'vitest';\n",
    "const MANIFEST_PATH = path.resolve(SRC, '../../../native/tests/fixtures/wire_manifest.json');\n"
    "const MANIFEST = JSON.parse(fs.readFileSync(MANIFEST_PATH, 'utf8'));\n",
    "const REAL = analyse(new Map(sourceFiles(SRC)), "
    "{ runtimeSites: RUNTIME_SITES, cameraTopics: MANIFEST.camera_topics });\n"
    "\n"
    "describe('the wire inventory, React half', () => {\n"
    "  test('React uses exactly the names the manifest lists', () => {\n"
    "    expect([...REAL.used].sort()).toEqual([...MANIFEST.used].sort());\n"
    "  });\n"
    "\n"
    "  test('every run-time position is met exactly once', () => {\n"
    "    expect([...REAL.met].sort()).toEqual(RUNTIME_SITES.map((s) => `${s.rel} ${s.expr}`).sort());\n"
    "  });\n"
    "\n"
    "  test('the run-time positions carry what their provenance says', () => {\n"
    "    pinProvenance(REAL);\n"
    "  });\n"
    "});\n",
)
# Every vitest way of not running a test, or of running only some: none is used anywhere in React's half.
VITEST_MODIFIER = re.compile(r"\b(?:describe|test|it|suite)\s*\.\s*(?:skip|todo|skipIf|runIf|fails|only|concurrent)\b"
                             r"|\b(?:xit|xtest|xdescribe|fit|fdescribe)\s*\(|\.skip\s*\(")
# vite.config.js's test block, its code lines, the config's last: the whole of src/, nothing excluded.
VITE_TEST_BLOCK = [
    "  test: {",
    "    environment: 'jsdom',",
    "    globals: true,",
    "    setupFiles: path.resolve(srcDir, 'setupTests.js'),",
    "    include: ['src/**/*.{test,spec}.{js,jsx}'],",
    "  },",
    "}));",
]


def react_half_runs(source, manager, ci):
    """React's half, ``source``, reads this manifest, asserts on the real tree exactly as pinned, and runs in
    ci.yml's react-tests (``ci``), which runs the whole vitest suite of ``manager``: no vitest modifier, no
    block comment past the licence header, no other vitest config, nothing the config excludes or narrows, no
    ``if:``, ``continue-on-error`` or ``needs`` on the job or its steps."""
    import yaml

    for piece in REACT_PINNED:
        assert ("\n" + source).count("\n" + piece) == 1, f"React's half does not read, once: {piece[:90]}"
    rest = source[source.index("*/") + 2:] if source.startswith("/*") else source
    assert "/*" not in rest and "*/" not in rest, "a block comment past React's half's licence header"
    modifier = VITEST_MODIFIER.search(source)
    assert modifier is None, f"a vitest modifier in React's half: {modifier and modifier.group(0)}"
    assert json.loads((manager / "package.json").read_text(encoding="utf-8"))["scripts"]["test"] == "vitest run"
    configs = sorted(p.name for p in manager.iterdir() if re.match(r"vite(st)?\.(config|workspace|projects)\.", p.name))
    assert configs == ["vite.config.js"], configs
    code = [line for line in (manager / "vite.config.js").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("//")]
    assert code.count("  test: {") == 1 and code[code.index("  test: {"):] == VITE_TEST_BLOCK, "the vitest config"
    other = [line for line in code[:code.index("  test: {")]
             if re.search(r"\b(?:root|dir|test|include|exclude|testNamePattern|projects|workspace)\s*:", line)]
    assert other == [], other
    job = yaml.safe_load(ci)["jobs"]["react-tests"]
    gates = [key for part in [job, *job["steps"]] for key in ("if", "continue-on-error", "needs") if key in part]
    assert gates == [], f"react-tests runs conditionally: {gates}"
    runs = [(step.get("working-directory"), step.get("run")) for step in job["steps"] if "run" in step]
    assert ("physical_ai_tools/physical_ai_manager", "npm test") in runs, runs


def served_by(name, created):
    """Whether ``name`` is one of ``created`` (a WILDCARD matching one name segment)."""
    return any(re.fullmatch(re.escape(c).replace(re.escape(WILDCARD), "[^/]+"), name) for c in created)


def config_camera_topics():
    """The ``camera_topic_list`` topics of every config, each as the ``/compressed`` topic it is published on."""
    return frozenset(t if t.endswith("/compressed") else t + "/compressed"
                     for t in _config_topics("camera_topic_list", lambda name: True))


def the_camera_list_is_the_config():
    """The robot side of the camera list React reads at run time: ``/image/get_available_list`` answers
    ``Communicator.camera_topics`` (the config's ``camera_topic_list``, one parse) minus ``/compressed``, or
    ``[]``. The React half pins the hops from that answer to its run-time positions."""
    comm = PyModule.of(COMMUNICATOR_PY)
    answer = comm.method("Communicator", "get_image_topic_list_callback")
    statements = [ast.unparse(n) for n in answer.body if not isinstance(n, ast.If)]
    assert statements[:2] == ["camera_topic_list = []", "for topic_name in self.camera_topics.values():\n"
                              "    topic = topic_name\n    if topic.endswith('/compressed'):\n"
                              "        topic = topic[:-11]\n    camera_topic_list.append(topic)"], statements
    written = [ast.unparse(n.value) for n in ast.walk(answer) if isinstance(n, ast.Assign)
               and [ast.unparse(t) for t in n.targets] == ["response.image_topic_list"]]
    assert sorted(written) == ["[]", "camera_topic_list"], f"the camera list answered is {written}"
    _one_assignment(comm, "self.camera_topics", "parse_topic_list_with_names(self.params['camera_topic_list'])")
    return config_camera_topics()


# ── the tests ─────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.stack
def test_served_equals_used():
    served = served_names()
    allowlist, arm_side = set(MANIFEST["allowlist"]), set(MANIFEST["arm_side"])
    used = set(MANIFEST["used"])
    created = arm_side_names()
    problems = {
        "the package serves what the manifest does not list, or the reverse": sorted(served ^ set(MANIFEST["served"])),
        "the arm and camera side's names React uses changed": sorted({n for n in used if served_by(n, created)} ^ arm_side),
        "allowlisted, the package does not serve it": sorted(allowlist - served),
        "allowlisted, React names it": sorted(allowlist & used),
        "served, React names it nowhere": sorted(served - allowlist - used),
        "React names it, nothing serves it": sorted(used - arm_side - served),
    }
    assert {what: names for what, names in problems.items() if names} == {}
    assert len(arm_side) == 7 and all(MANIFEST["allowlist"].values()), "SEVEN arm-side names, a reason per exception"


@pytest.mark.stack
def test_the_camera_list_is_the_configs():
    assert the_camera_list_is_the_config() == set(MANIFEST["camera_topics"])


@pytest.mark.stack
def test_the_react_half_runs_in_react_tests():
    """React's half derives `used`; it must exist, read this manifest, and run in ci.yml's react-tests, which runs
    the whole vitest suite, so the half cannot silently disappear."""
    react_half_runs(REACT_TEST.read_text(encoding="utf-8"), REACT_TEST.parents[2],
                    (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


@pytest.mark.stack
def test_the_react_half_cannot_be_switched_off(tmp_path):
    """Each way of keeping React's half from running, or from asserting, fails here."""
    source = REACT_TEST.read_text(encoding="utf-8")
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    config = (REACT_TEST.parents[2] / "vite.config.js").read_text(encoding="utf-8")
    first = "  test('React uses exactly the names the manifest lists', () => {"
    assertion = "expect([...REAL.used].sort()).toEqual([...MANIFEST.used].sort());"
    include = "include: ['src/**/*.{test,spec}.{js,jsx}'],"
    step = "      - name: vitest (whole suite)\n"
    pinned, modifier, comment = "does not read, once", "a vitest modifier", "a block comment"
    config_pin, conditional = "the vitest config", "runs conditionally"
    cases = {  # what: (the change, why it is refused)
        **{f"test.{m}": ({"source": source.replace(first, first.replace("test(", f"test.{m}("))}, pinned)
           for m in ("skip", "todo", "only", "fails", "concurrent")},
        **{f"test.{m}": ({"source": source.replace(first, first.replace("test(", f"test.{m}(true)("))}, pinned)
           for m in ("skipIf", "runIf")},
        "describe.skip": ({"source": source.replace("describe('the wire inventory, React half'",
                                                    "describe.skip('the wire inventory, React half'")}, pinned),
        "a weakened assertion": ({"source": source.replace(assertion, assertion.replace(
            ".toEqual([...MANIFEST.used].sort())", ".toEqual(expect.arrayContaining([...MANIFEST.used].sort()))"))},
            pinned),
        "an only elsewhere": ({"source": source.replace("describe('the reader follows every form it accepts'",
                                                        "describe.only('the reader follows every form it accepts'")},
                              modifier),
        "a skip from a hook": ({"source": source.replace("from 'vitest';\n",
                                                         "from 'vitest';\nbeforeEach((c) => { c.skip(); });\n")},
                               modifier),
        "commented out": ({"source": source.replace("const REAL = analyse", "/*\nconst REAL = analyse").replace(
            "\nconst run = (files", "\n*/\nconst run = (files")}, comment),
        "a vite exclude": ({"vite.config.js": config.replace(
            include, include + "\n    exclude: ['src/__tests__/wireInventory.test.js'],")}, config_pin),
        "a narrower include": ({"vite.config.js": config.replace(include, include.replace("src/**", "src/hooks/**"))},
                               config_pin),
        "another root": ({"vite.config.js": config.replace("  server: {", "  root: 'src/hooks',\n  server: {")},
                         "root"),
        "a vitest config": ({"vitest.config.js": "export default { test: { include: ['x'] } };\n"}, "vitest.config"),
        "a step continue-on-error": ({"ci": ci.replace(step, step + "        continue-on-error: true\n")}, conditional),
        "a step if": ({"ci": ci.replace(step, step + "        if: false\n")}, conditional),
        "the job if": ({"ci": ci.replace("  react-tests:\n", "  react-tests:\n    if: false\n")}, conditional),
        "the job continue-on-error": ({"ci": ci.replace("  react-tests:\n",
                                                        "  react-tests:\n    continue-on-error: true\n")}, conditional),
    }
    for what, (change, why) in [("nothing", ({}, None))] + list(cases.items()):
        manager = tmp_path / what.replace(" ", "_")
        manager.mkdir()
        for name in ("package.json", "vite.config.js"):
            shutil.copy(REACT_TEST.parents[2] / name, manager / name)
        for name, text in change.items():
            if name not in ("source", "ci"):
                (manager / name).write_text(text, encoding="utf-8")
        args = (change.get("source", source), manager, change.get("ci", ci))
        if why is None:
            react_half_runs(*args)
            continue
        assert all(text != {"source": source, "ci": ci, "vite.config.js": config}.get(name)
                   for name, text in change.items()), f"{what}: the change does not apply"
        with pytest.raises(AssertionError, match=re.escape(why)):
            react_half_runs(*args)


@pytest.mark.stack
def test_edubotics_sources_lists_files_that_exist():
    assert edubotics_sources.ARM_CONTAINER_FILES
    for name, rel in edubotics_sources.ARM_CONTAINER_FILES.items():
        assert getattr(edubotics_sources, name) == rel
        assert "\\" not in rel and not Path(rel).is_absolute()
        assert Path(edubotics_sources.abspath(rel)).is_file(), rel


def _py(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return PyModule.of(path)


@pytest.mark.stack
def test_the_python_reader_sees_each_naming_form(tmp_path):
    (tmp_path / "consts.py").write_text("TOPIC = '/edubotics/x'\n", encoding="utf-8")
    module = _py(tmp_path, "node.py", (
        "import consts\n"
        "BASE = '/a'\n"
        "class N:\n"
        "    def f(self, n):\n"
        "        n.create_publisher(T, 'heartbeat', 1)\n"
        "        n.create_publisher(T, BASE + '/compressed', 1)\n"
        "        n.create_publisher(T, consts.TOPIC, 1)\n"
        "        topic = f'/{n}/image_raw/compressed'\n"
        "        n.create_publisher(T, topic, 1)\n"
        "        n.create_publisher(T, self.topic, 1)\n"))
    calls = [(call, func) for call, _, func in module.calls("create_publisher")]
    got = [{_absolute(x) for x in module.names(_name_argument(c), f)} for c, f in calls[:4]]
    assert got == [{"/heartbeat"}, {"/a/compressed"}, {"/edubotics/x"}, {"/" + WILDCARD + "/image_raw/compressed"}]
    assert served_by("/scene/image_raw/compressed", got[3])
    assert not served_by("/a/b/image_raw/compressed", got[3])
    with pytest.raises(Unresolvable):
        module.names(_name_argument(calls[4][0]), calls[4][1])


@pytest.mark.stack
def test_the_python_reader_refuses_what_it_cannot_follow(tmp_path):
    module = _py(tmp_path, "twice.py", (
        "class N:\n"
        "    def f(self, n):\n"
        "        hb = '/heartbeat'\n"
        "        hb += '_x'\n"
        "        n.create_publisher(T, hb, 1)\n"
        "    def g(self, n):\n"
        "        t = '/a'\n"
        "        t = '/b'\n"
        "        n.create_publisher(T, t, 1)\n"
        "    def h(self, n, topic):\n"
        "        n.create_publisher(T, topic, 1)\n"))
    for call, func in [(c, f) for c, _, f in module.calls("create_publisher")]:
        with pytest.raises(Unresolvable):
            module.names(_name_argument(call), func)
    for text in ("class A:\n    def f(self):\n        getattr(self, 'create_publisher')(T, '/g', 1)\n",
                 "class A:\n    def f(self):\n        make = self.create_service\n        make(T, '/m', cb)\n",
                 "from rclpy.action import ActionServer\n"
                 "class A:\n    def f(self):\n        ActionServer(self, Act, '/a', cb)\n",
                 "class A:\n    def f(self):\n        self.create_lifecycle_publisher(T, '/lc', 1)\n",
                 "from rclpy.lifecycle import LifecycleNode\n"):
        with pytest.raises(AssertionError, match="cannot follow"):
            plain_serving_calls(_py(tmp_path, "evasive.py", text))
        PyModule._cache.clear()


@pytest.mark.stack
def test_the_service_table_is_one_literal_only_iterated(tmp_path):
    base = (
        "class P:\n"
        "    def _init_ros_service(self):\n"
        "        service_definitions = [('/a', T, cb), ('/b', T, cb, g)]\n"
        "{extra}"
        "        for entry in service_definitions:\n"
        "{inside}"
        "            if len(entry) == 4:\n"
        "                service_name, service_type, callback, cb_group = entry\n"
        "                self.create_service(service_type, service_name, callback, callback_group=cb_group)\n"
        "            else:\n"
        "                service_name, service_type, callback = entry\n"
        "                self.create_service(service_type, service_name, callback)\n")
    module = _py(tmp_path, "ok.py", base.format(extra="", inside=""))
    assert service_table_names(module, module.method("P", "_init_ros_service")) == {"/a", "/b"}
    for extra, inside in [(e, "") for e in ("        service_definitions.append(('/c', T, cb))\n",
                  "        service_definitions += [('/c', T, cb)]\n",
                  "        service_definitions[0] = ('/c', T, cb)\n",
                  "        service_definitions = service_definitions + [('/c', T, cb)]\n",
                  "        register(service_definitions)\n",
                  "        service_name = '/c'\n",
                  "        extra = {'/c': cb}\n")] + [
            ("", "            if entry[0] == '/a':\n                continue\n"),
            ("", "            if entry[0] == '/a':\n                break\n")]:
        PyModule._cache.clear()
        module = _py(tmp_path, "mutated.py", base.format(extra=extra, inside=inside))
        with pytest.raises(AssertionError, match="service_definitions|service_name|table"):
            service_table_names(module, module.method("P", "_init_ros_service"))


@pytest.mark.stack
def test_a_module_the_inventory_reads_is_written_nowhere(tmp_path):
    contract, user = tmp_path / "contract.py", tmp_path / "user.py"
    for code in ("import contract\ncontract.STATE = '/x'\n",
                 "import contract\ncontract.STATE += 'x'\n",
                 "import contract\nsetattr(contract, 'STATE', '/x')\n",
                 "import contract\ndel contract.STATE\n",
                 "import sys\nsys.modules['contract'].STATE = '/x'\n",
                 "import sys\nm = sys.modules['contract']\nm.STATE = '/x'\n",
                 "import importlib\nimportlib.import_module('contract').STATE = '/x'\n",
                 "import contract\nfor contract.STATE in ['/x']:\n    pass\n",
                 "import contract\nvars(contract)['STATE'] = '/x'\n",
                 "import contract\ncontract.__setattr__('STATE', '/x')\n",
                 "import contract\nobject.__setattr__(contract, 'ST' 'ATE', '/x')\n",
                 "import contract\nexec(\"contract.STATE = '/x'\")\n",
                 "import contract\neval(compile(\"setattr(contract, 'ST' + 'ATE', '/x')\", 'f', 'eval'))\n"):
        PyModule._cache.clear()
        contract.write_text("STATE = '/s'\n", encoding="utf-8")
        user.write_text(code, encoding="utf-8")
        with pytest.raises(AssertionError, match="writes|names a constant|cannot follow"):
            untouched_modules([user, contract], {contract.resolve()}, {"STATE"})
    PyModule._cache.clear()
    contract.write_text("STATE = '/s'\nglobals()['STATE'] = '/x'\n", encoding="utf-8")
    user.write_text("import contract\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="globals|names a constant"):
        untouched_modules([user, contract], {contract.resolve()}, {"STATE"})
    PyModule._cache.clear()
    contract.write_text("STATE = '/s'\n", encoding="utf-8")
    user.write_text("import contract\nimport other\nother.X = 1\nsetattr(self, 'y', 2)\nself.state = 3\n",
                    encoding="utf-8")
    untouched_modules([user, contract], {contract.resolve()}, {"STATE"})


@pytest.mark.stack
def test_a_config_publisher_takes_only_the_loop_topic(tmp_path):
    base = (
        "class C:\n"
        "    def init_publishers(self):\n"
        "        for name, topic_name in self.joint_topics.items():\n"
        "            if 'leader' in name.lower():\n"
        "                self.node.create_publisher(J, topic_name, 1)\n"
        "{extra}")
    module = _py(tmp_path, "ok.py", base.format(extra=""))
    calls = [(c, f) for c, _, f in module.calls("create_publisher")]
    assert config_publisher_ok(module, *calls[0])
    for extra in ("        self.node.create_publisher(J, self.extra_topic, 1)\n",
                  "        topic_name = '/x'\n        self.node.create_publisher(J, topic_name, 1)\n"):
        PyModule._cache.clear()
        module = _py(tmp_path, "extra.py", base.format(extra=extra))
        calls = [(c, f) for c, _, f in module.calls("create_publisher")]
        assert not all(config_publisher_ok(module, *c) for c in calls)
