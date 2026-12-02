# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The record rule, wired (release 2.41.6, SPEC-2.41.6 WP-3c).

Per START in collection mode the node reads ``EDUBOTICS_RECORD_RULE`` once
(``record_rule.rule_from_env``: ``phase`` is the one-variable rollback, anything
else, unset included, is ``grid``), builds ``GridSampler`` or ``SlotSampler`` and
injects the rule into the DataManager (which stamps and judges datasets by it).
The ``capture take`` log line names the rule and each camera's ``arrival - t``
spread (``delay_ms``). The variable is forwarded on ``physical_ai_server`` in the
student, the opi and the twin compose, default ``grid``.

``physical_ai_server.py`` imports rclpy, so its functions are exec'd from the AST
with the REAL samplers and ``record_rule`` in the namespace.
"""

from __future__ import annotations

import ast
import json
import textwrap
import types
from pathlib import Path

import pytest

from physical_ai_server import record_rule
from physical_ai_server.communication import capture_timeline as ct

_REPO = Path(__file__).resolve().parents[3]
_SERVER_PY = Path(__file__).resolve().parents[1] / 'physical_ai_server' / 'physical_ai_server.py'
_SRC = _SERVER_PY.read_text(encoding='utf-8')
_COMPOSES = ('robotis_ai_setup/docker/docker-compose.yml',
             'robotis_ai_setup/docker/docker-compose.opi.yml',
             'robotis_ai_setup/pi_agent/docker/docker-compose.opi.yml')


def _function(name, namespace):
    fn = next(n for n in ast.walk(ast.parse(_SRC)) if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(textwrap.dedent(ast.get_source_segment(_SRC, fn)), str(_SERVER_PY), 'exec'),  # noqa: S102
         namespace)
    return namespace[name]


# ── the construction site ─────────────────────────────────────────────────────

class _FakeDataManager:
    def __init__(self, **kw):
        self.kw = kw


class _FakeTimerManager:
    def __init__(self, node):
        self.started = []

    def stop_all(self):
        pass

    def set_timer(self, **kw):
        pass

    def start(self, timer_name):
        self.started.append(timer_name)


class _Log:
    def info(self, *a, **k):
        pass


class _Node:
    DEFAULT_SAVE_ROOT_PATH = '/nonexistent'

    def __init__(self, mode):
        self.daten = None
        self.robot_type = 'omx_f'
        self.operation_mode = mode
        self.timer_manager = None
        self._record_cb_group = object()
        self._enqueue_dataset_upload = None
        self.timer_callback_dict = {'collection': lambda: None, 'inference': lambda: None}
        self.communicator = types.SimpleNamespace(clear_latest_data=lambda: None,
                                                  camera_topic_msgs={'gripper': None, 'scene': None})
        self.studio_camera = None

    def get_logger(self):
        return _Log()


def _init(environ):
    os_stub = types.SimpleNamespace(environ=dict(environ))
    ns = {'DataManager': _FakeDataManager, 'TimerManager': _FakeTimerManager,
          'SlotSampler': ct.SlotSampler, 'GridSampler': ct.GridSampler, 'TakeIntegrity': ct.TakeIntegrity,
          'record_rule': record_rule, 'os': os_stub}
    return _function('init_robot_control_parameters_from_user_task', ns)


@pytest.mark.parametrize('value,rule', [
    (None, 'grid'), ('', 'grid'), ('grid', 'grid'), ('GRID', 'grid'), (' "grid" ', 'grid'),
    ('phases', 'grid'), ('off', 'grid'), ('0', 'grid'),
    ('phase', 'phase'), ('Phase', 'phase'), (' "phase"\n', 'phase'), ("'phase'", 'phase'),
])
def test_each_value_builds_its_sampler(value, rule):
    environ = {} if value is None else {'EDUBOTICS_RECORD_RULE': value}
    node = _Node('collection')
    _init(environ)(node, types.SimpleNamespace(fps=30))
    expected = ct.GridSampler if rule == 'grid' else ct.SlotSampler
    assert type(node._slot_sampler) is expected            # never isinstance: a GridSampler IS a SlotSampler
    assert node._slot_sampler.cameras == ['gripper', 'scene']
    assert node._slot_sampler.fps == 30.0
    assert type(node._take_integrity) is ct.TakeIntegrity
    assert node.data_manager._record_rule == node._record_rule_in_force == rule


def test_inference_builds_no_sampler_and_injects_no_rule():
    node = _Node('inference')
    _init({'EDUBOTICS_RECORD_RULE': 'phase'})(node, types.SimpleNamespace(fps=30))
    assert node._slot_sampler is None and node._take_integrity is None
    assert not hasattr(node.data_manager, '_record_rule')
    assert node._record_rule_in_force is None


def test_the_rule_is_read_per_start():
    node = _Node('collection')
    _init({'EDUBOTICS_RECORD_RULE': 'phase'})(node, types.SimpleNamespace(fps=30))
    assert node._record_rule_in_force == 'phase'
    _init({})(node, types.SimpleNamespace(fps=30))
    assert node._record_rule_in_force == 'grid' and type(node._slot_sampler) is ct.GridSampler
    node.operation_mode = 'inference'
    _init({})(node, types.SimpleNamespace(fps=30))
    assert node._record_rule_in_force is None


def test_the_new_names_are_used_only_inside_the_collection_branch():
    fn = next(n for n in ast.walk(ast.parse(_SRC))
              if isinstance(n, ast.FunctionDef) and n.name == 'init_robot_control_parameters_from_user_task')
    branch = next(n for n in ast.walk(fn) if isinstance(n, ast.If)
                  and 'collection' in ast.unparse(n.test) and '_record_fps' in ast.unparse(n.test))
    inside = {id(n) for n in ast.walk(branch)}
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and node.id in ('record_rule', 'GridSampler', 'os'):
            assert id(node) in inside, (node.id, node.lineno)


def test_an_older_compose_records_grid():
    assert record_rule.rule_from_env(None) == 'grid'


# ── the capture take line ─────────────────────────────────────────────────────

class _Integrity:
    def as_log_dict(self):
        return {'frames': 300, 'lost': 0}

    def warning_de(self, episode):
        return ''


class _Logger:
    def __init__(self):
        self.lines = []

    def info(self, msg, *a, **k):
        self.lines.append(str(msg))

    warning = warn = error = info


class _TakeNode:
    def __init__(self, snapshots):
        self._take_integrity = _Integrity()
        self._slot_sampler = types.SimpleNamespace(lost=0)
        self._record_rule_in_force = 'grid'
        self.logger = _Logger()
        if snapshots is None:
            self.communicator = types.SimpleNamespace()
        else:
            self.communicator = types.SimpleNamespace(history_snapshots=lambda: snapshots)

    def get_logger(self):
        return self.logger


def _log_take(node):
    fn = _function('_log_take', {'json': json})
    dm = types.SimpleNamespace(saved_episode_count=lambda: 0)
    fn(node, dm, 'saved')
    line = node.logger.lines[-1]
    assert line.startswith('capture take ep=1 ')
    return json.loads(line[len('capture take ep=1 '):])


def test_the_take_line_names_the_rule_and_the_delivery_spread():
    ring = [(i, 10.0 + i / 30 + i / 1000, 10.0 + i / 30, None) for i in range(1, 21)]   # arrival - t = i ms
    short = ring[:4]
    facts = _log_take(_TakeNode(({'scene': ring, 'gripper': short}, [], None)))
    assert facts['rule'] == 'grid'
    assert facts['delay_ms'] == {'scene': {'p50': 11.0, 'p90': 19.0, 'n': 20}}
    assert facts['outcome'] == 'saved' and facts['lost_total'] == 0


def test_a_communicator_without_histories_still_logs_the_line():
    facts = _log_take(_TakeNode(None))
    assert facts['rule'] == 'grid'
    assert 'delay_ms' not in facts


def test_an_empty_ring_gives_an_empty_spread():
    node = _TakeNode(({'scene': []}, [], []))
    node._record_rule_in_force = 'phase'
    facts = _log_take(node)
    assert facts['rule'] == 'phase' and facts['delay_ms'] == {}


# ── the compose forwards the variable ────────────────────────────────────────

@pytest.mark.parametrize('rel', _COMPOSES)
def test_the_rollback_key_is_forwarded_to_physical_ai_server(rel):
    import yaml
    services = yaml.safe_load((_REPO / rel).read_text(encoding='utf-8'))['services']
    for name, service in services.items():
        keys = [str(e).split('=', 1)[0] for e in (service.get('environment') or [])]
        if name == 'physical_ai_server':
            assert 'EDUBOTICS_RECORD_RULE=${EDUBOTICS_RECORD_RULE:-grid}' in service['environment']
        else:
            assert 'EDUBOTICS_RECORD_RULE' not in keys, name


def test_the_opi_compose_and_its_twin_are_byte_equal():
    a = (_REPO / _COMPOSES[1]).read_bytes()
    b = (_REPO / _COMPOSES[2]).read_bytes()
    assert a == b
