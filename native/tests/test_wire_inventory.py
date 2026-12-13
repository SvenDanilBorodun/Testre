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
* ``ALLOWLIST``: exactly three names the package serves and React names nowhere, each with its reason;
* ``RUNTIME_SITES``: React call sites whose name only exists at run time; any other site whose name cannot be
  resolved fails the test.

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
# (module under REACT_SRC, the name expression at the site): why its value exists only at run time.
RUNTIME_SITES = {
    ("hooks/useCameraLiveness.js", "fullTopic"): "the camera topics /image/get_available_list answers",
}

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
        self.constants = {}   # module-level name -> the values assigned to it
        for node in self.tree.body:
            targets = node.targets if isinstance(node, ast.Assign) else []
            for target in targets:
                if isinstance(target, ast.Name):
                    self.constants.setdefault(target.id, []).append(node.value)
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
                local = [n.value for n in ast.walk(func) if isinstance(n, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets)]
                if local:
                    return _union(self.names(v, func) for v in local)
            return self.constant(node.id, node)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in self.modules:
            return PyModule.of(self.modules[node.value.id]).constant(node.attr, node)
        raise Unresolvable(f"{self.path.name}:{node.lineno}: {ast.unparse(node)}")

    def constant(self, name, at):
        if name in self.constants:
            return _union(self.names(v) for v in self.constants[name])
        if name in self.imported:
            path, attr = self.imported[name]
            return PyModule.of(path).constant(attr, at)
        raise Unresolvable(f"{self.path.name}:{at.lineno}: {name}")


def _name_argument(call):
    if len(call.args) >= 2:
        return call.args[1]
    raise AssertionError(f"{ast.unparse(call)}: no name argument")


def config_made_topics():
    """The ``leader`` entries of every config's ``joint_topic_list``: the topics ``init_publishers`` publishes."""
    import yaml

    rule = ast.unparse(PyModule.of(COMMUNICATOR_PY).method(*CONFIG_PUBLISHERS[1:]))
    assert "'leader' in name.lower()" in rule, "init_publishers no longer picks the leader entries"
    topics = set()
    for path in sorted(CONFIG_DIR.glob("*.yaml")):
        robots = yaml.safe_load(path.read_text(encoding="utf-8"))["physical_ai_server"]["ros__parameters"]
        for params in robots.values():
            for entry in params.get("joint_topic_list", []):
                name, topic = entry.split(":", 1)
                if "leader" in name.lower():
                    topics.add(topic)
    assert topics, "no config names a leader topic"
    return frozenset(topics)


def served_names():
    """Every service and published topic of the server package, absolute."""
    names, sites = set(), set()
    for path in sorted(PKG.rglob("*.py")):
        module = PyModule.of(path)
        for call, cls, func in module.calls("create_service"):
            site = (path, cls, func.name if func else None)
            assert site in SERVICE_SITES, f"{path.name}:{call.lineno}: a service outside the three scanned sites"
            sites.add(site)
            if func.name == "_init_ros_service":
                assert ast.unparse(_name_argument(call)) == "service_name", ast.unparse(call)
            else:
                names |= module.names(_name_argument(call), func)
        for call, cls, func in module.calls("create_publisher"):
            try:
                names |= module.names(_name_argument(call), func)
            except Unresolvable:
                if (path, cls, func.name if func else None) != CONFIG_PUBLISHERS:
                    raise
                names |= config_made_topics()
    assert sites == SERVICE_SITES, sorted(f"{p.name}::{c}.{f}" for p, c, f in SERVICE_SITES - sites)
    node = PyModule.of(NODE_PY)
    func = node.method("PhysicalAIServer", "_init_ros_service")
    (table,) = [n.value for n in ast.walk(func) if isinstance(n, ast.Assign)
                and [ast.unparse(t) for t in n.targets] == ["service_definitions"]]
    for entry in table.elts:
        names |= node.names(entry.elts[0], func)
    served = {_absolute(n) for n in names}
    assert not [n for n in served if WILDCARD in n], "the package serves a name only known at run time"
    return frozenset(served)


def arm_side_names():
    """What the files of ``edubotics_sources.py`` create, WILDCARD for an f-string's field."""
    names = set()
    for rel in edubotics_sources.ARM_CONTAINER_FILES.values():
        module = PyModule.of(edubotics_sources.abspath(rel))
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
        out = []
        for k, t in enumerate(self.toks):
            if t.kind != "id" or t.value != name or self.is_(k - 1, "."):
                continue
            p = self.parent[k]
            if any(self.is_(k - 1, w) for w in ("const", "let", "var")):
                init = (k + 2, self.expression_end(k + 2)) if self.is_(k + 1, "=") else None
                out.append(("const", self.scope(k), init))
            elif self.is_(k - 1, "function"):
                out.append(("function", self.scope(k), None))
            elif p >= 0 and self.parameter_list(p) and self._starts_segment(p, k):
                default = (k + 2, self.expression_end(k + 2)) if self.is_(k + 1, "=") else None
                index = sum(1 for s in self.segments(p) if s[1] <= k)
                out.append(("param", self.body(p), (self.function_name(p), index, None, default)))
            elif (p >= 0 and self.toks[p].value == "{" and self.parent[p] >= 0
                  and self.parameter_list(self.parent[p]) and self._pattern_binding(p, k)):
                o = self.parent[p]
                key, default = self._pattern_binding(p, k)
                index = sum(1 for s in self.segments(o) if s[1] <= p)
                out.append(("param", self.body(o), (self.function_name(o), index, key, default)))
            elif self.is_(k + 1, "=>"):
                out.append(("param", self.body_of_bare_arrow(k), (None, 0, None, None)))
            elif p >= 0 and self._declared_pattern(p):
                out.append(("runtime", self.scope(p), None))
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
        base = (self.path.parent / spec).resolve()
        for candidate in (base, *(base.with_name(base.name + e) for e in (".js", ".jsx")),
                          base / "index.js", base / "index.jsx"):
            if candidate.is_file():
                return JsSource.of(candidate, self.root)
        raise Unresolvable(f"{self.rel}: no module {spec}")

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
            if kind == "const" and info is not None:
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
        sources = [self] if key is None else [JsSource.of(p, self.root) for p in react_sources(self.root)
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


def ros_sites(src):
    """(lo, hi) of every ROS name React hands rosbridge in ``src``."""
    for k, t in enumerate(src.toks):
        if t.kind != "id":
            continue
        if t.value == "new" and src.is_(k + 1, "ROSLIB", ".") and src.toks[k + 3].value in ("Topic", "Service"):
            if not src.is_(k + 4, "(", "{"):
                raise AssertionError(f"{src.line(k)}: a ROSLIB {src.toks[k + 3].value} without an object literal")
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


def used_names(root=REACT_SRC, runtime_sites=None, stream_topics=STREAM_TOPICS):
    """(names React uses, the RUNTIME_SITES met)."""
    runtime_sites = RUNTIME_SITES if runtime_sites is None else runtime_sites
    names, runtime = set(), set()
    for path in react_sources(root):
        text = path.read_text(encoding="utf-8")
        if "ROSLIB" not in text and "callService" not in text:
            continue
        src = JsSource.of(path, root)
        for lo, hi in ros_sites(src):
            try:
                names |= src.strings(lo, hi)
            except Unresolvable as e:
                site = (src.rel, src.text(lo, hi))
                if site not in runtime_sites:
                    raise AssertionError(f"{site}: {e}") from None
                runtime.add(site)
    for rel, constant in stream_topics:
        names |= {t + "/compressed" for t in JsSource.of(root / rel, root).export(constant)}
    return frozenset(names), runtime


# ── the tests ─────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.stack
def test_served_equals_used():
    served = served_names()
    used, runtime = used_names()
    created = arm_side_names()
    arm = frozenset(n for n in used if served_by(n, created))
    problems = {
        "the arm and camera side's names React uses changed": sorted(arm ^ ARM_SIDE),
        "RUNTIME_SITES differs from the run-time sites met": sorted(runtime ^ set(RUNTIME_SITES)),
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
    names, runtime = used_names(tmp_path, runtime_sites={}, stream_topics=(("contract.js", "STATE_TOPIC"),))
    assert names == {"/joint_states", "/sim/joint_states", "/s/state", "/sim/joint_states/x", "/scene/c",
                     "/gripper/c", "/a/b", "/a/c", "/l/1", "/s/state/compressed"}
    assert runtime == set()
    (tmp_path / "Live.js").write_text(
        "export function useLive(topics) {\n"
        "  topics.forEach((bare) => { const full = `${bare}/compressed`; new ROSLIB.Topic({ ros, name: full }); });\n"
        "}\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="Live.js"):
        used_names(tmp_path, runtime_sites={}, stream_topics=())
    _, runtime = used_names(tmp_path, runtime_sites={("Live.js", "full"): "why"}, stream_topics=())
    assert runtime == {("Live.js", "full")}
