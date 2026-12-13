# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The wire inventory (spec C, C4-02, acceptance 1; F-17): the server package serves what React uses.

The served side is read from the package by AST: the services of ``PhysicalAIServer._init_ros_service`` (its
``service_definitions``), ``Communicator.init_services`` and ``DatenService._wire_ros`` (a ``create_service``
anywhere else fails here), and the topic of every ``create_publisher``. The used side is read from React's
non-test source: the ``name`` handed to ``new ROSLIB.Topic`` / ``new ROSLIB.Service`` and the first argument
of every ``callService`` call, never every ``'/…'`` literal. Both sides are equal up to these named rules:

* a relative name is resolved against the node's namespace ``/`` first (Appendix 1 A1 rule 6);
* a name held in a constant, or built as constant + literal, is resolved through the constant's literal
  assignment; in React also through an import, a member of an object of literals, a conditional, a template,
  and a parameter (its default and the value every caller hands it, a component's as a JSX attribute);
* config-made topics: the ``leader`` entries of every ``joint_topic_list`` in the server's ``config/*.yaml``,
  the publishers ``Communicator.init_publishers`` creates from them;
* stream topics: ``<t>/compressed`` the package publishes is used when React names ``<t>`` as a stream topic
  in a constant of ``STREAM_TOPICS`` (every stream reaches ``videoStreamUrl`` as a runtime value);
* ``ARM_SIDE``: the SEVEN names React uses that the arm and camera side serve, derived from the
  ``create_publisher`` / ``create_service`` names of the files ``native/engine/edubotics_sources.py`` lists
  (an f-string segment matches one ROS name segment); the test fails when that set changes;
* ``ALLOWLIST``: exactly three names the package serves and React names nowhere, each with its reason.

The camera topics ``useCameraLiveness`` subscribes to are config-made too: its one site (``CAMERA_SITES``) is
resolved to the config's ``camera_topic_list``, every hop from the config to the site pinned
(``camera_list_topics``), and met exactly once. Any other site whose name cannot be resolved fails the test.

Fail closed, never narrow: a name bound more than once or other than by one plain assignment (a parameter, a
loop variable, ``+=``, ``let`` written again), the service table mutated or handed on, a config publisher's
topic other than its loop variable, ``create_publisher`` / ``create_service`` reached through ``getattr`` or an
alias, an action server, ROSLIB reached other than as ``new ROSLIB.X(…)`` (a Topic or Service with an object
literal), a function with a ROS-name parameter handed on as a value, imported under another name, as a
namespace, re-exported or imported at run time: each fails the test instead of being read as nothing.

A ``stack`` test: PyYAML reads the config files.
"""

from __future__ import annotations

import ast
from collections import namedtuple
from pathlib import Path
import re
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
REACT_SRC = REPO / "physical_ai_tools" / "physical_ai_manager" / "src"

# The three functions that create the package's services: (file, class, function).
SERVICE_SITES = frozenset({
    (NODE_PY, "PhysicalAIServer", "_init_ros_service"),
    (COMMUNICATOR_PY, "Communicator", "init_services"),
    (DATEN_SERVICE_PY, "DatenService", "_wire_ros"),
})
# The one function whose publishers take their topics from the config files.
CONFIG_PUBLISHERS = (COMMUNICATOR_PY, "Communicator", "init_publishers")

ALLOWLIST = {
    "/huggingface/control": "served for an old page's upload; its download and delete modes are refused",
    "/leader/joint_trajectory": "the command rail: the server writes it, the arm follows it, no page names it",
    "/collision_flag": "the OMX collision monitor's latch for the leader broadcaster; leaves with C7-07",
}
ARM_SIDE = frozenset({
    "/edubotics/activate", "/edubotics/activation_state", "/edubotics/scene_camera_profile",
    "/edubotics/tower_state", "/joint_states", "/scene/image_raw/compressed", "/gripper/image_raw/compressed",
})
# (module under REACT_SRC, exported constant): topics React streams through /video/stream.
STREAM_TOPICS = (("components/Workshop/calibration/calibrationCopy.js", "CALIBRATION_PREVIEW_TOPIC"),)
# (module under REACT_SRC, the name expression at the site): the site whose names are the robot's camera list.
CAMERA_SITES = (("hooks/useCameraLiveness.js", "fullTopic"),)
# ROSLIB classes React may construct: the two that name a ROS endpoint (``ros_sites`` reads them) and three that
# name none.
ROSLIB_CLASSES = frozenset({"Topic", "Service", "Ros", "ServiceRequest", "Message"})

WILDCARD = "\0"   # one ROS name segment an f-string fills at run time


class Unresolvable(Exception):
    """A name expression this inventory cannot reduce to string literals."""


def _union(sets):
    out = set()
    for s in sets:
        out |= s
    return frozenset(out)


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


def plain_serving_calls(module):
    """Refuse every way of serving a name the inventory cannot follow: ``create_publisher`` / ``create_service``
    reached other than by calling it where it is named (``getattr``, an alias, a method of that name) and any
    action server."""
    for node in ast.walk(module.tree):
        parent = module.parent.get(node)
        if isinstance(node, ast.Attribute) and node.attr in SERVING:
            evasive = not (isinstance(parent, ast.Call) and parent.func is node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            evasive = node.value in SERVING
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            evasive = node.name in SERVING
        elif isinstance(node, ast.Name):
            evasive = node.id in SERVING or node.id == "ActionServer"
        elif isinstance(node, ast.Attribute):
            evasive = node.attr == "ActionServer"
        elif isinstance(node, ast.ImportFrom):
            evasive = (node.module or "").startswith("rclpy.action")
        elif isinstance(node, ast.Import):
            evasive = any(a.name.startswith("rclpy.action") for a in node.names)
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


def service_table_names(module, func):
    """The names of ``_init_ros_service``'s table: ONE list literal, only ever iterated by
    ``for entry in service_definitions``, every entry unpacked into ``service_name`` (bound in no other way),
    the name each ``create_service`` there is handed."""
    inside = [n for n in ast.walk(func) if n is not func]
    table = _plain_value(module, _binders(inside, "service_definitions"))
    assert isinstance(table, ast.List), "service_definitions is not bound once, to one list literal"
    for n in inside:
        if isinstance(n, ast.Name) and n.id == "service_definitions" and isinstance(n.ctx, ast.Load):
            loop = module.parent.get(n)
            assert (isinstance(loop, ast.For) and loop.iter is n and isinstance(loop.target, ast.Name)
                    and loop.target.id == "entry"), "service_definitions is mutated or handed on"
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
    return frozenset(names)


def served_by(name, created):
    """Whether ``name`` is one of ``created`` (a WILDCARD matching one name segment)."""
    return any(re.fullmatch(re.escape(c).replace(re.escape(WILDCARD), "[^/]+"), name) for c in created)


# ── the React side: a JavaScript/JSX scanner and a resolver over its tokens ──────────────────────

Tok = namedtuple("Tok", "kind value nl")   # kind: id str tpl num regex punct jsx sep; nl: a line break before

_PUNCT = sorted(">>>= ... === !== **= <<= >>= >>> &&= ||= ??= => == != <= >= && || ?? ?. ++ -- += -= *= /= %= "
                "&= |= ^= ** << >>".split(), key=len, reverse=True)
_EXPR_AFTER = frozenset("return typeof instanceof in of new delete void throw case do else yield await "
                        "default extends".split())   # keywords after which '/' is a regex and '<' JSX
_ID = re.compile(r"#?(?:[^\W\d]|\$)(?:\w|\$)*")
_NUM = re.compile(r"0[xXoObB][0-9a-fA-F_]+n?|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d+)?n?")
_JSX_NAME = re.compile(r"[A-Za-z_$][\w$.:-]*")
_JSX_ATTR = re.compile(r"[A-Za-z_$][\w$:-]*")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
_FUNCTION_WRAPPERS = frozenset({"useCallback", "useMemo", "memo", "forwardRef"})
_HOOKS = frozenset({"useCallback", "useMemo", "useEffect", "useLayoutEffect", "useImperativeHandle"})
_ASSIGN_OPS = frozenset("= += -= *= /= %= **= <<= >>= >>>= &= |= ^= &&= ||= ??=".split())


class JsSource:
    """One React module as tokens (every JSX expression container inlined between two ``sep`` tokens) with its
    JSX attributes, its bracket pairs and its declarations."""

    _cache = {}

    @classmethod
    def of(cls, path, root=REACT_SRC):
        path = Path(path).resolve()
        if path not in cls._cache:
            cls._cache[path] = cls(path, root)
        return cls._cache[path]

    def __init__(self, path, root):
        self.path, self.root = path, root
        self.rel = path.relative_to(root).as_posix()
        self.src = path.read_text(encoding="utf-8")
        self.n = len(self.src)
        self.toks = []
        self.attrs = []          # (element, attribute, value): ("str", text) | ("expr", lo, hi) | ("other",)
        self._in_template = 0
        self._js(0, until_brace=False)
        self.close, self.parent = {}, []
        stack = []
        for k, t in enumerate(self.toks):
            self.parent.append(stack[-1] if stack else -1)
            if t.kind == "punct" and t.value in ("(", "[", "{"):
                stack.append(k)
            elif t.kind == "punct" and t.value in (")", "]", "}"):
                if not stack or self.toks[stack[-1]].value + t.value not in ("()", "[]", "{}"):
                    raise AssertionError(f"{self.rel}: unbalanced {t.value}")
                self.close[stack.pop()] = k
        if stack:
            raise AssertionError(f"{self.rel}: unclosed {self.toks[stack[-1]].value}")

    # -- scanning --

    def _fail(self, i, what):
        raise AssertionError(f"{self.rel}:{self.src.count(chr(10), 0, i) + 1}: {what}")

    def _push(self, kind, value, nl=False):
        self.toks.append(Tok(kind, value, nl))

    def _expr_allowed(self):
        if not self.toks:
            return True
        t = self.toks[-1]
        if t.kind == "punct":
            return t.value not in (")", "]", "}")
        return t.kind == "sep" or (t.kind == "id" and t.value in _EXPR_AFTER)

    def _ws(self, i):
        nl = False
        while i < self.n:
            c = self.src[i]
            if c == "\n" or c in "\u2028\u2029":
                nl, i = True, i + 1
            elif c.isspace() or c == "\ufeff":
                i += 1
            elif self.src.startswith("//", i):
                j = self.src.find("\n", i)
                i = self.n if j < 0 else j
            elif self.src.startswith("/*", i):
                j = self.src.find("*/", i + 2)
                if j < 0:
                    self._fail(i, "unclosed comment")
                nl, i = nl or "\n" in self.src[i:j], j + 2
            else:
                break
        return i, nl

    def _js(self, i, until_brace):
        depth = 0
        while True:
            i, nl = self._ws(i)
            if i >= self.n:
                if until_brace:
                    self._fail(i, "unclosed {")
                return i
            c = self.src[i]
            if c in "'\"":
                i = self._string(i, nl)
            elif c == "`":
                i = self._template(i, nl)
            elif c.isdigit() or (c == "." and self.src[i + 1:i + 2].isdigit()):
                m = _NUM.match(self.src, i)
                self._push("num", m.group(), nl)
                i = m.end()
            elif _ID.match(self.src, i):
                m = _ID.match(self.src, i)
                self._push("id", m.group(), nl)
                i = m.end()
            elif c == "/" and self._expr_allowed():
                i = self._regex(i, nl)
            elif c == "<" and self._expr_allowed() and re.match(r"[A-Za-z_$>]", self.src[i + 1:i + 2]):
                i = self._jsx(i)
                self._push("jsx", "", nl)
            else:
                p = next((p for p in _PUNCT if self.src.startswith(p, i)), c)
                if p == "{":
                    depth += 1
                elif p == "}":
                    if depth == 0:
                        if until_brace:
                            return i + 1
                        self._fail(i, "unbalanced }")
                    depth -= 1
                self._push("punct", p, nl)
                i += len(p)

    def _escape(self, j):
        c = self.src[j + 1]
        if c == "\n":
            return "", j + 2
        if c == "x":
            return chr(int(self.src[j + 2:j + 4], 16)), j + 4
        if c == "u" and self.src[j + 2] == "{":
            k = self.src.index("}", j)
            return chr(int(self.src[j + 3:k], 16)), k + 1
        if c == "u":
            return chr(int(self.src[j + 2:j + 6], 16)), j + 6
        return _ESCAPES.get(c, c), j + 2

    def _string(self, i, nl):
        quote, j, out = self.src[i], i + 1, []
        while True:
            if j >= self.n or self.src[j] == "\n":
                self._fail(i, "unclosed string")
            c = self.src[j]
            if c == quote:
                break
            if c == "\\":
                text, j = self._escape(j)
                out.append(text)
            else:
                out.append(c)
                j += 1
        self._push("str", "".join(out), nl)
        return j + 1

    def _template(self, i, nl):
        i, parts, buf = i + 1, [], []
        while True:
            if i >= self.n:
                self._fail(i, "unclosed template")
            c = self.src[i]
            if c == "`":
                break
            if c == "\\":
                text, i = self._escape(i)
                buf.append(text)
            elif c == "$" and self.src.startswith("{", i + 1):
                parts.append("".join(buf))
                buf = []
                outer, self.toks = self.toks, []
                self._in_template += 1
                i = self._js(i + 2, until_brace=True)
                self._in_template -= 1
                parts.append(tuple(self.toks))
                self.toks = outer
            else:
                buf.append(c)
                i += 1
        parts.append("".join(buf))
        if len(parts) == 1:
            self._push("str", parts[0], nl)
        else:
            self._push("tpl", tuple(parts), nl)
        return i + 1

    def _regex(self, i, nl):
        j, in_class = i + 1, False
        while True:
            if j >= self.n or self.src[j] == "\n":
                self._fail(i, "unclosed regular expression")
            c = self.src[j]
            if c == "\\":
                j += 2
                continue
            if c == "[":
                in_class = True
            elif c == "]":
                in_class = False
            elif c == "/" and not in_class:
                break
            j += 1
        j += 1
        while j < self.n and (self.src[j].isalnum() or self.src[j] in "_$"):
            j += 1
        self._push("regex", self.src[i:j], nl)
        return j

    def _inline(self, i):
        """A JSX expression container from after its '{'; returns the token range of its expression."""
        self._push("sep", "")
        lo = len(self.toks)
        i = self._js(i, until_brace=True)
        hi = len(self.toks)
        self._push("sep", "")
        return i, lo, hi

    def _attr(self, element, attr, value):
        if not self._in_template:
            self.attrs.append((element, attr, value))

    def _jsx(self, i):
        """A JSX element or fragment from its '<' to the end of its closing tag."""
        i += 1
        if self.src.startswith(">", i):
            return self._children(i + 1, "")
        name = _JSX_NAME.match(self.src, i).group()
        i += len(name)
        while True:
            i, _ = self._ws(i)
            if self.src.startswith("/>", i):
                return i + 2
            if self.src.startswith(">", i):
                return self._children(i + 1, name)
            if self.src.startswith("{", i):          # {...spread}
                i, _, _ = self._inline(i + 1)
                self._attr(name, None, ("other",))
                continue
            m = _JSX_ATTR.match(self.src, i)
            if not m:
                self._fail(i, f"unreadable attribute of <{name}>")
            attr = m.group()
            i, _ = self._ws(m.end())
            if not self.src.startswith("=", i):
                self._attr(name, attr, ("other",))
                continue
            i, _ = self._ws(i + 1)
            c = self.src[i]
            if c in "'\"":
                j = self.src.find(c, i + 1)
                if j < 0:
                    self._fail(i, "unclosed attribute string")
                self._attr(name, attr, ("str", self.src[i + 1:j]))
                i = j + 1
            elif c == "{":
                i, lo, hi = self._inline(i + 1)
                self._attr(name, attr, ("expr", lo, hi))
            elif c == "<":
                i = self._jsx(i)
                self._attr(name, attr, ("other",))
            else:
                self._fail(i, f"unreadable value of {attr}")

    def _children(self, i, name):
        while True:
            m = re.compile(r"[<{]").search(self.src, i)
            if not m:
                self._fail(i, f"<{name}> is not closed")
            i = m.start()
            if self.src[i] == "{":
                i, _, _ = self._inline(i + 1)
            elif self.src.startswith("</", i):
                j = self.src.find(">", i)
                if self.src[i + 2:j].strip() != name:
                    self._fail(i, f"</{self.src[i + 2:j].strip()}> closes <{name}>")
                return j + 1
            else:
                i = self._jsx(i)

    # -- reading the tokens --

    def text(self, lo, hi):
        return " ".join(str(t.value) for t in self.toks[lo:hi])

    def line(self, k):
        return f"{self.rel}: {self.text(k, min(k + 6, len(self.toks)))}"

    def is_(self, k, *values):
        return all(0 <= k + d < len(self.toks) and self.toks[k + d].value == v for d, v in enumerate(values))

    def segments(self, o):
        """The comma-separated ranges inside the bracket at ``o``."""
        out, start = [], o + 1
        for k in range(o + 1, self.close[o]):
            if self.parent[k] == o and self.toks[k].value == ",":
                out.append((start, k))
                start = k + 1
        if start < self.close[o]:
            out.append((start, self.close[o]))
        return out

    def expression_end(self, lo):
        """The end of the expression starting at ``lo``: the first ``,`` ``;``, closing bracket or JSX container
        boundary at its depth, or a line break that ends a statement (no semicolon)."""
        k, base = lo, self.parent[lo]
        while k < len(self.toks):
            t = self.toks[k]
            if t.kind == "sep" or (self.parent[k] == base and t.kind == "punct" and t.value in ",;)]}"):
                return k
            if k > lo and t.nl and t.kind in ("id", "str", "num", "tpl") and (
                    self.toks[k - 1].kind in ("id", "str", "num", "tpl", "regex", "jsx")
                    or self.toks[k - 1].value in (")", "]", "}")):
                return k
            k = self.close[k] + 1 if t.kind == "punct" and t.value in "([{" else k + 1
        return k

    def scope(self, k):
        """The token range a binding at ``k`` is visible in: its innermost enclosing block, else the module."""
        p = self.parent[k]
        while p >= 0 and self.toks[p].value != "{":
            p = self.parent[p]
        return (p, self.close[p]) if p >= 0 else (-1, len(self.toks))

    def function_name(self, o):
        """The name a parameter list at ``o`` belongs to: ``function f(`` / ``f = (…) =>`` /
        ``f = useCallback((…) =>``; None for any other function."""
        if self.is_(o - 2, "function") and self.toks[o - 1].kind == "id":
            return self.toks[o - 1].value
        k = o - 1
        if self.is_(k, "async"):
            k -= 1
        if self.is_(k, "(") and self.toks[k - 1].kind == "id" and self.toks[k - 1].value in _FUNCTION_WRAPPERS:
            k -= 2
            if self.is_(k, "."):
                k -= 2
        if self.is_(k, "=") and self.toks[k - 1].kind == "id":
            return self.toks[k - 1].value
        return None

    def parameter_list(self, o):
        """Whether the ``(`` at ``o`` opens a function's parameters."""
        if self.toks[o].value != "(":
            return False
        return (self.is_(self.close[o] + 1, "=>") or self.is_(o - 1, "function")
                or (self.is_(o - 2, "function") and self.toks[o - 1].kind == "id"))

    def body(self, o):
        """The token range of the function body after the parameter list at ``o``."""
        k = self.close[o] + 1
        if self.is_(k, "=>"):
            k += 1
        if self.is_(k, "{"):
            return (k, self.close[k])
        return (k, self.expression_end(k))

    def bindings(self, name):
        """Every place ``name`` is bound: (kind, scope, info)."""
        return [b for k, t in enumerate(self.toks) if t.kind == "id" and t.value == name
                for b in [self._binding_at(k)] if b]

    def _binding_at(self, k):
        """(kind, scope, info) when the identifier at ``k`` declares a binding, else None."""
        if self.is_(k - 1, "."):
            return None
        p = self.parent[k]
        if any(self.is_(k - 1, w) for w in ("const", "let", "var")):
            init = (k + 2, self.expression_end(k + 2)) if self.is_(k + 1, "=") else None
            return ("const", self.scope(k), init)
        if self.is_(k - 1, "function"):
            return ("function", self.scope(k), None)
        if p >= 0 and self.parameter_list(p) and self._starts_segment(p, k):
            default = (k + 2, self.expression_end(k + 2)) if self.is_(k + 1, "=") else None
            index = sum(1 for s in self.segments(p) if s[1] <= k)
            return ("param", self.body(p), (self.function_name(p), index, None, default))
        if (p >= 0 and self.toks[p].value == "{" and self.parent[p] >= 0
                and self.parameter_list(self.parent[p]) and self._pattern_binding(p, k)):
            o = self.parent[p]
            key, default = self._pattern_binding(p, k)
            index = sum(1 for s in self.segments(o) if s[1] <= p)
            return ("param", self.body(o), (self.function_name(o), index, key, default))
        if self.is_(k + 1, "=>"):
            return ("param", self.body_of_bare_arrow(k), (None, 0, None, None))
        if p >= 0 and self._declared_pattern(p):
            return ("runtime", self.scope(p), None)
        return None

    def reassigned(self, name, scope):
        """Whether ``name`` is written anywhere in ``scope`` other than where it is declared: an assignment
        operator, ``++``/``--``, a destructuring assignment or a ``for (name of …)`` head."""
        for k in range(max(scope[0], 0), min(scope[1], len(self.toks))):
            t = self.toks[k]
            if t.kind != "id" or t.value != name or self.is_(k - 1, ".") or self._binding_at(k):
                continue
            after = self.toks[k + 1].value if k + 1 < len(self.toks) else None
            if after in _ASSIGN_OPS or after in ("++", "--") or self.is_(k - 1, "++") or self.is_(k - 1, "--"):
                return True
            p = self.parent[k]
            if after in ("of", "in") and p >= 0 and self.is_(p - 1, "for"):
                return True
            while p >= 0 and self.toks[p].value in ("[", "{"):
                if self.is_(self.close[p] + 1, "="):
                    return True
                p = self.parent[p]
        return False

    def mentions(self, name):
        """Where the identifier ``name`` occurs (never a property after ``.``)."""
        return [k for k, t in enumerate(self.toks) if t.kind == "id" and t.value == name and not self.is_(k - 1, ".")]

    def only_called(self, function):
        """Refuse ``function`` handed on as a value: every mention is a call, its declaration, an import or
        export of it under its own name, or an entry of a hook's dependency list."""
        for k in self.mentions(function):
            if (self.is_(k + 1, "(") or self._binding_at(k) or self._in_hook_deps(k)
                    or self._plain_import_export(k)):
                continue
            raise Unresolvable(f"{self.line(k)}: {function} is handed on as a value")

    def _in_hook_deps(self, k):
        p = self.parent[k]
        o = self.parent[p] if p >= 0 else -1
        return (p >= 0 and self.toks[p].value == "[" and o > 0 and self.toks[o].value == "("
                and self.toks[o - 1].value in _HOOKS and self.segments(o)[-1][0] == p)

    def _plain_import_export(self, k):
        """An ``import { f }`` / ``export { f }`` / ``export default f`` entry of ``f`` under its own name."""
        if self.is_(k - 2, "export", "default") and self.parent[k] == -1:
            return True
        p = self.parent[k]
        if (p < 0 or self.parent[p] != -1 or self.toks[p].value != "{"
                or self.is_(k + 1, "as") or self.is_(k - 1, "as")):
            return False
        q = p - 3 if self.is_(p - 1, ",") else p - 1      # `import Default, { f }`
        return q >= 0 and self.toks[q].value in ("import", "export")

    def exported_as(self, function):
        """The names this module exports ``function`` under (``function`` and/or ``"default"``); an export under
        another name cannot be followed."""
        out = set()
        for k in self.mentions(function):
            p = self.parent[k]
            if p == -1:
                if self.is_(k - 2, "export", "default") or self.is_(k - 3, "export", "default", "function"):
                    out.add("default")
                elif (any(self.is_(k - 2, "export", w) for w in ("function", "const", "let", "var"))
                      or self.is_(k - 3, "export", "async", "function")):
                    out.add(function)
            elif self.toks[p].value == "{" and self.parent[p] == -1 and self.is_(p - 1, "export"):
                if self.is_(k + 1, "as"):
                    raise Unresolvable(f"{self.line(k)}: {function} is exported under another name")
                out.add(function)
        return out

    def module_path(self, spec):
        """The file a relative import ``spec`` names, else None."""
        if not spec.startswith("."):
            return None
        base = (self.path.parent / spec).resolve()
        for candidate in (base, *(base.with_name(base.name + e) for e in (".js", ".jsx")),
                          base / "index.js", base / "index.jsx"):
            if candidate.is_file():
                return candidate
        return None

    def specifiers(self):
        """(how, specifier) of every module this one reads: ``import`` (a static import), ``export`` (a
        re-export) or ``dynamic`` (``import(…)``)."""
        out = []
        for k, t in enumerate(self.toks):
            if t.kind != "str":
                continue
            if self.is_(k - 2, "import", "("):
                out.append(("dynamic", t.value))
            elif self.is_(k - 1, "import") and self.parent[k] == -1:
                out.append(("import", t.value))
            elif self.is_(k - 1, "from") and self.parent[k] == -1:
                j = k - 2
                while j >= 0 and (self.parent[j] != -1 or self.toks[j].value not in ("import", "export")):
                    j -= 1
                out.append((self.toks[j].value if j >= 0 else "?", t.value))
        return out

    def importers(self, function):
        """The other modules that call ``function`` of this one: every module importing it under its own name.
        Importing it under another name, as a namespace or the default, re-exporting this module or importing
        it at run time cannot be followed."""
        names = self.exported_as(function)
        if not names:
            return []
        stem = self.path.parent.name if self.path.stem == "index" else self.path.stem
        out = []
        for p in react_sources(self.root):
            if p == self.path or stem not in p.read_text(encoding="utf-8"):
                continue
            src = JsSource.of(p, self.root)
            for local, (spec, exported) in src.imports().items():
                if src.module_path(spec) != self.path:
                    continue
                if exported == function and local == function:
                    out.append(src)
                elif exported in names or exported == "*":
                    raise Unresolvable(f"{src.rel}: imports {exported} of {self.rel} as {local}")
            for how, spec in src.specifiers():
                if how != "import" and src.module_path(spec) == self.path:
                    raise Unresolvable(f"{src.rel}: reaches {self.rel} through a re-export or a run-time import")
        return out

    def body_of_bare_arrow(self, k):
        j = k + 2
        return (j, self.close[j]) if self.is_(j, "{") else (j, self.expression_end(j))

    def _starts_segment(self, o, k):
        return any(s[0] == k or (s[0] == k - 1 and self.is_(s[0], "...")) for s in self.segments(o))

    def _pattern_binding(self, p, k):
        """(key, default range) when ``k`` binds a property of the object pattern at ``p``
        (``{key}``, ``{key = d}``, ``{key: k}``, ``{key: k = d}``), else None."""
        for lo, hi in self.segments(p):
            renamed = self.is_(lo + 1, ":")
            if k != (lo + 2 if renamed else lo) or self.is_(lo, "..."):
                continue
            return self.toks[lo].value, ((k + 2, hi) if self.is_(k + 1, "=") else None)
        return None

    def _declared_pattern(self, p):
        """Whether the bracket at ``p`` is (inside) a destructuring ``const``/``let``/``var`` pattern."""
        while p >= 0 and self.toks[p].value in ("{", "["):
            if any(self.is_(p - 1, w) for w in ("const", "let", "var")):
                return True
            p = self.parent[p]
        return False

    def calls_of(self, name):
        """The '(' of every call of the plain name ``name``."""
        return [k + 1 for k, t in enumerate(self.toks)
                if t.kind == "id" and t.value == name and self.is_(k + 1, "(")
                and not self.is_(k - 1, ".") and not self.is_(k - 1, "function")]

    def imports(self):
        """local name -> (module specifier, imported name; "default" or "*" for those forms)."""
        out = {}
        for k, t in enumerate(self.toks):
            if t.kind != "id" or t.value != "import" or self.parent[k] != -1 or self.is_(k + 1, "("):
                continue
            j = k + 1
            while self.toks[j].kind != "str":
                j += 1
            clause, braces, i = self.toks[k + 1:j], False, 0
            while i < len(clause):
                v = clause[i].value
                if v in ("{", "}"):
                    braces = v == "{"
                elif v == "*":
                    out[clause[i + 2].value] = (self.toks[j].value, "*")
                    i += 2
                elif clause[i].kind == "id" and v != "from":
                    renamed = i + 2 < len(clause) and clause[i + 1].value == "as"
                    out[clause[i + 2].value if renamed else v] = (self.toks[j].value, v if braces else "default")
                    i += 2 if renamed else 0
                i += 1
        return out

    def module(self, spec):
        if not spec.startswith("."):
            raise Unresolvable(f"{self.rel}: package import {spec}")
        path = self.module_path(spec)
        if path is None:
            raise Unresolvable(f"{self.rel}: no module {spec}")
        return JsSource.of(path, self.root)

    # -- resolving --

    def value(self, lo, hi):
        """The strings (or, for an object literal, the key -> (source, range) table) a token range is."""
        while self.is_(lo, "(") and self.close.get(lo) == hi - 1:
            lo, hi = lo + 1, hi - 1
        if hi <= lo:
            raise Unresolvable(f"{self.rel}: an empty expression")
        top = [k for k in range(lo, hi) if self.parent[k] == self.parent[lo]]
        if any(self.toks[k].value == "?" for k in top):
            q = next(k for k in top if self.toks[k].value == "?")
            depth, c = 0, None
            for k in (k for k in top if k > q):
                depth += {"?": 1, ":": -1}.get(self.toks[k].value, 0)
                if depth < 0:
                    c = k
                    break
            return self.strings(q + 1, c) | self.strings(c + 1, hi)
        if any(self.toks[k].value == "+" and k > lo for k in top):
            out, start = {""}, lo
            for k in [k for k in top if self.toks[k].value == "+" and k > lo] + [hi]:
                out = {a + b for a in out for b in self.strings(start, k)}
                start = k + 1
            return frozenset(out)
        t = self.toks[lo]
        if hi - lo == 1 and t.kind == "str":
            return frozenset({t.value})
        if hi - lo == 1 and t.kind == "tpl":
            out = {""}
            for part in t.value:
                if isinstance(part, str):
                    out = {a + part for a in out}
                elif len(part) == 1 and part[0].kind in ("id", "str"):
                    got = self.identifier(part[0].value, lo) if part[0].kind == "id" else {part[0].value}
                    out = {a + b for a in out for b in got}
                else:
                    raise Unresolvable(f"{self.rel}: a template field {' '.join(x.value for x in part)}")
            return frozenset(out)
        if hi - lo == 1 and t.kind == "id":
            return self.identifier(t.value, lo)
        if self.is_(lo, "{") and self.close[lo] == hi - 1:
            table = {}
            for a, b in self.segments(lo):
                if self.is_(a + 1, ":") and self.toks[a].kind in ("id", "str"):
                    table[self.toks[a].value] = (self, a + 2, b)
                elif b - a == 1 and self.toks[a].kind == "id":
                    table[self.toks[a].value] = (self, a, b)
                else:
                    raise Unresolvable(f"{self.rel}: an object entry {self.text(a, b)}")
            return table
        if self.is_(lo, "Object", ".", "freeze", "(") and self.close[lo + 3] == hi - 1:
            return self.value(lo + 4, hi - 1)
        if t.kind == "id" and hi - lo == 3 and self.is_(lo + 1, ".") and self.toks[lo + 2].kind == "id":
            table = self.identifier(t.value, lo)
            if isinstance(table, dict) and self.toks[lo + 2].value in table:
                src, a, b = table[self.toks[lo + 2].value]
                return src.strings(a, b)
        if t.kind == "id" and self.is_(lo + 1, "[") and self.close[lo + 1] == hi - 1:
            table = self.identifier(t.value, lo)
            if isinstance(table, dict):
                return _union(src.strings(a, b) for src, a, b in table.values())
        raise Unresolvable(f"{self.rel}: {self.text(lo, hi)}")

    def strings(self, lo, hi):
        got = self.value(lo, hi)
        if isinstance(got, dict):
            raise Unresolvable(f"{self.rel}: an object where a name belongs: {self.text(lo, hi)}")
        return got

    def identifier(self, name, at):
        visible = [b for b in self.bindings(name) if b[1][0] < at < b[1][1] or b[1][0] == -1]
        if visible:
            kind, scope, info = max(visible, key=lambda b: b[1][0])
            if sum(1 for b in visible if b[1] == scope) > 1:
                raise Unresolvable(f"{self.rel}: {name} is declared twice in one scope")
            if kind == "const" and info is not None:
                if self.reassigned(name, scope):
                    raise Unresolvable(f"{self.rel}: {name} is assigned again after its declaration")
                return self.value(*info)
            if kind == "param":
                return self.parameter(name, *info)
            raise Unresolvable(f"{self.rel}: {name} is a run-time value")
        imports = self.imports()
        if name in imports:
            spec, exported = imports[name]
            return self.module(spec).export(exported)
        raise Unresolvable(f"{self.rel}: {name} is bound nowhere here")

    def export(self, name):
        """The value of the module-level ``name`` this module exports."""
        for k, t in enumerate(self.toks):
            if (t.kind == "id" and t.value == name and self.parent[k] == -1
                    and self.toks[k - 1].value in ("const", "let", "var") and self.is_(k + 1, "=")):
                return self.value(k + 2, self.expression_end(k + 2))
        raise Unresolvable(f"{self.rel}: exports no constant {name}")

    def parameter(self, name, function, index, key, default):
        """Parameter ``index`` (its property ``key`` when it is an object pattern) of ``function``: its default
        and what every caller hands it, a component's as a JSX attribute."""
        if function == "callService":
            return frozenset()          # the wrapper: every caller of callService is a site of its own
        if function is None:
            raise Unresolvable(f"{self.rel}: {name} is a parameter of an unnamed function")
        out = set(self.strings(*default)) if default else set()
        if key is None:
            sources = [self, *self.importers(function)]
            for src in sources:
                src.only_called(function)
        else:
            sources = [JsSource.of(p, self.root) for p in react_sources(self.root)
                       if function in p.read_text(encoding="utf-8")]
        for src in sources:
            for o in src.calls_of(function):
                args = src.segments(o)
                if index >= len(args):
                    continue
                a, b = args[index]
                if key is None:
                    out |= src.strings(a, b)
                    continue
                table = src.value(a, b)
                if not isinstance(table, dict):
                    raise Unresolvable(f"{src.rel}: {function} is handed {src.text(a, b)}")
                if key in table:
                    tsrc, ta, tb = table[key]
                    out |= tsrc.strings(ta, tb)
            for element, attr, val in (src.attrs if key is not None else ()):
                if element != function or attr not in (key, None):
                    continue
                if attr is None or val[0] == "other":
                    raise Unresolvable(f"{src.rel}: <{function}> sets {key} in a way this cannot read")
                out |= {val[1]} if val[0] == "str" else src.strings(val[1], val[2])
        if not out:
            raise Unresolvable(f"{self.rel}: no value reaches {name} of {function}")
        return frozenset(out)


def react_sources(root=REACT_SRC):
    """React's non-test modules."""
    for path in sorted(root.rglob("*")):
        if (path.suffix in (".js", ".jsx") and not {"__tests__", "__mocks__"} & set(path.parts)
                and ".test." not in path.name and ".spec." not in path.name and path.name != "setupTests.js"):
            yield path


def check_roslib(src):
    """ROSLIB is imported only as ``import ROSLIB from 'roslib'`` and used only as ``new ROSLIB.X(``: a Topic or
    Service with an object literal (the sites ``ros_sites`` reads), any other class of ``ROSLIB_CLASSES``, which
    names no ROS endpoint, with any argument (``useRosServiceCaller`` builds a ``ServiceRequest`` from a
    variable). So no Topic or Service is made where the inventory does not look."""
    for k, t in enumerate(src.toks):
        if t.kind == "str" and t.value == "roslib":
            if not (src.is_(k - 3, "import", "ROSLIB", "from") and src.parent[k] == -1):
                raise AssertionError(f"{src.line(max(k - 3, 0))}: roslib reached other than `import ROSLIB from`")
        elif t.kind == "id" and t.value == "ROSLIB" and not src.is_(k - 1, "import"):
            cls = src.toks[k + 2].value if k + 2 < len(src.toks) else None
            if not (src.is_(k - 1, "new") and src.is_(k + 1, ".") and cls in ROSLIB_CLASSES and src.is_(k + 3, "(")
                    and (cls not in ("Topic", "Service") or src.is_(k + 4, "{"))):
                raise AssertionError(f"{src.line(k - 1)}: ROSLIB used other than `new ROSLIB.X(`")


def ros_sites(src):
    """(lo, hi) of every ROS name React hands rosbridge in ``src``."""
    check_roslib(src)
    for k, t in enumerate(src.toks):
        if t.kind != "id":
            continue
        if t.value == "new" and src.is_(k + 1, "ROSLIB", ".") and src.toks[k + 3].value in ("Topic", "Service"):
            names = [(a, b) for a, b in src.segments(k + 5) if src.is_(a, "name")]
            if len(names) != 1:
                raise AssertionError(f"{src.line(k)}: a ROSLIB {src.toks[k + 3].value} without one name")
            a, b = names[0]
            yield (a + 2, b) if src.is_(a + 1, ":") else (a, b)
        elif t.value == "callService" and src.is_(k + 1, "(") and not src.is_(k - 1, "function"):
            a, b = src.segments(k + 1)[0]
            if src.is_(a, "new", "ROSLIB", ".", "ServiceRequest"):
                continue                # ROSLIB's own Service.callService(request, …)
            if b - a == 1 and src.toks[a].kind == "id":
                inits = [i for kind, _, i in src.bindings(src.toks[a].value) if kind == "const" and i]
                if inits and all(src.is_(i[0], "new", "ROSLIB", ".", "ServiceRequest") for i in inits):
                    continue
            yield a, b


def config_camera_topics():
    """The ``camera_topic_list`` topics of every config, each as the ``/compressed`` topic it is published on."""
    return frozenset(t if t.endswith("/compressed") else t + "/compressed"
                     for t in _config_topics("camera_topic_list", lambda name: True))


def _flat(rel):
    return " ".join((REACT_SRC / rel).read_text(encoding="utf-8").split())


def camera_list_topics():
    """The names ``useCameraLiveness`` subscribes to, the robot's camera list: ``config_camera_topics()``.

    The list reaches the hook at run time, so each hop is pinned here instead: the robot answers
    ``/image/get_available_list`` with ``Communicator.camera_topics`` (the config's ``camera_topic_list``) minus
    ``/compressed``; React keeps only that answer (or ``[]``) as ``state.ros.imageTopicList``; the one caller of
    ``useCameraLiveness`` hands it that list; the hook subscribes to each entry plus ``/compressed``. A change on
    the way fails here instead of widening what counts as used."""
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
    asks = _flat("hooks/useRosServiceCaller.js")
    assert "const getImageTopicList = useCallback(async () => { try { const result = await callService( " \
           "'/image/get_available_list'," in asks, "getImageTopicList no longer asks /image/get_available_list"
    writers = [p for p in react_sources() if "setImageTopicList(" in p.read_text(encoding="utf-8")]
    assert [p.relative_to(REACT_SRC).as_posix() for p in writers] == ["components/ImageGrid.js"], writers
    grid = _flat("components/ImageGrid.js")
    assert set(re.findall(r"setImageTopicList\(([^()]*)\)", grid)) == {"imageTopics", "[]"}, "another list is kept"
    assert grid.count("const imageTopics = result.image_topic_list || [];") == grid.count("const imageTopics =") == 2
    assert grid.count("const result = await getImageTopicList();") == grid.count("const result =") == 2
    hook = _flat("hooks/useCameraLiveness.js")
    assert "export function useCameraLiveness({ topics, rosbridgeUrl, enabled }) {" in hook
    assert "topics.forEach((bareTopic) => {" in hook
    assert ("const fullTopic = bareTopic.endsWith('/compressed') ? bareTopic : `${bareTopic}/compressed`;"
            in hook), "the hook subscribes to another name"
    callers = [p.relative_to(REACT_SRC).as_posix() for p in react_sources()
               if "useCameraLiveness(" in p.read_text(encoding="utf-8")]
    assert callers == ["components/CloudInference/CloudInferenceView.jsx", "hooks/useCameraLiveness.js"], callers
    view = _flat("components/CloudInference/CloudInferenceView.jsx")
    assert "const imageTopicList = useSelector((s) => s.ros.imageTopicList);" in view
    assert view.count("useCameraLiveness(") == view.count("useCameraLiveness({ topics: imageTopicList,") == 1
    return config_camera_topics()


def used_names(root=REACT_SRC, stream_topics=STREAM_TOPICS, camera_sites=None):
    """(names React uses, the camera sites met): every ``ros_sites`` name resolved, a ``CAMERA_SITES`` site
    to its camera list, each camera site met exactly once."""
    camera_sites = {site: camera_list_topics for site in CAMERA_SITES} if camera_sites is None else camera_sites
    names, met = set(), []
    for path in react_sources(root):
        text = path.read_text(encoding="utf-8")
        if "ROSLIB" not in text and "callService" not in text and "roslib" not in text:
            continue
        src = JsSource.of(path, root)
        for lo, hi in ros_sites(src):
            try:
                names |= src.strings(lo, hi)
            except Unresolvable as e:
                site = (src.rel, src.text(lo, hi))
                if site not in camera_sites:
                    raise AssertionError(f"{site}: {e}") from None
                met.append(site)
                names |= camera_sites[site]()
    for site in camera_sites:
        assert met.count(site) == 1, f"{site}: a camera site met {met.count(site)} times, not once"
    for rel, constant in stream_topics:
        names |= {t + "/compressed" for t in JsSource.of(root / rel, root).export(constant)}
    return frozenset(names), frozenset(met)


# ── the tests ─────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.stack
def test_served_equals_used():
    served = served_names()
    used, _ = used_names()
    created = arm_side_names()
    arm = frozenset(n for n in used if served_by(n, created))
    problems = {
        "the arm and camera side's names React uses changed": sorted(arm ^ ARM_SIDE),
        "allowlisted, the package does not serve it": sorted(set(ALLOWLIST) - served),
        "allowlisted, React names it": sorted(set(ALLOWLIST) & used),
        "served, React names it nowhere": sorted(served - set(ALLOWLIST) - used),
        "React names it, nothing serves it": sorted(used - arm - served),
    }
    assert {what: names for what, names in problems.items() if names} == {}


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
def test_the_react_reader_sees_each_naming_form(tmp_path):
    (tmp_path / "contract.js").write_text("export const STATE_TOPIC = '/s/state';\n", encoding="utf-8")
    (tmp_path / "Twin.jsx").write_text(
        "export default function Twin({ jointTopic = '/joint_states' }) {\n"
        "  return new ROSLIB.Topic({ ros, name: jointTopic });\n}\n", encoding="utf-8")
    (tmp_path / "Page.jsx").write_text(
        "import ROSLIB from 'roslib';\n"
        "import { STATE_TOPIC } from './contract';\n"
        "const CAMS = { scene: '/scene/c', gripper: '/gripper/c' };\n"
        "const SIM = '/sim/joint_states';\n"
        "function useTopic(topicName) { return new ROSLIB.Topic({ ros, name: topicName }); }\n"
        "export default function Page({ camera, ok }) {\n"
        "  const callService = useCallback(async (serviceName) => {\n"
        "    const req = new ROSLIB.ServiceRequest({});\n"
        "    new ROSLIB.Service({ ros, name: serviceName }).callService(req, () => {});\n"
        "  });\n"
        "  const topic = CAMS[camera];\n"
        "  useTopic(STATE_TOPIC);\n"
        "  useTopic(`${SIM}/x`);\n"
        "  new ROSLIB.Topic({ ros, name: topic, messageType: 'm' });\n"
        "  callService(ok ? '/a/b' : '/a/c', 't', {});\n"
        "  const listen = (name) => new ROSLIB.Topic({ ros, name });\n"
        "  listen('/l/1');\n"
        "  return <div title=\"it's\">{camera && <Twin jointTopic={SIM} />} don't</div>;\n}\n",
        encoding="utf-8")
    names, met = used_names(tmp_path, stream_topics=(("contract.js", "STATE_TOPIC"),), camera_sites={})
    assert names == {"/joint_states", "/sim/joint_states", "/s/state", "/sim/joint_states/x", "/scene/c",
                     "/gripper/c", "/a/b", "/a/c", "/l/1", "/s/state/compressed"}
    assert met == set()
    (tmp_path / "Live.js").write_text(
        "export function useLive(topics) {\n"
        "  topics.forEach((bare) => { const full = `${bare}/compressed`; new ROSLIB.Topic({ ros, name: full }); });\n"
        "}\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="Live.js"):
        used_names(tmp_path, stream_topics=(), camera_sites={})
    names, met = used_names(tmp_path, stream_topics=(), camera_sites={("Live.js", "full"): lambda: {"/c/x"}})
    assert met == {("Live.js", "full")} and "/c/x" in names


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
                 "class A:\n    def f(self):\n        ActionServer(self, Act, '/a', cb)\n"):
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
        "            if len(entry) == 4:\n"
        "                service_name, service_type, callback, cb_group = entry\n"
        "                self.create_service(service_type, service_name, callback, callback_group=cb_group)\n"
        "            else:\n"
        "                service_name, service_type, callback = entry\n"
        "                self.create_service(service_type, service_name, callback)\n")
    module = _py(tmp_path, "ok.py", base.format(extra=""))
    assert service_table_names(module, module.method("P", "_init_ros_service")) == {"/a", "/b"}
    for extra in ("        service_definitions.append(('/c', T, cb))\n",
                  "        service_definitions += [('/c', T, cb)]\n",
                  "        service_definitions[0] = ('/c', T, cb)\n",
                  "        service_definitions = service_definitions + [('/c', T, cb)]\n",
                  "        register(service_definitions)\n",
                  "        service_name = '/c'\n"):
        PyModule._cache.clear()
        module = _py(tmp_path, "mutated.py", base.format(extra=extra))
        with pytest.raises(AssertionError, match="service_definitions|service_name"):
            service_table_names(module, module.method("P", "_init_ros_service"))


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


def _write(tmp_path, files):
    JsSource._cache.clear()
    for name in [p.name for p in tmp_path.glob("*.js*")]:
        (tmp_path / name).unlink()
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")


@pytest.mark.stack
def test_a_positional_parameter_reads_its_callers_in_every_file(tmp_path):
    hook = ("import ROSLIB from 'roslib';\n"
            "export function useT(topicName, other) { return new ROSLIB.Topic({ ros, name: topicName }); }\n"
            "export function useA() { return useT('/a/own', 1); }\n")
    _write(tmp_path, {
        "Hook.js": hook,
        "Other.js": "import { useT } from './Hook';\nexport const B = () => useT('/b/other', 2);\n",
        "Same.js": "const useT = (img) => img;\nexport const C = () => useT(null);\n",
    })
    names, _ = used_names(tmp_path, stream_topics=(), camera_sites={})
    assert names == {"/a/own", "/b/other"}
    for other in ("import { useT as u } from './Hook';\nexport const B = () => u('/b');\n",
                  "import * as H from './Hook';\nexport const B = () => H.useT('/b');\n",
                  "import { useT } from './Hook';\nexport const B = [useT].map((f) => f('/b'));\n",
                  "export { useT } from './Hook';\n"):
        _write(tmp_path, {"Hook.js": hook, "Other.js": other})
        with pytest.raises((AssertionError, Unresolvable)):
            used_names(tmp_path, stream_topics=(), camera_sites={})


@pytest.mark.stack
def test_the_react_reader_refuses_what_it_cannot_follow(tmp_path):
    for text in (
            "import ROSLIB from 'roslib';\n"
            "export const z = (ros) => { let topic = '/a'; topic = '/b';\n"
            "  return new ROSLIB.Topic({ ros, name: topic }); };\n",
            "import ROSLIB from 'roslib';\n"
            "export const z = (ros) => { let topic = '/a'; topic += 'x';\n"
            "  return new ROSLIB.Topic({ ros, name: topic }); };\n",
            "import ROSLIB from 'roslib';\nconst { Topic } = ROSLIB;\n"
            "export const z = (ros) => new Topic({ ros, name: '/a' });\n",
            "import ROSLIB from 'roslib';\nexport const z = (ros) => ROSLIB.Topic.call(null, { ros, name: '/a' });\n",
            "import R from 'roslib';\nexport const z = (ros) => new R.Topic({ ros, name: '/a' });\n",
            "import { Topic } from 'roslib';\nexport const z = (ros) => new Topic({ ros, name: '/a' });\n"):
        _write(tmp_path, {"Bad.js": text})
        with pytest.raises((AssertionError, Unresolvable)):
            used_names(tmp_path, stream_topics=(), camera_sites={})


@pytest.mark.stack
def test_the_camera_site_resolves_to_the_config_cameras_once(tmp_path):
    assert config_camera_topics() == {"/gripper/image_raw/compressed", "/scene/image_raw/compressed"}
    live = ("import ROSLIB from 'roslib';\n"
            "export function useLive({ topics }) {\n"
            "  topics.forEach((bareTopic) => {\n"
            "    const fullTopic = bareTopic.endsWith('/compressed') ? bareTopic : `${bareTopic}/compressed`;\n"
            "    new ROSLIB.Topic({ ros, name: fullTopic });\n"
            "  });\n}\n")
    site = ("Live.js", "fullTopic")
    _write(tmp_path, {"Live.js": live})
    names, _ = used_names(tmp_path, stream_topics=(), camera_sites={site: lambda: {"/c/image_raw/compressed"}})
    assert names == {"/c/image_raw/compressed"}
    second = "export const z = (ros, fullTopic) => new ROSLIB.Topic({ ros, name: fullTopic });\n"
    _write(tmp_path, {"Live.js": live + second})
    with pytest.raises(AssertionError, match="Live.js"):
        used_names(tmp_path, stream_topics=(), camera_sites={site: lambda: {"/c/image_raw/compressed"}})
