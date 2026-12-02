#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The record rule at recording start (release 2.41.6, D3/D9, SPEC-2.41.6 WP-3b).

``DataManager.check_lerobot_dataset`` judges the dataset's record rule
(``record_rule.dataset_rule``: no stamp = ``phase``) against the rule the node
injected for this START (``DataManager._record_rule``) AFTER D14 and D58 and
BEFORE LeRobot opens anything (and before D4, LeRobot's own check): two known,
different rules are refused in German, nothing is opened and no file changes. An
unknown rule (absent, None, anything outside RULES) refuses and stamps nothing.
A ``grid`` session stamps the dataset it CREATES after D58's stamp and before
``_write_create_record``; a failed write is a dataset-init failure that leaves
the folder, and a second Start re-creates it and stamps it.

Deps-free, on the stubs of ``test_data_manager_record_fsm.py`` and the counting
LeRobot of ``test_data_manager_scene_provenance.py``.
"""

import json
import shutil
import sys
import unittest
from unittest import mock

from timeout_guard import BoundedTestCase  # V1-3: a hang fails within the limit

import test_data_manager_record_fsm as F
import test_data_manager_scene_provenance as SP

REPO = SP.REPO
NAME = SP.NAME
RULE_STAMP = 'meta/edubotics_record_rule.json'
GRID = b'{"v":1,"record_rule":"grid"}'
MOD = None
_MISSING = object()


def setUpModule():
    global MOD
    MOD = F._load_data_manager_module()
    SP.MOD = MOD                       # the counting fixtures read SP.MOD


def texts():
    return MOD.record_texts_de


class RuleCase(SP.ProvenanceCase):

    def dm(self, rule=_MISSING, provider=_MISSING):
        dm = super().dm(provider)
        if rule is not _MISSING:
            dm._record_rule = rule
        return dm


class TheResumeRule(RuleCase):

    def assert_refused(self, rule, then, now, provider=_MISSING):
        before = SP.snapshot(self.base)
        dm = self.dm(rule, provider)
        self.assertFalse(self.check(dm))
        self.assertEqual(dm._last_warning_message, texts().resume_record_rule_de(NAME, then, now))
        self.assertEqual(SP.Calls.total(), 0, 'LeRobot opened the dataset before the refusal')
        self.assertIsNone(dm._lerobot_dataset)
        self.assertEqual(SP.snapshot(self.base), before, 'a refused resume changed a file')

    def assert_resumed(self, rule, provider=_MISSING):
        dm = self.dm(rule, provider)
        self.assertTrue(self.check(dm))
        self.assertEqual(SP.Calls.wrapper_init, 1, 'resumed as today')
        self.assertIsInstance(dm._lerobot_dataset, SP.CountingWrapper)
        self.assertEqual(dm._last_warning_message, '')
        self.assertEqual(self.created, [])

    def test_a_stampless_dataset_is_not_continued_under_grid(self):
        SP.write_complete(self.path)
        self.assert_refused('grid', 'phase', 'grid')

    def test_a_grid_dataset_is_not_continued_under_phase(self):
        SP.write_complete(self.path)
        (self.path / RULE_STAMP).write_bytes(GRID)
        self.assert_refused('phase', 'grid', 'phase')

    def test_equal_rules_resume_as_today(self):
        SP.write_complete(self.path)
        self.assert_resumed('phase')
        SP.Calls.reset()
        (self.path / RULE_STAMP).write_bytes(GRID)
        self.assert_resumed('grid')

    def test_an_unknown_live_rule_is_never_refused(self):
        SP.write_complete(self.path)
        for rule in (_MISSING, None, 'slot', '', 'GRID'):
            for stamp in (None, GRID):
                with self.subTest(rule=rule, stamp=stamp):
                    SP.Calls.reset()
                    if stamp is None:
                        (self.path / RULE_STAMP).unlink(missing_ok=True)
                    else:
                        (self.path / RULE_STAMP).write_bytes(stamp)
                    self.assert_resumed(rule)

    def test_an_unreadable_stamp_is_never_refused(self):
        SP.write_complete(self.path)
        (self.path / RULE_STAMP).write_bytes(b'{"v": 2, "record_rule": "grid"}')
        for rule in ('grid', 'phase'):
            with self.subTest(rule=rule):
                SP.Calls.reset()
                self.assert_resumed(rule)

    def test_the_sentences(self):
        self.assertEqual(
            texts().resume_record_rule_de(NAME, 'phase', 'grid'),
            'Der Datensatz „Würfel in die Schale“ wurde mit der früheren Aufnahmeweise aufgenommen. '
            'Inzwischen nimmt der Roboter Kamerabilder und Gelenkwerte so auf, wie ein Modell sie beim '
            'Ausführen sieht, und alte und neue Episoden dürfen nicht in einem Datensatz gemischt werden. '
            'Dein Datensatz bleibt erhalten. Wähle einen neuen Aufgabennamen.')
        self.assertEqual(
            texts().resume_record_rule_de(NAME, 'grid', 'phase'),
            'Der Datensatz „Würfel in die Schale“ wurde mit der neuen Aufnahmeweise aufgenommen, dieser '
            'Roboter nimmt zurzeit mit der früheren auf. Alte und neue Episoden dürfen nicht in einem '
            'Datensatz gemischt werden. Dein Datensatz bleibt erhalten. Wähle einen neuen Aufgabennamen.')
        for pair in (('phase', 'phase'), ('grid', 'grid'), (None, 'grid'), ('grid', 'slot')):
            with self.assertRaises(ValueError):
                texts().resume_record_rule_de(NAME, *pair)


class TheOrder(RuleCase):

    def test_the_scene_camera_refusal_comes_first(self):
        # A dataset failing both D58 (stampless = legacy vs a tower robot) and the rule.
        SP.write_complete(self.path)
        before = SP.snapshot(self.base)
        dm = self.dm('grid', SP.tower)
        self.assertFalse(self.check(dm))
        self.assertEqual(dm._last_warning_message, texts().resume_scene_camera_de(NAME, 'legacy', 'tower_v1'))
        self.assertEqual(SP.Calls.total(), 0)
        self.assertEqual(SP.snapshot(self.base), before)

    def test_the_rule_refusal_comes_before_lerobots_own_check(self):
        # A dataset failing the rule and D4 (another fps): the rule's sentence, zero LeRobot calls.
        SP.write_complete(self.path)
        checked = []

        def d4(*a, **k):
            checked.append(1)
            raise ValueError('fps: 25 != 30')
        MOD._resume_compatibility_check = d4
        dm = self.dm('grid')
        self.assertFalse(self.check(dm))
        self.assertEqual(dm._last_warning_message, texts().resume_record_rule_de(NAME, 'phase', 'grid'))
        self.assertEqual(checked, [], "D4 never ran")
        self.assertEqual(SP.Calls.total(), 0)

    def test_d14_runs_first(self):
        # D14's lease (an edit holding the dataset) refuses before the rule is judged.
        SP.write_complete(self.path)
        dm = self.dm('grid')
        dm._dataset_lease = lambda path: 'edit'
        dm._lease_logged = False
        self.assertFalse(self.check(dm))
        self.assertEqual(dm._last_warning_message, texts().DATASET_BUSY_START_DE)
        self.assertEqual(SP.Calls.total(), 0)


class TheCreateRule(RuleCase):

    def spy_create_record(self, dm):
        seen = []
        real = dm._write_create_record

        def spy():
            seen.append(sorted(p.relative_to(self.path).as_posix()
                               for p in self.path.rglob('*') if p.is_file()))
            real()
        dm._write_create_record = spy
        return seen

    def test_a_grid_session_stamps_the_dataset_it_creates_before_its_record(self):
        dm = self.dm('grid')
        seen = self.spy_create_record(dm)
        self.assertTrue(self.check(dm))
        self.assertEqual(self.created, [REPO])
        self.assertEqual(seen, [['meta/edubotics_record_rule.json', 'meta/info.json']])
        self.assertEqual((self.path / RULE_STAMP).read_bytes(), GRID)
        self.assertFalse((self.path / '.edubotics_record_rule.json.tmp').exists())
        self.assertIsNotNone(dm._lerobot_dataset)

    def test_a_tower_grid_session_writes_both_stamps_scene_first(self):
        dm = self.dm('grid', SP.tower)
        order = []
        real_scene = MOD.scene_provenance.write_stamp
        real_rule = MOD.record_rule.write_stamp
        with mock.patch.object(MOD.scene_provenance, 'write_stamp',
                               side_effect=lambda *a, **k: (order.append('scene'), real_scene(*a, **k))), \
                mock.patch.object(MOD.record_rule, 'write_stamp',
                                  side_effect=lambda *a, **k: (order.append('rule'), real_rule(*a, **k))):
            seen = self.spy_create_record(dm)
            self.assertTrue(self.check(dm))
        self.assertEqual(order, ['scene', 'rule'])
        self.assertEqual(seen, [sorted([SP.STAMP, RULE_STAMP, 'meta/info.json'])])

    def test_a_phase_or_unknown_session_creates_todays_files(self):
        trees = []
        for rule in ('phase', None, _MISSING, 'slot'):
            with self.subTest(rule=rule):
                shutil.rmtree(self.base / 'maxmuster', ignore_errors=True)
                dm = self.dm(rule)
                seen = self.spy_create_record(dm)
                self.assertTrue(self.check(dm))
                self.assertEqual(seen, [['meta/info.json']])
                tree = {p.relative_to(self.base).as_posix(): p.read_bytes()
                        for p in sorted(self.base.rglob('*')) if p.is_file()}
                self.assertEqual(sorted(tree), [f'{REPO}.sync.json', f'{REPO}/meta/info.json'])
                trees.append(tree)
        self.assertTrue(all(t == trees[0] for t in trees), 'byte-identical datasets')

    def test_a_failed_stamp_write_ends_the_start_and_a_second_start_retries_it(self):
        dm = self.dm('grid')
        seen = self.spy_create_record(dm)
        with mock.patch.object(MOD.record_rule, 'write_stamp', side_effect=OSError('no space left')):
            self.assertFalse(self.check(dm))
        self.assertEqual(dm._last_warning_message, texts().record_rule_stamp_failed_de(NAME))
        self.assertEqual(dm._last_warning_message,
                         'Der Datensatz „Würfel in die Schale“ konnte nicht mit seiner Aufnahmeweise '
                         'gekennzeichnet werden – es wurde nichts aufgenommen. Bitte einen neuen '
                         'Aufgabennamen wählen und den freien Speicherplatz prüfen.')
        self.assertIsNone(dm._lerobot_dataset)
        self.assertEqual(seen, [])
        self.assertTrue((self.path / 'meta' / 'info.json').is_file(), 'the recorder deletes nothing')
        self.assertFalse((self.path / RULE_STAMP).exists())

        second = self.dm('grid')
        self.assertTrue(self.check(second))
        self.assertEqual(self.created, [REPO, REPO])
        self.assertEqual((self.path / RULE_STAMP).read_bytes(), GRID)
        self.assertEqual(SP.Calls.wrapper_init, 0, 'never opened as a resume')


class TheLoader(unittest.TestCase):

    def test_the_recorder_loads_the_module_beside_scene_provenance(self):
        mod = F._load_data_manager_module()
        self.assertEqual(mod.record_rule.RULES, ('phase', 'grid'))
        self.assertTrue(callable(mod.record_rule.dataset_rule))
        self.assertIn('record_rule', sys.modules.get(mod.record_rule.__name__, mod.record_rule).__name__)
        self.assertEqual(json.loads(GRID), {'v': 1, 'record_rule': 'grid'})


if __name__ == '__main__':
    unittest.main()
