# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The wire inventory, the robot's half (spec C, C4-02, acceptance 1; F-17; C4-02b): the server package serves
what React uses, each name with the type React names it by.

ONE truth, ``native/tests/fixtures/wire_manifest.json``, checked from both sides: this test derives what the package
SERVES, each name with its type, and holds it to the manifest's ``served``;
``physical_ai_manager/src/__tests__/wireInventory.test.js`` (React's half, a real parser and scope analyser, run by
ci.yml's react-tests) derives what React USES, each name with the type it hands rosbridge, and holds it to
``used``; ``test_served_equals_used`` asserts that served equals used up to the manifest's named exceptions, name
for name and type for type, and ``test_the_react_half_runs_in_react_tests`` that React's half cannot silently
disappear. A type is written ``pkg/msg/Name`` or ``pkg/srv/Name``, the form rosbridge compares a subscription's
type with (``msg_class_type_repr``): a subscription whose type differs from the one its topic is established with
is refused (``TypeConflictException``) when it is the topic's first rosbridge subscription, and React hears nothing,
without an error it is told of; after another subscription with the served type it is only logged (measured in the
reference image). A service's type is
held to the served one too, although rosbridge 2.4.2 never reads it (it converts a call with the served type): the
declared type is a declaration that must be true, and the check already holds when a later rosbridge compares
service types.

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

A type is the class handed to ``create_publisher`` / ``create_subscription`` (``pkg/msg/…``) or ``create_service`` /
``create_client`` (``pkg/srv/…``), resolved through the imports: a name bound on its scope chain (the function's,
every enclosing function's and the module's bindings) only by ``from <pkg>.<msg|srv> import <Name> [as <alias>]``,
each binding importing the same class, or ``<namespace>.<Name>`` (its root a name no import binds) read from the
module's one ``types.SimpleNamespace`` member of that name, built from such an import and never written by that
name; a table entry's type is its second element; a config publisher's is the class its branch hands over, the
loop's type skeleton pinned. A name served twice carries one type, on the package, on the arm side and across both.
The robot's own consumers, every ``create_subscription`` and ``create_client`` of the package and the arm side, name
the type a name is served with: a config-made subscription (``MultiSubscriber.add_subscriber``) takes its topic and
its type from ``Communicator.init_subscribers``' loops, of which only what decides a topic or a type is pinned
(``type_skeleton``), and the config files; a name read off the robot profile (``getattr(getattr(self,
'_arm_profile', None), '<field>', None) or <fallback>``, the torque clients) is every value the registry's profiles
carry when ``robot_profiles`` is imported (it imports no ROS) or the fallback, every holder of the node's profile
pinned to ``robot_profiles.resolve``. The one consumer decided at run time is in ``RUN_TIME_CONSUMERS`` with its
reason, met exactly once; a consumed name only code this inventory does not read serves is in
``CONSUMED_ELSEWHERE``. Every type on the wire is one the native engine builds (C4-03's ``edubotics_idl``), named as
rosbridge names its class. Each comparison is a function (``wire_problems``, ``consumer_mismatches``,
``not_built_as_named``) with a unit test per kind of problem, and the real-tree tests that call them are pinned
(``PYTHON_PINNED``), as ``REACT_PINNED`` pins React's.

Fail closed, never narrow: a name bound more than once or other than by one plain assignment (a parameter, a
loop variable, ``+=``, a ``global`` rebinding), the service table mutated, handed on, skipped in its loop or
beside a ROS name outside it, a config publisher's topic other than its loop variable, ``create_publisher`` /
``create_service`` / ``create_subscription`` / ``create_client`` reached through ``getattr`` or an alias, an
action server or a lifecycle publisher, a type bound other than by one import of an interface module, a message
type at a service or the reverse, and the ways ``untouched_modules`` names of writing a module a served name or
type is read from: each fails the test instead of being read as nothing. Not refused: ``setattr`` with a computed
name on an object reached through a variable.
React's half is pinned where it loads the manifest and asserts on the real tree, and refused when a vitest
modifier, a block comment, the vitest config or a condition on ci.yml's react-tests could switch it off.

A ``stack`` test: PyYAML reads the config files and ci.yml.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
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
MULTI_SUBSCRIBER_PY = PKG / "communication" / "multi_subscriber.py"
PROFILES_PY = PKG / "robot_profiles.py"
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
# The one function whose subscriptions take their topics and types from init_subscribers and the config files.
CONFIG_SUBSCRIBER = (MULTI_SUBSCRIBER_PY, "MultiSubscriber", "add_subscriber")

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
CONSUMING = frozenset({"create_subscription", "create_client"})
# The kind of interface each endpoint takes: a message for a topic, a service for a service.
KINDS = {"create_publisher": "msg", "create_subscription": "msg", "create_service": "srv", "create_client": "srv"}
# What serves a name the inventory does not read at all: actions and lifecycle publishers.
UNREAD = frozenset({"ActionServer", "create_lifecycle_publisher", "LifecycleNode", "LifecyclePublisher"})
UNREAD_MODULES = ("rclpy.action", "rclpy.lifecycle")
# What runs or writes code the inventory cannot read, refused in every module it scans (none uses one).
DYNAMIC = frozenset({"exec", "eval", "compile", "builtins", "__setattr__", "__delattr__"})


def plain_serving_calls(module):
    """Refuse every way of making an endpoint the inventory cannot follow: ``create_publisher`` /
    ``create_service`` / ``create_subscription`` / ``create_client`` reached other than by calling it where it is
    named (``getattr``, an alias, a method of that name), an action server and a lifecycle publisher."""
    endpoints = SERVING | CONSUMING
    for node in ast.walk(module.tree):
        parent = module.parent.get(node)
        if isinstance(node, ast.Attribute) and node.attr in endpoints:
            evasive = not (isinstance(parent, ast.Call) and parent.func is node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            evasive = node.value in endpoints | UNREAD
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            evasive = node.name in endpoints | UNREAD
        elif isinstance(node, ast.Name):
            evasive = node.id in endpoints | UNREAD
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
        if (isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and len(node.values) == 2
                and profile_read_field(node.values[0])):
            # The robot profile's field, or the fallback where the node has no profile (or the field is empty).
            profile = frozenset(profile_field_values(profile_read_field(node.values[0])))
            return profile | self.names(node.values[1], func)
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

    def type_of(self, node, kind):
        """``pkg/<kind>/Name``: the interface class ``node`` names. A name must be bound on its scope chain (inside
        the outermost function around it, or at module level) only by ``from <pkg>.<msg|srv> import <Name> [as
        <alias>]``, every binding importing the same class; ``<namespace>.<Name>`` (its root a name no import
        binds) is the module's one ``types.SimpleNamespace`` member ``<Name>``, itself such a name, never written by
        that name (an attribute write or delete, ``setattr``, ``vars(…)['<Name>']``). Anything else is
        Unresolvable; an interface of the other kind fails."""
        root = node.value if isinstance(node, ast.Attribute) else None
        while isinstance(root, ast.Attribute):
            root = root.value
        if isinstance(root, ast.Name) and not any(isinstance(b, ast.alias) for b in self._scope_binders(root)):
            members = [kw.value for call in ast.walk(self.tree) if isinstance(call, ast.Call)
                       and ast.unparse(call.func) in ("types.SimpleNamespace", "SimpleNamespace")
                       for kw in call.keywords if kw.arg == node.attr]
            written = [n for n in ast.walk(self.tree) if (isinstance(n, ast.Attribute) and n.attr == node.attr
                                                         and not isinstance(n.ctx, ast.Load))
                       or (isinstance(n, ast.Constant) and n.value == node.attr)]
            if written:
                raise Unresolvable(f"{self.path.name}:{written[0].lineno}: the namespace member {node.attr} is "
                                   f"written by its name")
            if len(members) == 1:
                return self.type_of(members[0], kind)
        if not isinstance(node, ast.Name):
            raise Unresolvable(f"{self.path.name}:{node.lineno}: a type this inventory cannot read: "
                               f"{ast.unparse(node)}")
        imported = set()
        for binder in self._scope_binders(node):
            source = self.parent.get(binder) if isinstance(binder, ast.alias) else None
            parts = (source.module.split(".") if isinstance(source, ast.ImportFrom) and source.level == 0
                     and source.module else [])
            imported.add(f"{parts[0]}/{parts[1]}/{binder.name}" if len(parts) == 2 and parts[1] in ("msg", "srv")
                         else None)
        if len(imported) != 1 or None in imported:
            raise Unresolvable(f"{self.path.name}:{node.lineno}: {node.id} is not bound only by imports of one "
                               f"interface class")
        ros_type = imported.pop()
        parts = ros_type.split("/")
        assert parts[1] == kind, f"{self.path.name}:{node.lineno}: {ros_type} is not a {kind} type"
        return ros_type

    def _scope_binders(self, name):
        """Every binding of the Name ``name`` on its scope chain: inside the outermost function around it, and at
        module level (marking this module as one a type is read from)."""
        outer = None
        node = name
        while node in self.parent:
            node = self.parent[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                outer = node
        local = _binders(list(ast.walk(outer)), name.id) if outer is not None else []
        module_level = [b for b in _binders(self.module_level, name.id) if b not in local]
        if module_level:
            READ_FROM.add(self.path)   # not READ_NAMES: a Java type table's 'String' is no write of this binding
        return local + module_level


def _name_argument(call):
    if len(call.args) >= 2:
        return call.args[1]
    raise AssertionError(f"{ast.unparse(call)}: no name argument")


def _type_argument(call):
    if call.args:
        return call.args[0]
    raise AssertionError(f"{ast.unparse(call)}: no type argument")


def _add(found, names, ros_type):
    """Note that each of ``names`` (made absolute) is served or consumed as ``ros_type``."""
    for name in names:
        found.setdefault(_absolute(name), set()).add(ros_type)


def one_type(found):
    """``found`` (name -> its types) with each name's one type: a topic carries one type, and so does a service
    (the native engine's bus refuses a second one; on ROS a subscriber hears only the publishers of its own type,
    and rosbridge takes whichever type the graph lists first)."""
    twice = {name: sorted(types) for name, types in found.items() if len(types) != 1}
    assert twice == {}, f"served with more than one type: {twice}"
    return {name: next(iter(types)) for name, types in found.items()}


def rosbridge_type_repr(cls):
    """rosbridge 2.4.2's name of an interface class (``message_conversion.msg_class_type_repr``):
    ``<class 'pkg.kind._snake.Name'>`` is ``pkg/kind/Name``, what it compares a subscription's type with."""
    parts = str(cls).split("'")[1].split(".")
    return f"{parts[0]}/{parts[1]}/{parts[3]}"


def _config_entries(key):
    """Every ``name:topic`` entry of ``key`` in every config file, as (name, topic)."""
    import yaml

    entries = []
    for path in sorted(CONFIG_DIR.glob("*.yaml")):
        robots = yaml.safe_load(path.read_text(encoding="utf-8"))["physical_ai_server"]["ros__parameters"]
        for params in robots.values():
            entries += [tuple(entry.split(":", 1)) for entry in params.get(key, [])]
    return entries


def _config_values(key):
    """What every config that names the list ``key`` says there."""
    import yaml

    return sorted({value for path in CONFIG_DIR.glob("*.yaml") for params in yaml.safe_load(
        path.read_text(encoding="utf-8"))["physical_ai_server"]["ros__parameters"].values() for value in params.get(key, []) if value})


def _config_topics(key, pick):
    topics = frozenset(topic for name, topic in _config_entries(key) if pick(name))
    assert topics, f"no config names a {key} topic"
    return topics


PROFILE_READ = re.compile(r"getattr\(getattr\(self, '_arm_profile', None\), '(\w+)', None\)")


def profile_read_field(node):
    """The field ``getattr(getattr(self, '_arm_profile', None), '<field>', None)`` reads off the robot profile."""
    match = PROFILE_READ.fullmatch(ast.unparse(node))
    return match.group(1) if match else None


# What robot_profiles.py imports, none of it reading the environment or a file while the module is imported.
PROFILE_IMPORTS = frozenset({"__future__", "json", "logging", "math", "dataclasses", "typing",
                             "physical_ai_server.workflow.ik_solver", "physical_ai_server.workflow.v1_ik"})
# Names that could make a profile's value depend on something other than the module's own text (exec, eval,
# compile, globals and vars are refused by untouched_modules, which holds this module too).
PROFILE_UNSAFE_NAMES = frozenset({"open", "__import__", "__builtins__", "getattr", "setattr", "delattr", "input"})
# Ways of changing a dict in place.
MUTATORS = frozenset({"update", "setdefault", "pop", "popitem", "clear", "__setitem__", "__delitem__"})
# The two attributes that hold the node's robot profile.
HOLDERS = ("_arm_profile", "_resolved_profile_stash")
_LOADED_PROFILES = []


def _registry_read(module, node):
    """Whether ``node`` reads ROBOT_PROFILES through its module: ``<module>.ROBOT_PROFILES`` followed by ``.get``,
    ``.values``, ``.items``, ``.keys`` or an item read."""
    use = module.parent.get(node)
    return isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load) and (
        (isinstance(use, ast.Attribute) and use.attr in ("get", "values", "items", "keys")
         and isinstance(module.parent.get(use), ast.Call) and module.parent[use].func is use)
        or (isinstance(use, ast.Subscript) and use.value is node and isinstance(use.ctx, ast.Load)))


def _registry_written(module, node):
    """Whether ``node`` (ROBOT_PROFILES in its own module) writes it: an item set or deleted, a mutating method."""
    use = module.parent.get(node)
    return (isinstance(use, ast.Subscript) and use.value is node and not isinstance(use.ctx, ast.Load)) or (
        isinstance(use, ast.Attribute) and use.value is node and use.attr in MUTATORS)


def profile_values(module, field):
    """Every value ``field`` can carry on a robot profile of ``module`` (robot_profiles.py): ``ArmProfile``'s default
    and the field of every profile ROBOT_PROFILES holds, read by importing the module (it imports no ROS), each a
    string. Held so that the import shows every value: the module imports only PROFILE_IMPORTS, unpacks nothing into
    a call and names none of PROFILE_UNSAFE_NAMES; ROBOT_PROFILES is bound once and written nowhere; ``resolve``
    hands out only its entries."""
    tree = module.tree
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        "." * n.level + (n.module or "") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported <= PROFILE_IMPORTS, f"robot_profiles imports {sorted(imported - PROFILE_IMPORTS)}"
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            assert not any(isinstance(a, ast.Starred) for a in n.args) and all(k.arg for k in n.keywords), \
                f"robot_profiles unpacks into a call: {ast.unparse(n)[:80]}"
        assert not (isinstance(n, ast.Name) and n.id in PROFILE_UNSAFE_NAMES), f"robot_profiles names {n.id}"
    registry = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "ROBOT_PROFILES"]
    stores = [n for n in registry if not isinstance(n.ctx, ast.Load)]
    assert len(stores) == 1 and module.parent[stores[0]] in tree.body, "ROBOT_PROFILES is bound other than once"
    assert not [n for n in registry if _registry_written(module, n)], "ROBOT_PROFILES is written after it is built"
    resolve = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "resolve")
    returned = sorted(ast.unparse(n.value) for n in ast.walk(resolve) if isinstance(n, ast.Return))
    picked = _plain_value(module, _binders([n for n in ast.walk(resolve) if n is not resolve], "profile"))
    assert returned == ["ROBOT_PROFILES[DEFAULT_PROFILE_ID]", "profile"] and picked is not None \
        and ast.unparse(picked) == "ROBOT_PROFILES.get(key)", "resolve() hands out other than a registry entry"
    for of_this_kit in (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "of_this_kit"):
        given = [n.value for n in ast.walk(of_this_kit) if isinstance(n, ast.Return)]
        assert given and all(ast.unparse(v) == "profile" or (
            isinstance(v, ast.Call) and ast.unparse(v.func) == "replace" and [ast.unparse(a) for a in v.args] == ["profile"]
            and [k.arg for k in v.keywords] == ["camera_roles"]) for v in given) and len(_binders(
                [n for n in ast.walk(of_this_kit) if n is not of_this_kit], "profile")) == 1, \
            "of_this_kit() changes more of a profile than its cameras"
    name = f"_wire_inventory_robot_profiles_{len(_LOADED_PROFILES)}"
    spec = importlib.util.spec_from_file_location(name, module.path)
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded   # a dataclass looks its module up while it is built
    try:
        spec.loader.exec_module(loaded)
    finally:
        del sys.modules[name]
    _LOADED_PROFILES.append(loaded)
    values = {getattr(profile, field) for profile in loaded.ROBOT_PROFILES.values()} | {
        f.default for f in dataclasses.fields(loaded.ArmProfile) if f.name == field
        and f.default is not dataclasses.MISSING}
    assert values and all(isinstance(v, str) for v in values), f"a profile's {field} that is not a string: {values}"
    return values


def _profile_source(module, func, value, local=True):
    """Whether ``value`` is the registry's profile: ``robot_profiles.resolve(...)`` (that module), the same as this kit has
    it (``of_this_kit``), the stash, or a local name bound only to one of those."""
    text = ast.unparse(value)
    if text in ("self._resolved_profile_stash", "getattr(self, '_resolved_profile_stash', None)"):
        return True
    if isinstance(value, ast.Call) and ast.unparse(value.func) == "robot_profiles.of_this_kit" and value.args:
        value = value.args[0]                    # the same entry but for its cameras (profile_values holds it)
    if isinstance(value, ast.Call) and ast.unparse(value.func) == "robot_profiles.resolve":
        return Path(module.modules.get("robot_profiles", "")).resolve() == PROFILES_PY.resolve()
    if isinstance(value, ast.Name) and local and func is not None:
        binders = _binders([n for n in ast.walk(func) if n is not func], value.id)
        return bool(binders) and all(
            isinstance(module.parent.get(b), ast.Assign) and module.parent[b].targets == [b]
            and _profile_source(module, func, module.parent[b].value, local=False) for b in binders)
    return False


def profile_holders_pinned(field, paths):
    """The node's robot profile is the registry's. In the classes that read ``field`` off the profile, with their
    subclasses and the bases the package defines for them, every assignment to ``self._arm_profile`` and its stash is
    ``robot_profiles.resolve(...)``, that ``of_this_kit``, the stash, or a local bound only to one of those. Refused anywhere in ``paths``:
    the field written (an attribute write, its name as a string outside a profile read), a holder named as a string
    outside a ``getattr(self, '<holder>', ...)`` read, ROBOT_PROFILES named outside robot_profiles.py other than read
    through the module (which untouched_modules holds against every write from elsewhere)."""
    modules = [PyModule.of(path) for path in paths]
    classes = {c.name: (m, c) for m in modules for c in ast.walk(m.tree) if isinstance(c, ast.ClassDef)}
    family = {name for name, (_, c) in classes.items()
              if any(isinstance(n, ast.Call) and profile_read_field(n) == field for n in ast.walk(c))}
    while True:
        grown = family | {name for name, (_, c) in classes.items()
                          if {getattr(b, "id", None) for b in c.bases} & family} | {
            b.id for name in family for b in classes[name][1].bases if getattr(b, "id", None) in classes}
        if grown == family:
            break
        family = grown
    for name in family:
        module, cls = classes[name]
        for node in ast.walk(cls):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
                node, (ast.AugAssign, ast.AnnAssign)) else node.targets if isinstance(node, ast.Delete) else []
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr in HOLDERS:
                    func = module.enclosing(node)[1]
                    assert isinstance(node, ast.Assign) and ast.unparse(target.value) == "self" and \
                        _profile_source(module, func, node.value), \
                        f"{module.path.name}:{node.lineno}: {ast.unparse(node)[:90]} is not the registry's profile"
    for module in modules:
        elsewhere = module.path != PROFILES_PY.resolve()
        for node in ast.walk(module.tree):
            parent = module.parent.get(node)
            if isinstance(node, ast.Attribute) and node.attr == field and not isinstance(node.ctx, ast.Load):
                raise AssertionError(f"{module.path.name}:{node.lineno}: {field} written")
            if isinstance(node, ast.Constant) and node.value == field and not (
                    isinstance(parent, ast.Call) and profile_read_field(parent) == field):
                raise AssertionError(f"{module.path.name}:{node.lineno}: {field} named other than read off the profile")
            if isinstance(node, ast.Constant) and node.value in HOLDERS and not (
                    isinstance(parent, ast.Call) and ast.unparse(parent.func) == "getattr" and len(parent.args) >= 2
                    and ast.unparse(parent.args[0]) == "self" and parent.args[1] is node):
                raise AssertionError(f"{module.path.name}:{node.lineno}: {node.value} named other than read")
            if elsewhere and "ROBOT_PROFILES" in (
                    getattr(node, "id", None), getattr(node, "attr", None), getattr(node, "name", None),
                    getattr(node, "value", None)) and not _registry_read(module, node):
                raise AssertionError(f"{module.path.name}:{getattr(node, 'lineno', parent.lineno)}: ROBOT_PROFILES "
                                     f"named outside its module other than read through it")


def profile_field_values(field):
    """Every value the robot profile's ``field`` can carry on the node: the registry's, read at run time, its holders
    in the package pinned to the registry."""
    profile_holders_pinned(field, sorted(PKG.rglob("*.py")))
    READ_FROM.add(PROFILES_PY.resolve())   # untouched_modules holds the module against every write from elsewhere
    return profile_values(PyModule.of(PROFILES_PY), field)


def _one_assignment(module, target, value):
    """``target = value`` is the module's only assignment to ``target`` (both as source text)."""
    found = [ast.unparse(n.value) if n.value else "" for n in ast.walk(module.tree)
             if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign))
             and any(ast.unparse(t) == target for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    assert found == [value], f"{module.path.name}: {target} is assigned {found}, not only {value}"


# The names a config loop decides a topic or a type with.
DECIDING = frozenset({"name", "topic", "topic_name", "msg_type"})


def type_skeleton(statements):
    """The statements that decide a topic or a type, as source: every ``if`` that holds one (its test kept), each
    assignment to a name of DECIDING, each ``create_publisher`` as ``create_publisher(<type>, <topic>)``, control
    flow (``continue``, ``break``, ``return``, ``raise``) and any other compound or binding statement whole. Left
    out: a call (a log line), an assignment to anything else (a callback, a counter), ``pass``; a statement that
    publishes is kept as every ``create_publisher`` it holds."""
    def published(st):
        return [ast.Expr(ast.Call(ast.Name("create_publisher", ast.Load()), n.args[:2], [])) for n in ast.walk(st)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "create_publisher"]

    def kept(statements):
        out = []
        for st in statements:
            if isinstance(st, ast.If):
                body, orelse = kept(st.body), kept(st.orelse)
                if body or orelse:
                    out.append(ast.If(st.test, body or [ast.Pass()], orelse))
            elif isinstance(st, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Expr)):
                bound = {n.id for n in ast.walk(st) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                if bound & DECIDING:
                    out.append(st)
                else:
                    out += published(st)
            elif not isinstance(st, ast.Pass):
                out.append(st)
        return out
    return ast.unparse(ast.Module(kept(statements), []))


# init_publishers' loop over the config's joint topics: a leader entry is published, a mobile one as a Twist.
CONFIG_LOOP_BODY = (
    "if 'leader' in name.lower():\n"
    "    if 'mobile' in name.lower():\n"
    "        create_publisher(Twist, topic_name)\n"
    "    else:\n"
    "        create_publisher(JointTrajectory, topic_name)")


def config_publisher_types(module):
    """The types ``Communicator.init_publishers`` publishes a config's leader entries with: (a mobile entry's,
    every other's), read from its one loop over the config's joint topics, whose type skeleton is CONFIG_LOOP_BODY."""
    func = module.method("Communicator", "init_publishers")
    loops = [n for n in ast.walk(func) if isinstance(n, ast.For) and ast.unparse(n.iter) == "self.joint_topics.items()"]
    assert len(loops) == 1 and type_skeleton(loops[0].body) == CONFIG_LOOP_BODY, \
        "init_publishers' loop is not the one that publishes the leader entries"
    calls = sorted((n for n in ast.walk(loops[0]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr == "create_publisher"), key=lambda n: (n.lineno, n.col_offset))
    return tuple(module.type_of(_type_argument(call), "msg") for call in calls)


def config_entry_types(entries, types):
    """The topic of every ``leader`` entry among ``entries`` (name, topic) with the type ``init_publishers``
    publishes it with (``types``: a mobile entry's, every other's)."""
    made = {}
    for name, topic in entries:
        if "leader" in name.lower():
            made.setdefault(topic, set()).add(types[0] if "mobile" in name.lower() else types[1])
    return one_type(made)


def config_made_topics():
    """The ``leader`` entries of every config's ``joint_topic_list``, the topics ``init_publishers`` publishes,
    each with its type."""
    module = PyModule.of(COMMUNICATOR_PY)
    _one_assignment(module, "self.joint_topics", "parse_topic_list_with_names(self.params['joint_topic_list'])")
    made = config_entry_types(_config_entries("joint_topic_list"), config_publisher_types(module))
    assert made, "no config names a leader topic"
    return made


# init_subscribers' joint loop, its type skeleton: a joint topic's type by its name, an unknown name skipped.
JOINT_TYPE_RULE = (
    "if 'follower' in name.lower():\n"
    "    if 'mobile' in name.lower():\n"
    "        msg_type = Odometry\n"
    "    else:\n"
    "        msg_type = JointState\n"
    "elif 'leader' in name.lower():\n"
    "    if 'mobile' in name.lower():\n"
    "        msg_type = Twist\n"
    "    else:\n"
    "        msg_type = JointTrajectory\n"
    "    topic = self.leader_action_topic or topic\n"
    "else:\n"
    "    continue")
# What each loop hands add_subscriber: its topic, and its type (the camera loop's as written).
HANDED = {"self.camera_topics.items()": ("topic", "CompressedImage"),
          "self.joint_topics.items()": ("topic", "msg_type")}


def _handed_subscription(loop, topic, msg_type):
    """The loop's one ``add_subscriber`` call, a statement of the loop itself, handing ``topic=`` and ``msg_type=``
    as written by keyword (nothing positional, nothing unpacked)."""
    calls = [n for n in ast.walk(loop) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "add_subscriber"]
    assert len(calls) == 1, "init_subscribers' loop does not make one subscription"
    call = calls[0]
    keywords = {k.arg: ast.unparse(k.value) for k in call.keywords}
    assert isinstance(call.func.value, ast.Attribute) and ast.unparse(call.func.value) == "self.multi_subscriber" \
        and not call.args and None not in keywords and keywords.get("topic") == topic \
        and keywords.get("msg_type") == msg_type, f"init_subscribers' subscription: {ast.unparse(call)[:100]}"
    statement = next(st for st in loop.body if call in ast.walk(st))
    assert isinstance(statement, ast.Expr) and statement.value is call, "init_subscribers' subscription is nested"
    return call


def config_subscription_types(comm, sub, paths=()):
    """The types ``Communicator.init_subscribers`` subscribes the config's topics with: ``camera``, and per
    (``follower``|``leader``, mobile) a joint topic's, read through the imports. Its two loops each hand their
    ``topic`` and a type to ``MultiSubscriber.add_subscriber`` (HANDED); the camera loop decides nothing else
    (an empty type skeleton), the joint loop decides by its JOINT_TYPE_RULE before it subscribes, and neither binds
    ``topic`` or ``msg_type`` otherwise. ``add_subscriber`` subscribes exactly its parameters ``msg_type`` and
    ``topic``, bound in no other way; no other ``add_subscriber`` is reached in ``comm``, ``sub`` or ``paths``."""
    init = comm.method("Communicator", "init_subscribers")
    loops = {ast.unparse(n.iter): n for n in ast.walk(init) if isinstance(n, ast.For)}
    assert sorted(loops) == sorted(HANDED) and all(
        ast.unparse(loop.target) == "(name, topic)" for loop in loops.values()), "init_subscribers' loops"
    camera, joint = loops["self.camera_topics.items()"], loops["self.joint_topics.items()"]
    handed = {id(_handed_subscription(loop, *HANDED[it]).func) for it, loop in loops.items()}
    assert type_skeleton(camera.body) == "", "init_subscribers' camera loop decides a topic or a type"
    rule = [i for i, st in enumerate(joint.body) if isinstance(st, ast.If)]
    assert type_skeleton(joint.body) == JOINT_TYPE_RULE and rule and rule[0] < next(
        i for i, st in enumerate(joint.body) if id(getattr(getattr(st, "value", None), "func", None)) in handed), \
        "init_subscribers' joint type rule"
    inside = [n for n in ast.walk(init) if n is not init]
    assert len(_binders(inside, "topic")) == 3 and len(_binders(inside, "msg_type")) == 4, \
        "init_subscribers binds topic or msg_type other than by its loops and its rule"
    modules = {id(module): module for module in (comm, sub, *map(PyModule.of, paths))}.values()
    reached = [n for module in modules for n in ast.walk(module.tree)
               if isinstance(n, ast.Attribute) and n.attr == "add_subscriber"]
    assert sorted(id(n) for n in reached) == sorted(handed), "add_subscriber reached other than by init_subscribers"
    add = sub.method(*CONFIG_SUBSCRIBER[1:])
    creates = [n for n in ast.walk(add) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "create_subscription"]
    assert len(creates) == 1 and [ast.unparse(a) for a in creates[0].args[:2]] == ["msg_type", "topic"] and not any(
        isinstance(a, ast.Starred) for a in creates[0].args), "add_subscriber's subscription"
    assert all(len(_binders([n for n in ast.walk(add) if n is not add], p)) == 1 for p in ("msg_type", "topic")), \
        "add_subscriber binds msg_type or topic again"
    assigned = [n.value for n in ast.walk(joint.body[rule[0]]) if isinstance(n, ast.Assign)
                and [ast.unparse(t) for t in n.targets] == ["msg_type"]]
    kinds = [("follower", True), ("follower", False), ("leader", True), ("leader", False)]
    camera_type = next(k.value for k in next(n for n in ast.walk(camera) if isinstance(n, ast.Call) and id(n.func)
                                             in handed).keywords if k.arg == "msg_type")
    return {"camera": comm.type_of(camera_type, "msg"),
            **{kind: comm.type_of(value, "msg") for kind, value in zip(kinds, assigned, strict=True)}}


def config_subscription_entries(cameras, joints, types):
    """Each topic of the config's camera entries and joint entries (name, topic) with the type init_subscribers
    subscribes it with; a joint entry naming neither ``follower`` nor ``leader`` is skipped, as the loop skips it."""
    found = {}
    for _, topic in cameras:
        found.setdefault(topic, set()).add(types["camera"])
    for name, topic in joints:
        role = "follower" if "follower" in name.lower() else "leader" if "leader" in name.lower() else None
        if role:
            found.setdefault(topic, set()).add(types[(role, "mobile" in name.lower())])
    return found


def config_subscriptions():
    """The config-made subscriptions of the package, each topic with its types."""
    comm = PyModule.of(COMMUNICATOR_PY)
    _one_assignment(comm, "self.camera_topics", "parse_topic_list_with_names(self.params['camera_topic_list'])")
    _one_assignment(comm, "self.joint_topics", "parse_topic_list_with_names(self.params['joint_topic_list'])")
    _one_assignment(comm, "self.leader_action_topic", "next(iter(_entries(params, 'leader_action_topic')), '')")
    types = config_subscription_types(comm, PyModule.of(MULTI_SUBSCRIBER_PY), sorted(PKG.rglob("*.py")))
    found = config_subscription_entries(_config_entries("camera_topic_list"), _config_entries("joint_topic_list"), types)
    # a config whose arm bridge gives the leader's own readings: its leader entry is heard there, and commanded on the rail
    for topic in _config_values("leader_action_topic"):
        found.setdefault(topic, set()).add(types[("leader", False)])
    return found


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


def service_table(module, func):
    """The names of ``_init_ros_service``'s table, each with its types: ONE list literal, only ever iterated by
    ``for entry in service_definitions``, every entry unpacked into ``service_name`` and ``service_type`` (bound
    in no other way), the name and the type each ``create_service`` there is handed."""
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
    for index, unpacked in enumerate(("service_name", "service_type")):
        for b in _binders(inside, unpacked):
            unpack = module.parent.get(module.parent.get(b))
            assert (isinstance(module.parent.get(b), ast.Tuple) and module.parent[b].elts[index] is b
                    and isinstance(unpack, ast.Assign) and ast.unparse(unpack.value) == "entry"), \
                f"{unpacked} is bound other than from the table entry"
    for call, _, f in module.calls("create_service"):
        if f is func:
            assert ast.unparse(_name_argument(call)) == "service_name", ast.unparse(call)
            assert ast.unparse(_type_argument(call)) == "service_type", ast.unparse(call)
    found = {}
    for entry in table.elts:
        assert isinstance(entry, ast.Tuple) and len(entry.elts) >= 2, ast.unparse(entry)
        for name in module.names(entry.elts[0], func):
            found.setdefault(name, set()).add(module.type_of(entry.elts[1], "srv"))
    return found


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


def served_wire():
    """Every service and published topic of the server package, absolute, with its type."""
    found, sites = {}, set()
    for path in sorted(PKG.rglob("*.py")):
        module = PyModule.of(path)
        plain_serving_calls(module)
        for call, cls, func in module.calls("create_service"):
            site = (path, cls, func.name if func else None)
            assert site in SERVICE_SITES, f"{path.name}:{call.lineno}: a service outside the three scanned sites"
            sites.add(site)
            if func.name != "_init_ros_service":
                _add(found, module.names(_name_argument(call), func), module.type_of(_type_argument(call), "srv"))
        for call, cls, func in module.calls("create_publisher"):
            site = (path, cls, func.name if func else None)
            if site == CONFIG_PUBLISHERS and config_publisher_ok(module, call, func):
                for topic, ros_type in config_made_topics().items():
                    _add(found, {topic}, ros_type)
            else:
                _add(found, module.names(_name_argument(call), func), module.type_of(_type_argument(call), "msg"))
    assert sites == SERVICE_SITES, sorted(f"{p.name}::{c}.{f}" for p, c, f in SERVICE_SITES - sites)
    node = PyModule.of(NODE_PY)
    for name, types in service_table(node, node.method("PhysicalAIServer", "_init_ros_service")).items():
        for ros_type in types:
            _add(found, {name}, ros_type)
    untouched_modules(sorted(PKG.rglob("*.py")), READ_FROM, READ_NAMES)
    assert not [n for n in found if WILDCARD in n], "the package serves a name only known at run time"
    return one_type(found)


def arm_side_wire():
    """What the files of ``edubotics_sources.py`` serve, WILDCARD for an f-string's field, each with its type."""
    found = {}
    paths = [Path(edubotics_sources.abspath(rel)) for rel in edubotics_sources.ARM_CONTAINER_FILES.values()]
    for path in paths:
        module = PyModule.of(path)
        plain_serving_calls(module)
        for attr in sorted(SERVING):
            for call, _, func in module.calls(attr):
                _add(found, module.names(_name_argument(call), func), module.type_of(_type_argument(call), KINDS[attr]))
    untouched_modules(paths, READ_FROM, READ_NAMES)
    return one_type(found)


# The robot's own consumers whose name or type is decided at run time, (file, type, name) as written -> why.
RUN_TIME_CONSUMERS = {
    (Path(reference_paths.COLLISION_MONITOR).name, "GpioStateMsg", "gpio_topic"):
        "the OMX's gpio state (the teleop collision guard; the OMX leaves with C7-07): its type is whichever of "
        "control_msgs' DynamicInterfaceGroupValues or DynamicJointState imports, its topic the one the collision "
        "detector is configured with",
}
# Names the robot's own consumers use that only code this inventory does not read serves -> who serves it.
CONSUMED_ELSEWHERE = {
    "/dynamixel_hardware_interface/reboot_dxl": "the OMX's Dynamixel hardware interface (C++ ros2_control)",
    "/leader/joint_states": "the OMX leader arm's ros2_control joint state broadcaster (C++ and its launch config)",
    "/leader/action": "the native app's arm bridge (native/engine/edubotics_robot/arm_bridge/leader_action.py)",
    "/edubotics/teleop_state": "the native app's arm bridge (native/engine/edubotics_robot/arm_bridge/leader_action.py)",
}


def consumed_wire(paths, run_time=RUN_TIME_CONSUMERS):
    """Every ``create_subscription`` and ``create_client`` of ``paths`` as (name, type, where), the config-made
    subscriptions of ``MultiSubscriber.add_subscriber`` through ``config_subscriptions``; a site whose name or type
    does not resolve must be one of ``run_time``, each met exactly once."""
    consumed, met = [], []
    for path in paths:
        module = PyModule.of(path)
        plain_serving_calls(module)
        for attr in sorted(CONSUMING):
            for call, cls, func in module.calls(attr):
                if (path, cls, func.name if func else None) == CONFIG_SUBSCRIBER:
                    consumed += [(name, ros_type, f"{path.name}:{call.lineno} (config)")
                                 for name, types in config_subscriptions().items() for ros_type in types]
                    continue
                key = (path.name, ast.unparse(_type_argument(call)), ast.unparse(_name_argument(call)))
                try:
                    names = module.names(_name_argument(call), func)
                    ros_type = module.type_of(_type_argument(call), KINDS[attr])
                except Unresolvable as e:
                    assert key in run_time, f"{path.name}:{call.lineno}: a consumer this inventory cannot read: {e}"
                    met.append(key)
                    continue
                assert key not in run_time, f"{key} resolves: it is not decided at run time"
                consumed += [(_absolute(name), ros_type, f"{path.name}:{call.lineno}") for name in names]
    assert sorted(met) == sorted(run_time), f"the run-time consumers met: {sorted(met)}"
    return consumed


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
    "  test('React uses exactly the names and the types the manifest lists', () => {\n"
    "    expect(REAL.typed).toEqual(MANIFEST.used);\n"
    "  });\n"
    "\n"
    "  test('every call of the topic factory is read for its options', () => {\n"
    "    expect(REAL.factoryCalls).toBeGreaterThan(10);\n"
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
# This half's own checks on the real tree, verbatim: a weakened assertion or a call that no longer compares
# changes one of these, and the comparisons themselves are fenced by their unit tests.
PYTHON_PINNED = (
    '@pytest.mark.stack\n'
    'def test_served_equals_used():\n'
    '    assert wire_problems(served_wire(), arm_side_wire(), MANIFEST) == {}\n'
    '    assert len(MANIFEST["arm_side"]) == 7 and all(MANIFEST["allowlist"].values()), \\\n'
    '        "SEVEN arm-side names, a reason per exception"\n',
    '@pytest.mark.stack\n'
    'def test_the_robots_consumers_name_the_type_a_name_is_served_with():\n'
    '    """Every subscription and client of the package and the arm side names the type its name is served with on\n'
    "    the robot: the native engine's bus refuses a second type on a topic, and on ROS a subscriber hears only the\n"
    '    publishers of its own type."""\n'
    '    served, arm = served_wire(), arm_side_wire()\n'
    '    paths = sorted(PKG.rglob("*.py")) + [Path(edubotics_sources.abspath(rel))\n'
    '                                         for rel in edubotics_sources.ARM_CONTAINER_FILES.values()]\n'
    '    consumed = consumed_wire(paths)\n'
    '    untouched_modules(paths, READ_FROM, READ_NAMES)\n'
    '    checked, elsewhere, wrong = consumer_mismatches(consumed, served, arm)\n'
    '    assert wrong == []\n'
    '    assert sorted(elsewhere) == sorted(CONSUMED_ELSEWHERE) and all(CONSUMED_ELSEWHERE.values()), sorted(elsewhere)\n'
    '    # The consumed names the robot serves, each checked above: a consumer that stops resolving to one fails here.\n'
    '    assert sorted(checked) == ["/dynamixel_hardware_interface/set_dxl_torque", "/edubotics/home_arm",\n'
    '                               "/edubotics/scene_camera_profile", "/edubotics/scene_camera_state",\n'
    '                               "/gripper/image_raw/compressed", "/joint_states", "/leader/joint_trajectory",\n'
    '                               "/scene/image_raw/compressed", "/studio/tower/compressed", "/v1/set_torque"]\n',
    '@pytest.mark.stack\n'
    'def test_every_type_on_the_wire_is_one_the_engine_builds_named_as_rosbridge_names_it():\n'
    '    """C4-03\'s registry builds every type the manifest names, and rosbridge\'s name of that class (the form it\n'
    '    compares a subscription with, ``msg_class_type_repr``) is the manifest\'s own spelling."""\n'
    '    types = {*MANIFEST["served"].values(), *MANIFEST["used"].values(), *MANIFEST["arm_side"].values()}\n'
    '    assert len(types) > 20 and all(re.fullmatch(r"[a-z][a-z0-9_]*/(msg|srv)/[A-Z][A-Za-z0-9]*", t) for t in types)\n'
    '    assert not_built_as_named(types) == []\n'
    '    assert not_built_as_named({"std_msgs/msg/String", "std_msgs/msg/ColorRGBA", "std_msgs/String",\n'
    '                               "std_srvs/msg/Trigger", "physical_ai_interfaces/srv/TaskStatus"}) == [\n'
    '        "physical_ai_interfaces/srv/TaskStatus", "std_msgs/String", "std_msgs/msg/ColorRGBA", "std_srvs/msg/Trigger"]\n',
    '@pytest.mark.stack\n'
    'def test_the_camera_list_is_the_configs():\n'
    '    assert the_camera_list_is_the_config() == set(MANIFEST["camera_topics"])\n',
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

def arm_types(name, arm):
    """The types the arm and camera side serve ``name`` with (``arm`` maps a created name to its type)."""
    return {ros_type for created, ros_type in arm.items() if served_by(name, {created})}


def wire_problems(served, arm, manifest):
    """Every way the derived wire differs from ``manifest``, or the manifest's halves from each other: ``served``
    (the package's names and types), ``arm`` (what the arm side creates, WILDCARD for an f-string's field), each kind
    of problem that occurs with its names."""
    listed, used, arm_side = manifest["served"], manifest["used"], manifest["arm_side"]
    allowlist = set(manifest["allowlist"])
    robot = {**listed, **arm_side}
    problems = {
        "the package serves what the manifest does not list, or with another type": sorted(
            f"{n}: {served.get(n)} != {listed.get(n)}" for n in set(served) | set(listed)
            if served.get(n) != listed.get(n)),
        "the arm and camera side's names React uses changed": sorted(
            {n for n in used if arm_types(n, arm)} ^ set(arm_side)),
        "the arm and camera side serve it with another type than the manifest lists": sorted(
            f"{n}: {sorted(arm_types(n, arm))} != {t}" for n, t in arm_side.items() if arm_types(n, arm) != {t}),
        "the package and the arm side serve it with two types": sorted(
            f"{n}: {t} and {sorted(arm_types(n, arm))}" for n, t in served.items() if arm_types(n, arm) - {t}),
        "allowlisted, the package does not serve it": sorted(allowlist - set(served)),
        "allowlisted, React names it": sorted(allowlist & set(used)),
        "served, React names it nowhere": sorted(set(served) - allowlist - set(used)),
        "React names it, nothing serves it": sorted(set(used) - set(arm_side) - set(served)),
        "React names it with another type than the robot serves it with": sorted(
            f"{n}: {t} != {robot[n]}" for n, t in used.items() if n in robot and robot[n] != t),
    }
    return {what: names for what, names in problems.items() if names}


def consumer_mismatches(consumed, served, arm):
    """``consumed`` (name, type, where) against what the robot serves, the package (``served``) and the arm side
    (``arm``): the names checked, the names nothing here serves, and every consumer naming another type."""
    checked, elsewhere, wrong = set(), set(), []
    for name, ros_type, where in consumed:
        robot = ({served[name]} if name in served else set()) | arm_types(name, arm)
        (checked if robot else elsewhere).add(name)
        if robot - {ros_type}:
            wrong.append(f"{where}: {name} as {ros_type}, served as {sorted(robot)}")
    return checked, elsewhere, wrong


@pytest.mark.stack
def test_served_equals_used():
    assert wire_problems(served_wire(), arm_side_wire(), MANIFEST) == {}
    assert len(MANIFEST["arm_side"]) == 7 and all(MANIFEST["allowlist"].values()), \
        "SEVEN arm-side names, a reason per exception"


@pytest.mark.stack
def test_the_robots_consumers_name_the_type_a_name_is_served_with():
    """Every subscription and client of the package and the arm side names the type its name is served with on
    the robot: the native engine's bus refuses a second type on a topic, and on ROS a subscriber hears only the
    publishers of its own type."""
    served, arm = served_wire(), arm_side_wire()
    paths = sorted(PKG.rglob("*.py")) + [Path(edubotics_sources.abspath(rel))
                                         for rel in edubotics_sources.ARM_CONTAINER_FILES.values()]
    consumed = consumed_wire(paths)
    untouched_modules(paths, READ_FROM, READ_NAMES)
    checked, elsewhere, wrong = consumer_mismatches(consumed, served, arm)
    assert wrong == []
    assert sorted(elsewhere) == sorted(CONSUMED_ELSEWHERE) and all(CONSUMED_ELSEWHERE.values()), sorted(elsewhere)
    # The consumed names the robot serves, each checked above: a consumer that stops resolving to one fails here.
    assert sorted(checked) == ["/dynamixel_hardware_interface/set_dxl_torque", "/edubotics/home_arm",
                               "/edubotics/scene_camera_profile", "/edubotics/scene_camera_state",
                               "/gripper/image_raw/compressed", "/joint_states", "/leader/joint_trajectory",
                               "/scene/image_raw/compressed", "/studio/tower/compressed", "/v1/set_torque"]


def not_built_as_named(types):
    """The types among ``types`` C4-03's registry does not build, or builds as a class rosbridge names otherwise."""
    from edubotics_idl.build import REGISTRY
    from edubotics_idl.parser import IdlError

    wrong = []
    for ros_type in sorted(types):
        try:
            if rosbridge_type_repr(REGISTRY.resolve(ros_type)) != ros_type:
                wrong.append(ros_type)
        except IdlError:
            wrong.append(ros_type)
    return wrong


@pytest.mark.stack
def test_every_type_on_the_wire_is_one_the_engine_builds_named_as_rosbridge_names_it():
    """C4-03's registry builds every type the manifest names, and rosbridge's name of that class (the form it
    compares a subscription with, ``msg_class_type_repr``) is the manifest's own spelling."""
    types = {*MANIFEST["served"].values(), *MANIFEST["used"].values(), *MANIFEST["arm_side"].values()}
    assert len(types) > 20 and all(re.fullmatch(r"[a-z][a-z0-9_]*/(msg|srv)/[A-Z][A-Za-z0-9]*", t) for t in types)
    assert not_built_as_named(types) == []
    assert not_built_as_named({"std_msgs/msg/String", "std_msgs/msg/ColorRGBA", "std_msgs/String",
                               "std_srvs/msg/Trigger", "physical_ai_interfaces/srv/TaskStatus"}) == [
        "physical_ai_interfaces/srv/TaskStatus", "std_msgs/String", "std_msgs/msg/ColorRGBA", "std_srvs/msg/Trigger"]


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
    first = "  test('React uses exactly the names and the types the manifest lists', () => {"
    assertion = "expect(REAL.typed).toEqual(MANIFEST.used);"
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
            ".toEqual(MANIFEST.used)", ".toEqual(expect.objectContaining(MANIFEST.used))"))}, pinned),
        "the types dropped": ({"source": source.replace(assertion, "expect(Object.keys(REAL.typed).sort())"
                                                                    ".toEqual(Object.keys(MANIFEST.used).sort());")},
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
        "from x_msgs.srv import T, U\n"
        "class P:\n"
        "    def _init_ros_service(self):\n"
        "        service_definitions = [('/a', T, cb), ('/b', U, cb, g)]\n"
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
    assert service_table(module, module.method("P", "_init_ros_service")) == {"/a": {"x_msgs/srv/T"},
                                                                               "/b": {"x_msgs/srv/U"}}
    for extra, inside in [(e, "") for e in ("        service_definitions.append(('/c', T, cb))\n",
                  "        service_definitions += [('/c', T, cb)]\n",
                  "        service_definitions[0] = ('/c', T, cb)\n",
                  "        service_definitions = service_definitions + [('/c', T, cb)]\n",
                  "        register(service_definitions)\n",
                  "        service_name = '/c'\n",
                  "        service_type = U\n",
                  "        extra = {'/c': cb}\n")] + [
            ("", "            if entry[0] == '/a':\n                continue\n"),
            ("", "            if entry[0] == '/a':\n                break\n")]:
        PyModule._cache.clear()
        module = _py(tmp_path, "mutated.py", base.format(extra=extra, inside=inside))
        with pytest.raises(AssertionError, match="service_definitions|service_name|service_type|table"):
            service_table(module, module.method("P", "_init_ros_service"))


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


@pytest.mark.stack
def test_the_python_reader_resolves_each_type_form(tmp_path):
    module = _py(tmp_path, "typed.py", (
        "import types\n"
        "from std_msgs.msg import String\n"
        "from std_srvs.srv import Trigger as T\n"
        "def _ros():\n"
        "    from sensor_msgs.msg import CompressedImage\n"
        "    return types.SimpleNamespace(CompressedImage=CompressedImage, ok=True)\n"
        "class N:\n"
        "    def f(self, n):\n"
        "        from trajectory_msgs.msg import JointTrajectory as _JT\n"
        "        n.create_publisher(String, '/a', 1)\n"
        "        n.create_service(T, '/b', cb)\n"
        "        n.create_publisher(_JT, '/c', 1)\n"
        "        ros = _ros()\n"
        "        n.create_subscription(ros.CompressedImage, '/d', cb, 1)\n"
        "        def inner():\n"
        "            n.create_publisher(_JT, '/e', 1)\n"
        "        n.create_client(T, '/f')\n"))
    found = sorted((*module.names(_name_argument(call), func), module.type_of(call.args[0], KINDS[attr]))
                   for attr in KINDS for call, _, func in module.calls(attr))
    assert found == [("/a", "std_msgs/msg/String"), ("/b", "std_srvs/srv/Trigger"),
                     ("/c", "trajectory_msgs/msg/JointTrajectory"), ("/d", "sensor_msgs/msg/CompressedImage"),
                     ("/e", "trajectory_msgs/msg/JointTrajectory"), ("/f", "std_srvs/srv/Trigger")]
    assert module.path.resolve() in READ_FROM   # untouched_modules refuses globals() or vars() in it


@pytest.mark.stack
def test_a_module_a_type_is_read_from_is_written_nowhere(tmp_path):
    PyModule._cache.clear()
    node = _py(tmp_path, "typed_node.py", (
        "from std_msgs.msg import String\n"
        "globals()['String'] = int\n"
        "class N:\n    def f(self, n):\n        n.create_publisher(String, '/a', 1)\n"))
    call = next(node.calls("create_publisher"))[0]
    assert node.type_of(call.args[0], "msg") == "std_msgs/msg/String"
    with pytest.raises(AssertionError, match="globals"):
        untouched_modules([node.path], READ_FROM, set())


@pytest.mark.stack
@pytest.mark.parametrize("text", [
    "from std_msgs.msg import String, Empty\nString = Empty\n",                       # rebound
    "try:\n    from control_msgs.msg import A as String\nexcept ImportError:\n"
    "    from control_msgs.msg import B as String\n",                                   # bound twice
    "from std_msgs.msg import Empty\nString = Empty\n",                                 # an alias by assignment
    "from physical_ai_server.messages import String\n",                                 # not an interface module
    "from std_msgs.msg.sub import String\n",                                            # not <pkg>.<kind>
    "from .msg import String\n",                                                         # relative
    "from .std_msgs.msg import String\n",                                               # relative, two parts
    "import std_msgs.msg\nString = std_msgs.msg.String\n",                              # a module attribute
    "from std_msgs.msg import String\ndef f():\n    global String\n    String = 1\n",    # a global rebinding
    "from std_msgs.msg import String\ndel String\n",                                    # deleted
    "",                                                                                  # bound nowhere
])
def test_the_python_reader_refuses_a_type_it_cannot_follow(tmp_path, text):
    PyModule._cache.clear()
    module = _py(tmp_path, "bad.py",
                 text + "class N:\n    def f(self, n):\n        n.create_publisher(String, '/a', 1)\n")
    call = next(module.calls("create_publisher"))[0]
    with pytest.raises(Unresolvable):
        module.type_of(call.args[0], "msg")


@pytest.mark.stack
@pytest.mark.parametrize("body", [
    "        String = Empty\n        n.create_publisher(String, '/a', 1)\n",            # shadowed in the function
    "        n.create_publisher(msg_type, '/a', 1)\n",                                    # a parameter
    "        n.create_publisher(getattr(m, 'String'), '/a', 1)\n",                       # computed
    "        n.create_publisher(self.String, '/a', 1)\n",                                # no namespace builds it
    "        n.create_publisher(ns.Twice, '/a', 1)\n",                                   # two namespace members
    "        n.create_publisher(ns.Plain, '/a', 1)\n",                                   # a member not imported
    "        n.create_publisher(m.String, '/a', 1)\n",                                   # a module's attribute
    "        n.create_publisher(m.Single, '/a', 1)\n",                                   # ... named like a member
    "        n.create_publisher(example_interfaces.msg.Single, '/a', 1)\n",             # a dotted module path
])
def test_the_python_reader_refuses_a_type_expression_it_cannot_follow(tmp_path, body):
    PyModule._cache.clear()
    module = _py(tmp_path, "bad.py", (
        "import types\nimport std_msgs.msg as m\nfrom std_msgs.msg import String, Empty\n"
        "def a():\n    from std_msgs.msg import Bool as Twice\n    return types.SimpleNamespace(Twice=Twice)\n"
        "def b():\n    from std_msgs.msg import Empty as Twice\n"
        "    return types.SimpleNamespace(Twice=Twice, Plain=str)\n"
        "def c():\n    from std_msgs.msg import Bool as Single\n    return types.SimpleNamespace(Single=Single)\n"
        "import example_interfaces.msg\n"
        "class N:\n    def f(self, n, msg_type):\n" + body))
    call = next(module.calls("create_publisher"))[0]
    with pytest.raises(Unresolvable):
        module.type_of(call.args[0], "msg")


@pytest.mark.stack
def test_a_message_type_at_a_service_is_refused_and_the_reverse(tmp_path):
    module = _py(tmp_path, "kinds.py", (
        "from std_msgs.msg import String\nfrom std_srvs.srv import Trigger\n"
        "class N:\n    def f(self, n):\n        n.create_publisher(Trigger, '/a', 1)\n"
        "        n.create_service(String, '/b', cb)\n"))
    for attr in ("create_publisher", "create_service"):
        call = next(module.calls(attr))[0]
        with pytest.raises(AssertionError, match="is not a"):
            module.type_of(call.args[0], KINDS[attr])


@pytest.mark.stack
def test_a_name_served_twice_carries_one_type():
    assert one_type({"/a": {"x/msg/A"}, "/b": {"x/msg/B"}}) == {"/a": "x/msg/A", "/b": "x/msg/B"}
    with pytest.raises(AssertionError, match="/a"):
        one_type({"/a": {"x/msg/A", "x/msg/B"}, "/b": {"x/msg/B"}})


@pytest.mark.stack
def test_a_type_is_rosbridges_form_of_the_class():
    class Fake:
        pass
    Fake.__module__, Fake.__qualname__ = "sensor_msgs.msg._compressed_image", "CompressedImage"
    assert rosbridge_type_repr(Fake) == "sensor_msgs/msg/CompressedImage"


@pytest.mark.stack
def test_a_config_publisher_takes_the_type_its_branch_names(tmp_path):
    loop = (
        "from geometry_msgs.msg import Twist\nfrom trajectory_msgs.msg import JointTrajectory\n"
        "class Communicator:\n"
        "    def init_publishers(self):\n"
        "        for name, topic_name in self.joint_topics.items():\n"
        "            if 'leader' in name.lower():\n"
        "                if 'mobile' in name.lower():\n"
        "                    self.joint_publishers[name] = self.node.create_publisher(Twist, topic_name, "
        "self.PUB_QOS_SIZE)\n"
        "                else:\n"
        "                    self.joint_publishers[name] = self.node.create_publisher(JointTrajectory, topic_name, "
        "self.PUB_QOS_SIZE)\n")
    module = _py(tmp_path, "ok.py", loop)
    assert config_publisher_types(module) == ("geometry_msgs/msg/Twist", "trajectory_msgs/msg/JointTrajectory")
    PyModule._cache.clear()
    harmless = loop.replace("self.PUB_QOS_SIZE", "self.QOS").replace("joint_publishers", "publishers")
    assert config_publisher_types(_py(tmp_path, "harmless.py", harmless)) == config_publisher_types(module)
    assert config_entry_types([("leader", "/leader/joint_trajectory"), ("mobile_leader", "/cmd_vel"),
                               ("follower", "/joint_states")], config_publisher_types(module)) == {
        "/leader/joint_trajectory": "trajectory_msgs/msg/JointTrajectory", "/cmd_vel": "geometry_msgs/msg/Twist"}
    second = ("self.joint_publishers[name] = self.node.create_publisher(JointTrajectory, topic_name, "
              "self.PUB_QOS_SIZE)\n")
    for changed in (loop.replace("'mobile' in", "'mobile' not in"), loop.replace("(Twist,", "(JointTrajectory,"),
                    loop.replace("'leader' in", "'leader' not in"), loop + loop[loop.index("        for"):],
                    loop.replace(second, "self.joint_publishers[name], self.shadow = ("
                                 "self.node.create_publisher(JointTrajectory, topic_name, 1), "
                                 "self.node.create_publisher(Twist, topic_name, 1))\n"),
                    loop.replace(second, "self.joint_publishers[name] = [self.node.create_publisher(JointTrajectory, "
                                 "topic_name, 1), self.node.create_publisher(Twist, topic_name, 1)][0]\n")):
        PyModule._cache.clear()
        with pytest.raises(AssertionError, match="init_publishers"):
            config_publisher_types(_py(tmp_path, "changed.py", changed))


@pytest.mark.stack
def test_a_consumer_is_read_or_named_as_decided_at_run_time(tmp_path):
    PyModule._cache.clear()
    path = tmp_path / "consumer.py"
    path.write_text("from std_msgs.msg import String\nfrom std_srvs.srv import Trigger\n"
                    "class N:\n    def f(self, n, topic):\n"
                    "        n.create_subscription(String, '/a', cb, 1)\n"
                    "        n.create_client(Trigger, 'b')\n"
                    "        n.create_subscription(String, topic, cb, 1)\n", encoding="utf-8")
    decided = {("consumer.py", "String", "topic"): "the topic is a parameter"}
    assert sorted(consumed_wire([path], decided)) == [("/a", "std_msgs/msg/String", "consumer.py:5"),
                                                      ("/b", "std_srvs/srv/Trigger", "consumer.py:6")]
    for table, why in (({}, "cannot read"), ({**decided, ("consumer.py", "Gone", "x"): "stale"}, "consumers met"),
                       ({**decided, ("consumer.py", "String", "'/a'"): "resolves"}, "not decided at run time")):
        with pytest.raises(AssertionError, match=why):
            consumed_wire([path], table)


SUBSCRIBERS_FIXTURE = (
    "from functools import partial\n"
    "from nav_msgs.msg import Odometry\n"
    "from geometry_msgs.msg import Twist\n"
    "from sensor_msgs.msg import CompressedImage, JointState\n"
    "from trajectory_msgs.msg import JointTrajectory\n"
    "class Communicator:\n"
    "    def init_subscribers(self):\n"
    "        for name, topic in self.camera_topics.items():\n"
    "            self.multi_subscriber.add_subscriber(category=self.SOURCE_CAMERA, name=name, topic=topic, "
    "msg_type=CompressedImage, callback=partial(self._camera_callback, name), qos_profile=camera_qos)\n"
    "        for name, topic in self.joint_topics.items():\n"
    "            if 'follower' in name.lower():\n"
    "                if 'mobile' in name.lower():\n"
    "                    msg_type = Odometry\n"
    "                else:\n"
    "                    msg_type = JointState\n"
    "                category = self.SOURCE_FOLLOWER\n"
    "                callback = partial(self._follower_callback, name)\n"
    "                self.follower_topic_msgs[name] = None\n"
    "            elif 'leader' in name.lower():\n"
    "                if 'mobile' in name.lower():\n"
    "                    msg_type = Twist\n"
    "                else:\n"
    "                    msg_type = JointTrajectory\n"
    "                category = self.SOURCE_LEADER\n"
    "                topic = self.leader_action_topic or topic\n"
    "                callback = partial(self._leader_callback, name)\n"
    "                self.leader_topic_msgs[name] = None\n"
    "            else:\n"
    "                self.node.get_logger().error('[Error] Please include follower or leader in the topic name.')\n"
    "                continue\n"
    "            self.multi_subscriber.add_subscriber(category=category, name=name, topic=topic, msg_type=msg_type, "
    "callback=callback, qos_profile=joint_qos)\n")
ADD_SUBSCRIBER_FIXTURE = (
    "class MultiSubscriber:\n"
    "    def add_subscriber(self, category, name, topic, msg_type, callback=None, qos_profile=None):\n"
    "        self._subscribers[category][name] = self._node.create_subscription(msg_type, topic, callback, "
    "qos_profile=qos_profile)\n")


@pytest.mark.stack
def test_a_config_subscription_takes_the_type_its_branch_names(tmp_path):
    def read(comm_text, sub_text=ADD_SUBSCRIBER_FIXTURE):
        PyModule._cache.clear()
        return config_subscription_types(_py(tmp_path, "communicator.py", comm_text),
                                         _py(tmp_path, "multi_subscriber.py", sub_text))
    types = read(SUBSCRIBERS_FIXTURE)
    assert types == {"camera": "sensor_msgs/msg/CompressedImage", ("follower", True): "nav_msgs/msg/Odometry",
                     ("follower", False): "sensor_msgs/msg/JointState", ("leader", True): "geometry_msgs/msg/Twist",
                     ("leader", False): "trajectory_msgs/msg/JointTrajectory"}
    for harmless in (  # nothing that carries a topic or a type
            SUBSCRIBERS_FIXTURE.replace("in the topic name.')", "in the topic name')"),
            SUBSCRIBERS_FIXTURE.replace("qos_profile=camera_qos", "qos_profile=cam_qos"),
            SUBSCRIBERS_FIXTURE.replace("name=name, topic=topic, msg_type=CompressedImage",
                                        "msg_type=CompressedImage, name=name, topic=topic"),
            SUBSCRIBERS_FIXTURE.replace("                category = self.SOURCE_LEADER\n",
                                        "                category = self.SOURCE_LEADER\n"
                                        "                self.count += 1\n")):
        assert harmless != SUBSCRIBERS_FIXTURE and read(harmless) == types
    assert config_subscription_entries(
        [("scene", "/scene/c")], [("follower", "/j"), ("mobile_follower", "/o"), ("leader", "/l"), ("other", "/x")],
        types) == {"/scene/c": {"sensor_msgs/msg/CompressedImage"}, "/j": {"sensor_msgs/msg/JointState"},
                   "/o": {"nav_msgs/msg/Odometry"}, "/l": {"trajectory_msgs/msg/JointTrajectory"}}
    for comm, sub in (
            (SUBSCRIBERS_FIXTURE.replace("msg_type = Odometry", "msg_type = JointState"), ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("'follower' in", "'leader' in", 1), ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("msg_type=CompressedImage", "msg_type=JointState"), ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE + "    def other(self):\n        self.multi_subscriber.add_subscriber(topic='/x', "
                                   "msg_type=JointState)\n", ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE, ADD_SUBSCRIBER_FIXTURE.replace("(msg_type, topic,", "(JointState, topic,")),
            (SUBSCRIBERS_FIXTURE, ADD_SUBSCRIBER_FIXTURE.replace("        self._subscribers",
                                                                 "        topic = '/x'\n        self._subscribers")),
            (SUBSCRIBERS_FIXTURE.replace("                continue\n", "                pass\n"),
             ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("                category = self.SOURCE_LEADER\n",
                                         "                topic = '/x'\n"), ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("                category = self.SOURCE_LEADER\n",
                                         "                msg_type = Odometry\n"), ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("self.leader_action_topic or topic", "self.any_topic or topic"), ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("topic=topic, msg_type=msg_type", "topic=topic, msg_type=Twist"),
             ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("add_subscriber(category=category, name=name, topic=topic,",
                                         "add_subscriber(category, name, topic,"), ADD_SUBSCRIBER_FIXTURE),
            (SUBSCRIBERS_FIXTURE.replace("            self.multi_subscriber.add_subscriber(category=category",
                                         "            if name:\n                self.multi_subscriber.add_subscriber("
                                         "category=category"), ADD_SUBSCRIBER_FIXTURE)):
        with pytest.raises(AssertionError, match="init_subscribers|add_subscriber"):
            read(comm, sub)


PROFILES_FIXTURE = (
    "from dataclasses import dataclass\n"
    "@dataclass(frozen=True)\n"
    "class ArmProfile:\n"
    "    profile_id: str\n"
    "    torque_service: str = '/dxl/torque'\n"
    "_A = ArmProfile(profile_id='a')\n"
    "_B = ArmProfile(profile_id='b', torque_service='/b/torque')\n"
    "# Registry keyed by profile id.\n"
    "ROBOT_PROFILES: dict = {_A.profile_id: _A, _B.profile_id: _B}\n"
    "DEFAULT_PROFILE_ID = 'a'\n"
    "def resolve(profile_id):\n"
    "    key = (profile_id or '').strip()\n"
    "    profile = ROBOT_PROFILES.get(key)\n"
    "    if profile is None:\n"
    "        return ROBOT_PROFILES[DEFAULT_PROFILE_ID]\n"
    "    return profile\n")
OF_THIS_KIT = (
    "from dataclasses import replace\n"
    "def of_this_kit(profile, cameras):\n"
    "    if cameras:\n"
    "        return profile\n"
    "    return replace(profile, camera_roles=())\n")
REGISTERED = "ROBOT_PROFILES: dict = {_A.profile_id: _A, _B.profile_id: _B}\n"


@pytest.mark.stack
def test_a_profile_field_is_every_value_the_registry_holds_at_run_time(tmp_path):
    def values(text):
        path = tmp_path / "robot_profiles.py"
        path.write_text(text, encoding="utf-8")
        PyModule._cache.clear()
        return profile_values(PyModule.of(path), "torque_service")
    assert values(PROFILES_FIXTURE) == values(PROFILES_FIXTURE + OF_THIS_KIT) == {"/dxl/torque", "/b/torque"}
    legacy = PROFILES_FIXTURE.replace("# Registry", "class _Legacy:\n    profile_id = 'legacy'\n"
                                      "    torque_service = '/legacy/set_torque'\n# Registry").replace(
        REGISTERED, "ROBOT_PROFILES: dict = {_A.profile_id: _A, _B.profile_id: _B, 'legacy': _Legacy()}\n")
    assert values(legacy) == {"/dxl/torque", "/b/torque", "/legacy/set_torque"}   # read off the registry itself
    for evasion in (
            PROFILES_FIXTURE.replace("# Registry", "import dataclasses, json, os\n"
                                     "_C = dataclasses.replace(_B, **json.loads(os.environ.get('X', '{}')))\n"
                                     "# Registry"),
            PROFILES_FIXTURE.replace("# Registry", "_Make = ArmProfile\n_ARGS = ['c', '/c/torque']\n"
                                     "_C = _Make(*_ARGS)\n# Registry"),
            "import os\n" + PROFILES_FIXTURE,
            PROFILES_FIXTURE.replace("'/b/torque'", "open('/etc/torque').read()"),
            PROFILES_FIXTURE.replace("'/b/torque'", "__builtins__['__import__']('os').environ.get('X', '/b')"),
            PROFILES_FIXTURE + "ROBOT_PROFILES['c'] = ArmProfile(profile_id='c', torque_service='/c')\n",
            PROFILES_FIXTURE + "ROBOT_PROFILES.update(c=ArmProfile(profile_id='c'))\n",
            PROFILES_FIXTURE + "ROBOT_PROFILES = dict(ROBOT_PROFILES)\n",
            PROFILES_FIXTURE.replace("        return ROBOT_PROFILES[DEFAULT_PROFILE_ID]\n",
                                     "        return ArmProfile(profile_id='x', torque_service='/x')\n"),
            PROFILES_FIXTURE + OF_THIS_KIT.replace("camera_roles=()", "torque_service='/x'"),
            PROFILES_FIXTURE + OF_THIS_KIT.replace("    if cameras", "    profile = ROBOT_PROFILES[cameras]\n    if cameras"),
            PROFILES_FIXTURE.replace("torque_service='/b/torque'", "torque_service=None")):
        with pytest.raises(AssertionError):
            values(evasion)


NODE_FIXTURE = (
    "import os\n"
    "from physical_ai_server import robot_profiles\n"
    "class Mixin:\n"
    "    def torque(self, n):\n"
    "        name = getattr(getattr(self, '_arm_profile', None), 'torque_service', None) or '/fallback'\n"
    "        n.create_client(SetBool, name)\n"
    "class Server(Mixin, Node):\n"
    "    def __init__(self):\n"
    "        self._resolved_profile_stash = robot_profiles.resolve(os.environ.get('EDUBOTICS_ROBOT_TYPE'))\n"
    "        self._arm_profile = self._resolved_profile_stash\n"
    "    def again(self):\n"
    "        profile = getattr(self, '_resolved_profile_stash', None)\n"
    "        if profile is None:\n"
    "            profile = robot_profiles.of_this_kit(robot_profiles.resolve(None), '1')\n"
    "        self._arm_profile = profile\n"
    "class Elsewhere:\n"
    "    def __init__(self, arm_profile):\n"
    "        self._arm_profile = arm_profile\n")


@pytest.mark.stack
@pytest.mark.parametrize("change", [
    None,
    ("        self._arm_profile = profile\n",
     "        self._arm_profile = __import__('dataclasses').replace(profile)\n"),
    ("        self._arm_profile = profile\n", "        self._arm_profile = os.environ\n"),
    ("        self._arm_profile = profile\n", "        setattr(self, '_arm_profile', profile)\n"),
    ("robot_profiles.resolve(None)", "make_profile()"),
    ("        self._arm_profile = profile\n", "        self._arm_profile = profile\n"
                                              "        self._arm_profile.torque_service = '/x'\n"),
    ("        self._arm_profile = profile\n", "        self._arm_profile = profile\n"
                                              "        object.__setattr__(profile, 'torque_service', '/x')\n"),
    ("class Elsewhere:\n", "class Sub(Server):\n    def f(self, x):\n        self._arm_profile = x\n"
                            "class Elsewhere:\n"),
    ("from physical_ai_server import robot_profiles\n", "import other as robot_profiles\n"),
    ("class Elsewhere:\n", "from physical_ai_server.robot_profiles import ROBOT_PROFILES\n"
                            "ROBOT_PROFILES['v1_studio'] = None\nclass Elsewhere:\n"),
    ("class Elsewhere:\n", "_registry = robot_profiles.ROBOT_PROFILES\nclass Elsewhere:\n"),
    ("class Elsewhere:\n", "robot_profiles.ROBOT_PROFILES.update(v1_studio=None)\nclass Elsewhere:\n"),
    ("class Elsewhere:\n", "robot_profiles.ROBOT_PROFILES['v1_studio'] = None\nclass Elsewhere:\n"),
    ("class Elsewhere:\n", "_registry = getattr(robot_profiles, 'ROBOT_PROFILES')\nclass Elsewhere:\n"),
])
def test_every_holder_of_the_robot_profile_is_pinned(tmp_path, change):
    text = NODE_FIXTURE if change is None else NODE_FIXTURE.replace(*change)
    assert change is None or text != NODE_FIXTURE
    PyModule._cache.clear()
    path = tmp_path / "node.py"
    path.write_text(text, encoding="utf-8")
    if change is None:
        profile_holders_pinned("torque_service", [path])
    else:
        with pytest.raises(AssertionError):
            profile_holders_pinned("torque_service", [path])


@pytest.mark.stack
def test_a_profile_read_reads_the_registry(tmp_path):
    read = ast.parse("getattr(getattr(self, '_arm_profile', None), 'torque_service', None)").body[0].value
    assert profile_read_field(read) == "torque_service"
    PyModule._cache.clear()
    reader = _py(tmp_path, "reader.py", "class N:\n    def f(self, n):\n"
                 "        a = getattr(getattr(self, '_arm_profile', None), 'torque_service', None) or '/fallback'\n"
                 "        b = getattr(getattr(self, '_arm_profile', None), 'torque_service', None) or '/x' or '/y'\n")
    func = reader.method("N", "f")
    assert reader.names(func.body[0].value) == profile_field_values("torque_service") | {"/fallback"}
    assert profile_field_values("torque_service") == {"/dynamixel_hardware_interface/set_dxl_torque", "/v1/set_torque"}
    with pytest.raises(Unresolvable):
        reader.names(func.body[1].value)
    for other in ("getattr(self, 'torque_service', None)", "getattr(getattr(self, '_profile', None), 'x', None)",
                  "getattr(getattr(self, '_arm_profile', None), 'torque_service')"):
        assert profile_read_field(ast.parse(other).body[0].value) is None


SYNTHETIC_SERVED = {"/a": "p/msg/A", "/svc": "p/srv/S", "/only": "p/msg/O"}
SYNTHETIC_ARM = {"/" + WILDCARD + "/x": "p/msg/X"}
SYNTHETIC_MANIFEST = {"served": dict(SYNTHETIC_SERVED),
                      "used": {"/a": "p/msg/A", "/svc": "p/srv/S", "/cam/x": "p/msg/X"},
                      "allowlist": {"/only": "a reason"}, "arm_side": {"/cam/x": "p/msg/X"}}


def _changed(served=None, arm=None, **manifest):
    """The synthetic wire with ``served``, ``arm`` or a manifest section replaced."""
    return (SYNTHETIC_SERVED if served is None else served, SYNTHETIC_ARM if arm is None else arm,
            {**SYNTHETIC_MANIFEST, **manifest})


@pytest.mark.stack
@pytest.mark.parametrize("case, wire, expected", [
    ("nothing differs", _changed(), {}),
    ("a served type the manifest does not list", _changed(served={**SYNTHETIC_SERVED, "/a": "p/msg/B"}),
     {"the package serves what the manifest does not list, or with another type": ["/a: p/msg/B != p/msg/A"]}),
    ("a served name the manifest does not list", _changed(served={**SYNTHETIC_SERVED, "/new": "p/msg/N"}),
     {"the package serves what the manifest does not list, or with another type": ["/new: p/msg/N != None"],
      "served, React names it nowhere": ["/new"]}),
    ("an arm-side name React uses, not listed as arm side", _changed(arm_side={}),
     {"the arm and camera side's names React uses changed": ["/cam/x"],
      "React names it, nothing serves it": ["/cam/x"]}),
    ("the arm side serves another type than listed", _changed(arm={"/" + WILDCARD + "/x": "p/msg/Y"}),
     {"the arm and camera side serve it with another type than the manifest lists":
      ["/cam/x: ['p/msg/Y'] != p/msg/X"]}),
    ("the package and the arm side, two types", _changed(arm={**SYNTHETIC_ARM, "/a": "p/msg/Z"}),
     {"the arm and camera side's names React uses changed": ["/a"],
      "the package and the arm side serve it with two types": ["/a: p/msg/A and ['p/msg/Z']"]}),
    ("allowlisted, not served", _changed(allowlist={"/only": "a reason", "/gone": "a reason"}),
     {"allowlisted, the package does not serve it": ["/gone"]}),
    ("allowlisted, React names it", _changed(used={**SYNTHETIC_MANIFEST["used"], "/only": "p/msg/O"}),
     {"allowlisted, React names it": ["/only"]}),
    ("React names what nothing serves", _changed(used={**SYNTHETIC_MANIFEST["used"], "/ghost": "p/msg/G"}),
     {"React names it, nothing serves it": ["/ghost"]}),
    ("React names it with another type", _changed(used={**SYNTHETIC_MANIFEST["used"], "/a": "p/msg/B"}),
     {"React names it with another type than the robot serves it with": ["/a: p/msg/B != p/msg/A"]}),
    ("React names an arm-side name with another type",
     _changed(used={**SYNTHETIC_MANIFEST["used"], "/cam/x": "p/msg/Y"}),
     {"React names it with another type than the robot serves it with": ["/cam/x: p/msg/Y != p/msg/X"]}),
])
def test_each_kind_of_wire_problem_is_found(case, wire, expected):
    assert wire_problems(*wire) == expected, case


@pytest.mark.stack
def test_a_consumer_is_held_to_the_package_and_to_the_arm_side():
    consumed = [("/a", "p/msg/A", "x.py:1"), ("/a", "p/msg/B", "x.py:2"), ("/cam/x", "p/msg/X", "y.py:1"),
                ("/cam/x", "p/msg/Y", "y.py:2"), ("/none", "p/msg/N", "z.py:1")]
    checked, elsewhere, wrong = consumer_mismatches(consumed, {"/a": "p/msg/A"}, SYNTHETIC_ARM)
    assert (sorted(checked), sorted(elsewhere)) == (["/a", "/cam/x"], ["/none"])
    assert wrong == ["x.py:2: /a as p/msg/B, served as ['p/msg/A']", "y.py:2: /cam/x as p/msg/Y, served as ['p/msg/X']"]


@pytest.mark.stack
def test_this_halfs_real_tree_checks_are_as_pinned():
    """The real-tree tests compare through wire_problems, consumer_mismatches and not_built_as_named, whose unit
    tests fence each comparison; this fences the tests themselves, as REACT_PINNED fences React's."""
    source = Path(__file__).read_text(encoding="utf-8")
    for piece in PYTHON_PINNED:
        assert ("\n" + source).count("\n" + piece) == 1, f"this half does not read, once: {piece[:90]}"


@pytest.mark.stack
def test_a_type_imported_again_as_the_same_class_is_one_type(tmp_path):
    def read(text):
        PyModule._cache.clear()
        module = _py(tmp_path, "again.py", "from std_msgs.msg import String\n" + text)
        call = next(module.calls("create_publisher"))[0]
        return module.type_of(call.args[0], "msg")
    assert read("class N:\n    def f(self, n):\n        from std_msgs.msg import String\n"
                "        n.create_publisher(String, '/a', 1)\n") == "std_msgs/msg/String"
    for other in ("from std_msgs.msg import Bool as String\n", "from example_msgs.msg import String\n",
                  "from std_msgs.srv import String\n", "String = String\n"):
        with pytest.raises(Unresolvable):
            read("class N:\n    def f(self, n):\n        " + other + "        n.create_publisher(String, '/a', 1)\n")


@pytest.mark.stack
@pytest.mark.parametrize("write", [
    "        self._ros.CompressedImage = Image\n",
    "        setattr(self._ros, 'CompressedImage', Image)\n",
    "        del self._ros.CompressedImage\n",
    "        vars(self._ros)['CompressedImage'] = Image\n",
])
def test_a_namespace_member_written_after_it_is_built_is_refused(tmp_path, write):
    text = ("import types\nfrom sensor_msgs.msg import Image\n"
            "def _ros():\n    from sensor_msgs.msg import CompressedImage\n"
            "    return types.SimpleNamespace(CompressedImage=CompressedImage)\n"
            "class N:\n    def start(self):\n        self._ros = _ros()\n{write}"
            "    def f(self, n):\n        n.create_subscription(self._ros.CompressedImage, '/a', cb, 1)\n")
    PyModule._cache.clear()
    clean = _py(tmp_path, "clean.py", text.format(write=""))
    call = next(clean.calls("create_subscription"))[0]
    assert clean.type_of(call.args[0], "msg") == "sensor_msgs/msg/CompressedImage"
    PyModule._cache.clear()
    written = _py(tmp_path, "written.py", text.format(write=write))
    with pytest.raises(Unresolvable):
        written.type_of(next(written.calls("create_subscription"))[0].args[0], "msg")


@pytest.mark.stack
def test_the_profile_module_is_written_nowhere(tmp_path):
    """robot_profiles.py joins the modules untouched_modules holds: its resolve() replaced through the module fails."""
    profile_field_values("torque_service")
    assert PROFILES_PY.resolve() in READ_FROM
    PyModule._cache.clear()
    user = tmp_path / "overrides.py"
    user.write_text("from physical_ai_server import robot_profiles\n"
                    "robot_profiles.resolve = lambda profile_id: None\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="writes a module the inventory reads"):
        untouched_modules([user], READ_FROM, set())
