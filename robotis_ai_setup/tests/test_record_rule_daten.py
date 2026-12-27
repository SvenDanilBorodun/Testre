# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The record-rule stamp in Daten (release 2.41.6, SPEC-2.41.6 WP-3b acceptance 9 (a)).

``data_editor_v3._build`` copies, after ``assemble`` and the scene stamp and
before ``verify_or_raise``, ONE source's record-rule stamp byte for byte (a later
``v`` survives a delete or a split) and several sources' common rule (two ``grid``
datasets merge into a ``grid`` one, two stampless ones into a stampless one). A
merge of a ``grid`` and a stampless dataset never produces an output: the real
engine refuses it first (the ninth merge check, ``test_record_rule.py``); this
fake engine does not, so the copy itself must fail closed with
``RUN_EDIT_FAILED_DE``.

Driven through the fake engine of ``test_data_editor_v3_gate.py`` (deps-free).
"""

import pathlib
import sys
import unittest

import test_data_editor_v3_gate as G

STAMP = 'meta/edubotics_record_rule.json'
GRID = b'{"v":1,"record_rule":"grid"}'
LATER = b'{"v": 2, "record_rule": "future"}\n'


class _Daten(G._Base):

    def tree(self, name, n, stamp=None):
        root = G._make_v3_tree(self.tmpdir / 'student' / name, n)
        if stamp is not None:
            (root / STAMP).write_bytes(stamp)
        return root

    def stamp_of(self, root):
        p = root / STAMP
        return p.read_bytes() if p.exists() else None

    def assert_no_temp_file(self):
        self.assertEqual(sorted(self.tmpdir.rglob('.edubotics_record_rule.json.tmp')), [])


class OneSourceKeepsItsStampBytes(_Daten):

    def test_a_delete_keeps_the_stamp_byte_for_byte(self):
        for stamp in (GRID, LATER):
            with self.subTest(stamp=stamp):
                src = self.tree(f'ds{len(stamp)}', 4, stamp)
                self.assertEqual(self.v3.delete_episodes_v3(str(src), [1]), 3)
                self.assertEqual(self.stamp_of(src), stamp)
                self.assert_no_temp_file()

    def test_a_split_keeps_it_in_both_halves(self):
        src = self.tree('ds', 4, GRID)
        new = self.tmpdir / 'student' / 'ds_teil'
        self.assertEqual(self.v3.split_episodes_v3(str(src), [0, 1], str(new)), (2, 2))
        self.assertEqual((self.stamp_of(src), self.stamp_of(new)), (GRID, GRID))
        self.assert_no_temp_file()

    def test_a_stampless_delete_stays_stampless(self):
        src = self.tree('ds', 3)
        self.v3.delete_episodes_v3(str(src), [0])
        self.assertIsNone(self.stamp_of(src))

    def test_the_stamp_is_in_the_output_before_verify(self):
        src = self.tree('ds', 3, GRID)
        seen = []
        real = G._fake_verify_or_raise

        def verify(out, parts):
            seen.append((pathlib.Path(out) / STAMP).read_bytes())
            real(out, parts)
        sys.modules[G.ENGINE_NAME].verify_or_raise = verify
        self.v3.delete_episodes_v3(str(src), [2])
        self.assertEqual(seen, [GRID])


class SeveralSourcesCarryTheirCommonRule(_Daten):

    def test_a_merge_of_grid_datasets_is_a_grid_dataset(self):
        a, b = self.tree('a', 2, GRID), self.tree('b', 2, GRID)
        out = self.tmpdir / 'student' / 'ab'
        self.assertEqual(self.v3.merge_datasets_v3([str(a), str(b)], str(out)), (4, 0))
        self.assertEqual(self.stamp_of(out), GRID)
        self.assert_no_temp_file()

    def test_a_merge_of_stampless_datasets_writes_none(self):
        a, b = self.tree('a', 2), self.tree('b', 2)
        out = self.tmpdir / 'student' / 'ab'
        self.assertEqual(self.v3.merge_datasets_v3([str(a), str(b)], str(out)), (4, 0))
        self.assertIsNone(self.stamp_of(out))

    def test_a_merge_across_rules_makes_no_output(self):
        a, b = self.tree('a', 2, GRID), self.tree('b', 2)
        out = self.tmpdir / 'student' / 'ab'
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(a), str(b)], str(out))
        self.assertEqual(str(ctx.exception), G.T.RUN_EDIT_FAILED_DE)
        self.assertFalse(out.exists())
        self.assertFalse((self.tmpdir / 'student' / 'ab.tmp_edit').exists())
        self.assert_no_temp_file()


if __name__ == '__main__':
    unittest.main()
