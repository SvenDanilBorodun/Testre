#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Dumps today's callback-group table of the server package by AST (spec C, C4-05; the snapshot C7-09 is held to).

Every ``create_service``, ``create_timer``, ``create_subscription`` and guard condition of the package, and every
``TimerManager.set_timer`` (whose ``start`` creates the timer in the group ``set_timer`` named), with the node it is
created on, what it serves (a topic or service name, a timer's period or name; with its value where a string or
number constant gives one), its callback and its callback group:

* ``{"group": "default"}``: no ``callback_group`` (or ``None``): the creating node's default
  ``MutuallyExclusiveCallbackGroup`` (Appendix 1 R1-R3);
* ``{"group": "own", "kind": …}``: a group made for this entity alone (``MutuallyExclusiveCallbackGroup()`` inline);
* ``{"group": "self._x", "kind": …}``: a group held in an attribute, its kind read from the attribute's assignment;
* ``{"if": …, "then": …, "else": …}``: a group chosen by a condition (the record timer's ``operation_mode``);
* ``{"group": "<expression>", "kind": null}``: passed through from a caller (``TimerManager.start``).

The service table ``_init_ros_service`` builds and creates in a loop is expanded entry by entry, and a group handed in
as ``**self.<helper>()`` is read from the helper's returned dict. A form the dumper cannot classify stops it with
the place named: the table never guesses. Entries carry no line numbers (an edit elsewhere in a file never moves
the snapshot) and are sorted by file, scope, kind and target.

    python native/tests/tools/dump_lane_table.py --write   (re)write native/tests/fixtures/lane_table_step1.json
    python native/tests/tools/dump_lane_table.py --check   exit 1 when the package differs from the snapshot
"""

from __future__ import annotations

import argparse
import ast
import json
import os
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

PACKAGE = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE))
PACKAGE_NAME = PACKAGE.name
FIXTURE = REPO / "native" / "tests" / "fixtures" / "lane_table_step1.json"
SCHEMA = "edubotics-lane-table/1"
# (method, kind, the positional index of its target, of its callback, of its group).
FACTORIES = {
    "create_service": ("service", 1, 2, None),
    "create_subscription": ("subscription", 1, 2, None),
    "create_timer": ("timer", 0, 1, 2),
    "create_guard_condition": ("guard_condition", None, 0, 1),
    "set_timer": ("timer_manager", 0, 2, 3),
}
GROUP_CLASSES = ("MutuallyExclusiveCallbackGroup", "ReentrantCallbackGroup")


class DumpError(Exception):
    """A form the dumper cannot classify (the message names the place)."""


def _constants(tree: ast.Module) -> dict:
    """The module's string and number constants (``NAME = <literal>``)."""
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, (str, int, float)):
            found[node.targets[0].id] = node.value.value
    return found


def _module_aliases(tree: ast.Module, path: Path) -> dict:
    """``alias -> module path (no suffix)`` for the package's modules this file imports, absolutely or relatively."""
    aliases = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level:
            base = path.parents[node.level - 1].joinpath(*(node.module or "").split(".") if node.module else ())
        elif node.module and node.module.split(".")[0] == PACKAGE_NAME:
            base = PACKAGE.parent.joinpath(*node.module.split("."))
        else:
            continue
        for alias in node.names:
            aliases[alias.asname or alias.name] = base / alias.name
    return aliases


def _attribute_groups() -> dict:
    """``self._x -> group class`` over the whole package (a node's mixins share ``self``); one class per name."""
    groups = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.value, ast.Call) \
                    and isinstance(node.value.func, ast.Name) and node.value.func.id in GROUP_CLASSES:
                name = ast.unparse(node.targets[0])
                if groups.setdefault(name, node.value.func.id) != node.value.func.id:
                    raise DumpError(f"{name} is assigned two group classes in the package")
    return groups


class FileTable:
    """The entries of one file of the package."""

    def __init__(self, path: Path, attribute_groups: dict) -> None:
        self.path = path
        self.relative = path.relative_to(PACKAGE).as_posix()
        self.tree = ast.parse(path.read_text(encoding="utf-8"))
        self.constants = _constants(self.tree)
        self.aliases = _module_aliases(self.tree, path)
        self.attribute_groups = attribute_groups
        self.methods = {node.name: node for node in ast.walk(self.tree) if isinstance(node, ast.FunctionDef)}
        self.parents = {}
        for parent in ast.walk(self.tree):
            for child in ast.iter_child_nodes(parent):
                self.parents[child] = parent

    def where(self, node: ast.AST) -> str:
        return f"{self.relative}:{node.lineno}"

    def scope(self, node: ast.AST) -> str:
        names = []
        while node in self.parents:
            node = self.parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.append(node.name)
        return ".".join(reversed(names)) or "<module>"

    def value(self, node: ast.AST):
        """The literal a target expression names, or None."""
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float)):
            return node.value
        if isinstance(node, ast.Name):
            return self.constants.get(node.id)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in self.aliases:
            module = self.aliases[node.value.id].with_suffix(".py")
            if module.is_file():
                return _constants(ast.parse(module.read_text(encoding="utf-8"))).get(node.attr)
        return None

    def group(self, node, context: ast.AST) -> dict:
        """The normalised group of a ``callback_group`` expression (None: absent)."""
        if node is None or (isinstance(node, ast.Constant) and node.value is None):
            return {"group": "default"}
        if isinstance(node, ast.IfExp):
            return {"if": ast.unparse(node.test), "then": self.group(node.body, context),
                    "else": self.group(node.orelse, context)}
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in GROUP_CLASSES:
            return {"group": "own", "kind": node.func.id}
        text = ast.unparse(node)
        return {"group": text, "kind": self.attribute_groups.get(text)}

    def helper_group(self, call: ast.Call, context: ast.AST):
        """The group a ``**self.<helper>()`` keyword hands in: the helper returns ``{'callback_group': g} if g is not
        None else {}`` with ``g = getattr(self, '<attr>', None)``."""
        helper = self.methods.get(call.func.attr) if isinstance(call.func, ast.Attribute) else None
        if helper is None:
            raise DumpError(f"{self.where(context)}: **{ast.unparse(call)} is no method of this file")
        returns = [n.value for n in ast.walk(helper) if isinstance(n, ast.Return)]
        if len(returns) != 1 or not isinstance(returns[0], ast.IfExp) or not isinstance(returns[0].body, ast.Dict):
            raise DumpError(f"{self.where(helper)}: {helper.name} does not return one conditional dict")
        mapping = dict(zip((ast.literal_eval(k) for k in returns[0].body.keys), returns[0].body.values))
        if set(mapping) != {"callback_group"} or not isinstance(mapping["callback_group"], ast.Name):
            raise DumpError(f"{self.where(helper)}: {helper.name} returns no callback_group name")
        name = mapping["callback_group"].id
        sources = [n.value for n in ast.walk(helper) if isinstance(n, ast.Assign)
                   and [ast.unparse(t) for t in n.targets] == [name]]
        if len(sources) != 1 or ast.unparse(sources[0].func) != "getattr" or len(sources[0].args) != 3:
            raise DumpError(f"{self.where(helper)}: {name} is not read with getattr(self, '<attr>', None)")
        attribute = f"self.{ast.literal_eval(sources[0].args[1])}"
        return {"group": attribute, "kind": self.attribute_groups.get(attribute), "via": f"{ast.unparse(call)}"}

    def expansions(self, call: ast.Call):
        """The bindings a call made in a loop over a literal table gets, one per row (``[{}]`` otherwise)."""
        loop = self.parents.get(call)
        while loop is not None and not isinstance(loop, ast.For):
            loop = self.parents.get(loop)
        if loop is None or not isinstance(loop.iter, ast.Name) or not isinstance(loop.target, ast.Name):
            return [{}]
        unpack, child = None, call
        while unpack is None and child is not loop:
            parent = self.parents[child]
            for field in ("body", "orelse", "finalbody"):
                block = getattr(parent, field, None)
                if isinstance(block, list) and child in block:
                    for statement in block[:block.index(child)]:
                        if isinstance(statement, ast.Assign) and isinstance(statement.targets[0], ast.Tuple) \
                                and isinstance(statement.value, ast.Name) and statement.value.id == loop.target.id:
                            unpack = statement
            child = parent
        function = self.parents.get(loop)
        while function is not None and not isinstance(function, ast.FunctionDef):
            function = self.parents.get(function)
        tables = [n.value for n in ast.walk(function) if isinstance(n, ast.Assign)
                  and [ast.unparse(t) for t in n.targets] == [loop.iter.id] and isinstance(n.value, ast.List)]
        if unpack is None or len(tables) != 1:
            raise DumpError(f"{self.where(call)}: a loop over {loop.iter.id} the dumper cannot expand")
        names = [ast.unparse(t) for t in unpack.targets[0].elts]
        rows = [row for row in tables[0].elts if isinstance(row, ast.Tuple) and len(row.elts) == len(names)]
        if not rows:
            raise DumpError(f"{self.where(call)}: no row of {loop.iter.id} has {len(names)} items")
        return [dict(zip(names, row.elts)) for row in rows]

    def calls(self) -> list[ast.Call]:
        """Every call of a factory in this file (an attribute or a bare name)."""
        return [call for call in ast.walk(self.tree) if isinstance(call, ast.Call) and (
            call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)) in FACTORIES]

    def entries(self) -> list[dict]:
        found = []
        for call in self.calls():
            method = call.func.attr if isinstance(call.func, ast.Attribute) else call.func.id
            kind, target_at, callback_at, group_at = FACTORIES[method]
            receiver = ast.unparse(call.func.value) if isinstance(call.func, ast.Attribute) else "self"
            keywords = {k.arg: k.value for k in call.keywords if k.arg is not None}
            spread = [k.value for k in call.keywords if k.arg is None]
            for binding in self.expansions(call):
                def arg(index, keyword):
                    node = keywords.get(keyword)
                    if node is None and index is not None and index < len(call.args):
                        node = call.args[index]
                    if isinstance(node, ast.Name) and node.id in binding:
                        node = binding[node.id]
                    return node
                names = {"service": "srv_name", "subscription": "topic", "timer": "timer_period_sec",
                         "timer_manager": "timer_name", "guard_condition": None}
                callbacks = {"timer_manager": "callback_function"}
                target = arg(target_at, names[kind])
                callback = arg(callback_at, callbacks.get(kind, "callback"))
                group_node = arg(group_at, "callback_group")
                if callback is None:
                    raise DumpError(f"{self.where(call)}: {method} without a callback")
                if spread:
                    if group_node is not None or len(spread) != 1 or not isinstance(spread[0], ast.Call):
                        raise DumpError(f"{self.where(call)}: {method} with keywords the dumper cannot read")
                    group = self.helper_group(spread[0], call)
                else:
                    group = self.group(group_node, call)
                entry = {"file": self.relative, "scope": self.scope(call), "kind": kind, "node": receiver,
                         "target": None if target is None else ast.unparse(target),
                         "value": None if target is None else self.value(target),
                         "callback": ast.unparse(callback), "group": group}
                if kind == "timer_manager":
                    entry["period"] = ast.unparse(arg(1, "timer_frequency"))
                found.append(entry)
        return found


def _key(entry: dict) -> tuple:
    return (entry["file"], entry["scope"], entry["kind"], entry["target"] or "", entry["callback"])


def dump() -> dict:
    entries, groups = [], _attribute_groups()
    for path in sorted(PACKAGE.rglob("*.py")):
        if "__pycache__" not in path.parts:
            entries += FileTable(path, groups).entries()
    return {"schema": SCHEMA, "package": reference_paths.SERVER_PACKAGE, "entries": sorted(entries, key=_key)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write the snapshot")
    mode.add_argument("--check", action="store_true", help="exit 1 when the package differs from the snapshot")
    args = parser.parse_args()
    table = dump()
    text = json.dumps(table, indent=1, ensure_ascii=False) + "\n"
    if args.write:
        FIXTURE.write_text(text, encoding="utf-8")
        print(f"wrote {os.path.relpath(FIXTURE, REPO)}: {len(table['entries'])} entries")
        return 0
    if FIXTURE.read_text(encoding="utf-8") != text:
        print(f"{os.path.relpath(FIXTURE, REPO)} differs from the package: run --write and review the diff",
              file=sys.stderr)
        return 1
    print(f"{os.path.relpath(FIXTURE, REPO)}: {len(table['entries'])} entries, equal")
    return 0


if __name__ == "__main__":
    sys.exit(main())
