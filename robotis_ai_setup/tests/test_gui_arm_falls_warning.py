# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„Arme scannen" in the Windows window says that the arm falls before it stops a running environment.

The scan stops a running environment to free the servo bus (``_scan_arms._do_scan`` →
``docker_manager.ensure_environment_stopped``), which takes the arm's torque off: the arm falls
(owner REL-Q1, 2026-12-20; warning only, Rule §2). ``_confirm_arm_scan_closes_window`` is the one
question before the scan: it asks when there is something to lose and says what — the arm, when an
environment runs (not cloud-only; the window's flag or, as the close button asks, docker itself:
RV2P-2), and the student's window, when one is open — and otherwise lets the scan run without a
question. On the V1 under the camera tower, a scan the tower dialog already warned about does not
say the fall twice (RV2P-9). Declining scans nothing (``_scan_arms`` returns before any state
changes). The question is the tower dialog's frame without the picture: „Abbrechen" has the focus,
Escape and the close button are „Abbrechen" (RV2P-5). The arm sentence, title and button are the
Pi's word for word (``ArmFalls/armFallsCopy.js`` SCAN_DE, SCAN_TITLE_DE, SCAN_ANYWAY_DE).

The method runs from its own source against stand-ins (no Tk in the CI venv), the way the GUI's other
tests drive it.
"""

import re
import textwrap
import types
import unittest
from pathlib import Path

from gui.app import tower_stop_dialog

_REPO = Path(__file__).resolve().parents[2]
_GUI_SRC = _REPO / "robotis_ai_setup" / "gui" / "app" / "gui_app.py"
_COPY_JS = (_REPO / "physical_ai_tools" / "physical_ai_manager" / "src" / "components" / "ArmFalls"
            / "armFallsCopy.js")
_WINDOW_DE = ("Beim Scannen wird das EduBotics-Fenster geschlossen und du wirst abgemeldet. "
              "Nicht gespeicherte Änderungen gehen verloren.")


def _load_method(name, ns):
    source = _GUI_SRC.read_text(encoding="utf-8")
    marker = f"    def {name}(self"
    start = source.index(marker)
    rest = source[start:]
    end = rest.find("\n    def ", len(marker))
    exec(compile(textwrap.dedent(rest[: end if end != -1 else len(rest)]), str(_GUI_SRC), "exec"), ns)  # noqa: S102
    return ns[name]


def _js_string(name):
    text = _COPY_JS.read_text(encoding="utf-8")
    m = re.search(r"export const %s =\s*'([^']*)';" % name, text)
    return m.group(1)


class TheScanSaysTheArmFalls(unittest.TestCase):
    def _ask(self, running, live, cloud_only=False, answer=True, docker_running=False, fall_warned=False):
        asked = []

        def ask(parent, **kw):
            asked.append((kw["title"], kw["text"], kw["confirm"], kw["picture"]))
            return answer
        dialog = types.SimpleNamespace(**{name: getattr(tower_stop_dialog, name) for name in dir(tower_stop_dialog)
                                          if name.isupper()})
        dialog.ask = ask
        ns = {
            "webview_window": types.SimpleNamespace(has_live_window=lambda: live),
            "docker_manager": types.SimpleNamespace(any_container_running=lambda: docker_running),
            "tower_stop_dialog": dialog,
        }
        confirm = _load_method("_confirm_arm_scan_closes_window", ns)
        owner = types.SimpleNamespace(running=running, _scan_confirm_open=False, root="root",
                                      cloud_only=types.SimpleNamespace(get=lambda: cloud_only))
        return confirm(owner, fall_warned) if fall_warned else confirm(owner), asked, owner

    def test_a_running_environment_asks_with_the_arm_sentence_before_anything_stops(self):
        ok, asked, owner = self._ask(running=True, live=False)
        self.assertTrue(ok)
        self.assertEqual(len(asked), 1)
        title, text, confirm, picture = asked[0]
        self.assertEqual(title, tower_stop_dialog.SCAN_TITLE_DE)
        self.assertEqual(text, tower_stop_dialog.SCAN_FALLS_DE)
        self.assertEqual(confirm, tower_stop_dialog.SCAN_ANYWAY_DE)
        self.assertFalse(picture)
        self.assertFalse(owner._scan_confirm_open)

    def test_an_environment_the_flag_does_not_know_about_asks_too(self):
        """``self.running`` reads False over a stack a failed start left up; docker is asked, as the close
        button asks it (RV2P-2)."""
        ok, asked, _ = self._ask(running=False, live=False, docker_running=True)
        self.assertTrue(ok)
        self.assertEqual(len(asked), 1)
        self.assertIn(tower_stop_dialog.SCAN_FALLS_DE, asked[0][1])

    def test_a_scan_the_tower_dialog_already_warned_about_does_not_say_the_fall_twice(self):
        ok, asked, _ = self._ask(running=True, live=False, fall_warned=True)
        self.assertTrue(ok)
        self.assertEqual(asked, [])
        ok, asked, _ = self._ask(running=True, live=True, fall_warned=True)
        self.assertNotIn(tower_stop_dialog.SCAN_FALLS_DE, asked[0][1])
        self.assertIn(_WINDOW_DE, asked[0][1])

    def test_declining_scans_nothing(self):
        ok, asked, _ = self._ask(running=True, live=True, answer=False)
        self.assertFalse(ok)
        self.assertEqual(len(asked), 1)
        self.assertIn(tower_stop_dialog.SCAN_FALLS_DE, asked[0][1])
        self.assertIn(_WINDOW_DE, asked[0][1])

    def test_only_a_live_window_asks_about_the_window_alone(self):
        ok, asked, _ = self._ask(running=False, live=True)
        self.assertTrue(ok)
        self.assertEqual(asked[0][0], "Arme scannen")
        self.assertNotIn(tower_stop_dialog.SCAN_FALLS_DE, asked[0][1])
        self.assertIn(_WINDOW_DE, asked[0][1])

    def test_nothing_to_lose_asks_nothing(self):
        for running, cloud_only, docker_running in ((False, False, False), (True, True, True)):
            with self.subTest(running=running, cloud_only=cloud_only):
                ok, asked, _ = self._ask(running=running, live=False, cloud_only=cloud_only,
                                         docker_running=docker_running)
                self.assertTrue(ok)
                self.assertEqual(asked, [], "no arm is powered: no question")

    def test_the_scan_returns_before_any_state_change_when_declined(self):
        """``_scan_arms`` asks before it sets ``_scanning`` or disables a button."""
        body = _GUI_SRC.read_text(encoding="utf-8")
        scan = body[body.index("    def _scan_arms(self, fall_warned=False):"):]
        scan = scan[:scan.index("\n    def ", 10)]
        self.assertLess(scan.index("if not self._confirm_arm_scan_closes_window(fall_warned):\n            return"),
                        scan.index("self._scanning = True"))

    def test_both_platforms_say_the_same_sentence(self):
        self.assertEqual(tower_stop_dialog.SCAN_FALLS_DE, _js_string("SCAN_DE"))
        self.assertEqual(tower_stop_dialog.SCAN_TITLE_DE, _js_string("SCAN_TITLE_DE"))
        self.assertEqual(tower_stop_dialog.SCAN_ANYWAY_DE, _js_string("SCAN_ANYWAY_DE"))


if __name__ == "__main__":
    unittest.main()
