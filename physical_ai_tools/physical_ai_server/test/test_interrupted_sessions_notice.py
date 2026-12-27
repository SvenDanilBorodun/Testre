"""F1 (2026-12-11): the node's one-shot notice about interrupted recordings.

A crash marker beside a dataset means its last session never finished. Since
every committed episode is checkpointed, such a dataset is usually intact, and
the Daten service's boot judgement removes the marker of every intact one a few
seconds after the boot. So the notice reads the markers when it is PUBLISHED
(a browser subscribed), not when the node booted: it names only the datasets
still marked, in record_texts_de's sentence (never „unvollständig … löschen“),
says nothing when none is left, and never names the dataset this node is
recording into right now.

``physical_ai_server.py`` imports rclpy and cannot be imported in CI; the two
methods are extracted by ``ast`` and executed on a stub node, the pattern of
``test_boot_init.py``.
"""

from __future__ import annotations

import ast
from pathlib import Path
import types

from physical_ai_server.data_processing import record_texts_de

_SERVER_PY = Path(__file__).resolve().parents[1] / 'physical_ai_server' / 'physical_ai_server.py'
_METHODS = ('_interrupted_session_names', '_stale_session_poll', '_destroy_stale_notice_timer')


class _Status:
    READY = 0

    def __init__(self):
        self.phase = None
        self.error = ''


def _load():
    tree = ast.parse(_SERVER_PY.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'PhysicalAIServer')
    found = {f.name: f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name in _METHODS}
    assert set(found) == set(_METHODS), sorted(found)
    module = ast.Module(body=list(found.values()), type_ignores=[])
    ns = {'TaskStatus': _Status, 'record_texts_de': record_texts_de}
    exec(compile(module, str(_SERVER_PY), 'exec'), ns)
    return {name: ns[name] for name in _METHODS}


def _node(root, subscribers=1):
    published = []
    node = types.SimpleNamespace(
        DEFAULT_SAVE_ROOT_PATH=root, _STALE_NOTICE_POLL_MAX_ATTEMPTS=60, _stale_notice_poll_attempts=0,
        _stale_notice_timer=types.SimpleNamespace(cancel=lambda: None), on_recording=False, data_manager=None,
        destroy_timer=lambda t: None, get_logger=lambda: types.SimpleNamespace(info=lambda *a: None),
        communicator=types.SimpleNamespace(
            status_publisher=types.SimpleNamespace(get_subscription_count=lambda: subscribers),
            publish_status=lambda status: published.append(status)))
    for name, fn in _load().items():
        setattr(node, name, types.MethodType(fn, node))
    return node, published


def _mark(root, ns, name):
    (root / ns).mkdir(parents=True, exist_ok=True)
    (root / ns / f'{name}.session.json').write_text('{}', encoding='utf-8')


def test_the_markers_still_there_when_a_browser_subscribes_are_named(tmp_path):
    _mark(tmp_path, 'lena', 'omx_f_a')
    _mark(tmp_path, 'lena', 'omx_f_b')
    node, published = _node(tmp_path)
    (tmp_path / 'lena' / 'omx_f_a.session.json').unlink()          # the boot judgement found it intact
    node._stale_session_poll()
    assert [s.error for s in published] == [record_texts_de.interrupted_sessions_de('omx_f_b')]
    assert node._stale_notice_timer is None


def test_nothing_is_said_when_the_boot_judgement_cleared_every_marker(tmp_path):
    _mark(tmp_path, 'lena', 'omx_f_a')
    node, published = _node(tmp_path)
    (tmp_path / 'lena' / 'omx_f_a.session.json').unlink()
    node._stale_session_poll()
    assert published == []
    assert node._stale_notice_timer is None


def test_no_browser_yet_waits(tmp_path):
    _mark(tmp_path, 'lena', 'omx_f_a')
    node, published = _node(tmp_path, subscribers=0)
    node._stale_session_poll()
    assert published == [] and node._stale_notice_timer is not None


def test_what_a_dead_edit_brought_back_is_named(tmp_path):
    node, published = _node(tmp_path)
    node.daten = types.SimpleNamespace(boot_judged=True, lost_at_boot=[], back_at_boot=['omx_f_a', 'omx_f_a_2'])
    node._stale_session_poll()
    assert [s.error for s in published] == ['Im Tab Daten war eine Bearbeitung mittendrin abgebrochen. Wieder da: omx_f_a, '
                                            'omx_f_a_2. Darin können auch Episoden sein, die du gelöscht hattest oder die noch in '
                                            'einem anderen Datensatz liegen.']


def test_an_episode_the_boot_had_to_take_back_is_named(tmp_path):
    """A hard end inside a save (2026-12-23): the dataset is whole again without it, and nobody said so. The notice waits
    for the judgement: before it nobody knows, and a marker it is about to clear would send the student to „Reparieren“."""
    _mark(tmp_path, 'lena', 'omx_f_a')
    node, published = _node(tmp_path)
    node.daten = types.SimpleNamespace(boot_judged=False, lost_at_boot=[])
    node._stale_session_poll()
    assert published == [] and node._stale_notice_timer is not None
    node.daten = types.SimpleNamespace(boot_judged=True, lost_at_boot=['omx_f_b'])
    node._stale_session_poll()
    assert [s.error for s in published] == [
        f"{record_texts_de.last_episode_lost_de('omx_f_b')} {record_texts_de.interrupted_sessions_de('omx_f_a')}"]


def test_the_dataset_being_recorded_is_never_named(tmp_path):
    _mark(tmp_path, 'lena', 'omx_f_a')
    _mark(tmp_path, 'lena', 'omx_f_live')
    node, published = _node(tmp_path)
    node.on_recording = True
    node.data_manager = types.SimpleNamespace(_save_path=tmp_path / 'lena' / 'omx_f_live')
    assert node._interrupted_session_names() == ['omx_f_a']
    node._stale_session_poll()
    assert [s.error for s in published] == [record_texts_de.interrupted_sessions_de('omx_f_a')]


def test_the_sentence_points_to_the_repair_never_to_deleting(tmp_path):
    text = record_texts_de.interrupted_sessions_de('omx_f_a')
    assert '„Reparieren“' in text and 'Tab Daten' in text
    assert 'löschen' not in text and 'unvollständig' not in text
