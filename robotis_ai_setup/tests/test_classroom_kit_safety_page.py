# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The teacher's kit guide carries the classroom safety rules, and the tower guide points to them.

The arm's motors can pinch a finger, the V1's servos hold their last goal energised, and a
stop takes the torque off so the arm falls (E2E-13). Before a kit reaches students the
teacher reads the rules in `tools/classroom_kit_README.md`, section „Sicherheit im
Unterricht", and `docs/TURM-KIT-AUFBAU.md` links there. The section is German with real
umlauts (Rule §1): `german-strings-lint`'s transliteration stems, read from the lint itself,
find nothing in it.
"""
import importlib.util
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KIT = REPO / 'tools' / 'classroom_kit_README.md'
TOWER = REPO / 'docs' / 'TURM-KIT-AUFBAU.md'
HEADING = '## Sicherheit im Unterricht'
ANCHOR = 'classroom_kit_README.md#sicherheit-im-unterricht'
# What each rule must name (E2E-13 and the spec's P14a list).
RULES = (
    'Hände und Gesicht',         # out of reach while the arm can move
    'Programm',                  # Roboter Studio runs a program
    'abgespielt',                # a replay
    'In der Cloud',              # Cloud-Inferenz drives the arm
    'Netzteil',                  # the 12 V supply within the teacher's reach
    'Umgebung stoppen',          # the stop takes the torque off ...
    'fällt',                     # ... and the arm falls
    'Haare',                     # long hair tied back
    'erwachsene Person',         # one adult per station at the first runs
    'privat',                    # how to make an uploaded dataset private
)


def _lint():
    spec = importlib.util.spec_from_file_location('german_detail_lint',
                                                  REPO / '.github' / 'scripts' / 'german_detail_lint.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _section(text):
    start = text.index(HEADING)
    nxt = re.search(r'^## ', text[start + len(HEADING):], re.M)
    return text[start:start + len(HEADING) + (nxt.start() if nxt else len(text))]


class TheSafetyPage(unittest.TestCase):
    def test_the_kit_guide_has_the_section_with_every_rule(self):
        text = KIT.read_text(encoding='utf-8')
        self.assertIn('\n%s\n' % HEADING, text)
        section = _section(text)
        for rule in RULES:
            with self.subTest(rule=rule):
                self.assertIn(rule, section)

    def test_it_comes_before_the_class_starts(self):
        text = KIT.read_text(encoding='utf-8')
        self.assertLess(text.index(HEADING), text.index('### 4. Erst-Test mit der Lehrkraft'),
                        'the rules are read before the first run with the class')

    def test_the_tower_guide_links_to_it(self):
        self.assertIn('(../tools/%s)' % ANCHOR, TOWER.read_text(encoding='utf-8'))

    def test_the_section_is_german_with_real_umlauts(self):
        section = _section(KIT.read_text(encoding='utf-8'))
        self.assertEqual(_lint().TRANSLITERATIONS.findall(section), [])
        self.assertRegex(section, '[äöüß]')


if __name__ == '__main__':
    unittest.main()
