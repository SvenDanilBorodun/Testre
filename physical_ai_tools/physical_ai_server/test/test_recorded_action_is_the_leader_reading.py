# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The action of a V1 frame is what the hand did (spec C, C5-01 acceptance 3 to 5): the leader's mapped reading, before any
clamp, the newest one at or before the frame's instant. The node's own tick over the real ``Communicator``, ``GridSampler``
and ``TakeIntegrity``; the joints move in a way that says when each reading was true."""

from __future__ import annotations

import types

import pytest

from physical_ai_server.communication import capture_timeline as ct
from physical_ai_server.data_processing import frame_timing
from test_board_stamps_keep_spacing import TODAY, V1, Topics, stamped
from test_record_rule_wiring import _function

FPS = 30.0
BEGUN = 7000.0
CLAMP = 0.50                     # joint 3's goal is held to this; the hand goes beyond


def hand(at):
    """Where the leader is: joint 1 says when, joint 3 passes the follower's end."""
    since = at - BEGUN
    return [since, 0.0, 0.3 + 0.2 * since, 0.0, 0.0, 0.0]


class Recorder:
    """The DataManager as far as the tick asks it, and the frames it was handed."""

    def __init__(self, cameras):
        self.frames, self.timing, self.gap, self._next = [], [], None, None
        self._timing_cameras = cameras
        self.run_entered_mono = BEGUN + 1.0

    def cancel_pending_discard(self):
        return True

    def get_status(self):
        return 'run'

    def commit_count(self):
        return 0

    def saved_episode_count(self):
        return 0

    def convert_msgs_to_raw_datas(self, cameras, follower, _order, leader, _leader_order):
        return ({name: message.n for name, message in cameras.items()},
                next(iter(follower.values())).q, next(iter(leader.values())).q)

    def time_next_frame(self, timing):
        self._next = timing

    def record(self, images, state, action):
        self.frames.append((images, state, action))
        self.timing.append(self._next)
        return False

    def added_frame(self):
        return True

    def note_take_gap(self, gap):
        self.gap = gap


def takes(monkeypatch, params=V1, seconds=4.0, holes=(), follower_holes=(), leader_times=None):
    """A take over ``seconds`` of the arm's and one camera's life. Returns the recorder and the slots' instants."""
    topics = Topics(monkeypatch, params)
    names = {'frame_timing': frame_timing, '_SlotConvertError': RuntimeError}
    node = types.SimpleNamespace(
        communicator=topics.communicator, total_joint_order=[], joint_order={}, _collision_trip_pending=None,
        _slot_sampler=ct.GridSampler(FPS, ['scene'], 'leader' in topics.communicator.engine_stamped),
        _take_integrity=ct.TakeIntegrity(['scene'], FPS, leader_stamped='leader' in topics.communicator.engine_stamped))
    for name in ('_record_decided_slots', '_open_take_if_new'):
        setattr(node, name, types.MethodType(_function(name, names), node))
    recorder, slots = Recorder(['scene']), []
    leads = leader_times or [BEGUN + n * 0.01 + 0.0007 for n in range(int(seconds * 100))]
    follows = [BEGUN + n * 0.01 for n in range(int(seconds * 100))]
    sees = [BEGUN + n / 29.5 for n in range(int(seconds * 29.5))]
    events = sorted([(at + 0.004, 'leader', at) for at in leads if not any(a < at < b for a, b in holes)]
                    + [(at + 0.003, 'follower', at) for at in follows if not any(a < at < b for a, b in follower_holes)]
                    + [(at + 0.012, 'scene', at) for at in sees]
                    + [(BEGUN + 0.5 + n / FPS, 'tick', None) for n in range(int((seconds - 0.5) * FPS))])
    for now, what, at in events:
        if what == 'tick':
            decisions = node._slot_sampler.decide_due(now, *topics.communicator.history_snapshots())
            slots += [decision['g'] for decision in decisions if decision['g'] >= recorder.run_entered_mono]
            node._record_decided_slots(recorder, decisions)
            continue
        if what == 'leader':
            clamped = [min(q, CLAMP) for q in hand(at)]
            messages = {'/leader/action': stamped(at, q=hand(at)),
                        '/leader/joint_trajectory': types.SimpleNamespace(
                            header=types.SimpleNamespace(stamp=types.SimpleNamespace(sec=0, nanosec=0)), q=clamped)}
        elif what == 'follower':
            messages = {'/joint_states': stamped(at, q=[at - BEGUN] * 6)}
        else:
            messages = {'/scene/image_raw/compressed': stamped(at, n=at)}
        for topic, message in messages.items():
            if topic in topics.subscribed:
                topics.publish(topic, message)
        topics.deliver(now)
    return recorder, slots, leads


def test_a_clamped_goal_is_not_what_is_recorded(monkeypatch):
    recorder, slots, _ = takes(monkeypatch)
    beyond = [action[2] for _, _, action in recorder.frames]
    assert len(recorder.frames) > 80 and max(beyond) > CLAMP + 0.4
    for (_, _, action), g in zip(recorder.frames, slots, strict=True):
        assert action == pytest.approx(hand(BEGUN + action[0]), abs=1e-6)


def test_today_s_leader_source_is_the_rail(monkeypatch):
    """The negative control: this is what a V1 recorded before its config named the leader's own topic."""
    recorder, _, _ = takes(monkeypatch, params=TODAY)
    assert max(action[2] for _, _, action in recorder.frames) == CLAMP


def test_each_action_is_the_newest_reading_at_or_before_its_instant(monkeypatch):
    recorder, slots, leads = takes(monkeypatch)
    for (_, _, action), timing, g in zip(recorder.frames, recorder.timing, slots, strict=True):
        newest = max(at for at in leads if at <= g + 1e-9)
        assert BEGUN + action[0] == pytest.approx(newest, abs=1e-6)
        assert timing[2] == pytest.approx(g - newest, abs=1e-6) and 0.0 <= timing[2] < 0.0101
    assert recorder.gap is None


def test_readings_close_to_each_other_keep_their_times(monkeypatch):
    """Two readings 1.5 ms apart are a delivery burst to the unstamped rule, which moves the first one back."""
    leads = sorted([BEGUN + n * 0.01 for n in range(400)] + [BEGUN + n * 0.01 + 0.0015 for n in range(0, 400, 7)])
    recorder, slots, _ = takes(monkeypatch, leader_times=leads)
    for (_, _, action), g in zip(recorder.frames, slots, strict=True):
        assert BEGUN + action[0] == pytest.approx(max(at for at in leads if at <= g + 1e-9), abs=1e-6)


@pytest.mark.parametrize('follower_holes', [(), [(BEGUN + 2.05, BEGUN + 2.20)]])
def test_a_real_hole_of_the_leader_records_the_take_again(monkeypatch, follower_holes):
    recorder, _, _ = takes(monkeypatch, holes=[(BEGUN + 2.0, BEGUN + 2.3)], follower_holes=follower_holes)
    assert recorder.gap == ('leader', None)


def test_the_column_says_what_the_decision_was(monkeypatch):
    recorder, slots, _ = takes(monkeypatch)
    before = None
    for (images, state, _), timing, g in zip(recorder.frames, recorder.timing, slots, strict=True):
        assert timing[0] == pytest.approx(g - recorder.run_entered_mono, abs=1e-9)
        assert timing[1] == pytest.approx(g - (BEGUN + state[0]), abs=1e-6)
        # A picture's time is the one it can have come at the quickest (``ClockMap``), here 12 ms after it was taken.
        assert timing[3] == pytest.approx(g - images['scene'] - 0.012, abs=0.001)
        if before is not None:
            assert timing[4] == (1.0 if images['scene'] == before else 0.0)
        before = images['scene']
    steps = [b[0] - a[0] for a, b in zip(recorder.timing, recorder.timing[1:])]
    assert steps == pytest.approx([1 / FPS] * len(steps), abs=1e-9)
    assert sum(timing[4] for timing in recorder.timing) >= 1, 'a camera at 29.5 pictures a second repeats one'
