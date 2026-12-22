# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The record rule's words and contract in every place (release 2.41.6, WP-3b acceptance 13).

* The three robot sentences and both builders: German by the lint's rules (no
  transliteration), pinned verbatim, no version number (X14: a version in a
  runtime sentence is a release fact only one commit can check). The page shows
  the robot's text; no JS file holds a copy.
* The merge panel's two sentences (``ruleBad``, ``ruleUnknown``) and the label
  „Aufnahmeweise“, likewise.
* ``record_rule``'s strip set equals the scene-profile table's
  (``scene_split._PROFILE_STRIP``), both read by ``ast``, and ``rule_from_env``
  maps WP-3c acceptance 1's table.
* ``MERGE_CHECKS`` ends in ``record_rule`` in ``v3_surgery.py``,
  ``daten/contract.py`` and the page's ``datenContract.js``.
"""

import ast
import importlib.util
import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PKG = REPO_ROOT / 'physical_ai_tools' / 'physical_ai_server' / 'physical_ai_server'
MANAGER = REPO_ROOT / 'physical_ai_tools' / 'physical_ai_manager'
EDIT = MANAGER / 'src' / 'features' / 'editDataset'
LINT = REPO_ROOT / '.github' / 'scripts' / 'german_detail_lint.py'
SPLIT_TWINS = (REPO_ROOT / 'robotis_ai_setup' / 'gui' / 'app' / 'scene_split.py',
               REPO_ROOT / 'robotis_ai_setup' / 'docker' / 'open_manipulator' / 'scene_split.py')
VERSION_RE = re.compile(r'\d+\.\d+\.\d+')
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


def _page_copy():
    copy = (EDIT / 'datenCopy.js').read_text(encoding='utf-8')
    return {k: re.search(rf"^\s+{k}: '([^']*)',$", copy, re.M).group(1) for k in ('ruleBad', 'ruleUnknown')}


class TheSentences(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.R = _load(PKG / 'data_processing' / 'record_texts_de.py', '_rule_record_texts')
        cls.lint = _load(LINT, '_rule_german_lint')
        cls.page = _page_copy()

    def robot(self):
        R = self.R
        return {
            'RESUME_RECORD_RULE_OLD_DE': R.RESUME_RECORD_RULE_OLD_DE,
            'RESUME_RECORD_RULE_NEW_DE': R.RESUME_RECORD_RULE_NEW_DE,
            'RECORD_RULE_STAMP_FAILED_DE': R.RECORD_RULE_STAMP_FAILED_DE,
            'old': R.resume_record_rule_de('Würfel', 'phase', 'grid'),
            'new': R.resume_record_rule_de('Würfel', 'grid', 'phase'),
            'failed': R.record_rule_stamp_failed_de('Würfel'),
        }

    def test_the_robot_sentences_verbatim(self):
        R = self.R
        self.assertEqual(R.RESUME_RECORD_RULE_OLD_DE,
                         'Der Datensatz „{name}“ wurde mit der früheren Aufnahmeweise aufgenommen. Inzwischen '
                         'nimmt der Roboter Kamerabilder und Gelenkwerte so auf, wie ein Modell sie beim '
                         'Ausführen sieht, und alte und neue Episoden dürfen nicht in einem Datensatz gemischt '
                         'werden. Dein Datensatz bleibt erhalten. Wähle einen neuen Aufgabennamen.')
        self.assertEqual(R.RESUME_RECORD_RULE_NEW_DE,
                         'Der Datensatz „{name}“ wurde mit der neuen Aufnahmeweise aufgenommen, dieser Roboter '
                         'nimmt zurzeit mit der früheren auf. Alte und neue Episoden dürfen nicht in einem '
                         'Datensatz gemischt werden. Dein Datensatz bleibt erhalten. Wähle einen neuen '
                         'Aufgabennamen.')
        self.assertEqual(R.RECORD_RULE_STAMP_FAILED_DE,
                         'Der Datensatz „{name}“ konnte nicht mit seiner Aufnahmeweise gekennzeichnet werden '
                         '– es wurde nichts aufgenommen. Bitte einen neuen Aufgabennamen wählen und den '
                         'freien Speicherplatz prüfen.')
        self.assertEqual(R.resume_record_rule_de('X', 'phase', 'grid'), R.RESUME_RECORD_RULE_OLD_DE.format(name='X'))
        self.assertEqual(R.resume_record_rule_de('X', 'grid', 'phase'), R.RESUME_RECORD_RULE_NEW_DE.format(name='X'))
        self.assertEqual(R.record_rule_stamp_failed_de('X'), R.RECORD_RULE_STAMP_FAILED_DE.format(name='X'))
        for pair in (('phase', 'phase'), ('grid', 'grid'), ('legacy', 'grid'), (None, None)):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                R.resume_record_rule_de('X', *pair)

    def test_the_page_sentences_verbatim(self):
        self.assertEqual(self.page, {
            'ruleBad': 'Mit der früheren und der neuen Aufnahmeweise aufgenommen – lässt sich nicht '
                       'zusammenführen',
            'ruleUnknown': 'Bei einem Datensatz ist nicht lesbar, mit welcher Aufnahmeweise er aufgenommen '
                           'wurde – lässt sich nicht zusammenführen',
        })

    def test_the_label(self):
        texts = _load(PKG / 'daten' / 'texts_de.py', '_rule_daten_texts')
        self.assertEqual(texts.MERGE_CHECK_LABELS_DE['record_rule'], 'Aufnahmeweise')
        self.assertEqual(texts.incompatible_de(['record_rule']),
                         'Diese Datensätze lassen sich nicht zusammenführen: Aufnahmeweise.')

    def test_every_sentence_is_german_by_the_lints_rules(self):
        words = {**self.robot(), **self.page, 'label': 'Aufnahmeweise'}
        for name, text in words.items():
            with self.subTest(name=name):
                self.assertIsNone(self.lint.TRANSLITERATIONS.search(text), text)
                german = bool(self.lint.GERMAN_CHARS.search(text) or self.lint.GERMAN_WORDS.search(text))
                self.assertFalse(not german and self.lint.ENGLISH_WORDS.search(text), text)
        # Every sentence (the one-word label aside) carries a German marker.
        for name, text in {**self.robot(), **self.page}.items():
            with self.subTest(sentence=name):
                self.assertTrue(self.lint.GERMAN_CHARS.search(text) or self.lint.GERMAN_WORDS.search(text),
                                f'{name} carries no German marker')

    def test_no_sentence_names_a_version(self):
        for name, text in {**self.robot(), **self.page}.items():
            with self.subTest(name=name):
                self.assertIsNone(VERSION_RE.search(text), text)

    def test_the_page_holds_no_copy_of_the_robots_sentence(self):
        hits = []
        for path in (MANAGER / 'src').rglob('*'):
            if path.is_file() and path.suffix in ('.js', '.jsx', '.json', '.css'):
                if 'Inzwischen nimmt der Roboter' in path.read_text(encoding='utf-8', errors='replace'):
                    hits.append(path.relative_to(REPO_ROOT).as_posix())
        self.assertEqual(hits, [])

    def test_the_lint_has_teeth(self):
        self.assertIsNotNone(self.lint.TRANSLITERATIONS.search('Waehle einen neuen Aufgabennamen'))
        self.assertIsNotNone(VERSION_RE.search('vor Version 2.41.6'))


class TheVariable(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.rr = _load(PKG / 'record_rule.py', '_rule_record_rule')

    def test_the_strip_set_is_the_scene_profile_tables(self):
        mine = _assigned(PKG / 'record_rule.py', '_STRIP')
        for twin in SPLIT_TWINS:
            with self.subTest(twin=twin.as_posix()):
                self.assertEqual(mine, _assigned(twin, '_PROFILE_STRIP'))

    def test_rule_from_env_maps_the_wiring_table(self):
        table = {None: 'grid', '': 'grid', 'grid': 'grid', 'GRID': 'grid', ' "grid" ': 'grid',
                 'phases': 'grid', 'off': 'grid', '0': 'grid',
                 'phase': 'phase', 'Phase': 'phase', ' "phase"\n': 'phase', "'phase'": 'phase'}
        for value, rule in table.items():
            with self.subTest(value=value):
                self.assertEqual(self.rr.rule_from_env(value), rule)

    def test_the_name_of_the_variable(self):
        self.assertEqual(self.rr.ENV_VAR, 'EDUBOTICS_RECORD_RULE')


class TheContractInThreePlaces(unittest.TestCase):

    def test_merge_checks_end_in_record_rule_everywhere(self):
        contract = _assigned(PKG / 'daten' / 'contract.py', 'MERGE_CHECKS')
        engine = _assigned(PKG / 'data_processing' / 'v3_surgery.py', 'MERGE_CHECKS')
        js = re.search(r"^export const MERGE_CHECKS = Object\.freeze\(\[(.*)\]\);$",
                       (EDIT / 'datenContract.js').read_text(encoding='utf-8'), re.M)
        page = tuple(re.findall(r"'([^']*)'", js.group(1)))
        self.assertEqual((contract, engine, page), (NINE, NINE, NINE))

    def test_the_library_names_every_entrys_rule(self):
        src = (PKG / 'daten' / 'library.py').read_text(encoding='utf-8')
        self.assertIn("'record_rule': PC.retry_busy(record_rule.dataset_rule, path, PC.unreadable)", src)
        self.assertIn('from physical_ai_server import record_rule', src)


if __name__ == '__main__':
    unittest.main()
