#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The tower calibration's state, as the robot publishes it and the page reads it.

The calibration service (``workflow/autocal/service.py``, spec 40 S4) publishes
``/edubotics/calibration_state`` — ``{"v": 1, "state", "code", "message_de",
…}`` — and answers ``/calibration/start``'s five steps. Roboter Studio's
calibration panel (``components/Workshop/calibration/``) chooses its view from
the state, its buttons from the code, and shows a sentence for every code even
when a message is missing. Step ``skip_arm_check`` (owner request 2026-11-29)
measures the camera alone; the state's ``skip`` key says whether a measured
lens is ready and whether the robot runs without an arm check, and the page
shows the robot's warning for that byte for byte. If either side renamed a state, a code, a step or
the topic alone, the panel would silently show the wrong view (or none), and a
sentence edited on one side only would tell the student two different things.

So, byte for byte: the topic and the version; the seven steps; the seven
states; every code the robot can put into the state (``texts_de.BY_CODE`` and
the service's own) with its German sentence, the format fields included; the
target-removed button; the way-home button's label as the robot's refusal
names it. The JavaScript is read as text (the precedent:
``test_record_r5_lockstep.py``); ``texts_de.py`` is stdlib-only and loaded by
path, ``service.py`` (it imports NumPy) is read as source.
"""

import ast
import importlib.util
import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
AUTOCAL = REPO_ROOT / "physical_ai_tools" / "physical_ai_server" / "physical_ai_server" / "workflow" / "autocal"
TEXTS_PY = AUTOCAL / "texts_de.py"
SERVICE_PY = AUTOCAL / "service.py"
CALIB_JS = (REPO_ROOT / "physical_ai_tools" / "physical_ai_manager" / "src" / "components" / "Workshop"
            / "calibration")
COPY_JS = CALIB_JS / "calibrationCopy.js"
MODEL_JS = CALIB_JS / "calibrationModel.js"
HOOK_JS = CALIB_JS / "useCalibrationState.js"

# The codes the service writes itself (beside texts_de.BY_CODE) and their sentences.
SERVICE_CODES = {
    "arm_check_running": "ARM_CHECK_RUNNING_DE",
    "arm_check_saving": "ARM_CHECK_SAVING_DE",
    "confirm_target_removed": "CONFIRM_TARGET_REMOVED_DE",
    "check_failed": "CHECK_FAILED_DE",
    "handheld_running": "HANDHELD_RUNNING_DE",
    "handheld_done": "HANDHELD_DONE_DE",
    "handheld_failed": "HANDHELD_FAILED_DE",
}
STATES = ("ok", "blocked", "needs_arm_check", "arm_check_running", "confirm_target_removed",
          "handheld_running", "unknown")


def _texts():
    spec = importlib.util.spec_from_file_location("_calib_lockstep_texts_de", TEXTS_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _service():
    return ast.parse(SERVICE_PY.read_text(encoding="utf-8"))


def _service_const(tree, name):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in service.py")


def _js_text(path):
    assert path.is_file(), f"{path} is missing"
    return path.read_text(encoding="utf-8")


def _js_string(literal):
    """One JS expression of single-quoted literals joined by ``+``."""
    return "".join(re.findall(r"'([^'\\]*)'", literal))


def _js_const_string(path, name):
    matches = re.findall(rf"export const {name} = ((?:'[^'\\]*'\s*\+?\s*)+);", _js_text(path))
    assert len(matches) == 1, (path.name, name, matches)
    return _js_string(matches[0])


def _js_frozen_object(path, name):
    """``export const NAME = Object.freeze({ key: 'text', 'a/b': 'x' + 'y', … });`` as a dict."""
    text = _js_text(path)
    match = re.search(rf"export const {name} = Object\.freeze\(\{{(.*?)\n\}}\);", text, re.S)
    assert match, (path.name, name)
    body = match.group(1)
    entries = re.findall(r"^\s*(?:'([^']+)'|([A-Za-z_][A-Za-z0-9_]*)):\s*((?:'[^'\\]*'\s*\+?\s*)+),?\s*$",
                         body, re.M)
    out = {}
    for quoted, bare, literal in entries:
        key = quoted or bare
        assert key not in out, key
        out[key] = _js_string(literal)
    # Every non-blank, non-comment line of the body was read: nothing hides.
    lines = [ln for ln in body.splitlines() if ln.strip() and not ln.strip().startswith("//")]
    joined = sum(1 for ln in lines if re.match(r"^\s*(?:'[^']+'|[A-Za-z_][A-Za-z0-9_]*):", ln))
    assert joined == len(out), (name, joined, len(out))
    return out


def _js_frozen_list(path, name):
    match = re.search(rf"export const {name} = Object\.freeze\(\[(.*?)\]\);", _js_text(path), re.S)
    assert match, (path.name, name)
    return re.findall(r"'([^'\\]*)'", match.group(1))


class TheTopicTheVersionAndTheSteps(unittest.TestCase):

    def test_the_topic(self):
        self.assertEqual(_js_const_string(HOOK_JS, "CALIBRATION_STATE_TOPIC"),
                         _service_const(_service(), "STATE_TOPIC"))
        self.assertEqual(_service_const(_service(), "STATE_TOPIC"), "/edubotics/calibration_state")

    def test_the_version(self):
        match = re.findall(r"export const CALIBRATION_STATE_VERSION = (\d+);", _js_text(MODEL_JS))
        self.assertEqual(match, [str(_service_const(_service(), "STATE_VERSION"))])

    def test_the_seven_steps(self):
        # 'home' (X-TARGETSTART): the panel's way to the Grundstellung, where the arm check starts.
        # 'skip_arm_check' (owner request 2026-11-29): the camera measured alone, the arm not.
        # 'handheld_skip_spot': „Diesen Platz überspringen“ of „Kamera mit der Tafel vermessen“.
        steps = _service_const(_service(), "STEPS")
        self.assertEqual(steps, ("mat_check", "arm_check", "target_removed", "handheld", "home", "skip_arm_check",
                                 "handheld_skip_spot"))
        js = _js_frozen_object(MODEL_JS, "CALIBRATION_STEPS")
        self.assertEqual(sorted(js.values()), sorted(steps))


class TheStates(unittest.TestCase):

    def test_every_state_the_service_writes_is_one_of_the_seven(self):
        source = SERVICE_PY.read_text(encoding="utf-8")
        written = set(re.findall(r"_set_state\(\s*'([a-z_]+)'", source))
        written |= set(re.findall(r"_state_dict\(\s*'([a-z_]+)'", source))
        written |= set(re.findall(r"^\s+state = '([a-z_]+)'$", source, re.M))
        self.assertEqual(written, set(STATES))

    def test_the_page_knows_exactly_the_seven(self):
        self.assertEqual(_js_frozen_list(MODEL_JS, "CALIBRATION_STATES"), list(STATES))


class TheCodesAndTheirSentences(unittest.TestCase):

    def test_every_code_the_service_writes_has_a_sentence_on_both_sides(self):
        texts = _texts()
        source = SERVICE_PY.read_text(encoding="utf-8")
        codes = set(re.findall(r"_set_state\(\s*'[a-z_]+',\s*'([a-z_/]+)'", source))
        codes.discard("unknown")
        self.assertLessEqual(codes, set(texts.BY_CODE) | set(SERVICE_CODES))
        self.assertIn("check_failed", source)

    def test_every_sentence_is_byte_equal(self):
        texts = _texts()
        expected = dict(texts.BY_CODE)
        for code, name in SERVICE_CODES.items():
            expected[code] = getattr(texts, name)
        js = _js_frozen_object(COPY_JS, "CALIBRATION_SENTENCES_DE")
        self.assertEqual(sorted(js), sorted(expected))
        for code, sentence in expected.items():
            self.assertEqual(js[code], sentence, code)

    def test_the_format_fields_are_the_robots(self):
        js = _js_frozen_object(COPY_JS, "CALIBRATION_SENTENCES_DE")
        self.assertIn("{mm}", js["tower_displaced"])
        self.assertIn("{k}", js["too_few_poses"])
        self.assertIn("{n}", js["too_few_poses"])
        self.assertIn("{k} von {n}", js["pictures_late"])
        self.assertIn("{i}", js["arm_check_running"])
        self.assertIn("{k}", js["handheld_running"])
        self.assertIn("{n}", js["handheld_running"])
        self.assertIn("{quality}", js["handheld_done"])

    def test_the_droop_warning_and_the_target_button(self):
        texts = _texts()
        self.assertEqual(_js_const_string(COPY_JS, "DROOP_WARNING_DE"), texts.DROOP_WARNING_DE)
        self.assertEqual(_js_const_string(COPY_JS, "TARGET_REMOVED_BUTTON_DE"), texts.TARGET_REMOVED_BUTTON_DE)

    def test_the_way_home_button_is_the_one_the_refusal_names(self):
        texts = _texts()
        labels = re.findall(r"^\s*ARM_CHECK_HOME: '([^'\\]*)',$", _js_text(COPY_JS), re.M)
        self.assertEqual(labels, ["Arm in die Grundstellung fahren"])
        self.assertIn(f"„{labels[0]}“", texts.ARM_CHECK_NEEDS_HOME_DE)

    def test_the_skip_warning_and_the_skip_key(self):
        texts = _texts()
        self.assertEqual(_js_const_string(COPY_JS, "ARM_CHECK_SKIPPED_DE"), texts.ARM_CHECK_SKIPPED_DE)
        source = SERVICE_PY.read_text(encoding="utf-8")
        self.assertIn("out['skip'] = {'lens_ready': ", source)
        self.assertIn("'active': self._skipped()}", source)
        model = _js_text(MODEL_JS)
        self.assertIn("skip: skipOf(raw.skip),", model)
        self.assertIn("return { lens_ready: raw.lens_ready === true, active: raw.active === true };", model)

    def test_the_sentences_keep_their_literal_umlauts(self):
        js = _js_frozen_object(COPY_JS, "CALIBRATION_SENTENCES_DE")
        joined = " ".join(js.values())
        for letter in ("ä", "ö", "ü", "„", "“"):
            self.assertIn(letter, joined, letter)

class TheKameraTafelHandheldStep(unittest.TestCase):
    """„Kamera mit der Tafel vermessen“ (the Kamera-Tafel on the table): the robot's hint line, its failure
    reasons, its quality words, its running sentences and the live picture's topic — byte for byte on both sides;
    the state keys the robot puts into ``handheld`` are the ones the page reads; and the older robot's area and
    edge names stay on the page for its view."""

    def test_the_hints_byte_for_byte(self):
        texts = _texts()
        self.assertEqual(_js_frozen_object(COPY_JS, "HANDHELD_HINTS_DE"), texts.HANDHELD_HINTS_DE)
        self.assertEqual(set(texts.HANDHELD_HINTS_DE), {
            "place_flat", "place_stand", "partial", "plate_seen", "close", "in_place", "photo", "unsharp",
            "unsharp_skip", "skipped", "needs_more", "complete", "no_picture", "image_size"})

    def test_the_failure_reasons_the_quality_words_and_needs_more(self):
        texts = _texts()
        self.assertEqual(_js_frozen_object(COPY_JS, "HANDHELD_FAILED_BY_REASON_DE"), texts.HANDHELD_FAILED_BY_REASON_DE)
        self.assertEqual(set(texts.HANDHELD_FAILED_BY_REASON_DE), {"rms", "not_flat", "lens", "too_few"})
        self.assertEqual(_js_frozen_object(COPY_JS, "HANDHELD_QUALITY_DE"), texts.HANDHELD_QUALITY_DE)
        self.assertEqual(texts.HANDHELD_QUALITY_DE, {"very_good": "sehr gut", "good": "gut", "sufficient": "ausreichend"})
        self.assertEqual(_js_const_string(COPY_JS, "HANDHELD_NEEDS_MORE_DE"), texts.HANDHELD_NEEDS_MORE_DE)

    def test_the_running_sentences(self):
        # Every spot photographed: the robot names no count to reach any more, it solves.
        texts = _texts()
        self.assertEqual(_js_const_string(COPY_JS, "HANDHELD_RUNNING_ENOUGH_DE"), texts.HANDHELD_RUNNING_ENOUGH_DE)
        self.assertIn("{k}", texts.HANDHELD_RUNNING_ENOUGH_DE)
        self.assertNotIn("{n}", texts.HANDHELD_RUNNING_ENOUGH_DE)
        js = _js_frozen_object(COPY_JS, "CALIBRATION_SENTENCES_DE")
        self.assertEqual(js["handheld_running"], texts.HANDHELD_RUNNING_DE)
        self.assertEqual(js["handheld_failed"], texts.HANDHELD_FAILED_DE)
        for sentence in (texts.HANDHELD_RUNNING_DE, texts.HANDHELD_RUNNING_ENOUGH_DE, texts.HANDHELD_FAILED_DE,
                         texts.GATE_LENS_DE):
            self.assertIn("mit der Tafel vermessen", sentence)
            self.assertNotIn("ruhig", sentence)

    def test_the_older_robot_s_area_and_edge_names_stay_on_the_page(self):
        # A robot from 2.41.4 to 2.41.6 sends the guided set's progress; the page's KameraTafel view still names
        # its areas and edges with these (the robot itself no longer has them).
        self.assertEqual(_js_frozen_list(COPY_JS, "HANDHELD_AREA_ROWS_DE"), ["oben", "Mitte", "unten"])
        self.assertEqual(_js_frozen_list(COPY_JS, "HANDHELD_AREA_COLS_DE"),
                         ["ganz links", "links", "rechts", "ganz rechts"])
        self.assertEqual(_js_frozen_object(COPY_JS, "HANDHELD_EDGES_DE"),
                         {"left": "linke", "right": "rechte", "top": "obere", "bottom": "untere"})
        self.assertEqual(_js_const_string(COPY_JS, "HANDHELD_PHOTO_ENOUGH_DE"), "Foto {k} – gut! {next}")
        texts = _texts()
        for name in ("HANDHELD_AREA_ROWS_DE", "HANDHELD_AREA_COLS_DE", "HANDHELD_EDGES_DE", "HANDHELD_PHOTO_ENOUGH_DE"):
            self.assertFalse(hasattr(texts, name), name)

    def test_the_live_picture_topic(self):
        self.assertEqual(_js_const_string(COPY_JS, "CALIBRATION_PREVIEW_TOPIC"),
                         _service_const(_service(), "PREVIEW_TOPIC"))
        self.assertEqual(_service_const(_service(), "PREVIEW_TOPIC"), "/edubotics/calibration_preview")

    def test_the_handheld_keys_the_robot_sends_are_the_ones_the_page_reads(self):
        handheld = (AUTOCAL / "handheld.py").read_text(encoding="utf-8")
        model = _js_text(MODEL_JS)
        for key in ("photos", "photos_needed", "plan", "spot", "ghost", "match", "view_rotation_deg", "hint"):
            self.assertIn(f"'{key}'", handheld, key)
            self.assertIn(f"h.{key}", model, key)
        # each plan entry's and the ghost's keys
        for key in ("name", "kind", "label_de", "status", "footprint", "facing_deg", "sheet", "foot", "image"):
            self.assertIn(f"'{key}'", handheld, key)
            self.assertRegex(model, rf"\b[a-z]+\.{key}\b", key)
        # the six matches and the four statuses the robot writes, as the page accepts them
        for word in ("'none'", "'partial'", "'plate_seen'", "'off'", "'close'", "'in_place'", "'open'", "'active'",
                     "'done'", "'skipped'"):
            self.assertIn(word, handheld, word)
            self.assertIn(word, model, word)
        self.assertIn("progress['preview'] = {'topic': PREVIEW_TOPIC", SERVICE_PY.read_text(encoding="utf-8"))
        self.assertIn("h.preview", model)
        self.assertIn("raw.topic !== CALIBRATION_PREVIEW_TOPIC", model)


if __name__ == "__main__":
    unittest.main()
