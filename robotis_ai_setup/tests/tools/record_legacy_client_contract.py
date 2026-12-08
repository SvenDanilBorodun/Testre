# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Record what a 2.41.x client needs from the cloud (spec C, C4-00, item 9).

Since C4-00 every merge to ``main`` deploys the cloud API while the robots,
the Pis and the Windows GUIs stay on ``release/2.41``. ``main``'s own lockstep
tests compare ``main``'s robot code with ``main``'s cloud only, so this tool
records the cloud contract of the tag the branch was cut from (``v2.41.9``),
reading that tag's files with ``git show <tag>:<path>`` (no checkout, nothing
written outside ``tests/fixtures/legacy_client_241/``), and
``tests/test_legacy_client_contract.py`` holds ``main`` to it:

* ``cloud_api.json``: every cloud route a 2.41.x client calls (the tag's
  ``_ANY_ORIGIN_BEARER_ROUTES``, the student build's calls; ``GET /version``,
  the GUI's and the Pi agent's; ``POST /pi/tickets/redeem``, the Pi agent's),
  where the tag listed it, the request-body keys the tag's API read from it
  and the response keys with their JSON types as the tag's API answered them
  (its response models and its literal answers, by AST), and the trajectory
  robot-profile tags (the OMX's ``omx_f``) with their widths;
* ``cloud_inference.json``: one ``hello``, one ``obs`` (the robot's infer
  request) and one ``bye`` frame built by the tag's ``cloud_protocol.py``,
  bytes as hex with the decoded header and the parsed fields; the answer keys
  the tag's robot reads from ``ready``, ``chunk`` and ``error``; the four anon
  ``inference_session_*`` RPCs the tag's Modal container calls, with their
  argument names;
* ``supabase_reads.json``: the tag's ``useSupabaseTrainings::LIVE_COLUMNS``
  and the table and filter column of each of its Realtime channels.

The request keys come from the API side on purpose: most client calls pass a
body variable, never a literal, so the keys the tag's API READ are the keys a
2.41.x client's body is understood by. An answer's keys are those of every
branch together (a key counts when any branch answers it), and a value whose
JSON type depends on data is recorded as ``any``, which checks presence only.

    python robotis_ai_setup/tests/tools/record_legacy_client_contract.py --tag v2.41.9
    python robotis_ai_setup/tests/tools/record_legacy_client_contract.py --tag v2.41.9 --check

``--check`` records again from the tag and exits 1 when a fixture differs.
The extraction is shared with the test, which applies it to ``main``'s files.
Recording the frames runs the tag's ``cloud_protocol.py`` and needs numpy.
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

API_APP = "robotis_ai_setup/cloud_training_api/app"
API_MAIN = API_APP + "/main.py"
API_ROUTES = API_APP + "/routes"
TRAJECTORY_VALIDATOR = API_APP + "/validators/workflow.py"
CLOUD_PROTOCOL = "physical_ai_tools/physical_ai_server/physical_ai_server/inference/cloud_protocol.py"
SESSION_BACKEND = "robotis_ai_setup/modal_inference/session_backend.py"
SPA_HOOKS = "physical_ai_tools/physical_ai_manager/src/hooks"
LIVE_COLUMNS_HOOK = SPA_HOOKS + "/useSupabaseTrainings.js"
REALTIME_HOOKS = ("useSupabaseTrainings.js", "useGroupDatasets.js", "useSupabaseWorkflows.js",
                  "useSupabaseTutorialProgress.js")
MIGRATIONS = "robotis_ai_setup/supabase/migrations"
ALLOWLIST = "robotis_ai_setup/supabase/request_role_allowlist.json"

# Routes a 2.41.x client calls that are not on the any-origin list.
EXTRA_ROUTES = (("GET", "/version"), ("POST", "/pi/tickets/redeem"))
INFERENCE_RPCS = ("inference_session_peek", "inference_session_connect", "inference_session_heartbeat",
                  "inference_session_end")
_METHODS = ("get", "post", "put", "patch", "delete")
_DEPTH = 6


# ── Reading a tree: a git tag, or a directory with in-memory overrides ──────

class GitTree:
    """The files of one git revision, read with ``git show`` (no checkout)."""

    def __init__(self, rev: str, repo: Path = REPO):
        self.rev, self.repo = rev, repo
        self._cache: dict[str, str] = {}

    def _git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout

    def read(self, rel: str) -> str:
        if rel not in self._cache:
            self._cache[rel] = self._git("show", f"{self.rev}:{rel}")
        return self._cache[rel]

    def listdir(self, rel: str) -> list[str]:
        out = self._git("ls-tree", "--name-only", f"{self.rev}:{rel}")
        return sorted(line for line in out.splitlines() if line)


class DiskTree:
    """A working tree on disk; ``overrides`` replaces a file's text (a patched copy)."""

    def __init__(self, root: Path = REPO, overrides: dict[str, str] | None = None):
        self.root, self.overrides = Path(root), dict(overrides or {})

    def read(self, rel: str) -> str:
        if rel in self.overrides:
            return self.overrides[rel]
        return (self.root / rel).read_text(encoding="utf-8")

    def listdir(self, rel: str) -> list[str]:
        return sorted(p.name for p in (self.root / rel).iterdir())


# ── JSON shapes: {"types": [...], "keys": {...}, "items": {...}} ─────────────

ANY = {"types": ["any"]}


def _shape(*types: str, keys: dict | None = None, items: dict | None = None) -> dict:
    out = {"types": sorted(set(types))}
    if keys is not None:
        out["keys"] = keys
    if items is not None:
        out["items"] = items
    return out


def union(shapes: list[dict]) -> dict:
    """One shape for several answers: their types together, the object keys
    of every branch, an unknown type swallowing the rest."""
    shapes = [s for s in shapes if s is not None]
    if not shapes:
        return dict(ANY)
    types = set()
    for s in shapes:
        types.update(s["types"])
    if "any" in types:
        return dict(ANY)
    out = {"types": sorted(types)}
    key_sets = [s["keys"] for s in shapes if "keys" in s]
    if key_sets:
        merged: dict[str, list[dict]] = {}
        for keys in key_sets:
            for k, v in keys.items():
                merged.setdefault(k, []).append(v)
        out["keys"] = {k: union(v) for k, v in sorted(merged.items())}
    item_shapes = [s["items"] for s in shapes if "items" in s]
    if item_shapes:
        out["items"] = union(item_shapes)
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
                base = "robotis_ai_setup/cloud_training_api/" + n.module.replace(".", "/")
                for alias in n.names:
                    local = alias.asname or alias.name
                    self.imports[local] = ("pkgmember", base, alias.name)
            elif isinstance(n, ast.Import):
                for alias in n.names:
                    if alias.name.split(".")[0] == "app" and alias.asname:
                        self.imports[alias.asname] = ("module", "robotis_ai_setup/cloud_training_api/"
                                                      + alias.name.replace(".", "/") + ".py")


class Index:
    """Modules of one tree, loaded on demand."""

    def __init__(self, tree):
        self.tree = tree
        self._modules: dict[str, Module] = {}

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

    def find_class(self, mod: Module, name: str, depth: int = 0):
        if name in mod.classes:
            return mod, mod.classes[name]
        entry = mod.imports.get(name)
        if entry and entry[0] == "pkgmember" and depth < _DEPTH:
            other = self.module(entry[1] + ".py")
            if other is not None:
                return self.find_class(other, entry[2], depth + 1)
        return None

    def find_function(self, mod: Module, name: str, depth: int = 0):
        if name in mod.functions:
            return mod, mod.functions[name]
        entry = mod.imports.get(name)
        if entry and entry[0] == "pkgmember" and depth < _DEPTH:
            other = self.module(entry[1] + ".py")
            if other is not None:
                return self.find_function(other, entry[2], depth + 1)
        return None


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
    for k, v in zip(node.keys, node.values):
        if k is None:
            if spread is not None:
                keys.update(spread(v).get("keys") or {})
            continue
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            keys[k.value] = value_shape(v)
    return _shape("object", keys=dict(sorted(keys.items())))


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
    names = _params(fn)
    out = {}
    for name, arg in zip(names, call.args):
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
    """The JSON shape an answer expression stands for."""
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
            shape = union([shape, _shape("object", keys=stored)])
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


# ── The routes ──────────────────────────────────────────────────────────────

def _route_tuples(main: Module, name: str):
    value = main.assigns.get(name)
    if value is None:
        raise Unresolved(f"main.py has no {name}")
    return ast.literal_eval(value)


def any_origin_routes(tree) -> list[tuple[str, str]]:
    return [tuple(r) for r in _route_tuples(Index(tree).module(API_MAIN), "_ANY_ORIGIN_BEARER_ROUTES")]


def public_read_paths(tree) -> list[str]:
    return sorted(_route_tuples(Index(tree).module(API_MAIN), "_PUBLIC_READ_PATHS"))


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


def request_shape(index: Index, mod: Module, fn) -> dict | None:
    """What a route reads from its JSON body: a pydantic model's fields, or the
    keys read by hand from an untyped body; None when it reads no body."""
    args = fn.args.args + fn.args.kwonlyargs
    for arg in args:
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
    defaults = dict(zip([a.arg for a in fn.args.args][-len(fn.args.defaults):], fn.args.defaults)) \
        if fn.args.defaults else {}
    for arg in args:
        ann = ast.unparse(arg.annotation) if arg.annotation is not None else ""
        default = defaults.get(arg.arg)
        if ann == "Any" and isinstance(default, ast.Call) and getattr(default.func, "id", "") == "Body":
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


def _origin(tree) -> str:
    return getattr(tree, "rev", "the working tree")


def record_cloud_api(tree) -> dict:
    index = Index(tree)
    any_origin = any_origin_routes(tree)
    public = public_read_paths(tree)
    declared = declared_routes(index)
    routes = []
    for method, path in [*any_origin, *EXTRA_ROUTES]:
        if (method, path) not in declared:
            raise Unresolved(f"{method} {path} is not declared")
        mod, fn, deco = declared[(method, path)]
        listed = ("any_origin" if (method, path) in any_origin
                  else "public_read" if path in public else "server_to_server")
        routes.append({"method": method, "path": path, "listed": listed, "handler": f"{mod.rel}::{fn.name}",
                       "request": request_shape(index, mod, fn), "response": response_shape(index, mod, fn, deco)})
    validator = index.module(TRAJECTORY_VALIDATOR)
    profiles = ast.literal_eval(validator.assigns["TRAJECTORY_ROBOT_PROFILES"])
    return {
        "about": f"Recorded from {_origin(tree)} by robotis_ai_setup/tests/tools/record_legacy_client_contract.py; "
                 "never edit by hand. Response and request shapes are that API's, by AST.",
        "routes": routes,
        "trajectory_robot_profiles": dict(sorted(profiles.items())),
    }


# ── The robot's cloud protocol ──────────────────────────────────────────────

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


def anon_rpc_calls(source: str) -> dict[str, list[str]]:
    """{rpc: argument names} of the container's ``self._rpc('<name>', {...})`` calls."""
    out = {}
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "_rpc"
                and len(node.args) == 2 and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[1], ast.Dict)):
            out[node.args[0].value] = sorted(k.value for k in node.args[1].keys if isinstance(k, ast.Constant))
    return dict(sorted(out.items()))


def record_cloud_inference(tree) -> dict:
    source = tree.read(CLOUD_PROTOCOL)
    protocol = load_module("legacy_cloud_protocol", source, CLOUD_PROTOCOL)
    frames = build_frames(protocol)
    rpcs = anon_rpc_calls(tree.read(SESSION_BACKEND))
    if set(rpcs) != set(INFERENCE_RPCS):
        raise Unresolved(f"the container calls {sorted(rpcs)}, not the four anon RPCs")
    return {
        "about": f"Recorded from {_origin(tree)}: cloud_protocol.py and modal_inference/session_backend.py; never "
                 "edit by hand. The frames are the robot's requests; the JPEG payloads are length-only stand-ins.",
        "protocol_version": protocol.PROTOCOL_VERSION,
        "frames": {kind: {"hex": frame.hex(), **decoded_fields(protocol, kind, frame)}
                   for kind, frame in frames.items()},
        "answer_keys_read": answer_keys_read(source),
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


def record_supabase_reads(tree) -> dict:
    channels = []
    for name in REALTIME_HOOKS:
        for table, column in _CHANNEL_RE.findall(tree.read(f"{SPA_HOOKS}/{name}")):
            channels.append({"hook": name, "table": table, "filter_column": column})
    if not channels:
        raise Unresolved("no Realtime channel found")
    return {
        "about": f"Recorded from {_origin(tree)}: the SPA's hooks; never edit by hand.",
        "trainings_live_columns": live_columns(tree.read(LIVE_COLUMNS_HOOK)),
        "realtime_channels": channels,
    }


# ── Recording ───────────────────────────────────────────────────────────────

def record(tree) -> dict[str, dict]:
    return {"cloud_api.json": record_cloud_api(tree),
            "cloud_inference.json": record_cloud_inference(tree),
            "supabase_reads.json": record_supabase_reads(tree)}


def dumps(doc: dict) -> str:
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tag", required=True, help="the tag release/2.41 was cut from, e.g. v2.41.9")
    parser.add_argument("--check", action="store_true", help="re-record and compare, write nothing")
    args = parser.parse_args(argv)
    docs = {name: dumps(doc) for name, doc in record(GitTree(args.tag)).items()}
    if args.check:
        stale = [n for n, text in docs.items()
                 if not (FIXTURES / n).is_file() or (FIXTURES / n).read_text(encoding="utf-8") != text]
        for n in stale:
            print(f"{n}: differs from a fresh recording of {args.tag}", file=sys.stderr)
        print("OK: the fixtures equal a fresh recording of " + args.tag if not stale else "STALE")
        return 1 if stale else 0
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, text in docs.items():
        (FIXTURES / name).write_text(text, encoding="utf-8")
        print(f"wrote {os.path.relpath(FIXTURES / name, REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
