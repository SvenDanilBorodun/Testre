# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a robot's config makes of the node (spec C, C5-01): the parameters ``init_ros_params`` loads from the real
``config/*.yaml``, the samplers and the timing column a START builds from them, and the START that is refused because no
leader leads. The node file imports rclpy, so its functions are taken out of it by ``ast``, as elsewhere in this suite."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types
from unittest import mock

import pytest

from physical_ai_server import robot_profiles
from physical_ai_server.communication import capture_timeline as ct
from physical_ai_server.communication import patience as wait
from physical_ai_server.communication.patience import Patience
from physical_ai_server.data_processing import record_texts_de
from test_board_stamps_keep_spacing import OMX, V1, Topics
import test_record_command_dispatch as dispatch
import test_record_slot_tick as slot_tick
from test_record_rule_wiring import _SRC, _function, _init, _Node as StartNode

yaml = pytest.importorskip('yaml')
CONFIG = Path(__file__).resolve().parents[1] / 'config'


def _parameter_utils():
    """The real one, by its path and beside whatever another test file has put in its place. It names rclpy for a type."""
    path = CONFIG.parent / 'physical_ai_server' / 'utils' / 'parameter_utils.py'
    spec = importlib.util.spec_from_file_location('_v1_records_parameter_utils', path)
    module = importlib.util.module_from_spec(spec)
    node = types.ModuleType('rclpy.node')
    node.Node = object
    with mock.patch.dict(sys.modules, {'rclpy': types.ModuleType('rclpy'), 'rclpy.node': node}):
        spec.loader.exec_module(module)
    return module


parameter_utils = _parameter_utils()


class Node:
    """A node with the launch's parameter files, and what ``init_ros_params`` uses of it."""

    def __init__(self, profile, **changed):
        self._arm_profile, self._sensor_node = profile, None
        self._stale_session_notice_done = True
        setattr(self, '_ensure_sensor_executor', lambda: None)
        self.operation_mode = 'collection'
        self._files, self._declared = {}, {}
        for path in sorted(CONFIG.glob('*.yaml')):
            robots = yaml.safe_load(path.read_text('utf-8'))['physical_ai_server']['ros__parameters']
            for robot, parameters in robots.items():
                self._flatten(robot, parameters)
        for name, value in changed.items():
            self._files[f'{profile.data_robot_type}.{name}'] = value
        _function('_load_what_only_some_robots_name', NAMES)
        _function('init_ros_params', NAMES)

    def _flatten(self, prefix, value):
        if isinstance(value, dict):
            for name, inner in value.items():
                self._flatten(f'{prefix}.{name}', inner)
        else:
            self._files[prefix] = value

    def has_parameter(self, name):
        return name in self._declared

    def declare_parameter(self, name, default):
        value = self._files.get(name, default)
        assert type(value) is type(default), f'rcl refuses {name}: {value!r} for {default!r}'
        self._declared[name] = value

    def get_parameter(self, name):
        return types.SimpleNamespace(value=self._declared[name])

    def get_logger(self):
        return types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)

    def _load_what_only_some_robots_name(self, robot_type):
        NAMES['_load_what_only_some_robots_name'](self, robot_type)

    def loads(self):
        NAMES['init_ros_params'](self, self._arm_profile.data_robot_type)
        return self


NAMES = {name: getattr(parameter_utils, name) for name in (
    'declare_parameters', 'load_parameters', 'log_parameters', 'parse_topic_list_with_names')}
NAMES['Communicator'] = lambda **given: types.SimpleNamespace(**given)


def kit(robot='v1_studio', wrist_camera='1'):
    return robot_profiles.of_this_kit(robot_profiles.resolve(robot), wrist_camera)


def test_the_v1_with_its_wrist_camera():
    params = Node(kit()).loads().communicator.params
    assert params['camera_topic_list'] == ['scene:/scene/image_raw/compressed', 'gripper:/gripper/image_raw/compressed']
    assert params['observation_list'] == ['scene', 'gripper', 'state']
    assert (params['leader_action_topic'], params['engine_stamped_sources']) == (['/leader/action'], ['follower', 'leader'])
    assert params['record_timing_column'] is True
    assert [entry.split(':')[0] for entry in params['camera_topic_list']] == list(kit().camera_roles)


@pytest.mark.parametrize('setting', [None, '0', ''])
def test_the_v1_without_one_subscribes_to_the_scene_alone(setting):
    params = Node(kit(wrist_camera=setting)).loads().communicator.params
    assert params['camera_topic_list'] == ['scene:/scene/image_raw/compressed']
    assert params['observation_list'] == ['scene', 'state']


@pytest.mark.parametrize('robot', ['omx_full', 'omx_follower'])
@pytest.mark.parametrize('setting', [None, '0', '1'])
def test_an_omx_is_as_it_was(robot, setting):
    params = Node(kit(robot, setting)).loads().communicator.params
    assert params['camera_topic_list'] == ['gripper:/gripper/image_raw/compressed', 'scene:/scene/image_raw/compressed']
    assert params['observation_list'] == ['gripper', 'scene', 'state']
    assert {name: params[name] for name in ('leader_action_topic', 'engine_stamped_sources')} == {
        name: OMX[name] for name in ('leader_action_topic', 'engine_stamped_sources')}
    assert params['record_timing_column'] is False


def test_a_config_whose_leader_could_not_be_judged_is_refused():
    with pytest.raises(ValueError, match='without the leader'):
        Node(kit(), engine_stamped_sources=['follower']).loads()
    Node(kit(), engine_stamped_sources=['leader']).loads()
    Node(kit(), engine_stamped_sources=['follower'], joint_topic_list=['follower:/joint_states']).loads()


# ── what a START builds ──────────────────────────────────────────────────────

@pytest.mark.parametrize('params, stamped, timing', [(V1, True, ['scene', 'gripper']), (OMX, False, None)])
def test_the_samplers_and_the_column_follow_the_config(monkeypatch, params, stamped, timing):
    node = StartNode('collection')
    node.params = {**params, 'record_timing_column': timing is not None}
    node.communicator.engine_stamped = Topics(monkeypatch, params).communicator.engine_stamped
    node.communicator.camera_topic_msgs = {'scene': None, 'gripper': None}
    init = _init({})
    init.__globals__['Patience'] = Patience
    init(node, types.SimpleNamespace(fps=30))
    assert (type(node._slot_patience) is Patience) is stamped, 'an OMX is decided by the present, as ever'
    clocks = {type(history._clock).__name__ for source, history in Topics(monkeypatch, params).communicator._histories.items()
              if source.startswith('camera:')}
    assert clocks == ({'LateClockMap'} if stamped else {'ClockMap'})
    assert type(node._slot_sampler) is ct.GridSampler and node._slot_sampler.leader_stamped is stamped
    assert node._take_integrity.leader_stamped is stamped
    assert getattr(node.data_manager, '_timing_cameras', None) == timing


# ── the START that is refused ────────────────────────────────────────────────

def start(monkeypatch, params, said):
    topics = Topics(monkeypatch, params)
    if said is not None:
        topics.communicator._teleop_state = said
    dispatch._Disk.free = 50_000_000_000
    node = dispatch._Node()
    node.communicator = topics.communicator
    return node, dispatch._call(node, dispatch._request(dispatch._Req.START_RECORD))


@pytest.mark.parametrize('said, sentence', [
    (None, record_texts_de.TELEOP_OFF_START_DE),
    ({'teleop': False, 'leader': 'ok'}, record_texts_de.TELEOP_OFF_START_DE),
    ({'teleop': False, 'leader': 'absent'}, record_texts_de.LEADER_MISSING_START_DE),
    ({'teleop': False, 'leader': 'lost'}, record_texts_de.LEADER_MISSING_START_DE),
    ({'teleop': 1, 'leader': 'ok'}, record_texts_de.TELEOP_OFF_START_DE)])
def test_without_a_leader_that_leads_nothing_begins(monkeypatch, said, sentence):
    node, response = start(monkeypatch, V1, said)
    assert (response.success, response.message) == (False, sentence)
    assert node.init_calls == [] and node.on_recording is False and node._mode_lock.entered == 0


def test_with_one_that_leads_it_begins(monkeypatch):
    node, response = start(monkeypatch, V1, {'teleop': True, 'leader': 'ok'})
    assert response.success and len(node.init_calls) == 1 and node.on_recording is True


def test_an_omx_asks_nobody(monkeypatch):
    node, response = start(monkeypatch, OMX, None)
    assert response.success and len(node.init_calls) == 1


# ── the press that ends a take ───────────────────────────────────────────────

class Presses:
    """As much of a ``Patience`` as the command meets. ``takes``: whether it remembers the press."""

    def __init__(self, takes):
        self.takes, self.pressed = takes, []

    def press(self, kind, manager, youngest_s):
        self.pressed.append((kind, youngest_s))
        return self.takes


@pytest.mark.parametrize('command, kind, does, says', [
    ('MOVE_TO_NEXT', 'save', 'record_early_save', 'Die Episode wird gespeichert.'),
    ('FINISH', 'finish', 'record_finish', 'Wird beendet.')])
@pytest.mark.parametrize('takes', [True, False])
def test_a_press_is_remembered_or_takes_effect_at_once(monkeypatch, command, kind, does, says, takes):
    monkeypatch.setitem(dispatch._NS, 'EARLY_SAVE_MIN_S', 1.0)
    node = dispatch._Node(recording=True, dm=dispatch._DM())
    node._slot_patience = Presses(takes)
    response = dispatch._call(node, dispatch._request(getattr(dispatch._Req, command)))
    assert (response.success, response.message) == (True, says)
    assert node._slot_patience.pressed == [(kind, 1.0)]
    assert node.data_manager.calls == ([] if takes else [does])


@pytest.mark.parametrize('command, does', [('STOP', 'record_stop'), ('RERECORD', 'rerecord_from_command')])
def test_who_throws_the_take_away_waits_for_nothing(command, does):
    node = dispatch._Node(recording=True, dm=dispatch._DM())
    node._slot_patience = Presses(True)
    assert dispatch._call(node, dispatch._request(getattr(dispatch._Req, command))).success
    assert node._slot_patience.pressed == [] and node.data_manager.calls == [does]


class Take(slot_tick._DM):
    """A take that runs, and where the press that ends it arrives."""

    def __init__(self):
        super().__init__(n_target=99)
        self.run_entered_mono = slot_tick._Clock.t
        self.ended = []

    def record_finish(self):
        self.ended.append('finish')
        self.status = 'finish'

    def record_early_save(self):
        self.ended.append('save')
        self.status = 'save'


@pytest.fixture
def ticking(monkeypatch):
    """The node's real record timer over the real ``Patience``, on a clock of its own."""
    slot_tick._Clock.t = 1000.0
    monkeypatch.setattr(wait, 'time', slot_tick._Clock)
    monkeypatch.setitem(slot_tick._NS, 'WAIT_MAX_S', wait.WAIT_MAX_S)
    node = slot_tick._Node(Take())
    node._slot_patience = Patience(ct.GridSampler(30.0, ['scene'], True))
    for _ in range(45):
        node.tick()
    return node


def test_the_end_pressed_as_a_take_fills_up_ends_the_session_with_the_next_tick(ticking):
    """No frame comes up behind the press any more: without the node's own look the pause after the take would run first."""
    assert ticking._slot_patience.press('finish', ticking.data_manager, 1.0)
    ticking.data_manager.status = 'save'                                 # full, by its own number of frames
    ticking.tick()
    assert ticking.data_manager.ended == ['finish']


def test_a_press_takes_effect_when_no_frame_comes_any_more(ticking):
    pressed = slot_tick._Clock.t
    assert ticking._slot_patience.press('save', ticking.data_manager, 1.0)
    while not ticking.data_manager.ended:
        ticking.tick()
        assert slot_tick._Clock.t < pressed + 3 * wait.WAIT_MAX_S
    assert ticking.data_manager.ended == ['save'] and slot_tick._Clock.t > pressed + 2 * wait.WAIT_MAX_S


@pytest.mark.parametrize('fps', [5.0, 8.0, 30.0])
def test_the_node_says_which_of_its_ticks_came_late(ticking, fps):
    """One rule (``_record_tick_on_time``), and the patience hears of a tick before it is asked who stopped."""
    said, ticking._record_fps = [], fps
    ticking.tick(1 / fps)
    ticking._slot_patience.stood_still = lambda since, to: said.append((round(since, 6), round(to, 6)))
    begun = slot_tick._Clock.t
    for periods in (1.0, 1.4, 1.6, 1.0, 4.0):
        ticking.tick(periods / fps)
    assert said == [(round(begun + a / fps, 6), round(begun + b / fps, 6)) for a, b in ((2.4, 4.0), (5.0, 9.0))]


def test_the_shortest_take_is_the_recorder_s_own():
    source = (CONFIG.parent / 'physical_ai_server' / 'data_processing' / 'data_manager.py').read_text('utf-8')
    assert source.count('\nEARLY_SAVE_MIN_S = 1.0\n') == 1 and 'EARLY_SAVE_MIN_S, SYNC_UNCHECKED' in _SRC


# ── the words when it was the PC ─────────────────────────────────────────────

def test_the_pc_is_named_when_it_was_the_pc():
    """The page tells a repeated take and an ended session by the first word, so that stays."""
    remedy = 'Schließe Programme, die du gerade nicht brauchst.'
    assert record_texts_de.source_gap_de('pc', None, 3) == (
        'Signalaussetzer: Der Rechner hatte kurz zu viel zu tun, deshalb fehlen in Episode 3 Daten. Die Episode wird neu '
        'aufgenommen. ' + remedy)
    assert record_texts_de.source_gap_kept_de('pc', None, 3) == (
        'Signalaussetzer: Der Rechner hatte kurz zu viel zu tun, deshalb fehlen in Episode 3 Daten. Die Episode konnte auch nach '
        'zwei Wiederholungen nicht ohne Signal- oder Bildverlust aufgenommen werden und wurde trotzdem gespeichert; nimm sie neu '
        'auf, wenn sie wichtig ist. ' + remedy)
    assert record_texts_de.source_gap_finish_de('pc', None, 3) == (
        'Signalaussetzer: Der Rechner hatte kurz zu viel zu tun, deshalb fehlen in Episode 3 Daten. Die Episode wurde verworfen, '
        'die Aufnahme endet mit den schon gespeicherten Episoden. ' + remedy)
    assert record_texts_de.source_stop_de('pc', None, take_dropped=True) == (
        'Aufnahme beendet: Der Rechner hatte kurz zu viel zu tun, und der Arm hat angehalten. Gespeicherte Episoden bleiben '
        'erhalten, die laufende Episode wurde verworfen. ' + remedy)
