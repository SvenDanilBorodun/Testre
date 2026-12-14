# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""WP-T1: the V1 driver's tower check, refuse-only (spec 40 WP-T1, revision 6;
owner decisions D53, D65, D77).

The activation glide — ``build_boot_home``: the straight joint line from the
measured pose to HOME, the claw blended to 0.90 — is judged before it is
driven, against the camera tower's ``TOWER_T1_PARTS`` with the driver's
allowance (``feetech_geometry.tower_glide_decision``). Held here:

* the acceptance set: over the 807 physically possible limp starts of
  ``fixtures/v1_limp_starts_b.json`` the check refuses exactly the fixture's
  605 (every one fallen back) and none of the 93 placed starts; its exact
  margins are the server guard's (``workflow/fixture_guard.py``), the
  smallest placed one 30.1 mm;
* the dense count (no box corner moves more than 3 mm between two samples);
* where a limp arm falls (``limp_fall_direction``, from the URDF's masses);
* what cannot be judged is refused;
* the node: ``run_home`` refuses a fallen-back start and writes nothing, glides
  from HOME's neighbourhood as before, judges the pose after the torque-on has
  pulled a joint resting just outside its window into it, and
  ``_boot_home_verify`` judges its re-send; under ``legacy`` nothing changes.

``feetech_geometry`` is pure Python and imported directly; the node is the REAL
``feetech_arm_node`` under fake ROS modules (``test_tower_state_topic``).
"""

import importlib.util
import json
import math
import os
import random
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from timeout_guard import BoundedTestCase
from test_tower_state_topic import DRIVER, FALLEN_BACK, HOME, make_node, scene_profile

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_HERE, '..', '..'))
_GEO = os.path.join(_REPO, 'robotis_ai_setup', 'docker', 'open_manipulator', 'feetech_geometry.py')
_URDF = os.path.join(_REPO, 'physical_ai_tools', 'physical_ai_manager', 'public', 'v1-urdf', 'v1.urdf')
_FIXTURE = os.path.join(_HERE, 'fixtures', 'v1_limp_starts_b.json')


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fg = _load('feetech_geometry_tower_check', _GEO)
with open(_FIXTURE, encoding='utf-8') as _handle:
    FIXTURE = json.load(_handle)
GLIDES = FIXTURE['glides']
TARGET = list(FIXTURE['home']) + [FIXTURE['claw_end']]
RANGE = [tuple(r) for r in FIXTURE['range']]
T1_PARTS = ('block', 'head', 'lens', 'bridge', 'column', 'socket')
PLACED = [g for g in GLIDES if g['start'][1] > 0.5]
REFUSED = [g for g in GLIDES if g['refused']]
# Owner decision D88, verbatim: lay the arm forward, never stand it up.
TOWER_GLIDE_REFUSAL_D88_DE = (
    '[FEHLER] Grundstellungs-Fahrt entfällt: aus dieser Lage würde der Arm dabei dem Kameraturm zu nahe kommen. '
    'Der Arm wird in seiner Stellung gehalten (er ist NICHT weich). Bitte den Arm auf der Startseite lockern, '
    'nach vorne legen und festsetzen – die Animation dort zeigt, wie.'
)
STAND_UP_RE = r'(?i)aufricht|aufstell|stell\w* (ihn|den arm) auf|richte\w* (ihn|den arm) auf'


def _api(name):
    """A public name of feetech_geometry, or an assertion that says it is missing."""
    value = getattr(fg, name, None)
    if value is None:
        raise AssertionError(f'feetech_geometry.py defines no {name}')
    return value


def _decide(glide, exact=False):
    start = list(glide['start']) + [FIXTURE['claw_start']]
    return _api('tower_glide_decision')(start, TARGET, 'v1_studio', RANGE, exact=exact)


def _window_ticks(joint):
    """The driver's EEPROM window of ``joint`` (the claw is 5) in ticks, as the boot probe verifies it."""
    return DRIVER.fb.position_limit_window(*DRIVER.JOINT_LIMITS_RAD[joint], DRIVER.JOINT_SIGNS[joint])


def _rad(joint, tick):
    """The reading of ``joint`` at servo tick ``tick``, by the driver's own rule."""
    return DRIVER.tick_to_rad(tick, DRIVER.JOINT_SIGNS[joint])


class TheFixtureIsTheAcceptanceSet(unittest.TestCase):
    """the data itself (spec 40, the revision-4 amendment of WP-T1)."""

    def test_605_of_807_refused_every_one_fallen_back(self):
        self.assertEqual(len(GLIDES), 807)
        self.assertEqual(len(REFUSED), 605)
        self.assertTrue(all(g['start'][1] <= 0.30 for g in REFUSED))
        counts = {}
        for g in REFUSED:
            counts[g['part']] = counts.get(g['part'], 0) + 1
        self.assertEqual(counts, {'column': 80, 'block': 115, 'head': 398, 'lens': 12})

    def test_none_of_the_93_placed_starts_the_smallest_margin_30_1_mm(self):
        self.assertEqual(len(PLACED), 93)
        self.assertFalse(any(g['refused'] for g in PLACED))
        self.assertEqual(round(1000 * min(g['margin_m'] for g in PLACED), 1), 30.1)

    def test_a_verdict_is_the_sign_of_its_margin(self):
        for g in GLIDES:
            self.assertEqual(g['refused'], g['margin_m'] < 0.0)


class TheGuardRefusesExactlyTheAcceptanceSet(unittest.TestCase):

    def test_every_start(self):
        refused = []
        for n, glide in enumerate(GLIDES):
            verdict, margin, part = _decide(glide)
            self.assertIn(verdict, ('clear', 'refused'), n)
            if verdict == 'refused':
                refused.append(n)
                self.assertLess(margin, 0.0)
                self.assertIn(part, T1_PARTS)
            else:
                self.assertEqual((margin, part), (None, None))
        self.assertEqual(refused, [n for n, g in enumerate(GLIDES) if g['refused']])


class TheExactMarginsAreTheServersRule(unittest.TestCase):
    """``exact=True`` finds a glide's smallest margin; it equals the server guard's (the fixture's ``margin_m``)."""

    def _check(self, glides):
        margins = []
        for glide in glides:
            verdict, margin, part = _decide(glide, exact=True)
            self.assertAlmostEqual(margin, glide['margin_m'], delta=1e-9)
            self.assertEqual(part, glide['part'])
            self.assertEqual(verdict, 'refused' if glide['refused'] else 'clear')
            margins.append(margin)
        return margins

    def test_every_placed_start_and_the_smallest_is_30_1_mm(self):
        self.assertEqual(round(1000 * min(self._check(PLACED)), 1), 30.1)

    def test_a_stride_of_the_refused_starts(self):
        self.assertTrue(all(m < 0.0 for m in self._check(REFUSED[::20])))


def _turn(axis, angle):
    norm = math.sqrt(sum(a * a for a in axis))
    x, y, z = (a / norm for a in axis)
    c, s, t = math.cos(angle), math.sin(angle), 1.0 - math.cos(angle)
    return ((t * x * x + c, t * x * y - s * z, t * x * z + s * y),
            (t * x * y + s * z, t * y * y + c, t * y * z - s * x),
            (t * x * z - s * y, t * y * z + s * x, t * z * z + c))


def _apply(rot, v, pos=(0.0, 0.0, 0.0)):
    return tuple(sum(rot[i][k] * v[k] for k in range(3)) + pos[i] for i in range(3))


def _corners(lo, hi):
    return [(hi[0] if i & 4 else lo[0], hi[1] if i & 2 else lo[1], hi[2] if i & 1 else lo[2]) for i in range(8)]


def _local_boxes(claw):
    """The driver's level-1 boxes in their links' frames at claw value ``claw``: links 1–4, the housing and both
    blades (placed here independently, from the public tables)."""
    boxes = [(k, _corners(*fg.V1_LINK_BOXES[k])) for k in range(1, 5)]
    cells = _api('V1_ARM_CELLS')
    boxes.append((5, _corners(*cells['housing']['box'])))
    for blade in cells['blades']:
        origin = blade['origin']
        rot = _mul(tuple(tuple(row[:3]) for row in origin), _turn(blade['axis'], blade['multiplier'] * claw))
        grow = blade['r_max_m'] * blade['gear_slack'] * abs(claw)
        lo = [v - grow for v in blade['box'][0]]
        hi = [v + grow for v in blade['box'][1]]
        boxes.append((5, [_apply(rot, c, [row[3] for row in origin]) for c in _corners(lo, hi)]))
    return boxes


def _in_world(q, boxes):
    frames = fg.link_frames(q)
    out = []
    for link, corners in boxes:
        rot, pos = frames[link]
        out.extend(_apply(rot, c, pos) for c in corners)
    return out


class TheDenseCount(unittest.TestCase):

    def _glides(self):
        rng = random.Random(41)
        pairs = [(g['start'], FIXTURE['home']) for g in GLIDES[::32]]
        for _ in range(12):
            a = [rng.uniform(lo, hi) for lo, hi in RANGE[:5]]
            b = [rng.uniform(lo, hi) for lo, hi in RANGE[:5]]
            pairs.append((a, b))
        return pairs

    def test_no_box_corner_moves_more_than_3_mm_between_two_samples(self):
        count = _api('tower_dense_count')
        worst = 0.0
        for claw in (0.0, 0.9, 1.5708):
            boxes = _local_boxes(claw)
            for a, b in self._glides():
                n = count(a, b)
                prev = None
                for i in range(n + 1):
                    now = _in_world([x + (y - x) * (i / n) for x, y in zip(a, b)], boxes)
                    if prev is not None:
                        worst = max(worst, max(math.dist(p, c) for p, c in zip(prev, now)))
                    prev = now
        self.assertLessEqual(worst, 0.003 + 1e-12)
        self.assertGreater(worst, 0.002)           # the samples are not needlessly dense either

    def test_the_count_is_the_joint_travel_over_3_mm(self):
        count = _api('tower_dense_count')
        rj = _api('TOWER_R_J_M')
        for a, b in self._glides():
            travel = sum(r * abs(y - x) for r, x, y in zip(rj, a, b))
            self.assertEqual(count(a, b), max(1, math.ceil(travel / 0.003)))
        self.assertEqual(count(HOME, HOME), 1)


class WhatCannotBeJudgedIsRefused(unittest.TestCase):

    def _decide(self, start, profile='v1_studio', window=RANGE, target=TARGET, exact=False):
        return _api('tower_glide_decision')(start, target, profile, window, exact=exact)

    def test_a_non_finite_or_short_reading(self):
        home = list(HOME) + [0.9]
        for bad in ([math.nan] + home[1:], home[:2] + [math.inf] + home[3:], home[:5] + [math.nan], home[:5],
                    home + [0.0], None, ['a'] * 6):
            for exact in (False, True):
                with self.subTest(start=bad, exact=exact):
                    self.assertEqual(self._decide(bad, exact=exact), ('unjudgeable', None, None))

    def test_a_target_outside_its_window(self):
        self.assertEqual(self._decide(list(HOME) + [0.9], target=list(HOME) + [1.7]), ('unjudgeable', None, None))

    def test_a_value_outside_its_eeprom_window(self):
        """joint 2 five ticks beyond tick 4095 (3.14006 rad) is out of the driver's EEPROM window by more than the
        dead-zone tolerance, while a window that admits it judges the same pose; the claw at −0.01 rad is 6.5 ticks
        below its window."""
        start = [0.3, _rad(1, _window_ticks(1)[1] + 5), 3.0, 0.4, 0.0, 0.0]
        self.assertEqual(self._decide(start, window=DRIVER.TOWER_WINDOW_RAD), ('unjudgeable', None, None))
        wide = list(DRIVER.TOWER_WINDOW_RAD)
        wide[1] = (0.0, 3.2)
        self.assertNotEqual(self._decide(start, window=wide)[0], 'unjudgeable')
        self.assertEqual(self._decide(list(HOME) + [-0.01], window=DRIVER.TOWER_WINDOW_RAD),
                         ('unjudgeable', None, None))

    def test_an_unknown_robot_profile(self):
        start = list(HOME) + [0.9]
        self.assertEqual(self._decide(start)[0], 'clear')
        for profile in ('omx_full', 'omx_follower', 'edu6_studio', 'V1_STUDIO', '', None, 5):
            with self.subTest(profile=profile):
                self.assertEqual(self._decide(start, profile=profile), ('unjudgeable', None, None))


class AReadingTheDeadZoneLeavesOutsideItsWindowIsJudged(unittest.TestCase):
    """Owner decision 2026-12-11 (Rule §2): an STS servo stops within its dead zone (registers 26/27, factory default
    1 tick; provisioning never writes them), so the torque-on pulls a limp joint resting outside its EEPROM window in
    only to about a tick outside it — the closed claw reads 2047 against its edge 2048. The check judges a START
    reading up to ``TOWER_WINDOW_TOLERANCE_TICKS`` (4) outside its window where the arm really is, never clamped
    into it; further out stays unjudgeable, and the glide's end, a command, gets no tolerance."""

    # a clear limp start of the acceptance set, joint 2 on its window's lower edge (margin 69 mm)
    EDGE = list(GLIDES[2]['start']) + [FIXTURE['claw_start']]

    def _decide(self, start, target=TARGET, window=None, exact=False):
        window = DRIVER.TOWER_WINDOW_RAD if window is None else window
        return _api('tower_glide_decision')(start, target, 'v1_studio', window, exact=exact)

    @staticmethod
    def _with(pose, joint, tick):
        out = list(pose)
        out[joint] = _rad(joint, tick)
        return out

    def test_the_tolerance_is_four_ticks_by_the_drivers_tick_rule(self):
        self.assertEqual(_api('TOWER_WINDOW_TOLERANCE_TICKS'), 4)
        self.assertEqual(_api('TOWER_WINDOW_TOLERANCE_RAD'), 4 * DRIVER.RAD_PER_TICK)
        self.assertAlmostEqual(_api('TOWER_WINDOW_TOLERANCE_RAD'), 0.0061, delta=0.00005)

    def test_a_closed_claw_one_tick_below_its_window_is_judged(self):
        self.assertEqual(_window_ticks(5)[0], 2048)
        self.assertEqual(self._decide(self._with(list(HOME) + [0.0], 5, 2047)), ('clear', None, None))

    def test_joint_2_up_to_four_ticks_below_its_window_is_judged_five_is_not(self):
        lo = _window_ticks(1)[0]
        self.assertEqual((lo, self.EDGE[1], GLIDES[2]['refused']), (2048, 0.0, False))
        for k in (1, 2, 3, 4):
            with self.subTest(ticks=k):
                self.assertEqual(self._decide(self._with(self.EDGE, 1, lo - k)), ('clear', None, None))
        verdict, margin, part = self._decide(self._with(FALLEN_BACK, 1, lo - 1))
        self.assertEqual(verdict, 'refused')
        self.assertLess(margin, 0.0)
        self.assertIn(part, T1_PARTS)
        self.assertEqual(self._decide(self._with(self.EDGE, 1, lo - 5)), ('unjudgeable', None, None))

    def test_every_joint_at_both_edges_four_ticks_out_is_judged_five_is_not(self):
        home = list(HOME) + [0.9]
        for joint in range(6):
            lo, hi = _window_ticks(joint)
            for tick, judged in ((lo - 4, True), (lo - 5, False), (hi + 4, True), (hi + 5, False)):
                with self.subTest(joint=joint, tick=tick):
                    verdict = self._decide(self._with(home, joint, tick))[0]
                    if judged:
                        self.assertIn(verdict, ('clear', 'refused'))
                    else:
                        self.assertEqual(verdict, 'unjudgeable')

    def test_exactly_four_ticks_out_is_judged_at_any_window_edge(self):
        """a reading exactly four ticks out sits on the tolerance's edge in floating point: at some window edges (a
        claw window starting at tick 2061, as a re-provisioned window might) it lands a hair beyond it, and is
        judged all the same."""
        window = list(DRIVER.TOWER_WINDOW_RAD)
        window[5] = (_rad(5, 2061), window[5][1])
        start = list(HOME) + [_rad(5, 2061 - 4)]
        self.assertGreater(window[5][0] - start[5], _api('TOWER_WINDOW_TOLERANCE_RAD'))
        self.assertEqual(self._decide(start, window=window), ('clear', None, None))

    def test_the_reading_is_judged_where_it_is_never_clamped(self):
        """the exact smallest margin of a reading four ticks out equals its margin under a window that holds it,
        and differs from the margin at the window edge (where a clamped reading would be judged)."""
        out = self._with(FALLEN_BACK, 1, _window_ticks(1)[0] - 4)
        wide = list(DRIVER.TOWER_WINDOW_RAD)
        wide[1] = (-0.1, wide[1][1])
        judged = self._decide(out, exact=True)
        self.assertEqual(judged, self._decide(out, window=wide, exact=True))
        self.assertNotAlmostEqual(judged[1], self._decide(list(FALLEN_BACK), exact=True)[1], delta=1e-6)

    def test_a_non_finite_reading_is_still_unjudgeable(self):
        for bad in (math.nan, math.inf, -math.inf):
            with self.subTest(value=bad):
                self.assertEqual(self._decide(list(HOME) + [bad]), ('unjudgeable', None, None))
                self.assertEqual(self._decide([0.0, bad] + list(HOME[2:]) + [0.0]), ('unjudgeable', None, None))

    def test_the_end_of_the_glide_is_a_command_and_gets_no_tolerance(self):
        claw_lo = _window_ticks(5)[0]
        for target in (self._with(TARGET, 5, claw_lo - 1), self._with(TARGET, 1, _window_ticks(1)[0] - 1)):
            with self.subTest(target=target):
                self.assertEqual(self._decide(list(HOME) + [0.9], target=target), ('unjudgeable', None, None))


class TheAcceptanceSetThroughTheDriversWindow(unittest.TestCase):
    """The acceptance set is judged against the fixture's range; the driver judges against its EEPROM window. Every
    start lies within that window or within its dead-zone tolerance of it, so the window decides no verdict: the
    16 starts lying with joint 2 at 3.1416, the fixture's rounding of π and a tick beyond tick 4095, get the
    fixture's verdict from the driver's window too (before the tolerance they were unjudgeable there). No field
    effect: a real servo reads at most tick 4095 (provisioning clears phase bit 4) and past it wraps to about −π,
    still refused, and a limp V1 resting on its +π stop (tick ≥ 4056) is refused by the torque-on edge refusal
    before the tower check runs."""

    def test_every_start_outside_the_window_gets_the_fixtures_verdict(self):
        tol = _api('TOWER_WINDOW_TOLERANCE_RAD')
        target = list(DRIVER.HOME_JOINTS_RAD) + [DRIVER.GRIPPER_OPEN_RAD]
        self.assertEqual(target, TARGET)
        outside = []
        for n, glide in enumerate(GLIDES):
            start = list(glide['start']) + [FIXTURE['claw_start']]
            pairs = list(zip(start, DRIVER.TOWER_WINDOW_RAD))
            self.assertTrue(all(lo - tol <= v <= hi + tol for v, (lo, hi) in pairs), (n, start))
            if not all(lo <= v <= hi for v, (lo, hi) in pairs):
                outside.append((n, start))
        self.assertEqual(len(outside), 16)
        for n, start in outside:
            with self.subTest(start=n):
                verdict = _api('tower_glide_decision')(start, target, 'v1_studio', DRIVER.TOWER_WINDOW_RAD)[0]
                self.assertEqual(verdict, 'refused' if GLIDES[n]['refused'] else 'clear')


class TheClaw(unittest.TestCase):

    def test_glides_whose_claw_does_not_start_closed(self):
        decide = _api('tower_glide_decision')
        for claw in (0.35, 0.9, 1.5708):
            with self.subTest(claw=claw):
                self.assertEqual(decide(list(HOME) + [claw], TARGET, 'v1_studio', RANGE)[0], 'clear')
                self.assertEqual(decide(list(FALLEN_BACK[:5]) + [claw], TARGET, 'v1_studio', RANGE)[0], 'refused')


def _urdf_link_masses():
    """(frame 1..5, kg, CoM in that frame) from the shipped URDF: links 1–4 as they are, frame 5 = link5 +
    end_effector + both blades at the open claw (0.90), lumped."""
    root = ET.parse(_URDF).getroot()
    inertial = {}
    for link in root.findall('link'):
        node = link.find('inertial')
        if node is not None:
            inertial[link.get('name')] = (float(node.find('mass').get('value')),
                                          tuple(float(v) for v in node.find('origin').get('xyz').split()))
    joints = {j.get('name'): j for j in root.findall('joint')}
    # end_effector is fixed to link5 at no offset, so its CoM is already in frame 5
    end = joints['end_joint'].find('origin')
    assert [float(v) for v in end.get('xyz').split() + end.get('rpy').split()] == [0.0] * 6
    table = [(k, *inertial[f'link{k}']) for k in (1, 2, 3, 4)]
    mass, moment = 0.0, [0.0, 0.0, 0.0]
    for name in ('link5', 'end_effector'):
        m, c = inertial[name]
        mass += m
        moment = [moment[i] + m * c[i] for i in range(3)]
    for name, joint in (('right_finger', 'RL_joint'), ('left_finger', 'LF_joint')):
        j = joints[joint]
        mimic = j.find('mimic')
        angle = 0.90 * (float(mimic.get('multiplier')) if mimic is not None else 1.0)
        origin = j.find('origin')
        r, p, y = (float(v) for v in origin.get('rpy').split())
        rpy = _mul(_turn((0, 0, 1), y), _mul(_turn((0, 1, 0), p), _turn((1, 0, 0), r)))
        rot = _mul(rpy, _turn([float(v) for v in j.find('axis').get('xyz').split()], angle))
        m, c = inertial[name]
        com = _apply(rot, c, [float(v) for v in origin.get('xyz').split()])
        mass += m
        moment = [moment[i] + m * com[i] for i in range(3)]
    table.append((5, mass, tuple(v / mass for v in moment)))
    return table


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


class WhereALimpArmFalls(unittest.TestCase):
    """``limp_fall_direction``: τ_2 from the URDF's masses at the live pose; ``forward`` from +0.15 N·m, ``back``
    from −0.15 N·m, else ``unknown`` (52 §6). The torques are the CAD weight calculation's masses, pending the
    owner's scale reading (C0); standing reads +0.146, inside the threshold band."""

    POSES = {
        "D49's HOME": ((0.0, 0.64, 0.64, 0.0, 0.0), 0.244, 'forward'),
        'the observation pose': ((0.0, 0.10, 2.20, -1.61, 0.0), -0.982, 'back'),
        "today's former HOME": ((0.0, 0.64, 1.48, 0.90, 0.0), -0.165, 'back'),
        'standing': ((0.0, 1.5708, 0.0, 0.0, 0.0), 0.146, 'unknown'),
        'lying forward': ((0.0, 2.6, 0.3, 0.0, 0.0), 0.227, 'forward'),
    }

    def test_the_known_poses(self):
        torques = _api('limp_gravity_torques')
        fall = _api('limp_fall_direction')
        for name, (q, tau2, direction) in self.POSES.items():
            with self.subTest(pose=name):
                self.assertAlmostEqual(torques(q)[0], tau2, delta=0.001)
                self.assertEqual(fall(q), direction)

    def test_home_tips_forward_clear_of_the_record_band(self):
        """D49's forward-tipping HOME and RG-FALL's HOME blocker rest on HOME being a JUDGED start: τ_2 at least the
        threshold plus the owner's 0.05 N·m record band (the bench's RECORD_BAND_NM). A corrected mass reading that
        takes it below is the owner's decision, not a test to re-pin."""
        tau2 = _api('limp_gravity_torques')(HOME)[0]
        self.assertGreaterEqual(tau2, _api('LIMP_FALL_THRESHOLD_NM') + 0.05,
                                f"HOME's τ_2 is {tau2:+.4f} N·m: below 0.20 N·m the owner decides HOME (D49) and RG-FALL")

    def test_the_threshold_is_0_15_n_m_either_way(self):
        torques = _api('limp_gravity_torques')
        fall = _api('limp_fall_direction')
        self.assertEqual(_api('LIMP_FALL_THRESHOLD_NM'), 0.15)
        # joint 2 at HOME's 0.64, joint 3 swept from HOME's 0.64 to 1.80 rad: τ_2 falls from +0.244 through both
        # thresholds (+0.15 near 1.11 rad, −0.15 near 1.67 rad)
        seen = set()
        for q3 in [i / 100 for i in range(64, 181)]:
            q = (0.0, 0.64, q3, 0.0, 0.0)
            tau2 = torques(q)[0]
            expected = 'forward' if tau2 >= 0.15 else 'back' if tau2 <= -0.15 else 'unknown'
            self.assertEqual(fall(q), expected, q3)
            seen.add(expected)
        self.assertEqual(seen, {'forward', 'unknown', 'back'})

    def test_an_unreadable_pose_is_unknown(self):
        fall = _api('limp_fall_direction')
        for bad in ((math.nan, 0.64, 0.64, 0.0, 0.0), (0.0, 0.64), None):
            self.assertEqual(fall(bad), 'unknown')

    def test_the_masses_are_the_urdfs(self):
        """Every row equals the URDF's lump to 1e-12. A corrected reading moves several rows at once, so a mismatch
        names every differing row and prints the whole table to paste."""
        table = _api('V1_LINK_MASSES')
        expected = _urdf_link_masses()
        self.assertEqual([row[0] for row in table], [1, 2, 3, 4, 5])
        self.assertEqual([row[0] for row in expected], [1, 2, 3, 4, 5])
        differ = [f for (f, m, c), (_f, em, ec) in zip(table, expected)
                  if abs(m - em) > 1e-12 or any(abs(a - b) > 1e-12 for a, b in zip(c, ec))]
        self.assertEqual(differ, [], 'V1_LINK_MASSES differs from the URDF in rows %s; the URDF says:\n%s'
                         % (differ, '\n'.join(f'    {row!r},' for row in expected)))


class _Clock:
    """``time`` for the verifier: ``sleep`` advances ``monotonic`` at once."""

    def __init__(self):
        self.now = 100.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class RunHomeJudgesTheGlide(BoundedTestCase):

    def _node(self, profile, pose):
        node = make_node(profile)
        node._torque_on = True
        node._read_positions_once = lambda: list(pose)
        self.addCleanup(node._stop.set)       # ends a verifier thread the glide started
        return node

    def _run(self, profile, pose):
        node = self._node(profile, pose)
        with scene_profile(profile):
            result = node.run_home()
        return node, result

    def test_a_fallen_back_start_is_refused_and_nothing_is_written(self):
        node, (ok, message) = self._run('tower_v1', FALLEN_BACK)
        self.assertFalse(ok, 'run_home glided a fallen-back V1 past the tower')
        self.assertEqual(node._traj_gen, 0)
        self.assertEqual(node._traj_points, [])
        self.assertEqual(message, DRIVER.TOWER_GLIDE_REFUSAL_DE)
        self.assertTrue(node._torque_on)           # held where it lies, never limp
        self.assertIn(DRIVER.TOWER_GLIDE_REFUSAL_DE, node.get_logger().lines('error'))

    def test_home_adjacent_starts_glide_as_today(self):
        rng = random.Random(7)
        for _ in range(12):
            pose = [h + rng.uniform(-0.2, 0.2) for h in HOME] + [rng.uniform(0.0, 1.2)]
            pose[1] = max(pose[1], 0.0)
            with self.subTest(pose=pose):
                legacy, legacy_result = self._run('legacy', pose)
                tower, tower_result = self._run('tower_v1', pose)
                self.assertEqual(tower_result, (True, ''))
                self.assertEqual(tower_result, legacy_result)
                self.assertEqual(tower._traj_gen, 1)
                self.assertEqual(tower._traj_points, legacy._traj_points)
                self.assertEqual(tower._traj_points, DRIVER.build_boot_home(pose))

    def test_the_press_judges_the_pose_it_reads_never_the_published_state(self):
        """X-C2: /edubotics/tower_state keeps the verdict it judged at rest while a trajectory executes; run_home
        never reads it. A stale `clear` published for HOME does not let a fallen-back reading glide."""
        node = self._node('tower_v1', FALLEN_BACK)
        node._last_positions = list(HOME) + [0.90]
        with scene_profile('tower_v1'):
            node._publish_tower_state()
            self.assertEqual(json.loads(node.publishers_on('/edubotics/tower_state')[0].published[-1].data)['glide'],
                             'clear')
            ok, message = node.run_home()
        self.assertEqual((ok, message), (False, DRIVER.TOWER_GLIDE_REFUSAL_DE))
        self.assertEqual(node._traj_gen, 0)

    def test_under_legacy_or_without_the_key_nothing_is_judged(self):
        for profile in ('legacy', None):
            with self.subTest(profile=profile):
                node, result = self._run(profile, FALLEN_BACK)
                self.assertEqual(result, (True, ''))
                self.assertEqual(node._traj_gen, 1)

    def test_an_unjudgeable_reading_is_refused(self):
        for claw in (math.nan, -0.05):
            with self.subTest(claw=claw):
                node, (ok, message) = self._run('tower_v1', list(HOME) + [claw])
                self.assertFalse(ok, 'run_home glided from a reading it cannot judge')
                self.assertEqual(node._traj_gen, 0)
                self.assertEqual(message, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE)

    def test_an_unknown_profile_under_the_tower_is_unjudgeable(self):
        with scene_profile('tower_v1'):
            for profile in ('omx_full', 'edu6_studio'):
                ok, message, _judged = DRIVER.boot_home_tower_decision(list(HOME) + [0.9], profile=profile)
                self.assertEqual((ok, message), (False, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE))
            self.assertTrue(DRIVER.boot_home_tower_decision(list(HOME) + [0.9])[0])

    def test_the_sentences(self):
        for text in (DRIVER.TOWER_GLIDE_REFUSAL_DE, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE):
            self.assertTrue(text.startswith('[FEHLER] Grundstellungs-Fahrt entfällt: '))
            self.assertIn('Kameraturm', text)
        self.assertIn('NICHT weich', DRIVER.TOWER_GLIDE_REFUSAL_DE)
        self.assertIn('Startseite', DRIVER.TOWER_GLIDE_REFUSAL_DE)
        self.assertIn('neu starten', DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE)

    def test_the_refusal_says_lay_the_arm_forward_only(self):
        """D88: every V1 tower sentence tells the student to lay the arm FORWARD, never to stand it up (a V1
        standing straight up on the tower side is refused too)."""
        self.assertEqual(DRIVER.TOWER_GLIDE_REFUSAL_DE, TOWER_GLIDE_REFUSAL_D88_DE)
        for text in (DRIVER.TOWER_GLIDE_REFUSAL_DE, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE):
            self.assertNotRegex(text, STAND_UP_RE)


def _tick(joint, rad):
    return int(round(rad * DRIVER.JOINT_SIGNS[joint] / DRIVER.RAD_PER_TICK)) + DRIVER.fb.CENTER_TICK


class _PullIn:
    """A limp V1 at rest with ``ticks`` (one per servo, possibly outside its EEPROM window), energised by
    ``energise`` at the clock's time then: every reading after it is that rest pulled toward the window edge at
    SEED_SPEED_STEPS — the servo's clamp of the seeded goal (``_seed_goal_from_present_locked``) — or, with
    ``pulls=False``, the rest unchanged (a joint the torque-on cannot move). ``dead_zone``: the servo stops that
    many ticks short of the edge (an STS servo stops within its dead zone, registers 26/27)."""

    def __init__(self, clock, ticks, pulls=True, dead_zone=0):
        self.clock, self.ticks, self.pulls, self.dead_zone = clock, list(ticks), pulls, dead_zone
        self.energised_at = None
        self.reads = 0

    def energise(self, node):
        def boot_energise():
            node._torque_on = True
            self.energised_at = self.clock.now
            return True, '', self._reading(self.ticks)
        return boot_energise

    def _reading(self, ticks):
        return [DRIVER.tick_to_rad(t, s) for t, s in zip(ticks, DRIVER.JOINT_SIGNS)]

    def read(self):
        self.reads += 1
        moved = 0 if self.energised_at is None or not self.pulls else int(
            DRIVER.SEED_SPEED_STEPS * (self.clock.now - self.energised_at))
        out = []
        for t, limits, sign in zip(self.ticks, DRIVER.JOINT_LIMITS_RAD, DRIVER.JOINT_SIGNS):
            lo, hi = DRIVER.fb.position_limit_window(*limits, sign)
            stop_lo, stop_hi = lo - self.dead_zone, hi + self.dead_zone
            out.append(min(max(t, stop_lo), t + moved) if t < lo else max(min(t, stop_hi), t - moved) if t > hi
                       else t)
        return self._reading(out)


class RunHomeJudgesThePoseAfterThePullIn(BoundedTestCase):
    """FAILS FIRST (verify R-3): a limp joint resting a few ticks outside its EEPROM window (the claw squeezed shut,
    joint 2 on its back stop) is pulled into the window by the torque-on; the press judges the pose after that
    pull-in, never the reading taken before it, and the refusal rule itself is unchanged."""

    HOME_TICKS = [_tick(j, q) for j, q in enumerate(list(HOME) + [0.90])]

    def _run(self, profile, ticks, pulls=True, dead_zone=0):
        node = make_node(profile)
        node._boot_home_verify = lambda _gen: None    # the verifier would advance the shared clock
        clock = _Clock()
        arm = _PullIn(clock, ticks, pulls, dead_zone)
        node.boot_energise = arm.energise(node)
        node._read_positions_once = arm.read
        start = clock.now
        with scene_profile(profile), mock.patch.object(DRIVER, 'time', clock):
            result = node.run_home()
        return node, result, arm, clock.now - start

    def test_a_claw_squeezed_shut_below_its_window_glides(self):
        self.assertEqual(DRIVER.fb.position_limit_window(*DRIVER.JOINT_LIMITS_RAD[5], DRIVER.JOINT_SIGNS[5])[0],
                         2048)
        for claw in (2047, 2046, 2030):
            with self.subTest(claw=claw):
                ticks = self.HOME_TICKS[:5] + [claw]
                node, result, arm, _waited = self._run('tower_v1', ticks)
                self.assertEqual(result, (True, ''))
                pulled = arm._reading(self.HOME_TICKS[:5] + [2048])
                self.assertEqual(node._traj_points, DRIVER.build_boot_home(pulled))

    def test_a_pull_in_longer_than_the_slack_is_waited_out(self):
        # verify R-4: the wait is the reading's distance at SEED_SPEED_STEPS PLUS the slack, so a joint further out
        # than the slack alone covers (but inside the boot band) still glides from the pulled-in pose
        slack_ticks = DRIVER.TOWER_PULL_IN_SLACK_S * DRIVER.SEED_SPEED_STEPS
        for claw in (1948, 1748):
            excess = 2048 - claw
            self.assertGreater(excess, slack_ticks)
            self.assertLess(excess, DRIVER._DEFAULT_BOOT_POSITION_TOLERANCE_TICKS)
            with self.subTest(claw=claw):
                node, result, arm, waited = self._run('tower_v1', self.HOME_TICKS[:5] + [claw])
                self.assertEqual(result, (True, ''))
                pulled = arm._reading(self.HOME_TICKS[:5] + [2048])
                self.assertEqual(node._traj_points, DRIVER.build_boot_home(pulled))
                self.assertGreater(waited, DRIVER.TOWER_PULL_IN_SLACK_S)
                self.assertLessEqual(waited, excess / DRIVER.SEED_SPEED_STEPS + DRIVER.TOWER_PULL_IN_SLACK_S
                                     + DRIVER.TOWER_PULL_IN_POLL_S + 1e-9)

    def test_joint_2_behind_its_back_stop_gets_the_lay_forward_sentence(self):
        ticks = [_tick(j, q) for j, q in enumerate(FALLEN_BACK)]
        self.assertEqual(ticks[1], 2048)
        ticks[1] = 2047
        node, (ok, message), _arm, _waited = self._run('tower_v1', ticks)
        self.assertEqual((ok, message), (False, DRIVER.TOWER_GLIDE_REFUSAL_DE))
        self.assertEqual(node._traj_gen, 0)
        self.assertTrue(node._torque_on)

    def test_a_reading_the_torque_on_cannot_pull_in_is_refused_after_a_bounded_wait(self):
        # five ticks below the window: beyond the dead-zone tolerance (four), so still unjudgeable
        node, (ok, message), arm, waited = self._run('tower_v1', self.HOME_TICKS[:5] + [2043], pulls=False)
        self.assertEqual((ok, message), (False, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE))
        self.assertEqual(node._traj_gen, 0)
        self.assertGreater(arm.reads, 2)
        self.assertLessEqual(waited, 5 / DRIVER.SEED_SPEED_STEPS + DRIVER.TOWER_PULL_IN_SLACK_S
                             + DRIVER.TOWER_PULL_IN_POLL_S + 1e-9)

    def test_a_claw_the_dead_zone_stops_a_tick_short_glides_from_where_it_stands(self):
        """the owner's case (2026-12-11): the closed claw pulled in only to 2047 against its edge 2048 glides,
        from that reading, after the bounded wait — whether it rested further out or right there."""
        for claw, dead_zone in ((2030, 1), (2047, 1), (2047, 0)):
            with self.subTest(claw=claw, dead_zone=dead_zone):
                ticks = self.HOME_TICKS[:5] + [claw]
                node, result, arm, waited = self._run('tower_v1', ticks, pulls=dead_zone > 0, dead_zone=dead_zone)
                self.assertEqual(result, (True, ''))
                reading = arm._reading(self.HOME_TICKS[:5] + [2047])
                self.assertEqual(node._traj_points, DRIVER.build_boot_home(reading))
                self.assertLessEqual(waited, (2048 - claw) / DRIVER.SEED_SPEED_STEPS + DRIVER.TOWER_PULL_IN_SLACK_S
                                     + DRIVER.TOWER_PULL_IN_POLL_S + 1e-9)

    def test_joint_2_the_dead_zone_stops_short_of_its_back_stop_gets_a_verdict(self):
        """joint 2 pulled in to one to four ticks below its window is judged: a fallen-back arm gets the
        lay-forward sentence, a clear one glides from where it stands; five ticks short stays unjudgeable."""
        fallen = [_tick(j, q) for j, q in enumerate(FALLEN_BACK)]
        fallen[1] = 2030
        node, (ok, message), _arm, _waited = self._run('tower_v1', fallen, dead_zone=1)
        self.assertEqual((ok, message), (False, DRIVER.TOWER_GLIDE_REFUSAL_DE))
        self.assertEqual(node._traj_gen, 0)
        self.assertTrue(node._torque_on)
        edge = [_tick(j, q) for j, q in enumerate(AReadingTheDeadZoneLeavesOutsideItsWindowIsJudged.EDGE)]
        edge[1] = 2030
        for dead_zone in (1, 4):
            with self.subTest(dead_zone=dead_zone):
                node, result, arm, _waited = self._run('tower_v1', edge, dead_zone=dead_zone)
                self.assertEqual(result, (True, ''))
                stood = list(edge)
                stood[1] = 2048 - dead_zone
                self.assertEqual(node._traj_points, DRIVER.build_boot_home(arm._reading(stood)))
        node, result, _arm, _waited = self._run('tower_v1', edge, dead_zone=5)
        self.assertEqual(result, (False, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE))
        self.assertEqual(node._traj_gen, 0)

    def test_a_reading_no_pull_in_explains_is_judged_at_once(self):
        far = self.HOME_TICKS[:5] + [2048 - DRIVER._DEFAULT_BOOT_POSITION_TOLERANCE_TICKS - 1]
        for ticks in (far, None):
            with self.subTest(ticks=ticks):
                node = make_node('tower_v1')
                node._torque_on = True
                reads = []
                pose = (list(HOME) + [math.nan]) if ticks is None else _PullIn(_Clock(), ticks).read()
                node._read_positions_once = lambda: reads.append(1) or list(pose)
                with scene_profile('tower_v1'):
                    self.assertEqual(node.run_home(), (False, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE))
                self.assertEqual(len(reads), 1)

    def test_the_tower_state_agrees_with_the_press_on_a_reading_outside_the_window(self):
        """/edubotics/tower_state judges the live pose with run_home's own rule: for a reading the dead zone leaves
        outside its window it publishes the verdict the press then gets."""
        edge = [_tick(j, q) for j, q in enumerate(AReadingTheDeadZoneLeavesOutsideItsWindowIsJudged.EDGE)]
        fallen = [_tick(j, q) for j, q in enumerate(FALLEN_BACK)]
        cases = {
            'claw at 2047': (self.HOME_TICKS[:5] + [2047], 'clear'),
            'joint 2 four ticks out': (edge[:1] + [2044] + edge[2:], 'clear'),
            'fallen back, joint 2 a tick out': (fallen[:1] + [2047] + fallen[2:], 'refused'),
            'joint 2 five ticks out': (edge[:1] + [2043] + edge[2:], 'unjudgeable'),
        }
        press = {(True, ''): 'clear', (False, DRIVER.TOWER_GLIDE_REFUSAL_DE): 'refused',
                 (False, DRIVER.TOWER_GLIDE_UNJUDGEABLE_DE): 'unjudgeable'}
        for name, (ticks, expected) in cases.items():
            with self.subTest(case=name):
                node = make_node('tower_v1')
                node._last_positions = _PullIn(_Clock(), ticks).read()
                with scene_profile('tower_v1'):
                    node._publish_tower_state()
                state = json.loads(node.publishers_on('/edubotics/tower_state')[0].published[-1].data)
                _node, result, _arm, _waited = self._run('tower_v1', ticks, pulls=False)
                self.assertEqual((state['glide'], press[result]), (expected, expected))

    def test_under_legacy_the_first_reading_glides_as_today(self):
        ticks = self.HOME_TICKS[:5] + [2047]
        node, result, arm, waited = self._run('legacy', ticks)
        self.assertEqual(result, (True, ''))
        self.assertEqual((arm.reads, waited), (1, 0.0))
        self.assertEqual(node._traj_points, DRIVER.build_boot_home(arm._reading(ticks)))


class TheVerifiersResendIsJudged(BoundedTestCase):
    """``_boot_home_verify`` re-sends the glide from where a stalled arm stands; on the tower that re-send is
    judged like the first glide (56 N-6)."""

    # joint 2 stalled 0.31 rad short of HOME with joint 1 turned toward the tower
    STALL = (1.0472, 0.33, 0.64, 0.0, 0.0, 0.90)
    # the floor half: a re-send line that would press a link into the table
    DIP = (0.039, 3.023, 0.019, -1.356, 0.554, 0.90)
    # joint 2 stalled 0.34 rad short of HOME with joint 1 turned away from the tower: a re-send the tower passes
    CLEAR_STALL = (-1.0472, 0.30, 0.64, 0.0, 0.0, 0.90)

    def _verify(self, profile, stall):
        node = make_node(profile)
        node._torque_on = True
        node._last_positions = list(stall)
        gen = node._replace_trajectory([(list(HOME) + [0.9], 3.0)], 0.0)
        with scene_profile(profile), mock.patch.object(DRIVER, 'time', _Clock()):
            node._boot_home_verify(gen)
        return node, gen, node.get_logger().lines('warn')

    def test_the_stall_is_one_the_verifier_re_sends_and_the_floor_passes(self):
        verdict, off = DRIVER.boot_home_verify_decision(self.STALL, HOME, DRIVER.BOOT_HOME_VERIFY_TOL_RAD, 0, 1)
        self.assertEqual((verdict, off), ('resend', [1, 2]))
        self.assertAlmostEqual(HOME[1] - self.STALL[1], 0.31, places=9)
        self.assertTrue(DRIVER.boot_home_floor_decision(self.STALL)[0])

    def test_a_refused_re_send_is_skipped_with_one_warning(self):
        node, gen, warnings = self._verify('tower_v1', self.STALL)
        self.assertEqual(node._traj_gen, gen)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertTrue(warnings[0].startswith('[WARNUNG] '))
        self.assertIn('Kameraturm', warnings[0])
        self.assertIn(TOWER_GLIDE_REFUSAL_D88_DE.removeprefix('[FEHLER] '), warnings[0])
        self.assertNotRegex(warnings[0], STAND_UP_RE)

    def test_a_re_send_into_the_table_is_skipped_on_the_tower(self):
        self.assertFalse(DRIVER.boot_home_floor_decision(self.DIP)[0])
        node, gen, warnings = self._verify('tower_v1', self.DIP)
        self.assertEqual(node._traj_gen, gen)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn('Tischplatte', warnings[0])

    def test_a_re_send_from_a_reading_the_dead_zone_left_outside_its_window_runs(self):
        """a stall whose claw reads 2047, a tick below its window, is re-sent like any other: the re-send is judged
        with the tolerance, not skipped as unjudgeable."""
        stall = list(self.CLEAR_STALL[:5]) + [_rad(5, 2047)]
        verdict, off = DRIVER.boot_home_verify_decision(stall, HOME, DRIVER.BOOT_HOME_VERIFY_TOL_RAD, 0, 1)
        self.assertEqual((verdict, off), ('resend', [1, 2]))
        self.assertTrue(DRIVER.boot_home_floor_decision(stall)[0])
        node, gen, warnings = self._verify('tower_v1', stall)
        self.assertEqual(node._traj_gen, gen + 1, warnings)
        self.assertIn('erneuter Anlauf', warnings[0])
        self.assertNotIn('Kameraturm', ' '.join(warnings))

    def test_under_legacy_the_re_send_runs_as_today(self):
        node, gen, warnings = self._verify('legacy', self.STALL)
        self.assertEqual(node._traj_gen, gen + 1)
        self.assertIn('erneuter Anlauf', warnings[0])


if __name__ == '__main__':
    unittest.main()
