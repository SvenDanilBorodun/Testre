#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Roboter-API table — one row per handler-table key, one source for
three surfaces.

``ROBOT_API`` is a tuple of :class:`ApiCall` rows, one for every key of
``handlers.STATEMENT_HANDLERS`` | ``handlers.VALUE_EVALUATORS`` (a bijection,
fenced by ``test/test_robot_api.py``). Each row names the Python method a
text program calls (``robot.move_to``), its Java spelling (``Robot.moveTo``),
the block type it dispatches to, its positional parameters with the KIND and
RANGE the server validates, what it returns, and a German docstring.

Four things are rendered from it and checked in (six files, byte-equality
fenced by ``test/test_robot_api_generated.py``):

- the Python stub the student process imports
  (``robotis_ai_setup/docker/code_runner/runner/lib/robot.py``),
- the Java client (``Robot.java`` + ``Greifobjekt.java`` + ``RpcClient.java``
  under ``runner/java/edubotics/``),
- the editor's ``robot_api.json`` (autocomplete, hover docs, the caps, and
  for the blocks: every parameter's ``arg_key`` — the block input the
  row-driven preview reads — and every handler row's ``doc_de_block``, the
  block tooltip in Blockly words, which no stub renders),
- the Methoden column's ``robot_api_docs.json`` (``export_docs_json``):
  parameter docs, signatures, return docs, example lines and the two types.
  Its fields (``ApiParam.doc_de``, ``ApiCall.returns_de`` / ``doc_de_java`` /
  ``example`` / ``example_var``, ``TYPE_DOCS``) are read by NO other
  renderer, so the stubs and ``robot_api.json`` do not change with them and
  the runner image does not either.

``INTERNAL_METHODS`` are the calls the stubs make that dispatch to NO handler
(the ``__`` protocol methods and ``register_object``); they sit in the same
shape so the validator reads one table and the ``Greifobjekt`` renderers read
the same ``register_object`` row the server validates against — one wire
shape, one source.

``CODE_ONLY_METHODS`` are PUBLIC calls a text program makes that have no block
and dispatch to no handler (``zeige``: show a value in the Variablen panel).
They render into both stubs and the JSON like a table row, sit OUTSIDE the
handler bijection, and never reach the arm: ``code_rpc`` answers them itself,
through ``ctx.log`` only.

``ApiParam.asset`` tags a parameter whose string argument names a Sammlung
asset (``recording`` / ``place`` / ``place_def`` / ``counter`` / ``object`` /
``variable``). Only the JSON renders it: the editor's scanner, completion,
lint and hover read the tag, never a hand-kept list of method names; the two
stubs are unaffected by it.

Seven Blockly types deliberately have no row: ``edubotics_forever`` /
``edubotics_wait_until`` / ``edubotics_while_visible`` are language constructs
in a text program (``while True``, ``while not …``, ``while robot.sees(…)``),
and the three hats plus ``edubotics_broadcast`` have no meaning without hats —
a text program uses functions.

Every ``arg_key`` is a key the handler actually reads (fenced by an AST scan
of each handler body, helpers included). The three point-takers share the
student-facing name ``target`` but ``move_to``/``drop_at`` read
``args['destination']`` while ``pickup`` reads ``args['target']`` — the rows
say so, the test proves it.

Two rules both stubs carry are spelled here once: :data:`NOT_A_GREIFZIEL_DE`
(the sentence a grasp step raises locally for anything that is not a
Greifziel, a Java ``null`` included) and :func:`type_name_for` (the type name
of a Greifobjekt that names none, rendered into the Python stub from its own
source and spelled in Java, SmokeMain holding the two equal). Two more local
sentences: :data:`NOT_SENDABLE_DE` (both stubs: an argument the encoder cannot
write) and :data:`GREIFZIEL_AS_TARGET_DE` (the Python stub only: a Greifziel
where a Ziel or a point is expected).

The rate budget both ends enforce lives here as :data:`RPC_LIMITS` (the
generated stubs embed the numbers; ``code_rpc.py`` imports them). The project
caps of the code editor live beside it so the JSON carries both.

Nothing here reads the environment; there is no ``EDU…_`` knob in this module
by design (the guard that scans the server package for such names would
demand a compose forward for it).
"""

from __future__ import annotations

import dataclasses
import difflib
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any


# ══════════════════════════════════════════════════════════════════════════
# Limits — one policy, two enforcement points (runner floor + server bucket)
# ══════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class RpcLimits:
    """The call-rate budget and the two frame bounds (§3.2).

    ``MAX_FRAME_BYTES`` bounds every DATA frame (the socket the student uid
    connects to — the hostile surface). ``CONTROL_MAX_FRAME_BYTES`` bounds
    the supervisor's control socket, which is ``0600`` and carries the whole
    project in its ``start`` envelope, so it must fit
    ``MAX_CODE_PROJECT_BYTES`` plus the envelope."""

    MAX_CALLS_PER_S: float = 200.0
    BURST: int = 50
    PERCEPTION_MAX_PER_S: float = 20.0
    PERCEPTION_BURST: int = 5
    MAX_FRAME_BYTES: int = 65536
    CONTROL_MAX_FRAME_BYTES: int = 196608


RPC_LIMITS = RpcLimits()

# The code-project caps (§3.7). Measured on the same
# ``json.dumps(files, ensure_ascii=False)`` encoding the control frame uses,
# so a project's bytes on the wire ARE the bytes the cap counted.
MAX_CODE_FILES = 32
MAX_CODE_FILE_BYTES = 65536
MAX_CODE_PROJECT_BYTES = 131072
# ≤ 80 chars, at most three directories, no `..`, no leading `/`, stems start
# with a letter, `.py` or `.java`.
CODE_PATH_RE = (
    r'^(?:[A-Za-z][A-Za-z0-9_]{0,39}/){0,3}[A-Za-z][A-Za-z0-9_]{0,39}\.(py|java)$'
)

CODE_PROJECT_LIMITS: dict[str, Any] = {
    'MAX_CODE_FILES': MAX_CODE_FILES,
    'MAX_CODE_FILE_BYTES': MAX_CODE_FILE_BYTES,
    'MAX_CODE_PROJECT_BYTES': MAX_CODE_PROJECT_BYTES,
    'CODE_PATH_RE': CODE_PATH_RE,
}


# ══════════════════════════════════════════════════════════════════════════
# The row shape
# ══════════════════════════════════════════════════════════════════════════

# The server validates every argument by KIND (see code_rpc.validate_value):
#   float   finite number, lo ≤ v ≤ hi (lo_open → lo < v); bool refused
#   int     integer, lo ≤ v ≤ hi; bool refused
#   str     text ≤ max_len, no control characters, matching `pattern`
#   text    a JSON scalar shown to the student (str/int/float/bool); a str
#           obeys max_len — what „melde"/„sage"/„zeige" stringify anyway
#   bool    true / false
#   point   [x, y, z], three finite floats each within ±1.0 m
#   target  a `point` OR the name of a pinned destination (`str` rules with
#           the destination alphabet) — what motion._resolve_target accepts
#   ziel    a Greifziel handle (int ≥ 0) the run owns
#   tagids  1..16 ints each in 0..399 (tag36h11's ids below the calibration's 400..586)
#   obj     a catalog type name / Greifobjekt name (`_TYPE_NAME_RE`, ≤ 24)
#   dict    a JSON object with ≤ max_len string keys (protocol payloads)
#   value   any JSON value a student shows („zeige"): nesting and node count
#           bounded (SHOWN_VALUE_MAX_DEPTH / _NODES in code_rpc), the frame
#           bound caps the bytes; rendered like a Blockly [VAR:] value
KINDS = frozenset({
    'float', 'int', 'str', 'text', 'bool', 'point', 'target', 'ziel',
    'tagids', 'obj', 'dict', 'value',
})

# What a string argument names, for the editor (see the module docstring).
ASSET_KINDS = frozenset({
    'recording', 'place', 'place_def', 'counter', 'object', 'variable',
})

# What a row hands back over the wire:
#   none    statement, `r` is null
#   bool / int / point ([x, y, z]) / name (a destination name string)
#   ziel    {"h": <handle>} or null — the stub wraps it as a Greifziel
RETURN_KINDS = frozenset({'none', 'bool', 'int', 'point', 'name', 'ziel'})


class _Required:
    """Sentinel: the parameter has no default (rendered as required)."""

    def __repr__(self) -> str:
        return 'REQUIRED'


REQUIRED = _Required()

# Name alphabets shared with the handlers that enforce them (the same regex
# destinations.py / physical_ai_server.py / the cloud validator use).
DESTINATION_NAME_RE = r'^[A-Za-zÄÖÜäöüß0-9 _\-]{1,40}$'
TRAJECTORY_NAME_RE = r'^[A-Za-zÄÖÜäöüß0-9 _\-]{1,40}$'
# A counter name rides the `[CNT:name=int]` sentinel: no `=`, `[`, `]`.
COUNTER_NAME_RE = r'^[^=\[\]\x00-\x1f]{1,40}$'
TYPE_NAME_RE = r'^[A-Za-z0-9_]{1,24}$'
# A `zeige` name rides the `[VAR:name=json]` sentinel exactly like a counter
# name: no `=`, `[`, `]`, no control character, and — since the React name
# gate (utils/variableName.js) drops a whitespace-only name silently — not
# only whitespace.
SHOWN_NAME_RE = r'^(?=.*\S)[^=\[\]\x00-\x1f\x7f]{1,40}$'
# The rendered [VAR:] payload is cut here, the interpreter's
# _MAX_VAR_PAYLOAD_CHARS (a test pins the two equal; the stubs size their own
# rendering against it).
SHOWN_VALUE_MAX_CHARS = 2000
TOAST_LEVEL_RE = r'^(info|success|warning|error)$'
RUN_TOKEN_RE = r'^[0-9a-f]{32}$'
# Exit-info / paused payloads carry a bounded set of keys.
PAUSED_MAX_LOCALS = 30
EXIT_INFO_MAX_KEYS = 8

# ── Shown values: what the runner renders AND what the robot accepts ──────
# One place for both halves (2026-09-27 review round 2, mi4), so the runner's
# worst case provably fits the server's caps: a mismatch between the two once
# made the server drop a whole `__vars` frame the runner believed delivered,
# and showed none of a breakpoint's 20 variables.
#
# A LIVE value (`__vars`, rendered by the runner's edubotics_debug.safe_render
# without running student code) holds at most LIVE_VALUE_MAX_NODES JSON nodes
# (the `'…'` that ends a cut container included) and LIVE_VALUE_MAX_CHARS
# characters of strings and dict keys, counted exactly as the server counts
# them (code_rpc.shown_values_exceed).
LIVE_VALUE_MAX_NODES = 100
LIVE_VALUE_MAX_CHARS = 1000
# A BREAKPOINT value (`__paused`, rendered on the stopped student thread) is
# JSON text of at most PAUSED_VALUE_MAX_CHARS, else its repr cut to that many
# characters — so it holds at most PAUSED_VALUE_MAX_CHARS // 2 + 1 nodes (a
# node takes at least two characters of JSON: a digit and a separator).
PAUSED_VALUE_MAX_CHARS = 1000
# The server's caps on the values of ONE frame, derived from the two above: a
# frame of PAUSED_MAX_LOCALS values the runner rendered never exceeds them,
# so only a hand-made frame is ever trimmed (code_rpc.fit_shown_values).
SHOWN_FRAME_MAX_NODES = PAUSED_MAX_LOCALS * max(LIVE_VALUE_MAX_NODES,
                                                PAUSED_VALUE_MAX_CHARS // 2 + 1)
SHOWN_FRAME_MAX_CHARS = PAUSED_MAX_LOCALS * max(LIVE_VALUE_MAX_CHARS,
                                                PAUSED_VALUE_MAX_CHARS)
# What stands in for a value there is no room for — on the runner and on the
# server alike, so the name still shows and says why its value does not.
SHOWN_TOO_BIG = '<zu groß>'
# The live values' pace (owner decision R2-O1): the runner sends at most one
# `__vars` per LIVE_VALUES_INTERVAL_S, measured from the previous REPLY; the
# server looks at one per VARS_MIN_INTERVAL_S and answers any other with
# VARS_REPLY_SKIPPED (charged, unrendered). The runner's pace is the slower,
# so an honest runner is never skipped — and when it is, it learns so and
# sends the values again at its next chance.
LIVE_VALUES_INTERVAL_S = 0.5
VARS_MIN_INTERVAL_S = 0.4
VARS_REPLY_SKIPPED = 'skipped'
# `zeige`: the latest value of at most this many names waits to be shown (the
# emit budget is per run); a NEW name past it is dropped, with one German
# warning per run (code_rpc.ZEIGE_TOO_MANY_NAMES_DE).
SHOWN_VAR_NAMES_MAX = 256


@dataclass(frozen=True)
class ExampleCall:
    """An example argument that is a nested robot CALL, not a literal: the
    Greifziel a grasp step takes is ``robot.find("wuerfel")`` itself (N9), so
    an inserted example never names a variable the student's program does
    not have. ``name`` is the nested row's Python name; its ``args`` are
    spelled by THAT row's parameter kinds. The docs json carries it as
    ``{"call": name, "args": [...]}`` (code/methodDocs.js::literalFor renders
    both languages from it); the validator sees the handle the call returns,
    0 (test_robot_api_docs.py)."""

    name: str
    args: tuple = ()


@dataclass(frozen=True)
class ApiParam:
    name: str
    kind: str
    arg_key: str
    lo: float | None = None
    hi: float | None = None
    max_len: int | None = None
    pattern: str | None = None
    nullable: bool = False
    lo_open: bool = False
    default: Any = REQUIRED
    asset: str | None = None
    # The parameter's German explanation for the Methoden column. Read ONLY by
    # export_docs_json (robot_api_docs.json); no stub renders it.
    doc_de: str = ''

    @property
    def required(self) -> bool:
        return self.default is REQUIRED


@dataclass(frozen=True)
class ApiCall:
    name: str
    java_name: str
    block_type: str | None
    table: str                       # 'statement' | 'value' | 'internal' | 'code'
    params: tuple[ApiParam, ...]
    returns: str
    doc_de: str
    budget: str = 'call'             # 'call' | 'perception' (B2)
    # The Methoden column's data (robot_api_docs.json only; the five other
    # artifacts read none of these, so they stay byte-identical):
    returns_de: str = ''             # value rows: what comes back, in German
    doc_de_java: str = ''            # only where doc_de names Python (None, [x, y, z], move_to …)
    example: tuple = ()              # positional example args (ExampleCall = a nested call)
    example_var: str = ''            # the variable a value row's example assigns
    # The BLOCK's tooltip text (robot_api.json only; no stub renders it): the
    # same promise as doc_de in the words a Blockly student reads — German, no
    # Python spelling (no snake_case name, None/True/False, [x, y, z] or a
    # parameter name such as timeout/speed/level). Every handler row has one;
    # the code-only and internal rows have no block and none.
    doc_de_block: str = ''


@dataclass(frozen=True)
class TypeDoc:
    """A type a text program meets (Greifziel, Greifobjekt), for the Methoden
    column only: display, no „Einfügen" (the examples are more than one line)."""

    name: str
    java_name: str
    doc_de: str
    example_py: str
    example_java: str


def _p(name: str, kind: str, arg_key: str | None = None, **kw: Any) -> ApiParam:
    return ApiParam(name, kind, arg_key if arg_key is not None else name, **kw)


def _stmt(name: str, java_name: str, block_type: str, params: tuple[ApiParam, ...],
          doc_de: str, budget: str = 'call', **docs: Any) -> ApiCall:
    return ApiCall(name, java_name, block_type, 'statement', params, 'none', doc_de, budget,
                   **docs)


def _value(name: str, java_name: str, block_type: str, params: tuple[ApiParam, ...],
           returns: str, doc_de: str, budget: str = 'call', **docs: Any) -> ApiCall:
    return ApiCall(name, java_name, block_type, 'value', params, returns, doc_de, budget,
                   **docs)


def _internal(name: str, params: tuple[ApiParam, ...], doc_de: str,
              budget: str = 'call') -> ApiCall:
    return ApiCall(name, name, None, 'internal', params, 'none', doc_de, budget)


def _code_only(name: str, java_name: str, params: tuple[ApiParam, ...],
               doc_de: str, **docs: Any) -> ApiCall:
    return ApiCall(name, java_name, None, 'code', params, 'none', doc_de, 'call', **docs)


# The end of every question's doc („sees", „count", „find"): motion.leave_the_picture.
_PAST_THE_ARM_DE = (' Verdeckt der Arm vielleicht eines, fährt er dafür aus dem Bild – nur nach '
                    'Grundstellung, Greifen oder Ablegen und nie mit etwas im Greifer.')
_ZIEL = _p('ziel', 'ziel', doc_de='Das Greifziel, das „find“ gefunden hat.')
_OBJ = _p('obj', 'obj', 'object_type', max_len=24, pattern=TYPE_NAME_RE,
          asset='object',
          doc_de='Der Objekt-Typ, zum Beispiel "wuerfel" für den Würfel – oder ein '
                 'eigenes Greifobjekt.')
_TIMEOUT = _p('timeout', 'float', lo=0.0, hi=300.0, default=10.0,
              doc_de='Wie lange höchstens gewartet wird, in Sekunden.')
_COUNTER = _p('name', 'str', max_len=40, pattern=COUNTER_NAME_RE, asset='counter',
              doc_de='Der Name des Zählers, zum Beispiel "Punkte" – höchstens 40 Zeichen.')
_DEST_NAME = _p('name', 'str', max_len=40, pattern=DESTINATION_NAME_RE)
_DEST_DEF = _p('name', 'str', max_len=40, pattern=DESTINATION_NAME_RE, asset='place_def',
               doc_de='Unter welchem Namen das neue Ziel gemerkt wird (höchstens 40 Zeichen).')
_DEST_REF = _p('name', 'str', max_len=40, pattern=DESTINATION_NAME_RE, asset='place',
               doc_de='Der Name eines Ziels oder einer Position aus deiner Sammlung.')

# The Greifziel a grasp-step example hands over: the find call itself (N9).
_EX_ZIEL = ExampleCall('find', ('wuerfel',))


# ══════════════════════════════════════════════════════════════════════════
# The table
# ══════════════════════════════════════════════════════════════════════════

ROBOT_API: tuple[ApiCall, ...] = (
    # ── Motion ────────────────────────────────────────────────────────────
    _stmt('home', 'home', 'edubotics_home', (),
          'Fährt den Arm in die Grundstellung; der Greifer bleibt, wie er ist.',
          doc_de_block='Fährt den Arm in die Grundstellung; der Greifer bleibt, wie er ist.'),
    _stmt('open_gripper', 'openGripper', 'edubotics_open_gripper', (),
          'Öffnet den Greifer.',
          doc_de_block='Öffnet den Greifer.'),
    _stmt('close_gripper', 'closeGripper', 'edubotics_close_gripper', (),
          'Schließt den Greifer.',
          doc_de_block='Schließt den Greifer.'),
    _stmt('move_to', 'moveTo', 'edubotics_move_to',
          (_p('target', 'target', 'destination', asset='place',
              doc_de='Wohin: der Name eines Ziels oder einer Position aus deiner Sammlung – '
                     'oder ein Punkt (x, y, z) in Metern.'),),
          # Q3: a table (plane-tracked) Ziel is approached from above and the
          # arm stops at the release height over it (motion.table_ziel_hover).
          'Fährt zum Ziel: ein Punkt [x, y, z] in Metern oder der Name eines gemerkten '
          'Ziels; bei einem Ziel auf dem Tisch hält der Greifer darüber an (Ablagehöhe).',
          doc_de_java='Fährt zum Ziel: ein Punkt new double[] {x, y, z} in Metern oder der '
                      'Name eines gemerkten Ziels; bei einem Ziel auf dem Tisch hält der '
                      'Greifer darüber an (Ablagehöhe).',
          example=('Ablage',),
          doc_de_block='Fährt den Greifer zum Ziel; bei einem Ziel auf dem Tisch hält er '
                       'darüber an (Ablagehöhe).'),
    _stmt('pickup', 'pickup', 'edubotics_pickup',
          # Q9: a Position („Position vormachen") is refused here.
          (_p('target', 'target', 'target', asset='place',
              doc_de='Wo: der Name eines Ziels aus deiner Sammlung (keine Position) – '
                     'oder ein Punkt (x, y, z) in Metern.'),),
          'Nimmt an dieser Stelle etwas auf: hinfahren, absenken, Greifer '
          'schließen, anheben.',
          example=('Start',),
          doc_de_block='Nimmt an diesem Ziel etwas auf: Greifer öffnen, darüber fahren, '
                       'absenken, Greifer schließen, anheben. Eine Position lehnt der Block '
                       'ab.'),
    _stmt('drop_at', 'dropAt', 'edubotics_drop_at',
          (_p('target', 'target', 'destination', asset='place',
              doc_de='Wo abgelegt wird: der Name eines Ziels aus deiner Sammlung (keine '
                     'Position) – oder ein Punkt (x, y, z) in Metern.'),),
          'Legt das Gehaltene über dem Ziel ab und öffnet den Greifer.',
          example=('Ablage',),
          doc_de_block='Legt das Gehaltene an diesem Ziel ab: darüber fahren, bis auf '
                       'Ablagehöhe absenken, Greifer öffnen, wieder hochfahren. Eine Position '
                       'lehnt der Block ab.'),
    _stmt('wait', 'waitSeconds', 'edubotics_wait_seconds',
          (_p('seconds', 'float', lo=0.0, hi=300.0,
              doc_de='Wie lange gewartet wird, in Sekunden (höchstens 300).'),),
          'Wartet so viele Sekunden (höchstens 300).',
          example=(1.5,),
          doc_de_block='Wartet so viele Sekunden, bevor der nächste Block läuft (höchstens '
                       '300).'),
    _stmt('replay', 'replay', 'edubotics_replay_trajectory',
          (_p('name', 'str', max_len=40, pattern=TRAJECTORY_NAME_RE, asset='recording',
              doc_de='Der Name einer Bewegung aus deiner Sammlung.'),
           _p('speed', 'float', lo=0.25, hi=3.0, default=1.0,
              doc_de='Wie schnell: 1.0 ist so schnell wie vorgemacht, 2.0 doppelt so schnell – '
                     'höchstens 3.0.')),
          'Spielt eine aufgenommene Bewegung ab; speed 1.0 ist die Geschwindigkeit '
          'der Aufnahme, höchstens 3.0.',
          example=('Winken',),
          doc_de_block='Spielt eine Bewegung aus deiner Sammlung ab (gleicher Name wie unter '
                       '„Bewegungen“). Mach sie zuerst mit „Bewegung vormachen“ vor.'),
    _stmt('move_above', 'moveAbove', 'edubotics_move_above', (_ZIEL,),
          'Fährt in Anfahrhöhe über das gefundene Objekt.',
          example=(_EX_ZIEL,),
          doc_de_block='Fährt den Greifer in Anfahrhöhe über das Greifziel, ohne abzusenken.'),
    _stmt('descend_to', 'descendTo', 'edubotics_descend_to', (_ZIEL,),
          # F21: not straight above yet → the move_above hover first.
          'Senkt den geöffneten Greifer auf das gefundene Objekt ab; steht er nicht '
          'schon darüber, fährt er zuerst darüber.',
          example=(_EX_ZIEL,),
          doc_de_block='Senkt den Greifer auf die Greifhöhe des Greifziels ab; steht er nicht '
                       'schon darüber, fährt er zuerst darüber.'),
    _stmt('close_on_object', 'closeOnObject', 'edubotics_close_on_object', (_ZIEL,),
          'Schließt den Greifer um das gefundene Objekt.',
          example=(_EX_ZIEL,),
          doc_de_block='Schließt den Greifer um das Greifziel.'),
    _stmt('lift', 'lift', 'edubotics_lift', (),
          # B7: one block rises at most DEFAULT_APPROACH_HEIGHT_M (6 cm).
          'Hebt den Greifer gerade nach oben an — um bis zu 6 cm, weniger, wenn der Arm '
          'nicht so hoch kommt.',
          doc_de_block='Hebt den Greifer gerade nach oben an — um bis zu 6 cm, weniger, wenn '
                       'der Arm nicht so hoch kommt.'),
    # ── Named-object grasp ────────────────────────────────────────────────
    _stmt('grasp', 'grasp', 'edubotics_grasp_object', (_OBJ,),
          # Q8: on the rig an empty scene is WAITED for, with no time limit;
          # the sim (and the Blockly „Solange … sichtbar" body) never waits.
          'Greift das nächste sichtbare Objekt dieses Typs: finden, anfahren, '
          'schließen, prüfen. Ist keines zu sehen, fährt der Arm aus dem Bild und der '
          'Roboter schaut noch einmal; dann wird gewartet, bis eines still im Greifbereich '
          'liegt — so lange geht das Programm hier nicht weiter; Stopp beendet das '
          'Warten (im Simulator wird nicht gewartet).',
          example=('wuerfel',),
          doc_de_block='Sucht ein Objekt dieses Typs, fährt darüber, greift es von oben und '
                       'prüft, ob es wirklich hält; klappt es nicht, wird es noch einmal '
                       'versucht. Ist keines zu sehen, fährt der Arm aus dem Bild und der '
                       'Roboter schaut noch einmal; dann wartet der Block, bis eines still im '
                       'Greifbereich liegt — so lange geht das Programm hier nicht weiter; Stopp beendet das '
                       'Warten. Im Simulator und in „Solange … sichtbar“ wird nicht gewartet.'),
    _stmt('mark_done', 'markDone', 'edubotics_mark_done', (_ZIEL,),
          'Merkt dieses Objekt als erledigt, damit es nicht noch einmal '
          'gefunden wird.',
          example=(_EX_ZIEL,),
          doc_de_block='Merkt dieses Greifziel als erledigt, damit es nicht noch einmal '
                       'gefunden wird.'),
    # ── Destinations ──────────────────────────────────────────────────────
    _stmt('pin', 'pin', 'edubotics_destination_pin',
          (_DEST_DEF,
           _p('x', 'float', lo=-1.0, hi=1.0,
              doc_de='Wie weit vor dem Roboterfuß, in Metern.'),
           _p('y', 'float', lo=-1.0, hi=1.0,
              doc_de='Wie weit links vom Roboterfuß, in Metern (rechts ist negativ).'),
           _p('z', 'float', lo=-1.0, hi=1.0,
              doc_de='Höhe in Metern. Auf dem vermessenen Tisch und im Simulator nimmt '
                     'der Roboter stattdessen die Tischhöhe an dieser Stelle.')),
          # F16: a pinned destination is plane-tracked, so wherever a table
          # height is known (a calibrated rig, always the simulator) its z is
          # never used (motion.resolve_destination_z).
          'Merkt den Tischpunkt (x, y) in Metern unter diesem Namen als Ziel für '
          'move_to und drop_at; z gilt nur, wenn der Tisch nicht vermessen ist (im '
          'Simulator nie).',
          doc_de_java='Merkt den Tischpunkt (x, y) in Metern unter diesem Namen als Ziel für '
                      'moveTo und dropAt; z gilt nur, wenn der Tisch nicht vermessen ist (im '
                      'Simulator nie).',
          example=('Ablage', 0.2, 0.0, 0.0),
          doc_de_block='Merkt einen Tischpunkt unter diesem Namen als Ziel: den Block '
                       'auswählen und in die Szenen-Kamera klicken. „fahre dorthin“ fährt den '
                       'Greifer über diesen Punkt (Ablagehöhe). Die Höhe gilt nur, wenn der '
                       'Tisch nicht vermessen ist (im Simulator nie).'),
    _stmt('pin_current', 'pinCurrent', 'edubotics_destination_current',
          (_DEST_DEF,),
          # Q12: xyz only — a Ziel, never a Position.
          'Merkt die Stelle, an der der Greifer gerade steht, als Ziel (nur den Punkt, '
          'nicht die Armstellung).',
          example=('Hier',),
          doc_de_block='Merkt die Stelle, an der der Greifer gerade steht, als Ziel (nur den '
                       'Punkt, nicht die Armstellung).'),
    # ── Output ────────────────────────────────────────────────────────────
    # F11: the `value` kind zeige takes (bounded: Rule §2's cost ceiling of a
    # maximal value frame covers it); max_len is where both stubs cut a TEXT
    # (handlers/output.py caps the rendered line at the same 2000).
    _stmt('log', 'log', 'edubotics_log',
          (_p('message', 'value', max_len=2000,
              doc_de='Was ins Protokoll geschrieben wird: ein Text, eine Zahl, ein '
                     'Wahrheitswert oder eine Liste (höchstens 2000 Zeichen).'),),
          'Schreibt eine Zeile ins Protokoll — Zahlen, Texte und Listen, höchstens '
          '2000 Zeichen.',
          example=('Hallo!',),
          doc_de_block='Schreibt eine Zeile ins Protokoll (höchstens 2000 Zeichen).'),
    _stmt('beep', 'beep', 'edubotics_play_sound', (),
          'Spielt einen kurzen Signalton ab — hörbar im Browser.',
          doc_de_block='Spielt einen kurzen Signalton ab — hörbar im Browser.'),
    _stmt('speak', 'speak', 'edubotics_speak_de',
          (_p('text', 'text', max_len=240,
              doc_de='Was vorgelesen wird (höchstens 240 Zeichen).'),),
          'Liest den Text mit deutscher Stimme vor (höchstens 240 Zeichen).',
          example=('Fertig!',),
          doc_de_block='Liest den Text mit deutscher Stimme vor (höchstens 240 Zeichen).'),
    _stmt('tone', 'tone', 'edubotics_play_tone',
          (_p('freq', 'float', lo=100.0, hi=4000.0, default=880.0,
              doc_de='Die Tonhöhe in Hertz (100 bis 4000).'),
           _p('seconds', 'float', lo=0.05, hi=5.0, default=0.25,
              doc_de='Wie lange der Ton klingt, in Sekunden (höchstens 5).')),
          'Spielt einen Ton mit dieser Frequenz in Hertz für so viele Sekunden '
          '(höchstens 5).',
          example=(440.0, 0.5),
          doc_de_block='Spielt einen Ton: die erste Zahl ist die Höhe in Hertz (100 bis 4000), '
                       'die zweite die Dauer in Sekunden (0,05 bis 5).'),
    _stmt('toast', 'toast', 'edubotics_toast',
          (_p('text', 'text', max_len=240,
              doc_de='Die Meldung, die auf dem Bildschirm erscheint (höchstens 240 Zeichen).'),
           _p('level', 'str', max_len=7, pattern=TOAST_LEVEL_RE, default='info',
              doc_de='Die Art der Meldung, zum Beispiel success für grün: info, success, '
                     'warning oder error.'),
           _p('seconds', 'int', lo=1, hi=15, default=3,
              doc_de='Wie lange die Meldung zu sehen ist, in Sekunden (höchstens 15).')),
          'Zeigt eine Meldung auf dem Bildschirm; level ist info, success, '
          'warning oder error, seconds höchstens 15.',
          example=('Fertig!', 'success'),
          doc_de_block='Zeigt eine Meldung auf dem Bildschirm: als Info, Erfolg, Warnung oder '
                       'Fehler, höchstens 15 Sekunden lang.'),
    # ── Counters ──────────────────────────────────────────────────────────
    _stmt('counter_reset', 'counterReset', 'edubotics_counter_reset', (_COUNTER,),
          'Setzt den Zähler mit diesem Namen auf 0.',
          example=('Punkte',),
          doc_de_block='Setzt den Zähler mit diesem Namen auf 0.'),
    _stmt('counter_add', 'counterAdd', 'edubotics_counter_add', (_COUNTER,),
          'Erhöht den Zähler mit diesem Namen um 1.',
          example=('Punkte',),
          doc_de_block='Erhöht den Zähler mit diesem Namen um 1.'),
    # ── Values ────────────────────────────────────────────────────────────
    _value('ziel', 'ziel', 'edubotics_destination_ref', (_DEST_REF,), 'name',
           'Gibt den Namen eines gemerkten Ziels für move_to und drop_at zurück; '
           'ein unbekannter Name wird abgelehnt.',
           returns_de='Den Namen des Ziels als Text – ein Name, den es nicht gibt, wird '
                      'abgelehnt.',
           doc_de_java='Gibt den Namen eines gemerkten Ziels für moveTo und dropAt zurück; ein '
                       'unbekannter Name wird abgelehnt.',
           example=('Ablage',), example_var='name',
           doc_de_block='Verweist auf ein Ziel oder eine Position deiner Sammlung mit diesem '
                        'Namen – für „bewege zu“, ein Ziel auch für „aufnehmen“ und „ablegen '
                        'bei“. Einen unbekannten Namen lehnt der Roboter ab.'),
    _value('sees', 'sees', 'edubotics_see_object', (_OBJ,), 'bool',
           'Prüft, ob gerade ein noch nicht erledigtes Objekt dieses Typs zu '
           'sehen ist.' + _PAST_THE_ARM_DE, budget='perception',
           returns_de='Wahr, wenn so ein Objekt gerade zu sehen ist – sonst falsch.',
           example=('wuerfel',), example_var='gesehen',
           doc_de_block='Wahr, wenn gerade ein noch nicht erledigtes Objekt dieses Typs zu '
                        'sehen ist.' + _PAST_THE_ARM_DE),
    _value('count', 'count', 'edubotics_count_object', (_OBJ,), 'int',
           'Zählt die sichtbaren, noch nicht erledigten Objekte dieses Typs.' + _PAST_THE_ARM_DE,
           budget='perception',
           returns_de='Die Anzahl der sichtbaren, noch nicht erledigten Objekte – eine ganze '
                      'Zahl.',
           example=('wuerfel',), example_var='anzahl',
           doc_de_block='Zählt die sichtbaren, noch nicht erledigten Objekte dieses Typs.'
                        + _PAST_THE_ARM_DE),
    _value('wait_until_seen', 'waitUntilSeen', 'edubotics_wait_until_object_seen',
           (_OBJ, _TIMEOUT), 'bool',
           'Wartet, bis ein Objekt dieses Typs zu sehen ist — der Arm fährt dafür aus dem '
           'Bild; False, wenn es nach timeout Sekunden nicht da ist.', budget='perception',
           returns_de='Wahr, sobald eines zu sehen ist – falsch, wenn die Wartezeit '
                      'abgelaufen ist.',
           doc_de_java='Wartet, bis ein Objekt dieses Typs zu sehen ist — der Arm fährt dafür '
                       'aus dem Bild; false, wenn es nach timeout Sekunden nicht da ist.',
           example=('wuerfel', 5.0), example_var='gesehen',
           # F9a: a timeout answers falsch with a [WARNUNG]; it never aborts.
           doc_de_block='Wartet, bis ein Objekt dieses Typs zu sehen ist; der Arm fährt dafür '
                        'aus dem Bild: wahr, sobald eines '
                        'auftaucht – falsch mit einer Warnung im Protokoll, wenn die '
                        'eingestellte Zeit abläuft. Das Programm läuft danach weiter.'),
    _value('wait_until_held', 'waitUntilHeld', 'edubotics_wait_until_held',
           (_TIMEOUT,), 'bool',
           # Q10: the measured gripper OPEN never holds.
           'Wartet, bis der Greifer etwas hält; False, wenn er nach timeout '
           'Sekunden noch leer ist. Ein offener Greifer hält nie etwas.',
           returns_de='Wahr, sobald der Greifer etwas hält – falsch, wenn die Wartezeit '
                      'abgelaufen ist.',
           doc_de_java='Wartet, bis der Greifer etwas hält; false, wenn er nach timeout '
                       'Sekunden noch leer ist. Ein offener Greifer hält nie etwas.',
           example=(3.0,), example_var='gehalten',
           doc_de_block='Wartet, bis der Greifer etwas hält: wahr, sobald er etwas hält – '
                        'falsch mit einer Warnung im Protokoll, wenn die eingestellte Zeit '
                        'abläuft. Ein offener Greifer hält nie etwas.'),
    _value('find', 'find', 'edubotics_find_object', (_OBJ,), 'ziel',
           'Findet das nächste greifbare Objekt dieses Typs und gibt ein '
           'Greifziel zurück, sonst None.' + _PAST_THE_ARM_DE, budget='perception',
           returns_de='Ein Greifziel für die Greif-Schritte – oder nichts, wenn kein Objekt '
                      'greifbar ist.',
           doc_de_java='Findet das nächste greifbare Objekt dieses Typs und gibt ein '
                       'Robot.Greifziel zurück, sonst null.' + _PAST_THE_ARM_DE,
           example=('wuerfel',), example_var='ziel',
           doc_de_block='Sucht das nächste greifbare Objekt dieses Typs und gibt es als '
                        'Greifziel zurück – oder „nichts“, wenn keines greifbar ist. Merke '
                        'dir das Ergebnis in einer Variablen.' + _PAST_THE_ARM_DE),
    _value('object_position', 'objectPosition', 'edubotics_object_position',
           (_ZIEL,), 'point',
           # M6 (owner decision OQ-1 A): in Blockly „bewege zu" and „aufnehmen"
           # refuse „Position von"; the text API is unchanged (a computed point
           # carries no provenance), so only these docs say where it fits.
           'Gibt die Position [x, y, z] des Greifziels in Metern zurück — die Mitte des '
           'Objekts in Greifhöhe. Zum Hinfahren robot.move_above, zum Greifen robot.grasp '
           'benutzen; robot.move_to oder robot.pickup an diesem Punkt fahren seitlich bzw. '
           'greifen blind.',
           budget='perception',
           returns_de='Die Position (x, y, z) des Objekts in Metern – drei Zahlen, gemessen '
                      'über die Kamera.',
           doc_de_java='Gibt die Position {x, y, z} des Greifziels als double[] in Metern '
                       'zurück — die Mitte des Objekts in Greifhöhe. Zum Hinfahren '
                       'Robot.moveAbove, zum Greifen Robot.grasp benutzen; Robot.moveTo oder '
                       'Robot.pickup an diesem Punkt fahren seitlich bzw. greifen blind.',
           example=(_EX_ZIEL,), example_var='position',
           doc_de_block='Gibt die Position (x, y, z) des Greifziels in Metern zurück — gedacht '
                        'für „ablegen bei“. Zum Hinfahren „fahre über“, zum Greifen „Greife“ '
                        'benutzen.'),
    _value('is_holding', 'isHolding', 'edubotics_grasp_held', (), 'bool',
           'Prüft, ob der Greifer etwas hält. Ein offener Greifer hält nie etwas.',
           returns_de='Wahr, wenn der Greifer etwas hält – sonst falsch.',
           example_var='gehalten',
           doc_de_block='Wahr, wenn der Greifer gerade etwas hält. Ein offener Greifer hält '
                        'nie etwas.'),
    _value('counter_get', 'counterGet', 'edubotics_counter_get', (_COUNTER,), 'int',
           'Gibt den Wert des Zählers zurück; 0, wenn er noch nie gesetzt wurde.',
           returns_de='Den Wert des Zählers – eine ganze Zahl, 0 für einen neuen Zähler.',
           example=('Punkte',), example_var='punkte',
           doc_de_block='Gibt den Wert des Zählers zurück; 0, wenn er noch nie gesetzt '
                        'wurde.'),
)

_FILE = _p('file', 'str', max_len=80, pattern=CODE_PATH_RE)
_LINE = _p('line', 'int', lo=0, hi=1_000_000)

INTERNAL_METHODS: tuple[ApiCall, ...] = (
    _internal('__hello', (_p('token', 'str', max_len=32, pattern=RUN_TOKEN_RE),),
              'Meldet das Programm mit seinem Lauf-Schlüssel an — das macht die '
              'Bibliothek selbst.'),
    _internal('__paused', (_FILE, _LINE, _p('locals', 'dict', max_len=PAUSED_MAX_LOCALS)),
              'Meldet einen erreichten Haltepunkt und wartet, bis der Lauf '
              'weiterläuft — das macht die Bibliothek selbst.'),
    _internal('__line', (_FILE, _LINE),
              'Meldet die Zeile, die gerade läuft, für die Anzeige — das macht '
              'die Bibliothek selbst.'),
    _internal('__vars', (_FILE, _LINE, _p('locals', 'dict', max_len=PAUSED_MAX_LOCALS)),
              'Meldet die aktuellen Werte der Variablen für den Variablen-Bereich — '
              'das macht die Bibliothek selbst.'),
    _internal('__exit', (_p('info', 'dict', max_len=EXIT_INFO_MAX_KEYS),),
              'Meldet, dass das Programm zu Ende ist oder abgebrochen wurde — '
              'das macht die Bibliothek selbst.'),
    _internal('register_object',
              (_p('name', 'obj', max_len=24, pattern=TYPE_NAME_RE),
               _p('label', 'str', max_len=40),
               _p('tag_ids', 'tagids'),
               _p('hoehe_m', 'float', lo=0.0, hi=0.30, lo_open=True),
               _p('greiftiefe_m', 'float', lo=0.0, hi=0.30),
               _p('greifer_schliessen_rad', 'float', lo=-1.75, hi=1.75, nullable=True),
               _p('anfahrhoehe_m', 'float', lo=0.0, hi=0.30, lo_open=True, nullable=True)),
              'Meldet einen eigenen Objekt-Typ für diesen Lauf an — das macht '
              'Greifobjekt selbst.', budget='perception'),
)

# Public calls with no block and no handler (see the module docstring). The
# server answers them itself (code_rpc.RunSession._code_only), never the arm.
CODE_ONLY_METHODS: tuple[ApiCall, ...] = (
    _code_only('zeige', 'zeige',
               (_p('name', 'str', max_len=40, pattern=SHOWN_NAME_RE, asset='variable',
                   doc_de='Unter welchem Namen der Wert im Variablen-Bereich erscheint '
                          '(höchstens 40 Zeichen).'),
                _p('wert', 'value',
                   doc_de='Der Wert: eine Zahl, ein Text, ein Wahrheitswert oder eine Liste – '
                          'Größe begrenzt.')),
               'Zeigt einen Wert unter diesem Namen im Variablen-Bereich an — '
               'Zahlen, Texte, Listen; höchstens 40 Zeichen Name.',
               example=('Anzahl', 3)),
)

# The two types a text program meets, for the Methoden column (display only).
# The Java Greifobjekt example is FULLY QUALIFIED: the Java starter
# (codeProject.js::STARTER_FILES.java) imports only edubotics.Robot, and with
# that import the short form fails javac („cannot find symbol: class
# Greifobjekt"); robotis_ai_setup/tests/test_robot_api_examples_java.py
# compiles every example under exactly the starter's imports.
TYPE_DOCS: tuple[TypeDoc, ...] = (
    TypeDoc(
        'Greifziel', 'Robot.Greifziel',
        'Ein gefundenes Objekt: find liefert es, die Greif-Schritte (über das Objekt '
        'fahren, absenken, schließen, erledigt) nehmen es.',
        'ziel = robot.find("wuerfel")\n'
        'if ziel is not None:\n'
        '    robot.move_above(ziel)\n'
        '    robot.descend_to(ziel)\n'
        '    robot.close_on_object(ziel)\n'
        '    robot.lift()\n'
        '    robot.mark_done(ziel)',
        'Robot.Greifziel ziel = Robot.find("wuerfel");\n'
        'if (ziel != null) {\n'
        '    Robot.moveAbove(ziel);\n'
        '    Robot.descendTo(ziel);\n'
        '    Robot.closeOnObject(ziel);\n'
        '    Robot.lift();\n'
        '    Robot.markDone(ziel);\n'
        '}'),
    TypeDoc(
        'Greifobjekt', 'Greifobjekt',
        'Ein eigener Objekt-Typ für diesen Lauf: Name, AprilTag-Nummern, Höhe und '
        'Greiftiefe – danach greift grasp ihn wie einen Würfel.',
        'class Banane(robot.Greifobjekt):\n'
        '    tag_ids = [30, 31]\n'
        '    hoehe_m = 0.040\n'
        '    greiftiefe_m = 0.015\n'
        '\n'
        'robot.grasp(Banane)',
        'edubotics.Greifobjekt banane = new edubotics.Greifobjekt("Banane", new int[] '
        '{30, 31}, 0.040, 0.015);\n'
        'Robot.grasp(banane);'),
)

ROBOT_API_BY_NAME: dict[str, ApiCall] = {c.name: c for c in ROBOT_API}
ROBOT_API_BY_BLOCK_TYPE: dict[str, ApiCall] = {c.block_type: c for c in ROBOT_API}
INTERNAL_METHODS_BY_NAME: dict[str, ApiCall] = {c.name: c for c in INTERNAL_METHODS}
CODE_ONLY_METHODS_BY_NAME: dict[str, ApiCall] = {c.name: c for c in CODE_ONLY_METHODS}
# The public Python surface: the handler rows plus the code-only rows (what a
# misspelling is compared against).
PYTHON_NAMES: tuple[str, ...] = tuple(c.name for c in ROBOT_API + CODE_ONLY_METHODS)


def suggest(name: str) -> str | None:
    """The closest API name to a misspelling, or ``None`` (difflib, one hit)."""
    if not isinstance(name, str) or not name:
        return None
    hits = difflib.get_close_matches(name, PYTHON_NAMES, n=1, cutoff=0.6)
    return hits[0] if hits else None


# The sentence both stubs raise LOCALLY when a grasp step gets something that
# is not a Greifziel (Python's `_handle`, Java's `RpcClient.handleOf` — a
# `null` from a `find` that found nothing included). One constant, rendered
# into both, in words that read right in both languages (m7).
NOT_A_GREIFZIEL_DE = ('Hier wird ein Greifziel erwartet — das Ergebnis von find, wenn es '
                      'etwas gefunden hat.')

# The sentence the PYTHON stub raises locally when a Greifziel is handed to a
# call that takes a Ziel's name or a point (move_to, pickup, drop_at: the
# `target` kind, C4) — it reached json.dumps and read as an English TypeError.
# Python only: Java's Robot.moveTo has no Greifziel overload, so javac refuses
# that call before it runs.
GREIFZIEL_AS_TARGET_DE = ('Ein Greifziel gehört nicht hierher — hier wird der Name eines '
                          'Ziels oder ein Punkt (x, y, z) erwartet. Über ein gefundenes Objekt '
                          'fährt robot.move_above(…), greifen tut robot.grasp(…), an seiner '
                          'Stelle ablegen geht mit robot.drop_at(robot.object_position(…)).')

# The sentence BOTH stubs raise locally when an argument cannot be encoded
# (C5-b: Python's json.dumps TypeError/ValueError/RecursionError — bytes, a
# complex, a set, a custom object, a circular or too-deep list — and Java's
# EduJson IllegalArgumentException), before any byte is sent.
NOT_SENDABLE_DE = ('Ein Wert in diesem Aufruf kann nicht an den Roboter geschickt werden '
                   '— erlaubt sind Zahlen, Texte, Wahrheitswerte und Listen davon.')

# The catalog's own field names (object_catalog.parse_catalog's refusals name
# them) → the Greifobjekt attribute the student wrote (F17). Java spells each
# as its constructor parameter (java_camel).
REGISTER_OBJECT_STUDENT_FIELDS = {
    'object_height_m': 'hoehe_m',
    'grasp_depth_m': 'greiftiefe_m',
    'gripper_close_rad': 'greifer_schliessen_rad',
    'approach_clear_m': 'anfahrhoehe_m',
    'label_de': 'label',
    'tag_ids': 'tag_ids',
}

# A Greifobjekt type name is at most this long (TYPE_NAME_RE).
TYPE_NAME_MAX_CHARS = 24
# What a label with no usable letter becomes.
TYPE_NAME_FALLBACK = 'objekt'
_GERMAN_PAIRS = (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('Ä', 'Ae'), ('Ö', 'Oe'),
                 ('Ü', 'Ue'), ('ß', 'ss'), ('ẞ', 'SS'))


def type_name_for(label):
    """The type name a Greifobjekt is registered under when it names none
    (F17): NFC, the German letter pairs, lowercase, every run of anything but
    a–z/0–9 one ``_``, no ``_`` at either end, at most TYPE_NAME_MAX_CHARS.
    "Rote Banane" → "rote_banane", "Würfel" → "wuerfel". Rendered into the
    Python stub verbatim and spelled once more in Java
    (Greifobjekt.typeNameFor, asserted equal by SmokeMain)."""
    text = unicodedata.normalize('NFC', str(label))
    for umlaut, pair in _GERMAN_PAIRS:
        text = text.replace(umlaut, pair)
    text = re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')
    return text[:TYPE_NAME_MAX_CHARS].rstrip('_') or TYPE_NAME_FALLBACK


# ══════════════════════════════════════════════════════════════════════════
# Rendering — the checked-in artifacts
# ══════════════════════════════════════════════════════════════════════════

# Repo-relative paths of the six generated files (test_robot_api_generated
# reads this map, regenerates through it and diffs against it).
GENERATED_PATHS = {
    'python_stub': 'robotis_ai_setup/docker/code_runner/runner/lib/robot.py',
    'java_robot': 'robotis_ai_setup/docker/code_runner/runner/java/edubotics/Robot.java',
    'java_greifobjekt': 'robotis_ai_setup/docker/code_runner/runner/java/edubotics/Greifobjekt.java',
    'java_rpc_client': 'robotis_ai_setup/docker/code_runner/runner/java/edubotics/RpcClient.java',
    'json': 'physical_ai_tools/physical_ai_manager/src/components/Workshop/code/robot_api.json',
    # The Methoden column's data — a LAZY chunk of the editor (only
    # code/methodDocs.js imports it), so the entry-sized robot_api.json above
    # never carries the docs.
    'docs_json': 'physical_ai_tools/physical_ai_manager/src/components/Workshop/code/robot_api_docs.json',
}

_GENERATED_NOTICE = (
    'GENERATED FILE — do not edit by hand. Rendered from the table in\n'
    'physical_ai_server/workflow/robot_api.py; test_robot_api_generated.py\n'
    'refuses a drift and documents how to regenerate.'
)


def _py_literal(value: Any) -> str:
    return repr(value)


def _java_literal(value: Any) -> str:
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(float(value))
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if value is None:
        return 'null'
    raise TypeError(f'no Java literal for {value!r}')


def _comment_safe(text: str) -> str:
    """A doc line inside a Javadoc / docstring must not end the comment."""
    return text.replace('*/', '* /').replace('"""', '\'\'\'')


# ── Python stub ───────────────────────────────────────────────────────────

# Both stubs, on Windows (code_transport.PIPE_PREFIX): an address that begins
# like this is the run's named pipe. A client that finds all its instances
# taken tries this long; the server offers the next one within
# code_rpc._ACCEPT_POLL_S (0.25 s) of a connection's end.
_PIPE_PREFIX = '\\\\.\\pipe\\'
_PIPE_WAIT_S = 2.0

# The zeige() rendering budget, in characters of text spent across the whole
# value (two SHOWN_VALUE_MAX_CHARS: the robot cuts at one, so the student sees
# the cut the robot makes, not the stub's). Every string/key/scalar costs at
# least 4, so the rendered JSON is O(budget), far below MAX_FRAME_BYTES.
_SHOWN_BUDGET_CHARS = 2 * SHOWN_VALUE_MAX_CHARS
# What a whole number too big to show stands for, in both stubs.
_SHOWN_TOO_BIG_DE = 'sehr große Zahl'
# A Java BigInteger / BigDecimal of more bits than this has more than
# SHOWN_TEXT_MAX_CHARS decimal digits (1000 · log2(10) ≈ 3322): its text
# would be cut anyway, and building it costs time quadratic in its size, so
# it is shown as _SHOWN_TOO_BIG_DE without ever being converted (review
# round 5, nd2).
_SHOWN_BIG_BITS = 3322
# How deep and how wide zeige() walks a value, in both stubs: a list/tuple/
# set/dict (Python) or an array/Iterable (Java) at most this many levels and
# items; past either, the rendering says so with '…'.
_SHOWN_MAX_DEPTH = 3
_SHOWN_MAX_ITEMS = 50

_PY_ARG_MARSHAL = {
    'ziel': '_handle({v})',
    # C4: a Greifziel is refused in German before json.dumps sees it.
    'target': '_target({v})',
    'obj': '_type_name({v})',
    'tagids': 'list({v})',
    'value': '_shown({v})',
}

_PY_RESULT_UNWRAP = {
    'ziel': '_greifziel(r)',
    'point': '_point(r)',
}


def _py_signature(call: ApiCall) -> str:
    parts = []
    for p in call.params:
        parts.append(p.name if p.required else f'{p.name}={_py_literal(p.default)}')
    return ', '.join(parts)


def _py_marshal(p: ApiParam) -> str:
    """How the Python stub hands one argument to the client. A `value`
    parameter with a max_len (log, F11) passes a TEXT whole up to that many
    characters; anything else is rendered like zeige's."""
    if p.kind == 'value' and p.max_len is not None:
        return f'_shown({p.name}, {p.max_len})'
    return _PY_ARG_MARSHAL.get(p.kind, '{v}').format(v=p.name)


def _py_method(call: ApiCall) -> str:
    args = ', '.join(_py_marshal(p) for p in call.params)
    kind = _py_literal(call.budget)
    lines = [f'def {call.name}({_py_signature(call)}):']
    lines.append(f'    """{_comment_safe(call.doc_de)}"""')
    call_expr = f"_rpc.call({_py_literal(call.name)}, [{args}], {kind})"
    if call.returns == 'none':
        lines.append(f'    {call_expr}')
    elif call.returns in _PY_RESULT_UNWRAP:
        lines.append(f'    r = {call_expr}')
        lines.append(f'    return {_PY_RESULT_UNWRAP[call.returns]}')
    else:
        lines.append(f'    return {call_expr}')
    return '\n'.join(lines) + '\n'


_PY_STUB_HEAD = '''"""Roboter-API für EduBotics-Programme (Python).

    import robot
    robot.home()
    robot.move_to([0.15, 0.0, 0.05])
    ziel = robot.find("wuerfel")
    if ziel:
        robot.move_above(ziel)

Jede Funktion schickt einen Aufruf an den Roboter und wartet auf die Antwort.
Lehnt der Roboter etwas ab, gibt es einen RobotError mit deutscher Meldung.

{notice}
"""

from __future__ import annotations

import errno
import itertools
import json
import os
import re
import socket
import struct
import sys
import threading
import time
import unicodedata

# The call budget the robot enforces. This floor is a courtesy — the server
# sleeps on the same numbers, and that is the boundary, never this.
MAX_CALLS_PER_S = {MAX_CALLS_PER_S!r}
BURST = {BURST!r}
PERCEPTION_MAX_PER_S = {PERCEPTION_MAX_PER_S!r}
PERCEPTION_BURST = {PERCEPTION_BURST!r}
MAX_FRAME_BYTES = {MAX_FRAME_BYTES!r}

_SOCKET_ENV = 'CODE_RPC_SOCKET'
_TOKEN_ENV = 'CODE_RUN_TOKEN'
# On Windows the address in CODE_RPC_SOCKET is the run's named pipe.
_PIPE_PREFIX = {PIPE_PREFIX!r}
_PIPE_WAIT_S = {PIPE_WAIT_S!r}

# The public calls — the functions below. Right before each one the
# launcher's live-values hook may report the program's variables (_Rpc.
# before_call); the library's own `__` calls never trigger it.
_PUBLIC_METHODS = frozenset({{
{PUBLIC_METHODS}
}})

_NO_CONNECTION_DE = ('Keine Verbindung zum Roboter — das Programm muss über '
                     'Roboter Studio gestartet werden.')
_CONNECTION_LOST_DE = 'Die Verbindung zum Roboter ist abgebrochen.'
_FRAME_TOO_BIG_DE = 'Der Aufruf ist zu groß für den Roboter.'
_BAD_REPLY_DE = 'Der Roboter hat unverständlich geantwortet.'
_NOT_A_GREIFZIEL_DE = {NOT_A_GREIFZIEL_DE!r}
_GREIFZIEL_AS_TARGET_DE = {GREIFZIEL_AS_TARGET_DE!r}
_NOT_SENDABLE_DE = {NOT_SENDABLE_DE!r}
_NOT_AN_OBJECT_DE = ('Hier wird ein Objekt-Name (z. B. "wuerfel") oder eine '
                     'Greifobjekt-Klasse erwartet.')


class RobotError(Exception):
    """Der Roboter hat einen Aufruf abgelehnt; str(e) ist die deutsche Meldung."""


class Greifziel:
    """Ein gefundenes Objekt (von robot.find) — ein Handle für die Greif-Schritte."""

    __slots__ = ('_h',)

    def __init__(self, handle):
        self._h = int(handle)

    def __repr__(self):
        return f'Greifziel({{self._h}})'

    def __eq__(self, other):
        return isinstance(other, Greifziel) and other._h == self._h

    def __hash__(self):
        return hash(('Greifziel', self._h))


class _Bucket:
    """A token bucket that SLEEPS until a token is available (never drops)."""

    def __init__(self, rate, burst):
        self._rate = float(rate)
        self._burst = float(burst)
        self._tokens = float(burst)
        self._last = time.monotonic()
        self._lock = threading.Lock()

    def take(self):
        while True:
            with self._lock:
                now = time.monotonic()
                self._tokens = min(self._burst,
                                   self._tokens + (now - self._last) * self._rate)
                self._last = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) / self._rate
            time.sleep(wait)


class _Pipe:
    """The run's named pipe, opened as a file, with the calls _Rpc makes on a
    socket."""

    def __init__(self, path):
        give_up = time.monotonic() + _PIPE_WAIT_S
        while True:
            try:
                self._file = open(path, 'r+b', buffering=0)
                return
            except OSError as exc:
                if exc.errno == errno.EMFILE:
                    raise
                # Else every instance of the pipe is taken for a moment, or all
                # of them just ended and the next is being made.
                if isinstance(exc, PermissionError) or time.monotonic() >= give_up:
                    # For the log: the student reads no stderr.
                    print("the robot's pipe does not open:", exc, file=sys.stderr, flush=True)
                    raise RobotError(_NO_CONNECTION_DE) from None
            time.sleep(0.01)

    def sendall(self, data):
        view = memoryview(data)
        while len(view):
            view = view[self._file.write(view):]

    def recv_into(self, view, n):
        return self._file.readinto(view[:n])

    def close(self):
        self._file.close()


class _Rpc:
    """The one client: framing, token, the rate floor, the reply unwrapping.

    Every socket byte of this module is written or read here, and every
    write is preceded by the rate floor — a structural property the server
    package's tests assert over this file.

    ``before_call`` is the launcher's live-values hook (``None`` outside
    Roboter Studio): called on the calling thread right before every public
    call, it may send one ``__vars`` frame of its own. Whatever it does, the
    call itself goes ahead unchanged: an exception out of it switches the hook
    off for the rest of the run and never reaches the program."""

    def __init__(self):
        self._sock = None
        self._lock = threading.RLock()
        self._next_id = 0
        self._calls = _Bucket(MAX_CALLS_PER_S, BURST)
        self._perception = _Bucket(PERCEPTION_MAX_PER_S, PERCEPTION_BURST)
        self.project_root = None
        self.before_call = None

    def connect(self, path, token, project_root=None):
        """Connect and greet; the launcher calls this, or the first call does
        from the two environment variables. A reconnect (no project root
        given) keeps the launcher's."""
        with self._lock:
            if self._sock is not None:
                return
            self._sock = self._open(path)
            if project_root is not None:
                self.project_root = project_root
            self.call('__hello', [token], 'call')

    @staticmethod
    def _open(path):
        if path.startswith(_PIPE_PREFIX):
            return _Pipe(path)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(path)
        except OSError:
            sock.close()
            raise RobotError(_NO_CONNECTION_DE) from None
        return sock

    def _ensure_connected(self):
        if self._sock is not None:
            return
        path = os.environ.get(_SOCKET_ENV)
        token = os.environ.get(_TOKEN_ENV)
        if not path or not token:
            raise RobotError(_NO_CONNECTION_DE)
        self.connect(path, token)

    def _rate_floor(self, kind):
        self._calls.take()
        if kind == 'perception':
            self._perception.take()

    def _position(self):
        """(file, line) of the student's own frame, for the status display."""
        try:
            frame = sys._getframe(3)
        except ValueError:
            return None, None
        path = frame.f_code.co_filename
        if type(path) is not str:
            # A code object compiled with a str SUBCLASS as its file name
            # would run that subclass's own methods here.
            return None, None
        if self.project_root and path.startswith(self.project_root):
            path = os.path.relpath(path, self.project_root).replace(os.sep, '/')
        else:
            path = os.path.basename(path)
        return path, int(frame.f_lineno)

    def call(self, method, args, kind):
        hook = self.before_call
        if hook is not None and method in _PUBLIC_METHODS:
            try:
                hook()
            except Exception:  # noqa: BLE001 — the live values never break a call
                self.before_call = None
        with self._lock:
            self._ensure_connected()
            self._rate_floor(kind)
            self._next_id += 1
            request = {{'id': self._next_id, 'm': method, 'a': list(args)}}
            file, line = self._position()
            if file is not None:
                request['f'] = file
                request['l'] = line
            try:
                data = json.dumps(request, ensure_ascii=False,
                                  separators=(',', ':')).encode('utf-8')
            except (TypeError, ValueError, RecursionError):
                # Nothing is sent: the connection stays usable.
                raise RobotError(_NOT_SENDABLE_DE) from None
            if len(data) > MAX_FRAME_BYTES:
                raise RobotError(_FRAME_TOO_BIG_DE)
            try:
                self._sock.sendall(struct.pack('>I', len(data)) + data)
                reply = self._read_reply()
            except OSError:
                self.close()
                raise RobotError(_CONNECTION_LOST_DE) from None
            except RobotError:
                # A connection the robot ended, or a reply that cannot be read,
                # is closed: the next call connects again with the run's token
                # instead of writing into a dead socket.
                self.close()
                raise
        if reply.get('ok') is True:
            return reply.get('r')
        raise RobotError(str(reply.get('e') or _BAD_REPLY_DE))

    def _recv_exact(self, n):
        buf = bytearray(n)
        view = memoryview(buf)
        got = 0
        while got < n:
            k = self._sock.recv_into(view[got:], n - got)
            if k == 0:
                raise RobotError(_CONNECTION_LOST_DE)
            got += k
        return bytes(buf)

    def _read_reply(self):
        (length,) = struct.unpack('>I', self._recv_exact(4))
        if length > MAX_FRAME_BYTES:
            raise RobotError(_BAD_REPLY_DE)
        try:
            reply = json.loads(self._recv_exact(length).decode('utf-8'))
        except ValueError:
            raise RobotError(_BAD_REPLY_DE) from None
        if not isinstance(reply, dict):
            raise RobotError(_BAD_REPLY_DE)
        return reply

    def close(self):
        with self._lock:
            sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


_rpc = _Rpc()


def _handle(value):
    if isinstance(value, Greifziel):
        return value._h
    raise RobotError(_NOT_A_GREIFZIEL_DE)


def _target(value):
    if isinstance(value, Greifziel):
        raise RobotError(_GREIFZIEL_AS_TARGET_DE)
    return value


def _type_name(value):
    if isinstance(value, str):
        return value
    if isinstance(value, type) and issubclass(value, Greifobjekt):
        return value.name or _type_name_for(value.__name__)
    raise RobotError(_NOT_AN_OBJECT_DE)


def _greifziel(r):
    if isinstance(r, dict) and 'h' in r:
        return Greifziel(r['h'])
    return None


def _point(r):
    if isinstance(r, (list, tuple)) and len(r) == 3:
        return (float(r[0]), float(r[1]), float(r[2]))
    return None


# What zeige() sends: a JSON-safe rendering of any value, bounded as a WHOLE
# (a character budget spent across the tree) so the frame stays far below
# MAX_FRAME_BYTES whatever the program hands over. The robot shows at most
# {SHOWN_VALUE_MAX_CHARS!r} characters of it.
_SHOWN_BUDGET_CHARS = {SHOWN_BUDGET_CHARS!r}
_SHOWN_MAX_DEPTH = {SHOWN_MAX_DEPTH!r}
_SHOWN_MAX_ITEMS = {SHOWN_MAX_ITEMS!r}
_SHOWN_BIG_INT = 2 ** 53
_SHOWN_TOO_BIG_DE = {SHOWN_TOO_BIG_DE!r}


def _shown(value, text_max=None):
    # robot.log passes its text whole, up to text_max characters (the robot
    # writes at most that many); every other value is rendered like zeige's.
    if text_max is not None and isinstance(value, str):
        return value[:text_max]
    return _shown_part(value, 0, [_SHOWN_BUDGET_CHARS])


def _shown_part(value, depth, budget):
    if budget[0] <= 0:
        return '…'
    budget[0] -= 4
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        if -_SHOWN_BIG_INT <= value <= _SHOWN_BIG_INT:
            return value
        try:
            return float(value)
        except OverflowError:
            return _SHOWN_TOO_BIG_DE
    if isinstance(value, float):
        if value != value or value in (float('inf'), float('-inf')):
            return repr(value)
        return value
    if isinstance(value, str):
        text = value[:max(0, min(budget[0], 1000))]
        budget[0] -= len(text)
        return text
    if isinstance(value, Greifziel):
        return repr(value)
    try:
        if depth < _SHOWN_MAX_DEPTH:
            if isinstance(value, (list, tuple, set, frozenset)):
                return [_shown_part(v, depth + 1, budget)
                        for v in itertools.islice(value, _SHOWN_MAX_ITEMS)]
            if isinstance(value, dict):
                out = {{}}
                for k, v in itertools.islice(value.items(), _SHOWN_MAX_ITEMS):
                    key = str(k)[:100]
                    budget[0] -= len(key)
                    out[key] = _shown_part(v, depth + 1, budget)
                return out
        text = repr(value)[:max(0, min(budget[0], 200))]
    except Exception:  # noqa: BLE001 — a hostile __repr__/__str__ must not break zeige
        return '<?>'
    budget[0] -= len(text)
    return text


'''

_PY_STUB_TAIL = '''
class Greifobjekt:
    """Eigener Objekt-Typ: eine Unterklasse anlegen, fertig.

        class Banane(Greifobjekt):
            tag_ids = [30, 31]
            hoehe_m = 0.040
            greiftiefe_m = 0.015

    Optional: name (sonst aus dem Klassennamen: Kleinbuchstaben, ä wird ae, ß
    wird ss, alles andere _), label (sonst der Klassenname),
    greifer_schliessen_rad, anfahrhoehe_m. Die Klasse wird beim Anlegen für
    diesen Lauf beim Roboter angemeldet; robot.grasp(Banane) und
    robot.sees(Banane) nehmen die Klasse oder ihren Namen.
    """

    name = None
    label = None
    tag_ids = ()
    hoehe_m = None
    greiftiefe_m = None
    greifer_schliessen_rad = None
    anfahrhoehe_m = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        name = cls.name or _type_name_for(cls.__name__)
        label = cls.label or cls.__name__
        _rpc.call({method!r}, [{args}], {kind!r})
'''


def _py_name_block(names) -> str:
    """Sorted names as the lines of a set display, four spaces in, ≤ 79 wide."""
    lines, line = [], '   '
    for name in sorted(names):
        item = f' {name!r},'
        if len(line) + len(item) > 79:
            lines.append(line)
            line = '   '
        line += item
    lines.append(line)
    return '\n'.join(lines)


def _py_type_name_block() -> str:
    """type_name_for and its constants, as private names of the stub — the
    SOURCE of the server's own function, so the two can never differ."""
    import inspect
    source = inspect.getsource(type_name_for)
    for public in ('TYPE_NAME_MAX_CHARS', 'TYPE_NAME_FALLBACK', 'type_name_for'):
        source = re.sub(rf'\b{public}\b', f'_{public}', source)
    return (
        '# A Greifobjekt registered without a name is named from its class name\n'
        '# (robot_api.type_name_for, rendered from its source).\n'
        f'_TYPE_NAME_MAX_CHARS = {TYPE_NAME_MAX_CHARS!r}\n'
        f'_TYPE_NAME_FALLBACK = {TYPE_NAME_FALLBACK!r}\n'
        f'_GERMAN_PAIRS = ({", ".join(map(repr, _GERMAN_PAIRS[:4]))},\n'
        f'                 {", ".join(map(repr, _GERMAN_PAIRS[4:]))})\n'
        '\n\n' + source + '\n\n')


def render_python_stub() -> str:
    limits = dataclasses.asdict(RPC_LIMITS)
    head = _PY_STUB_HEAD.format(
        notice=_GENERATED_NOTICE,
        MAX_CALLS_PER_S=limits['MAX_CALLS_PER_S'],
        BURST=limits['BURST'],
        PERCEPTION_MAX_PER_S=limits['PERCEPTION_MAX_PER_S'],
        PERCEPTION_BURST=limits['PERCEPTION_BURST'],
        MAX_FRAME_BYTES=limits['MAX_FRAME_BYTES'],
        PIPE_PREFIX=_PIPE_PREFIX,
        PIPE_WAIT_S=_PIPE_WAIT_S,
        SHOWN_VALUE_MAX_CHARS=SHOWN_VALUE_MAX_CHARS,
        SHOWN_BUDGET_CHARS=_SHOWN_BUDGET_CHARS,
        SHOWN_MAX_DEPTH=_SHOWN_MAX_DEPTH,
        SHOWN_MAX_ITEMS=_SHOWN_MAX_ITEMS,
        SHOWN_TOO_BIG_DE=_SHOWN_TOO_BIG_DE,
        PUBLIC_METHODS=_py_name_block(c.name for c in ROBOT_API + CODE_ONLY_METHODS),
        NOT_A_GREIFZIEL_DE=NOT_A_GREIFZIEL_DE,
        GREIFZIEL_AS_TARGET_DE=GREIFZIEL_AS_TARGET_DE,
        NOT_SENDABLE_DE=NOT_SENDABLE_DE,
    )
    head += _py_type_name_block()
    methods = '\n'.join(_py_method(c) for c in ROBOT_API + CODE_ONLY_METHODS)
    row = INTERNAL_METHODS_BY_NAME['register_object']
    # The seven positionals, in the row's order: the first two come from the
    # class name, the rest are the class attributes named like the row.
    attrs = {'name': 'name', 'label': 'label'}
    args = ', '.join(
        attrs.get(p.name) or ('list(cls.tag_ids)' if p.kind == 'tagids' else f'cls.{p.name}')
        for p in row.params)
    tail = _PY_STUB_TAIL.format(method=row.name, args=args, kind=row.budget)
    return head + methods + tail


# ── Java ──────────────────────────────────────────────────────────────────

# kind → the Java parameter alternatives (type, expression that marshals it
# into the Object[] the client encodes). Autoboxing covers the primitives.
_JAVA_ALTS = {
    'float': (('double', '{v}'),),
    'int': (('int', '{v}'),),
    'str': (('String', '{v}'),),
    'text': (('Object', '{v}'),),
    'bool': (('boolean', '{v}'),),
    'point': (('double[]', '{v}'),),
    'target': (('double[]', '{v}'), ('String', '{v}')),
    # handleOf, not .handle(): a `null` Greifziel (find found nothing) is the
    # German NOT_A_GREIFZIEL_DE, the sentence Python's _handle raises.
    'ziel': (('Greifziel', 'RpcClient.handleOf({v})'),),
    'tagids': (('int[]', '{v}'),),
    'obj': (('String', '{v}'), ('Greifobjekt', '{v}.name()')),
    # zeige(): the primitives plus exactly ONE reference overload, Object,
    # which RpcClient.shownObject dispatches at run time (String, every array
    # type, a List, a Greifziel …). Two reference overloads would make
    # `Robot.zeige("x", null)` ambiguous — a compile error a student cannot
    # read (2026-09-27 review, n3). Every rendering is bounded and JSON-safe
    # (a non-finite double becomes text, arrays and lists are JSON lists
    # sharing one budget) before EduJson frames it.
    'value': (('int', '{v}'), ('long', 'RpcClient.shownLong({v})'), ('double', 'RpcClient.shownDouble({v})'),
              ('boolean', '{v}'), ('char', 'String.valueOf({v})'),
              ('Object', 'RpcClient.shownObject({v})')),
}

_JAVA_RETURN = {
    'none': ('void', None),
    'bool': ('boolean', 'RpcClient.asBoolean(r)'),
    'int': ('int', 'RpcClient.asInt(r)'),
    'point': ('double[]', 'RpcClient.asPoint(r)'),
    'name': ('String', 'RpcClient.asString(r)'),
    'ziel': ('Greifziel', 'toGreifziel(r)'),
}


def _java_camel(name: str) -> str:
    head, *rest = name.split('_')
    return head + ''.join(w[:1].upper() + w[1:] for w in rest)


def java_camel(name: str) -> str:
    """A Python parameter / attribute name as the Java stub spells it
    (``hoehe_m`` → ``hoeheM``): how code_rpc names it to a Java student."""
    return _java_camel(name)


def _java_alts(p: ApiParam) -> tuple[tuple[str, str], ...]:
    """The Java alternatives of one parameter (``_JAVA_ALTS`` by kind); a
    `value` parameter with a max_len (log, F11) passes a String whole up to
    that many characters, like the Python stub."""
    alts = _JAVA_ALTS[p.kind]
    if p.kind == 'value' and p.max_len is not None:
        alts = tuple((jtype, f'RpcClient.shownObject({{v}}, {p.max_len})')
                     if jtype == 'Object' else (jtype, expr) for jtype, expr in alts)
    return alts


@dataclass(frozen=True)
class JavaOverload:
    """One Java overload of a row, as data: the stub renders its text from it
    (``_java_overloads``) and the Methoden column its signature
    (``export_docs_json``) — one enumeration, two readers."""

    ret_type: str                          # 'void' | 'boolean' | … | 'Greifziel'
    unwrap: str | None                     # the return expression, or None (void)
    params: tuple[tuple[str, str], ...]    # ((jtype, jname), …)
    marshalled: tuple[str, ...]            # the Object[] the client encodes


def _java_overload_specs(call: ApiCall) -> list[JavaOverload]:
    """Every overload of one row: the cartesian product of the parameter
    alternatives (``target`` takes a point or a name, ``obj`` a name or a
    Greifobjekt) times the trailing-default prefixes (Java has no defaults)."""
    import itertools

    n = len(call.params)
    first_default = n
    for i in range(n - 1, -1, -1):
        if call.params[i].required:
            break
        first_default = i
    ret_type, unwrap = _JAVA_RETURN[call.returns]
    out: list[JavaOverload] = []
    for prefix in range(n, first_default - 1, -1):
        alts = [_java_alts(p) for p in call.params[:prefix]]
        for combo in itertools.product(*alts):
            params = tuple(
                (jtype, _java_camel(p.name))
                for (jtype, _expr), p in zip(combo, call.params[:prefix]))
            marshalled = [expr.format(v=_java_camel(p.name))
                          for (_jtype, expr), p in zip(combo, call.params[:prefix])]
            marshalled += [_java_literal(p.default) for p in call.params[prefix:]]
            out.append(JavaOverload(ret_type, unwrap, params, tuple(marshalled)))
    return out


def _java_overloads(call: ApiCall) -> list[str]:
    """The stub text of every overload of one row (``_java_overload_specs``)."""
    out: list[str] = []
    for spec in _java_overload_specs(call):
        params = ', '.join(f'{jtype} {jname}' for jtype, jname in spec.params)
        args = ', '.join(spec.marshalled)
        body = (f'RpcClient.call({_java_literal(call.name)}, '
                f'new Object[] {{{args}}}, {_java_literal(call.budget)})')
        lines = [f'    /** {_comment_safe(call.doc_de)} */',
                 f'    public static {spec.ret_type} {call.java_name}({params}) {{']
        if spec.unwrap is None:
            lines.append(f'        {body};')
        else:
            lines.append(f'        Object r = {body};')
            lines.append(f'        return {spec.unwrap};')
        lines.append('    }')
        out.append('\n'.join(lines))
    return out


_JAVA_ROBOT_HEAD = '''package edubotics;

/**
 * Roboter-API für EduBotics-Programme (Java).
 *
 * <pre>
 * Robot.home();
 * Robot.moveTo(new double[] {{0.15, 0.0, 0.05}});
 * Robot.Greifziel ziel = Robot.find("wuerfel");
 * if (ziel != null) Robot.moveAbove(ziel);
 * </pre>
 *
 * Jede Methode schickt einen Aufruf an den Roboter und wartet auf die Antwort.
 * Lehnt der Roboter etwas ab, gibt es eine RpcClient.RobotError mit deutscher
 * Meldung.
 *
 * {notice}
 */
public final class Robot {{

    private Robot() {{
    }}

    /** Ein gefundenes Objekt (von Robot.find) — ein Handle für die Greif-Schritte. */
    public static final class Greifziel {{
        private final long handle;

        Greifziel(long handle) {{
            this.handle = handle;
        }}

        long handle() {{
            return handle;
        }}

        @Override
        public String toString() {{
            return "Greifziel(" + handle + ")";
        }}

        @Override
        public boolean equals(Object other) {{
            return other instanceof Greifziel && ((Greifziel) other).handle == handle;
        }}

        @Override
        public int hashCode() {{
            return Long.hashCode(handle);
        }}
    }}

    private static Greifziel toGreifziel(Object r) {{
        if (r == null) {{
            return null;
        }}
        return new Greifziel(RpcClient.asLong(EduJson.asObject(r).get("h")));
    }}

'''


def render_java_robot() -> str:
    notice = _GENERATED_NOTICE.replace('\n', '\n * ')
    body = '\n\n'.join(
        overload for call in ROBOT_API + CODE_ONLY_METHODS
        for overload in _java_overloads(call))
    return _JAVA_ROBOT_HEAD.format(notice=notice) + body + '\n}\n'


_JAVA_GREIFOBJEKT = '''package edubotics;

import java.text.Normalizer;
import java.util.Locale;

/**
 * Eigener Objekt-Typ: anlegen, fertig.
 *
 * <pre>
 * Greifobjekt banane = new Greifobjekt("Banane", new int[] {{30, 31}}, 0.040, 0.015);
 * Robot.grasp(banane);
 * </pre>
 *
 * Der Name kommt aus dem Label: Kleinbuchstaben, ä wird ae, ß wird ss, alles
 * andere _ ("Rote Banane" wird rote_banane). Zwei optionale Zahlen am Ende
 * sind greiferSchliessenRad und anfahrhoeheM. Das Objekt wird beim Anlegen
 * für diesen Lauf beim Roboter angemeldet.
 *
 * {notice}
 */
public final class Greifobjekt {{

    private final String name;

    public Greifobjekt(String label, int[] tagIds, double hoeheM, double greiftiefeM) {{
        this(label, tagIds, hoeheM, greiftiefeM, null, null);
    }}

    public Greifobjekt(String label, int[] tagIds, double hoeheM, double greiftiefeM,
                       double greiferSchliessenRad) {{
        this(label, tagIds, hoeheM, greiftiefeM, Double.valueOf(greiferSchliessenRad), null);
    }}

    public Greifobjekt(String label, int[] tagIds, double hoeheM, double greiftiefeM,
                       double greiferSchliessenRad, double anfahrhoeheM) {{
        this(label, tagIds, hoeheM, greiftiefeM, Double.valueOf(greiferSchliessenRad),
             Double.valueOf(anfahrhoeheM));
    }}

    private Greifobjekt(String label, int[] tagIds, double hoeheM, double greiftiefeM,
                        Double greiferSchliessenRad, Double anfahrhoeheM) {{
        this.name = typeNameFor(label);
        RpcClient.call({method}, new Object[] {{{args}}}, {kind});
    }}

    // robot_api.type_name_for, spelled in Java (SmokeMain asserts the two
    // agree on the same table): NFC, the German letter pairs, lowercase, every
    // run of anything but a-z/0-9 one "_", none at either end, at most
    // TYPE_NAME_MAX_CHARS characters.
    static final int TYPE_NAME_MAX_CHARS = {max_chars};
    static final String TYPE_NAME_FALLBACK = "{fallback}";
    private static final String[][] GERMAN_PAIRS = {{{pairs}}};

    static String typeNameFor(String label) {{
        String text = Normalizer.normalize(String.valueOf(label), Normalizer.Form.NFC);
        for (String[] pair : GERMAN_PAIRS) {{
            text = text.replace(pair[0], pair[1]);
        }}
        text = stripUnderscores(text.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+", "_"));
        if (text.length() > TYPE_NAME_MAX_CHARS) {{
            text = stripUnderscores(text.substring(0, TYPE_NAME_MAX_CHARS));
        }}
        return text.isEmpty() ? TYPE_NAME_FALLBACK : text;
    }}

    private static String stripUnderscores(String text) {{
        int start = 0;
        int end = text.length();
        while (start < end && text.charAt(start) == '_') {{
            start++;
        }}
        while (end > start && text.charAt(end - 1) == '_') {{
            end--;
        }}
        return text.substring(start, end);
    }}

    /** Der Name, unter dem der Roboter diesen Typ kennt. */
    public String name() {{
        return name;
    }}
}}
'''


def render_java_greifobjekt() -> str:
    row = INTERNAL_METHODS_BY_NAME['register_object']
    java_of = {'name': 'this.name', 'label': 'label'}
    args = ', '.join(java_of.get(p.name, _java_camel(p.name)) for p in row.params)
    pairs = ', '.join(f'{{{_java_literal(a)}, {_java_literal(b)}}}' for a, b in _GERMAN_PAIRS)
    return _JAVA_GREIFOBJEKT.format(
        notice=_GENERATED_NOTICE.replace('\n', '\n * '),
        method=_java_literal(row.name), args=args, kind=_java_literal(row.budget),
        max_chars=TYPE_NAME_MAX_CHARS, fallback=TYPE_NAME_FALLBACK, pairs=pairs)


_JAVA_RPC_CLIENT = '''package edubotics;

import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.net.StandardProtocolFamily;
import java.net.UnixDomainSocketAddress;
import java.nio.ByteBuffer;
import java.nio.channels.ByteChannel;
import java.nio.channels.SocketChannel;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Der eine Client: Rahmen, Schlüssel, Aufruf-Bremse, Antwort-Auswertung.
 *
 * {notice}
 */
public final class RpcClient {{

    static final double MAX_CALLS_PER_S = {MAX_CALLS_PER_S};
    static final int BURST = {BURST};
    static final double PERCEPTION_MAX_PER_S = {PERCEPTION_MAX_PER_S};
    static final int PERCEPTION_BURST = {PERCEPTION_BURST};
    static final int MAX_FRAME_BYTES = {MAX_FRAME_BYTES};

    static final String SOCKET_ENV = "CODE_RPC_SOCKET";
    static final String TOKEN_ENV = "CODE_RUN_TOKEN";
    // On Windows the address in CODE_RPC_SOCKET is the run's named pipe.
    static final String PIPE_PREFIX = {PIPE_PREFIX};
    static final double PIPE_WAIT_S = {PIPE_WAIT_S};

    static final String NO_CONNECTION_DE =
        "Keine Verbindung zum Roboter — das Programm muss über Roboter Studio gestartet werden.";
    static final String CONNECTION_LOST_DE = "Die Verbindung zum Roboter ist abgebrochen.";
    static final String FRAME_TOO_BIG_DE = "Der Aufruf ist zu groß für den Roboter.";
    static final String BAD_REPLY_DE = "Der Roboter hat unverständlich geantwortet.";
    static final String NOT_A_GREIFZIEL_DE = {NOT_A_GREIFZIEL_DE};
    static final String NOT_SENDABLE_DE = {NOT_SENDABLE_DE};

    /** Der Roboter hat einen Aufruf abgelehnt; getMessage() ist die deutsche Meldung. */
    public static final class RobotError extends RuntimeException {{
        private static final long serialVersionUID = 1L;

        RobotError(String message) {{
            super(message);
        }}
    }}

    /** A token bucket that SLEEPS until a token is available (never drops). */
    private static final class Bucket {{
        private final double rate;
        private final double burst;
        private double tokens;
        private long lastNanos;

        Bucket(double rate, int burst) {{
            this.rate = rate;
            this.burst = burst;
            this.tokens = burst;
            this.lastNanos = System.nanoTime();
        }}

        synchronized void take() {{
            while (true) {{
                long now = System.nanoTime();
                tokens = Math.min(burst, tokens + (now - lastNanos) / 1e9 * rate);
                lastNanos = now;
                if (tokens >= 1.0) {{
                    tokens -= 1.0;
                    return;
                }}
                long waitMillis = (long) Math.ceil((1.0 - tokens) / rate * 1000.0);
                try {{
                    Thread.sleep(Math.max(1L, waitMillis));
                }} catch (InterruptedException e) {{
                    Thread.currentThread().interrupt();
                    return;
                }}
            }}
        }}
    }}

    private static final Object LOCK = new Object();
    private static final Bucket CALLS = new Bucket(MAX_CALLS_PER_S, BURST);
    private static final Bucket PERCEPTION = new Bucket(PERCEPTION_MAX_PER_S, PERCEPTION_BURST);
    private static ByteChannel channel;
    private static String socketPath;
    private static String token;
    private static long nextId;

    private RpcClient() {{
    }}

    /** Where to connect and how to greet; the launcher sets it, else the two environment variables. */
    static void configure(String path, String runToken) {{
        synchronized (LOCK) {{
            socketPath = path;
            token = runToken;
        }}
    }}

    private static void ensureConnected() {{
        if (channel != null) {{
            return;
        }}
        if (socketPath == null || token == null) {{
            socketPath = System.getenv(SOCKET_ENV);
            token = System.getenv(TOKEN_ENV);
        }}
        if (socketPath == null || token == null) {{
            throw new RobotError(NO_CONNECTION_DE);
        }}
        try {{
            channel = open(socketPath);
        }} catch (IOException | UnsupportedOperationException e) {{
            throw new RobotError(NO_CONNECTION_DE);
        }}
        call("__hello", new Object[] {{token}}, "call");
    }}

    private static ByteChannel open(String address) throws IOException {{
        if (!address.startsWith(PIPE_PREFIX)) {{
            SocketChannel ch = SocketChannel.open(StandardProtocolFamily.UNIX);
            ch.connect(UnixDomainSocketAddress.of(address));
            return ch;
        }}
        long start = System.nanoTime();
        while (true) {{
            try {{
                return new RandomAccessFile(address, "rw").getChannel();
            }} catch (FileNotFoundException e) {{
                // The one exception for every reason, a pipe whose instances
                // are all taken for a moment among them.
                if ((System.nanoTime() - start) / 1e9 >= PIPE_WAIT_S) {{
                    // For the log: the student reads no stderr.
                    System.err.println("the robot's pipe does not open: " + e.getMessage());
                    throw e;
                }}
            }}
            try {{
                Thread.sleep(10);
            }} catch (InterruptedException e) {{
                Thread.currentThread().interrupt();
                throw new IOException(e);
            }}
        }}
    }}

    private static void rateFloor(String kind) {{
        CALLS.take();
        if ("perception".equals(kind)) {{
            PERCEPTION.take();
        }}
    }}

    static Object call(String method, Object[] args, String kind) {{
        Map<String, Object> reply;
        synchronized (LOCK) {{
            ensureConnected();
            rateFloor(kind);
            nextId++;
            Map<String, Object> request = new LinkedHashMap<>();
            request.put("id", nextId);
            request.put("m", method);
            request.put("a", Arrays.asList(args));
            byte[] frame = encodeFrame(request);
            try {{
                writeFully(ByteBuffer.wrap(frame));
                reply = EduJson.asObject(readFrame());
            }} catch (IOException e) {{
                close();
                throw new RobotError(CONNECTION_LOST_DE);
            }} catch (RobotError e) {{
                // A reply that cannot be read ends that connection: the next
                // call connects again with the run's token instead of writing
                // into a dead socket.
                close();
                throw e;
            }}
        }}
        if (Boolean.TRUE.equals(reply.get("ok"))) {{
            return reply.get("r");
        }}
        Object e = reply.get("e");
        throw new RobotError(e == null ? BAD_REPLY_DE : String.valueOf(e));
    }}

    /**
     * u32 big-endian length + the JSON object as UTF-8 (umlauts raw, compact).
     * An argument EduJson cannot write is the German NOT_SENDABLE_DE, before
     * any byte is sent.
     */
    static byte[] encodeFrame(Object obj) {{
        String text;
        try {{
            text = EduJson.encode(obj);
        }} catch (IllegalArgumentException e) {{
            throw new RobotError(NOT_SENDABLE_DE);
        }}
        byte[] body = text.getBytes(StandardCharsets.UTF_8);
        if (body.length > MAX_FRAME_BYTES) {{
            throw new RobotError(FRAME_TOO_BIG_DE);
        }}
        ByteBuffer out = ByteBuffer.allocate(4 + body.length);
        out.putInt(body.length);
        out.put(body);
        return out.array();
    }}

    private static void writeFully(ByteBuffer buf) throws IOException {{
        while (buf.hasRemaining()) {{
            channel.write(buf);
        }}
    }}

    private static ByteBuffer readExact(int n) throws IOException {{
        ByteBuffer buf = ByteBuffer.allocate(n);
        while (buf.hasRemaining()) {{
            if (channel.read(buf) < 0) {{
                throw new IOException("closed");
            }}
        }}
        buf.flip();
        return buf;
    }}

    private static Object readFrame() throws IOException {{
        int length = readExact(4).getInt();
        if (length < 0 || length > MAX_FRAME_BYTES) {{
            throw new RobotError(BAD_REPLY_DE);
        }}
        ByteBuffer body = readExact(length);
        String text = StandardCharsets.UTF_8.decode(body).toString();
        Object reply;
        try {{
            reply = EduJson.decode(text);
        }} catch (IllegalArgumentException e) {{
            throw new RobotError(BAD_REPLY_DE);
        }}
        if (!(reply instanceof Map)) {{
            throw new RobotError(BAD_REPLY_DE);
        }}
        return reply;
    }}

    static void close() {{
        ByteChannel ch;
        synchronized (LOCK) {{
            ch = channel;
            channel = null;
        }}
        if (ch != null) {{
            try {{
                ch.close();
            }} catch (IOException e) {{
                // nothing left to do with a socket that will not close
            }}
        }}
    }}

    static boolean asBoolean(Object r) {{
        return Boolean.TRUE.equals(r);
    }}

    static long asLong(Object r) {{
        if (r instanceof Number) {{
            return ((Number) r).longValue();
        }}
        throw new RobotError(BAD_REPLY_DE);
    }}

    static int asInt(Object r) {{
        return (int) asLong(r);
    }}

    /** The wire handle of a Greifziel; a null one (find found nothing) is refused here, in German. */
    static long handleOf(Robot.Greifziel ziel) {{
        if (ziel == null) {{
            throw new RobotError(NOT_A_GREIFZIEL_DE);
        }}
        return ziel.handle();
    }}

    static String asString(Object r) {{
        if (r instanceof String) {{
            return (String) r;
        }}
        throw new RobotError(BAD_REPLY_DE);
    }}

    // ── zeige(): bounded, JSON-safe renderings of a shown value ─────────────

    static final int SHOWN_MAX_ITEMS = {SHOWN_MAX_ITEMS};
    static final int SHOWN_MAX_DEPTH = {SHOWN_MAX_DEPTH};
    static final int SHOWN_MAX_CHARS = {SHOWN_TEXT_MAX_CHARS};
    // A value's texts and nodes share ONE character budget (the Python stub's
    // _SHOWN_BUDGET_CHARS; every node costs at least 4): fifty long texts or
    // a nested array must not become a frame the robot cannot take — or one
    // over MAX_FRAME_BYTES, refused in the student's own program.
    static final int SHOWN_BUDGET_CHARS = {SHOWN_BUDGET_CHARS};
    static final String SHOWN_CUT = "…";
    // What a value whose own code failed shows (the Python stub's '<?>').
    static final String SHOWN_UNREADABLE = "<?>";
    // JavaScript reads a JSON number as a double: past ±2^53 it silently
    // rounds. Like the Python stub, a whole number beyond that is SENT as a
    // double, so what the student sees is that double — the number's size,
    // not its exact last digits (review round 5, nd3).
    static final long SHOWN_BIG_INT = 1L << 53;
    // More bits than this: more than SHOWN_MAX_CHARS decimal digits, shown
    // as SHOWN_TOO_BIG without building its text (nd2).
    static final int SHOWN_BIG_BITS = {SHOWN_BIG_BITS};
    static final String SHOWN_TOO_BIG = "{SHOWN_TOO_BIG_DE}";

    static Object shownDouble(double v) {{
        if (Double.isNaN(v) || Double.isInfinite(v)) {{
            return String.valueOf(v);
        }}
        return v;
    }}

    static Object shownLong(long v) {{
        if (v >= -SHOWN_BIG_INT && v <= SHOWN_BIG_INT) {{
            return v;
        }}
        return (double) v;
    }}

    static Object shownObject(Object o) {{
        return shownValue(o, 0, new int[] {{SHOWN_BUDGET_CHARS}});
    }}

    // Robot.log: a String passes whole up to textMax characters (the robot
    // writes at most that many); any other value is rendered like zeige's.
    static Object shownObject(Object o, int textMax) {{
        if (o instanceof String) {{
            String s = (String) o;
            return s.length() > textMax ? s.substring(0, textMax) : s;
        }}
        return shownObject(o);
    }}

    // One node of a shown value, charged to the shared budget like the
    // Python stub's _shown_part. NEVER throws into the student's program:
    // a toString() or an iterator of the student's that fails — with any
    // exception, a ConcurrentModificationException included (review round
    // 4, nc1), or with any Error, an AssertionError included (round 5, nd2)
    // — shows "<?>", like the Python stub. Only the JVM's own failures
    // (VirtualMachineError: out of memory, an internal error) go on, except
    // a StackOverflowError, which a self-referencing structure's toString()
    // ends in.
    static Object shownValue(Object o, int depth, int[] budget) {{
        try {{
            return shownNode(o, depth, budget);
        }} catch (StackOverflowError e) {{
            return SHOWN_UNREADABLE;
        }} catch (VirtualMachineError e) {{
            throw e;
        }} catch (Throwable e) {{
            return SHOWN_UNREADABLE;
        }}
    }}

    // EVERY array type (int[], long[], String[], char[], Object[], an array
    // of arrays …) and every Iterable is a JSON list — at most
    // SHOWN_MAX_ITEMS items and SHOWN_MAX_DEPTH levels, cut with "…" — never
    // the JVM's "[J@1b6d3586" (review round 3, nb6). A Map is a JSON object
    // of at most SHOWN_MAX_ITEMS entries (key: its text, at most 100
    // characters, like the Python stub's str(k)[:100]), cut with a "…" key —
    // never its toString(), which built the whole text of a map of millions
    // of entries first (review round 5, nd2); a CharSequence is cut BEFORE
    // it is turned into text. A Path is its text, not the Iterable of its
    // name parts; a whole number past ±2^53 a double; a BigInteger or
    // BigDecimal too big for a double its own text, never "Infinity"
    // (review round 4, nc1/nc2) — and past SHOWN_BIG_BITS, SHOWN_TOO_BIG,
    // decided on its bit length before any conversion (nd2).
    static Object shownNode(Object o, int depth, int[] budget) {{
        if (budget[0] <= 0) {{
            return SHOWN_CUT;
        }}
        budget[0] -= 4;
        if (o == null || o instanceof Boolean || o instanceof Integer
                || o instanceof Short || o instanceof Byte) {{
            return o;
        }}
        if (o instanceof Long) {{
            return shownLong((Long) o);
        }}
        if (o instanceof String) {{
            return shownText((String) o, budget);
        }}
        if (o instanceof Character) {{
            return String.valueOf(o);
        }}
        if (o instanceof java.math.BigInteger) {{
            java.math.BigInteger big = (java.math.BigInteger) o;
            if (big.bitLength() < 63) {{
                return shownLong(big.longValue());
            }}
            if (big.bitLength() > SHOWN_BIG_BITS) {{
                return shownText(SHOWN_TOO_BIG, budget);
            }}
            double d = big.doubleValue();
            return Double.isInfinite(d) ? shownText(big.toString(), budget) : d;
        }}
        if (o instanceof java.math.BigDecimal) {{
            java.math.BigDecimal dec = (java.math.BigDecimal) o;
            if (dec.unscaledValue().bitLength() > SHOWN_BIG_BITS) {{
                return shownText(SHOWN_TOO_BIG, budget);
            }}
            double d = dec.doubleValue();
            return Double.isInfinite(d) ? shownText(dec.toString(), budget) : d;
        }}
        if (o instanceof Number) {{
            return shownDouble(((Number) o).doubleValue());
        }}
        if (o instanceof java.nio.file.Path) {{
            return shownText(o.toString(), budget);
        }}
        if (o instanceof CharSequence) {{
            CharSequence cs = (CharSequence) o;
            int n = Math.max(0, Math.min(cs.length(), Math.min(SHOWN_MAX_CHARS, budget[0])));
            return shownText(cs.subSequence(0, n).toString(), budget);
        }}
        if (o instanceof Map) {{
            if (depth >= SHOWN_MAX_DEPTH) {{
                return SHOWN_CUT;
            }}
            Map<String, Object> out = new LinkedHashMap<>();
            boolean cut = false;
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) o).entrySet()) {{
                if (out.size() >= SHOWN_MAX_ITEMS || budget[0] <= 0) {{
                    cut = true;
                    break;
                }}
                String key = String.valueOf(entry.getKey());
                key = key.substring(0, Math.min(key.length(), 100));
                budget[0] -= key.length();
                out.put(key, shownValue(entry.getValue(), depth + 1, budget));
            }}
            if (cut) {{
                out.put(SHOWN_CUT, null);
            }}
            return out;
        }}
        boolean array = o.getClass().isArray();
        if (array || o instanceof Iterable) {{
            if (depth >= SHOWN_MAX_DEPTH) {{
                return SHOWN_CUT;
            }}
            List<Object> out = new java.util.ArrayList<>();
            if (array) {{
                int n = java.lang.reflect.Array.getLength(o);
                for (int i = 0; i < n; i++) {{
                    if (out.size() >= SHOWN_MAX_ITEMS || budget[0] <= 0) {{
                        out.add(SHOWN_CUT);
                        break;
                    }}
                    out.add(shownValue(java.lang.reflect.Array.get(o, i), depth + 1, budget));
                }}
            }} else {{
                for (Object item : (Iterable<?>) o) {{
                    if (out.size() >= SHOWN_MAX_ITEMS || budget[0] <= 0) {{
                        out.add(SHOWN_CUT);
                        break;
                    }}
                    out.add(shownValue(item, depth + 1, budget));
                }}
            }}
            return out;
        }}
        return shownText(String.valueOf(o), budget);
    }}

    static String shownText(String s, int[] budget) {{
        int n = Math.max(0, Math.min(s.length(), Math.min(SHOWN_MAX_CHARS, budget[0])));
        budget[0] -= n;
        return s.substring(0, n);
    }}

    static double[] asPoint(Object r) {{
        if (r == null) {{
            return null;
        }}
        List<Object> items = EduJson.asArray(r);
        if (items.size() != 3) {{
            throw new RobotError(BAD_REPLY_DE);
        }}
        double[] out = new double[3];
        for (int i = 0; i < 3; i++) {{
            Object v = items.get(i);
            if (!(v instanceof Number)) {{
                throw new RobotError(BAD_REPLY_DE);
            }}
            out[i] = ((Number) v).doubleValue();
        }}
        return out;
    }}
}}
'''


def render_java_rpc_client() -> str:
    limits = dataclasses.asdict(RPC_LIMITS)
    return _JAVA_RPC_CLIENT.format(
        notice=_GENERATED_NOTICE.replace('\n', '\n * '),
        MAX_CALLS_PER_S=_java_literal(limits['MAX_CALLS_PER_S']),
        BURST=_java_literal(limits['BURST']),
        PERCEPTION_MAX_PER_S=_java_literal(limits['PERCEPTION_MAX_PER_S']),
        PERCEPTION_BURST=_java_literal(limits['PERCEPTION_BURST']),
        MAX_FRAME_BYTES=_java_literal(limits['MAX_FRAME_BYTES']),
        PIPE_PREFIX=_java_literal(_PIPE_PREFIX),
        PIPE_WAIT_S=_java_literal(_PIPE_WAIT_S),
        SHOWN_TEXT_MAX_CHARS=_java_literal(1000),
        SHOWN_BUDGET_CHARS=_java_literal(_SHOWN_BUDGET_CHARS),
        SHOWN_MAX_DEPTH=_java_literal(_SHOWN_MAX_DEPTH),
        SHOWN_MAX_ITEMS=_java_literal(_SHOWN_MAX_ITEMS),
        SHOWN_BIG_BITS=_java_literal(_SHOWN_BIG_BITS),
        SHOWN_TOO_BIG_DE=_SHOWN_TOO_BIG_DE,
        NOT_A_GREIFZIEL_DE=_java_literal(NOT_A_GREIFZIEL_DE),
        NOT_SENDABLE_DE=_java_literal(NOT_SENDABLE_DE),
    )


def render_java_files() -> dict[str, str]:
    return {
        'Robot.java': render_java_robot(),
        'Greifobjekt.java': render_java_greifobjekt(),
        'RpcClient.java': render_java_rpc_client(),
    }


# ── JSON ──────────────────────────────────────────────────────────────────

def _param_json(p: ApiParam) -> dict[str, Any]:
    out: dict[str, Any] = {'name': p.name, 'kind': p.kind, 'arg_key': p.arg_key,
                           'required': p.required}
    if not p.required:
        out['default'] = p.default
    for key in ('lo', 'hi', 'max_len', 'pattern'):
        value = getattr(p, key)
        if value is not None:
            out[key] = value
    if p.lo_open:
        out['lo_open'] = True
    if p.nullable:
        out['nullable'] = True
    if p.asset is not None:
        out['asset'] = p.asset
    return out


def _call_json(c: ApiCall) -> dict[str, Any]:
    out: dict[str, Any] = {
        'name': c.name,
        'java_name': c.java_name,
        'block_type': c.block_type,
        'table': c.table,
        'budget': c.budget,
        'returns': c.returns,
        'doc_de': c.doc_de,
    }
    # The block's tooltip (blocks/*.js reads it): only rows that HAVE a block.
    if c.doc_de_block:
        out['doc_de_block'] = c.doc_de_block
    out['params'] = [_param_json(p) for p in c.params]
    return out


def export_json() -> str:
    """The editor's copy: names, Java names, params, docs, returns, limits."""
    limits: dict[str, Any] = dict(dataclasses.asdict(RPC_LIMITS))
    limits.update(CODE_PROJECT_LIMITS)
    doc = {
        'generated_by': 'physical_ai_server/workflow/robot_api.py',
        'methods': [_call_json(c) for c in ROBOT_API + CODE_ONLY_METHODS],
        'internal': [_call_json(c) for c in INTERNAL_METHODS],
        'limits': limits,
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + '\n'


# ── The Methoden column's JSON (robot_api_docs.json) ──────────────────────

# What a value row's example declares its variable as, in Java.
_JAVA_DOC_TYPE = {
    'bool': 'boolean',
    'int': 'int',
    'point': 'double[]',
    'name': 'String',
    'ziel': 'Robot.Greifziel',
}


def _java_doc_type(jtype: str) -> str:
    """A Java type as a student writes it outside the class: the nested
    Greifziel is ``Robot.Greifziel``."""
    return 'Robot.Greifziel' if jtype == 'Greifziel' else jtype


def _example_literal(kind: str, value: Any, language: str) -> str:
    """One example argument as source text, by the parameter's KIND (C9:
    ``JSON.parse`` turns ``440.0`` into ``440``, so code/methodDocs.js renders
    by kind too, and test/test_robot_api_docs + methodDocs.test.js hold the two
    renderings equal)."""
    if isinstance(value, ExampleCall):
        row = ROBOT_API_BY_NAME[value.name]
        inner = ', '.join(
            _example_literal(p.kind, v, language) for p, v in zip(row.params, value.args))
        if language == 'python':
            return f'robot.{row.name}({inner})'
        return f'Robot.{row.java_name}({inner})'
    if kind == 'float':
        return repr(float(value))
    if kind == 'int':
        return str(int(value))
    if kind in ('str', 'text', 'obj'):
        return json.dumps(value, ensure_ascii=False)
    if kind == 'target':
        return _example_literal('str' if isinstance(value, str) else 'point', value, language)
    if kind == 'point':
        inner = ', '.join(repr(float(v)) for v in value)
        return f'[{inner}]' if language == 'python' else f'new double[] {{{inner}}}'
    if kind == 'bool':
        if language == 'python':
            return 'True' if value else 'False'
        return 'true' if value else 'false'
    if kind == 'value':
        if isinstance(value, bool):
            return _example_literal('bool', value, language)
        if isinstance(value, int):
            return _example_literal('int', value, language)
        if isinstance(value, float):
            return _example_literal('float', value, language)
        if isinstance(value, str):
            return _example_literal('str', value, language)
    raise ValueError(f'no example literal for {kind} {value!r}')


def _example_line(call: ApiCall, language: str) -> str:
    """The row's example as ONE line of the student's program."""
    args = ', '.join(
        _example_literal(p.kind, v, language) for p, v in zip(call.params, call.example))
    if language == 'python':
        line = f'robot.{call.name}({args})'
        return f'{call.example_var} = {line}' if call.table == 'value' else line
    line = f'Robot.{call.java_name}({args});'
    if call.table == 'value':
        return f'{_JAVA_DOC_TYPE[call.returns]} {call.example_var} = {line}'
    return line


def _java_signature(call: ApiCall, spec: JavaOverload) -> str:
    params = ', '.join(f'{_java_doc_type(jtype)} {jname}' for jtype, jname in spec.params)
    return f'{_java_doc_type(spec.ret_type)} Robot.{call.java_name}({params})'


def _param_doc_json(p: ApiParam) -> dict[str, Any]:
    out = _param_json(p)
    out['java_name'] = _java_camel(p.name)
    out['doc_de'] = p.doc_de
    return out


def _method_doc_json(c: ApiCall) -> dict[str, Any]:
    out: dict[str, Any] = {
        'name': c.name,
        'java_name': c.java_name,
        'block_type': c.block_type,
        'table': c.table,
        'returns': c.returns,
        'doc_de': c.doc_de,
    }
    if c.doc_de_java:
        out['doc_de_java'] = c.doc_de_java
    if c.returns_de:
        out['returns_de'] = c.returns_de
    out['params'] = [_param_doc_json(p) for p in c.params]
    out['signature_py'] = f'robot.{c.name}({_py_signature(c)})'
    out['signatures_java'] = [_java_signature(c, s) for s in _java_overload_specs(c)]
    out['example'] = {
        'args': [{'call': a.name, 'args': list(a.args)} if isinstance(a, ExampleCall) else a
                 for a in c.example],
        'var': c.example_var or None,
    }
    out['example_py'] = _example_line(c, 'python')
    out['example_java'] = _example_line(c, 'java')
    return out


def export_docs_json() -> str:
    """The Methoden column's copy: every PUBLIC row with its parameter docs,
    signatures (Python one, Java every overload), what it returns, and an
    example line in both languages; plus the two types. Loaded lazily by the
    editor (code/methodDocs.js) — never by the entry bundle."""
    doc = {
        'generated_by': 'physical_ai_server/workflow/robot_api.py::export_docs_json',
        'methods': [_method_doc_json(c) for c in ROBOT_API + CODE_ONLY_METHODS],
        'types': [
            {
                'name': t.name,
                'java_name': t.java_name,
                'doc_de': t.doc_de,
                'example_py': t.example_py,
                'example_java': t.example_java,
            }
            for t in TYPE_DOCS
        ],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + '\n'


def render_all() -> dict[str, str]:
    """Every generated artifact, keyed by repo-relative path."""
    java = render_java_files()
    return {
        GENERATED_PATHS['python_stub']: render_python_stub(),
        GENERATED_PATHS['java_robot']: java['Robot.java'],
        GENERATED_PATHS['java_greifobjekt']: java['Greifobjekt.java'],
        GENERATED_PATHS['java_rpc_client']: java['RpcClient.java'],
        GENERATED_PATHS['json']: export_json(),
        GENERATED_PATHS['docs_json']: export_docs_json(),
    }
