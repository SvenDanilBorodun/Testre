#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The first programs of a class, played whole on both arms, with the arm in the camera's picture (``lesson_world``).

A cube the arm hides is found; a question never moves the arm from a place the program chose; a cube with a neighbour is
gripped from its free side; a cube in a hand is waited for until it lies.
"""

from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

import lesson_world as L
from lesson_world import Cube, GRASP, HOME, Lesson, drop, pin, remember, say, step, value, while_visible, with_ziel
from physical_ai_server.workflow import scene_fixture as sf
from physical_ai_server.workflow.handlers import motion
from pupil_required import require_pupil

ARMS = ('v1', 'omx')
MOVES_DE = 'Der Arm verdeckt vielleicht „Würfel“ — er fährt aus dem Bild und schaut noch einmal.'
STAYS_DE = ('Der Arm verdeckt vielleicht „Würfel“ — er bleibt stehen, weil das Programm ihn hierhin gefahren hat. '
            'Für freie Sicht vorher „Grundstellung“ einsetzen.')
HOLDS_DE = 'Der Arm verdeckt vielleicht „Würfel“ — er bleibt stehen, weil er etwas hält.'
WAITS_DE = 'Warte auf „Würfel" — bitte ein Objekt in den Greifbereich legen.'
SEES = value('edubotics_see_object')
COUNT = value('edubotics_count_object')
FIND = value('edubotics_find_object')
WAIT_SEEN = value('edubotics_wait_until_object_seen', TIMEOUT='3')


@pytest.fixture(params=ARMS)
def lesson(request, monkeypatch, tmp_path):
    require_pupil()
    return Lesson(request.param, monkeypatch, tmp_path)


def at(lesson, r, az_deg):
    """A place of the printed zone, in W."""
    x, y = r * math.cos(math.radians(az_deg)), r * math.sin(math.radians(az_deg))
    assert sf.in_zone(sf.ARMS[lesson.kind], x, y)
    return lesson.base_x + x, y


def hidden(lesson):
    """A place the arm at the Grundstellung stands before."""
    return at(lesson, 0.20, -8.0)


def seen_place(lesson):
    return at(lesson, 0.20, 40.0)


def ziel_a(lesson):
    return pin('A', *at(lesson, 0.20, -55.0))


# ── 1. the arm before the camera ─────────────────────────────────────────────
def _share_hidden(lesson, joints):
    """The share of the printed zone where the arm covers a corner of a cube's tag."""
    lesson.joints = list(joints) + [lesson.open]
    mask = np.zeros((sf.CAPTURE['height'], sf.CAPTURE['width']), np.uint8)
    for hull in lesson.arm_outlines():
        cv2.fillConvexPoly(mask, np.round(hull).astype(np.int32), 1)
    spec, covered = sf.ARMS[lesson.kind], []
    for x in np.arange(0.0, 0.40, 0.01):
        for y in np.arange(-0.40, 0.40, 0.01):
            if sf.in_zone(spec, x, y):
                h = L.TAG_M / 2.0
                tag = [(lesson.base_x + x + a, y + b, sf.MAT_THICKNESS_M + L.CUBE_M) for a in (-h, h) for b in (-h, h)]
                uv = np.round(lesson.cam.project(np.array(tag))).astype(int)
                covered.append(any(0 <= u < mask.shape[1] and 0 <= v < mask.shape[0] and mask[v, u] for u, v in uv))
    return float(np.mean(covered))


def test_the_arm_hides_a_part_of_the_zone_at_home_and_none_out_of_the_picture(lesson):
    assert 0.12 < _share_hidden(lesson, lesson.home) < 0.35
    assert _share_hidden(lesson, lesson.observe) == 0.0
    rng = np.random.default_rng(3)
    for _ in range(12):             # as near as leave_the_picture counts as out of it
        near = np.add(lesson.observe, rng.choice([-1.0, 1.0], lesson.n) * motion._OUT_OF_PICTURE_TOL_RAD)
        assert _share_hidden(lesson, near) == 0.0


def test_the_first_program_takes_a_cube_the_arm_hides(lesson):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    phase, why, log = lesson.play(ziel_a(lesson), HOME, GRASP, drop('A'), HOME)
    assert (phase, why) == ('finished', '')
    assert lesson.closes == [(20, [])]
    assert log.count(MOVES_DE) == 1 and lesson.left_the_picture() == 1
    assert log.index(MOVES_DE) < log.index('„Würfel" gegriffen.')
    assert not any(line.startswith('Warte auf') for line in log)


def test_a_cube_in_the_picture_is_taken_without_another_way(lesson):
    lesson.cubes = [Cube(20, *seen_place(lesson), 0.3)]
    phase, _why, log = lesson.play(ziel_a(lesson), HOME, GRASP, drop('A'), HOME)
    assert phase == 'finished' and lesson.closes == [(20, [])]
    assert lesson.left_the_picture() == 0 and MOVES_DE not in log


def test_before_it_waits_the_arm_leaves_the_picture_and_sees_the_cube_laid_there(lesson):
    x, y = hidden(lesson)
    cube = Cube(20, 0.0, 0.0, 0.3, way=lambda t: (x, y) if t > 15.0 else (-3.0, 0.0))
    lesson.cubes = [cube]
    phase, _why, log = lesson.play(ziel_a(lesson), HOME, GRASP, drop('A'), HOME, wait_s=30.0)
    assert phase == 'finished' and lesson.closes == [(20, [])]
    assert log.index(MOVES_DE) < log.index(WAITS_DE)
    assert lesson.left_the_picture() == 1


@pytest.mark.parametrize('ask,said', [(SEES, 'wahr'), (COUNT, '1'), (WAIT_SEEN, 'wahr')])
def test_a_question_from_the_grundstellung_answers_what_lies_there(lesson, ask, said):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    phase, why, log = lesson.play(HOME, say(ask), say(ask))
    assert (phase, why) == ('finished', '')
    assert [line for line in log if line == said] == [said, said], log
    assert lesson.left_the_picture() == 1 and log.count(MOVES_DE) == 1


def test_the_count_moves_the_arm_only_for_a_cube_it_may_hide(lesson):
    lesson.cubes = [Cube(20, *seen_place(lesson)), Cube(21, *at(lesson, 0.20, -40.0))]
    _phase, _why, log = lesson.play(HOME, say(COUNT))
    assert '2' in log and lesson.left_the_picture() == 0
    lesson.path.clear()
    lesson.cubes[1].x, lesson.cubes[1].y = hidden(lesson)
    _phase, _why, log = lesson.play(HOME, say(COUNT))
    assert '2' in log and lesson.left_the_picture() == 1


def test_the_single_steps_take_a_hidden_cube(lesson):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    phase, why, _log = lesson.play(
        ziel_a(lesson), HOME, remember(FIND), with_ziel('edubotics_move_above'), with_ziel('edubotics_descend_to'),
        with_ziel('edubotics_close_on_object'), L.LIFT, drop('A'), HOME)
    assert (phase, why) == ('finished', '') and lesson.closes == [(20, [])]


def test_as_long_as_i_see_one_leaves_none_behind(lesson):
    lesson.cubes = [Cube(20, *at(lesson, 0.13, -8.0), 0.3), Cube(21, *at(lesson, 0.23, 0.0), 1.0)]
    assert not any(d.aruco_id for d in lesson.perception.detect(lesson.frame(), 'scene', 'apriltag'))    # both hidden
    loop = {'type': 'controls_whileUntil', 'fields': {'MODE': 'WHILE'},
            'inputs': {'BOOL': SEES, 'DO': {'block': L.stack(GRASP, drop('A'))}}}
    phase, why, _log = lesson.play(ziel_a(lesson), HOME, loop, HOME)
    assert (phase, why) == ('finished', '')
    assert sorted(tag for tag, _ in lesson.closes) == [20, 21]


def test_python_finds_the_hidden_cube_too(lesson):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    ax, ay = at(lesson, 0.20, -55.0)
    phase, why, log = lesson.play_python(
        'robot.home()\n'
        'while robot.sees("wuerfel"):\n'
        '    robot.grasp("wuerfel")\n'
        f'    robot.drop_at(({ax}, {ay}, 0.0))\n'
        'robot.home()\n')
    assert (phase, why) == ('finished', '') and lesson.closes == [(20, [])], log


def test_nothing_is_carried_out_of_the_picture(lesson):
    lesson.cubes = [Cube(20, *seen_place(lesson), 0.3)]
    phase, _why, log = lesson.play(ziel_a(lesson), HOME, GRASP, say(COUNT), say(COUNT), drop('A'), HOME)
    assert phase == 'finished' and lesson.left_the_picture() == 0
    assert log.count(HOLDS_DE) == 1             # said once, not at every look


# a step that depends on where the arm stands (and what shows where it happened), in blocks and in Python
CLOSE = step('edubotics_close_gripper')
STEPS = {
    'lift': ([L.LIFT], 'robot.lift()'),
    'pin_current': ([step('edubotics_destination_current', NAME='hier'), HOME, L.move_to('hier')],
                    'robot.pin_current("hier")\nrobot.home()\nrobot.move_to("hier")'),
    'close_gripper': ([CLOSE], 'robot.close_gripper()'),
    'open_gripper': ([CLOSE, step('edubotics_open_gripper')], 'robot.close_gripper()\nrobot.open_gripper()'),
}


@pytest.mark.parametrize('name', STEPS)
def test_a_step_after_a_question_happens_where_the_program_put_the_arm(lesson, name):
    """The same joints with a question that sees nothing as without it, in blocks and in Python."""
    blocks, line = STEPS[name]
    x, y = at(lesson, 0.20, 0.0)
    ways = []
    for ask_blocks, ask_line in (([], ''), ([say(SEES)], 'robot.sees("wuerfel")\n')):
        for play in ('blocks', 'python'):
            lesson.path.clear()
            lesson.joints, lesson.claw = lesson.home + [lesson.open], lesson.open
            if play == 'blocks':
                phase, why, log = lesson.play(pin('B', x, y), HOME, L.move_to('B'), *ask_blocks, *blocks)
            else:
                phase, why, log = lesson.play_python(
                    f'robot.home()\nrobot.pin("B", {x}, {y}, 0.0)\nrobot.move_to("B")\n{ask_line}{line}\n')
            assert (phase, why) == ('finished', '')
            assert log.count(STAYS_DE) == (1 if ask_line else 0)
            ways.append([q for _t, q in lesson.path])
    assert all(way == ways[0] for way in ways[1:])
    assert lesson.left_the_picture() == 0


def test_a_question_moves_the_arm_again_after_a_whole_action(lesson):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    _phase, _why, log = lesson.play(ziel_a(lesson), HOME, L.move_to('A'), HOME, say(SEES))
    assert 'wahr' in log and STAYS_DE not in log


def test_a_refused_way_leaves_the_arm_and_the_program_goes_on(lesson, monkeypatch):
    def refuse(_ctx):
        raise motion.WorkflowError('versperrt.')
    monkeypatch.setattr(motion, 'go_to_observation_pose', refuse)
    phase, _why, log = lesson.play(HOME, say(SEES), say(SEES))
    assert phase == 'finished' and log.count('falsch') == 2
    said = [line for line in log if 'er bleibt stehen, der Weg ist versperrt: versperrt.' in line]
    assert len(said) == 1                       # not again from the same place
