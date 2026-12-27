# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the bench says of the arm, in its source and on the screen, against the list of ``fixtures/native_bench_state_sentences.json`` (spec B, B17)."""

from __future__ import annotations

import ast
import functools
import inspect
import json
import os
import re

import native_bench_arms  # noqa: F401 - it puts the packages on the path
from edubotics_armlink import client, link
from edubotics_boardproto import texts_de
from lib import driver_ast, pair

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "native_bench_state_sentences.json")
# A word of the arm's state. An item's name (``limp-claw``), a condition's (``limp: shape 1``) and a record's field are none.
STATE = re.compile(r"(?<!-)(?<!kernel_state: )\blimp\b(?![-:])|energised|under power|have torque|(has|have|no) torque\b|torque has\b|torque(?!_mask)[^.]{0,25}\b(is|was|are|stays|reads?|comes|goes|on|off)\b|"
                   r"\bstands? (still|where|at)\b|\bstill (on|hold|stand)|\bholds? (where|on|it)\b|\bfallen\b|\bat rest\b|to rest\b|may still be|"
                   r"nothing holds|joints? (is|are) (free|loose|soft)|motors? (is|are)|safe to touch", re.IGNORECASE)
GERMAN = re.compile(r"\b(hält|gehalten|Stellung|weich|schlaff|unter Strom|Drehmoment|losgelassen|kraftlos|stromlos)\b", re.IGNORECASE)
CHARS_OF_A_FIELD = 200          # characters that one {} of a listed sentence may stand for


def sentences(source, *words):
    """Every text in ``source`` that speaks of the arm's state (in ``words``, English without them), its fields as {}, blanks as one; docstrings are not
    said to anybody."""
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
        if " " in text and any(pattern.search(text) for pattern in words or (STATE,)):
            out.add(text)
    return out


DRIVER = "feetech_arm_node.py"


def of_the_driver():
    """The same of what the bench runs of today's driver (``lib/driver_ast.py``): its refusals come on the bench's screen as they are, in German."""
    with open(driver_ast.reference_paths.abspath(driver_ast.reference_paths.PATHS["DRIVER_NODE"]), encoding="utf-8") as fh:
        source = fh.read()
    taken, out = {*driver_ast.CONSTANTS, *driver_ast.FUNCTIONS, *driver_ast.METHODS}, set()
    for node in ast.walk(ast.parse(source)):
        names = {node.name} if isinstance(node, ast.FunctionDef) else {t.id for t in node.targets if isinstance(t, ast.Name)} if isinstance(node, ast.Assign) else ()
        if taken.intersection(names):
            out |= {text for text in sentences(ast.get_source_segment(source, node, padded=False), STATE, GERMAN) if not text.startswith("[WARN] EDUBOTICS_")}
    return out


TEXTS = "texts_de.py"


def of_the_leader():
    """{key: the sentence as the bench prints it (``pair.said_of_the_leader``), its fields as {}} of every reason the arm link has to refuse the leader: its
    codes, and the keys with which ``link.py::_leader_params`` says more than the one code ``leader_fingerprint``. What ``_refusal_params`` says is of
    the follower, and ``said_of_the_leader`` lets none of it through."""
    keys = [key for key in texts_de.keys() if key.startswith("leader_")]
    keys += re.findall(r'"sentence": "(\w+)"', inspect.getsource(link.ArmLink._leader_params))                                          # noqa: SLF001
    out = {}
    for key in dict.fromkeys(keys):
        text = texts_de.EXTRA_KEYS.get(key)
        text = text if text is not None else texts_de._SENTENCES[key]                 # noqa: SLF001 - with its fields still open
        if callable(text):
            text = text(**dict.fromkeys(inspect.signature(text).parameters, "{}"))
        out[key] = pair.said_of_the_leader(client.Result(False, "leader_fingerprint", 0, text)).strip(" ()")
    return out


def listed():
    with open(FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


def plain(text):
    """Without the items' names (``idle-torque-off``), blanks as one."""
    return " ".join(re.sub(r"\b\w+(?:-\w+){2,}\b", " ", text).split())


@functools.cache
def patterns():
    return [re.compile((".{0,%d}?" % CHARS_OF_A_FIELD).join(re.escape(part) for part in re.split(r"\{\w*\}", plain(one["says"])))) for one in listed()]


def unlisted(said):
    """The places of what stood on a screen that speak of the arm's state and are in no listed sentence: put together while the program ran, or
    said by a part that is not the bench's."""
    whole = plain(re.sub(r"<<[^>]*>>", " ", said))              # a test's own marks
    places = [m.span() for pattern in (STATE, GERMAN) for m in pattern.finditer(whole)]
    if places:
        covered = [m.span() for p in patterns() for m in p.finditer(whole)]
        places = [(a, b) for a, b in places if not any(start <= a < end for start, end in covered)]
    return sorted({whole[max(0, a - 60):b + 60] for a, b in places})
