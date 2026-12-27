#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A movement goes out whole where the rail takes it whole (spec C, C6-01b): the native app's arm link feeds the
board ahead of time, so a pause of the PC costs nothing, and „Stopp" is a request of its own. Every other publisher
gets the pieces of a second it always got: the images' driver, the simulator, every test."""

from __future__ import annotations

import threading
import time

import pytest

from physical_ai_server.workflow import trajectory_builder as tb

HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
THERE = [0.9, 1.2, 1.1, -0.6, 0.0, 0.9]


class Node:
    """A publisher as the node has one: a bound method, another object at each look."""

    def __init__(self, takes_s: float = 0.0) -> None:
        self.messages: list = []
        self.taken = threading.Event()
        self._takes_s = takes_s

    def publishes(self, points) -> None:
        time.sleep(self._takes_s)
        self.messages.append([(list(q), t) for q, t, *_ in points])
        self.taken.set()


@pytest.fixture
def entered(monkeypatch):
    """``entered(function, stop)``, until the test's end."""
    monkeypatch.setattr(tb, '_takes_whole', {})
    return lambda function, stop, begins_at=list: tb.takes_whole_movements(function, stop, begins_at)


@pytest.fixture
def no_waiting(monkeypatch):
    """The pacing ends at once; how long it was to wait is in ``.paced``."""
    clock = type('Clock', (), {'now': 0.0, 'paced': 0.0})()

    def sleeps(seconds):
        clock.now += seconds
        clock.paced += seconds
    monkeypatch.setattr(tb, 'time', type('time', (), {'monotonic': staticmethod(lambda: clock.now), 'sleep': staticmethod(sleeps)}))
    return clock


def test_a_movement_is_one_message_with_the_points_it_was_made_of(entered, no_waiting):
    node = Node()
    entered(Node.publishes, lambda: None)
    points = tb.build_segment(HOME, THERE, 3.7)
    assert tb.chunked_publish(node.publishes, points, lambda: False)
    assert node.messages == [points] and len(points) == 111
    assert no_waiting.paced == pytest.approx(3.7), 'the next one begins when this one is over'


def test_who_is_not_entered_gets_today_s_pieces(entered, no_waiting):
    entered(Node.publishes, lambda: pytest.fail('this one is nobody s to stop'))
    points, pieces = tb.build_segment(HOME, THERE, 3.7), []
    assert tb.chunked_publish(pieces.append, points, lambda: False)
    assert [len(piece) for piece in pieces] == [30, 31, 31, 22]
    assert [piece[0][1] for piece in pieces[1:]] == [0.0] * 3 and pieces[1][0][0] == pieces[0][-1][0]
    stopped = iter([False] * 40 + [True] * 1000)
    assert not tb.chunked_publish(pieces.append, points, lambda: next(stopped))


def test_a_very_long_one_goes_in_parts_and_each_begins_where_the_last_one_ended(entered, no_waiting):
    """The longest take is 120 s; at a quarter of its speed that is 480."""
    node = Node()
    entered(Node.publishes, lambda: None)
    points = [([k / 1000, *HOME[1:]], (k + 1) / 30) for k in range(9000)]
    assert tb.chunked_publish(node.publishes, points, lambda: False)
    first, second = node.messages
    assert (len(first), len(second)) == (6000, 3001)
    assert second[0] == (first[-1][0], 0.0) and second[1][1] == pytest.approx(1 / 30)
    assert no_waiting.paced == pytest.approx(300.0)


def test_stopp_in_a_movement_asks_for_the_stop_and_waits_for_it(entered):
    node, stop, asked = Node(), threading.Event(), []

    def stops():
        asked.append(time.monotonic())
        time.sleep(0.2)                      # the arm brakes
        asked.append('stands')
    entered(Node.publishes, stops)
    pressed = threading.Timer(0.3, stop.set)
    pressed.start()
    begun = time.monotonic()
    assert not tb.chunked_publish(node.publishes, tb.build_segment(HOME, THERE, 5.0), stop.is_set)
    assert asked[0] - begun < 2.0 and asked[-1] == 'stands' and len(node.messages) == 1


def test_stopp_is_not_kept_waiting_by_a_movement_that_has_no_answer_yet(entered):
    """FAILS FIRST (27 December): the arm link asks for a late answer for up to a second, and ``publisher`` returns with it."""
    node, stop, asked = Node(takes_s=0.8), threading.Event(), []
    entered(Node.publishes, lambda: asked.append(node.taken.is_set()))
    pressed = threading.Timer(0.2, stop.set)
    pressed.start()
    begun = time.monotonic()
    assert not tb.chunked_publish(node.publishes, tb.build_segment(HOME, THERE, 5.0), stop.is_set)
    assert asked[0] is False, 'it was asked for while the movement was still on its way'
    assert asked[-1] is True, 'and once more when it is there: it may have come behind the ones before'
    assert time.monotonic() - begun < 3.0, 'the movement lasts five seconds'


@pytest.mark.parametrize('how', ['done', 'stopped', 'refused'])
def test_nobody_looks_for_stopp_any_more_when_the_movement_is_over(entered, how):
    node, before = Node(), set(threading.enumerate())
    entered(Node.publishes, lambda: None)
    points = tb.build_segment(HOME, THERE, 0.2, velocity_limit=100.0)
    if how == 'refused':
        points = [(None, 0.1)]
        with pytest.raises(TypeError):
            tb.chunked_publish(node.publishes, points, lambda: False)
    else:
        assert tb.chunked_publish(node.publishes, points, lambda: how == 'stopped') is (how == 'done')
    assert set(threading.enumerate()) == before


def test_without_a_stop_nobody_is_asked(entered):
    entered(Node.publishes, lambda: pytest.fail('nobody pressed anything'))
    assert tb.chunked_publish(Node().publishes, tb.build_segment(HOME, THERE, 0.2, velocity_limit=100.0), lambda: False)


def test_the_last_one_who_enters_it_has_it(entered, no_waiting):
    node, asked = Node(), []
    entered(Node.publishes, lambda: asked.append('the first'))
    entered(Node.publishes, lambda: asked.append('the second'))
    assert not tb.chunked_publish(node.publishes, tb.build_segment(HOME, THERE, 5.0), lambda: bool(node.messages))
    assert set(asked) == {'the second'}


def test_a_movement_begins_where_the_rail_says_and_at_the_reading_of_everybody_else(entered):
    node, reading, told = Node(), [0.1] * 6, [0.2] * 6
    assert tb.begins_at(node.publishes, reading) == reading and tb.begins_at(None, tuple(reading)) == reading
    entered(Node.publishes, lambda: None, lambda at: told if at == reading else pytest.fail('it is told where the arm is'))
    assert tb.begins_at(node.publishes, tuple(reading)) == told
    assert tb.begins_at(lambda points: None, reading) == reading, 'the simulator has a publisher of its own'
