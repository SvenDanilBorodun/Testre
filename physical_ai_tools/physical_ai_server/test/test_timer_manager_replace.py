"""A fix the cloud path relies on (spec §5.5 item 6): ``init_robot_control_parameters_from_user_task``
stops the PREVIOUS TimerManager's timers before it replaces the manager: a second START used to leave
the first run's timer registered on the node (a timer nobody could stop any more). It also takes an
optional ``timer_callback``, which the cloud start uses to drive the ``'inference'`` timer with its own
tick (F-14: no new ``timer_callback_dict`` entry, the timer keeps its name).

Exec'd from the AST onto stubs (rclpy is not importable here); the REAL TimerManager class runs
against a fake node.
"""

from __future__ import annotations

import ast
import textwrap
import types
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1] / 'physical_ai_server'
_SERVER_PY = _ROOT / 'physical_ai_server.py'
_TIMER_PY = _ROOT / 'timer' / 'timer_manager.py'


def _exec(path, kind, names, ns):
    source = path.read_text(encoding='utf-8')
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, kind) and node.name in names:
            exec(compile(textwrap.dedent(ast.get_source_segment(source, node)), str(path), 'exec'), ns)  # noqa: S102
    assert all(n in ns for n in names), names
    return ns


_TM = _exec(_TIMER_PY, ast.ClassDef, ('TimerManager',), {'Node': object})['TimerManager']


class _Timer:
    def __init__(self, period, cb, group):
        self.period, self.callback, self.group = period, cb, group
        self.destroyed = False

    def destroy(self):
        self.destroyed = True


class _DM:
    def __init__(self, **kw):
        self.kw = kw
        self._dataset_lease = None


_NS = _exec(_SERVER_PY, ast.FunctionDef, ('init_robot_control_parameters_from_user_task',),
            {'DataManager': _DM, 'TimerManager': _TM, 'SlotSampler': None, 'TakeIntegrity': None})
INIT = _NS['init_robot_control_parameters_from_user_task']


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, m, *a, **k):
        self.lines.append(str(m))

    error = warning = info


class _Node:
    DEFAULT_SAVE_ROOT_PATH = '/nonexistent'

    def __init__(self):
        self.timers = []
        self.timer_manager = None
        self.operation_mode = 'inference'
        self.robot_type = 'omx_f'
        self._record_cb_group = object()
        self.communicator = types.SimpleNamespace(clear_latest_data=lambda: None, camera_topic_msgs={})
        self.timer_callback_dict = {'collection': self.collect}
        self.log = _Log()
        self._enqueue_dataset_upload = None

    def collect(self):
        pass

    def infer(self):
        pass

    def create_timer(self, period, cb, callback_group=None):
        t = _Timer(period, cb, callback_group)
        self.timers.append(t)
        return t

    def get_logger(self):
        return self.log


def _task(fps=30):
    return types.SimpleNamespace(fps=fps)


def test_second_init_stops_the_first_timers():
    node = _Node()
    INIT(node, _task(), timer_callback=node.infer)
    first_mgr = node.timer_manager
    (first,) = node.timers
    assert first.callback == node.infer and not first.destroyed
    INIT(node, _task(), timer_callback=node.infer)
    assert node.timer_manager is not first_mgr
    assert first.destroyed, 'the first run\'s timer is still registered on the node'
    second = node.timers[-1]
    assert not second.destroyed and second.callback == node.infer
    # the collision monitor's resume uses the NEW manager, under the unchanged name
    assert node.timer_manager._timer['inference'] is second


def test_timer_callback_parameter_drives_the_inference_timer_under_its_name():
    node = _Node()
    tick = object()
    INIT(node, _task(), timer_callback=tick)
    (timer,) = node.timers
    assert timer.callback is tick
    assert list(node.timer_manager._timer) == ['inference']
    assert timer.group is None                    # the node's default group
    assert abs(timer.period - 1 / 30) < 1e-12
