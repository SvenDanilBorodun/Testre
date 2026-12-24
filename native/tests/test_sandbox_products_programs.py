# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every program the product itself hands to a student runs in the sandbox as in today's container: the two starter files,
each example of „Methoden" in both languages, and the fault matrix of the code smoke, whose sentences are the container's
(``.github/scripts/code_e2e_smoke.py``). On Windows in the real container; elsewhere behind the stand-in."""

from __future__ import annotations

import ast
import contextlib
import json
from pathlib import Path
import re
import sys
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402
from sandbox_rig import WINDOWS  # noqa: E402
from test_sandbox_server import rig, tier  # noqa: E402,F401  (fixtures)

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "physical_ai_tools" / "physical_ai_manager" / "src" / "components" / "Workshop" / "code"
SMOKE = REPO / ".github" / "scripts" / "code_e2e_smoke.py"
needs_java = pytest.mark.skipif(not WINDOWS and sandbox_rig.java_home() is None, reason="no JDK 21 on this machine")
ENTRY = {"python": "main.py", "java": "Main.java"}
# What a robot answers, by what the table says a call returns (``robot_api_docs.json``).
RETURNS = {"none": None, "name": "Ablage", "bool": True, "int": 3, "ziel": {"h": 7}, "point": [0.1, 0.2, 0.05]}


def _starters() -> dict:
    text = (CODE / "codeProject.js").read_text(encoding="utf-8")
    found = {}
    for language, entry in ENTRY.items():
        body = re.search(rf"'{re.escape(entry)}': \[(.*?)\]\.join", text, re.S).group(1)
        found[language] = "\n".join(line.replace("\\'", "'") for line in re.findall(r"^\s*'(.*)',$", body, re.M))
    return found


def _examples(language: str):
    """``(name, program)``: as an example stands when it is inserted into the starter's place."""
    docs = json.loads((CODE / "robot_api_docs.json").read_text(encoding="utf-8"))
    for entry in (*docs["methods"], *docs["types"]):
        example = entry["example_py" if language == "python" else "example_java"]
        yield entry["name"], (f"import robot\n\n{example}\n" if language == "python" else
                              "import edubotics.*;\nimport java.util.*;\n\npublic class Main {\n"
                              f"    public static void main(String[] args) {{\n{example}\n    }}\n}}\n")


def _run_all(rig, language: str) -> None:  # noqa: F811
    docs = json.loads((CODE / "robot_api_docs.json").read_text(encoding="utf-8"))
    methods = {method["name"]: method["returns"] for method in docs["methods"]}
    answers = {name: lambda *_, _answer=RETURNS[returns]: _answer for name, returns in methods.items()}
    wrong = {}
    programs = [("the starter file", _starters()[language]), *_examples(language)]
    for name, text in programs:
        program = rig.run({ENTRY[language]: text}, language, answers=answers)
        if program.end != {"ev": "exited", "code": 0} or (name in methods and name not in [method for method, _ in program.calls]):
            wrong[name] = program.story()
    assert len(programs) == 36 and wrong == {}, "one starter, 33 calls, 2 types"


@pytest.mark.depsfree
def test_every_example_of_the_product_runs_in_python(rig):  # noqa: F811
    _run_all(rig, "python")


@pytest.mark.stack
@needs_java
def test_every_example_of_the_product_runs_in_java(rig):  # noqa: F811
    _run_all(rig, "java")


def _faults(language: str) -> dict:
    """The smoke's own rows, read and not imported: it brings today's container along. Not the one that needs a robot with an
    object before it."""
    from physical_ai_server.workflow import robot_api
    known = {"robot_api": robot_api, "rig_mod": types.SimpleNamespace(cube=lambda *_: None)}
    for node in ast.parse(SMOKE.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) or isinstance(node, ast.FunctionDef) and node.name == "_java_main":
            with contextlib.suppress(NameError):               # what is no row may need the smoke's own modules
                exec(compile(ast.Module([node], []), str(SMOKE), "exec"), known)      # noqa: S102 - our own file
    return {name: row for name, row in known["MATRIX"].items() if row[0] == language and len(row) == 6}


def _read_all(tier, language: str, count: int) -> None:  # noqa: F811
    wrong, rows, context = {}, _faults(language), tier.context

    def with_the_object_types(*how):
        made = context(*how)
        made.object_catalog = types.SimpleNamespace(labels=lambda: [("wuerfel", "Würfel")])
        return made
    docs = json.loads((CODE / "robot_api_docs.json").read_text(encoding="utf-8"))
    find = next(method["block_type"] for method in docs["methods"] if method["name"] == "find")
    tier.server.handlers = {**tier.server.handlers, find: lambda *_: None}         # a camera that sees nothing
    for name, (_, files, _phase, fault, technical, lines) in rows.items():
        tier.context = with_the_object_types if "Meintest du \"wuerfel" in (fault or "") else context
        log, said = tier.run(files, language)
        if said != fault or not set(lines) <= set(log) or technical and not any(
                line.startswith("[TECHNIK] ") and technical in line for line in log):
            wrong[name] = (said, fault, log[-4:])
    assert len(rows) == count and wrong == {}


@pytest.mark.stack
def test_every_fault_reads_as_in_todays_container_in_python(tier):  # noqa: F811
    _read_all(tier, "python", 17)


@pytest.mark.stack
@needs_java
def test_every_fault_reads_as_in_todays_container_in_java(tier):  # noqa: F811
    _read_all(tier, "java", 31)
