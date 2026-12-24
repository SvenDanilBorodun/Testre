# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the bench says of the arm, in its source and on the screen, against the list of ``fixtures/native_bench_state_sentences.json`` (spec B, B17)."""

from __future__ import annotations

import ast
import functools
import json
import os
import re

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "native_bench_state_sentences.json")
# A word of the arm's state. An item's name (``limp-claw``), a condition's (``limp: shape 1``) and a record's field are none.
STATE = re.compile(r"(?<!-)(?<!kernel_state: )\blimp\b(?![-:])|energised|under power|have torque|(has|have|no) torque\b|torque has\b|torque(?!_mask)[^.]{0,25}\b(is|was|are|stays|reads?|comes|goes|on|off)\b|"
                   r"\bstands? (still|where|at)\b|\bstill (on|hold|stand)|\bholds? (where|on|it)\b|\bfallen\b|\bat rest\b|to rest\b|may still be|"
                   r"nothing holds|joints? (is|are) (free|loose|soft)|motors? (is|are)|safe to touch", re.IGNORECASE)
GERMAN = re.compile(r"\b(hält|Stellung|schlaff|unter Strom|Drehmoment|losgelassen|kraftlos|stromlos)\b", re.IGNORECASE)
CHARS_OF_A_FIELD = 200          # characters that one {} of a listed sentence may stand for


def sentences(source):
    """Every text in ``source`` that speaks of the arm's state, its fields as {}, blanks as one; docstrings are not said to anybody."""
    tree, seen, out = ast.parse(source), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr):
            seen.add(id(node.body[0].value))
    for node in ast.walk(tree):
        if id(node) in seen:
            continue
        if isinstance(node, ast.JoinedStr):
            text = "".join(part.value if isinstance(part, ast.Constant) else "{}" for part in node.values)
            seen.update(id(part) for part in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        else:
            continue
        text = " ".join(text.split())
        if " " in text and STATE.search(text):
            out.add(text)
    return out


def listed():
    with open(FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


@functools.cache
def patterns():
    return [re.compile((".{0,%d}?" % CHARS_OF_A_FIELD).join(re.escape(part) for part in re.split(r"\{\w*\}", one["says"]))) for one in listed()]


def unlisted(said):
    """The places of what stood on a screen that speak of the arm's state and are in no listed sentence: put together while the program ran, or
    said by a part that is not the bench's."""
    whole = " ".join(re.sub(r"<<[^>]*>>|\b\w+(?:-\w+){2,}\b", " ", said).split())       # a test's own marks; an item's name (``idle-torque-off``)
    places = [m.span() for pattern in (STATE, GERMAN) for m in pattern.finditer(whole)]
    if places:
        covered = [m.span() for p in patterns() for m in p.finditer(whole)]
        places = [(a, b) for a, b in places if not any(start <= a < end for start, end in covered)]
    return sorted({whole[max(0, a - 60):b + 60] for a, b in places})
