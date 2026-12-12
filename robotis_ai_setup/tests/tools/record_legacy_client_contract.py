# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Record what a 2.41.x client needs from the cloud (spec C, C4-00, item 9).

Since C4-00 every merge to ``main`` deploys the cloud API while the robots,
the Pis and the Windows GUIs stay on ``release/2.41``. ``main``'s own lockstep
tests compare ``main``'s robot code with ``main``'s cloud only, so this tool
records the cloud contract of EVERY ``v2.41.*`` tag the repository holds (owner
decision D7, review CI-3: a PC not yet updated still runs an older 2.41.x),
reading each tag's files with ``git show <tag>:<path>`` (no checkout, nothing
written outside ``tests/fixtures/legacy_client_241/``), and
``tests/test_legacy_client_contract.py`` holds ``main`` to it.

Two halves (verification round R1, CI-2, made the client half part of the
record), united over the tags:

* THE CLIENTS, of every tag together: what a tag's student SPA build (every
  module reachable from ``src/index.js`` without the teacher web's
  ``src/WebApp.js``), its Windows GUI
  (``gui/app/*.py``), its Pi agent (``pi_agent/*.py``) and its robot's
  cloud-inference client (``inference/cloud_client.py``) send and read: per
  route the files that call it, the query values and body keys they send, the
  answer keys they name; the HTTP statuses they branch on; the API ``code``
  values they branch on (kept only where the tag's API answers that code).
* THE SERVERS, of the newest tag alone (every 2.41.x client, whatever tag it
  runs, talks to the API deployed today, never to its own tag's API;
  ``release/2.41`` deploys no cloud, so a later tag carries ``v2.41.9``'s API
  files unless someone edits them on the branch): per
  route that tag's API declaration (any-origin or public,
  query parameters with their bounds, body keys it reads, the statuses its
  handler can answer, the rate-limit row that applies, the answer's keys and
  JSON types with the keys some branch leaves out marked optional); the CORS
  headers and methods; the trajectory robot-profile tags; the cloud protocol's
  constants, the Modal server's routes and error statuses; one ``hello``,
  ``obs`` and ``bye`` frame built by the tag's ``cloud_protocol.py``; the
  answer keys the robot's parsers read; the four anon ``inference_session_*``
  RPCs the Modal container calls; ``LIVE_COLUMNS`` and the Realtime channels.

Extraction is by AST for Python and by a small tokenizer for the SPA's
JavaScript: an over-approximation on the client side (a key counts as read
when the client names it anywhere), exact on the server side. A value whose
JSON type depends on data is recorded as ``any`` (presence only). A client
fact that holds one value per tag (a query value a client sends, a protocol
constant, a frame the robot builds) is never united by choice: two tags that
differ there stop the recording (``Unresolved``), and a person decides.

    python robotis_ai_setup/tests/tools/record_legacy_client_contract.py
    python robotis_ai_setup/tests/tools/record_legacy_client_contract.py --check

Without ``--tag`` every ``v2.41.*`` tag of the repository is recorded
(``--tag`` names one, repeatable). ``--check`` records again and exits 1 when
a fixture differs. CI checks out no tags, so this is a hand step before every
2.41.x W6 (``docs/deploy/DEPLOY.md``, 0c). The server-side extraction is
shared with the test, which applies it to ``main``'s files. Recording the
frames runs each tag's ``cloud_protocol.py`` and needs numpy.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "robotis_ai_setup" / "tests" / "fixtures" / "legacy_client_241"
FIXTURE_NAMES = ("cloud_api.json", "cloud_inference.json", "supabase_reads.json")

API_ROOT = "robotis_ai_setup/cloud_training_api"
API_APP = API_ROOT + "/app"
API_MAIN = API_APP + "/main.py"
API_EDGE = API_APP + "/edge.py"
API_ROUTES = API_APP + "/routes"
TRAJECTORY_VALIDATOR = API_APP + "/validators/workflow.py"
INFERENCE_PKG = "physical_ai_tools/physical_ai_server/physical_ai_server/inference"
CLOUD_PROTOCOL = INFERENCE_PKG + "/cloud_protocol.py"
CLOUD_CLIENT = INFERENCE_PKG + "/cloud_client.py"
SERVER_CORE = "robotis_ai_setup/modal_inference/server_core.py"
SESSION_BACKEND = "robotis_ai_setup/modal_inference/session_backend.py"
SPA_SRC = "physical_ai_tools/physical_ai_manager/src"
SPA_ROOT = SPA_SRC + "/index.js"
SPA_WEB_ONLY_ROOT = SPA_SRC + "/WebApp.js"
SPA_HOOKS = SPA_SRC + "/hooks"
LIVE_COLUMNS_HOOK = SPA_HOOKS + "/useSupabaseTrainings.js"
REALTIME_HOOKS = ("useSupabaseTrainings.js", "useGroupDatasets.js", "useSupabaseWorkflows.js",
                  "useSupabaseTutorialProgress.js")
PYTHON_CLIENT_DIRS = {"gui": "robotis_ai_setup/gui/app", "pi_agent": "robotis_ai_setup/pi_agent"}
MIGRATIONS = "robotis_ai_setup/supabase/migrations"
ALLOWLIST = "robotis_ai_setup/supabase/request_role_allowlist.json"

# Routes a 2.41.x client calls that are not on the any-origin list.
EXTRA_ROUTES = (("GET", "/version"), ("POST", "/pi/tickets/redeem"))
INFERENCE_RPCS = ("inference_session_peek", "inference_session_connect", "inference_session_heartbeat",
                  "inference_session_end")
_METHODS = ("get", "post", "put", "patch", "delete")
_DEPTH = 6


# ── The tags: every v2.41.* release tag, oldest first ──────────────────────

TAG_RE = re.compile(r"^v2\.41\.(\d+)$")


def tag_order(tag: str) -> int:
    m = TAG_RE.match(tag)
    if not m:
        raise ValueError(f"{tag!r} is not a v2.41.* release tag")
    return int(m.group(1))


def two_forty_one_tags(repo: Path = REPO) -> list[str]:
    """Every ``v2.41.<n>`` tag the repository holds, oldest first; [] where
    git lists none (a checkout without tags, like CI's)."""
    try:
        out = subprocess.run(["git", "-C", str(repo), "tag", "--list", "v2.41.*"], check=True,
                             capture_output=True, text=True, encoding="utf-8").stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    return sorted((tag for tag in out.split() if TAG_RE.match(tag)), key=tag_order)


# ── Reading a tree: a git tag, or a directory with in-memory overrides ──────

class GitTree:
    """The files of one git revision, read with ``git show`` (no checkout)."""

    def __init__(self, rev: str, repo: Path = REPO):
        self.rev, self.repo = rev, repo
        self._cache: dict[str, str] = {}
        self._files: set[str] | None = None

    def _git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout

    def read(self, rel: str) -> str:
        if rel not in self._cache:
            self._cache[rel] = self._git("show", f"{self.rev}:{rel}")
        return self._cache[rel]

    def files(self) -> set[str]:
        if self._files is None:
            self._files = set(self._git("ls-tree", "-r", "--name-only", self.rev).splitlines())
        return self._files

    def exists(self, rel: str) -> bool:
        return rel in self.files()

    def listdir(self, rel: str) -> list[str]:
        prefix = rel.rstrip("/") + "/"
        return sorted({f[len(prefix):].split("/", 1)[0] for f in self.files() if f.startswith(prefix)})


class DiskTree:
    """A working tree on disk; ``overrides`` replaces a file's text (a patched copy)."""

    def __init__(self, root: Path = REPO, overrides: dict[str, str] | None = None):
        self.root, self.overrides = Path(root), dict(overrides or {})

    def read(self, rel: str) -> str:
        if rel in self.overrides:
            return self.overrides[rel]
        return (self.root / rel).read_text(encoding="utf-8")

    def exists(self, rel: str) -> bool:
        return rel in self.overrides or (self.root / rel).is_file()

    def listdir(self, rel: str) -> list[str]:
        here = self.root / rel
        return sorted(p.name for p in here.iterdir()) if here.is_dir() else []


def python_files(tree, rel: str) -> list[str]:
    """Every ``.py`` file below ``rel`` (tests excluded)."""
    out, todo = [], [rel]
    while todo:
        here = todo.pop()
        for name in tree.listdir(here):
            path = f"{here}/{name}"
            if name.endswith(".py"):
                out.append(path)
            elif "." not in name and name not in ("tests", "__pycache__"):
                todo.append(path)
    return sorted(out)


# ── JSON shapes: {"types": [...], "keys": {...}, "optional": [...], "items": {...}} ──

ANY = {"types": ["any"]}


def _shape(*types: str, keys: dict | None = None, items: dict | None = None) -> dict:
    out = {"types": sorted(set(types))}
    if keys is not None:
        out["keys"] = keys
    if items is not None:
        out["items"] = items
    return out


def union(shapes: list[dict]) -> dict:
    """One shape for several ANSWERS (branches): their types together, the
    object keys of every branch, a key some branch leaves out in ``optional``,
    an unknown type swallowing the rest."""
    shapes = [s for s in shapes if s is not None]
    if not shapes:
        return dict(ANY)
    types = set()
    for s in shapes:
        types.update(s["types"])
    if "any" in types:
        return dict(ANY)
    out = {"types": sorted(types)}
    objects = [s for s in shapes if "keys" in s]
    if objects:
        merged: dict[str, list[dict]] = {}
        for s in objects:
            for k, v in s["keys"].items():
                merged.setdefault(k, []).append(v)
        out["keys"] = {k: union(v) for k, v in sorted(merged.items())}
        optional = {k for k in merged if any(k not in s["keys"] for s in objects)}
        for s in objects:
            optional |= set(s.get("optional", []))
        if optional:
            out["optional"] = sorted(optional)
    item_shapes = [s["items"] for s in shapes if "items" in s]
    if item_shapes:
        out["items"] = union(item_shapes)
    return out


def merge(a: dict, b: dict) -> dict:
    """One object built in two parts (a literal and the keys stored into it, or
    a ``**spread``): the keys of both, no key made optional by the split."""
    if "keys" not in a or "keys" not in b:
        return union([a, b])
    keys = dict(a["keys"])
    for k, v in b["keys"].items():
        keys[k] = union([keys[k], v]) if k in keys else v
    out = _shape(*(set(a["types"]) | set(b["types"])), keys=dict(sorted(keys.items())))
    optional = set(a.get("optional", [])) | set(b.get("optional", []))
    if optional:
        out["optional"] = sorted(optional)
    return out


# ── A Python module of a tree, with its classes, functions and imports ──────

class Module:
    def __init__(self, tree, rel: str):
        self.tree, self.rel = tree, rel
        self.ast = ast.parse(tree.read(rel), rel)
        self.functions = {n.name: n for n in self.ast.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.classes = {n.name: n for n in self.ast.body if isinstance(n, ast.ClassDef)}
        self.assigns = {}
        for n in self.ast.body:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                self.assigns[n.targets[0].id] = n.value
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
                self.assigns[n.target.id] = n.value
        # name -> ("pkgmember", package path, original) for `from app.x import y`
        #         (y a module or a name in app/x.py), ("module", rel) for `import app.x as y`
        self.imports: dict[str, tuple] = {}
        for n in self.ast.body:
            if isinstance(n, ast.ImportFrom) and n.module and n.module.split(".")[0] == "app":
                base = API_ROOT + "/" + n.module.replace(".", "/")
                for alias in n.names:
                    self.imports[alias.asname or alias.name] = ("pkgmember", base, alias.name)
            elif isinstance(n, ast.Import):
                for alias in n.names:
                    if alias.name.split(".")[0] == "app" and alias.asname:
                        self.imports[alias.asname] = ("module", API_ROOT + "/" + alias.name.replace(".", "/") + ".py")


class Index:
    """Modules of one tree, loaded on demand."""

    def __init__(self, tree):
        self.tree = tree
        self._modules: dict[str, Module] = {}
        self.status_cache: dict = {}

    def module(self, rel: str) -> Module | None:
        if rel not in self._modules:
            try:
                self._modules[rel] = Module(self.tree, rel)
            except (OSError, subprocess.CalledProcessError, KeyError):
                self._modules[rel] = None
        return self._modules[rel]

    def imported_module(self, mod: Module, name: str) -> Module | None:
        """The module a local name stands for (``from app.services import x``)."""
        entry = mod.imports.get(name)
        if not entry:
            return None
        if entry[0] == "module":
            return self.module(entry[1])
        return self.module(f"{entry[1]}/{entry[2]}.py")

    def _find(self, mod: Module, name: str, table: str, depth: int = 0):
        if name in getattr(mod, table):
            return mod, getattr(mod, table)[name]
        entry = mod.imports.get(name)
        if entry and entry[0] == "pkgmember" and depth < _DEPTH:
            other = self.module(entry[1] + ".py")
            if other is not None:
                return self._find(other, entry[2], table, depth + 1)
        return None

    def find_class(self, mod: Module, name: str):
        return self._find(mod, name, "classes")

    def find_function(self, mod: Module, name: str):
        return self._find(mod, name, "functions")

    def find_assign(self, mod: Module, name: str):
        return self._find(mod, name, "assigns")


def constant(index: Index, mod: Module, node):
    """A literal value: a constant, a (negated) number, a container of
    literals, or a module-level name bound to one (imports followed); else the
    expression's text."""
    if isinstance(node, ast.Name):
        found = index.find_assign(mod, node.id)
        if found is not None:
            return constant(index, found[0], found[1])
        return ast.unparse(node)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("frozenset", "set") \
            and len(node.args) == 1:
        value = constant(index, mod, node.args[0])
        return sorted(value) if isinstance(value, (list, tuple, set)) else ast.unparse(node)
    try:
        value = ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return ast.unparse(node)
    return _jsonable(value)


def _jsonable(value):
    if isinstance(value, (set, frozenset)):
        return sorted(_jsonable(v) for v in value)
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


# ── Types of annotations (pydantic fields) and of literal values ────────────

_ANNOTATION_TYPES = {"str": "string", "int": "number", "float": "number", "bool": "boolean",
                     "datetime": "string", "date": "string", "UUID": "string"}


def _is_model(index: Index, mod: Module, cls: ast.ClassDef, depth: int = 0) -> bool:
    for base in cls.bases:
        name = base.id if isinstance(base, ast.Name) else getattr(base, "attr", None)
        if name == "BaseModel":
            return True
        found = index.find_class(mod, name) if name else None
        if found and depth < _DEPTH and _is_model(index, found[0], found[1], depth + 1):
            return True
    return False


def model_fields(index: Index, mod: Module, cls: ast.ClassDef, depth: int = 0) -> dict:
    """{field: {"shape": shape, "required": bool}} of a pydantic model, bases first."""
    fields: dict = {}
    for base in cls.bases:
        found = index.find_class(mod, base.id) if isinstance(base, ast.Name) else None
        if found and depth < _DEPTH and _is_model(index, *found):
            fields.update(model_fields(index, found[0], found[1], depth + 1))
    for node in cls.body:
        if not (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)):
            continue
        name = node.target.id
        if name == "model_config" or "ClassVar" in ast.unparse(node.annotation):
            continue
        required = node.value is None
        if (isinstance(node.value, ast.Call) and getattr(node.value.func, "id", None) == "Field"):
            has_default = any(k.arg in ("default", "default_factory") for k in node.value.keywords)
            first = node.value.args[0] if node.value.args else None
            required = not has_default and (first is None or (isinstance(first, ast.Constant)
                                                               and first.value is Ellipsis))
        fields[name] = {"shape": annotation_shape(index, mod, node.annotation, depth + 1), "required": required}
    return fields


def _model_shape(index: Index, mod: Module, cls: ast.ClassDef, depth: int) -> dict:
    if depth > _DEPTH:
        return _shape("object")
    keys = {k: v["shape"] for k, v in model_fields(index, mod, cls, depth).items()}
    return _shape("object", keys=keys)


def annotation_shape(index: Index, mod: Module, node, depth: int = 0) -> dict:
    if node is None or depth > _DEPTH:
        return dict(ANY)
    if isinstance(node, ast.Constant):
        if node.value is None:
            return _shape("null")
        if isinstance(node.value, str):
            try:
                return annotation_shape(index, mod, ast.parse(node.value, mode="eval").body, depth + 1)
            except SyntaxError:
                return dict(ANY)
        return dict(ANY)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return union([annotation_shape(index, mod, node.left, depth + 1),
                      annotation_shape(index, mod, node.right, depth + 1)])
    if isinstance(node, ast.Name) or isinstance(node, ast.Attribute):
        name = node.id if isinstance(node, ast.Name) else node.attr
        if name in _ANNOTATION_TYPES:
            return _shape(_ANNOTATION_TYPES[name])
        if name in ("dict", "Dict"):
            return _shape("object")
        if name in ("list", "List", "tuple", "Tuple", "set", "Sequence"):
            return _shape("array")
        if name == "None":
            return _shape("null")
        found = index.find_class(mod, name)
        if found and _is_model(index, *found):
            return _model_shape(index, found[0], found[1], depth + 1)
        return dict(ANY)
    if isinstance(node, ast.Subscript):
        base = node.value.id if isinstance(node.value, ast.Name) else getattr(node.value, "attr", "")
        args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if base == "Optional":
            return union([annotation_shape(index, mod, args[0], depth + 1), _shape("null")])
        if base == "Union":
            return union([annotation_shape(index, mod, a, depth + 1) for a in args])
        if base in ("list", "List", "Sequence", "tuple", "Tuple", "set"):
            return _shape("array", items=annotation_shape(index, mod, args[0], depth + 1))
        if base in ("dict", "Dict"):
            return _shape("object")
        if base == "Annotated":
            return annotation_shape(index, mod, args[0], depth + 1)
        if base == "Literal":
            return union([value_shape(a) for a in args])
    return dict(ANY)


def value_shape(node) -> dict:
    """The JSON type of a literal-ish expression in an answer; ``any`` when it
    depends on data (a variable, a row, a function's result)."""
    if isinstance(node, ast.Constant):
        if node.value is None:
            return _shape("null")
        if isinstance(node.value, bool):
            return _shape("boolean")
        if isinstance(node.value, (int, float)):
            return _shape("number")
        if isinstance(node.value, str):
            return _shape("string")
        return dict(ANY)
    if isinstance(node, ast.JoinedStr):
        return _shape("string")
    if isinstance(node, (ast.List, ast.ListComp, ast.Tuple, ast.Set, ast.SetComp, ast.GeneratorExp)):
        return _shape("array")
    if isinstance(node, ast.Dict):
        return dict_shape(node)
    if isinstance(node, ast.DictComp):
        return _shape("object")
    if isinstance(node, ast.Compare) or (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)):
        return _shape("boolean")
    if isinstance(node, ast.IfExp):
        return union([value_shape(node.body), value_shape(node.orelse)])
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return {"int": _shape("number"), "float": _shape("number"), "len": _shape("number"),
                "round": _shape("number"), "str": _shape("string"), "bool": _shape("boolean"),
                "list": _shape("array"), "sorted": _shape("array"), "dict": _shape("object")
                }.get(node.func.id, dict(ANY))
    return dict(ANY)


def dict_shape(node: ast.Dict, spread=None) -> dict:
    """A dict literal's keys; a ``**spread`` adds the keys ``spread`` resolves
    it to (an answer), or none (a nested value, where only literal keys count)."""
    keys = {}
    spreads = []
    for k, v in zip(node.keys, node.values):
        if k is None:
            if spread is not None:
                spreads.append(spread(v))
            continue
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            keys[k.value] = value_shape(v)
    out = _shape("object", keys=dict(sorted(keys.items())))
    for extra in spreads:
        out = merge(out, extra)
    return out


def _loop_values(mod: Module, fn) -> dict[str, list]:
    """Loop variables of ``for … in <module-level literal>`` and the values they take."""
    out: dict[str, list] = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.For) and isinstance(node.iter, ast.Name) and node.iter.id in mod.assigns:
            try:
                values = list(ast.literal_eval(mod.assigns[node.iter.id]))
            except ValueError:
                continue
            if isinstance(node.target, ast.Name):
                out[node.target.id] = values
            elif isinstance(node.target, ast.Tuple):
                for i, elt in enumerate(node.target.elts):
                    if isinstance(elt, ast.Name):
                        out[elt.id] = [v[i] for v in values]
    return out


def _stored_keys(mod: Module, fn, name: str) -> dict:
    """Keys a function stores into the dict ``name``: ``name['k'] = v``, and
    ``name[key] = v`` for a loop variable over a module-level literal."""
    loops = _loop_values(mod, fn)
    keys: dict[str, list] = {}
    for node in ast.walk(fn):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if not (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                    and target.value.id == name):
                continue
            s = target.slice
            if isinstance(s, ast.Constant) and isinstance(s.value, str):
                keys.setdefault(s.value, []).append(value_shape(node.value))
            elif isinstance(s, ast.Name) and s.id in loops:
                for value in loops[s.id]:
                    keys.setdefault(value, []).append(value_shape(node.value))
    return {k: union(v) for k, v in keys.items()}


# ── What a route answers: its response model, else what it returns ─────────

class Unresolved(ValueError):
    pass


def _params(fn) -> list[str]:
    a = fn.args
    return [x.arg for x in a.posonlyargs + a.args] + [x.arg for x in a.kwonlyargs]


def _returns(fn) -> list:
    """The values of a function's own `return` statements (nested defs skipped)."""
    out = []

    def walk(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if isinstance(child, ast.Return) and child.value is not None:
                out.append(child.value)
            walk(child)

    walk(fn)
    return out


def _assigned(fn, name: str) -> list:
    out = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            out.append(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == name and node.value is not None:
            out.append(node.value)
    return out


class _Scope:
    def __init__(self, mod: Module, fn, bindings: dict | None = None):
        self.mod, self.fn, self.bindings = mod, fn, dict(bindings or {})


def _bind(scope: _Scope, fn, call: ast.Call) -> dict:
    out = {}
    for name, arg in zip(_params(fn), call.args):
        out[name] = (arg, scope)
    for kw in call.keywords:
        if kw.arg:
            out[kw.arg] = (kw.value, scope)
    return out


def _follow(index: Index, scope: _Scope, mod: Module, fn, call: ast.Call, depth: int) -> dict:
    inner = _Scope(mod, fn, _bind(scope, fn, call))
    values = [v for v in _returns(fn) if not (isinstance(v, ast.Constant) and v.value is None)]
    if not values:
        raise Unresolved(f"{mod.rel}::{fn.name} returns nothing readable")
    return union([resolve(index, inner, v, depth + 1) for v in values])


def resolve(index: Index, scope: _Scope, node, depth: int = 0) -> dict:
    """The JSON shape an answer expression stands for; alternative returns are
    branches (``union``), a dict built in parts is one object (``merge``)."""
    if depth > _DEPTH:
        raise Unresolved(ast.unparse(node))
    if isinstance(node, ast.Await):
        return resolve(index, scope, node.value, depth + 1)
    if isinstance(node, ast.Dict):
        return dict_shape(node, spread=lambda e: resolve(index, scope, e, depth + 1))
    if isinstance(node, ast.IfExp):
        return union([resolve(index, scope, node.body, depth + 1), resolve(index, scope, node.orelse, depth + 1)])
    if isinstance(node, ast.Name):
        if node.id in scope.bindings:
            expr, outer = scope.bindings[node.id]
            return resolve(index, outer, expr, depth + 1)
        values = [v for v in _assigned(scope.fn, node.id) if not (isinstance(v, ast.Constant) and v.value is None)]
        if not values:
            raise Unresolved(f"{scope.mod.rel}: no value for {node.id}")
        shape = union([resolve(index, scope, v, depth + 1) for v in values])
        stored = _stored_keys(scope.mod, scope.fn, node.id)
        if stored and "object" in shape["types"]:
            shape = merge(shape, _shape("object", keys=stored))
        return shape
    if isinstance(node, ast.ListComp):
        return _shape("array", items=resolve(index, scope, node.elt, depth + 1))
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name):
            if func.id in ("JSONResponse", "ORJSONResponse"):
                content = next((k.value for k in node.keywords if k.arg == "content"),
                               node.args[0] if node.args else None)
                if content is None:
                    raise Unresolved(ast.unparse(node))
                return resolve(index, scope, content, depth + 1)
            found = index.find_class(scope.mod, func.id)
            if found and _is_model(index, *found):
                return _model_shape(index, found[0], found[1], 0)
            found = index.find_function(scope.mod, func.id)
            if found:
                return _follow(index, scope, found[0], found[1], node, depth)
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            other = index.imported_module(scope.mod, func.value.id)
            if other is not None and func.attr in other.functions:
                return _follow(index, scope, other, other.functions[func.attr], node, depth)
        if (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Attribute)
                and isinstance(func.value.value, ast.Name)):
            other = index.imported_module(scope.mod, func.value.value.id)
            ctor = other.assigns.get(func.value.attr) if other is not None else None
            if isinstance(ctor, ast.Call) and isinstance(ctor.func, ast.Name) and ctor.func.id in other.classes:
                cls = other.classes[ctor.func.id]
                method = next((n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                               and n.name == func.attr), None)
                if method is not None:
                    return _follow(index, scope, other, method, node, depth)
    raise Unresolved(f"{scope.mod.rel}: {ast.unparse(node)[:80]}")


# ── The routes, server side ─────────────────────────────────────────────────

def _main_literal(index: Index, name: str):
    main = index.module(API_MAIN)
    value = main.assigns.get(name)
    if value is None:
        raise Unresolved(f"main.py has no {name}")
    return ast.literal_eval(value)


def any_origin_routes(tree) -> list[tuple[str, str]]:
    return [tuple(r) for r in _main_literal(Index(tree), "_ANY_ORIGIN_BEARER_ROUTES")]


def public_read_paths(tree) -> list[str]:
    return sorted(_main_literal(Index(tree), "_PUBLIC_READ_PATHS"))


def declared_routes(index: Index) -> dict[tuple[str, str], tuple[Module, ast.AST, ast.Call]]:
    """(METHOD, path template) -> (module, handler, decorator) of every route."""
    out = {}
    for name in index.tree.listdir(API_ROUTES):
        if not name.endswith(".py") or name == "__init__.py":
            continue
        mod = index.module(f"{API_ROUTES}/{name}")
        prefix = ""
        router = mod.assigns.get("router")
        if isinstance(router, ast.Call):
            for kw in router.keywords:
                if kw.arg == "prefix":
                    prefix = kw.value.value
        for fn in mod.functions.values():
            for deco in fn.decorator_list:
                if (isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute)
                        and isinstance(deco.func.value, ast.Name) and deco.func.value.id == "router"
                        and deco.func.attr in _METHODS):
                    path = prefix + (deco.args[0].value if deco.args else "")
                    out[(deco.func.attr.upper(), path)] = (mod, fn, deco)
    return out


def response_shape(index: Index, mod: Module, fn, deco: ast.Call) -> dict:
    model = next((k.value for k in deco.keywords if k.arg == "response_model"), None)
    if model is not None:
        return annotation_shape(index, mod, model)
    values = [v for v in _returns(fn) if not (isinstance(v, ast.Constant) and v.value is None)]
    if not values:
        raise Unresolved(f"{mod.rel}::{fn.name} answers nothing readable")
    return union([resolve(index, _Scope(mod, fn), v) for v in values])


def _keys_read_on(fn, names: set[str]) -> set[str]:
    keys = set()
    for node in ast.walk(fn):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                and isinstance(node.func.value, ast.Name) and node.func.value.id in names
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            keys.add(node.args[0].value)
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in names
                and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str)):
            keys.add(node.slice.value)
    return keys


def _json_bodies(fn) -> set[str]:
    """Names a function assigns the parsed request body to (``json.loads(...)``, ``await request.json()``)."""
    names = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            value = node.value.value if isinstance(node.value, ast.Await) else node.value
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) \
                    and value.func.attr in ("loads", "json"):
                names.add(node.targets[0].id)
    return names


def _arg_defaults(fn) -> list[tuple[ast.arg, ast.AST | None]]:
    """(parameter, default or None) of every parameter of a handler."""
    a = fn.args
    positional = a.posonlyargs + a.args
    defaults = [None] * (len(positional) - len(a.defaults)) + list(a.defaults)
    return list(zip(positional, defaults)) + list(zip(a.kwonlyargs, a.kw_defaults))


def _call_name(node) -> str:
    if isinstance(node, ast.Call):
        func = node.func
        return func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
    return ""


def request_shape(index: Index, mod: Module, fn) -> dict | None:
    """What a route reads from its JSON body: a pydantic model's fields, or the
    keys read by hand from an untyped body; None when it reads no body."""
    pairs = _arg_defaults(fn)
    for arg, _ in pairs:
        ann = arg.annotation
        candidates = []
        if isinstance(ann, ast.Name):
            candidates = [ann.id]
        elif isinstance(ann, ast.BinOp):
            candidates = [n.id for n in (ann.left, ann.right) if isinstance(n, ast.Name)]
        elif isinstance(ann, ast.Subscript) and getattr(ann.value, "id", "") == "Optional":
            candidates = [getattr(ann.slice, "id", "")]
        for name in candidates:
            found = index.find_class(mod, name)
            if found and _is_model(index, *found):
                fields = model_fields(index, found[0], found[1])
                return {"source": "model", "fields": dict(sorted(fields.items()))}
    for arg, default in pairs:
        ann = ast.unparse(arg.annotation) if arg.annotation is not None else ""
        if ann == "Any" and _call_name(default) == "Body":
            return {"source": "read", "keys": sorted(_keys_read_on(fn, {arg.arg}))}
        if ann == "Request":
            keys = set()
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and any(isinstance(a, ast.Name) and a.id == arg.arg for a in node.args):
                    callee = node.func.id if isinstance(node.func, ast.Name) else None
                    if callee in mod.functions:
                        helper = mod.functions[callee]
                        keys |= _keys_read_on(helper, _json_bodies(helper))
            keys |= _keys_read_on(fn, _json_bodies(fn))
            return {"source": "read", "keys": sorted(keys)} if keys else None
    return None


_NOT_QUERY = ("Depends", "Body", "Header", "Path", "Cookie", "File", "Form", "Security")
_QUERY_TYPES = ("int", "str", "float", "bool", "list", "List", "Optional", "None")
QUERY_BOUNDS = ("ge", "le", "gt", "lt", "min_length", "max_length", "pattern", "regex")


def _is_query_annotation(node) -> bool:
    if node is None:
        return True  # FastAPI reads an unannotated parameter as a query string
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    return bool(names) and names <= set(_QUERY_TYPES)


def query_params(index: Index, mod: Module, fn, path: str) -> dict:
    """{name: {"required", "default", <bounds>}} of a route's query parameters."""
    in_path = set(re.findall(r"\{(\w+)\}", path))
    out = {}
    for arg, default in _arg_defaults(fn):
        if arg.arg in in_path or _call_name(default) in _NOT_QUERY:
            continue
        if not _is_query_annotation(arg.annotation):
            continue
        info: dict = {}
        if _call_name(default) == "Query":
            value = next((k.value for k in default.keywords if k.arg == "default"),
                         default.args[0] if default.args else None)
            required = value is None or (isinstance(value, ast.Constant) and value.value is Ellipsis)
            if not required:
                info["default"] = constant(index, mod, value)
            for kw in default.keywords:
                if kw.arg in QUERY_BOUNDS:
                    info[kw.arg] = constant(index, mod, kw.value)
        elif default is None:
            required = True
        else:
            required = False
            info["default"] = constant(index, mod, default)
        info["required"] = required
        out[arg.arg] = dict(sorted(info.items()))
    return dict(sorted(out.items()))


def _status_literal(node: ast.Call):
    """The literal HTTP status an exception or response call carries, else None."""
    for kw in node.keywords:
        if kw.arg == "status_code" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, int):
            return kw.value.value
    name = _call_name(node)
    if (name.endswith("Exception") or name.endswith("Response")) and node.args \
            and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, int) \
            and 100 <= node.args[0].value <= 599:
        return node.args[0].value
    return None


def _callee(index: Index, mod: Module, node: ast.Call):
    func = node.func
    if isinstance(func, ast.Name):
        return index.find_function(mod, func.id)
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        other = index.imported_module(mod, func.value.id)
        if other is not None and func.attr in other.functions:
            return other, other.functions[func.attr]
    return None


def function_statuses(index: Index, mod: Module, fn, depth: int = 0) -> set[int]:
    """Every literal HTTP status a function can answer or raise, through the
    app's own functions it calls and its ``Depends(...)``, at most ``_DEPTH`` deep."""
    key = (mod.rel, fn.name, fn.lineno)
    if key in index.status_cache:
        return index.status_cache[key]
    index.status_cache[key] = set()  # a cycle answers nothing more
    out: set[int] = set()
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        status = _status_literal(node)
        if status is not None:
            out.add(status)
        targets = [node]
        if _call_name(node) == "Depends" and node.args and isinstance(node.args[0], ast.Name):
            found = index.find_function(mod, node.args[0].id)
            targets = []
            if found and depth < _DEPTH:
                out |= function_statuses(index, found[0], found[1], depth + 1)
        for call in targets:
            found = _callee(index, mod, call)
            if found and depth < _DEPTH:
                out |= function_statuses(index, found[0], found[1], depth + 1)
    index.status_cache[key] = out
    return out


def route_statuses(index: Index, mod: Module, fn, deco: ast.Call) -> list[int]:
    out = set(function_statuses(index, mod, fn))
    for kw in deco.keywords:
        if kw.arg == "status_code" and isinstance(kw.value, ast.Constant):
            out.add(kw.value.value)
    for wrapper in fn.decorator_list:
        if isinstance(wrapper, ast.Name):
            found = index.find_function(mod, wrapper.id)
            if found:
                out |= function_statuses(index, found[0], found[1])
    return sorted(out)


def rate_limit(index: Index, method: str, template: str) -> dict:
    """The rate-limit row the middleware applies to a route (first match of the
    longest-prefix-first rules, app/edge.py::RateLimitMiddleware) and whether
    its bucket is per user."""
    rules = sorted(_main_literal(index, "_RATE_LIMIT_RULES"), key=lambda r: len(r[1]), reverse=True)
    per_user = _main_literal(index, "_PER_USER_RATE_LIMIT_PREFIXES")
    path = re.sub(r"\{[^}]+\}", "x", template)
    row = None
    for rule_method, prefix, limit, window in rules:
        if rule_method != "*" and rule_method != method:
            continue
        matched = path.startswith(prefix) if prefix.endswith("/") else (path == prefix or path.startswith(prefix + "/"))
        if matched:
            row = {"method": rule_method, "prefix": prefix, "limit": limit, "window": window}
            break
    return {"rule": row, "per_user": any(path.startswith(p) for p in per_user)}


def cors(tree) -> dict:
    """What a browser may send: the CORS middleware's headers and methods and
    the any-origin middleware's request headers (lower-case header names)."""
    index = Index(tree)
    main = index.module(API_MAIN)
    edge = index.module(API_EDGE)
    out = {}
    for node in ast.walk(main.ast):
        if (isinstance(node, ast.Call) and _call_name(node) == "add_middleware" and node.args
                and isinstance(node.args[0], ast.Name) and node.args[0].id == "CORSMiddleware"):
            for kw in node.keywords:
                if kw.arg == "allow_headers":
                    out["allow_headers"] = sorted(h.lower() for h in constant(index, main, kw.value))
                elif kw.arg == "allow_methods":
                    out["allow_methods"] = sorted(m.upper() for m in constant(index, main, kw.value))
    out["any_origin_request_headers"] = sorted(constant(index, edge, edge.assigns["ANY_ORIGIN_REQUEST_HEADERS"]))
    cls = edge.classes["AnyOriginBearerCorsMiddleware"]
    allow = next(n.value.value for n in cls.body if isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", "") == "ALLOW_HEADERS")
    out["any_origin_allow_headers"] = sorted(h.strip().lower() for h in allow.split(","))
    return out


def api_codes(tree) -> list[str]:
    """Every machine-readable ``code`` the API answers: ``code=`` arguments,
    ``CodedHTTPException``'s third argument and ``"code"`` keys of dict literals."""
    index = Index(tree)
    out = set()
    for rel in python_files(tree, API_APP):
        mod = index.module(rel)
        for node in ast.walk(mod.ast):
            values = []
            if isinstance(node, ast.Call):
                values += [kw.value for kw in node.keywords if kw.arg == "code"]
                if _call_name(node).endswith("CodedHTTPException") and len(node.args) >= 3:
                    values.append(node.args[2])
            elif isinstance(node, ast.Dict):
                values += [v for k, v in zip(node.keys, node.values)
                           if isinstance(k, ast.Constant) and k.value == "code"]
            for value in values:
                code = constant(index, mod, value)
                if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]*", code):
                    out.add(code)
    return sorted(out)


# ── The clients, from the tag's code ────────────────────────────────────────

def _template_key(path: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", path)


def _read_js_literal(text: str, i: int, constants: dict):
    """The JS string or template literal at ``text[i]`` as ``(parts, end)``:
    a list of ``("lit", text)`` and ``("expr", source)``; ``(None, i)`` when
    no literal starts there. A ``${CONST}`` naming a module string constant is
    read as its text."""
    quote = text[i:i + 1]
    if quote in ("'", '"'):
        j = text.index(quote, i + 1)
        return [("lit", text[i + 1:j])], j + 1
    if quote != "`":
        return None, i
    parts, j, buf = [], i + 1, []
    while text[j] != "`":
        if text[j] == "\\":
            buf.append(text[j:j + 2])
            j += 2
        elif text.startswith("${", j):
            depth, k = 1, j + 2
            while depth:
                if text[k] in "'\"`":
                    _, k = _read_js_literal(text, k, constants)
                    continue
                depth += {"{": 1, "}": -1}.get(text[k], 0)
                k += 1
            expr = text[j + 2:k - 1].strip()
            if expr in constants:
                buf.append(constants[expr])
            else:
                if buf:
                    parts.append(("lit", "".join(buf)))
                    buf = []
                parts.append(("expr", expr))
            j = k
        else:
            buf.append(text[j])
            j += 1
    if buf:
        parts.append(("lit", "".join(buf)))
    return parts, j + 1


def _js_args(text: str, open_paren: int) -> tuple[list[str], int]:
    """The top-level argument texts of the call whose ``(`` is at ``open_paren``."""
    args, depth, j, start = [], 0, open_paren, open_paren + 1
    while j < len(text):
        ch = text[j]
        if ch in "'\"`":
            _, j = _read_js_literal(text, j, {})
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                args.append(text[start:j].strip())
                return [a for a in args if a], j + 1
        elif ch == "," and depth == 1:
            args.append(text[start:j].strip())
            start = j + 1
        j += 1
    return [a for a in args if a], j


def _object_keys(obj: str) -> list[str] | None:
    """Top-level keys of a JS object literal (``{a, b: c, 'd-e': f}``); a
    spread makes the key set unknown (None)."""
    inner = obj.strip()
    if not (inner.startswith("{") and inner.endswith("}")):
        return None
    entries, depth, start, j = [], 0, 1, 1
    while j < len(inner) - 1:
        ch = inner[j]
        if ch in "'\"`":
            _, j = _read_js_literal(inner, j, {})
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            entries.append(inner[start:j])
            start = j + 1
        j += 1
    entries.append(inner[start:len(inner) - 1])
    keys = []
    for entry in (e.strip() for e in entries):
        if not entry:
            continue
        if entry.startswith("..."):
            return None
        m = re.match(r"""^(?:'([^']+)'|"([^"]+)"|([A-Za-z_$][\w$]*))""", entry)
        if not m:
            return None
        keys.append(m.group(1) or m.group(2) or m.group(3))
    return sorted(keys)


_JS_FUNCTION_HEAD = re.compile(
    r"(?:\bfunction\s*[\w$]*\s*\(([^)]*)\)|(?:const|let)\s+[\w$]+\s*=\s*(?:async\s*)?\(([^)]*)\)\s*=>)")


def _enclosing_params(text: str, pos: int) -> tuple[dict, int]:
    """({param: default literal}, start) of the function head nearest before ``pos``."""
    heads = list(_JS_FUNCTION_HEAD.finditer(text, 0, pos))
    if not heads:
        return {}, 0
    head = heads[-1]
    params = {}
    for part in (head.group(1) or head.group(2) or "").split(","):
        m = re.match(r"\s*([\w$]+)\s*=\s*(-?\d+(?:\.\d+)?|'[^']*'|\"[^\"]*\"|true|false)\s*$", part)
        if m:
            params[m.group(1)] = json.loads(m.group(2).replace("'", '"'))
    return params, head.start()


def _query_value(expr: str, params: dict, constants: dict):
    m = re.fullmatch(r"(?:encodeURIComponent|String)\((.*)\)", expr.strip())
    expr = (m.group(1) if m else expr).strip()
    if expr in params:
        return params[expr]
    if expr in constants:
        return constants[expr]
    if re.fullmatch(r"-?\d+", expr):
        return int(expr)
    return None


def _split_call_url(parts) -> tuple[str, dict]:
    """(route template with ``{}`` placeholders, {query name: ("lit", text) or
    ("expr", source)}) of a call's URL parts after the base URL."""
    path, query = [], None
    for kind, value in parts:
        if query is None and kind == "lit" and "?" in value:
            before, after = value.split("?", 1)
            path.append(("lit", before))
            query = [("lit", after)]
        elif query is not None:
            query.append((kind, value))
        else:
            path.append((kind, value))
    route = "".join(v if k == "lit" else "{}" for k, v in path)
    items, current = [], []
    for kind, value in query or []:
        if kind == "lit":
            chunks = value.split("&")
            current.append(("lit", chunks[0]))
            for chunk in chunks[1:]:
                items.append(current)
                current = [("lit", chunk)]
        else:
            current.append(("expr", value))
    items.append(current)
    pairs = {}
    for item in items:
        text = "".join(v if k == "lit" else "\0" for k, v in item)
        exprs = [v for k, v in item if k == "expr"]
        if "=" not in text:
            continue  # `?${qs}`: names the code cannot know
        name, value = text.split("=", 1)
        if not name or "\0" in name:
            continue
        if value == "\0" and len(exprs) == 1:
            pairs[name] = ("expr", exprs[0])
        elif "\0" not in value:
            pairs[name] = ("lit", value)
        else:
            pairs[name] = ("expr", "")
    return re.sub(r"(?<=[^/]){}$", "", route), pairs


def _balanced(text: str, i: int) -> str | None:
    """The bracketed text starting at ``text[i]`` (strings skipped)."""
    depth, j = 0, i
    while j < len(text):
        ch = text[j]
        if ch in "'\"`":
            _, j = _read_js_literal(text, j, {})
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
        j += 1
    return None


_API_REQUEST_HEAD = re.compile(r"\bapiRequest\(")
_FETCH_HEAD = re.compile(r"\b(?:fetch|fetchImpl)\(")
_JS_CONST = re.compile(r"^(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*=\s*'([^']*)'\s*;", re.M)
# An assignment operator (plain or compound), never a comparison (``==``, ``===``).
_JS_ASSIGN_OP = re.compile(r"\s*(?:\*\*|<<|>>>?|\?\?|\|\||&&|[-+*/%&|^])?=(?!=)")
_JS_KEY_LITERAL = re.compile(r"""^(?:'([^']*)'|"([^"]*)"|`([^`$\\]*)`)$""")


def _assigned_keys(segment: str, name: str, constants: dict) -> set[str]:
    """Top-level keys ``segment`` adds to the object bound to ``name``:
    ``name.key = …``, ``name['key'] = …`` (a quoted key or a module string
    constant), ``Object.assign(name, {key: …})``; compound assignments count,
    a nested write (``name.key.sub = …``) adds no top-level key. A key the
    tool cannot read (``name[expr] = …``, ``Object.assign(name, other)``)
    stops the recording (``Unresolved``): a client would send a key no record
    names (review MINOR-2: ``body.steps_auto = true`` was invisible)."""
    ident = r"(?<![\w$.])" + re.escape(name)
    keys = set()
    for m in re.finditer(ident + r"\s*\.\s*([A-Za-z_$][\w$]*)", segment):
        if _JS_ASSIGN_OP.match(segment, m.end()):
            keys.add(m.group(1))
    for m in re.finditer(ident + r"\s*\[", segment):
        bracket = _balanced(segment, m.end() - 1)
        if bracket is None or not _JS_ASSIGN_OP.match(segment, m.end() - 1 + len(bracket)):
            continue
        inner = bracket[1:-1].strip()
        literal = _JS_KEY_LITERAL.match(inner)
        if literal:
            keys.add(next(g for g in literal.groups() if g is not None))
        elif inner in constants:
            keys.add(constants[inner])
        else:
            raise Unresolved(f"a request body {name}[{inner}] = … names a key the recorder cannot read; "
                             "decide by hand")
    for m in re.finditer(r"\bObject\s*\.\s*assign\(\s*" + re.escape(name) + r"\s*,", segment):
        for source in _js_args(segment, segment.index("(", m.start()))[0][1:]:
            added = _object_keys(source)
            if added is None:
                raise Unresolved(f"Object.assign({name}, {source[:40]}…) adds keys the recorder cannot read; "
                                 "decide by hand")
            keys.update(added)
    return keys


def js_calls(text: str) -> list[dict]:
    """Every cloud call of one SPA module: ``apiRequest(<url>, '<METHOD>', token,
    <body>)`` and ``fetch(`${<base>}<path>`, {method, body: JSON.stringify(<body>)})``.
    A body named by a variable is the ``const``/``let`` object literal it was
    bound to in the same function, plus every key assigned to it between that
    literal and the call (``_assigned_keys``)."""
    constants = dict(_JS_CONST.findall(text))
    out = []
    for head, kind in [(m, "api") for m in _API_REQUEST_HEAD.finditer(text)] + \
                      [(m, "fetch") for m in _FETCH_HEAD.finditer(text)]:
        open_paren = head.end() - 1
        args, _ = _js_args(text, open_paren)
        if not args:
            continue
        parts, _ = _read_js_literal(args[0], 0, constants)
        if parts is None:
            if args[0] in constants:
                parts = [("lit", constants[args[0]])]
            else:
                continue  # a generic helper's own `endpoint` parameter
        if kind == "fetch":
            if not parts or parts[0][0] != "expr":
                continue
            parts = parts[1:]
        route, query = _split_call_url(parts)
        if not route.startswith("/"):
            continue
        method, body = "GET", None
        if kind == "api":
            m = re.fullmatch(r"['\"](\w+)['\"]", args[1]) if len(args) > 1 else None
            if not m:
                continue
            method = m.group(1)
            body = args[3] if len(args) > 3 else None
        elif len(args) > 1:
            m = re.search(r"method:\s*['\"](\w+)['\"]", args[1])
            method = m.group(1) if m else "GET"
            b = re.search(r"body:\s*JSON\.stringify\(", args[1])
            if b:
                body = _js_args(args[1], b.end() - 1)[0][0]
        params, start = _enclosing_params(text, head.start())
        keys = _object_keys(body) if body else None
        if body is not None and re.fullmatch(r"[A-Za-z_$][\w$]*", body):
            name, m, keys = body, None, None
            for m in re.finditer(r"(?:const|let)\s+" + re.escape(name) + r"\s*=\s*\{", text[start:head.start()]):
                pass
            literal_at = start + m.end() - 1 if m else None
            literal = _balanced(text, literal_at) if m else None
            keys = _object_keys(literal) if literal else None
            if keys is not None:
                after = text[literal_at + len(literal):head.start()]
                keys = sorted(set(keys) | _assigned_keys(after, name, constants))
        out.append({"method": method, "route": route,
                    "query": {k: (_query_value(v, params, constants) if t == "expr" else _coerce(v))
                              for k, (t, v) in query.items()},
                    "body": keys})
    return out


def _coerce(value: str):
    return int(value) if re.fullmatch(r"-?\d+", value) else value


def _js_resolve(tree, importer: str, spec: str) -> str | None:
    if not spec.startswith("."):
        return None
    base = os.path.normpath(os.path.join(os.path.dirname(importer), spec)).replace(os.sep, "/")
    for candidate in (base, base + ".js", base + ".jsx", base + "/index.js", base + "/index.jsx"):
        if candidate.endswith((".js", ".jsx")) and tree.exists(candidate):
            return candidate
    return None


_JS_IMPORTS = re.compile(r"""(?:\bfrom\s+|\bimport\s+|\bimport\(\s*)['"]([^'"]+)['"]""")


def student_build(tree) -> list[str]:
    """Every module the student SPA build reaches from ``src/index.js`` without
    the teacher web's ``src/WebApp.js`` (static, re-export and dynamic imports)."""
    seen, queue = set(), [SPA_ROOT]
    while queue:
        rel = queue.pop()
        if rel in seen or rel == SPA_WEB_ONLY_ROOT:
            continue
        seen.add(rel)
        for spec in _JS_IMPORTS.findall(tree.read(rel)):
            target = _js_resolve(tree, rel, spec)
            if target is not None:
                queue.append(target)
    return sorted(seen)


_JS_READ_NAMES = (re.compile(r"(?:\?\.|\.)\s*([A-Za-z_$][\w$]*)"),
                  re.compile(r"""\[\s*['"]([^'"]+)['"]\s*\]"""),
                  re.compile(r"""['"]([A-Za-z_][\w]*)['"]"""))
_JS_DESTRUCTURE = re.compile(r"(?:const|let|var)\s*\{([^{}=]*)\}\s*=|\(\s*\{([^{}()]*)\}\s*\)\s*=>")
_JS_STATUS = (re.compile(r"status\)?\s*[!=]==?\s*(\d{3})\b"), re.compile(r"\b(\d{3})\s*[!=]==?\s*[\w$.?]*status\b"))
_JS_STATUS_LIST = re.compile(r"\[([\d\s,]+)\]\.includes\(\s*[\w$.?]*status\b")
_JS_CODE = (re.compile(r"\bcode\)?\s*[!=]==?\s*(?:'([\w-]+)'|\"([\w-]+)\"|([A-Z][A-Z0-9_]*)\b)"),
            re.compile(r"(?:'([\w-]+)'|\"([\w-]+)\"|\b([A-Z][A-Z0-9_]*))\s*[!=]==?\s*[\w$.?]*\bcode\b"))


def spa_client(tree) -> dict:
    """The tag's student build: its cloud calls, the names it reads, the
    statuses and codes it branches on."""
    files = student_build(tree)
    calls, reads, statuses, codes, constants = [], set(), set(), set(), {}
    for rel in files:
        text = tree.read(rel)
        constants.update(_JS_CONST.findall(text))
        for call in js_calls(text):
            calls.append({**call, "file": rel})
        for pattern in _JS_READ_NAMES:
            reads.update(pattern.findall(text))
        for groups in _JS_DESTRUCTURE.findall(text):
            for part in "".join(groups).split(","):
                m = re.match(r"\s*([A-Za-z_$][\w$]*)", part)
                if m:
                    reads.add(m.group(1))
        for pattern in _JS_STATUS:
            statuses.update(int(s) for s in pattern.findall(text))
        for group in _JS_STATUS_LIST.findall(text):
            statuses.update(int(s) for s in re.findall(r"\d{3}", group))
        for pattern in _JS_CODE:
            for literal1, literal2, name in pattern.findall(text):
                codes.add(literal1 or literal2 or ("$" + name))
    resolved = {constants.get(c[1:], None) if c.startswith("$") else c for c in codes} - {None}
    return {"calls": calls, "reads": reads, "statuses": statuses, "codes": resolved}


def _route_string(node, paths: set[str]) -> str | None:
    """The recorded route a code string ends with (``"/version"``, an f-string
    ``f"{base}/pi/tickets/redeem"``), else None."""
    text = None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value
    elif isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[-1], ast.Constant):
        text = node.values[-1].value
    if text is None:
        return None
    return next((p for p in sorted(paths, key=len, reverse=True) if text.endswith(p) and "{" not in p), None)


def python_client(tree, rel: str, paths: set[str]) -> dict | None:
    """One Python client module: the recorded paths it calls with the body keys
    of a ``json.dumps({...})`` in the same function, the keys it reads, the
    statuses and codes it compares."""
    mod_ast = ast.parse(tree.read(rel), rel)
    docstrings = {id(n.body[0].value) for n in ast.walk(mod_ast)
                  if isinstance(getattr(n, "body", None), list) and n.body and isinstance(n.body[0], ast.Expr)}
    calls = []
    for fn in [n for n in ast.walk(mod_ast) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for node in ast.walk(fn):
            if id(node) in docstrings:
                continue
            path = _route_string(node, paths)
            if path is None:
                continue
            body = None
            for call in ast.walk(fn):
                if isinstance(call, ast.Call) and _call_name(call) == "dumps" and call.args \
                        and isinstance(call.args[0], ast.Dict):
                    body = sorted(k.value for k in call.args[0].keys if isinstance(k, ast.Constant))
            calls.append({"path": path, "body": body, "function": fn.name})
    if not calls:
        return None
    reads, statuses, codes = set(), set(), set()
    for node in ast.walk(mod_ast):
        if isinstance(node, ast.Call) and _call_name(node) == "get" and node.args \
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            reads.add(node.args[0].value)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) \
                and isinstance(node.slice.value, str):
            reads.add(node.slice.value)
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            names = {getattr(s, "id", getattr(s, "attr", "")) for s in sides}
            for side in sides:
                for c in ([side] if isinstance(side, ast.Constant) else getattr(side, "elts", [])):
                    if isinstance(c, ast.Constant) and isinstance(c.value, int) and 100 <= c.value <= 599:
                        statuses.add(c.value)
                    if isinstance(c, ast.Constant) and isinstance(c.value, str) and "code" in names:
                        codes.add(c.value)
    return {"calls": calls, "reads": reads, "statuses": statuses, "codes": codes}


def clients(tree, routes: list[tuple[str, str]]) -> dict:
    """{(method, path): [call records]} and the client-wide facts, from the tag's
    student build, GUI and Pi agent."""
    by_template = {(m, _template_key(p)): (m, p) for m, p in routes}
    paths = {p for _, p in routes}
    per_route: dict = {}
    spa = spa_client(tree)
    for call in spa["calls"]:
        key = by_template.get((call["method"], _template_key(call["route"])))
        if key:
            per_route.setdefault(key, []).append({"client": "spa", "file": call["file"], "query": call["query"],
                                                  "body": call["body"], "reads": spa["reads"],
                                                  "statuses": spa["statuses"]})
    codes = set(spa["codes"])
    for client, folder in PYTHON_CLIENT_DIRS.items():
        for name in tree.listdir(folder):
            rel = f"{folder}/{name}"
            if not name.endswith(".py"):
                continue
            facts = python_client(tree, rel, paths)
            if facts is None:
                continue
            codes |= facts["codes"]
            for call in facts["calls"]:
                matches = [(m, p) for m, p in routes if p == call["path"]]
                if len(matches) != 1:
                    raise Unresolved(f"{rel} calls {call['path']}, which names {len(matches)} recorded routes")
                per_route.setdefault(matches[0], []).append({
                    "client": client, "file": rel, "query": {}, "body": call["body"],
                    "reads": facts["reads"], "statuses": facts["statuses"]})
    return {"per_route": per_route, "codes": codes}


# ── Recording the cloud API ─────────────────────────────────────────────────

def _key_names(shape: dict) -> set[str]:
    out = set(shape.get("keys", {}))
    for sub in shape.get("keys", {}).values():
        out |= _key_names(sub)
    if "items" in shape:
        out |= _key_names(shape["items"])
    return out


def _origin(tree) -> str:
    return getattr(tree, "rev", "the working tree")


def _tags(trees: list) -> list[str]:
    return [_origin(tree) for tree in trees]


def _about(trees: list, what: str) -> str:
    return (f"Recorded from {', '.join(_tags(trees))} {what} The clients of every tag together, "
            f"the servers of {_origin(trees[-1])} (the newest tag: every 2.41.x client talks to the "
            "API deployed today, never to its own tag's); never edit by hand.")


def _ordered_union(lists) -> list:
    out = []
    for items in lists:
        for item in items:
            if item not in out:
                out.append(item)
    return out


def _one_value(values: list, trees: list, what: str):
    """A fact that holds one value per tag: every tag must agree."""
    for tree, value in zip(trees, values):
        if value != values[-1]:
            raise Unresolved(f"{what}: {_origin(tree)} and {_origin(trees[-1])} differ, and one record "
                             "cannot hold both; decide by hand")
    return values[-1]


def record_cloud_api(trees: list) -> dict:
    """Every route any tag's clients may call (each tag's any-origin list and
    ``EXTRA_ROUTES``), with the newest tree's declaration and every tree's
    clients."""
    newest = trees[-1]
    index = Index(newest)
    any_origin = any_origin_routes(newest)
    public = public_read_paths(newest)
    declared = declared_routes(index)
    wanted = _ordered_union([[*any_origin_routes(tree), *EXTRA_ROUTES] for tree in reversed(trees)])
    found = [clients(tree, wanted) for tree in trees]
    routes = []
    for method, path in wanted:
        if (method, path) not in declared:
            raise Unresolved(f"{method} {path} is not declared by {_origin(newest)}")
        mod, fn, deco = declared[(method, path)]
        listed = ("any_origin" if (method, path) in any_origin
                  else "public_read" if path in public else "server_to_server")
        response = response_shape(index, mod, fn, deco)
        calls = [call for facts in found for call in facts["per_route"].get((method, path), [])]
        if not calls:
            raise Unresolved(f"no 2.41.x client calls {method} {path}")
        names = _key_names(response)
        client_query: dict = {}
        for call in calls:
            for name, value in call["query"].items():
                if name in client_query and client_query[name] != value:
                    raise Unresolved(f"{method} {path}: the clients send query {name}={client_query[name]!r} "
                                     f"and {name}={value!r}, and one record cannot hold both; decide by hand")
                client_query[name] = value
        bodies = [call["body"] for call in calls if call["body"] is not None]
        routes.append({
            "method": method, "path": path, "listed": listed, "handler": f"{mod.rel}::{fn.name}",
            "request": request_shape(index, mod, fn),
            "query": query_params(index, mod, fn, path),
            "statuses": route_statuses(index, mod, fn, deco),
            "rate_limit": rate_limit(index, method, path),
            "response": response,
            "clients": sorted({f"{c['client']}:{c['file']}" for c in calls}),
            "client_query": dict(sorted(client_query.items())),
            "client_body": sorted(set().union(*bodies)) if bodies else None,
            "client_reads": sorted(names & set().union(*(c["reads"] for c in calls))),
            "client_statuses": sorted(set().union(*(c["statuses"] for c in calls))),
        })
    validator = index.module(TRAJECTORY_VALIDATOR)
    profiles = ast.literal_eval(validator.assigns["TRAJECTORY_ROBOT_PROFILES"])
    return {
        "about": _about(trees, "by robotis_ai_setup/tests/tools/record_legacy_client_contract.py (the client_* "
                               "fields are what the clients send and read, the rest is the API, by AST)."),
        "tags": _tags(trees),
        "routes": routes,
        "client_codes": sorted(set().union(*(facts["codes"] for facts in found)) & set(api_codes(newest))),
        "cors": cors(newest),
        "trajectory_robot_profiles": dict(sorted(profiles.items())),
    }


# ── The robot's cloud protocol and the Modal server ─────────────────────────

def load_module(name: str, source: str, filename: str) -> types.ModuleType:
    """A module made from source text (the tag's file, or a patched copy)."""
    module = types.ModuleType(name)
    module.__file__ = filename
    exec(compile(source, filename, "exec"), module.__dict__)
    return module


# Payload bytes standing in for a camera's JPEG: parse_obs checks only lengths,
# so these never need to decode.
JPEG_GRIPPER = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")
JPEG_SCENE = bytes.fromhex("ffd8ffdb004300080606070605080707070909080a0c14ffd9")
STATE = (0.0, 0.5, -0.25, 1.0, -1.5, 0.125)


def build_frames(protocol) -> dict:
    """One hello, one obs and one bye frame as the robot builds them."""
    import numpy as np

    hello = protocol.build_hello(conn_id="0123456789abcdef0123456789abcdef", robot_type="omx_f",
                                 robot_profile="omx_full", cameras=[("gripper", 640, 480), ("scene", 640, 480)],
                                 state_dim=len(STATE), fps=30)
    obs = protocol.build_obs(7, 42, {"gripper": JPEG_GRIPPER, "scene": JPEG_SCENE},
                             np.array(STATE, dtype=np.float32))
    bye = protocol.build_bye("robot_stop", {"chunks": 12, "late": 0})
    return {"hello": bytes(hello), "obs": bytes(obs), "bye": bytes(bye)}


def decoded_fields(protocol, kind: str, frame: bytes) -> dict:
    """The header and the parsed fields of one frame, as JSON."""
    header, payload = protocol.decode(frame)
    if kind == "hello":
        parsed = protocol.parse_hello(header, payload)
    elif kind == "obs":
        seq, obs_e, cams, state, task = protocol.parse_obs(header, payload)
        parsed = {"seq": seq, "obs_e": obs_e, "cams": {k: v.hex() for k, v in cams.items()},
                  "state": [float(x) for x in state], "task": task}
    else:
        reason, stats = protocol.parse_bye(header, payload)
        parsed = {"reason": reason, "stats": stats}
    return {"header": header, "parsed": parsed}


def _keys_read(fn, var: str) -> list[str]:
    keys = _keys_read_on(fn, {var})
    for node in ast.walk(fn):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("_int", "_num") \
                and len(node.args) >= 2 and isinstance(node.args[0], ast.Name) and node.args[0].id == var \
                and isinstance(node.args[1], ast.Constant):
            keys.add(node.args[1].value)
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Constant) \
                and any(isinstance(c, ast.Name) and c.id == var for c in node.comparators):
            keys.add(node.left.value)
    return sorted(keys)


def answer_keys_read(protocol_source: str) -> dict:
    """The header keys (and, for ``ready``, the policy keys) the robot's parsers read."""
    tree = ast.parse(protocol_source)
    fns = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    out = {}
    for kind in ("ready", "chunk", "error"):
        fn = fns[f"parse_{kind}"]
        entry = {"header": _keys_read(fn, fn.args.args[0].arg)}
        if kind == "ready":
            entry["policy"] = _keys_read(fn, "pol")
        out[kind] = entry
    return out


def protocol_constants(source: str) -> dict:
    """Every module-level constant of ``cloud_protocol.py``: literals, sets,
    ``re.compile`` patterns (as ``{"regex": pattern}``)."""
    out = {}
    for node in ast.parse(source).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            continue
        name, value = node.targets[0].id, node.value
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            continue
        if isinstance(value, ast.Call) and _call_name(value) == "compile" and value.args \
                and isinstance(value.args[0], ast.Constant):
            out[name] = {"regex": value.args[0].value}
            continue
        if isinstance(value, ast.Call) and _call_name(value) in ("frozenset", "set") and value.args:
            try:
                out[name] = _jsonable(set(ast.literal_eval(value.args[0])))
            except ValueError:
                pass
            continue
        try:
            out[name] = _jsonable(ast.literal_eval(value))
        except (ValueError, SyntaxError):
            number = _arithmetic(value)
            if number is not None:
                out[name] = number
    return dict(sorted(out.items()))


def _arithmetic(node):
    """An integer written as arithmetic of integer literals (``2 ** 31 - 1``), else None."""
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.BinOp):
        left, right = _arithmetic(node.left), _arithmetic(node.right)
        ops = {ast.Add: int.__add__, ast.Sub: int.__sub__, ast.Mult: int.__mul__, ast.Pow: int.__pow__}
        if left is not None and right is not None and type(node.op) in ops:
            return ops[type(node.op)](left, right)
    return None


def robot_uses(source: str) -> list[str]:
    """The ``cloud_protocol`` constants the robot's cloud client names."""
    return sorted({n.attr for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Attribute)
                   and isinstance(n.value, ast.Name) and n.value.id == "cloud_protocol"
                   and re.fullmatch(r"[A-Z][A-Z0-9_]*", n.attr)})


def server_routes(source: str) -> dict:
    """The Modal server's routes ``{"<METHOD> <constant>": [literal statuses]}``
    and its ``STATUS`` table (error code -> HTTP status)."""
    tree = ast.parse(source)
    routes = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in fn.decorator_list:
            if isinstance(deco, ast.Call) and _call_name(deco) in ("get", "post") and deco.args \
                    and isinstance(deco.args[0], ast.Attribute):
                statuses = {s for s in (_status_literal(c) for c in ast.walk(fn) if isinstance(c, ast.Call))
                            if s is not None}
                routes[f"{_call_name(deco).upper()} {deco.args[0].attr}"] = sorted(statuses)
    status = next(ast.literal_eval(n.value) for n in tree.body
                  if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "STATUS")
    return {"routes": dict(sorted(routes.items())), "status": dict(sorted(status.items()))}


def robot_statuses(source: str) -> list[int]:
    """The HTTP statuses the robot's cloud client compares."""
    out = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Compare):
            for side in [node.left, *node.comparators]:
                for c in ([side] if isinstance(side, ast.Constant) else getattr(side, "elts", [])):
                    if isinstance(c, ast.Constant) and isinstance(c.value, int) and 100 <= c.value <= 599:
                        out.add(c.value)
    return sorted(out)


def anon_rpc_calls(source: str) -> dict[str, list[str]]:
    """{rpc: argument names} of the container's ``self._rpc('<name>', {...})`` calls."""
    out = {}
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "_rpc"
                and len(node.args) == 2 and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[1], ast.Dict)):
            out[node.args[0].value] = sorted(k.value for k in node.args[1].keys if isinstance(k, ast.Constant))
    return dict(sorted(out.items()))


def record_cloud_inference(trees: list) -> dict:
    """The robots' half (protocol, frames, the keys their parsers read) of
    every tree, the Modal server's half of the newest."""
    newest = trees[-1]
    sources = [tree.read(CLOUD_PROTOCOL) for tree in trees]
    protocols = [load_module("legacy_cloud_protocol", source, CLOUD_PROTOCOL) for source in sources]
    rpcs = anon_rpc_calls(newest.read(SESSION_BACKEND))
    if set(rpcs) != set(INFERENCE_RPCS):
        raise Unresolved(f"the container calls {sorted(rpcs)}, not the four anon RPCs")
    each_constants = [protocol_constants(source) for source in sources]
    constants = {name: _one_value([c.get(name) for c in each_constants], trees, f"cloud_protocol.{name}")
                 for name in _ordered_union(each_constants[::-1])}
    built = [build_frames(protocol) for protocol in protocols]
    frames = {kind: _one_value([{"hex": b[kind].hex(), **decoded_fields(protocol, kind, b[kind])}
                                for protocol, b in zip(protocols, built)], trees, f"the {kind} frame")
              for kind in ("hello", "obs", "bye")}
    robot_clients = [tree.read(CLOUD_CLIENT) for tree in trees]
    each_keys = [answer_keys_read(source) for source in sources]
    keys_read = {kind: {part: sorted(set().union(*(k.get(kind, {}).get(part, []) for k in each_keys)))
                        for part in _ordered_union(k.get(kind, {}) for k in each_keys)}
                 for kind in _ordered_union(each_keys)}
    return {
        "about": _about(trees, "(cloud_protocol.py, inference/cloud_client.py, modal_inference/server_core.py "
                               "and session_backend.py; the frames are the robot's requests, the JPEG payloads "
                               "length-only stand-ins)."),
        "tags": _tags(trees),
        "protocol_version": _one_value([protocol.PROTOCOL_VERSION for protocol in protocols], trees,
                                       "cloud_protocol.PROTOCOL_VERSION"),
        "constants": dict(sorted(constants.items())),
        "robot_uses": sorted(set().union(*(robot_uses(source) for source in robot_clients))),
        "robot_statuses": sorted(set().union(*(robot_statuses(source) for source in robot_clients))),
        "server": server_routes(newest.read(SERVER_CORE)),
        "frames": frames,
        "answer_keys_read": keys_read,
        "anon_rpcs": rpcs,
    }


# ── The SPA's direct Supabase reads ─────────────────────────────────────────

_LIVE_COLUMNS_RE = re.compile(r"export const LIVE_COLUMNS =((?:\s*'[^']*'\s*\+?)+);")
_CHANNEL_RE = re.compile(r"table:\s*'(\w+)',\s*filter:\s*`(\w+)=eq\.")


def live_columns(source: str) -> list[str]:
    m = _LIVE_COLUMNS_RE.search(source)
    if not m:
        raise Unresolved("useSupabaseTrainings.js has no LIVE_COLUMNS literal")
    return "".join(re.findall(r"'([^']*)'", m.group(1))).split(",")


def record_supabase_reads(trees: list) -> dict:
    """The SPA's direct reads of every tree (the newest tree's order first)."""
    channels = []
    for tree in reversed(trees):
        for name in REALTIME_HOOKS:
            for table, column in _CHANNEL_RE.findall(tree.read(f"{SPA_HOOKS}/{name}")):
                channel = {"hook": name, "table": table, "filter_column": column}
                if channel not in channels:
                    channels.append(channel)
    if not channels:
        raise Unresolved("no Realtime channel found")
    return {
        "about": _about(trees, "(the SPA's hooks)."),
        "tags": _tags(trees),
        "trainings_live_columns": _ordered_union(live_columns(tree.read(LIVE_COLUMNS_HOOK))
                                                 for tree in reversed(trees)),
        "realtime_channels": channels,
    }


# ── Recording ───────────────────────────────────────────────────────────────

def record(trees: list) -> dict[str, dict]:
    """The three fixtures of ``trees``, oldest first (the last is the newest)."""
    return {"cloud_api.json": record_cloud_api(trees),
            "cloud_inference.json": record_cloud_inference(trees),
            "supabase_reads.json": record_supabase_reads(trees)}


def dumps(doc: dict) -> str:
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tag", action="append",
                        help="a v2.41.* tag to record (repeatable); default: every v2.41.* tag of the repository")
    parser.add_argument("--check", action="store_true", help="re-record and compare, write nothing")
    args = parser.parse_args(argv)
    try:
        tags = sorted(set(args.tag), key=tag_order) if args.tag else two_forty_one_tags()
    except ValueError as exc:
        parser.error(str(exc))
    if not tags:
        print("no v2.41.* tag in this repository: fetch the tags first (git fetch --tags)", file=sys.stderr)
        return 2
    docs = {name: dumps(doc) for name, doc in record([GitTree(tag) for tag in tags]).items()}
    span = ", ".join(tags)
    if args.check:
        stale = [n for n, text in docs.items()
                 if not (FIXTURES / n).is_file() or (FIXTURES / n).read_text(encoding="utf-8") != text]
        for n in stale:
            print(f"{n}: differs from a fresh recording of {span}", file=sys.stderr)
        print("OK: the fixtures equal a fresh recording of " + span if not stale else "STALE")
        return 1 if stale else 0
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, text in docs.items():
        (FIXTURES / name).write_text(text, encoding="utf-8")
        print(f"wrote {os.path.relpath(FIXTURES / name, REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
