#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The first programs of a class, played whole on both arms, with the arm in the camera's picture (``lesson_world``).

„Arm aus dem Bild fahren“ finds a cube the arm hides, and without it no question and no wait moves the arm; from there every
ordinary next step works; a cube with a neighbour is gripped from its free side; a cube in a hand is waited for until it
lies.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
import threading
import time

import cv2
import numpy as np
import pytest

import lesson_world as L
from lesson_world import Cube, GRASP, HOME, Lesson, drop, pin, remember, say, step, value, while_visible, with_ziel
from physical_ai_server.workflow import fixture_guard, scene_fixture as sf
from physical_ai_server.workflow.handlers import motion, perception_blocks as pb
from pupil_required import require_pupil

ARMS = ('v1', 'omx')
HIDES_DE = ('der Arm steht im Bild und verdeckt vielleicht ein Objekt. Setze im Programm davor {} ein, oder lege ein '
            'Objekt so in den Greifbereich, dass der Arm es nicht verdeckt.')
BLOCK_DE = 'den Block „Arm aus dem Bild fahren“'
WAITS_DE = 'Warte auf „Würfel" — bitte ein Objekt in den Greifbereich legen.'
WAITS_HIDDEN_DE = f'Warte auf „Würfel" — {HIDES_DE.format(BLOCK_DE)}'
CLEAR = step('edubotics_home', WOHIN='CLEAR_VIEW')      # the Grundstellung's block with its other choice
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
    assert motion._STANDS_THERE_RAD == 0.05
    rng = np.random.default_rng(3)
    for _ in range(12):             # as near as a new program takes for it
        near = np.add(lesson.observe, rng.choice([-1.0, 1.0], lesson.n) * motion._STANDS_THERE_RAD)
        assert _share_hidden(lesson, near) == 0.0


def moving_until(lesson):
    """The second of the last program at which the arm moved for the last time."""
    ways = [(t - lesson.started, q[:5]) for t, q in lesson.path]
    return max((t for (_s, p), (t, q) in zip(ways, ways[1:]) if max(abs(x - y) for x, y in zip(p, q)) > 1e-6), default=0.0)


# the first programs, with „Arm aus dem Bild fahren“: blocks and Python
FIRST = {
    'greife': ([CLEAR, GRASP, drop('A'), HOME],
               'robot.clear_view()\nrobot.grasp("wuerfel")\nrobot.drop_at("A")\nrobot.home()'),
    'solange sehe ich': ([CLEAR, {'type': 'controls_whileUntil', 'fields': {'MODE': 'WHILE'},
                                  'inputs': {'BOOL': SEES, 'DO': {'block': L.stack(GRASP, drop('A'), CLEAR)}}}, HOME],
                         'robot.clear_view()\nwhile robot.sees("wuerfel"):\n    robot.grasp("wuerfel")\n'
                         '    robot.drop_at("A")\n    robot.clear_view()\nrobot.home()'),
    'finde': ([CLEAR, remember(FIND), with_ziel('edubotics_move_above'), with_ziel('edubotics_descend_to'),
               with_ziel('edubotics_close_on_object'), L.LIFT, drop('A'), HOME],
              'robot.clear_view()\nz = robot.find("wuerfel")\nrobot.move_above(z)\nrobot.descend_to(z)\n'
              'robot.close_on_object(z)\nrobot.lift()\nrobot.drop_at("A")\nrobot.home()'),
}


@pytest.mark.parametrize('how', ['blocks', 'python'])
@pytest.mark.parametrize('name', FIRST)
def test_with_the_command_a_cube_the_arm_hides_is_taken(lesson, name, how):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    blocks, text = FIRST[name]
    if how == 'blocks':
        phase, why, log = lesson.play(ziel_a(lesson), HOME, *blocks)
    else:
        ax, ay = at(lesson, 0.20, -55.0)
        phase, why, log = lesson.play_python(f'robot.home()\nrobot.pin("A", {ax}, {ay}, 0.0)\n{text}\n')
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]
    assert not any(line.startswith('Warte auf') for line in log)


def test_the_choice_on_the_canvas_is_the_command_of_the_text_programs():
    """The page writes the same two names (blocks/homeChoice.js); any other value is the Grundstellung."""
    from physical_ai_server.workflow.handlers import STATEMENT_HANDLERS, statement_command
    page = (L._REPO / 'physical_ai_tools/physical_ai_manager/src/components/Workshop/blocks/homeChoice.js').read_text(encoding='utf-8')
    assert "HOME_CHOICE_FIELD = 'WOHIN'" in page and "CLEAR_VIEW_CHOICE = 'CLEAR_VIEW'" in page
    assert statement_command(CLEAR) == 'edubotics_clear_view'
    assert STATEMENT_HANDLERS['edubotics_clear_view'] is motion.clear_view
    for plain in (HOME, {**HOME, 'fields': {}}, {**HOME, 'fields': {'WOHIN': 'HOME'}}, {**HOME, 'fields': None}):
        assert statement_command(plain) == 'edubotics_home'
    assert statement_command({'type': 'edubotics_lift', 'fields': {'WOHIN': 'CLEAR_VIEW'}}) == 'edubotics_lift'


@pytest.mark.parametrize('ask,said', [(SEES, 'wahr'), (COUNT, '2'), (WAIT_SEEN, 'wahr')])
def test_with_the_command_a_question_answers_what_lies_there(lesson, ask, said):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3), Cube(21, *at(lesson, 0.13, -8.0), 1.0)]
    phase, why, log = lesson.play(HOME, CLEAR, say(ask))
    assert (phase, why) == ('finished', '') and said in log, log


def test_the_command_carries_what_the_claw_holds_and_moves_once(lesson):
    lesson.cubes = [Cube(20, *seen_place(lesson), 0.3)]
    phase, why, log = lesson.play(ziel_a(lesson), HOME, GRASP, CLEAR, CLEAR, say(value('edubotics_grasp_held')), drop('A'), HOME)
    assert (phase, why) == ('finished', '') and lesson.closes == [(20, [])]
    assert 'wahr' in log and lesson.left_the_picture() == 1
    there = [t for t, q in lesson.path if q[:5] == pytest.approx(lesson.observe)]
    assert len(there) == 1                                  # the second one: nothing is sent


# what asks or waits, with every cube behind the arm, in blocks and Python
ASKS = {
    'sehe ich': ([say(SEES)], 'robot.log(robot.sees("wuerfel"))'),
    'anzahl': ([say(COUNT)], 'robot.log(robot.count("wuerfel"))'),
    'finde': ([remember(FIND)], 'z = robot.find("wuerfel")'),
    'warte bis sichtbar': ([say(WAIT_SEEN)], 'robot.wait_until_seen("wuerfel", 3)'),
    'greife': ([GRASP], 'robot.grasp("wuerfel")'),
}


@pytest.mark.parametrize('how', ['blocks', 'python'])
@pytest.mark.parametrize('name', ASKS)
def test_without_the_command_nothing_moves_the_arm(lesson, name, how):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    blocks, text = ASKS[name]
    if how == 'blocks':
        phase, _why, log = lesson.play(HOME, L.wait(1), *blocks, L.wait(1))
    else:
        phase, _why, log = lesson.play_python(f'robot.home()\nrobot.wait(1)\n{text}\nrobot.wait(1)\n', stopped=True)
    assert phase == ('waits' if name == 'greife' else 'finished'), log
    assert all(q[:5] == pytest.approx(lesson.home) for _t, q in lesson.path)
    hint = HIDES_DE.format(BLOCK_DE if how == 'blocks' else 'robot.clear_view()')
    said = [line for line in log if 'verdeckt' in line]
    if name == 'greife':
        assert said == [f'Warte auf „Würfel" — {hint}']
    elif name == 'warte bis sichtbar':
        assert said == [f'[WARNUNG] „Würfel" ist innerhalb von 3 s nicht aufgetaucht — {hint}']
    else:
        assert said == []


def test_out_of_the_picture_the_wait_asks_for_an_object_only(lesson):
    place = hidden(lesson)
    lesson.cubes = [Cube(20, 0.0, 0.0, 0.3, way=lambda t: place if t > 15.0 else (-3.0, 0.0))]
    phase, _why, log = lesson.play(ziel_a(lesson), HOME, CLEAR, GRASP, drop('A'), HOME, wait_s=30.0)
    assert phase == 'finished' and lesson.closes == [(20, [])]
    assert log.count(WAITS_DE) == 1 and not any('verdeckt' in line for line in log)


def test_a_step_on_a_missing_find_says_what_may_hide_the_object(lesson):
    lesson.cubes = [Cube(20, *hidden(lesson), 0.3)]
    phase, why, _log = lesson.play(HOME, remember(FIND), with_ziel('edubotics_move_above'))
    assert phase == 'error' and HIDES_DE.format(BLOCK_DE) in why


def test_a_done_cube_in_sight_does_not_hide_that_another_may_be_behind_the_arm(lesson):
    lesson.cubes = [Cube(20, *seen_place(lesson), 0.3)]
    _phase, _why, log = lesson.play(ziel_a(lesson), HOME, GRASP, drop('A'), HOME, GRASP, limit_s=40.0)
    assert log[-2 if log[-1].startswith('Workflow') else -1].endswith(f'Oder {HIDES_DE.format(BLOCK_DE)}'), log


# the endless programs of a class, with nothing (more) to do
ONCE = L.wait(1)
TAKE = '    robot.grasp("wuerfel")\n    robot.drop_at("A")'
IDLE = {
    'grundstellung, falls sehe ich': ([HOME, L.when(SEES, [GRASP, drop('A')])],
                                      f'robot.home()\nif robot.sees("wuerfel"):\n{TAKE}'),
    'falls sehe ich, sonst grundstellung': ([L.when(SEES, [GRASP, drop('A')], [HOME])],
                                            f'if robot.sees("wuerfel"):\n{TAKE}\nelse:\n    robot.home()'),
    'aus dem bild, falls sehe ich': ([CLEAR, L.when(SEES, [GRASP, drop('A')])],
                                     f'robot.clear_view()\nif robot.sees("wuerfel"):\n{TAKE}'),
    'aus dem bild, anzahl': ([CLEAR, say(COUNT), ONCE], 'robot.clear_view()\nrobot.log(robot.count("wuerfel"))\nrobot.wait(1)'),
    'grundstellung, finde': ([HOME, remember(FIND), ONCE], 'robot.home()\nz = robot.find("wuerfel")\nrobot.wait(1)'),
    'aus dem bild, warte bis sichtbar': ([CLEAR, say(WAIT_SEEN)], 'robot.clear_view()\nrobot.wait_until_seen("wuerfel", 3)'),
    'aus dem bild, greife': ([CLEAR, GRASP, drop('A')], 'robot.clear_view()\nrobot.grasp("wuerfel")\nrobot.drop_at("A")'),
}


@pytest.mark.parametrize('name,how,cubes', [
    *((name, 'blocks', cubes) for name in IDLE for cubes in ('no cube', 'one that gets done')),
    *((name, 'python', 'one that gets done') for name in list(IDLE)[:3]),
    ('grundstellung, falls sehe ich', 'blocks', 'a done one behind the arm')])
def test_an_endless_program_with_nothing_to_do_stands_still(lesson, name, how, cubes):
    """Once the work there is is done nothing moves, however long it runs."""
    blocks, text = IDLE[name]
    a = hidden(lesson) if cubes == 'a done one behind the arm' else at(lesson, 0.20, -55.0)
    lesson.cubes = [] if cubes == 'no cube' else [Cube(20, *seen_place(lesson), 0.3)]
    work = [] if cubes == 'no cube' else [GRASP, drop('A')]
    if how == 'blocks':
        phase, _why, log = lesson.play(pin('A', *a), *work, L.forever(*blocks), limit_s=50.0, wait_s=99.0)
    else:
        body = '\n'.join('    ' + line for line in text.split('\n'))
        phase, _why, log = lesson.play_python(
            f'robot.pin("A", {a[0]}, {a[1]}, 0.0)\nrobot.grasp("wuerfel")\nrobot.drop_at("A")\nwhile True:\n{body}\n',
            limit_s=50.0, wait_s=99.0, stopped=True)
    assert phase in ('limit', 'waits'), log
    assert moving_until(lesson) < 25.0
    assert len([line for line in log if 'verdeckt' in line]) <= 1


# ── from out of the picture every ordinary next step works ───────────────────
def _wave(lesson, rng, claw):
    """A take led by hand: five places over the zone, a second from one to the next."""
    z, places = sf.MAT_THICKNESS_M + sf.FINGERTIP_BELOW_EE_M[lesson.kind], []
    while len(places) < 5:
        q = lesson.ik.solve((*at(lesson, rng.uniform(0.15, 0.24), rng.uniform(-50.0, 45.0)), z + rng.uniform(0.04, 0.10)), roll=0.0)
        if q is not None and (not places or max(abs(a - b) for a, b in zip(q, places[-1])) < 1.4):
            places.append(list(q))
    points = [places[0] + [claw, 0.0]]
    for a, b in zip(places, places[1:]):
        points += [[x + (y - x) * k / 25 for x, y in zip(a, b)] + [claw, round(points[-1][-1] + 0.04 * k, 3)] for k in range(1, 26)]
    return {'fps': 25, 'points': points}


def _position(lesson):
    q = lesson.ik.solve((*at(lesson, 0.20, 50.0), 0.12), roll=0.4)
    return {'name': 'P', 'kind': 'pose', 'x': 0.2, 'y': 0.1, 'z': 0.12, 'joints': [*map(float, q), lesson.open],
            'joint_names': list(lesson.profile.joint_names), 'robot_type': lesson.profile.data_robot_type}


OPEN, SHUT = step('edubotics_open_gripper'), step('edubotics_close_gripper')
NEXT = {
    'greifer auf und zu': [OPEN, SHUT, OPEN],
    'greife': [GRASP, drop('A')],
    'aufnehmen': [{'type': 'edubotics_pickup', 'inputs': {'TARGET': {'block': {'type': 'edubotics_destination_ref', 'fields': {'NAME': 'B'}}}}}, drop('A')],
    'finde': [remember(FIND), with_ziel('edubotics_move_above'), with_ziel('edubotics_descend_to'),
              with_ziel('edubotics_close_on_object'), L.LIFT, drop('A')],
    'bewege zu': [L.move_to('B')],
    'position': [L.move_to('P')],
    'ablegen': [drop('B')],
    'grundstellung': [HOME],
    'spiele ab': [step('edubotics_replay_trajectory', NAME='winken')],
}


@pytest.mark.parametrize('claw', ['open', 'closed'])
@pytest.mark.parametrize('starts', ['after the command', 'a new program there'])
@pytest.mark.parametrize('name', NEXT)
def test_the_next_step_works_out_of_the_picture_as_from_the_grundstellung(lesson, name, starts, claw):
    """The V1 has no arm check here, so its guard keeps the claw from moving beside the tower and refuses many straight ways."""
    rng = np.random.default_rng([4, len(name)])
    shut = float(lesson.profile.gripper_closed_rad)
    for k in range(4):
        place = at(lesson, 0.15 + 0.02 * k, (46.0, 20.0, -45.0, 42.0)[k])
        lesson.recordings, lesson.destinations = {'winken': _wave(lesson, rng, lesson.open)}, [_position(lesson)]
        outcome = {}
        for where in (lesson.home, lesson.observe):
            lesson.cubes, lesson.held = [Cube(20, *place, 0.3 + k)], None
            lesson.closes.clear(), lesson.path.clear()
            sag = rng.normal(0.0, 0.012, lesson.n) if starts == 'a new program there' else np.zeros(lesson.n)
            lesson.joints = list(np.add(where, sag)) + [lesson.open if claw == 'open' else shut]
            lesson.claw = lesson.joints[lesson.n]
            first = [CLEAR] if where is lesson.observe and starts == 'after the command' else []
            if first:
                lesson.joints[:lesson.n] = lesson.home
            phase, why, _log = lesson.play(ziel_a(lesson), pin('B', *place), *first, *NEXT[name], limit_s=60.0)
            outcome[where is lesson.home] = (phase, why, [c for c in lesson.closes if c[0]], lesson.joints)
        assert outcome[True][:3] == outcome[False][:3], (k, outcome)
        assert outcome[True][0] == 'finished', outcome
        if name != 'greifer auf und zu':
            assert outcome[True][3] == pytest.approx(outcome[False][3], abs=1e-3)


def test_the_claw_moves_at_the_grundstellung_and_the_arm_comes_back(lesson):
    lesson.joints, lesson.claw = lesson.observe + [lesson.open], lesson.open
    phase, why, log = lesson.play(SHUT, OPEN)
    assert (phase, why) == ('finished', '')
    assert lesson.joints == pytest.approx(lesson.observe + [lesson.open])
    at_home = {round(q[5], 2) for _t, q in lesson.path if q[:5] == pytest.approx(lesson.home)}
    shut = float(lesson.profile.gripper_closed_rad)
    if lesson.kind == 'v1':         # without an arm check there is no room for the claw beside the tower
        assert log.count(motion._CLAW_BESIDE_TOWER_DE) == 2 and at_home == {round(shut, 2), lesson.open}
    else:
        assert motion._CLAW_BESIDE_TOWER_DE not in log and at_home == set()


# ── 2. a neighbour beside the cube ───────────────────────────────────────────
def beside(cube, along, gap):
    """A second cube square to ``cube``, ``gap`` metres from it: on the free side of its tag's jaw line (``along`` 0),
    or in it (1; the jaws close along the tag's own x, which is drawn along the cube's -y)."""
    d, a = L.CUBE_M + gap, cube.yaw + along * math.pi / 2.0
    return Cube(21, cube.x + d * math.cos(a), cube.y + d * math.sin(a), cube.yaw)


def test_the_strip_covers_both_claws(lesson):
    """Whatever of the blades' meshes comes below a neighbour's top, from open to holding, lies in the strip the product
    judges."""
    x, y = seen_place(lesson)
    z = sf.MAT_THICKNESS_M + sf.FINGERTIP_BELOW_EE_M[lesson.kind] + 0.015
    q = list(lesson.ik.solve((x, y, z), roll=0.4))
    R, tcp = lesson.ik.fk(q)
    line = np.asarray(R)[:2, 1] / np.linalg.norm(np.asarray(R)[:2, 1])
    reach = half = 0.0
    for claw in np.linspace(lesson.open, L.HOLDING_RAD[lesson.kind], 15):
        for below in lesson.blades_below(q, float(claw), sf.MAT_THICKNESS_M + L.CUBE_M):
            if len(below):
                d = below[:, :2] - np.asarray(tcp)[:2]
                reach = max(reach, np.abs(d @ line).max())
                half = max(half, np.abs(d @ (-line[1], line[0])).max())
    assert pb.JAW_REACH_M == 0.065 and 0.040 < reach <= pb.JAW_REACH_M
    assert pb.JAW_HALF_WIDTH_M == 0.015 and 0.005 < half <= pb.JAW_HALF_WIDTH_M


@pytest.mark.parametrize('gap', [0.0003, 0.010, 0.030])
@pytest.mark.parametrize('along', [0, 1])
def test_two_cubes_side_by_side_are_both_taken_at_the_first_try(lesson, gap, along):
    first = Cube(20, *seen_place(lesson), 0.5)
    lesson.cubes = [first, beside(first, along, gap)]
    phase, why, log = lesson.play(ziel_a(lesson), while_visible(GRASP, drop('A')), HOME)
    assert (phase, why) == ('finished', '')
    assert sorted(tag for tag, _ in lesson.closes) == [20, 21] and not any(b for _t, b in lesson.closes), lesson.closes
    assert not any('nicht gegriffen' in line for line in log)


def test_the_single_steps_take_the_free_side_too(lesson):
    first = Cube(20, *seen_place(lesson), 0.5)
    lesson.cubes = [first, beside(first, 1, 0.005)]
    phase, why, _log = lesson.play(
        ziel_a(lesson), HOME, remember(FIND), with_ziel('edubotics_move_above'), with_ziel('edubotics_descend_to'),
        with_ziel('edubotics_close_on_object'), L.LIFT, drop('A'), HOME)
    assert (phase, why) == ('finished', '') and [b for _t, b in lesson.closes] == [[]]


def _joints_at_the_close(lesson, *cubes):
    lesson.cubes = list(cubes)
    lesson.path.clear()
    lesson.joints, lesson.claw, lesson.held = lesson.home + [lesson.open], lesson.open, None
    lesson.play(HOME, GRASP)
    return next(q for (_t, q), (_u, nxt) in zip(lesson.path, lesson.path[1:]) if nxt[5] < q[5] - 0.05)


def test_the_claw_turns_only_for_a_neighbour_in_its_way(lesson):
    wrist = {}
    for name, along in (('alone', None), ('free side', 0), ('in the way', 1)):
        first = Cube(20, *at(lesson, 0.16, 20.0), math.radians(20.0))       # both neighbours lie farther out: 20 goes first
        others = [] if along is None else [beside(first, along, 0.005)]
        joints = _joints_at_the_close(lesson, first, *others)
        assert lesson.closes[-1] == (20, [])
        wrist[name] = joints[4]
    assert wrist['free side'] == pytest.approx(wrist['alone'], abs=0.01)
    assert abs(math.sin(wrist['in the way'] - wrist['alone'])) > 0.999      # a quarter turn


def test_only_an_object_that_fits_both_ways_is_turned(lesson):
    """The Würfel says so in the catalog; an object without the word keeps its tag's line, neighbour or not."""
    from physical_ai_server.workflow.object_catalog import fixed_catalog, parse_catalog
    cube = fixed_catalog(lesson.profile.profile_id).recipe_for_type('wuerfel')
    assert cube.both_ways is True
    assert dataclasses.replace(cube, both_ways=False).both_ways is False
    plain = parse_catalog({'types': {'stab': {
        'label_de': 'Stab', 'tag_ids': [30], 'object_height_m': 0.03, 'grasp_depth_m': 0.015, 'gripper_close_rad': -0.3}}})
    recipe = plain.recipe_for_type('stab')
    assert recipe.both_ways is False
    target = type('T', (), {'world_xyz_m': (0.2, 0.0, 0.0), 'aruco_id': 30})()
    assert pb._free_jaw_yaw(None, recipe, target, 0.7, ['a neighbour is not even looked at']) == 0.7


# ── 3. a cube in a hand ──────────────────────────────────────────────────────
def by_hand(start, end, begins, seconds):
    """A hand that brings a cube: slow, quick, slow. Before it begins the cube is nowhere in the picture."""
    def way(t):
        if t < begins:
            return -3.0, 0.0
        s = min(1.0, max(0.0, (t - begins) / seconds))
        s = s * s * s * (10.0 - 15.0 * s + 6.0 * s * s)
        return tuple(a + (b - a) * s for a, b in zip(start, end))
    return way


def too_far(lesson):
    """In the picture, out of the arm's reach."""
    x, y = lesson.base_x + 0.34, 0.17
    lesson.cubes = [Cube(20, x, y, 0.3)]
    lesson.joints = lesson.observe + [lesson.open]
    assert [d.aruco_id for d in lesson.perception.detect(lesson.frame(), 'scene', 'apriltag')] == [20]
    assert not lesson.ik.in_workspace((x, y, 0.016))
    lesson.joints = lesson.home + [lesson.open]
    return x, y


def _first_move_towards(lesson, begins):
    """When the arm first leaves for the cube, seconds after ``begins``."""
    t0 = lesson.started + begins
    before = [q for t, q in lesson.path if t < t0][-1]
    return next(t for t, q in lesson.path if t >= t0 and q[:5] != before[:5]) - t0


@pytest.mark.parametrize('seconds', [0.8, 1.5, 3.0])
@pytest.mark.parametrize('side', [(0.75, 0.1), (0.25, 0.60), (0.25, -0.60)])
def test_the_wait_ends_when_the_cube_lies_not_when_a_hand_brings_it(lesson, side, seconds):
    end = at(lesson, 0.20, 20.0)
    lesson.cubes = [Cube(20, *side, 0.3, way=by_hand(side, end, 12.0, seconds))]
    phase, why, log = lesson.play(ziel_a(lesson), HOME, GRASP, drop('A'), HOME, wait_s=30.0)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]
    # it lies within 3 mm of its end a little before the hand stops; never before that, and soon after
    assert seconds * 0.8 < _first_move_towards(lesson, 12.0) < seconds + 1.2
    assert log.count(WAITS_HIDDEN_DE) == 1


@pytest.mark.parametrize('comes', ['in reach', 'out of reach'])
@pytest.mark.parametrize('program', ['greife', 'finde', 'solange'])
def test_a_cube_that_a_hand_still_moves_at_the_first_look_is_not_gone_for(lesson, program, comes):
    """The hand is under way when the block looks for the first time, at about 3 s."""
    end = at(lesson, 0.20, 20.0)
    start, begins, seconds = (at(lesson, 0.20, 60.0), 1.0, 9.0) if comes == 'in reach' else ((0.60, 0.25), 0.5, 9.0)
    lesson.cubes = [Cube(20, 0.0, 0.0, 0.3, way=by_hand(start, end, begins, seconds))]
    body = {'greife': [HOME, GRASP], 'solange': [while_visible(GRASP, drop('A'))],
            'finde': [HOME, CLEAR, remember(FIND), with_ziel('edubotics_move_above'), with_ziel('edubotics_descend_to'),
                      with_ziel('edubotics_close_on_object')]}[program]
    phase, why, log = lesson.play(ziel_a(lesson), *body, wait_s=30.0)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]
    closed = next(i for i, ((_t, q), (_u, nxt)) in enumerate(zip(lesson.path, lesson.path[1:])) if nxt[5] < q[5] - 0.05)
    waited = max(i for i, (_t, q) in enumerate(lesson.path[:closed]) if q[:5] in (pytest.approx(lesson.home), pytest.approx(lesson.observe)))
    assert lesson.path[waited + 1][0] - lesson.started > begins + seconds * 0.8       # the way to the cube begins


FIND_AND_TAKE = [remember(FIND), with_ziel('edubotics_move_above'), with_ziel('edubotics_descend_to'),
                 with_ziel('edubotics_close_on_object')]


@pytest.mark.parametrize('seen_there', [1, 2, 3])
@pytest.mark.parametrize('program', ['greife', 'finde'])
def test_the_arm_goes_where_the_cube_lies_not_where_it_was_one_picture_ago(lesson, program, seen_there):
    """The hand pushes it the last 4 cm between two pictures: between the look that chose it and the watch, for one of them."""
    was, lies = at(lesson, 0.20, 45.0), at(lesson, 0.20, 33.0)
    lesson.cubes = [Cube(20, *was, 0.3, way=lambda _t: was if lesson.looks <= seen_there else lies)]
    phase, why, log = lesson.play(HOME, *([GRASP] if program == 'greife' else FIND_AND_TAKE))
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]


@pytest.mark.parametrize('begins', [1.5, 2.3])
@pytest.mark.parametrize('seconds', [0.7, 1.5, 3.0])
@pytest.mark.parametrize('program', ['greife', 'finde'])
def test_a_cube_that_a_hand_straightens_on_the_spot_is_waited_for(lesson, program, seconds, begins):
    x, y = seen_place(lesson)
    turn = by_hand((0.0, 0.0), (math.radians(80.0), 0.0), begins, seconds)
    lesson.cubes = [Cube(20, x, y, 0.2, way=lambda t: (x, y, 0.2 + (turn(t)[0] if t >= begins else 0.0)))]
    phase, why, log = lesson.play(HOME, *([GRASP] if program == 'greife' else FIND_AND_TAKE))
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]
    q = next(q for (_t, q), (_u, nxt) in zip(lesson.path, lesson.path[1:]) if nxt[5] < q[5] - 0.05)
    R = np.asarray(lesson.ik.fk(q[:5])[0])
    askew = (math.atan2(R[1, 1], R[0, 1]) - lesson.cubes[0].yaw) % (math.pi / 2.0)
    assert min(askew, math.pi / 2.0 - askew) < math.radians(6.0)


@pytest.mark.parametrize('seed', range(4))
def test_a_tag_that_cannot_be_read_steadily_comes_to_its_sentence(lesson, monkeypatch, seed):
    from physical_ai_server.workflow import tag_pose
    rng = np.random.default_rng(seed)
    monkeypatch.setattr(tag_pose, 'tag_yaw_base', lambda *_a, **_k: float(rng.normal(0.0, 0.9)))
    lesson.cubes = [Cube(20, *seen_place(lesson), 0.3)]
    phase, why, _log = lesson.play(HOME, GRASP, limit_s=30.0)
    assert phase == 'error' and 'Ausrichtung' in why


def test_a_turn_is_told_from_a_tag_that_is_hard_to_read():
    deg = math.radians
    for turning in ((0, 3, 6, 9), (0, 0, 0, 0, 2, 7), (0, 20, 45), (178, 182 - 360, 186 - 360), (0, 6, 12, 6, 0), (9, 6, 3, 0, 0)):
        assert pb._turned([deg(v) for v in turning]), turning
    for not_turning in ((), (0,), (0, 0.4, -0.3, 0.5, 0.1), (0, 4.9), (0, 40, -30, 50, -20, 35), (0, 1, 2, 3, 4)):
        assert not pb._turned([deg(v) for v in not_turning]), not_turning


def test_a_cube_covered_or_taken_away_right_after_the_first_look_is_waited_for(lesson):
    place = at(lesson, 0.20, 20.0)
    lesson.cubes = [Cube(20, *place, 0.3, way=lambda t: place if lesson.looks <= 3 or t > 15.0 else (-3.0, 0.0))]
    phase, why, log = lesson.play(HOME, GRASP, wait_s=30.0)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]


def test_a_cube_laid_out_of_reach_during_the_wait_gets_its_reason_and_the_wait_goes_on(lesson):
    far, near = too_far(lesson), at(lesson, 0.20, 20.0)
    there, back = by_hand((0.80, 0.1), far, 12.0, 1.0), by_hand(far, near, 20.0, 1.0)
    lesson.cubes = [Cube(20, 0.80, 0.1, 0.3, way=lambda t: there(t) if t < 20.0 else back(t))]
    phase, why, log = lesson.play(ziel_a(lesson), HOME, GRASP, drop('A'), HOME, wait_s=30.0, limit_s=60.0)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]
    assert len([line for line in log if 'zu weit weg' in line]) == 1


def test_a_cube_beside_the_mat_when_the_program_starts_is_waited_for(lesson):
    """It lies there, still, in the picture; the student reads why it is not taken and brings it."""
    far, near = too_far(lesson), at(lesson, 0.20, 20.0)
    bring = by_hand(far, near, 14.0, 1.2)
    lesson.cubes = [Cube(20, *far, 0.3, way=lambda t: far if t < 14.0 else bring(t))]
    phase, why, log = lesson.play(HOME, GRASP, wait_s=30.0)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]
    assert [line for line in log if line == WAITS_HIDDEN_DE or 'zu weit weg' in line][0] == WAITS_HIDDEN_DE
    assert len([line for line in log if 'zu weit weg' in line]) == 1


def test_a_cube_out_of_reach_does_not_hold_up_a_loop(lesson):
    lesson.cubes = [Cube(20, *too_far(lesson), 0.3)]
    phase, why, log = lesson.play(while_visible(GRASP, drop('A')), HOME)
    assert (phase, why) == ('finished', '') and lesson.closes == []
    assert any('zu weit weg' in line and 'Wird übersprungen' in line for line in log)


def test_the_check_takes_no_time_worth_naming(lesson):
    """A cube that lies there: the seven looks last at least 0.4 s, and not much more."""
    lesson.cubes = [Cube(20, *seen_place(lesson), 0.3)]
    lesson.play(HOME, GRASP)
    at_home = max(t for t, q in lesson.path if q[:5] == lesson.home)
    first = min(t for t, q in lesson.path if t > at_home)
    assert first - at_home < 0.6


# ── a cube beside the tower ──────────────────────────────────────────────────
def beside_the_tower(lesson, tag, **more):
    """A cube in the printed zone whose grasp the guard refuses without an arm check: with 0.15 rad and 3 mm to spare."""
    r, az, yaw = {'omx': (0.20, 70.0, 1.6), 'v1': (0.28, 77.0, 2.2)}[lesson.kind]
    return Cube(tag, *at(lesson, r, az), yaw, **more)


TOWER_DE = ('„Würfel" liegt zu nah am Kamera-Turm oder am Roboter, dort greift der Arm nicht — bitte etwa 5 cm weiter weg '
            'vom Turm hinlegen. Mit dem Arm-Check (Roboter Studio → Kalibrierung) kommt der Arm näher heran.')


def test_a_loop_leaves_the_cube_beside_the_tower_and_takes_the_other(lesson):
    lesson.cubes = [beside_the_tower(lesson, 20), Cube(21, *at(lesson, 0.20, 10.0), 1.0)]
    phase, why, log = lesson.play(ziel_a(lesson), while_visible(GRASP, drop('A')), HOME)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(21, [])]
    assert len([line for line in log if TOWER_DE in line]) == 1
    assert any('übersprungen' in line for line in log[-3:]), log


def test_greife_says_it_and_waits_for_a_cube_that_can_be_gripped(lesson):
    cube, good = beside_the_tower(lesson, 20), at(lesson, 0.20, 10.0)
    near = cube.x, cube.y
    cube.way = lambda t: near if t < 20.0 else good
    lesson.cubes = [cube]
    phase, why, log = lesson.play(ziel_a(lesson), HOME, CLEAR, GRASP, drop('A'), HOME, wait_s=30.0)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])] and log.count(f'[WARNUNG] {TOWER_DE}') == 1


def test_the_single_steps_name_the_cube_and_the_tower(lesson):
    lesson.cubes = [beside_the_tower(lesson, 20)]
    phase, why, _log = lesson.play(HOME, CLEAR, *FIND_AND_TAKE)
    assert phase == 'error' and TOWER_DE in why and lesson.closes == []


@pytest.mark.parametrize('lesson', ['v1'], indirect=True)
def test_a_cube_so_near_that_the_arm_cannot_even_stand_above_it_is_left_too(lesson):
    """Above it the arm would stand too near. It does not stand there, so this is the cube's place and not the arm's."""
    lesson.cubes = [Cube(20, *at(lesson, 0.11, -60.0), 0.8), Cube(21, *at(lesson, 0.20, 10.0), 1.0)]
    phase, why, log = lesson.play(ziel_a(lesson), while_visible(GRASP, drop('A')), HOME)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(21, [])] and len([line for line in log if TOWER_DE in line]) == 1


def test_the_poses_a_program_stands_in_are_never_told_as_too_near(lesson):
    """The V1 without an arm check has 0.1 mm to spare on the way out of the observation pose. Taken for an arm that stands too near
    there, a cube beside the tower would end the program instead of being left."""
    guard = lesson.context(HOME).fixture_guard
    refused = fixture_guard.Verdict(True, 'too_close', fixture_guard.TOWER_TOO_CLOSE_DE)
    for pose in (lesson.home, lesson.observe):
        for claw in np.linspace(float(lesson.profile.gripper_closed_rad), lesson.open, 9):
            said = motion.tower_refusal(refused, guard, [*pose, claw], lesson.n)
            assert type(said) is motion.TooNearTheTower, (pose, claw)


def test_a_way_the_guard_cannot_judge_skips_nothing():
    """That is no cube's fault: the program ends with the guard's own sentence."""
    said = fixture_guard.TOWER_UNJUDGEABLE_DE
    guard = fixture_guard.RefusingGuard('a test')
    unjudged = motion.tower_refusal(fixture_guard.Verdict(True, 'unjudgeable', said), guard, [0.0] * 6, 5)
    assert type(unjudged) is motion.WorkflowError and str(unjudged) == said


@pytest.mark.parametrize('place', [lambda lesson: at(lesson, 0.20, {'v1': 40.0, 'omx': -40.0}[lesson.kind]), lambda lesson: (lambda c: (c.x, c.y))(beside_the_tower(lesson, 20))],
                         ids=['a cube in reach', 'a cube beside the tower'])
@pytest.mark.parametrize('blocks', [[GRASP], FIND_AND_TAKE, [while_visible(GRASP, drop('A'))]],
                         ids=['greife', 'single steps', 'solange sichtbar'])
def test_an_arm_left_at_the_tower_is_no_cubes_fault(lesson, blocks, place):
    """A hand has turned it to the mast. Every way from there is refused, and another place for the cube would not help."""
    turn = {'v1': 0.8, 'omx': -0.8}[lesson.kind]
    lesson.joints = [lesson.observe[0] + turn, lesson.observe[1] + 0.3, *lesson.observe[2:], lesson.open]
    lesson.cubes = [Cube(20, *place(lesson), 0.3)]
    phase, why, log = lesson.play(ziel_a(lesson), *blocks)
    assert (phase, why) == ('error', motion.TOWER_ARM_STANDS_DE), log
    assert lesson.path == [] and not any('Turm hinlegen' in line for line in log)



# ── the same number twice ────────────────────────────────────────────────────
@pytest.mark.parametrize('places', [((0.20, 20.0), (0.20, 60.0)), ((0.20, 60.0), (0.20, 20.0)), ((0.15, 40.0), (0.24, -30.0))])
def test_two_cubes_with_one_number_do_not_look_like_one_that_moves(lesson, places):
    """Who wants more cubes prints the sheet twice. The watch follows the one the robot chose, whatever order the
    detector names them in."""
    lesson.cubes = [Cube(20, *at(lesson, *p), 0.3 + i) for i, p in enumerate(places)]
    detect, turn = lesson.perception.detect, [0]

    def in_any_order(*a, **k):
        turn[0] += 1
        found = detect(*a, **k)
        return found[::-1] if turn[0] % 2 else found
    lesson.perception.detect = in_any_order
    phase, why, log = lesson.play(ziel_a(lesson), HOME, GRASP, drop('A'), HOME, limit_s=90.0)
    assert (phase, why) == ('finished', ''), log
    assert lesson.closes == [(20, [])]
    assert len([line for line in log if 'Marker 20 liegt zweimal' in line and 'die Nummern 20 und 21' in line]) == 1


def test_two_numbers_are_no_reason_for_a_word(lesson):
    lesson.cubes = [Cube(20, *at(lesson, 0.20, 20.0), 0.3), Cube(21, *at(lesson, 0.20, 60.0), 1.0)]
    _phase, _why, log = lesson.play(HOME, say(COUNT), say(COUNT))
    assert log.count('2') == 2 and not any('zweimal' in line for line in log)


# ── an event block that moves the arm beside the main program ────────────────
def _asks(lesson):
    """Every command that moves the arm, with its arguments."""
    lesson.cubes = [Cube(20, *at(lesson, 0.20, 40.0), 0.3)]
    lesson.recordings = {'winken': _wave(lesson, np.random.default_rng(4), lesson.open)}
    lesson.destinations = [_position(lesson), *({'name': n, 'kind': 'pin', 'x': x, 'y': y, 'z': 0.0}
                                                for n, (x, y) in (('A', at(lesson, 0.20, -55.0)), ('B', at(lesson, 0.16, 10.0))))]
    lesson.joints, lesson.claw = lesson.observe + [lesson.open], lesson.open
    ctx = lesson.context(HOME)
    ziel = pb.find_object(ctx, {'object_type': 'wuerfel'})
    assert ziel is not None
    return ctx, {
        'home': {}, 'clear_view': {}, 'open_gripper': {}, 'close_gripper': {}, 'lift': {},
        'move_to': {'destination': 'B'}, 'position': {'destination': 'P'}, 'pickup': {'target': 'A'}, 'drop_at': {'destination': 'A'},
        'move_above': {'ziel': ziel}, 'descend_to': {'ziel': ziel}, 'close_on_object': {'ziel': ziel},
        'replay_trajectory': {'name': 'winken'}, 'grasp_object': {'object_type': 'wuerfel'}}


def _broadcast(name):
    return step('edubotics_broadcast', EVENT_NAME=name, NAME=name)


def _event(name, *body):
    """„Wenn Nachricht …“ with its body."""
    return {'type': 'edubotics_when_broadcast', 'id': 'hut', 'fields': {'EVENT_NAME': name, 'NAME': name},
            'next': {'block': L.stack(*body)}}


def _handler(name):
    from physical_ai_server.workflow.handlers import STATEMENT_HANDLERS
    return STATEMENT_HANDLERS['edubotics_' + {'position': 'move_to'}.get(name, name)]


MOVING = ('home', 'clear_view', 'open_gripper', 'close_gripper', 'lift', 'move_to', 'position', 'pickup', 'drop_at', 'move_above',
          'descend_to', 'close_on_object', 'replay_trajectory', 'grasp_object')


@pytest.mark.parametrize('command', MOVING)
def test_a_command_that_had_to_wait_for_the_arm_starts_where_it_stands(lesson, monkeypatch, command):
    """While the command waits for the motion lock an event block drives the arm elsewhere: every first point still is
    where the arm stands, the claw too, and the program's own record of it is true at the end."""
    from physical_ai_server.workflow.handlers import trajectory
    hold = motion._hold_motion_lock
    beside = []

    def waits(ctx, **how):
        if beside:
            other, args = beside.pop()
            _handler(other)(ctx, args)          # the event block had the lock first
        return hold(ctx, **how)
    for module in (motion, trajectory):
        if hasattr(module, '_hold_motion_lock'):
            monkeypatch.setattr(module, '_hold_motion_lock', waits)
    for other in ('home', 'close_gripper', 'position', 'replay_trajectory', 'grasp_object'):
        ctx, args = _asks(lesson)
        _handler('move_to')(ctx, args['move_to'])
        lesson.jumps.clear()
        ends = lesson.clock.now + 50.0         # „Greife" would wait for a cube the event block has taken
        ctx.should_stop = lambda ends=ends: lesson.clock.now > ends
        beside.append((other, args[other]))
        try:
            _handler(command)(ctx, args[command])
        except motion.WorkflowError as refused:             # e.g. nothing left to close around: said, and nothing jumped
            assert not beside, (other, refused)
        assert lesson.jumps == [], (other, command)
        assert ctx.last_full_joints == pytest.approx(lesson.joints, abs=1e-6), (other, command)


def test_an_event_block_beside_a_moving_program(lesson):
    """The real thing, with threads: the main program and an event block drive the arm to different places."""
    a, b = at(lesson, 0.20, -50.0), at(lesson, 0.20, 45.0)
    main = [pin('A', *a), pin('B', *b)] + [HOME, _broadcast('los'), L.move_to('A'), _broadcast('los'), L.wait(1)] * 6
    phase, why, log = lesson.play_beside(main, [_event('los', L.move_to('B'))])
    assert (phase, why) == ('finished', ''), log
    assert lesson.jumps == [] and {q[0] > 0.0 for _t, q in lesson.path if abs(q[0]) > 0.5} == {True, False}     # it was at both


def test_stopp_ends_the_wait_for_the_arm_and_nothing_is_sent(lesson):
    """An event block holds the arm; whichever command waits for it ends with „Stopp", and only then."""
    ctx, args = _asks(lesson)
    _handler('move_to')(ctx, args['move_to'])
    taken, done = threading.Event(), threading.Event()

    def holds():
        with ctx.motion_lock:
            taken.set()
            done.wait(60.0)
    threading.Thread(target=holds, daemon=True).start()
    assert taken.wait(10.0)
    sent = len(lesson.path)
    try:
        for command in MOVING:
            asked = itertools.count()
            ctx.should_stop = lambda asked=asked: next(asked) > 5
            with pytest.raises(motion.WorkflowError, match='Workflow wurde gestoppt.'):
                _handler(command)(ctx, args[command])
            assert next(asked) > 6, command
    finally:
        done.set()
    assert len(lesson.path) == sent


def test_a_breakpoint_in_an_event_block_that_holds_the_arm_and_weiter(lesson):
    """The main program waits as long as the event block stands at its breakpoint, without a warning, and goes on after it."""
    a, b = at(lesson, 0.20, -50.0), at(lesson, 0.20, 45.0)
    main = [pin('A', *a), pin('B', *b), HOME, _broadcast('los'), L.wait(1), L.move_to('A'), HOME]
    event = _event('los', L.move_to('B'), {**L.move_to('A'), 'id': 'halt'}, L.move_to('B'))
    seen = []

    def weiter(manager):
        if manager.is_paused and not seen:
            before = len(lesson.path)
            lesson.clock.now += 60.0                                # a minute in front of the breakpoint
            time.sleep(0.5)
            seen.append(len(lesson.path) == before)
            manager.resume()
    phase, why, log = lesson.play_beside(main, [event], breakpoints=['halt'], during=weiter)
    assert (phase, why) == ('finished', ''), log
    assert seen == [True] and lesson.jumps == []
    assert not any('gleichzeitig' in line for line in log)


def test_an_event_block_that_only_asks_beside_a_moving_program(lesson):
    lesson.cubes = [Cube(20, *at(lesson, 0.20, 40.0), 0.3)]
    main = [pin('A', *at(lesson, 0.20, -50.0)), pin('B', *at(lesson, 0.20, 5.0)),
            *[HOME, _broadcast('los'), L.move_to('A'), L.move_to('B'), L.wait(1)] * 4]
    phase, why, log = lesson.play_beside(main, [_event('los', say(SEES), say(COUNT))])
    assert (phase, why) == ('finished', ''), log
    assert lesson.jumps == [] and log.count('1') >= 3


def test_two_threads_of_a_python_program_take_turns(lesson):
    a, b = at(lesson, 0.20, -50.0), at(lesson, 0.20, 45.0)
    phase, why, log = lesson.play_python(
        'import threading\n'
        f'robot.pin("A", {a[0]}, {a[1]}, 0.0)\nrobot.pin("B", {b[0]}, {b[1]}, 0.0)\nrobot.home()\n'
        'def to_and_fro(name):\n    for _ in range(4):\n        robot.move_to(name)\n        robot.close_gripper()\n'
        '        robot.open_gripper()\n'
        'other = threading.Thread(target=to_and_fro, args=("B",))\nother.start()\nto_and_fro("A")\nother.join()\nrobot.home()\n')
    assert (phase, why) == ('finished', ''), log
    assert lesson.jumps == []


def test_every_command_that_moves_the_arm_does_it_under_one_hold():
    """A handler that publishes a way and does not say so would read its start before it has the lock."""
    from physical_ai_server.workflow.handlers import STATEMENT_HANDLERS
    still = {'wait_seconds', 'mark_done', 'destination_pin', 'destination_current', 'log', 'play_sound', 'speak_de',
             'play_tone', 'toast', 'counter_reset', 'counter_add', 'grasp_object'}      # grasp_object: _grasp_object_locked
    for block, handler in STATEMENT_HANDLERS.items():
        name = block[len('edubotics_'):]
        assert (handler.__code__.co_name == 'under_one_hold') == (name not in still), block
