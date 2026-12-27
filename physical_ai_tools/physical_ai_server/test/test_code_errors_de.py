#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The German diagnosis table (§3.6): every sentence German by the shipped
predicate, none carrying a raw tool message, none with a {exc_message} slot."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import traceback
import types

import pytest

from physical_ai_server.workflow import code_errors_de as ce
from physical_ai_server.workflow.code_program import CodeProgram
from physical_ai_server.workflow.handlers.motion import WorkflowError

_REPO = Path(__file__).resolve().parents[3]


def _gdl():
    spec = importlib.util.spec_from_file_location(
        'gdl', _REPO / '.github' / 'scripts' / 'german_detail_lint.py')
    gdl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gdl)
    return gdl


def _is_german(gdl, s: str) -> bool:
    # The precedent predicate (tests/test_feetech_bus.py, test_code_rpc.py):
    # a German marker present AND no transliteration digraph. There is no
    # is_german function in the script (P30); this is the composition.
    return bool(gdl.GERMAN_CHARS.search(s) or gdl.GERMAN_WORDS.search(s)) \
        and not gdl.TRANSLITERATIONS.search(s)


def test_every_static_sentence_is_german_and_carries_no_raw_message():
    gdl = _gdl()
    assert ce.SENTENCES, 'the table is empty'
    for kind, template in ce.SENTENCES.items():
        assert _is_german(gdl, template), (kind, template)
        assert '{exc_message}' not in template, kind
        # Never a leaked English tool fragment — the raw line rides [TECHNIK].
        assert 'Traceback' not in template and 'Error:' not in template, kind


def test_the_built_kinds_are_german_too():
    gdl = _gdl()
    # robot_method with and without a suggestion.
    with_sug = ce.sentence('robot_method', file='main.py', line=5, name='hom',
                           suggestion='home')
    no_sug = ce.sentence('robot_method', file='main.py', line=5, name='xyzzy')
    assert 'Meintest du robot.home?' in with_sug
    assert 'Meintest du' not in no_sug
    for s in (with_sug, no_sug):
        assert _is_german(gdl, s)
        assert '{exc_message}' not in s
    # robot relays the (German-by-contract) WorkflowError text verbatim.
    relayed = ce.sentence('robot', file='main.py', line=9,
                          relayed='Objekt nicht gefunden.')
    assert 'Objekt nicht gefunden.' in relayed and relayed.startswith('Zeile 9')
    assert _is_german(gdl, relayed)
    # other names the exception CLASS only (a code identifier), never a message.
    other = ce.sentence('other', file='main.py', line=2, exc_type='ValueError')
    assert 'ValueError' in other and _is_german(gdl, other)


def test_robot_method_suggestion_comes_from_the_api_table():
    # robot.hom → robot.home is the difflib hit the server passes as suggestion.
    from physical_ai_server.workflow import robot_api
    assert robot_api.suggest('hom') == 'home'
    s = ce.sentence('robot_method', file='main.py', line=1, name='hom',
                    suggestion=robot_api.suggest('hom'))
    assert 'robot.home' in s


def test_error_kinds_cover_the_faulting_exits_and_exclude_the_clean_ones():
    assert 'name' in ce.ERROR_KINDS and 'compile' in ce.ERROR_KINDS
    assert 'robot' in ce.ERROR_KINDS and 'other' in ce.ERROR_KINDS
    # killed / runner_down / busy are NOT faults (a clean stop / an unavailable
    # runner is reported without a phase-error diagnosis of the program).
    assert 'killed' not in ce.ERROR_KINDS
    assert 'runner_down' not in ce.ERROR_KINDS
    assert 'busy' not in ce.ERROR_KINDS
    # runner_crashed is the SERVER's verdict on a control connection that ended
    # with no `exited` (fix round 1): a sentence in the table, never a kind the
    # student process may report about itself through __exit.
    assert 'runner_crashed' in ce.SENTENCES
    assert 'runner_crashed' not in ce.ERROR_KINDS


def test_a_call_the_robot_knows_but_the_runner_lacks_names_the_version_gap():
    """Review round 2 (mi8): an OLD runner (no `zeige` in its stub) against a
    NEW server raised AttributeError → kind robot_method, and the difflib
    suggestion WAS the name: „robot.zeige gibt es nicht. Meintest du
    robot.zeige?". When the suggestion is the name itself, the two halves'
    versions differ, and the sentence says so with a next step."""
    from physical_ai_server.workflow import robot_api
    gdl = _gdl()
    for name in robot_api.PYTHON_NAMES:
        assert robot_api.suggest(name) == name, name
    s = ce.sentence('robot_method', file='main.py', line=3, name='zeige',
                    suggestion=robot_api.suggest('zeige'))
    assert 'Meintest du' not in s
    assert s.startswith('Zeile 3 in main.py: robot.zeige ')
    assert 'Programmier-Umgebung' in s and 'neu starten' in s
    assert _is_german(gdl, s) and '{' not in s
    # A real misspelling still gets its suggestion.
    assert 'Meintest du robot.zeige?' in ce.sentence(
        'robot_method', file='main.py', line=3, name='zeigen',
        suggestion=robot_api.suggest('zeigen'))


# ── area C: the Java launcher's reports, read the same way as Python's ─────

def test_a_report_without_a_position_drops_the_position_prefix():
    """F2: `System.exit(3)` (and any fault with no project frame) used to read
    „Zeile 0 in : … (Code 3)". With no file or no line, the sentence starts
    with what the program did."""
    s = ce.sentence('other', exc_type='Code 3')
    assert s == 'Das Programm ist mit einem Fehler abgebrochen (Code 3).'
    assert ce.sentence('other', file='Main.java', line=0, exc_type='Code 1') \
        == 'Das Programm ist mit einem Fehler abgebrochen (Code 1).'
    assert ce.sentence('robot', relayed='Arm kaputt.') == 'Arm kaputt.'
    assert ce.sentence('zero_division', file='', line=4) \
        == 'Division durch 0 ist nicht erlaubt.'
    # With a position nothing changes.
    assert ce.sentence('zero_division', file='Main.java', line=4) \
        == 'Zeile 4 in Main.java: Division durch 0 ist nicht erlaubt.'
    gdl = _gdl()
    for kind in ce.SENTENCES:
        s = ce.sentence(kind, exc_type='X', name='n')
        assert 'Zeile 0' not in s and ' in :' not in s, (kind, s)
        assert _is_german(gdl, s), (kind, s)


_NULL_DE = ('Hier ist kein Wert da (None bzw. null) — wurde die Variable vorher '
            'belegt, und hat find etwas gefunden?')


def test_the_null_sentence_is_chosen_from_the_exception_in_both_languages():
    java = ce.sentence('other', file='Main.java', line=7, exc_type='NullPointerException')
    py = ce.sentence('other', file='main.py', line=2, exc_type='AttributeError', name='None')
    assert java == f'Zeile 7 in Main.java: {_NULL_DE}'
    assert py == f'Zeile 2 in main.py: {_NULL_DE}'
    # Any other AttributeError (a name that is not None) stays the class name.
    other = ce.sentence('other', file='main.py', line=2, exc_type='AttributeError', name='x')
    assert other == 'Zeile 2 in main.py: Das Programm ist mit einem Fehler abgebrochen (AttributeError).'
    assert _is_german(_gdl(), java)


def test_missing_static_main_is_german():
    """m14: the launcher reports a missing or non-static `main` as kind
    `other` with exc_type NoSuchMethodException and no position."""
    s = ce.sentence('other', exc_type='NoSuchMethodException')
    assert s == ('In Main.java fehlt die Methode „public static void main(String[] args)“ — '
                 'ohne sie kann das Programm nicht starten.')
    assert _is_german(_gdl(), s)
    # The student's own reflective NoSuchMethodException has a position: it
    # is an ordinary fault, not the missing entry point.
    assert ce.sentence('other', file='Main.java', line=9, exc_type='NoSuchMethodException') \
        == 'Zeile 9 in Main.java: Das Programm ist mit einem Fehler abgebrochen (NoSuchMethodException).'


# ── M3: a misspelled name in a from-import or a module attribute ──────────

_NAME_IN_MODULE_DE = ('Zeile 1 in main.py: „sqrtt“ gibt es im Modul „math“ nicht — '
                      'ist es anders geschrieben?')


def test_a_dotted_name_is_named_in_its_module():
    """The launcher reports `from math import sqrtt` and `math.sqrtt` as kind
    `name` with `module.attr` (no new wire kind, no new exit key — MA-1); the
    dot chooses the sentence, which names the module."""
    s = ce.sentence('name', file='main.py', line=1, name='math.sqrtt')
    assert s == _NAME_IN_MODULE_DE
    assert _is_german(_gdl(), s)
    assert ce.sentence('name', file='main.py', line=3, name='helfer.nicht_da') == (
        'Zeile 3 in main.py: „nicht_da“ gibt es im Modul „helfer“ nicht — '
        'ist es anders geschrieben?')
    # The module part may itself be dotted.
    assert ce.sentence('name', file='main.py', line=1, name='collections.abc.Nope') == (
        'Zeile 1 in main.py: „Nope“ gibt es im Modul „collections.abc“ nicht — '
        'ist es anders geschrieben?')
    # Without a position the prefix goes, like every positioned sentence.
    assert ce.sentence('name', name='math.sqrtt') == (
        '„sqrtt“ gibt es im Modul „math“ nicht — ist es anders geschrieben?')


def test_an_undotted_name_keeps_the_plain_name_sentence():
    plain = ('Zeile 2 in main.py: „x“ ist unbekannt — wurde es vorher definiert oder '
             'anders geschrieben?')
    assert ce.sentence('name', file='main.py', line=2, name='x') == plain
    # The template asked for directly with an undotted name never reads
    # „im Modul „“" (review-2 mi-3: it would raise on the unpacking otherwise).
    assert ce.sentence('name_in_module', file='main.py', line=2, name='x') == plain
    assert 'im Modul' not in ce.sentence('name_in_module', name='n')
    assert ce.SENTENCES['name_in_module'] == (
        'Zeile {line} in {file}: „{name}“ gibt es im Modul „{module}“ nicht — '
        'ist es anders geschrieben?')


# ── C6: Java's Main.java with a package line, or no class Main ─────────────

def test_a_missing_main_class_has_its_own_sentence():
    """The Java launcher reports a ClassNotFoundException with no position
    when Main.java has a `package` line or no class `Main`; chosen like
    `no_main`, so an old runner gets it too."""
    s = ce.sentence('other', exc_type='ClassNotFoundException')
    assert s == ('In Main.java fehlt die Klasse „Main“ — sie muss genau so heißen, und über '
                 'ihr darf keine „package“-Zeile stehen.')
    assert _is_german(_gdl(), s)
    # The student's own ClassNotFoundException carries its line: an ordinary
    # fault, not the missing entry class.
    assert ce.sentence('other', file='Main.java', line=4, exc_type='ClassNotFoundException') \
        == ('Zeile 4 in Main.java: Das Programm ist mit einem Fehler abgebrochen '
            '(ClassNotFoundException).')


# ── what the interpreter's own line says and its exception class does not ────
_UMLAUT_QUOTES = 'print(„Hallo“)'
MISTAKES = [
    ('zahl = 0\ndef plus():\n    zahl = zahl + 1\nplus()', '„zahl“ hat in dieser Funktion noch keinen Wert — soll es die '
     'Variable von außerhalb sein, gehört „global zahl“ in die erste Zeile der Funktion, oder „nonlocal zahl“, wenn die '
     'Variable zu einer Funktion außen herum gehört.'),
    ('def zähle():\n    n = 0\n    def plus():\n        n = n + 1\n    plus()\nzähle()', '„nonlocal n“, wenn die Variable zu '
     'einer Funktion außen herum gehört.'),
    ('def f(an):\n    if an:\n        größe = 1\n    return größe\nf(False)', '„größe“ hat in dieser Funktion noch keinen Wert'),
    ('print("Anzahl: " + 3)', 'Ein Text und eine Zahl lassen sich nicht mit + verbinden'),
    ('print(3 + " Würfel")', 'Ein Text und eine Zahl lassen sich nicht mit + verbinden'),
    ('n = 2.5\nn += "a"', 'Ein Text und eine Zahl lassen sich nicht mit + verbinden'),
    ('if "3" > 2:\n    pass', 'Ein Text und eine Zahl lassen sich nicht vergleichen'),
    ('if 2 <= "3":\n    pass', 'Ein Text und eine Zahl lassen sich nicht vergleichen'),
    ('for i in 5:\n    pass', 'zum Zählen gibt es range(…)'),
    ('for i in range(3)\n    pass', 'Hier fehlt ein Doppelpunkt'),
    ('x = 1\nif x == 1:\n    pass\nelse if x == 2:\n    pass', '„Sonst wenn“ heißt elif.'),
    ('print((1 + 2)', 'Die Klammer „(“ wird nicht wieder geschlossen.'),
    ('x = [1, 2', 'Die Klammer „[“ wird nicht wieder geschlossen.'),
    ('x = 1)', 'Zur Klammer „)“ gibt es keine öffnende.'),
    ('print("Hallo)', 'das Anführungszeichen am Ende fehlt'),
    ('x = 1\nprint(f"{x})', 'das Anführungszeichen am Ende fehlt'),
    ('x = 3\nif x = 3:\n    pass', 'zwei Gleichheitszeichen'),
    ('print "Hallo"', 'Für print sind Klammern nötig'),
    ('x = [1 2]', 'Hier fehlt vielleicht ein Komma.'),
    (_UMLAUT_QUOTES, 'Das Zeichen „ versteht Python hier nicht. Ein Text steht zwischen geraden Anführungszeichen'),
    ('print(Hallo €)', 'Das Zeichen € versteht Python hier nicht. Ein Text steht zwischen geraden Anführungszeichen'),
    ('x = 3 – 1', 'Das Zeichen – ist für Python kein Minus — das richtige liegt auf der Tastatur: -'),
    ('x = 3 − 1', 'Das Zeichen − ist für Python kein Minus — das richtige liegt auf der Tastatur: -'),
    ('x = 3 × 2', 'Zum Malnehmen nimmt Python den Stern *, nicht ×.'),
    ('x = 3 · 2', 'Zum Malnehmen nimmt Python den Stern *, nicht ·.'),
    ('x = 6 ÷ 2', 'Zum Teilen nimmt Python den Schrägstrich /, nicht ÷.'),
    ('if 3 ≤ 4:\n    pass', 'Das Zeichen ≤ kennt Python nicht — es schreibt <=, >= und !=.'),
    # nothing better is known: the kind's own sentence
    ('len(1, 2)', 'Ein Aufruf hat falsche oder fehlende Angaben'),
    ('"a" + [1]', 'Ein Aufruf hat falsche oder fehlende Angaben'),
    ('x = 1\nx++', 'prüfe Klammern, Doppelpunkte und Anführungszeichen'),
]
_KIND = {'UnboundLocalError': 'name', 'TypeError': 'type', 'SyntaxError': 'syntax'}


@pytest.mark.parametrize('program,said', MISTAKES, ids=[m[0][:24].replace('\n', ' ') for m in MISTAKES])
def test_an_ordinary_mistake_gets_the_sentence_that_is_true_for_it(program, said):
    """Written by THIS interpreter (3.12 as in the image, 3.13 as in the native app), reported as the runner reports it:
    the exception's kind and the last line of its traceback."""
    with pytest.raises((NameError, TypeError, SyntaxError)) as raised:
        exec(compile(program, 'main.py', 'exec'), {})
    kind = _KIND[type(raised.value).__name__]
    detail = traceback.format_exception_only(raised.value)[-1].strip()
    sentence = ce.sentence(kind, file='main.py', line=2, exc_type=type(raised.value).__name__, detail=detail)
    assert sentence.startswith('Zeile 2 in main.py: ') and said in sentence, (detail, sentence)


def test_the_interpreters_words_never_reach_the_sentence():
    """A program can raise anything: only a whole line of CPython's own is read, and only a name or a sign taken from it."""
    for kind, detail in (('type', 'TypeError: can only concatenate str (not "int") to str, sagt mein Programm'),
                         ('syntax', "SyntaxError: '<b>' was never closed"),
                         ('name', "UnboundLocalError: cannot access local variable 'a b' where it is not associated with a value")):
        assert ce.sentence(kind, file='main.py', line=1, name='x', detail=detail) == ce.sentence(
            kind, file='main.py', line=1, name='x')


def test_a_run_that_faults_ends_with_that_sentence_and_keeps_the_interpreters_line():
    log = []
    info = {'kind': 'type', 'file': 'main.py', 'line': 1, 'exc_type': 'TypeError', 'name': '',
            'detail_line': "TypeError: 'int' object is not iterable"}
    with pytest.raises(WorkflowError) as raised:
        CodeProgram._raise_error(None, types.SimpleNamespace(log=log.append), lambda *_a: None, None, info)
    assert 'zum Zählen gibt es range(…)' in str(raised.value)
    assert log == ["[TECHNIK] TypeError: 'int' object is not iterable"]
