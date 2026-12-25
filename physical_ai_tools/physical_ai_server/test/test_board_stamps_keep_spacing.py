# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The V1's arm data keeps its own time through a stall of the engine (spec C, C5-01; SPEC-B 8.7).

The arm bridge stamps ``/joint_states`` and ``/leader/action`` with when each reading was true, on the engine's own clock. A
source the robot config names in ``engine_stamped_sources`` is taken by that stamp. Here the real ``Communicator`` over rings
of its own, behind a subscription that keeps the newest ``depth`` messages while its executor stands still, as every
KEEP_LAST subscription does; the same through the native runtime is ``native/tests/test_leader_action.py``'s."""

from __future__ import annotations

from pathlib import Path
import types

import pytest

from test_communicator_source_counters import COMM, _Clock, _Node, _stub

_stub('std_msgs')
_stub('std_msgs.msg', String=type('String', (), {}))
_stub('rclpy.qos', DurabilityPolicy=types.SimpleNamespace(TRANSIENT_LOCAL=1))

V1 = {
    'camera_topic_list': ['scene:/scene/image_raw/compressed'],
    'joint_topic_list': ['follower:/joint_states', 'leader:/leader/joint_trajectory'],
    'leader_action_topic': ['/leader/action'], 'engine_stamped_sources': ['follower', 'leader'],
}
TODAY = {name: V1[name] for name in ('camera_topic_list', 'joint_topic_list')}
OMX = {**TODAY, 'leader_action_topic': [''], 'engine_stamped_sources': ['']}       # as rcl gives what no file names
WAY_S = 0.003                    # from the arm link to the recorder's subscription


class Topics:
    """The node's subscriptions: each keeps its newest ``depth`` messages until its executor runs."""

    def __init__(self, monkeypatch, params):
        self.subscribed, self.published = {}, []

        class Subscriber:
            def __init__(self, node, enabled_sources=None):
                self.enabled = enabled_sources

            def is_source_enabled(self, category):
                return category in self.enabled

            def add_subscriber(inner, category, name, topic, msg_type, callback=None, qos_profile=None):
                if inner.is_source_enabled(category):
                    self.subscribed[topic] = (qos_profile['depth'], callback, [])

            def cleanup(self):
                pass
        monkeypatch.setattr(COMM, 'MultiSubscriber', Subscriber)
        node = _Node()
        node.create_publisher = lambda _kind, topic, *_a, **_k: self.published.append(topic)
        self.states = []
        node.create_subscription = lambda _kind, topic, callback, qos: self.states.append((topic, callback))
        self.communicator = COMM.Communicator(node=node, operation_mode='collection', params=dict(params))

    def publish(self, topic, message):
        depth, _, waiting = self.subscribed[topic]
        waiting.append(message)
        del waiting[:-depth]

    def deliver(self, now):
        """The executor runs: everything that waits is handled within microseconds of ``now``."""
        for topic, (_, callback, waiting) in self.subscribed.items():
            for n, message in enumerate(waiting):
                _Clock.t = now + n * 5e-6
                callback(message)
            waiting.clear()


def stamped(at, **more):
    sec, nanosec = divmod(int(round(at * 1e9)), 1_000_000_000)
    return types.SimpleNamespace(header=types.SimpleNamespace(stamp=types.SimpleNamespace(sec=sec, nanosec=nanosec)), **more)


def through_a_stall(topics, stall, topic='/joint_states', source=1):
    """100 readings a second for 2 s, then ``stall`` in which the executor stands still, then 0.1 s more. The ring's items."""
    begun, end = 5000.0, 5000.0 + 2.0 + stall + 0.1
    for n in range(int(round((end - begun) * 100))):
        at = begun + n * 0.01
        topics.publish(topic, stamped(at, n=n))
        now = at + WAY_S
        if not begun + 2.0 <= now < begun + 2.0 + stall:
            topics.deliver(now)
    return topics.communicator.history_snapshots()[source]


@pytest.mark.parametrize('stall', [0.3, 0.8, 1.5, 3.0])
@pytest.mark.parametrize('topic, source', [('/joint_states', 1), ('/leader/action', 2)])
def test_an_engine_stall_keeps_the_spacing(monkeypatch, stall, topic, source):
    items = through_a_stall(Topics(monkeypatch, V1), stall, topic, source)
    spaces = [(b[2] - a[2]) * 1000 for a, b in zip(items, items[1:])]
    burst = spaces[-int(min(stall, 2.4) * 100):]
    assert len(items) == min(256, int(round((2.1 + stall) * 100)))
    assert all(9.0 <= space <= 11.0 for space in burst), (min(burst), max(burst))


def test_a_three_second_engine_stall_keeps_the_spacing(monkeypatch):
    """Every reading that is still in the ring lies where it was true."""
    items = through_a_stall(Topics(monkeypatch, V1), 3.0)
    for _, arrival, at, message in items:
        assert at == pytest.approx(5000.0 + message.n * 0.01, abs=1e-6) and arrival == at


@pytest.mark.parametrize('stall, hole_ms, squeezed', [(0.3, 0, False), (0.8, 480, False), (1.5, 1180, False), (3.0, 0, True)])
def test_today_s_path_loses_them_or_squeezes_them(monkeypatch, stall, hole_ms, squeezed):
    """The negative control: without the config's word the subscription keeps 32, which leaves a hole, and the stamp goes through
    ``ClockMap`` with the engine's receipt, which knows no way of longer than its window of 2 s."""
    items = through_a_stall(Topics(monkeypatch, TODAY), stall)
    spaces = [(b[2] - a[2]) * 1000 for a, b in zip(items, items[1:])]
    assert (min(spaces) < 1.0) is squeezed, min(spaces)
    assert max(spaces) >= hole_ms and (hole_ms or squeezed or max(spaces) < 11.0), max(spaces)


@pytest.mark.parametrize('params', [TODAY, OMX])
def test_a_config_without_the_words_is_today_s(monkeypatch, params):
    topics = Topics(monkeypatch, params)
    assert {topic: depth for topic, (depth, _, _) in topics.subscribed.items()} == {
        '/scene/image_raw/compressed': 32, '/joint_states': 32, '/leader/joint_trajectory': 32}
    assert topics.states == [] and topics.communicator.leader_action_topic == ''
    assert topics.published.count('/leader/joint_trajectory') == 1


def test_the_v1_s_leader_is_read_where_the_hand_is_and_commanded_on_the_rail(monkeypatch):
    topics = Topics(monkeypatch, V1)
    assert {topic: depth for topic, (depth, _, _) in topics.subscribed.items()} == {
        '/scene/image_raw/compressed': 32, '/joint_states': 256, '/leader/action': 256}
    assert '/leader/joint_trajectory' in topics.published and '/leader/action' not in topics.published
    assert [topic for topic, _ in topics.states] == ['/edubotics/teleop_state']


def test_a_leader_sample_is_never_moved(monkeypatch):
    """Two readings 1.5 ms apart are a burst to today's back-dating."""
    topics = Topics(monkeypatch, V1)
    times = [5000.0 + n * 0.01 for n in range(50)] + [5000.4915] + [5000.50 + n * 0.01 for n in range(20)]
    for at in times:
        topics.publish('/leader/action', stamped(at))
        topics.deliver(at + WAY_S)
    assert [item[2] for item in topics.communicator.history_snapshots()[2]] == pytest.approx(times, abs=1e-6)


@pytest.mark.parametrize('stamp', [0.0, 6000.020, 6000.0051])
def test_a_stamp_nobody_can_trust_takes_today_s_path_and_is_counted(monkeypatch, stamp):
    topics = Topics(monkeypatch, V1)
    topics.publish('/leader/action', stamped(5999.99))
    topics.deliver(5999.993)
    topics.publish('/leader/action', stamped(stamp))
    topics.deliver(6000.0)
    items = topics.communicator.history_snapshots()[2]
    assert [item[1:3] for item in items] == [(pytest.approx(5999.99, abs=1e-6),) * 2, (6000.0, 6000.0)]
    assert topics.communicator.untrusted_stamps() == {'leader:leader': 1}


def test_a_stamp_a_moment_ahead_is_the_clock_s_own_error(monkeypatch):
    topics = Topics(monkeypatch, V1)
    topics.publish('/joint_states', stamped(6000.004))
    topics.deliver(6000.0)
    assert topics.communicator.history_snapshots()[1][0][2] == pytest.approx(6000.004, abs=1e-6)
    assert topics.communicator.untrusted_stamps() == {}


@pytest.mark.parametrize('sec', [float('nan'), None, 'x'])
def test_a_stamp_that_is_no_number_is_none(monkeypatch, sec):
    topics = Topics(monkeypatch, V1)
    broken = types.SimpleNamespace(header=types.SimpleNamespace(stamp=types.SimpleNamespace(sec=sec, nanosec=0)))
    topics.publish('/leader/action', broken)
    topics.deliver(6000.0)
    assert topics.communicator.history_snapshots()[2][0][1:3] == (6000.0, 6000.0)
    assert topics.communicator.untrusted_stamps() == {'leader:leader': 1}


def test_whether_a_source_still_speaks_goes_by_its_receipt(monkeypatch):
    """The source-stop rule and the stale-readback rule judge the delivery, whatever time a reading carries."""
    topics = Topics(monkeypatch, V1)
    for topic in ('/joint_states', '/leader/action'):
        topics.publish(topic, stamped(5990.0))
    topics.deliver(6000.0)
    last = {source['id']: source['last_mono'] for source in topics.communicator.source_counters()}
    assert last['follower:follower'] == pytest.approx(6000.0) and last['leader:leader'] == pytest.approx(6000.0)
    _Clock.t = 6000.5
    assert topics.communicator.get_follower_joints_age_s() == pytest.approx(0.5, abs=1e-3)


def test_what_the_bridge_says_of_the_leader_is_kept(monkeypatch):
    topics = Topics(monkeypatch, V1)
    hears = topics.states[0][1]
    assert topics.communicator.teleop_state() is None, 'nobody has said anything yet'
    hears(types.SimpleNamespace(data='{"v":1,"teleop":true,"leader":"ok","reason":"","seq":3}'))
    assert topics.communicator.teleop_state()['teleop'] is True
    for broken in ('', '[]', '{"teleop":', 'null'):
        hears(types.SimpleNamespace(data=broken))
        assert topics.communicator.teleop_state()['seq'] == 3, 'what is no statement changes nothing'


def test_the_v1_s_config_names_what_this_file_assumes():
    yaml = pytest.importorskip('yaml')
    configs = Path(COMM.__file__).resolve().parents[2] / 'config'
    v1 = yaml.safe_load((configs / 'v1_studio_config.yaml').read_text('utf-8'))
    v1 = v1['physical_ai_server']['ros__parameters']['v1_studio']
    for name in ('joint_topic_list', 'leader_action_topic', 'engine_stamped_sources'):
        assert v1[name] == V1[name]
    omx = (configs / 'omx_f_config.yaml').read_text('utf-8')
    assert not any(word in omx for word in ('leader_action_topic', 'engine_stamped_sources', 'record_timing_column'))
