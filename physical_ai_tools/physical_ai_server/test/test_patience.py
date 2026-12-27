# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A take on a PC with too much to do holds what a take on a quick one holds (spec C, C5-01): what is late is waited for, what
is lost is not. Every reading's value is the moment it was true. The same seconds are recorded undisturbed and with something
standing still, and frame by frame the two must be the same; the last tests take the wait away and show that they were not."""

from __future__ import annotations

from collections import deque
import random
import types

import pytest

from physical_ai_server.communication import capture_timeline as ct
from physical_ai_server.communication import patience as wait
from test_record_slot_tick import _NS

_ON_TIME = _NS['_record_tick_on_time']                   # the node's own rule: which tick came late
FPS, BEGUN, TAKE, ENDS = 30.0, 500.0, 502.0, 508.0       # the take is what lies between TAKE and ENDS - 2
AT = 503.7                                               # when something stands still


def camera_ring(patient):
    """As the ``Communicator`` makes it for a robot whose recorder waits, or for any other."""
    ring = ct.SourceHistory(ct.CAMERA_HISTORY_LEN)
    if patient:
        ring._clock = ct.LateClockMap()
    return ring


class Record:
    """``still`` {who: (from, to)}, or a list of such: ``tier`` is everything of the robot tier, ``arm`` the way of the arm's readings, ``cameras``
    the pictures', ``tick`` the recorder's. What was due then is done at the end. ``lost`` likewise, but never done. ``uneven``:
    the pictures' way takes 11, 15 or 19 ms instead of 11."""

    def __init__(self, still=None, lost=None, patient=True, uneven=False, fps=FPS):
        self.still, self.lost = still or {}, lost or {}
        rings = {'scene': camera_ring(patient), 'follower': ct.SourceHistory(ct.JOINT_HISTORY_LEN),
                 'leader': ct.SourceHistory(ct.JOINT_HISTORY_LEN)}
        events = []
        for n in range(int((ENDS - BEGUN) * 100)):
            for name, shift, way in (('follower', 0.0, 0.004), ('leader', 0.0043, 0.003)):
                true = BEGUN + n * 0.01 + shift
                if not self._in(self.lost, 'arm', true) and not self._in(self.lost, name, true):
                    events.append((self._after(true + way, 'arm', 'tier'), 1, name, true))
        for n in range(int((ENDS - BEGUN) * 29.6)):
            true = BEGUN + n / 29.6
            if not self._in(self.lost, 'cameras', true):
                events.append((self._after(true + 0.011 + uneven * 0.004 * (n % 3), 'cameras', 'tier'), 1, 'scene', true))
        ticks = {self._after(BEGUN + 0.5 + n / fps, 'tick', 'tier') for n in range(int((ENDS - BEGUN - 0.5) * fps))}
        events += [(at, 2, 'tick', at) for at in ticks]
        sampler = ct.GridSampler(fps, ['scene'], leader_stamped=True)
        self.patience = wait.Patience(sampler) if patient else None
        node, ticked = types.SimpleNamespace(_record_fps=fps), None
        self.integrity = ct.TakeIntegrity(['scene'], fps, leader_stamped=True)
        self.integrity.reset(TAKE)
        self.frames, self.most_per_tick, self.moments = [], 0, []
        for now, _, what, true in sorted(events):
            if what != 'tick':
                rings[what].append(true if what != 'scene' else now, 0.0 if what != 'scene' else true + 1e6, true)
                continue
            on_time = _ON_TIME(node, now)
            if self.patience is not None and ticked is not None and not on_time:
                self.patience.stood_still(ticked, now)
            ticked = now
            due = (now, {'scene': rings['scene'].snapshot()}, rings['follower'].snapshot(), rings['leader'].snapshot())
            if self.patience is not None:
                due = self.patience.as_of(*due)
            self.moments.append((now, due[0]))
            decided = sampler.decide_due(*due)
            self.most_per_tick = max(self.most_per_tick, len(decided))
            for d in decided:
                if TAKE <= d['g'] < ENDS - 2:
                    self.integrity.add(d)
                    self.frames.append((round(d['g'], 6), d['cams']['scene']['item'][3], d['fol'][3], d['lea'][3]))

    @staticmethod
    def _in(spans, who, at):
        """The end of the span this moment lies in, or None."""
        of = spans.get(who, [])
        return next((to for since, to in (of if isinstance(of, list) else [of]) if since < at < to), None)

    def _after(self, at, *who):
        for each in who:
            at = self._in(self.still, each, at) or at
        return at


@pytest.fixture(scope='module')
def undisturbed():
    record = Record()
    assert len(record.frames) == 120 and record.integrity.gap_source() is None and record.integrity.lost == 0
    return record


def _until(seconds):
    return (AT, AT + seconds)


def test_when_nothing_is_late_nobody_waits(undisturbed):
    """The sampler is given the present, and the very histories."""
    assert all(now == moment for now, moment in undisturbed.moments) and undisturbed.patience.longest_s == 0.0
    assert undisturbed.frames == Record(patient=False).frames
    patience = wait.Patience(ct.GridSampler(FPS, ['scene'], True))
    given = (10.0, {'scene': [(1, 9.99, 9.98, None)]}, [(1, 9.99, 9.99, None)], [(1, 9.99, 9.99, None)])
    for _ in range(2):
        seen = patience.as_of(*given)
        assert seen[0] == 10.0 and seen[1]['scene'] is given[1]['scene'] and seen[2] is given[2] and seen[3] is given[3]


@pytest.mark.parametrize('seconds', [0.12, 0.25, 0.4, 0.6, 0.85])
def test_readings_that_come_late_are_waited_for(undisturbed, seconds):
    record = Record({'arm': _until(seconds)})
    assert record.frames == undisturbed.frames
    assert record.integrity.gap_source() is None and record.integrity.lost == 0 and record.integrity.warning_de(1) == ''
    assert record.patience.longest_s > seconds - 0.15


@pytest.mark.parametrize('seconds', [0.12, 0.25, 0.3, 0.4, 0.45, 0.6, 0.75, 0.95])
def test_a_robot_tier_that_stands_still_costs_nothing(undisturbed, seconds):
    """What GitHub's Windows showed in an ordinary lesson: 0.25 to 0.40 s, several times."""
    record = Record({'tier': _until(seconds)})
    assert record.frames == undisturbed.frames
    assert record.integrity.gap_source() is None and record.integrity.lost == 0 and record.integrity.warning_de(1) == ''


@pytest.mark.parametrize('uneven', [False, True])
def test_nor_does_one_that_stands_still_again_and_again(uneven):
    """Three times in four seconds, so most of a camera's last pictures were late: how late they usually are is asked of the others."""
    again = [(TAKE + 0.4, TAKE + 0.8), (TAKE + 1.3, TAKE + 1.95), (TAKE + 2.4, TAKE + 3.2)]
    calm, slow = Record(uneven=uneven), Record({'tier': again}, uneven=uneven)
    assert slow.frames == calm.frames
    assert slow.integrity.gap_source() is None and slow.integrity.lost == 0 and slow.integrity.warning_de(1) == ''


def test_a_camera_whose_way_is_uneven_gives_the_same_picture_or_the_next():
    """The grid rule takes a picture as come after its camera's usual way when it came late (``capture_timeline._camera_key``), so on
    the edge it is one picture off; the arm is the same."""
    calm, slow = Record(uneven=True), Record({'tier': _until(0.4)}, uneven=True)
    assert [(g, state, action) for g, _, state, action in calm.frames] == [(g, state, action) for g, _, state, action in slow.frames]
    assert max(abs(a[1] - b[1]) for a, b in zip(calm.frames, slow.frames)) < 1.01 / 29.6
    assert slow.integrity.gap_source() is None and slow.integrity.lost == 0 and slow.integrity.warning_de(1) == ''


@pytest.mark.parametrize('seconds', [0.3, 0.45])
def test_nor_does_a_tick_or_a_picture_that_is_late(undisturbed, seconds):
    for who in ('tick', 'cameras'):
        record = Record({who: _until(seconds)})
        assert record.frames == undisturbed.frames, who
        assert record.integrity.gap_source() is None and record.integrity.lost == 0


@pytest.mark.parametrize('who, named', [('leader', ('leader', None)), ('follower', ('follower', None)), ('cameras', ('camera', 'scene'))])
def test_what_is_lost_is_a_hole_all_the_same(who, named):
    record = Record(lost={who: (AT, AT + 0.3)})
    assert record.integrity.gap_source() == named


def test_the_wait_is_as_long_as_the_board_waits_for_the_robot_tier():
    """``T_LINK_US`` of spec B: after a second without a heartbeat the arm stops following."""
    assert wait.WAIT_MAX_S == 1.0


def test_what_comes_later_than_the_wait_is_a_hole():
    record = Record({'arm': _until(1.6)})
    assert record.integrity.gap_source() == ('follower', None)
    assert max(now - moment for now, moment in record.moments) <= wait.WAIT_MAX_S + 1e-9


def test_a_source_that_is_gone_is_waited_for_no_longer_than_that():
    record = Record(lost={'leader': (AT, ENDS)})
    late = [(now, moment) for now, moment in record.moments if now > AT + 1.5]
    assert late and all(now - moment == pytest.approx(wait.WAIT_MAX_S) for now, moment in late)
    assert record.integrity.gap_source() == ('leader', None) and record.integrity.lost == 0


def test_the_moment_never_goes_back_and_gives_no_frame_up(undisturbed):
    for still in ({'tier': _until(0.45)}, {'arm': _until(0.85)}, {'arm': _until(1.6)}, {'tick': _until(0.5)}):
        record = Record(still)
        moments = [moment for _, moment in record.moments]
        assert moments == sorted(moments) and all(moment <= now for now, moment in record.moments)
        assert record.most_per_tick <= ct.SlotSampler.MAX_SLOTS_PER_TICK and record.integrity.lost == 0


def test_a_source_that_begins_late_does_not_turn_the_moment_back():
    """A camera's first picture was 0.3 s on its way; the frames before it are decided already."""
    patience = wait.Patience(ct.GridSampler(FPS, ['scene'], True))

    def arm(now):
        return [(1, now - 0.005, now - 0.005, None)]
    moments = [patience.as_of(now, {'scene': pictures}, arm(now), arm(now))[0] for now, pictures in (
        (9.97, []), (10.0, []), (10.03, [(1, 10.02, 9.7, None)]), (10.06, [(2, 10.05, 10.04, None)]))]
    assert moments == [9.97, 10.0, 10.0, 10.06]


def test_after_a_night_the_frames_of_the_night_are_given_up():
    """A PC that slept: one jump to a second ago, and no burst."""
    sampler = ct.GridSampler(FPS, ['scene'], True)
    patience = wait.Patience(sampler)
    ring = [(n + 1, 10.0 + n * 0.01, 10.0 + n * 0.01, None) for n in range(100)]
    sampler.decide_due(*patience.as_of(11.0, {'scene': ring}, ring, ring))
    decided = sampler.decide_due(*patience.as_of(30000.0, {'scene': ring}, ring, ring))
    assert len(decided) <= 2 and sampler.lost > 29000 * FPS


def test_a_hole_before_a_late_picture_is_seen():
    """The picture after the hole is still on its way when its frame is decided."""
    sampler = ct.GridSampler(FPS, ['scene'], True)
    integrity = ct.TakeIntegrity(['scene'], FPS, leader_stamped=True)
    moment, pictures = 20.0, [(n + 1, 19.0 + n / 30, 18.98 + n / 30, n) for n in range(20)]
    pictures.append((21, 20.4, 19.9, 'after the hole'))             # it came after the moment
    arm = [(n + 1, 18.0 + n * 0.01, 18.0 + n * 0.01, n) for n in range(260)]
    sampler.t0, integrity.start = 19.0, 19.0
    sampler.next_k = 29                                                  # g = 19.967
    sampler._cursor['camera:scene'] = pictures[17][2]
    sampler.last_seq['scene'] = 18
    late = {'scene': wait._by_then(pictures, moment)}
    decision, = sampler.decide_due(moment + 0.11, late, arm, arm)
    assert decision['cams']['scene']['item'][3] == 'after the hole'
    integrity.add(decision)
    assert integrity.gap_source() == ('camera', 'scene')


# ── a press counts for the moment it was made ────────────────────────────────

class Recorder:
    """The ``DataManager``'s states as far as a press meets them."""

    def __init__(self, monkeypatch):
        self.now, self.status, self.run_entered_mono, self.did = 100.0, 'run', 98.0, []
        monkeypatch.setattr(wait, 'time', types.SimpleNamespace(monotonic=lambda: self.now))
        self.patience = wait.Patience(ct.GridSampler(FPS, ['scene'], True))

    def get_status(self):
        return self.status

    def record_early_save(self):
        self.did.append('save')
        self.status = 'save'

    def record_finish(self):
        self.did.append('finish')
        self.status = 'finish'

    def presses(self, kind, at):
        self.now = at
        return self.patience.press(kind, self, 1.0)

    def decides(self, *moments):
        """The frames that go into the take."""
        taken = []
        for g in moments:
            if self.status != 'run' or self.patience.ends_the_take(self, g):
                break
            taken.append(g)
        return taken


@pytest.fixture
def recorder(monkeypatch):
    return Recorder(monkeypatch)


@pytest.mark.parametrize('kind', ['save', 'finish'])
def test_the_take_ends_with_the_last_frame_up_to_the_press(recorder, kind):
    assert recorder.presses(kind, 100.5) and recorder.did == []
    assert recorder.decides(100.3, 100.4, 100.5, 100.6, 100.7) == [100.3, 100.4, 100.5]
    assert recorder.did == [kind]
    recorder.status = 'run'
    assert recorder.decides(100.8) == [100.8], 'it counts once'


def test_a_second_press_moves_nothing_and_may_ask_for_more(recorder):
    assert recorder.presses('save', 100.5) and recorder.presses('finish', 100.7) and recorder.presses('save', 100.8)
    assert recorder.decides(100.5, 100.6) == [100.5] and recorder.did == ['finish']


def test_a_press_goes_with_its_take(recorder):
    """„Wiederholen" without a pause: the new take runs at once, and „Jetzt speichern" was not meant for it."""
    recorder.presses('save', 100.5)
    recorder.run_entered_mono = 100.6
    assert recorder.patience.ends_the_take(recorder, 98.7) and recorder.did == []
    assert recorder.decides(100.7, 100.8) == [100.7, 100.8]


@pytest.mark.parametrize('kind, does', [('save', []), ('finish', ['finish'])])
def test_a_take_that_is_full_first(recorder, kind, does):
    recorder.presses(kind, 100.5)
    recorder.status = 'save'
    recorder.patience.ends_the_take(recorder, 98.5)                      # the tick's own look: its moment is far behind
    assert recorder.did == does


def test_frames_that_never_come_hold_no_press(recorder):
    recorder.presses('save', 100.5)
    assert not recorder.patience.ends_the_take(recorder, 102.4 - 2 * wait.WAIT_MAX_S) and recorder.did == []
    assert recorder.patience.ends_the_take(recorder, 102.6 - 2 * wait.WAIT_MAX_S) and recorder.did == ['save']


def test_outside_a_take_and_in_a_young_one_it_is_as_ever(recorder):
    assert not recorder.presses('save', 98.9), 'the recorder answers „erst seit weniger als einer Sekunde"'
    for status in ('warmup', 'reset', 'save', 'finish'):
        recorder.status = status
        assert not recorder.presses('save', 100.5) and not recorder.presses('finish', 100.5)
    assert not recorder.patience.ends_the_take(recorder, 200.0) and recorder.did == []


@pytest.mark.parametrize('still', [{'arm': _until(0.4)}, {'tier': _until(0.45)}])
def test_without_the_wait_such_a_take_is_not_the_same(undisturbed, still):
    """The negative control, and why the wait is there: with the readings right and late, the take was lost or held old values."""
    record = Record(still, patient=False)
    assert record.frames != undisturbed.frames
    assert record.integrity.gap_source() is not None or record.integrity.lost > 0 or record.integrity.warning_de(1)


# ── who is asked for a hole ──────────────────────────────────────────────────

PC = ('pc', None)


def named(record):
    return record.patience.gap_source(record.integrity)


@pytest.mark.parametrize('seconds', [0.3, 0.6, 0.95])
def test_a_hole_the_pc_made_is_the_pc_s(seconds):
    """Everything on it stood still, so nothing was seen and read meanwhile, and it looks like the camera's fault."""
    record = Record({'tier': _until(seconds)}, lost={who: _until(seconds) for who in ('cameras', 'leader', 'follower')})
    assert record.integrity.gap_source() == ('camera', 'scene') and named(record) == PC


def test_a_robot_tier_that_stands_still_for_longer_gives_frames_up_and_says_so():
    """The board has stopped the arm by then."""
    record = Record({'tier': _until(1.4)})
    assert record.integrity.gap_source() is None and record.integrity.lost > 0 and 'fehl' in record.integrity.warning_de(1)


@pytest.mark.parametrize('still', [{}, {'tier': _until(1.4)}, {'tier': (AT + 0.3, AT + 0.6)}, {'tier': (AT + 0.1, AT + 0.7)}])
@pytest.mark.parametrize('who, source', [('cameras', ('camera', 'scene')), ('leader', ('leader', None)), ('follower', ('follower', None))])
def test_what_somebody_can_put_right_is_named(still, who, source):
    """A plug that is out for longer than the PC stood still, at another time or in the middle of it."""
    record = Record(still, lost={who: (AT - 1.2, AT - 0.6) if still.get('tier') == _until(1.4) else (AT, AT + 1.0)})
    assert record.integrity.gap_source() is not None and named(record) == source


def test_a_take_without_a_hole_blames_nobody(undisturbed):
    assert named(undisturbed) is None and named(Record({'tier': _until(0.4)})) is None


@pytest.mark.parametrize('fps', [3, 5, 8, 10, 15, 30, 60])
@pytest.mark.parametrize('who, source', [('cameras', ('camera', 'scene')), ('leader', ('leader', None))])
def test_a_loose_plug_is_named_at_every_frame_rate(fps, who, source):
    """At 9 and fewer every ordinary tick was once a late one. (At 1 and 2 the sampler decides no frame, for no robot.)"""
    record = Record(lost={who: (AT, AT + 0.6)}, fps=float(fps))
    assert record.integrity.gap_source() == named(record) == source


@pytest.mark.parametrize('fps', [5, 8, 15, 30])
def test_so_is_the_pc(fps):
    record = Record({'tier': _until(0.7)}, lost={who: _until(0.7) for who in ('cameras', 'leader', 'follower')}, fps=float(fps))
    assert record.integrity.gap_source() is not None and named(record) == PC


@pytest.mark.parametrize('ticks, says', [
    ([(0.05, 0.11)], ('camera', 'scene')),                               # one that came late in a hole of 0.27 s: not its reason
    ([(0.0, 0.06), (0.06, 0.13), (0.13, 0.19), (0.19, 0.26)], PC),       # every one of them: the PC had too much to do
    ([(0.0, 0.26)], PC)])
def test_what_covers_most_of_a_hole_is_its_reason(ticks, says):
    integrity = ct.TakeIntegrity(['scene'], FPS, leader_stamped=True)
    integrity.reset(100.0)
    for n in range(30):
        at = 100.0 + n / FPS
        seen = at if not 10 < n < 19 else 100.0 + 10 / FPS
        integrity.add({'g': at, 'r': at, 'cams': {'scene': {'item': (n + 1, at, seen, None), 'repeat': False, 'skip': 0, 'step': 1, 'rate': None}},
                       'fol': (n + 1, at, at, None), 'lea': (n + 1, at, at, None)})
    (whose, begins, ends), = integrity.holes()
    assert whose == ('camera', 'scene') and ends - begins == pytest.approx(8 / FPS, abs=1e-6)
    patience = wait.Patience(ct.GridSampler(FPS, ['scene'], True))
    for since, to in ticks:
        patience.stood_still(begins + since, begins + to)
    assert patience.gap_source(integrity) == says
    for n in range(1000):                        # and it is still known at the end of a long take on such a PC
        patience.stood_still(200.0 + n * 0.06, 200.06 + n * 0.06)
    assert patience.gap_source(integrity) == says


def test_what_lies_before_a_hole_is_not_walked_through():
    """It is asked after every frame of a take with a hole, on just the PC that is late already: all of 2,048 late ticks took up
    to 27 of a frame's 33 ms. And it says what a look at all of them says."""
    walked = []

    def noted(items):
        for item in items:
            walked.append(item)
            yield item

    class Walked(deque):
        def __iter__(self):
            return noted(super().__iter__())

        def __reversed__(self):
            return noted(super().__reversed__())

    dice = random.Random(3)
    patience = wait.Patience(ct.GridSampler(FPS, ['scene'], True))
    answers = set()
    for _ in range(300):
        late, at = [], 0.0
        for _ in range(200):
            since = at + dice.choice([0.0, 0.0, 0.1, 0.5]) * dice.random()
            at = since + dice.uniform(0.05, 0.3)
            late.append((since, at))
        patience._stood_still = Walked(late)
        begins = dice.uniform(0.0, at)
        ends = begins + dice.uniform(0.25, 1.5)
        stood = sum(max(0.0, min(ends, to) - max(begins, since)) for since, to in late)
        walked.clear()
        answers.add(patience._explains(begins, ends, 0.25))
        assert patience._explains(begins, ends, 0.25) is (stood > (ends - begins) / 2 and ends - begins - stood < 0.25)
        assert len(walked) <= 2 * (sum(to > begins for _, to in late) + 1)
    assert answers == {True, False}


@pytest.mark.parametrize('stopped, leads, stood, says', [
    (('leader', None), 'teleop_off', 1.2, PC),                           # the board let nobody lead any more
    (('leader', None), 'teleop_off', 0.6, ('leader', None)),             # so short a stand-still ends no teleoperation
    (('leader', None), 'teleop_off', 0.0, ('leader', None)),
    (('leader', None), 'leader_missing', 1.2, ('leader', None)),         # the arm link says so: it is the leader's cable
    (('leader', None), '', 1.2, ('leader', None)),
    (('camera', 'scene'), 'teleop_off', 1.2, ('camera', 'scene')),
    (('follower', None), 'teleop_off', 1.2, ('follower', None))])
def test_who_ended_the_session(stopped, leads, stood, says):
    patience = wait.Patience(ct.GridSampler(FPS, ['scene'], True))
    if stood:
        patience.stood_still(50.0, 50.03 + stood)
    assert patience.who_stopped(stopped, leads, 53.0) == says
    assert patience.who_stopped(stopped, leads, 90.0) == stopped, 'that is long ago'
