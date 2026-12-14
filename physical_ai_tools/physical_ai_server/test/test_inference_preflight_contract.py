"""``_preflight_contract``: the Cloud-Inferenz pre-flight checks (spec §5.4).

The checks moved VERBATIM out of the local START_INFERENCE branch (removed with local inference,
spec C, C4-02) into one method the cloud path calls twice: the summary-free checks at the start,
the policy's own (``_cloud_preflight`` against ``ready.policy``) once the server is ready. The five
sentences below are literals copied from ``main`` @ a135bdde BEFORE the refactor (concatenation
boundaries included); a drift fails here.

physical_ai_server.py imports rclpy, so the methods are exec'd from the AST onto stubs
(the test_record_command_dispatch.py idiom).
"""

from __future__ import annotations

import ast
import textwrap
import types
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1] / 'physical_ai_server'
_SERVER_PY = _ROOT / 'physical_ai_server.py'
_PARAM_UTILS = _ROOT / 'utils' / 'parameter_utils.py'

# ── main @ a135bdde, rendered ────────────────────────────────────────────────
TASK_DE = ('Dieses Modell benötigt eine Aufgabenanweisung (z. B. „Greife den roten Würfel"). '
           'Bitte das Feld „Aufgabenanweisung" ausfüllen und erneut starten.')
CAMS_SIND_DE = ('Dieses Modell erwartet die Kamera(s) wrist — verfügbar sind: gripper, scene. '
                'Bitte Kameras prüfen („Hardware neu erkennen") und erneut starten.')
CAMS_IST_DE = ('Dieses Modell erwartet die Kamera(s) gripper, wrist — verfügbar ist: scene. '
               'Bitte Kameras prüfen („Hardware neu erkennen") und erneut starten.')
CAMS_KEINE_DE = ('Dieses Modell erwartet die Kamera(s) scene — verfügbar sind: keine. '
                 'Bitte Kameras prüfen („Hardware neu erkennen") und erneut starten.')
FPS0_DE = ('Ungültige fps-Einstellung (0). Bitte im Inferenz-Panel eine gültige Bildrate setzen '
           '(z. B. 30) und erneut starten.')
FPS_MISMATCH_DE = ('Dieses Modell wurde mit 30 fps trainiert, die Inferenz ist auf 15 fps eingestellt. '
                   'Bitte die fps im Inferenz-Panel auf 30 setzen und erneut starten.')
RECORD_MODE_DE = ('Aufnahme während der Inferenz wird derzeit nicht unterstützt. Bitte den '
                  'Aufnahme-Modus im Inferenz-Panel deaktivieren und erneut starten.')


def _exec_functions(path, names, ns):
    source = path.read_text(encoding='utf-8')
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name in names:
            exec(compile(textwrap.dedent(ast.get_source_segment(source, node)), str(path), 'exec'), ns)  # noqa: S102
    missing = [n for n in names if n not in ns]
    assert not missing, missing
    return ns


_UTILS = _exec_functions(_PARAM_UTILS, ('parse_topic_list_with_names',), {})


_NS = _exec_functions(_SERVER_PY, ('_preflight_contract', '_available_camera_names'), {
    'parse_topic_list_with_names': _UTILS['parse_topic_list_with_names'],
})
PREFLIGHT = _NS['_preflight_contract']


def _task(instr=('',), fps=30, record=False):
    return types.SimpleNamespace(task_instruction=list(instr), fps=fps, record_inference_mode=record,
                                 policy_path='/root/.cache/huggingface/hub/x', task_type='inference')


def _summary(cams=('gripper', 'scene'), requires_task=False, trained_fps=None):
    return {'policy_type': 'act', 'expected_cameras': list(cams), 'requires_task': requires_task,
            'trained_fps': trained_fps}


AVAIL = {'gripper', 'scene'}


def test_five_sentences_byte_identical_with_head():
    cases = [
        (_summary(requires_task=True), _task(instr=('  ',)), AVAIL, TASK_DE,
         'Pre-flight: language-conditioned policy started without a task instruction'),
        (_summary(cams=('gripper', 'scene', 'wrist')), _task(), AVAIL, CAMS_SIND_DE,
         "Camera contract pre-flight failed: model expects ['gripper', 'scene', 'wrist'], "
         "available ['gripper', 'scene']"),
        (_summary(cams=('gripper', 'scene', 'wrist')), _task(), {'scene'}, CAMS_IST_DE, None),
        (_summary(cams=('scene',)), _task(), set(), CAMS_KEINE_DE, None),
        (_summary(), _task(fps=0), AVAIL, FPS0_DE, 'Pre-flight: fps <= 0'),
        (_summary(trained_fps=30), _task(fps=15), AVAIL, FPS_MISMATCH_DE,
         'Pre-flight: fps mismatch (trained 30, requested 15.0)'),
        (_summary(), _task(record=True), AVAIL, RECORD_MODE_DE,
         'Pre-flight: record_inference_mode requested but the inference timer has no record() path'),
    ]
    for summary, task, avail, sentence, log in cases:
        got = PREFLIGHT(None, summary, task, avail)
        assert got is not None
        assert got[0] == sentence
        if log is not None:
            assert got[1] == log
    assert PREFLIGHT(None, _summary(trained_fps=30), _task(fps=30.4), AVAIL) is None
    assert PREFLIGHT(None, _summary(trained_fps=None), _task(fps=15), AVAIL) is None
    assert PREFLIGHT(None, _summary(requires_task=True), _task(instr=('Greife',)), AVAIL) is None


def test_check_order():
    every = (_summary(cams=('wrist',), requires_task=True, trained_fps=30),
             _task(instr=('',), fps=0, record=True))
    assert PREFLIGHT(None, every[0], every[1], AVAIL)[0] == TASK_DE
    s = _summary(cams=('wrist',), trained_fps=30)
    assert PREFLIGHT(None, s, _task(fps=0, record=True), {'scene'})[0].startswith(
        'Dieses Modell erwartet die Kamera(s) wrist')
    assert PREFLIGHT(None, _summary(trained_fps=30), _task(fps=0, record=True), AVAIL)[0] == FPS0_DE
    assert PREFLIGHT(None, _summary(trained_fps=30), _task(fps=15, record=True), AVAIL)[0] == FPS_MISMATCH_DE
    assert PREFLIGHT(None, _summary(trained_fps=30), _task(fps=30, record=True), AVAIL)[0] == RECORD_MODE_DE


def test_summary_none_runs_only_summary_free_checks():
    # the cloud start, before `ready` exists: no camera, task or trained-fps check
    assert PREFLIGHT(None, None, _task(instr=('',)), set()) is None
    assert PREFLIGHT(None, None, _task(fps=0), set())[0] == FPS0_DE
    assert PREFLIGHT(None, None, _task(record=True), set())[0] == RECORD_MODE_DE
    assert PREFLIGHT(None, None, _task(fps=0, record=True), set())[0] == FPS0_DE


def test_available_camera_names():
    names = _NS['_available_camera_names']
    node = types.SimpleNamespace(params={'camera_topic_list': ['gripper:/gripper/image_raw/compressed',
                                                               'scene:/scene/image_raw/compressed']})
    assert names(node) == {'gripper', 'scene'}
    assert names(types.SimpleNamespace(params=None)) == set()


def test_the_sentences_live_only_in_preflight_contract_and_the_cloud_calls_it():
    source = _SERVER_PY.read_text(encoding='utf-8')
    for fragment in ('Dieses Modell benötigt eine Aufgabenanweisung',
                     'Dieses Modell erwartet die Kamera(s) ',
                     'Ungültige fps-Einstellung (0).',
                     'fps trainiert, die ',
                     'Aufnahme während der Inferenz wird derzeit '):
        assert source.count(fragment) == 1, fragment
    tree = ast.parse(source)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_preflight_contract')
    seg = ast.get_source_segment(source, fn)
    assert 'Dieses Modell benötigt eine Aufgabenanweisung' in seg
    callers = sorted(f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
                     for n in ast.walk(f) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Attribute) and n.func.attr == '_preflight_contract')
    assert callers == ['_cloud_preflight', 'start_cloud_inference_callback']
