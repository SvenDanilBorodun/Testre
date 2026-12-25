# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every sentence the station, the robot tier and the capture process show a student is German with real umlauts (Rule 1; spec C,
C4-08a, C4-09, C4-10).

``german_detail_lint.py`` reads string literals at ``message=``; the station passes its sentences by name, so its rules are
applied to the sentences here, as ``test_managed_training_lockstep.py`` does for the training's.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import re
import string
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
STATION = REPO / "native" / "engine" / "edubotics_station"
CAPTURE_SOURCES = REPO / "native" / "capture" / "edubotics_capture"
sys.path[:0] = [str(STATION.parent), str(CAPTURE_SOURCES.parent)]
from edubotics_capture import texts_de as capture_texts  # noqa: E402
from edubotics_robot import control  # noqa: E402
from edubotics_robot import texts_de as robot_texts_de  # noqa: E402
from edubotics_station import ports, school_proxy, settings, supervisor, texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
spec = importlib.util.spec_from_file_location("german_detail_lint", REPO / ".github" / "scripts" / "german_detail_lint.py")
lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint)


def sentences(module) -> dict:
    found = {}
    for name, value in vars(module).items():
        if name.endswith("_DE") and not name.startswith("_"):
            values = value.values() if isinstance(value, dict) else [value]
            found.update({(name, number): text for number, text in enumerate(values)})
    return found


SENTENCES = {(module.__name__, *key): text for module in (texts_de, ports, school_proxy, settings, robot_texts_de)
             for key, text in sentences(module).items()}
SENTENCES.update({("capture", *key): text for key, text in sentences(capture_texts).items()})
SENTENCES.update({("control", *key): text for key, text in sentences(control).items()})


@pytest.mark.parametrize("key", SENTENCES, ids=lambda key: f"{key[1]}{key[2] or ''}")
def test_a_sentence_is_german_with_real_umlauts(key):
    text = SENTENCES[key]
    assert not lint.TRANSLITERATIONS.search(text), text
    assert not lint.ENGLISH_WORDS.search(re.sub("„[^“]*“", "", text)), text
    assert text == text.strip() and "  " not in text and "--" not in text
    assert text.count("„") == text.count("“"), "quotation marks come in pairs"


def test_most_sentences_are_recognisably_german():
    unmarked = {key[1] for key, text in SENTENCES.items()
                if not lint.GERMAN_CHARS.search(text) and not lint.GERMAN_WORDS.search(text)}
    assert len(SENTENCES) > 100 and 9 * len(unmarked) < len(SENTENCES), unmarked


def test_every_sentence_of_the_capture_process_is_used():
    """Its placeholder is ``{role}`` everywhere but at the end of a preview; what fills it is ``ROLES_DE``."""
    everything = "".join(path.read_text("utf-8") for path in CAPTURE_SOURCES.glob("*.py"))
    for (name, _), text in sentences(capture_texts).items():
        assert len(re.findall(rf"\b{name}\b", everything)) > 1, f"{name} is said nowhere"
        fields = {field for _, field, _, _ in string.Formatter().parse(text) if field}
        assert fields == ({"role"} if "{role}" in text else {"why"} if name == "PREVIEW_ENDED_DE" else set()), name
        for role in capture_texts.ROLES_DE.values():
            assert "{" not in text.format(role=role, why="")


def test_every_sentence_is_used_and_every_placeholder_is_filled():
    code = {path.name: path.read_text("utf-8") for path in STATION.glob("*.py")}
    everything = "".join(code.values())
    for name, value in vars(texts_de).items():
        if not name.endswith("_DE") or name.startswith("_"):
            continue
        uses = len(re.findall(rf"\b{name}\b", everything))
        assert uses > 1, f"{name} is said nowhere"
        fields = {field for text in (value.values() if isinstance(value, dict) else [value])
                  for _, field, _, _ in string.Formatter().parse(text) if field}
        if fields:
            assert re.search(rf"\b{name}(\.get\([^\n]*\)|\[[^\n]*\])?\.format\(|refuse\(texts_de\.{name}\)", everything), f"{name} keeps its {fields}"


@pytest.mark.parametrize("name", ["TIER_NOT_READY_DE", "TIER_KEEPS_ENDING_DE", "NOT_BACK_DE", "STOPPED_DE", "CANCELLED_DE",
                                  "START_FAILED_DE", "NOTHING_RAN_DE", "BROKE_DE", "LOOK_FAILED_DE", "KIT_IN_USE_DE"])
def test_no_sentence_about_an_end_says_what_the_arm_does_then(name):
    """These are read an hour later as well. ``ARM_DE`` says it, and the station takes that back when it is over."""
    assert not [word for word in ("Strom", "weich", "sinkt", "Minuten lang", "stütze") if word in getattr(texts_de, name)]
    assert not re.search(r"\d|zwei|drei|vier|fünf", " ".join(texts_de.ARM_DE.values())), "read late, a number would be wrong"


def test_the_protokoll_s_lines_belong_to_phases_that_exist():
    phases = {supervisor.DOWN, supervisor.LOOKING, supervisor.PREPARING, supervisor.STARTING, supervisor.UP,
              supervisor.STOPPING, supervisor.ENDING, supervisor.WAITING, supervisor.LEAVING, supervisor.GONE}
    assert {phase for pair in texts_de.PHASES_DE for phase in pair} <= phases
    assert all(re.match(r"\[(INFO|WARNUNG|FEHLER)\] ", line) for line in texts_de.PHASES_DE.values())


def test_no_answer_of_the_station_is_a_literal():
    """A sentence typed where it is answered is one nobody checks."""
    tree = ast.parse((STATION / "system_api.py").read_text("utf-8"))
    german = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
              and lint.GERMAN_CHARS.search(node.value) and not node.value.startswith(("The ", "``", "This", "Tele", "The\n"))
              and "\n" not in node.value and node.value != "ZURÜCKSETZEN" and " " in node.value and "„" not in node.value]
    assert german == []


def test_every_sentence_of_the_robot_tier_is_used():
    code = "".join(path.read_text("utf-8") for path in (STATION.parent / "edubotics_robot").rglob("*.py"))
    names = [name for name in vars(robot_texts_de) if name.endswith("_DE")]
    assert len(names) >= 5 and [name for name in names if f"texts_de.{name}" not in code] == []
