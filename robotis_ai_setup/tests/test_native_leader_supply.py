# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Nobody is sent to the V1's leader with the follower's supply (spec B appendix protocol §4.3; LEADER-DESIGN-O4.md §8.1).

The leader has a supply of its own, 6 V; its servos are rated 7.4 V at most, and 12 V destroys them. The round plug tells the two
apart only beside a follower on the HAT: one on the plain adapter takes 12 V on the same plug. So in the native app a German text
that says 12 V says whose: „12-V-Netzteil des Follower-Arms“. Two kinds do not: the sentences spec B ports byte for byte from
today's driver, which has no leader, and the Orange Pi's page for a robot of one arm. For its pair, ROBOTIS's OMX, it names no
voltage: ROBOTIS lists that leader at 5 V and its follower at 12 V.

Read are the board's sentences as they are rendered, every string of ``native/`` and of the server package, every piece of text of
the page with its tests and recorded answers; and in the provisioning tool, the guides and the specs' German quotes, whatever
speaks of a leader.
"""

from __future__ import annotations

import ast
import glob
import os
import re
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "robotis_ai_setup"), _TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import reference_paths  # noqa: E402
import test_native_texts_de as board  # noqa: E402
from edubotics_boardproto import arm_spec_gen, texts_de  # noqa: E402
from pi_agent import constants as pi  # noqa: E402

PAGE = "physical_ai_tools/physical_ai_manager/src"
PI_PAGE = "Den Roboterarm über USB anschließen und einschalten (12-V-Netzteil)."
OF_THE_LEADER = ("leader_absent", "leader_lost", "leader_torqued", "torque_limit_ram")
TWELVE = re.compile(r"(?<![\d,.])12(?:,0)?[\s\u00a0\u2011-]*(?:V\b|Volt)")
GERMAN = re.compile(r"Netzteil|Netzgerät|[Vv]ersorgung|Spannung|Strom|Stecker|Kabel")
FOLLOWERS = "12-V-Netzteil des Follower-Arms"


def says_twelve_of_nobody(text: str) -> bool:
    """A German text with a 12 V that is not said to be the follower's."""
    text = re.sub(r"\s+", " ", text)
    return bool(GERMAN.search(text)) and any(not text.startswith(FOLLOWERS, m.start()) for m in TWELVE.finditer(text))


def python_texts(source: str) -> list:
    """Every string: adjacent literals are one, an f-string's values are „…“, two joined by ``+`` are one."""
    def text(node):
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, str) else None
        if isinstance(node, ast.JoinedStr):
            return "".join(text(v) or "…" for v in node.values)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            parts = text(node.left), text(node.right)
            return None if parts == (None, None) else "".join(p or "…" for p in parts)
        return None

    found, stack = [], [ast.parse(source)]
    while stack:
        node = stack.pop()
        said = text(node)
        if said is None:
            stack.extend(ast.iter_child_nodes(node))
        else:
            found.append(said)
    return found


def page_texts(source: str) -> list:
    """Every piece of text of a script, a JSX tree or a JSON file, those joined by ``+`` as one."""
    source = re.sub(r"\$\{[^}]*\}", "…", source)
    source = re.sub(r"(['\"`])\s*\+\s*(['\"`])", "", source)
    return re.findall(r"[^'\"`<>{}]+", source)


def quotes(source: str) -> list:
    return re.findall(r"„[^„“]*“", source)


def paragraphs(source: str) -> list:
    return re.split(r"\n\s*\n|\n(?=\s*(?:[-*|]|\d+\.) )", source)


def files(*patterns):
    for pattern in patterns:
        found = [p for p in glob.glob(os.path.join(_REPO, pattern), recursive=True)
                 if not {"node_modules", "build", "__pycache__"} & set(p.split(os.sep)) and ".venv" not in p]
        assert found, f"nothing is read any more: {pattern}"
        for path in found:
            with open(path, encoding="utf-8") as fh:
                yield os.path.relpath(path, _REPO).replace(os.sep, "/"), fh.read()


class WhoseTwelveVolts(unittest.TestCase):
    def test_the_boards_own_sentences(self):
        for key, sentences in board.rendered().items():
            for text in sentences:
                if key not in board.PORTED:
                    with self.subTest(key):
                        self.assertFalse(says_twelve_of_nobody(text), text)

    def test_the_apps_programs(self):
        found = [(path, text) for path, source in files("native/**/*.py", reference_paths.SERVER_PACKAGE + "/**/*.py")
                 if not path.endswith("edubotics_boardproto/texts_de.py")
                 for text in python_texts(source) if says_twelve_of_nobody(text)]
        self.assertEqual(found, [])

    def test_the_page_its_tests_and_its_recorded_answers(self):
        found = {(path.rsplit("/", 1)[1], " ".join(text.split()))
                 for path, source in files(*(f"{PAGE}/**/*.{kind}" for kind in ("js", "jsx", "json")))
                 for text in page_texts(source) if says_twelve_of_nobody(text)}
        self.assertEqual(found, {(name, PI_PAGE) for name in ("SystemPage.js", "SystemPage.robotType.test.jsx")})

    def test_whatever_else_speaks_of_a_leader(self):
        said = [(path, text) for path, source in files("tools/*.py") for text in python_texts(source)]
        said += [(path, text) for path, source in files("tools/*.md", "docs/*.md", "native/**/*.md") for text in paragraphs(source)]
        said += [(path, text) for path, source in files("docs/specs/**/*.md") for text in quotes(source)]
        self.assertEqual([(p, t) for p, t in said if "Leader" in t and says_twelve_of_nobody(t)], [])


class TheLeadersOwn(unittest.TestCase):
    def test_its_sentences_name_it(self):
        self.assertRegex(texts_de.LEADER_SUPPLY_DE, r"^6-V-Netzteil \(runder Stecker\)$")
        for key in OF_THE_LEADER:
            with self.subTest(key):
                self.assertIn(texts_de.LEADER_SUPPLY_DE, board.rendered()[key][0])

    def test_where_it_is_set_up_the_other_one_is_forbidden(self):
        (_, model), = files(PAGE + "/components/System/stationModel.js")
        warns = [text for text in page_texts(model) if texts_de.LEADER_SUPPLY_DE in text]
        self.assertEqual(len(warns), 1, "said once")
        self.assertRegex(warns[0], rf"Das {FOLLOWERS} nie .*Leader-Arm.*auch wenn der Stecker passt")

    def test_it_is_one_the_provisioning_accepts(self):
        volts = int(re.match(r"\d+", texts_de.LEADER_SUPPLY_DE)[0])
        low, high = arm_spec_gen.LEADER_VOLTAGE_RANGE_DV
        self.assertTrue(low <= 10 * volts <= high < 120)

    def test_two_arms_that_are_swapped_lose_the_12_volts_before_a_hand_goes_to_the_plugs(self):
        for key in ("follower_on_leader_port", "leader_on_follower_bus", "leader_ids_present"):
            with self.subTest(key):
                self.assertRegex(board.rendered()[key][0],
                                 rf"zuerst den Follower-Arm festhalten und das {FOLLOWERS} ausschalten.* Danach die Kabel prüfen\.$")

    def test_the_orange_pis_pair_is_an_omx(self):
        """Whoever gives a V1 on the Pi a leader writes that page a sentence of its own first."""
        self.assertEqual({row["arm_family"] for row in pi.ROBOT_PROFILES.values() if row["scan_requires_leader"]}, {"omx"})


class TheReader(unittest.TestCase):
    """A fence that reads past what it is there for holds nothing."""

    WRONG = ("Bitte das 12-V-Netzteil des Leader-Arms prüfen.", "Das 12 V Netzteil prüfen.", "Netzteil (12 Volt) einstecken",
             "Die 12-V-Versorgung prüfen.", "12\u00a0V-Netzteil", "Das 12-V-Netzteil des Follower-Arms oder ein 12-V-Netzteil")
    RIGHT = ("Bitte das 12-V-Netzteil des Follower-Arms prüfen.", "Sein 6-V-Netzteil prüfen.", "the 12 V supply", "Servo 12 ist ohne Strom",
             "Netzteil, 2,12 V", "Das 12-V-Netzteil\n   des Follower-Arms")

    def test_it_knows_the_wrong_ones(self):
        self.assertEqual([t for t in self.WRONG if not says_twelve_of_nobody(t)], [])
        self.assertEqual([t for t in self.RIGHT if says_twelve_of_nobody(t)], [])

    def test_it_sees_them_however_they_are_written(self):
        python = ('A = ("Das 12-V-"\n     "Netzteil")', 'A = f"Servo {n}: 12-V-Netzteil"', 'A = "Das 12-V-" + "Netzteil"',
                  'def f(a):\n    return g(x, [{"k": "Das 12-V-Netzteil"}])', 'A = "Leader: " + b + " 12-V-Netzteil"')
        page = ("const A = 'Das 12-V-'\n  + 'Netzteil';", "<li>USB-Kabel und\n   12-V-Netzteil</li>", "`${a} am 12-V-Netzteil`",
                '{"message": "Bitte 12-V-Netzteil"}', "a ? 'x' : \"12-V-Netzteil\"")
        for read, sources in ((python_texts, python), (page_texts, page)):
            for source in sources:
                with self.subTest(source):
                    self.assertEqual(sum(map(says_twelve_of_nobody, read(source))), 1)
        self.assertEqual(quotes("so: „Bitte das\n12-V-Netzteil“, und „mehr“"), ["„Bitte das\n12-V-Netzteil“", "„mehr“"])
        self.assertEqual(len(paragraphs("eins\n- zwei\n  noch\n- drei\n\nvier")), 4)


if __name__ == "__main__":
    unittest.main()
