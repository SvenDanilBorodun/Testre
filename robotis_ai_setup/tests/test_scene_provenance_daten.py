"""Scene-camera provenance in Daten (D58): the edits carry the stamp, one
contract in three places, the German words.

``data_editor_v3._build`` copies, after ``assemble`` and before
``verify_or_raise``, ONE source's stamp file byte for byte (a later ``v``
survives a delete or a split) and several sources' common stamp (a merge of
stampless datasets writes none; sources of one known framing at two JPEG
qualities keep the first source's id); several sources that do not share one profile
never produce an output (the engine refuses them first; the copy fails closed).
Driven through the fake engine of ``test_data_editor_v3_gate.py`` (deps-free).

``MERGE_CHECKS`` ends in ``scene_camera`` in ``v3_surgery.py``,
``daten/contract.py`` and the page's ``datenContract.js``; its German label is
„Szenen-Kamera“. Every new sentence of the recorder and the merge panel passes
the German lint's rules (``.github/scripts/german_detail_lint.py``: no
transliteration, never English without a German marker).
"""

import ast
import importlib.util
import json
import pathlib
import re
import sys
import unittest

from timeout_guard import BoundedTestCase  # V1-3: a hang fails within the limit

import test_data_editor_v3_gate as G

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PKG = REPO_ROOT / 'physical_ai_tools' / 'physical_ai_server' / 'physical_ai_server'
EDIT = REPO_ROOT / 'physical_ai_tools' / 'physical_ai_manager' / 'src' / 'features' / 'editDataset'
LINT = REPO_ROOT / '.github' / 'scripts' / 'german_detail_lint.py'
STAMP = 'meta/edubotics_scene_camera.json'
TOWER = b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":"3efca10f3a05","platform":"windows"}'
TOWER_PI = b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":"8b7f72cb250c","platform":"pi"}'
# 2.41.14's window (scene_split.profile_id(80), stage 2 INTER_LINEAR): another framing than TOWER's 1280x960 one
TOWER_NEW = b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":"9ea91e4e21e0","platform":"windows"}'
# the same window with stage 2 INTER_AREA (2.41.14 as built, never shipped): the same framing as TOWER_NEW
TOWER_AREA = b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":"6fd28036e598","platform":"pi"}'
LATER = b'{"v": 2, "scene_camera_profile": "tower_v2", "lens": "wide"}\n'
NINE = ('version', 'robot', 'fps', 'cameras', 'joints', 'video', 'stats', 'scene_camera', 'record_rule')


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _assigned(path, name):
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f'{name} not assigned in {path.name}')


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
        self.assertEqual(sorted(self.tmpdir.rglob('.edubotics_scene_camera.json.tmp')), [])


class OneSourceKeepsItsStampBytes(_Daten):

    def test_a_delete_keeps_a_later_stamp_byte_for_byte(self):
        src = self.tree('ds', 4, LATER)
        self.assertEqual(self.v3.delete_episodes_v3(str(src), [1]), 3)
        self.assertEqual(G._ids(src), ['ds:0', 'ds:2', 'ds:3'], 'the delete happened')
        self.assertEqual(self.stamp_of(src), LATER)
        self.assert_no_temp_file()

    def test_a_split_keeps_it_in_both_halves(self):
        src = self.tree('ds', 4, TOWER)
        new = self.tmpdir / 'student' / 'ds_teil'
        self.assertEqual(self.v3.split_episodes_v3(str(src), [0, 1], str(new)), (2, 2))
        self.assertEqual((self.stamp_of(src), self.stamp_of(new)), (TOWER, TOWER))
        self.assert_no_temp_file()

    def test_a_stampless_delete_stays_stampless(self):
        src = self.tree('ds', 3)
        self.v3.delete_episodes_v3(str(src), [0])
        self.assertIsNone(self.stamp_of(src))
        self.assert_no_temp_file()

    def test_the_stamp_is_in_the_output_before_verify(self):
        src = self.tree('ds', 3, TOWER)
        seen = []
        real = G._fake_verify_or_raise

        def verify(out, parts):
            seen.append((pathlib.Path(out) / STAMP).read_bytes())
            real(out, parts)
        sys.modules[G.ENGINE_NAME].verify_or_raise = verify
        self.v3.delete_episodes_v3(str(src), [2])
        self.assertEqual(seen, [TOWER])


class SeveralSourcesCarryTheirCommonStamp(_Daten):

    def test_a_merge_of_stampless_datasets_writes_none(self):
        a, b = self.tree('a', 2), self.tree('b', 2)
        out = self.tmpdir / 'student' / 'ab'
        self.assertEqual(self.v3.merge_datasets_v3([str(a), str(b)], str(out)), (4, 0))
        self.assertIsNone(self.stamp_of(out))
        self.assert_no_temp_file()

    def test_a_merge_of_tower_datasets_is_a_tower_dataset(self):
        a, b, c = self.tree('a', 2, TOWER), self.tree('b', 2, TOWER), self.tree('c', 2, TOWER_PI)
        out = self.tmpdir / 'student' / 'ab'
        self.v3.merge_datasets_v3([str(a), str(b)], str(out))
        self.assertEqual(self.stamp_of(out), TOWER)
        out2 = self.tmpdir / 'student' / 'ac'
        self.v3.merge_datasets_v3([str(a), str(c)], str(out2))
        # one framing at Windows' q 80 and the Pi's q 95: the first source's id keeps the framing (verify m7)
        self.assertEqual(json.loads(self.stamp_of(out2)),
                         {'v': 1, 'scene_camera_profile': 'tower_v1', 'profile_id': '3efca10f3a05', 'platform': None})
        out3 = self.tmpdir / 'student' / 'ca'
        self.v3.merge_datasets_v3([str(c), str(a)], str(out3))
        self.assertEqual(json.loads(self.stamp_of(out3))['profile_id'], '8b7f72cb250c')

    def test_a_windows_and_pi_merge_then_never_merges_with_the_new_framing(self):
        """verify m7: the old-framing Windows + Pi merge keeps its framing, so a later merge with a 2.41.14-window
        dataset fails closed (with the null id the stamp used to carry, it went through)."""
        a, c, n = self.tree('a', 2, TOWER), self.tree('c', 2, TOWER_PI), self.tree('n', 2, TOWER_NEW)
        ac = self.tmpdir / 'student' / 'ac'
        self.assertEqual(self.v3.merge_datasets_v3([str(a), str(c)], str(ac)), (4, 0))
        out = self.tmpdir / 'student' / 'acn'
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(ac), str(n)], str(out))
        self.assertEqual(str(ctx.exception), G.T.RUN_EDIT_FAILED_DE)
        self.assertFalse(out.exists())
        self.assertFalse((self.tmpdir / 'student' / 'acn.tmp_edit').exists())
        self.assertEqual(json.loads(self.stamp_of(ac))['profile_id'], '3efca10f3a05', 'the source is unchanged')
        self.assert_no_temp_file()

    def test_a_known_framing_beside_a_null_id_keeps_its_framing(self):
        """verify m9: a tower dataset whose recording began before the camera state arrived carries a null id; merged
        with a known-framing dataset the output keeps that framing (in either order), and a later merge with the
        2.41.14 window fails closed."""
        null = b'{"v":1,"scene_camera_profile":"tower_v1","profile_id":null,"platform":"pi"}'
        a, u = self.tree('a', 2, TOWER), self.tree('u', 2, null)
        for order, name in (([a, u], 'au'), ([u, a], 'ua')):
            out = self.tmpdir / 'student' / name
            self.assertEqual(self.v3.merge_datasets_v3([str(r) for r in order], str(out)), (4, 0))
            self.assertEqual(json.loads(self.stamp_of(out))['profile_id'], '3efca10f3a05')
        n = self.tree('n', 2, TOWER_NEW)
        bad = self.tmpdir / 'student' / 'aun'
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(self.tmpdir / 'student' / 'au'), str(n)], str(bad))
        self.assertEqual(str(ctx.exception), G.T.RUN_EDIT_FAILED_DE)
        self.assertFalse(bad.exists())
        self.assert_no_temp_file()

    def test_two_framings_never_make_one_output(self):
        """2.41.14 (P8): two tower datasets of two recorded windows; the real
        engine refuses them first (check_compatible's scene_camera), this fake
        engine does not, so the stamp copy itself fails closed."""
        a, b = self.tree('a', 2, TOWER), self.tree('b', 2, TOWER_NEW)
        out = self.tmpdir / 'student' / 'ab'
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(a), str(b)], str(out))
        self.assertEqual(str(ctx.exception), G.T.RUN_EDIT_FAILED_DE)
        self.assertFalse(out.exists())
        self.assertFalse((self.tmpdir / 'student' / 'ab.tmp_edit').exists())

    def test_the_two_reductions_of_one_window_merge(self):
        """Owner decision Q1 (2026-12-21): stage 2 became INTER_LINEAR; a dataset stamped with the same window's
        INTER_AREA id is the same framing, so the merge goes through and keeps the first source's id."""
        a, n = self.tree('a', 2, TOWER_AREA), self.tree('n', 2, TOWER_NEW)
        out = self.tmpdir / 'student' / 'an'
        self.assertEqual(self.v3.merge_datasets_v3([str(a), str(n)], str(out)), (4, 0))
        self.assertEqual(json.loads(self.stamp_of(out))['profile_id'], '6fd28036e598')
        self.assert_no_temp_file()

    def test_two_scene_cameras_never_make_one_output(self):
        # the real engine refuses them first (check_compatible); this fake engine
        # does not, so the copy itself must fail closed
        a, b = self.tree('a', 2, TOWER), self.tree('b', 2)
        out = self.tmpdir / 'student' / 'ab'
        with self.assertRaises(self.v3.DataEditError) as ctx:
            self.v3.merge_datasets_v3([str(a), str(b)], str(out))
        self.assertEqual(str(ctx.exception), G.T.RUN_EDIT_FAILED_DE)
        self.assertFalse(out.exists())
        self.assertFalse((self.tmpdir / 'student' / 'ab.tmp_edit').exists())


class TheContractInThreePlaces(unittest.TestCase):

    def test_merge_checks_end_in_scene_camera_everywhere(self):
        contract = _assigned(PKG / 'daten' / 'contract.py', 'MERGE_CHECKS')
        engine = _assigned(PKG / 'data_processing' / 'v3_surgery.py', 'MERGE_CHECKS')
        js = re.search(r"^export const MERGE_CHECKS = Object\.freeze\(\[(.*)\]\);$",
                       (EDIT / 'datenContract.js').read_text(encoding='utf-8'), re.M)
        page = tuple(re.findall(r"'([^']*)'", js.group(1)))
        self.assertEqual((contract, engine, page), (NINE, NINE, NINE))
        self.assertEqual(G.MERGE_CHECKS, NINE, "the gate test's fake engine copy")

    def test_the_label(self):
        texts = _load(PKG / 'daten' / 'texts_de.py', '_scene_daten_texts')
        self.assertEqual(texts.MERGE_CHECK_LABELS_DE['scene_camera'], 'Szenen-Kamera')
        self.assertEqual(texts.incompatible_de(['scene_camera']),
                         'Diese Datensätze lassen sich nicht zusammenführen: Szenen-Kamera.')

    def test_the_library_names_every_entrys_profile(self):
        src = (PKG / 'daten' / 'library.py').read_text(encoding='utf-8')
        self.assertIn("'scene_camera_profile': PC.retry_busy(scene_provenance.dataset_profile, path, PC.unreadable)", src)


class TheGermanWords(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.lint = _load(LINT, '_scene_german_lint')
        cls.R = _load(PKG / 'data_processing' / 'record_texts_de.py', '_scene_record_texts')
        copy = (EDIT / 'datenCopy.js').read_text(encoding='utf-8')
        cls.page = {k: re.search(rf"^\s+{k}: '([^']*)',$", copy, re.M).group(1)
                    for k in ('sceneOk', 'sceneBad', 'sceneUnknown')}

    def sentences(self):
        R = self.R
        return {
            'resume legacy->tower': R.resume_scene_camera_de('Würfel', 'legacy', 'tower_v1'),
            'resume tower->legacy': R.resume_scene_camera_de('Würfel', 'tower_v1', 'legacy'),
            'stamp failed': R.scene_stamp_failed_de('Würfel'),
            'resume framing': R.resume_scene_framing_de('Würfel'),
            'sceneBad': self.page['sceneBad'],
            'sceneUnknown': self.page['sceneUnknown'],
        }

    def test_the_owner_sentences_verbatim(self):
        self.assertEqual(self.R.SCENE_CAMERA_NAMES_DE,
                         {'legacy': 'der bisherigen Szenen-Kamera', 'tower_v1': 'der Turm-Kamera'})
        self.assertEqual(self.R.RESUME_SCENE_CAMERA_DE,
                         'Der Datensatz „{name}“ wurde mit {then} aufgenommen, dieser Roboter nimmt jetzt '
                         'mit {now} auf. Die beiden Ansichten dürfen nicht in einem Datensatz gemischt werden. '
                         'Wähle einen neuen Aufgabennamen.')
        self.assertEqual(self.R.SCENE_STAMP_FAILED_DE,
                         'Der Datensatz „{name}“ konnte nicht als Aufnahme der Turm-Kamera gekennzeichnet '
                         'werden – es wurde nichts aufgenommen. Bitte einen neuen Aufgabennamen wählen und '
                         'den freien Speicherplatz prüfen.')
        self.assertEqual(self.R.scene_stamp_failed_de('X'), self.R.SCENE_STAMP_FAILED_DE.format(name='X'))
        self.assertEqual(self.page, {
            'sceneOk': 'Gleiche Szenen-Kamera: Turm-Kamera',
            'sceneBad': 'Mit verschiedenen Szenen-Kameras aufgenommen (Turm-Kamera und bisherige '
                        'Szenen-Kamera) – lässt sich nicht zusammenführen',
            'sceneUnknown': 'Bei einem Datensatz ist nicht lesbar, mit welcher Szenen-Kamera er '
                            'aufgenommen wurde – lässt sich nicht zusammenführen',
        })

    def test_every_new_sentence_is_german_by_the_lints_rules(self):
        words = {**self.sentences(), 'sceneOk': self.page['sceneOk'], 'label': 'Szenen-Kamera',
                 **{f'name {k}': v for k, v in self.R.SCENE_CAMERA_NAMES_DE.items()}}
        for name, text in words.items():
            with self.subTest(name=name):
                self.assertIsNone(self.lint.TRANSLITERATIONS.search(text), text)
                german = bool(self.lint.GERMAN_CHARS.search(text) or self.lint.GERMAN_WORDS.search(text))
                self.assertFalse(not german and self.lint.ENGLISH_WORDS.search(text), text)
        for name, text in self.sentences().items():
            with self.subTest(sentence=name):
                self.assertTrue(self.lint.GERMAN_CHARS.search(text) or self.lint.GERMAN_WORDS.search(text),
                                f'{name} carries no German marker')

    def test_the_lint_has_teeth(self):
        self.assertIsNotNone(self.lint.TRANSLITERATIONS.search('Waehle einen neuen Aufgabennamen'))


if __name__ == '__main__':
    unittest.main()
