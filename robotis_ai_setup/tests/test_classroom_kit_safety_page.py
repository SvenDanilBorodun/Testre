# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The classroom safety rules: in the teacher's kit guide, linked from the tower guide, and printed as
the poster at every robot station.

The arm's motors can pinch a finger, the V1's servos hold their last goal energised, the arm moves on
its own (activation, the arm check, the glide after „Arm festsetzen“), and freeing it or a stop takes
the torque off so it falls (E2E-13, VP-7). Before a kit reaches students the teacher reads the rules in
`tools/classroom_kit_README.md`, section „Sicherheit im Unterricht“, and `docs/TURM-KIT-AUFBAU.md`
links there. The subsection „Sicherheit an der Roboterstation“ is the one-page poster
`classroom_kit/sicherheit_im_unterricht.pdf` (owner, 2026-12-20), rendered from that text by
`tools/generate_safety_page.py`: the committed PDF is the generator's output for today's guide, so an
edit of the rules without a new print fails here. Every label the poster quotes („…“) is a string the
app or the Windows window really shows (VP-10: never a button name nobody checked). The section is
German with real umlauts (Rule §1): `german-strings-lint`'s transliteration stems, read from the lint
itself, find nothing in it.
"""
import importlib.util
import re
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KIT = REPO / 'tools' / 'classroom_kit_README.md'
TOWER = REPO / 'docs' / 'TURM-KIT-AUFBAU.md'
POSTER = REPO / 'classroom_kit' / 'sicherheit_im_unterricht.pdf'
GENERATOR = REPO / 'tools' / 'generate_safety_page.py'
HEADING = '## Sicherheit im Unterricht'
POSTER_HEADING = '### Sicherheit an der Roboterstation'
ANCHOR = 'classroom_kit_README.md#sicherheit-im-unterricht'
# What each rule of the poster must name (E2E-13, the spec's P14a list, VP-7).
RULES = (
    'Bereich frei',              # nothing in the arm's reach before a start
    'Hände und Gesicht',         # out of reach while the arm can move
    'Programm',                  # Roboter Studio runs a program
    'abgespielt',                # a replay
    'In der Cloud',              # Cloud-Inferenz drives the arm
    'Roboter aktivieren',        # the arm moves on its own: the activation glide ...
    'Arm-Check',                 # ... the arm check ...
    'Arm festsetzen',            # ... and the glide home after re-locking
    'Vormachen',                 # hand-guided teaching frees the arm ...
    'Arm frei',                  # ... („Arm frei", key F) ...
    'keine Kraft und fällt',     # ... and a freed arm falls
    'Netzteil',                  # the 12 V supply within the teacher's reach
    'Stoppen',                   # the stop takes the torque off ...
    'Der Arm fällt',             # ... and the arm falls
    'beschädigter Arm',          # a damaged arm is not used
    'nie allein',                # a powered arm is never left alone
    'Haare',                     # long hair tied back
    'erwachsene Person',         # one adult per station at the first runs
)
# Where a label the poster quotes must exist as a whole string: the app's sources (tests excluded)
# and the Windows window.
LABEL_SOURCES = (REPO / 'physical_ai_tools' / 'physical_ai_manager' / 'src',
                 REPO / 'robotis_ai_setup' / 'gui' / 'app' / 'gui_app.py')

try:  # the generator draws with generate_scene_mat's raster (numpy, and cv2 for the mats)
    import cv2  # noqa: F401
    import numpy  # noqa: F401
    _HAVE_DRAWING = True
except ImportError:  # pragma: no cover - environment dependent
    _HAVE_DRAWING = False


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


def _poster_section(text):
    start = text.index('\n%s\n' % POSTER_HEADING) + 1
    nxt = re.search(r'^#{1,3} ', text[start + len(POSTER_HEADING):], re.M)
    return text[start:start + len(POSTER_HEADING) + (nxt.start() if nxt else len(text))]


def _flat(text):
    """The text on one line: Markdown wraps a phrase anywhere."""
    return re.sub(r'\s+', ' ', text)


def _label_texts():
    out = []
    for src in LABEL_SOURCES:
        files = [src] if src.is_file() else [p for p in src.rglob('*') if p.suffix in ('.js', '.jsx')
                                             and '__tests__' not in p.parts]
        out.extend(p.read_text(encoding='utf-8') for p in files)
    return out


def _generator():
    spec = importlib.util.spec_from_file_location('generate_safety_page', GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pdf_parts(path):
    """The page box, the uncompressed content stream and the raster's pixels of a kit-tools PDF
    (``generate_scene_mat.write_pdf``): what the page shows, independent of the zlib that packed it."""
    data = Path(path).read_bytes()

    def stream(number):
        m = re.search(rb'\n%d 0 obj\n<<.*?/Length (\d+) >>\nstream\n' % number, data, re.S)
        return data[m.end():m.end() + int(m.group(1))]
    media = re.search(rb'/MediaBox \[([^\]]+)\]', data).group(1)
    return media, stream(4), zlib.decompress(stream(5))


class TheSafetyPage(unittest.TestCase):
    def test_the_kit_guide_has_the_section_with_every_rule(self):
        text = KIT.read_text(encoding='utf-8')
        self.assertIn('\n%s\n' % HEADING, text)
        section = _section(text)
        self.assertIn('\n%s\n' % POSTER_HEADING, section)
        poster = _flat(_poster_section(text))
        for rule in RULES:
            with self.subTest(rule=rule):
                self.assertIn(rule, poster)
        self.assertIn('privat', section, 'how a student makes an uploaded dataset private')

    def test_every_label_the_poster_quotes_is_a_string_the_robot_ui_shows(self):
        labels = re.findall(r'„([^“]+)“', _flat(_poster_section(KIT.read_text(encoding='utf-8'))))
        self.assertGreaterEqual(len(labels), 6)
        sources = _label_texts()
        for label in sorted(set(labels)):
            with self.subTest(label=label):
                whole = re.compile(r'[\'"`>]\s*%s\s*[\'"`<]' % re.escape(label))
                self.assertTrue(any(whole.search(s) for s in sources),
                                'no app or window string is exactly „%s“' % label)

    def test_the_guide_points_to_the_poster_and_lists_it_in_the_kit(self):
        text = KIT.read_text(encoding='utf-8')
        self.assertIn('`classroom_kit/sicherheit_im_unterricht.pdf`', _section(text))
        self.assertIn('`python3 tools/generate_safety_page.py`', _section(text))
        contents = text[text.index('## Inhalt des Kits'):text.index(HEADING)]
        self.assertIn('`classroom_kit/sicherheit_im_unterricht.pdf`', contents)
        self.assertIn('pro Station', contents)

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


@unittest.skipUnless(_HAVE_DRAWING, 'numpy / cv2 not available (the kit tools draw with them)')
class ThePoster(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = _generator()

    def test_the_kit_file_is_the_generators_output_for_todays_guide(self):
        with tempfile.TemporaryDirectory() as tmp:
            fresh = self.gen.write_poster(Path(tmp) / 'poster.pdf')
            self.assertEqual(_pdf_parts(POSTER), _pdf_parts(fresh),
                             'the rules changed: run python3 tools/generate_safety_page.py')

    def test_it_is_one_a4_page_carrying_every_word_of_the_rules(self):
        media, content, _ = _pdf_parts(POSTER)
        self.assertEqual([round(float(x) * 25.4 / 72.0, 2) for x in media.split()], [0.0, 0.0, 210.0, 297.0])
        self.assertEqual(Path(POSTER).read_bytes().count(b'/Type /Page '), 1)
        texts, _ = self.gen.layout(KIT.read_text(encoding='utf-8'))
        printed = ''.join(t.text for t in texts).replace(' ', '')
        body = _poster_section(KIT.read_text(encoding='utf-8'))[len('### '):].replace('**', '')
        want = re.sub(r'\s+', '', re.sub(r'^- ', '', body, flags=re.M))
        self.assertTrue(printed.startswith(want), 'the poster prints the subsection, word for word')
        self.assertIn(b'BT /F2', content)

    def test_what_does_not_fit_one_page_or_print_plainly_is_refused(self):
        guide = KIT.read_text(encoding='utf-8')
        poster = _poster_section(guide)
        bullets = poster[poster.index('\n- '):].rstrip('\n')
        with self.assertRaisesRegex(ValueError, 'do not fit one A4 page'):
            self.gen.layout(guide.replace(poster, poster.rstrip('\n') + '\n' + bullets + '\n'))
        for bad in ('- Siehe [die Anleitung](x).', '- Starte `ros2`.', '- eins\n  - zwei'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.gen.layout(guide.replace(poster, poster.rstrip('\n') + '\n' + bad + '\n'))


if __name__ == '__main__':
    unittest.main()
