# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Name resolution for the source fences of spec C, C4-05 (``test_spawn_child.py``: every process start goes
through ``spawn_child``; ``test_compat_isolated.py``: only ``bootstrap.install`` changes ``sys.path``).

``Names(tree).origins(node)`` is the set of dotted origins an expression can have - ``{"subprocess.Popen"}`` for
``Popen`` after ``from subprocess import Popen``, ``{"sys.path"}`` for ``p`` after ``import sys as s; p = s.path``
- through:

* ``import a.b``, ``import a.b as x``, ``from a import b as c`` (a relative import names the package's own module
  and resolves to nothing);
* every plain assignment ``x = <expression>`` anywhere in the file whose origin is known: one file is one
  namespace, and a name bound to several origins has all of them, which can only add a finding (``PASSES``
  rounds, so ``x = x.parent`` stays finite);
* ``getattr(<origin>, "literal")``, ``importlib.import_module("literal")``, ``__import__("literal")``,
  ``sys.modules["literal"]``, ``vars(<origin>)["literal"]`` and ``<origin>.__dict__["literal"]``.

``unresolvable(tree, names, watched)`` lists the forms whose target no reading of the source can name, so a
fence refuses them outright (it fails closed): ``exec``, ``eval`` and the builtin ``compile``;
``importlib.import_module``, ``__import__`` and a READ of ``sys.modules[...]`` with a computed name - except
``import_module(f"{__name__}.<computed>")``, a module of the importing package itself; and ``getattr``,
``setattr`` or ``delattr`` with a computed name on a module the fence watches. Storing into ``sys.modules``
registers a module object and names no module to call into (``edubotics_idl.build`` registers each message
type's module, C4-03).

Still unseen, by construction: a computed ``getattr`` on an object reached through a variable whose origin is
unknown (a parameter, a call's result), a callable handed in as an argument, code loaded from a file by
``importlib.util.spec_from_file_location`` (the engine's one use is ``edubotics_sources.load``, whose callers name a
constant of that table), and C extensions.
"""

from __future__ import annotations

import ast

DYNAMIC_IMPORTS = ("importlib.import_module", "__import__")
PASSES = 8
REFLECTION = ("getattr", "setattr", "delattr")
EVALUATORS = ("exec", "eval", "compile")


def _literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


class Names:
    """The dotted origins of one file's names (module docstring)."""

    def __init__(self, tree: ast.AST) -> None:
        self.bindings: dict[str, set[str]] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    origin = alias.name if alias.asname else alias.name.split(".")[0]
                    self.bindings.setdefault(alias.asname or origin, set()).add(origin)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                for alias in node.names:
                    self.bindings.setdefault(alias.asname or alias.name, set()).add(f"{node.module}.{alias.name}")
        assignments = [node for node in ast.walk(tree) if isinstance(node, ast.Assign)]
        for _ in range(PASSES):
            changed = False
            for node in assignments:
                origins = self.origins(node.value)
                for target in node.targets:
                    if isinstance(target, ast.Name) and not origins <= self.bindings.get(target.id, set()):
                        self.bindings.setdefault(target.id, set()).update(origins)
                        changed = True
            if not changed:
                break

    def origins(self, node) -> set[str]:
        """Every dotted origin ``node`` can have (empty: none the file names)."""
        if isinstance(node, ast.Name):
            return set(self.bindings.get(node.id, {node.id}))
        if isinstance(node, ast.Attribute):
            return {f"{base}.{node.attr}" for base in self.origins(node.value)}
        if isinstance(node, ast.Call):
            function = self.origins(node.func)
            name = _literal(node.args[1]) if len(node.args) > 1 else None
            found = set()
            if "getattr" in function and name is not None:
                found |= {f"{base}.{name}" for base in self.origins(node.args[0])}
            if function & set(DYNAMIC_IMPORTS) and node.args and _literal(node.args[0]) is not None:
                found.add(_literal(node.args[0]))
            return found
        if isinstance(node, ast.Subscript):
            key = _literal(node.slice)
            if key is None:
                return set()
            found = {key} if "sys.modules" in self.origins(node.value) else set()
            if isinstance(node.value, ast.Call) and "vars" in self.origins(node.value.func) and node.value.args:
                found |= {f"{base}.{key}" for base in self.origins(node.value.args[0])}
            if isinstance(node.value, ast.Attribute) and node.value.attr == "__dict__":
                found |= {f"{base}.{key}" for base in self.origins(node.value.value)}
            return found
        return set()


def watched_origin(origins: set[str], watched) -> bool:
    """True when one of ``origins`` is a module of ``watched`` or lies inside one."""
    return any(origin == root or origin.startswith(root + ".") for origin in origins for root in watched)


def unresolvable(tree: ast.AST, names: Names, watched) -> list[tuple[ast.AST, str]]:
    """``(node, form)`` of every form whose target the source does not name (module docstring); ``watched``: the
    modules whose computed ``getattr``/``setattr``/``delattr`` the fence refuses."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = names.origins(node.func)
            for evaluator in sorted(function & set(EVALUATORS)):
                found.append((node, evaluator))
            if function & set(REFLECTION) and (len(node.args) < 2 or _literal(node.args[1]) is None) \
                    and node.args and watched_origin(names.origins(node.args[0]), watched):
                found.append((node, f"{min(function & set(REFLECTION))} with a computed name"))
            if function & set(DYNAMIC_IMPORTS) and (not node.args or _literal(node.args[0]) is None) \
                    and not _own_submodule(node.args[0] if node.args else None):
                found.append((node, f"{min(function & set(DYNAMIC_IMPORTS))} with a computed name"))
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) \
                and "sys.modules" in names.origins(node.value) and _literal(node.slice) is None:
            found.append((node, "a read of sys.modules with a computed name"))
    return found


def _own_submodule(node) -> bool:
    """``f"{__name__}.<anything>"``: a module of the importing package itself."""
    return (isinstance(node, ast.JoinedStr) and len(node.values) >= 2
            and isinstance(node.values[0], ast.FormattedValue) and isinstance(node.values[0].value, ast.Name)
            and node.values[0].value.id == "__name__" and _literal(node.values[1]) is not None
            and node.values[1].value.startswith("."))
