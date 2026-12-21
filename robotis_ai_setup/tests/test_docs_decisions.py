# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The decision record (docs/decisions/) stays readable, docs/plans/ tracks nothing, docs/specs/ no scratch.

Every owner decision since 2026-12-13 is one tracked file ``docs/decisions/D-YYYYMMDD-<slug>.md``
(MADR-style; docs/decisions/README.md is the template). One file per decision keeps two
branches that each record a decision free of merge conflicts, and a globally unique id keeps
two decisions from sharing a name (KNOWN-ISSUES' privacy „N7" and SPEC-DECISIONS' collision
„N7 = O10" did). This holds:

- every decision file opens with a front block of ``key: value`` lines carrying REQUIRED_KEYS,
  its ``status`` one of STATUSES, its ``date`` an ISO date equal to the id's date part;
- the id equals the file name, so ids are unique by construction, and matches ID_RE;
- every reference (``supersedes``, ``superseded-by``, ``amends``, ``amended-by``) names an
  existing decision, both ends agree, and a ``superseded`` decision names its successor;
- the body carries the four sections a reader needs (BODY_SECTIONS);
- the tower work's owner decisions D1-D30 and D3b, kept until 2026-12-20 only in the untracked
  ``docs/plans/2026-12-13-tower-two-tags/SPEC.md``, are one record each, titled ``Tower <name>: ...``
  (TOWER_DECISIONS): a later session that reads the record finds every one of them;
- ``git ls-files docs/plans`` is empty: the folder is gitignored throwaway, and a spec that must
  outlive its feature lives in the tracked ``docs/specs/`` (owner, 2026-12-20,
  ``D-20261220-durable-specs-in-docs-specs``). A force-add into ``docs/plans/`` would also track
  every session file lying beside the spec, so the fence is the whole folder, not a list of names;
- ``git ls-files docs/specs`` lists no path under a ``scratch/`` or ``sim/out/`` directory: a
  session's probes and simulator output are never tracked (2026-12-15: 294 such files left the
  index; 2026-12-20: the three spec folders moved from ``docs/plans/`` to ``docs/specs/``).
"""
import datetime
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DECISIONS = REPO / 'docs' / 'decisions'

REQUIRED_KEYS = ('id', 'date', 'status', 'decided-by', 'title')
REFERENCE_KEYS = ('supersedes', 'superseded-by', 'amends', 'amended-by')
STATUSES = {'proposed', 'accepted', 'superseded'}
DECIDERS = {'owner', 'conductor'}
BODY_SECTIONS = ('## Context', '## Options', '## Decision', '## Consequences')
ID_RE = re.compile(r'^D-(\d{8})-[a-z0-9]+(?:-[a-z0-9]+)*$')
# Each reference key and the key its target must carry back.
INVERSE = {'supersedes': 'superseded-by', 'superseded-by': 'supersedes',
           'amends': 'amended-by', 'amended-by': 'amends'}
SCRATCH_DIRS = re.compile(r'(^|/)(scratch|sim/out)/')
# The tower work's decisions by the short names its spec gave them; each is one record whose title
# starts with ``Tower <name>: ``.
TOWER_DECISIONS = {'D%d' % n for n in range(1, 31)} | {'D3b'}
TOWER_TITLE = re.compile(r'^Tower (D\d+b?): ')


def read_front(path):
    """The front block as a dict, read strictly: ``---``, ``key: value`` lines, ``---``."""
    text = path.read_text(encoding='utf-8')
    m = re.match(r'^---\n(.*?)\n---\n', text, re.S)
    if not m:
        raise AssertionError('%s: no front block (--- ... ---) at the top' % path.name)
    front = {}
    for line in m.group(1).split('\n'):
        km = re.match(r'^([a-z][a-z-]*): ?(.*)$', line)
        if not km:
            raise AssertionError('%s: unreadable front line %r' % (path.name, line))
        if km.group(1) in front:
            raise AssertionError('%s: key %r twice' % (path.name, km.group(1)))
        front[km.group(1)] = km.group(2).strip()
    return front, text[m.end():]


def references(front, key):
    return [x.strip() for x in front.get(key, '').split(',') if x.strip()]


def decision_files():
    return sorted(DECISIONS.glob('D-*.md'))


class TheDecisionRecord(unittest.TestCase):
    def _files(self):
        files = decision_files()
        self.assertTrue(files, 'no decision file in docs/decisions')
        return files

    def test_the_record_exists_with_its_template(self):
        self.assertTrue(DECISIONS.is_dir(), 'no docs/decisions directory')
        readme = (DECISIONS / 'README.md').read_text(encoding='utf-8')
        for key in REQUIRED_KEYS + REFERENCE_KEYS:
            self.assertIn('%s:' % key, readme, 'the template names every key')
        for section in BODY_SECTIONS:
            self.assertIn(section, readme)

    def test_every_decision_has_a_valid_front_block_and_body(self):
        for path in self._files():
            with self.subTest(decision=path.name):
                front, body = read_front(path)
                missing = [k for k in REQUIRED_KEYS if not front.get(k)]
                self.assertEqual(missing, [], 'missing or empty keys')
                self.assertLessEqual(set(front), set(REQUIRED_KEYS + REFERENCE_KEYS), 'unknown key')
                self.assertIn(front['status'], STATUSES)
                self.assertIn(front['decided-by'], DECIDERS)
                datetime.date.fromisoformat(front['date'])
                for section in BODY_SECTIONS:
                    self.assertIn('\n%s\n' % section, '\n' + body, 'section %r missing' % section)

    def test_the_id_is_the_file_name_and_carries_the_date(self):
        ids = []
        for path in self._files():
            with self.subTest(decision=path.name):
                front, _ = read_front(path)
                self.assertEqual(front['id'] + '.md', path.name)
                m = ID_RE.match(front['id'])
                self.assertIsNotNone(m, 'an id is D-YYYYMMDD-<lowercase-slug>')
                self.assertEqual(m.group(1), front['date'].replace('-', ''))
                ids.append(front['id'])
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_reference_names_an_existing_decision_and_both_ends_agree(self):
        fronts = {p.stem: read_front(p)[0] for p in self._files()}
        for name, front in fronts.items():
            for key in REFERENCE_KEYS:
                for target in references(front, key):
                    with self.subTest(decision=name, key=key, target=target):
                        self.assertIn(target, fronts, '%s names no decision file' % target)
                        self.assertNotEqual(target, name)
                        self.assertIn(name, references(fronts[target], INVERSE[key]),
                                      '%s must carry %s: %s back' % (target, INVERSE[key], name))
            with self.subTest(decision=name, check='superseded names its successor'):
                self.assertEqual(front['status'] == 'superseded', bool(references(front, 'superseded-by')))

    def test_every_tower_decision_is_one_record(self):
        records = {}
        for path in self._files():
            m = TOWER_TITLE.match(read_front(path)[0]['title'])
            if m:
                records.setdefault(m.group(1), []).append(path.name)
        self.assertEqual(sorted(TOWER_DECISIONS - set(records)), [], 'tower decisions without a record')
        self.assertEqual(sorted(set(records) - TOWER_DECISIONS), [], 'a tower title names no tower decision')
        self.assertEqual({k: v for k, v in records.items() if len(v) > 1}, {}, 'a tower decision in two records')


class TheDocsFoldersTrackOnlyWhatTheyShould(unittest.TestCase):
    def _tracked(self, folder):
        if shutil.which('git') is None or not (REPO / '.git').exists():
            self.skipTest('no git checkout here (a source archive): nothing is tracked')
        out = subprocess.run(['git', 'ls-files', '--', folder], cwd=REPO, capture_output=True,
                             text=True, check=True).stdout.split('\n')
        return [f for f in out if f]

    def test_the_plan_folder_tracks_nothing(self):
        tracked = self._tracked('docs/plans')
        self.assertEqual(tracked, [], '%d path(s) tracked under the gitignored docs/plans, e.g. %s; a '
                         'durable spec belongs in docs/specs/' % (len(tracked), tracked[:5]))

    def test_the_spec_folder_tracks_no_scratch_or_simulator_output(self):
        tracked = [f for f in self._tracked('docs/specs') if SCRATCH_DIRS.search(f)]
        self.assertEqual(tracked, [], '%d scratch path(s) tracked under docs/specs, e.g. %s'
                         % (len(tracked), tracked[:5]))


if __name__ == '__main__':
    unittest.main()
