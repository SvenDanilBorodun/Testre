# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Nobody is sent to a leader arm with the follower's supply (spec B appendix protocol §4.3; LEADER-DESIGN-O4.md §8.1).

Two leaders, and 12 V destroys the motors of both. **The V1's** has a supply of its own, 6 V, whose round plug is also the one of
a V1 follower's 12 V supply on the plain adapter. **The OMX's** has none: it „works with just a single USB-C connection"
(ROBOTIS, ai.robotis.com/omx/introduction_omx.html), so the one supply in that kit is the follower's.

Two rules for every German text of the native app, the page with its tests and recorded answers, the Windows program and the Orange
Pi's agent. **A voltage is said with its owner**: „12-V-Netzteil des Follower-Arms“ or the V1 leader's „6-V-Netzteil (runder
Stecker)“; what speaks to a robot of one arm is listed (``ONE_ARM``). **Whatever speaks of a leader or of both arms and of power**
says so in one of the forms of ``SAID_RIGHT``. The board's sentences are read as they are rendered; those spec B ports byte for byte
from today's driver, which has no leader, keep its words. In the tools, the guides and the specs' German quotes, whatever speaks of
a leader says of 12 V that it is the follower's.

A fence reads words, not meaning: a new text about a supply is read by a person as well.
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
AGENT = "robotis_ai_setup/pi_agent"
ACTIVATION = "robotis_ai_setup/docker/open_manipulator/activation_agent.py"
OF_THE_LEADER = ("leader_absent", "leader_lost", "leader_torqued", "torque_limit_ram")
FOLLOWERS, LEADERS = "12-V-Netzteil des Follower-Arms", "6-V-Netzteil (runder Stecker)"
# A number of volts, also one that a program puts in („…“, ``{}``) or a word.
VOLTAGE = re.compile(r"(?:(?<![\d,.])\d+(?:[.,]\d+)?|[Zz]wölf|[Ss]echs|[Ff]ünf|…|\{\w*\})[\s\u00a0\u2011-]*(?:V\b|Volt\b)")
GERMAN = re.compile(r"[äöüßÄÖÜ]|\b(?:der|den|das|des|und|mit|nie|ein|einen|sein|zum|Netzteil\w*|Strom\w*|Versorgung\w*|Stecker)\b")
POWER = re.compile(r"[Nn]etzteil|[Nn]etzgerät|[Nn]etzstecker|Strom(?!los)|Steckdose|[Vv]ersorg")
LEADER = re.compile(r"Leader|[Bb]eide\w* Arme|\b(?:der|die|den) Armen?\b")
SAID_RIGHT = (LEADERS, FOLLOWERS, "Netzteil des Follower-Arms", "Stromversorgung des Follower-Arms", "das Netzteil wieder einschalten",
              "Der Leader-Arm bekommt seinen Strom über USB: Nie ein Netzteil an ihn anschließen", "der Leader-Arm braucht keines")
TO_THE_LEADER = re.compile(rf"{FOLLOWERS} (?!nie )[^.:]*\b(?:an|am|in)\b (?:den |dem )?Leader")
# (file, the text from its voltage on): a robot of one arm, which is a follower.
ONE_ARM = {("SystemPage.js", "12-V-Netzteil)."), ("SystemPage.robotType.test.jsx", "12-V-Netzteil)."),
           ("device_manager.py", "12-V-Netzteil des Arms eingesteckt"), ("device_manager.py", "12-V-Netzteil des Arms ist eingest"),
           ("device_manager.py", "12-V-Versorgung des Arms sicherste"), ("test_identify_arm.py", "12-V-Netzteil"),
           ("identify_arm.py", "12-V-Netzteil des Arms eingesteckt"), ("test_lifecycle.py", "12-V-Netzteil des Arms eingesteckt")}


def without_an_owner(text: str) -> list:
    """What a German text says from each voltage on that is not one of the two supplies by its name."""
    text = " ".join(text.split())
    return [text[m.start():m.start() + 34] for m in VOLTAGE.finditer(text) if not text.startswith((FOLLOWERS, LEADERS), m.start())] \
        if GERMAN.search(text) else []


def sends_to_a_leader(text: str) -> bool:
    """A text about power for a leader, or for both arms, in none of the forms that are right."""
    text = " ".join(text.split())
    rest = text
    for form in SAID_RIGHT:
        rest = rest.replace(form, "")
    return bool(LEADER.search(text)) and (bool(POWER.search(rest) or VOLTAGE.search(rest)) or bool(TO_THE_LEADER.search(text)))


def python_texts(source: str) -> list:
    """Every string but a docstring: adjacent literals are one, an f-string's values are „…“, two joined by ``+`` are one."""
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
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if said is None:
            stack.extend(ast.iter_child_nodes(node))
        else:
            found.append(said)
    return found


def page_texts(source: str) -> list:
    """Every piece of text of a script, a JSX tree or a JSON file, those joined by ``+`` as one."""
    source = re.sub(r"\$\{[^}]*\}", "…", source)
    source = re.sub(r"</?(?:b|i|u|em|strong|span|code|mark|small)\b[^<>]*>|\{'\s*'\}", " ", source).replace("&nbsp;", " ")
    source = re.sub(r" +(?=-)", "", source)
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


def app():
    """``(file, text)`` of everything somebody at a robot may read, and of the tests and recorded answers that repeat it."""
    for path, source in files("native/**/*.py", reference_paths.SERVER_PACKAGE + "/**/*.py", reference_paths.GUI_APP + "/**/*.py",
                              AGENT + "/**/*.py", ACTIVATION):
        if not path.endswith("edubotics_boardproto/texts_de.py"):
            yield from ((path.rsplit("/", 1)[1], text) for text in python_texts(source))
    for path, source in files(*(f"{PAGE}/**/*.{kind}" for kind in ("js", "jsx", "json"))):
        yield from ((path.rsplit("/", 1)[1], text) for text in page_texts(source))
    for key, sentences in board.rendered().items():
        if key not in board.PORTED and key != "health_warn":            # that one says what was measured
            yield from ((key, text) for text in sentences)


class WhoseSupply(unittest.TestCase):
    def test_a_voltage_is_said_with_its_owner(self):
        self.assertEqual({(name, said) for name, text in app() for said in without_an_owner(text)}, ONE_ARM)
        self.assertIn(FOLLOWERS, board.rendered()["health_warn"][-1])

    def test_nobody_looks_for_power_at_a_leader(self):
        self.assertEqual([(name, text) for name, text in app() if sends_to_a_leader(text)], [])

    def test_whatever_else_speaks_of_a_leader(self):
        said = [(path, text) for path, source in files("tools/*.py") for text in python_texts(source)]
        said += [(path, text) for path, source in files("tools/*.md", "docs/*.md", "native/**/*.md") for text in paragraphs(source)]
        said += [(path, text) for path, source in files("docs/specs/**/*.md") for text in quotes(source)]
        self.assertEqual([(p, t) for p, t in said if "Leader" in t and any(v.startswith("12") for v in without_an_owner(t))], [])


class TheLeadersOwn(unittest.TestCase):
    def test_its_sentences_name_it(self):
        self.assertEqual(texts_de.LEADER_SUPPLY_DE, LEADERS)
        for key in OF_THE_LEADER:
            with self.subTest(key):
                self.assertIn(texts_de.LEADER_SUPPLY_DE, board.rendered()[key][0])

    def test_where_it_is_set_up_the_other_one_is_forbidden(self):
        """In one place, and as a word to whoever plugs one in: it stands beside a V1 without a leader as well."""
        (_, model), = files(PAGE + "/components/System/stationModel.js")
        warns = [text for text in page_texts(model) if LEADERS in text]
        self.assertEqual(len(warns), 1)
        self.assertRegex(warns[0], rf"^Wenn du einen Leader-Arm anschließt: .*Das {FOLLOWERS} nie an ihn anschließen, auch wenn der Stecker passt")

    def test_it_is_one_the_provisioning_accepts(self):
        volts = int(re.match(r"\d+", texts_de.LEADER_SUPPLY_DE)[0])
        low, high = arm_spec_gen.LEADER_VOLTAGE_RANGE_DV
        self.assertTrue(low <= 10 * volts <= high < 120)

    def test_two_arms_that_are_swapped_lose_the_12_volts_before_a_hand_goes_to_the_plugs(self):
        """Word for word: somebody does what it says, in its order, and which arm goes where is what 12 V hang on."""
        for key in ("follower_on_leader_port", "leader_on_follower_bus", "leader_ids_present"):
            with self.subTest(key):
                self.assertEqual(board.rendered()[key], [
                    "Leader- und Follower-Arm sind vertauscht angeschlossen. Bitte zuerst den Follower-Arm festhalten und das "
                    "12-V-Netzteil des Follower-Arms ausschalten: Es kann die Motoren des Leader-Arms zerstören. Danach die "
                    "Motorkabel richtig stecken: den Follower-Arm an die Steuerplatine, den Leader-Arm an seinen USB-Adapter. "
                    "Erst dann das Netzteil wieder einschalten."])

    def test_the_tower_guide_forbids_a_supply_at_the_leader_of_an_omx(self):
        (_, guide), = files("docs/TURM-KIT-AUFBAU.md")
        self.assertIn("**nie ein Netzteil an den Leader-Arm anschließen**", guide)

    def test_the_orange_pis_pair_is_an_omx(self):
        """Whoever gives a V1 on the Pi a leader writes that page a sentence of its own first."""
        self.assertEqual({row["arm_family"] for row in pi.ROBOT_PROFILES.values() if row["scan_requires_leader"]}, {"omx"})


class TheReader(unittest.TestCase):
    """A fence that reads past what it is there for holds nothing."""

    NO_OWNER = ("Bitte das 12-V-Netzteil des Leader-Arms prüfen.", "Das 12 V Netzteil prüfen.", "Netzteil (12 Volt) einstecken",
                "Den Leader-Arm mit 12 V verbinden.", "Der Arm braucht zwölf Volt.", "Das 9-V-Netzteil des Leader-Arms",
                "Das 6-V-Netzteil des Follower-Arms", "Das …-V-Netzteil prüfen.", "Das {}-V-Netzteil prüfen.", "12\u00a0V-Netzteil",
                "Das 12-V-Netzteil des Follower-Arms oder ein 12-V-Netzteil", "12-V-Netzteile beider Arme prüfen.")
    OWNED = ("Bitte das 12-V-Netzteil des Follower-Arms prüfen.", "sein eigenes 6-V-Netzteil (runder Stecker)", "the 12 V supply",
             "Servo 12 ist ohne Strom", "Das 12-V-Netzteil\n   des Follower-Arms")
    TO_A_LEADER = ("Prüfe Kabel und Stromversorgung des Leader-Arms.", "Prüfe das gemeinsame Netzteil beider Arme.",
                   "Stromversorgung der Arme prüfen.", "Das 12-V-Netzteil des Follower-Arms an den Leader-Arm anschließen.",
                   "Steckt das Netzteil am Leader-Arm?")
    RIGHT = ("Das 12-V-Netzteil des Follower-Arms nie an den Leader-Arm anschließen.", "Prüfe das USB-Kabel des Leader-Arms.",
             "Das Netzteil des Follower-Arms ist eingesteckt (der Leader-Arm braucht keines)", "Kabel und Stromversorgung des Follower-Arms")

    def test_it_knows_the_wrong_ones(self):
        self.assertEqual([t for t in self.NO_OWNER if not without_an_owner(t)], [])
        self.assertEqual([t for t in self.OWNED if without_an_owner(t)], [])
        self.assertEqual([t for t in self.TO_A_LEADER if not sends_to_a_leader(t)], [])
        self.assertEqual([t for t in self.RIGHT if sends_to_a_leader(t)], [])

    def test_it_sees_them_however_they_are_written(self):
        python = ('A = ("Das 12-V-"\n     "Netzteil")', 'A = f"Servo {n}: 12-V-Netzteil"', 'A = "Das 12-V-" + "Netzteil"',
                  'def f(a):\n    return g(x, [{"k": "Das 12-V-Netzteil"}])', 'A = "Das {}-V-Netzteil".format(12)', 'A = f"Das {v}-V-Netzteil"')
        page = ("const A = 'Das 12-V-'\n  + 'Netzteil';", "<li>USB-Kabel und das\n   12-V-Netzteil</li>", "`Das ${a}-V-Netzteil`",
                '{"message": "Bitte 12-V-Netzteil"}', "a ? 'x' : \"12-V-Netzteil\"", "<li>Das <b>12-V</b>-Netzteil</li>",
                "<li>Netzteil (12&nbsp;V)</li>", "<li>Netzteil mit{' '}<b>12</b> V</li>")
        for read, sources in ((python_texts, python), (page_texts, page)):
            for source in sources:
                with self.subTest(source):
                    self.assertEqual(sum(len(without_an_owner(text)) for text in read(source)), 1)
        self.assertEqual(quotes("so: „Bitte das\n12-V-Netzteil“, und „mehr“"), ["„Bitte das\n12-V-Netzteil“", "„mehr“"])
        self.assertEqual(len(paragraphs("eins\n- zwei\n  noch\n- drei\n\nvier")), 4)


if __name__ == "__main__":
    unittest.main()
