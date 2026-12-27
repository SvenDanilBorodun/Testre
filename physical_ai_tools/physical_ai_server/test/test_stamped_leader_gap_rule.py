# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""When a take is recorded again because the leader's readings have a hole (spec C, C5-01), with a leader whose readings
carry their own time (the V1's). An unstamped leader (the OMX's) is judged as before: ``test_capture_timeline.py`` holds it,
unedited.

Two rules are the stamped leader's own. Its hole counts whatever the follower's delivery did meanwhile: the discount exists
because a server that stands still delays an UNSTAMPED leader, while a stamped one's readings keep their time. And a frame
whose arm data is as old as a hole counts as one also when the readings come later after all: the frame keeps the old value."""

from __future__ import annotations

import hashlib
import inspect
import types

import pytest

from physical_ai_server.communication import capture_timeline as ct
from physical_ai_server.communication import patience as wait

FPS = 30.0
PERIOD = 0.01


def _arm(until, holes=(), late=(), start=0.0, name='m'):
    """100 readings a second, each at its own time (arrival = t), but those inside ``holes``; ``late``: ``(from, to, comes)``,
    readings of that stretch reach the ring only at ``comes``. ``[(when it is in the ring, item)]``."""
    out, seq = [], 0
    for n in range(int(round((until - start) / PERIOD))):
        t = start + n * PERIOD + 0.0004
        if any(a < t < b for a, b in holes):
            continue
        seq += 1
        comes = next((when for a, b, when in late if a < t < b), t + 0.002)
        out.append((comes, (seq, t, t, f'{name}{seq}')))
    return out


def _camera(until):
    out = []
    for n in range(int(until * 30)):
        t = n / 30.0 + 0.004
        out.append((t + 0.01, (n + 1, t + 0.01, t, f'c{n}')))
    return out


def _take(follower, leader, seconds=3.0, stamped=True, blocked=()):
    """The record tick's own loop over these rings. ``blocked``: ``(from, to)``, the tick alone stands still."""
    camera = _camera(seconds)
    sampler = ct.GridSampler(FPS, ['scene'], leader_stamped=stamped)
    integrity = ct.TakeIntegrity(['scene'], FPS, **({'leader_stamped': True} if stamped else {}))
    verdicts, frames, now = [], [], 0.5
    while now < seconds:
        if not any(a <= now < b for a, b in blocked):
            def ring(source):
                return [item for comes, item in source if comes <= now][-256:]
            for decision in sampler.decide_due(now, {'scene': ring(camera)[-64:]}, ring(follower), ring(leader)):
                integrity.add(decision)
                frames.append(decision)
                verdicts.append(integrity.gap_source())
        now += 1.0 / FPS
    return integrity, verdicts, frames


def test_a_stamped_leader_s_hole_counts_beside_a_hole_of_the_follower():
    follower, leader = _arm(3.0, holes=[(1.55, 1.70)]), _arm(3.0, holes=[(1.5, 1.8)])
    integrity, verdicts, _ = _take(follower, leader)
    assert integrity.gap_source() == ('leader', None)
    assert verdicts[-1] == ('leader', None)


def test_an_unstamped_leader_keeps_its_discount():
    """The same rings, and the rule of today's product: nothing changes for an OMX."""
    follower, leader = _arm(3.0, holes=[(1.55, 1.70)]), _arm(3.0, holes=[(1.5, 1.8)])
    integrity, _, _ = _take(follower, leader, stamped=False)
    assert integrity.gap_source() is None


@pytest.mark.parametrize('hole, again', [(0.20, False), (0.30, True)])
def test_only_a_hole_as_long_as_the_rule_says_counts(hole, again):
    integrity, _, _ = _take(_arm(3.0), _arm(3.0, holes=[(1.5, 1.5 + hole)]))
    assert (integrity.gap_source() == ('leader', None)) is again


@pytest.mark.parametrize('stall', [0.5, 1.0, 2.0])
def test_a_record_tick_that_stands_still_makes_no_hole(stall):
    """The readings came in time; what is lost are the slots the sampler gives up."""
    integrity, _, frames = _take(_arm(4.0), _arm(4.0), seconds=4.0, blocked=[(1.0, 1.0 + stall)])
    assert integrity.gap_source() is None
    assert integrity.lost > 0
    assert max(frame['r'] - frame['lea'][2] for frame in frames) < 0.02


LATE = [(1.5, 2.1, 2.1)]


@pytest.mark.parametrize('follower, leader, named', [((), LATE, 'leader'), (LATE, (), 'follower'), (LATE, LATE, 'follower')])
def test_readings_that_come_too_late_do_not_take_the_verdict_back(follower, leader, named):
    """0.6 s in which nothing reached the recorder while its tick went on: the slots were decided with the old reading. Then
    all of it comes, each reading with its own time, and there is no hole between the readings any more."""
    integrity, verdicts, frames = _take(_arm(3.0, late=follower), _arm(3.0, late=leader))
    source = 'lea' if named == 'leader' else 'fol'
    assert max(frame['r'] - frame[source][2] for frame in frames) > 0.4, 'the frames hold an old value'
    assert integrity.gap_source() == (named, None) and verdicts[-1] == (named, None)


@pytest.mark.parametrize('stamped, named', [(True, ('leader', None)), (False, None)])
def test_a_take_that_begins_with_an_old_action_is_no_take(stamped, named):
    """What stands still began before the take did. The random walk found it: only 0.1 s of the hole lay inside the take, and its
    first frames held where the hand had been half a second before."""
    integrity = ct.TakeIntegrity(['scene'], FPS, leader_stamped=stamped)
    integrity.reset(10.0)
    for n in range(4):
        g = 10.0 + n / FPS
        integrity.add({'g': g, 'r': g, 'cams': {'scene': {'item': (n + 1, g, g, None), 'repeat': False, 'skip': 0, 'step': 1, 'rate': None}},
                       'fol': (n + 1, g, g, None), 'lea': (1, 9.5, 9.5, None)})
    for n in range(4, 30):
        g = 10.0 + n / FPS
        integrity.add({'g': g, 'r': g, 'cams': {'scene': {'item': (n + 1, g, g, None), 'repeat': False, 'skip': 0, 'step': 1, 'rate': None}},
                       'fol': (n + 1, g, g, None), 'lea': (n, g, g, None)})
    assert integrity.gap_source() == named


@pytest.mark.parametrize('stamped, named', [(True, ('camera', 'scene')), (False, None)])
def test_a_take_that_begins_with_an_old_picture_is_no_take(stamped, named):
    """The same for a camera that stood still over the beginning (the check of the cameras found it): its first frames show the desk
    of 0.4 s before."""
    integrity = ct.TakeIntegrity(['scene'], FPS, leader_stamped=stamped)
    integrity.reset(10.0)
    for n in range(30):
        g = 10.0 + n / FPS
        at = 9.6 if n < 3 else g
        integrity.add({'g': g, 'r': g, 'cams': {'scene': {'item': (max(1, n - 1), g, at, None), 'repeat': n in (1, 2), 'skip': 0, 'step': 1,
                                                          'rate': None}}, 'fol': (n + 1, g, g, None), 'lea': (n + 1, g, g, None)})
    assert integrity.gap_source() == named


def test_a_camera_the_recorder_waits_for_keeps_its_pictures_own_time():
    """1.2 s in which the robot tier stood still and the pictures waited in the socket. The other clock puts them at half a second."""
    for clock, late in ((ct.LateClockMap(), 0.0), (ct.ClockMap(), 0.7)):
        for n in range(60):
            assert clock.map(100.0 + n / 30 + 0.01, 5000.0 + n / 30) == pytest.approx(100.0 + n / 30 + 0.01, abs=1e-6)
        assert clock.map(103.2, 5002.0) == pytest.approx(102.01 + late - (0.01 if late else 0.0), abs=1e-6)
    assert ct.LateClockMap.MAX_LAG_S == 1.5 and wait.WAIT_MAX_S + 0.5 <= ct.LateClockMap.MAX_LAG_S < ct.ClockMap.WINDOW_S


def _row(doubt):
    sec, nanosec = divmod(int(round(doubt * 1e9)), 1_000_000_000)
    return types.SimpleNamespace(points=[types.SimpleNamespace(time_from_start=types.SimpleNamespace(sec=sec, nanosec=nanosec))])


@pytest.mark.parametrize('took, named', [(0.003, None), (0.14, None), (0.22, None), (0.30, ('leader', None)), (2.0, ('leader', None))])
def test_a_reading_is_as_old_as_it_can_be(took, named):
    """The arm link stood still between its question to the leader and the answer. The reading comes with the middle as its time and
    half of the answer's time as its doubt; the next one is there 10 ms after the answer. Dated by the middle alone, half of a
    stand-still was no hole up to half a second."""
    integrity = ct.TakeIntegrity(['scene'], FPS, leader_stamped=True)
    integrity.reset(10.0)
    asked = 11.0
    readings = [(10.0 + n * 0.01, _row(0.0015)) for n in range(100)]
    readings += [(asked + took / 2, _row(took / 2))]
    readings += [(asked + took + 0.01 * n, _row(0.0015)) for n in range(1, 300)]
    for n in range(100):
        g = 10.0 + n / FPS
        at, row = [reading for reading in readings if reading[0] <= g][-1]
        integrity.add({'g': g, 'r': g, 'cams': {'scene': {'item': (n + 1, g, g, None), 'repeat': False, 'skip': 0, 'step': 1, 'rate': None}},
                       'fol': (n + 1, g, g, None), 'lea': (n, at, at, row)})
    assert integrity.gap_source() == named


def test_an_unstamped_leader_is_judged_as_before_when_it_comes_late():
    """Its readings are dated by their arrival, and a delay of both is a stall of the server (today's rule)."""
    integrity, _, _ = _take(_arm(3.0, late=LATE), _arm(3.0, late=LATE), stamped=False)
    assert integrity.gap_source() is None


def test_a_new_take_begins_without_the_last_one_s_holes():
    integrity, _, _ = _take(_arm(3.0, late=[(1.5, 2.1, 2.1)]), _arm(3.0, holes=[(1.5, 1.8)]))
    integrity.reset(3.0)
    assert integrity.gap_source() is None


def test_the_flag_is_a_keyword_and_off_by_default():
    """The third positional parameter is the threshold."""
    parameter = inspect.signature(ct.TakeIntegrity).parameters['leader_stamped']
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY and parameter.default is False


# What C5-01 may not edit (owner OQ-C3; SPEC-B 8.7): the source of each class as it was on 2026-12-25.
@pytest.mark.parametrize('name, digest', [
    ('ClockMap', '5c0b8a6f5e8b1859'), ('SourceHistory', '2b397bc4e11f9458'), ('SlotSampler', '5429fa68a0dbf2d0'), ('GridSampler', '81893244f2dc23da')])
def test_the_clock_and_the_samplers_are_as_they_were(name, digest):
    source = inspect.getsource(getattr(ct, name)).replace('\r\n', '\n').encode('utf-8')
    assert hashlib.sha256(source).hexdigest()[:16] == digest
