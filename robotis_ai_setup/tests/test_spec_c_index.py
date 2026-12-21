# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spec C's work-package index stays a graph the build can follow, and holds the owner's scope cuts.

`docs/specs/2026-11-20-native-app-firmware/SPEC-C-native-app.md` §4.2 lists every package with its `dependsOn`;
the two work-package appendices repeat each package's `dependsOn`. Until 2026-12-15 the closure rule F-4 was a
script in a session's scratch folder: every package is an ancestor of the first installer (C7-01) or on the
index's stated list „Not ancestors of C7-01, by rule", every `dependsOn` names a package, there is no cycle, and
each appendix states the same `dependsOn` as the index for every package of the index. This holds all four, and
the owner's answer to the end-to-end review's Q7 (2026-12-15,
`docs/decisions/D-20261215-scope-cuts-conditional.md`): the raw Media Foundation reader (C4-10c) is built only if a
camera fails under OpenCV, so it is no ancestor of the first installer (C7-01); the iPad screen (C7-03/C7-04) comes
after the pilot only if a school asks, so it is no ancestor of the WSL removal (C7-06); and each of the three says
its trigger in the index.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLAN = REPO / 'docs' / 'specs' / '2026-11-20-native-app-firmware'
SPEC = PLAN / 'SPEC-C-native-app.md'
APPENDICES = (PLAN / 'SPEC-C-appendix-wp-phase4-5.md', PLAN / 'SPEC-C-appendix-wp-phase6-7.md')
PACKAGE = r'C[4-7]-(?:0R|\d{2}[a-z]?)'
CONDITIONAL = {'C4-10c': 'OpenCV', 'C7-03': 'pilot', 'C7-04': 'pilot'}


def _ids(text):
    return re.findall(r'(?<![\w-])(%s)(?![\w-])' % PACKAGE, text)


def index():
    """{id: (title, [dependsOn entries])} of §4.2: the dependsOn cell is ids separated by commas, nothing else."""
    text = SPEC.read_text(encoding='utf-8')
    start = text.index('### 4.2 Index')
    end = text.index('\n### ', start + 1) if '\n### ' in text[start + 1:] else len(text)
    rows = {}
    for line in text[start:end].splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) >= 6 and re.fullmatch(PACKAGE, cells[0]):
            rows[cells[0]] = (cells[1], [] if cells[2] in ('—', '-', '') else [d.strip() for d in cells[2].split(',')])
    return rows


def exclusions():
    """The ids of §4.2's paragraph „**Not ancestors of C7-01, by rule:**", every id it names (F-4's list)."""
    text = SPEC.read_text(encoding='utf-8')
    label = '**Not ancestors of C7-01, by rule:**'
    start = text.index(label) + len(label)
    end = text.index('\n\n', start)
    return set(_ids(text[start:end]))


def appendix_depends():
    """{id: [dependsOn ids]} as each appendix section states them (its first `- **dependsOn**` line, before
    ` · `, without its parentheses)."""
    out = {}
    for path in APPENDICES:
        text = path.read_text(encoding='utf-8')
        sections = re.split(r'^## (%s) — ' % PACKAGE, text, flags=re.M)
        for name, body in zip(sections[1::2], sections[2::2]):
            m = re.search(r'^- \*\*dependsOn\*\* (.*)$', body, re.M)
            if m:
                field = re.sub(r'\([^()]*\)', '', m.group(1)).split(' · ')[0]
                out[name] = [] if field.strip() in ('—', '-') else _ids(field)
    return out


def ancestors(rows, package):
    seen, todo = set(), list(rows[package][1])
    while todo:
        p = todo.pop()
        if p not in seen:
            seen.add(p)
            todo += rows[p][1]
    return seen


class TheIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = index()

    def test_it_parses(self):
        self.assertGreaterEqual(len(self.rows), 40)
        for name in ('C4-07', 'C5-00', 'C5-02', 'C7-01', 'C7-02', 'C7-06'):
            self.assertIn(name, self.rows)

    def test_every_dependency_is_a_package_and_there_is_no_cycle(self):
        for name, (_, deps) in self.rows.items():
            with self.subTest(package=name):
                self.assertEqual([d for d in deps if d not in self.rows], [])
                self.assertNotIn(name, ancestors(self.rows, name), 'a cycle')

    def test_every_package_is_an_ancestor_of_c7_01_or_on_the_exclusion_list(self):
        outside = set(self.rows) - {'C7-01'} - ancestors(self.rows, 'C7-01')
        self.assertEqual(sorted(outside), sorted(exclusions()),
                         'F-4: a package the first installer does not need must be on the stated list, and the '
                         'list names exactly those')

    def test_each_appendix_states_the_index_dependencies(self):
        stated = appendix_depends()
        self.assertEqual(sorted(set(self.rows) - set(stated)), [], 'a package whose appendix states no dependsOn')
        for name, deps in stated.items():
            with self.subTest(package=name):
                self.assertIn(name, self.rows)
                self.assertEqual(sorted(deps), sorted(self.rows[name][1]))

    def test_the_owners_scope_cuts_hold(self):
        self.assertNotIn('C4-10c', ancestors(self.rows, 'C7-01'), 'C4-10c is conditional (Q7)')
        self.assertNotIn('C7-03', ancestors(self.rows, 'C7-06'), 'the iPad mode is conditional (Q7)')
        self.assertNotIn('C7-04', ancestors(self.rows, 'C7-06'))
        for name, word in CONDITIONAL.items():
            with self.subTest(package=name):
                title = self.rows[name][0]
                self.assertIn('conditional', title.lower())
                self.assertIn(word, title)


if __name__ == '__main__':
    unittest.main()
