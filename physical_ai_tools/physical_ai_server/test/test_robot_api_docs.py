#!/usr/bin/env python3
"""The Methoden column's data (``robot_api_docs.json``) is complete, German
and RUNNABLE.

``workflow/robot_api.py`` carries, beside each public row, the texts and the
example the editor's „Methoden" column shows (``ApiParam.doc_de``,
``ApiCall.returns_de`` / ``doc_de_java`` / ``example`` / ``example_var``) and
the two types a text program meets (``TYPE_DOCS``). Every fence here is about
that column never telling a student something the robot does not do:

- every parameter of every public row is explained in German, without a
  Python-ism a Java student cannot read (``None``, ``True``, ``[x, y, z]``,
  ``snake_case`` names);
- a value row says what comes back, a statement does not;
- a row whose own ``doc_de`` names Python carries a Java sentence
  (``doc_de_java``) and only such a row does;
- every example passes the robot's OWN validator (``code_rpc._validate_call``,
  the trailing defaults appended, a variable argument standing as handle 0),
  every Python example parses (the Java ones are compiled by
  ``robotis_ai_setup/tests/test_robot_api_examples_java.py``);
- the new fields are JSON-only: the five older artifacts render the same bytes
  whether the fields are filled or empty, and ``robot_api.json`` (in the entry
  bundle) carries none of them.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
import json
import re
from pathlib import Path

from physical_ai_server.workflow import code_rpc
from physical_ai_server.workflow import robot_api


_REPO = Path(__file__).resolve().parents[3]
_PUBLIC = robot_api.ROBOT_API + robot_api.CODE_ONLY_METHODS
_DOCS = json.loads(robot_api.export_docs_json())

# What a Java student cannot read in a sentence about Python: the three
# Python constants, a Python list literal of a point, a snake_case name.
_PYTHON_ISM = re.compile(
    r'\b(?:None|True|False)\b|\[x, y, z\]|\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b')
# A `code` span is a name, not prose (the plan's „backtick spans stripped").
_BACKTICK_SPAN = re.compile(r'`[^`]*`')

# The rows whose doc_de names Python — found by running _PYTHON_ISM over the
# table; the list pins it, so a new row that names Python must bring a Java
# sentence (or reword) consciously.
_JAVA_DOC_ROWS = frozenset({
    'move_to', 'pin', 'ziel', 'wait_until_seen', 'wait_until_held', 'find',
    'object_position',
})

# What a Blockly student cannot read in a block tooltip beyond the Python-isms:
# the parameter names of the text API, which are English words.
_PARAM_WORD = re.compile(r'\b(?:timeout|speed|level|seconds|freq|message|target|obj)\b')


def _load_gdl():
    path = _REPO / '.github' / 'scripts' / 'german_detail_lint.py'
    spec = importlib.util.spec_from_file_location('gdl', path)
    gdl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gdl)
    return gdl


_GDL = _load_gdl()


def _is_german(s: str) -> bool:
    """The shipped predicate (test_robot_api._is_german), backtick spans
    stripped: a German marker AND no transliteration."""
    text = _BACKTICK_SPAN.sub('', s)
    return bool(_GDL.GERMAN_CHARS.search(text) or _GDL.GERMAN_WORDS.search(text)) \
        and not _GDL.TRANSLITERATIONS.search(text)


def _has_python_ism(s: str) -> bool:
    return bool(_PYTHON_ISM.search(s))


def _example_args(call: robot_api.ApiCall) -> list:
    """The example as the wire would carry it: a nested call as the handle it
    returns (0), the defaults the stub appends after the given positionals."""
    args = [0 if isinstance(a, robot_api.ExampleCall) else a for a in call.example]
    args += [p.default for p in call.params[len(call.example):]]
    return args


# ── the texts ─────────────────────────────────────────────────────────────

def test_the_public_rows_are_the_34_of_the_column():
    assert len(_PUBLIC) == 34
    assert [m['name'] for m in _DOCS['methods']] == [c.name for c in _PUBLIC]


def test_every_param_is_explained_in_german_without_a_python_ism():
    for call in _PUBLIC:
        for p in call.params:
            assert p.doc_de.strip(), (call.name, p.name)
            assert _is_german(p.doc_de), (call.name, p.name, p.doc_de)
            assert not _has_python_ism(p.doc_de), (call.name, p.name, p.doc_de)


def test_a_value_row_says_what_comes_back_and_a_statement_does_not():
    for call in _PUBLIC:
        if call.table == 'value':
            assert _is_german(call.returns_de), (call.name, call.returns_de)
            assert not _has_python_ism(call.returns_de), (call.name, call.returns_de)
        else:
            assert call.returns_de == '', call.name


def test_a_java_sentence_exactly_where_doc_de_names_python():
    named_python = {c.name for c in _PUBLIC if _has_python_ism(c.doc_de)}
    assert named_python == _JAVA_DOC_ROWS
    for call in _PUBLIC:
        if call.name in _JAVA_DOC_ROWS:
            assert _is_german(call.doc_de_java), (call.name, call.doc_de_java)
            assert not _has_python_ism(call.doc_de_java), (call.name, call.doc_de_java)
        else:
            assert call.doc_de_java == '', call.name


def test_the_python_ism_fence_bites():
    assert _has_python_ism('sonst None.')
    assert _has_python_ism('False, wenn …')
    assert _has_python_ism('ein Punkt [x, y, z] in Metern')
    assert _has_python_ism('für move_to und drop_at')
    assert not _has_python_ism('ein Punkt (x, y, z) in Metern')
    assert not _has_python_ism('false, wenn es nach timeout Sekunden nicht da ist')
    assert not _has_python_ism('für moveTo und dropAt')


def test_internal_rows_carry_no_column_data():
    for call in robot_api.INTERNAL_METHODS:
        assert (call.returns_de, call.doc_de_java, call.example, call.example_var) \
            == ('', '', (), ''), call.name
        assert all(p.doc_de == '' for p in call.params), call.name


# ── the examples ──────────────────────────────────────────────────────────

def test_every_example_has_the_right_number_of_arguments():
    for call in _PUBLIC:
        required = sum(1 for p in call.params if p.required)
        assert required <= len(call.example) <= len(call.params), call.name


def test_every_example_passes_the_robots_own_validator():
    for call in _PUBLIC:
        assert code_rpc._validate_call(call, _example_args(call)) is None, (
            call.name, _example_args(call))


def test_the_validator_check_bites():
    move_to = robot_api.ROBOT_API_BY_NAME['move_to']
    bad = dataclasses.replace(move_to, example=('Ablage!',))
    assert code_rpc._validate_call(bad, _example_args(bad)) is not None
    tone = robot_api.ROBOT_API_BY_NAME['tone']
    bad = dataclasses.replace(tone, example=(40.0, 0.5))
    assert code_rpc._validate_call(bad, _example_args(bad)) is not None


def test_example_var_exactly_on_value_rows_and_an_identifier():
    for call in _PUBLIC:
        if call.table == 'value':
            assert call.example_var and call.example_var.isidentifier(), call.name
        else:
            assert call.example_var == '', call.name


def test_every_python_example_parses_and_every_java_example_is_one_statement():
    for m in _DOCS['methods']:
        ast.parse(m['example_py'])
        assert '\n' not in m['example_py'] and '\n' not in m['example_java'], m['name']
        assert m['example_java'].endswith(';'), m['name']
        assert m['example_py'].startswith(
            f"{m['example']['var']} = robot." if m['example']['var'] else 'robot.'), m['name']


def test_the_example_lines_are_spelled_by_param_kind():
    by = {m['name']: m for m in _DOCS['methods']}
    assert by['tone']['example_py'] == 'robot.tone(440.0, 0.5)'
    assert by['tone']['example']['args'] == [440.0, 0.5]
    assert by['wait']['example_java'] == 'Robot.waitSeconds(1.5);'
    assert by['find']['example_java'] == 'Robot.Greifziel ziel = Robot.find("wuerfel");'
    assert by['object_position']['example']['args'] == [{'call': 'find', 'args': ['wuerfel']}]
    assert by['object_position']['example_py'] == \
        'position = robot.object_position(robot.find("wuerfel"))'
    assert by['object_position']['example_java'] == \
        'double[] position = Robot.objectPosition(Robot.find("wuerfel"));'
    assert by['move_above']['example_py'] == 'robot.move_above(robot.find("wuerfel"))'
    assert by['move_above']['example_java'] == 'Robot.moveAbove(Robot.find("wuerfel"));'
    assert by['pin']['example_java'] == 'Robot.pin("Ablage", 0.2, 0.0, 0.0);'
    assert by['pin']['example_py'] == 'robot.pin("Ablage", 0.2, 0.0, 0.0)'
    assert by['zeige']['example_py'] == 'robot.zeige("Anzahl", 3)'
    assert by['is_holding']['example'] == {'args': [], 'var': 'gehalten'}
    assert by['home']['example'] == {'args': [], 'var': None}


def test_pin_z_says_the_table_height_wins_where_one_is_known():
    # handlers/destinations.py::destination_pin stamps `plane_tracked`, and
    # motion.resolve_destination_z then answers table_z_at(x, y) whenever a
    # table height is known: on every calibrated rig and always in the
    # simulator (z_table 0). The text and the example must not promise a
    # height above the table the robot never uses (verification round 1, F4).
    by = {m['name']: m for m in _DOCS['methods']}
    z = [p for p in by['pin']['params'] if p['name'] == 'z'][0]
    assert z['doc_de'] == ('Höhe in Metern. Auf dem vermessenen Tisch und im Simulator nimmt '
                           'der Roboter stattdessen die Tischhöhe an dieser Stelle.')
    assert by['pin']['example']['args'][3] == 0.0


# ── the signatures ────────────────────────────────────────────────────────

def test_signatures_are_one_python_and_every_java_overload():
    by = {m['name']: m for m in _DOCS['methods']}
    for call in _PUBLIC:
        m = by[call.name]
        assert len(m['signatures_java']) == len(robot_api._java_overload_specs(call))
        assert m['signature_py'].startswith(f'robot.{call.name}(')
        for sig in m['signatures_java']:
            assert f' Robot.{call.java_name}(' in sig, sig
            # The nested class is spelled as a student writes it outside Robot.
            assert not re.search(r'(?<![.\w])Greifziel\b', sig), sig
    assert by['replay']['signature_py'] == 'robot.replay(name, speed=1.0)'
    assert by['replay']['signatures_java'] == [
        'void Robot.replay(String name, double speed)', 'void Robot.replay(String name)']
    assert by['find']['signatures_java'][0] == 'Robot.Greifziel Robot.find(String obj)'


def test_the_overload_specs_are_what_the_stub_renders():
    java = robot_api.render_java_robot()
    for call in _PUBLIC:
        for spec in robot_api._java_overload_specs(call):
            params = ', '.join(f'{t} {n}' for t, n in spec.params)
            assert f'public static {spec.ret_type} {call.java_name}({params}) {{' in java, (
                call.name, params)


# ── the types ─────────────────────────────────────────────────────────────

def test_the_two_types_are_documented_in_german_with_a_parsing_example():
    assert [t['name'] for t in _DOCS['types']] == ['Greifziel', 'Greifobjekt']
    for t in robot_api.TYPE_DOCS:
        assert _is_german(t.doc_de), t.name
        ast.parse(t.example_py)
        assert t.example_java.rstrip().endswith((';', '}')), t.name
    greifobjekt = next(t for t in robot_api.TYPE_DOCS if t.name == 'Greifobjekt')
    # M3: the Java starter imports only edubotics.Robot.
    assert 'new edubotics.Greifobjekt(' in greifobjekt.example_java


# ── JSON-only ─────────────────────────────────────────────────────────────

def _strip(call: robot_api.ApiCall) -> robot_api.ApiCall:
    return dataclasses.replace(
        call, returns_de='', doc_de_java='', example=(), example_var='',
        params=tuple(dataclasses.replace(p, doc_de='') for p in call.params))


def test_the_older_five_artifacts_do_not_read_the_column_data(monkeypatch):
    before = robot_api.render_all()
    monkeypatch.setattr(robot_api, 'ROBOT_API', tuple(_strip(c) for c in robot_api.ROBOT_API))
    monkeypatch.setattr(robot_api, 'CODE_ONLY_METHODS',
                        tuple(_strip(c) for c in robot_api.CODE_ONLY_METHODS))
    after = robot_api.render_all()
    docs = robot_api.GENERATED_PATHS['docs_json']
    for rel in before:
        if rel != docs:
            assert after[rel] == before[rel], rel
    assert after[docs] != before[docs]


def test_robot_api_json_carries_no_column_key():
    doc = json.loads(robot_api.export_json())
    for m in doc['methods'] + doc['internal']:
        # The block tooltip (doc_de_block) rides robot_api.json, because the
        # blocks read it from there — exactly on the rows that HAVE a block.
        block = {'doc_de_block'} if m['block_type'] is not None else set()
        assert set(m) == {'name', 'java_name', 'block_type', 'table', 'budget', 'returns',
                          'doc_de', 'params'} | block, m['name']
        for p in m['params']:
            assert 'doc_de' not in p and 'java_name' not in p, (m['name'], p['name'])
    assert 'types' not in doc
    assert 'export_docs_json' not in robot_api.export_json()


def test_the_docs_json_names_its_generator():
    # The marker the entry-bundle grep of the build looks for (spec §10.1):
    # it must sit in exactly one lazy chunk, never in the entry.
    assert _DOCS['generated_by'] == \
        'physical_ai_server/workflow/robot_api.py::export_docs_json'


# ── the block side of the contract (area B) ───────────────────────────────

def test_every_param_exports_its_arg_key():
    # pythonCodeGen.js reads the block input/field named arg_key.upper() (F8);
    # the key is the one the handler reads (test_robot_api), never the
    # student-facing parameter name: move_to/drop_at take `destination`.
    doc = json.loads(robot_api.export_json())
    for m in doc['methods'] + doc['internal']:
        row = {c.name: c for c in _PUBLIC + robot_api.INTERNAL_METHODS}[m['name']]
        assert [p['arg_key'] for p in m['params']] == [p.arg_key for p in row.params], m['name']
    by = {m['name']: m for m in doc['methods']}
    assert by['move_to']['params'][0]['arg_key'] == 'destination'
    assert by['drop_at']['params'][0]['arg_key'] == 'destination'
    assert by['pickup']['params'][0]['arg_key'] == 'target'
    assert by['grasp']['params'][0]['arg_key'] == 'object_type'


def test_every_block_row_has_a_german_block_doc_without_python_spelling():
    for call in robot_api.ROBOT_API:
        text = call.doc_de_block
        assert text.strip(), call.name
        assert _is_german(text), (call.name, text)
        assert not _has_python_ism(text), (call.name, text)
        assert not _PARAM_WORD.search(text), (call.name, text)
    # The code-only and internal rows have no block, hence no block text.
    for call in robot_api.CODE_ONLY_METHODS + robot_api.INTERNAL_METHODS:
        assert call.doc_de_block == '', call.name
    doc = json.loads(robot_api.export_json())
    by = {m['name']: m for m in doc['methods']}
    for call in robot_api.ROBOT_API:
        assert by[call.name]['doc_de_block'] == call.doc_de_block, call.name
    assert 'doc_de_block' not in by['zeige']


def test_the_block_doc_fence_bites():
    assert _PARAM_WORD.search('falsch, wenn timeout abläuft')
    assert _PARAM_WORD.search('level ist info')
    assert not _PARAM_WORD.search('Wartet so viele Sekunden (höchstens 300).')


def test_the_block_doc_is_json_only_for_the_stubs(monkeypatch):
    # The stubs never render the block text (no runner image change for a
    # tooltip edit); only robot_api.json carries it.
    before = robot_api.render_all()
    monkeypatch.setattr(robot_api, 'ROBOT_API', tuple(
        dataclasses.replace(c, doc_de_block='') for c in robot_api.ROBOT_API))
    after = robot_api.render_all()
    changed = {rel for rel in before if after[rel] != before[rel]}
    assert changed == {robot_api.GENERATED_PATHS['json']}


def test_pin_doc_names_a_table_point():
    # F16: a pinned destination is plane-tracked (handlers/destinations.py::
    # destination_pin), so its z is used only where no table height is known.
    pin = robot_api.ROBOT_API_BY_NAME['pin']
    for text in (pin.doc_de, pin.doc_de_java):
        assert text.startswith('Merkt den Tischpunkt (x, y) in Metern'), text
        assert 'z gilt nur, wenn der Tisch nicht vermessen ist (im Simulator nie).' in text
    assert 'Tischpunkt' in pin.doc_de_block
    assert 'Die Höhe gilt nur, wenn der Tisch nicht vermessen ist' in pin.doc_de_block


def test_the_area_b_row_texts():
    by = robot_api.ROBOT_API_BY_NAME
    # Q3: a table Ziel is approached from above, release height.
    for text in (by['move_to'].doc_de, by['move_to'].doc_de_java):
        assert text.startswith('Fährt zum Ziel: ein Punkt '), text
        assert text.endswith('; bei einem Ziel auf dem Tisch hält der Greifer darüber an '
                             '(Ablagehöhe).'), text
    assert 'hält er darüber an (Ablagehöhe)' in by['move_to'].doc_de_block
    # Q8: the grasp waits and says what that means for the program.
    for text in (by['grasp'].doc_de, by['grasp'].doc_de_block):
        assert 'bis eines still im Greifbereich liegt — so lange geht das Programm hier nicht weiter; ' \
               'Stopp beendet das Warten' in text, text
        assert 'Simulator' in text, text
    # Q10: an open gripper never holds.
    for name in ('is_holding', 'wait_until_held'):
        for text in (by[name].doc_de, by[name].doc_de_block):
            assert text.endswith('Ein offener Greifer hält nie etwas.'), (name, text)
    assert by['wait_until_held'].doc_de_java.endswith('Ein offener Greifer hält nie etwas.')
    # Q9: the place/pick targets name a Ziel, never a Position.
    assert by['pickup'].params[0].doc_de.startswith(
        'Wo: der Name eines Ziels aus deiner Sammlung (keine Position) – ')
    assert by['drop_at'].params[0].doc_de.startswith(
        'Wo abgelegt wird: der Name eines Ziels aus deiner Sammlung (keine Position) – ')
    for name in ('pickup', 'drop_at'):
        assert 'Eine Position lehnt der Block ab.' in by[name].doc_de_block
    # Q12: „aktuelle Position" stores a point, a Ziel.
    assert by['pin_current'].doc_de == (
        'Merkt die Stelle, an der der Greifer gerade steht, als Ziel (nur den Punkt, '
        'nicht die Armstellung).')
    # F9a: the wait block answers falsch with a warning; it never aborts.
    seen = by['wait_until_seen'].doc_de_block
    assert 'falsch mit einer Warnung im Protokoll' in seen and 'läuft danach weiter' in seen
    assert 'bricht' not in seen


# ── N9 / F20: an example the student inserts runs as it stands ───────────

def test_insertable_examples_need_no_variable():
    # „Einfügen" writes the example line into the student's program: a name it
    # reads that the program does not define is a NameError / a javac error
    # (the audit's N9: five grasp-step examples used an undefined `ziel`). The
    # only name an example may READ is the robot module; a value row's example
    # assigns its own variable. Java is compiled with no variable in scope by
    # robotis_ai_setup/tests/test_robot_api_examples_java.py.
    for m in _DOCS['methods']:
        tree = ast.parse(m['example_py'])
        read = {n.id for n in ast.walk(tree)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        assert read <= {'robot'}, (m['name'], m['example_py'], read)
        assert not any(isinstance(a, dict) and 'ref' in a for a in m['example']['args']), \
            m['name']
    assert not hasattr(robot_api, 'ExampleRef')


def test_a_nested_example_call_returns_what_its_parameter_takes():
    nested = 0
    for call in _PUBLIC:
        for p, a in zip(call.params, call.example):
            if isinstance(a, robot_api.ExampleCall):
                nested += 1
                row = robot_api.ROBOT_API_BY_NAME[a.name]
                assert row.returns == p.kind, (call.name, a.name)
                # The nested call's own arguments pass the robot's validator.
                full = list(a.args) + [q.default for q in row.params[len(a.args):]]
                assert code_rpc._validate_call(row, full) is None, (call.name, full)
    assert nested == 5      # move_above, descend_to, close_on_object, mark_done, object_position


def test_type_docs_greifziel_example_calls_mark_done():
    # F20: the example is one pass of the grasp steps; without mark_done a
    # student who wraps it in `while robot.sees("wuerfel"):` grasps the same
    # cube until the cap. The Q7 smoke runs that loop in the simulator.
    greifziel = next(t for t in robot_api.TYPE_DOCS if t.name == 'Greifziel')
    tree = ast.parse(greifziel.example_py)
    assert not any(isinstance(n, (ast.While, ast.For)) for n in ast.walk(tree))
    find, branch = tree.body
    assert isinstance(find, ast.Assign) and find.targets[0].id == 'ziel'
    assert isinstance(branch, ast.If)
    calls = [st.value.func.attr for st in branch.body]
    assert calls == ['move_above', 'descend_to', 'close_on_object', 'lift', 'mark_done']
    assert ast.unparse(branch.body[-1]) == 'robot.mark_done(ziel)'
    assert greifziel.example_java.splitlines()[-2].strip() == 'Robot.markDone(ziel);'
